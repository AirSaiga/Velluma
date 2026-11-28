# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：generic diff items + 世界状态 before/after 预览（§7.1）。

- 每条操作 → PreviewItem{before, after, fields[FieldDiff added|removed|changed]}；
  diff 只基于 validator 的执行意图（同一事实源，不重算业务逻辑）。
- 世界状态影响：内存模拟器执行**有效** world 域操作（不写库），前后各跑
  compute_world_state_from_events 纯函数（服务端权威实现），输出状态差。
  private 实体的 diff 只显示名字级变化（双轨纪律）。
"""
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from backend.repositories.world_repository import compute_world_state_from_events
from backend.services.setting_chat.context_snapshot import BookSnapshot
from backend.services.setting_chat.schemas import FieldDiff, PreviewItem, WorldImpact
from backend.services.setting_chat.validator import EvalResult, OpEval

_LABELS = {
    "name": "名字", "entity_type": "类型", "aliases": "别名", "importance": "重要度",
    "visibility": "可见性", "intro": "简介", "tags": "标签", "group_name": "分组",
    "props": "档案", "canvas_x": "画布X", "canvas_y": "画布Y",
    "field_layers": "字段分层", "kind": "类别", "parent": "父级", "parent_id": "父级",
    "coord_x": "坐标X", "coord_y": "坐标Y", "geometry": "几何", "relation_type": "关系类型",
    "label": "标签", "affinity": "好感度", "note": "备注", "static": "恒常关系",
    "event_type": "事件类型", "time": "时刻", "time_start": "起始时刻", "time_end": "结束时刻",
    "participants": "参与者", "location": "地点", "title": "标题", "payload": "载荷",
    "canon_text": "里·真相", "public_text": "表·读者所见", "reveal_plan": "揭示计划",
    "expected_reveal_chapter": "预计揭示章", "type": "类型", "content": "内容",
    "status": "状态", "ledger_key": "账本键", "hook_id": "钩子号",
    "entry_type": "条目类型", "created_at_chapter": "埋设章", "chapter": "章节",
    "outline_text": "章大纲", "spine": "章脉络", "positive_profile": "正面画像",
    "negative_list": "负面清单", "paragraph_rhythm": "段落节奏", "notes": "备注",
    "genre": "类型标签", "core_motifs_taboos": "母题与禁忌", "exemptions": "豁免清单",
    "refs": "标定锚", "detour_factor": "绕行系数", "modes": "交通模式",
    "description": "描述", "current_tension": "当前张力",
    "expected_payoff_chapter": "预计回收章", "author_override": "作者覆盖",
}


def _label(path: str) -> str:
    return _LABELS.get(path.split(".")[0], path)


def _diff_fields(before: Optional[dict], after: Optional[dict], keys) -> List[FieldDiff]:
    diffs: List[FieldDiff] = []
    for key in keys:
        b = before.get(key) if before else None
        a = after.get(key) if after else None
        if b == a:
            continue
        kind = "added" if b is None and a is not None else (
            "removed" if b is not None and a is None else "changed"
        )
        diffs.append(FieldDiff(path=key, label=_label(key), before=b, after=a, kind=kind))
    return diffs


# ============================================================
# 逐 target 的 before/after 计算
# ============================================================

def _entity_after(row: Optional[dict], fields: dict) -> dict:
    base = dict(row) if row else {}
    base.update(fields)
    if row is None:
        base.setdefault("importance", 1)
        base.setdefault("visibility", "public")
    return base


def _preview_one(ev: OpEval, snapshot: BookSnapshot) -> PreviewItem:
    intent, data = ev.intent, ev.data
    target, action = ev.target, ev.action
    before: Optional[dict] = None
    after: Optional[dict] = None
    keys = set()

    if target == "world_entity":
        if action == "create":
            after = _entity_after(None, intent.get("fields", {}))
            keys = set(intent.get("fields", {}))
        elif action == "update":
            row = snapshot.entity_by_id(intent.get("entity_id", ""))
            before = dict(row) if row else None
            after = _entity_after(row, intent.get("fields", {}))
            keys = set(intent.get("fields", {})) - {"parent"}
        else:
            row = snapshot.entity_by_id(intent.get("entity_id", ""))
            before = dict(row) if row else None
            keys = set(before or {})
    elif target == "world_location":
        if action == "create":
            after = {"name": None, "kind": "point", **{k: v for k, v in intent.get("fields", {}).items()},
                     "parent_id": intent.get("parent_id")}
            keys = set(intent.get("fields", {})) | {"parent"}
        elif action == "update":
            before = snapshot.location_by_id(intent.get("location_id", ""))
            after = dict(before or {})
            after.update(intent.get("fields", {}))
            if intent.get("parent_id") != "__keep__":
                after["parent_id"] = intent.get("parent_id")
            keys = set(intent.get("fields", {})) | ({"parent"} if "parent" in data else set())
        else:
            before = snapshot.location_by_id(intent.get("location_id", ""))
            keys = set(before or {})
    elif target == "relation":
        if action == "create":
            after = {"source": intent.get("source_entity_id"), "target": intent.get("target_entity_id"),
                     **intent.get("fields", {})}
            keys = set(intent.get("fields", {})) | {"source", "target"}
        else:
            rid = intent.get("relation_id") or ""
            before = next((r for r in snapshot.relations if r["id"] == rid), None)
            after = dict(before or {}) if before else None
            if action == "update" and after is not None:
                after.update(intent.get("fields", {}))
                if "source_entity_id" in intent:
                    after["source_entity_id"] = intent["source_entity_id"]
                if "target_entity_id" in intent:
                    after["target_entity_id"] = intent["target_entity_id"]
            keys = set(intent.get("fields", {})) | {"source", "target"} & set(data)
    elif target == "world_event":
        after = {k: intent.get(k) for k in (
            "event_type", "time_start", "time_end", "participant_ids", "location_id",
            "title", "note", "payload")}
        keys = set(after)
        if action == "supersede":
            old = next((e for e in snapshot.events if e["id"] == intent.get("supersedes")), None)
            before = dict(old) if old else None
            keys |= {"supersedes"}
            after["supersedes"] = intent.get("supersedes")
    elif target == "canon_node":
        if action == "create":
            after = dict(intent.get("fields", {}))
            keys = set(intent.get("fields", {}))
        else:
            nid = intent.get("canon_id") or ""
            before = next((n for n in snapshot.canon_nodes if n["id"] == nid), None)
            after = dict(before) if before else None
            if action == "update" and after is not None:
                after.update(intent.get("fields", {}))
            keys = set(intent.get("fields", {}))
    elif target == "plot_ledger":
        if action == "create":
            after = dict(intent.get("fields", {}))
            keys = set(intent.get("fields", {}))
        else:
            lid = intent.get("ledger_id") or ""
            before = next((p for p in snapshot.plot_ledgers if p["id"] == lid), None)
            after = dict(before) if before else None
            if action == "update" and after is not None:
                after.update(intent.get("fields", {}))
            keys = set(intent.get("fields", {}))
    elif target == "expectation":
        expectations = snapshot.expectations()
        eid = intent.get("expectation_id")
        before = next((x for x in expectations if x.get("id") == eid), None) if eid else None
        if action == "create":
            after = {"id": (intent.get("fields", {}).get("id") or "(自动)"),
                     **intent.get("fields", {})}
        elif action == "update":
            after = dict(before or {})
            after.update(intent.get("fields", {}))
        else:
            after = None
        keys = set(intent.get("fields", {})) or set(before or {})
    elif target == "worldview":
        before = dict(snapshot.book.get("worldview_settings", {}))
        after = {**before, **intent.get("merge", {})}
        keys = set(intent.get("merge", {}))
    elif target == "chapter_outline":
        chapter = next((c for c in snapshot.chapters if c["id"] == intent.get("chapter_id")), None)
        before = {k: chapter.get(k) for k in intent.get("fields", {})} if chapter else None
        after = dict(intent.get("fields", {}))
        keys = set(intent.get("fields", {}))
    elif target == "style_card":
        card = next((s for s in snapshot.style_cards if s["id"] == intent.get("card_id")), None)
        before = {k: card.get(k) for k in intent.get("fields", {})} if card else None
        after = dict(intent.get("fields", {}))
        keys = set(intent.get("fields", {}))
    elif target == "texture_contracts":
        current = snapshot.book.get("texture_contracts", {})
        before = {k: current.get(k) for k in intent.get("merge", {})}
        after = dict(intent.get("merge", {}))
        keys = set(intent.get("merge", {}))
    elif target == "style_sample":
        src = intent.get("source")
        if src == "message":
            after = {"content": intent.get("content", "")[:120], "scene_type": "(自动分拣)"}
        else:
            after = {"chapter_id": intent.get("chapter_id"),
                     "start": intent.get("start"), "length": intent.get("length"),
                     "scene_type": "(自动分拣)"}
        keys = set(after)
    elif target == "book_meta":
        before = {k: snapshot.book.get(k) for k in intent.get("fields", {})}
        after = dict(intent.get("fields", {}))
        keys = set(intent.get("fields", {}))
    elif target == "map_scale":
        before = snapshot.book.get("map_scale")
        after = intent.get("value")
        keys = set(after or {})
    elif target == "cliche_exemptions":
        before = {"exemptions": snapshot.book.get("style_cliche_exemptions", [])}
        after = {"exemptions": intent.get("exemptions", [])}
        keys = {"exemptions"}

    if before is not None and action == "delete":
        after = None
    # private 双轨：实体/canon 私内容在 diff 面只保留名字级摘要
    if target == "world_entity" and (before or {}).get("visibility") == "private":
        for side in ("before", "after"):
            row = before if side == "before" else after
            if row and "props" in row:
                row["props"] = "(private 档案不展开)"
    return PreviewItem(
        op_id=ev.op_id, target=target, action=action, summary=ev.summary,
        before=before, after=after, fields=_diff_fields(before, after, keys),
        valid=not ev.has_error,
    )


def build_preview_items(result: EvalResult, snapshot: BookSnapshot) -> List[PreviewItem]:
    return [_preview_one(ev, snapshot) for ev in result.ops]


# ============================================================
# 世界状态 before/after（内存模拟器 + 权威 fold 纯函数；绝不写库）
# ============================================================

def _sim_events(events: List[dict], new_events: List[dict], superseded: set):
    rows = [SimpleNamespace(
        id=e["id"], sequence_num=e["sequence_num"], event_type=e["event_type"],
        time_start=e["time_start"], time_end=e["time_end"], location_id=e["location_id"],
        payload=dict(e["payload"]),
    ) for e in events if e["id"] not in superseded]
    for i, ne in enumerate(new_events):
        rows.append(SimpleNamespace(
            id=ne.get("_sim_id") or f"sim-{i}", sequence_num=10_000 + i,
            event_type=ne["event_type"], time_start=ne["time_start"],
            time_end=ne["time_end"], location_id=ne.get("location_id"),
            payload=dict(ne.get("payload") or {}),
        ))
    return rows


def _max_anchor(snapshot: BookSnapshot, extra_events: List[dict]) -> int:
    anchors = [c["narrative_time"] for c in snapshot.chapters if c.get("narrative_time") is not None]
    anchors += [e["time_start"] for e in snapshot.events]
    anchors += [e["time_start"] for e in extra_events]
    return max(anchors) if anchors else 0


def build_world_diff(result: EvalResult, snapshot: BookSnapshot) -> List[WorldImpact]:
    """对 world 域有效操作做推演前后对比（非 world 域/无 world 操作返回空）。"""
    world_ops = [
        ev for ev in result.ops
        if not ev.has_error and ev.target in (
            "world_entity", "world_location", "relation", "world_event")
    ]
    if snapshot.domain != "world" or not world_ops:
        return []

    # ---- 内存模拟（基于快照 dict 拷贝）----
    entities = [dict(e) for e in snapshot.entities]
    entity_ids = {e["id"] for e in entities}
    created_entities = 0
    deleted_entities = set()
    relations = [dict(r) for r in snapshot.relations]
    deleted_relations = set()
    new_events: List[dict] = []
    superseded: set = set()
    for ev in world_ops:
        it = ev.intent
        if ev.target == "world_entity":
            if ev.action == "create":
                created_entities += 1
                entity_ids.add(f"new:{ev.key or ev.op_id}")
            elif ev.action == "delete":
                deleted_entities.add(it.get("entity_id"))
        elif ev.target == "relation":
            if ev.action == "create":
                relations.append({"_sim": True,
                                  "source_entity_id": it.get("source_entity_id"),
                                  "target_entity_id": it.get("target_entity_id"),
                                  "relation_type": it.get("fields", {}).get("relation_type", "custom"),
                                  "label": it.get("fields", {}).get("label", ""),
                                  "static": it.get("fields", {}).get("static", True),
                                  "event_ref": None, "id": f"new:{ev.key or ev.op_id}"})
            elif ev.action == "delete":
                deleted_relations.add(it.get("relation_id"))
        elif ev.target == "world_event":
            new_events.append(dict(it))
            if it.get("supersedes"):
                superseded.add(it["supersedes"])

    t = _max_anchor(snapshot, new_events)
    locations_by_id = {l["id"]: SimpleNamespace(coord_x=l["coord_x"], coord_y=l["coord_y"])
                       for l in snapshot.locations}
    # 关系边：before=全部存量（删除的边必须留在 before 里，diff 才能报出「移除」）；
    # after=存量排除本批删除 + 本批新建。
    _rel_ns = lambda r: SimpleNamespace(
        id=r["id"], source_entity_id=r["source_entity_id"],
        target_entity_id=r["target_entity_id"], relation_type=r["relation_type"],
        label=r.get("label", ""), static=r.get("static", True), event_ref=r.get("event_ref"),
    )
    before_relations = [_rel_ns(r) for r in snapshot.relations]
    after_relations = ([_rel_ns(r) for r in snapshot.relations
                        if r["id"] not in deleted_relations]
                       + [_rel_ns(r) for r in relations if r.get("_sim")])

    state_before = compute_world_state_from_events(
        _sim_events(snapshot.events, [], set()), locations_by_id, t, before_relations)
    state_after = compute_world_state_from_events(
        _sim_events(snapshot.events, new_events, superseded), locations_by_id, t,
        after_relations)

    impacts: List[WorldImpact] = []
    name_of = {e["id"]: e["name"] for e in snapshot.entities}

    def _cs_key(s: dict) -> str:
        return str(s.get("entity_id"))

    before_cs = {_cs_key(s): s for s in state_before["character_states"]}
    after_cs = {_cs_key(s): s for s in state_after["character_states"]}
    for cid in sorted(set(before_cs) | set(after_cs)):
        b, a = before_cs.get(cid), after_cs.get(cid)
        if b == a:
            continue
        label = name_of.get(cid, cid if not cid.startswith("new:") else "新角色")
        impacts.append(WorldImpact(
            time=t, kind="character_state",
            summary=f"角色「{label}」的位置/生死状态变化",
            before=b, after=a,
        ))
    before_rs = {(r["source_entity_id"], r["target_entity_id"], r["relation_type"])
                 for r in state_before["relation_states"]}
    after_rs = {(r["source_entity_id"], r["target_entity_id"], r["relation_type"])
                for r in state_after["relation_states"]}
    for key in sorted(after_rs - before_rs):
        impacts.append(WorldImpact(
            time=t, kind="relation",
            summary=f"新增关系边 {name_of.get(key[0], key[0])} → {name_of.get(key[1], key[1])}（{key[2]}）",
            before=None, after={"source": key[0], "target": key[1], "type": key[2], "active": True},
        ))
    for key in sorted(before_rs - after_rs):
        impacts.append(WorldImpact(
            time=t, kind="relation",
            summary=f"关系边移除 {name_of.get(key[0], key[0])} → {name_of.get(key[1], key[1])}（{key[2]}）",
            before={"source": key[0], "target": key[1], "type": key[2]}, after=None,
        ))
    # 疆域（territory_change fold）：faction → polygon 增删
    before_ts = {str(s.get("faction_id")): s for s in state_before["territory_states"]}
    after_ts = {str(s.get("faction_id")): s for s in state_after["territory_states"]}
    for fid in sorted(set(before_ts) | set(after_ts)):
        b, a = before_ts.get(fid), after_ts.get(fid)
        if b == a:
            continue
        fname = name_of.get(fid, fid)
        impacts.append(WorldImpact(
            time=t, kind="territory",
            summary=f"势力「{fname}」的疆域变化",
            before=b, after=a,
        ))
    # 地点存废（found/destroy fold）
    before_ls = {str(s.get("location_id")): s.get("exists")
                 for s in state_before["location_states"]}
    after_ls = {str(s.get("location_id")): s.get("exists")
                for s in state_after["location_states"]}
    loc_name = {l["id"]: l["name"] for l in snapshot.locations}
    for lid in sorted(set(before_ls) | set(after_ls)):
        b, a = before_ls.get(lid), after_ls.get(lid)
        if b == a:
            continue
        impacts.append(WorldImpact(
            time=t, kind="location",
            summary=f"地点「{loc_name.get(lid, lid)}」{'建成' if a else '被毁'}",
            before={"exists": b} if b is not None else None,
            after={"exists": a} if a is not None else None,
        ))
    if new_events:
        impacts.append(WorldImpact(
            time=t, kind="events",
            summary=f"追加 {len(new_events)} 条历史事件（append-only；supersede {len(superseded)} 条）",
            before={"event_count": len(snapshot.events)},
            after={"event_count": len(snapshot.events) - len(superseded) + len(new_events)},
        ))
    if created_entities or deleted_entities:
        impacts.append(WorldImpact(
            time=t, kind="entities",
            summary=f"实体净变化：新建 {created_entities}、删除 {len(deleted_entities)}",
            before={"count": len(snapshot.entities)},
            after={"count": len(snapshot.entities) + created_entities - len(deleted_entities)},
        ))
    return impacts
