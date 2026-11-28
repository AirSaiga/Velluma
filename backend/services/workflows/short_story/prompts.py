# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——prompt 装配（独立于 ADF/stitch 编排，只复用块渲染层）。

system 侧走 render_system_blocks（注入序唯一权威，mode="short_scene"——
质感契约经 texture_contracts 的 modes 门控显式接入，无预算档恒等渲染，
旧 stitch 模式逐字节零变化）；user 侧按阶段独立成文。文风注入全部来自
冻结快照（style_snapshot），不走 live 装配。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.services.prompts.adaptive_prompts import (
    _base_system,
    render_system_blocks,
)
from backend.services.context.knowledge_plane import kg_block_kwargs

# 逐场正文尾窗（喂给 LLM 的已写正文尾部，纯文本）
SCENE_TAIL_CHARS = 1200
# 状态摘要上限（每场）
SCENE_SUMMARY_MAX_CHARS = 220
# 未来场景呈现：只给标题+一句话目标（细节裁剪，防提前搬后段）
FUTURE_GOAL_MAX_CHARS = 60


def _blocks_to_system(
    *,
    style_positive: str,
    author_samples: List[str],
    negative_patterns: List[Dict[str, Any]],
    texture_contract_body: str,
    kg=None,
    proper_nouns: Optional[List[str]] = None,
    canon_context: str = "",
    character_secrets: Optional[List[dict]] = None,
    memory_echoes: Optional[List[str]] = None,
    spatial_brief: str = "",
    scene_identity: str = "",
) -> str:
    """system prompt = 共享基座 + 注入序知识块（mode=short_scene）。

    负面清单：快照 patterns 渲染成禁词行（同四源合并后的执法面，冻结）。
    """
    negative_lines = [
        p["pattern"] for p in (negative_patterns or []) if p.get("pattern")
    ]
    kg_kwargs = kg_block_kwargs(kg) if kg is not None else {}
    # 禁词面以冻结快照为准（运行中途改负面清单不影响已启动 run）；
    # 快照为空时保留知识平面渲染（若有）。
    if negative_lines:
        kg_kwargs["negative_constraints"] = "、".join(negative_lines)
    else:
        kg_kwargs.setdefault("negative_constraints", "")
    kg_kwargs.setdefault("entities_text", "")
    kg_kwargs.setdefault("worldview_text", "")
    kg_kwargs.setdefault("relations_text", "")
    kg_kwargs.setdefault("scene_identity", scene_identity or "")
    kg_kwargs.setdefault("warm_card", "")
    # 质感契约（写作规矩）显式接入：快照冻结的 resolved body 以本书覆盖
    # 形态喂给 render_system_blocks（mode=short_scene 已入契约 modes；空 body
    # 形态非法时回退系统默认=不传 overrides）。试写与正式生成同一冻结值。
    texture_overrides = None
    if texture_contract_body and texture_contract_body.strip():
        texture_overrides = {"anti_pseudo_sensory": {"body": texture_contract_body}}
    blocks = render_system_blocks(
        style_positive=style_positive,
        author_samples=author_samples,
        proper_nouns=proper_nouns or [],
        canon_context=canon_context,
        character_secrets=character_secrets,
        memory_echoes=memory_echoes,
        spatial_brief=spatial_brief,
        mode="short_scene",
        texture_contract_overrides=texture_overrides,
        **kg_kwargs,
    )
    system = _base_system()
    for _key, text in blocks:
        system += text
    return system


# ============================================================
# prepare：前置约定 → story_contract + plan + questions
# ============================================================

def build_prepare_prompt(brief: Dict[str, Any], target_chars: int) -> tuple:
    lines = [f"核心梗概（premise）：{brief.get('premise', '')}"]
    if brief.get("title"):
        lines.append(f"拟定标题：{brief['title']}")
    if brief.get("ending"):
        lines.append(f"结局要求（ending）：{brief['ending']}")
    if brief.get("pov"):
        lines.append(f"叙事视角（pov）：{brief['pov']}")
    if brief.get("must_include"):
        lines.append(f"必须包含：{'、'.join(brief['must_include'])}")
    if brief.get("forbidden"):
        lines.append(f"禁止出现：{'、'.join(brief['forbidden'])}")
    if brief.get("ai_freedom"):
        lines.append(f"AI 自由度说明：{brief['ai_freedom']}")

    system_prompt = (
        "你是短篇小说的结构编辑。根据作者的前置约定，产出一份可执行的"
        "故事规范与分场计划。只输出一个 JSON 对象，不要任何解释文字或"
        "markdown 包裹。"
    )
    user_prompt = f"""# 前置约定
{chr(10).join(lines)}

# 总字数
全篇正文共约 {target_chars} 字（中文字符计），会按场拆分预算。

# 输出 JSON 结构（严格遵守）
{{
  "story_contract": {{
    "title": "短篇标题",
    "premise": "一句话梗概",
    "pov": "叙事视角（如：第三人称有限视角，跟随主角）",
    "characters": [{{"name": "姓名", "role": "身份与功能"}}],
    "ending": "结局的落点描述",
    "must_include": ["必须兑现的情节点"],
    "forbidden": ["禁止出现的内容"]
  }},
  "plan": {{
    "scenes": [
      {{
        "id": "scene_1",
        "title": "场次标题",
        "goal": "这一场要达成什么",
        "beats": ["按顺序的要点（与 content_cards 一一对应）"],
        "content_cards": [
          {{
            "id": "card_01_01",
            "kind": "plot",
            "title": "一句话标题",
            "summary": "这一步发生了什么（可空）",
            "participants": [{{"name": "姓名", "action": "这个人在做什么"}}],
            "change": "局势或关系的变化（可空）",
            "function": "这一步对后文的作用（可空）",
            "preserve": ["修订时必须保留的事实/反应/意象（可空）"]
          }}
        ],
        "target_chars": 1500
      }}
    ]
  }},
  "questions": ["对约定的疑问；没有则空数组"]
}}

要求：
- 场次数在 3~10 场之间，每场给出 target_chars（字数预算，总和约等于总字数）；
- 末场是结局场，预算不得小于总字数的 12%；
- 场景 id 全局唯一（scene_1、scene_2…）；
- content_cards 是这一场按顺序展开的内容卡，kind 只能是四选一：
  plot（推进：行为、事件或局势变化）/ reaction（反应：人物心理、关系或选择形成）/
  atmosphere（氛围：环境、意象、白描，不强迫产生剧情变化）/
  transition（过渡：时间、地点、视角或场景重心转换）；
  不是每场都要凑齐四类，按故事实际需要给；
- beats 与 content_cards 必须一致：beats 的每一条对应一张卡（卡片顺序即 beats 顺序）；
- participants 只写姓名与行为，不复制人物档案；preserve 只放真正不能丢的东西；
- questions 只放真正影响结构的问题，最多 3 条。"""
    return system_prompt, user_prompt


# ============================================================
# audition：文风试写（300-500 字，不写 Chapter）
# ============================================================

def build_audition_prompt(
    *,
    story_contract: Dict[str, Any],
    scene: Optional[Dict[str, Any]],
    brief_premise: str,
) -> tuple:
    scene_desc = ""
    if scene:
        beats = "；".join(scene.get("beats") or [])
        scene_desc = f"试写场景：{scene.get('title', '')}——{scene.get('goal', '')}。要点：{beats}"
    if not scene_desc:
        scene_desc = f"试写场景：从故事开篇写起——{brief_premise[:200]}"
    system_prompt = (
        "你是这位作者的代笔。按系统块里的文风画像与笔迹示范写作，"
        "学语感、节奏与用词，禁止复制示范内容或意象。"
    )
    user_prompt = f"""# 故事约定
{story_contract.get('premise', brief_premise)}
视角：{story_contract.get('pov', '未指定')}

# {scene_desc}

# 任务
写出这个场景的一个 300~500 字片段（只是试写，不是正式正文）。
只输出正文片段本身——不要标题、不要解释、不要复述约定。结尾停在人物
正在做的事上，不总结、不抒情。"""
    return system_prompt, user_prompt


# ============================================================
# scene：逐场正文
# ============================================================

def build_scene_prompt(
    *,
    story_contract: Dict[str, Any],
    scene: Dict[str, Any],
    scene_index: int,
    total_scenes: int,
    summaries: List[str],
    tail_plain: str,
    future_scenes: List[Dict[str, Any]],
    target_chars: int,
    remaining_chars: int,
    is_final: bool,
) -> tuple:
    contract_lines = []
    if story_contract.get("title"):
        contract_lines.append(f"标题：{story_contract['title']}")
    contract_lines.append(f"梗概：{story_contract.get('premise', '')}")
    if story_contract.get("pov"):
        contract_lines.append(f"视角（全程保持一致）：{story_contract['pov']}")
    if story_contract.get("characters"):
        cast = "、".join(
            f"{c.get('name', '')}（{c.get('role', '')}）"
            for c in story_contract["characters"] if isinstance(c, dict)
        )
        if cast:
            contract_lines.append(f"人物：{cast}")
    if story_contract.get("ending") and is_final:
        contract_lines.append(f"结局落点（本场必须兑现）：{story_contract['ending']}")
    if story_contract.get("must_include"):
        contract_lines.append(f"必含情节点：{'、'.join(map(str, story_contract['must_include']))}")
    if story_contract.get("forbidden"):
        contract_lines.append(f"禁止内容：{'、'.join(map(str, story_contract['forbidden']))}")

    summary_block = ""
    if summaries:
        joined = "\n".join(f"- {s[:SCENE_SUMMARY_MAX_CHARS]}" for s in summaries)
        summary_block = f"\n# 已写各场摘要（前情，不要重复已发生的事）\n{joined}\n"

    tail_block = ""
    if tail_plain:
        tail_block = (
            f"\n# 正文尾部（你的第一句要自然承接它的结尾，不重复已写动作与意象）\n"
            f"{tail_plain[-SCENE_TAIL_CHARS:]}\n"
        )

    future_block = ""
    if future_scenes:
        lines = []
        for fs in future_scenes[:4]:
            goal = str(fs.get("goal") or "")[:FUTURE_GOAL_MAX_CHARS]
            lines.append(f"- {fs.get('title', '')}：{goal}")
        future_block = (
            "\n# 后续场次（只作方向参考，绝不提前写出其中的事件）\n"
            + "\n".join(lines) + "\n"
        )

    beats = "\n".join(f"- {b}" for b in (scene.get("beats") or []))
    # 内容卡「保留点」显式进 prompt（beats 已由卡片同步；这里补卡片独有信息）
    preserve_items = card_preserve_items(scene)
    preserve_block = ""
    if preserve_items:
        preserve_block = (
            "\n# 本场必须保留（事实 / 反应 / 意象 / 表达——写进去，不要换掉）\n"
            + "\n".join(f"- {p}" for p in preserve_items) + "\n"
        )
    closing = (
        "这是最后一场：兑现结局落点，把故事收束完整，但不要赶——"
        "按预算写透再收。"
        if is_final else
        "本场只写本场：把要点写透，结尾停在人物正在做的事上，为下一场留口，"
        "绝不提前写出后续场次的事件。"
    )

    system_prompt = (
        "你是这位作者的代笔，正在按分场计划逐场写一篇短篇小说的正文。"
        "严格贴合系统块中的文风画像、笔迹示范与写作规矩。"
    )
    user_prompt = f"""# 故事规范（全程有效）
{chr(10).join(contract_lines)}
{summary_block}{tail_block}{future_block}
# 当前任务：第 {scene_index + 1} / {total_scenes} 场——{scene.get('title', '')}
本场目标：{scene.get('goal', '')}
本场要点：
{beats or "（无细分要点，按目标自由展开）"}
{preserve_block}
# 预算
本场目标 {target_chars} 字（全篇剩余预算 {remaining_chars} 字）。
允许 ±20% 浮动，宁可写透不要注水。
{closing}

只输出本场正文——不要标题、不要场次号、不要解释。"""
    return system_prompt, user_prompt


def card_preserve_items(scene: Optional[Dict[str, Any]]) -> List[str]:
    """场景内容卡的 preserve 汇总（去重保序；无卡/无保留点 → 空）。"""
    out: List[str] = []
    for card in (scene or {}).get("content_cards") or []:
        if not isinstance(card, dict):
            continue
        for item in card.get("preserve") or []:
            s = str(item or "").strip()
            if s and s not in out:
                out.append(s)
    return out


# ============================================================
# revise：完稿后单场局部修订候选（收紧 / 放慢；只产候选不写 Chapter）
# ============================================================

REVISION_RULES = {
    "tighten": (
        "收紧：删去复述、解释和无效动作，合并重复的句子；"
        "保留全部事实、关键反应、意象和场景结果，不新增任何内容；"
        "篇幅约为原文的六到八成，宁可少写一句，不要改掉事实。"
    ),
    "expand": (
        "放慢：只展开已经存在的时刻——把一笔带过的动作、停顿、对话写细；"
        "不新增剧情、人物、背景或冲突，不提前写出别的场次；"
        "篇幅约为原文的一到两倍，不注水、不堆形容词。"
    ),
}


def build_revision_prompt(
    *,
    mode: str,
    scene: Dict[str, Any],
    scene_plain: str,
    instruction: str = "",
    preserve_items: Optional[List[str]] = None,
) -> tuple:
    """局部修订 prompt：system 侧由调用方拼冻结文风块（与试写/正文同源），
    这里只出任务块；user 侧给场目标、保留点、原文与作者要求。"""
    if mode not in REVISION_RULES:
        raise ValueError(f"unknown revision mode: {mode}")
    title = scene.get("title", "")
    goal = str(scene.get("goal") or "").strip()
    preserve_block = ""
    if preserve_items:
        preserve_block = (
            "\n# 必须保留（事实 / 反应 / 意象 / 表达）\n"
            + "\n".join(f"- {p}" for p in preserve_items) + "\n"
        )
    instruction_block = ""
    if instruction.strip():
        instruction_block = f"\n# 作者的补充要求（在上述规则之内满足）\n{instruction.strip()}\n"
    system_prompt = (
        "你是这位作者的代笔，正在对一篇已完稿短篇中的一场做局部修订。"
        "严格贴合系统块中的文风画像、笔迹示范与写作规矩——修订后的文字"
        "必须读起来仍像同一个人写的。只输出修订后的本场正文，不要标题、"
        "不要场次号、不要解释、不要列出改动。"
    )
    user_prompt = f"""# 本场：{title}
本场目标：{goal or "（未写）"}
{preserve_block}{instruction_block}
# 修订方式
{REVISION_RULES[mode]}

# 本场原文（纯文本，约 {len(scene_plain)} 字）
{scene_plain}

只输出修订后的本场正文本身。"""
    return system_prompt, user_prompt


# ============================================================
# state：逐场摘要
# ============================================================

def build_state_summary_prompt(scene_title: str, scene_plain: str) -> tuple:
    system_prompt = (
        "你是小说连载的场记。把刚写完的一场压缩成结构摘要，供后续场次"
        "作为前情参考。只输出 JSON，不要解释。"
    )
    user_prompt = f"""# 场次：{scene_title}

# 场正文（纯文本）
{scene_plain[:3000]}

# 输出 JSON 结构
{{
  "summary": "120 字以内：本场发生了什么、改变了什么（谁/在哪/结果）",
  "facts": ["后续必须记住的事实（人物状态/物件去向/时间推移），最多 5 条"]
}}"""
    return system_prompt, user_prompt


# ============================================================
# audit：整篇审计
# ============================================================

def build_audit_prompt(
    *,
    story_contract: Dict[str, Any],
    plan_scenes: List[Dict[str, Any]],
    full_plain: str,
    target_chars: int,
) -> tuple:
    system_prompt = (
        "你是短篇小说的审稿编辑。对整篇正文做完稿体检，只输出 JSON。"
        "不确定的问题宁可标 warning 也不要编造。"
    )
    scene_lines = "\n".join(
        f"- {s.get('id', '')}：{s.get('title', '')}（目标 {s.get('target_chars', s.get('budget_chars', '?'))} 字）"
        for s in plan_scenes
    )
    user_prompt = f"""# 故事规范
梗概：{story_contract.get('premise', '')}
视角：{story_contract.get('pov', '未指定')}
结局要求：{story_contract.get('ending', '未指定')}

# 分场计划
{scene_lines}

# 整篇正文（纯文本，约 {len(full_plain)} 字 / 目标 {target_chars} 字）
{full_plain}

# 审计维度
1. 结构闭合：每场目标是否兑现？结局是否落到约定落点？
2. 人物：名字/身份/状态是否前后一致？有无凭空出现或消失？
3. 时间线：时间推移是否自洽？
4. 视角：是否全程遵守约定视角？有无视角漂移？

# 输出 JSON 结构
{{
  "verdict": "pass|warnings|fail",
  "structure": "结构闭合的一句话结论",
  "findings": [
    {{"severity": "warning|error", "category": "structure|character|timeline|pov|other", "detail": "问题描述（引用原文片段佐证）"}}
  ]
}}"""
    return system_prompt, user_prompt
