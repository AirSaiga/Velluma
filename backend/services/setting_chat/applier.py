# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：apply 事务执行器（§7.2）。

纪律：
- **全量重校验**：锁内重跑同一 validator（与 preview 同源），含内容哈希乐观
  并发检查（≠ base_revision → 409 stale_proposal）。
- **依赖拓扑排序**：ref_key 引用先于引用者；create 先于同对象 update/delete；
  环=fatal。引用了未选中的 create → 422。
- **单事务**：全部选中操作一个事务内执行，任一步异常 → 全量回滚（含已成功
  的），会话标 failed、审计留痕，可 revalidate 复活。
- **事件溯源红线**：world_event 修订=append 新行且 supersedes 指旧事件，
  旧行绝无 UPDATE/DELETE。
- 仓储选择纪律：只用 flush 型路径（直接 ORM/db.add），不经任何内部 commit
  的仓储方法（StyleCardRepository.upsert_book_card / save_mirror 均内部
  commit，混入即破单事务）。
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    AuthorSample,
    Book,
    CanonNode,
    Chapter,
    PlotLedger,
    SettingConversation,
    StyleCard,
    WorldEntity,
    WorldEvent,
    WorldLocation,
    WorldRelation,
)
from backend.repositories.world_repository import WorldEventRepository
from backend.services.setting_chat import context_snapshot, differ, validator
from backend.services.style.sample_intake import plan_author_samples

logger = logging.getLogger(__name__)


class ApplyError(Exception):
    """apply 中途失败（事务已全滚）。"""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass
class ApplyOutcome:
    applied: List[Dict[str, Any]] = field(default_factory=list)
    revision: str = ""
    status: str = "applied"


# ============================================================
# 依赖拓扑排序
# ============================================================

def topo_sort(evals: List[validator.OpEval]) -> List[validator.OpEval]:
    """ref_key 依赖 + 同对象 create 先行；环/缺依赖抛 ApplyError。"""
    by_key = {ev.key: ev for ev in evals if ev.key}
    deps: Dict[str, set] = {}
    for ev in evals:
        d: set = set()
        for token in _ref_tokens(ev):
            if token.startswith("new:"):
                k = token[4:]
                src = by_key.get(k)
                if src is None or src not in evals:
                    raise ApplyError(
                        "dependency_not_selected",
                        f"操作 {ev.op_id} 引用了本批新建对象 key={k}，但对应 create 未被选中",
                    )
                if src is not ev:
                    d.add(src.op_id)
        deps[ev.op_id] = d
    ordered: List[validator.OpEval] = []
    remaining = {ev.op_id: ev for ev in evals}
    while remaining:
        ready = [oid for oid, d in deps.items() if oid in remaining and not (d & set(remaining))]
        if not ready:
            raise ApplyError("dependency_cycle", "选中操作存在依赖环")
        for oid in sorted(ready, key=lambda o: int(o.split("-")[1]) if o.split("-")[-1].isdigit() else 0):
            ordered.append(remaining.pop(oid))
    return ordered


def _ref_tokens(ev: validator.OpEval) -> List[str]:
    tokens: List[str] = []
    it = ev.intent
    for key in ("entity_id", "location_id", "relation_id", "canon_id", "ledger_id",
                "source_entity_id", "target_entity_id", "parent_id", "supersedes"):
        v = it.get(key)
        if isinstance(v, str):
            tokens.append(v)
    tokens.extend(it.get("participant_ids") or [])
    loc = it.get("location_id")
    if isinstance(loc, str):
        tokens.append(loc)
    if isinstance(ev.ref, dict) and isinstance(ev.ref.get("ref_key"), str):
        tokens.append(f"new:{ev.ref['ref_key']}")
    return tokens


# ============================================================
# apply 主流程
# ============================================================

async def apply_selected(
    db: AsyncSession,
    conversation: SettingConversation,
    selected_op_ids: Optional[List[str]],
    expected_base_revision: str,
    author_message: str = "",
) -> ApplyOutcome:
    """采纳提案（选中操作集）。任何失败路径数据库零变化。"""
    proposal = conversation.proposal or {}
    if conversation.status == "applied":
        raise HTTPException(422, detail={
            "code": "not_proposable",
            "message": "提案已整批采纳（不可重复采纳；可继续对话产生新提案）"})
    ops: List[Dict[str, Any]] = proposal.get("operations") or []
    # ---- 乐观并发：body 基线 vs 会话提案基线 ----
    if expected_base_revision != (conversation.base_revision or ""):
        raise HTTPException(
            409, detail={"code": "stale_proposal", "message": "提案基线已变化：请刷新预览后重试（revalidate）"})

    domain = conversation.domain
    probes = _probe_uuids(ops)
    snap = await context_snapshot.load_snapshot(db, conversation.book_id, domain, probes)
    fresh_revision = snap.revision()
    if fresh_revision != expected_base_revision:
        raise HTTPException(
            409, detail={"code": "stale_proposal",
                         "message": "提案生成后设定数据已被修改（手编或并发），请先重新校验（revalidate）"})

    # ---- 全量重校验（与 preview 同一 validator）----
    result = validator.evaluate(ops, snap, author_message, domain)
    if result.protocol_errors:
        raise HTTPException(422, detail={
            "code": "protocol_invalid",
            "message": "提案协议校验未过: " + " | ".join(result.protocol_errors)})
    # ---- 选中集语义：None=全选；显式空集=无效（禁止误触全量）----
    if selected_op_ids is not None and not selected_op_ids:
        raise HTTPException(422, detail={"code": "empty_selection",
                                         "message": "operation_ids 为空数组——不选任何操作请用 reject；全选可省略该字段"})
    selected = ([result.by_id(oid) for oid in selected_op_ids]
                if selected_op_ids else list(result.ops))
    if any(s is None for s in selected):
        raise HTTPException(422, detail={"code": "unknown_operation", "message": "选中操作 id 不在当前提案内"})
    errored = [s for s in selected if s.has_error]
    if errored:
        raise HTTPException(422, detail={
            "code": "operation_invalid",
            "message": "选中操作含校验错误项（UI 应禁选）: "
                       + "; ".join(f"{s.op_id}: {i.message}" for s in errored for i in s.issues if i.severity == 'error')})

    # 拓扑排序属用户选择错误（依赖缺 provider/环）→ 422，不进事务不标 failed
    try:
        ordered = topo_sort([s for s in selected if s is not None])
    except ApplyError as e:
        raise HTTPException(422, detail={"code": e.code, "message": e.message}) from e

    new_ids: Dict[str, str] = {}  # "new:<key>" → 实际落库 id

    def rid(token: Optional[str]) -> Optional[str]:
        if token is None:
            return None
        return new_ids.get(token, token)

    # ---- 单事务：执行 + 采纳后快照 + 剩余提案重建 + 审计消息，一次 commit；
    # 任何一步失败全滚（含已成功的业务写），无 audit_failed 双写特例。----
    applied: List[Dict[str, Any]] = []
    try:
        for ev in ordered:
            row_id = await _execute(db, conversation.book_id, ev, rid, snap)
            if ev.key and row_id:
                new_ids[f"new:{ev.key}"] = str(row_id)
            applied.append({"op_id": ev.op_id, "target": ev.target,
                            **({"id": str(row_id)} if row_id else {})})
        await db.flush()

        # ---- 采纳后：部分采纳时重建「剩余提案」（同事务；防二次重复创建/悬空 ref_key）----
        snap2 = await context_snapshot.load_snapshot(db, conversation.book_id, domain)
        new_revision = snap2.revision()
        conversation.base_revision = new_revision
        selected_ids = {ev.op_id for ev in ordered}
        remaining_ops = [op for op in ops if op.get("id") not in selected_ids]
        if remaining_ops:
            # 剩余操作中指向已采纳 new:key 的 {ref_key} 递归替换为实际 UUID
            _substitute_ref_keys(remaining_ops, new_ids)
            result2 = validator.evaluate(remaining_ops, snap2,
                                         _last_author_message(conversation), domain)
            items2 = differ.build_preview_items(result2, snap2)
            world_diff2 = differ.build_world_diff(result2, snap2)
            conversation.status = "partially_applied"
            conversation.proposal = {
                **(conversation.proposal or {}),
                "operations": remaining_ops,
                "issues": [i.model_dump() for i in
                           [issue for ev2 in result2.ops for issue in ev2.issues]
                           + [dict(op_id=None, code="protocol_invalid", severity="error",
                                   message=msg, path=None) for msg in result2.protocol_errors]],
                "items": [item.model_dump() for item in items2],
                "world_diff": [w.model_dump() for w in world_diff2],
                "base_revision": new_revision,
                "valid": result2.valid,
            }
        else:
            conversation.status = "applied"
            conversation.proposal = {**(conversation.proposal or {}),
                                     "base_revision": new_revision}
        _append_message(conversation, {
            "id": _mid(), "role": "system",
            "content": (f"已采纳 {len(applied)}/{len(ops)} 项操作："
                        + "；".join(f"{a['op_id']}({a['target']})" for a in applied)
                        + (f"；剩余 {len(remaining_ops)} 项待采纳" if remaining_ops else "；全部采纳完成")
                        + f"。新基线 {new_revision[:12]}…"),
        })
        db.add(conversation)
        await db.commit()
    except Exception as exc:  # 全量回滚（业务写 + 审计同滚）+ failed 状态
        await db.rollback()
        logger.exception("[SettingChat] apply 事务失败（已全滚，含审计）")
        raise ApplyError("apply_failed", f"采纳失败已全部回滚（数据零变化）：{exc}") from exc

    return ApplyOutcome(applied=applied, revision=new_revision,
                        status=conversation.status)


def _last_author_message(conversation) -> str:
    for message in reversed(conversation.messages or []):
        if message.get("role") == "author":
            return message.get("content") or ""
    return ""


_REF_KEY_SLOTS = ("parent", "source", "target", "location", "chapter", "chapter_id")


def _substitute_ref_keys(ops: List[Dict[str, Any]], new_ids: Dict[str, str]):
    """剩余操作里 {ref_key: k}（其 create 已被采纳）替换为实际 UUID 字符串。"""
    def subst(value):
        if isinstance(value, dict) and isinstance(value.get("ref_key"), str):
            real = new_ids.get(f"new:{value['ref_key']}")
            return real if real else value
        if isinstance(value, list):
            return [subst(v) for v in value]
        return value

    for op in ops:
        if isinstance(op.get("ref"), dict):
            op["ref"] = subst(op["ref"])
        data = op.get("data")
        if isinstance(data, dict):
            for slot in _REF_KEY_SLOTS:
                if slot in data:
                    data[slot] = subst(data[slot])
            if isinstance(data.get("participants"), list):
                data["participants"] = [subst(p) for p in data["participants"]]


def _probe_uuids(ops: List[Dict[str, Any]]) -> List[str]:
    """统一口径：context_snapshot.collect_probe_uuids（与生成期同槽位）。"""
    return context_snapshot.collect_probe_uuids(ops)


def _mid() -> str:
    import uuid as _uuid

    return "m-" + _uuid.uuid4().hex[:12]


def _append_message(conversation: SettingConversation, message: Dict[str, Any]):
    messages = list(conversation.messages or [])
    messages.append({**message,
                     "created_at": datetime.now(timezone.utc).isoformat()})
    conversation.messages = messages  # JSONB 整体重赋值（dirty tracking 纪律）


# ============================================================
# 逐操作执行（全部 flush 型；禁止内部 commit 的仓储方法）
# ============================================================

async def _execute(db, book_id, ev: validator.OpEval, rid, snap) -> Optional[str]:
    target, action, it = ev.target, ev.action, ev.intent

    if target == "world_entity":
        if action == "create":
            ent = WorldEntity(book_id=book_id, **_clean(it["fields"]))
            db.add(ent)
            await db.flush()
            return str(ent.id)
        ent = await db.get(WorldEntity, rid(it.get("entity_id")))
        if ent is None:
            raise ApplyError("apply_failed", f"实体 {it.get('entity_id')} 不存在（数据在采纳前被改）")
        if action == "update":
            _apply_fields(ent, it["fields"])
            await db.flush()
            return str(ent.id)
        await db.delete(ent)
        await db.flush()
        return None

    if target == "world_location":
        if action == "create":
            fields = _clean(it["fields"])
            parent = rid(it.get("parent_id"))
            if parent is not None:
                fields["parent_id"] = parent
            loc = WorldLocation(book_id=book_id, **fields)
            db.add(loc)
            await db.flush()
            return str(loc.id)
        loc = await db.get(WorldLocation, rid(it.get("location_id")))
        if loc is None:
            raise ApplyError("apply_failed", f"地点 {it.get('location_id')} 不存在")
        if action == "update":
            _apply_fields(loc, it["fields"])
            pid = it.get("parent_id")
            if pid != "__keep__":
                loc.parent_id = rid(pid)
            await db.flush()
            return str(loc.id)
        # 删除：与手编一致，同事务清理 canon overlay（ref_type=location）防悬空
        await _purge_canon_overlays(db, book_id, "location", loc.id)
        await db.delete(loc)
        await db.flush()
        return None

    if target == "relation":
        if action == "create":
            rel = WorldRelation(
                book_id=book_id,
                source_entity_id=rid(it["source_entity_id"]),
                target_entity_id=rid(it["target_entity_id"]),
                **_clean(it["fields"]))
            db.add(rel)
            await db.flush()
            return str(rel.id)
        rel = await db.get(WorldRelation, rid(it.get("relation_id")))
        if rel is None:
            raise ApplyError("apply_failed", f"关系 {it.get('relation_id')} 不存在")
        if action == "update":
            _apply_fields(rel, it["fields"])
            if "source_entity_id" in it:
                rel.source_entity_id = rid(it["source_entity_id"])
            if "target_entity_id" in it:
                rel.target_entity_id = rid(it["target_entity_id"])
            await db.flush()
            return str(rel.id)
        await db.delete(rel)
        await db.flush()
        return None

    if target == "world_event":
        # append-only：一律新建行；supersede 时新行 supersedes 指旧行（旧行不动）
        repo = WorldEventRepository(db)
        old = rid(it.get("supersedes"))
        participants = [rid(p) for p in it.get("participant_ids") or []]
        payload = dict(it.get("payload") or {})
        # 落库前把意图里的 new: 引用替换为实际 id（fold 消费 payload）
        for key in ("character_id", "faction_id", "to_location_id", "target_id",
                    "location_id"):
            if isinstance(payload.get(key), str):
                payload[key] = rid(payload[key])
        if isinstance(payload.get("character_ids"), list):
            payload["character_ids"] = [rid(c) for c in payload["character_ids"]]
        # faction_ids 列按事件类型落列：仅势力类事件（territory_change/alliance/
        # war_declare）参与者=势力；coronation/battle 等角色事件走 participant_ids
        faction_ids = participants if event_kind_faction(it["event_type"]) else []
        ev_row = await repo.create(
            str(book_id),
            event_type=it["event_type"],
            time_start=it["time_start"], time_end=it["time_end"],
            participant_ids=participants if not faction_ids else [],
            faction_ids=faction_ids,
            location_id=rid(it.get("location_id")),
            payload=payload, title=it.get("title", ""), note=it.get("note", ""),
            tags=list(it.get("tags") or []),
            supersedes=old,
        )
        return str(ev_row.id)

    if target == "canon_node":
        if action == "create":
            fields = _clean(it["fields"])
            fields.setdefault("type", "event")
            node = CanonNode(book_id=book_id, **fields)
            db.add(node)
            await db.flush()
            return str(node.id)
        node = await db.get(CanonNode, rid(it.get("canon_id")))
        if node is None:
            raise ApplyError("apply_failed", f"真相条目 {it.get('canon_id')} 不存在")
        if action == "update":
            _apply_fields(node, it["fields"])
            await db.flush()
            return str(node.id)
        await db.delete(node)
        await db.flush()
        return None

    if target == "plot_ledger":
        if action == "create":
            ledger = PlotLedger(book_id=book_id, **_clean(it["fields"]))
            db.add(ledger)
            await db.flush()
            return str(ledger.id)
        ledger = await db.get(PlotLedger, rid(it.get("ledger_id")))
        if ledger is None:
            raise ApplyError("apply_failed", f"伏笔 {it.get('ledger_id')} 不存在")
        if action == "update":
            _apply_fields(ledger, it["fields"])
            await db.flush()
            return str(ledger.id)
        # 删除：与手编一致，同事务清理 canon overlay（ref_type=ledger）防悬空
        await _purge_canon_overlays(db, book_id, "ledger", ledger.id)
        await db.delete(ledger)
        await db.flush()
        return None

    if target == "expectation":
        # 落点 = books.reader_mirror.expectations（绝不写 plot_ledgers）
        book = await db.get(Book, book_id)
        mirror = dict(book.reader_mirror or {})
        expectations = list(mirror.get("expectations") or [])
        if action == "create":
            fields = dict(it["fields"])
            exp_id = fields.get("id") or "exp-" + _mid()[2:]
            if any(x.get("id") == exp_id for x in expectations):
                raise ApplyError("apply_failed", f"期待 id {exp_id} 已存在")
            expectations.append({
                "id": exp_id, "book_id": str(book_id),
                "type": fields.get("type", "question"),
                "description": fields.get("description", ""),
                "source": "author_declared", "status": fields.get("status", "setup"),
                "current_tension": fields.get("current_tension", 5),
                "expected_payoff_chapter": fields.get("expected_payoff_chapter"),
                "tension_history": [],
                "related_hook_ids": fields.get("related_hook_ids", []),
                "related_character_ids": fields.get("related_character_ids", []),
                "author_override": fields.get("author_override"),
            })
            new_id: Optional[str] = exp_id
        elif action == "update":
            eid = it["expectation_id"]
            row = next((x for x in expectations if x.get("id") == eid), None)
            if row is None:
                raise ApplyError("apply_failed", f"期待 {eid} 不存在")
            row.update({k: v for k, v in it["fields"].items()})
            new_id = eid
        else:
            eid = it["expectation_id"]
            expectations = [x for x in expectations if x.get("id") != eid]
            new_id = None
        mirror["expectations"] = expectations
        book.reader_mirror = mirror  # 整体重赋值触发 dirty tracking
        await db.flush()
        return new_id

    if target == "worldview":
        book = await db.get(Book, book_id)
        merged = dict(book.worldview_settings or {})
        merged.update(it.get("merge") or {})
        book.worldview_settings = merged
        await db.flush()
        return None

    if target == "chapter_outline":
        chapter = await db.get(Chapter, rid(it.get("chapter_id")))
        if chapter is None:
            raise ApplyError("apply_failed", f"章节 {it.get('chapter_id')} 不存在")
        _apply_fields(chapter, it["fields"])
        await db.flush()
        return str(chapter.id)

    if target == "style_card":
        fields = _clean(it["fields"])
        card_id = it.get("card_id")
        if card_id:
            card = await db.get(StyleCard, rid(card_id))
            if card is None:
                raise ApplyError("apply_failed", f"文风卡 {card_id} 不存在")
            _apply_fields(card, fields)
        else:
            card = StyleCard(book_id=book_id, chapter_id=rid(it.get("chapter_id")), **fields)
            db.add(card)
        await db.flush()
        return str(card.id)

    if target == "texture_contracts":
        book = await db.get(Book, book_id)
        current = dict(book.texture_contracts or {})
        now = datetime.now(timezone.utc).isoformat()
        for key, body in (it.get("merge") or {}).items():
            if body is None:
                current.pop(key, None)  # body=null=恢复系统默认（键级删除）
            else:
                current[key] = {"body": body, "updated_at": now}
        book.texture_contracts = current
        await db.flush()
        return None

    if target == "style_sample":
        # 复用智能切片 plan_author_samples；source=manual（作者原文）。
        # F：embedding 走 get_embeddings 批量（未配置/失败 → None 降级，
        # 与现有智能入册同语义；绝不因向量不可用阻断入册）。测试 mock。
        if it.get("source") == "message":
            content = it.get("content", "")
        else:
            chapter = await db.get(Chapter, rid(it.get("chapter_id")))
            if chapter is None:
                raise ApplyError("apply_failed", f"章节 {it.get('chapter_id')} 不存在")
            from backend.services.utils.html_text import html_to_plain

            raw = chapter.content_text or chapter.draft_text or ""
            text = html_to_plain(raw) if raw else ""
            content = text[it["start"]:it["start"] + it["length"]]
        if not content.strip():
            raise ApplyError("apply_failed", "样本内容为空（切片结果为空）")
        plans = plan_author_samples(content)
        vectors: List[Optional[list]] = []
        try:
            from backend.services.llm.embedding import get_embeddings

            vectors = list(await get_embeddings([p.content for p in plans]) or [])
        except Exception:
            logger.warning("[SettingChat] 样本向量化失败，按无向量降级入册", exc_info=True)
        while len(vectors) < len(plans):
            vectors.append(None)
        last_id: Optional[str] = None
        for plan, vector in zip(plans, vectors):
            sample = AuthorSample(
                book_id=book_id, scene_type=plan.scene_type, content=plan.content,
                word_count=len(plan.content), source="manual", era="recent",
                scope="book", embedding=vector or None,
            )
            db.add(sample)
            await db.flush()
            last_id = str(sample.id)
        return last_id

    if target == "book_meta":
        book = await db.get(Book, book_id)
        _apply_fields(book, it["fields"])
        await db.flush()
        return None

    if target == "map_scale":
        book = await db.get(Book, book_id)
        value = it.get("value")
        book.map_scale = dict(value) if value else None
        await db.flush()
        return None

    if target == "cliche_exemptions":
        book = await db.get(Book, book_id)
        book.style_cliche_exemptions = list(it.get("exemptions") or [])
        await db.flush()
        return None

    raise ApplyError("apply_failed", f"未实现的 target: {target}.{action}")


async def _purge_canon_overlays(db, book_id, ref_type: str, ref_id) -> int:
    """删除 location/ledger 时同事务清理挂接的 canon overlay（ref_type+ref_id）。

    与手编 world 删除路径同语义（否则真相层软挂接悬空）；返回清理条数。"""
    from sqlalchemy import delete as sa_delete

    result = await db.execute(
        sa_delete(CanonNode).where(
            CanonNode.book_id == book_id,
            CanonNode.ref_type == ref_type,
            CanonNode.ref_id == ref_id,
        ))
    return int(result.rowcount or 0)


def event_kind_faction(event_type: str) -> bool:
    """势力类事件（参与者语义=势力）→ faction_ids 列落参与者。
    coronation 是角色事件（加冕者=角色），与 battle 同走 participant_ids。"""
    return event_type in ("territory_change", "alliance", "war_declare")


def _clean(fields: Dict[str, Any]) -> Dict[str, Any]:
    """data 只含显式键（extra=forbid + 白名单），None=「清空该可空列」须保留
    （D：剥 None 会让清空坐标/canon 揭示章/paragraph_rhythm 等静默失效）。"""
    return dict(fields)


def _apply_fields(obj: Any, fields: Dict[str, Any]):
    for k, v in fields.items():
        setattr(obj, k, v)
