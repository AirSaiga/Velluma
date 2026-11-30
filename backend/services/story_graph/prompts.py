# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——图任务 prompt（只新增任务说明，不重排事实/秘密/文风块）。

system 侧由 graph_context 走 render_system_blocks（注入序唯一权威，mode=
short_scene）+ 冻结/当前文风快照；本模块只负责 user 侧的任务块与 reasoning
JSON 任务（下一步建议 / 场景层展开 / 写后对账）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.services.workflows.short_story.prompts import SCENE_TAIL_CHARS  # 同一尾窗口口径

from . import structure as S

# 前情呈现上限
PREV_SCENE_SUMMARY_CHARS = 160
PREV_CHAPTER_CHARS = 200
PATH_CONTEXT_SCENES = 6
INSTRUCTION_MAX = 500


def _label(kind: Optional[str]) -> str:
    return S.BEAT_KIND_LABELS.get(kind or "plot", "推进")


def _scene_lines(node: Dict[str, Any]) -> List[str]:
    lines = [f"标题：{node.get('title') or '（无题）'}"]
    if node.get("summary"):
        lines.append(f"一句话事件：{node['summary']}")
    if node.get("change"):
        lines.append(f"一句话变化：{node['change']}")
    if node.get("goal"):
        lines.append(f"当下目标：{node['goal']}")
    if node.get("entry_state"):
        lines.append(f"入场状态：{node['entry_state']}")
    if node.get("reason"):
        lines.append(f"为什么此时发生：{node['reason']}")
    return lines


# ============================================================
# 当前场正文任务（write / tighten / expand / rewrite 共用骨架）
# ============================================================

def _beat_detail_line(index: int, b: Dict[str, Any]) -> str:
    line = f"{index}. [{_label(b.get('beat_kind'))}] {b.get('title') or ''}"
    if b.get("summary") and b.get("summary") != b.get("title"):
        line += f"：{b['summary']}"
    v = b.get("visual") or {}
    if v.get("visible_action"):
        line += f"（可见：{v['visible_action']}）"
    if v.get("focus"):
        line += f"（画面重点：{v['focus']}）"
    return line


def build_scene_task_prompt(
    *,
    mode: str,
    premise: str,
    chapter_title: str,
    node: Dict[str, Any],
    beats: List[Dict[str, Any]],
    prev_scenes: List[Dict[str, Any]],
    prev_chapters: List[Dict[str, Any]],
    future_titles: List[str],
    tail_plain: str,
    current_text_plain: str = "",
    instruction: str = "",
    target_chars: Optional[int] = None,
    writing_scope: str = "scene",
    current_scene_plain: str = "",
    completed_beat_titles: Optional[List[str]] = None,
    upcoming_beat_titles: Optional[List[str]] = None,
    step_number: Optional[int] = None,
    step_total: Optional[int] = None,
) -> tuple:
    """返回 (task_system, user_prompt)。system 的事实/秘密/文风块由调用方前置。

    writing_scope（§8.1）：
    - scene：整场写，beats 即全场景计划（旧行为逐字节不变）；
    - beat：只写当前步，beats = 目标步骤（完整细节）；已完成步骤只给标题边界，
      后续步骤只给标题边界（不给不必要细节）；current_scene_plain 是本场已写正文；
    - remaining：本次写完剩余步骤，beats = 本批全部剩余步骤（完整细节）。
    """
    node = dict(node)
    node["summary"] = node.get("summary") or ""
    scoped = writing_scope in ("beat", "remaining")
    if not scoped:
        heading = "# 当前任务：写这一场"
    elif writing_scope == "beat":
        idx = f"{step_number}" if step_number else ""
        total = f"/{step_total}" if step_total else ""
        heading = f"# 当前任务：写这一场的第 {idx}{total} 步（只写这一步，写完即停）"
    else:
        heading = "# 当前任务：写完这一场剩下的步骤（写完即停）"
    block = [heading, f"章：{chapter_title}"]
    block.extend(_scene_lines(node))
    parts = [p.get("name", "") + (f"（{p['action']}）" if p.get("action") else "") for p in (node.get("participants") or [])]
    if parts:
        block.append("出场人物：" + "、".join(parts))
    if scoped:
        completed = [str(x) for x in (completed_beat_titles or []) if str(x).strip()]
        upcoming = [str(x) for x in (upcoming_beat_titles or []) if str(x).strip()]
        if completed:
            block.append("已经写过的步骤（只作已发生边界；不要重复这些内容，也不要重写）：" + "；".join(completed))
        if beats:
            block.append("本次要写的步骤（按顺序；反应/氛围不必强推剧情）：")
            for i, b in enumerate(beats, 1):
                block.append(_beat_detail_line(i, b))
        if upcoming:
            block.append("后面的步骤（只作不得提前写出的边界，不要展开或提前写出其中细节）：" + "、".join(upcoming))
    elif beats:
        block.append("这一场的内部展开（按顺序；反应/氛围不必强推剧情）：")
        for i, b in enumerate(beats, 1):
            block.append(_beat_detail_line(i, b))
    preserve = [str(x) for x in (node.get("preserve") or []) if str(x).strip()]
    if preserve:
        block.append("必须保留：" + "；".join(preserve))
    withhold = [str(x) for x in (node.get("withhold") or []) if str(x).strip()]
    if withhold:
        block.append("暂不写出（本场不能提前泄露或发生）：" + "；".join(withhold))
    budget = int(target_chars or node.get("target_chars") or S.DEFAULT_TARGET_CHARS)
    block.append(f"正文预算：约 {budget} 字（允许 ±20%，宁可写透不要注水）")

    context = []
    if premise:
        context.append(f"# 这部作品的起点念头\n{premise[:500]}\n")
    if prev_chapters:
        lines = [f"- {c.get('title', '')}：{(c.get('summary') or '')[:PREV_CHAPTER_CHARS]}" for c in prev_chapters[-4:]]
        context.append("# 前面各章（已发生的，不要重复）\n" + "\n".join(lines) + "\n")
    if prev_scenes:
        lines = []
        for p in prev_scenes[-PATH_CONTEXT_SCENES:]:
            change = f" → {p.get('change')}" if p.get("change") else ""
            lines.append(f"- {p.get('title') or '（无题）'}：{(p.get('summary') or '')[:PREV_SCENE_SUMMARY_CHARS]}{change}")
        context.append("# 本章已写的前几场（作者认可的路径，不要重复已发生的事）\n" + "\n".join(lines) + "\n")
    if future_titles:
        context.append("# 后面已确认的场景（只作边界参考，绝不提前写出其中的事件）\n" + "、".join(future_titles[:6]) + "\n")
    if tail_plain:
        context.append("# 已写正文尾部（你的第一句要自然承接它，不重复已写动作与意象）\n" + tail_plain[-SCENE_TAIL_CHARS:] + "\n")
    if scoped and current_scene_plain.strip():
        context.append(
            "# 这一场已经写下的正文（纯文本；不要重复，也不要改写，新内容要自然承接它）\n"
            + current_scene_plain.strip() + "\n"
        )
    if instruction.strip():
        context.append(f"# 作者的补充要求\n{instruction.strip()[:INSTRUCTION_MAX]}\n")

    mode_rules = {
        "write": ("你是这位作者的代笔，正在按作者确认的方向写这一场戏的正文。只写当前这一场：写完即停，"
                  "结尾停在人物正在做的事上，不总结、不抒情收束、不替作者决定后面的事。"),
        "write_step": ("你是这位作者的代笔，正在按作者确认的步骤写这一场戏的当前一步。只写这一步："
                       "写完即停，不提前写后面的步骤，也不重复这一场已经写下的内容；"
                       "结尾停在人物正在做的事上，不总结、不抒情收束、不替作者决定后面的事。"),
        "write_remaining": ("你是这位作者的代笔，正在按作者确认的步骤把这一场剩下的步骤写完。"
                            "只写本次列出的剩余步骤：按顺序写完即停，不重复或改写这一场已经写下的正文，"
                            "不提前写别的场次，不总结、不抒情收束、不替作者决定后面的事。"),
        "rewrite": ("你是这位作者的代笔，正在按作者当前确认的走向重新写这一场。保留人物与事实连续，只处理当前这一场，"
                    "输出一份供作者审阅的新草稿；不要解释改了什么，也不要替作者决定后面的事。"),
        "tighten": ("你是这位作者的代笔，正在加快这一场的节奏：保留事件、人物反应、关键意象与结果，"
                    "删减重复解释、复述和冗余动作，合并重复句子，不新增情节；篇幅约为原文的六到八成。"),
        "expand": ("你是这位作者的代笔，正在放慢这一场的节奏：保留已有事件顺序，把一笔带过的动作、停顿、感知和人物反应写充分；"
                   "不增加新的事件、转折、人物、背景或冲突，不提前写出别的场次；篇幅约为原文的一到两倍，不注水。"),
    }
    if scoped and mode in ("tighten", "expand", "rewrite"):
        # 修订单步 / 剩余候选时，对象只是本批草稿，不是整场。Chapter 里的已写前缀
        # 已在上方单列，不能再用「本场当前正文」指代 pending 候选误导模型。
        scope_rules = {
            "rewrite": "你是这位作者的代笔，正在按作者当前确认的走向重新写本次列出的步骤草稿。只改写本批草稿，保留人物与事实连续，不重复或改写这一场已经写下的前缀，不提前写后续步骤或其他场。",
            "tighten": "你是这位作者的代笔，正在加快本次步骤草稿的节奏：保留本批事件、人物反应、关键意象与结果，删减重复解释和冗余动作，不新增情节，不改写已写前缀；篇幅约为本批草稿的六到八成。",
            "expand": "你是这位作者的代笔，正在放慢本次步骤草稿的节奏：保留本批事件顺序，补充必要的动作、感知和人物反应，不增加新的事件、转折、人物、背景或冲突，不改写已写前缀；篇幅约为本批草稿的一到两倍，不注水。",
        }
        task_system = scope_rules[mode] + " 严格贴合系统块中的文风画像、笔迹示范与写作规矩。"
    else:
        task_system = mode_rules.get(mode, mode_rules["write"]) + " 严格贴合系统块中的文风画像、笔迹示范与写作规矩。"
    if mode in ("tighten", "expand", "rewrite"):
        if current_text_plain.strip():
            heading = "本次范围的当前草稿" if scoped else "本场当前正文"
            context.append(f"# {heading}（纯文本，约 {len(current_text_plain)} 字）\n{current_text_plain}\n")
    user_prompt = "\n".join(context) + "\n" + "\n".join(block)
    if writing_scope == "beat":
        user_prompt += "\n\n只输出这一步的正文——不要标题、不要场次号、不要步骤说明、不要解释。"
    elif writing_scope == "remaining":
        user_prompt += "\n\n只输出这些剩余步骤的连续正文——不要标题、不要场次号、不要步骤说明、不要解释。"
    else:
        user_prompt += "\n\n只输出本场正文——不要标题、不要场次号、不要解释。"
    return task_system, user_prompt


# ============================================================
# 开篇 / 下一步建议（reasoning JSON；只返回临时建议，不落图）
# ============================================================

def build_next_scenes_prompt(
    *,
    premise: str,
    chapter_title: str,
    recent_path: List[Dict[str, Any]],
    tail_plain: str,
    instruction: str,
    count: int,
    opening: bool = False,
) -> tuple:
    if opening:
        system_prompt = (
            "你是这位作者的故事编辑。作者只有一个故事念头，还没有确定怎样开篇。"
            "请把念头落地为几种彼此不同、都能独立作为故事第一场的开篇方案。"
            "只输出一个 JSON 对象，不要任何解释或 markdown 包裹。"
        )
        task = f"""给出 {count} 个真正不同的开篇方向（{count} 个候选必须互不等价，不要三个同义标题）。
每个候选都必须能独立作为故事正文的第一场，不是念头之后的另一场；这些候选是并列的可选开篇，不是先后连续的三场。
故事尚未开场：不要把念头当成刚刚发生过的前情，不要虚构已有开场，也不要预设人物已经采取过解决冲突的行动。
分别尝试不同的切入时刻、地点、人物视角或冲突入口；每个候选都要落到具体人物、动作和可见处境，不停留在主题阐释。
不要为了制造冲突而快进到后续情节，不要提前解决核心矛盾；不要给「最佳」「正确」之类的结论，不要一次补出完整大纲或替作者决定结局。"""
        summary_field = "第一场发生什么（一两句，具体人物 + 动作 + 处境）"
        change_field = "第一场结束时，人物目标 / 关系 / 信息 / 处境出现什么变化（一句）"
        why_field = "为什么适合作为开篇（怎样把念头落地为可见的第一场）"
    else:
        system_prompt = (
            "你是这位作者的故事编辑。作者请你给出接下来可能发生的几场戏。"
            "只输出一个 JSON 对象，不要任何解释或 markdown 包裹。"
        )
        task = f"""给出 {count} 个真正不同的下一步方向（{count} 个候选必须互不等价，不要三个同义标题）。
不要给「最佳」「正确」之类的结论；不要一次补出完整大纲；不要替作者决定结局。"""
        summary_field = "下一步发生什么（一两句）"
        change_field = "会改变什么：人物目标 / 关系 / 信息 / 处境（一句）"
        why_field = "为什么接得上（从前文哪个事实或情绪接过来）"
    lines = []
    for p in recent_path[-PATH_CONTEXT_SCENES:]:
        change = f" → {p.get('change')}" if p.get("change") else ""
        lines.append(f"- {p.get('title') or '（无题）'}：{(p.get('summary') or '')[:PREV_SCENE_SUMMARY_CHARS]}{change}")
    user = f"""# 作品起点
{premise[:500] or "（作者没有写起点念头）"}

# 当前章：{chapter_title}

# 作者已认可的路径（最近几场，发生了什么、改变了什么）
{chr(10).join(lines) or "（还没有写任何一场）"}

# 已写正文尾部（作者实际留下的版本）
{tail_plain[-SCENE_TAIL_CHARS:] or "（本章还没有正文）"}

# 作者的补充要求
{instruction.strip()[:INSTRUCTION_MAX] or "（无）"}

# 任务
{task}

# 输出 JSON 结构（严格遵守）
{{
  "candidates": [
    {{
      "title": "场景标题（≤20 字）",
      "summary": "{summary_field}",
      "change": "{change_field}",
      "why": "{why_field}",
      "difference": "与其他候选的真正差别（一句）",
      "goal": "这一场要解决什么（可空）",
      "participants": ["出场人物姓名"]
    }}
  ]
}}"""
    return system_prompt, user


def normalize_next_scenes(raw: Any, count: int) -> List[Dict[str, Any]]:
    """LLM JSON → 候选列表（防御式清洗；既无标题又无摘要的丢弃；不编造）。"""
    if not isinstance(raw, dict):
        return []
    items = raw.get("candidates")
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            item = {"summary": item}
        if not isinstance(item, dict):
            continue
        title = S.clean_text(item.get("title"), 60)
        summary = S.clean_text(item.get("summary"), 500)
        if not title and not summary:
            continue
        if not title:
            title = summary[:20]
        cand: Dict[str, Any] = {"title": title, "summary": summary}
        for key in ("change", "why", "difference", "goal"):
            v = S.clean_text(item.get(key), 500)
            if v:
                cand[key] = v
        names = S.clean_str_list(item.get("participants"), limit_each=40)
        if names:
            cand["participants"] = [{"name": n} for n in names]
        out.append(cand)
        if len(out) >= count:
            break
    return out


# ============================================================
# 场景层临时展开（reasoning JSON；重大转折必须回作品层确认）
# ============================================================

def build_scene_expansion_prompt(
    *, premise: str, node: Dict[str, Any], tail_plain: str, instruction: str,
    remaining_only: bool = False, current_scene_plain: str = "",
    completed_beat_titles: Optional[List[str]] = None,
) -> tuple:
    system_prompt = (
        "你是这位作者的场景导演。作者已确认这一场戏的方向，请把它展开成少量内部步骤"
        "（推进 / 反应 / 氛围 / 过渡），供作者按需修改。只输出一个 JSON 对象。"
    )
    if remaining_only:
        system_prompt = (
            "你是这位作者的场景导演。这一场已经按步骤写下了一部分，请只重新规划还没写的剩余步骤"
            "（推进 / 反应 / 氛围 / 过渡），供作者按需修改。已完成步骤与正文不得重拆或重复。只输出一个 JSON 对象。"
        )
    node_lines = "\n".join(_scene_lines(node))
    progress_context = ""
    if remaining_only:
        completed = [str(x) for x in (completed_beat_titles or []) if str(x).strip()]
        progress_context = (
            "# 已完成步骤（只作已发生边界，不要重拆或重复）\n"
            + ("；".join(completed) or "（无）") + "\n\n"
            + "# 这一场已经写下的正文（不要重复；剩余步骤要自然承接）\n"
            + (current_scene_plain.strip()[-3000:] or "（有步骤进度，但正文需要作者重新核对）") + "\n\n"
        )
    step_rule = (
        "- 只给出尚未完成的剩余步骤，不把已完成步骤换个说法重新提出；保持 3~4 个以内，按发生顺序；\n"
        "  kind 只能是 plot（推进）/ reaction（反应）/ atmosphere（氛围）/ transition（过渡）；\n"
        if remaining_only else
        "- 3~4 个关键内部步骤，按发生顺序；kind 只能是 plot（推进）/ reaction（反应）/ atmosphere（氛围）/ transition（过渡）；\n"
    )
    user = f"""# 作品起点
{premise[:500] or "（无）"}

# 这一场（作者已确认的方向——不得改变，不得新增重大转折）
{node_lines}

# 已写正文尾部
{tail_plain[-600:] or "（本章还没有正文）"}

{progress_context}# 作者的补充要求
{instruction.strip()[:INSTRUCTION_MAX] or "（无）"}

# 规则
{step_rule}  宁少勿多：作者可以继续展开或自己加一步；
- 每一步只写这一场内部的一个动作、反应或转换，一句话说清；不要把同一句话同时写成剧情、动作和画面三份；氛围不必强推剧情；
- 只有在画面本身就是这一步的重点时才写 visual（例如一个关键动作被看见）；多数步骤的 visual 留空，不要硬造镜头；
- 地点只在这一场有明确依据时填写；不要编造地点、景别、机位；
- 若要实现这一场必须出现作品层的重大转折（新主线、死亡、暴露、关系彻底改变等），
  不要把它写进步骤，而是在 major_turn 里说明，交回作者确认。

# 输出 JSON 结构（严格遵守）
{{
  "beats": [
    {{
      "kind": "plot|reaction|atmosphere|transition",
      "title": "一句话标题",
      "summary": "这一步发生了什么（可空）",
      "participants": ["姓名"],
      "visual": {{"location": "可空", "visible_action": "可见动作或画面（可空）", "focus": "画面重点（可空）"}}
    }}
  ],
  "major_turn": {{"found": false, "description": "若有重大转折，一句话说明；没有则 found=false"}}
}}"""
    return system_prompt, user


def normalize_scene_expansion(raw: Any) -> Dict[str, Any]:
    """LLM JSON → {beats: [...], major_turn: {found, description}}（防御式清洗）。"""
    if not isinstance(raw, dict):
        return {"beats": [], "major_turn": {"found": False, "description": ""}}
    items = raw.get("beats")
    if isinstance(items, dict):
        items = [items]
    beats: List[Dict[str, Any]] = []
    for item in items or []:
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict):
            continue
        title = S.clean_text(item.get("title"), 120)
        summary = S.clean_text(item.get("summary"), 500)
        if not title and not summary:
            continue
        beat: Dict[str, Any] = {
            "kind": S.clean_beat_kind(item.get("kind")),
            "title": title or summary[:30],
        }
        if summary and summary != beat["title"]:
            beat["summary"] = summary
        parts = S.clean_participants(item.get("participants"))
        if parts:
            beat["participants"] = parts
        visual = S.clean_visual(item.get("visual"))
        if visual:
            beat["visual"] = visual
        beats.append(beat)
        if len(beats) >= 8:
            break
    mt = raw.get("major_turn") if isinstance(raw.get("major_turn"), dict) else {}
    found = bool(mt.get("found")) if isinstance(mt.get("found"), bool) else str(mt.get("found") or "").lower() in ("true", "yes", "1")
    desc = S.clean_text(mt.get("description"), 300)
    return {"beats": beats, "major_turn": {"found": found or bool(desc), "description": desc}}


# ============================================================
# 写后对账（reasoning JSON；带原文证据的提示，不是确定事实校验）
# ============================================================

RECONCILE_KIND_LABELS = {
    "goal": "人物目标", "relation": "关系变化", "info": "信息变化", "character": "重要新人物",
    "time_place": "时间与地点", "object": "物件状态", "event": "重大新事件", "ending": "结果变化",
}


def build_reconcile_prompt(
    *, node: Dict[str, Any], beats: List[Dict[str, Any]], text_plain: str,
    scope: str = "scene", completed_titles: Optional[List[str]] = None, step_label: str = "",
) -> tuple:
    system_prompt = (
        "你是这位作者的场记。作者刚拿到一场戏的候选正文，请你对照作者确认过的方向做简短对账。"
        "只输出一个 JSON 对象，不要解释。你的判断只是提示，不是确定事实——每条变化都必须附上候选正文里的原文片段作证据。"
    )
    node_lines = "\n".join(_scene_lines(node))
    beat_lines = "\n".join(_beat_detail_line(i, b) for i, b in enumerate(beats, 1))
    scope_note = ""
    if scope in ("beat", "remaining"):
        done = [str(x) for x in (completed_titles or []) if str(x).strip()]
        scope_note = (
            f"\n本次只写了{step_label or ('当前步' if scope == 'beat' else '剩余步骤')}，不是整场。"
            + ("已经写过的步骤：" + "；".join(done) + "。" if done else "")
            + "不要要求尚未写的后续步骤已经完成，也不要把「没有写后面的事」当成偏离。\n"
        )
    user = f"""# 作者确认的方向
{node_lines}
{('内部展开：' + chr(10) + beat_lines) if beat_lines else ''}
{scope_note}
# 候选正文（纯文本）
{text_plain[:6000]}

# 输出 JSON 结构（严格遵守）
{{
  "summary": "这一场实际发生了什么（≤80 字，不复述正文）",
  "consistent": ["与方向一致的部分（一两句，可空）"],
  "changes": [
    {{
      "kind": "goal|relation|info|character|time_place|object|event|ending",
      "label": "变化是什么（一句）",
      "detail": "与原方向的差别（一句）",
      "evidence": "候选正文里的原文片段（逐字摘录，≥6 字）"
    }}
  ]
}}

规则：
- changes 只放方向里没有、正文里新增或改动的「重要变化」：人物目标、关系、信息揭示、重要新人物、时间地点跳变、关键物件、重大事件、本场结果；
- 环境细节、动作分解、不改关系的对白措辞、可替换的小道具不算，不要列；
- 没有重要变化就给空数组，不要硬凑；
- evidence 必须是候选正文的逐字子串。"""
    return system_prompt, user


# 逐步核对只报告当前范围里真实新增 / 写偏的内容。模型偶尔仍会把后续步骤
# “尚未发生”报成变化；这类缺失型描述不是新增偏差，归一化时确定性过滤。
_SCOPED_OMISSION_MARKERS = (
    "未出现", "没有出现", "尚未出现", "还未出现",
    "未发生", "没有发生", "尚未发生", "还未发生",
    "未提及", "没有提及", "尚未提及",
    "未写到", "没有写到", "尚未写到",
    "未获得", "没有获得", "尚未获得",
    "未接触", "没有接触", "尚未接触",
    "缺少", "缺失", "遗漏",
)


def _is_scoped_omission(label: str) -> bool:
    # 只看“变化是什么”的标题是否明说缺失。详情常用「方向未提及……」解释
    # 正文真实新增的动作 / 物件，不能因详情出现缺失词就把有效提示一并过滤。
    return any(marker in label for marker in _SCOPED_OMISSION_MARKERS)


def normalize_reconcile(raw: Any, text_plain: str, scope: str = "scene") -> Dict[str, Any]:
    """对账 JSON → {status, summary, consistent[], changes[]}；证据不是正文子串的条目丢弃。

    scope=beat/remaining 时再过滤“后续内容还没写”的缺失型误报；整场口径不变。
    """
    empty = {"status": "checked", "summary": "", "consistent": [], "changes": []}
    if not isinstance(raw, dict):
        return {**empty, "status": "degraded", "message": "新增变化未检查：对账结果无法解析"}
    out: Dict[str, Any] = {"status": "checked", "summary": S.clean_text(raw.get("summary"), 200)}
    cons = raw.get("consistent")
    out["consistent"] = [S.clean_text(x, 200) for x in (cons if isinstance(cons, list) else []) if S.clean_text(x, 200)][:4]
    changes: List[Dict[str, Any]] = []
    items = raw.get("changes")
    for item in (items if isinstance(items, list) else []):
        if not isinstance(item, dict):
            continue
        evidence = S.clean_text(item.get("evidence"), 120)
        detail = S.clean_text(item.get("detail"), 300)
        label = S.clean_text(item.get("label"), 200)
        if scope in ("beat", "remaining") and _is_scoped_omission(label):
            continue  # 后续步骤尚未写不是当前范围的新增偏差
        if not evidence or len(evidence) < 6 or evidence not in text_plain:
            continue  # 没有原文证据的判断不成提示（不冒充事实）
        kind = str(item.get("kind") or "event")
        if kind not in RECONCILE_KIND_LABELS:
            kind = "event"
        changes.append({"kind": kind, "kind_label": RECONCILE_KIND_LABELS[kind],
                        "label": label or detail[:40], "detail": detail, "evidence": evidence})
        if len(changes) >= 8:
            break
    out["changes"] = changes
    return out
