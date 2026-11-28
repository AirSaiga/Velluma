# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""局部修订三端点路由全链对拍（TestClient + 真实 SQLite 临时库，LLM 全 mock）。

对拍口径（设计 19 §7「真实 SQLite 路由全链」）：路由真实注册（router 路由表 +
main.py include）；HTTP → 依赖注入 → service/revision → Chapter CAS 全链——
直调路由函数过浅会漏掉请求体校验/依赖注入/会话刷新问题。覆盖：revise 存候选
不写正文、非法 mode 422、run/scene 不存在 404、非完稿态 409、候选后作者改稿
apply 409、discard 不改正文、采纳成功（偏移平移/字数/hash/报告标注）、重复采纳 409。
"""
import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.models as m
import backend.routes.short_story as rt
from backend.core.dependencies import get_db
from backend.services.workflows.short_story import state as S
from backend.services.workflows.short_story.test_revision import _patch, _seed_completed
from backend.services.workflows.short_story.testkit import make_stack

REVISE = "/api/short-story/runs/{run_id}/scenes/{scene_id}/revise"
APPLY = "/api/short-story/runs/{run_id}/scenes/{scene_id}/revision/apply"
DISCARD = "/api/short-story/runs/{run_id}/scenes/{scene_id}/revision"


def make_client(session_maker) -> TestClient:
    """只装 short_story 路由的最小应用：依赖注入换成临时库（不 import backend.main）。"""
    app = FastAPI()
    app.include_router(rt.router)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _read(maker, run_id, chapter_id):
    async def go():
        async with maker() as db:
            run = await db.get(m.ShortStoryRun, run_id)
            chapter = await db.get(m.Chapter, chapter_id)
            return (chapter.content_text, run.status, run.current_scene,
                    S.ensure_story_state(run.story_state), run.report)
    return asyncio.run(go())


def _author_edit(maker, chapter_id, text):
    async def go():
        async with maker() as db:
            ch = await db.get(m.Chapter, chapter_id)
            ch.content_text = text
            await db.commit()
    asyncio.run(go())


async def _seed_completed_state(content):
    """按与 _seed_completed 相同的三场文本重放偏移（期望值独立于被测代码计算）。"""
    state = S.new_story_state()
    acc = ""
    for i, txt in enumerate(("一场正文。", "二场正文，写得很长很长。", "三场正文。")):
        html = S.scene_text_to_html(txt)
        start, end = S.scene_html_range(acc, html)
        prev = acc
        acc = S.append_scene_html(acc, html)
        state = S.record_scene_done(
            state, f"scene_{i + 1}", sample_ids=[], attempts=1,
            chars=S.count_chars(acc) - S.count_chars(prev),
            summary=f"摘要{i + 1}", new_hash=S.content_hash(acc), scene_index=i + 1,
            html_start=start, html_end=end)
    assert acc == content
    return state


def test_revision_routes_registered_on_router_and_main():
    registered = {
        (getattr(route, "path", ""), tuple(sorted(getattr(route, "methods", None) or ())))
        for route in rt.router.routes
    }
    assert (REVISE, ("POST",)) in registered
    assert (APPLY, ("POST",)) in registered
    assert (DISCARD, ("DELETE",)) in registered

    main_py = Path(rt.__file__).resolve().parents[1] / "main.py"
    main_source = main_py.read_text(encoding="utf-8")
    assert "from backend.routes.short_story import router as short_story_router" in main_source
    assert "app.include_router(short_story_router)" in main_source


class TestRevisionHttpChain:
    def test_revise_apply_discard_over_http(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, content = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        client = make_client(maker)

        # ---- revise：候选落 story_state，正文不动 ----
        resp = client.post(REVISE.format(run_id=run_id, scene_id="scene_2"),
                           json={"mode": "tighten", "instruction": "别重复解释"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        pending = S.pending_revision(body["story_state"], "scene_2")
        assert pending and pending["status"] == "pending" and pending["mode"] == "tighten"
        assert pending["instruction"] == "别重复解释"
        assert body["content_text"] == content
        assert body["status"] == S.STATUS_COMPLETED
        assert body["generated_chars"] == S.count_chars(content)

        # ---- 候选生成后作者改稿：apply 409、不覆盖 ----
        edited = content + "<p>作者手改</p>"
        _author_edit(maker, chapter_id, edited)
        resp = client.post(APPLY.format(run_id=run_id, scene_id="scene_2"))
        assert resp.status_code == 409
        assert "拒绝覆盖" in resp.json()["detail"]
        assert _read(maker, run_id, chapter_id)[0] == edited
        # 候选仍在（pending），可放弃
        assert S.pending_revision(_read(maker, run_id, chapter_id)[3], "scene_2") is not None

        # ---- discard：不改正文 ----
        resp = client.request("DELETE", DISCARD.format(run_id=run_id, scene_id="scene_2"))
        assert resp.status_code == 200, resp.text
        assert resp.json()["story_state"]["revisions"] == []
        assert resp.json()["content_text"] == edited
        # 再放弃 → 404
        assert client.request("DELETE", DISCARD.format(run_id=run_id, scene_id="scene_2")).status_code == 404

        # ---- 作者把正文恢复成生成稿 → 重新生成候选 → 采纳 ----
        _author_edit(maker, chapter_id, content)
        resp = client.post(REVISE.format(run_id=run_id, scene_id="scene_2"),
                           json={"mode": "tighten"})
        assert resp.status_code == 200, resp.text
        resp = client.post(APPLY.format(run_id=run_id, scene_id="scene_2"))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        cand = S.scene_text_to_html("二场改短。")
        before_state = asyncio.run(_seed_completed_state(content))
        old_s2 = before_state["scenes"]["scene_2"]
        new_content = content[:old_s2["html_start"]] + cand + content[old_s2["html_end"]:]
        assert body["content_text"] == new_content
        st = S.ensure_story_state(body["story_state"])
        s2, s3 = st["scenes"]["scene_2"], st["scenes"]["scene_3"]
        assert s2["html_start"] == old_s2["html_start"] and s2["html_end"] == s2["html_start"] + len(cand)
        delta = len(cand) - (old_s2["html_end"] - old_s2["html_start"])
        assert s3["html_start"] == before_state["scenes"]["scene_3"]["html_start"] + delta
        assert new_content[s3["html_start"]:s3["html_end"]] == S.scene_text_to_html("三场正文。")
        assert body["generated_chars"] == st["generated_chars"] == S.count_chars(new_content)
        assert st["checkpoint"]["content_hash"] == S.content_hash(new_content)
        assert body["status"] == S.STATUS_COMPLETED_WARNINGS
        assert body["report"]["local_revision"]["needs_recheck"] is True
        assert body["current_scene"] == 3
        assert S.pending_revision(st, "scene_2") is None
        # 库里的 Chapter 确实是新稿（唯一正文事实源）
        assert _read(maker, run_id, chapter_id)[0] == new_content

        # ---- 重复采纳 → 409；GET 详情看到同一份正文 ----
        resp = client.post(APPLY.format(run_id=run_id, scene_id="scene_2"))
        assert resp.status_code == 409
        assert "重复采纳" in resp.json()["detail"]
        got = client.get(f"/api/short-story/runs/{run_id}").json()
        assert got["content_text"] == new_content

    def test_validation_and_guards_over_http(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, content = asyncio.run(_seed_completed(maker))
        calls = _patch(monkeypatch, "二场改短。")
        client = make_client(maker)

        # 非法 mode → 422（请求体校验，不进服务层）
        resp = client.post(REVISE.format(run_id=run_id, scene_id="scene_2"),
                           json={"mode": "rewrite"})
        assert resp.status_code == 422
        # run 不存在 → 404
        assert client.post(REVISE.format(run_id="00000000-0000-4000-8000-000000000000",
                                         scene_id="scene_2"),
                           json={"mode": "tighten"}).status_code == 404
        assert client.post(APPLY.format(run_id="00000000-0000-4000-8000-000000000000",
                                        scene_id="scene_2")).status_code == 404
        assert client.request("DELETE", DISCARD.format(
            run_id="00000000-0000-4000-8000-000000000000", scene_id="scene_2")).status_code == 404
        # scene 不属于该 run → 404
        assert client.post(REVISE.format(run_id=run_id, scene_id="scene_99"),
                           json={"mode": "tighten"}).status_code == 404
        assert client.post(APPLY.format(run_id=run_id, scene_id="scene_99")).status_code == 404
        # 没有候选：apply / discard → 404
        assert client.post(APPLY.format(run_id=run_id, scene_id="scene_1")).status_code == 404
        assert client.request("DELETE", DISCARD.format(run_id=run_id, scene_id="scene_1")).status_code == 404
        assert calls == [] and _read(maker, run_id, chapter_id)[0] == content

        # 非完稿态 → 409（三端点同闸）
        async def set_status():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                run.status = S.STATUS_WRITING
                await db.commit()
        asyncio.run(set_status())
        assert client.post(REVISE.format(run_id=run_id, scene_id="scene_2"),
                           json={"mode": "tighten"}).status_code == 409
        assert client.post(APPLY.format(run_id=run_id, scene_id="scene_2")).status_code == 409
        assert client.request("DELETE", DISCARD.format(run_id=run_id, scene_id="scene_2")).status_code == 409
        assert calls == []
