# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊层：SettingConversation（书籍级会话与提案持久化）。

设计稿：docs/next-phase/15-conversational-settings-studio.md §4.1。
- AI 永远只产出提案（proposal），任何写业务表的动作必须由作者显式采纳
  （/apply）触发——本表只存对话与提案，不存任何业务数据。
- messages JSONB 是审计台账：author/assistant/system 三态气泡，system 消息
  记录校验摘要、采纳决定与 apply 结果。
- base_revision 是提案生成时相关结构化快照的 canonical JSON SHA-256
  （乐观并发；不新增计数器列）。
"""
from sqlalchemy import Column, String, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from backend.database import Base

from ._common import generate_uuid, utc_now


class SettingConversation(Base):
    """设定共创会话——书籍级隔离，一书多会话。

    状态机（§5.2）：
    draft → proposed（messages 产出提案并校验）
    proposed → applied / partially_applied（采纳成功/部分选中成功）
    proposed/partially_applied → superseded（作者继续对话产出新提案）
    proposed/partially_applied → rejected（整批拒绝）
    apply 失败 → failed（事务已全滚，数据零变化，可 revalidate 复活）
    """

    __tablename__ = "setting_conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    domain = Column(String(20), nullable=False)  # world / outline / style
    title = Column(String(300), default="")
    # [{id, role: author|assistant|system, content, created_at, proposal_id?, questions?}]
    messages = Column(JSONB, default=list)
    # 当前活跃提案（envelope 原文 + 规范化 operations + 逐项 id + 校验/预览结果）
    proposal = Column(JSONB, nullable=True)
    # 提案生成时的数据内容哈希（canonical JSON SHA-256；apply 前重算比对）
    base_revision = Column(String(64), nullable=True)
    status = Column(String(24), default="draft", nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    # uow 依赖边（AGENTS 纪律：同 flush 新建书+会话时插入序由 relationship 决定）
    book = relationship("Book")

    def __repr__(self):
        return f"<SettingConversation {self.domain} status={self.status}>"
