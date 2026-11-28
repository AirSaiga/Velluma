# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：会话编排服务（routes 消费的唯一入口层）。

职责：
- 会话生命周期（建/列/取/删）与 messages JSONB 审计台账维护；
- /messages 全链：快照装配 → prompt → LLM（mockable）→ envelope 解析
  （一次纠正重试）→ 确定性校验 → 提案持久化（未采纳不写任何业务表）；
- revalidate/reject/preview（preview 与 apply 共用 validator——红线）；
- trace 落 logs/trace_setting_chat_{conversation_id}.jsonl（观测，不挂
  GenerationRun——书籍级会话非 chapter scoped）。
"""
import json
import logging
import uuid as _uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import SettingConversation
from backend.services.prompts.setting_chat_prompts import build_system_prompt, build_user_prompt
from backend.services.setting_chat import applier, context_snapshot, differ, protocol, validator
from backend.services.setting_chat.protocol import ProposalParseError
from backend.services.setting_chat.schemas import ConversationOut, ProposalOut

logger = logging.getLogger(__name__)

DOMAINS = ("world", "outline", "style")


class SettingChatError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


def _http(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


# ============================================================
# trace（观测台账；失败静默——观测不阻断主流程）
# ============================================================

def _trace(conversation_id, kind: str, payload: Dict[str, Any]):
    try:
        path = Path("logs") / f"trace_setting_chat_{conversation_id}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(),
                                 "kind": kind, **payload}, ensure_ascii=False) + "\n")
    except Exception:  # pragma: no cover
        logger.debug("[SettingChat] trace 写入失败", exc_info=True)


# ============================================================
# 序列化
# ============================================================

def _iso(value) -> Optional[str]:
    return value.isoformat() if value is not None else None


def to_conversation_out(row: SettingConversation) -> ConversationOut:
    proposal = None
    if row.proposal:
        try:
            proposal = ProposalOut(**row.proposal)
        except Exception:
            logger.warning("[SettingChat] 提案序列化降级（schema 漂移？）")
            proposal = None
    return ConversationOut(
        id=row.id, book_id=row.book_id, domain=row.domain, title=row.title or "",
        messages=list(row.messages or []),
        proposal=proposal, base_revision=row.base_revision or "",
        status=row.status or "draft",
        created_at=_iso(row.created_at), updated_at=_iso(row.updated_at),
    )


def _mid() -> str:
    return "m-" + _uuid.uuid4().hex[:12]


def _append_message(row: SettingConversation, message: Dict[str, Any]):
    messages = list(row.messages or [])
    messages.append({**message, "created_at": datetime.now(timezone.utc).isoformat()})
    row.messages = messages


def _extract_probe_uuids(ops: List[Dict[str, Any]]) -> List[str]:
    """统一口径：context_snapshot.collect_probe_uuids（与 apply 期同槽位）。"""
    return context_snapshot.collect_probe_uuids(ops)


def normalize_ops(envelope) -> List[Dict[str, Any]]:
    """Envelope.operations → 规范化 dict（带稳定 op_id + 服务端 summary 兜底非空）。"""
    return [
        {
            "id": f"op-{i}",
            "action": op.action, "target": op.target,
            "key": op.key, "ref": op.ref,
            "data": op.data,
            "summary": (op.summary or "").strip() or f"{op.action} {op.target}",
        }
        for i, op in enumerate(envelope.operations, 1)
    ]


# ============================================================
# 会话生命周期
# ============================================================

async def list_conversations(db: AsyncSession, book_id, domain: Optional[str] = None) -> List[ConversationOut]:
    stmt = (select(SettingConversation)
            .where(SettingConversation.book_id == book_id)
            .order_by(SettingConversation.updated_at.desc()))
    if domain is not None:
        stmt = stmt.where(SettingConversation.domain == domain)
    rows = (await db.execute(stmt)).scalars().all()
    return [to_conversation_out(r) for r in rows]


async def create_conversation(db: AsyncSession, book_id, domain: str, title: str = "") -> ConversationOut:
    if domain not in DOMAINS:
        raise _http(422, "invalid_domain", f"domain 必须是 {'/'.join(DOMAINS)}")
    from backend.models import Book

    if await db.get(Book, book_id) is None:
        raise _http(404, "book_not_found", "书籍不存在")
    row = SettingConversation(book_id=book_id, domain=domain, title=title or "", status="draft")
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return to_conversation_out(row)


async def get_conversation(db: AsyncSession, conversation_id) -> SettingConversation:
    row = await db.get(SettingConversation, conversation_id)
    if row is None:
        raise _http(404, "conversation_not_found", "会话不存在")
    return row


async def delete_conversation(db: AsyncSession, conversation_id) -> None:
    row = await get_conversation(db, conversation_id)
    await db.delete(row)
    await db.commit()


# ============================================================
# /messages：LLM → envelope → 校验 → 提案
# ============================================================

async def send_message(
    db: AsyncSession,
    conversation: SettingConversation,
    author_message: str,
    llm_call=None,
) -> Dict[str, Any]:
    """作者发言 → 提案落库。返回 {conversation, reply, proposal}。"""
    if not author_message.strip():
        raise _http(422, "empty_message", "消息不能为空")

    _append_message(conversation, {"id": _mid(), "role": "author", "content": author_message})
    if not conversation.title:
        conversation.title = author_message[:40]

    snapshot = await context_snapshot.load_snapshot(
        db, conversation.book_id, conversation.domain)
    system_prompt = build_system_prompt(conversation.domain)
    user_prompt = build_user_prompt(
        context_snapshot.build_prompt_snapshot(snapshot),
        [m for m in (conversation.messages or []) if m.get("role") != "system"][-8:],
        author_message,
    )
    _trace(conversation.id, "run_start", {"domain": conversation.domain,
                                          "message": author_message[:200]})

    try:
        envelope = await protocol.generate_envelope(system_prompt, user_prompt, llm_call)
    except ProposalParseError as e:
        # 降级：assistant 错误说明消息，会话保留，可重发；绝不写业务表
        _trace(conversation.id, "proposal_parse_failed", {"errors": e.errors})
        _append_message(conversation, {
            "id": _mid(), "role": "assistant",
            "content": "这轮我没能生成合法的结构化提案（"
                        + (e.errors[-1] if e.errors else "输出不合法")
                        + "）。请换种说法再试一次。",
        })
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        return {"conversation": to_conversation_out(conversation), "reply": "", "proposal": None}
    except Exception as e:  # G：LLM 网络/超时等一切失败同样降级，会话保留可重发
        _trace(conversation.id, "llm_failed", {"error": f"{type(e).__name__}: {e}"})
        logger.warning("[SettingChat] LLM 调用失败（降级为可重发消息）: %s", e)
        _append_message(conversation, {
            "id": _mid(), "role": "assistant",
            "content": "这轮模型调用失败了（网络或服务异常）。会话已保存，请稍后重发这条消息。",
        })
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        return {"conversation": to_conversation_out(conversation), "reply": "", "proposal": None}

    ops = normalize_ops(envelope)
    probes = _extract_probe_uuids(ops)
    snapshot = await context_snapshot.load_snapshot(
        db, conversation.book_id, conversation.domain, probes)
    base_revision = snapshot.revision()

    result = validator.evaluate(ops, snapshot, author_message, conversation.domain)
    items = differ.build_preview_items(result, snapshot)
    world_diff = differ.build_world_diff(result, snapshot)
    proposal_id = _uuid.uuid4().hex[:12]
    proposal = {
        "id": proposal_id,
        "reply": envelope.reply,
        "operations": ops,
        "issues": [i.model_dump() for i in
                   [issue for ev in result.ops for issue in ev.issues]
                   + [dict(op_id=None, code="protocol_invalid", severity="error",
                           message=msg, path=None) for msg in result.protocol_errors]],
        "items": [item.model_dump() for item in items],
        "world_diff": [w.model_dump() for w in world_diff],
        "base_revision": base_revision,
        "valid": result.valid,
        "questions": list(envelope.questions),
    }

    # 状态机：proposed/partially_applied 上的新提案 → 旧提案 superseded
    conversation.status = "proposed"
    conversation.proposal = proposal
    conversation.base_revision = base_revision
    error_count = sum(1 for ev in result.ops if ev.has_error)
    summary = (f"提案 {len(ops)} 项：{len(ops) - error_count} 项可采纳、{error_count} 项有问题"
               + ("（整批可采纳）" if result.valid else ""))
    _append_message(conversation, {
        "id": _mid(), "role": "assistant", "content": envelope.reply or summary,
        "proposal_id": proposal_id, "questions": list(envelope.questions),
    })
    _append_message(conversation, {"id": _mid(), "role": "system", "content": summary})
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    _trace(conversation.id, "proposal", {"proposal_id": proposal_id, "valid": result.valid,
                                         "ops": len(ops), "errors": error_count})
    return {
        "conversation": to_conversation_out(conversation),
        "reply": envelope.reply,
        "proposal": ProposalOut(**proposal),
    }


# ============================================================
# revalidate / reject / preview / apply
# ============================================================

def _author_message_of(conversation: SettingConversation) -> str:
    for message in reversed(conversation.messages or []):
        if message.get("role") == "author":
            return message.get("content") or ""
    return ""


async def _reevaluate(db: AsyncSession, conversation: SettingConversation) -> Dict[str, Any]:
    """重算哈希 + 重跑校验 + 刷新提案内预览（纯代码，不调 LLM）。"""
    proposal = conversation.proposal or {}
    ops: List[Dict[str, Any]] = proposal.get("operations") or []
    if not ops:
        raise _http(422, "no_proposal", "会话当前没有活跃提案")
    probes = _extract_probe_uuids(ops)
    snapshot = await context_snapshot.load_snapshot(
        db, conversation.book_id, conversation.domain, probes)
    result = validator.evaluate(ops, snapshot, _author_message_of(conversation),
                                conversation.domain)
    items = differ.build_preview_items(result, snapshot)
    world_diff = differ.build_world_diff(result, snapshot)
    refreshed = {
        **proposal,
        "issues": [i.model_dump() for i in
                   [issue for ev in result.ops for issue in ev.issues]
                   + [dict(op_id=None, code="protocol_invalid", severity="error",
                           message=msg, path=None) for msg in result.protocol_errors]],
        "items": [item.model_dump() for item in items],
        "world_diff": [w.model_dump() for w in world_diff],
        "base_revision": snapshot.revision(),
        "valid": result.valid,
    }
    return refreshed


async def revalidate(db: AsyncSession, conversation: SettingConversation) -> ConversationOut:
    if conversation.status == "applied":
        raise _http(422, "already_applied", "提案已整批采纳，无需重新校验")
    conversation.proposal = await _reevaluate(db, conversation)
    conversation.base_revision = conversation.proposal["base_revision"]
    if conversation.status == "failed":
        conversation.status = "proposed"
    _append_message(conversation, {
        "id": _mid(), "role": "system",
        "content": f"已重新校验（新基线 {conversation.base_revision[:12]}…）",
    })
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    _trace(conversation.id, "revalidate", {"base_revision": conversation.base_revision})
    return to_conversation_out(conversation)


async def reject(db: AsyncSession, conversation: SettingConversation) -> ConversationOut:
    if not conversation.proposal:
        raise _http(422, "no_proposal", "会话当前没有活跃提案")
    if conversation.status not in ("proposed", "partially_applied", "failed"):
        # applied（已生效，拒绝=撒谎）/ rejected（重复拒绝）一律 422
        raise _http(422, "not_rejectable",
                    f"会话状态 {conversation.status} 不可拒绝（提案已生效或已拒绝）")
    prior_status = conversation.status
    conversation.status = "rejected"
    if prior_status == "partially_applied":
        # 此前已有采纳内容——不能谎称「未写任何业务数据」
        message = "剩余提案已整批拒绝；此前已采纳的内容保持不变"
    else:
        message = "提案已整批拒绝（未写任何业务数据）"
    _append_message(conversation, {"id": _mid(), "role": "system", "content": message})
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    _trace(conversation.id, "reject", {})
    return to_conversation_out(conversation)


async def preview(db: AsyncSession, conversation: SettingConversation) -> ConversationOut:
    """只读预览：重算提案（与 apply 同一 validator），不落库不写会话。"""
    if not conversation.proposal:
        raise _http(422, "no_proposal", "会话当前没有活跃提案")
    refreshed = await _reevaluate(db, conversation)
    out = to_conversation_out(conversation)
    out.base_revision = refreshed["base_revision"]
    out.proposal = ProposalOut(**refreshed)
    return out


async def apply(
    db: AsyncSession,
    conversation: SettingConversation,
    operation_ids: Optional[List[str]],
    base_revision: str,
) -> Dict[str, Any]:
    if not base_revision:
        raise _http(422, "missing_base_revision", "apply 必须携带 base_revision")
    if conversation.status in ("applied", "rejected"):
        raise _http(422, "not_proposable",
                    f"会话状态 {conversation.status} 不可采纳（可继续对话产生新提案）")
    try:
        outcome = await applier.apply_selected(
            db, conversation, operation_ids, base_revision,
            _author_message_of(conversation))
    except applier.ApplyError as e:
        conversation = await get_conversation(db, conversation.id)
        conversation.status = "failed"
        _append_message(conversation, {"id": _mid(), "role": "system",
                                       "content": f"采纳失败（已全部回滚）：{e.message}"})
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)
        _trace(conversation.id, "apply_failed", {"error": e.message})
        raise _http(500, e.code, e.message) from e
    _trace(conversation.id, "apply", {"applied": len(outcome.applied),
                                      "revision": outcome.revision})
    conversation = await get_conversation(db, conversation.id)
    return {
        "conversation": to_conversation_out(conversation),
        "applied": outcome.applied,
        "revision": outcome.revision,
    }
