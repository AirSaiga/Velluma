# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇测试共用夹具基建（真实 SQLite 临时库 + LLM 桩形态）。

沙箱会话说明：临时库用基目录下的**文件**（不建子目录——运行时新建目录
的子项写入在本会话环境会被 ACL 拒绝）。VELLUMA_TEST_TMP 指定基目录，
缺省 tempfile 缓存目录（常规开发环境行为与 test_book_archive 等价）。
"""
import asyncio
import os
import tempfile

import backend.models as m
from backend.db_sqlite import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite


def temp_db_path():
    base = os.environ.get("VELLUMA_TEST_TMP") or tempfile.gettempdir()
    os.makedirs(base, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="ss_", suffix=".db", dir=base)
    os.close(fd)
    os.remove(path)
    return path


def make_stack():
    engine = build_sqlite_engine(temp_db_path())
    maker = build_sqlite_sessionmaker(engine)
    asyncio.run(init_db_sqlite(engine, maker))
    return engine, maker


async def seed_book_chapter(db):
    book = m.Book(title="灯塔与雾")
    db.add(book)
    await db.flush()
    chapter = m.Chapter(book_id=book.id, chapter_number=1, chapter_name="一")
    db.add(chapter)
    await db.commit()
    return book, chapter


def make_plan(n_scenes=2, target=6000, texts=None):
    """构造最小可跑 plan（已归一形态：id/title/goal/beats/target_chars）。"""
    budgets = [target // n_scenes] * n_scenes
    budgets[-1] = target - sum(budgets[:-1])
    scenes = []
    for i in range(n_scenes):
        scenes.append({
            "id": f"scene_{i + 1}",
            "title": f"第 {i + 1} 场",
            "goal": "推进",
            "beats": ["要点"],
            "target_chars": budgets[i],
        })
    return {"scenes": scenes}


class FakeResult:
    """call_llm_with_usage 结果桩（与 LLMResult 同形）。"""

    def __init__(self, content, finish_reason="stop"):
        self.content = content
        self.finish_reason = finish_reason
        self.usage = {"prompt_tokens": 10, "completion_tokens": 5}
        self.model_name = "fake"
        self.latency_ms = 1


def cn_text(prefix, n):
    """生成 n 个中文字符的正文段（前缀只出现一次——测试按前缀计数判追加）。"""
    base = "海雾漫过灯塔石阶灯影摇晃潮声如诉"
    filler = (base) * (n // len(base) + 2)
    s = prefix + filler
    return s[:n]
