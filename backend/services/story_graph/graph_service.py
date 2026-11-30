# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——图 IO 与事务：建图 / changes / view / 一致化 / 快照 / 导入 / 导出。

红线（设计 03 §4 十六条不变量的落地面）：
- Chapter.content_text 唯一正文事实源：节点不存 accepted HTML；所有按场写
  正文都经 scene_blocks 纯函数拼装 + Chapter CAS（UPDATE … WHERE content_text
  = 读到的原值），图结构、正文与需复核状态同一事务提交——不能安全完成则
  整项拒绝，不出现图已改、正文未改的半状态；
- changes 不得直接把 content_state 写成 accepted（422）；accepted 只由候选
  apply 事务或作者明确「认可」/「重新指定归属」写入，且以真实场景块为准；
- 候选分支（proposed 节点 + proposed 边）不进正式路径；AI 不直接调本模块
  自主批准自己的建议（proposals 永远只返回临时建议）；
- 高风险结构操作（中间插入/已写场重排/删除已写场/拆合/复制/改向）先建
  StoryWorkspaceSnapshot 再执行；恢复本身也先保护当前状态；
- 纯视野（选中/平移/缩放/折叠/面板）只写 view_state，不递增结构 revision；
- 图结构 revision 是乐观并发版本：冲突 409，不用旧视野覆盖新结构。

对拍：services/story_graph/test_graph_service.py、routes/test_story_graph.py。
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete as _sa_delete
from sqlalchemy import select
from sqlalchemy import update as _sa_update

from backend.models import Chapter, StoryEdge, StoryGraph, StoryNode, StoryTextCandidate, StoryWorkspaceSnapshot
from backend.services.workflows.short_story.state import content_hash

from . import scene_blocks as SB
from . import structure as S
from . import progression as PG

logger = logging.getLogger("backend.services.story_graph")

# 每图进程内事务锁（桌面单进程；防同图并发 changes 互相覆盖）
_GRAPH_LOCKS: Dict[str, asyncio.Lock] = {}


def graph_lock(graph_id: str) -> asyncio.Lock:
    lock = _GRAPH_LOCKS.get(graph_id)
    if lock is None:
        lock = asyncio.Lock()
        _GRAPH_LOCKS[graph_id] = lock
    return lock


class GraphError(Exception):
    """业务失败（路由层转 HTTPException；message 对作者可见）。"""

    def __init__(self, message: str, status_code: int = 400, *, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


# 需复核原因前缀：归属类（由真实场景块驱动，可被「重新指定归属」解除）
OWNERSHIP_PREFIX = "正文归属"
RECHECK_KEY = "needs_recheck"

SNAPSHOT_REASONS = {
    "insert": "中间插入新场",
    "reorder": "已写场重排",
    "delete_written": "删除已写场",
    "redirect": "改向重写",
    "split": "拆分场景",
    "merge": "合并场景",
    "duplicate": "复制场景",
    "restore_backup": "恢复前保护",
}

_EDITABLE_NODE_FIELDS = (
    "title", "summary", "change", "goal", "entry_state", "reason", "participants",
    "preserve", "withhold", "visual", "target_chars", "beat_kind", "origin",
)
_FORBIDDEN_NODE_FIELDS = ("content_state", "id", "graph_id", "book_id", "revision", "needs_review_reason")


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ============================================================
# 读取
# ============================================================

async def get_graph(db, book_id: str) -> Optional[StoryGraph]:
    return (await db.execute(select(StoryGraph).where(StoryGraph.book_id == book_id))).scalar_one_or_none()


# ============================================================
# 一书一权威：启用故事画布后，旧剧情结构只读
# ============================================================
# 设计 05 §7.3「若保留并存，必须只有一份可写结构」。一本书一旦建了故事画布，
# 旧大纲（Book.outline / Chapter.outline_text）与旧短篇运行（方案/试写/逐场写/局部
# 修订）在该书内全部只读：旧页面可读、可导入到画布、可在画布继续，但不能再写——
# 否则同一本书出现两份互相覆盖的剧情结构。Chapter.spine（本章打算）不在此列：
# 它是稿纸写作的输入之一（设计 03 §1.1），不是竞争的结构权威。
LEGACY_STRUCTURE_LOCKED_MESSAGE = (
    "这本书的剧情结构已在故事画布维护：旧{what}只读——可以导入到画布，或直接在画布继续。"
)


async def legacy_structure_locked(db, book_id) -> bool:
    """该书是否已启用故事画布（旧剧情结构写入闸）。任何查询异常按未锁定处理（不误伤）。"""
    try:
        return await get_graph(db, str(book_id)) is not None
    except Exception as e:  # pragma: no cover - 防御
        logger.warning(f"[StoryGraph] 旧结构只读闸查询失败（放行）: {e}")
        return False


def require_legacy_writable(locked: bool, what: str) -> None:
    if locked:
        raise GraphError(LEGACY_STRUCTURE_LOCKED_MESSAGE.format(what=what), 409, code="legacy_structure_locked")


async def load_nodes(db, graph_id: str) -> List[StoryNode]:
    return list((await db.execute(
        select(StoryNode).where(StoryNode.graph_id == graph_id).order_by(StoryNode.created_at.asc())
    )).scalars().all())


async def load_edges(db, graph_id: str) -> List[StoryEdge]:
    return list((await db.execute(select(StoryEdge).where(StoryEdge.graph_id == graph_id))).scalars().all())


async def load_candidates(db, graph_id: str, *, limit: int = 100) -> List[StoryTextCandidate]:
    return list((await db.execute(
        select(StoryTextCandidate)
        .where(StoryTextCandidate.graph_id == graph_id)
        .order_by(StoryTextCandidate.created_at.desc())
        .limit(limit)
    )).scalars().all())


async def load_chapters(db, book_id: str) -> List[Chapter]:
    return list((await db.execute(
        select(Chapter).where(Chapter.book_id == book_id).order_by(Chapter.chapter_number.asc())
    )).scalars().all())


def candidate_dict(c: StoryTextCandidate) -> Dict[str, Any]:
    snap = c.style_snapshot if isinstance(c.style_snapshot, dict) else {}
    return {
        "id": str(c.id),
        "request_id": c.request_id,
        "book_id": str(c.book_id),
        "graph_id": str(c.graph_id),
        "node_id": str(c.node_id),
        "chapter_id": str(c.chapter_id),
        "mode": c.mode,
        "instruction": c.instruction or "",
        "base_node_revision": c.base_node_revision,
        "base_graph_revision": c.base_graph_revision,
        "base_content_hash": c.base_content_hash,
        "structure_snapshot": c.structure_snapshot,
        "candidate_html": c.candidate_html,
        "author_edited_html": c.author_edited_html,
        "revision": c.revision,
        "status": c.status,
        "style_snapshot": {
            "personalized": bool(snap.get("personalized")),
            "sample_count": int(snap.get("sample_count") or 0),
            "card_present": bool(snap.get("card_present")),
            "negative_count": int(snap.get("negative_count") or 0),
        },
        "reconcile": c.reconcile,
        "error": c.error,
        "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at),
        "applied_at": _iso(c.applied_at),
    }


def snapshot_dict(s: StoryWorkspaceSnapshot) -> Dict[str, Any]:
    return {
        "id": str(s.id),
        "graph_id": str(s.graph_id),
        "chapter_id": str(s.chapter_id) if s.chapter_id else None,
        "reason": s.reason,
        "reason_label": SNAPSHOT_REASONS.get(s.reason, s.reason),
        "label": s.label or "",
        "related_node_ids": [str(x) for x in (s.related_node_ids or [])],
        "restored_at": _iso(s.restored_at),
        "created_at": _iso(s.created_at),
    }


# ============================================================
# 一致化：content_state 以真实场景块为准
# ============================================================

def reconcile_states(nodes: Sequence[StoryNode], chapters: Dict[str, Chapter]) -> List[Tuple[StoryNode, str, Optional[str]]]:
    """按 Chapter 实际场景块校正节点 content_state（纯函数式：返回待写回清单）。

    - 找不到场景块但节点有正文态 → needs_review「正文归属丢失」；
    - 重复/嵌套/未闭合 → needs_review「正文归属失效」；
    - 块在且非空、节点 empty → draft（亲笔写入，无需 AI 式采纳）；
    - 块在但空、节点 draft/accepted → empty（撤销回到空场，归属保留）；
    - 归属类 needs_review 且块恢复唯一 → 仍需作者处理（重绑/认可才解除），
      但「失效」类在重复被作者清理后自动回到 draft。
    """
    out: List[Tuple[StoryNode, str, Optional[str]]] = []
    for n in nodes:
        if n.kind != S.KIND_SCENE or not n.chapter_id:
            continue
        ch = chapters.get(str(n.chapter_id))
        if ch is None:
            continue
        index = SB.parse_scene_blocks(ch.content_text or "")
        st = SB.ownership_status(index, str(n.id))
        cur = n.content_state or S.CONTENT_EMPTY
        reason = n.needs_review_reason or ""
        if st["status"] == "missing":
            if cur in S.WRITTEN_STATES and cur != S.CONTENT_NEEDS_REVIEW:
                out.append((n, S.CONTENT_NEEDS_REVIEW,
                            "正文归属丢失：正文里找不到这一场的场景块（可能被删光或合并）。"
                            "可以重新指定归属，或只保留方向。"))
            continue
        if st["status"] in ("duplicate", "nested", "unclosed"):
            label = {"duplicate": "重复", "nested": "嵌套", "unclosed": "未闭合"}[st["status"]]
            if not (cur == S.CONTENT_NEEDS_REVIEW and reason.startswith(OWNERSHIP_PREFIX)):
                out.append((n, S.CONTENT_NEEDS_REVIEW,
                            f"正文归属失效：这一场的场景标识在正文里{label}，无法确定范围；"
                            "请到稿纸里整理后再重新指定归属。"))
            continue
        # ok
        block = st["block"]
        has_text = SB.visible_chars(SB.scene_inner(ch.content_text or "", block)) > 0
        if cur == S.CONTENT_NEEDS_REVIEW and reason.startswith(OWNERSHIP_PREFIX):
            if "失效" in reason:
                out.append((n, S.CONTENT_DRAFT if has_text else S.CONTENT_EMPTY, None))
            continue
        if not has_text:
            if cur in (S.CONTENT_DRAFT, S.CONTENT_ACCEPTED):
                out.append((n, S.CONTENT_EMPTY, None))
            continue
        if cur == S.CONTENT_EMPTY:
            out.append((n, S.CONTENT_DRAFT, None))
    return out


# ============================================================
# 图投影（API 载荷唯一出口）
# ============================================================

def project_graph(
    graph: StoryGraph,
    nodes: Sequence[StoryNode],
    edges: Sequence[StoryEdge],
    candidates: Sequence[StoryTextCandidate],
    chapters: Sequence[Chapter],
    *,
    ownership: Optional[Dict[str, Dict[str, Any]]] = None,
    unowned: Optional[Dict[str, List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """图 → API 载荷：节点/边/正式路径/前沿/归属/未归属块/每章状态/候选。"""
    node_dicts = [S.node_dict(n) for n in nodes]
    edge_dicts = [S.edge_dict(e) for e in edges]
    node_map = {n["id"]: n for n in node_dicts}
    chapter_order = [(str(c.id), int(c.chapter_number or 0)) for c in chapters]
    paths = S.formal_paths(node_dicts, edge_dicts, chapter_order)
    by_chapter = paths["by_chapter"]
    frontiers: Dict[str, Optional[str]] = {}
    chapter_summaries: List[Dict[str, Any]] = []
    for c in chapters:
        cid = str(c.id)
        order = by_chapter.get(cid, {}).get("order", [])
        # 歧义（多起点/成环）时不给前沿：不自动选一种顺序，生成与采纳都先「明确先后」
        frontiers[cid] = None if by_chapter.get(cid, {}).get("ambiguous") else S.frontier_of(order, node_map)
        scene_nodes = [n for n in node_dicts if n.get("kind") == "scene" and n.get("chapter_id") == cid
                       and n.get("direction_state") in (S.DIRECTION_APPROVED, S.DIRECTION_PROPOSED)]
        chapter_summaries.append({
            "id": cid,
            "number": int(c.chapter_number or 0),
            "title": c.title or c.chapter_name or f"第{c.chapter_number}章",
            "chars": SB.plain_chars(c.content_text or ""),
            # 整章正文版本：随图载荷实时刷新，供删除/拆合/恢复等正文变更操作带 base_content_hash
            "content_hash": content_hash(c.content_text or ""),
            "scenes_total": len(scene_nodes),
            "scenes_written": sum(1 for n in scene_nodes if n.get("content_state") in S.WRITTEN_STATES
                                  and n.get("direction_state") == S.DIRECTION_APPROVED),
            "scenes_empty": sum(1 for n in scene_nodes if n.get("content_state") == S.CONTENT_EMPTY
                                and n.get("direction_state") == S.DIRECTION_APPROVED),
            "needs_review": sum(1 for n in scene_nodes if n.get("content_state") == S.CONTENT_NEEDS_REVIEW),
            "frontier_node_id": frontiers[cid],
            "path": order,
            "ambiguous": by_chapter.get(cid, {}).get("ambiguous", False),
            "has_scene_markers": SB.contains_scene_markers(c.content_text),
            "unassigned_run_id": ((graph.chapter_flags or {}).get(cid) or {}).get("unassigned_run_id"),
            "needs_recheck": bool(((graph.chapter_flags or {}).get(cid) or {}).get(RECHECK_KEY)),
        })
    view = graph.view_state if isinstance(graph.view_state, dict) else {}
    flags = graph.chapter_flags if isinstance(graph.chapter_flags, dict) else {}
    return {
        "graph": {
            "id": str(graph.id),
            "book_id": str(graph.book_id),
            "revision": graph.revision,
            "premise": graph.premise or "",
            "current_node_id": view.get("current_node_id") or (str(graph.current_node_id) if graph.current_node_id else None),
            "view_state": view,
            "chapter_flags": flags,
            "created_at": _iso(graph.created_at),
            "updated_at": _iso(graph.updated_at),
        },
        "nodes": node_dicts,
        "edges": edge_dicts,
        "path": paths["order"],
        "paths": {
            "by_chapter": {k: v["order"] for k, v in by_chapter.items()},
            "ambiguous": paths["ambiguous"],
            "ambiguities": paths["ambiguities"],
            "cycle": paths["cycle"],
        },
        "frontiers": frontiers,
        "chapters": chapter_summaries,
        "ownership": ownership or {},
        "unowned": unowned or {},
        "candidates": [candidate_dict(c) for c in candidates],
    }


async def load_graph_payload(db, graph: StoryGraph, *, persist_reconcile: bool = True) -> Dict[str, Any]:
    """读取整图并按真实场景块一致化（有小改则落库）。"""
    nodes = await load_nodes(db, str(graph.id))
    edges = await load_edges(db, str(graph.id))
    candidates = await load_candidates(db, str(graph.id))
    chapters = await load_chapters(db, str(graph.book_id))
    chapter_map = {str(c.id): c for c in chapters}
    pending = reconcile_states(nodes, chapter_map)
    if pending and persist_reconcile:
        for node, state, reason in pending:
            node.content_state = state
            node.needs_review_reason = reason
        await db.commit()
        await db.refresh(graph)
    ownership: Dict[str, Dict[str, Any]] = {}
    unowned: Dict[str, List[Dict[str, Any]]] = {}
    for n in nodes:
        if n.kind != S.KIND_SCENE or not n.chapter_id:
            continue
        ch = chapter_map.get(str(n.chapter_id))
        if ch is None:
            continue
        index = SB.parse_scene_blocks(ch.content_text or "")
        st = SB.ownership_status(index, str(n.id))
        entry = {"status": st["status"]}
        if st["status"] == "ok":
            entry["chars"] = SB.visible_chars(SB.scene_inner(ch.content_text or "", st["block"]))
        ownership[str(n.id)] = entry
    for c in chapters:
        blocks = SB.unowned_blocks(c.content_text or "")
        if blocks:
            unowned[str(c.id)] = [{k: v for k, v in b.items() if k not in ("html", "start", "end")} for b in blocks]
    return project_graph(graph, nodes, edges, candidates, chapters, ownership=ownership, unowned=unowned)


# ============================================================
# 建图
# ============================================================

async def ensure_graph(db, book_id: str, *, premise: Optional[str] = None, chapter_id: Optional[str] = None,
                       first_scene: Optional[Dict[str, Any]] = None) -> StoryGraph:
    """建图（一书一图；已存在则原样返回，不覆盖）。可选同时建第一个场景（proposed，
    作者确认方向后才 approved）。chapter_id 为空时取书的第一章。"""
    book_id_str = str(book_id)
    existing = await get_graph(db, book_id_str)
    if existing is not None:
        return existing
    chapters = await load_chapters(db, book_id_str)
    if not chapters:
        raise GraphError("这本书还没有章节，先新建一章再进入故事画布", 409)
    target = chapter_id or str(chapters[0].id)
    if str(chapter_id or "") and not any(str(c.id) == str(chapter_id) for c in chapters):
        raise GraphError("章节不存在或不属于这本书", 404)
    graph = StoryGraph(
        book_id=uuid.UUID(book_id_str), revision=1, premise=(premise or "").strip() or None,
        view_state={}, chapter_flags={},
    )
    db.add(graph)
    await db.flush()
    if first_scene:
        await _add_node(db, graph, {
            **first_scene, "kind": S.KIND_SCENE, "chapter_id": target,
            "direction_state": S.DIRECTION_PROPOSED, "origin": first_scene.get("origin") or S.ORIGIN_AI,
        }, chapters, nodes=[], edges=[])
    await db.commit()
    await db.refresh(graph)
    return graph


# ============================================================
# 视野（不递增结构 revision）
# ============================================================

async def save_view(db, graph: StoryGraph, body: Dict[str, Any]) -> Dict[str, Any]:
    """保存画布位置/缩放/折叠/面板/当前节点：只写 view_state 与软引用 current_node_id。"""
    view = copy.deepcopy(graph.view_state) if isinstance(graph.view_state, dict) else {}
    if "current_node_id" in body:
        cid = body.get("current_node_id")
        if cid is not None:
            node = await db.get(StoryNode, cid)
            if node is None or str(node.graph_id) != str(graph.id):
                raise GraphError("当前节点不存在或不属于这张图", 404)
            view["current_node_id"] = str(cid)
            graph.current_node_id = node.id
        else:
            view["current_node_id"] = None
            graph.current_node_id = None
    positions = body.get("positions")
    if isinstance(positions, dict):
        pos_map = dict(view.get("positions") or {})
        changed: List[StoryNode] = []
        for nid, xy in positions.items():
            if not isinstance(xy, (list, tuple)) or len(xy) != 2:
                continue
            try:
                x, y = float(xy[0]), float(xy[1])
            except (TypeError, ValueError):
                continue
            pos_map[str(nid)] = [x, y]
            node = await db.get(StoryNode, nid)
            if node is not None and str(node.graph_id) == str(graph.id):
                node.pos_x, node.pos_y = x, y
                changed.append(node)
        view["positions"] = pos_map
    for key in ("viewport", "collapsed", "panel", "layer", "ai_bar_collapsed"):
        if key in body:
            view[key] = body[key]
    graph.view_state = view
    await db.commit()
    await db.refresh(graph)
    return {"revision": graph.revision, "view_state": view}


# ============================================================
# changes：作者确认的结构事务
# ============================================================

def _clean_node_fields(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise GraphError("node 必须是对象", 422)
    bad = [k for k in raw if k in _FORBIDDEN_NODE_FIELDS]
    if bad:
        if "content_state" in bad:
            raise GraphError("正文状态不能直接指定：它由真实正文、保存结果与候选采纳决定", 422, code="content_state_forbidden")
        raise GraphError(f"字段不可直接修改：{'、'.join(bad)}", 422)
    out: Dict[str, Any] = {}
    if "kind" in raw:
        kind = str(raw.get("kind") or "").strip().lower()
        if kind not in S.NODE_KINDS:
            raise GraphError("kind 只能是 scene（场景）或 beat（内部节点）", 422)
        out["kind"] = kind
    for key, limit in (("title", 300), ("summary", 2000), ("change", 2000), ("goal", 2000),
                       ("entry_state", 2000), ("reason", 2000)):
        if key in raw:
            out[key] = S.clean_text(raw.get(key), limit)
    # 标题留空的真实后果（22 文档 P1-6）：自动取事件短句，而不是留一个「无题场景」
    if "title" in raw and not out["title"] and out.get("summary"):
        out["title"] = out["summary"].split("\n")[0][:30]
    if "participants" in raw:
        out["participants"] = S.clean_participants(raw.get("participants"))
    for key in ("preserve", "withhold"):
        if key in raw:
            out[key] = S.clean_str_list(raw.get(key))
    if "visual" in raw:
        out["visual"] = S.clean_visual(raw.get("visual"))
    if "target_chars" in raw:
        out["target_chars"] = S.clean_target_chars(raw.get("target_chars"))
    if "beat_kind" in raw:
        out["beat_kind"] = S.clean_beat_kind(raw.get("beat_kind"))
    if "direction_state" in raw:
        out["direction_state"] = S.clean_direction(raw.get("direction_state"))
    if "origin" in raw:
        out["origin"] = S.ORIGIN_AI if str(raw.get("origin")) == S.ORIGIN_AI else S.ORIGIN_AUTHOR
    return out


async def _children(db, parent_id) -> List[StoryNode]:
    """子内部节点（显式查询——async 会话里不得惰性加载 relationship）。"""
    return list((await db.execute(
        select(StoryNode).where(StoryNode.parent_id == parent_id)
    )).scalars().all())


async def _add_node(db, graph: StoryGraph, raw: Dict[str, Any], chapters: Sequence[Chapter],
                    nodes: Sequence[StoryNode], edges: Sequence[StoryEdge], resolve=None) -> StoryNode:
    fields = _clean_node_fields(raw)
    kind = fields.pop("kind", S.KIND_SCENE)
    direction = fields.pop("direction_state", S.DIRECTION_PROPOSED)
    origin = fields.pop("origin", S.ORIGIN_AUTHOR)
    parent: Optional[StoryNode] = None
    chapter_id: Optional[str] = None
    if kind == S.KIND_BEAT:
        pid = resolve(raw.get("parent_id")) if (resolve and raw.get("parent_id")) else raw.get("parent_id")
        if not pid:
            raise GraphError("场景层内部节点必须挂在一场戏下（parent_id）", 422)
        parent = await db.get(StoryNode, pid)
        if parent is None or str(parent.graph_id) != str(graph.id):
            raise GraphError("parent_id 不存在或不属于这张图", 404)
        if parent.kind != S.KIND_SCENE:
            raise GraphError("内部节点不能再嵌套内部节点", 422)
        chapter_id = str(parent.chapter_id) if parent.chapter_id else None
        siblings = [n for n in nodes if n.parent_id == parent.id]
        position = max([int(n.position or 0) for n in siblings] + [-1]) + 1
    else:
        if raw.get("parent_id"):
            raise GraphError("作品层场景不能有 parent_id", 422)
        cid = resolve(raw.get("chapter_id")) if (resolve and raw.get("chapter_id")) else raw.get("chapter_id")
        if cid:
            if not any(str(c.id) == str(cid) for c in chapters):
                raise GraphError("章节不存在或不属于这本书", 404)
            chapter_id = str(cid)
        elif direction == S.DIRECTION_APPROVED:
            raise GraphError("已确认的场景必须归属一章（chapter_id）", 422)
        same = [n for n in nodes if n.kind == S.KIND_SCENE and str(n.chapter_id or "") == (chapter_id or "")]
        position = max([int(n.position or 0) for n in same] + [-1]) + 1
    if kind == S.KIND_SCENE and direction == S.DIRECTION_APPROVED and not chapter_id:
        raise GraphError("已确认的场景必须归属一章", 422)
    scene_count = sum(1 for n in nodes if n.kind == S.KIND_SCENE and str(n.chapter_id or "") == (chapter_id or ""))
    node = StoryNode(
        book_id=graph.book_id, graph_id=graph.id, chapter_id=uuid.UUID(chapter_id) if chapter_id else None,
        parent_id=parent.id if parent else None, kind=kind,
        title=fields.get("title") or ("" if kind == S.KIND_BEAT else f"第 {scene_count + 1} 场"),
        summary=fields.get("summary") or "",
        change=fields.get("change") or None,
        goal=fields.get("goal") or None,
        entry_state=fields.get("entry_state") or None,
        reason=fields.get("reason") or None,
        participants=fields.get("participants") or [],
        preserve=fields.get("preserve") or [],
        withhold=fields.get("withhold") or [],
        visual=fields.get("visual"),
        target_chars=fields.get("target_chars"),
        beat_kind=fields.get("beat_kind") if kind == S.KIND_BEAT else None,
        origin=origin, direction_state=direction, content_state=S.CONTENT_EMPTY,
        revision=1, position=position,
        pos_x=80.0 + scene_count * 320.0,
        pos_y=120.0 if direction == S.DIRECTION_APPROVED else 120.0 + 220.0,
    )
    db.add(node)
    await db.flush()
    return node


async def _get_node(db, graph: StoryGraph, node_id: Any, *, field: str = "node_id") -> StoryNode:
    try:
        nid = uuid.UUID(str(node_id))
    except (ValueError, TypeError, AttributeError):
        raise GraphError(f"{field} 无效", 422)
    node = await db.get(StoryNode, nid)
    if node is None or str(node.graph_id) != str(graph.id):
        raise GraphError("节点不存在或不属于这张图", 404)
    return node


async def _get_edge(db, graph: StoryGraph, edge_id: Any) -> StoryEdge:
    try:
        eid = uuid.UUID(str(edge_id))
    except (ValueError, TypeError, AttributeError):
        raise GraphError("edge_id 无效", 422)
    edge = await db.get(StoryEdge, eid)
    if edge is None or str(edge.graph_id) != str(graph.id):
        raise GraphError("连线不存在或不属于这张图", 404)
    return edge


def _ensure_edge(db, graph: StoryGraph, src: StoryNode, dst: StoryNode, *, kind: str = S.EDGE_SEQUENCE,
                 direction: str = S.DIRECTION_APPROVED, edges: Sequence[StoryEdge]) -> StoryEdge:
    for e in edges:
        if (e.source_node_id == src.id and e.target_node_id == dst.id and e.kind == kind):
            e.direction_state = direction
            e.revision = int(e.revision or 1) + 1
            return e
    edge = StoryEdge(book_id=graph.book_id, graph_id=graph.id, source_node_id=src.id, target_node_id=dst.id,
                     kind=kind, direction_state=direction, revision=1)
    db.add(edge)
    edges.append(edge)
    return edge


def _check_cycle(edges: Sequence[StoryEdge]) -> None:
    cyc = S.find_cycle([S.edge_dict(e) for e in edges])
    if cyc:
        raise GraphError("顺序连线不能成环：请把其中一条改为候选分支或参照关联", 409, code="cycle")


async def _latest_nodes_edges(db, graph: StoryGraph) -> Tuple[List[StoryNode], List[StoryEdge]]:
    await db.flush()
    return await load_nodes(db, str(graph.id)), await load_edges(db, str(graph.id))


def _chapter_hash(chapter: Chapter) -> str:
    return content_hash(chapter.content_text or "")


def _require_content_hash(body: Dict[str, Any], chapter: Chapter, *, what: str) -> None:
    expected = body.get("base_content_hash")
    if not expected:
        raise GraphError(f"{what}会改变正文：正文版本缺失，请先保存正文并刷新后再试", 409, code="content_hash_required")
    if expected != _chapter_hash(chapter):
        raise GraphError("正文在别处被修改过（稿纸未保存的改动或并发保存）：请先保存并刷新后再试", 409, code="content_hash_mismatch")


def content_matches(expected_html: str):
    """Chapter.content_text 的 CAS 条件：空稿在库里是 NULL（从未保存）也要命中。"""
    from sqlalchemy import or_

    if expected_html == "":
        return or_(Chapter.content_text.is_(None), Chapter.content_text == "")
    return Chapter.content_text == expected_html


async def _cas_content(db, chapter: Chapter, expected_html: str, new_html: str) -> None:
    """Chapter CAS：仅当正文仍是刚才读到的原值时才落盘（同事务由调用方提交图结构）。"""
    new_draft = new_html if chapter.draft_text is not None else None
    cas = await db.execute(
        _sa_update(Chapter)
        .where(Chapter.id == chapter.id)
        .where(content_matches(expected_html))
        .values(content_text=new_html, draft_text=new_draft)
    )
    if (getattr(cas, "rowcount", 1) or 0) != 1:
        raise GraphError("写入正文时检测到正文被并发修改，本次操作未生效（你的稿子没动）", 409, code="cas_conflict")
    chapter.content_text = new_html
    chapter.draft_text = new_draft


async def _make_snapshot(db, graph: StoryGraph, *, reason: str, chapter: Optional[Chapter], label: str,
                         related_node_ids: Sequence[str]) -> StoryWorkspaceSnapshot:
    nodes, edges = await _latest_nodes_edges(db, graph)
    snap = StoryWorkspaceSnapshot(
        book_id=graph.book_id, graph_id=graph.id,
        chapter_id=chapter.id if chapter is not None else None,
        reason=reason, label=(label or "").strip() or None,
        graph_payload={
            "revision": graph.revision,
            "current_node_id": (graph.view_state or {}).get("current_node_id") if isinstance(graph.view_state, dict) else None,
            "nodes": [S.node_dict(n) for n in nodes],
            "edges": [S.edge_dict(e) for e in edges],
        },
        chapter_content=chapter.content_text if chapter is not None else None,
        related_node_ids=[str(x) for x in related_node_ids],
    )
    db.add(snap)
    await db.flush()
    return snap


def _same_value(old: Any, new: Any) -> bool:
    """字段是否真变（None 与空串等价；列表按元素比较）。"""
    if old is None and (new is None or new == "" or new == []):
        return True
    if new is None and (old is None or old == "" or old == []):
        return True
    return old == new


def _mark_review(node: StoryNode, reason: str) -> bool:
    if node.content_state in S.WRITTEN_STATES and not (
        node.content_state == S.CONTENT_NEEDS_REVIEW and (node.needs_review_reason or "").startswith(OWNERSHIP_PREFIX)
    ):
        node.content_state = S.CONTENT_NEEDS_REVIEW
        node.needs_review_reason = reason
        return True
    return False


async def _rebuild_chapter_order(db, graph: StoryGraph, chapter_id: str, new_order: Sequence[str],
                                 nodes: Sequence[StoryNode], edges: List[StoryEdge]) -> List[StoryEdge]:
    """按显式顺序重建同章 approved 场景间的 sequence 边（「明确先后」的唯一落地面）。

    相邻对：无 approved 边则建；路径成员之间跨位的 approved sequence 边删除
    （它们只会制造歧义）。不在 new_order 里的节点边不动。
    """
    by_id = {str(n.id) for n in nodes}
    order = [str(x) for x in new_order if str(x) in by_id]
    node_map = {str(n.id): n for n in nodes}
    order_set = set(order)
    to_delete: List[StoryEdge] = []
    adjacent = set(zip(order, order[1:]))
    for e in list(edges):
        s, t = str(e.source_node_id), str(e.target_node_id)
        if e.kind == S.EDGE_SEQUENCE and s in order_set and t in order_set and (s, t) not in adjacent:
            to_delete.append(e)
    for e in to_delete:
        edges.remove(e)
        await db.delete(e)
    for s, t in adjacent:
        _ensure_edge(db, graph, node_map[s], node_map[t], edges=edges)
    for i, nid in enumerate(order):
        node_map[nid].position = i
    return edges


async def apply_changes(db, graph: StoryGraph, body: Dict[str, Any]) -> Dict[str, Any]:
    """作者确认的结构事务：校验悬空/跨书/跨图/自指/成环/层级，正文变更操作
    先快照再 Chapter CAS，冲突 409。返回最新图载荷。"""
    async with graph_lock(str(graph.id)):
        await db.refresh(graph)
        base_rev = body.get("base_revision")
        ops = body.get("operations")
        if not isinstance(base_rev, int):
            raise GraphError("base_revision 必须是整数（图结构版本）", 422)
        if not isinstance(ops, list) or not ops:
            raise GraphError("operations 必须是非空数组", 422)
        if int(base_rev) != int(graph.revision):
            raise GraphError("图结构已被别处修改（另一窗口或晚到的操作）：请刷新后再试", 409, code="revision_conflict")
        chapters = {str(c.id): c for c in await load_chapters(db, str(graph.book_id))}
        nodes, edges = await load_nodes(db, str(graph.id)), await load_edges(db, str(graph.id))
        # 先按真实场景块一致化（稿纸直写后图状态可能滞后；改动判定以现稿为准）
        for node, state, reason in reconcile_states(nodes, chapters):
            node.content_state = state
            node.needs_review_reason = reason
        temp_ids: Dict[str, str] = {}
        structural = False
        results: List[Dict[str, Any]] = []

        def _resolve(nid: Any) -> str:
            return temp_ids.get(str(nid), str(nid))

        for raw in ops:
            if not isinstance(raw, dict) or not raw.get("op"):
                raise GraphError("每个操作都需要 op 字段", 422)
            op = str(raw["op"])
            if op == "add_node":
                node = await _add_node(db, graph, raw.get("node") or {}, list(chapters.values()), nodes, edges, resolve=_resolve)
                if raw.get("node", {}).get("client_id"):
                    temp_ids[str(raw["node"]["client_id"])] = str(node.id)
                nodes.append(node)
                structural = True
                results.append({"op": op, "node_id": str(node.id)})
            elif op == "update_node":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                if node.kind == S.KIND_BEAT and node.content_state == S.CONTENT_ACCEPTED:
                    # 已完成前缀锁定（设计 §9.4）：accepted 步骤的普通编辑/删除/重排必须由服务端拒绝
                    raise GraphError("这一步已经写入进度，不能再改：可以修改后续步骤，或在正文里直接修改",
                                     409, code="accepted_beat_locked")
                fields = _clean_node_fields(raw.get("fields") or {})
                fields.pop("kind", None)
                fields.pop("direction_state", None)
                if node.kind == S.KIND_BEAT and fields.pop("chapter_id", None):
                    raise GraphError("内部节点的章归属跟随所属场景，不能单独改", 422)
                direction_changed = any(
                    k in fields and not _same_value(getattr(node, k, None), fields.get(k))
                    for k in S.DIRECTION_FIELDS
                )
                for k, v in fields.items():
                    setattr(node, k, v)
                node.revision = int(node.revision or 1) + 1
                if direction_changed and node.kind == S.KIND_SCENE:
                    _mark_review(node, "你改变了这一场的方向；正文是按旧方向写的，请确认是否重写")
                    nd, ed = await _latest_nodes_edges(db, graph)
                    _mark_downstream(db, node, nd, ed, chapters, f"前文「{node.title or '无题场景'}」的方向改变了")
                structural = True
                results.append({"op": op, "node_id": str(node.id), "revision": node.revision})
            elif op == "set_direction":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                await _set_direction(db, graph, node, raw.get("direction_state"), chapters, nodes, edges)
                structural = True
                results.append({"op": op, "node_id": str(node.id), "direction_state": node.direction_state})
            elif op == "approve_next":
                info = await _approve_next(db, graph, raw, chapters, nodes, edges, _resolve)
                structural = True
                results.append({"op": op, **info})
            elif op in ("reorder_node", "set_chapter_order"):
                info = await _reorder(db, graph, op, raw, body, chapters, nodes, edges, _resolve)
                structural = True
                results.append({"op": op, **info})
            elif op == "add_edge":
                src = await _get_node(db, graph, _resolve(raw.get("source_node_id")), field="source_node_id")
                dst = await _get_node(db, graph, _resolve(raw.get("target_node_id")), field="target_node_id")
                if src.id == dst.id:
                    raise GraphError("连线不能自指", 422)
                if src.kind != dst.kind:
                    raise GraphError("连线只能连接同层对象（场景连场景、内部节点连内部节点）", 422)
                kind = str(raw.get("kind") or S.EDGE_SEQUENCE)
                if kind not in S.EDGE_KINDS:
                    raise GraphError("kind 只能是 sequence / parallel / reference", 422)
                direction = S.clean_direction(raw.get("direction_state"), S.DIRECTION_PROPOSED)
                edge = _ensure_edge(db, graph, src, dst, kind=kind, direction=direction, edges=edges)
                await db.flush()
                if kind == S.EDGE_SEQUENCE:
                    _check_cycle(edges)
                structural = True
                results.append({"op": op, "edge_id": str(edge.id)})
            elif op == "update_edge":
                edge = await _get_edge(db, graph, raw.get("edge_id"))
                if "direction_state" in raw:
                    edge.direction_state = S.clean_direction(raw["direction_state"])
                if "kind" in raw:
                    kind = str(raw["kind"])
                    if kind not in S.EDGE_KINDS:
                        raise GraphError("kind 只能是 sequence / parallel / reference", 422)
                    edge.kind = kind
                edge.revision = int(edge.revision or 1) + 1
                if edge.kind == S.EDGE_SEQUENCE:
                    _check_cycle(edges)
                structural = True
                results.append({"op": op, "edge_id": str(edge.id)})
            elif op == "remove_edge":
                edge = await _get_edge(db, graph, raw.get("edge_id"))
                edges.remove(edge)
                await db.delete(edge)
                structural = True
                results.append({"op": op, "edge_id": str(edge.id)})
            elif op == "remove_node":
                info = await _remove_node(db, graph, raw, body, chapters, nodes, edges, _resolve)
                structural = True
                results.append({"op": op, **info})
            elif op in ("duplicate_scene", "split_scene", "merge_scene"):
                info = await _content_op(db, graph, op, raw, body, chapters, nodes, edges, _resolve)
                structural = True
                results.append({"op": op, **info})
            elif op == "accept_node":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                if node.kind == S.KIND_BEAT:
                    # 亲笔进度确认：只认当前第一个未写步骤，不改正文、不跳步、不认可整场
                    info = await _accept_beat_progress(db, graph, node)
                    structural = True
                    results.append({"op": op, **info})
                    continue
                ch = chapters.get(str(node.chapter_id)) if node.chapter_id else None
                if ch is None:
                    raise GraphError("该场景未归属章节，不能认可正文", 409)
                block, st = SB.unique_block(ch.content_text or "", str(node.id))
                if block is None or not SB.visible_chars(SB.scene_inner(ch.content_text or "", block)):
                    raise GraphError("这一场还没有正文（或正文归属失效），先写下或整理后再认可", 409)
                node.content_state = S.CONTENT_ACCEPTED
                node.needs_review_reason = None
                node.revision = int(node.revision or 1) + 1
                structural = True
                results.append({"op": op, "node_id": str(node.id), "content_state": node.content_state})
            elif op == "reset_beat_progress":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                info = await _reset_beat_progress(db, graph, node)
                structural = True
                results.append({"op": op, **info})
            elif op == "acknowledge_review":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                if node.content_state != S.CONTENT_NEEDS_REVIEW:
                    raise GraphError("这一场不在需复核状态", 409)
                if (node.needs_review_reason or "").startswith(OWNERSHIP_PREFIX):
                    raise GraphError("正文归属问题需要重新指定归属或改为只保留方向，不能「已知并继续」", 409)
                ch = chapters.get(str(node.chapter_id)) if node.chapter_id else None
                block, _st = SB.unique_block((ch.content_text if ch else "") or "", str(node.id))
                if block is None:
                    raise GraphError("这一场没有可用的正文，无法标记无需修改", 409)
                # 部分完成的逐步场景「按新方向继续」只能回到 draft；若仍有剩余步骤，
                # 置 accepted 会把后续 write_step / write_remaining 全部封死。旧场景没有
                # 已确认步骤前缀时仍维持原行为回 accepted（设计 §7.1）。
                child_dicts = [S.node_dict(b) for b in await _children(db, node.id)]
                continue_partial = PG.has_step_progress(child_dicts) and bool(PG.remaining_beats(child_dicts))
                node.content_state = S.CONTENT_DRAFT if continue_partial else S.CONTENT_ACCEPTED
                node.needs_review_reason = None
                node.revision = int(node.revision or 1) + 1
                structural = True
                results.append({"op": op, "node_id": str(node.id), "content_state": node.content_state})
            elif op == "resolve_ownership":
                node = await _get_node(db, graph, _resolve(raw.get("node_id")))
                info = await _resolve_ownership(db, graph, node, raw, body, chapters)
                structural = True
                results.append({"op": op, **info})
            elif op == "set_scene_text":
                # 画布亲笔写作落稿：同一 Chapter 事实源 + CAS；不是结构变化（不递增图版本，
                # 正文哈希已足以让旧候选失效）
                info = await _set_scene_text(db, graph, raw, body, chapters, _resolve)
                results.append({"op": op, **info})
            elif op == "set_premise":
                graph.premise = S.clean_text(raw.get("premise"), 2000) or None
                structural = True
                results.append({"op": op})
            else:
                raise GraphError(f"未知操作：{op}", 422)

        # ---- 整体校验：成环 / 悬空 / 层级 ----
        await db.flush()
        nodes, edges = await _latest_nodes_edges(db, graph)
        node_ids = {str(n.id) for n in nodes}
        for e in edges:
            if str(e.source_node_id) not in node_ids or str(e.target_node_id) not in node_ids:
                raise GraphError("存在悬空连线（端点节点已被删除）", 409)
            if e.source_node_id == e.target_node_id:
                raise GraphError("存在自指连线", 409)
        _check_cycle(edges)
        for n in nodes:
            if n.kind == S.KIND_BEAT and (n.parent_id is None or str(n.parent_id) not in node_ids):
                raise GraphError("内部节点必须挂在一场戏下", 409)
        if structural:
            graph.revision = int(graph.revision or 1) + 1
        await db.commit()
        await db.refresh(graph)
        payload = await load_graph_payload(db, graph)
        payload["results"] = results
        return payload


async def _set_scene_text(db, graph: StoryGraph, raw: Dict[str, Any], body: Dict[str, Any],
                          chapters: Dict[str, Chapter], _resolve) -> Dict[str, Any]:
    """亲笔写当前场：把编辑器里的内文写进该场的场景块（已有唯一块 → 替换；没有 →
    只允许在创作前沿创建：末尾追加或插在前一个已写场景之后）。要求 base_content_hash。

    空内容保留场景块（归属保留，content_state 回 empty）。节点已 approved 且不在
    需复核；归属重复/嵌套 → 拒绝（不猜范围）。
    """
    node = await _get_node(db, graph, _resolve(raw.get("node_id")))
    if node.kind != S.KIND_SCENE or not node.chapter_id:
        raise G.GraphError("只有归属某一章的作品层场景可以写正文", 422)
    if node.direction_state != S.DIRECTION_APPROVED:
        raise GraphError("这一场还是建议、尚未确认方向：先确认方向再写", 409, code="not_approved")
    chapter = chapters.get(str(node.chapter_id))
    if chapter is None:
        raise GraphError("章节不存在或不属于这本书", 404)
    html = raw.get("html")
    if not isinstance(html, str):
        raise GraphError("html 必须是字符串", 422)
    if SB.contains_scene_markers(html) or "<section" in html.lower():
        raise GraphError("正文里不能带场景标识（那是归属元数据，由系统写入）", 422)
    inner = html.strip()
    current = chapter.content_text or ""
    _require_content_hash(body, chapter, what="亲笔写这一场")
    ownership = SB.ownership_status(SB.parse_scene_blocks(current), str(node.id))["status"]
    if ownership == "ok":
        new_html = SB.replace_scene_inner(current, str(node.id), inner)
    elif ownership == "missing":
        node_dicts = [S.node_dict(n) for n in await load_nodes(db, str(graph.id))]
        edge_dicts = [S.edge_dict(e) for e in await load_edges(db, str(graph.id))]
        res = S.chapter_path(node_dicts, edge_dicts, str(chapter.id))
        if res["ambiguous"]:
            raise GraphError("这一章的场景顺序还不明确：先「明确先后」再写", 409, code="ambiguous_order")
        node_map = {n["id"]: n for n in node_dicts}
        if str(node.id) not in res["order"]:
            raise GraphError("这一场还没有接进正式路径：用「选定这个方向」把它接到前一场之后", 409, code="not_in_path")
        if not S.is_chapter_frontier(str(node.id), res["order"], node_map):
            raise GraphError("前面的场景还没有写或需要复核：按顺序先处理它们，再写这一场", 409, code="not_frontier")
        order = res["order"]
        idx = order.index(str(node.id))

        def written(x: str) -> bool:
            return node_map.get(x, {}).get("content_state") in S.WRITTEN_STATES

        if not any(written(x) for x in order[idx + 1:]):
            new_html = SB.append_scene_section(current, str(node.id), inner)
        else:
            anchor = next((p for p in reversed(order[:idx])
                           if written(p) and SB.ownership_status(SB.parse_scene_blocks(current), p)["status"] == "ok"), None)
            new_html = (SB.insert_scene_section_after(current, anchor, str(node.id), inner) if anchor
                        else SB.prepend_scene_section(current, str(node.id), inner))
            if new_html is None:
                raise GraphError("前一场在正文里的场景块不是唯一的，无法安全插入；请先整理正文", 409, code="ownership_invalid")
    else:
        raise GraphError("这一场在正文里的场景归属不是唯一的，无法安全写入；请先整理正文", 409, code="ownership_invalid")
    await _cas_content(db, chapter, current, new_html)
    # 正文态由真实场景块驱动：空内容保留归属回 empty，否则 draft（亲笔草稿）
    has_text = SB.visible_chars(inner) > 0
    node.content_state = S.CONTENT_DRAFT if has_text else S.CONTENT_EMPTY
    if (node.needs_review_reason or "").startswith(OWNERSHIP_PREFIX):
        node.needs_review_reason = None
    return {"node_id": str(node.id), "content_state": node.content_state, "content_hash": content_hash(new_html)}


async def _set_direction(db, graph: StoryGraph, node: StoryNode, direction: Any,
                         chapters: Dict[str, Chapter], nodes: Sequence[StoryNode], edges: Sequence[StoryEdge]) -> None:
    target = S.clean_direction(direction, default="")
    if not target:
        raise GraphError("direction_state 只能是 proposed / approved / discarded / superseded", 422)
    if node.kind == S.KIND_BEAT and node.content_state == S.CONTENT_ACCEPTED and target in (
            S.DIRECTION_DISCARDED, S.DIRECTION_SUPERSEDED, S.DIRECTION_PROPOSED):
        raise GraphError("这一步已经写入进度，不能删除或退回建议：可以修改后续步骤，或在正文里直接修改",
                         409, code="accepted_beat_locked")
    if node.kind == S.KIND_SCENE and target == S.DIRECTION_APPROVED and not node.chapter_id:
        raise GraphError("已确认的场景必须归属一章", 422)
    node.direction_state = target
    node.revision = int(node.revision or 1) + 1
    if target == S.DIRECTION_APPROVED and node.kind == S.KIND_SCENE:
        # 只批准节点不改边：正式路径仍要求边 approved——由作者「明确先后」或
        # approve_next 接线；这里只做提醒（results 不带，载荷 paths.ambiguous 可见）
        pass


def _mark_downstream(db, node: StoryNode, nodes: Sequence[StoryNode], edges: Sequence[StoryEdge],
                     chapters: Dict[str, Chapter], reason: str) -> List[str]:
    node_dicts = [S.node_dict(n) for n in nodes]
    node_map = {n["id"]: n for n in node_dicts}
    order = S.formal_paths(node_dicts, [S.edge_dict(e) for e in edges],
                           [(cid, int(c.chapter_number or 0)) for cid, c in chapters.items()])["order"]
    affected: List[str] = []
    orm_map = {str(n.id): n for n in nodes}
    for nid in S.downstream_written(str(node.id), order, node_map):
        target = orm_map.get(nid)
        if target is not None and _mark_review(target, reason):
            affected.append(nid)
    return affected


async def _approve_next(db, graph: StoryGraph, raw: Dict[str, Any], chapters: Dict[str, Chapter],
                        nodes: Sequence[StoryNode], edges: List[StoryEdge], _resolve) -> Dict[str, Any]:
    """选定一个候选分支：节点 approved + 从「出发场」到它的 sequence 边 approved。

    出发场缺省 = 同章创作前沿。出发场原有的已确认未写后继 → 退回候选
    （proposed，保留灵感）；原有已写后继 → 改接到新场之后并列需复核（正文不自动改）。
    章内无出发场（空章）而已有已写首位场景 → 新场排到它之前（插入），该场需复核。
    """
    node = await _get_node(db, graph, _resolve(raw.get("node_id")))
    if node.kind != S.KIND_SCENE:
        raise GraphError("只有作品层场景可以选定为下一步", 422)
    if not node.chapter_id:
        first = next(iter(sorted(chapters.values(), key=lambda c: c.chapter_number)), None)
        if first is None:
            raise GraphError("这本书还没有章节", 409)
        node.chapter_id = first.id
    cid = str(node.chapter_id)
    node_dicts = [S.node_dict(n) for n in nodes]
    order = S.chapter_path(node_dicts, [S.edge_dict(e) for e in edges], cid)["order"]
    node_map = {n["id"]: n for n in node_dicts}
    frm: Optional[StoryNode] = None
    if raw.get("from_node_id"):
        frm = await _get_node(db, graph, _resolve(raw.get("from_node_id")), field="from_node_id")
        if frm.kind != S.KIND_SCENE or str(frm.chapter_id) != cid:
            raise GraphError("出发场必须是同一章的作品层场景", 422)
    elif order:
        # 缺省接到章路径末尾（最新确认的场景之后），而不是「第一个未写场景」：作者连续
        # 确认多场时若都接到同一个未写前沿，后一场会把前一场挤成候选（实机验收踩坑）。
        # 已写场重排/改接语义由 from_node_id 显式给出时才触发。
        # 被确认的场若已在拓扑序里（多个起点造成的歧义头），接到它之外的最后一場之后，
        # 不能接到自己（自指成环）。
        tail = [x for x in order if x != str(node.id)]
        frm = await db.get(StoryNode, uuid.UUID(tail[-1])) if tail else None
    affected: List[str] = []
    node.direction_state = S.DIRECTION_APPROVED
    node.revision = int(node.revision or 1) + 1
    orm_map = {str(n.id): n for n in nodes}
    if frm is not None:
        _ensure_edge(db, graph, frm, node, edges=edges)
        for e in list(edges):
            if str(e.source_node_id) == str(frm.id) and e.kind == S.EDGE_SEQUENCE \
                    and e.direction_state == S.DIRECTION_APPROVED and str(e.target_node_id) != str(node.id):
                succ = orm_map.get(str(e.target_node_id))
                if succ is None:
                    continue
                if succ.content_state == S.CONTENT_EMPTY:
                    # 原未写后继退回候选（保留灵感）；它下游的已确认连线一并退回候选，
                    # 否则下游场景会变成「已确认却接不上路径」的孤儿
                    succ.direction_state = S.DIRECTION_PROPOSED
                    e.direction_state = S.DIRECTION_PROPOSED
                    for e2 in list(edges):
                        if str(e2.source_node_id) == str(succ.id) and e2.kind == S.EDGE_SEQUENCE \
                                and e2.direction_state == S.DIRECTION_APPROVED:
                            e2.direction_state = S.DIRECTION_PROPOSED
                else:
                    # 已写后继：改接在新场之后（新场是中间插入），后继需复核
                    e.source_node_id = node.id
                    e.revision = int(e.revision or 1) + 1
                    if _mark_review(succ, f"「{node.title or '新场'}」被插入到这一场之前，请确认衔接"):
                        affected.append(str(succ.id))
        position = int(frm.position or 0)
        for n in nodes:
            if n.kind == S.KIND_SCENE and str(n.chapter_id or "") == cid and int(n.position or 0) > position \
                    and n.id != node.id:
                n.position = int(n.position or 0) + 1
        node.position = position + 1
    else:
        for head_id in order:
            head = orm_map.get(head_id)
            if head is None or str(head.id) == str(node.id):
                continue
            has_incoming = any(str(e.target_node_id) == head_id and e.kind == S.EDGE_SEQUENCE
                               and e.direction_state == S.DIRECTION_APPROVED for e in edges)
            if has_incoming:
                continue
            if head.content_state == S.CONTENT_EMPTY and head.direction_state == S.DIRECTION_APPROVED:
                head.direction_state = S.DIRECTION_PROPOSED
            elif head.content_state in S.WRITTEN_STATES:
                _ensure_edge(db, graph, node, head, edges=edges)
                if _mark_review(head, f"「{node.title or '新场'}」被插入到这一场之前，请确认衔接"):
                    affected.append(str(head.id))
            break
        node.position = 0
        for n in nodes:
            if n.kind == S.KIND_SCENE and str(n.chapter_id or "") == cid and n.id != node.id:
                n.position = int(n.position or 0) + 1
    await db.flush()
    _check_cycle(edges)
    return {"node_id": str(node.id), "from_node_id": str(frm.id) if frm else None, "needs_review": affected}


async def _reorder(db, graph: StoryGraph, op: str, raw: Dict[str, Any], body: Dict[str, Any],
                   chapters: Dict[str, Chapter], nodes: Sequence[StoryNode], edges: List[StoryEdge], _resolve) -> Dict[str, Any]:
    """明确先后：未写节点只改图序；已写场景的位置变化 → 快照 + 正文段落随之移动
    （Chapter CAS）+ 新位置之后的已写场景需复核。"""
    node_dicts = [S.node_dict(n) for n in nodes]
    if op == "reorder_node":
        node = await _get_node(db, graph, _resolve(raw.get("node_id")))
        if node.kind != S.KIND_SCENE or not node.chapter_id:
            raise GraphError("只有归属某一章的作品层场景可以重排", 422)
        cid = str(node.chapter_id)
        before, after = raw.get("before_node_id"), raw.get("after_node_id")
        if bool(before) == bool(after):
            raise GraphError("需要提供 before_node_id 或 after_node_id 之一", 422)
        anchor_id = _resolve(before or after)
        anchor = await _get_node(db, graph, anchor_id, field="before_node_id/after_node_id")
        if str(anchor.chapter_id) != cid:
            raise GraphError("重排的位置必须在同一章内", 422)
        current = S.chapter_path(node_dicts, [S.edge_dict(e) for e in edges], cid)["order"]
        approved = [str(n.id) for n in nodes if n.kind == S.KIND_SCENE and str(n.chapter_id or "") == cid
                    and n.direction_state == S.DIRECTION_APPROVED]
        base = [x for x in current if x in approved]
        if str(node.id) not in approved:
            raise GraphError("该场景不是已确认场景，先确认方向再排顺序", 409)
        if anchor_id not in approved:
            raise GraphError("参照场景不是已确认场景", 409)
        lst = [x for x in base if x != str(node.id)]
        if anchor_id in lst:
            idx = lst.index(anchor_id) + (0 if before else 1)
            lst.insert(idx, str(node.id))
        else:
            lst.insert(0 if before else len(lst), str(node.id))
        new_order = lst
    else:
        cid = str(raw.get("chapter_id") or "")
        if cid not in chapters:
            raise GraphError("chapter_id 不存在或不属于这本书", 404)
        new_order = [_resolve(x) for x in (raw.get("order") or [])]
        if len(set(new_order)) != len(new_order):
            raise GraphError("order 里有重复节点", 422)
        for nid in new_order:
            n = await _get_node(db, graph, nid, field="order")
            if n.kind != S.KIND_SCENE or str(n.chapter_id or "") != cid:
                raise GraphError("order 里的节点必须是同一章的作品层场景", 422)
            if n.direction_state != S.DIRECTION_APPROVED:
                raise GraphError("order 里只能排已确认场景（候选分支请先选定）", 409)
    # 新旧序里已写场景的相对顺序是否变化
    state_of = {n["id"]: n.get("content_state") for n in node_dicts}
    old_written = [x for x in S.chapter_path(node_dicts, [S.edge_dict(e) for e in edges], cid)["order"]
                   if state_of.get(x) in S.WRITTEN_STATES]
    new_written = [x for x in new_order if state_of.get(x) in S.WRITTEN_STATES]
    order_changed = old_written != new_written
    chapter = chapters[cid]
    moved_html = None
    if order_changed:
        _require_content_hash(body, chapter, what="已写场重排")
        await _make_snapshot(db, graph, reason="reorder", chapter=chapter,
                             label=raw.get("label") or "", related_node_ids=new_written)
        moved_html = await _move_written_sections(chapter.content_text or "", new_order, node_dicts)
    edges = await _rebuild_chapter_order(db, graph, cid, new_order, nodes, edges)
    affected: List[str] = []
    if order_changed:
        await _cas_content(db, chapter, chapter.content_text or "", moved_html)
        orm_map = {str(n.id): n for n in nodes}
        first_moved = next((i for i, (a, b) in enumerate(zip(old_written, new_written)) if a != b), None)
        if first_moved is not None:
            for nid in new_written[first_moved + 1:]:
                t = orm_map.get(nid)
                if t is not None and _mark_review(t, "前面的场景顺序变了，请确认这一场的衔接"):
                    affected.append(nid)
    return {"chapter_id": cid, "order": new_order, "content_moved": order_changed, "needs_review": affected}


async def _move_written_sections(html: str, new_order: Sequence[str], node_dicts: Sequence[Dict[str, Any]]) -> str:
    """按新图序重排正文里的已写场景块（未归属亲笔块原地保留）。"""
    present = [nid for nid in new_order if SB.ownership_status(SB.parse_scene_blocks(html), nid)["status"] == "ok"]
    if len(present) < 2:
        return html
    current = SB.scene_ids_in_order(html)
    present_in_doc = [x for x in current if x in present]
    if present_in_doc == present:
        return html
    result = html
    for i in range(1, len(present)):
        result = SB.move_scene_section(result, present[i], after_node_id=present[i - 1])
        if result is None:
            raise GraphError("正文里的场景归属不是唯一的，无法安全重排；请先整理正文", 409, code="ownership_invalid")
    return result


async def _remove_node(db, graph: StoryGraph, raw: Dict[str, Any], body: Dict[str, Any],
                       chapters: Dict[str, Chapter], nodes: Sequence[StoryNode], edges: List[StoryEdge], _resolve) -> Dict[str, Any]:
    node = await _get_node(db, graph, _resolve(raw.get("node_id")))
    if node.kind == S.KIND_BEAT and node.content_state == S.CONTENT_ACCEPTED:
        raise GraphError("这一步已经写入进度，不能删除：可以修改后续步骤，或在正文里直接修改",
                         409, code="accepted_beat_locked")
    written = node.content_state in S.WRITTEN_STATES
    chapter = chapters.get(str(node.chapter_id)) if node.chapter_id else None
    block, st = (SB.unique_block(chapter.content_text or "", str(node.id)) if chapter else (None, {"status": "missing"}))
    has_text = block is not None and bool(SB.visible_chars(SB.scene_inner(chapter.content_text or "", block)))
    incoming = [e for e in edges if str(e.target_node_id) == str(node.id) and e.kind == S.EDGE_SEQUENCE
                and e.direction_state != S.DIRECTION_DISCARDED]
    if written or has_text:
        action = raw.get("content_action")
        if action not in ("keep", "delete"):
            raise GraphError(
                "这一场已有正文：删除图节点与删除正文是两个独立决定——请选择「保留文字为普通正文」"
                "（content_action=keep）或「连正文一起删除」（content_action=delete）", 409, code="content_decision_required",
            )
        if has_text and action in ("keep", "delete"):
            # 删除已写场：无论文字去留，图结构（节点/边/内部步骤）都会变——先快照再执行
            if action == "delete":
                _require_content_hash(body, chapter, what="删除已写场")
            await _make_snapshot(db, graph, reason="delete_written", chapter=chapter, label=raw.get("label") or "",
                                 related_node_ids=[str(node.id)])
            if action == "delete":
                new_html = SB.remove_scene_section(chapter.content_text or "", str(node.id))
            else:
                new_html = SB.clear_scene_section_keep_text(chapter.content_text or "", str(node.id))
            if new_html is None:
                raise GraphError("正文里的场景归属不是唯一的，无法安全删除；请先整理正文", 409, code="ownership_invalid")
            await _cas_content(db, chapter, chapter.content_text or "", new_html)
    # 子内部节点随父删除（cascade）；边随端点删除（FK CASCADE）
    for e in list(edges):
        if str(e.source_node_id) == str(node.id) or str(e.target_node_id) == str(node.id):
            edges.remove(e)
            await db.delete(e)
    nodes.remove(node)
    for child in await _children(db, node.id):
        await db.delete(child)
    await db.delete(node)
    await db.flush()
    _check_cycle(edges)
    return {"node_id": str(node.id), "content_action": raw.get("content_action") if (written or has_text) else None,
            "had_incoming": len(incoming)}


async def _resolve_ownership(db, graph: StoryGraph, node: StoryNode, raw: Dict[str, Any], body: Dict[str, Any],
                             chapters: Dict[str, Chapter]) -> Dict[str, Any]:
    """归属处理：keep_direction（只保留方向，正文留作普通正文）/ rebind（把第 N 个
    未归属亲笔块绑定为这一场的正文）。"""
    action = raw.get("action")
    chapter = chapters.get(str(node.chapter_id)) if node.chapter_id else None
    if action == "keep_direction":
        # 正文里若还有唯一场景块：摘掉标识、文字留作普通正文（需正文版本保护）
        if chapter is not None:
            block, _st = SB.unique_block(chapter.content_text or "", str(node.id))
            if block is not None:
                _require_content_hash(body, chapter, what="改为只保留方向")
                new_html = SB.clear_scene_section_keep_text(chapter.content_text or "", str(node.id))
                await _cas_content(db, chapter, chapter.content_text or "", new_html)
        node.content_state = S.CONTENT_EMPTY
        node.needs_review_reason = None
        node.revision = int(node.revision or 1) + 1
        return {"node_id": str(node.id), "action": action, "content_state": node.content_state}
    if action == "rebind":
        if chapter is None:
            raise GraphError("该场景未归属章节，不能绑定正文", 409)
        try:
            block_index = int(raw.get("block_index"))
        except (TypeError, ValueError):
            raise GraphError("rebind 需要 block_index（未归属正文块序号）", 422)
        _require_content_hash(body, chapter, what="重新指定归属")
        new_html = SB.rebind_unowned_block(chapter.content_text or "", block_index, str(node.id))
        if new_html is None:
            raise GraphError("未归属正文块不存在，或这一场在正文里已有场景块", 409)
        await _cas_content(db, chapter, chapter.content_text or "", new_html)
        node.content_state = S.CONTENT_ACCEPTED
        node.needs_review_reason = None
        node.revision = int(node.revision or 1) + 1
        return {"node_id": str(node.id), "action": action, "content_state": node.content_state}
    raise GraphError("action 只能是 keep_direction 或 rebind", 422)


async def _accept_beat_progress(db, graph: StoryGraph, beat: StoryNode) -> Dict[str, Any]:
    """作者明确「这一步我已亲笔写好」：只把当前第一个未写步骤置 accepted。

    要求（设计 §6 / §9.4）：父场景 approved、在 Chapter 里有唯一且非空的正文块；
    不识别、不修改任何正文；不能跳步；scene 保持 draft（不自动认可整场）。
    """
    if beat.parent_id is None:
        raise GraphError("只有场景内部的步骤能确认写作进度", 422)
    scene = await db.get(StoryNode, beat.parent_id)
    if scene is None or str(scene.graph_id) != str(graph.id) or scene.kind != S.KIND_SCENE:
        raise GraphError("这一步的所属场景不存在或不属于这张图", 404)
    if beat.direction_state != S.DIRECTION_APPROVED:
        raise GraphError("这一步还是建议、尚未确认：先在步骤里保留为已确认步骤", 409, code="beat_not_approved")
    if scene.direction_state != S.DIRECTION_APPROVED:
        raise GraphError("这一场还没有确认方向：先确认方向再确认步骤进度", 409, code="not_approved")
    if beat.content_state == S.CONTENT_ACCEPTED:
        raise GraphError("这一步已经确认过了，不需要重复确认", 409, code="already_accepted")
    if scene.content_state == S.CONTENT_ACCEPTED:
        raise GraphError("这一场已经认可：步骤进度只作计划，不再逐步确认", 409, code="scene_accepted")
    chapter = await db.get(Chapter, scene.chapter_id) if scene.chapter_id else None
    if chapter is None or str(chapter.book_id) != str(graph.book_id):
        raise GraphError("这一场没有归属章节，不能确认步骤进度", 409)
    block, _st = SB.unique_block(chapter.content_text or "", str(scene.id))
    if block is None or SB.visible_chars(SB.scene_inner(chapter.content_text or "", block)) <= 0:
        raise GraphError(
            "这一场的正文里没有唯一且非空的场景块：先确保正文已保存，或「重新核对步骤进度」后再确认",
            409, code="progress_untrusted",
        )
    rows = await _children(db, scene.id)
    approved = sorted(
        [r for r in rows if r.direction_state == S.DIRECTION_APPROVED],
        key=lambda r: (int(r.position or 0), str(r.created_at), str(r.id)),
    )
    current = next((r for r in approved if r.content_state != S.CONTENT_ACCEPTED), None)
    if current is None or str(current.id) != str(beat.id):
        raise GraphError("只能确认当前第一个还没写的步骤，不能跳过前面的步骤", 409, code="beat_out_of_order")
    beat.content_state = S.CONTENT_ACCEPTED
    beat.revision = int(beat.revision or 1) + 1
    return {"node_id": str(beat.id), "parent_id": str(scene.id), "content_state": beat.content_state,
            "writing_scope": PG.SCOPE_BEAT}


async def _reset_beat_progress(db, graph: StoryGraph, scene: StoryNode) -> Dict[str, Any]:
    """显式修复步骤进度（设计 §6 / §9.4）：仅在正文丢失/清空导致进度不可信时，
    把本场 approved 步骤的 content_state 重置为 empty；正文一字不动。"""
    if scene.kind != S.KIND_SCENE:
        raise GraphError("reset_beat_progress 只作用于作品层场景", 422)
    if not scene.chapter_id:
        raise GraphError("这一场没有归属章节，不能核对步骤进度", 409)
    chapter = await db.get(Chapter, scene.chapter_id)
    if chapter is None or str(chapter.book_id) != str(graph.book_id):
        raise GraphError("章节不存在或不属于这本书", 404)
    block, _st = SB.unique_block(chapter.content_text or "", str(scene.id))
    has_text = block is not None and SB.visible_chars(SB.scene_inner(chapter.content_text or "", block)) > 0
    rows = await _children(db, scene.id)
    approved = [r for r in rows if r.direction_state == S.DIRECTION_APPROVED]
    accepted = [r for r in approved if r.content_state == S.CONTENT_ACCEPTED]
    if not accepted:
        raise GraphError("这一场还没有步骤进度需要核对", 409, code="no_step_progress")
    if has_text:
        raise GraphError("正文与步骤进度一致，不需要重新核对；正文没有动", 409, code="progress_trusted")
    for row in approved:
        row.content_state = S.CONTENT_EMPTY
        row.revision = int(row.revision or 1) + 1
    if scene.content_state in (S.CONTENT_ACCEPTED, S.CONTENT_NEEDS_REVIEW):
        scene.content_state = S.CONTENT_EMPTY
        scene.needs_review_reason = None
    scene.revision = int(scene.revision or 1) + 1
    return {"node_id": str(scene.id), "reset_beat_ids": [str(r.id) for r in accepted],
            "content_state": scene.content_state, "writing_scope": PG.SCOPE_BEAT}


def _mark_after_insert(node_dicts, nodes, order, idx, new_node) -> List[str]:
    """中间插入（前面有已写场景之后、后面还有已写场景）→ 后面的已写场景需复核。"""
    state_of = {n["id"]: n.get("content_state") for n in node_dicts}
    if idx < 0 or not any(state_of.get(x) in S.WRITTEN_STATES for x in order[: idx + 1]):
        return []
    orm = {str(n.id): n for n in nodes}
    affected: List[str] = []
    for nid in order[idx + 1:]:
        t = orm.get(nid)
        if t is not None and _mark_review(t, f"「{new_node.title or '新场'}」被插入到这一场之前，请确认衔接"):
            affected.append(nid)
    return affected

async def _content_op(db, graph: StoryGraph, op: str, raw: Dict[str, Any], body: Dict[str, Any],
                      chapters: Dict[str, Chapter], nodes: Sequence[StoryNode], edges: List[StoryEdge], _resolve) -> Dict[str, Any]:
    """复制 / 拆分 / 合并：正文与图同事务（快照 → 改正文 CAS → 改图）。"""
    node = await _get_node(db, graph, _resolve(raw.get("node_id")))
    if node.kind != S.KIND_SCENE or not node.chapter_id:
        raise GraphError("只有归属某一章的作品层场景可以做这个操作", 422)
    chapter = chapters[str(node.chapter_id)]
    cid = str(node.chapter_id)
    html = chapter.content_text or ""
    block, st = SB.unique_block(html, str(node.id))
    if block is None:
        raise GraphError("这一场在正文里的场景归属不是唯一的，无法安全处理；请先整理正文", 409, code="ownership_invalid")
    _require_content_hash(body, chapter, what={"duplicate_scene": "复制场景", "split_scene": "拆分场景", "merge_scene": "合并场景"}[op])
    await _make_snapshot(db, graph, reason={"duplicate_scene": "duplicate", "split_scene": "split", "merge_scene": "merge"}[op],
                         chapter=chapter, label=raw.get("label") or "", related_node_ids=[str(node.id)])
    node_dicts = [S.node_dict(n) for n in nodes]
    order = S.chapter_path(node_dicts, [S.edge_dict(e) for e in edges], cid)["order"]
    idx = order.index(str(node.id)) if str(node.id) in order else -1
    if op in ("duplicate_scene", "split_scene"):
        if op == "split_scene":
            try:
                para = int(raw.get("paragraph_index"))
            except (TypeError, ValueError):
                raise GraphError("split_scene 需要 paragraph_index", 422)
            parts = SB._split_top_level_blocks(SB.scene_inner(html, block))
            if para <= 0 or para >= len(parts):
                raise GraphError("拆分位置越界（要落在这一场的段落之间）", 409)
        # 先建节点拿到稳定标识，再用同一标识写正文容器（节点 UUID 与正文归属必须一致）
        new_node = await _add_node(db, graph, {
            **({"title": (node.title or "") + "（副本）", "summary": node.summary or "", "change": node.change or "",
               "goal": node.goal or "", "entry_state": node.entry_state or "", "reason": node.reason or "",
               "participants": list(node.participants or []), "preserve": list(node.preserve or []),
               "withhold": list(node.withhold or []),
               "visual": dict(node.visual) if isinstance(node.visual, dict) else None}
              if op == "duplicate_scene" else {"title": f"{node.title or ''}（后半）", "summary": ""}),
            "target_chars": node.target_chars, "chapter_id": cid,
            "direction_state": node.direction_state, "origin": S.ORIGIN_AUTHOR,
        }, list(chapters.values()), nodes, edges)
        new_node.content_state = S.CONTENT_DRAFT
        nodes.append(new_node)
        if op == "duplicate_scene":
            new_html = SB.insert_scene_section_after(html, str(node.id), str(new_node.id), SB.scene_inner(html, block))
            if new_html is None:
                raise GraphError("无法定位这一场的正文", 409)
        else:
            out = SB.split_scene_section(html, str(node.id), str(new_node.id), para)
            if out is None:
                raise GraphError("这一场的正文归属不是唯一的，无法安全拆分", 409, code="ownership_invalid")
            new_html, _tail = out
        await _cas_content(db, chapter, html, new_html)
        if idx >= 0 and node.direction_state == S.DIRECTION_APPROVED:
            new_order = list(order[: idx + 1]) + [str(new_node.id)] + list(order[idx + 1:])
            edges = await _rebuild_chapter_order(db, graph, cid, new_order, nodes, edges)
        affected = _mark_after_insert(node_dicts, nodes, order, idx, new_node)
        return {"node_id": str(node.id), "new_node_id": str(new_node.id), "needs_review": affected}
    # merge
    target = await _get_node(db, graph, _resolve(raw.get("into_node_id")), field="into_node_id")
    if target.kind != S.KIND_SCENE or str(target.chapter_id) != cid or target.id == node.id:
        raise GraphError("合并目标必须是同一章的另一个作品层场景", 422)
    out = SB.merge_scene_sections(html, str(node.id), str(target.id))
    if out is None:
        raise GraphError("两场的正文归属不是唯一的，无法安全合并；请先整理正文", 409, code="ownership_invalid")
    new_html, merged = out
    await _cas_content(db, chapter, html, new_html)
    for child in await _children(db, node.id):
        child.parent_id = target.id
    for e in list(edges):
        if str(e.source_node_id) == str(node.id):
            if target.id != e.target_node_id:
                e.source_node_id = target.id
            else:
                edges.remove(e)
                await db.delete(e)
        elif str(e.target_node_id) == str(node.id):
            if target.id != e.source_node_id:
                e.target_node_id = target.id
            else:
                if e in edges:
                    edges.remove(e)
                await db.delete(e)
    if node.content_state in S.WRITTEN_STATES:
        target.content_state = node.content_state if target.content_state == S.CONTENT_EMPTY else (
            S.CONTENT_NEEDS_REVIEW if node.content_state == S.CONTENT_NEEDS_REVIEW else target.content_state)
        if target.content_state == S.CONTENT_NEEDS_REVIEW:
            target.needs_review_reason = "合并进来的场景原本需要复核"
    nodes.remove(node)
    await db.flush()  # 先落边的改接（UPDATE），再删节点（DB CASCADE 只带走仍指向它的边）
    await db.delete(node)
    await db.flush()
    _check_cycle(edges)
    return {"node_id": str(node.id), "into_node_id": str(target.id)}


# ============================================================
# 快照：列 / 建 / 恢复
# ============================================================

async def list_snapshots(db, graph: StoryGraph) -> List[Dict[str, Any]]:
    rows = (await db.execute(
        select(StoryWorkspaceSnapshot).where(StoryWorkspaceSnapshot.graph_id == graph.id)
        .order_by(StoryWorkspaceSnapshot.created_at.desc()).limit(50)
    )).scalars().all()
    return [snapshot_dict(s) for s in rows]


async def create_snapshot(db, graph: StoryGraph, *, chapter_id: Optional[str], reason: str, label: str,
                          related_node_ids: Sequence[str]) -> Dict[str, Any]:
    if reason not in SNAPSHOT_REASONS:
        raise GraphError("reason 只能是：" + "、".join(SNAPSHOT_REASONS), 422)
    chapter = None
    if chapter_id:
        chapter = await db.get(Chapter, chapter_id)
        if chapter is None or str(chapter.book_id) != str(graph.book_id):
            raise GraphError("章节不存在或不属于这本书", 404)
    async with graph_lock(str(graph.id)):
        snap = await _make_snapshot(db, graph, reason=reason, chapter=chapter, label=label, related_node_ids=related_node_ids)
        await db.commit()
        await db.refresh(snap)
        return snapshot_dict(snap)


_RESTORE_FIELDS = ("kind", "beat_kind", "title", "summary", "change", "goal", "entry_state", "reason",
                   "participants", "preserve", "withhold", "visual", "target_chars", "origin",
                   "direction_state", "position", "pos_x", "pos_y")


async def restore_snapshot(db, graph: StoryGraph, snapshot_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """恢复操作快照：先保护当前状态（新快照），再把图结构与（可选）章正文恢复。

    正文恢复只在 base_content_hash 与当前正文一致时执行（先保存再恢复）；
    现存但不在快照里的节点不物理删除（可能有正文）→ 标 discarded，正文原样。
    """
    try:
        sid = uuid.UUID(str(snapshot_id))
    except (ValueError, TypeError, AttributeError):
        raise GraphError("snapshot_id 无效", 422)
    snap = await db.get(StoryWorkspaceSnapshot, sid)
    if snap is None or str(snap.graph_id) != str(graph.id):
        raise GraphError("快照不存在或不属于这张图", 404)
    if snap.restored_at is not None:
        raise GraphError("这份快照已经恢复过；请从快照列表选择其他快照或先新建当前快照", 409)
    async with graph_lock(str(graph.id)):
        await db.refresh(graph)
        chapters = {str(c.id): c for c in await load_chapters(db, str(graph.book_id))}
        current_chapter = chapters.get(str(snap.chapter_id)) if snap.chapter_id else None
        if current_chapter is not None and snap.chapter_content is not None:
            _require_content_hash(body, current_chapter, what="恢复快照")
        backup = await _make_snapshot(db, graph, reason="restore_backup", chapter=current_chapter, label="",
                                      related_node_ids=list(snap.related_node_ids or []))
        will_restore_content = current_chapter is not None and snap.chapter_content is not None
        payload = snap.graph_payload if isinstance(snap.graph_payload, dict) else {}
        old_nodes = payload.get("nodes") or []
        old_edges = payload.get("edges") or []
        nodes = await load_nodes(db, str(graph.id))
        by_id = {str(n.id): n for n in nodes}
        kept: set = set()
        parent_links: List[Tuple[StoryNode, Any]] = []
        for nd in old_nodes:
            n = by_id.get(str(nd.get("id")))
            if n is None:
                n = StoryNode(book_id=graph.book_id, graph_id=graph.id, id=uuid.UUID(str(nd["id"])),
                              chapter_id=uuid.UUID(str(nd["chapter_id"])) if nd.get("chapter_id") else None,
                              content_state=S.CONTENT_EMPTY)
                db.add(n)
                by_id[str(n.id)] = n
                nodes.append(n)
            for f in _RESTORE_FIELDS:
                if f in nd:
                    setattr(n, f, nd.get(f))
            if nd.get("chapter_id"):
                n.chapter_id = uuid.UUID(str(nd["chapter_id"]))
            if will_restore_content:
                # 图状态与章正文成对恢复：正文态随之回到快照时刻
                n.content_state = nd.get("content_state") or S.CONTENT_EMPTY
                n.needs_review_reason = nd.get("needs_review_reason")
                n.revision = int(nd.get("revision") or 1)
            parent_links.append((n, nd.get("parent_id")))
            kept.add(str(n.id))
        for n in nodes:
            if str(n.id) not in kept and n.direction_state != S.DIRECTION_DISCARDED:
                n.direction_state = S.DIRECTION_DISCARDED
        await db.flush()
        for n, pid in parent_links:
            n.parent_id = uuid.UUID(str(pid)) if pid and str(pid) in kept else None
        existing_edges = await load_edges(db, str(graph.id))
        old_edge_ids = {str(e.get("id")) for e in old_edges}
        for e in existing_edges:
            if str(e.id) not in old_edge_ids:
                await db.delete(e)
        await db.flush()
        for ed in old_edges:
            e = await db.get(StoryEdge, uuid.UUID(str(ed["id"])))
            if e is None:
                e = StoryEdge(book_id=graph.book_id, graph_id=graph.id, id=uuid.UUID(str(ed["id"])))
                db.add(e)
            e.source_node_id = uuid.UUID(str(ed["source_node_id"]))
            e.target_node_id = uuid.UUID(str(ed["target_node_id"]))
            e.kind = ed.get("kind") or S.EDGE_SEQUENCE
            e.direction_state = ed.get("direction_state") or S.DIRECTION_PROPOSED
            e.revision = int(ed.get("revision") or 1)
        content_restored = False
        if will_restore_content:
            await _cas_content(db, current_chapter, current_chapter.content_text or "", snap.chapter_content)
            content_restored = True
        if payload.get("current_node_id"):
            view = copy.deepcopy(graph.view_state) if isinstance(graph.view_state, dict) else {}
            view["current_node_id"] = payload["current_node_id"]
            graph.view_state = view
        graph.revision = int(graph.revision or 1) + 1
        snap.restored_at = _now()
        await db.commit()
        await db.refresh(graph)
        out = await load_graph_payload(db, graph)
        out["restore"] = {"snapshot_id": str(snap.id), "protective_snapshot_id": str(backup.id),
                          "content_restored": content_restored}
        return out


# ============================================================
# 旧数据迁移：大纲 / 短篇 run
# ============================================================

_OUTLINE_CHAPTER_RE = re.compile(r"^\s*第\s*([0-9一二三四五六七八九十百零〇两]+)\s*[章回节]")


async def import_outline(db, graph: StoryGraph, *, chapter_id: Optional[str]) -> Dict[str, Any]:
    """书级大纲（Book.outline 纯文本）→ 作品层候选场景（proposed，不碰正文）。

    「第N章」标题行切章（按章号匹配本书章节，匹配不到归到指定章/第一章）；
    每个非空行一张候选卡：标题取前 60 字，摘要取整行。作者逐个确认方向。
    """
    from backend.models import Book

    book = await db.get(Book, graph.book_id)
    outline = (book.outline if book is not None else "") or ""
    chapters = await load_chapters(db, str(graph.book_id))
    if not chapters:
        raise GraphError("这本书还没有章节", 409)
    by_number = {int(c.chapter_number or 0): c for c in chapters}
    default_chapter = chapters[0]
    if chapter_id:
        default_chapter = next((c for c in chapters if str(c.id) == str(chapter_id)), None) or default_chapter
    current = default_chapter
    created: List[str] = []
    async with graph_lock(str(graph.id)):
        nodes, edges = await load_nodes(db, str(graph.id)), await load_edges(db, str(graph.id))
        for line in outline.splitlines():
            text = line.strip().lstrip("#*- \t•")
            if not text:
                continue
            m = _OUTLINE_CHAPTER_RE.match(text)
            if m and len(text) <= 40:
                token = m.group(1)
                try:
                    num = int(token)
                except ValueError:
                    num = _cn_num(token)
                current = by_number.get(num, current)
                continue
            node = await _add_node(db, graph, {
                "title": text[:60], "summary": text[:2000], "chapter_id": str(current.id),
                "direction_state": S.DIRECTION_PROPOSED, "origin": S.ORIGIN_AI,
            }, chapters, nodes, edges)
            nodes.append(node)
            created.append(str(node.id))
        graph.revision = int(graph.revision or 1) + 1
        await db.commit()
        await db.refresh(graph)
        payload = await load_graph_payload(db, graph)
        payload["imported"] = {"kind": "outline", "node_ids": created}
        return payload


def _cn_num(token: str) -> int:
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    units = {"十": 10, "百": 100}
    total, cur = 0, 0
    for ch in token:
        if ch in digits:
            cur = digits[ch]
        elif ch in units:
            total += (cur or 1) * units[ch]
            cur = 0
    return total + cur


async def import_short_story(db, graph: StoryGraph, run) -> Dict[str, Any]:
    """旧短篇 run 显式导入：plan.scenes → 场景节点（approved），content_cards →
    内部节点（approved），场景顺序 → sequence 边。

    正文定位：仅当旧检查点与 Chapter 当前正文一致且各 done 场有偏移时，一次性
    用偏移做受校验的场景标识迁移（逐场核对原文后包 section）；否则只导入剧情与
    摘要，不伪造正文定位——章里已有的文字作为未归属亲笔正文保留，作者可逐场
    重新指定归属。旧 run 不动，保持可回读。
    """
    from backend.services.workflows.short_story import state as SS

    chapter = await db.get(Chapter, run.chapter_id)
    if chapter is None or str(chapter.book_id) != str(graph.book_id):
        raise GraphError("短篇运行的章节不存在或不属于这本书", 404)
    plan = run.plan if isinstance(run.plan, dict) else {}
    scenes = [s for s in (plan.get("scenes") or []) if isinstance(s, dict)]
    if not scenes:
        raise GraphError("这个短篇运行没有可导入的分场计划", 409)
    state = SS.ensure_story_state(run.story_state)
    content = chapter.content_text or ""
    can_migrate_text = SS.checkpoint_matches(state, content) and bool(content.strip()) and all(
        (state["scenes"].get(s.get("id") or "", {}) or {}).get("status") != "done"
        or isinstance((state["scenes"].get(s.get("id") or "", {}) or {}).get("html_start"), int)
        for s in scenes
    )
    chapters = await load_chapters(db, str(graph.book_id))
    async with graph_lock(str(graph.id)):
        nodes, edges = await load_nodes(db, str(graph.id)), await load_edges(db, str(graph.id))
        created: List[str] = []
        prev: Optional[StoryNode] = None
        for scene in scenes:
            n = await _add_node(db, graph, {
                "title": str(scene.get("title") or "")[:300] or "场景",
                "summary": S.clean_text(scene.get("goal"))[:2000],
                "change": "", "entry_state": S.clean_text(scene.get("entry_state"))[:2000] or None,
                "withhold": S.clean_str_list(scene.get("withhold")),
                "target_chars": scene.get("target_chars") or scene.get("budget_chars") or None,
                "chapter_id": str(chapter.id), "direction_state": S.DIRECTION_APPROVED, "origin": S.ORIGIN_AI,
            }, chapters, nodes, edges)
            nodes.append(n)
            created.append(str(n.id))
            for card in scene.get("content_cards") or []:
                if not isinstance(card, dict):
                    continue
                b = await _add_node(db, graph, {
                    "kind": S.KIND_BEAT, "parent_id": str(n.id), "beat_kind": card.get("kind"),
                    "title": str(card.get("title") or "")[:300],
                    "summary": S.clean_text(card.get("summary"))[:2000],
                    "change": S.clean_text(card.get("change"))[:2000] or None,
                    "participants": card.get("participants"), "preserve": card.get("preserve"),
                    "direction_state": S.DIRECTION_APPROVED, "origin": S.ORIGIN_AI,
                }, chapters, nodes, edges)
                nodes.append(b)
            if prev is not None:
                _ensure_edge(db, graph, prev, n, edges=edges)
            prev = n
        migrated = False
        if can_migrate_text:
            # 受校验的一次性标识迁移：每个 done 场按旧偏移取原文，核对后包 section
            rebuilt = ""
            cursor = 0
            ok = True
            for scene in scenes:
                rec = state["scenes"].get(scene.get("id") or "", {}) or {}
                if rec.get("status") != "done":
                    continue
                start, end = int(rec["html_start"]), int(rec["html_end"])
                if not (cursor <= start <= end <= len(content)):
                    ok = False
                    break
                rebuilt += content[cursor:start]
                rebuilt += SB.build_scene_section(created[scenes.index(scene)], content[start:end])
                cursor = end
            if ok:
                rebuilt += content[cursor:]
                await _cas_content(db, chapter, content, rebuilt)
                for scene in scenes:
                    rec = state["scenes"].get(scene.get("id") or "", {}) or {}
                    if rec.get("status") == "done":
                        target = next(n for n in nodes if str(n.id) == created[scenes.index(scene)])
                        target.content_state = S.CONTENT_ACCEPTED
                migrated = True
        if not migrated and content.strip():
            flags = copy.deepcopy(graph.chapter_flags) if isinstance(graph.chapter_flags, dict) else {}
            flags[str(chapter.id)] = {**(flags.get(str(chapter.id)) or {}), "unassigned_run_id": str(run.id)}
            graph.chapter_flags = flags
        graph.revision = int(graph.revision or 1) + 1
        await db.commit()
        await db.refresh(graph)
        payload = await load_graph_payload(db, graph)
        payload["imported"] = {"kind": "short_story", "run_id": str(run.id), "node_ids": created,
                               "text_migrated": migrated}
        return payload


# ============================================================
# 导出：纯正文 Markdown / 文字分镜参考
# ============================================================

async def export_markdown(db, graph: StoryGraph, kind: str) -> Dict[str, Any]:
    from backend.models import Book

    if kind not in ("manuscript", "storyboard"):
        raise GraphError("kind 只能是 manuscript（纯正文）或 storyboard（分镜参考）", 422)
    book = await db.get(Book, graph.book_id)
    chapters = await load_chapters(db, str(graph.book_id))
    nodes = await load_nodes(db, str(graph.id))
    edges = await load_edges(db, str(graph.id))
    title = (book.title if book is not None else "") or "未命名"
    if kind == "manuscript":
        parts = [f"# {title}"]
        for c in chapters:
            head = c.title or c.chapter_name or f"第{c.chapter_number}章"
            parts.append(f"## {head}")
            md = SB.html_to_markdown(c.content_text or "")
            if md:
                parts.append(md)
        content = "\n\n".join(parts) + "\n"
        filename = f"{title}-正文.md"
        return {"kind": kind, "filename": filename, "content": content,
                "chapters": len(chapters), "chars": sum(SB.plain_chars(c.content_text) for c in chapters),
                "scene_markers_removed": ("<section" not in content and not SB.contains_scene_markers(content))}
    # storyboard：只消费作者确认（approved）的作品层与场景层内容
    node_dicts = [S.node_dict(n) for n in nodes]
    chapter_order = [(str(c.id), int(c.chapter_number or 0)) for c in chapters]
    paths = S.formal_paths(node_dicts, [S.edge_dict(e) for e in edges], chapter_order)
    node_map = {n["id"]: n for n in node_dicts}
    beats_by_parent: Dict[str, List[Dict[str, Any]]] = {}
    for n in node_dicts:
        if n["kind"] == S.KIND_BEAT and n["parent_id"]:
            beats_by_parent.setdefault(n["parent_id"], []).append(n)
    chapter_titles = {str(c.id): (c.title or c.chapter_name or f"第{c.chapter_number}章") for c in chapters}
    parts = [f"# {title} · 分镜参考", "",
             "> 文字分镜参考：按作者确认的作品层与场景层整理，只含有画面依据的内容；"
             "未写场景标「未写」，不伪造地点与镜头。", ""]
    scene_no = 0
    written = 0
    cards = 0
    for cid, _num in chapter_order:
        order = paths["by_chapter"].get(cid, {}).get("order", [])
        if not order:
            continue
        parts.append(f"## {chapter_titles.get(cid, '')}")
        parts.append("")
        for nid in order:
            n = node_map.get(nid)
            if n is None:
                continue
            scene_no += 1
            is_written = n.get("content_state") in S.WRITTEN_STATES
            written += 1 if is_written else 0
            visual = n.get("visual") or {}
            cast = "、".join(p.get("name", "") for p in (n.get("participants") or []) if isinstance(p, dict))
            lines = [f"### 场 {scene_no:02d} · {n.get('title') or '无题'}"]
            meta = []
            if visual.get("location"):
                meta.append(f"地点：{visual['location']}")
            if cast:
                meta.append(f"人物：{cast}")
            meta.append("正文：已写" if is_written else "正文：未写")
            lines.append("｜".join(meta))
            lines.append("")
            if n.get("summary"):
                lines.append(f"事件：{n['summary']}")
            if n.get("change"):
                lines.append(f"变化：{n['change']}")
            if visual.get("focus"):
                lines.append(f"画面重点：{visual['focus']}")
            lines.append("")
            beats = S.ordered_beats(beats_by_parent.get(nid, []))
            if beats:
                for i, b in enumerate(beats, 1):
                    bv = b.get("visual") or {}
                    kind_label = S.BEAT_KIND_LABELS.get(b.get("beat_kind") or "plot", "推进")
                    desc = bv.get("visible_action") or b.get("summary") or b.get("title") or ""
                    inner_meta = [f"{i:02d} {kind_label}"]
                    if bv.get("location"):
                        inner_meta.append(bv["location"])
                    names = "、".join(p.get("name", "") for p in (b.get("participants") or []) if isinstance(p, dict))
                    if names:
                        inner_meta.append(names)
                    if kind_label == "反应" and not bv.get("visible_action"):
                        inner_meta.append("内心反应")
                    lines.append(f"- {'｜'.join(inner_meta)}：{desc}")
                    if bv.get("focus"):
                        lines.append(f"  - 画面重点：{bv['focus']}")
                    cards += 1
            else:
                lines.append("（这一场还没有展开内部画面）")
            lines.append("")
            parts.extend(lines)
    content = "\n".join(parts).rstrip() + "\n"
    return {"kind": kind, "filename": f"{title}-分镜参考.md", "content": content,
            "scenes": scene_no, "written_scenes": written, "cards": cards}


# ============================================================
# 章旗标：检查需重新运行
# ============================================================

def flag_recheck(graph: StoryGraph, chapter_id: str, note: str) -> None:
    flags = copy.deepcopy(graph.chapter_flags) if isinstance(graph.chapter_flags, dict) else {}
    cid = str(chapter_id)
    flags[cid] = {**(flags.get(cid) or {}), RECHECK_KEY: True, "recheck_note": note,
                  "recheck_at": datetime.now(timezone.utc).isoformat()}
    graph.chapter_flags = flags


async def clear_recheck(db, graph: StoryGraph, chapter_id: str) -> Dict[str, Any]:
    chapters = {str(c.id) for c in await load_chapters(db, str(graph.book_id))}
    if str(chapter_id) not in chapters:
        raise GraphError("章节不存在或不属于这本书", 404)
    flags = copy.deepcopy(graph.chapter_flags) if isinstance(graph.chapter_flags, dict) else {}
    entry = dict(flags.get(str(chapter_id)) or {})
    entry.pop(RECHECK_KEY, None)
    entry.pop("recheck_note", None)
    entry.pop("recheck_at", None)
    flags[str(chapter_id)] = entry
    graph.chapter_flags = flags
    await db.commit()
    return {"chapter_id": str(chapter_id), "needs_recheck": False}
