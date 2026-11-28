# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""先后约束三端点对拍（docs/next-phase/18-temporal-constraints-input.md M1 §7）。

对拍口径：路由真实注册（router 路由表 + main.py include）；TestClient + 真实 SQLite
临时库走完 HTTP → 依赖注入 → 仓储查询全链（不设 FakeDb），LLM 零调用。覆盖：
- 创建：before 规范化、after 规范成反向 before、响应 Schema、落库方向；
- 隔离：跨书端点 400、superseded 端点 400、悬空 404、删除他书边 404；
- 输入：自指 422、非法 kind 422、重复规范形幂等、after 与反向 before 同义幂等
  （含库里存量 after 边的同义创建）；
- 成环：二元环 / 三元环 / 试加边 409 带环上事件 id / 无环合法创建；
- 删除：作者移除约束、事件不受影响、重复删除 404；
- 检查闭环：新建约束能被 17 的事实检查读到，明确时间冲突带关联事件标题；删除后旧冲突消失。
"""
import asyncio
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.routes.world as world_routes
import backend.services.world.fact_check as fc
from backend.core.dependencies import get_db
from backend.services.world.test_fact_check import BOOK_A, BOOK_B, BOOK_C, Book, commit, maker  # noqa: F401（夹具复用）

BASE = "/api/books/{book_id}/world/event-edges"
URL = BASE.format(book_id="{book_id}")
URL_ONE = URL + "/{edge_id}"
FACT = "/api/books/{book_id}/world/fact-check"
EVENTS = "/api/books/{book_id}/world/events"


def make_client(session_maker, *, raise_server_exceptions=True) -> TestClient:
    """只装 world 路由的最小应用：依赖注入换成临时库（不 import backend.main，零启动副作用）。"""
    app = FastAPI()
    app.include_router(world_routes.router)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def seed(session_maker, *books):
    async def scenario():
        async with session_maker() as db:
            await commit(db, *books)

    asyncio.run(scenario())


def post_edge(client, book_id, subject, obj, kind):
    return client.post(
        URL.format(book_id=book_id),
        json={"subject_event_id": str(subject), "object_event_id": str(obj), "kind": kind},
    )


def three_events(book_id=BOOK_A, title="排先后"):
    """三条无日期冲突的正式事件：甲 10 / 乙 20 / 丙 30。"""
    book = Book(book_id, title)
    return book, book.event("a", "custom", 10, title="甲"), book.event("b", "custom", 20, title="乙"), book.event("c", "custom", 30, title="丙")


def edge_count(maker, book_id=BOOK_A):
    async def scenario():
        async with maker() as db:
            from sqlalchemy import func, select

            import backend.models as m

            return (await db.execute(select(func.count()).select_from(m.WorldEventEdge).where(m.WorldEventEdge.book_id == book_id))).scalar_one()

    return asyncio.run(scenario())


def event_rows(maker, book_id=BOOK_A):
    async def scenario():
        async with maker() as db:
            from sqlalchemy import select

            import backend.models as m

            rows = (await db.execute(select(m.WorldEvent).where(m.WorldEvent.book_id == book_id).order_by(m.WorldEvent.sequence_num))).scalars().all()
            return [
                (str(r.id), r.event_type, r.time_start, r.time_end, r.title, r.note, r.time_precision, list(r.participant_ids or []))
                for r in rows
            ]

    return asyncio.run(scenario())


# ============================================================
# 注册与响应 Schema
# ============================================================

def test_routes_are_registered_on_world_router_and_main():
    registered = {
        (getattr(route, "path", ""), tuple(sorted(getattr(route, "methods", None) or ())))
        for route in world_routes.router.routes
    }
    assert (URL, ("GET",)) in registered
    assert (URL, ("POST",)) in registered
    assert (URL_ONE, ("DELETE",)) in registered

    from pathlib import Path

    main_py = Path(world_routes.__file__).resolve().parents[1] / "main.py"
    main_source = main_py.read_text(encoding="utf-8")
    assert "app.include_router(world_router)" in main_source   # 随 world_router 一起进正式应用


def test_empty_book_lists_nothing(maker):
    client = make_client(maker)

    response = client.get(URL.format(book_id=BOOK_C))

    assert response.status_code == 200
    assert response.json() == []


def test_invalid_book_id_is_422(maker):
    client = make_client(maker)

    assert client.get("/api/books/not-a-uuid/world/event-edges").status_code == 422
    assert client.post("/api/books/not-a-uuid/world/event-edges", json={}).status_code == 422


# ============================================================
# 创建：规范化与响应
# ============================================================

def test_create_before_keeps_direction_and_shape(maker):
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)

    response = post_edge(client, BOOK_A, a.id, b.id, "before")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"id", "book_id", "subject_event_id", "object_event_id", "kind", "created_at", "deduplicated"}
    assert body["book_id"] == BOOK_A
    assert body["subject_event_id"] == str(a.id) and body["object_event_id"] == str(b.id)
    assert body["kind"] == "before" and body["deduplicated"] is False
    assert isinstance(body["created_at"], str) and body["created_at"]
    listed = client.get(URL.format(book_id=BOOK_A)).json()
    assert listed == [{k: v for k, v in body.items() if k != "deduplicated"}]


def test_create_after_is_normalized_to_reverse_before(maker):
    """甲在乙之后 → 落库 (乙, 甲, before)；库里只剩规范形。"""
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)

    body = post_edge(client, BOOK_A, a.id, b.id, "after").json()

    assert body["subject_event_id"] == str(b.id) and body["object_event_id"] == str(a.id)
    assert body["kind"] == "before"
    stored = edge_count(maker)
    assert stored == 1
    assert [e["kind"] for e in client.get(URL.format(book_id=BOOK_A)).json()] == ["before"]


# ============================================================
# 输入：自指 / 非法 kind / 幂等
# ============================================================

def test_self_reference_is_rejected(maker):
    book, a, _, _ = three_events()
    seed(maker, book)
    client = make_client(maker)

    for kind in ("before", "after"):
        response = post_edge(client, BOOK_A, a.id, a.id, kind)
        assert response.status_code == 422
        assert "自己" in response.json()["detail"]
    assert edge_count(maker) == 0


def test_invalid_kind_is_rejected_by_schema(maker):
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)

    for kind in ("during", "BEFORE", "", "simultaneous", None):
        response = post_edge(client, BOOK_A, a.id, b.id, kind)
        assert response.status_code == 422, kind
        assert "detail" in response.json() and isinstance(response.json()["detail"], list)
    missing = client.post(URL.format(book_id=BOOK_A), json={"subject_event_id": str(a.id)})
    assert missing.status_code == 422
    assert edge_count(maker) == 0


def test_duplicate_canonical_form_is_idempotent(maker):
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)

    first = post_edge(client, BOOK_A, a.id, b.id, "before").json()
    second = post_edge(client, BOOK_A, a.id, b.id, "before").json()
    third = post_edge(client, BOOK_A, b.id, a.id, "after").json()   # 乙在甲之后 = 同一条

    assert second["id"] == first["id"] and third["id"] == first["id"]
    assert first["deduplicated"] is False
    assert second["deduplicated"] is True and third["deduplicated"] is True
    assert edge_count(maker) == 1


def test_after_and_reverse_before_are_synonyms_both_ways(maker):
    book, a, b, c = three_events()
    seed(maker, book)
    client = make_client(maker)

    first = post_edge(client, BOOK_A, a.id, b.id, "after").json()     # 甲在乙之后
    same = post_edge(client, BOOK_A, b.id, a.id, "before").json()     # 乙在甲之前 = 同一条
    assert same["id"] == first["id"] and same["deduplicated"] is True

    other = post_edge(client, BOOK_A, b.id, c.id, "after").json()     # 乙在丙之后（另一对事件）
    assert other["id"] != first["id"] and other["deduplicated"] is False
    mirror = post_edge(client, BOOK_A, c.id, b.id, "before").json()   # 丙在乙之前 = 同一条
    assert mirror["id"] == other["id"] and mirror["deduplicated"] is True
    assert edge_count(maker) == 2


def test_dedup_covers_legacy_after_rows_in_the_database(maker):
    """库里存量是 after 写法（B1 / 备份还原）：作者用 before 说法录同一关系，仍命中既有记录。"""
    book, a, b, _ = three_events()
    book.edge("legacy", a, b, "after")          # 甲在乙之后 ≡ 乙在甲之前
    book.edge("legacy-unknown", b, a, "during")  # 类型不明：查重不认、成环也不进图
    seed(maker, book)
    client = make_client(maker)

    same = post_edge(client, BOOK_A, b.id, a.id, "before").json()
    assert same["deduplicated"] is True and same["id"] == str(book.rows[-2].id)
    assert edge_count(maker) == 2

    # 类型不明的那条既不挡合法创建、也不挡真正会成环的那条
    fresh = post_edge(client, BOOK_A, a.id, b.id, "before")   # 甲在乙之前 → 与「乙在甲之前」成二元环
    assert fresh.status_code == 409
    assert sorted(fresh.json()["detail"]["event_ids"]) == sorted([str(a.id), str(b.id)])


# ============================================================
# 隔离：跨书 / superseded / 悬空
# ============================================================

def test_cross_book_dangling_and_superseded_endpoints_are_rejected(maker):
    book_a, a, _, _ = three_events()
    book_b, other, _, _ = three_events(BOOK_B, "另一本")
    superseded = book_a.event("old", "custom", 5, title="旧写法")
    book_a.event("new", "custom", 6, title="新写法", supersedes=superseded.id)
    seed(maker, book_a, book_b)
    client = make_client(maker)

    for subject, obj in ((a.id, other.id), (other.id, a.id)):
        response = post_edge(client, BOOK_A, subject, obj, "before")
        assert response.status_code == 400
        assert "同一本书" in response.json()["detail"]
    ghost = uuid.uuid4()
    for subject, obj in ((a.id, ghost), (ghost, a.id)):
        response = post_edge(client, BOOK_A, subject, obj, "before")
        assert response.status_code == 404
        assert "不存在" in response.json()["detail"]
    for subject, obj in ((a.id, superseded.id), (superseded.id, a.id)):
        response = post_edge(client, BOOK_A, subject, obj, "after")
        assert response.status_code == 400
        assert "修订" in response.json()["detail"]
    assert edge_count(maker, BOOK_A) == 0 and edge_count(maker, BOOK_B) == 0


def test_edges_on_superseded_events_stay_out_of_the_cycle_graph(maker):
    """碰到旧代的约束不参与成环预检（与事实检查同一排除规则）。"""
    book, a, b, _ = three_events()
    old = book.event("old", "custom", 1, title="旧远行")
    book.event("new", "custom", 2, title="新远行", supersedes=old.id)
    book.edge("stale", old, a, "before")
    seed(maker, book)
    client = make_client(maker)

    assert post_edge(client, BOOK_A, b.id, a.id, "before").status_code == 200   # 乙 → 甲，不被旧代边挡
    closing = post_edge(client, BOOK_A, a.id, b.id, "before")
    assert closing.status_code == 409
    assert sorted(closing.json()["detail"]["event_ids"]) == sorted([str(a.id), str(b.id)])


# ============================================================
# 成环
# ============================================================

def test_binary_cycle_is_409_with_event_ids_and_no_row_written(maker):
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)
    post_edge(client, BOOK_A, a.id, b.id, "before")

    for subject, obj, kind in ((b.id, a.id, "before"), (a.id, b.id, "after")):
        response = post_edge(client, BOOK_A, subject, obj, kind)
        assert response.status_code == 409
        detail = response.json()["detail"]
        assert detail["code"] == "temporal_cycle"
        assert sorted(detail["event_ids"]) == sorted([str(a.id), str(b.id)])
        assert detail["message"] == "这条先后要求会与已有记录形成矛盾，排不出一致的顺序：「甲」、「乙」"
        assert edge_count(maker) == 1


def test_ternary_cycle_is_409_listing_the_whole_cycle(maker):
    book, a, b, c = three_events()
    seed(maker, book)
    client = make_client(maker)
    assert post_edge(client, BOOK_A, a.id, b.id, "before").status_code == 200
    assert post_edge(client, BOOK_A, c.id, b.id, "after").status_code == 200   # 乙在丙之前

    response = post_edge(client, BOOK_A, c.id, a.id, "before")                 # 丙 → 甲 闭合三元环

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert sorted(detail["event_ids"]) == sorted([str(a.id), str(b.id), str(c.id)])
    assert detail["message"].endswith("：「甲」、「乙」、「丙」")
    assert edge_count(maker) == 2


def test_legal_creations_never_blocked(maker):
    """链、菱形、多入多出、after 写法：无环就能建。"""
    book = Book(BOOK_A, "合法")
    a, b, c, d = (book.event(k, "custom", t, title=t_) for k, t, t_ in (("a", 10, "甲"), ("b", 20, "乙"), ("c", 30, "丙"), ("d", 40, "丁")))
    seed(maker, book)
    client = make_client(maker)

    for subject, obj, kind in (
        (a.id, b.id, "before"), (b.id, c.id, "before"),                       # 链
        (a.id, c.id, "before"),                                              # 捷径（a→c 与 a→b→c 不矛盾）
        (b.id, d.id, "before"), (c.id, d.id, "before"),                      # 菱形收口
        (d.id, a.id, "after"),                                              # after 写法：丁在甲之后 ≡ 甲→丁
    ):
        response = post_edge(client, BOOK_A, subject, obj, kind)
        assert response.status_code == 200, (subject, obj, kind, response.text)
        assert response.json()["deduplicated"] is False
    listed = client.get(URL.format(book_id=BOOK_A)).json()
    assert len(listed) == 6 and all(e["kind"] == "before" for e in listed)
    # 合法图在事实检查里也不得报先后排不成线
    report = client.get(FACT.format(book_id=BOOK_A)).json()
    assert fc.KIND_TEMPORAL_CYCLE not in [f["kind"] for f in report["findings"]]
    assert report["scope"]["edges"] == 6


# ============================================================
# 删除
# ============================================================

def test_delete_removes_only_the_constraint_and_events_stay_intact(maker):
    book, a, b, c = three_events()
    book.event("d", "move", 50, 80, title="远行", note="备注", participant_ids=[], payload={"character_ids": []})
    seed(maker, book)
    client = make_client(maker)
    keep = post_edge(client, BOOK_A, a.id, b.id, "before").json()
    gone = post_edge(client, BOOK_A, c.id, b.id, "before").json()
    before_events = event_rows(maker)

    response = client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=gone["id"]))

    assert response.status_code == 200 and response.json() == {"deleted": True}
    assert [e["id"] for e in client.get(URL.format(book_id=BOOK_A)).json()] == [keep["id"]]
    assert event_rows(maker) == before_events                       # 事件一字不动
    assert client.get(EVENTS.format(book_id=BOOK_A)).status_code == 200
    assert len(client.get(EVENTS.format(book_id=BOOK_A)).json()) == 4


def test_delete_is_scoped_to_the_book_and_repeat_is_404(maker):
    book_a, a, b, _ = three_events()
    book_b, x, y, _ = three_events(BOOK_B, "另一本")
    seed(maker, book_a, book_b)
    client = make_client(maker)
    edge_b = post_edge(client, BOOK_B, x.id, y.id, "before").json()
    edge_a = post_edge(client, BOOK_A, a.id, b.id, "before").json()

    assert client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=edge_b["id"])).status_code == 404   # 他书边
    assert client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=uuid.uuid4())).status_code == 404   # 不存在
    assert edge_count(maker, BOOK_B) == 1
    assert client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=edge_a["id"])).status_code == 200
    assert client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=edge_a["id"])).status_code == 404   # 重复删除
    assert edge_count(maker) == 0


def test_list_only_returns_this_book(maker):
    book_a, a, b, _ = three_events()
    book_b, x, y, _ = three_events(BOOK_B, "另一本")
    seed(maker, book_a, book_b)
    client = make_client(maker)
    only_a = post_edge(client, BOOK_A, a.id, b.id, "before").json()
    only_b = post_edge(client, BOOK_B, x.id, y.id, "before").json()

    assert [e["id"] for e in client.get(URL.format(book_id=BOOK_A)).json()] == [only_a["id"]]
    assert [e["id"] for e in client.get(URL.format(book_id=BOOK_B)).json()] == [only_b["id"]]


# ============================================================
# 检查闭环：创建 → 17 读到 → 删除 → 冲突消失
# ============================================================

def test_fact_check_reads_new_edges_and_forgets_deleted_ones(maker):
    """甲（第 10 日）被标在乙（第 20 日）之后：数值上矛盾 → 事实检查应指出并带关联事件标题。"""
    book, a, b, _ = three_events()
    seed(maker, book)
    client = make_client(maker)
    before = client.get(FACT.format(book_id=BOOK_A)).json()
    assert before["findings"] == [] and before["scope"]["edges"] == 0

    created = post_edge(client, BOOK_A, a.id, b.id, "after").json()   # 甲在乙之后

    after = client.get(FACT.format(book_id=BOOK_A)).json()
    conflicts = [f for f in after["findings"] if f["kind"] == fc.KIND_TEMPORAL_TIME_CONFLICT]
    assert len(conflicts) == 1
    finding = conflicts[0]
    assert finding["evidence"]["edge_id"] == created["id"]
    assert sorted(finding["event_ids"]) == sorted([str(a.id), str(b.id)])
    # 库里是规范形（乙 → 甲），事实检查按规范方向措辞——after 与反向 before 是同一条事实
    assert finding["message"] == "「乙」被标在「甲」之前，但「乙」开始于 第1年1月21日，晚于「甲」结束的 第1年1月11日"
    assert {e["title"] for e in after["events"]} == {"甲", "乙"}     # 关联事件可定位
    assert after["scope"]["edges"] == 1 and after["checked"] == before["checked"] + 2

    assert client.delete(URL_ONE.format(book_id=BOOK_A, edge_id=created["id"])).status_code == 200

    again = client.get(FACT.format(book_id=BOOK_A)).json()
    assert again == before                                              # 删除后旧冲突消失，报告回到创建前
