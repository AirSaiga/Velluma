# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布路由全链对拍（TestClient + 真实 SQLite 临时库，LLM 全 mock，零真实调用）。

对拍口径（设计 04 §3.1「归属与降级」+ S1 退出门「用量与 trace 可查」）：HTTP →
依赖注入 → service → Chapter CAS 全链；建议/候选/采纳/放弃/取消/导出/导入/快照/
用量端点形状；别书别章候选不能写入；路由真实注册（router 路由表 + main.py include）；
图任务全部绑定 Chapter（书级用量无孤儿记录），stage 标签为作者语言且独立成链路。
"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

import backend.models as m
import backend.routes.chapter_generation.usage as U
import backend.routes.story_graph as rt
import backend.services.story_graph.candidates as C
import backend.services.story_graph.graph_context as GC
import backend.services.story_graph.proposals as PR
from backend.core.dependencies import get_db
from backend.services.workflows.short_story.state import content_hash
from backend.services.workflows.short_story.testkit import FakeResult, make_stack, seed_book_chapter

from backend.services.story_graph.testkit import section, seed_graph

TEXT = "林尘把伞偏向旧友，自己半边肩膀淋在雨里。\n\n旧友没有说话。"
RECONCILE = json.dumps({"summary": "雨里无言同行", "consistent": [], "changes": []}, ensure_ascii=False)
NEXT = json.dumps({"candidates": [
    {"title": "她原谅旧友", "summary": "关系缓和", "change": "主动权转向信任", "why": "承接雨里同行", "difference": "不揭真相"},
    {"title": "她当场质问", "summary": "冲突爆发", "change": "秘密进入明面", "why": "情绪到顶", "difference": "立即爆发"},
]}, ensure_ascii=False)


def make_client(session_maker) -> TestClient:
    app = FastAPI()
    app.include_router(rt.router)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _patch(monkeypatch, responses):
    calls = []

    async def fake(system_prompt, user_prompt, **kwargs):
        calls.append({"system": system_prompt, "user": user_prompt, "kwargs": kwargs})
        item = responses.pop(0) if responses else FakeResult("")
        return item(system_prompt, user_prompt) if callable(item) else item

    for mod in (C, PR):
        monkeypatch.setattr(mod, "call_llm_with_usage", fake)
        monkeypatch.setattr(mod, "create_trace", lambda *a, **k: None)
        monkeypatch.setattr(mod, "clear_trace", lambda: None)

    async def _fa(*a, **k):
        return SimpleNamespace(kg=None, proper_nouns=[], memory_echoes=[],
                               bundle=SimpleNamespace(canon_context="", character_secrets=[], spatial_brief="",
                                                      texture_contracts=None))
    monkeypatch.setattr(GC, "assemble_stitch_context", _fa)
    return calls


def _routes():
    return {(getattr(r, "path", ""), tuple(sorted(getattr(r, "methods", None) or ()))) for r in rt.router.routes}


def test_routes_registered_on_router_and_main():
    registered = _routes()
    for path, method in [
        ("/api/books/{book_id}/story-graph", ("GET",)), ("/api/books/{book_id}/story-graph", ("POST",)),
        ("/api/story-graphs/{graph_id}/changes", ("POST",)), ("/api/story-graphs/{graph_id}/view", ("PATCH",)),
        ("/api/story-graphs/{graph_id}/proposals", ("POST",)),
        ("/api/story-nodes/{node_id}/text", ("GET",)), ("/api/story-nodes/{node_id}/context-preview", ("GET",)),
        ("/api/story-nodes/{node_id}/text-candidates", ("POST",)),
        ("/api/story-text-candidates/{candidate_id}/apply", ("POST",)),
        ("/api/story-text-candidates/{candidate_id}", ("PATCH",)), ("/api/story-text-candidates/{candidate_id}", ("DELETE",)),
        ("/api/story-text-candidates/{candidate_id}/cancel", ("POST",)),
        ("/api/story-graphs/{graph_id}/export", ("GET",)), ("/api/story-graphs/{graph_id}/snapshots", ("GET",)),
        ("/api/books/{book_id}/story-graph/usage", ("GET",)), ("/api/chapters/{chapter_id}/story-graph/usage", ("GET",)),
    ]:
        assert (path, method) in registered, (path, method)
    main_source = (Path(rt.__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    assert "from backend.routes.story_graph import router as story_graph_router" in main_source
    assert "app.include_router(story_graph_router)" in main_source
    assert "mark_interrupted_candidates" in main_source  # lifespan：遗留 generating 标 interrupted


def _changes(client, gid, ops, base_revision, **extra):
    return client.post(f"/api/story-graphs/{gid}/changes", json={"base_revision": base_revision, "operations": ops, **extra})


def test_full_chain_over_http(monkeypatch):
    _engine, maker = make_stack()
    client = make_client(maker)
    calls = _patch(monkeypatch, [])

    # ---- 空态：不伪造起点 ----
    async def seed():
        async with maker() as db:
            book, chapter = await seed_book_chapter(db)
            return str(book.id), str(chapter.id)
    book_id, chapter_id = asyncio.run(seed())
    resp = client.get(f"/api/books/{book_id}/story-graph")
    assert resp.status_code == 200 and resp.json()["graph"] is None
    # 不存在的书 → 空态（建图时才校验章节）
    assert client.get("/api/books/00000000-0000-4000-8000-000000000000/story-graph").json()["graph"] is None

    # ---- 建图：念头 + 第一个场景（proposed）----
    resp = client.post(f"/api/books/{book_id}/story-graph", json={"premise": "雨夜，退休司机再次坐上过去的线路",
                                                                   "first_scene": {"title": "末班车", "summary": "他回到旧线路"}})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    gid = body["graph"]["id"]
    scene_id = body["nodes"][0]["id"]
    assert body["graph"]["revision"] == 1 and body["path"] == [] and body["frontiers"][chapter_id] is None
    # 再建 → 原样返回（不覆盖）
    assert client.post(f"/api/books/{book_id}/story-graph", json={}).json()["graph"]["id"] == gid

    # ---- 确认方向 → 写这一场 ----
    resp = _changes(client, gid, [{"op": "set_direction", "node_id": scene_id, "direction_state": "approved"}], 1)
    assert resp.status_code == 200 and resp.json()["path"] == [scene_id] and resp.json()["frontiers"][chapter_id] == scene_id
    resp = client.get(f"/api/story-nodes/{scene_id}/text")
    assert resp.status_code == 200 and resp.json()["status"] == "missing"
    resp = client.get(f"/api/story-nodes/{scene_id}/context-preview")
    assert resp.status_code == 200 and resp.json()["blocks"][-1]["key"] == "task"

    calls.extend([])
    responses = [FakeResult(TEXT), FakeResult(RECONCILE)]
    # 用队列桥接：_patch 的 responses 是闭包列表，这里直接往里加
    monkeypatch.setattr(C, "call_llm_with_usage", _queue_fake(calls, responses, C))
    monkeypatch.setattr(PR, "call_llm_with_usage", _queue_fake(calls, responses, PR))
    resp = client.post(f"/api/story-nodes/{scene_id}/text-candidates", json={"mode": "write", "request_id": "req-1"})
    assert resp.status_code == 200, resp.text
    cand = resp.json()
    assert cand["status"] == "pending" and "林尘把伞" in cand["candidate_html"] and cand["reconcile"]["status"] == "checked"
    # 幂等：同 request_id 不重复烧模型
    assert client.post(f"/api/story-nodes/{scene_id}/text-candidates", json={"mode": "write", "request_id": "req-1"}).json()["id"] == cand["id"]
    assert len(calls) == 2
    # 生成不改正文
    assert _chapter_html(maker, chapter_id) in ("", None)
    # 非法 mode / 缺 request_id → 422（请求体校验）
    assert client.post(f"/api/story-nodes/{scene_id}/text-candidates", json={"mode": "polish", "request_id": "x"}).status_code == 422
    assert client.post(f"/api/story-nodes/{scene_id}/text-candidates", json={"mode": "write"}).status_code == 422

    # ---- 作者手编候选（PATCH）→ 采纳 ----
    edited = "<p>林尘把伞偏向旧友。</p><p>旧友忽然叫出了他的名字。</p>"
    resp = client.patch(f"/api/story-text-candidates/{cand['id']}", json={"author_edited_html": edited, "revision": 1})
    assert resp.status_code == 200 and resp.json()["revision"] == 2
    assert client.patch(f"/api/story-text-candidates/{cand['id']}", json={"author_edited_html": edited, "revision": 1}).status_code == 409
    resp = client.post(f"/api/story-text-candidates/{cand['id']}/apply")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert _chapter_html(maker, chapter_id) == section(scene_id, "林尘把伞偏向旧友。</p><p>旧友忽然叫出了他的名字。")
    assert body["candidate"]["status"] == "applied" and body["graph"]["chapter_flags"][chapter_id]["needs_recheck"] is True
    assert body["chapters"][0]["scenes_written"] == 1
    assert client.post(f"/api/story-text-candidates/{cand['id']}/apply").status_code == 409  # 重复采纳
    # PATCH 已采纳候选 → 409
    assert client.patch(f"/api/story-text-candidates/{cand['id']}", json={"author_edited_html": edited, "revision": 3}).status_code == 409

    # ---- 想下一步 → 两个候选（不落图）→ 选定第二个 → 写 → 放弃 ----
    responses.extend([FakeResult(NEXT)])
    resp = client.post(f"/api/story-graphs/{gid}/proposals", json={"scope": "next_scenes", "chapter_id": chapter_id})
    assert resp.status_code == 200, resp.text
    proposals = resp.json()
    assert proposals["saved"] is False and len(proposals["candidates"]) == 2
    assert len(client.get(f"/api/books/{book_id}/story-graph").json()["nodes"]) == 1  # 建议没写图
    rev = client.get(f"/api/books/{book_id}/story-graph").json()["graph"]["revision"]
    resp = _changes(client, gid, [
        {"op": "add_node", "node": {"client_id": "tmp1", "title": proposals["candidates"][0]["title"],
                                    "summary": proposals["candidates"][0]["summary"], "chapter_id": chapter_id,
                                    "direction_state": "proposed"}},
        {"op": "add_node", "node": {"client_id": "tmp2", "title": proposals["candidates"][1]["title"],
                                    "summary": proposals["candidates"][1]["summary"], "chapter_id": chapter_id,
                                    "direction_state": "proposed"}},
    ], rev)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    ids = {r["node_id"] for r in body["results"]}
    assert len(ids) == 2 and body["path"] == [scene_id]  # 候选分支不进路径
    second = [n for n in body["nodes"] if n["title"] == "她当场质问"][0]["id"]
    resp = _changes(client, gid, [{"op": "approve_next", "node_id": second}], body["graph"]["revision"])
    assert resp.status_code == 200 and resp.json()["path"] == [scene_id, second]
    responses.extend([FakeResult("她把杯子摔在地上。"), FakeResult(RECONCILE)])
    resp = client.post(f"/api/story-nodes/{second}/text-candidates", json={"mode": "write", "request_id": "req-2"})
    assert resp.status_code == 200 and resp.json()["status"] == "pending", resp.text
    cand2 = resp.json()
    assert "旧友忽然叫出了他的名字" in calls[-2]["user"]  # 请求上下文是作者改后版本
    resp = client.request("DELETE", f"/api/story-text-candidates/{cand2['id']}")
    assert resp.status_code == 200 and resp.json()["status"] == "discarded"
    assert _chapter_html(maker, chapter_id).count("<section") == 1  # 放弃不改正文
    assert client.request("DELETE", f"/api/story-text-candidates/{cand2['id']}").status_code == 409
    # 未选分支仍在（proposed，保留灵感），未进正文
    body = client.get(f"/api/books/{book_id}/story-graph").json()
    assert [n for n in body["nodes"] if n["title"] == "她原谅旧友"][0]["direction_state"] == "proposed"
    assert "她原谅旧友" not in _chapter_html(maker, chapter_id)

    # ---- 视野：不递增结构版本 ----
    rev = body["graph"]["revision"]
    resp = client.patch(f"/api/story-graphs/{gid}/view", json={"current_node_id": second, "positions": {second: [5, 6]}})
    assert resp.status_code == 200 and resp.json()["revision"] == rev
    assert client.patch(f"/api/story-graphs/{gid}/view", json={"current_node_id": "00000000-0000-4000-8000-000000000000"}).status_code == 404

    # ---- 导出 ----
    resp = client.get(f"/api/story-graphs/{gid}/export", params={"kind": "manuscript"})
    assert resp.status_code == 200 and "section" not in resp.json()["content"] and "旧友忽然叫出了他的名字" in resp.json()["content"]
    resp = client.get(f"/api/story-graphs/{gid}/export", params={"kind": "storyboard"})
    assert resp.status_code == 200 and "场 01" in resp.json()["content"] and "正文：已写" in resp.json()["content"]
    assert client.get(f"/api/story-graphs/{gid}/export", params={"kind": "pdf"}).status_code == 422

    # ---- 快照：建 → 恢复保护 ----
    resp = client.post(f"/api/story-graphs/{gid}/snapshots", json={"chapter_id": chapter_id, "reason": "redirect", "label": "改向前"})
    assert resp.status_code == 201 and resp.json()["reason_label"] == "改向重写"
    assert client.post(f"/api/story-graphs/{gid}/snapshots", json={"reason": "bogus"}).status_code == 422
    resp = client.get(f"/api/story-graphs/{gid}/snapshots")
    assert len(resp.json()["snapshots"]) == 1

    # ---- 用量：图任务独立聚合、全部绑定 Chapter、stage 作者语言 ----
    resp = client.get(f"/api/books/{book_id}/story-graph/usage")
    assert resp.status_code == 200
    usage = resp.json()
    labels = {e["label"] for e in usage["by_stage"]}
    assert {"故事画布·想下一步", "故事画布·写这一场", "故事画布·写后对账"} <= labels
    assert all(e["lane"] == "story_graph" and e["lane_label"] == "故事画布" for e in usage["by_stage"])
    assert usage["totals"]["calls"] == len(calls) == 5  # 写两场各 1 次 + 对账 1 次 + 想下一步 1 次（含作者改后版本的请求）
    resp = client.get(f"/api/chapters/{chapter_id}/story-graph/usage")
    assert resp.status_code == 200 and resp.json()["totals"]["calls"] == usage["totals"]["calls"]
    async def runs():
        async with maker() as db:
            return (await db.execute(select(m.GenerationRun))).scalars().all()
    rows = asyncio.run(runs())
    assert rows and all(r.chapter_id is not None for r in rows)  # 无孤儿记录
    assert all(r.run_id.startswith("story_graph_") for r in rows)
    assert U._stage_lane("story_graph.write") == "story_graph" and U._stage_label("story_graph.write") == "故事画布·写这一场"

    # ---- 旗标清除 ----
    resp = client.post(f"/api/story-graphs/{gid}/chapters/{chapter_id}/clear-recheck")
    assert resp.status_code == 200 and resp.json()["needs_recheck"] is False
    assert client.get(f"/api/books/{book_id}/story-graph").json()["chapters"][0]["needs_recheck"] is False


def _queue_fake(calls, responses, mod):
    async def fake(system_prompt, user_prompt, **kwargs):
        calls.append({"system": system_prompt, "user": user_prompt, "kwargs": kwargs})
        item = responses.pop(0) if responses else FakeResult("")
        return item(system_prompt, user_prompt) if callable(item) else item
    return fake


async def _chapter_html_async(maker, chapter_id):
    async with maker() as db:
        return (await db.get(m.Chapter, chapter_id)).content_text


def _chapter_html(maker, chapter_id):
    return asyncio.run(_chapter_html_async(maker, chapter_id))


def test_guards_over_http(monkeypatch):
    maker, book_id, ch, gid = seed_graph()
    _maker2, book2, ch2, gid2 = seed_graph()
    client = make_client(maker)
    calls = _patch(monkeypatch, [FakeResult(TEXT), FakeResult(RECONCILE)])
    resp = _changes(client, gid, [{"op": "add_node", "node": {"title": "一场", "chapter_id": ch[0], "direction_state": "approved"}}], 1)
    nid = resp.json()["nodes"][0]["id"]
    resp = client.post(f"/api/story-nodes/{nid}/text-candidates", json={"mode": "write", "request_id": "g1"})
    cand_id = resp.json()["id"]
    # 别书候选不能通过本书图应用（候选归属校验在服务层：图不匹配 → 404）
    resp = client.post(f"/api/story-graphs/{gid2}/changes", json={"base_revision": 1, "operations": [
        {"op": "add_edge", "source_node_id": nid, "target_node_id": nid}]})
    assert resp.status_code == 404
    # 版本冲突 → 409 带作者语言
    resp = _changes(client, gid, [{"op": "set_premise", "premise": "x"}], 99)
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "revision_conflict"
    # content_state 直接写 → 422
    resp = _changes(client, gid, [{"op": "add_node", "node": {"title": "x", "chapter_id": ch[0], "content_state": "accepted"}}], 2)
    assert resp.status_code == 422 and resp.json()["detail"]["code"] == "content_state_forbidden"
    # 候选生成后别处改正文 → apply 409；取消非生成态 → 409
    asyncio.run(_author_edit(maker, ch[0], "<p>作者改了。</p>"))
    resp = client.post(f"/api/story-text-candidates/{cand_id}/apply")
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "content_changed"
    assert client.post(f"/api/story-text-candidates/{cand_id}/cancel").status_code == 409
    assert _chapter_html(maker, ch[0]) == "<p>作者改了。</p>"
    # 不存在的资源 → 404
    assert client.get("/api/story-nodes/00000000-0000-4000-8000-000000000000/text").status_code == 404
    assert client.get("/api/story-nodes/not-a-uuid/text").status_code == 404
    assert client.post("/api/story-text-candidates/00000000-0000-4000-8000-000000000000/apply").status_code == 404
    assert client.get("/api/story-graphs/00000000-0000-4000-8000-000000000000/snapshots").status_code == 404
    assert client.post("/api/story-graphs/{gid}/proposals".format(gid=gid), json={"scope": "bogus"}).status_code == 422
    # 没有念头也没有已写场景时想下一步 → 409 作者语言；只有念头 → 形成起始场景建议
    _changes(client, gid, [{"op": "set_premise", "premise": ""}], client.get(f"/api/books/{book_id}/story-graph").json()["graph"]["revision"])
    resp = client.post(f"/api/story-graphs/{gid}/proposals", json={"scope": "next_scenes", "chapter_id": ch[0]})
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "no_written_scenes"


async def _author_edit(maker, chapter_id, html):
    async with maker() as db:
        chp = await db.get(m.Chapter, chapter_id)
        chp.content_text = html
        await db.commit()


def test_import_endpoints_over_http():
    maker, book_id, ch, gid = seed_graph(chapters=2, content="<p>旧稿</p>")
    client = make_client(maker)

    async def seed_run():
        async with maker() as db:
            run = m.ShortStoryRun(
                book_id=book_id, chapter_id=ch[0], status="completed", target_chars=6000,
                plan={"scenes": [{"id": "scene_1", "title": "雾来", "goal": "开场",
                                  "content_cards": [{"id": "c1", "kind": "plot", "title": "进镇"}]},
                                 {"id": "scene_2", "title": "灯亮", "goal": "收束"}]},
                story_state={"scenes": {"scene_1": {"status": "done", "html_start": 0, "html_end": 7}},
                             "generated_chars": 3, "checkpoint": {"scene_index": 1, "content_hash": "stale"}},
            )
            db.add(run)
            await db.commit()
            return str(run.id)
    run_id = asyncio.run(seed_run())
    # 检查点不匹配 → 只导入结构，不伪造正文定位；旧 run 不动
    resp = client.post(f"/api/story-graphs/{gid}/import-short-story", json={"run_id": run_id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["imported"]["text_migrated"] is False and len(body["imported"]["node_ids"]) == 2
    assert body["chapters"][0]["unassigned_run_id"] == run_id and _chapter_html(maker, ch[0]) == "<p>旧稿</p>"
    beat = [n for n in body["nodes"] if n["kind"] == "beat"][0]
    assert beat["title"] == "进镇" and beat["beat_kind"] == "plot"
    assert client.post(f"/api/story-graphs/{gid}/import-short-story", json={"run_id": "00000000-0000-4000-8000-000000000000"}).status_code == 404
    # 大纲导入 → 候选
    asyncio.run(_set_outline(maker, book_id, "第一章 雨夜\n- 司机回到旧线路\n第二章 重逢\n# 质问"))
    resp = client.post(f"/api/story-graphs/{gid}/import-outline", json={})
    assert resp.status_code == 200 and len(resp.json()["imported"]["node_ids"]) == 2


def test_cancel_by_request_while_write_in_flight():
    """写这一场同步等待模型时前端只有 request_id：按幂等键取消必须可达（实机第二轮抓出取消不可达）。"""
    _e, maker = make_stack()
    client = make_client(maker)

    async def seed():
        async with maker() as db:
            book, chapter = await seed_book_chapter(db)
            return str(book.id), str(chapter.id)
    book_id, chapter_id = asyncio.run(seed())
    body = client.post(f"/api/books/{book_id}/story-graph", json={"premise": "雨夜", "first_scene": {"title": "末班车", "summary": "他回到旧线路"}}).json()
    gid, node_id = body["graph"]["id"], body["nodes"][0]["id"]
    assert _changes(client, gid, [{"op": "set_direction", "node_id": node_id, "direction_state": "approved"}], 1).status_code == 200
    # 模拟在飞请求：候选行已按 request_id 落库为 generating（与 create_candidate 的落盘顺序一致）
    async def seed_cand():
        async with maker() as db:
            graph = await db.get(m.StoryGraph, gid)
            node = await db.get(m.StoryNode, node_id)
            db.add(m.StoryTextCandidate(request_id="cancel-me-1", book_id=graph.book_id, graph_id=graph.id, node_id=node.id,
                                        chapter_id=node.chapter_id, mode="write", base_node_revision=node.revision,
                                        base_graph_revision=graph.revision, base_content_hash="x", status="generating", revision=1))
            await db.commit()
    asyncio.run(seed_cand())
    # 取消先于创建到达：不报错，记下取消意图（候选落库后立即取消），如实回包
    early = client.post(f"/api/story-nodes/{node_id}/text-candidates/cancel", json={"request_id": "early-1"}).json()
    assert early["status"] == "cancelled" and early["cancel_intent"] is True
    assert client.post(f"/api/story-nodes/{node_id}/text-candidates/cancel", json={"request_id": ""}).status_code == 404
    r = client.post(f"/api/story-nodes/{node_id}/text-candidates/cancel", json={"request_id": "cancel-me-1"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    # 幂等：再取消原样返回
    assert client.post(f"/api/story-nodes/{node_id}/text-candidates/cancel", json={"request_id": "cancel-me-1"}).json()["status"] == "cancelled"
    assert _chapter_html(maker, chapter_id) in ("", None)  # 正文零变化
    # 意图生效：带着「已取消」的 request_id 再创建 → 不调模型、直接 cancelled
    import backend.services.story_graph.candidates as C

    async def create_early():
        async with maker() as db:
            graph = await db.get(m.StoryGraph, gid)
            node = await db.get(m.StoryNode, node_id)
            return await C.create_candidate(db, graph, node_id, mode="write", request_id="early-1")
    out = asyncio.run(create_early())
    assert out["status"] == "cancelled" and out["candidate_html"] is None


def test_candidate_progress_endpoint_reports_stage_and_calls():
    """生成进度（22 文档 P2-9）：写这一场同步请求返回前，前端按 request_id 轮询当前阶段与已完成的模型调用数。"""
    import time as _time

    import backend.services.story_graph.candidates as C

    _e, maker = make_stack()
    client = make_client(maker)

    async def seed():
        async with maker() as db:
            book, chapter = await seed_book_chapter(db)
            return str(book.id), str(chapter.id)
    book_id, chapter_id = asyncio.run(seed())
    body = client.post(f"/api/books/{book_id}/story-graph", json={"premise": "雨夜", "first_scene": {"title": "末班车", "summary": "他回到旧线路"}}).json()
    gid, node_id = body["graph"]["id"], body["nodes"][0]["id"]
    assert _changes(client, gid, [{"op": "set_direction", "node_id": node_id, "direction_state": "approved"}], 1).status_code == 200
    # 没有在飞任务
    idle = client.get(f"/api/story-nodes/{node_id}/text-candidates/progress", params={"request_id": "none"}).json()
    assert idle == {"stage": None, "calls": 0, "elapsed_ms": None}
    # 在飞：_generate 在每一步开始前登记
    C._PROGRESS["probe-1"] = {"stage": "write", "calls": 0, "started_at": _time.time() - 1.5, "updated_at": _time.time()}
    out = client.get(f"/api/story-nodes/{node_id}/text-candidates/progress", params={"request_id": "probe-1"}).json()
    assert out["stage"] == "write" and out["calls"] == 0 and out["elapsed_ms"] >= 1000
    C._progress_set("probe-1", "reconcile", 2)
    out = client.get(f"/api/story-nodes/{node_id}/text-candidates/progress", params={"request_id": "probe-1"}).json()
    assert out == {**out, "stage": "reconcile", "calls": 2}
    C._PROGRESS.pop("probe-1", None)
    assert client.get(f"/api/story-nodes/00000000-0000-4000-8000-000000000000/text-candidates/progress", params={"request_id": "x"}).status_code == 404


def test_step_scoped_candidates_over_http(monkeypatch):
    """三种写作范围走现有端点（不新增平行端点）：write_step / write_remaining 的
    服务端目标推导、采纳事务与 409 守卫；旧整场接口不变。"""
    _engine, maker = make_stack()
    client = make_client(maker)
    calls = _patch(monkeypatch, [
        FakeResult(TEXT), FakeResult(RECONCILE),
        FakeResult("第二步：旧友停住脚步。"), FakeResult(RECONCILE),
    ])

    async def seed():
        async with maker() as db:
            book, chapter = await seed_book_chapter(db)
            return str(book.id), str(chapter.id)
    book_id, chapter_id = asyncio.run(seed())
    body = client.post(f"/api/books/{book_id}/story-graph",
                       json={"premise": "雨夜", "first_scene": {"title": "末班车", "summary": "他回到旧线路"}}).json()
    gid, sid = body["graph"]["id"], body["nodes"][0]["id"]
    rev = body["graph"]["revision"]
    r = _changes(client, gid, [{"op": "set_direction", "node_id": sid, "direction_state": "approved"}], rev)
    assert r.status_code == 200, r.text
    rev = r.json()["graph"]["revision"]
    beats = []
    for title in ("开场", "转折"):
        r = _changes(client, gid, [{"op": "add_node", "node": {"kind": "beat", "parent_id": sid,
                                                              "direction_state": "approved", "title": title}}], rev)
        assert r.status_code == 200, r.text
        rev = r.json()["graph"]["revision"]
        beats = [n["id"] for n in r.json()["nodes"] if n["kind"] == "beat"]
    # 当前步：服务端推导目标（前端不传 beat id）
    r = client.post(f"/api/story-nodes/{sid}/text-candidates",
                    json={"mode": "write_step", "request_id": "http-step-1"})
    assert r.status_code == 200, r.text
    cand = r.json()
    assert cand["structure_snapshot"]["writing_scope"] == "beat"
    assert cand["structure_snapshot"]["target_beat_ids"] == [beats[0]]
    assert cand["status"] == "pending"
    assert _chapter_html(maker, chapter_id) in ("", None)  # 生成不改正文
    r = client.post(f"/api/story-text-candidates/{cand['id']}/apply", json={})
    assert r.status_code == 200, r.text
    payload = r.json()
    nodes = {n["id"]: n for n in payload["nodes"]}
    assert nodes[beats[0]]["content_state"] == "accepted" and nodes[sid]["content_state"] == "draft"
    assert "林尘把伞" in (_chapter_html(maker, chapter_id) or "")
    # 剩余步骤：只追加，不替换已写前缀
    r = client.post(f"/api/story-nodes/{sid}/text-candidates",
                    json={"mode": "write_remaining", "request_id": "http-rem-1"})
    assert r.status_code == 200, r.text
    rem = r.json()
    assert rem["structure_snapshot"]["writing_scope"] == "remaining"
    assert rem["structure_snapshot"]["target_beat_ids"] == [beats[1]]
    r = client.post(f"/api/story-text-candidates/{rem['id']}/apply", json={})
    assert r.status_code == 200, r.text
    html = _chapter_html(maker, chapter_id) or ""
    assert html.count("林尘把伞") == 1 and html.count("旧友停住脚步") == 1
    # 认可整场后不能再写当前步 / 剩余步骤（作者语言 409）
    rev = r.json()["graph"]["revision"]
    r = _changes(client, gid, [{"op": "accept_node", "node_id": sid}], rev, base_content_hash=content_hash(html))
    assert r.status_code == 200, r.text
    for mode, rid in (("write_step", "http-step-2"), ("write_remaining", "http-rem-2")):
        resp = client.post(f"/api/story-nodes/{sid}/text-candidates", json={"mode": mode, "request_id": rid})
        assert resp.status_code == 409
        assert resp.json()["detail"]["code"] == "scene_accepted"
    assert len(calls) == 4  # 两次候选各一次正文 + 一次对账；拒绝路径零模型调用


async def _set_outline(maker, book_id, outline):
    async with maker() as db:
        book = await db.get(m.Book, book_id)
        book.outline = outline
        await db.commit()


def _make_full_client(session_maker) -> TestClient:
    """装故事画布 + 书/章/设定工坊/短篇五个路由的最小应用（一书一权威闸跨路由对拍）。"""
    import backend.routes.books as books_rt
    import backend.routes.chapters as chapters_rt
    import backend.routes.setting_chat as chat_rt
    import backend.routes.short_story as ss_rt

    app = FastAPI()
    for r in (rt.router, books_rt.router, chapters_rt.router, chat_rt.router, ss_rt.router):
        app.include_router(r)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _seed_plain_book(maker, *, content="", outline="第一章 雨夜\n- 司机回到旧线路"):
    async def go():
        async with maker() as db:
            book, chapter = await seed_book_chapter(db)
            book.outline = outline
            chapter.outline_text = "抵达要塞"
            chapter.content_text = content
            await db.commit()
            return str(book.id), str(chapter.id)
    return asyncio.run(go())


class TestSingleWritableStructure:
    """一书一权威：启用故事画布后旧大纲/旧短篇只读；未启用前旧行为不变；章保存 CAS。"""

    def test_before_canvas_legacy_writes_still_work(self):
        _e, maker = make_stack()
        client = _make_full_client(maker)
        book_id, chapter_id = _seed_plain_book(maker)
        assert client.put(f"/api/books/{book_id}", json={"outline": "新大纲"}).status_code == 200
        assert client.put(f"/api/chapters/{chapter_id}", json={"outline_text": "新章大纲"}).status_code == 200
        assert client.post(f"/api/books/{book_id}/setting-chat/conversations", json={"domain": "outline", "title": "大纲对话"}).status_code in (200, 201)

    def test_after_canvas_legacy_structure_is_read_only(self):
        _e, maker = make_stack()
        client = _make_full_client(maker)
        book_id, chapter_id = _seed_plain_book(maker)
        assert client.post(f"/api/books/{book_id}/story-graph", json={}).status_code == 201
        # 书级大纲 / 章大纲 → 409 作者语言
        r = client.put(f"/api/books/{book_id}", json={"outline": "新大纲"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "legacy_structure_locked" and "故事画布" in r.json()["detail"]["message"]
        r = client.put(f"/api/chapters/{chapter_id}", json={"outline_text": "新章大纲"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "legacy_structure_locked"
        # 非结构字段照常可改（标题/正文）
        assert client.put(f"/api/chapters/{chapter_id}", json={"title": "雨夜"}).status_code == 200
        assert client.put(f"/api/books/{book_id}", json={"genre": "悬疑"}).status_code == 200
        # 设定工坊大纲域不能绕路；世界域不受影响
        r = client.post(f"/api/books/{book_id}/setting-chat/conversations", json={"domain": "outline", "title": "大纲对话"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "legacy_structure_locked"
        assert client.post(f"/api/books/{book_id}/setting-chat/conversations", json={"domain": "world", "title": "世界对话"}).status_code in (200, 201)
        # 旧短篇：不再新建 run（旧 run 仍可读、可导入画布）
        r = client.post(f"/api/books/{book_id}/short-story/runs", json={"chapter_id": chapter_id, "brief": {"premise": "x", "target_chars": 6000}})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "legacy_structure_locked"
        assert client.get(f"/api/books/{book_id}/short-story/latest").status_code == 200
        # 旧大纲可读可导入（候选场景，不碰正文）
        r = client.post(f"/api/books/{book_id}/story-graph", json={})  # 已存在 → 原样返回
        assert r.status_code == 201
        gid = r.json()["graph"]["id"]
        r = client.post(f"/api/story-graphs/{gid}/import-outline", json={"chapter_id": chapter_id})
        assert r.status_code == 200 and len(r.json()["imported"]["node_ids"]) == 1

    def test_chapter_save_cas_rejects_stale_retry_payload(self):
        _e, maker = make_stack()
        client = _make_full_client(maker)
        book_id, chapter_id = _seed_plain_book(maker, content="<p>原稿</p>")
        from backend.services.workflows.short_story.state import content_hash

        stale = content_hash("<p>原稿</p>")
        # 别处（故事画布）先写了新稿
        assert client.put(f"/api/chapters/{chapter_id}", json={"content_text": "<p>新稿</p>", "draft_text": "<p>新稿</p>"}).status_code == 200
        # 旧失败保存重试带过期基准 → 409，新稿不动
        r = client.put(f"/api/chapters/{chapter_id}", json={"content_text": "<p>旧重试</p>", "draft_text": "<p>旧重试</p>", "base_content_hash": stale})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "content_changed" and "没有覆盖新稿" in r.json()["detail"]["message"]
        assert _chapter_html(maker, chapter_id) == "<p>新稿</p>"
        # 带正确基准 → 落盘；不带基准（普通自动保存）→ 行为不变
        assert client.put(f"/api/chapters/{chapter_id}", json={"content_text": "<p>再改</p>", "base_content_hash": content_hash("<p>新稿</p>")}).status_code == 200
        assert client.put(f"/api/chapters/{chapter_id}", json={"content_text": "<p>普通保存</p>"}).status_code == 200
        assert _chapter_html(maker, chapter_id) == "<p>普通保存</p>"
