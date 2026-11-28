# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""文风快照对拍（真实 SQLite 临时库，零 LLM）。

对拍口径：零样本零卡可运行（personalized=false + 计数字段）；有样本时
本书优先冻结（含 scene_type 供后续按场选样）；质感契约按书覆盖进快照。

临时目录：优先 VELLUMA_TEST_TMP 指定的基目录（沙箱会话用），缺省走
tempfile.mkdtemp（常规开发环境）。不使用 pytest tmp_path 夹具。
"""
import asyncio
import os
import tempfile

import pytest

import backend.models as m
from backend.db_sqlite import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite

from backend.services.workflows.short_story.style_snapshot import build_style_snapshot


def _temp_db_path() -> str:
    """临时库文件路径（不建子目录——沙箱会话对运行时新建目录有 ACL 限制）。

    优先 VELLUMA_TEST_TMP 基目录；缺省 tempfile 缓存目录（常规环境）。
    """
    base = os.environ.get("VELLUMA_TEST_TMP") or tempfile.gettempdir()
    os.makedirs(base, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="ss_", suffix=".db", dir=base)
    os.close(fd)
    os.remove(path)  # sqlite 需要自己建文件；先占名再释放
    return path


def _make_stack():
    db_path = _temp_db_path()
    engine = build_sqlite_engine(db_path)
    maker = build_sqlite_sessionmaker(engine)
    asyncio.run(init_db_sqlite(engine, maker))
    return engine, maker


async def _seed(db):
    book = m.Book(title="灯塔与雾")
    db.add(book)
    await db.flush()
    ch = m.Chapter(book_id=book.id, chapter_number=1, chapter_name="一")
    db.add(ch)
    await db.commit()
    return book, ch


class TestStyleSnapshot:
    def test_zero_samples_zero_card_runs(self):
        engine, maker = _make_stack()

        async def scenario():
            async with maker() as db:
                book, ch = await _seed(db)
                snap = await build_style_snapshot(db, str(book.id), str(ch.id))
                return snap

        snap = asyncio.run(scenario())
        assert snap["personalized"] is False
        assert snap["samples"] == []
        assert snap["sample_count"] == 0
        assert snap["card_present"] is False
        assert snap["negative_count"] >= 0  # 系统陈词库种子层可能非空
        # 质感契约冻结了系统默认 body（可解析 resolved body 非空）
        assert snap["texture_contract_body"].strip()

    def test_samples_frozen_with_scene_type_and_counts(self):
        engine, maker = _make_stack()

        async def scenario():
            async with maker() as db:
                book, ch = await _seed(db)
                db.add(m.AuthorSample(
                    book_id=book.id, content="海风咸涩，灯影摇晃。",
                    source="manual", scene_type="lyrical",
                ))
                db.add(m.StyleCard(
                    book_id=book.id,
                    positive_profile={"tone": "冷峻"},
                    negative_list=[{"word": "梦境收尾", "severity": "hard"}],
                ))
                await db.commit()
                snap = await build_style_snapshot(db, str(book.id), str(ch.id))
                return snap

        snap = asyncio.run(scenario())
        assert snap["personalized"] is True
        assert snap["sample_count"] == 1
        assert snap["card_present"] is True
        assert snap["samples"][0]["scene_type"] == "lyrical"
        assert snap["samples"][0]["content"].startswith("海风咸涩")
        assert snap["style_positive"]  # 画像已渲染
        patterns = {p["pattern"] for p in snap["negative_patterns"]}
        assert "梦境收尾" in patterns
        assert snap["negative_count"] == len(snap["negative_patterns"]) > 0

    def test_texture_contract_book_override_frozen(self):
        engine, maker = _make_stack()

        async def scenario():
            async with maker() as db:
                book = m.Book(title="覆盖书",
                              texture_contracts={"anti_pseudo_sensory": {"body": "本书规矩：只写动作。"}})
                db.add(book)
                await db.flush()
                ch = m.Chapter(book_id=book.id, chapter_number=1, chapter_name="一")
                db.add(ch)
                await db.commit()
                return book, ch, await build_style_snapshot(db, str(book.id), str(ch.id))

        _book, _ch, snap = asyncio.run(scenario())
        assert snap["texture_contract_body"] == "本书规矩：只写动作。"
