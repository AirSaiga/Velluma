# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""POST /api/inspiration/research 路由对拍；服务全 mock，零网络与真实 LLM。"""
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.routes.inspiration as inspiration_route
from backend.services.generation.topic_research import TopicResearchError


def _payload():
    return {
        "researched_at": "2026-11-29T00:00:00+00:00",
        "summary": "公开材料只代表检索样本，不是平台官方热榜。",
        "sources": [{
            "id": "S1",
            "title": "网文题材观察",
            "url": "https://example.com/a",
            "snippet": "小说题材与新书讨论。",
        }],
        "ideas": [{
            "title": "明天寄来的讣告",
            "genre": "都市悬疑",
            "premise": "主角每天收到一封来自明天的讣告，并试图阻止死亡。",
            "protagonist": "夜班邮递员，想摆脱只能旁观死亡的无助。",
            "core_conflict": "每次改变死者命运，都会有新的讣告出现。",
            "opening_hook": "第一封信写着主角自己的名字。",
            "why_now": "材料中的都市与悬疑讨论提供创作联想，不代表热度断言。",
            "feasibility": "单元救援与主角身世主线可以持续互相推动。",
            "work_kind": "novel",
            "source_ids": ["S1"],
            "originality": {
                "status": "checked",
                "checked_sources": 1,
                "longest_match": 3,
                "matched_source_ids": [],
            },
        }],
    }


def _client():
    app = FastAPI()
    app.include_router(inspiration_route.router)
    return TestClient(app)


def test_topic_research_route_success(monkeypatch):
    seen = []

    async def fake_research(preference, work_kind):
        seen.append((preference, work_kind))
        return _payload()

    monkeypatch.setattr(inspiration_route, "research_topics", fake_research)
    response = _client().post("/api/inspiration/research", json={"preference": "悬疑", "work_kind": "novel"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ideas"][0]["source_ids"] == ["S1"]
    assert body["ideas"][0]["originality"]["status"] == "checked"
    assert body["ideas"][0]["originality"]["checked_sources"] == 1
    assert body["sources"][0]["url"] == "https://example.com/a"
    assert seen == [("悬疑", "novel")]


def test_topic_research_route_failure_is_honest(monkeypatch):
    async def fake_research(_preference, _work_kind):
        raise TopicResearchError("未检索到可用的公开网页来源")

    monkeypatch.setattr(inspiration_route, "research_topics", fake_research)
    response = _client().post("/api/inspiration/research", json={})
    assert response.status_code == 500
    assert "未检索到可用的公开网页来源" in response.json()["detail"]
    assert "ideas" not in response.json()
