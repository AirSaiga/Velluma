# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""智能入册路由对拍：长文多段落库、批量向量、默认本书与自动场景。"""
import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import backend.routes.style.samples as samples_mod
from backend.schemas import AuthorSampleIntakeRequest


class _FakeBookRepo:
    def __init__(self, book_id):
        self.book_id = book_id

    async def get_by_id(self, book_id):
        return SimpleNamespace(id=book_id) if book_id == self.book_id else None


class _FakeSampleRepo:
    def __init__(self):
        self.captured = []

    async def create_with_embedding(self, **kwargs):
        self.captured.append(kwargs)
        return SimpleNamespace(
            id=uuid.uuid4(),
            book_id=kwargs["book_id"],
            chapter_id=None,
            scene_type=kwargs["scene_type"],
            content=kwargs["content"],
            source=kwargs["source"],
            era=kwargs["era"],
            favorite=kwargs["favorite"],
            scope=kwargs["scope"],
            word_count=len(kwargs["content"]),
            created_at=datetime(2026, 11, 17, tzinfo=timezone.utc),
        )


class _FakeDb:
    async def commit(self):
        pass

    async def refresh(self, obj):
        pass


def test_long_input_creates_multiple_samples_with_one_batch_embedding(monkeypatch):
    book_id = uuid.uuid4()
    repo = _FakeSampleRepo()
    calls = []

    async def fake_embeddings(texts):
        calls.append(list(texts))
        return [[0.1, 0.2] for _ in texts]

    monkeypatch.setattr(samples_mod, "get_embeddings", fake_embeddings)
    text = "雨落在青石板上，他停在门前没有进去。" * 220
    created = asyncio.run(samples_mod.intake_author_samples(
        book_id=book_id,
        payload=AuthorSampleIntakeRequest(content=text),
        db=_FakeDb(), repo=repo, book_repo=_FakeBookRepo(book_id),
    ))

    assert len(text) > 3500
    assert len(created) > 1
    assert len(calls) == 1  # 整批一次向量调用，不是逐片一次
    assert calls[0] == [p["content"] for p in repo.captured]
    assert all(p["source"] == "manual" for p in repo.captured)
    assert all(p["scope"] == "book" for p in repo.captured)
    assert all(p["era"] == "recent" for p in repo.captured)
    assert all(p["embedding"] == [0.1, 0.2] for p in repo.captured)
    assert all(len(p["content"]) <= 1200 for p in repo.captured)


def test_short_input_auto_classifies_and_forwards_global_scope(monkeypatch):
    book_id = uuid.uuid4()
    repo = _FakeSampleRepo()

    async def no_embeddings(texts):
        return [[] for _ in texts]

    monkeypatch.setattr(samples_mod, "get_embeddings", no_embeddings)
    created = asyncio.run(samples_mod.intake_author_samples(
        book_id=book_id,
        payload=AuthorSampleIntakeRequest(
            content="“别回头。”她压低声音。",
            scope="global",
        ),
        db=_FakeDb(), repo=repo, book_repo=_FakeBookRepo(book_id),
    ))

    assert len(created) == 1
    assert created[0].scene_type == "dialogue"
    assert created[0].scope == "global"
    assert repo.captured[0]["embedding"] is None
