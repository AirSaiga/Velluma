# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：协议 Pydantic 模型（设计稿 15 §3）。

铁闸：
- envelope / operation 全部 extra="forbid"——LLM 夹带白名单外字段即整批拒绝；
- action / target 严格枚举；target×action 合法组合是封闭矩阵（protocol.py）；
- 单次 operations ≤ 25，超出整体拒绝（不截断）。
"""
from typing import Any, List, Literal, Optional, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Action = Literal["create", "update", "delete", "append", "supersede", "merge", "intake"]
Target = Literal[
    "world_entity", "world_location", "relation", "world_event",
    "canon_node", "plot_ledger", "expectation", "worldview",
    "chapter_outline", "style_card", "texture_contracts", "style_sample",
    "book_meta", "map_scale", "cliche_exemptions",
]


# ============================================================
# 协议输入侧（LLM envelope —— 全部 extra=forbid）
# ============================================================

class Operation(BaseModel):
    """单条提案操作。ref 三形态：UUID 字符串 / 名字或别名 / {"ref_key": "..."}。"""
    model_config = ConfigDict(extra="forbid")

    action: Action
    target: Target
    key: Optional[str] = None
    ref: Optional[Union[str, dict]] = None
    data: dict = Field(default_factory=dict)
    summary: Optional[str] = None


class Envelope(BaseModel):
    """LLM 输出信封：reply + operations + questions。"""
    model_config = ConfigDict(extra="forbid")

    reply: str = ""
    operations: List[Operation] = Field(default_factory=list)
    questions: List[str] = Field(default_factory=list)


# ============================================================
# 校验 / 预览输出侧（TS 对齐，routes 序列化用）
# ============================================================

class Issue(BaseModel):
    op_id: Optional[str] = None
    code: str
    severity: str = "error"  # error | warning
    message: str
    path: Optional[str] = None


class FieldDiff(BaseModel):
    path: str
    label: str
    before: Any = None
    after: Any = None
    kind: str  # added | removed | changed


class PreviewItem(BaseModel):
    op_id: str
    target: str
    action: str
    summary: str = ""
    before: Optional[dict] = None
    after: Optional[dict] = None
    fields: List[FieldDiff] = Field(default_factory=list)
    valid: bool = True


class WorldImpact(BaseModel):
    time: int
    kind: str
    summary: str
    before: Any = None
    after: Any = None


class ProposalOut(BaseModel):
    """会话内活跃提案（持久化于 setting_conversations.proposal）。"""
    id: str
    reply: str = ""
    operations: List[dict] = Field(default_factory=list)
    issues: List[Issue] = Field(default_factory=list)
    items: List[PreviewItem] = Field(default_factory=list)
    world_diff: List[WorldImpact] = Field(default_factory=list)
    base_revision: str = ""
    valid: bool = False
    questions: List[str] = Field(default_factory=list)


class ChatMessage(BaseModel):
    id: str
    role: str  # author | assistant | system
    content: str
    created_at: str
    proposal_id: Optional[str] = None
    questions: Optional[List[str]] = None


class ConversationOut(BaseModel):
    id: UUID
    book_id: UUID
    domain: str
    title: str = ""
    messages: List[ChatMessage] = Field(default_factory=list)
    proposal: Optional[ProposalOut] = None
    base_revision: str = ""
    status: str = "draft"
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
