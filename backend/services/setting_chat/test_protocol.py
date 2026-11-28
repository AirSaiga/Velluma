# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""协议层测试：envelope 解析 / extra=forbid / ≤25 / 矩阵 / key 唯一 /
一次纠正重试 / 二次失败降级（LLM 全 mock，零真实调用）。

运行：.venv/Scripts/python.exe -m pytest backend/services/setting_chat/test_protocol.py -v
"""
import asyncio
import json
import unittest

from backend.services.setting_chat import protocol
from backend.services.setting_chat.protocol import (
    ProposalParseError,
    envelope_json_schema,
    generate_envelope,
    parse_envelope_text,
    validate_protocol,
)
from backend.services.setting_chat.schemas import Envelope, Operation


def _envelope(**overrides) -> dict:
    base = {
        "reply": "好的",
        "operations": [
            {"action": "create", "target": "world_entity", "key": "xm",
             "data": {"name": "小满", "entity_type": "character"}, "summary": "新建角色"},
        ],
        "questions": [],
    }
    base.update(overrides)
    return base


class ParseTest(unittest.TestCase):
    def test_valid_envelope_roundtrip(self):
        env = parse_envelope_text(json.dumps(_envelope(), ensure_ascii=False))
        self.assertEqual(env.operations[0].data["name"], "小满")
        self.assertEqual(env.operations[0].action, "create")

    def test_extra_field_forbidden(self):
        bad = _envelope()
        bad["operations"][0]["wat"] = 1
        with self.assertRaises(ValueError):
            parse_envelope_text(json.dumps(bad))

    def test_envelope_extra_field_forbidden(self):
        bad = _envelope(mood="happy")
        with self.assertRaises(ValueError):
            parse_envelope_text(json.dumps(bad))

    def test_non_json_rejected(self):
        with self.assertRaises(ValueError):
            parse_envelope_text("我很乐意帮忙！")

    def test_over_25_operations_rejected(self):
        ops = [{"action": "create", "target": "world_entity",
                "data": {"name": f"角色{i}", "entity_type": "character"}}
               for i in range(26)]
        with self.assertRaises(ValueError) as ctx:
            parse_envelope_text(json.dumps(_envelope(operations=ops)))
        self.assertIn("25", str(ctx.exception))

    def test_duplicate_key_rejected(self):
        ops = [
            {"action": "create", "target": "world_entity", "key": "xm",
             "data": {"name": "小满", "entity_type": "character"}},
            {"action": "create", "target": "world_entity", "key": "xm",
             "data": {"name": "小明", "entity_type": "character"}},
        ]
        with self.assertRaises(ValueError) as ctx:
            parse_envelope_text(json.dumps(_envelope(operations=ops)))
        self.assertIn("key", str(ctx.exception))

    def test_closed_matrix(self):
        # 矩阵非法但枚举合法的组合 → 协议硬闸报「组合非法」
        for target, action in (("world_event", "update"), ("world_event", "delete"),
                               ("chapter_outline", "delete"), ("style_card", "create"),
                               ("style_sample", "update"), ("expectation", "merge")):
            env = Envelope(reply="", operations=[Operation(
                action=action, target=target, data={})], questions=[])
            errors = validate_protocol(env)
            self.assertTrue(any("组合非法" in e for e in errors), (target, action))
        # 合法组合零错误
        env = parse_envelope_text(json.dumps(_envelope()))
        self.assertEqual(validate_protocol(env), [])

    def test_ref_dict_only_ref_key_shape(self):
        bad = _envelope()
        bad["operations"][0]["ref"] = {"key": "xm"}
        with self.assertRaises(ValueError):
            parse_envelope_text(json.dumps(bad))

    def test_schema_shape(self):
        schema = envelope_json_schema()
        self.assertEqual(schema["properties"]["operations"]["items"]
                         ["properties"]["action"]["enum"],
                         sorted(protocol.VALID_ACTIONS))
        self.assertTrue(all(
            (t, a) in protocol.TARGET_ACTION_MATRIX
            for t in protocol.VALID_TARGETS for a in ("create", "update")
            if (t, a) in protocol.TARGET_ACTION_MATRIX))


class _ScriptedLLM:
    """按脚本逐次吐文本的 mock LLM（断言零真实付费调用）。"""

    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = []

    async def __call__(self, system_prompt, user_prompt, schema_text):
        self.calls.append((system_prompt, user_prompt, schema_text))
        return self.outputs.pop(0)


class RetryTest(unittest.TestCase):
    def test_one_corrective_retry_success(self):
        bad = "这不是 JSON"
        good = json.dumps(_envelope(), ensure_ascii=False)
        llm = _ScriptedLLM(bad, good)
        env = asyncio.run(generate_envelope("sys", "user", llm_call=llm))
        self.assertEqual(len(llm.calls), 2)
        self.assertIn("违反了协议", llm.calls[1][1])
        self.assertEqual(env.operations[0].data["name"], "小满")

    def test_second_failure_raises(self):
        llm = _ScriptedLLM("坏的一版", "还是坏的")
        with self.assertRaises(ProposalParseError):
            asyncio.run(generate_envelope("sys", "user", llm_call=llm))
        self.assertEqual(len(llm.calls), 2)  # 最多两次，不再三次


if __name__ == "__main__":
    unittest.main()
