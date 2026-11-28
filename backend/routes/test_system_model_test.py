# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""POST /system/test-model 对拍：各槽位失败原文完整回传（model_info.*_error），LLM 全 mock。

背景（模型与 API 第二轮，2026-11-28）：旧响应只在合并 message 里把失败原文截到 100 字，
设置面板无法把失败原因指到「分析模型 / 写作模型」卡上；现在每个槽位的原文随 *_success 一起回传，
前端按槽位归类成作者语言（402 余额不足等），message 保持旧格式不变。
"""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.core.model_config as mc
import backend.routes.system as system_rt
from backend.core.dependencies import get_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    cfg = tmp_path / "model_config.json"
    cfg.write_text(json.dumps({
        "llm": {
            "reasoning": {"api_key": "", "base_url": "https://api.deepseek.com/v1", "model": "analysis-x", "enabled": False, "effort": "medium"},
            "creative": {"api_key": "", "base_url": "https://api.deepseek.com/v1", "model": "writer-y", "enabled": False, "effort": "medium"},
        },
        "embedding": {"api_key": "", "base_url": "", "model": "", "dimensions": 1536, "follow_llm": False},
        "proxy": {"enabled": False, "url": ""},
    }), encoding="utf-8")
    monkeypatch.setattr(mc, "CONFIG_PATH", str(cfg))
    monkeypatch.setattr(mc, "_config_cache", None)

    async def fake_call_llm(*args, **kwargs):
        if kwargs.get("model_type") == "reasoning":
            raise RuntimeError("Error code: 402 - {'error': {'message': 'Insufficient Balance', 'request_id': 'abc'}}")
        return "连接测试成功"

    async def fake_probe(_overrides=None):
        return {"configured": False, "success": True, "model": "", "message": "未配置", "source": None,
                "dimensions_returned": None, "dimensions_expected": None}

    monkeypatch.setattr(system_rt, "call_llm", fake_call_llm)
    monkeypatch.setattr(system_rt, "probe_embedding", fake_probe)

    app = FastAPI()
    app.include_router(system_rt.router)

    async def override_get_db():
        yield None

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    monkeypatch.setattr(mc, "_config_cache", None)


def test_slot_errors_are_returned_in_full(client):
    r = client.post("/api/system/test-model", json={"reasoning_enabled": False})
    assert r.status_code == 200, r.text
    body = r.json()
    info = body["model_info"]
    assert info["reasoning_success"] is False and info["creative_success"] is True
    # 分析模型失败原文完整回传（不被 100 字截断），写作模型成功时无错误字段
    assert "402" in info["reasoning_error"] and "Insufficient Balance" in info["reasoning_error"]
    assert info["reasoning_error"].endswith("}}")  # 未截断
    assert info["creative_error"] is None
    # 合并 message 保持旧格式（含两个模型名与推理/创意前缀）
    assert "推理模型 (analysis-x): 连接失败" in body["message"]
    assert "创意模型 (writer-y): 连接成功" in body["message"]
    # 向量未配置不算失败；整体只要有一路可用即 success
    assert body["success"] is True and info["embedding_configured"] is False
