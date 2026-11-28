# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""图结构纯函数对拍（设计 04 §2.4 / §3.1「图结构」）：正式路径要求边与两端
均 approved；proposed 节点/边不进路径；自指/成环/多起点歧义只报告；创作前沿
与「改前文→后场需复核」清单；字段清洗不编造。"""
from backend.services.story_graph import structure as S


def _n(nid, *, kind="scene", direction="approved", chapter="c1", position=0, content="empty"):
    return {
        "id": nid, "kind": kind, "direction_state": direction, "chapter_id": chapter,
        "position": position, "content_state": content, "created_at": "2026-11-27T00:00:00",
    }


def _e(src, dst, *, kind="sequence", direction="approved"):
    return {"id": f"{src}->{dst}", "source_node_id": src, "target_node_id": dst,
            "kind": kind, "direction_state": direction}


class TestFormalPath:
    def test_requires_both_nodes_and_edge_approved(self):
        nodes = [_n("a"), _n("b")]
        assert S.chapter_path(nodes, [_e("a", "b")], "c1")["order"] == ["a", "b"]
        # 边未批准
        assert S.chapter_path(nodes, [_e("a", "b", direction="proposed")], "c1")["order"] == ["a", "b"]
        # 只批准边、端点仍是建议 → b 不进路径
        nodes_b_proposed = [_n("a"), _n("b", direction="proposed")]
        assert S.chapter_path(nodes_b_proposed, [_e("a", "b")], "c1")["order"] == ["a"]

    def test_candidate_branch_not_in_path(self):
        nodes = [_n("a"), _n("b"), _n("c", direction="proposed", position=2)]
        edges = [_e("a", "b"), _e("a", "c", direction="proposed")]
        res = S.chapter_path(nodes, edges, "c1")
        assert res["order"] == ["a", "b"] and res["ambiguous"] is False

    def test_unlinked_heads_reported_as_ambiguity(self):
        nodes = [_n("a"), _n("b")]
        res = S.chapter_path(nodes, [], "c1")
        assert res["order"] == ["a", "b"] and res["ambiguous"] is True
        assert res["ambiguities"] == [["a", "b"]]

    def test_branch_after_approval_is_ambiguity(self):
        nodes = [_n("a"), _n("b", position=1), _n("c", position=2)]
        res = S.chapter_path(nodes, [_e("a", "b"), _e("a", "c")], "c1")
        assert set(res["order"]) == {"a", "b", "c"} and res["ambiguous"] is True

    def test_cycle_excluded_and_reported(self):
        nodes = [_n("a"), _n("b")]
        res = S.chapter_path(nodes, [_e("a", "b"), _e("b", "a")], "c1")
        assert res["order"] == [] and set(res["cycle"]) == {"a", "b"}
        assert S.find_cycle([_e("a", "b"), _e("b", "a")]) == ["a", "b", "a"]
        assert S.find_cycle([_e("a", "b")]) == []
        assert S.find_cycle([_e("a", "b"), _e("b", "a")], kinds=("reference",)) == []

    def test_chapter_scoping_and_book_order(self):
        nodes = [_n("c1a", chapter="c1"), _n("c2a", chapter="c2"), _n("c2b", chapter="c2", position=1)]
        edges = [_e("c1a", "c2a"), _e("c2a", "c2b")]
        res = S.formal_paths(nodes, edges, [("c1", 1), ("c2", 2)])
        assert res["order"] == ["c1a", "c2a", "c2b"]
        assert res["by_chapter"]["c2"]["order"] == ["c2a", "c2b"]
        assert res["ambiguous"] is False

    def test_beats_and_parallel_edges_do_not_enter_sequence(self):
        nodes = [_n("a"), _n("beat", kind="beat"), _n("b", position=1)]
        res = S.chapter_path(nodes, [_e("a", "b", kind="parallel")], "c1")
        assert res["order"] == ["a", "b"]


class TestFrontier:
    def test_frontier_is_first_unwritten(self):
        nm = {n["id"]: n for n in [_n("a", content="accepted"), _n("b"), _n("c", position=1)]}
        assert S.frontier_of(["a", "b", "c"], nm) == "b"
        assert S.is_chapter_frontier("b", ["a", "b", "c"], nm) is True
        assert S.is_chapter_frontier("c", ["a", "b", "c"], nm) is False

    def test_all_written_frontier_is_tail(self):
        nm = {n["id"]: n for n in [_n("a", content="accepted"), _n("b", content="accepted", position=1)]}
        assert S.frontier_of(["a", "b"], nm) == "b"

    def test_needs_review_blocks_frontier(self):
        nm = {n["id"]: n for n in [_n("a", content="needs_review"), _n("b", position=1)]}
        assert S.frontier_of(["a", "b"], nm) == "b"
        assert S.is_chapter_frontier("b", ["a", "b"], nm) is False

    def test_downstream_written(self):
        nm = {n["id"]: n for n in [_n("a", content="accepted"), _n("b", content="accepted", position=1), _n("c", position=2)]}
        assert S.downstream_written("a", ["a", "b", "c"], nm) == ["b"]
        assert S.downstream_written("zzz", ["a"], nm) == []


class TestCleaning:
    def test_participants_and_visual(self):
        assert S.clean_participants(["林尘：把伞偏过去", {"name": "旧友"}]) == [
            {"name": "林尘", "action": "把伞偏过去"}, {"name": "旧友"},
        ]
        assert S.clean_visual({"location": "  ", "focus": "手指停在记号上"}) == {"focus": "手指停在记号上"}
        assert S.clean_visual({}) is None and S.clean_visual("x") == {"visible_action": "x"}

    def test_target_chars_clamped(self):
        assert S.clean_target_chars(None) is None  # 自动（22 文档 P1-6：不用 0 冒充空白，也不存成默认数）
        assert S.clean_target_chars(0) is None and S.clean_target_chars('') is None
        assert S.clean_target_chars(5) == S.MIN_TARGET_CHARS
        assert S.clean_target_chars(99999) == S.MAX_TARGET_CHARS

    def test_direction_and_beat_kind(self):
        assert S.clean_direction("APPROVED") == "approved"
        assert S.clean_direction("weird", default="discarded") == "discarded"
        assert S.clean_beat_kind("reaction") == "reaction" and S.clean_beat_kind("nope") == "plot"

    def test_ordered_beats_excludes_discarded(self):
        beats = [
            {"id": "b1", "position": 1, "direction_state": "approved"},
            {"id": "b2", "position": 0, "direction_state": "proposed"},
            {"id": "b3", "position": 0, "direction_state": "discarded"},
        ]
        assert [b["id"] for b in S.ordered_beats(beats)] == ["b2", "b1"]

    def test_fingerprint_stable(self):
        assert S.structure_fingerprint({"a": 1, "b": [1, 2]}) == S.structure_fingerprint({"b": [1, 2], "a": 1})
        assert S.structure_fingerprint({"a": 1}) != S.structure_fingerprint({"a": 2})

    def test_labels(self):
        assert S.content_state_label("needs_review") == "需复核"
        assert S.direction_label("proposed") == "建议"
