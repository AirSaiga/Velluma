# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——当前场步骤进度与三种写作范围（纯函数，无 IO）。

设计 docs/design/story-canvas-scene-progression.md §5/§6/§8/§10：
- 步骤进度是作者的明确声明（write_step 采纳 / 亲笔确认 / 剩余采纳），不是文本归属
  算法；本模块只根据 approved 步骤的 content_state 推导「已完成前缀 / 当前步 / 剩余」；
- 写作范围三种：scene（整场 write）、beat（当前步 write_step）、remaining（剩余
  write_remaining）；服务端从真实步骤推导目标，不信任前端任意传入的 beat id；
- 篇幅分配按整场预算与已写字数计算，不允许每步都重新使用整场 900 字默认值；
- 候选快照的目标步骤在采纳时重新对拍（顺序 + revision + 进度未被别人推进）。

对拍：services/story_graph/test_progression.py。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import structure as S

# 写作范围（structure_snapshot.writing_scope / 候选 mode 的服务端推导口径）
SCOPE_SCENE = "scene"
SCOPE_BEAT = "beat"
SCOPE_REMAINING = "remaining"
WRITING_SCOPES = (SCOPE_SCENE, SCOPE_BEAT, SCOPE_REMAINING)

# 采纳范围（structure_snapshot.apply_mode）
APPLY_WRITE = "write"                       # 初次整场写：按前沿落点建场景块
APPLY_APPEND_STEP = "append_step"            # 当前步：追加到已有场景内文
APPLY_APPEND_REMAINING = "append_remaining"  # 剩余步：一次追加到已有场景内文
APPLY_REPLACE = "replace"                    # 旧整场修订：替换该场范围

# 单步预算下限（§8.2：remaining_budget = max(scene_target - current, 120 * count)）
MIN_STEP_BUDGET = 120

SCOPE_LABELS = {SCOPE_SCENE: "整场", SCOPE_BEAT: "当前步", SCOPE_REMAINING: "剩余步骤"}


# ============================================================
# 步骤序列推导
# ============================================================

def approved_beats(beats: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """approved 内部步骤（按阅读序；discarded/superseded 永不参与进度）。"""
    live = [b for b in beats if b.get("direction_state") == S.DIRECTION_APPROVED]
    return sorted(live, key=lambda b: (int(b.get("position") or 0), str(b.get("created_at") or ""), str(b.get("id"))))


def accepted_prefix(beats: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """已确认写入的连续前缀（中途有未确认就截止——进度语义是前缀，不是集合）。"""
    out: List[Dict[str, Any]] = []
    for b in approved_beats(beats):
        if b.get("content_state") != S.CONTENT_ACCEPTED:
            break
        out.append(b)
    return out


def has_step_progress(beats: Sequence[Dict[str, Any]]) -> bool:
    return bool(accepted_prefix(beats))


def current_beat(beats: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """第一个尚未 accepted 的 approved 步骤；全部完成 → None。"""
    for b in approved_beats(beats):
        if b.get("content_state") != S.CONTENT_ACCEPTED:
            return b
    return None


def remaining_beats(beats: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """从当前步起全部未写步骤（当前步算在剩余里：它还没有正文）。"""
    current = current_beat(beats)
    if current is None:
        return []
    ordered = approved_beats(beats)
    idx = ordered.index(current)
    return ordered[idx:]


def all_steps_done(beats: Sequence[Dict[str, Any]]) -> bool:
    ordered = approved_beats(beats)
    return bool(ordered) and all(b.get("content_state") == S.CONTENT_ACCEPTED for b in ordered)


def total_steps(beats: Sequence[Dict[str, Any]]) -> int:
    return len(approved_beats(beats))


def accepted_step_number(beats: Sequence[Dict[str, Any]]) -> int:
    """当前步的 1-based 序号（全部完成时 = 步骤总数 + 1）。"""
    prefix = accepted_prefix(beats)
    return len(prefix) + 1


# ============================================================
# 写作范围推导（服务端唯一权威；不信任前端传入的 beat id）
# ============================================================

def resolve_write_step(beats: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """write_step 的目标：approved 步骤里第一个尚未 accepted 的步骤。

    返回 {ok, target|None, code?, message?}；不越过未处理前缀自由选未来步。
    """
    ordered = approved_beats(beats)
    if not ordered:
        return {"ok": False, "target": None, "code": "no_beats",
                "message": "这一场还没有内部步骤：先让 AI 拆几步或自己加一步，再写当前步"}
    target = current_beat(beats)
    if target is None:
        return {"ok": False, "target": None, "code": "all_steps_done",
                "message": "这一场的步骤都写完了：请通读后认可这一场，或直接修改正文"}
    return {"ok": True, "target": target}


def resolve_write_remaining(beats: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """write_remaining 的目标：从当前步起的全部未写步骤（按顺序）。"""
    prefix = accepted_prefix(beats)
    if not prefix:
        return {"ok": False, "targets": [], "code": "no_accepted_step",
                "message": "这一场还没有已确认写完的步骤：先用「写这一步」或亲笔确认第一步"}
    targets = remaining_beats(beats)
    if not targets:
        return {"ok": False, "targets": [], "code": "all_steps_done",
                "message": "这一场的步骤都写完了：请通读后认可这一场"}
    return {"ok": True, "targets": targets}


def base_beat_revisions(targets: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    return {str(b.get("id")): int(b.get("revision") or 1) for b in targets if b.get("id")}


def target_ids(targets: Sequence[Dict[str, Any]]) -> List[str]:
    return [str(b.get("id")) for b in targets if b.get("id")]


def targets_still_current(
    beats: Sequence[Dict[str, Any]],
    snapshot_target_ids: Sequence[str],
    base_revisions: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """采纳前重验：目标步骤仍属于这一场、approved、顺序未变、revision 未变、
    进度没有被另一候选或亲笔确认推进。

    返回 {ok, code?, message?}；失败一律不改正文、不改步骤进度（调用方 409）。
    """
    wanted = [str(x) for x in snapshot_target_ids if str(x)]
    if not wanted:
        return {"ok": False, "code": "no_target", "message": "这份候选没有记录写作范围：请重新生成"}
    ordered = approved_beats(beats)
    by_id = {str(b.get("id")): b for b in ordered}
    missing = [bid for bid in wanted if bid not in by_id]
    if missing:
        return {"ok": False, "code": "beat_changed",
                "message": "目标步骤被删除或改了顺序：这份候选基于旧步骤，请重新生成"}
    revisions = {str(k): v for k, v in (base_revisions or {}).items()}
    for bid in wanted:
        if bid in revisions and int(revisions[bid]) != int(by_id[bid].get("revision") or 1):
            return {"ok": False, "code": "beat_changed",
                    "message": "目标步骤在候选生成后改过：这份候选基于旧步骤，请重新生成"}
    if len(wanted) == 1:
        current = current_beat(beats)
        if current is None or str(current.get("id")) != wanted[0]:
            return {"ok": False, "code": "progress_changed",
                    "message": "步骤进度在候选生成后变过：这份候选基于旧进度，请重新生成"}
        return {"ok": True}
    expected = [str(b.get("id")) for b in remaining_beats(beats)]
    if expected != wanted:
        return {"ok": False, "code": "progress_changed",
                "message": "剩余步骤在候选生成后变过：这份候选基于旧步骤，请重新生成"}
    return {"ok": True}


def step_targets(beats: Sequence[Dict[str, Any]], snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按快照里的 target_beat_ids 取当前步骤行（仅供采纳后写 accepted；先经 targets_still_current）。"""
    wanted = [str(x) for x in (snapshot.get("target_beat_ids") or []) if str(x)]
    by_id = {str(b.get("id")): b for b in approved_beats(beats)}
    return [by_id[bid] for bid in wanted if bid in by_id]


# ============================================================
# 篇幅分配（§8.2；显式 target_chars 始终优先，由调用方处理）
# ============================================================

def allocate_remaining_budget(scene_target: int, current_scene_chars: int, remaining_count: int) -> int:
    """剩余范围预算：max(整场预算 - 本场已写字数, 120 * 剩余步数)。"""
    count = max(1, int(remaining_count or 1))
    target = max(0, int(scene_target or S.DEFAULT_TARGET_CHARS))
    current = max(0, int(current_scene_chars or 0))
    return max(target - current, MIN_STEP_BUDGET * count)


def allocate_step_budget(scene_target: int, current_scene_chars: int, remaining_count: int) -> int:
    """单步预算：剩余预算除以剩余步数（不允许每步都重新使用整场默认预算）。"""
    count = max(1, int(remaining_count or 1))
    return max(MIN_STEP_BUDGET, int(round(allocate_remaining_budget(scene_target, current_scene_chars, count) / count)))


def resolve_scope_budget(
    scope: str,
    *,
    scene_target: Optional[int],
    current_scene_chars: int,
    remaining_count: int,
    explicit_target_chars: Optional[int] = None,
) -> int:
    """本次写作的篇幅：显式 target_chars 优先；否则按范围分配。"""
    if explicit_target_chars:
        return int(explicit_target_chars)
    target = int(scene_target or S.DEFAULT_TARGET_CHARS)
    if scope == SCOPE_BEAT:
        return allocate_step_budget(target, current_scene_chars, remaining_count)
    if scope == SCOPE_REMAINING:
        return allocate_remaining_budget(target, current_scene_chars, remaining_count)
    return target


# ============================================================
# 进度可信度（正文丢失 / 清空 → 阻断后续生成，等作者显式修复）
# ============================================================

def progress_untrusted(*, has_scene_text: bool, accepted_count: int) -> bool:
    """有已确认步骤但找不到唯一非空场景块 = 进度不可信（不自动清进度）。"""
    return int(accepted_count or 0) > 0 and not has_scene_text


PROGRESS_UNTRUSTED_MESSAGE = (
    "正文与步骤进度需要重新确认：这一场标了已写的步骤，但正文里找不到这一场唯一且非空的场景块。"
    "请先找回正文，或用「重新核对步骤进度」把未完成进度重置到第一步。"
)


# ============================================================
# 候选快照
# ============================================================

def scope_snapshot(
    *,
    scope: str,
    targets: Sequence[Dict[str, Any]],
    apply_mode: str,
    revision_kind: Optional[str] = None,
) -> Dict[str, Any]:
    """候选 structure_snapshot 的范围字段（旧候选没有这些键 → 一律按整场解释）。"""
    return {
        "writing_scope": scope if scope in WRITING_SCOPES else SCOPE_SCENE,
        "target_beat_ids": target_ids(targets),
        "base_beat_revisions": base_beat_revisions(targets),
        "revision_kind": revision_kind,
        "apply_mode": apply_mode,
    }


def scope_of_snapshot(snapshot: Optional[Dict[str, Any]], mode: str = "") -> Dict[str, Any]:
    """读候选快照的写作范围；**旧候选（无 writing_scope）按整场解释**。

    返回 {scope, target_beat_ids, base_beat_revisions, apply_mode, revision_kind}。
    """
    snap = snapshot if isinstance(snapshot, dict) else {}
    scope = str(snap.get("writing_scope") or "")
    if scope not in WRITING_SCOPES:
        # 旧候选：write/rewrite 等按整场；apply_mode 也按旧语义兜底
        scope = SCOPE_SCENE
    apply_mode = str(snap.get("apply_mode") or "")
    if apply_mode not in (APPLY_WRITE, APPLY_APPEND_STEP, APPLY_APPEND_REMAINING, APPLY_REPLACE):
        apply_mode = APPLY_WRITE if mode == "write" else APPLY_REPLACE
    return {
        "scope": scope,
        "target_beat_ids": [str(x) for x in (snap.get("target_beat_ids") or []) if str(x)],
        "base_beat_revisions": {str(k): int(v) for k, v in (snap.get("base_beat_revisions") or {}).items()
                                if str(k) and isinstance(v, (int, float))},
        "apply_mode": apply_mode,
        "revision_kind": snap.get("revision_kind"),
    }


def is_scoped_append(apply_mode: str) -> bool:
    return apply_mode in (APPLY_APPEND_STEP, APPLY_APPEND_REMAINING)


# ============================================================
# 作者语言（服务端提示复用；前端另有 engine/progression.ts 展示口径）
# ============================================================

def scope_label(scope: str) -> str:
    return SCOPE_LABELS.get(scope, "整场")


def next_step_hint(beats: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    """(当前步序号, 总步数)；全部完成时序号 = 总步数 + 1。"""
    return accepted_step_number(beats), total_steps(beats)
