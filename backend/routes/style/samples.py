# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""端点：/books/{id}/samples —— 作者样本库（手动/章节收编/黄金片段导入）。

样本是文风 few-shot 与指纹语料的唯一来源；向量经 get_embedding 自动生成，
失败不阻断（新近兜底检索仍可用）。
"""
from __future__ import annotations

import re
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.dependencies import get_db
from backend.models import Chapter
from backend.repositories import AuthorSampleRepository, BookRepository
from backend.schemas import (
    AuthorSampleCreate,
    AuthorSampleIntakeRequest,
    AuthorSamplePatchRequest,
    AuthorSampleResponse,
    AuthorSampleSearchHit,
    AuthorSampleSearchRequest,
    SamplesFromChaptersRequest,
)
from backend.services.llm.embedding import get_embedding, get_embeddings
from backend.services.style.sample_intake import plan_author_samples
from backend.services.utils.html_text import html_to_plain
from backend.services.utils.logging import get_runtime_logger

from ._deps import get_author_sample_repo, get_book_repo

logger = get_runtime_logger(__name__)

router = APIRouter(prefix="/api", tags=["style"])


def _reject_adopted_ghost_global(source: Optional[str], scope: Optional[str]) -> None:
    """红线校验（全局笔迹库批）：source=adopted_ghost 的样本禁止成为 global。

    AI 学 AI 不跨库扩散——采纳幽灵收编的样本只能留在本书内做 few-shot；
    创建与修改通路共用此闸（422）。scope 为 book/缺省时不受限。
    """
    if str(source or "") == "adopted_ghost" and str(scope or "book") == "global":
        raise HTTPException(
            status_code=422,
            detail="采纳幽灵样本不能进「我的笔迹库」（AI 学 AI 不跨库扩散，本书内使用不受限）",
        )


# ============================================================
# AuthorSample 端点
# ============================================================

@router.get("/books/{book_id}/samples", response_model=List[AuthorSampleResponse])
async def list_author_samples(
    book_id: UUID,
    scene_type: Optional[str] = Query(None, description="场景类型过滤"),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """列出书籍的作者样本（本书 + 全库 global 合并，各段内新→旧）。

    本书样本在前，「我的笔迹库」global 样本（其它书挂入的）在后补位展示；
    每条回显 scope 字段供前端分区渲染。scene_type 过滤只作用于本书段
    （global 段是跨书池，无本书场景对齐口径）。
    """
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")

    book_samples = await repo.list_by_book(book_id, scene_type=scene_type)
    try:
        global_samples = await repo.list_global(exclude_book_id=book_id)
    except Exception as e:
        # 展示面兜底：全局池查询失败只降级为本书段，不让列表 500
        logger.warning(f"[AuthorSample] 全局池查询失败（降级为本书段）: {e}")
        global_samples = []
    return book_samples + global_samples


@router.post("/books/{book_id}/samples", response_model=AuthorSampleResponse, status_code=201)
async def create_author_sample(
    book_id: UUID,
    payload: AuthorSampleCreate,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """创建作者样本（保存时自动向量化）。"""
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")

    _reject_adopted_ghost_global(payload.source, payload.scope)

    # 向量化（失败不阻断，embedding 留空）
    embedding = None
    try:
        embedding = await get_embedding(payload.content)
    except Exception as e:
        logger.warning(f"[AuthorSample] 向量化失败（不阻断创建）: {e}")

    sample = await repo.create_with_embedding(
        book_id=book_id,
        content=payload.content,
        scene_type=payload.scene_type,
        chapter_id=payload.chapter_id,
        source=payload.source,
        era=payload.era,
        favorite=payload.favorite,
        scope=payload.scope,
        embedding=embedding,
    )
    await db.commit()
    await db.refresh(sample)
    return sample


@router.post("/books/{book_id}/samples/intake", response_model=List[AuthorSampleResponse], status_code=201)
async def intake_author_samples(
    book_id: UUID,
    payload: AuthorSampleIntakeRequest,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """智能入册：长文自动按语义边界切片，并逐段自动识别场景。

    作者只提交整段原文，不必先理解 few-shot 的 1200 字上限或手动给每段
    分类。短篇保持一条；长篇返回多条，顺序与原文一致。source 恒为 manual，
    归属/时期由请求控制（前端默认 book/recent）。
    向量按整批一次获取，未配置或失败时对应样本 embedding=None，仍走兜底检索。
    """
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")

    plans = plan_author_samples(payload.content)
    if not plans:
        raise HTTPException(status_code=422, detail="样本正文不能为空")

    try:
        vectors = await get_embeddings([plan.content for plan in plans])
    except Exception as e:
        # get_embeddings 自身已做等长降级；此处防未来实现变化或意外异常阻断入册。
        logger.warning(f"[AuthorSampleIntake] 批量向量化失败（全部走兜底检索）: {e}")
        vectors = []

    created = []
    for index, plan in enumerate(plans):
        embedding = vectors[index] if index < len(vectors) else []
        sample = await repo.create_with_embedding(
            book_id=book_id,
            content=plan.content,
            scene_type=plan.scene_type,
            source="manual",
            era=payload.era,
            favorite=payload.favorite,
            scope=payload.scope,
            embedding=embedding or None,
        )
        created.append(sample)

    await db.commit()
    for sample in created:
        await db.refresh(sample)
    return created


@router.delete("/books/{book_id}/samples/{sample_id}", status_code=204)
async def delete_author_sample(
    book_id: UUID,
    sample_id: UUID,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
):
    """删除作者样本。"""
    sample = await repo.get_by_id(sample_id)
    if not sample or sample.book_id != book_id:
        raise HTTPException(status_code=404, detail="样本不存在")
    await repo.delete(sample)
    await db.commit()


@router.post("/books/{book_id}/samples/search", response_model=List[AuthorSampleSearchHit])
async def search_author_samples(
    book_id: UUID,
    payload: AuthorSampleSearchRequest,
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """向量检索相似作者样本。"""
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")

    # 查询文本向量化
    try:
        query_embedding = await get_embedding(payload.query_text)
    except Exception as e:
        logger.error(f"[AuthorSample] 查询向量化失败: {e}")
        raise HTTPException(status_code=500, detail=f"查询向量化失败: {e}")

    if not query_embedding:
        # 未配置 embedding 时 get_embedding 静默返回空——给人话而非裸 500
        raise HTTPException(
            status_code=409,
            detail="向量检索不可用（未配置 embedding 或当前 SQLite 后端不支持——专业级向量记忆需 PostgreSQL）",
        )

    try:
        hits = await repo.search_by_style(
            embedding=query_embedding,
            book_id=book_id,
            scene_type=payload.scene_type,
            limit=payload.limit,
        )
    except Exception as e:
        # SQLite 方言下 cosine_distance 编译失败等——记内部日志，对外只回人话
        logger.error(f"[AuthorSample] 向量检索执行失败: {type(e).__name__}: {e}")
        raise HTTPException(
            status_code=409,
            detail="向量检索不可用（未配置 embedding 或当前 SQLite 后端不支持——专业级向量记忆需 PostgreSQL）",
        )
    return [
        AuthorSampleSearchHit(
            sample=AuthorSampleResponse.model_validate(sample),
            distance=distance,
        )
        for sample, distance in hits
    ]



@router.post("/books/{book_id}/samples/from-chapters", response_model=List[AuthorSampleResponse], status_code=201)
async def create_samples_from_chapters(
    book_id: UUID,
    payload: SamplesFromChaptersRequest,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """从已发布章节一键收编作者样本（文风页零状态坡道兜底，设计稿 §6.3）。

    已发布章节优先；一本从未发布的书回落到有正文的章节
    （作者主导写作模式下正文即作者的字）。摘取章节开头至句界。

    chapter_id 非空 = 单章模式（2026-09-14 装填通道：写作台「收本章为范例」
    一键动作）——作者明示收这章，不限发布状态；幂等：该章已收编过则 409。
    """
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")

    def _has_content(c: Chapter) -> bool:
        # 必须按纯文本判空——空文档落库为 "<p></p>"，HTML 判空会误判为有正文
        # （_plain_text 已提升为模块级函数：指纹/命中/收编三处测量共用同一剥法）
        return bool(html_to_plain(c.content_text))

    # 幂等：已收编过的章节跳过（防重复点击产生重复样本，与 from-golden 去重同原则）
    existing = await repo.list_by_book(book_id)
    collected_chapter_ids = {s.chapter_id for s in existing if s.source == "published_chapter" and s.chapter_id}

    if payload.chapter_id is not None:
        chapter = await db.get(Chapter, payload.chapter_id)
        if not chapter or str(chapter.book_id) != str(book_id):
            raise HTTPException(status_code=404, detail="章节不存在")
        if not _has_content(chapter):
            raise HTTPException(status_code=422, detail="本章还没有可收编的正文")
        if chapter.id in collected_chapter_ids:
            raise HTTPException(status_code=409, detail="本章已收编过范例（样本库里能找到它）")
        picked = [chapter]
    else:
        base = (
            select(Chapter)
            .where(Chapter.book_id == book_id)
            .order_by(Chapter.chapter_number.desc())
            .limit(50)
        )
        result = await db.execute(base)
        recent = list(result.scalars().all())

        published = [c for c in recent if c.status == "published" and _has_content(c)][: payload.max_chapters]
        picked = published or [c for c in recent if _has_content(c)][: payload.max_chapters]
        if not picked:
            raise HTTPException(status_code=404, detail="本书尚无可收编的章节正文")
        picked = [c for c in picked if c.id not in collected_chapter_ids]

    picked.reverse()  # 按章号升序收编，样本列表时序自然

    created = []
    for chapter in picked:
        excerpt = _excerpt_to_sentence_boundary(html_to_plain(chapter.content_text), payload.excerpt_chars)
        if not excerpt:
            continue
        embedding = None
        try:
            embedding = await get_embedding(excerpt)
        except Exception as e:
            logger.warning(f"[AuthorSample] 章节收编向量化失败（不阻断）: {e}")
        sample = await repo.create_with_embedding(
            book_id=book_id,
            content=excerpt,
            scene_type="general",
            chapter_id=chapter.id,
            source="published_chapter",
            # scope 维持默认 book（批量收编维持书级——全局笔迹库批拍板：
            # 只有作者逐条明示（PATCH/POST 带 scope=global）或黄金片段导入
            # 才进「我的笔迹库」，批量动作不整体上抬）
            # favorite 保持默认 False：批量收编不是作者逐条认证的收藏动作，
            # 收藏应由作者事后 PATCH 手动标记（与 from-golden 同口径）
            embedding=embedding,
        )
        created.append(sample)

    await db.commit()
    for sample in created:
        await db.refresh(sample)
    return created


def _excerpt_to_sentence_boundary(text: str, max_chars: int) -> str:
    """摘取章节开头至句界（最后一个中文句末标点），防半截句入库。"""
    if len(text) <= max_chars:
        return text
    window = text[:max_chars]
    matches = list(re.finditer(r"[。！？!?…]", window))
    if not matches:
        return window
    cut = matches[-1].end()
    # 句界截断后过短（章节开头长段无句读）则原样返回
    return window[:cut] if cut >= 100 else window

# ============================================================
# 补全批次（完整落地）：样本时期/收藏 PATCH / 黄金片段导入 / 系统陈词豁免 / 埋点
# ============================================================

@router.patch("/books/{book_id}/samples/{sample_id}", response_model=AuthorSampleResponse)
async def patch_author_sample(
    book_id: UUID,
    sample_id: UUID,
    payload: AuthorSamplePatchRequest,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
):
    """样本局部更新：时期标记 / 收藏 / 场景类型 / 正文 / 归属（scope）。

    正文变更时重算 word_count 并重新向量化。旧向量与新文本不再同义，
    重向量化失败（含未配置 embedding，get_embedding 返回 []）时清空为
    None——宁缺勿旧：无向量的样本仍走检索层的新近兜底，带旧向量的样本
    会按改前的文本错配。

    scope 可改（book ↔ global）；adopted_ghost 样本改 global 被 422 拒绝
    （AI 学 AI 不跨库扩散——见 _reject_adopted_ghost_global）。
    """
    sample = await repo.get_by_id(sample_id)
    if not sample or sample.book_id != book_id:
        raise HTTPException(status_code=404, detail="样本不存在")
    _reject_adopted_ghost_global(sample.source, payload.scope)
    if payload.era is not None:
        sample.era = payload.era
    if payload.favorite is not None:
        sample.favorite = payload.favorite
    if payload.scope is not None:
        sample.scope = payload.scope
    if payload.scene_type is not None:
        sample.scene_type = payload.scene_type
    if payload.content is not None:
        content = payload.content.strip()
        if not content:
            raise HTTPException(status_code=422, detail="样本正文不能为空")
        sample.content = content
        sample.word_count = len(content)
        try:
            sample.embedding = await get_embedding(content) or None
        except Exception as e:
            logger.warning(f"[AuthorSample] 重向量化失败（清空旧向量）: {e}")
            sample.embedding = None
    await db.commit()
    await db.refresh(sample)
    return sample


@router.post("/books/{book_id}/samples/{sample_id}/recall", response_model=AuthorSampleResponse, status_code=201)
async def recall_foreign_sample(
    book_id: UUID,
    sample_id: UUID,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """外来样本收回本书（2026-09 用户拍板：外来条目唯一可操作项）。

    语义 = 在当前书创建 scope=book 副本，原书 global 行不动——所有权归原书
    （改内容去原书文风页），副本在「补位不抢位」检索中升为本书样本绝对优先。
    PATCH 的书域 404 闸对外来行恒拒：收回不是改档而是复制挂入，故独立端点。

    副本字段口径：content/scene_type/embedding 保留（内容同源，向量可直接
    复用，SQLite 路径恒 None）；era=recent / favorite=False / source=manual /
    chapter_id 置空——era 是书级坐标，chapter_id 指向原书章节不可跨书携带。
    与 from-golden 同口径按内容精确去重：本书已有同文样本 → 409 幂等拒绝。
    """
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")
    sample = await repo.get_by_id(sample_id)
    if not sample:
        raise HTTPException(status_code=404, detail="样本不存在")
    if sample.book_id == book_id:
        raise HTTPException(status_code=422, detail="本书样本不走收回——用「收回本书」转移归属即可")

    existing = await repo.list_by_book(book_id)
    if (sample.content or "").strip() in {(s.content or "").strip() for s in existing}:
        raise HTTPException(status_code=409, detail="本书字帖里已有这段字")

    copy = await repo.create_with_embedding(
        book_id=book_id,
        content=sample.content,
        scene_type=sample.scene_type or "general",
        source="manual",
        scope="book",
        embedding=sample.embedding,
    )
    await db.commit()
    await db.refresh(copy)
    return copy


@router.post("/books/{book_id}/samples/from-golden", response_model=List[AuthorSampleResponse], status_code=201)
async def create_samples_from_golden(
    book_id: UUID,
    db: AsyncSession = Depends(get_db),
    repo: AuthorSampleRepository = Depends(get_author_sample_repo),
    book_repo: BookRepository = Depends(get_book_repo),
):
    """把书级 golden_snippets（旧黄金片段表）一键导入文风样本库。

    设计稿 §7.2 端点补全：按内容精确去重（已导入过的跳过）；
    导入后 source=golden_snippet、era=recent。存量书的黄金片段
    由此一次性进入 few-shot 与指纹语料（评估结论：旧表维持双写，见 §11）。

    全局笔迹库批：黄金片段是作者逐条认证的好字，新样本默认 scope='global'
    （进「我的笔迹库」全库可用）；旧门票语义（favorite/golden 特权跨书）
    由显式 scope 维度收编。
    """
    book = await book_repo.get_by_id(book_id)
    if not book:
        raise HTTPException(status_code=404, detail="书籍不存在")
    snippets = [s for s in (book.golden_snippets or []) if isinstance(s, str) and s.strip()]
    if not snippets:
        raise HTTPException(status_code=404, detail="本书没有黄金片段可导入")

    existing = await repo.list_by_book(book_id)
    seen_contents = {(s.content or "").strip() for s in existing}

    created = []
    for snippet in snippets:
        if snippet.strip() in seen_contents:
            continue
        embedding = None
        try:
            embedding = await get_embedding(snippet)
        except Exception as e:
            logger.warning(f"[AuthorSample] 黄金片段导入向量化失败（不阻断）: {e}")
        sample = await repo.create_with_embedding(
            book_id=book_id,
            content=snippet,
            scene_type="general",
            source="golden_snippet",
            scope="global",
            # favorite 保持默认 False：global 池资格已由 scope 显式表达，
            # 无需再叠加 favorite，避免语义重复
            embedding=embedding,
        )
        created.append(sample)
    await db.commit()
    for sample in created:
        await db.refresh(sample)
    return created
