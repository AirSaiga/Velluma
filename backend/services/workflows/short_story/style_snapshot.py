# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——文风快照（冻结装配）。

快照在 run 创建时装配一次并整体落库，正式生成全程只读快照——运行中途
作者改文风卡/负面清单/样本库不影响已启动的 run（冻结契约）。复用既有
装配面：get_effective_card（统一入口）/ render_style_positive /
load_prohibition_set（四源唯一权威）/ retrieve_author_samples_with_meta
（本书优先 global 补位）+ resolve_contract_body（质感契约按书覆盖）。
零样本/零卡可运行，personalized=false。
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from sqlalchemy import select

from backend.models import Book
from backend.repositories.style_card_repository import StyleCardRepository
from backend.services.style.prohibitions import load_prohibition_set
from backend.services.style.retrieval import retrieve_author_samples_with_meta
from backend.services.style.texture_contracts import (
    ENFORCEMENT_ENTRY_SPECS,
    resolve_contract_body,
)
from backend.services.context.settings_bundle import render_style_positive

logger = logging.getLogger("backend.services.workflows.short_story")

# 快照携带的 few-shot 样本量（逐场生成每场都注入同一批——冻结）
SNAPSHOT_SAMPLES_K = 3
SNAPSHOT_SAMPLE_MAX_CHARS = 1200
AUDITION_SAMPLES_K = 2


def _prohibition_patterns(ps: Any) -> List[Dict[str, str]]:
    """ProhibitionSet → 可序列化 pattern 清单（快照/审计确定性扫描共用）。"""
    out: List[Dict[str, str]] = []
    for entry in getattr(ps, "entries", ()) or ():
        pattern = getattr(entry, "pattern", None)
        if not pattern:
            continue
        out.append({
            "pattern": str(pattern),
            "is_regex": bool(getattr(entry, "is_regex", False)),
            "severity": str(getattr(entry, "severity", "warning") or "warning"),
            "source": str(getattr(entry, "source", "") or ""),
        })
    return out


def enforcement_patterns() -> List[List]:
    """质感契约执法词表 (pattern, is_regex) 对（审计确定性扫描用）。

    旁路合并不进四源；severity 恒 blocker（策展口径，见 texture_contracts）。
    is_regex 必须保留——字面项带正则元字符需转义，正则项原样编译。
    """
    return [[p, bool(is_re)] for p, is_re in ENFORCEMENT_ENTRY_SPECS]


async def build_style_snapshot(db, book_id: str, chapter_id: str) -> Dict[str, Any]:
    """装配冻结文风快照（纯读；任何子查询失败降级为空，不阻塞建 run）。

    副作用：无。检索 query 用空串走新近兜底流（建 run 时还没有正文）。
    """
    snapshot: Dict[str, Any] = {
        "personalized": False,
        "style_positive": "",
        "effective_card": None,
        "negative_patterns": [],
        "texture_contract_body": "",
        "samples": [],
        "sample_ids": [],
        "sample_pool": {"book_count": 0, "global_used": False},
    }

    # ---- 生效卡 + 正面画像（get_effective_card 统一入口，章级覆盖语义同 stitch）----
    card = None
    try:
        card = await StyleCardRepository(db).get_effective_card(book_id, chapter_id)
    except Exception as e:  # pragma: no cover - 防御
        logger.info(f"[ShortStory] 生效卡加载失败（降级无卡）: {e}")
    snapshot["effective_card"] = _card_dict(card)
    snapshot["style_positive"] = render_style_positive(card)

    # ---- 负面清单（四源合并）----
    book = None
    try:
        book = (await db.execute(select(Book).where(Book.id == book_id))).scalar_one_or_none()
    except Exception as e:  # pragma: no cover - 防御
        logger.info(f"[ShortStory] Book 加载失败: {e}")
    try:
        ps = await load_prohibition_set(db, book=book, style_card=card)
        snapshot["negative_patterns"] = _prohibition_patterns(ps)
    except Exception as e:
        logger.warning(f"[ShortStory] 负面清单加载失败（降级空）: {e}")

    # ---- 质感契约 resolved body（short_scene 消费，按书覆盖）----
    try:
        overrides = getattr(book, "texture_contracts", None) if book is not None else None
        snapshot["texture_contract_body"] = resolve_contract_body(
            "anti_pseudo_sensory", overrides if isinstance(overrides, dict) else None,
        )
    except Exception as e:  # pragma: no cover - 防御
        logger.info(f"[ShortStory] 质感契约解析失败（用系统默认）: {e}")
        snapshot["texture_contract_body"] = resolve_contract_body("anti_pseudo_sensory")

    # ---- 样本池（本书优先 global 补位——retrieve 内建「补位不抢位」）----
    try:
        pairs = await retrieve_author_samples_with_meta(
            db, book_id, query_text="", k=SNAPSHOT_SAMPLES_K,
            max_chars=SNAPSHOT_SAMPLE_MAX_CHARS,
        )
        scene_types = await _sample_scene_types(db, [sid for sid, _t in pairs])
        snapshot["samples"] = [
            {"id": sid or "", "content": text, "scene_type": scene_types.get(sid or "", "")}
            for sid, text in pairs
        ]
        snapshot["sample_ids"] = [sid for sid, _t in pairs]
    except Exception as e:
        logger.warning(f"[ShortStory] 样本检索失败（降级空，personalized=false）: {e}")
        pairs = []

    snapshot["personalized"] = bool(snapshot["style_positive"] or pairs)
    # 前端展示用计数字段（detail 契约）
    snapshot["sample_count"] = len(snapshot["samples"])
    snapshot["card_present"] = snapshot["effective_card"] is not None
    snapshot["negative_count"] = len(snapshot["negative_patterns"])
    return snapshot


async def _sample_scene_types(db, sample_ids: List[str]) -> Dict[str, str]:
    """补齐样本的 scene_type（供后续按场选样；查询失败静默空）。"""
    ids = [s for s in sample_ids if s]
    if not ids:
        return {}
    try:
        from backend.models import AuthorSample
        from uuid import UUID as _UUID

        uuids = []
        for s in ids:
            try:
                uuids.append(_UUID(s))
            except (ValueError, AttributeError):
                continue
        if not uuids:
            return {}
        rows = (await db.execute(
            select(AuthorSample).where(AuthorSample.id.in_(uuids))
        )).scalars().all()
        return {str(r.id): str(r.scene_type or "") for r in rows}
    except Exception as e:  # pragma: no cover - 防御
        logger.info(f"[ShortStory] 样本 scene_type 补齐失败（忽略）: {e}")
        return {}


def _card_dict(card: Any) -> Dict[str, Any]:
    """生效卡冻结为可序列化 dict（整卡覆盖语义，恢复时不回查库）。"""
    if card is None:
        return None
    out: Dict[str, Any] = {}
    for attr in ("positive_profile", "negative_list", "paragraph_rhythm", "locked_keys"):
        val = getattr(card, attr, None)
        if val:
            out[attr] = val
    return out or None
