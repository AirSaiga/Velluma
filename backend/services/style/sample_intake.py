# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""作者长文本智能入册：按语义边界切片，再逐段自动分拣场景。

设计意图：作者只负责粘贴作品，不该先学习「1200 字注入上限 / scene_type」
这些内部机制。短文本保持一段；长文本按句号、段落等自然边界均衡切片，
每段不超过生成检索的单条上限，最后逐段调用既有场景判定器。

红线：
- 不打乱原文顺序；「分拣」是逐段打标签，不是重排内容。
- 不丢句读与段落边界；仅去除每段首尾空白。
- 常规文本不在句子中间断刀；只有单句自身超过硬上限时才退而按逗号或
  硬边界切分，保证任何片段都不会在检索时被二次截断。
- 自动判定沿用 scene_hint 的保守口径，只产 dialogue/action/lyrical/general；
  suspense 仍需作者事后明示，避免把普通紧张段落误标成悬疑。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List

from backend.services.context.budget import AUTHOR_SAMPLE_MAX_CHARS
from backend.services.style.scene_hint import SCENE_GENERAL, detect_scene_type

# 小于此长度的一段文字没有拆分收益，直接作为单条样本。
AUTO_SPLIT_MIN_CHARS = 1600
# 均衡目标略低于检索硬上限，给句界与段落边界留出余量。
SAMPLE_CHUNK_TARGET_CHARS = 1000
# 短尾重平衡阈值：尽量避免最后一个碎片只有一两句话。
_MIN_TAIL_CHARS = 240
_MIN_PREVIOUS_AFTER_MOVE_CHARS = 400

_SENTENCE_END_CHARS = frozenset("。！？!?…")
_CLOSING_CHARS = frozenset("\"'”’」』】）)")
_SOFT_BREAK_RE = re.compile(r"[，；、：,;]")


@dataclass(frozen=True)
class SampleChunkPlan:
    """一段待入册文本及其自动场景标签。"""

    content: str
    scene_type: str


def _atomic_units(text: str) -> List[str]:
    """切成保原文的句子/换行原子；所有原子按序拼接与输入逐字一致。"""
    units: List[str] = []
    start = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch not in _SENTENCE_END_CHARS and ch != "\n":
            i += 1
            continue
        i += 1
        # 连续句末标点与后引号属于同一句；换行连同空行一起保留。
        while i < len(text) and text[i] in _SENTENCE_END_CHARS:
            i += 1
        while i < len(text) and text[i] in _CLOSING_CHARS:
            i += 1
        if ch == "\n":
            while i < len(text) and text[i] == "\n":
                i += 1
        units.append(text[start:i])
        start = i
    if start < len(text):
        units.append(text[start:])
    return units


def _split_oversized_unit(unit: str, max_chars: int) -> List[str]:
    """单句超限时先找靠近上限的逗号类边界，实在没有才硬切。"""
    if len(unit) <= max_chars:
        return [unit]
    out: List[str] = []
    rest = unit
    while len(rest) > max_chars:
        window = rest[:max_chars]
        cuts = [m.end() for m in _SOFT_BREAK_RE.finditer(window)]
        cut = cuts[-1] if cuts and cuts[-1] >= max_chars * 0.6 else max_chars
        out.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        out.append(rest)
    return out


def _length(units: List[str]) -> int:
    return sum(len(u) for u in units)


def _pack_balanced(text: str, target_chars: int, max_chars: int) -> List[str]:
    """按预计片数均衡装包，并在可行时把过短尾片向前重平衡。"""
    units: List[str] = []
    for atom in _atomic_units(text):
        units.extend(_split_oversized_unit(atom, max_chars))
    if not units:
        return []

    estimated = max(1, math.ceil(len(text) / target_chars))
    soft_target = min(max_chars, max(1, math.ceil(len(text) / estimated)))
    packed: List[List[str]] = []
    current: List[str] = []
    for unit in units:
        if current and _length(current) + len(unit) > soft_target:
            packed.append(current)
            current = []
        current.append(unit)
    if current:
        packed.append(current)
    if len(packed) < 2:
        return ["".join(packed[0]).strip()] if packed else []

    # 短尾优先并回前片；无法合并则从前片尾部借完整原子，不硬凑不丢字。
    tail = packed[-1]
    previous = packed[-2]
    if len("".join(tail).strip()) < _MIN_TAIL_CHARS:
        if _length(previous) + _length(tail) <= max_chars:
            previous.extend(tail)
            packed.pop()
        else:
            while (
                len("".join(tail).strip()) < _MIN_TAIL_CHARS
                and len(previous) > 1
            ):
                candidate = previous[-1]
                if (
                    _length(previous) - len(candidate) < _MIN_PREVIOUS_AFTER_MOVE_CHARS
                    or _length(tail) + len(candidate) > max_chars
                ):
                    break
                previous.pop()
                tail.insert(0, candidate)

    return ["".join(chunk).strip() for chunk in packed if "".join(chunk).strip()]


def slice_author_text(
    text: str,
    *,
    target_chars: int = SAMPLE_CHUNK_TARGET_CHARS,
    max_chars: int = AUTHOR_SAMPLE_MAX_CHARS,
) -> List[str]:
    """把作者输入切成可直接检索注入的片段，保持原序与全部非空白字符。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) < AUTO_SPLIT_MIN_CHARS:
        return [cleaned]
    if target_chars <= 0 or max_chars <= 0 or target_chars > max_chars:
        raise ValueError("切片长度参数不合法")
    return _pack_balanced(cleaned, target_chars, max_chars)


def plan_author_samples(text: str) -> List[SampleChunkPlan]:
    """长文自动切片 + 每段自动场景分拣；空输入返回空列表。"""
    return [
        SampleChunkPlan(
            content=chunk,
            scene_type=detect_scene_type(chunk) or SCENE_GENERAL,
        )
        for chunk in slice_author_text(text)
    ]
