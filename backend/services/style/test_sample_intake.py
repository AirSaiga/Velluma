# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""长文本智能入册对拍：语义切片、内容保全、长度上限与逐段场景分拣。"""
import re

import backend.services.style.sample_intake as intake


def _compact(text):
    return re.sub(r"\s+", "", text or "")


def test_short_text_stays_single_and_gets_auto_scene(monkeypatch):
    monkeypatch.setattr(intake, "detect_scene_type", lambda text: "dialogue")
    text = "“先别进去。”她按住门把。"
    plans = intake.plan_author_samples(text)
    assert len(plans) == 1
    assert plans[0].content == text
    assert plans[0].scene_type == "dialogue"


def test_long_chapter_is_balanced_and_preserves_all_content():
    text = "雨落在青石板上，他停在门前没有进去。" * 400
    chunks = intake.slice_author_text(text)
    assert len(text) > 7000
    assert len(chunks) >= 6
    assert all(0 < len(chunk) <= 1200 for chunk in chunks)
    # 片长差距来自完整句子，不能出现整章开头 1200 + 其余全被丢弃的形态。
    assert max(map(len, chunks)) - min(map(len, chunks)) <= 240
    assert _compact("".join(chunks)) == _compact(text)
    assert "".join(chunks).count("。") == text.count("。")


def test_regular_prose_only_breaks_at_sentence_boundaries():
    text = "风穿过空厂房。他听见铁门在身后合上。她没有回头。" * 120
    chunks = intake.slice_author_text(text)
    assert len(chunks) > 1
    assert all(chunk.endswith("。") for chunk in chunks)


def test_oversized_single_sentence_still_respects_hard_cap_without_loss():
    text = "他" * 3000 + "。"
    chunks = intake.slice_author_text(text)
    assert len(chunks) == 3
    assert all(len(chunk) <= 1200 for chunk in chunks)
    assert "".join(chunks) == text


def test_every_chunk_is_classified_independently(monkeypatch):
    monkeypatch.setattr(intake, "detect_scene_type", lambda text: "action" if "冲" in text else "general")
    text = ("他冲出走廊。" * 500) + ("她坐在窗边。" * 500)
    plans = intake.plan_author_samples(text)
    assert len(plans) > 1
    assert all(p.scene_type in ("action", "general") for p in plans)
    assert {p.scene_type for p in plans} == {"action", "general"}


def test_blank_input_produces_no_sample():
    assert intake.plan_author_samples(" \n\n ") == []
