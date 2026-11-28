# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""完稿审阅（post_process）对拍：软约束字段为 list/dict 时审阅不崩。

实机事故（故事画布第二轮验收，2026-11-28）：世界页来源的章卡把 character_dynamics
给成 dict，`_llm_critique` 直接 `[:300]` 抛 `unhashable type: 'slice'`，整段 AI 审阅
静默缺席——作者只看到确定性检查，却不知道审阅根本没跑。
"""
import asyncio
from types import SimpleNamespace

import backend.services.adaptive.components.post_process as PP
import backend.services.llm.client as LLM


def test_soft_text_coerces_list_and_dict():
    assert PP._soft_text(None, "（无）") == "（无）"
    assert PP._soft_text("", "（无）") == "（无）"
    assert PP._soft_text([], "（无）") == "（无）"
    assert PP._soft_text("文本", "（无）") == "文本"
    assert PP._soft_text({"k": "v"}, "（无）") == '{"k": "v"}'
    assert PP._soft_text([{"event": "认出站牌"}], "（无）") == '[{"event": "认出站牌"}]'


def test_llm_critique_survives_structured_soft_constraints(monkeypatch):
    seen = {}

    from backend.services.workflows.short_story.testkit import FakeResult

    async def fake(**kwargs):
        seen.update(kwargs)
        return FakeResult('{"issues": [], "verdict": "pass"}')

    monkeypatch.setattr(LLM, "call_llm_with_usage", fake)
    import backend.services.adaptive.observing as OBS

    class _NoRecorder:  # 审阅记账走章级 RunRecorder；单测无真实章，避免落库告警
        def record_result(self, *a, **k):
            return None

    monkeypatch.setattr(OBS, "get_adaptive_recorder", lambda *_a, **_k: _NoRecorder())
    bundle = SimpleNamespace(
        chapter_id="c1",
        soft_constraints=lambda: {"must_hit_events": [{"event": "认出站牌"}], "open_hooks": [], "character_dynamics": {"林尘": "警惕"}},
        canon_context="[private] 司机早已知道事故真相",
    )
    out = asyncio.run(PP._llm_critique("雨落下来。" * 60, bundle))
    assert out["verdict"] == "pass"
    assert "认出站牌" in seen["user_prompt"] and "林尘" in seen["user_prompt"] and "司机早已知道事故真相" in seen["user_prompt"]
