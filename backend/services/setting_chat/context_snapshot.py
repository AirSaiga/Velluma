# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：受限结构化快照装配 + base_revision 内容哈希（§4.2/§5.1）。

- 快照只含结构化设定摘要所需的行（纯 dict，validator 纯函数消费），
  **不注入章节正文到 prompt**（正文列只在 style 域为样本 intake 定位
  校验而加载，prompt 摘要侧不带正文）。
- base_revision = 相关结构化快照 canonical JSON（键排序/紧凑分隔/稳定类型）
  的 SHA-256 十六进制串。手编 CRUD 改数据 → 哈希自然漂移，零计数器零侵入。
- 跨书探针：提案里出现 UUID 形态 ref 时先探其他书是否持有（跨书引用 fatal
  的确定性判据），结果随快照进 validator（纯函数纪律不破）。
"""
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    Book,
    CanonNode,
    Chapter,
    PlotLedger,
    StyleCard,
    WorldEntity,
    WorldEvent,
    WorldLocation,
    WorldRelation,
)

DOMAINS = ("world", "outline", "style")


def canonical_json(obj: Any) -> str:
    """canonical JSON：键排序 + 紧凑分隔 + ensure_ascii=False。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass
class BookSnapshot:
    """validator/differ/applier 共用的纯数据快照（全部 JSON 友好类型）。"""

    book_id: str
    domain: str
    book: Dict[str, Any] = field(default_factory=dict)
    entities: List[Dict[str, Any]] = field(default_factory=list)
    locations: List[Dict[str, Any]] = field(default_factory=list)
    relations: List[Dict[str, Any]] = field(default_factory=list)
    events: List[Dict[str, Any]] = field(default_factory=list)
    canon_nodes: List[Dict[str, Any]] = field(default_factory=list)
    plot_ledgers: List[Dict[str, Any]] = field(default_factory=list)
    chapters: List[Dict[str, Any]] = field(default_factory=list)
    style_cards: List[Dict[str, Any]] = field(default_factory=list)
    # author_samples 最小行（style 域 base_revision 覆盖 intake 写侧；prompt 只给计数）
    samples: List[Dict[str, Any]] = field(default_factory=list)
    # UUID 形态 ref 落在其他书里的 id 集（跨书引用 fatal 判据）
    foreign_uuids: Set[str] = field(default_factory=set)

    # ---- 查找辅助（validator 消费）----

    def entity_by_id(self, eid: str) -> Optional[Dict[str, Any]]:
        return next((e for e in self.entities if e["id"] == eid), None)

    def location_by_id(self, lid: str) -> Optional[Dict[str, Any]]:
        return next((l for l in self.locations if l["id"] == lid), None)

    def chapter_by_ref(self, ref: str) -> Optional[Dict[str, Any]]:
        """章节引用：UUID 或十进制章号字符串。"""
        for ch in self.chapters:
            if ch["id"] == ref:
                return ch
        if ref.isdigit():
            return next((ch for ch in self.chapters if str(ch["chapter_number"]) == ref), None)
        return None

    def expectations(self) -> List[Dict[str, Any]]:
        return list(self.book.get("reader_mirror", {}).get("expectations", []) or [])

    def revision_payload(self) -> Dict[str, Any]:
        """进内容哈希的切片（domain 相关；键名稳定防跨域碰撞）。"""
        payload: Dict[str, Any] = {"domain": self.domain, "book_id": self.book_id}
        if self.domain == "world":
            payload["book"] = {
                k: self.book.get(k)
                for k in (
                    "worldview_settings", "reader_mirror", "texture_contracts",
                    "map_scale", "genre", "core_motifs_taboos",
                )
            }
            payload["entities"] = self.entities
            payload["locations"] = self.locations
            payload["relations"] = self.relations
            payload["events"] = self.events
            payload["canon_nodes"] = self.canon_nodes
            payload["plot_ledgers"] = self.plot_ledgers
            payload["chapters"] = [
                {k: ch.get(k) for k in ("id", "chapter_number", "narrative_time")}
                for ch in self.chapters
            ]
        elif self.domain == "outline":
            payload["book"] = {k: self.book.get(k) for k in ("genre", "core_motifs_taboos")}
            payload["chapters"] = [
                {k: ch.get(k) for k in ("id", "chapter_number", "title", "outline_text", "spine")}
                for ch in self.chapters
            ]
        elif self.domain == "style":
            payload["book"] = {
                k: self.book.get(k)
                for k in ("texture_contracts", "style_cliche_exemptions",
                          "genre", "core_motifs_taboos")
            }
            payload["style_cards"] = self.style_cards
            payload["samples"] = self.samples
            payload["chapters"] = [
                {k: ch.get(k) for k in ("id", "chapter_number")}
                for ch in self.chapters
            ]
        return payload

    def revision(self) -> str:
        return hashlib.sha256(canonical_json(self.revision_payload()).encode("utf-8")).hexdigest()


# ============================================================
# 行 → dict 转换（列选择 = 校验/diff/apply 所需最小集）
# ============================================================

def _s(v: Any) -> Optional[str]:
    return str(v) if v is not None else None


def _entity_row(e) -> Dict[str, Any]:
    return {
        "id": str(e.id), "entity_type": e.entity_type, "name": e.name,
        "aliases": list(e.aliases or []), "importance": e.importance,
        "visibility": e.visibility or "public", "intro": e.intro or "",
        "tags": list(e.tags or []), "group_name": e.group_name,
        "props": dict(e.props or {}), "field_layers": dict(e.field_layers or {}),
        "canvas_x": e.canvas_x, "canvas_y": e.canvas_y,
    }


def _location_row(l) -> Dict[str, Any]:
    return {
        "id": str(l.id), "name": l.name, "kind": l.kind or "point",
        "parent_id": _s(l.parent_id), "coord_x": l.coord_x, "coord_y": l.coord_y,
        "geometry": dict(l.geometry or {}), "intro": l.intro or "",
        "tags": list(l.tags or []),
    }


def _relation_row(r) -> Dict[str, Any]:
    return {
        "id": str(r.id), "source_entity_id": str(r.source_entity_id),
        "target_entity_id": str(r.target_entity_id),
        "relation_type": r.relation_type or "custom", "label": r.label or "",
        "affinity": r.affinity, "note": r.note or "",
        "static": bool(r.static), "event_ref": _s(r.event_ref),
    }


def _event_row(e) -> Dict[str, Any]:
    return {
        "id": str(e.id), "sequence_num": e.sequence_num, "event_type": e.event_type,
        "time_start": e.time_start, "time_end": e.time_end, "location_id": _s(e.location_id),
        "participant_ids": [str(p) for p in (e.participant_ids or [])],
        "faction_ids": [str(p) for p in (e.faction_ids or [])],
        "payload": dict(e.payload or {}), "title": e.title or "", "note": e.note or "",
        "supersedes": _s(e.supersedes),
    }


def _canon_row(n) -> Dict[str, Any]:
    return {
        "id": str(n.id), "type": n.type, "label": n.label,
        "canon_text": n.canon_text or "", "public_text": n.public_text or "",
        "visibility": n.visibility or "public", "tags": list(n.tags or []),
        "reveal_plan": n.reveal_plan or "", "expected_reveal_chapter": n.expected_reveal_chapter,
        # C2 软挂接（ref_type: entity|location|ledger；ref_id 无 FK）——
        # 实体删除时的 overlay 引用检查消费
        "ref_type": n.ref_type, "ref_id": _s(n.ref_id),
    }


def _ledger_row(p) -> Dict[str, Any]:
    return {
        "id": str(p.id), "ledger_key": p.ledger_key, "hook_id": p.hook_id,
        "entry_type": p.entry_type or "foreshadow", "content": p.content,
        "status": p.status or "open", "canon_text": p.canon_text or "",
        "public_text": p.public_text or "", "reveal_plan": p.reveal_plan or "",
        "chapter_id": _s(p.chapter_id), "created_at_chapter": p.created_at_chapter,
    }


def _chapter_row(c, *, with_text: bool) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "id": str(c.id), "chapter_number": c.chapter_number,
        "title": c.title or "", "chapter_name": c.chapter_name or "",
        "outline_text": c.outline_text or "", "spine": c.spine,
        "narrative_time": c.narrative_time,
    }
    if with_text:
        # 样本 intake 来源 B（chapter 定位）校验用；不进 prompt、不进 revision 哈希
        row["content_text"] = c.content_text or ""
        row["draft_text"] = c.draft_text or ""
    return row


def _style_card_row(s) -> Dict[str, Any]:
    return {
        "id": str(s.id), "chapter_id": _s(s.chapter_id),
        "positive_profile": dict(s.positive_profile or {}),
        "negative_list": list(s.negative_list or []),
        "locked_keys": list(s.locked_keys or []),
        "paragraph_rhythm": s.paragraph_rhythm, "notes": s.notes,
    }


# ============================================================
# 装配
# ============================================================

async def load_snapshot(
    db: AsyncSession, book_id, domain: str, probe_uuids: Iterable[str] = ()
) -> BookSnapshot:
    """按 domain 加载相关切片（只读；probe_uuids 为跨书探针候选）。"""
    if domain not in DOMAINS:
        raise ValueError(f"未知 domain: {domain}")
    bid = str(book_id)
    snap = BookSnapshot(book_id=bid, domain=domain)

    book = await db.get(Book, book_id)
    if book is None:
        raise LookupError(f"book {book_id} 不存在")
    snap.book = {
        "worldview_settings": dict(book.worldview_settings or {}),
        "reader_mirror": dict(book.reader_mirror or {}),
        "texture_contracts": dict(book.texture_contracts or {}),
        "map_scale": dict(book.map_scale or {}) if book.map_scale else None,
        "genre": book.genre,
        "core_motifs_taboos": book.core_motifs_taboos,
        "style_cliche_exemptions": list(book.style_cliche_exemptions or []),
        # 系统陈词库 pattern 集（cliche_exemptions 校验用：防 AI 编造不存在的条目；
        # 不进 revision 哈希——种子库变化不是书籍数据变化）
        "cliche_patterns": sorted(await _load_cliche_patterns(db)),
    }

    if domain == "world":
        snap.entities = [_entity_row(e) for e in (await db.execute(
            select(WorldEntity).where(WorldEntity.book_id == bid).order_by(WorldEntity.name)
        )).scalars()]
        snap.locations = [_location_row(l) for l in (await db.execute(
            select(WorldLocation).where(WorldLocation.book_id == bid).order_by(WorldLocation.name)
        )).scalars()]
        snap.relations = [_relation_row(r) for r in (await db.execute(
            select(WorldRelation).where(WorldRelation.book_id == bid)
            .order_by(WorldRelation.created_at)
        )).scalars()]
        # 事件读侧排除 superseded（与 list_all_by_book 同律——链头才是当前真相）
        ev_rows = (await db.execute(
            select(WorldEvent).where(WorldEvent.book_id == bid)
            .order_by(WorldEvent.sequence_num)
        )).scalars().all()
        events = list(ev_rows)
        superseded = {e.supersedes for e in events if e.supersedes}
        snap.events = [_event_row(e) for e in events if e.id not in superseded]
        snap.canon_nodes = [_canon_row(n) for n in (await db.execute(
            select(CanonNode).where(CanonNode.book_id == bid).order_by(CanonNode.created_at)
        )).scalars()]
        snap.plot_ledgers = [_ledger_row(p) for p in (await db.execute(
            select(PlotLedger).where(PlotLedger.book_id == bid).order_by(PlotLedger.created_at)
        )).scalars()]
        snap.chapters = [_chapter_row(c, with_text=False) for c in (await db.execute(
            select(Chapter).where(Chapter.book_id == bid).order_by(Chapter.chapter_number)
        )).scalars()]
    elif domain == "outline":
        snap.chapters = [_chapter_row(c, with_text=False) for c in (await db.execute(
            select(Chapter).where(Chapter.book_id == bid).order_by(Chapter.chapter_number)
        )).scalars()]
    elif domain == "style":
        snap.style_cards = [_style_card_row(s) for s in (await db.execute(
            select(StyleCard).where(StyleCard.book_id == bid).order_by(StyleCard.created_at)
        )).scalars()]
        from backend.models import AuthorSample

        snap.samples = [
            {
                "id": str(s.id), "content": s.content, "scene_type": s.scene_type or "general",
                "era": s.era or "recent", "scope": s.scope or "book",
                "favorite": bool(s.favorite), "source": s.source or "manual",
            }
            for s in (await db.execute(
                select(AuthorSample).where(AuthorSample.book_id == bid)
                .order_by(AuthorSample.created_at)
            )).scalars()
        ]
        snap.chapters = [_chapter_row(c, with_text=True) for c in (await db.execute(
            select(Chapter).where(Chapter.book_id == bid).order_by(Chapter.chapter_number)
        )).scalars()]

    # 跨书探针（UUID 属于其他书的行 → cross_book_ref fatal 的确定性判据）
    probes = {str(u) for u in probe_uuids if _looks_uuid(str(u))}
    if probes:
        snap.foreign_uuids = await _probe_foreign_uuids(db, bid, probes)
    return snap


def _looks_uuid(value: str) -> bool:
    try:
        UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


# UUID 探针槽位：生成期（service）与 apply 期（applier）共用同一份口径，
# 保证 apply 重校验的跨书/悬空判定与提案生成时完全一致。
_PROBE_SLOTS = ("ref", "parent", "source", "target", "location", "chapter",
                "chapter_id", "ref_id", "event_ref", "resolved_in_chapter_id")


def collect_probe_uuids(ops: List[Dict[str, Any]]) -> List[str]:
    """从规范化操作列表抽取所有 UUID 形态的引用候选（跨书探针输入）。"""
    candidates: List[str] = []
    for op in ops:
        data = op.get("data") if isinstance(op.get("data"), dict) else {}
        for slot in _PROBE_SLOTS:
            value = op.get(slot) if slot == "ref" else data.get(slot)
            if isinstance(value, str) and value.strip():
                candidates.append(value.strip())
        participants = data.get("participants")
        if isinstance(participants, list):
            candidates.extend(p.strip() for p in participants if isinstance(p, str))
    return [c for c in candidates if _looks_uuid(c)]


async def _load_cliche_patterns(db: AsyncSession) -> List[str]:
    """SystemCliche 全库 pattern 集（cliche_exemptions 校验依据；加载失败回退空集）。"""
    try:
        from backend.models import SystemCliche

        rows = (await db.execute(select(SystemCliche.pattern))).scalars().all()
        return [str(p) for p in rows]
    except Exception:  # pragma: no cover - 防御：种子库不可用不炸快照
        return []


async def _probe_foreign_uuids(db: AsyncSession, book_id: str, uuids: Set[str]) -> Set[str]:
    """探针候选中落在其他书的 id（world/canon/ledger/style_card 四表足矣）。"""
    foreign: Set[str] = set()
    probes = list(uuids)
    for model, col in (
        (WorldEntity, WorldEntity.id), (WorldLocation, WorldLocation.id),
        (WorldRelation, WorldRelation.id), (WorldEvent, WorldEvent.id),
        (CanonNode, CanonNode.id), (PlotLedger, PlotLedger.id),
        (Chapter, Chapter.id), (StyleCard, StyleCard.id),
    ):
        rows = (await db.execute(
            select(col, model.book_id).where(col.in_(probes))
        )).all()
        for row_id, row_book in rows:
            if str(row_book) != book_id:
                foreign.add(str(row_id))
    return foreign


def build_prompt_snapshot(snap: BookSnapshot) -> Dict[str, Any]:
    """给 LLM 的受限结构化摘要（§5.1：private 双轨——只标存在不喂私内容）。"""
    if snap.domain == "world":
        return {
            "entities": [
                {
                    "id": e["id"], "name": e["name"], "type": e["entity_type"],
                    "aliases": e["aliases"], "group": e["group_name"],
                    "visibility": e["visibility"],
                    "props_keys": sorted(e["props"].keys()),
                }
                for e in snap.entities
            ],
            "locations": [
                {"id": l["id"], "name": l["name"], "kind": l["kind"],
                 "parent_id": l["parent_id"]}
                for l in snap.locations
            ],
            "relations": [
                {"id": r["id"], "source": r["source_entity_id"],
                 "target": r["target_entity_id"], "type": r["relation_type"],
                 "label": r["label"]} for r in snap.relations
            ],
            "events_recent": [
                {"id": e["id"], "type": e["event_type"], "time_start": e["time_start"],
                 "title": e["title"]} for e in snap.events[-30:]
            ],
            "canon_nodes": [
                {"id": n["id"], "label": n["label"], "type": n["type"],
                 "visibility": n["visibility"]} for n in snap.canon_nodes
            ],
            "plot_ledgers": [
                {"id": p["id"], "ledger_key": p["ledger_key"], "status": p["status"],
                 "content": p["content"][:60]} for p in snap.plot_ledgers
            ],
            "expectations": [
                {"id": x.get("id"), "type": x.get("type"),
                 "description": str(x.get("description", ""))[:60],
                 "status": x.get("status")} for x in snap.expectations()
            ],
            "worldview_keys": sorted(snap.book.get("worldview_settings", {}).keys()),
            "book_meta": {"genre": snap.book.get("genre"),
                          "core_motifs_taboos": snap.book.get("core_motifs_taboos")},
            "map_scale": snap.book.get("map_scale"),
            "chapters": [
                {"id": c["id"], "number": c["chapter_number"],
                 "narrative_time": c["narrative_time"]} for c in snap.chapters
            ],
        }
    if snap.domain == "outline":
        return {
            "chapters": [
                {"id": c["id"], "number": c["chapter_number"], "title": c["title"],
                 "outline_text": (c["outline_text"] or "")[:200]}
                for c in snap.chapters
            ],
        }
    # style：只给键名集与卡骨架（不含值超长文本），样本只给计数（不喂样本原文）
    return {
        "style_cards": snap.style_cards,
        "texture_contract_keys": sorted(snap.book.get("texture_contracts", {}).keys()),
        "cliche_exemptions": snap.book.get("style_cliche_exemptions", []),
        "author_sample_count": len(snap.samples),
        "chapters": [{"id": c["id"], "number": c["chapter_number"]} for c in snap.chapters],
    }
