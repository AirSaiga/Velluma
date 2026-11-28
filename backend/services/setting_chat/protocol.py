# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：协议层（target×action 封闭矩阵 + JSON 解析 + 一次纠正重试）。

- json_object 输出模式 + JSON Schema 进 prompt（setting_chat_prompts 消费
  envelope_json_schema()）。
- 解析链：parse_json_safe → Pydantic Envelope（extra=forbid）→ 协议硬闸
  （≤25、矩阵、key 唯一）。失败允许**一次**纠正重试（校验错误回喂 LLM），
  二次仍失败抛 ProposalParseError——任何失败路径都不写库。
- LLM 槽位：llm.reasoning（model_type="default"）+ REASONING_DISABLED
  （传空 dict 无效——AGENTS 红线）。
"""
import json
import logging
from typing import Any, Awaitable, Callable, List, Optional

from pydantic import ValidationError

from backend.services.llm.client import REASONING_DISABLED, call_llm_with_usage
from backend.services.setting_chat.schemas import Envelope, Operation
from backend.services.utils.json_safe import parse_json_safe

logger = logging.getLogger(__name__)

# LLM 调用签名（测试 mock 替换点；禁止真实付费调用进 CI）
LLMCaller = Callable[[str, str, Optional[str]], Awaitable[str]]


# ============================================================
# target × action 封闭矩阵（设计稿 §3.3）
# ============================================================

ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE = "create", "update", "delete"
ACTION_APPEND, ACTION_SUPERSEDE, ACTION_MERGE, ACTION_INTAKE = (
    "append", "supersede", "merge", "intake",
)

VALID_ACTIONS = frozenset({
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE,
    ACTION_APPEND, ACTION_SUPERSEDE, ACTION_MERGE, ACTION_INTAKE,
})

VALID_TARGETS = frozenset({
    "world_entity", "world_location", "relation", "world_event",
    "canon_node", "plot_ledger", "expectation", "worldview",
    "chapter_outline", "style_card", "texture_contracts", "style_sample",
    "book_meta", "map_scale", "cliche_exemptions",
})

TARGET_ACTION_MATRIX: frozenset[tuple[str, str]] = frozenset({
    ("world_entity", "create"), ("world_entity", "update"), ("world_entity", "delete"),
    ("world_location", "create"), ("world_location", "update"), ("world_location", "delete"),
    ("relation", "create"), ("relation", "update"), ("relation", "delete"),
    ("world_event", "append"), ("world_event", "supersede"),
    ("canon_node", "create"), ("canon_node", "update"), ("canon_node", "delete"),
    ("plot_ledger", "create"), ("plot_ledger", "update"), ("plot_ledger", "delete"),
    ("expectation", "create"), ("expectation", "update"), ("expectation", "delete"),
    ("worldview", "merge"),
    ("chapter_outline", "update"),
    ("style_card", "update"),
    ("texture_contracts", "update"),
    ("style_sample", "intake"),
    # 范围复核新增三件（2026-11-21 独立复核拍板，计划书终版对齐）：
    # book_meta 只许 genre/core_motifs_taboos（title 不动）；map_scale
    # update=整体改写 / merge=键级（refs 按 label 去重追加或替换）；cliche_
    # exemptions update=整体替换 / merge=并集只增不删（pattern 须命中陈词库）。
    ("book_meta", "update"),
    ("map_scale", "update"),
    ("map_scale", "merge"),
    ("cliche_exemptions", "update"),
    ("cliche_exemptions", "merge"),
})

# 各 domain 允许的 target（跨域提案逐项 fatal）
# 书籍级 target 的域归属（计划书 §8 三入口节）：map_scale 归 world、
# cliche_exemptions 归 style、book_meta 三域皆可。
DOMAIN_TARGETS: dict[str, frozenset[str]] = {
    "world": frozenset({
        "world_entity", "world_location", "relation", "world_event",
        "canon_node", "plot_ledger", "expectation", "worldview",
        "book_meta", "map_scale",
    }),
    "outline": frozenset({"chapter_outline", "book_meta"}),
    "style": frozenset({
        "style_card", "texture_contracts", "style_sample",
        "cliche_exemptions", "book_meta",
    }),
}

OPERATION_LIMIT = 25


class ProposalParseError(Exception):
    """envelope 解析/校验二次失败（附首次错误摘要，降级消息用）。"""

    def __init__(self, errors: List[str]):
        self.errors = errors
        super().__init__("; ".join(errors[:3]))


# ============================================================
# JSON Schema（注入 prompt；与 Pydantic 模型同源手工维护，测试锁定）
# ============================================================

def envelope_json_schema() -> dict:
    """LLM 输出契约的 JSON Schema（json_object 模式配套）。"""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["reply", "operations", "questions"],
        "properties": {
            "reply": {"type": "string", "description": "给作者看的人话总结，1-4 句"},
            "questions": {
                "type": "array", "maxItems": 5,
                "items": {"type": "string"},
                "description": "需要作者澄清的问题（可空数组）",
            },
            "operations": {
                "type": "array", "maxItems": 25,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["action", "target", "data"],
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": sorted(VALID_ACTIONS),
                        },
                        "target": {"type": "string", "enum": sorted(VALID_TARGETS)},
                        "key": {"type": "string", "description": "本批内部引用键（批内唯一，可选）"},
                        "ref": {
                            "description": "UUID / 名字或别名 / {\"ref_key\": \"...\"}",
                            "oneOf": [
                                {"type": "string"},
                                {"type": "object", "additionalProperties": False,
                                 "required": ["ref_key"],
                                 "properties": {"ref_key": {"type": "string"}}},
                            ],
                        },
                        "data": {"type": "object"},
                        "summary": {"type": "string", "description": "一句话人话摘要"},
                    },
                },
            },
        },
    }


# ============================================================
# 解析 + 协议硬闸
# ============================================================

def validate_protocol(envelope: Envelope) -> List[str]:
    """协议层硬闸（结构之外的业务无关规则）。返回错误列表（空=通过）。"""
    errors: List[str] = []
    if len(envelope.operations) > OPERATION_LIMIT:
        errors.append(
            f"operations 数量 {len(envelope.operations)} 超过上限 {OPERATION_LIMIT}（整批拒绝，不截断）"
        )
    keys = [op.key for op in envelope.operations if op.key]
    if len(keys) != len(set(keys)):
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        errors.append(f"批内 key 重复: {', '.join(dupes)}")
    for i, op in enumerate(envelope.operations, 1):
        if op.action not in VALID_ACTIONS:
            errors.append(f"第 {i} 条操作 action 非法: {op.action!r}")
        elif op.target not in VALID_TARGETS:
            errors.append(f"第 {i} 条操作 target 非法: {op.target!r}")
        elif (op.target, op.action) not in TARGET_ACTION_MATRIX:
            errors.append(f"第 {i} 条操作 target×action 组合非法: {op.target}.{op.action}")
        if isinstance(op.ref, dict):
            if set(op.ref.keys()) != {"ref_key"} or not isinstance(op.ref.get("ref_key"), str):
                errors.append(f"第 {i} 条操作 ref 字典只允许 {{\"ref_key\": \"...\"}} 形态")
    return errors


def parse_envelope_text(text: str) -> Envelope:
    """LLM 原文 → Envelope；结构/协议任何失败抛 ValueError（消息可回喂）。"""
    data = parse_json_safe(text)
    if not isinstance(data, dict):
        raise ValueError("输出不是 JSON 对象")
    try:
        envelope = Envelope(**data)
    except ValidationError as e:
        detail = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:5]
        )
        raise ValueError(f"envelope 结构校验失败: {detail}") from e
    errors = validate_protocol(envelope)
    if errors:
        raise ValueError("协议硬闸未过: " + " | ".join(errors))
    return envelope


async def _default_llm_caller(system_prompt: str, user_prompt: str, schema_text: str) -> str:
    """真实调用路径（测试必须 mock 掉）。"""
    result = await call_llm_with_usage(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model_type="default",
        temperature=0.3,
        response_format={"type": "json_object"},
        reasoning_config=REASONING_DISABLED,
    )
    return result.content


async def generate_envelope(
    system_prompt: str,
    user_prompt: str,
    llm_call: Optional[LLMCaller] = None,
) -> Envelope:
    """调 LLM 产出 envelope；解析/协议失败允许一次纠正重试，二次失败抛错。"""
    call = llm_call or _default_llm_caller
    schema_text = json.dumps(envelope_json_schema(), ensure_ascii=False)

    raw = await call(system_prompt, user_prompt, schema_text)
    try:
        return parse_envelope_text(raw)
    except ValueError as first_err:
        logger.warning("[SettingChat] envelope 首次解析失败，进入一次纠正重试: %s", first_err)
        retry_prompt = (
            f"{user_prompt}\n\n---\n你上一版输出违反了协议，错误如下：\n{first_err}\n"
            "请严格按 system 里的 JSON Schema 重新输出**只含一个 JSON 对象**的回复，不要解释。"
        )
        raw2 = await call(system_prompt, retry_prompt, schema_text)
        try:
            return parse_envelope_text(raw2)
        except ValueError as second_err:
            raise ProposalParseError([str(first_err), str(second_err)]) from second_err
