# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""事实检查路由对拍（GET /api/books/{book_id}/world/fact-check）。

对拍口径：路由真实注册（router 路由表 + main.py include）；TestClient + 真实 SQLite
临时库走完 HTTP → 依赖注入 → 仓储查询全链——FakeDb 过浅会漏掉导入 / 查询错误
（test_world_kernel_routes 的教训），这里不设 FakeDb。覆盖：成功 / 空结果 /
书不存在 / 非法 book_id 422 / 书级隔离 / 重复请求逐字节稳定 / 服务异常不吞成空报告。
"""
import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.routes.world as world_routes
import backend.services.world.fact_check as fc
from backend.core.dependencies import get_db
from backend.services.world.test_fact_check import BOOK_A, BOOK_B, BOOK_C, Book, commit, maker  # noqa: F401（夹具复用）

URL = "/api/books/{book_id}/world/fact-check"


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


def conflicting_book(book_id=BOOK_A, title="路由对拍"):
    book = Book(book_id, title)
    hero = book.entity("hero", "林尘")
    book.event("death", "death", 100, title="林尘之死", payload={"character_id": str(hero.id)})
    book.event("late", "move", 200, title="死后远行", payload={"character_ids": [str(hero.id)]})
    book.event("ghost", "custom", 300, title="认错人", participant_ids=["00000000-0000-4000-8000-00000000dead"])
    return book


def test_route_is_registered_on_world_router_and_main():
    registered = {
        (getattr(route, "path", ""), tuple(sorted(getattr(route, "methods", None) or ())))
        for route in world_routes.router.routes
    }
    assert (URL, ("GET",)) in registered

    main_py = Path(world_routes.__file__).resolve().parents[1] / "main.py"
    main_source = main_py.read_text(encoding="utf-8")
    assert "from backend.routes.world import router as world_router" in main_source
    assert "app.include_router(world_router)" in main_source   # 路由随 world_router 一起进正式应用


def test_empty_world_200_zero_report(maker):
    client = make_client(maker)

    response = client.get(URL.format(book_id=BOOK_A))

    assert response.status_code == 200
    assert response.json() == {
        "book_id": BOOK_A,
        "checked": 0,
        "findings": [],
        "unknown_count": 0,
        "unknown_reasons": {},
        "excluded": {"superseded_events": 0, "candidates": 0, "edges_on_superseded": 0},
        "scope": {"events": 0, "entities": 0, "locations": 0, "relations": 0, "edges": 0},
        "events": [],
    }


def test_unknown_book_200_zero_report(maker):
    """与同级只读端点同契约：书不存在不报 404，返回全零报告。"""
    client = make_client(maker)

    response = client.get(URL.format(book_id=BOOK_C))

    assert response.status_code == 200
    assert response.json()["book_id"] == BOOK_C
    assert response.json()["findings"] == []


def test_invalid_book_id_is_422(maker):
    client = make_client(maker)

    response = client.get("/api/books/not-a-uuid/world/fact-check")

    assert response.status_code == 422
    assert "findings" not in response.json()


def test_conflicts_come_through_http_with_evidence(maker):
    seed(maker, conflicting_book())
    client = make_client(maker)

    response = client.get(URL.format(book_id=BOOK_A))

    assert response.status_code == 200
    body = response.json()
    assert body["book_id"] == BOOK_A
    assert {f["kind"] for f in body["findings"]} == {fc.KIND_ACTION_AFTER_DEATH, fc.KIND_DANGLING_REFERENCE}
    assert body["checked"] == 4 and body["unknown_count"] == 0   # 引用槽位 3 + 生死核对 1
    assert body["scope"] == {"events": 3, "entities": 1, "locations": 0, "relations": 0, "edges": 0}
    action = next(f for f in body["findings"] if f["kind"] == fc.KIND_ACTION_AFTER_DEATH)
    assert action["severity"] == "error"
    assert action["message"] == "「林尘」已在 第1年4月11日 死亡（林尘之死），但 第1年7月21日 的「死后远行」里林尘仍在移动"
    assert action["evidence"]["death_event_id"] and action["evidence"]["action_event_id"]
    assert set(action) == {"kind", "severity", "message", "event_ids", "entity_ids", "location_ids", "evidence"}
    assert [e["title"] for e in body["events"]] == ["林尘之死", "死后远行", "认错人"]
    dangling = next(f for f in body["findings"] if f["kind"] == fc.KIND_DANGLING_REFERENCE)
    assert dangling["message"] == "「认错人」引用的人物已不存在"
    assert dangling["evidence"]["missing_ids"] == ["00000000-0000-4000-8000-00000000dead"]


def test_book_isolation_over_http(maker):
    seed(maker, conflicting_book(BOOK_A), conflicting_book(BOOK_B, "另一本"))
    client = make_client(maker)

    report_a = client.get(URL.format(book_id=BOOK_A)).json()
    report_b = client.get(URL.format(book_id=BOOK_B)).json()

    assert report_a["book_id"] == BOOK_A and report_b["book_id"] == BOOK_B
    assert {f["kind"] for f in report_a["findings"]} == {f["kind"] for f in report_b["findings"]}
    assert {e["id"] for e in report_a["events"]}.isdisjoint({e["id"] for e in report_b["events"]})
    assert all(str(f["evidence"]["source_id"]) in {e["id"] for e in report_a["events"]} for f in report_a["findings"])


def test_repeated_gets_are_identical(maker):
    seed(maker, conflicting_book())
    client = make_client(maker)

    first = client.get(URL.format(book_id=BOOK_A))
    second = client.get(URL.format(book_id=BOOK_A))

    assert first.status_code == second.status_code == 200
    assert first.content == second.content   # 逐字节稳定：响应里没有时间戳等易变字段


def test_service_failure_is_500_not_an_empty_report(maker, monkeypatch):
    """失败即失败：不把异常吞成「未发现冲突」的假安心报告。"""
    async def boom(db, book_id):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(fc, "run_fact_check", boom)
    client = make_client(maker, raise_server_exceptions=False)

    response = client.get(URL.format(book_id=BOOK_A))

    assert response.status_code == 500
    assert b"findings" not in response.content   # 不吞成「未发现冲突」的空报告
