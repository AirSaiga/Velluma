# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——当前场正文候选（write / tighten / expand / rewrite）与写后对账。

流程（设计 03 §5.5–5.9、§6；04 §3.1「候选与采纳」）：
- 每次模型任务只产生一个当前场候选；候选/请求 ID 在模型调用前分配并持久化为
  generating（request_id 同时用于双击与网络重试幂等）；
- 生成、重新生成、取消、放弃均不改 Chapter；候选文字与作者候选草稿物理隔离；
- 写完候选立即做「写后对账」（reasoning，带原文证据的提示）；对账失败明确
  降级为「新增变化未检查」，不伪报无偏离；
- apply 只接受 pending，重验 base_node_revision / base_graph_revision /
  base_content_hash 与场景归属：初次采纳要求标识尚不存在且节点处于创作前沿
  （后面没有已写场景 → 末尾追加；中间位置 → 插在前一个已写场景之后，不退化
  为末尾追加），修订采纳要求已有唯一标识并只替换该场范围；原子更新
  Chapter.content_text/draft_text（UPDATE … WHERE content_text = 原值）、
  候选状态与节点 accepted 同一事务；
- cancel 只取消 generating：服务端尽力中止上游调用；晚到完成不得自动上屏、
  不得改 Chapter、不得回到 pending；应用重启把遗留 generating 标 interrupted；
- 质量：空输出/截断不形成假候选；超预算 1.6 倍压缩重试一次、仍超则句界截断
  至 ≤1.5 倍；复用残句扫描与 ghost_guard（秘密/死者/禁词）作提示。

对拍：services/story_graph/test_candidates.py。
"""
from __future__ import annotations

import asyncio
import time
import html as _html
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select, update as _sa_update

from backend.models import Chapter, StoryGraph, StoryNode, StoryTextCandidate
from backend.services.llm.client import call_llm_with_usage
from backend.services.observability.run_recorder import RunRecorder
from backend.services.observability.run_trace import clear_trace, create_trace, trace_event
from backend.services.utils.html_text import html_to_plain
from backend.services.utils.json_safe import parse_json_safe
from backend.services.validation.ghost_guard import check_ghost_text
from backend.services.workflows.short_story.runner import _clean_scene_text
from backend.services.workflows.short_story.service import flush_recorder, result_ok
from backend.services.workflows.short_story.state import content_hash, scene_text_to_html
from backend.services.workflows.sentence_integrity import scan_sentence_defects

from . import graph_service as G
from . import progression as PG
from . import prompts as P
from . import scene_blocks as SB
from . import structure as S
from .graph_context import build_scene_task, chapter_tail_plain, scene_text_plain

logger = logging.getLogger("backend.services.story_graph")

MODES = ("write", "write_step", "write_remaining", "tighten", "expand", "rewrite")
SCOPED_WRITE_MODES = ("write_step", "write_remaining")
STATUS_GENERATING = "generating"
STATUS_PENDING = "pending"
STATUS_FAILED = "failed"
STATUS_INTERRUPTED = "interrupted"
STATUS_CANCELLED = "cancelled"
STATUS_APPLIED = "applied"
STATUS_DISCARDED = "discarded"
ACTIVE_STATUSES = (STATUS_GENERATING, STATUS_PENDING)
MODE_LABELS = {
    "write": "写这一场", "write_step": "写这一步", "write_remaining": "写完剩余步骤",
    "tighten": "收紧", "expand": "放慢", "rewrite": "重写",
}

# 字数闸门（与 adaptive 字数硬闸门同口径：超 1.6 倍压缩重试、1.5 倍句界截断上限）
COMPRESS_RATIO = 1.6
TRUNCATE_RATIO = 1.5
MICRO_LENS_CHARS = 60
INSTRUCTION_MAX = 500
MIN_TOKENS = 2000
MAX_TOKENS = 8192

# 进程内在飞任务登记（cancel 尽力中止；lifespan 关闭时统一取消）
_TASKS: Dict[str, asyncio.Task] = {}

_HINT_LABELS = {
    "dead_speak": "死者开口？", "canon_leak": "真相穿帮？", "secret_leak": "秘密穿帮？", "cliche_hit": "禁词命中",
    "out_of_scene": "不在场", "location_jump": "地点跳变", "beat_rush": "抢拍", "cast_roll_call": "名单演出",
    "mind_leak": "心理穿帮", "belief_leak": "认知穿帮",
}


def trace_run_id(graph: StoryGraph) -> str:
    return f"story_graph_{graph.id}"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _plain(inner_html: str) -> str:
    return _html.unescape(html_to_plain(SB.strip_scene_markers(inner_html)))


# ============================================================
# 查询
# ============================================================

def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


async def get_candidate(db, candidate_id: str) -> Optional[StoryTextCandidate]:
    if not _is_uuid(candidate_id):
        return None
    return await db.get(StoryTextCandidate, uuid.UUID(str(candidate_id)))


async def find_by_request(db, graph_id: str, request_id: str) -> Optional[StoryTextCandidate]:
    return (await db.execute(
        select(StoryTextCandidate).where(StoryTextCandidate.graph_id == graph_id,
                                         StoryTextCandidate.request_id == request_id)
    )).scalar_one_or_none()


async def _latest_candidate(db, node: StoryNode, statuses: Tuple[str, ...]) -> Optional[StoryTextCandidate]:
    return (await db.execute(
        select(StoryTextCandidate)
        .where(StoryTextCandidate.node_id == node.id, StoryTextCandidate.status.in_(list(statuses)))
        .order_by(StoryTextCandidate.created_at.desc()).limit(1)
    )).scalars().first()


def active_candidate(candidates: List[Dict[str, Any]], node_id: str) -> Optional[Dict[str, Any]]:
    """某场当前活跃候选（generating / pending；取最新一条）。"""
    hits = [c for c in candidates if c.get("node_id") == node_id and c.get("status") in ACTIVE_STATUSES]
    return hits[0] if hits else None


def effective_html(cand: StoryTextCandidate) -> str:
    return cand.author_edited_html or cand.candidate_html or ""


# ============================================================
# 前置校验（创建与采纳共用）
# ============================================================

async def _load_scene(db, graph: StoryGraph, node_id: str) -> StoryNode:
    if not _is_uuid(node_id):
        raise G.GraphError("node_id 无效", 422)
    node = await db.get(StoryNode, uuid.UUID(str(node_id)))
    if node is None or str(node.graph_id) != str(graph.id):
        raise G.GraphError("节点不存在或不属于这张图", 404)
    if node.kind != S.KIND_SCENE:
        raise G.GraphError("只有作品层场景可以写正文", 422)
    if node.direction_state != S.DIRECTION_APPROVED:
        raise G.GraphError("这一场还是建议、尚未确认方向：先确认方向，AI 才会写", 409, code="not_approved")
    if not node.chapter_id:
        raise G.GraphError("这一场没有归属章节，不能写正文", 409)
    if node.content_state == S.CONTENT_NEEDS_REVIEW:
        raise G.GraphError("这一场需要复核：先处理（重写、认可或「已知并继续」），再让它写或修订", 409, code="needs_review")
    return node


async def _chapter_of(db, graph: StoryGraph, node: StoryNode) -> Chapter:
    chapter = await db.get(Chapter, node.chapter_id)
    if chapter is None or str(chapter.book_id) != str(graph.book_id):
        raise G.GraphError("章节不存在或不属于这本书", 404)
    return chapter


async def _path_state(db, graph: StoryGraph, node: StoryNode, chapter: Chapter) -> Dict[str, Any]:
    nodes = [S.node_dict(n) for n in await G.load_nodes(db, str(graph.id))]
    edges = [S.edge_dict(e) for e in await G.load_edges(db, str(graph.id))]
    res = S.chapter_path(nodes, edges, str(chapter.id))
    if res["ambiguous"]:
        raise G.GraphError("这一章的场景顺序还不明确（多个起点或成环）：先在画布上「明确先后」，再写正文", 409, code="ambiguous_order")
    if str(node.id) not in res["order"]:
        raise G.GraphError("这一场还没有接进正式路径：用「选定这个方向」把它接到前一场之后", 409, code="not_in_path")
    return {"order": res["order"], "node_map": {n["id"]: n for n in nodes}, "nodes": nodes, "edges": edges}


def _require_frontier(node: StoryNode, order: List[str], node_map: Dict[str, Any]) -> None:
    if not S.is_chapter_frontier(str(node.id), order, node_map):
        raise G.GraphError("前面的场景还没有写或需要复核：按顺序先处理它们，再写这一场", 409, code="not_frontier")


def _max_tokens(target: int) -> int:
    return min(MAX_TOKENS, max(MIN_TOKENS, int(target) * 3))


def _truncate_at_sentence(text: str, limit: int) -> str:
    """句界截断（≤limit；找不到句界则硬截）。"""
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind(x) for x in ("。", "！", "？", "…", "”", "\n"))
    return window[: cut + 1].rstrip() if cut >= int(limit * 0.5) else window.rstrip()


def _length_gate(text: str, target: int) -> Tuple[str, Optional[str]]:
    """字数硬闸门：超 1.6 倍 → 'compress'（调用方压缩重试）；超 1.5 倍 → 句界截断。微镜头免压缩。"""
    if target <= MICRO_LENS_CHARS:
        return text, None
    n = len(re.sub(r"\s+", "", text))
    if n > target * COMPRESS_RATIO:
        return text, "compress"
    if n > target * TRUNCATE_RATIO:
        return _truncate_at_sentence(text, int(target * TRUNCATE_RATIO)), None
    return text, None


# ============================================================
# 内部展开落库
# ============================================================

async def _approved_beats(db, node: StoryNode) -> List[StoryNode]:
    rows = await G._children(db, node.id)
    live = [r for r in rows if r.direction_state == S.DIRECTION_APPROVED]
    return sorted(live, key=lambda r: (int(r.position or 0), str(r.created_at), str(r.id)))


def _beat_field_values(raw: Dict[str, Any]) -> Dict[str, Any]:
    """步骤内容字段的清洗口径（_upsert_beats 与 accepted 前缀锁定共用）。"""
    return {
        "beat_kind": S.clean_beat_kind(raw.get("beat_kind") or raw.get("kind")),
        "title": S.clean_text(raw.get("title"), 300),
        "summary": S.clean_text(raw.get("summary"), 2000),
        "change": S.clean_text(raw.get("change"), 2000) or None,
        "participants": S.clean_participants(raw.get("participants")),
        "preserve": S.clean_str_list(raw.get("preserve")),
        "visual": S.clean_visual(raw.get("visual")),
    }


def _apply_beat_field_values(row: StoryNode, values: Dict[str, Any]) -> None:
    row.beat_kind = values["beat_kind"]
    row.title = values["title"] or "步骤"
    row.summary = values["summary"]
    row.change = values["change"]
    row.participants = values["participants"]
    row.preserve = values["preserve"]
    row.visual = values["visual"]


def _accepted_beat_unchanged(row: StoryNode, raw: Dict[str, Any]) -> bool:
    values = _beat_field_values(raw)
    for key, value in values.items():
        if key == "title":
            value = value or "步骤"
        if not G._same_value(getattr(row, key, None), value):
            return False
    return True


async def _upsert_beats(db, graph: StoryGraph, node: StoryNode, beats: List[Dict[str, Any]]) -> List[StoryNode]:
    """作者确认的内部展开落为 approved 内部节点：带 id 的更新、不带的新建、
    未出现的既有活跃内部节点置 discarded（作者明确删掉的步骤不保留）。

    已完成前缀保护（设计 §3.3 / §9.4）：accepted 步骤必须原样保留在序列最前，
    不能被普通编辑、删除或 AI 重新拆分覆盖；服务端拒绝改它们的任何内容字段。
    """
    existing_rows = await G._children(db, node.id)
    existing = {str(r.id): r for r in existing_rows}
    live = [r for r in existing_rows if r.direction_state in (S.DIRECTION_APPROVED, S.DIRECTION_PROPOSED)]
    accepted = sorted(
        [r for r in live if r.direction_state == S.DIRECTION_APPROVED and r.content_state == S.CONTENT_ACCEPTED],
        key=lambda r: (int(r.position or 0), str(r.created_at), str(r.id)),
    )
    accepted_ids = {str(r.id) for r in accepted}
    raws: List[Tuple[Dict[str, Any], Optional[StoryNode]]] = []
    for raw in beats:
        if not isinstance(raw, dict):
            raise G.GraphError("beats 每一项必须是对象", 422)
        bid = str(raw.get("id") or "")
        row = existing.get(bid) if bid else None
        if bid and row is None:
            raise G.GraphError(f"内部节点 {bid} 不属于这一场", 404)
        raws.append((raw, row))
    for raw, row in raws:
        if row is None or str(row.id) not in accepted_ids:
            continue
        if not _accepted_beat_unchanged(row, raw):
            raise G.GraphError(
                "这一步已经写入进度，不能再改：可以修改后续步骤，或在正文里直接修改",
                409, code="accepted_beat_locked",
            )
    # 已确认前缀原样保留在最前（即使本次重拆没有带回它们）；其余按作者给的顺序
    payload = [(raw, row) for raw, row in raws if row is None or str(row.id) not in accepted_ids]
    out: List[StoryNode] = []
    for i, row in enumerate(accepted):
        row.position = i
        out.append(row)
    for j, (raw, row) in enumerate(payload, start=len(accepted)):
        if row is None:
            row = StoryNode(book_id=graph.book_id, graph_id=graph.id, chapter_id=node.chapter_id, parent_id=node.id,
                            kind=S.KIND_BEAT, content_state=S.CONTENT_EMPTY, revision=1,
                            origin=S.ORIGIN_AI if raw.get("origin") == S.ORIGIN_AI else S.ORIGIN_AUTHOR)
            db.add(row)
        _apply_beat_field_values(row, _beat_field_values(raw))
        row.title = row.title or f"步骤 {j + 1}"
        row.direction_state = S.DIRECTION_APPROVED
        row.position = j
        row.revision = int(row.revision or 1) + 1
        out.append(row)
    await db.flush()
    seen = {str(r.id) for r in out}
    for rid, row in existing.items():
        if rid not in seen and row.direction_state in (S.DIRECTION_APPROVED, S.DIRECTION_PROPOSED):
            row.direction_state = S.DIRECTION_DISCARDED
    return out


# ============================================================
# 创建候选
# ============================================================

async def create_candidate(
    db, graph: StoryGraph, node_id: str, *, mode: str, instruction: str = "", request_id: str = "",
    beats: Optional[List[Dict[str, Any]]] = None, target_chars: Optional[int] = None,
) -> Dict[str, Any]:
    if mode not in MODES:
        raise G.GraphError("mode 只能是 write / write_step / write_remaining / tighten / expand / rewrite", 422)
    if not (request_id or "").strip():
        raise G.GraphError("request_id 必填（幂等键：双击与网络重试不重复烧模型）", 422)
    instruction = (instruction or "").strip()[:INSTRUCTION_MAX]
    cand: StoryTextCandidate
    async with G.graph_lock(str(graph.id)):
        await db.refresh(graph)
        existing = await find_by_request(db, str(graph.id), request_id)
        if existing is not None:
            return G.candidate_dict(existing)
        node = await _load_scene(db, graph, node_id)
        chapter = await _chapter_of(db, graph, node)
        path = await _path_state(db, graph, node, chapter)
        scope = PG.SCOPE_SCENE
        apply_mode = PG.APPLY_REPLACE
        revision_kind: Optional[str] = None
        current_plain = ""
        style_reuse: Optional[Dict[str, Any]] = None
        target_rows: List[StoryNode] = []
        scene_plain, ownership = scene_text_plain(chapter.content_text or "", str(node.id))
        has_scene_text = ownership == "ok" and bool((scene_plain or "").strip())
        scene_chars = 0
        if ownership == "ok":
            block, _st = SB.unique_block(chapter.content_text or "", str(node.id))
            scene_chars = SB.visible_chars(SB.scene_inner(chapter.content_text or "", block)) if block else 0
        active = await _latest_candidate(db, node, ACTIVE_STATUSES)
        pending = active if (active is not None and active.status == STATUS_PENDING) else None
        beat_rows = await _approved_beats(db, node)
        beat_dicts = [S.node_dict(b) for b in beat_rows]
        accepted_count = len(PG.accepted_prefix(beat_dicts))

        # ---- 范围前置校验（旧 write/tighten/expand/rewrite 行为不变）----
        if mode == "write":
            if node.content_state in S.WRITTEN_STATES:
                raise G.GraphError("这一场已经有正文了：要改它请用「重写」「收紧」或「放慢」", 409, code="has_text")
            _require_frontier(node, path["order"], path["node_map"])
            if active is not None and PG.scope_of_snapshot(active.structure_snapshot, active.mode)["scope"] != PG.SCOPE_SCENE:
                raise G.GraphError(
                    "这一场有一份没处理的单步草稿：先取消、放弃或把它收进正文，再写完整场",
                    409, code="active_candidate",
                )
            apply_mode = PG.APPLY_WRITE
        elif mode == "write_step":
            if node.content_state == S.CONTENT_ACCEPTED:
                raise G.GraphError("这一场已经认可了：要改它请在正文里直接修改，或明确重写", 409, code="scene_accepted")
            if active is not None:
                raise G.GraphError(
                    "这一场有一份还没处理的候选：先取消、放弃或把它收进正文，再写当前步",
                    409, code="active_candidate",
                )
            if PG.progress_untrusted(has_scene_text=has_scene_text, accepted_count=accepted_count):
                raise G.GraphError(PG.PROGRESS_UNTRUSTED_MESSAGE, 409, code="progress_untrusted")
            if not has_scene_text:
                _require_frontier(node, path["order"], path["node_map"])
            scope, apply_mode = PG.SCOPE_BEAT, PG.APPLY_APPEND_STEP
        elif mode == "write_remaining":
            if node.content_state == S.CONTENT_ACCEPTED:
                raise G.GraphError("这一场已经认可了：要改它请在正文里直接修改，或明确重写", 409, code="scene_accepted")
            if active is not None:
                raise G.GraphError(
                    "这一场有一份还没处理的候选：先取消、放弃或把它收进正文，再写剩余步骤",
                    409, code="active_candidate",
                )
            if not PG.accepted_prefix(beat_dicts):
                res = PG.resolve_write_remaining(beat_dicts)
                raise G.GraphError(res["message"], 409, code=res["code"])
            if node.content_state != S.CONTENT_DRAFT:
                raise G.GraphError("只有「已写了部分步骤、这一场仍是草稿」时才能写完剩余步骤", 409, code="not_partial")
            if PG.progress_untrusted(has_scene_text=has_scene_text, accepted_count=accepted_count):
                raise G.GraphError(PG.PROGRESS_UNTRUSTED_MESSAGE, 409, code="progress_untrusted")
            if not has_scene_text:
                raise G.GraphError(PG.PROGRESS_UNTRUSTED_MESSAGE, 409, code="progress_untrusted")
            scope, apply_mode = PG.SCOPE_REMAINING, PG.APPLY_APPEND_REMAINING
        else:
            if pending is not None:
                # 在待处理候选上再修订：当前文字 = 候选（含作者手编）；整场候选沿用初次写落点
                current_plain = _plain(effective_html(pending))
                pscope = PG.scope_of_snapshot(pending.structure_snapshot, pending.mode)
                if pscope["scope"] in (PG.SCOPE_BEAT, PG.SCOPE_REMAINING):
                    # §7.3 修订继承原候选的写作范围：只追加一次，不替换本场已写前缀
                    scope = pscope["scope"]
                    apply_mode = pscope["apply_mode"]
                    revision_kind = mode
                    wanted = set(pscope["target_beat_ids"])
                    target_rows = [b for b in beat_rows if str(b.id) in wanted]
                    if len(target_rows) != len(wanted):
                        raise G.GraphError("这份单步草稿的目标步骤已被删除或改动：请放弃它后重新写当前步",
                                           409, code="beat_changed")
                else:
                    apply_mode = "write" if ownership != "ok" else "replace"
                style_reuse = pending.style_snapshot if isinstance(pending.style_snapshot, dict) else None
            elif ownership == "ok":
                current_plain = scene_plain or ""
                apply_mode = "replace"
            else:
                raise G.GraphError("这一场还没有正文（或正文归属失效），不能做局部修订", 409, code="no_text")
            if pending is None and accepted_count:
                # 已采纳步骤没有稳定的正文范围（本期不做按 beat 重写）；不许用整场替换覆盖前缀
                raise G.GraphError(
                    "这一场已有按步骤写入的正文：本期不按步骤重写已采纳步骤。"
                    "可以直接在右侧正文里修改，或放弃单步草稿后重新生成；不会用整场重写覆盖已写前缀",
                    409, code="beat_rewrite_unsupported",
                )

        # 作者确认的内部展开：upsert 为 approved 内部节点（图结构变化 → 递增 revision）
        if beats is not None:
            if not isinstance(beats, list):
                raise G.GraphError("beats 必须是数组", 422)
            if pending is not None and PG.scope_of_snapshot(pending.structure_snapshot, pending.mode)["scope"] in (
                    PG.SCOPE_BEAT, PG.SCOPE_REMAINING):
                raise G.GraphError(
                    "这一场有一份单步草稿还没处理：先把它收进正文或放弃，再改步骤",
                    409, code="active_candidate",
                )
            beat_rows = await _upsert_beats(db, graph, node, beats)
            graph.revision = int(graph.revision or 1) + 1
            await db.flush()
            path = await _path_state(db, graph, node, chapter)
            beat_dicts = [S.node_dict(b) for b in beat_rows]
        if mode == "write":
            _require_frontier(node, path["order"], path["node_map"])
        # ---- 服务端推导当前目标步骤（不信任前端任意传入的 beat id）----
        if mode == "write_step":
            res = PG.resolve_write_step(beat_dicts)
            if not res["ok"]:
                raise G.GraphError(res["message"], 409, code=res["code"])
            target_rows = [b for b in beat_rows if str(b.id) == str(res["target"]["id"])]
            if not target_rows:
                raise G.GraphError("当前步骤已变化：请刷新后再写这一步", 409, code="beat_changed")
        elif mode == "write_remaining":
            res = PG.resolve_write_remaining(beat_dicts)
            if not res["ok"]:
                raise G.GraphError(res["message"], 409, code=res["code"])
            wanted = [str(x["id"]) for x in res["targets"]]
            target_rows = [b for b in beat_rows if str(b.id) in set(wanted)]
            target_rows.sort(key=lambda b: wanted.index(str(b.id)))
        elif scope in (PG.SCOPE_BEAT, PG.SCOPE_REMAINING):
            # 修订继承旧候选的步骤范围：按快照顺序取当前行（apply 时再逐项重验 revision）
            wanted = [str(x) for x in PG.scope_of_snapshot(pending.structure_snapshot if pending else None)["target_beat_ids"]]
            if not wanted:
                raise G.GraphError("这份单步草稿没有记录目标步骤：请放弃它后重新写当前步", 409, code="beat_changed")
            by_id = {str(b.id): b for b in beat_rows}
            target_rows = [by_id[x] for x in wanted if x in by_id]
            if len(target_rows) != len(wanted):
                raise G.GraphError("这份单步草稿的目标步骤已被删除：请放弃它后重新写当前步", 409, code="beat_changed")

        # ---- 篇幅：显式 target_chars 优先；否则按整场预算与剩余步骤分配（§8.2）----
        rem_count = 1
        if scope == PG.SCOPE_BEAT:
            rem_count = max(1, len(PG.remaining_beats(beat_dicts)))
        elif scope == PG.SCOPE_REMAINING:
            rem_count = max(1, len(target_rows))
        resolved_budget = PG.resolve_scope_budget(
            scope, scene_target=node.target_chars, current_scene_chars=scene_chars,
            remaining_count=rem_count, explicit_target_chars=target_chars,
        )

        if style_reuse is None and mode not in ("write", "write_step", "write_remaining"):
            prev = await _latest_candidate(db, node, (STATUS_APPLIED, STATUS_DISCARDED, STATUS_FAILED, STATUS_CANCELLED))
            style_reuse = prev.style_snapshot if prev is not None and isinstance(prev.style_snapshot, dict) else None
        chapters = await G.load_chapters(db, str(graph.book_id))
        completed_rows = []
        upcoming_rows = []
        target_ids = {str(b.id) for b in target_rows}
        if scope in (PG.SCOPE_BEAT, PG.SCOPE_REMAINING):
            ordered = PG.approved_beats(beat_dicts)
            first_target = next((i for i, b in enumerate(ordered) if str(b.get("id")) in target_ids), 0)
            completed_rows = ordered[:first_target]
            upcoming_rows = [b for b in ordered[first_target:] if str(b.get("id")) not in target_ids]
        step_number, step_total = PG.next_step_hint(beat_dicts)
        if scope == PG.SCOPE_BEAT and target_rows:
            # 修订单步草稿时标题也要带真实步号（模型据此知道只写哪一步，不靠猜）
            ordered_ids = [str(b.get("id")) for b in PG.approved_beats(beat_dicts)]
            target_beat_id = str(target_rows[0].id)
            if target_beat_id in ordered_ids:
                step_number = ordered_ids.index(target_beat_id) + 1
        try:
            task = await build_scene_task(
                db, mode=mode, premise=graph.premise or "", chapter=chapter, node=S.node_dict(node),
                nodes=path["nodes"], edges=path["edges"], beats=[S.node_dict(b) for b in target_rows],
                chapters=chapters, instruction=instruction, style_snapshot=style_reuse,
                current_text_override=current_plain or None,
                writing_scope=scope,
                completed_beat_titles=[str(b.get("title") or "") for b in completed_rows],
                upcoming_beat_titles=[str(b.get("title") or "") for b in upcoming_rows],
                step_number=step_number if scope == PG.SCOPE_BEAT else None,
                step_total=step_total if scope == PG.SCOPE_BEAT else None,
                target_chars=resolved_budget if scope in (PG.SCOPE_BEAT, PG.SCOPE_REMAINING) else None,
            )
        except G.GraphError:
            raise
        except Exception as e:
            raise G.GraphError(f"上下文装配失败：{type(e).__name__}: {e}", 502) from e
        task.structure_snapshot.update(PG.scope_snapshot(
            scope=scope, targets=[S.node_dict(b) for b in target_rows], apply_mode=apply_mode,
            revision_kind=revision_kind,
        ))
        task.structure_snapshot["revises_candidate_id"] = str(pending.id) if pending is not None else None
        task.structure_snapshot["target_chars"] = resolved_budget if scope in (PG.SCOPE_BEAT, PG.SCOPE_REMAINING) else (
            int(target_chars) if target_chars else None
        )
        task.structure_snapshot["completed_beat_titles"] = [str(b.get("title") or "") for b in completed_rows]
        task.structure_snapshot["upcoming_beat_titles"] = [str(b.get("title") or "") for b in upcoming_rows]
        cand = StoryTextCandidate(
            request_id=request_id, book_id=graph.book_id, graph_id=graph.id, node_id=node.id, chapter_id=chapter.id,
            mode=mode, instruction=instruction, base_node_revision=int(node.revision or 1),
            base_graph_revision=int(graph.revision or 1), base_content_hash=content_hash(chapter.content_text or ""),
            structure_snapshot=task.structure_snapshot, status=STATUS_GENERATING,
            style_snapshot=task.style_snapshot, revision=1,
        )
        db.add(cand)
        try:
            await db.commit()
        except Exception as e:  # IntegrityError：request_id 全表唯一（幂等键跨图撞车）
            from sqlalchemy.exc import IntegrityError

            if isinstance(e, IntegrityError):
                await db.rollback()
                raise GraphError("这次请求的幂等键已被别的画布使用：请重新发起「写这一场」", 409, code="request_id_conflict")
            raise
        await db.refresh(cand)
        candidate_id = str(cand.id)
        if _pop_cancel_intent(request_id):
            await _mark_if(db, cand.id, STATUS_GENERATING, STATUS_CANCELLED, "作者取消：这次生成没有开始")
            fresh = await db.get(StoryTextCandidate, cand.id)
            return G.candidate_dict(fresh if fresh is not None else cand)
    # ---- 模型调用在图锁外进行（作者可同时查看/编辑其他节点）----
    t = asyncio.ensure_future(_generate(db, graph, cand, task, node, chapter, resolved_budget))
    _TASKS[candidate_id] = t
    cancelled = False
    try:
        await t
    except asyncio.CancelledError:
        cancelled = True
    finally:
        _TASKS.pop(candidate_id, None)
    if cancelled:
        # 任务可能在任一 await 点被取消：请求会话不再碰，用内存对象回包（前端随后 reload）。
        # 唯一的取消者是 cancel_candidate，它已先把状态 CAS 成 cancelled——回包按此如实标注
        out = G.candidate_dict(cand)
        out["status"] = STATUS_CANCELLED
        out["error"] = out.get("error") or "作者取消：晚到的结果不会上屏"
        return out
    # 正常路径：按 id 重读最新状态（对账写回后实例属性已过期）
    fresh = await db.get(StoryTextCandidate, uuid.UUID(candidate_id))
    return G.candidate_dict(fresh if fresh is not None else cand)


async def _generate(db, graph: StoryGraph, cand: StoryTextCandidate, task, node: StoryNode, chapter: Chapter,
                    target_chars: Optional[int]) -> None:
    """模型调用 + 质量闸 + 对账；结果以 CAS（status 仍为 generating）写回，取消后晚到结果丢弃。"""
    candidate_id = str(cand.id)
    create_trace(trace_run_id(graph), "story_graph", str(chapter.id))
    trace_event("candidate_start", candidate_id=candidate_id, node_id=str(node.id), mode=cand.mode,
                graph_revision=cand.base_graph_revision, node_revision=cand.base_node_revision,
                base_content_hash=cand.base_content_hash, inputs=task.inputs)
    recorder = RunRecorder(chapter_id=str(chapter.id), run_id=trace_run_id(graph))
    stage = "story_graph.write" if cand.mode in ("write", "write_step", "write_remaining") else "story_graph.revise"
    request_id = str(cand.request_id or "")
    try:
        budget = int(target_chars or node.target_chars or S.DEFAULT_TARGET_CHARS)
        _progress_set(request_id, "write", 0)
        system_prompt = task.system_prompt + "\n\n" + task.task_system
        user_prompt = task.user_prompt
        async with recorder.record_call(stage=stage, model_slot="creative") as ctx:
            result = await call_llm_with_usage(system_prompt, user_prompt, model_type="creative", temperature=0.75,
                                               max_tokens=_max_tokens(budget))
            ctx.set_result(result)
        text = _clean_scene_text(result.content or "") if result is not None else ""
        if not result_ok(result) or not text:
            raise G.GraphError("模型没有写出正文（输出为空或被截断），没有形成候选；可以重试", 502, code="empty_output")
        gated, action = _length_gate(text, budget)
        degraded: List[Dict[str, Any]] = []
        if action == "compress":
            trace_event("candidate_compress_retry", candidate_id=candidate_id, chars=len(text))
            _progress_set(request_id, "compress", 1)
            scope_name = {"beat": "当前这一步", "remaining": "本次剩余步骤"}.get(task.inputs.get("writing_scope"))
            scope_rule = (
                f"保留{scope_name}的全部事实、关键反应与结果，删去重复与解释，不新增内容，不改写已写前缀。只输出压缩后的{scope_name}正文。"
                if scope_name else
                "保留全部事实、关键反应与场景结果，删去重复与解释，不新增内容。只输出压缩后的本场正文。"
            )
            async with recorder.record_call(stage="story_graph.compress", model_slot="creative") as ctx:
                retry = await call_llm_with_usage(
                    system_prompt,
                    user_prompt + f"\n\n# 压缩要求\n上一版超出预算（约 {len(gated)} 字）。请压缩到约 {budget} 字以内：" + scope_rule,
                    model_type="creative", temperature=0.6, max_tokens=_max_tokens(budget),
                )
                ctx.set_result(retry)
            retry_text = _clean_scene_text(retry.content or "") if retry is not None else ""
            gated2, action2 = _length_gate(retry_text, budget) if (result_ok(retry) and retry_text) else ("", None)
            if retry_text and action2 != "compress":
                text = gated2
            else:
                text = _truncate_at_sentence(retry_text or gated, int(budget * TRUNCATE_RATIO))
                degraded.append({"reason": "compress_retry_failed" if retry_text else "compress_retry_truncated",
                                 "action": "sentence_truncate"})
        else:
            text = gated
        # 确定性质量扫描（提示不拦截）：残句 + ghost_guard（死者/秘密泄露/禁词）
        quality: List[Dict[str, Any]] = [
            {"kind": "sentence_defect", "label": "残句", "detail": d["description"], "evidence": d["sentence"]}
            for d in scan_sentence_defects(text)[:5]
        ]
        hints: List[Dict[str, Any]] = []
        try:
            for w in check_ghost_text(text, bundle=task.bundle)[:10]:
                kind = str(w.get("kind", ""))
                hints.append({"kind": kind, "label": _HINT_LABELS.get(kind, kind), "detail": w.get("message", ""),
                              "evidence": w.get("span_text", "")})
        except Exception as e:  # pragma: no cover - 零报错契约兜底
            logger.info(f"[StoryGraph] ghost_guard 快检异常（忽略）: {e}")
        await flush_recorder(recorder, db=db)
        trace_event("candidate_generated", candidate_id=candidate_id, chars=len(text), degraded=degraded, quality=len(quality))
        _progress_set(request_id, "reconcile", 2 if degraded else 1)
        reconcile: Dict[str, Any] = {"status": "unchecked", "summary": "", "consistent": [], "changes": [],
                                     "quality": quality, "hints": hints, "degraded": degraded}
        # 写回（CAS：仍是 generating 才落候选；取消/中断后晚到结果丢弃）
        if not await _cas_update(db, cand.id, STATUS_GENERATING,
                                 {"candidate_html": scene_text_to_html(text), "reconcile": reconcile, "status": STATUS_PENDING}):
            trace_event("candidate_late_dropped", candidate_id=candidate_id)
            return
        # ---- 写后对账（独立 reasoning 任务；失败明确降级为「未检查」）----
        try:
            snap = cand.structure_snapshot if isinstance(cand.structure_snapshot, dict) else {}
            scope_info = PG.scope_of_snapshot(snap, cand.mode)
            system_r, user_r = P.build_reconcile_prompt(
                node=task.structure_snapshot["node"], beats=task.structure_snapshot.get("beats") or [], text_plain=text,
                scope=scope_info["scope"],
                completed_titles=snap.get("completed_beat_titles") or [],
                step_label=PG.scope_label(scope_info["scope"]),
            )
            rec2 = RunRecorder(chapter_id=str(chapter.id), run_id=trace_run_id(graph))
            async with rec2.record_call(stage="story_graph.reconcile", model_slot="reasoning") as ctx:
                r = await call_llm_with_usage(system_r, user_r, model_type="reasoning", temperature=0.2, max_tokens=2500)
                ctx.set_result(r)
            await flush_recorder(rec2, db=db)
            data = parse_json_safe(r.content or "") if result_ok(r) else None
            reconcile = P.normalize_reconcile(data, text, scope=scope_info["scope"])
            reconcile.update({"quality": quality, "hints": hints, "degraded": degraded})
            if not isinstance(data, dict):
                reconcile["status"] = "degraded"
                reconcile["message"] = "新增变化未检查：对账结果无法解析"
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.info(f"[StoryGraph] 对账失败（降级）: {e}")
            reconcile["status"] = "degraded"
            reconcile["message"] = "新增变化未检查：对账没有完成，请自己核对正文"
        await _cas_update(db, cand.id, STATUS_PENDING, {"reconcile": reconcile})
        trace_event("candidate_reconciled", candidate_id=candidate_id, status=reconcile.get("status"),
                    changes=len(reconcile.get("changes") or []))
        _PROGRESS.pop(request_id, None)
    except asyncio.CancelledError:
        # 取消路径不碰请求会话：cancel_candidate 已在自己的会话里把状态 CAS 成 cancelled，
        # 这里只向上传播（同一 AsyncSession 不能被取消清理与请求续体并发使用）
        raise
    except G.GraphError as e:
        await _mark_if(db, cand.id, STATUS_GENERATING, STATUS_FAILED, e.message)
        _PROGRESS.pop(request_id, None)
    except Exception as e:
        await _mark_if(db, cand.id, STATUS_GENERATING, STATUS_FAILED, f"生成异常：{type(e).__name__}: {e}")
        _PROGRESS.pop(request_id, None)
    finally:
        try:
            await flush_recorder(recorder, db=db)
        except Exception as e:  # pragma: no cover
            logger.warning(f"[StoryGraph] recorder 冲账失败: {e}")
        clear_trace()


async def _cas_update(db, cand_id, expect_status: str, values: Dict[str, Any]) -> bool:
    """候选行 CAS 写回：仅当状态仍是 expect_status（取消/中断后晚到结果丢弃）。"""
    row = await db.execute(
        _sa_update(StoryTextCandidate)
        .where(StoryTextCandidate.id == cand_id, StoryTextCandidate.status == expect_status)
        .values(**values)
    )
    await db.commit()
    return (getattr(row, "rowcount", 1) or 0) == 1


async def _mark_if(db, cand_id, expect: str, target: str, error: Optional[str]) -> bool:
    try:
        ok = await _cas_update(db, cand_id, expect, {"status": target, "error": error})
        if not ok:
            logger.info(f"[StoryGraph] 候选状态已不是 {expect}，忽略 {target}")
        return ok
    except Exception as e:  # pragma: no cover
        logger.warning(f"[StoryGraph] 标记候选 {target} 失败: {e}")
        return False


# ============================================================
# PATCH / cancel / discard
# ============================================================

async def _candidate_of(db, graph: StoryGraph, candidate_id: str) -> StoryTextCandidate:
    cand = await get_candidate(db, candidate_id)
    if cand is None or str(cand.graph_id) != str(graph.id):
        raise G.GraphError("候选不存在或不属于这张图", 404)
    return cand


async def patch_candidate(db, graph: StoryGraph, candidate_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """保存作者对 pending 候选的手编（author_edited_html）；不碰 Chapter。"""
    cand = await _candidate_of(db, graph, candidate_id)
    html = body.get("author_edited_html")
    if not isinstance(html, str):
        raise G.GraphError("author_edited_html 必须是字符串", 422)
    if SB.contains_scene_markers(html) or "<section" in html.lower():
        raise G.GraphError("候选正文里不能带场景标识（那是正文归属元数据，由采纳时写入）", 422)
    try:
        rev = int(body.get("revision"))
    except (TypeError, ValueError):
        raise G.GraphError("revision 必填（候选版本；冲突时保留你的输入并提示）", 422)
    async with G.graph_lock(str(graph.id)):
        await db.refresh(cand)
        if cand.status != STATUS_PENDING:
            raise G.GraphError("只有待处理的候选可以修改（已采纳/已放弃的候选不再接受手编）", 409, code="not_pending")
        if rev != int(cand.revision or 1):
            raise G.GraphError("候选在别处被修改过：你的输入仍在，请刷新后对照再保存", 409, code="revision_conflict")
        cand.author_edited_html = html
        cand.revision = int(cand.revision or 1) + 1
        await db.commit()
        await db.refresh(cand)
        return G.candidate_dict(cand)


async def cancel_candidate(db, graph: StoryGraph, candidate_id: str) -> Dict[str, Any]:
    """取消 generating：记录 cancelled、尽力中止上游；不保证上游已停止计费。"""
    cand = await _candidate_of(db, graph, candidate_id)
    if cand.status != STATUS_GENERATING:
        raise G.GraphError("只有正在生成的候选可以取消", 409, code="not_generating")
    await _mark_if(db, cand.id, STATUS_GENERATING, STATUS_CANCELLED, "作者取消：晚到的结果不会上屏")
    task = _TASKS.get(str(cand.id))
    if task is not None and not task.done():
        task.cancel()
    fresh = await db.get(StoryTextCandidate, cand.id)
    return G.candidate_dict(fresh if fresh is not None else cand)


# 生成进度（22 文档 P2-9）：一次生成可能包含正文 / 压缩 / 核对多次模型调用，作者要看见当前在哪一步、
# 已经调用了几次。只在内存里（重启即清；进度本就只对在飞任务有意义），按 request_id 查询——前端在
# 同步请求返回前只知道 request_id。每一步开始前登记，calls = 已完成的模型调用数。
_PROGRESS: Dict[str, Dict[str, Any]] = {}


def _progress_set(request_id: str, stage: str, calls: int) -> None:
    if not request_id:
        return
    item = _PROGRESS.get(request_id) or {"started_at": time.time()}
    item.update({"stage": stage, "calls": calls, "updated_at": time.time()})
    _PROGRESS[request_id] = item


def progress_of(request_id: str) -> Dict[str, Any]:
    """当前生成进度（作者语言阶段名由前端映射；这里只给 code 与计数）。"""
    item = _PROGRESS.get(request_id)
    if not item:
        return {"stage": None, "calls": 0, "elapsed_ms": None}
    return {"stage": item.get("stage"), "calls": int(item.get("calls") or 0),
            "elapsed_ms": int((time.time() - float(item.get("started_at") or time.time())) * 1000)}


# 取消先于创建到达（前端在 POST 发出前就能点取消）：记一段短期取消意图，候选行落库后立即取消
_CANCEL_INTENT: Dict[str, float] = {}
_CANCEL_INTENT_TTL_S = 60.0


def _pop_cancel_intent(request_id: str) -> bool:
    exp = _CANCEL_INTENT.pop(request_id, None)
    import time as _time

    return exp is not None and exp >= _time.monotonic()


async def cancel_candidate_by_request(db, graph: StoryGraph, node_id: str, request_id: str) -> Dict[str, Any]:
    """按幂等键取消：写这一场的请求同步等待模型结果，前端在拿到候选 id 之前只知道
    request_id——取消按钮必须在这段时间也可用（实机第二轮验收抓出：取消不可达）。
    幂等：已取消/已结束的原样返回；没找到 → 404。"""
    if not request_id:
        raise G.GraphError("没有找到这次生成请求", 404, code="candidate_not_found")
    cand = await find_by_request(db, str(graph.id), request_id)
    if cand is None or str(cand.node_id) != str(node_id):
        # 创建请求尚未落库：记下取消意图（create_candidate 落库后立即取消），如实回包
        import time as _time

        _CANCEL_INTENT[request_id] = _time.monotonic() + _CANCEL_INTENT_TTL_S
        return {"id": None, "request_id": request_id, "node_id": node_id, "graph_id": str(graph.id),
                "status": STATUS_CANCELLED, "candidate_html": None, "revision": 0,
                "error": "作者取消：这次生成没有开始", "cancel_intent": True}
    if cand.status != STATUS_GENERATING:
        return G.candidate_dict(cand)
    return await cancel_candidate(db, graph, str(cand.id))


async def discard_candidate(db, graph: StoryGraph, candidate_id: str) -> Dict[str, Any]:
    """放弃 pending：Chapter 零变化；applied 只留审计。"""
    cand = await _candidate_of(db, graph, candidate_id)
    if cand.status == STATUS_GENERATING:
        raise G.GraphError("候选还在生成：请先取消", 409, code="still_generating")
    if cand.status != STATUS_PENDING:
        raise G.GraphError("这份候选不在待处理状态，不能放弃", 409, code="not_pending")
    async with G.graph_lock(str(graph.id)):
        await db.refresh(cand)
        if cand.status != STATUS_PENDING:
            raise G.GraphError("这份候选已被处理，不能放弃", 409, code="not_pending")
        cand.status = STATUS_DISCARDED
        await db.commit()
        await db.refresh(cand)
        return G.candidate_dict(cand)


# ============================================================
# apply：作者采纳才写 Chapter
# ============================================================

def _placement(chapter_html: str, node_id: str, order: List[str], node_map: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """初次采纳的落点：后面没有已写场景 → 末尾追加；否则插在前一个「正文里有唯一场景块」的场景之后。"""
    idx = order.index(node_id)

    def written(x: str) -> bool:
        return node_map.get(x, {}).get("content_state") in S.WRITTEN_STATES

    if not any(written(x) for x in order[idx + 1:]):
        return "append", None
    for prev in reversed(order[:idx]):
        if written(prev) and SB.ownership_status(SB.parse_scene_blocks(chapter_html), prev)["status"] == "ok":
            return "after", prev
    return "prepend", None


async def apply_candidate(db, graph: StoryGraph, candidate_id: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """采纳 pending 候选：重验三重基准与归属，Chapter CAS + 候选 applied + 节点 accepted 同一事务。"""
    async with G.graph_lock(str(graph.id)):
        await db.refresh(graph)
        cand = await _candidate_of(db, graph, candidate_id)
        if cand.status == STATUS_APPLIED:
            raise G.GraphError("这份候选已经采纳过，不能重复采纳", 409, code="already_applied")
        if cand.status == STATUS_GENERATING:
            raise G.GraphError("候选还在生成，等它写完再处理", 409, code="still_generating")
        if cand.status != STATUS_PENDING:
            raise G.GraphError(f"这份候选已不再是待处理状态（{cand.status}），不能采纳", 409, code="not_pending")
        node = await db.get(StoryNode, cand.node_id)
        if node is None or str(node.graph_id) != str(graph.id):
            raise G.GraphError("候选对应的场景已不存在", 409)
        chapter = await db.get(Chapter, cand.chapter_id)
        if chapter is None or str(chapter.book_id) != str(graph.book_id):
            raise G.GraphError("候选对应的章节不存在", 409)
        if node.direction_state != S.DIRECTION_APPROVED:
            raise G.GraphError("这一场的方向已被替换为建议或放弃，候选作废：请重新确认方向后再生成", 409, code="direction_changed")
        if int(graph.revision or 1) != int(cand.base_graph_revision):
            raise G.GraphError("图结构在候选生成后变过（节点、路径或分支改动）：这份候选基于旧结构，请重新生成", 409, code="graph_changed")
        if int(node.revision or 1) != int(cand.base_node_revision):
            raise G.GraphError("这一场的方向或内部展开在候选生成后改过：这份候选基于旧方向，请重新生成", 409, code="node_changed")
        current_html = chapter.content_text or ""
        if content_hash(current_html) != cand.base_content_hash:
            raise G.GraphError("正文在候选生成后被修改过（你的稿子没动）：这份候选基于旧稿，请基于当前正文重新生成", 409, code="content_changed")
        final_inner = SB.strip_scene_markers(effective_html(cand)).strip()
        if not SB.visible_chars(final_inner):
            raise G.GraphError("候选正文是空的，不能采纳", 422)
        snapshot = cand.structure_snapshot if isinstance(cand.structure_snapshot, dict) else {}
        scope_info = PG.scope_of_snapshot(snapshot, cand.mode)
        apply_mode = scope_info["apply_mode"]
        ownership = SB.ownership_status(SB.parse_scene_blocks(current_html), str(node.id))["status"]
        target_rows: List[StoryNode] = []
        if PG.is_scoped_append(apply_mode):
            # ---- 单步 / 剩余：只有追加，绝不替换已写前缀（§9.3）----
            if node.content_state == S.CONTENT_ACCEPTED:
                raise G.GraphError("这一场已经认可了：这份候选不能再收进正文", 409, code="scene_accepted")
            beat_rows = await _approved_beats(db, node)
            beat_dicts = [S.node_dict(b) for b in beat_rows]
            check = PG.targets_still_current(beat_dicts, scope_info["target_beat_ids"], scope_info["base_beat_revisions"])
            if not check["ok"]:
                raise G.GraphError(check["message"], 409, code=check.get("code") or "beat_changed")
            wanted = scope_info["target_beat_ids"]
            by_id = {str(b.id): b for b in beat_rows}
            target_rows = [by_id[bid] for bid in wanted]
            if apply_mode == PG.APPLY_APPEND_REMAINING:
                if ownership != "ok":
                    raise G.GraphError("这一场在正文里的场景归属不是唯一的，无法追加剩余步骤；请先整理正文",
                                       409, code="ownership_invalid")
                block, _st = SB.unique_block(current_html, str(node.id))
                if block is None or SB.visible_chars(SB.scene_inner(current_html, block)) <= 0:
                    raise G.GraphError(PG.PROGRESS_UNTRUSTED_MESSAGE, 409, code="progress_untrusted")
                if not PG.accepted_prefix(beat_dicts):
                    raise G.GraphError("这一场还没有已确认写完的步骤：先写当前步或亲笔确认第一步", 409,
                                       code="no_accepted_step")
            if ownership == "missing":
                if apply_mode == PG.APPLY_APPEND_REMAINING:
                    raise G.GraphError("正文里找不到这一场的场景块：剩余正文没有可追加的位置", 409,
                                       code="ownership_invalid")
                # 首次单步采纳：与整场初次写一致，按创作前沿决定场景块落点（§9.3.4）
                path = await _path_state(db, graph, node, chapter)
                _require_frontier(node, path["order"], path["node_map"])
                where, anchor = _placement(current_html, str(node.id), path["order"], path["node_map"])
                if where == "append":
                    new_html = SB.append_scene_section(current_html, str(node.id), final_inner)
                elif where == "after":
                    new_html = SB.insert_scene_section_after(current_html, anchor, str(node.id), final_inner)
                    if new_html is None:
                        raise G.GraphError("前一场在正文里的场景块不是唯一的，无法安全插入；请先整理正文",
                                           409, code="ownership_invalid")
                else:
                    new_html = SB.prepend_scene_section(current_html, str(node.id), final_inner)
            elif ownership == "ok":
                new_html = SB.append_scene_inner(current_html, str(node.id), final_inner)
                if new_html is None:
                    raise G.GraphError("正文里的场景块无法安全追加；请先整理正文", 409, code="ownership_invalid")
            else:
                raise G.GraphError("这一场在正文里的场景归属不是唯一的，无法安全追加；请先整理正文",
                                   409, code="ownership_invalid")
        elif apply_mode == PG.APPLY_WRITE:
            if ownership != "missing":
                raise G.GraphError("这一场在正文里已经有了场景块：不能用初次采纳覆盖，请用修订", 409, code="ownership_exists")
            path = await _path_state(db, graph, node, chapter)
            _require_frontier(node, path["order"], path["node_map"])
            where, anchor = _placement(current_html, str(node.id), path["order"], path["node_map"])
            if where == "append":
                new_html = SB.append_scene_section(current_html, str(node.id), final_inner)
            elif where == "after":
                new_html = SB.insert_scene_section_after(current_html, anchor, str(node.id), final_inner)
                if new_html is None:
                    raise G.GraphError("前一场在正文里的场景块不是唯一的，无法安全插入；请先整理正文", 409, code="ownership_invalid")
            else:
                new_html = SB.prepend_scene_section(current_html, str(node.id), final_inner)
        else:
            if ownership != "ok":
                raise G.GraphError("这一场在正文里的场景归属不是唯一的，无法安全替换；请先整理正文", 409, code="ownership_invalid")
            if PG.has_step_progress([S.node_dict(b) for b in await _approved_beats(db, node)]):
                raise G.GraphError("这一场已有按步骤写入的正文：整场替换会覆盖已写前缀，本期不做", 409,
                                   code="beat_rewrite_unsupported")
            new_html = SB.replace_scene_inner(current_html, str(node.id), final_inner)
            if new_html is None:
                raise G.GraphError("这一场在正文里的场景归属不是唯一的，无法安全替换", 409, code="ownership_invalid")
        # ---- 同一事务：Chapter CAS + 候选 applied + 节点/步骤进度 + 其余同场 pending 作废 ----
        new_draft = new_html if chapter.draft_text is not None else None
        cas = await db.execute(
            _sa_update(Chapter)
            .where(Chapter.id == chapter.id)
            .where(G.content_matches(current_html))
            .values(content_text=new_html, draft_text=new_draft)
        )
        if (getattr(cas, "rowcount", 1) or 0) != 1:
            await db.rollback()
            raise G.GraphError("采纳时正文被并发修改（原子落盘未命中），你的稿子没动；请刷新后重试", 409, code="cas_conflict")
        chapter.content_text = new_html
        chapter.draft_text = new_draft
        cand.status = STATUS_APPLIED
        cand.applied_at = _now()
        cand.revision = int(cand.revision or 1) + 1
        await db.execute(
            _sa_update(StoryTextCandidate)
            .where(StoryTextCandidate.node_id == node.id, StoryTextCandidate.status == STATUS_PENDING,
                   StoryTextCandidate.id != cand.id)
            .values(status=STATUS_DISCARDED)
        )
        if PG.is_scoped_append(apply_mode):
            # 步骤进度：本批目标置 accepted；scene 仍是 draft（不自动认可整场）
            for row in target_rows:
                row.content_state = S.CONTENT_ACCEPTED
                row.revision = int(row.revision or 1) + 1
            node.content_state = S.CONTENT_DRAFT
            node.revision = int(node.revision or 1) + 1
            graph.revision = int(graph.revision or 1) + 1
            G.flag_recheck(
                graph, str(chapter.id),
                f"采纳了{PG.scope_label(scope_info['scope'])}正文（{MODE_LABELS.get(cand.mode, '修订')}）",
            )
        else:
            node.content_state = S.CONTENT_ACCEPTED
            node.needs_review_reason = None
            node.revision = int(node.revision or 1) + 1
            graph.revision = int(graph.revision or 1) + 1
            G.flag_recheck(graph, str(chapter.id), f"采纳了当前场正文（{MODE_LABELS.get(cand.mode, '修订')}）")
        await db.commit()
        await db.refresh(graph)
        await db.refresh(cand)
        payload = await G.load_graph_payload(db, graph)
        payload["candidate"] = G.candidate_dict(cand)
        return payload


# ============================================================
# 节点正文读取 / lifespan
# ============================================================

async def node_text(db, graph: StoryGraph, node_id: str) -> Dict[str, Any]:
    """按稳定场景标识返回 Chapter 里的当前文字（不用候选或节点摘要冒充现稿）。"""
    node = await db.get(StoryNode, uuid.UUID(str(node_id))) if _is_uuid(node_id) else None
    if node is None or str(node.graph_id) != str(graph.id):
        raise G.GraphError("节点不存在或不属于这张图", 404)
    out: Dict[str, Any] = {"node_id": str(node.id), "kind": node.kind, "content_state": node.content_state,
                           "needs_review_reason": node.needs_review_reason}
    if node.kind != S.KIND_SCENE or not node.chapter_id:
        out.update({"status": "na", "html": None, "plain": "", "chars": 0})
        return out
    chapter = await db.get(Chapter, node.chapter_id)
    html = (chapter.content_text if chapter is not None else "") or ""
    # 整章正文版本随任何归属状态一起返回：亲笔落稿/归属处理据此带 base_content_hash
    out["content_hash"] = content_hash(html)
    block, st = SB.unique_block(html, str(node.id))
    if block is None:
        out.update({"status": st["status"], "html": None, "plain": "", "chars": 0,
                    "unowned": [{k: v for k, v in b.items() if k not in ("html", "start", "end")}
                                for b in SB.unowned_blocks(html)]})
        return out
    inner = SB.scene_inner(html, block)
    out.update({"status": "ok", "html": inner, "plain": _plain(inner), "chars": SB.visible_chars(inner),
                "content_hash": content_hash(html)})
    return out


async def mark_interrupted_candidates(session_factory=None) -> int:
    """lifespan 启动钩子：遗留 generating 标 interrupted（不自动续跑、不产生费用）。"""
    if session_factory is None:
        from backend.database import AsyncSessionLocal as session_factory
    async with session_factory() as db:
        result = await db.execute(
            _sa_update(StoryTextCandidate)
            .where(StoryTextCandidate.status == STATUS_GENERATING)
            .values(status=STATUS_INTERRUPTED, error="应用重启时这次生成被中断（不会自动续跑）")
        )
        await db.commit()
        return int(result.rowcount or 0)


async def cancel_all_tasks() -> int:
    n = 0
    for _cid, task in list(_TASKS.items()):
        if not task.done():
            task.cancel()
            n += 1
    _TASKS.clear()
    return n
