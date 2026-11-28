# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""先后约束（world_event_edges）的共享纯函数：方向规范化 + 成环辅助。

唯一权威（docs/next-phase/18-temporal-constraints-input.md §4.2 / §4.3）：
17 的事实检查（fact_check.check_temporal_edges）与 M1 的写路径（routes/world.py
创建先后约束）共用同一套图语义——禁止再写一套方向相反的判断。

规范形（服务端统一落库方向）：
    A before B → (earlier=A, later=B)
    A after  B → (earlier=B, later=A)
`after` 只是输入与显示语义；写路径落库一律规范成 `before`，查重按规范形比对——
作者对同一条先后关系无论用哪种说法、无论库里存量是哪种写法，都命中同一条记录。

图语义（与 17 逐字一致）：邻接表 earlier → later；强连通分量 ≥ 2 = 有向环。

副作用：无（纯函数，零 DB、零 LLM、零时钟）。
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

EDGE_KIND_BEFORE = "before"
EDGE_KIND_AFTER = "after"
EDGE_KINDS: Tuple[str, ...] = (EDGE_KIND_BEFORE, EDGE_KIND_AFTER)

# 邻接表：节点 id → 它之后发生的事件 id 列表（earlier → later）
Adjacency = Dict[str, List[str]]


def normalize_kind(kind: Any) -> str:
    """约束类型 → 小写去空白；其余原样（合法性由调用方判断）。"""
    return str(kind or "").strip().lower()


def canonical_direction(subject: str, obj: str, kind: Any) -> Optional[Tuple[str, str]]:
    """一条先后约束 → (earlier, later)；类型不是 before|after = None（不猜）。

    这是「A before B」与「A after B」唯一的换算处：事实检查、写入规范化、
    查重、成环检测试加边全部经此函数取方向。
    """
    normalized = normalize_kind(kind)
    if normalized == EDGE_KIND_BEFORE:
        return subject, obj
    if normalized == EDGE_KIND_AFTER:
        return obj, subject
    return None


def strongly_connected_components(nodes: Sequence[str], adjacency: Dict[str, List[str]]) -> List[List[str]]:
    """Tarjan 强连通分量（迭代版，防递归深度）。nodes 的迭代顺序决定输出顺序。"""
    counter = 0
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    components: List[List[str]] = []
    for root in nodes:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work: List[Tuple[str, Iterable[str]]] = [(root, iter(adjacency.get(root, ())))]
        while work:
            node, neighbours = work[-1]
            advanced = False
            for nxt in neighbours:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(adjacency.get(nxt, ()))))
                    advanced = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component: List[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(component)
    return components


def cycle_components(adjacency: Dict[str, List[str]]) -> List[List[str]]:
    """图里全部有向环（强连通分量 ≥ 2；自指由调用方单独报告）。顺序与节点排序稳定。"""
    nodes = sorted(set(adjacency) | {nxt for nexts in adjacency.values() for nxt in nexts})
    return [component for component in strongly_connected_components(nodes, adjacency) if len(component) >= 2]


def cycle_through(adjacency: Dict[str, List[str]], earlier: str, later: str) -> Optional[List[str]]:
    """试加一条 earlier → later 的边：会成环则返回环上全部事件 id（排序稳定），否则 None。

    与 17 同一张图：传入的 adjacency 必须已按 canonical_direction 规范化。
    新边只有在「later 已经能走到 earlier」时才闭合出环；图里别处早已存在的环
    与这条新边无关，不拿来挡作者（那些由事实检查另行报告）。
    """
    if earlier == later:
        return [earlier]
    trial: Dict[str, List[str]] = {node: list(nexts) for node, nexts in adjacency.items()}
    trial.setdefault(earlier, []).append(later)
    nodes = sorted(set(trial) | {nxt for nexts in trial.values() for nxt in nexts} | {earlier, later})
    for component in strongly_connected_components(nodes, trial):
        if len(component) >= 2 and earlier in component and later in component:
            return sorted(component)
    return None


def build_adjacency(edges: Iterable[Any], trusted_ids: Optional[Set[str]] = None) -> Adjacency:
    """先后约束行 → 规范化邻接表。类型无法识别的约束不进图（与 17 同口径：只计数不猜）。

    trusted_ids 给出时只收两端都在该集合内的约束（写路径用当前正式事件集，
    与事实检查「碰到被修订事件的约束不参与」同一排除规则）。
    """
    adjacency: Adjacency = {}
    for edge in edges:
        subject = _id_text(getattr(edge, "subject_event_id", None))
        obj = _id_text(getattr(edge, "object_event_id", None))
        if subject is None or obj is None:
            continue
        if trusted_ids is not None and (subject not in trusted_ids or obj not in trusted_ids):
            continue
        direction = canonical_direction(subject, obj, getattr(edge, "kind", None))
        if direction is None:
            continue
        nexts = adjacency.setdefault(direction[0], [])
        if direction[1] not in nexts:   # 同义重复的约束只算一条边（图语义与查重一致）
            nexts.append(direction[1])
    return adjacency


def _id_text(value: Any) -> Optional[str]:
    """UUID / 字符串 → 带连字符的标准字符串；解析不了 = None。"""
    if value is None:
        return None
    try:
        return str(value if isinstance(value, uuid.UUID) else uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None
