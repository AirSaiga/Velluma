# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""事实检查对拍（可校验叙事事实层 MVP · docs/next-phase/17-verifiable-narrative-facts-mvp.md §8）。

对拍口径（真实 SQLite 临时库走仓储与查询全链，零 LLM、零 mock 模型）：
- A 引用与书级隔离：悬空引用给结构化错误；跨书引用报告且不外泄别书内容；
  空世界 / 不存在的书正常返回全零报告；
- B 时序：自指、有向环、与两端明确数值时间冲突；time_precision=unknown 只计数
  不判错；causes 只核引用存在性、绝不参与定序；
- C 生死：沿用 fold「出场即活、death 才死」——死亡之后的移动 / 参战 / 即位才
  判冲突；同日、死前、区间跨越、当事人或时间不明一律不判；
- D 可信集：superseded 旧代与 pending / rejected 候选不进正式事实集；重复检查
  逐字节稳定且零写入（会话代理拦全部写方法与全部非 SELECT 语句）。
纯函数另锁：与输入顺序无关、模块不依赖 LLM 客户端。
"""
import asyncio
import inspect
import json
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

import backend.models as m
import backend.services.world.fact_check as fc
from backend.db_sqlite.engine import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite

BOOK_A = "aaaaaaaa-0000-4000-8000-00000000000a"
BOOK_B = "bbbbbbbb-0000-4000-8000-00000000000b"
BOOK_C = "cccccccc-0000-4000-8000-00000000000c"
_NS = uuid.UUID("7f000000-0000-4000-8000-00000000fac7")

# 工程黑话红线：message 上屏不得出现（设计 §7「界面不得使用工程术语」）
_JARGON = ("payload", "uuid", "superseded", "edge", "graph", "sql", "entity_id", "event_id", "causes", "kind")


def _key(book_id: str, key: str) -> uuid.UUID:
    return uuid.uuid5(_NS, f"{book_id}:{key}")


class Book:
    """测试夹具：按创建顺序登记行，commit 时按外键依赖分阶段落库。"""

    def __init__(self, book_id: str, title: str):
        self.book_id = book_id
        self.title = title
        self.rows: list = []
        self.seq = 0

    def _bid(self) -> uuid.UUID:
        return uuid.UUID(self.book_id)

    def entity(self, key, name, entity_type="character"):
        row = m.WorldEntity(
            id=_key(self.book_id, key), book_id=self._bid(), name=name,
            entity_type=entity_type, importance=1, visibility="public",
            aliases=[], tags=[], props={}, field_layers={},
        )
        self.rows.append(row)
        return row

    def location(self, key, name, parent=None):
        row = m.WorldLocation(
            id=_key(self.book_id, key), book_id=self._bid(), name=name, kind="point",
            parent_id=(parent.id if parent is not None else None),
            coord_x=None, coord_y=None, geometry={}, intro="", tags=[],
        )
        self.rows.append(row)
        return row

    def event(
        self, key, event_type, time_start, time_end=None, title="", payload=None,
        participant_ids=(), faction_ids=(), causes=(), location_id=None,
        supersedes=None, time_precision=None, chapter_ref=None, note="",
    ):
        self.seq += 1
        row = m.WorldEvent(
            id=_key(self.book_id, key), book_id=self._bid(), sequence_num=self.seq,
            event_type=event_type, time_start=time_start,
            time_end=time_start if time_end is None else time_end,
            title=title, payload=dict(payload or {}),
            participant_ids=[str(x) for x in participant_ids],
            faction_ids=[str(x) for x in faction_ids],
            causes=[str(x) for x in causes],
            location_id=location_id, supersedes=supersedes,
            time_precision=time_precision, chapter_ref=chapter_ref, note=note, tags=[],
        )
        self.rows.append(row)
        return row

    def relation(self, key, source, target, label="", static=True, event_ref=None):
        row = m.WorldRelation(
            id=_key(self.book_id, key), book_id=self._bid(),
            source_entity_id=source.id, target_entity_id=target.id,
            relation_type="custom", label=label, affinity=None, note="",
            static=static, event_ref=(event_ref.id if event_ref is not None else None),
        )
        self.rows.append(row)
        return row

    def edge(self, key, subject, obj, kind, book_id=None):
        row = m.WorldEventEdge(
            id=_key(self.book_id, key), book_id=uuid.UUID(book_id or self.book_id),
            subject_event_id=subject.id, object_event_id=obj.id, kind=kind,
        )
        self.rows.append(row)
        return row

    def candidate(self, key, status="pending", draft=None):
        row = m.WorldEventCandidate(
            id=_key(self.book_id, key), book_id=self._bid(), chapter_id=None,
            draft=dict(draft or {}), source="settle", status=status,
        )
        self.rows.append(row)
        return row


_LINK_ROWS = (m.WorldRelation, m.WorldEventEdge, m.WorldEventCandidate)


async def commit(db, *books):
    """分阶段落库：书 → 人物 → 地点（按树深度）→ 事件 → 修订链 → 关系、约束、候选。

    裸外键不进单元工作排序（AGENTS「数据库与迁移」），同批 flush 会乱序插炸外键。
    """

    def stage_of(book, row):
        if isinstance(row, _LINK_ROWS):
            return 5
        if isinstance(row, m.WorldLocation):
            depth, parent_id = 1, row.parent_id
            while parent_id is not None:   # 子地点必须晚于父地点
                depth += 1
                parent = next((r for r in book.rows if isinstance(r, m.WorldLocation) and r.id == parent_id), None)
                parent_id = parent.parent_id if parent is not None else None
            return depth
        if isinstance(row, m.WorldEvent):
            return 4 if row.supersedes else 3
        return 0   # 人物

    for book in books:
        db.add(m.Book(id=book._bid(), title=book.title))
    await db.flush()
    for stage in range(6):
        for book in books:
            for row in book.rows:
                if stage_of(book, row) == stage:
                    db.add(row)
        await db.flush()
    await db.commit()


@pytest.fixture
def maker(tmp_path):
    engine = build_sqlite_engine(tmp_path / "fact_check.db")
    session_maker = build_sqlite_sessionmaker(engine)
    asyncio.run(init_db_sqlite(engine, session_maker))
    yield session_maker
    asyncio.run(engine.dispose())


def check_many(maker, books, *book_ids):
    """落库夹具一次 → 逐本书各跑一次事实检查，返回 {book_id: 报告}。"""
    async def scenario():
        async with maker() as db:
            await commit(db, *books)
        reports = {}
        for book_id in book_ids:
            async with maker() as db:
                reports[book_id] = await fc.run_fact_check(db, book_id)
        return reports

    return asyncio.run(scenario())


def check(maker, *books, book_id=BOOK_A):
    """落库夹具 → 新会话跑一次事实检查，返回报告。"""
    return check_many(maker, books, book_id)[book_id]


def _kinds(report):
    return [f["kind"] for f in report["findings"]]


def _messages(report):
    return [f["message"] for f in report["findings"]]


def _findings(report, kind):
    return [f for f in report["findings"] if f["kind"] == kind]


class ReadOnlySession:
    """会话代理：任何写方法 / 任何非 SELECT 语句即断言失败（锁「零写入」）。"""

    MUTATORS = ("add", "add_all", "delete", "merge", "flush", "commit", "rollback", "expire", "refresh", "expunge")

    def __init__(self, db):
        self._db = db
        self.statements: list = []

    async def execute(self, stmt, *args, **kwargs):
        assert getattr(stmt, "is_select", False) is True, f"事实检查发出了非只读语句：{stmt}"
        self.statements.append(stmt)
        return await self._db.execute(stmt, *args, **kwargs)

    def __getattr__(self, name):
        if name in self.MUTATORS:
            raise AssertionError(f"事实检查不得调用会话写方法：{name}")
        return getattr(self._db, name)


async def row_counts(db):
    counts = {}
    for model in (m.WorldEvent, m.WorldEntity, m.WorldLocation, m.WorldRelation, m.WorldEventEdge, m.WorldEventCandidate):
        counts[model.__tablename__] = (await db.execute(select(func.count()).select_from(model))).scalar_one()
    return counts


# ============================================================
# A. 引用与书级隔离
# ============================================================

def test_empty_world_returns_zeroed_report(maker):
    report = check(maker, Book(BOOK_A, "空书"))

    assert report["book_id"] == BOOK_A
    assert report["checked"] == 0
    assert report["findings"] == []
    assert report["unknown_count"] == 0
    assert report["events"] == []
    assert report["excluded"] == {"superseded_events": 0, "candidates": 0, "edges_on_superseded": 0}
    assert report["scope"] == {"events": 0, "entities": 0, "locations": 0, "relations": 0, "edges": 0}


def test_unknown_book_returns_zeroed_report(maker):
    report = check(maker, Book(BOOK_A, "占位书"), book_id=BOOK_C)

    assert report["book_id"] == BOOK_C
    assert report["checked"] == 0 and report["findings"] == []
    assert report["scope"]["events"] == 0


def test_clean_world_has_no_findings(maker):
    book = Book(BOOK_A, "干净的书")
    hero = book.entity("hero", "林尘")
    other = book.entity("other", "老张")
    fort = book.location("fort", "北岸要塞")
    book.location("room", "要塞大厅", parent=fort)
    ford = book.location("ford", "渡口")
    birth = book.event(
        "birth", "birth", 10, title="林尘出生",
        payload={
            "character_id": str(hero.id), "parent_ids": [str(other.id)],
            "location_id": str(fort.id),
        }, location_id=fort.id,
    )
    move = book.event(
        "move", "move", 200, 230, title="远行", location_id=fort.id, participant_ids=[hero.id], causes=[birth.id],
        payload={"character_ids": [str(hero.id)], "from_location_id": str(fort.id), "to_location_id": str(ford.id), "path": []},
    )
    book.event("found", "found", 5, title="建立要塞", payload={"target_id": str(fort.id)}, location_id=fort.id)
    told = book.event("told", "told", 240, title="捎信", payload={"subject": str(other.id), "object_event": str(move.id)})
    book.event("territory", "territory_change", 250, payload={"faction_id": str(other.id), "polygon": [], "action": "gain"})
    book.relation("kin", hero, other, label="义兄弟", event_ref=move, static=False)
    book.edge("e1", birth, move, "before")
    book.edge("e2", move, told, "before")

    report = check(maker, book)

    assert report["findings"] == []
    assert report["unknown_count"] == 0
    # 引用槽位 19：出生×4（列 location_id / payload.character_id / parent_ids / location_id）、
    # 远行×6（location_id / participant_ids / causes / character_ids / from / to）、
    # 建立×2、捎信×2、疆域×1、关系×3（两端 + 事件锚）、父地点×1；
    # 先后约束 2 条 ×（先后关系 + 时间对账）= 4
    assert report["checked"] == 23, report["checked"]
    assert report["scope"] == {"events": 5, "entities": 2, "locations": 3, "relations": 1, "edges": 2}
    assert report["events"] == []   # 无冲突时不携带事件索引


def test_legacy_hex_reference_is_resolved_like_readers_do(maker):
    """存量 hex32（无连字符）引用：按读侧口径归一后匹配，不误报悬空。"""
    book = Book(BOOK_A, "存量引用")
    hero = book.entity("hero", "林尘")
    book.event("c1", "custom", 10, title="提了一句", participant_ids=[hero.id.hex])

    report = check(maker, book)

    assert report["findings"] == []
    assert report["checked"] == 1 and report["unknown_count"] == 0


def test_dangling_references_are_structured(maker):
    gone = str(uuid.uuid4())
    book = Book(BOOK_A, "悬空引用")
    book.event("d1", "death", 100, title="无名者之死", payload={"character_id": gone})
    book.event("m1", "move", 200, title="夜奔", payload={"character_ids": [gone], "to_location_id": str(uuid.uuid4())})
    book.event("c1", "custom", 300, title="祭典", participant_ids=[gone, str(uuid.uuid4())], causes=[str(uuid.uuid4())])

    report = check(maker, book)
    dangling = _findings(report, fc.KIND_DANGLING_REFERENCE)
    by_title_field = {(f["evidence"]["source_label"], f["evidence"]["field"]): f for f in dangling}

    # 悬空 id 仍是同一个身份：死亡之后又移动另报一条生死冲突（两件事各报各的）
    assert set(_kinds(report)) == {fc.KIND_DANGLING_REFERENCE, fc.KIND_ACTION_AFTER_DEATH}
    assert len(dangling) == 5
    assert set(by_title_field) == {
        ("无名者之死", "payload.character_id"), ("夜奔", "payload.character_ids"),
        ("夜奔", "payload.to_location_id"), ("祭典", "participant_ids"), ("祭典", "causes"),
    }
    participants = by_title_field[("祭典", "participant_ids")]
    assert participants["event_ids"] == [str(_key(BOOK_A, "c1"))]
    assert len(participants["evidence"]["missing_ids"]) == 2
    assert participants["message"] == "「祭典」引用的人物中有 2 位已不存在"
    assert by_title_field[("无名者之死", "payload.character_id")]["message"] == "「无名者之死」引用的去世的人物已不存在"
    assert by_title_field[("夜奔", "payload.to_location_id")]["message"] == "「夜奔」引用的目的地已不存在"
    assert by_title_field[("祭典", "causes")]["message"] == "「祭典」引用的起因事件已不存在"
    assert all(f["severity"] == "error" and f["entity_ids"] == [] for f in dangling)
    for finding in report["findings"]:
        for word in _JARGON:
            assert word not in finding["message"], finding["message"]
    assert [e["title"] for e in report["events"]] == ["无名者之死", "夜奔", "祭典"]   # 事件索引按时间排序
    assert report["events"][0]["event_type"] == "death" and report["events"][0]["time_start"] == 100
    assert report["checked"] == 6 and report["unknown_count"] == 1   # 引用槽位 5 + 生死核对 1；「祭典」提及死者语义不明


def test_wrong_kind_reference_is_dangling(maker):
    book = Book(BOOK_A, "认错类型")
    hero = book.entity("hero", "林尘")
    fort = book.location("fort", "北岸要塞")
    book.event("k1", "custom", 50, title="认错人", participant_ids=[str(fort.id)])   # 地点 id 冒充人物
    book.event(
        "k2", "birth", 60, title="认错父母",
        payload={"character_id": str(hero.id), "parent_ids": [str(fort.id)]},
    )

    report = check(maker, book)

    assert _kinds(report) == [fc.KIND_DANGLING_REFERENCE] * 2
    assert _messages(report) == ["「认错人」引用的人物已不存在", "「认错父母」引用的父母已不存在"]


def test_cross_book_references_are_reported_without_leaking(maker):
    other_book = Book(BOOK_B, "别的书")
    stranger = other_book.entity("stranger", "别书人物")
    other_loc = other_book.location("other-loc", "别书地点")
    other_ev = other_book.event("other-ev", "battle", 60, title="别书战役")
    book = Book(BOOK_A, "本书")
    hero = book.entity("hero", "林尘")
    book.location("home", "家门口", parent=other_loc)                         # 父地点串书
    stray = book.event(
        "stray", "custom", 100, title="串门",
        participant_ids=[stranger.id], location_id=other_loc.id, causes=[other_ev.id],
    )
    book.relation("bond", hero, stranger, label="旧识")                        # 关系一端串书
    book.edge("x-edge", stray, other_ev, "before")                            # 约束端点串书
    second = book.event("second", "custom", 90, title="后一桩")
    book.edge("misfiled", stray, second, "before", book_id=BOOK_B)             # 约束登记在别的书名下

    reports = check_many(maker, [book, other_book], BOOK_A, BOOK_B)
    report_a, report_b = reports[BOOK_A], reports[BOOK_B]
    foreign = _findings(report_a, fc.KIND_CROSS_BOOK_REFERENCE)

    assert set(_kinds(report_a)) == {fc.KIND_CROSS_BOOK_REFERENCE}
    assert len(foreign) == 7
    assert {f["evidence"]["field"] for f in foreign} == {
        "participant_ids", "location_id", "causes", "target_entity_id", "parent_id",
        "object_event_id", "book_id",
    }
    dumped_a = json.dumps(report_a, ensure_ascii=False)
    for name in ("别书人物", "别书地点", "别书战役", "别的书"):
        assert name not in dumped_a, "别书内容不得外泄进本书报告"
    for finding in foreign:
        refs = finding["evidence"].get("foreign_ids") or []
        assert all(ref["book_id"] == BOOK_B and set(ref) == {"id", "kind", "book_id"} for ref in refs)
        if finding["evidence"]["field"] == "book_id":
            assert finding["evidence"]["foreign_book_id"] == BOOK_B
    assert "一条先后约束指向了另一本书里的事件" in _messages(report_a)
    assert "一条先后约束登记在另一本书名下，却排的是这本书里的事件" in _messages(report_a)
    assert "关系「旧识」的另一端人物属于另一本书" in _messages(report_a)
    assert "地点「家门口」的上级地点属于另一本书" in _messages(report_a)
    assert "「串门」引用的人物属于另一本书" in _messages(report_a)
    assert "「串门」引用的起因事件属于另一本书" in _messages(report_a)
    # 反向隔离：B 的报告只谈 B 名下那两条约束，不含 A 的任何事件或名字
    assert _kinds(report_b) == [fc.KIND_CROSS_BOOK_REFERENCE] * 3
    assert {f["evidence"]["field"] for f in report_b["findings"]} == {"subject_event_id", "object_event_id"}
    dumped_b = json.dumps(report_b, ensure_ascii=False)
    for leaked in ("串门", "林尘", "后一桩", str(hero.id)):
        assert leaked not in dumped_b
    assert report_b["scope"]["events"] == 1
    assert [e["title"] for e in report_b["events"]] == ["别书战役"]


def test_missing_edge_endpoint_is_structured():
    """外键不让端点真缺失，这里直接喂纯函数锁结构（备份还原 / 手工修库后的数据形态）。"""
    anchor = SimpleNamespace(
        id=_key(BOOK_A, "anchor"), sequence_num=1, event_type="custom", title="锚",
        time_start=10, time_end=10, time_precision=None, chapter_ref=None,
        location_id=None, participant_ids=[], faction_ids=[], payload={}, causes=[], supersedes=None, note="",
    )
    ghost = uuid.uuid4()
    edge = SimpleNamespace(
        id=uuid.uuid4(), book_id=uuid.UUID(BOOK_A),
        subject_event_id=anchor.id, object_event_id=ghost, kind="before",
    )
    snapshot = fc.FactSnapshot(
        book_id=BOOK_A, events=[anchor], entities_by_id={}, locations_by_id={}, relations=[],
        edges=[edge], all_event_ids={str(anchor.id)}, excluded={},
    )

    report = fc.check_facts(snapshot)

    assert _kinds(report) == [fc.KIND_DANGLING_REFERENCE]
    finding = report["findings"][0]
    assert finding["message"] == "一条先后约束指向的事件已不存在"
    assert finding["event_ids"] == [str(anchor.id)]
    assert finding["evidence"]["missing_ids"] == [str(ghost)]
    assert report["checked"] == 1


# ============================================================
# B. 时序约束
# ============================================================

def test_temporal_self_loop(maker):
    book = Book(BOOK_A, "自指")
    solo = book.event("solo", "custom", 10, title="独角戏")
    book.edge("loop-before", solo, solo, "before")
    book.edge("loop-after", solo, solo, "after")
    book.edge("loop-odd", solo, solo, "during")

    report = check(maker, book)

    assert _kinds(report) == [fc.KIND_TEMPORAL_SELF_LOOP] * 3
    assert sorted(_messages(report)) == sorted([
        "「独角戏」被要求发生在自己之前，这不成立",
        "「独角戏」被要求发生在自己之后，这不成立",
        "一条先后约束把「独角戏」和它自己排了先后，这不成立",
    ])
    assert all(f["event_ids"] == [str(solo.id)] for f in report["findings"])
    assert report["checked"] == 3 and report["unknown_count"] == 0   # 自指不再进入时间对账
    assert report["unknown_reasons"] == {}


def test_temporal_cycle_and_edge_time_conflicts(maker):
    book = Book(BOOK_A, "成环")
    a = book.event("a", "custom", 10, title="甲")
    b = book.event("b", "custom", 20, title="乙")
    c = book.event("c", "custom", 30, title="丙")
    book.edge("ab", a, b, "before")
    book.edge("bc", b, c, "before")
    book.edge("ca", c, a, "before")
    x = book.event("x", "custom", 40, title="丁")
    y = book.event("y", "custom", 50, title="戊")
    book.edge("xy", x, y, "before")
    book.edge("yx", x, y, "after")     # 同一对事件一正一反 = 二元环

    report = check(maker, book)
    cycles = _findings(report, fc.KIND_TEMPORAL_CYCLE)
    conflicts = _findings(report, fc.KIND_TEMPORAL_TIME_CONFLICT)

    assert set(_kinds(report)) == {fc.KIND_TEMPORAL_CYCLE, fc.KIND_TEMPORAL_TIME_CONFLICT}
    assert [f["event_ids"] for f in cycles] == [[str(a.id), str(b.id), str(c.id)], [str(x.id), str(y.id)]]
    assert cycles[0]["message"] == "这 3 条事件的先后要求互相矛盾，排不出一致的顺序：甲、乙、丙"
    assert cycles[0]["evidence"] == {
        "source_type": "edge",
        "edge_ids": sorted(str(_key(BOOK_A, name)) for name in ("ab", "bc", "ca")),
        "size": 3,
    }
    # 环内与日期对不上的那条边另报时间冲突（丙 30 晚于甲 10；丁 after 戊 → 丁 40 < 戊 50）
    by_edge = {f["evidence"]["edge_id"]: f["message"] for f in conflicts}
    assert set(by_edge) == {str(_key(BOOK_A, "ca")), str(_key(BOOK_A, "yx"))}
    assert by_edge[str(_key(BOOK_A, "ca"))] == "「丙」被标在「甲」之前，但「丙」开始于 第1年2月1日，晚于「甲」结束的 第1年1月11日"
    assert by_edge[str(_key(BOOK_A, "yx"))] == "「丁」被标在「戊」之后，但「丁」结束于 第1年2月11日，早于「戊」开始的 第1年2月21日"
    assert report["unknown_count"] == 0
    assert report["checked"] == 10   # 5 条约束 ×（先后关系 + 时间对账）


def test_time_conflict_requires_disjoint_explicit_times(maker):
    book = Book(BOOK_A, "时间对账")
    spec = {
        "e1": (100, None), "e2": (50, None), "e3": (50, None), "e4": (100, None),
        "e5": (100, 110), "e6": (105, 108), "e7": (106, 110), "e8": (100, 105),
        "e9": (106, 110), "e10": (100, 106), "e11": (10, None), "e12": (10, None),
        "e13": (10, None), "e14": (20, None),
    }
    events = {name: book.event(name, "custom", start, end, title=name.upper()) for name, (start, end) in spec.items()}
    book.edge("ce1", events["e1"], events["e2"], "before")    # 点事件：100 晚于 50 → 冲突
    book.edge("ce3", events["e3"], events["e4"], "after")     # 点事件：50 早于 100 → 冲突
    book.edge("ce5", events["e5"], events["e6"], "before")    # 区间重叠：不下结论
    book.edge("ce7", events["e7"], events["e8"], "before")    # 区间分离且倒置：106 > 105 → 冲突
    book.edge("ce9", events["e9"], events["e10"], "before")   # 首尾相接 106 = 106：不下结论
    book.edge("ce11", events["e11"], events["e12"], "before") # 同日：不下结论
    book.edge("ce13", events["e13"], events["e14"], "before") # 正序
    book.edge("ce14", events["e14"], events["e13"], "after")  # 正序（after 写法）

    report = check(maker, book)

    assert set(_kinds(report)) == {fc.KIND_TEMPORAL_TIME_CONFLICT}
    assert {f["evidence"]["edge_id"] for f in report["findings"]} == {
        str(_key(BOOK_A, name)) for name in ("ce1", "ce3", "ce7")
    }
    assert "「E1」被标在「E2」之前，但「E1」开始于 第1年4月11日，晚于「E2」结束的 第1年2月21日" in _messages(report)
    assert "「E3」被标在「E4」之后，但「E3」结束于 第1年2月21日，早于「E4」开始的 第1年4月11日" in _messages(report)
    assert all(len(f["event_ids"]) == 2 for f in report["findings"])
    assert report["unknown_count"] == 0
    assert report["checked"] == 16   # 8 条约束 ×（先后关系 + 时间对账）
    # 事件索引只收冲突牵涉的事件，按时间排序（同日按记录顺序）
    assert [e["title"] for e in report["events"]] == ["E2", "E3", "E1", "E4", "E8", "E7"]


def test_unknown_time_is_counted_not_flagged(maker):
    book = Book(BOOK_A, "未知时间")
    u1 = book.event("u1", "custom", 500, title="日期不详", time_precision="unknown")
    u2 = book.event("u2", "custom", 100, title="有日期")
    book.edge("ue1", u1, u2, "before")     # 数值上 500 > 100，但 u1 精度 unknown → 不判
    u3 = book.event("u3", "custom", 700, time_precision="unknown")
    u4 = book.event("u4", "custom", 100, time_precision="unknown")
    book.edge("ue2", u3, u4, "after")      # 两端都不明 → 不判
    u5 = book.event("u5", "custom", 900, time_precision="circa")   # 未知精度取值同样不判
    book.edge("ue3", u5, u2, "before")
    book.event("d0", "death", 100, title="无当事人的死亡")     # 缺当事人（fold 同样不生效）→ unknown
    book.event("mv", "move", 200, title="无人移动")            # 没有死者牵涉：不计 unknown

    report = check(maker, book)

    assert report["findings"] == []
    assert report["unknown_count"] == 4
    assert report["unknown_reasons"] == {"edge_time_unknown": 3, "death_without_subject": 1}
    assert list(report["unknown_reasons"]) == ["edge_time_unknown", "death_without_subject"]   # 按数量降序，同数按键名
    assert report["checked"] == 3   # 三条约束的先后关系本身仍计为已核（成环检测的输入）
    assert report["events"] == []


def test_causes_are_not_temporal_edges(maker):
    book = Book(BOOK_A, "因果")
    c1 = book.event("c1", "custom", 100, title="果")
    c2 = book.event("c2", "custom", 50, title="因")
    c1.causes = [str(c2.id)]
    c2.causes = [str(c1.id)]              # 因果互指：不是时序环，也不是先后冲突
    book.event("c3", "custom", 60, title="孤果", causes=[str(uuid.uuid4())])   # 但引用存在性要核

    report = check(maker, book)

    assert _kinds(report) == [fc.KIND_DANGLING_REFERENCE]
    assert _messages(report) == ["「孤果」引用的起因事件已不存在"]
    assert report["checked"] == 3 and report["unknown_count"] == 0


# ============================================================
# C. 生死与后续行动
# ============================================================

def test_action_after_death_flags_explicit_actions(maker):
    book = Book(BOOK_A, "死后行动")
    hero = book.entity("hero", "林尘")
    book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    book.event("mv", "move", 200, title="远行", payload={"character_ids": [str(hero.id)]}, participant_ids=[hero.id])
    book.event("bt", "battle", 210, title="决战", payload={"character_ids": [str(hero.id)]})
    book.event("cr", "coronation", 220, title="即位", payload={"character_ids": [str(hero.id)]})

    report = check(maker, book)
    by_action = {f["evidence"]["action_event_id"]: f for f in _findings(report, fc.KIND_ACTION_AFTER_DEATH)}

    assert set(_kinds(report)) == {fc.KIND_ACTION_AFTER_DEATH} and len(report["findings"]) == 3
    assert by_action[str(_key(BOOK_A, "mv"))]["message"] == (
        "「林尘」已在 第1年4月11日 死亡（林尘之死），但 第1年7月21日 的「远行」里林尘仍在移动"
    )
    assert by_action[str(_key(BOOK_A, "bt"))]["message"] == (
        "「林尘」已在 第1年4月11日 死亡（林尘之死），但 第1年8月1日 的「决战」里林尘仍在参战"
    )
    assert by_action[str(_key(BOOK_A, "cr"))]["message"] == (
        "「林尘」已在 第1年4月11日 死亡（林尘之死），但 第1年8月11日 的「即位」里林尘仍在即位"
    )
    for action_id, finding in by_action.items():
        assert finding["event_ids"] == [str(_key(BOOK_A, "death")), action_id]
        assert finding["entity_ids"] == [str(hero.id)]
        assert finding["evidence"]["entity_name"] == "林尘"
        assert finding["evidence"]["death_event_id"] == str(_key(BOOK_A, "death"))
        assert finding["evidence"]["death_time"] == [100, 100]
        assert finding["severity"] == "error"
    assert by_action[str(_key(BOOK_A, "mv"))]["evidence"]["action_time"] == [200, 200]
    assert by_action[str(_key(BOOK_A, "mv"))]["evidence"]["action_type"] == "move"
    assert by_action[str(_key(BOOK_A, "mv"))]["evidence"]["field"] == "payload.character_ids"
    assert report["unknown_count"] == 0
    assert report["checked"] == 8   # 引用槽位 5（死亡×1 + 远行×2 + 决战 + 即位）+ 生死核对 3
    assert [e["title"] for e in report["events"]] == ["林尘之死", "远行", "决战", "即位"]
    assert report["events"][0]["time_precision"] is None and report["events"][0]["chapter_ref"] is None


def test_action_after_death_ignores_legal_and_uncertain_cases(maker):
    book = Book(BOOK_A, "生死边界")
    hero = book.entity("hero", "林尘")
    book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    book.event("before", "move", 50, title="生前远行", payload={"character_ids": [str(hero.id)]})        # 死前：合法
    book.event("sameday", "move", 100, title="同日启程", payload={"character_ids": [str(hero.id)]})      # 同日：先后不明
    book.event("span", "move", 90, 130, title="死在路上", payload={"character_ids": [str(hero.id)]})     # 死前出发：合法
    book.event("imported", "move", 400, title="夜行", participant_ids=[hero.id])                        # 批量导入形态：人物ID 即移动者
    book.event("nodate", "move", 500, title="无期之行", payload={"character_ids": [str(hero.id)]}, time_precision="unknown")
    book.event("funeral", "custom", 300, title="葬礼", participant_ids=[hero.id])                       # 自定义事件语义不明
    book.event("rumor", "battle", 310, title="传闻中的决战", participant_ids=[hero.id])                 # 参战者未写明

    report = check(maker, book)

    assert _kinds(report) == [fc.KIND_ACTION_AFTER_DEATH]
    finding = report["findings"][0]
    assert finding["message"] == "「林尘」已在 第1年4月11日 死亡（林尘之死），但 第2年2月6日 的「夜行」里林尘仍在移动"
    assert finding["evidence"]["action_event_id"] == str(_key(BOOK_A, "imported"))
    assert finding["evidence"]["field"] == "participant_ids"
    assert report["unknown_count"] == 3   # 无期之行 / 葬礼 / 传闻中的决战
    assert report["unknown_reasons"] == {"ambiguous_mention": 2, "action_time_unknown": 1}
    assert report["checked"] == 12        # 引用槽位 8 + 生死核对 4（生前 / 同日 / 死在路上 / 夜行）


def test_birth_after_death_does_not_revive_nor_alarm(maker):
    """现有结构不支持复活（fold 里死过就一直死）：不发明复活豁免，也不把「死后又出生」判成行动。"""
    book = Book(BOOK_A, "生死结构")
    hero = book.entity("hero", "林尘")
    book.event("death", "death", 100, payload={"character_id": str(hero.id)}, title="陨落")
    book.event("rebirth", "birth", 150, payload={"character_id": str(hero.id)}, title="转世")
    book.event("after", "move", 200, payload={"character_ids": [str(hero.id)]}, title="再出行")

    report = check(maker, book)

    assert _kinds(report) == [fc.KIND_ACTION_AFTER_DEATH]
    assert report["findings"][0]["evidence"]["action_event_id"] == str(_key(BOOK_A, "after"))
    assert report["unknown_count"] == 1   # 转世：当事人已死、类型语义不明 → 只计数


def test_dead_entity_without_archive_still_reported(maker):
    book = Book(BOOK_A, "已删档案")
    gone = uuid.uuid4()
    book.event("death", "death", 100, payload={"character_id": str(gone)}, title="旧人之死")
    book.event("after", "move", 200, payload={"character_ids": [str(gone)]}, title="之后")

    report = check(maker, book)

    actions = _findings(report, fc.KIND_ACTION_AFTER_DEATH)
    assert len(actions) == 1
    assert "一位已删除档案的人物" in actions[0]["message"]
    assert actions[0]["entity_ids"] == [str(gone)]
    # 引用本身悬空：另给引用错误（两件事各报各的）
    assert len(_findings(report, fc.KIND_DANGLING_REFERENCE)) == 2


# ============================================================
# D. 可信集边界
# ============================================================

def test_superseded_events_leave_the_trusted_set(maker):
    book = Book(BOOK_A, "修订链")
    hero = book.entity("hero", "林尘")
    death = book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    old_move = book.event("old-move", "move", 200, title="旧远行", payload={"character_ids": [str(hero.id)]})
    new_move = book.event(
        "new-move", "move", 50, title="新远行", payload={"character_ids": [str(hero.id)]}, supersedes=old_move.id,
    )
    book.edge("stale", old_move, death, "before")        # 碰到旧代的约束：不属当前可信事实
    book.edge("stale-self", old_move, old_move, "before")  # 旧代自指同样排除，且不得索引 trusted 旧 id 崩溃
    book.edge("fresh", new_move, death, "before")        # 链头上的约束：照常核对

    report = check(maker, book)

    assert report["findings"] == []
    assert report["excluded"] == {"superseded_events": 1, "candidates": 0, "edges_on_superseded": 2}
    assert report["scope"]["events"] == 2
    # 引用槽位 3（死亡.character_id / 新远行.character_ids / 新远行.supersedes）
    # + 约束 2（先后关系 + 时间对账）+ 生死核对 1（新远行 50 早于死亡 100）
    assert report["checked"] == 6
    assert report["unknown_count"] == 0


def test_superseded_death_does_not_kill(maker):
    book = Book(BOOK_A, "修订死亡")
    hero = book.entity("hero", "林尘")
    old_death = book.event("old-death", "death", 10, title="旧写法", payload={"character_id": str(hero.id)})
    book.event(
        "new-death", "death", 300, title="新写法", payload={"character_id": str(hero.id)}, supersedes=old_death.id,
    )
    book.event("between", "move", 200, title="改稿后仍活着", payload={"character_ids": [str(hero.id)]})
    book.event("after", "move", 400, title="新死之后", payload={"character_ids": [str(hero.id)]})

    report = check(maker, book)

    actions = _findings(report, fc.KIND_ACTION_AFTER_DEATH)
    assert [f["evidence"]["action_event_id"] for f in actions] == [str(_key(BOOK_A, "after"))]
    assert report["excluded"]["superseded_events"] == 1


def test_candidates_never_enter_the_fact_set(maker):
    book = Book(BOOK_A, "候选池")
    hero = book.entity("hero", "林尘")
    book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    book.candidate(
        "cand-pending", status="pending",
        draft={"event_type": "move", "time_start": 900, "participant_ids": [str(hero.id)], "summary": "候选里的死后行动"},
    )
    book.candidate(
        "cand-rejected", status="rejected",
        draft={"event_type": "move", "time_start": 901, "participant_ids": [str(uuid.uuid4())]},
    )

    report = check(maker, book)

    assert report["findings"] == []
    assert report["excluded"]["candidates"] == 2
    assert report["scope"]["events"] == 1
    assert "候选里的死后行动" not in json.dumps(report, ensure_ascii=False)


def test_repeat_is_stable_and_read_only(maker):
    book = Book(BOOK_A, "读写守卫")
    hero = book.entity("hero", "林尘")
    fort = book.location("fort", "北岸要塞")
    death = book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    late = book.event("late", "move", 200, title="死后远行", payload={"character_ids": [str(hero.id)]}, location_id=fort.id, causes=[str(uuid.uuid4())])
    book.edge("e1", late, death, "before")
    book.event("ghost", "custom", 300, participant_ids=["不是编号"], title="坏引用")   # 解析不了的引用值
    book.candidate("cand", status="pending", draft={})

    async def scenario():
        async with maker() as db:
            await commit(db, book)
        async with maker() as db:
            before = await row_counts(db)
        async with maker() as db:
            guard = ReadOnlySession(db)
            first = await fc.run_fact_check(guard, BOOK_A)
            second = await fc.run_fact_check(guard, BOOK_A)
            statements = len(guard.statements)
        async with maker() as db:
            after = await row_counts(db)
        return first, second, statements, before, after

    first, second, statements, before, after = asyncio.run(scenario())

    assert first == second
    assert json.dumps(first, ensure_ascii=False, sort_keys=True) == json.dumps(second, ensure_ascii=False, sort_keys=True)
    assert statements > 0
    assert before == after
    assert set(_kinds(first)) == {fc.KIND_ACTION_AFTER_DEATH, fc.KIND_TEMPORAL_TIME_CONFLICT, fc.KIND_DANGLING_REFERENCE}
    assert first["unknown_count"] == 1   # 「不是编号」解析不了：资料不全，不判
    assert first["unknown_reasons"] == {"unparsable_reference": 1}
    # 定位列：牵涉事件的在场人物与发生地（三类冲突都带，别书 / 悬空 id 不进）
    for finding in first["findings"]:
        assert finding["entity_ids"] == [str(hero.id)], finding["kind"]
        assert finding["location_ids"] == [str(fort.id)], finding["kind"]


def test_pure_checker_is_input_order_independent():
    def event(name, start, title, **extra):
        base = dict(
            id=_key(BOOK_A, name), sequence_num=start, event_type="custom", title=title,
            time_start=start, time_end=start, time_precision=None, chapter_ref=None,
            location_id=None, participant_ids=[], faction_ids=[], payload={}, causes=[],
            supersedes=None, note="",
        )
        base.update(extra)
        return SimpleNamespace(**base)

    a, b, c = event("a", 10, "甲"), event("b", 20, "乙"), event("c", 30, "丙")
    edges = [
        SimpleNamespace(id=_key(BOOK_A, "e1"), book_id=uuid.UUID(BOOK_A), subject_event_id=a.id, object_event_id=b.id, kind="before"),
        SimpleNamespace(id=_key(BOOK_A, "e2"), book_id=uuid.UUID(BOOK_A), subject_event_id=b.id, object_event_id=c.id, kind="before"),
        SimpleNamespace(id=_key(BOOK_A, "e3"), book_id=uuid.UUID(BOOK_A), subject_event_id=a.id, object_event_id=c.id, kind="after"),
    ]

    def snapshot(event_order, edge_order):
        return fc.FactSnapshot(
            book_id=BOOK_A, events=list(event_order), entities_by_id={}, locations_by_id={},
            relations=[], edges=list(edge_order), all_event_ids={str(e.id) for e in (a, b, c)}, excluded={},
        )

    forward = fc.check_facts(snapshot([a, b, c], edges))
    shuffled = fc.check_facts(snapshot([c, a, b], list(reversed(edges))))

    assert _kinds(forward) == [fc.KIND_TEMPORAL_TIME_CONFLICT, fc.KIND_TEMPORAL_CYCLE]
    assert forward == shuffled
    assert forward["findings"][1]["event_ids"] == [str(a.id), str(b.id), str(c.id)]
    assert forward["findings"][1]["evidence"]["edge_ids"] == sorted(str(e.id) for e in edges)


def test_module_has_no_llm_or_write_dependency():
    source = inspect.getsource(fc)
    for banned in ("services.llm", "call_llm", "openai", "db.add", "session.add", ".commit(", ".flush(", "insert(", "delete("):
        assert banned not in source, banned
    assert fc.FACT_CHECK_KINDS == (
        "action_after_death", "temporal_time_conflict", "temporal_cycle",
        "temporal_self_loop", "cross_book_reference", "dangling_reference",
    )
    assert set(fc._ACTION_VERBS) == {"move", "battle", "coronation"}
