# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""当前场步骤进度与三种写作范围纯函数对拍。

对拍口径（设计 docs/design/story-canvas-scene-progression.md §5/§6/§8/§9/§10）：
- 进度 = approved 步骤的 content_state 连续前缀；当前步 = 第一个未 accepted；
- 服务端推导 write_step / write_remaining 目标（不信任前端 beat id、不跳步）；
- 采纳前对拍：目标顺序 / revision / 进度未被推进 → 拒绝；
- 篇幅按整场预算与已写字数分配，显式 target_chars 优先，单步预算有 120 下限；
- 旧候选（structure_snapshot 无 writing_scope）按整场解释。
"""
from backend.services.story_graph import progression as PG
from backend.services.story_graph import structure as S


def _beat(bid, *, position=0, state=S.CONTENT_EMPTY, revision=1, direction=S.DIRECTION_APPROVED,
          title="", summary=""):
    return {
        "id": bid, "kind": "beat", "position": position, "content_state": state, "revision": revision,
        "direction_state": direction, "title": title or bid, "summary": summary,
        "created_at": f"2026-11-29T00:00:0{position}",
    }


# ============================================================
# 步骤序列
# ============================================================

class TestSequences:
    def test_approved_sorted_and_filtered(self):
        beats = [
            _beat("b3", position=2),
            _beat("b1", position=0),
            _beat("b2", position=1, direction=S.DIRECTION_DISCARDED),
        ]
        assert [b["id"] for b in PG.approved_beats(beats)] == ["b1", "b3"]
        assert PG.total_steps(beats) == 2

    def test_accepted_prefix_stops_at_gap(self):
        beats = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED),
                 _beat("b2", position=1, state=S.CONTENT_EMPTY),
                 _beat("b3", position=2, state=S.CONTENT_ACCEPTED)]
        assert [b["id"] for b in PG.accepted_prefix(beats)] == ["b1"]
        assert PG.current_beat(beats)["id"] == "b2"
        assert [b["id"] for b in PG.remaining_beats(beats)] == ["b2", "b3"]
        assert PG.all_steps_done(beats) is False
        assert PG.accepted_step_number(beats) == 2

    def test_all_done(self):
        beats = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED),
                 _beat("b2", position=1, state=S.CONTENT_ACCEPTED)]
        assert PG.current_beat(beats) is None
        assert PG.remaining_beats(beats) == []
        assert PG.all_steps_done(beats) is True
        assert PG.accepted_step_number(beats) == 3

    def test_no_beats(self):
        assert PG.approved_beats([]) == []
        assert PG.current_beat([]) is None
        assert PG.has_step_progress([]) is False
        assert PG.all_steps_done([]) is False


# ============================================================
# 范围推导
# ============================================================

class TestScopeResolution:
    def test_write_step_takes_first_unwritten(self):
        beats = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED), _beat("b2", position=1),
                 _beat("b3", position=2)]
        res = PG.resolve_write_step(beats)
        assert res["ok"] is True and res["target"]["id"] == "b2"

    def test_write_step_rejects_no_beats_and_all_done(self):
        assert PG.resolve_write_step([])["code"] == "no_beats"
        done = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED)]
        assert PG.resolve_write_step(done)["code"] == "all_steps_done"

    def test_write_remaining_requires_accepted_prefix(self):
        assert PG.resolve_write_remaining([_beat("b1", position=0)])["code"] == "no_accepted_step"
        beats = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED), _beat("b2", position=1),
                 _beat("b3", position=2)]
        res = PG.resolve_write_remaining(beats)
        assert res["ok"] is True and [b["id"] for b in res["targets"]] == ["b2", "b3"]
        assert [b["id"] for b in PG.accepted_prefix(beats)] == ["b1"]


# ============================================================
# 采纳前对拍
# ============================================================

class TestTargetsStillCurrent:
    def test_step_ok_and_progress_advanced(self):
        beats = [_beat("b1", position=0), _beat("b2", position=1)]
        assert PG.targets_still_current(beats, ["b1"], {"b1": 1})["ok"] is True
        advanced = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED), _beat("b2", position=1)]
        bad = PG.targets_still_current(advanced, ["b1"], {"b1": 1})
        assert bad["ok"] is False and bad["code"] == "progress_changed"

    def test_step_revision_changed(self):
        beats = [_beat("b1", position=0, revision=3)]
        bad = PG.targets_still_current(beats, ["b1"], {"b1": 1})
        assert bad["ok"] is False and bad["code"] == "beat_changed"

    def test_remaining_order_and_missing(self):
        beats = [_beat("b1", position=0, state=S.CONTENT_ACCEPTED), _beat("b2", position=1),
                 _beat("b3", position=2)]
        assert PG.targets_still_current(beats, ["b2", "b3"], {"b2": 1, "b3": 1})["ok"] is True
        bad = PG.targets_still_current(beats, ["b3", "b2"], {"b2": 1, "b3": 1})
        assert bad["code"] == "progress_changed"
        missing = PG.targets_still_current(beats, ["b2", "b9"], {"b2": 1, "b9": 1})
        assert missing["code"] == "beat_changed"

    def test_empty_targets(self):
        assert PG.targets_still_current([], [], {})["code"] == "no_target"


# ============================================================
# 篇幅
# ============================================================

class TestBudget:
    def test_step_budget_shares_remaining_budget(self):
        # 整场 900，已写 300，剩 3 步：max(600, 360) = 600 → 每步 200
        assert PG.allocate_step_budget(900, 300, 3) == 200
        # 整场 300，空场，剩 3 步：max(300, 360) = 360 → 每步 120（不低于下限）
        assert PG.allocate_step_budget(300, 0, 3) == 120
        # 整场 900，已写 850，剩 2 步：max(50, 240) = 240 → 每步 120
        assert PG.allocate_step_budget(900, 850, 2) == 120
        assert PG.allocate_remaining_budget(900, 300, 3) == 600

    def test_explicit_target_wins(self):
        assert PG.resolve_scope_budget(PG.SCOPE_BEAT, scene_target=900, current_scene_chars=0,
                                       remaining_count=3, explicit_target_chars=500) == 500
        assert PG.resolve_scope_budget(PG.SCOPE_SCENE, scene_target=1200, current_scene_chars=0,
                                       remaining_count=1) == 1200
        assert PG.resolve_scope_budget(PG.SCOPE_SCENE, scene_target=None, current_scene_chars=0,
                                       remaining_count=1) == S.DEFAULT_TARGET_CHARS


# ============================================================
# 快照 / 进度可信度
# ============================================================

class TestSnapshot:
    def test_scope_snapshot_shape(self):
        targets = [_beat("b1", position=0, revision=2)]
        snap = PG.scope_snapshot(scope=PG.SCOPE_BEAT, targets=targets, apply_mode=PG.APPLY_APPEND_STEP,
                                 revision_kind="rewrite")
        assert snap == {
            "writing_scope": "beat", "target_beat_ids": ["b1"], "base_beat_revisions": {"b1": 2},
            "revision_kind": "rewrite", "apply_mode": "append_step",
        }

    def test_legacy_snapshot_is_scene(self):
        legacy = PG.scope_of_snapshot({"apply_mode": "replace"}, "tighten")
        assert legacy["scope"] == PG.SCOPE_SCENE and legacy["apply_mode"] == "replace"
        legacy_write = PG.scope_of_snapshot({"apply_mode": "write"}, "write")
        assert legacy_write["scope"] == PG.SCOPE_SCENE and legacy_write["apply_mode"] == "write"
        missing_mode = PG.scope_of_snapshot(None, "rewrite")
        assert missing_mode["scope"] == PG.SCOPE_SCENE and missing_mode["apply_mode"] == "replace"

    def test_progress_untrusted_only_when_accepted_without_text(self):
        assert PG.progress_untrusted(has_scene_text=False, accepted_count=1) is True
        assert PG.progress_untrusted(has_scene_text=True, accepted_count=1) is False
        assert PG.progress_untrusted(has_scene_text=False, accepted_count=0) is False
