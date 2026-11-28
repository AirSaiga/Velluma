# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——图结构纯函数（无 IO）：状态枚举、正式路径推导、成环/悬空校验、
创作前沿、节点字段清洗与快照形态。

正式路径（「接着发生」的主线）唯一推导口径：

    边与两端节点均 approved 的 sequence 边 → 同章内做拓扑排序
    （同层多起点/成环 = 歧义，只报告不自动选边）→ 各章路径按章序拼接。

候选分支 = proposed 节点 + proposed sequence 边：只批准节点而边未批准、
或只批准边而端点仍是建议，都不进入正式路径与生成输入。

对拍：services/story_graph/test_structure.py。
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ============================================================
# 枚举（唯一权威）
# ============================================================

KIND_SCENE = "scene"
KIND_BEAT = "beat"
NODE_KINDS = (KIND_SCENE, KIND_BEAT)

BEAT_KINDS = ("plot", "reaction", "atmosphere", "transition")
BEAT_KIND_LABELS = {"plot": "推进", "reaction": "反应", "atmosphere": "氛围", "transition": "过渡"}

DIRECTION_PROPOSED = "proposed"
DIRECTION_APPROVED = "approved"
DIRECTION_DISCARDED = "discarded"
DIRECTION_SUPERSEDED = "superseded"
DIRECTION_STATES = (DIRECTION_PROPOSED, DIRECTION_APPROVED, DIRECTION_DISCARDED, DIRECTION_SUPERSEDED)

CONTENT_EMPTY = "empty"
CONTENT_DRAFT = "draft"
CONTENT_ACCEPTED = "accepted"
CONTENT_NEEDS_REVIEW = "needs_review"
CONTENT_STATES = (CONTENT_EMPTY, CONTENT_DRAFT, CONTENT_ACCEPTED, CONTENT_NEEDS_REVIEW)
# 有真实正文的态（empty 之外）
WRITTEN_STATES = (CONTENT_DRAFT, CONTENT_ACCEPTED, CONTENT_NEEDS_REVIEW)

EDGE_SEQUENCE = "sequence"
EDGE_PARALLEL = "parallel"
EDGE_REFERENCE = "reference"
EDGE_KINDS = (EDGE_SEQUENCE, EDGE_PARALLEL, EDGE_REFERENCE)

ORIGIN_AUTHOR = "author"
ORIGIN_AI = "ai"

# 正文字节预算：默认与上下限（作者可改；超 1.6 倍触发压缩，见 candidates）
DEFAULT_TARGET_CHARS = 900
MIN_TARGET_CHARS = 100
MAX_TARGET_CHARS = 6000

# 正文相关字段：改动这些 = 「改变该场方向」→ 自身与后场需复核
DIRECTION_FIELDS = ("title", "summary", "change", "goal", "entry_state", "reason", "withhold")
# 画面/节奏字段：改动不触发需复核
VISUAL_FIELDS = ("visual", "beat_kind", "preserve", "target_chars", "participants")


# ============================================================
# 字段清洗
# ============================================================

def clean_text(val: Any, limit: int = 2000) -> str:
    if val is None:
        return ""
    if isinstance(val, (list, tuple)):
        return "；".join(clean_text(v, limit) for v in val if clean_text(v, limit))
    if not isinstance(val, str):
        val = str(val)
    val = val.strip()
    return val[:limit]


def clean_str_list(raw: Any, limit_items: int = 30, limit_each: int = 200) -> List[str]:
    if isinstance(raw, str):
        raw = [p for p in (x.strip() for x in raw.split("\n")) if p]
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[str] = []
    for v in raw:
        s = clean_text(v, limit_each)
        if s and s not in out:
            out.append(s)
        if len(out) >= limit_items:
            break
    return out


def clean_participants(raw: Any) -> List[Dict[str, str]]:
    """参与者：{name, action?}；接受「姓名：行为」字符串；只有姓名与行为。"""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[Dict[str, str]] = []
    for p in raw:
        if isinstance(p, str):
            s = p.strip()
            if not s:
                continue
            if "：" in s:
                name, action = s.split("：", 1)
            elif ":" in s:
                name, action = s.split(":", 1)
            else:
                name, action = s, ""
            p = {"name": name.strip(), "action": action.strip()}
        if not isinstance(p, dict):
            continue
        name = clean_text(p.get("name"), 60)
        if not name:
            continue
        item: Dict[str, str] = {"name": name}
        action = clean_text(p.get("action"), 200)
        if action:
            item["action"] = action
        out.append(item)
    return out


def clean_visual(raw: Any) -> Optional[Dict[str, str]]:
    """画面信息（分镜参考最小信息）：地点/画面主体、可见动作、画面重点、情绪。

    空字段不落键；全空 → None（不编造镜头）。首版不收景别/机位/焦距等
    专业镜头参数（设计 02 §9.3：不自动填写）。
    """
    if isinstance(raw, str):
        raw = {"visible_action": raw}
    if not isinstance(raw, dict):
        return None
    out: Dict[str, str] = {}
    for key, limit in (("location", 80), ("subject", 80), ("visible_action", 300),
                       ("focus", 200), ("emotion", 80)):
        v = clean_text(raw.get(key), limit)
        if v:
            out[key] = v
    return out or None


def clean_target_chars(raw: Any) -> Optional[int]:
    """None / 0 / 空 = 自动（不存具体数字；写正文时按默认篇幅 900，允许 ±20%）。

    22 文档 P1-6：作者选「自动」必须能真的回到自动，而不是被存成 900 或 100 冒充空白。
    """
    try:
        v = int(raw)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    return max(MIN_TARGET_CHARS, min(MAX_TARGET_CHARS, v))


def clean_direction(raw: Any, default: str = DIRECTION_PROPOSED) -> str:
    v = str(raw or default).strip().lower()
    return v if v in DIRECTION_STATES else default


def clean_beat_kind(raw: Any) -> str:
    v = str(raw or "").strip().lower()
    return v if v in BEAT_KINDS else "plot"


# ============================================================
# 节点/边的字典形态（服务层从 ORM 投影；纯函数只认 dict）
# ============================================================

def node_dict(n: Any) -> Dict[str, Any]:
    """ORM StoryNode → 纯 dict（路径推导与序列化共用一份投影）。"""
    return {
        "id": str(n.id),
        "book_id": str(n.book_id),
        "graph_id": str(n.graph_id),
        "chapter_id": str(n.chapter_id) if n.chapter_id else None,
        "parent_id": str(n.parent_id) if n.parent_id else None,
        "kind": n.kind,
        "beat_kind": n.beat_kind,
        "title": n.title or "",
        "summary": n.summary or "",
        "change": n.change or "",
        "goal": n.goal or "",
        "entry_state": n.entry_state or "",
        "reason": n.reason or "",
        "participants": list(n.participants or []),
        "preserve": list(n.preserve or []),
        "withhold": list(n.withhold or []),
        "visual": dict(n.visual) if isinstance(n.visual, dict) else None,
        "target_chars": n.target_chars,
        "origin": n.origin or ORIGIN_AUTHOR,
        "direction_state": n.direction_state,
        "content_state": n.content_state,
        "needs_review_reason": n.needs_review_reason,
        "revision": n.revision,
        "position": n.position,
        "pos_x": n.pos_x,
        "pos_y": n.pos_y,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "updated_at": n.updated_at.isoformat() if n.updated_at else None,
    }


def edge_dict(e: Any) -> Dict[str, Any]:
    return {
        "id": str(e.id),
        "book_id": str(e.book_id),
        "graph_id": str(e.graph_id),
        "source_node_id": str(e.source_node_id),
        "target_node_id": str(e.target_node_id),
        "kind": e.kind,
        "direction_state": e.direction_state,
        "revision": e.revision,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


# ============================================================
# 正式路径
# ============================================================

def _order_key(n: Dict[str, Any]) -> Tuple:
    return (int(n.get("position") or 0), str(n.get("created_at") or ""), str(n.get("id")))


def chapter_path(nodes: Sequence[Dict[str, Any]], edges: Sequence[Dict[str, Any]], chapter_id: Optional[str]) -> Dict[str, Any]:
    """单章正式路径：approved 场景 + approved sequence 边 → 拓扑序。

    返回 {order: [node_id], ambiguous: bool, ambiguities: [[...]...], cycle: [...]}。
    多起点/多分支（同一时刻多个可排节点）记为歧义但仍给出确定序（position →
    created_at → id），供界面「明确先后」处理；成环节点不进 order。
    """
    eligible = {
        n["id"] for n in nodes
        if n.get("kind") == KIND_SCENE and n.get("direction_state") == DIRECTION_APPROVED
        and (n.get("chapter_id") or None) == (chapter_id or None)
    }
    return _toposort(eligible, edges, nodes)


def _toposort(eligible: set, edges: Sequence[Dict[str, Any]], nodes: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    by_id = {n["id"]: n for n in nodes}
    indeg = {nid: 0 for nid in eligible}
    succ: Dict[str, List[str]] = defaultdict(list)
    for e in edges:
        if (e.get("kind") == EDGE_SEQUENCE and e.get("direction_state") == DIRECTION_APPROVED
                and e["source_node_id"] in eligible and e["target_node_id"] in eligible):
            indeg[e["target_node_id"]] += 1
            succ[e["source_node_id"]].append(e["target_node_id"])
    ready = sorted([nid for nid in eligible if indeg[nid] == 0], key=lambda i: _order_key(by_id.get(i, {"id": i})))
    order: List[str] = []
    ambiguities: List[List[str]] = []
    while ready:
        if len(ready) > 1:
            ambiguities.append(list(ready))
        nid = ready.pop(0)
        order.append(nid)
        changed = False
        for t in succ[nid]:
            indeg[t] -= 1
            if indeg[t] == 0:
                ready.append(t)
                changed = True
        if changed:
            ready.sort(key=lambda i: _order_key(by_id.get(i, {"id": i})))
    cycle = sorted([nid for nid in eligible if indeg[nid] > 0])
    return {
        "order": order,
        "ambiguous": bool(ambiguities) or bool(cycle),
        "ambiguities": ambiguities,
        "cycle": cycle,
    }


def find_cycle(edges: Sequence[Dict[str, Any]], kinds: Sequence[str] = (EDGE_SEQUENCE,)) -> List[str]:
    """在给定边类型的非 discarded 边里找有向环；返回环上节点（空 = 无环）。"""
    adj: Dict[str, List[str]] = defaultdict(list)
    for e in edges:
        if e.get("kind") in kinds and e.get("direction_state") != DIRECTION_DISCARDED:
            adj[e["source_node_id"]].append(e["target_node_id"])
    WHITE, GRAY, BLACK = 0, 1, 2
    color: Dict[str, int] = defaultdict(int)
    stack: List[str] = []

    def dfs(u: str) -> Optional[List[str]]:
        color[u] = GRAY
        stack.append(u)
        for v in adj.get(u, []):
            if color[v] == GRAY:
                return stack[stack.index(v):] + [v]
            if color[v] == WHITE:
                found = dfs(v)
                if found:
                    return found
        stack.pop()
        color[u] = BLACK
        return None

    for u in list(adj.keys()):
        if color[u] == WHITE:
            found = dfs(u)
            if found:
                return found
    return []


def formal_paths(nodes: Sequence[Dict[str, Any]], edges: Sequence[Dict[str, Any]],
                 chapter_order: Sequence[Tuple[Optional[str], int]]) -> Dict[str, Any]:
    """全书正式路径：各章路径按 chapter_order（(chapter_id, chapter_number)）拼接。

    返回 {by_chapter: {chapter_id: {...}}, order: [node_id 全书序],
    ambiguous: bool, ambiguities: [...], cycle: [...]}。无章归属的 approved
    场景（chapter_id 为空）单列一组，排在最前（它们不能生成正文）。
    """
    by_chapter: Dict[str, Dict[str, Any]] = {}
    ambiguous = False
    ambiguities: List[Dict[str, Any]] = []
    cycle: List[str] = []
    order: List[str] = []
    chapter_ids = [cid for cid, _num in chapter_order]
    groups: List[Optional[str]] = [None] + list(chapter_ids)
    for cid in groups:
        res = chapter_path(nodes, edges, cid)
        key = cid or ""
        by_chapter[key] = res
        if res["ambiguous"]:
            ambiguous = True
            for group in res["ambiguities"]:
                ambiguities.append({"chapter_id": cid, "candidates": group})
        cycle.extend(res["cycle"])
        order.extend(res["order"])
    return {
        "by_chapter": by_chapter,
        "order": order,
        "ambiguous": ambiguous,
        "ambiguities": ambiguities,
        "cycle": cycle,
    }


def frontier_of(path_order: Sequence[str], node_map: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """创作前沿：章路径上最后一个「有正文或已被认可」的场景之后的第一个未写
    场景；若全章已写，则前沿为路径末位（下一场接在它后面）。无路径 → None。

    口径：从路径头往后找第一个 content_state == empty 的场景——它就是「当前
    该写的那一场」；若它之前还有未写场景（中间插入/跳写），返回最靠前的
    未写场景（作者必须先处理它，后场才允许初次采纳）。
    """
    for nid in path_order:
        n = node_map.get(nid)
        if n is None:
            continue
        if n.get("content_state") == CONTENT_EMPTY:
            return nid
    return path_order[-1] if path_order else None


def is_chapter_frontier(node_id: str, path_order: Sequence[str], node_map: Dict[str, Dict[str, Any]]) -> bool:
    """该场景是否处于当前章的创作前沿（初次采纳允许在末尾追加的位置）。"""
    if node_id not in path_order:
        return False
    idx = path_order.index(node_id)
    # 前面任何场景未写 / 需复核未处理 = 不是前沿
    for prev in path_order[:idx]:
        n = node_map.get(prev)
        if n is None:
            continue
        if n.get("content_state") in (CONTENT_EMPTY, CONTENT_NEEDS_REVIEW):
            return False
    return True


def downstream_written(node_id: str, order: Sequence[str], node_map: Dict[str, Dict[str, Any]]) -> List[str]:
    """全书序里位于 node_id 之后、且有正文的场景（改向前文时需复核的清单）。"""
    if node_id not in order:
        return []
    out: List[str] = []
    for nid in order[order.index(node_id) + 1:]:
        n = node_map.get(nid)
        if n is not None and n.get("content_state") in WRITTEN_STATES:
            out.append(nid)
    return out


def incoming_edges(edges: Sequence[Dict[str, Any]], node_id: str, kind: str = EDGE_SEQUENCE) -> List[Dict[str, Any]]:
    return [e for e in edges if e["target_node_id"] == node_id and e.get("kind") == kind]


def outgoing_edges(edges: Sequence[Dict[str, Any]], node_id: str, kind: str = EDGE_SEQUENCE) -> List[Dict[str, Any]]:
    return [e for e in edges if e["source_node_id"] == node_id and e.get("kind") == kind]


# ============================================================
# 结构快照 / 指纹
# ============================================================

def structure_fingerprint(payload: Any) -> str:
    """正式路径 + 当前场结构的确定性指纹（canonical JSON SHA-256）。"""
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def scene_snapshot(node: Dict[str, Any], beats: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """候选的 structure_snapshot：当前场方向 + 内部展开 + 保留点的精确快照。"""
    return {
        "node": {k: node.get(k) for k in (
            "id", "title", "summary", "change", "goal", "entry_state", "reason",
            "participants", "preserve", "withhold", "target_chars", "revision",
        )},
        "beats": [
            {k: b.get(k) for k in ("id", "beat_kind", "title", "summary", "participants", "preserve", "visual")}
            for b in beats
        ],
    }


def ordered_beats(beats: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """场景内部节点：排除 discarded/superseded，按 position → created_at → id。"""
    live = [b for b in beats if b.get("direction_state") in (DIRECTION_PROPOSED, DIRECTION_APPROVED)]
    return sorted(live, key=lambda b: (int(b.get("position") or 0), str(b.get("created_at") or ""), str(b.get("id"))))


def default_positions(order: Sequence[str], *, start_x: float = 80.0, gap_x: float = 320.0, y: float = 120.0) -> Dict[str, Tuple[float, float]]:
    """新节点默认摆放（主路径横向排开）；只是视图，不影响阅读顺序。"""
    return {nid: (start_x + i * gap_x, y) for i, nid in enumerate(order)}


def content_state_label(state: Optional[str]) -> str:
    """正文状态的作者语言（上屏文案唯一口径）。"""
    return {
        CONTENT_EMPTY: "未写",
        CONTENT_DRAFT: "亲笔草稿",
        CONTENT_ACCEPTED: "已写",
        CONTENT_NEEDS_REVIEW: "需复核",
    }.get(state or CONTENT_EMPTY, "未写")


def direction_label(state: Optional[str]) -> str:
    return {
        DIRECTION_PROPOSED: "建议",
        DIRECTION_APPROVED: "已确认",
        DIRECTION_DISCARDED: "已放弃",
        DIRECTION_SUPERSEDED: "被替换",
    }.get(state or DIRECTION_PROPOSED, "建议")
