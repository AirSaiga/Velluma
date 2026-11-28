# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""先后约束共享纯函数对拍（docs/next-phase/18-temporal-constraints-input.md §4.2 / §4.3）。

锁三件事：
- 规范化：before / after 两种说法、大小写与空白都落到同一规范方向；A after B ≡ B before A；
- 成环辅助：试加边成环的判定与 17 事实检查的强连通分量同一图语义——随机图上
  「事实检查报环 ⇔ cycle_components 非空」「某条边在环上 ⇔ 去掉它后试加回去会被预检拒绝」；
- 同源：fact_check 直接引用本模块的函数（禁止平行实现相反语义）。
"""
import random
import uuid
from types import SimpleNamespace

import backend.services.world.fact_check as fc
import backend.services.world.temporal_edges as te


_NS = uuid.UUID("7f000000-0000-4000-8000-00000000ed9e")
BOOK = "aaaaaaaa-0000-4000-8000-00000000000a"


def _uid(name) -> str:
    """测试用节点名 → 稳定 UUID 字符串（库里的端点列恒为 UUID，邻接表按字符串比对）。"""
    return str(uuid.uuid5(_NS, name if isinstance(name, str) else str(name)))


def _edge(subject, obj, kind: str, book_id: str = BOOK):
    """节点名 → 稳定 UUID；直接给 UUID 对象或 UUID 文本时原样使用。"""
    def _id(value):
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(value)
        except (ValueError, TypeError, AttributeError):
            return _uid(value)

    return SimpleNamespace(
        id=uuid.uuid4(), book_id=uuid.UUID(book_id),
        subject_event_id=_id(subject), object_event_id=_id(obj), kind=kind,
    )


def _adj(pairs):
    """[(earlier, later)] → 邻接表（节点名经 _uid 换算）"""
    out = {}
    for earlier, later in pairs:
        out.setdefault(_uid(earlier), []).append(_uid(later))
    return out


def _names(adjacency):
    """邻接表 → {节点名: [后继名]}，便于按名字断言"""
    reverse = {_uid(name): name for name in ("a", "b", "c", "d", "e", "f", "g", "p", "q", "x", "y", "z")}
    return {reverse[k]: [reverse[v] for v in vs] for k, vs in adjacency.items()}


# ============================================================
# 规范化
# ============================================================

def test_before_and_after_normalize_to_the_same_direction():
    assert te.canonical_direction("A", "B", "before") == ("A", "B")
    assert te.canonical_direction("A", "B", "after") == ("B", "A")
    assert te.canonical_direction("A", "B", "B") is None
    assert te.canonical_direction("A", "B", " during ") is None
    assert te.canonical_direction("A", "B", None) is None


def test_after_is_a_synonym_of_reverse_before():
    assert te.canonical_direction("A", "B", "after") == te.canonical_direction("B", "A", "before")
    assert te.canonical_direction("A", "B", " After ") == ("B", "A")   # 大小写与空白归一
    assert te.canonical_direction("A", "B", "BEFORE") == ("A", "B")


def test_uuid_rows_and_string_ids_agree():
    """端点是 UUID 对象还是字符串，邻接表节点一律是带连字符的标准字符串（与读侧口径一致）。"""
    subject, obj = uuid.uuid4(), uuid.uuid4()
    from_uuid = _edge(subject, obj, "after")
    from_text = _edge(str(subject), str(obj), "before")
    assert te.build_adjacency([from_uuid]) == {str(obj): [str(subject)]}
    assert te.build_adjacency([from_text]) == {str(subject): [str(obj)]}
    assert te.build_adjacency([from_uuid, _edge(obj, subject, "before")]) == {str(obj): [str(subject)]}   # 同义两条只留一个方向
    # 端点解析不了（空串 / 自由文本）的约束不进图
    def _raw(subject_id):
        return SimpleNamespace(id=uuid.uuid4(), book_id=uuid.UUID(BOOK), subject_event_id=subject_id, object_event_id=str(obj), kind="before")

    assert te.build_adjacency([_raw(""), _raw("不是编号"), _raw(None)]) == {}


# ============================================================
# 成环辅助
# ============================================================

def _cycles(adjacency):
    return sorted(sorted(component) for component in te.cycle_components(adjacency))


def test_chain_and_diamond_have_no_cycle():
    chain = _adj([("a", "b"), ("b", "c")])
    assert te.cycle_components(chain) == []
    assert te.cycle_through(chain, _uid("c"), _uid("a")) == sorted([_uid("a"), _uid("b"), _uid("c")])
    assert te.cycle_through(chain, _uid("a"), _uid("c")) is None             # a→c 只是捷径，不成环

    diamond = _adj([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])
    assert te.cycle_components(diamond) == []
    assert te.cycle_through(diamond, _uid("a"), _uid("d")) is None
    assert te.cycle_through(diamond, _uid("d"), _uid("a")) == sorted(_uid(n) for n in "abcd")


def test_binary_and_ternary_cycles_are_found():
    two = _adj([("x", "y"), ("y", "x")])
    assert _cycles(two) == [[_uid("x"), _uid("y")]]
    three = _adj([("a", "b"), ("b", "c"), ("c", "a")])
    assert _cycles(three) == [sorted(_uid(n) for n in "abc")]
    assert te.cycle_through({}, "p", "p") == ["p"]   # 自指：调用方先拒绝，这里也如实返回


def test_trial_edge_closes_a_cycle_only_when_later_already_reaches_earlier():
    adjacency = _adj([("a", "b"), ("b", "c")])
    assert te.cycle_through(adjacency, _uid("c"), _uid("a")) == sorted(_uid(n) for n in "abc")
    assert te.cycle_through(adjacency, _uid("a"), _uid("c")) is None
    # 试加边不得改动调用方的邻接表（预检无副作用）
    assert adjacency == _adj([("a", "b"), ("b", "c")])


def test_unrelated_existing_cycle_does_not_block_a_new_edge():
    """图里别处早已存在的环由事实检查另行报告；它不是这条新边造成的，不拿来挡作者。"""
    adjacency = _adj([("x", "y"), ("y", "x"), ("p", "q")])
    assert te.cycle_through(adjacency, _uid("p"), _uid("q")) is None       # 已有 p→q，再录同向：预检只看是否新闭合
    assert te.cycle_through(adjacency, _uid("q"), _uid("p")) == sorted([_uid("p"), _uid("q")])   # 真正新闭合的环才报
    assert _cycles(adjacency) == [sorted([_uid("x"), _uid("y")])]          # 事实检查侧：早已存在的环如实报告，p→q 不是环


def test_components_are_stable_regardless_of_input_order():
    adjacency = _adj([("b", "c"), ("a", "b"), ("c", "a")])
    adjacency[_uid("z")] = []   # 孤立节点不改变环的判定
    assert _cycles(adjacency) == [sorted(_uid(n) for n in "abc")]
    reversed_input = {k: adjacency[k] for k in reversed(list(adjacency))}
    assert _cycles(reversed_input) == [sorted(_uid(n) for n in "abc")]


def test_build_adjacency_normalizes_skips_unknown_and_honors_trusted_set():
    rows = [
        _edge("a", "b", "before"),
        _edge("c", "b", "after"),        # ≡ b before c
        _edge("d", "e", "during"),       # 类型无法识别：不进图
        _edge("f", "g", "after"),
    ]
    assert _names(te.build_adjacency(rows)) == {"a": ["b"], "b": ["c"], "g": ["f"]}
    # 两端都在正式事件集内才进图（碰到被修订事件的约束不参与）
    trusted = {_uid(n) for n in "abcf"}
    assert _names(te.build_adjacency(rows, trusted)) == {"a": ["b"], "b": ["c"]}


# ============================================================
# 与 17 事实检查同源（同一张图、同一个方向）
# ============================================================

def test_fact_check_uses_the_shared_helpers_not_a_parallel_implementation():
    assert fc.canonical_direction is te.canonical_direction
    assert fc.cycle_components is te.cycle_components
    assert fc._strongly_connected_components is te.strongly_connected_components


def _event(eid: str, index: int):
    return SimpleNamespace(
        id=eid, sequence_num=index, event_type="custom", title=eid.upper(),
        time_start=index * 10 + 10, time_end=index * 10 + 10, time_precision=None, chapter_ref=None,
        location_id=None, participant_ids=[], faction_ids=[], payload={}, causes=[],
        supersedes=None, note="",
    )


def _snapshot(event_ids, rows):
    events = [_event(eid, index) for index, eid in enumerate(sorted(event_ids))]
    return fc.FactSnapshot(
        book_id=BOOK, events=events, entities_by_id={},
        locations_by_id={}, relations=[], edges=rows,
        all_event_ids=set(event_ids), excluded={},
    )


def test_write_precheck_and_fact_check_agree_on_random_graphs():
    """随机图对拍：事实检查报环 ⇔ 邻接表里有环；每条边「在环上」⇔ 去掉它后试加回去会被预检拒绝。"""
    rng = random.Random(1802)
    nodes = [_uid(f"n{i}") for i in range(7)]
    for _ in range(60):
        pairs = [(a, b) for a in nodes for b in nodes if a != b]
        chosen = rng.sample(pairs, rng.randint(0, 9))
        rows = []
        for subject, obj in chosen:
            # 同一条先后关系随机用 before / after 两种说法写，图语义必须一致
            if rng.random() < 0.5:
                rows.append(SimpleNamespace(id=uuid.uuid4(), book_id=uuid.UUID(BOOK), subject_event_id=subject, object_event_id=obj, kind="before"))
            else:
                rows.append(SimpleNamespace(id=uuid.uuid4(), book_id=uuid.UUID(BOOK), subject_event_id=obj, object_event_id=subject, kind="after"))
        report = fc.check_facts(_snapshot(nodes, rows))
        adjacency = te.build_adjacency(rows)
        kinds = [f["kind"] for f in report["findings"]]
        assert set(kinds) <= {fc.KIND_TEMPORAL_CYCLE, fc.KIND_TEMPORAL_TIME_CONFLICT}, kinds   # 端点都在本书：无引用类误报
        assert len(te.cycle_components(adjacency)) == kinds.count(fc.KIND_TEMPORAL_CYCLE)
        for row in rows:
            earlier, later = te.canonical_direction(str(row.subject_event_id), str(row.object_event_id), row.kind)
            rest = te.build_adjacency([other for other in rows if other is not row])
            blocked = te.cycle_through(rest, earlier, later) is not None
            full = te.build_adjacency(rows)
            on_cycle = any(earlier in comp and later in comp for comp in te.cycle_components(full))
            assert blocked == on_cycle, (earlier, later)


def test_module_has_no_llm_or_write_dependency():
    import inspect

    source = inspect.getsource(te)
    for banned in ("services.llm", "call_llm", "openai", "sqlalchemy", "db.add", ".commit(", ".flush("):
        assert banned not in source, banned
