# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""作品类型 API 与旧数据迁移：短篇单篇正文、长篇分章，显式选择不可被覆盖。"""
import asyncio

import backend.models as m
from backend.db_sqlite.schema import init_db_sqlite
from backend.core.dependencies import get_db
from backend.routes import books as rt
from backend.services.workflows.short_story.testkit import make_stack, seed_book_chapter
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text


def make_client(maker):
    app = FastAPI()
    app.include_router(rt.router)

    async def override_get_db():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_book_work_kind_create_update_and_validation():
    _, maker = make_stack()
    client = make_client(maker)
    default = client.post('/api/books', json={'title': '默认长篇'})
    assert default.status_code == 201
    assert default.json()['work_kind'] == 'novel'

    short = client.post('/api/books', json={'title': '单篇短篇', 'work_kind': 'short_story'})
    assert short.status_code == 201
    assert short.json()['work_kind'] == 'short_story'
    book_id = short.json()['id']
    assert client.get(f'/api/books/{book_id}').json()['work_kind'] == 'short_story'

    changed = client.put(f'/api/books/{book_id}', json={'work_kind': 'novel'})
    assert changed.status_code == 200
    assert changed.json()['work_kind'] == 'novel'
    invalid = client.put(f'/api/books/{book_id}', json={'work_kind': 'novella'})
    assert invalid.status_code == 422


def test_book_work_kind_migration_recognizes_only_legacy_short_runs_and_preserves_choices():
    engine, maker = make_stack()

    async def seed():
        async with maker() as db:
            short, chapter = await seed_book_chapter(db)
            short.title = '旧短篇'
            run = m.ShortStoryRun(book_id=short.id, chapter_id=chapter.id, target_chars=6000, brief={})
            db.add(run)
            other = m.Book(title='普通旧书')
            chosen = m.Book(title='作者明确选择', work_kind='short_story')
            db.add_all([other, chosen])
            await db.commit()
            # 模拟新增列之前的老库：所有类型未知；迁移后仅旧 run 推为短篇，其余默认长篇。
            await db.execute(text("UPDATE books SET work_kind=NULL WHERE title != '作者明确选择'"))
            await db.commit()  # 初始化使用另一条连接，必须先提交模拟的老库状态
            return short.id, other.id, chosen.id

    short_id, other_id, chosen_id = asyncio.run(seed())
    asyncio.run(init_db_sqlite(engine, maker))

    async def read(book_id):
        async with maker() as db:
            book = await db.get(m.Book, book_id)
            return book.work_kind

    assert asyncio.run(read(short_id)) == 'short_story'
    assert asyncio.run(read(other_id)) == 'novel'
    assert asyncio.run(read(chosen_id)) == 'short_story'
