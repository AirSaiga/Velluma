# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
# Velluma - NLE-ADF 3.0 「作者当前段落」/「已写内容」取源
"""
adaptive 组件共用的画布取源口径。

两个概念、一个原则：
- 「作者当前段落」（dock_generator / canon_watch）：实时段 → 画布尾部；
- 「本章已写内容」（future_projection / intent_inference / post_process /
  direction_weights 推动力）：画布全文（剥 HTML）。

原则：画布即事实源。层 1 已写事实（layer1_facts）只是沉淀审计账，
作者删改重写后即过期，永远不得代替正文进 prompt / 审阅对象 / 已达成判定
（2026-08 事故：9 天前已删除的战斗段落被 facts[-1] 顶替「当前段落」，
挂件全部锚定不存在的文本；完稿体检也曾审阅 facts 拼接而非真实正文）。

事实活性（world_model.snapshot 消费）：派生判定，不回写——规范化文本
仍是画布全文子串 = 活，否则过期。作者把删掉的段落贴回来，事实自动复活。
"""
from __future__ import annotations

import re

# 与组件侧「正文不足」闸同阈值：不足此长度的段落不参与生发/感知
MIN_PARAGRAPH_CHARS = 30


def resolve_current_paragraph(live_recent: str, content_html: str) -> str:
    """取「作者当前段落」尾部（≤500 字）。

    优先心跳实时段（前端光标段纯文本）；不足时回退画布尾部（剥 HTML）。
    两层来源都不足 MIN_PARAGRAPH_CHARS 时返回空串，调用方按「正文不足」跳过。

    短段融合（2026-09-09 实测「接不上」修复）：实时光标段是唯一保证最新
    的文本——自动保存滞后时画布尾还是旧快照，短光标段被整个丢弃会让组件
    锚定到旧尾（实测：送别对话写了几分钟，挂件一直锚着修发电机场）。现改
    为：光标段已出现在画布尾里（保存及时）→ 画布尾原样（含上下文，不重复）；
    未出现（保存滞后）→ 画布尾补上下文 + 光标段收尾（模型两头都看得见）。
    """
    live = (live_recent or "").strip()
    if live and len(live) >= MIN_PARAGRAPH_CHARS:
        return live[-500:]
    plain = written_text(content_html)
    tail = plain[-500:] if len(plain) >= MIN_PARAGRAPH_CHARS else ""
    if not tail:
        return ""  # 画布与光标段皆不足阈值（上层「正文不足」闸统一判）
    if not live:
        return tail
    norm_live = normalize_for_match(live)
    if norm_live and norm_live in normalize_for_match(tail):
        return tail  # 保存及时：光标段已在画布尾里，用带上下文的画布尾
    # 保存滞后：融合——画布尾给上下文，实时光标段收尾（拼接界是诚实的时间断层）
    keep = max(MIN_PARAGRAPH_CHARS, 500 - len(live))
    fused = tail[-keep:] + live
    return fused[-500:]


def written_text(content_html: str) -> str:
    """「本章已写内容」唯一口径：画布全文剥 HTML（与 memory_indexing 同则）。

    段落间至多一个空行；尾部空段落（作者狂按回车的 <p></p> 汤）自然剥除。
    """
    plain = re.sub(r"<[^>]+>", "\n", content_html or "")
    return re.sub(r"\n{3,}", "\n\n", plain).strip()


def normalize_for_match(text: str) -> str:
    """活性比对用的规范化：抹掉全部空白（HTML 转纯文本的换行不干扰子串判定）。"""
    return re.sub(r"\s+", "", text or "")


# 句末终止标点（含引文/括号收尾——段尾是收尾引号几乎必是完整句）
_SENTENCE_TERMINALS = set('。！？!?…‥．。”」』）)')


def ends_mid_sentence(text: str) -> bool:
    """段落尾部句子是否未写完（挂件句子级闸门）。

    半句悬着时作者要做的是把句子写完（Space 幽灵续写的活），此时推
    新画面全是噪音。最后一个非空白字符不是句末标点即视为未完。

    空段（含纯空白）返回 False：没有悬着的句子就不是半句——写完一段
    回车进新空段正是「下一段写什么」的段界时刻，挂件应正常出件
    （锚定文本由 resolve_current_paragraph 回退画布尾）。若把空段当
    半句，段界停顿会误杀挂件（2026-08-25 审计发现，勿回退）。
    """
    t = (text or "").rstrip()
    return bool(t) and (t[-1] not in _SENTENCE_TERMINALS)


def sentence_clean_tail(text: str, cap: int) -> str:
    """取尾部 ≤cap 字；截断点落在句中时丢弃窗内第一个句界前的半截句。

    2026-08-25 视野配比修复：滚动窗口扩容（200→800）后窗口起点大概率落在
    某个句子的腰上——半句开头的上文会让模型误以为要续的是窗首那句。
    在窗内找第一个句末标点或换行，弃其前；找不到句界则原样保留
    （宁要半截句不要空窗——正文可能是对话连排无终止符的长段）。
    文本本就不超 cap → 原样返回（零变化）。
    """
    t = text or ""
    if len(t) <= cap:
        return t
    window = t[-cap:]
    for i, ch in enumerate(window):
        if ch in _SENTENCE_TERMINALS or ch == "\n":
            return window[i + 1:].lstrip()
    return window
