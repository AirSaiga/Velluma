# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——纯状态/预算/接缝逻辑（无 IO，单测对拍面）。

唯一权威：状态机枚举与转移合法性、场景预算确定性归一、正文 HTML 追加
接缝与转义、检查点 hash、LLM 规范 JSON 的结构校验。IO 与编排见同包
service.py / runner.py，prompt 见 prompts.py。
"""
from __future__ import annotations

import hashlib
import html as _html
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.services.utils.html_text import html_to_plain
from backend.services.utils.json_safe import parse_json_safe

# ============================================================
# 状态机
# ============================================================

STATUS_CREATED = "created"
STATUS_CONTRACT_REVIEW = "contract_review"
STATUS_STYLE_REVIEW = "style_review"
STATUS_WRITING = "writing"
STATUS_AUDITING = "auditing"
STATUS_COMPLETED = "completed"
STATUS_COMPLETED_WARNINGS = "completed_with_warnings"
STATUS_CANCELLED = "cancelled"
STATUS_FAILED = "failed"
STATUS_INTERRUPTED = "interrupted"

ALL_STATUSES = (
    STATUS_CREATED, STATUS_CONTRACT_REVIEW, STATUS_STYLE_REVIEW,
    STATUS_WRITING, STATUS_AUDITING, STATUS_COMPLETED,
    STATUS_COMPLETED_WARNINGS, STATUS_CANCELLED, STATUS_FAILED,
    STATUS_INTERRUPTED,
)

# 可恢复（resume）的终态/中断态
RESUMABLE_STATUSES = (STATUS_FAILED, STATUS_INTERRUPTED, STATUS_CANCELLED)
# 后台任务存续态（lifespan 启动时这些状态的 run 标记 interrupted）
ACTIVE_STATUSES = (STATUS_WRITING, STATUS_AUDITING)
# 运行中（不可再 start/cancel 幂等语义在此判）
RUNNING_STATUSES = (STATUS_WRITING, STATUS_AUDITING)

# 允许 prepare 的状态（可重复 prepare 刷新方案）
PREPARABLE_STATUSES = (STATUS_CREATED, STATUS_CONTRACT_REVIEW)
# 允许 audition 的状态
AUDITIONABLE_STATUSES = (STATUS_CONTRACT_REVIEW, STATUS_STYLE_REVIEW)
# 允许 cancel 的状态（活跃态或可恢复态）
CANCELLABLE_STATUSES = (
    STATUS_CREATED, STATUS_CONTRACT_REVIEW, STATUS_STYLE_REVIEW,
    STATUS_WRITING, STATUS_AUDITING,
    STATUS_FAILED, STATUS_INTERRUPTED,
)
# 允许局部修订（收紧/放慢候选）的状态：只在完稿后（剧情地图工作台 MVP）
REVISE_STATUSES = (STATUS_COMPLETED, STATUS_COMPLETED_WARNINGS)

# 局部修订候选状态（story_state.revisions[].status）
REVISION_PENDING = "pending"
REVISION_APPLIED = "applied"
REVISION_MODES = ("tighten", "expand")

TARGET_CHARS_MIN = 6000
TARGET_CHARS_MAX = 20000

# 场景数与单场预算边界（prepare 归一用；LLM 越界即确定性钳制）
MIN_SCENES = 2
MAX_SCENES = 14
MIN_SCENE_BUDGET = 400
MAX_SCENE_BUDGET = 4000
# 末场预留：归一后末场预算下限占比（结局不能被前面挤干）
FINAL_SCENE_MIN_RATIO = 0.12


def validate_brief(brief: Optional[dict]) -> Dict[str, Any]:
    """校验前置故事约定。不合法抛 ValueError（路由层转 422）。

    premise 必填非空；target_chars 必填且在 [6000, 20000]；可选键
    title/ending/pov/must_include/forbidden/ai_freedom 原样透传。
    """
    if not isinstance(brief, dict):
        raise ValueError("brief 必须是对象")
    premise = str(brief.get("premise") or "").strip()
    if not premise:
        raise ValueError("brief.premise 必填")
    try:
        target = int(brief.get("target_chars"))
    except (TypeError, ValueError):
        raise ValueError("brief.target_chars 必须是整数")
    if not (TARGET_CHARS_MIN <= target <= TARGET_CHARS_MAX):
        raise ValueError(
            f"brief.target_chars 必须在 {TARGET_CHARS_MIN}..{TARGET_CHARS_MAX} 之间"
        )
    out: Dict[str, Any] = {"premise": premise, "target_chars": target}
    for key in ("title", "ending", "pov", "ai_freedom"):
        val = brief.get(key)
        if isinstance(val, str) and val.strip():
            out[key] = val.strip()
    # ai_freedom 前端契约是 string[]（自由度说明逐条）；列表优先，单串兜底
    if "ai_freedom" not in out and isinstance(brief.get("ai_freedom"), (list, tuple)):
        items = [str(v).strip() for v in brief["ai_freedom"] if str(v).strip()]
        if items:
            out["ai_freedom"] = items
    for key in ("must_include", "forbidden"):
        val = brief.get(key)
        if isinstance(val, (list, tuple)):
            items = [str(v).strip() for v in val if str(v).strip()]
            if items:
                out[key] = items
    return out


# ============================================================
# 计划归一（确定性预算：场景数/单场预算有界、和恒等于 target、末场预留）
# ============================================================

def _scene_id(i: int) -> str:
    return f"scene_{i + 1}"


# 场景叙述字段：归一化必须透传（API/前端契约；LLM 缺字段=作者编辑补）
_SCENE_PASSTHROUGH_FIELDS = (
    "pov", "entry_state", "exit_state", "must_include", "withhold", "scene_type",
)


# ============================================================
# 内容卡（plan.scenes[i].content_cards，剧情地图工作台 MVP）
# ============================================================

# 四类内容卡；界面中文标签（前端同口径）。分类只是本作品的编辑视图，
# 不升级为 World 正式事实。
CARD_KINDS = ("plot", "reaction", "atmosphere", "transition")
CARD_KIND_LABELS = {
    "plot": "推进", "reaction": "反应", "atmosphere": "氛围", "transition": "过渡",
}
# 卡片派生 beat 时的前缀：推进不加前缀（与旧 beats 形态一致），其余带中文类型
_CARD_BEAT_PREFIX = {
    "plot": "", "reaction": "反应·", "atmosphere": "氛围·", "transition": "过渡·",
}
# 卡片已知字段（其余键防御式透传，不静默丢）
_CARD_FIELDS = {
    "id", "kind", "title", "summary", "participants", "change", "function", "preserve",
}


def _clean_scalar_text(val: Any) -> str:
    """LLM/作者提交的文本字段清洗：str strip；数字转字；字符串列表拼「；」；其余形态丢弃。"""
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, bool):
        return ""
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (list, tuple)):
        items = [str(v).strip() for v in val if isinstance(v, (str, int, float)) and str(v).strip()]
        return "；".join(items)
    return ""


def _clean_str_list(raw: Any) -> List[str]:
    if isinstance(raw, str):
        raw = re.split(r"[\n;；]", raw)
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[str] = []
    for v in raw:
        s = _clean_scalar_text(v)
        if s and s not in out:
            out.append(s)
    return out


def _clean_participants(raw: Any) -> List[Dict[str, Any]]:
    """参与者：{name, action}；接受「姓名：行为」字符串形态；只有姓名与行为，
    不复制世界实体档案（额外的 entity/ref 键原样携带，不强制）。"""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[Dict[str, Any]] = []
    for p in raw:
        if isinstance(p, str):
            s = p.strip()
            if not s:
                continue
            if "：" in s:
                name, action = s.split("：", 1)
            elif ":" in s:
                name, action = s.split(":", 1)
            else:
                name, action = s, ""
            p = {"name": name.strip(), "action": action.strip()}
        if not isinstance(p, dict):
            continue
        name = _clean_scalar_text(p.get("name"))
        if not name:
            continue
        item: Dict[str, Any] = {"name": name}
        action = _clean_scalar_text(p.get("action"))
        if action:
            item["action"] = action
        for key, val in p.items():
            if key in ("name", "action") or val is None or val == "":
                continue
            item[str(key)] = val
        out.append(item)
    return out


def _card_id(raw: Any, scene_no: int, n: int, used: set) -> str:
    """卡片 id：合法且场内唯一则保留，否则重排为 card_{场}_{序}。"""
    cid = _clean_scalar_text(raw)
    if cid and cid not in used:
        used.add(cid)
        return cid
    base = f"card_{scene_no:02d}_{n + 1:02d}"
    cid = base
    k = 1
    while cid in used:
        k += 1
        cid = f"{base}_{k}"
    used.add(cid)
    return cid


def normalize_content_cards(raw: Any, scene_no: int = 1) -> List[Dict[str, Any]]:
    """内容卡归一（防御式，不编造）：四类之外一律按 plot；缺标题取摘要首句；
    既无标题又无摘要的空卡丢弃；空字段不落键；未知字段原样透传。"""
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[Dict[str, Any]] = []
    used: set = set()
    for n, item in enumerate(raw):
        if isinstance(item, str):
            item = {"kind": "plot", "title": item}
        if not isinstance(item, dict):
            continue
        kind = _clean_scalar_text(item.get("kind")).lower()
        if kind not in CARD_KINDS:
            kind = "plot"
        title = _clean_scalar_text(item.get("title"))
        summary = _clean_scalar_text(item.get("summary"))
        if not title:
            if not summary:
                continue
            title = summary[:30]
        card: Dict[str, Any] = {
            "id": _card_id(item.get("id"), scene_no, n, used),
            "kind": kind,
            "title": title,
        }
        if summary and summary != title:
            card["summary"] = summary
        participants = _clean_participants(item.get("participants"))
        if participants:
            card["participants"] = participants
        for field in ("change", "function"):
            val = _clean_scalar_text(item.get(field))
            if val:
                card[field] = val
        preserve = _clean_str_list(item.get("preserve"))
        if preserve:
            card["preserve"] = preserve
        for key, val in item.items():
            if key in _CARD_FIELDS or key in card:
                continue
            if val is None or val == "" or val == []:
                continue
            card[str(key)] = val
        out.append(card)
    return out


def beat_of_card(card: Dict[str, Any]) -> str:
    """单卡 → beat 文本（喂逐场 prompt 的「本场要点」）。

    形态：`[类型·]标题[：摘要][（姓名：行为；…）]`——推进卡不加前缀，与旧
    beats 形态一致；类型前缀让模型知道「这是氛围/过渡，不必强推剧情」。
    """
    kind = card.get("kind") if card.get("kind") in CARD_KINDS else "plot"
    text = f"{_CARD_BEAT_PREFIX[kind]}{card.get('title', '')}"
    summary = str(card.get("summary") or "").strip()
    if summary and summary != card.get("title"):
        text += f"：{summary}"
    parts = []
    for p in card.get("participants") or []:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        action = str(p.get("action") or "").strip()
        parts.append(f"{p['name']}：{action}" if action else str(p["name"]))
    if parts:
        text += f"（{'；'.join(parts)}）"
    return text


def beats_from_cards(cards: Any) -> List[str]:
    """卡片列表 → beats（卡片是唯一权威：保存/prepare 后 beats 与卡片一致）。"""
    if not isinstance(cards, (list, tuple)):
        return []
    return [beat_of_card(c) for c in cards if isinstance(c, dict)]


def normalize_plan(
    plan: Any,
    target_chars: int,
) -> Dict[str, Any]:
    """把 LLM 产出/作者编辑的 plan 规整为确定性形态（不信任 LLM 算术）。

    - scenes 截断到 [MIN_SCENES, MAX_SCENES]（超长截尾、过少报错）；
    - 场景 id 唯一化：缺失/重复 id 一律重排为 scene_N；
    - 每场字数预算（接受 LLM 的 budget_chars 输入）钳到单场界内，输出键
      统一为 target_chars；
    - 末场预算保底 target×FINAL_SCENE_MIN_RATIO（先保末场，再分配其余）；
    - 归一后各场预算和**恒等于** target_chars（最大余数法分配，纯确定性）；
    - 叙述字段（title/goal/beats + pov/entry_state/exit_state/must_include/
      withhold/scene_type）逐场透传；plan 顶层其他元数据原样保留；
    - content_cards（剧情地图内容卡）原样透传归一：带卡的场 beats 由卡片派生
      （卡片是唯一权威，含显式空列表=作者删光了卡）；不带 content_cards 键的
      旧场 beats 原样保留、不注入任何卡片（不编造氛围/反应）。

    场景列表为空/非列表 → ValueError（调用方返回可见错误，不写假方案）。
    """
    if not isinstance(plan, dict):
        raise ValueError("plan 必须是对象")
    raw_scenes = plan.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("plan.scenes 必须是非空数组")
    scenes: List[Dict[str, Any]] = []
    for i, s in enumerate(raw_scenes[:MAX_SCENES]):
        if not isinstance(s, dict):
            s = {}
        entry: Dict[str, Any] = {
            "id": _scene_id(i),
            "title": str(s.get("title") or "").strip() or f"第 {i + 1} 场",
            "goal": str(s.get("goal") or "").strip(),
            "beats": _clean_beats(s.get("beats")),
        }
        # 内容卡：键在场即卡片权威（含空列表）；键缺省=旧 run，beats 不动
        if "content_cards" in s and isinstance(s.get("content_cards"), (list, tuple, dict)):
            cards = normalize_content_cards(s.get("content_cards"), scene_no=i + 1)
            entry["content_cards"] = cards
            entry["beats"] = beats_from_cards(cards)
        for field in _SCENE_PASSTHROUGH_FIELDS:
            val = s.get(field)
            if val is None or val == "" or val == []:
                continue
            if isinstance(val, (str, int, float, bool)):
                entry[field] = val
            elif isinstance(val, (list, tuple)):
                items = [v for v in val if v not in (None, "")]
                if items:
                    entry[field] = items
            elif isinstance(val, dict):
                entry[field] = val
        # 其余未知场景键防御式透传（前端/未来增强字段不静默丢）
        _handled = {"id", "title", "goal", "beats", "budget_chars", "target_chars",
                    "content_cards", *_SCENE_PASSTHROUGH_FIELDS}
        for key, val in s.items():
            if key in _handled or key in entry:
                continue
            if val is None or val == "" or val == []:
                continue
            entry[key] = val
        raw_budget = s.get("budget_chars", s.get("target_chars"))
        try:
            entry["_raw_budget"] = max(0, int(raw_budget))
        except (TypeError, ValueError):
            entry["_raw_budget"] = 0
        scenes.append(entry)
    if len(scenes) < MIN_SCENES:
        raise ValueError(f"plan.scenes 至少 {MIN_SCENES} 场")

    budgets = _allocate_budgets(
        [s.pop("_raw_budget") for s in scenes], target_chars
    )
    for s, b in zip(scenes, budgets):
        s["target_chars"] = b
    out = {k: v for k, v in plan.items() if k != "scenes"}
    out["scenes"] = scenes
    return out


def _clean_beats(raw: Any) -> List[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    return [str(b).strip() for b in raw if str(b).strip()]


def _allocate_budgets(raw_budgets: Sequence[int], target: int) -> List[int]:
    """确定性预算分配：和恒等于 target；末场保底；单场有界。

    算法：末场保底 = min(max(MIN_SCENE_BUDGET, target×ratio), target 的
    合理份额)；其余场按 LLM 原始预算比例（全零则均分）用最大余数法分完
    剩余额度，再各自钳到单场界内；钳制产生的零头按「有空间的场」顺序
    吸收，仍无法吸收（理论不可能：上界和 ≥ target）时堆给末场。
    """
    n = len(raw_budgets)
    final_floor = int(target * FINAL_SCENE_MIN_RATIO)
    final_floor = min(max(final_floor, MIN_SCENE_BUDGET), target - (n - 1) * MIN_SCENE_BUDGET)
    rest_target = target - final_floor
    weights = [max(0, int(b)) for b in raw_budgets[:-1]]
    if sum(weights) <= 0:
        weights = [1] * (n - 1)
    # 最大余数法：先整除分，再把余数按小数部分大小补 1
    base = [rest_target * w // sum(weights) for w in weights]
    remain = rest_target - sum(base)
    fracs = sorted(
        range(n - 1),
        key=lambda i: (-(rest_target * weights[i] / sum(weights) - base[i]), i),
    )
    for i in fracs[:remain]:
        base[i] += 1
    # 钳到单场界内（先保下限，超上限的削掉）
    budgets = [min(max(b, MIN_SCENE_BUDGET), MAX_SCENE_BUDGET) for b in base]
    final = min(max(target - sum(budgets), MIN_SCENE_BUDGET), MAX_SCENE_BUDGET)
    budgets.append(final)
    # 吸收钳制零头（保持和恒等）
    diff = target - sum(budgets)
    order = list(range(n - 1)) + [n - 1]
    for i in order:
        if diff == 0:
            break
        if diff > 0:
            room = MAX_SCENE_BUDGET - budgets[i]
            take = min(room, diff)
            budgets[i] += take
            diff -= take
        else:
            room = budgets[i] - MIN_SCENE_BUDGET
            take = min(room, -diff)
            budgets[i] -= take
            diff += take
    if diff != 0:
        # 理论不可达（界内容量必大于 target）；防御式堆给末场保和恒等
        budgets[-1] += diff
    return budgets


def normalize_contract(contract: Any) -> Dict[str, Any]:
    """story_contract 结构规整：防御式逐键清洗但**不丢字段**。

    作者编辑与 LLM 产出的结构化字段（protagonist/conflict/setting/
    ai_freedom/must_include/forbidden/characters/questions…）全部保留；
    清洗规则：None/空串/空列表丢弃，str strip，list/tuple 逐项清洗，
    dict 递归一层清洗，其余 JSON 标量原样。
    """
    if not isinstance(contract, dict):
        raise ValueError("story_contract 必须是对象")

    def _clean(val: Any) -> Any:
        if val is None:
            return None
        if isinstance(val, str):
            val = val.strip()
            return val or None
        if isinstance(val, bool) or isinstance(val, (int, float)):
            return val
        if isinstance(val, (list, tuple)):
            items = [_clean(v) for v in val]
            items = [v for v in items if v is not None]
            return items or None
        if isinstance(val, dict):
            cleaned = {str(k): v for k, v in val.items() if _clean(v) is not None}
            return cleaned or None
        return val  # 未知 JSON 标量形态：原样保留，不静默丢

    out: Dict[str, Any] = {}
    for key, val in contract.items():
        cleaned = _clean(val)
        if cleaned is not None:
            out[str(key)] = cleaned
    return out


def parse_prepare_output(text: str) -> Optional[Dict[str, Any]]:
    """解析 prepare 的 LLM JSON 输出（容错三段降级复用 json_safe）。

    期望形态：{"story_contract": {...}, "plan": {"scenes": [...]},
    "questions": [...]}。只做解析与顶层形态判定，不做预算归一。
    """
    data = parse_json_safe(text)
    if not isinstance(data, dict):
        return None
    contract = data.get("story_contract")
    plan = data.get("plan")
    if not isinstance(contract, dict) or not isinstance(plan, dict):
        return None
    return {
        "story_contract": contract,
        "plan": plan,
        "questions": data.get("questions") if isinstance(data.get("questions"), list) else [],
    }


# ============================================================
# 正文接缝：转义 + 段落化 + 追加；检查点 hash；字数
# ============================================================

def scene_text_to_html(text: str) -> str:
    """场正文纯文本 → 画布 HTML：逐段转义后包 <p>。

    段落按空行切分；单换行保留为段内 <br>。转义是硬要求——LLM 产出可能
    含 <>& 等字符，不转义会污染编辑器文档结构。
    """
    text = (text or "").strip()
    if not text:
        return ""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    parts = []
    for p in paragraphs:
        escaped = _html.escape(p, quote=False).replace("\n", "<br>")
        parts.append(f"<p>{escaped}</p>")
    return "\n".join(parts)


def append_scene_html(existing_html: Optional[str], scene_html: str) -> str:
    """把一场的 HTML 追加到 Chapter.content_text（唯一正文，永不覆盖）。

    接缝：已有正文以行尾收束时直接换行拼接；空稿直接落。返回新全文。
    """
    existing = (existing_html or "").strip()
    scene_html = (scene_html or "").strip()
    if not scene_html:
        return existing
    if not existing:
        return scene_html
    return existing + "\n" + scene_html


def scene_html_range(existing_html: Optional[str], scene_html: str) -> Tuple[int, int]:
    """一场追加后的 [html_start, html_end)——Chapter HTML 字符串偏移（码点）。

    与 append_scene_html 同一套接缝规则（先 strip 再以 "\\n" 相接），保证
    `new_content[start:end] == scene_html.strip()`。偏移只代表当次生成稿：
    作者后续手编正文时它不再可信（消费方须先过检查点 hash）。
    """
    existing = (existing_html or "").strip()
    scene_html = (scene_html or "").strip()
    if not scene_html:
        n = len(existing)
        return n, n
    start = len(existing) + (1 if existing else 0)
    return start, start + len(scene_html)


def scene_html_to_plain(scene_html: Optional[str]) -> str:
    """场 HTML → 可再入模型的纯文本：剥标签后还原实体。

    与 scene_text_to_html 互为往返（生成稿只有 <p>/<br> 与转义实体）：
    不还原实体会让「&lt;」二次转义成「&amp;lt;」。
    """
    return _html.unescape(html_to_plain(scene_html))


def read_scene_html(content_html: Optional[str], scene_rec: Any) -> Optional[str]:
    """按 story_state 场记录里的偏移取该场原文；无偏移/越界/倒置 → None（不伪造范围）。"""
    if not isinstance(scene_rec, dict):
        return None
    start, end = scene_rec.get("html_start"), scene_rec.get("html_end")
    if not isinstance(start, int) or not isinstance(end, int) or isinstance(start, bool):
        return None
    content = content_html or ""
    if start < 0 or end < start or end > len(content):
        return None
    return content[start:end]


def content_hash(content_html: Optional[str]) -> str:
    """检查点 hash：正文（剥 HTML 前的原始 HTML）的 SHA-256。

    用原始 HTML 而非纯文本——作者在编辑器里的任何改动（哪怕纯文本等价，
    如加粗）都应触发 hash 防覆盖闸。
    """
    return hashlib.sha256((content_html or "").encode("utf-8")).hexdigest()


def count_chars(content_html: Optional[str]) -> int:
    """正文字数口径：剥 HTML 后的纯文本长度（同一把尺子的消费姿势）。"""
    return len(html_to_plain(content_html))


# ============================================================
# story_state（逐场检查点）形态助手
# ============================================================

def new_story_state() -> Dict[str, Any]:
    return {
        "scenes": {},           # scene_id → {status, attempts, sample_ids, chars, summary[, html_start, html_end]}
        "scene_summaries": [],  # 按完成序的摘要
        "generated_chars": 0,
        "checkpoint": {"scene_index": 0, "content_hash": content_hash("")},
        "revisions": [],        # 局部修订候选（剧情地图工作台：pending/applied 审计）
    }


def ensure_story_state(raw: Any) -> Dict[str, Any]:
    """读取库里的 story_state 并防御式补齐缺键（老行/异常形态不炸）。

    返回深拷贝：JSONB 列不追踪就地变更，调用方改嵌套键后必须整体回赋；
    深拷贝保证「改前/改后」对象不等，ORM 才会把 story_state 写进 UPDATE。
    """
    import copy

    state = copy.deepcopy(raw) if isinstance(raw, dict) else {}
    state.setdefault("scenes", {})
    if not isinstance(state.get("scenes"), dict):
        state["scenes"] = {}
    state.setdefault("scene_summaries", [])
    if not isinstance(state.get("scene_summaries"), list):
        state["scene_summaries"] = []
    state.setdefault("generated_chars", 0)
    state.setdefault("checkpoint", {"scene_index": 0, "content_hash": content_hash("")})
    state.setdefault("revisions", [])
    if not isinstance(state.get("revisions"), list):
        state["revisions"] = []
    return state


def record_scene_done(
    state: Dict[str, Any],
    scene_id: str,
    *,
    sample_ids: Sequence[str],
    attempts: int,
    chars: int,
    summary: str,
    new_hash: str,
    scene_index: int,
    html_start: Optional[int] = None,
    html_end: Optional[int] = None,
) -> Dict[str, Any]:
    """纯函数：把一场的完成态写进 story_state（调用方负责落库）。

    html_start/html_end（可选）：该场在 Chapter HTML 里的码点偏移，供剧情地图
    按场定位原文；旧 run 无偏移时消费方降级（摘要+全文入口），不伪造范围。
    """
    state = ensure_story_state(state)
    rec: Dict[str, Any] = {
        "status": "done",
        "attempts": attempts,
        "sample_ids": list(sample_ids),
        "chars": chars,
        "summary": summary,
    }
    if (
        isinstance(html_start, int) and isinstance(html_end, int)
        and 0 <= html_start <= html_end
    ):
        rec["html_start"] = html_start
        rec["html_end"] = html_end
    state["scenes"][scene_id] = rec
    state["scene_summaries"].append(summary)
    state["generated_chars"] = int(state.get("generated_chars", 0)) + chars
    state["checkpoint"] = {
        "scene_index": scene_index,
        "content_hash": new_hash,
    }
    return state


def checkpoint_matches(state: Dict[str, Any], current_content_html: Optional[str]) -> bool:
    """启动/恢复闸：仅当「全新 run 的空检查点 + 空稿」或「hash 完全一致」。

    作者删光正文 ≠ 回到起点：检查点已有进度（scene_index>0 或
    generated_chars>0）而正文为空 = 作者破坏了检查点，视为冲突拒绝续写
    （防从第 0 场重复追加/重生成）。
    """
    state = ensure_story_state(state)
    checkpoint = state.get("checkpoint") or {}
    has_progress = (
        int(checkpoint.get("scene_index") or 0) > 0
        or int(state.get("generated_chars") or 0) > 0
        or bool(state.get("scene_summaries"))
    )
    stored = checkpoint.get("content_hash") or ""
    current = (current_content_html or "").strip()
    if not current:
        return not has_progress  # 空稿仅对全新 run 合法
    return bool(stored) and stored == content_hash(current)


def remaining_budget(target_chars: int, generated_chars: int) -> int:
    return max(0, int(target_chars) - int(generated_chars))


def contract_fingerprint(story_contract: Any, plan: Any) -> str:
    """约定+计划的确定性指纹（audition↔start 一致性闸）。

    normalize 后的形态参与计算——start 归一化后与 audition 时点比对，
    不一致=方案在试写后被改过，必须重新试写。
    """
    import json as _json

    payload = _json.dumps(
        {"contract": story_contract, "plan": plan},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ============================================================
# 局部修订候选（story_state.revisions）——纯状态变换，IO 见 revision.py
# ============================================================
#
# 不变量：
# - 候选 pending 才可采纳/放弃；applied 只留审计，不可重复应用；
# - base_content_hash = 生成候选时的整篇正文 hash：采纳时任一处的正文变化
#   （作者手改或别场先采纳）都让候选失效（CAS，不覆盖）；
# - 采纳只替换该场 [html_start, html_end)，后续场偏移整体平移、先前场不动；
#   generated_chars 按新全文重算，checkpoint hash 同步，current_scene 不动。


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def scene_label(scene_index: Any) -> str:
    try:
        return f"第 {int(scene_index)} 场"
    except (TypeError, ValueError):
        return "该场"


def new_revision(
    *,
    scene_id: str,
    scene_index: int,
    mode: str,
    instruction: Optional[str],
    original_html: str,
    html_start: int,
    html_end: int,
    base_content_hash: str,
    candidate_plain: str,
) -> Dict[str, Any]:
    """构造一条 pending 候选记录（调用方已验证 mode/长度/非空等闸门）。"""
    candidate_html = scene_text_to_html(candidate_plain)
    return {
        "id": uuid.uuid4().hex[:12],
        "scene_id": scene_id,
        "scene_index": int(scene_index),
        "mode": mode,
        "instruction": (instruction or "").strip(),
        "html_start": int(html_start),
        "html_end": int(html_end),
        "original_html": original_html,
        "original_text": scene_html_to_plain(original_html),
        "candidate_html": candidate_html,
        "candidate_text": candidate_plain,
        "chars_before": count_chars(original_html),
        "chars_after": count_chars(candidate_html),
        "base_content_hash": base_content_hash,
        "status": REVISION_PENDING,
        "created_at": _now_iso(),
    }


def pending_revision(state: Any, scene_id: str) -> Optional[Dict[str, Any]]:
    """该场当前的 pending 候选（同场至多一条；取最后一条）。"""
    state = ensure_story_state(state)
    found = None
    for rec in state["revisions"]:
        if isinstance(rec, dict) and rec.get("scene_id") == scene_id \
                and rec.get("status") == REVISION_PENDING:
            found = rec
    return found


def upsert_pending_revision(state: Any, record: Dict[str, Any]) -> Dict[str, Any]:
    """写入 pending 候选；同场已有 pending（重新生成）则原位替换。"""
    state = ensure_story_state(state)
    scene_id = record["scene_id"]
    state["revisions"] = [
        r for r in state["revisions"]
        if not (isinstance(r, dict) and r.get("scene_id") == scene_id
                and r.get("status") == REVISION_PENDING)
    ]
    state["revisions"].append(copy_deep(record))
    return state


def remove_pending_revision(state: Any, scene_id: str) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """放弃候选：摘掉 pending（正文不动）。返回 (state, 被摘记录|None)。"""
    state = ensure_story_state(state)
    removed = None
    kept = []
    for r in state["revisions"]:
        if isinstance(r, dict) and r.get("scene_id") == scene_id \
                and r.get("status") == REVISION_PENDING:
            removed = r
            continue
        kept.append(r)
    state["revisions"] = kept
    return state, removed


def copy_deep(val: Any) -> Any:
    import copy

    return copy.deepcopy(val)


def revision_summary(candidate_plain: str, mode: str) -> str:
    """采纳后的场摘要（确定性，不调模型）：与 runner 的降级摘要同一口径
    （压缩空白取前 180 字），前缀标修订方式。"""
    head = re.sub(r"\s+", " ", candidate_plain or "").strip()[:180]
    prefix = "收紧后" if mode == "tighten" else "放慢后" if mode == "expand" else "修订后"
    return f"{prefix}：{head}" if head else prefix


def apply_revision_to_state(
    state: Any,
    record: Dict[str, Any],
    *,
    new_content_html: str,
    summary: Optional[str] = None,
) -> Dict[str, Any]:
    """采纳成功后的 story_state 变换（调用方已做 CAS 落盘）。

    - 目标场：html_end = html_start + len(候选)，chars 按候选重算，摘要更新；
    - 其后各场（html_start ≥ 旧 end）：起止整体平移 delta；先前场不动；
    - generated_chars 按新全文重算；checkpoint hash 同步，scene_index 不动；
    - 记录置 applied（留审计）；local_revision 标「未重检」。
    """
    state = ensure_story_state(state)
    rec = next(
        (r for r in state["revisions"]
         if isinstance(r, dict) and r.get("id") == record.get("id")),
        None,
    )
    if rec is None:
        raise ValueError("revision record not found")
    scene_id = rec["scene_id"]
    start, end = int(rec["html_start"]), int(rec["html_end"])
    candidate_html = rec["candidate_html"]
    original_html = rec["original_html"]
    delta = len(candidate_html) - len(original_html)

    for sid, srec in state["scenes"].items():
        if not isinstance(srec, dict):
            continue
        s0, e0 = srec.get("html_start"), srec.get("html_end")
        if not (isinstance(s0, int) and isinstance(e0, int)):
            continue
        if sid == scene_id:
            srec["html_start"] = start
            srec["html_end"] = start + len(candidate_html)
            srec["chars"] = count_chars(candidate_html)
            if summary:
                srec["summary"] = summary
        elif s0 >= end:
            srec["html_start"] = s0 + delta
            srec["html_end"] = e0 + delta
    if summary:
        idx = int(rec.get("scene_index") or 0) - 1
        if 0 <= idx < len(state["scene_summaries"]):
            state["scene_summaries"][idx] = summary

    new_hash = content_hash(new_content_html)
    rec["status"] = REVISION_APPLIED
    rec["applied_at"] = _now_iso()
    rec["new_content_hash"] = new_hash
    state["generated_chars"] = count_chars(new_content_html)
    checkpoint = dict(state.get("checkpoint") or {})
    checkpoint["content_hash"] = new_hash
    state["checkpoint"] = checkpoint

    lr = state.get("local_revision")
    if not isinstance(lr, dict):
        lr = {"applied_count": 0, "applied_scenes": []}
    lr["applied_count"] = int(lr.get("applied_count") or 0) + 1
    scenes_done = [s for s in (lr.get("applied_scenes") or []) if isinstance(s, str)]
    label = scene_label(rec.get("scene_index"))
    if label not in scenes_done:
        scenes_done.append(label)
    lr["applied_scenes"] = scenes_done
    lr["last_applied_at"] = rec["applied_at"]
    lr["needs_recheck"] = True
    lr["note"] = (
        f"采纳了 {lr['applied_count']} 处局部修订（{'、'.join(scenes_done)}），"
        "未重新做整篇检查——报告结论是修订前的"
    )
    state["local_revision"] = lr
    return state


def mark_report_recheck(report: Any, note: str) -> Dict[str, Any]:
    """整篇报告标「局部修订未重检」：旧结论不得继续冒充最新通过。

    加 local_revision 块 + 一条 warning 类别的提醒（同类只保留一条，按最新
    note 更新）；其余审计结论原样保留（它们描述的是修订前的稿子）。
    """
    base: Dict[str, Any] = copy_deep(report) if isinstance(report, dict) else {}
    base.setdefault("metrics", {})
    if not isinstance(base["metrics"], dict):
        base["metrics"] = {}
    warnings = [w for w in (base.get("warnings") or []) if isinstance(w, dict)]
    warnings = [w for w in warnings if w.get("category") != "local_revision"]
    warnings.append({
        "severity": "warning", "category": "local_revision", "detail": note,
    })
    base["warnings"] = warnings
    base["local_revision"] = {"needs_recheck": True, "note": note}
    return base
