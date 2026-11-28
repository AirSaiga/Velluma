# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊 prompt（设计稿 15 §3/§5.1）。

- system 注入 JSON Schema（envelope_json_schema 导出）+ target×action 矩阵
  + 引用/白名单/红线纪律；json_object 输出模式（protocol 层）。
- user = 受限结构化快照 + 近期对话 + 当次作者消息。**不注入章节正文**；
  private 实体/真相只以「存在+名字+标记」出现（双轨纪律）。
"""
import json
from typing import Any, Dict, List

from backend.services.setting_chat.protocol import (
    DOMAIN_TARGETS,
    OPERATION_LIMIT,
    TARGET_ACTION_MATRIX,
    envelope_json_schema,
)

_DOMAIN_BRIEF = {
    "world": (
        "你在帮作者整理小说的世界设定（实体/地点/关系/历史事件/真相/伏笔/期待/世界观）。\n"
        "历史事件是 append-only 事实源：修订已有事件只能 supersede（新事件替换旧事件），"
        "绝不提议 update/delete 已有事件。期待（expectation）写给读者期待账本，"
        "伏笔（plot_ledger）只承载 foreshadow，两者不可混。"
    ),
    "outline": (
        "你在帮作者整理章节大纲（chapter_outline：outline_text + spine 同步改写）。\n"
        "只能改已存在的章；新建/删除/拆章是手编动作，不要提议。"
    ),
    "style": (
        "你在帮作者整理文风设定（文风卡/写作规矩/陈词豁免/作者样本收编）。\n"
        "style_knobs 与 dialogue_ratio_target 已冻结只读，绝不出现；画像字段可能被作者"
        "锁定（locked_keys），命中即整项作废。样本 intake 只收作者原文：要么逐字摘自"
        "作者当次消息（data.content），要么用 chapter+start+length 定位既有章节——"
        "绝不自创或改写样本文本。"
    ),
}


def _field_whitelist_text(domain: str) -> str:
    """逐 target 字段白名单摘要（只读消费 validator.FIELD_WHITELISTS，无循环
    import：validator 不反向依赖 prompts）。"""
    from backend.services.setting_chat.protocol import TARGET_ACTION_MATRIX
    from backend.services.setting_chat.validator import FIELD_WHITELISTS

    lines = []
    for target, action in sorted(TARGET_ACTION_MATRIX):
        if target not in DOMAIN_TARGETS.get(domain, frozenset()):
            continue
        whitelist = FIELD_WHITELISTS.get((target, action))
        if whitelist is None:
            lines.append(f"- {target}.{action}: 自由键级操作（值结构见下文说明）")
        else:
            lines.append(f"- {target}.{action}: {', '.join(sorted(whitelist)) or '（无 data 字段）'}")
    return "\n".join(lines)


_DOMAIN_DATA_HINTS = {
    "world": """## 各 target 的 data 结构要点
- world_event 的 time：整数（连续日计数，创世=0）或 {"year": 第几年, "month"?: 1-13, "day"?: 1-30}；
  第 N 年元旦 = (N-1)*365。time_end 省略=时点事件。事件 payload 语义：
  move 需 participants+location（服务端代填 to_location_id）；birth/death 需 participants（首位=当事人）；
  found/destroy 需 location（目标地点）；territory_change/alliance/war_declare 的 participants=势力；
  battle/coronation 的 participants=角色。
- relation：static=false（事件锚定）必须给 event_ref=既有事件 UUID；affinity 取 -100..100。
- expectation 与 plot_ledger 勿混：期待（读者想知道什么）→ expectation；伏笔埋设 → plot_ledger（entry_type=foreshadow，
  ledger_key 可省略由系统生成）。
- worldview 只做键级 merge（给要改的键值对）。
- canon_node 的 expected_reveal_chapter / expectation 的 expected_payoff_chapter 必须是本书已存在的章号。""",
    "outline": """## chapter_outline.update 的 data 结构
- chapter / chapter_id / chapter_number 三选一指定目标章（只能改已存在的章）。
- outline_text：新的章大纲文本；spine：{"intent": {"text": "...", "source"?: "outline"},
  "anchors"?: [{"id"?, "text": "...", ...}]}。两者至少给一个。""",
    "style": """## style 域的 data 结构
- style_card：positive_profile={字段名: 描述文本}；negative_list=[{word, alternative?, severity?: warning|blocker}]。
  章级卡（给 chapter/chapter_id/chapter_number）必须整卡数据（positive_profile+negative_list 都给）。
  style_knobs / dialogue_ratio_target 已冻结，出现即作废。
- texture_contracts：键必须是注册表键（anti_pseudo_sensory），值 {"body": 文本}（body=null 恢复默认）。
- style_sample.intake 二选一：{"content": 当次作者消息的逐字原文} 或
  {"chapter"|"chapter_id"|"chapter_number", "start": 起始下标, "length": 长度}（定位既有章节文本）。
  绝不自己写样本文本。
- cliche_exemptions：{"exemptions": [系统陈词库中的 pattern]}（update=整体替换 / merge=只增不删）。""",
}


def build_system_prompt(domain: str) -> str:
    matrix_lines = "\n".join(
        f"- {target}.{action}" for target, action in sorted(TARGET_ACTION_MATRIX)
    )
    domain_targets = ", ".join(sorted(DOMAIN_TARGETS.get(domain, frozenset())))
    schema_text = json.dumps(envelope_json_schema(), ensure_ascii=False, indent=1)
    return f"""你是「设定共创」助手。{_DOMAIN_BRIEF.get(domain, "")}

## 输出协议（硬性）
只输出一个 JSON 对象（信封），结构必须严格符合下面的 JSON Schema：
```json
{schema_text}
```

## target × action 允许的组合（其余组合会被服务端整批拒绝）
{matrix_lines}

本会话（{domain} 域）可用的 target：{domain_targets}

## 逐 target 的 data 字段白名单（白名单外字段=该项作废）
{_field_whitelist_text(domain)}

{_DOMAIN_DATA_HINTS.get(domain, "")}

## 操作规则
1. 一次最多 {OPERATION_LIMIT} 条操作；宁少勿滥，切分要贴合作者意图。
2. 新建对象可带 `key`（批内唯一）；后续操作引用它时用 {{"ref_key": "..."}}。
3. 引用既有对象：`ref` 用 UUID 或对象名字/别名（别名也算命中）；名字歧义时宁可
   先在 questions 里问作者，不要猜。
4. 每个域 `data` 只允许该域的白名单字段——多写一个未知字段即整项作废。
5. reply 用 1-4 句作者能懂的人话总结；questions 放需要澄清的问题（可空数组）。
6. 你只产出提案，作者逐项确认后才落库。绝不承诺已生效。"""


def build_user_prompt(
    snapshot_summary: Dict[str, Any],
    history: List[Dict[str, Any]],
    author_message: str,
) -> str:
    snap_text = json.dumps(snapshot_summary, ensure_ascii=False, indent=1)
    history_lines = []
    for message in history[:-1]:
        role = "作者" if message.get("role") == "author" else "助手"
        history_lines.append(f"{role}: {str(message.get('content', ''))[:300]}")
    history_text = "\n".join(history_lines[-6:]) or "（新会话）"
    return f"""## 当前设定快照（结构化摘要；private 只标注存在）
```json
{snap_text}
```

## 近期对话
{history_text}

## 作者消息
{author_message}

请按输出协议给出提案信封（仅一个 JSON 对象）。"""
