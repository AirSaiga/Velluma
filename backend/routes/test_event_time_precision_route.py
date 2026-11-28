# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""事件 time_precision 录入对拍（docs/next-phase/18-temporal-constraints-input.md M2 §4.4 / §7「时间」行）。

对拍口径：TestClient + 真实 SQLite 临时库走完 HTTP → Schema → 路由合并校验 → 仓储全链，LLM 零调用。覆盖：
- Create：exact 点事件、interval 合法区间（含同日）、结束倒挂 422、exact 结束≠开始 422、
  unknown / 其它取值由 Schema 422（本版无 unknown 新建入口）、不传 = 存量 null 零变化；
- Response：存量 null 与 unknown 都如实返回（不因 unknown 失败）；
- Update（部分更新）：只改精度、只改一端日期都按「旧事件 + 请求体」的合并值校验；存量 unknown
  改标题不卡也不被改写；显式 null = 清回不指定；别书事件 404。
"""
import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.routes.world as world_routes
from backend.core.dependencies import get_db
from backend.services.world.test_fact_check import BOOK_A, BOOK_B, Book, commit, maker  # noqa: F401（夹具复用）

EVENTS = "/api/books/{book_id}/world/events"
URL = EVENTS.format(book_id="{book_id}")
ONE = URL + "/{event_id}"


def make_client(session_maker) -> TestClient:
    app = FastAPI()
    app.include_router(world_routes.router)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def book_client(maker, *books) -> TestClient:
    """落库书行（事件的外键目标）+ 可用的客户端；没有书行时建事件会被外键挡下。"""
    seed(maker, Book(BOOK_A, "录入"), *books)
    return make_client(maker)


def seed(session_maker, *books):
    async def scenario():
        async with session_maker() as db:
            await commit(db, *books)

    asyncio.run(scenario())


def stored_precision(maker, event_id):
    async def scenario():
        async with maker() as db:
            import backend.models as m

            row = await db.get(m.WorldEvent, event_id)
            return row.time_precision, row.time_start, row.time_end

    return asyncio.run(scenario())


def create(client, book_id=BOOK_A, **extra):
    # 世界页 createEvent 的请求形状：{...data, book_id}（路由校验 body.book_id == 路径 book_id）
    body = {"book_id": book_id, "event_type": "custom", "time_start": 100, "time_end": 100, "title": "点事件", **extra}
    return client.post(URL.format(book_id=book_id), json=body)


# ============================================================
# Create
# ============================================================

def test_create_exact_point_event(maker):
    client = book_client(maker)

    response = create(client, time_precision="exact")

    assert response.status_code == 200, response.text
    assert response.json()["time_precision"] == "exact"
    assert response.json()["time_end"] == response.json()["time_start"] == 100
    assert stored_precision(maker, response.json()["id"]) == ("exact", 100, 100)


def test_create_interval_accepts_any_non_inverted_range(maker):
    client = book_client(maker)

    for start, end in ((100, 130), (100, 100), (0, 400)):
        response = create(client, time_start=start, time_end=end, time_precision="interval", title="一段时期")
        assert response.status_code == 200, response.text
        assert response.json()["time_precision"] == "interval"
        assert (response.json()["time_start"], response.json()["time_end"]) == (start, end)


def test_create_rejects_inverted_interval(maker):
    client = book_client(maker)

    response = create(client, time_start=100, time_end=99, time_precision="interval")

    assert response.status_code == 422
    assert "结束日不能早于开始日" in response.text
    assert client.get(URL.format(book_id=BOOK_A)).json() == []   # 未写行


def test_create_rejects_exact_with_a_span(maker):
    client = book_client(maker)

    response = create(client, time_start=100, time_end=130, time_precision="exact")

    assert response.status_code == 422
    assert "明确一天" in response.text and "结束日必须与开始日相同" in response.text
    assert client.get(URL.format(book_id=BOOK_A)).json() == []


def test_create_rejects_unknown_and_other_values(maker):
    """本版不提供 unknown 新建入口：Create/Update 只接受 null|exact|interval。"""
    client = book_client(maker)

    for value in ("unknown", "circa", "EXACT", ""):
        response = create(client, time_precision=value)
        assert response.status_code == 422, value
        assert isinstance(response.json()["detail"], list)   # Schema 层拒绝
    assert client.get(URL.format(book_id=BOOK_A)).json() == []


def test_create_without_precision_keeps_legacy_null(maker):
    client = book_client(maker)

    response = create(client)

    assert response.status_code == 200
    assert response.json()["time_precision"] is None
    explicit_null = create(client, time_precision=None, title="显式空")
    assert explicit_null.status_code == 200 and explicit_null.json()["time_precision"] is None
    # 存量 null 不迁移、不强制改写：改别的字段后精度仍是 null
    edited = client.put(ONE.format(book_id=BOOK_A, event_id=response.json()["id"]), json={"title": "改名"})
    assert edited.status_code == 200 and edited.json()["time_precision"] is None and edited.json()["title"] == "改名"


def test_legacy_dates_without_precision_are_not_newly_constrained(maker):
    """旧行为不变：不指定精度的事件，起止时间不受新规则限制（存量区间事件照常保存）。"""
    client = book_client(maker)

    response = create(client, time_start=100, time_end=130)

    assert response.status_code == 200
    assert (response.json()["time_start"], response.json()["time_end"]) == (100, 130)


def test_quick_capture_move_default_is_a_thirty_day_interval(maker):
    """世界页移动事件新建默认「一段时期」+ 默认 30 天（QuickCapturePanel 的提交形状）。"""
    client = book_client(maker)

    response = client.post(
        URL.format(book_id=BOOK_A),
        json={
            "book_id": BOOK_A,
            "event_type": "move", "time_start": 365, "time_end": 395, "time_precision": "interval",
            "payload": {"character_ids": [], "from_location_id": "", "to_location_id": "", "path": []},
            "location_id": None, "note": "", "title": "",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["time_precision"] == "interval" and response.json()["time_end"] == 395


# ============================================================
# Response 容忍存量 unknown / null
# ============================================================

def test_response_returns_legacy_unknown_and_null_as_is(maker):
    book = Book(BOOK_A, "存量")
    unknown = book.event("u", "custom", 500, title="日期不详", time_precision="unknown")
    legacy = book.event("l", "custom", 100, 130, title="旧区间")
    exact = book.event("e", "custom", 10, title="明确", time_precision="exact")
    seed(maker, book)
    client = make_client(maker)

    response = client.get(URL.format(book_id=BOOK_A))

    assert response.status_code == 200, response.text
    by_id = {row["id"]: row for row in response.json()}
    assert by_id[str(unknown.id)]["time_precision"] == "unknown"
    assert by_id[str(legacy.id)]["time_precision"] is None
    assert by_id[str(exact.id)]["time_precision"] == "exact"


# ============================================================
# Update：按合并值校验（部分更新）
# ============================================================

def test_update_precision_only_validates_against_existing_dates(maker):
    book = Book(BOOK_A, "合并")
    span = book.event("span", "custom", 100, 130, title="旧区间")
    seed(maker, book)
    client = make_client(maker)
    url = ONE.format(book_id=BOOK_A, event_id=span.id)

    too_strict = client.put(url, json={"time_precision": "exact"})
    assert too_strict.status_code == 422 and "明确一天" in too_strict.text

    ok = client.put(url, json={"time_precision": "interval"})
    assert ok.status_code == 200 and ok.json()["time_precision"] == "interval"
    assert (ok.json()["time_start"], ok.json()["time_end"]) == (100, 130)


def test_update_one_end_only_validates_the_merged_range(maker):
    book = Book(BOOK_A, "合并")
    span = book.event("span", "custom", 100, 130, title="一段时期", time_precision="interval")
    point = book.event("point", "custom", 100, title="明确一天", time_precision="exact")
    seed(maker, book)
    client = make_client(maker)
    span_url = ONE.format(book_id=BOOK_A, event_id=span.id)
    point_url = ONE.format(book_id=BOOK_A, event_id=point.id)

    assert client.put(span_url, json={"time_start": 200}).status_code == 422        # 200 > 130：倒挂
    assert client.put(span_url, json={"time_end": 50}).status_code == 422           # 50 < 100：倒挂
    moved = client.put(span_url, json={"time_start": 50})
    assert moved.status_code == 200 and (moved.json()["time_start"], moved.json()["time_end"]) == (50, 130)
    same_day = client.put(span_url, json={"time_start": 130, "time_end": 130})       # 区间收到同一天仍合法
    assert same_day.status_code == 200 and same_day.json()["time_precision"] == "interval"

    assert client.put(point_url, json={"time_end": 130}).status_code == 422         # exact 不能只改一端
    both = client.put(point_url, json={"time_start": 200, "time_end": 200})        # 两端一致：合法
    assert both.status_code == 200 and both.json()["time_precision"] == "exact"
    # 「一段时期」收成「明确一天」：请求同时把两端收到同一天（表单预览过这一变化）
    collapse = client.put(span_url, json={"time_precision": "exact", "time_start": 50, "time_end": 50})
    assert collapse.status_code == 200 and (collapse.json()["time_start"], collapse.json()["time_end"]) == (50, 50)
    assert collapse.json()["time_precision"] == "exact"
    assert stored_precision(maker, str(span.id)) == ("exact", 50, 50)


def test_update_legacy_unknown_event_is_neither_blocked_nor_rewritten(maker):
    book = Book(BOOK_A, "存量 unknown")
    unknown = book.event("u", "custom", 500, title="日期不详", time_precision="unknown")
    seed(maker, book)
    client = make_client(maker)
    url = ONE.format(book_id=BOOK_A, event_id=unknown.id)

    renamed = client.put(url, json={"title": "改个名"})
    assert renamed.status_code == 200 and renamed.json()["title"] == "改个名"
    assert renamed.json()["time_precision"] == "unknown"                       # 不伪造、不迁移
    redated = client.put(url, json={"time_start": 20, "time_end": 10})        # 存量 unknown：不新增约束（旧行为）
    assert redated.status_code == 200 and redated.json()["time_precision"] == "unknown"
    assert client.put(url, json={"time_precision": "unknown"}).status_code == 422   # 但不能借 Update 写入 unknown


def test_update_explicit_null_clears_precision_and_omitted_key_keeps_it(maker):
    book = Book(BOOK_A, "清空")
    exact = book.event("e", "custom", 10, title="明确", time_precision="exact")
    seed(maker, book)
    client = make_client(maker)
    url = ONE.format(book_id=BOOK_A, event_id=exact.id)

    untouched = client.put(url, json={"note": "只改备注"})                      # 未传键：保持
    assert untouched.json()["time_precision"] == "exact"
    cleared = client.put(url, json={"time_precision": None})                     # 显式 null：清回不指定
    assert cleared.status_code == 200 and cleared.json()["time_precision"] is None
    assert stored_precision(maker, str(exact.id))[0] is None
    restored = client.put(url, json={"time_precision": "interval", "time_end": 30})   # 撤销路径：区间回来
    assert restored.status_code == 200 and restored.json()["time_precision"] == "interval"


def test_update_and_delete_reject_other_book_and_missing_events(maker):
    book_a = Book(BOOK_A, "本书")
    mine = book_a.event("mine", "custom", 10, title="本书事件")
    book_b = Book(BOOK_B, "别书")
    theirs = book_b.event("theirs", "custom", 10, title="别书事件")
    seed(maker, book_a, book_b)
    client = make_client(maker)

    response = client.put(ONE.format(book_id=BOOK_A, event_id=theirs.id), json={"time_precision": "exact"})

    assert response.status_code == 404
    assert stored_precision(maker, str(theirs.id))[0] is None                  # 别书事件一字不动
    assert client.delete(ONE.format(book_id=BOOK_A, event_id=theirs.id)).status_code == 404
    assert stored_precision(maker, str(theirs.id))[0] is None                  # DELETE 同样不得越书
    assert client.put(ONE.format(book_id=BOOK_A, event_id=mine.id), json={"time_precision": "exact"}).status_code == 200
    import uuid

    assert client.put(ONE.format(book_id=BOOK_A, event_id=uuid.uuid4()), json={"title": "x"}).status_code == 404
    assert client.delete(ONE.format(book_id=BOOK_A, event_id=uuid.uuid4())).status_code == 404
