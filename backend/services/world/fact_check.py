# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""可校验叙事事实层 MVP：确定性事实检查（只读 · 零 LLM · 零写入）。

设计稿 docs/next-phase/17-verifiable-narrative-facts-mvp.md。只回答一类问题：
依据已经确认的结构化事实，能否指出一个**必然成立**的冲突，并给出可回查证据。
未知是合法值——资料不足只计数（unknown_count），绝不判错；本模块不自动修复、
不读正文、不发明复活或物件业务规则。

与既有检查的分工（禁止平行实现同一检查）：
- 正式事实集 = WorldRepository.events.list_all_by_book——与 fold / 编年史 / RAG
  结构化召回同一入口，被修订（superseded）的旧代天然不在集内；生死语义沿用
  fold 的「出场即活、death 才死」（只有 payload.character_id 让 fold 翻死）。
  本模块不重算世界状态。
- reality_check.check_entity_claims 查的是**派生物**（知识视图 / 场景卡）对 fold
  真相的谎言；本模块查的是**正式事实集内部**的引用 / 先后 / 生死冲突。
- belief.py 的四值认知语义本版不碰（told/discover/witness/misbelieve 只核引用）。
- 候选池 world_event_candidates 与事件账本物理隔离：本模块只计数，不读内容。

稳定分类（kind；message 是作者可读中文，前端只认 kind 不解析 message）：
- dangling_reference / cross_book_reference：事件、关系、地点、先后约束引用了
  已不存在、或属于另一本书的人物 / 地点 / 事件；
- temporal_self_loop / temporal_cycle / temporal_time_conflict：先后约束自指、
  互相矛盾排不出顺序、与两端的明确数值时间冲突；
- action_after_death：已确认死亡之后的明确行动（移动 / 参战 / 即位）。

时序边（world_event_edges.before|after）与因果引用（world_events.causes）分管
不同语义，不得混用：本模块只核 causes 的引用是否存在，绝不拿 causes 推先后，
也不报 causes 成环。

写入口说明（2026-11-27，docs/next-phase/18-temporal-constraints-input.md）：先后约束
的列表 / 创建 / 删除与 time_precision 的录入已落在 routes/world.py（event-edges 三端点
+ 事件 Create/Update），写路径与本模块共用 temporal_edges 的方向规范化与成环辅助
（同一张图、同一个方向）。本模块仍只读：按数据层如实校验，不替作者修任何东西。

副作用：无（纯查询 + 纯函数；不改正文、不改世界资料、不写库）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    WorldEntity,
    WorldEvent,
    WorldEventCandidate,
    WorldEventEdge,
    WorldLocation,
    WorldRelation,
)
from backend.repositories.world_repository import WorldRepository

# 复用既有唯一权威（勿平行实现）：事件显示名回退链与「第N年M月D日」换算
from backend.services.world.implicit_graph import _display_title, _format_day
# 先后约束的唯一图语义：方向规范化 + 强连通分量（与 M1 写路径共用，禁止平行实现）
from backend.services.world.temporal_edges import (
    canonical_direction,
    cycle_components,
    strongly_connected_components,
)


# ============================================================
# 稳定分类与判据常量
# ============================================================

KIND_ACTION_AFTER_DEATH = "action_after_death"
KIND_TEMPORAL_TIME_CONFLICT = "temporal_time_conflict"
KIND_TEMPORAL_CYCLE = "temporal_cycle"
KIND_TEMPORAL_SELF_LOOP = "temporal_self_loop"
KIND_CROSS_BOOK_REFERENCE = "cross_book_reference"
KIND_DANGLING_REFERENCE = "dangling_reference"

FACT_CHECK_KINDS: Tuple[str, ...] = (
    KIND_ACTION_AFTER_DEATH,
    KIND_TEMPORAL_TIME_CONFLICT,
    KIND_TEMPORAL_CYCLE,
    KIND_TEMPORAL_SELF_LOOP,
    KIND_CROSS_BOOK_REFERENCE,
    KIND_DANGLING_REFERENCE,
)
FACT_CHECK_SEVERITY = "error"

# unknown 的原因（稳定键；响应只给计数 unknown_reasons，前端折成一句人话——
# 「信息不足只计数或折叠说明，不显示为错误」）
UNKNOWN_DEATH_WITHOUT_SUBJECT = "death_without_subject"      # 死亡记录没写明当事人
UNKNOWN_ACTION_TIME_UNKNOWN = "action_time_unknown"          # 行动或死亡的时间不详，核不了生死
UNKNOWN_AMBIGUOUS_MENTION = "ambiguous_mention"              # 记录提到了死者，但类型语义看不出是否在行动
UNKNOWN_EDGE_TIME_UNKNOWN = "edge_time_unknown"              # 先后约束两端的时间不详，核不了先后
UNKNOWN_EDGE_KIND_UNKNOWN = "edge_kind_unknown"              # 先后约束的类型无法识别
UNKNOWN_UNPARSABLE_REFERENCE = "unparsable_reference"        # 引用值无法识别（空串 / 自由文本）

# 引用对象类型
_REF_ENTITY = "entity"
_REF_LOCATION = "location"
_REF_EVENT = "event"
_REF_ANY = "any"

# 事件 payload 的引用键——只登记既有消费方已定义语义的键（fold /
# setting_chat validator / belief.py / 前端 eventAssociations 同一套）。
# custom 等自由结构的 payload 不扫：键名语义不明，判不出「确定错误」。
_PAYLOAD_REFS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "birth": (
        ("character_id", _REF_ENTITY),
        ("parent_ids", _REF_ENTITY),
        ("location_id", _REF_LOCATION),
    ),
    "death": (("character_id", _REF_ENTITY),),
    "move": (
        ("character_ids", _REF_ENTITY),
        ("from_location_id", _REF_LOCATION),
        ("to_location_id", _REF_LOCATION),
    ),
    "battle": (("character_ids", _REF_ENTITY),),
    "coronation": (("character_ids", _REF_ENTITY),),
    "territory_change": (("faction_id", _REF_ENTITY),),
    "alliance": (("faction_id", _REF_ENTITY),),
    "war_declare": (("faction_id", _REF_ENTITY),),
    "found": (("target_id", _REF_ANY),),
    "destroy": (("target_id", _REF_ANY),),
    "told": (("subject", _REF_ENTITY), ("object_event", _REF_EVENT)),
    "discover": (("subject", _REF_ENTITY), ("evidence_of", _REF_EVENT)),
    "witness": (("subject", _REF_ENTITY), ("object_event", _REF_EVENT)),
    "misbelieve": (("subject", _REF_ENTITY),),
}

# 「明确行动」判据（只认 fold / setting_chat 契约里写了用途的人物键）：
# - move：payload.character_ids 是 fold 改写位置的对象；participant_ids 在批量
#   导入与对话采纳两条写路径上即移动者本人——并集都算明确；
# - battle / coronation：payload.character_ids（setting_chat 契约「与 battle 同吃
#   character_ids」，coronation 的即位者 = 角色）。
# participant_ids 出现在 battle / coronation / custom 等类型上时语义不明（可以是
# 观礼者、被提及者），出现死者也只计 unknown，不制造警报。
_ACTION_VERBS: Dict[str, str] = {
    "move": "仍在移动",
    "battle": "仍在参战",
    "coronation": "仍在即位",
}

# 叙事时间精度：None（存量默认）/ exact / interval 有数值时间可对账；
# unknown 及一切未知取值 = 不伪造日期 → 只计数。
_DECIDABLE_PRECISIONS = (None, "", "exact", "interval")

_IN_CHUNK = 500  # IN 列表分片（SQLite 变量数上限 999，留余量）

# 引用字段 → （作者语言名词, 量词）
_REF_NOUNS: Dict[str, Tuple[str, str]] = {
    "location_id": ("发生地", "处"),
    "participant_ids": ("人物", "位"),
    "faction_ids": ("势力", "个"),
    "causes": ("起因事件", "条"),
    "supersedes": ("被修订的原记录", "条"),
    "payload.character_id": ("当事人", "位"),
    "payload.character_ids": ("当事人", "位"),
    "payload.parent_ids": ("父母", "位"),
    "payload.location_id": ("出生地", "处"),
    "payload.from_location_id": ("出发地", "处"),
    "payload.to_location_id": ("目的地", "处"),
    "payload.faction_id": ("势力", "个"),
    "payload.target_id": ("对象", "项"),
    "payload.subject": ("当事人", "位"),
    "payload.object_event": ("所涉事件", "条"),
    "payload.evidence_of": ("所涉事件", "条"),
    "source_entity_id": ("一端人物", "位"),
    "target_entity_id": ("另一端人物", "位"),
    "event_ref": ("关联事件", "条"),
    "parent_id": ("上级地点", "处"),
}
_REF_NOUNS_BY_EVENT: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("birth", "payload.character_id"): ("出生的人物", "位"),
    ("death", "payload.character_id"): ("去世的人物", "位"),
    ("move", "payload.character_ids"): ("移动的人物", "位"),
    ("battle", "payload.character_ids"): ("参战的人物", "位"),
    ("coronation", "payload.character_ids"): ("即位的人物", "位"),
}

_FOREIGN_TABLES = {
    _REF_ENTITY: (WorldEntity, WorldEntity.id, WorldEntity.book_id),
    _REF_LOCATION: (WorldLocation, WorldLocation.id, WorldLocation.book_id),
    _REF_EVENT: (WorldEvent, WorldEvent.id, WorldEvent.book_id),
}


# ============================================================
# 小工具
# ============================================================

def _canon_id(value: Any) -> Optional[str]:
    """引用值 → 标准带连字符 UUID 字符串；解析不了（空串 / 自由文本 / 非法）= None。

    与读侧同口径：hex32 存量引用按 uuid.UUID 归一后再匹配（数据库卫生批
    「事件 id 引用格式归一」的读侧延续）。
    """
    if isinstance(value, uuid.UUID):
        return str(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return str(uuid.UUID(text))
    except ValueError:
        return None


def _canon_list(value: Any) -> List[str]:
    """列表 / 单值 → 归一 id 列表（去重保序；解析不了的不进列表，由调用方计 unknown）。"""
    items = list(value) if isinstance(value, (list, tuple)) else ([] if value is None else [value])
    return [rid for rid in dict.fromkeys(_canon_id(item) for item in items) if rid]


def _unparsable_count(values: Sequence[Any]) -> int:
    return sum(1 for item in values if _canon_id(item) is None)


def _decidable_time(ev: Any) -> Optional[Tuple[int, int]]:
    """有明确数值时间才返回 (time_start, time_end)；精度 unknown / 缺失 / 区间倒挂 = None。"""
    if getattr(ev, "time_precision", None) not in _DECIDABLE_PRECISIONS:
        return None
    start, end = getattr(ev, "time_start", None), getattr(ev, "time_end", None)
    for value in (start, end):
        if isinstance(value, bool) or not isinstance(value, int):
            return None
    if end < start:
        return None
    return start, end


def _chunks(items: Sequence[str]) -> Iterable[Sequence[str]]:
    for index in range(0, len(items), _IN_CHUNK):
        yield items[index:index + _IN_CHUNK]


def _field_noun(event_type: str, field_name: str) -> Tuple[str, str]:
    return (
        _REF_NOUNS_BY_EVENT.get((event_type, field_name))
        or _REF_NOUNS.get(field_name)
        or ("记录", "项")
    )


# 强连通分量实现已抽到 temporal_edges（M1 写路径的成环预检共用同一份）；
# 保留本名供既有调用与对拍引用。
_strongly_connected_components = strongly_connected_components


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# ============================================================
# 输入快照（§4：scope / 修订状态 / 稳定 ID / 数值时间与精度 / 时序边 / 出处）
# ============================================================

@dataclass(frozen=True)
class _RefSlot:
    """一处引用槽位：某条记录的某个字段引用了若干对象。"""

    source_type: str          # event | relation | location
    source_id: str
    source_label: str
    event_type: str
    field: str
    kinds: Tuple[str, ...]    # 可接受的引用对象类型
    values: Tuple[Any, ...]
    related_event_ids: Tuple[str, ...] = ()


@dataclass
class FactSnapshot:
    """一次事实检查的全部只读输入（loader 组装；纯函数消费，测试可直接构造）。"""

    book_id: str
    events: List[Any]                                   # 正式事实集（链头，superseded 已排除），sequence_num 升序
    entities_by_id: Dict[str, Any]
    locations_by_id: Dict[str, Any]
    relations: List[Any]
    edges: List[Any]                                    # 与本书相关的先后约束（登记在本书名下，或任一端是本书事件）
    all_event_ids: Set[str]                             # 本书全部事件（含 superseded）——判约束端点是否存在
    excluded: Dict[str, int]
    foreign: Dict[str, Dict[str, str]] = field(default_factory=dict)   # 本书解析不到的引用 → 全库归属 {id: {kind, book_id}}


def _iter_reference_slots(snapshot: FactSnapshot) -> Iterable[_RefSlot]:
    """枚举全部引用槽位（引用检查与「查别的书的归属」共用同一份清单）。"""
    for ev in snapshot.events:
        eid = str(ev.id)
        event_type = str(getattr(ev, "event_type", "") or "")
        common = dict(
            source_type="event",
            source_id=eid,
            source_label=_display_title(ev),
            event_type=event_type,
            related_event_ids=(eid,),
        )
        if getattr(ev, "location_id", None):
            yield _RefSlot(**common, field="location_id", kinds=(_REF_LOCATION,), values=(ev.location_id,))
        for name, kinds in (
            ("participant_ids", (_REF_ENTITY,)),
            ("faction_ids", (_REF_ENTITY,)),
            ("causes", (_REF_EVENT,)),
        ):
            values = getattr(ev, name, None)
            if isinstance(values, (list, tuple)) and values:
                yield _RefSlot(**common, field=name, kinds=kinds, values=tuple(values))
        if getattr(ev, "supersedes", None):
            yield _RefSlot(**common, field="supersedes", kinds=(_REF_EVENT,), values=(ev.supersedes,))
        payload = getattr(ev, "payload", None)
        if isinstance(payload, dict):
            for key, kind in _PAYLOAD_REFS.get(event_type, ()):
                raw = payload.get(key)
                if raw is None or raw == "" or raw == []:
                    continue
                values = tuple(raw) if isinstance(raw, (list, tuple)) else (raw,)
                kinds = (_REF_ENTITY, _REF_LOCATION) if kind == _REF_ANY else (kind,)
                yield _RefSlot(**common, field=f"payload.{key}", kinds=kinds, values=values)

    for rel in snapshot.relations:
        common = dict(
            source_type="relation",
            source_id=str(rel.id),
            source_label=str(getattr(rel, "label", "") or "").strip(),
            event_type="",
        )
        for name in ("source_entity_id", "target_entity_id"):
            yield _RefSlot(**common, field=name, kinds=(_REF_ENTITY,), values=(getattr(rel, name),))
        if getattr(rel, "event_ref", None):
            yield _RefSlot(**common, field="event_ref", kinds=(_REF_EVENT,), values=(rel.event_ref,))

    for loc in snapshot.locations_by_id.values():
        if getattr(loc, "parent_id", None):
            yield _RefSlot(
                source_type="location",
                source_id=str(loc.id),
                source_label=str(getattr(loc, "name", "") or ""),
                event_type="",
                field="parent_id",
                kinds=(_REF_LOCATION,),
                values=(loc.parent_id,),
            )


def _classify(snapshot: FactSnapshot, ref_id: str, kinds: Sequence[str]) -> str:
    """引用归属：ok（本书且类型相符）/ foreign（存在于别的书）/ missing（全库都没有）。"""
    pools = {
        _REF_ENTITY: snapshot.entities_by_id,
        _REF_LOCATION: snapshot.locations_by_id,
        _REF_EVENT: snapshot.all_event_ids,
    }
    if any(ref_id in pools[kind] for kind in kinds):
        return "ok"
    owner = snapshot.foreign.get(ref_id)
    if owner and owner.get("book_id") != snapshot.book_id:
        return "foreign"
    return "missing"


def _unresolved_reference_ids(snapshot: FactSnapshot) -> Dict[str, List[str]]:
    """本书内解析不到的引用 id，按对象类型分组（供跨书归属查询；与检查同走一份槽位清单）。"""
    out: Dict[str, Set[str]] = {}
    for slot in _iter_reference_slots(snapshot):
        for ref_id in _canon_list(list(slot.values)):
            if _classify(snapshot, ref_id, slot.kinds) != "ok":
                for kind in slot.kinds:
                    out.setdefault(kind, set()).add(ref_id)
    endpoint_ids = set()
    for edge in snapshot.edges:
        for name in ("subject_event_id", "object_event_id"):
            ref_id = _canon_id(getattr(edge, name, None))
            if ref_id and ref_id not in snapshot.all_event_ids:
                endpoint_ids.add(ref_id)
    if endpoint_ids:
        out.setdefault(_REF_EVENT, set()).update(endpoint_ids)
    return {kind: sorted(ids) for kind, ids in out.items()}


# ============================================================
# Loader（只读）
# ============================================================

async def _load_edges(db: AsyncSession, book_id: str, event_ids: Sequence[str]) -> List[Any]:
    """与本书相关的先后约束：登记在本书名下，或任一端是本书事件（串书登记也能抓到）。"""
    conditions = [WorldEventEdge.book_id == book_id]
    for chunk in _chunks(event_ids):
        conditions.append(WorldEventEdge.subject_event_id.in_(list(chunk)))
        conditions.append(WorldEventEdge.object_event_id.in_(list(chunk)))
    rows = (await db.execute(select(WorldEventEdge).where(or_(*conditions)))).scalars().all()
    return sorted(rows, key=lambda edge: str(edge.id))


async def _lookup_foreign(
    db: AsyncSession, book_id: str, ids_by_kind: Dict[str, List[str]]
) -> Dict[str, Dict[str, str]]:
    """本书解析不到的引用 → 全库归属。只取 id 与所属书（不取名字：别书内容不进本书响应）。"""
    out: Dict[str, Dict[str, str]] = {}
    for kind, (_, id_column, book_column) in _FOREIGN_TABLES.items():
        ids = sorted(set(ids_by_kind.get(kind) or ()))
        for chunk in _chunks(ids):
            rows = (await db.execute(select(id_column, book_column).where(id_column.in_(list(chunk))))).all()
            for ref_id, owner in rows:
                key = str(ref_id)
                if str(owner) != book_id and key not in out:
                    out[key] = {"kind": kind, "book_id": str(owner)}
    return out


async def load_fact_snapshot(db: AsyncSession, book_id: str) -> FactSnapshot:
    """组装一次事实检查的只读输入（书级隔离：全部查询以 book_id 或本书 id 为界）。"""
    bid = _canon_id(book_id) or str(book_id)
    repo = WorldRepository(db)
    # 正式事实集：与 fold / 编年史同一入口（superseded 旧代已被读侧过滤）
    trusted = await repo.events.list_all_by_book(bid)
    rows = (await db.execute(
        select(WorldEvent.id, WorldEvent.supersedes).where(WorldEvent.book_id == bid)
    )).all()
    superseded = {str(row.supersedes) for row in rows if row.supersedes}
    all_event_ids = {str(row.id) for row in rows}
    locations = await repo.locations.list_by_book(bid)
    entities = await repo.entities.list_by_book(bid)
    relations = await repo.relations.list_by_book(bid)
    edges = await _load_edges(db, bid, sorted(all_event_ids))
    # 候选池与账本物理隔离：pending / rejected 不进正式事实集，这里只计数
    candidates = (await db.execute(
        select(func.count(WorldEventCandidate.id)).where(
            WorldEventCandidate.book_id == bid,
            WorldEventCandidate.status.in_(("pending", "rejected")),
        )
    )).scalar()
    snapshot = FactSnapshot(
        book_id=bid,
        events=trusted,
        entities_by_id={str(ent.id): ent for ent in entities},
        locations_by_id={str(loc.id): loc for loc in locations},
        relations=relations,
        edges=edges,
        all_event_ids=all_event_ids,
        excluded={
            "superseded_events": sum(1 for row in rows if str(row.id) in superseded),
            "candidates": _safe_int(candidates),
        },
    )
    snapshot.foreign = await _lookup_foreign(db, bid, _unresolved_reference_ids(snapshot))
    return snapshot


# ============================================================
# 纯函数检查（同输入同输出）
# ============================================================

class _Checker:
    def __init__(self, snapshot: FactSnapshot):
        self.snapshot = snapshot
        self.events_by_id = {str(ev.id): ev for ev in snapshot.events}
        self.checked = 0
        self.unknown = 0
        self.unknown_reasons: Dict[str, int] = {}
        self.edges_excluded = 0
        self.findings: List[Dict[str, Any]] = []
        self.cited: Set[str] = set()

    def _unknown(self, reason: str, count: int = 1) -> None:
        """记一笔「资料不足、本版不下结论」（不是错误）。"""
        if count <= 0:
            return
        self.unknown += count
        self.unknown_reasons[reason] = self.unknown_reasons.get(reason, 0) + count

    # ---- 输出 ----
    def _add(
        self,
        kind: str,
        message: str,
        *,
        event_ids: Sequence[Any] = (),
        entity_ids: Sequence[Any] = (),
        location_ids: Sequence[Any] = (),
        evidence: Optional[Dict[str, Any]] = None,
    ) -> None:
        eids = list(dict.fromkeys(str(item) for item in event_ids))
        self.cited.update(eid for eid in eids if eid in self.events_by_id)
        # 定位：牵涉事件的在场人物与发生地（只收本书现存对象——别书 / 悬空 id 不进定位列）
        related_entities: List[str] = []
        related_locations: List[str] = []
        for eid in eids:
            ev = self.events_by_id.get(eid)
            if ev is None:
                continue
            payload = getattr(ev, "payload", None) or {}
            mentioned = (
                _canon_list(getattr(ev, "participant_ids", None))
                + _canon_list(payload.get("character_id"))
                + _canon_list(payload.get("character_ids"))
            )
            for cid in mentioned:
                if cid in self.snapshot.entities_by_id and cid not in related_entities:
                    related_entities.append(cid)
            location = _canon_id(getattr(ev, "location_id", None))
            if location in self.snapshot.locations_by_id and location not in related_locations:
                related_locations.append(location)
        self.findings.append({
            "kind": kind,
            "severity": FACT_CHECK_SEVERITY,
            "message": message,
            "event_ids": eids,
            "entity_ids": list(dict.fromkeys([str(item) for item in entity_ids] + related_entities)),
            "location_ids": list(dict.fromkeys([str(item) for item in location_ids] + related_locations)),
            "evidence": dict(evidence or {}),
        })

    def _sort_key(self, finding: Dict[str, Any]) -> Tuple[Any, ...]:
        stamps = [
            (self.events_by_id[eid].time_start, self.events_by_id[eid].sequence_num)
            for eid in finding["event_ids"]
            if eid in self.events_by_id
        ]
        when = min(stamps) if stamps else (1 << 62, 1 << 62)   # 无事件定位的排最后
        evidence = finding["evidence"]
        return (
            when[0],
            when[1],
            FACT_CHECK_KINDS.index(finding["kind"]),
            str(evidence.get("source_id") or ""),
            str(evidence.get("field") or ""),
        )

    @staticmethod
    def _event_ref(ev: Any) -> Dict[str, Any]:
        return {
            "id": str(ev.id),
            "title": _display_title(ev),
            "event_type": str(getattr(ev, "event_type", "") or ""),
            "time_start": _safe_int(getattr(ev, "time_start", 0)),
            "time_end": _safe_int(getattr(ev, "time_end", 0)),
            "time_precision": getattr(ev, "time_precision", None),
            "chapter_ref": getattr(ev, "chapter_ref", None),
        }

    def result(self) -> Dict[str, Any]:
        findings = sorted(self.findings, key=self._sort_key)
        cited = sorted(
            self.cited,
            key=lambda eid: (
                self.events_by_id[eid].time_start,
                self.events_by_id[eid].sequence_num,
                eid,
            ),
        )
        return {
            "book_id": self.snapshot.book_id,
            "checked": self.checked,
            "findings": findings,
            "unknown_count": self.unknown,
            "unknown_reasons": dict(sorted(self.unknown_reasons.items(), key=lambda item: (-item[1], item[0]))),
            "excluded": {
                "superseded_events": int(self.snapshot.excluded.get("superseded_events", 0)),
                "candidates": int(self.snapshot.excluded.get("candidates", 0)),
                "edges_on_superseded": self.edges_excluded,
            },
            "scope": {
                "events": len(self.snapshot.events),
                "entities": len(self.snapshot.entities_by_id),
                "locations": len(self.snapshot.locations_by_id),
                "relations": len(self.snapshot.relations),
                "edges": len(self.snapshot.edges),
            },
            "events": [self._event_ref(self.events_by_id[eid]) for eid in cited],
        }

    # ---- A. 引用与书级隔离 ----
    def check_references(self) -> None:
        for slot in _iter_reference_slots(self.snapshot):
            self._unknown(UNKNOWN_UNPARSABLE_REFERENCE, _unparsable_count(slot.values))   # 解析不了的引用值：资料不全，不判
            parsed = _canon_list(list(slot.values))
            if not parsed:
                continue
            self.checked += 1
            states = {rid: _classify(self.snapshot, rid, slot.kinds) for rid in parsed}
            noun, unit = _field_noun(slot.event_type, slot.field)
            for kind, state, tail in (
                (KIND_DANGLING_REFERENCE, "missing", "已不存在"),
                (KIND_CROSS_BOOK_REFERENCE, "foreign", "属于另一本书"),
            ):
                ids = [rid for rid in parsed if states[rid] == state]
                if not ids:
                    continue
                target = noun if len(ids) == 1 else f"{noun}中有 {len(ids)} {unit}"
                if slot.source_type == "relation":
                    message = f"关系「{slot.source_label}」的{target}{tail}"
                elif slot.source_type == "location":
                    message = f"地点「{slot.source_label}」的{target}{tail}"
                else:
                    message = f"「{slot.source_label}」引用的{target}{tail}"
                evidence: Dict[str, Any] = {
                    "source_type": slot.source_type,
                    "source_id": slot.source_id,
                    "source_label": slot.source_label,
                    "field": slot.field,
                    "target_kinds": list(slot.kinds),
                }
                if state == "missing":
                    evidence["missing_ids"] = ids
                else:
                    evidence["foreign_ids"] = [{"id": rid, **self.snapshot.foreign[rid]} for rid in ids]
                self._add(kind, message, event_ids=slot.related_event_ids, evidence=evidence)

    # ---- B. 时序约束（world_event_edges；causes 不参与定序）----
    def check_temporal_edges(self) -> None:
        trusted = self.events_by_id
        adjacency: Dict[str, List[str]] = {}
        ordering_edges: List[Tuple[Any, str, str]] = []
        for edge in self.snapshot.edges:
            subject = _canon_id(getattr(edge, "subject_event_id", None))
            obj = _canon_id(getattr(edge, "object_event_id", None))
            kind = str(getattr(edge, "kind", "") or "").strip().lower()
            evidence: Dict[str, Any] = {"edge_id": str(edge.id), "kind": kind}
            if subject is None or obj is None:
                self._unknown(UNKNOWN_UNPARSABLE_REFERENCE)
                continue
            evidence.update(subject_event_id=subject, object_event_id=obj)
            located = [ref_id for ref_id in (subject, obj) if ref_id in self.snapshot.all_event_ids]
            # 端点必须存在且属于本书（外键保证「存在」，串书引用只能靠这里抓）
            bad = [
                (name, ref_id)
                for name, ref_id in (("subject_event_id", subject), ("object_event_id", obj))
                if ref_id not in self.snapshot.all_event_ids
            ]
            if bad:
                self.checked += 1
                for name, ref_id in bad:
                    owner = self.snapshot.foreign.get(ref_id)
                    if owner:
                        message = "一条先后约束指向了另一本书里的事件"
                        detail = {"foreign_ids": [{"id": ref_id, **owner}]}
                        finding_kind = KIND_CROSS_BOOK_REFERENCE
                    else:
                        message = "一条先后约束指向的事件已不存在"
                        detail = {"missing_ids": [ref_id]}
                        finding_kind = KIND_DANGLING_REFERENCE
                    self._add(
                        finding_kind,
                        message,
                        event_ids=located,
                        evidence={**evidence, "source_type": "edge", "source_id": str(edge.id), "field": name, **detail},
                    )
                continue
            edge_book = _canon_id(getattr(edge, "book_id", None)) or ""
            if edge_book != self.snapshot.book_id:
                self.checked += 1
                self._add(
                    KIND_CROSS_BOOK_REFERENCE,
                    "一条先后约束登记在另一本书名下，却排的是这本书里的事件",
                    event_ids=[subject, obj],
                    evidence={
                        **evidence,
                        "source_type": "edge",
                        "source_id": str(edge.id),
                        "field": "book_id",
                        "foreign_book_id": edge_book,
                    },
                )
                continue
            # 可信集排除必须先于自指 / 成环 / 时间对账：旧事件的自指同样不参与，
            # 且 trusted 只含链头，不能在这里提前索引旧事件导致 500。
            if subject not in trusted or obj not in trusted:
                self.edges_excluded += 1
                continue
            if subject == obj:
                self.checked += 1
                title = _display_title(trusted[subject])
                position = {"before": "之前", "after": "之后"}.get(kind)
                message = (
                    f"「{title}」被要求发生在自己{position}，这不成立"
                    if position
                    else f"一条先后约束把「{title}」和它自己排了先后，这不成立"
                )
                self._add(
                    KIND_TEMPORAL_SELF_LOOP,
                    message,
                    event_ids=[subject],
                    evidence={**evidence, "source_type": "edge", "source_id": str(edge.id)},
                )
                continue
            if kind not in ("before", "after"):
                self._unknown(UNKNOWN_EDGE_KIND_UNKNOWN)   # 约束类型不明：不猜
                continue
            self.checked += 1   # 先后关系本身（成环检测的输入）
            # 方向换算只此一处（temporal_edges.canonical_direction）：before → subject→object，
            # after → object→subject；与 M1 写路径的落库规范化、成环预检同一张图。
            src, dst = canonical_direction(subject, obj, kind)
            adjacency.setdefault(src, []).append(dst)
            ordering_edges.append((edge, src, dst))
            # 两端都有明确数值时间才对账
            subject_time, object_time = _decidable_time(trusted[subject]), _decidable_time(trusted[obj])
            if subject_time is None or object_time is None:
                self._unknown(UNKNOWN_EDGE_TIME_UNKNOWN)
                continue
            self.checked += 1
            subject_title, object_title = _display_title(trusted[subject]), _display_title(trusted[obj])
            conflict = ""
            if kind == "before" and subject_time[0] > object_time[1]:
                conflict = (
                    f"「{subject_title}」被标在「{object_title}」之前，"
                    f"但「{subject_title}」开始于 {_format_day(subject_time[0])}，"
                    f"晚于「{object_title}」结束的 {_format_day(object_time[1])}"
                )
            elif kind == "after" and subject_time[1] < object_time[0]:
                conflict = (
                    f"「{subject_title}」被标在「{object_title}」之后，"
                    f"但「{subject_title}」结束于 {_format_day(subject_time[1])}，"
                    f"早于「{object_title}」开始的 {_format_day(object_time[0])}"
                )
            if conflict:
                self._add(
                    KIND_TEMPORAL_TIME_CONFLICT,
                    conflict,
                    event_ids=[subject, obj],
                    evidence={
                        **evidence,
                        "source_type": "edge",
                        "source_id": str(edge.id),
                        "subject_time": list(subject_time),
                        "object_time": list(object_time),
                    },
                )

        # 互相矛盾排不出顺序 = 有向环（强连通分量 ≥ 2；自指已单独报告）
        for component in cycle_components(adjacency):
            members = set(component)
            ordered = sorted(
                component,
                key=lambda eid: (trusted[eid].time_start, trusted[eid].sequence_num, eid),
            )
            titles = "、".join(_display_title(trusted[eid]) for eid in ordered)
            self._add(
                KIND_TEMPORAL_CYCLE,
                f"这 {len(ordered)} 条事件的先后要求互相矛盾，排不出一致的顺序：{titles}",
                event_ids=ordered,
                evidence={
                    "source_type": "edge",
                    "edge_ids": sorted(
                        str(edge.id) for edge, src, dst in ordering_edges if src in members and dst in members
                    ),
                    "size": len(ordered),
                },
            )

    # ---- C. 生死与后续行动（fold 语义：出场即活，death 才死）----
    def check_life_and_actions(self) -> None:
        deaths: Dict[str, List[Any]] = {}
        for ev in self.snapshot.events:
            if str(getattr(ev, "event_type", "") or "") != "death":
                continue
            cid = _canon_id((getattr(ev, "payload", None) or {}).get("character_id"))
            if cid is None:
                self._unknown(UNKNOWN_DEATH_WITHOUT_SUBJECT)   # 死亡记录没写明当事人（fold 同样不生效）：不判
                continue
            deaths.setdefault(cid, []).append(ev)
        if not deaths:
            return   # 没有已确认死亡：没有生死可核，行动事件不计 unknown
        first_death = {
            cid: min(evs, key=lambda ev: (ev.time_start, ev.sequence_num))
            for cid, evs in deaths.items()
        }
        for ev in self.snapshot.events:
            event_type = str(getattr(ev, "event_type", "") or "")
            if event_type == "death":
                continue
            payload = getattr(ev, "payload", None) or {}
            single = _canon_list(payload.get("character_id"))
            multiple = _canon_list(payload.get("character_ids"))
            participants = _canon_list(getattr(ev, "participant_ids", None))
            payload_ids = [cid for cid in dict.fromkeys(single + multiple)]
            explicit: Optional[List[str]] = None
            if event_type in _ACTION_VERBS:
                explicit = [cid for cid in dict.fromkeys(payload_ids + (participants if event_type == "move" else []))]
            mentioned = [cid for cid in dict.fromkeys(participants + payload_ids)]
            # 类型语义不明的「出现死者」：只计数，不制造警报
            if any(cid in deaths and (explicit is None or cid not in explicit) for cid in mentioned):
                self._unknown(UNKNOWN_AMBIGUOUS_MENTION)
            if not explicit:
                continue
            for cid in explicit:
                death = first_death.get(cid)
                if death is None:
                    continue
                action_time, death_time = _decidable_time(ev), _decidable_time(death)
                if action_time is None or death_time is None:
                    self._unknown(UNKNOWN_ACTION_TIME_UNKNOWN)
                    continue
                self.checked += 1
                # 「之后」取保守口径：行动开始晚于死亡记录的结束时刻才算确定
                if action_time[0] > death_time[1]:
                    entity = self.snapshot.entities_by_id.get(cid)
                    if entity is None:
                        name = "一位已删除档案的人物"
                    else:
                        name = str(getattr(entity, "name", "") or "").strip() or "一位未命名的人物"
                    origin = (
                        "payload.character_id" if cid in single
                        else "payload.character_ids" if cid in multiple
                        else "participant_ids"
                    )
                    self._add(
                        KIND_ACTION_AFTER_DEATH,
                        f"「{name}」已在 {_format_day(death_time[0])} 死亡（{_display_title(death)}），"
                        f"但 {_format_day(action_time[0])} 的「{_display_title(ev)}」里{name}{_ACTION_VERBS[event_type]}",
                        event_ids=[str(death.id), str(ev.id)],
                        entity_ids=[cid],
                        evidence={
                            "source_type": "event",
                            "source_id": str(ev.id),
                            "field": origin,
                            "entity_id": cid,
                            "entity_name": name,
                            "death_event_id": str(death.id),
                            "death_time": list(death_time),
                            "action_event_id": str(ev.id),
                            "action_type": event_type,
                            "action_time": list(action_time),
                        },
                    )


def check_facts(snapshot: FactSnapshot) -> Dict[str, Any]:
    """纯函数：快照 → 结构化 findings（checked / findings / unknown_count / unknown_reasons /
    excluded / scope / events）。

    checked = 已能下结论的核对项数；unknown_count = 资料不足、本版不下结论的项数
    （不是错误），unknown_reasons 按原因计数（稳定键，前端折成一句折叠说明）。
    同输入同输出，零时钟零随机。
    """
    checker = _Checker(snapshot)
    checker.check_references()
    checker.check_temporal_edges()
    checker.check_life_and_actions()
    return checker.result()


async def run_fact_check(db: AsyncSession, book_id: str) -> Dict[str, Any]:
    """事实检查唯一入口：组装只读快照 → 确定性校验。空世界正常返回全零报告。"""
    return check_facts(await load_fact_snapshot(db, book_id))
