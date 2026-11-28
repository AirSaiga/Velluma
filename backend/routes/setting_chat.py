# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊路由（设计稿 15 §4.3；前端并行依赖的端点形状冻结）。

端点：
- GET/POST /api/books/{book_id}/setting-chat/conversations
- GET/DELETE /api/setting-chat/conversations/{id}
- POST /api/setting-chat/conversations/{id}/messages | revalidate | apply | reject
- GET /api/setting-chat/conversations/{id}/preview

错误统一 {code: 机器码, message: 中文人话}；/messages 是唯一调 LLM 的端点，
apply/revalidate/preview 全部纯代码（preview 与 apply 共用 validator）。
现有各域 CRUD API 零改动（手编兜底完整保留）。
"""
import logging
from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.dependencies import get_db
from backend.services.setting_chat import service as setting_chat_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["setting-chat"])


# ============================================================
# 请求模型
# ============================================================

class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    title: str = ""


class MessageCreate(BaseModel):
    """前端契约：{text}（兼容旧 content 字段——text 优先）。"""
    model_config = ConfigDict(extra="forbid")

    text: Optional[str] = None
    content: Optional[str] = None

    def message_text(self) -> str:
        if self.text is not None:
            return self.text
        return self.content or ""


class ApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_ids: Optional[List[str]] = None
    base_revision: str


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Optional[str] = None


# ============================================================
# 书级端点
# ============================================================

@router.get("/api/books/{book_id}/setting-chat/conversations")
async def list_conversations(
    book_id: UUID, domain: Optional[str] = None, db: AsyncSession = Depends(get_db)
):
    """列会话（裸数组，前端 listConversations 直接消费；?domain= 过滤）。"""
    conversations = await setting_chat_service.list_conversations(db, book_id, domain=domain)
    return [c.model_dump(mode="json") for c in conversations]


@router.post("/api/books/{book_id}/setting-chat/conversations")
async def create_conversation(
    book_id: UUID, payload: ConversationCreate, db: AsyncSession = Depends(get_db)
):
    """建会话（domain 必填：world/outline/style）。"""
    # 一书一权威：启用故事画布的书，大纲域对话不能绕路写旧结构（提案无处可采纳）
    if payload.domain == "outline":
        await _reject_if_legacy_locked(db, book_id)
    conversation = await setting_chat_service.create_conversation(db, book_id, payload.domain, payload.title)
    return conversation.model_dump(mode="json")


async def _reject_if_legacy_locked(db: AsyncSession, book_id) -> None:
    from backend.services.story_graph.graph_service import legacy_structure_locked, LEGACY_STRUCTURE_LOCKED_MESSAGE

    if await legacy_structure_locked(db, book_id):
        raise HTTPException(
            status_code=409,
            detail={"code": "legacy_structure_locked", "message": LEGACY_STRUCTURE_LOCKED_MESSAGE.format(what="大纲与 AI 共创大纲")},
        )


# ============================================================
# 会话级端点
# ============================================================

@router.get("/api/setting-chat/conversations/{conversation_id}")
async def get_conversation(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """会话详情（messages + proposal）。"""
    row = await setting_chat_service.get_conversation(db, conversation_id)
    return setting_chat_service.to_conversation_out(row).model_dump(mode="json")


@router.delete("/api/setting-chat/conversations/{conversation_id}")
async def delete_conversation(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """删会话（只删对话与未采纳提案；业务表零感知）。"""
    await setting_chat_service.delete_conversation(db, conversation_id)
    return {"deleted": True, "id": str(conversation_id)}


@router.post("/api/setting-chat/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID, payload: MessageCreate, db: AsyncSession = Depends(get_db)
):
    """作者发言 → LLM → envelope → 校验 → 落提案。响应 {conversation, reply, proposal}。"""
    row = await setting_chat_service.get_conversation(db, conversation_id)
    result = await setting_chat_service.send_message(db, row, payload.message_text())
    return {
        "conversation": result["conversation"].model_dump(mode="json"),
        "reply": result["reply"],
        "proposal": result["proposal"].model_dump(mode="json") if result["proposal"] else None,
    }


@router.post("/api/setting-chat/conversations/{conversation_id}/revalidate")
async def revalidate(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """重跑校验器（刷新 base_revision 与预览）。返回 conversation。"""
    row = await setting_chat_service.get_conversation(db, conversation_id)
    conversation = await setting_chat_service.revalidate(db, row)
    return conversation.model_dump(mode="json")


@router.get("/api/setting-chat/conversations/{conversation_id}/preview")
async def preview(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """before/after diff + 世界状态推演预览（只读，不落库）。返回 conversation。"""
    row = await setting_chat_service.get_conversation(db, conversation_id)
    conversation = await setting_chat_service.preview(db, row)
    return conversation.model_dump(mode="json")


@router.post("/api/setting-chat/conversations/{conversation_id}/apply")
async def apply(
    conversation_id: UUID, payload: ApplyRequest, db: AsyncSession = Depends(get_db)
):
    """采纳（body: 选中操作 id 列表可省=全选；base_revision 必填）。

    响应 {conversation, applied: [{op_id, target, id?}], revision}。
    """
    row = await setting_chat_service.get_conversation(db, conversation_id)
    # 一书一权威：旧会话的大纲提案在启用画布后也不可采纳（只读历史）
    if getattr(row, "domain", "") == "outline":
        await _reject_if_legacy_locked(db, row.book_id)
    result = await setting_chat_service.apply(db, row, payload.operation_ids, payload.base_revision)
    return {
        "conversation": result["conversation"].model_dump(mode="json"),
        "applied": result["applied"],
        "revision": result["revision"],
    }


@router.post("/api/setting-chat/conversations/{conversation_id}/reject")
async def reject(
    conversation_id: UUID,
    payload: Optional[RejectRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """整批拒绝（未采纳不写业务表）。返回 {conversation}。"""
    row = await setting_chat_service.get_conversation(db, conversation_id)
    conversation = await setting_chat_service.reject(db, row)
    return {"conversation": conversation.model_dump(mode="json")}
