# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布测试共用夹具（真实 SQLite 临时库 + LLM 桩），复用短故事 testkit 的
make_stack / FakeResult（同一套沙箱纪律：不建子目录、不碰真实 data/）。"""
from __future__ import annotations

import asyncio
import uuid
from typing import List, Optional

import backend.models as m
from backend.services.workflows.short_story.testkit import FakeResult, make_stack, seed_book_chapter  # noqa: F401


def new_id() -> str:
    return str(uuid.uuid4())


def section(node_id: str, text: str) -> str:
    return f'<section data-story-node-id="{node_id}"><p>{text}</p></section>'


async def _seed_graph(db, *, chapters: int = 1, content: Optional[str] = None):
    book, chapter = await seed_book_chapter(db)
    extra = []
    for i in range(2, chapters + 1):
        ch = m.Chapter(book_id=book.id, chapter_number=i, chapter_name=f"{i}", content_text="")
        db.add(ch)
        extra.append(ch)
    if content is not None:
        chapter.content_text = content
    await db.flush()
    graph = m.StoryGraph(book_id=book.id, revision=1, premise="雨夜，退休司机再次坐上过去的线路")
    db.add(graph)
    await db.commit()
    return book, chapter, extra, graph


def seed_graph(chapters: int = 1, content: Optional[str] = None):
    """建库 + 一本书（N 章）+ 一张图；返回 (maker, book_id, chapter_ids, graph_id)。"""
    _engine, maker = make_stack()

    async def go():
        async with maker() as db:
            book, chapter, extra, graph = await _seed_graph(db, chapters=chapters, content=content)
            return str(book.id), [str(chapter.id)] + [str(c.id) for c in extra], str(graph.id)

    book_id, chapter_ids, graph_id = asyncio.run(go())
    return maker, book_id, chapter_ids, graph_id


def llm_result(text: str) -> FakeResult:
    return FakeResult(text)
