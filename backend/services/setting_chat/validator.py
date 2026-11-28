# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊：确定性静态校验器（设计稿 15 §6）。

纪律：
- **纯函数**：输入 = 规范化操作列表（dict，带 op_id）+ 只读快照 + 当次作者
  消息；不碰 db。preview 与 apply 调用**同一实现**（红线：禁止平行实现）。
- 校验结果逐操作给出 issues（error 禁选 / warning 仅提示）；含 error 的项
  UI 禁选，干净项可单独采纳——「整批 valid=false」不阻止干净项。
- 事件溯源红线：world_event 只允许 append/supersede（协议矩阵已封死
  update/delete，这里再防御一层）。

legacy 表边界（范围复核拍板）：characters / character_relationships / assets
等旧设定表**不由本特性写入**（target 枚举即白名单）；文风样本的
patch / delete / recall / from-chapters / from-golden 仍是手编管理动作，
本特性只有 intake（且只收作者原文）。
"""
import re
import uuid as _uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from backend.services.setting_chat.context_snapshot import BookSnapshot
from backend.services.setting_chat.protocol import (
    DOMAIN_TARGETS,
    OPERATION_LIMIT,
    TARGET_ACTION_MATRIX,
)
from backend.services.setting_chat.schemas import Issue

# ---- 11 种事件类型 / 实体 / 地点类型（与 models/world.py 同源）----
EVENT_TYPES = frozenset({
    "birth", "death", "move", "battle", "territory_change", "found",
    "destroy", "alliance", "war_declare", "coronation", "custom",
})
ENTITY_TYPES = frozenset({"character", "faction", "asset"})
LOCATION_KINDS = frozenset({"point", "region", "route"})
CANON_TYPES = frozenset({"character", "event", "object", "place", "hook"})
CANON_VISIBILITIES = frozenset({"public", "private", "partial"})
ENTITY_VISIBILITIES = frozenset({"public", "private"})
FIELD_LAYER_LEVELS = frozenset({"public", "private", "partial"})
LEDGER_STATUSES = frozenset({"open", "closed", "dropped"})
EXPECTATION_STATUSES = frozenset({"setup", "accumulating", "payoff", "resolved", "abandoned"})
STYLE_CARD_FROZEN_FIELDS = ("style_knobs", "dialogue_ratio_target")
FAR_FUTURE_DAYS = 50 * 365  # 超出叙事最大锚 50 年 → warning 提示

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


# ============================================================
# 逐域字段白名单（白名单外字段名出现即 fatal）
# ============================================================

FIELD_WHITELISTS: Dict[Tuple[str, str], Optional[frozenset]] = {
    ("world_entity", "create"): frozenset({
        "name", "entity_type", "aliases", "importance", "visibility", "intro",
        "tags", "group_name", "props", "canvas_x", "canvas_y", "field_layers",
    }),
    ("world_entity", "update"): frozenset({
        "name", "entity_type", "aliases", "importance", "visibility", "intro",
        "tags", "group_name", "props", "canvas_x", "canvas_y", "field_layers",
    }),
    ("world_location", "create"): frozenset({
        "name", "kind", "parent", "coord_x", "coord_y", "geometry", "intro", "tags",
    }),
    ("world_location", "update"): frozenset({
        "name", "kind", "parent", "coord_x", "coord_y", "geometry", "intro", "tags",
    }),
    ("relation", "create"): frozenset({
        "source", "target", "relation_type", "label", "affinity", "note", "static",
        "event_ref",
    }),
    ("relation", "update"): frozenset({
        "source", "target", "relation_type", "label", "affinity", "note", "static",
        "event_ref",
    }),
    ("world_event", "append"): frozenset({
        "event_type", "time", "time_end", "participants", "location", "title",
        "note", "description", "payload", "tags",
    }),
    ("world_event", "supersede"): frozenset({
        "event_type", "time", "time_end", "participants", "location", "title",
        "note", "description", "payload", "tags",
    }),
    ("canon_node", "create"): frozenset({
        "label", "type", "canon_text", "public_text", "visibility", "tags",
        "reveal_plan", "expected_reveal_chapter", "ref_type", "ref_id",
    }),
    ("canon_node", "update"): frozenset({
        "label", "type", "canon_text", "public_text", "visibility", "tags",
        "reveal_plan", "expected_reveal_chapter", "ref_type", "ref_id",
    }),
    ("plot_ledger", "create"): frozenset({
        "ledger_key", "hook_id", "entry_type", "content", "status", "canon_text",
        "public_text", "reveal_plan", "created_at_chapter", "chapter_id",
        "world_time_planted", "world_time_resolved", "resolved_in_chapter_id",
    }),
    ("plot_ledger", "update"): frozenset({
        "ledger_key", "hook_id", "entry_type", "content", "status", "canon_text",
        "public_text", "reveal_plan", "created_at_chapter", "chapter_id",
        "world_time_planted", "world_time_resolved", "resolved_in_chapter_id",
    }),
    ("expectation", "create"): frozenset({
        "id", "type", "description", "current_tension", "expected_payoff_chapter",
        "status", "related_hook_ids", "related_character_ids", "author_override",
    }),
    ("expectation", "update"): frozenset({
        "type", "description", "current_tension", "expected_payoff_chapter",
        "status", "author_override",
    }),
    # 自由键级 merge（值任意 JSON）——无通用白名单，语义校验在域 handler
    ("worldview", "merge"): None,
    ("chapter_outline", "update"): frozenset({
        "chapter", "chapter_id", "chapter_number", "outline_text", "spine",
    }),
    ("style_card", "update"): frozenset({
        "chapter", "chapter_id", "chapter_number", "positive_profile",
        "negative_list", "paragraph_rhythm", "notes",
        # 冻结列进白名单但 handler 一律 fatal（frozen_field）——比静默
        # field_not_allowed 更可读的红线报错
        "style_knobs", "dialogue_ratio_target",
    }),
    # 注册表键级校验（CONTRACTS）在域 handler；无通用白名单
    ("texture_contracts", "update"): None,
    ("style_sample", "intake"): frozenset({
        "content", "chapter", "chapter_id", "chapter_number", "start", "length",
    }),
    ("book_meta", "update"): frozenset({"genre", "core_motifs_taboos"}),
    ("map_scale", "update"): frozenset({"refs", "detour_factor", "modes"}),
    ("map_scale", "merge"): frozenset({"refs", "detour_factor", "modes"}),
    ("cliche_exemptions", "update"): frozenset({"exemptions"}),
    ("cliche_exemptions", "merge"): frozenset({"exemptions"}),
}


@dataclass
class OpEval:
    """单条操作的校验产物（validator → differ/applier 的唯一传递形态）。"""
    op_id: str
    action: str
    target: str
    key: Optional[str] = None
    ref: Any = None
    data: Dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    issues: List[Issue] = field(default_factory=list)
    # 执行意图（applier/differ 消费；含解析后的 id 引用，"new:<key>" 指本批新建）
    intent: Dict[str, Any] = field(default_factory=dict)

    @property
    def has_error(self) -> bool:
        return any(i.severity == "error" for i in self.issues)


@dataclass
class EvalResult:
    ops: List[OpEval] = field(default_factory=list)
    protocol_errors: List[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.protocol_errors and not any(o.has_error for o in self.ops)

    def by_id(self, op_id: str) -> Optional[OpEval]:
        return next((o for o in self.ops if o.op_id == op_id), None)


# ============================================================
# 主入口（纯函数）
# ============================================================

def evaluate_operations(
    ops: List[Dict[str, Any]],
    snapshot: BookSnapshot,
    author_message: str,
    domain: str,
) -> EvalResult:
    """对整批规范化操作做确定性校验，逐项产出 issues + 执行意图。"""
    result = EvalResult()
    domain_targets = DOMAIN_TARGETS.get(domain, frozenset())

    # ---- 协议层复核（parse 已过一道；直接注入的提案再防一层）----
    if len(ops) > OPERATION_LIMIT:
        result.protocol_errors.append(
            f"operations 数量 {len(ops)} 超过上限 {OPERATION_LIMIT}（整批拒绝）"
        )
    keys = [op.get("key") for op in ops if op.get("key")]
    if len(keys) != len(set(keys)):
        result.protocol_errors.append("批内 key 重复")

    evals: List[OpEval] = []
    for idx, op in enumerate(ops, 1):
        ev = OpEval(
            op_id=op.get("id") or f"op-{idx}",
            action=op.get("action", ""),
            target=op.get("target", ""),
            key=op.get("key"),
            ref=op.get("ref"),
            data=op.get("data") or {},
            summary=op.get("summary") or "",
        )
        _check_common(ev, domain_targets, result)
        evals.append(ev)

    # 逐域校验（带批内上下文：前面已累积的 evals 供 ref_key 解析）
    for ev in evals:
        handler = _TARGET_HANDLERS.get(ev.target)
        if handler is not None and not _protocol_dead(ev):
            handler(ev, evals, snapshot, author_message)

    # 批级复核（地点成环：存量 + 本批边一起看）
    _check_location_cycles(evals, snapshot)

    result.ops = evals
    return result


def _protocol_dead(ev: OpEval) -> bool:
    """协议级已死的项（组合非法/白名单炸）不做域校验（意图不可信）。
    target_out_of_domain 仍跑域校验（两个错误都报给作者）。"""
    return any(i.code in ("invalid_action", "field_not_allowed") for i in ev.issues)


def _issue(ev: OpEval, code: str, message: str, *, severity: str = "error", path: Optional[str] = None):
    ev.issues.append(Issue(op_id=ev.op_id, code=code, severity=severity, message=message, path=path))


def _check_common(ev: OpEval, domain_targets, result: EvalResult):
    if (ev.target, ev.action) not in TARGET_ACTION_MATRIX:
        _issue(ev, "invalid_action", f"target×action 组合非法: {ev.target}.{ev.action}")
        return
    if ev.target not in domain_targets:
        _issue(ev, "target_out_of_domain", f"target {ev.target} 不属于当前会话域可用范围")
    whitelist = FIELD_WHITELISTS.get((ev.target, ev.action))
    if whitelist is not None:  # None = 无通用白名单（自由键/注册表键，域 handler 特判）
        extra = set(ev.data.keys()) - whitelist
        if extra:
            _issue(
                ev, "field_not_allowed",
                f"字段不在白名单内: {', '.join(sorted(extra))}（白名单: {', '.join(sorted(whitelist))}）",
            )
    _check_value_types(ev)


# ============================================================
# 关键字段静态类型/取值约束（preview 阶段标错，绝不留到 flush 才炸）
# ============================================================

def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_str_list(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _check_value_types(ev: OpEval):
    d, t, a = ev.data, ev.target, ev.action

    def req(path, ok, msg):
        if not ok:
            _issue(ev, "invalid_value", msg, path=path)

    if t == "world_entity":
        if "name" in d:
            req("name", isinstance(d["name"], str) and d["name"].strip(), "name 必须是非空字符串")
        if "aliases" in d and d["aliases"] is not None:
            req("aliases", _is_str_list(d["aliases"]), "aliases 必须是字符串数组")
        if "tags" in d and d["tags"] is not None:
            req("tags", _is_str_list(d["tags"]), "tags 必须是字符串数组")
        if "props" in d and d["props"] is not None:
            req("props", isinstance(d["props"], dict), "props 必须是对象")
        if "importance" in d and d["importance"] is not None:
            req("importance", _is_int(d["importance"]) and 1 <= d["importance"] <= 10,
                "importance 必须是 1..10 整数")
        if "intro" in d and d["intro"] is not None:
            req("intro", isinstance(d["intro"], str), "intro 必须是字符串")
        for k in ("canvas_x", "canvas_y"):
            if k in d and d[k] is not None:
                req(k, _is_num(d[k]), f"{k} 必须是数值")
    elif t == "world_location":
        if "name" in d:
            req("name", isinstance(d["name"], str) and d["name"].strip(), "name 必须是非空字符串")
        for k in ("coord_x", "coord_y"):
            if k in d and d[k] is not None:
                req(k, _is_num(d[k]), f"{k} 必须是数值")
        if "geometry" in d and d["geometry"] is not None:
            req("geometry", isinstance(d["geometry"], dict), "geometry 必须是对象")
        if "tags" in d and d["tags"] is not None:
            req("tags", _is_str_list(d["tags"]), "tags 必须是字符串数组")
        if "intro" in d and d["intro"] is not None:
            req("intro", isinstance(d["intro"], str), "intro 必须是字符串")
    elif t == "relation":
        if "affinity" in d and d["affinity"] is not None:
            req("affinity", _is_int(d["affinity"]) and -100 <= d["affinity"] <= 100,
                "affinity 必须是 -100..100 整数")
        if "static" in d and d["static"] is not None:
            req("static", isinstance(d["static"], bool), "static 必须是布尔")
        for k in ("label", "note", "relation_type"):
            if k in d and d[k] is not None:
                req(k, isinstance(d[k], str), f"{k} 必须是字符串")
    elif t == "canon_node":
        if "label" in d:
            req("label", isinstance(d["label"], str) and d["label"].strip(),
                "label 必须是非空字符串")
        if "tags" in d and d["tags"] is not None:
            req("tags", _is_str_list(d["tags"]), "tags 必须是字符串数组")
        for k in ("canon_text", "public_text", "reveal_plan"):
            if k in d and d[k] is not None:
                req(k, isinstance(d[k], str), f"{k} 必须是字符串")
    elif t == "plot_ledger":
        if "content" in d and d["content"] is not None:
            req("content", isinstance(d["content"], str) and d["content"].strip(),
                "content 必须是非空字符串")
        for k in ("ledger_key", "hook_id", "canon_text", "public_text", "reveal_plan"):
            if k in d and d[k] is not None:
                req(k, isinstance(d[k], str), f"{k} 必须是字符串")
    elif t == "expectation":
        if "description" in d and d["description"] is not None:
            req("description", isinstance(d["description"], str) and d["description"].strip(),
                "description 必须是非空字符串")
        if "current_tension" in d and d["current_tension"] is not None:
            req("current_tension", _is_int(d["current_tension"]) and 0 <= d["current_tension"] <= 10,
                "current_tension 必须是 0..10 整数")
        for k in ("type", "status", "author_override"):
            if k in d and d[k] is not None:
                req(k, isinstance(d[k], str), f"{k} 必须是字符串")
        for k in ("related_hook_ids", "related_character_ids"):
            if k in d and d[k] is not None:
                req(k, _is_str_list(d[k]), f"{k} 必须是字符串数组")
    elif t == "style_card":
        if "positive_profile" in d and d["positive_profile"] is not None:
            pp = d["positive_profile"]
            req("positive_profile",
                isinstance(pp, dict) and all(isinstance(k, str) and isinstance(v, str)
                                             for k, v in pp.items()),
                "positive_profile 必须是 {字段名: 描述文本} 对象")
        if "negative_list" in d and d["negative_list"] is not None:
            nl = d["negative_list"]
            ok = isinstance(nl, list) and all(
                isinstance(item, dict) and isinstance(item.get("word"), str) and item["word"].strip()
                and item.get("severity", "warning") in ("warning", "blocker")
                and (item.get("alternative") is None or isinstance(item["alternative"], str))
                for item in nl)
            req("negative_list", ok,
                "negative_list 每条须是 {word: 非空, alternative?: str, severity?: warning|blocker}")
        for k in ("paragraph_rhythm", "notes"):
            if k in d and d[k] is not None:
                req(k, isinstance(d[k], str), f"{k} 必须是字符串")
    elif t == "chapter_outline" and "spine" in d and d["spine"] is not None:
        spine = d["spine"]
        ok = isinstance(spine, dict)
        if ok and "intent" in spine and spine["intent"] is not None:
            intent = spine["intent"]
            ok = isinstance(intent, dict) and isinstance(intent.get("text"), str)
        if ok and "anchors" in spine and spine["anchors"] is not None:
            ok = isinstance(spine["anchors"], list) and all(
                isinstance(a, dict) and isinstance(a.get("text"), str) for a in spine["anchors"])
        req("spine", ok, "spine 形状须为 {intent?: {text}, anchors?: [{text, ...}]}")


def _check_chapter_number_ref(ev: OpEval, value, snapshot: BookSnapshot, path: str):
    """正整数章号且该书存在该章。"""
    if value is None:
        return
    if not _is_int(value) or value < 1:
        _issue(ev, "invalid_value", f"{path} 必须是正整数章号", path=path)
        return
    if not any(c["chapter_number"] == value for c in snapshot.chapters):
        _issue(ev, "dangling_ref", f"{path}={value}：本书没有第 {value} 章", path=path)


# ============================================================
# 引用解析（UUID / 名字或别名 / {"ref_key": ...}）
# ============================================================

def _ref_text(ref: Any) -> Optional[str]:
    if isinstance(ref, str) and ref.strip():
        return ref.strip()
    if isinstance(ref, dict) and isinstance(ref.get("ref_key"), str):
        return None  # ref_key 走 _resolve_ref_key
    return None


def _resolve_ref_key(ref: Any, evals: List[OpEval], before: OpEval, compatible: frozenset) -> Optional[str]:
    """{"ref_key": k} → 本批前置 create 的 key；返回 "new:<key>" 或 None（悬空）。"""
    if not (isinstance(ref, dict) and isinstance(ref.get("ref_key"), str)):
        return None
    k = ref["ref_key"]
    for ev in evals:
        if ev is before:
            break
        if ev.key == k and ev.action == "create" and ev.target in compatible and not ev.has_error:
            return f"new:{k}"
    return None


def _match_entities(snapshot: BookSnapshot, ref: str) -> Tuple[List[Dict[str, Any]], str]:
    """名字/别名/UUID 匹配实体；返回 (候选行列表, 匹配方式)。"""
    if _UUID_RE.match(ref):
        hit = snapshot.entity_by_id(ref)
        return ([hit] if hit else [], "uuid")
    hits = [e for e in snapshot.entities if e["name"] == ref]
    if not hits:
        hits = [e for e in snapshot.entities if ref in e["aliases"]]
    return (hits, "name")


def _match_locations(snapshot: BookSnapshot, ref: str) -> List[Dict[str, Any]]:
    if _UUID_RE.match(ref):
        hit = snapshot.location_by_id(ref)
        return [hit] if hit else []
    return [l for l in snapshot.locations if l["name"] == ref]


def _resolve_entity_ref(ev: OpEval, ref: Any, evals, snapshot, *, field="ref") -> Optional[str]:
    """实体引用 → id（或 new:key）。歧义/悬空/跨书落 issue，失败返回 None。"""
    if isinstance(ref, dict):
        rid = _resolve_ref_key(ref, evals, ev, frozenset({"world_entity"}))
        if rid is None:
            _issue(ev, "dangling_ref", f"{field} 的 ref_key 悬空（本批无此前置 create）", path=field)
        return rid
    if not isinstance(ref, str) or not ref.strip():
        _issue(ev, "invalid_ref", f"{field} 引用为空", path=field)
        return None
    ref = ref.strip()
    hits, mode = _match_entities(snapshot, ref)
    if not hits:
        if _UUID_RE.match(ref) and ref in snapshot.foreign_uuids:
            _issue(ev, "cross_book_ref", f"{field} 引用的对象属于其他书（书隔离红线）", path=field)
        else:
            _issue(ev, "dangling_ref", f"{field} 引用悬空：找不到「{ref}」", path=field)
        return None
    if len(hits) > 1:
        cand = "、".join(f"{h['name']}({h['id'][:8]})" for h in hits[:5])
        _issue(ev, "ambiguous_ref", f"{field} 引用歧义：「{ref}」命中多行——{cand}；请作者澄清", path=field)
        return None
    return hits[0]["id"]


def _resolve_location_ref(ev: OpEval, ref: Any, evals, snapshot, *, field="parent") -> Optional[str]:
    if isinstance(ref, dict):
        rid = _resolve_ref_key(ref, evals, ev, frozenset({"world_location"}))
        if rid is None:
            _issue(ev, "dangling_ref", f"{field} 的 ref_key 悬空", path=field)
        return rid
    if not isinstance(ref, str) or not ref.strip():
        _issue(ev, "invalid_ref", f"{field} 引用为空", path=field)
        return None
    hits = _match_locations(snapshot, ref.strip())
    if not hits:
        if _UUID_RE.match(ref.strip()) and ref.strip() in snapshot.foreign_uuids:
            _issue(ev, "cross_book_ref", f"{field} 引用的地点属于其他书", path=field)
        else:
            _issue(ev, "dangling_ref", f"{field} 引用悬空：找不到地点「{ref}」", path=field)
        return None
    if len(hits) > 1:
        cand = "、".join(h["name"] for h in hits[:5])
        _issue(ev, "ambiguous_ref", f"{field} 引用歧义：「{ref}」命中多个地点——{cand}", path=field)
        return None
    return hits[0]["id"]


def _check_field_layers(ev: OpEval, value: Any, path: str = "field_layers"):
    if not isinstance(value, dict):
        _issue(ev, "field_layer_invalid", f"{path} 必须是 {{field_key: {{level, public_text?, reveal_chapter?}}}}", path=path)
        return
    for fkey, layer in value.items():
        if not isinstance(layer, dict) or layer.get("level") not in FIELD_LAYER_LEVELS:
            _issue(ev, "field_layer_invalid", f"{path}.{fkey}.level 必须是 public/private/partial", path=f"{path}.{fkey}")


def _warn_if_no_change(ev: OpEval, row: Dict[str, Any], fields: Dict[str, Any], skip=()):
    changed = {k: v for k, v in fields.items() if k not in skip and row.get(k) != v}
    if fields and not changed:
        _issue(ev, "no_change", "更新后的值与现值相同（无实际变化）", severity="warning")


# ============================================================
# 逐 target 校验器
# ============================================================

def _validate_world_entity(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    if ev.action == "create":
        if not isinstance(data.get("name"), str) or not data.get("name", "").strip():
            _issue(ev, "missing_field", "create world_entity 缺少必填 name", path="name")
        if data.get("entity_type") not in ENTITY_TYPES:
            _issue(ev, "invalid_value", f"entity_type 必须是 {sorted(ENTITY_TYPES)}", path="entity_type")
        if data.get("visibility") is not None and data["visibility"] not in ENTITY_VISIBILITIES:
            _issue(ev, "invalid_value", "visibility 只允许 public/private", path="visibility")
        if "field_layers" in data:
            _check_field_layers(ev, data["field_layers"])
        ev.intent = {"fields": {k: v for k, v in data.items() if k != "field_layers" or True}}
        ev.intent["fields"] = dict(data)
    elif ev.action == "update":
        rid = _resolve_entity_ref(ev, ev.ref, evals, snapshot)
        if rid is None:
            return
        row = snapshot.entity_by_id(rid)
        if row is None:
            ev.intent = {"entity_id": rid, "fields": dict(data)}  # 本批新建对象
            if "field_layers" in data:
                _check_field_layers(ev, data["field_layers"])
            return
        if "entity_type" in data and data["entity_type"] not in ENTITY_TYPES:
            _issue(ev, "invalid_value", f"entity_type 必须是 {sorted(ENTITY_TYPES)}", path="entity_type")
        if "visibility" in data and data["visibility"] not in ENTITY_VISIBILITIES:
            _issue(ev, "invalid_value", "visibility 只允许 public/private", path="visibility")
        if "field_layers" in data:
            _check_field_layers(ev, data["field_layers"])
        if row["visibility"] == "private" and data.get("visibility") == "public":
            _issue(ev, "visibility_disclosure", "该实体从 private 改为 public——请确认不泄露秘密", severity="warning")
        _warn_if_no_change(ev, row, data)
        ev.intent = {"entity_id": rid, "fields": dict(data)}
    else:  # delete
        rid = _resolve_entity_ref(ev, ev.ref, evals, snapshot)
        if rid is None:
            return
        ev.intent = {"entity_id": rid}
        row = snapshot.entity_by_id(rid)
        if row is None:
            return  # 本批新建对象的删除
        # canon overlay 软挂接（ref_type=entity）——删实体即真相层悬空 → fatal
        overlays = [n for n in snapshot.canon_nodes
                    if n.get("ref_type") == "entity" and n.get("ref_id") == rid]
        if overlays:
            labels = "、".join(n["label"] for n in overlays[:3])
            _issue(ev, "delete_referenced_active",
                   f"该实体被真相条目软挂接（{labels}）——先在真相层解除关联再删除")
        rels = [r for r in snapshot.relations if rid in (r["source_entity_id"], r["target_entity_id"])]
        if rels:
            _issue(ev, "delete_referenced",
                   f"该实体被 {len(rels)} 条关系引用，删除后关系将悬空", severity="warning")
        evs = [e for e in snapshot.events if rid in e["participant_ids"] or rid in e["faction_ids"]]
        if evs:
            _issue(ev, "delete_referenced",
                   f"该实体出现在 {len(evs)} 条历史事件中（append-only 事实不会随之删除）", severity="warning")
        for x in snapshot.expectations():
            if rid in (x.get("related_character_ids") or []):
                _issue(ev, "delete_referenced_active",
                       "该实体被活跃期待（reader_mirror.expectations）引用，不可经对话删除")
                break


def _validate_world_location(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    if ev.action == "create":
        if not isinstance(data.get("name"), str) or not data.get("name", "").strip():
            _issue(ev, "missing_field", "create world_location 缺少必填 name", path="name")
        if data.get("kind") is not None and data["kind"] not in LOCATION_KINDS:
            _issue(ev, "invalid_value", f"kind 必须是 {sorted(LOCATION_KINDS)}", path="kind")
        parent_id = None
        if data.get("parent") is not None:
            parent_id = _resolve_location_ref(ev, data["parent"], evals, snapshot)
        ev.intent = {"fields": {k: v for k, v in data.items() if k != "parent"}, "parent_id": parent_id}
    elif ev.action == "update":
        lid = _resolve_location_ref(ev, ev.ref, evals, snapshot)
        if lid is None:
            return
        if data.get("kind") is not None and data["kind"] not in LOCATION_KINDS:
            _issue(ev, "invalid_value", f"kind 必须是 {sorted(LOCATION_KINDS)}", path="kind")
        parent_id = "__keep__"
        if "parent" in data:
            parent_id = _resolve_location_ref(ev, data["parent"], evals, snapshot) if data["parent"] is not None else None
        row = snapshot.location_by_id(lid)
        if row is not None:
            _warn_if_no_change(ev, row, {k: v for k, v in data.items() if k != "parent"})
        ev.intent = {"location_id": lid,
                     "fields": {k: v for k, v in data.items() if k != "parent"},
                     "parent_id": parent_id}
    else:  # delete
        lid = _resolve_location_ref(ev, ev.ref, evals, snapshot)
        if lid is None:
            return
        ev.intent = {"location_id": lid}
        # 子地点检查（存量 + 本批未迁移的子级）
        children = [l for l in snapshot.locations if l["parent_id"] == lid]
        re_parented = set()
        for other in evals:
            if other.target == "world_location" and other.action == "update" \
                    and other.intent.get("location_id") in {c["id"] for c in children}:
                # 迁移=改挂别处或显式脱钩（None）；仍指向被删父级（含不动 __keep__）不算
                if other.intent.get("parent_id") not in ("__keep__", lid):
                    re_parented.add(other.intent["location_id"])
        remaining = [c for c in children if c["id"] not in re_parented]
        if remaining:
            names = "、".join(c["name"] for c in remaining[:5])
            _issue(ev, "delete_nonempty",
                   f"该地点仍有 {len(remaining)} 个子地点未迁移（{names}）——先把子级改挂到其他父级")
        # canon overlay 软挂接（ref_type=location）：apply 时同事务连带清理，先告知影响面
        overlays = [n for n in snapshot.canon_nodes
                    if n.get("ref_type") == "location" and n.get("ref_id") == lid]
        if overlays:
            _issue(ev, "overlay_cleanup",
                   f"删除将连带清理 {len(overlays)} 条挂接该地点的真相条目（同事务）",
                   severity="warning")


def _check_relation_event_ref(ev: OpEval, value: Any, snapshot: BookSnapshot):
    """关系的事件锚（static=False 时由锚事件回放激活）：必须是本书既有事件 UUID。"""
    if value is None:
        return
    if not (isinstance(value, str) and _UUID_RE.match(value.strip())):
        _issue(ev, "invalid_value", "event_ref 必须是既有事件的 UUID（事件锚定关系）", path="event_ref")
        return
    vid = value.strip()
    if vid not in {e["id"] for e in snapshot.events}:
        if vid in snapshot.foreign_uuids:
            _issue(ev, "cross_book_ref", "event_ref 指向其他书的事件", path="event_ref")
        else:
            _issue(ev, "dangling_ref", "event_ref 指向的事件不存在（或已被 supersede）", path="event_ref")


def _validate_relation(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    _check_relation_event_ref(ev, data.get("event_ref"), snapshot)
    if ev.action == "create":
        # 事件锚定关系（static=False）必须有有效锚事件（合并不出=推演永 inactive）
        if data.get("static") is False and data.get("event_ref") is None:
            _issue(ev, "relation_requires_anchor",
                   "static=false 的事件锚定关系必须携带 event_ref（既有事件 UUID）", path="event_ref")
    if ev.action == "create":
        source = _resolve_entity_ref(ev, data.get("source"), evals, snapshot, field="source")
        target = _resolve_entity_ref(ev, data.get("target"), evals, snapshot, field="target")
        if source and target and source == target:
            _issue(ev, "relation_self_loop", "关系两端是同一实体（自环）")
        ev.intent = {"fields": {k: v for k, v in data.items() if k not in ("source", "target")},
                     "source_entity_id": source, "target_entity_id": target}
    elif ev.action == "update":
        ref = ev.ref
        rid = None
        if isinstance(ref, dict):
            rid = _resolve_ref_key(ref, evals, ev, frozenset({"relation"}))
            if rid is None:
                _issue(ev, "dangling_ref", "ref_key 悬空")
        elif isinstance(ref, str) and _UUID_RE.match(ref.strip()):
            rid = ref.strip()
            if rid not in {r["id"] for r in snapshot.relations}:
                if rid in snapshot.foreign_uuids:
                    _issue(ev, "cross_book_ref", "引用的关系属于其他书")
                else:
                    _issue(ev, "dangling_ref", f"找不到关系 {rid}")
                rid = None
        elif isinstance(ref, str) and ref.strip():
            _issue(ev, "invalid_ref", "关系引用只支持 UUID 或本批 ref_key（名字无唯一性）")
        if rid is None:
            return
        intent = {"relation_id": rid, "fields": {}}
        if "source" in data:
            intent["source_entity_id"] = _resolve_entity_ref(ev, data["source"], evals, snapshot, field="source")
        if "target" in data:
            intent["target_entity_id"] = _resolve_entity_ref(ev, data["target"], evals, snapshot, field="target")
        src = intent.get("source_entity_id")
        tgt = intent.get("target_entity_id")
        if src and tgt and src == tgt:
            _issue(ev, "relation_self_loop", "关系两端是同一实体（自环）")
        intent["fields"] = {k: v for k, v in data.items() if k not in ("source", "target")}
        # update 合并现值判断：effective static=false 仍需有效锚
        row = next((r for r in snapshot.relations if r["id"] == rid), None)
        eff_static = data.get("static", row["static"] if row else True)
        eff_ref = data.get("event_ref", row["event_ref"] if row else None)
        if eff_static is False and eff_ref is None:
            _issue(ev, "relation_requires_anchor",
                   "该关系合并后为事件锚定（static=false）但没有锚事件——须携带 event_ref 或先补锚",
                   path="event_ref")
        ev.intent = intent
    else:  # delete
        rid = None
        if isinstance(ev.ref, dict):
            rid = _resolve_ref_key(ev.ref, evals, ev, frozenset({"relation"}))
            if rid is None:
                _issue(ev, "dangling_ref", "ref_key 悬空")
        elif isinstance(ev.ref, str) and _UUID_RE.match(ev.ref.strip()):
            rid = ev.ref.strip()
            if rid not in {r["id"] for r in snapshot.relations}:
                _issue(ev, "dangling_ref", f"找不到关系 {rid}")
                rid = None
        else:
            _issue(ev, "invalid_ref", "关系删除只支持 UUID 或本批 ref_key")
        ev.intent = {"relation_id": rid} if rid else {}


def _parse_event_time(value: Any) -> Optional[int]:
    """时间换算对拍前端 timeFormat.fromYMD（唯一权威，勿自造偏移）：
    连续日计数以创世为元年——year Y 元旦 = (Y-1)*365；{year, month?, day?}
    走 fromYMD 同式（月默认 1、日默认 1；13 月=年末余日同口径）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, dict) and isinstance(value.get("year"), int):
        year = max(1, value["year"])
        month = value.get("month", 1)
        day = value.get("day", 1)
        if not (isinstance(month, int) and isinstance(day, int)):
            return None
        month = min(13, max(1, month))
        max_day = 5 if month == 13 else 30
        day = min(max_day, max(1, day))
        return (year - 1) * 365 + (month - 1) * 30 + (day - 1)
    return None


def _resolve_event_participants(ev: OpEval, data, evals, snapshot) -> List[str]:
    ids: List[str] = []
    raw = data.get("participants")
    if raw is None:
        return ids
    if not isinstance(raw, list):
        _issue(ev, "invalid_value", "participants 必须是引用数组", path="participants")
        return ids
    for p in raw:
        if isinstance(p, dict) or isinstance(p, str):
            rid = _resolve_entity_ref(ev, p, evals, snapshot, field="participants")
            if rid:
                ids.append(rid)
        else:
            _issue(ev, "invalid_value", f"participants 元素必须是字符串或 {{ref_key}}：{p!r}", path="participants")
    return ids


def _validate_world_event(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    # 红线双保险：update/delete 事件在协议矩阵已封死
    if ev.action not in ("append", "supersede"):
        _issue(ev, "invalid_action", "world_event 只允许 append/supersede（append-only 红线）")
        return
    event_type = data.get("event_type")
    if event_type not in EVENT_TYPES:
        _issue(ev, "invalid_event_type", f"event_type 必须是 {sorted(EVENT_TYPES)} 之一种", path="event_type")
        return
    time_start = _parse_event_time(data.get("time"))
    if time_start is None:
        _issue(ev, "invalid_event_time", "time 必须是整数日计数或 {year: 整数}", path="time")
        return
    time_end = _parse_event_time(data.get("time_end", data.get("time")))
    if time_end is None or time_end < time_start:
        _issue(ev, "invalid_event_time", "time_end 非法或早于 time_start", path="time_end")
        return
    participants = _resolve_event_participants(ev, data, evals, snapshot)
    location_id = None
    if data.get("location") is not None:
        location_id = _resolve_location_ref(ev, data["location"], evals, snapshot, field="location")
    note = data.get("note") or data.get("description") or ""

    # payload 规范化：对齐 compute_world_state_from_events 的消费键（fold 不吃
    # participant_ids 列，只吃 payload.character_id/character_ids/faction_id/
    # to_location_id/target_id/location_id——与 routes/world 落库路径同源）
    payload = dict(data.get("payload") or {})
    if event_type == "move":
        if participants:
            payload.setdefault("character_ids", participants)
        if location_id:
            payload.setdefault("to_location_id", location_id)
    elif event_type in ("birth",):
        if participants:
            payload.setdefault("character_id", participants[0])
        if location_id:
            payload.setdefault("location_id", location_id)
    elif event_type == "death":
        if participants:
            payload.setdefault("character_id", participants[0])
    elif event_type in ("found", "destroy"):
        if location_id:
            payload.setdefault("target_id", location_id)
    elif event_type in ("battle", "coronation"):
        # coronation 是角色事件（加冕者=角色），与 battle 同吃 character_ids
        if participants:
            payload.setdefault("character_ids", participants)
    elif event_type in ("territory_change", "alliance", "war_declare"):
        if participants:
            payload.setdefault("faction_id", participants[0])
    # 事件时间非负（创世为 0）
    if time_start < 0:
        _issue(ev, "invalid_event_time", "time 不能为负（连续日计数以创世 0 起）", path="time")
        return

    intent = {
        "event_type": event_type, "time_start": time_start, "time_end": time_end,
        "participant_ids": participants, "location_id": location_id,
        "title": data.get("title") or "", "note": note,
        "payload": payload,
        "tags": list(data.get("tags") or []),
    }
    if ev.action == "supersede":
        old_id = None
        ref = ev.ref
        if isinstance(ref, dict):
            old_id = _resolve_ref_key(ref, evals, ev, frozenset({"world_event"}))
            if old_id is None:
                _issue(ev, "dangling_ref", "supersede 的 ref_key 悬空（且 world_event 无 create，本批键不适用）")
        elif isinstance(ref, str) and _UUID_RE.match(ref.strip()):
            old_id = ref.strip()
            if old_id not in {e["id"] for e in snapshot.events}:
                if old_id in snapshot.foreign_uuids:
                    _issue(ev, "cross_book_ref", "supersede 目标事件属于其他书")
                else:
                    _issue(ev, "dangling_ref", f"supersede 目标事件不存在或已被修订: {old_id}")
                old_id = None
        elif isinstance(ref, str) and ref.strip():
            hits = [e for e in snapshot.events if ref.strip() in (e["title"], e["note"])]
            if not hits:
                _issue(ev, "dangling_ref", f"supersede 目标事件不存在：找不到标题「{ref}」")
                old_id = None
            elif len(hits) > 1:
                _issue(ev, "ambiguous_ref", f"supersede 目标歧义：「{ref}」命中 {len(hits)} 条事件")
                old_id = None
            else:
                old_id = hits[0]["id"]
        else:
            _issue(ev, "invalid_ref", "supersede 必须携带 ref 指向被修订事件")
            old_id = None
        if old_id is None:
            return
        intent["supersedes"] = old_id

    # 远期事件 warning（超出叙事最大锚过多 → 提示作者）
    anchors = [c["narrative_time"] for c in snapshot.chapters if c.get("narrative_time") is not None]
    anchors += [e["time_start"] for e in snapshot.events]
    max_anchor = max(anchors) if anchors else 0
    if time_start > max_anchor + FAR_FUTURE_DAYS:
        _issue(ev, "far_future_event",
               f"事件时刻远超叙事最大锚（{time_start} > {max_anchor}+{FAR_FUTURE_DAYS} 日）——确认不是时间标错",
               severity="warning")
    ev.intent = intent


def _resolve_canon_ref(ev: OpEval, ref: Any, evals, snapshot: BookSnapshot) -> Optional[str]:
    if isinstance(ref, dict):
        rid = _resolve_ref_key(ref, evals, ev, frozenset({"canon_node"}))
        if rid is None:
            _issue(ev, "dangling_ref", "ref_key 悬空")
        return rid
    if not isinstance(ref, str) or not ref.strip():
        _issue(ev, "invalid_ref", "canon_node 引用为空")
        return None
    ref = ref.strip()
    if _UUID_RE.match(ref):
        return ref  # 存在性由调用方对 snapshot 核
    hits = [n for n in snapshot.canon_nodes if n["label"] == ref]
    if not hits:
        _issue(ev, "dangling_ref", f"找不到真相条目「{ref}」")
        return None
    if len(hits) > 1:
        _issue(ev, "ambiguous_ref", f"真相条目「{ref}」命中多行，请澄清")
        return None
    return hits[0]["id"]


def _check_canon_soft_ref(ev: OpEval, data: Dict[str, Any], snapshot: BookSnapshot):
    """C2 软挂接（ref_type: entity|location|ledger，ref_id 无 FK）校验：
    类型合法 + 目标对象存在于本书（悬空只 warning——canon 系统本就容忍
    软关联失败，label/type 读取时由世界对象推演）。"""
    if "ref_type" not in data and "ref_id" not in data:
        return
    ref_type = data.get("ref_type")
    if ref_type is not None and ref_type not in ("entity", "location", "ledger"):
        _issue(ev, "invalid_value", "ref_type 只允许 entity/location/ledger", path="ref_type")
        return
    ref_id = data.get("ref_id")
    if ref_type and ref_id is not None:
        if not (isinstance(ref_id, str) and _UUID_RE.match(ref_id.strip())):
            _issue(ev, "invalid_value", "ref_id 必须是 UUID 字符串", path="ref_id")
            return
        ref_id = ref_id.strip()
        pool = {
            "entity": {e["id"] for e in snapshot.entities},
            "location": {l["id"] for l in snapshot.locations},
            "ledger": {p["id"] for p in snapshot.plot_ledgers},
        }[ref_type]
        if ref_id not in pool:
            _issue(ev, "soft_ref_dangling",
                   f"ref_id 指向的{ {'entity': '实体', 'location': '地点', 'ledger': '伏笔'}[ref_type] }不存在（软挂接将悬空）",
                   severity="warning", path="ref_id")


def _validate_canon_node(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    if ev.action == "create":
        if not isinstance(data.get("label"), str) or not data.get("label", "").strip():
            _issue(ev, "missing_field", "create canon_node 缺少必填 label", path="label")
        if data.get("type") is not None and data["type"] not in CANON_TYPES:
            _issue(ev, "invalid_value", f"type 必须是 {sorted(CANON_TYPES)}", path="type")
        if data.get("visibility") is not None and data["visibility"] not in CANON_VISIBILITIES:
            _issue(ev, "invalid_value", "visibility 必须是 public/private/partial", path="visibility")
        _check_chapter_number_ref(ev, data.get("expected_reveal_chapter"), snapshot,
                                  "expected_reveal_chapter")
        _check_canon_soft_ref(ev, data, snapshot)
        ev.intent = {"fields": dict(data)}
    elif ev.action == "update":
        rid = _resolve_canon_ref(ev, ev.ref, evals, snapshot)
        if rid is None:
            return
        if rid not in {n["id"] for n in snapshot.canon_nodes} and not rid.startswith("new:"):
            if rid in snapshot.foreign_uuids:
                _issue(ev, "cross_book_ref", "引用的真相条目属于其他书")
            else:
                _issue(ev, "dangling_ref", f"真相条目 {rid} 不存在")
            return
        if data.get("type") is not None and data["type"] not in CANON_TYPES:
            _issue(ev, "invalid_value", f"type 必须是 {sorted(CANON_TYPES)}", path="type")
        if data.get("visibility") is not None and data["visibility"] not in CANON_VISIBILITIES:
            _issue(ev, "invalid_value", "visibility 必须是 public/private/partial", path="visibility")
        _check_chapter_number_ref(ev, data.get("expected_reveal_chapter"), snapshot,
                                  "expected_reveal_chapter")
        row = next((n for n in snapshot.canon_nodes if n["id"] == rid), None)
        if row is not None:
            _warn_if_no_change(ev, row, data)
            if row["visibility"] == "private" and data.get("visibility") in ("public", "partial"):
                _issue(ev, "visibility_disclosure", "秘密条目可见性放宽——请确认不构成泄密", severity="warning")
        _check_canon_soft_ref(ev, data, snapshot)
        ev.intent = {"canon_id": rid, "fields": dict(data)}
    else:  # delete
        rid = _resolve_canon_ref(ev, ev.ref, evals, snapshot)
        if rid is None:
            return
        if rid not in {n["id"] for n in snapshot.canon_nodes}:
            _issue(ev, "dangling_ref", f"真相条目 {rid} 不存在")
            return
        ev.intent = {"canon_id": rid}


def _validate_plot_ledger(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    if data.get("entry_type", "foreshadow") != "foreshadow":
        _issue(ev, "invalid_value", "plot_ledger 只承载伏笔（entry_type=foreshadow）；期待请用 expectation",
               path="entry_type")
    if data.get("status") is not None and data["status"] not in LEDGER_STATUSES:
        _issue(ev, "invalid_value", f"status 必须是 {sorted(LEDGER_STATUSES)}", path="status")
    for key in ("world_time_planted", "world_time_resolved"):
        v = data.get(key)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            _issue(ev, "invalid_value", f"{key} 必须是非负整数（连续日计数）", path=key)
    for key in ("chapter_id", "resolved_in_chapter_id"):
        v = data.get(key)
        if v is not None:
            ch = snapshot.chapter_by_ref(str(v).strip())
            if ch is None:
                _issue(ev, "dangling_ref", f"{key} 指向的章节不存在", path=key)

    def _resolve_ledger(ref: Any) -> Optional[str]:
        if isinstance(ref, dict):
            rid = _resolve_ref_key(ref, evals, ev, frozenset({"plot_ledger"}))
            if rid is None:
                _issue(ev, "dangling_ref", "ref_key 悬空")
            return rid
        if not isinstance(ref, str) or not ref.strip():
            _issue(ev, "invalid_ref", "plot_ledger 引用为空")
            return None
        ref = ref.strip()
        if _UUID_RE.match(ref):
            if ref not in {p["id"] for p in snapshot.plot_ledgers}:
                if ref in snapshot.foreign_uuids:
                    _issue(ev, "cross_book_ref", "引用的伏笔属于其他书")
                else:
                    _issue(ev, "dangling_ref", f"伏笔 {ref} 不存在")
                return None
            return ref
        by_key = [p for p in snapshot.plot_ledgers if p["ledger_key"] == ref]
        if by_key:
            if len(by_key) > 1:
                _issue(ev, "ambiguous_ref", f"ledger_key「{ref}」命中多行")
                return None
            return by_key[0]["id"]
        _issue(ev, "dangling_ref", f"找不到伏笔「{ref}」（UUID / ledger_key）")
        return None

    if ev.action == "create":
        if not isinstance(data.get("content"), str) or not data.get("content", "").strip():
            _issue(ev, "missing_field", "create plot_ledger 缺少必填 content", path="content")
            return
        ledger_key = data.get("ledger_key")
        if ledger_key in (None, ""):
            # 缺省 key 确定性生成（uuid5：同书+同操作+同内容 → preview/apply/
            # revalidate 三处完全一致，提案重放不漂移）
            ledger_key = "fs-" + _uuid.uuid5(
                _uuid.NAMESPACE_URL,
                f"setting-chat:plot-ledger:{snapshot.book_id}:{ev.op_id}:{data.get('content', '')}",
            ).hex[:16]
        elif not isinstance(ledger_key, str) or not ledger_key.strip():
            _issue(ev, "invalid_value", "ledger_key 必须是非空字符串", path="ledger_key")
            return
        if any(p["ledger_key"] == ledger_key for p in snapshot.plot_ledgers):
            _issue(ev, "duplicate_ledger_key", f"ledger_key「{ledger_key}」已存在（书内唯一）", path="ledger_key")
            return
        fields = {**data, "ledger_key": ledger_key}
        ev.intent = {"fields": fields}
    elif ev.action == "update":
        rid = _resolve_ledger(ev.ref)
        if rid is None:
            return
        row = next((p for p in snapshot.plot_ledgers if p["id"] == rid), None)
        if row is not None:
            _warn_if_no_change(ev, row, data)
        ev.intent = {"ledger_id": rid, "fields": dict(data)}
    else:
        rid = _resolve_ledger(ev.ref)
        if rid is None:
            return
        # canon overlay 软挂接（ref_type=ledger）：apply 时同事务连带清理
        overlays = [n for n in snapshot.canon_nodes
                    if n.get("ref_type") == "ledger" and n.get("ref_id") == rid]
        if overlays:
            _issue(ev, "overlay_cleanup",
                   f"删除将连带清理 {len(overlays)} 条挂接该伏笔的真相条目（同事务）",
                   severity="warning")
        ev.intent = {"ledger_id": rid}


def _validate_expectation(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """expectation 落点 = books.reader_mirror.expectations（不写 plot_ledgers）。"""
    data = ev.data
    if data.get("status") is not None and data["status"] not in EXPECTATION_STATUSES:
        _issue(ev, "invalid_value", f"status 必须是 {sorted(EXPECTATION_STATUSES)}", path="status")
    _check_chapter_number_ref(ev, data.get("expected_payoff_chapter"), snapshot,
                              "expected_payoff_chapter")
    expectations = snapshot.expectations()

    def _resolve(ref: Any) -> Optional[str]:
        if isinstance(ref, dict):
            _issue(ev, "invalid_ref", "expectation 引用不支持 ref_key（期待无本批 create 键语义时可用 id）")
            return None
        if not isinstance(ref, str) or not ref.strip():
            _issue(ev, "invalid_ref", "expectation 引用为空")
            return None
        ref = ref.strip()
        hits = [x for x in expectations if x.get("id") == ref]
        if hits:
            return ref
        _issue(ev, "dangling_ref", f"期待 {ref} 不存在（books.reader_mirror.expectations）")
        return None

    if ev.action == "create":
        if not isinstance(data.get("description"), str) or not data.get("description", "").strip():
            _issue(ev, "missing_field", "create expectation 缺少必填 description", path="description")
            return
        exp_id = data.get("id")
        if exp_id is not None and any(x.get("id") == exp_id for x in expectations):
            _issue(ev, "duplicate_expectation", f"期待 id「{exp_id}」已存在", path="id")
        ev.intent = {"fields": dict(data)}
    elif ev.action == "update":
        rid = _resolve(ev.ref)
        if rid is None:
            return
        row = next((x for x in expectations if x.get("id") == rid), None)
        if row is not None:
            _warn_if_no_change(ev, row, data)
        ev.intent = {"expectation_id": rid, "fields": dict(data)}
    else:
        rid = _resolve(ev.ref)
        if rid is None:
            return
        ev.intent = {"expectation_id": rid}


def _validate_worldview(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    if not isinstance(ev.data, dict) or not ev.data:
        _issue(ev, "empty_merge", "worldview merge 需要至少一个键值对")
        return
    current = snapshot.book.get("worldview_settings", {})
    if all(current.get(k) == v for k, v in ev.data.items()):
        _issue(ev, "no_change", "merge 后世界观无实际变化", severity="warning")
    ev.intent = {"merge": dict(ev.data)}


def _validate_chapter_outline(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """chapter_outline 只支持已存在章的 update（新建/删除/拆章走手编大纲表）。"""
    ref = ev.ref if not isinstance(ev.ref, dict) else None
    chapter_ref = ev.data.get("chapter") or ev.data.get("chapter_id") or ref
    if isinstance(chapter_ref, int) and not isinstance(chapter_ref, bool):
        chapter_ref = str(chapter_ref)
    if chapter_ref is None and isinstance(ev.data.get("chapter_number"), int):
        chapter_ref = str(ev.data["chapter_number"])
    if not isinstance(chapter_ref, str) or not chapter_ref.strip():
        _issue(ev, "invalid_ref", "缺少章节引用（ref UUID / chapter / chapter_number）")
        return
    chapter = snapshot.chapter_by_ref(chapter_ref.strip())
    if chapter is None:
        _issue(ev, "dangling_ref",
               f"章节「{chapter_ref}」不存在——chapter_outline 只能改已存在的章（新建/拆章走手编大纲表）")
        return
    fields = {}
    if "outline_text" in ev.data:
        if not isinstance(ev.data["outline_text"], (str, type(None))):
            _issue(ev, "invalid_value", "outline_text 必须是字符串", path="outline_text")
        fields["outline_text"] = ev.data["outline_text"]
    if "spine" in ev.data:
        if not isinstance(ev.data["spine"], dict):
            _issue(ev, "invalid_value", "spine 必须是对象 {intent, anchors}", path="spine")
        fields["spine"] = ev.data["spine"]
    if not fields:
        _issue(ev, "missing_field", "chapter_outline.update 需要至少 outline_text 或 spine 之一")
        return
    ev.intent = {"chapter_id": chapter["id"], "chapter_number": chapter["chapter_number"], "fields": fields}
    if all(chapter.get(k) == v for k, v in fields.items()):
        _issue(ev, "no_change", "章大纲更新后无实际变化", severity="warning")


def _validate_style_card(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    data = ev.data
    for frozen in STYLE_CARD_FROZEN_FIELDS:
        if frozen in data:
            _issue(ev, "frozen_field", f"字段 {frozen} 已冻结只读（意图旋钮退役），不可经对话修改", path=frozen)
    chapter_ref = data.get("chapter") or data.get("chapter_id")
    if chapter_ref is None and isinstance(data.get("chapter_number"), int):
        chapter_ref = str(data["chapter_number"])
    chapter = None
    if chapter_ref is not None:
        chapter = snapshot.chapter_by_ref(str(chapter_ref).strip())
        if chapter is None:
            _issue(ev, "dangling_ref", f"章节「{chapter_ref}」不存在（章级卡目标章）")
            return

    if chapter is None:
        # 书级卡：upsert 语义——无卡时允许作者经 AI 首次建立（before=默认空卡，
        # locked_keys 空集自然不拦）；有卡则受 locked_keys 保护
        card = next((s for s in snapshot.style_cards if s["chapter_id"] is None), None)
        locked = set((card or {}).get("locked_keys") or [])
        if "positive_profile" in data and isinstance(data["positive_profile"], dict):
            hit = sorted(set(data["positive_profile"].keys()) & locked)
            if hit:
                _issue(ev, "locked_key", f"画像字段已锁定，不可修改: {', '.join(hit)}（作者手动解锁后再试）",
                       path="positive_profile")
        ev.intent = {"card_id": card["id"] if card else None, "chapter_id": None,
                     "fields": {k: v for k, v in data.items()
                                if k not in ("chapter", "chapter_id", "chapter_number")}}
        if card is not None:
            _warn_if_no_change(ev, card, ev.intent["fields"])
        elif not ev.intent["fields"]:
            _issue(ev, "missing_field", "书级文风卡首次建立需要至少一个字段")
    else:
        # 章级特例卡：整卡覆盖语义（对齐 get_effective_card 统一入口）
        card = next((s for s in snapshot.style_cards if s["chapter_id"] == chapter["id"]), None)
        fields = {k: v for k, v in data.items() if k not in ("chapter", "chapter_id", "chapter_number")}
        if card is None:
            for required in ("positive_profile", "negative_list"):
                if required not in fields:
                    _issue(ev, "missing_field",
                           f"新建章级卡必须整卡数据（缺 {required}；章级卡=该章完整文风定义）", path=required)
        else:
            missing = [k for k in ("positive_profile", "negative_list") if k not in fields]
            if missing:
                _issue(ev, "missing_field",
                       f"章级卡更新必须整卡数据（缺 {', '.join(missing)}；章级=整卡覆盖语义，不与书级合并）")
            hit = sorted(set(fields.get("positive_profile", {}).keys()) & set(card["locked_keys"] or []))
            if hit:
                _issue(ev, "locked_key", f"画像字段已锁定: {', '.join(hit)}", path="positive_profile")
            _warn_if_no_change(ev, card, fields)
        ev.intent = {"card_id": card["id"] if card else None,
                     "chapter_id": chapter["id"], "fields": fields}


def _validate_texture_contracts(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    from backend.services.style.texture_contracts import CONTRACTS

    if not isinstance(ev.data, dict) or not ev.data:
        _issue(ev, "empty_update", "texture_contracts.update 需要至少一个契约键")
        return
    unknown = sorted(set(ev.data.keys()) - set(CONTRACTS.keys()))
    if unknown:
        _issue(ev, "unknown_contract_key",
               f"未知写作规矩键: {', '.join(unknown)}（可用: {', '.join(sorted(CONTRACTS.keys()))}）")
        return
    for key, value in ev.data.items():
        if not isinstance(value, dict) or ("body" in value and value["body"] is not None
                                           and not isinstance(value["body"], str)):
            _issue(ev, "invalid_value", f"{key} 的值必须是 {{body: 文本}}（body 传 null=恢复系统默认）", path=key)
    current = snapshot.book.get("texture_contracts", {})
    if all(current.get(k, {}).get("body") == (v.get("body") if isinstance(v, dict) else v)
           for k, v in ev.data.items()):
        _issue(ev, "no_change", "写作规矩更新后无实际变化", severity="warning")
    ev.intent = {"merge": {k: (v.get("body") if isinstance(v, dict) else v) for k, v in ev.data.items()}}


def _validate_style_sample(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """样本 intake 两种来源（§3.3）：A) 当次作者消息逐字子串；B) 章节文本定位。
    AI 自创/改写文本一律 fatal（采纳线不变量：AI 文本永不成为「这像我」的标尺）。"""
    data = ev.data
    has_content = "content" in data
    chapter_ref = data.get("chapter") or data.get("chapter_id")
    if chapter_ref is None and isinstance(data.get("chapter_number"), int):
        chapter_ref = str(data["chapter_number"])
    has_chapter = chapter_ref is not None
    if has_content == has_chapter:
        _issue(ev, "sample_source_invalid",
               "样本来源必须二选一：data.content（当次消息原文）或 chapter+start+length（既有章节定位）")
        return
    if has_content:
        content = data["content"]
        if not isinstance(content, str) or not content.strip():
            _issue(ev, "sample_source_invalid", "content 不能为空", path="content")
            return
        if not _is_verbatim_substring(content, author_message or ""):
            _issue(ev, "sample_not_verbatim",
                   "content 不是当次作者消息的逐字子串——只收作者原文，AI 改写/自创一律拒绝", path="content")
            return
        ev.intent = {"source": "message", "content": content}
        return
    # 来源 B：章节定位
    chapter = snapshot.chapter_by_ref(str(chapter_ref).strip())
    if chapter is None:
        _issue(ev, "dangling_ref", f"章节「{chapter_ref}」不存在（样本定位源）")
        return
    start, length = data.get("start"), data.get("length")
    if not isinstance(start, int) or not isinstance(length, int) or start < 0 or length <= 0:
        _issue(ev, "sample_source_invalid", "start/length 必须是非负整数/正整数", path="start")
        return
    text = _chapter_plain_text(chapter)
    if start + length > len(text):
        _issue(ev, "sample_out_of_range",
               f"章节文本越界：start+length={start + length} 超出文本长度 {len(text)}", path="length")
        return
    ev.intent = {"source": "chapter", "chapter_id": chapter["id"],
                 "start": start, "length": length, "chapter_number": chapter["chapter_number"]}


def _is_verbatim_substring(content: str, message: str) -> bool:
    """逐字子串硬闸；换行/空格差异容忍（去空白后比对，标点不同=改写判废）。"""
    if content in message:
        return True
    strip = lambda s: re.sub(r"\s+", "", s)
    return strip(content) in strip(message)


def _chapter_plain_text(chapter: Dict[str, Any]) -> str:
    from backend.services.utils.html_text import html_to_plain

    raw = chapter.get("content_text") or chapter.get("draft_text") or ""
    try:
        return html_to_plain(raw)
    except Exception:
        return raw


# ---- 范围复核新增三件 ----

def _validate_book_meta(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """book_meta.update：仅 genre / core_motifs_taboos（title 不动——手编）。"""
    fields = {k: v for k, v in ev.data.items() if k in ("genre", "core_motifs_taboos")}
    if not fields:
        _issue(ev, "missing_field", "book_meta.update 需要至少 genre 或 core_motifs_taboos 之一")
        return
    for k, v in fields.items():
        if v is not None and not isinstance(v, str):
            _issue(ev, "invalid_value", f"{k} 必须是字符串或 null", path=k)
    if all(snapshot.book.get(k) == v for k, v in fields.items()):
        _issue(ev, "no_change", "书籍元信息更新后无实际变化", severity="warning")
    ev.intent = {"fields": fields}


def _validate_map_scale(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """map_scale：update=整体改写 / merge=键级（refs 按 label 去重追加或替换）。

    结构校验（计划书 §6）：refs 元素必须含 ax/ay/bx/by 数值坐标 + days_foot
    正数 + label 文本；detour_factor ∈ [1,10]；modes 键必须是非空字符串。
    """
    data = ev.data
    if not any(k in data for k in ("refs", "detour_factor", "modes")):
        _issue(ev, "missing_field", "map_scale 操作需要 refs / detour_factor / modes 至少之一")
        return

    def _check_refs(refs, path_prefix="refs") -> bool:
        if not isinstance(refs, list):
            _issue(ev, "map_scale_invalid", f"{path_prefix} 必须是标定锚数组", path=path_prefix)
            return False
        for i, ref in enumerate(refs):
            if not isinstance(ref, dict):
                _issue(ev, "map_scale_invalid", f"{path_prefix}[{i}] 必须是对象", path=f"{path_prefix}[{i}]")
                return False
            coords_ok = all(
                isinstance(ref.get(k), (int, float)) and not isinstance(ref.get(k), bool)
                for k in ("ax", "ay", "bx", "by")
            )
            days = ref.get("days_foot")
            days_ok = isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0
            label_ok = isinstance(ref.get("label"), str) and ref.get("label", "").strip()
            if not (coords_ok and days_ok and label_ok):
                _issue(ev, "map_scale_invalid",
                       f"{path_prefix}[{i}] 结构非法（需 ax/ay/bx/by 数值、days_foot 正数、label 文本）",
                       path=f"{path_prefix}[{i}]")
                return False
        return True

    detour = data.get("detour_factor")
    if detour is not None and (
        not isinstance(detour, (int, float)) or isinstance(detour, bool) or not (1 <= detour <= 10)
    ):
        _issue(ev, "map_scale_invalid", "detour_factor 必须是 [1,10] 区间的数值", path="detour_factor")
        return
    modes = data.get("modes")
    if modes is not None:
        if not isinstance(modes, dict) or not all(isinstance(k, str) and k.strip() for k in modes):
            _issue(ev, "map_scale_invalid", "modes 必须是对象且键为非空字符串", path="modes")
            return
        if not all(_is_num(v) and v > 0 for v in modes.values()):
            _issue(ev, "map_scale_invalid", "modes 的值必须是正数（速度/日距）", path="modes")
            return
    refs = data.get("refs")
    if refs is not None and not _check_refs(refs):
        return

    current = snapshot.book.get("map_scale") or {}
    if ev.action == "update":
        # 整体改写：data 即新 map_scale（未提及键清除——与手编标定工具同语义）
        ev.intent = {"mode": "replace", "value": dict(data)}
        if current == dict(data):
            _issue(ev, "no_change", "比例尺标定更新后无实际变化", severity="warning")
    else:  # merge：键级合并；refs 按 label 去重（撞名=替换，预览明示）
        merged_refs = list(current.get("refs") or [])
        if refs is not None:
            for new_ref in refs:
                merged_refs = [r for r in merged_refs if r.get("label") != new_ref.get("label")]
                merged_refs.append(dict(new_ref))
        merged = dict(current)
        if refs is not None:
            merged["refs"] = merged_refs
        if detour is not None:
            merged["detour_factor"] = detour
        if modes is not None:
            merged_modes = dict(merged.get("modes") or {})
            merged_modes.update(modes)
            merged["modes"] = merged_modes
        ev.intent = {"mode": "merge", "value": merged}
        if len(merged.get("refs") or []) > 5:
            _issue(ev, "map_scale_invalid",
                   f"merge 后标定锚共 {len(merged['refs'])} 个，超过上限 5", path="refs")
        if current == merged:
            _issue(ev, "no_change", "比例尺标定合并后无实际变化", severity="warning")


def _validate_cliche_exemptions(ev: OpEval, evals, snapshot: BookSnapshot, author_message: str):
    """cliche_exemptions：update=整体替换 / merge=并集只增不删（删条目走手编或 update）。

    pattern 必须能对上既有 SystemCliche 库的 pattern 集（防 AI 编造不存在的
    陈词条目）；merge 后列表去重保序。
    """
    exemptions = ev.data.get("exemptions")
    if not isinstance(exemptions, list):
        _issue(ev, "invalid_value", "exemptions 必须是字符串数组", path="exemptions")
        return
    known = set(snapshot.book.get("cliche_patterns") or [])
    for i, item in enumerate(exemptions):
        if not isinstance(item, str) or not item.strip():
            _issue(ev, "invalid_value", f"exemptions[{i}] 必须是非空字符串 pattern", path=f"exemptions[{i}]")
            return
        if known and item not in known:
            _issue(ev, "unknown_cliche_pattern",
                   f"exemptions[{i}]「{item}」不在系统陈词库中（防 AI 编造不存在的条目）",
                   path=f"exemptions[{i}]")
            return
    current = list(snapshot.book.get("style_cliche_exemptions", []) or [])
    if ev.action == "update":
        merged = list(dict.fromkeys([str(p) for p in exemptions]))
    else:  # merge：并集只增不删
        merged = list(dict.fromkeys(current + [str(p) for p in exemptions]))
    if merged == current:
        _issue(ev, "no_change", "豁免清单更新后无实际变化", severity="warning")
    ev.intent = {"exemptions": merged}


_TARGET_HANDLERS = {
    "world_entity": _validate_world_entity,
    "world_location": _validate_world_location,
    "relation": _validate_relation,
    "world_event": _validate_world_event,
    "canon_node": _validate_canon_node,
    "plot_ledger": _validate_plot_ledger,
    "expectation": _validate_expectation,
    "worldview": _validate_worldview,
    "chapter_outline": _validate_chapter_outline,
    "style_card": _validate_style_card,
    "texture_contracts": _validate_texture_contracts,
    "style_sample": _validate_style_sample,
    "book_meta": _validate_book_meta,
    "map_scale": _validate_map_scale,
    "cliche_exemptions": _validate_cliche_exemptions,
}


# ============================================================
# 批级：地点 parent 链成环检测（存量 + 本批）
# ============================================================

def _check_location_cycles(evals: List[OpEval], snapshot: BookSnapshot):
    # 现有边 + 本批 create/update 的 parent 边
    edges: Dict[str, str] = {l["id"]: l["parent_id"] for l in snapshot.locations if l["parent_id"]}
    new_ids = set()
    for ev in evals:
        if ev.target != "world_location" or ev.has_error:
            continue
        if ev.action == "create":
            nid = f"new:{ev.key}" if ev.key else f"new:{ev.op_id}"
            new_ids.add(nid)
            if ev.intent.get("parent_id"):
                edges[nid] = ev.intent["parent_id"]
        elif ev.action == "update" and ev.intent.get("location_id"):
            lid = ev.intent["location_id"]
            pid = ev.intent.get("parent_id")
            if pid == "__keep__":
                continue
            if pid is None:
                edges.pop(lid, None)
            else:
                edges[lid] = pid
    for ev in evals:
        if ev.target != "world_location" or ev.action != "update" or ev.has_error:
            continue
        lid = ev.intent.get("location_id")
        if not lid or ev.intent.get("parent_id") in (None, "__keep__"):
            continue
        # 从新 parent 沿链走，撞到自己即成环
        seen = {lid}
        cur = edges.get(ev.intent["parent_id"])
        while cur is not None:
            if cur in seen:
                _issue(ev, "location_cycle", "地点 parent 链将构成环（沿存量+本批边检测到回边）", path="parent")
                break
            seen.add(cur)
            cur = edges.get(cur)


def evaluate(ops, snapshot, author_message, domain) -> EvalResult:
    """对外统一入口（preview 与 apply 共用；纯函数）。"""
    return evaluate_operations(ops, snapshot, author_message, domain)
