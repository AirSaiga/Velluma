# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付 API（ShortStoryRun 纵向切片）。

契约（响应统一 run detail，见 service.serialize_run_detail）：
- POST /api/books/{book_id}/short-story/runs        body {chapter_id, brief}
- GET  /api/books/{book_id}/short-story/latest      → {run: detail|null}
- GET  /api/short-story/runs/{run_id}               → detail
- POST /api/short-story/runs/{run_id}/prepare       → detail（LLM 规范）
- PUT  /api/short-story/runs/{run_id}/contract      body {story_contract, plan}
- POST /api/short-story/runs/{run_id}/audition      body {scene_id?, story_contract?, plan?}
- POST /api/short-story/runs/{run_id}/start         body {story_contract?, plan?, style_approved}
- POST /api/short-story/runs/{run_id}/cancel        → detail（保留已有稿）
- POST /api/short-story/runs/{run_id}/resume        → detail（从检查点续写）
- POST /api/short-story/runs/{run_id}/scenes/{scene_id}/revise
      body {mode: "tighten"|"expand", instruction?} → detail（候选存
      story_state.revisions 为 pending，不写 Chapter）
- POST /api/short-story/runs/{run_id}/scenes/{scene_id}/revision/apply
      → detail（原子 CAS 替换该场；候选后改稿 409；重复采纳 409）
- DELETE /api/short-story/runs/{run_id}/scenes/{scene_id}/revision
      → detail（放弃 pending 候选，不改正文）

局部修订三端点：只允许 completed / completed_with_warnings；run → chapter → book
归属与 scene 归属全校验（见 services/workflows/short_story/revision.py）。
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_db
from backend.services.workflows.short_story import service as svc
from backend.services.workflows.short_story import revision as rev
from backend.services.workflows.short_story.service import ShortStoryError

router = APIRouter(prefix="/api", tags=["short-story"])


# ============================================================
# Schemas
# ============================================================

class BriefIn(BaseModel):
    premise: str
    target_chars: int
    title: Optional[str] = None
    ending: Optional[str] = None
    pov: Optional[str] = None
    must_include: Optional[list] = None
    forbidden: Optional[list] = None
    ai_freedom: Optional[Any] = None  # string | string[]（前端契约）


class CreateRunRequest(BaseModel):
    chapter_id: str
    brief: BriefIn


class ContractIn(BaseModel):
    story_contract: Dict[str, Any]
    plan: Dict[str, Any]


class AuditionRequest(BaseModel):
    scene_id: Optional[str] = None
    story_contract: Optional[Dict[str, Any]] = None
    plan: Optional[Dict[str, Any]] = None


class StartRequest(BaseModel):
    story_contract: Optional[Dict[str, Any]] = None
    plan: Optional[Dict[str, Any]] = None
    style_approved: bool = False


class ReviseRequest(BaseModel):
    """局部修订：mode 两选一（非法 → 422）；instruction 可空自然语言要求。"""
    mode: str
    instruction: Optional[str] = None

    @field_validator("mode")
    @classmethod
    def _mode_whitelist(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if v not in ("tighten", "expand"):
            raise ValueError('mode 只能是 "tighten"（收紧）或 "expand"（放慢）')
        return v


def _http(e: ShortStoryError) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


async def _run_or_404(db, run_id: str, *, writable: bool = False):
    """取 run；writable=True 时再过「一书一权威」闸：这本书已启用故事画布 → 旧短篇
    运行只读（方案/试写/逐场写/局部修订都会改剧情结构或正文），409 提示去画布继续。"""
    run = await svc.get_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="短篇运行不存在")
    if writable:
        from backend.services.story_graph.graph_service import legacy_structure_locked, LEGACY_STRUCTURE_LOCKED_MESSAGE

        if await legacy_structure_locked(db, run.book_id):
            raise HTTPException(
                status_code=409,
                detail={"code": "legacy_structure_locked", "message": LEGACY_STRUCTURE_LOCKED_MESSAGE.format(what="短篇运行")},
            )
    return run


def _brief_dict(brief: BriefIn) -> dict:
    return brief.model_dump(exclude_none=True)


# ============================================================
# 端点
# ============================================================

@router.post("/books/{book_id}/short-story/runs")
async def create_run(
    book_id: str, body: CreateRunRequest, db: AsyncSession = Depends(get_db)
):
    # 一书一权威：启用故事画布的书不再新建旧短篇 run（旧 run 只读可回读、可导入画布）
    from backend.services.story_graph.graph_service import legacy_structure_locked, LEGACY_STRUCTURE_LOCKED_MESSAGE

    if await legacy_structure_locked(db, book_id):
        raise HTTPException(
            status_code=409,
            detail={"code": "legacy_structure_locked", "message": LEGACY_STRUCTURE_LOCKED_MESSAGE.format(what="短篇运行")},
        )
    try:
        run = await svc.create_run(db, book_id, body.chapter_id, _brief_dict(body.brief))
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.get("/books/{book_id}/short-story/latest")
async def latest_run(book_id: str, db: AsyncSession = Depends(get_db)):
    run = await svc.get_latest_run(db, book_id)
    if run is None:
        return {"run": None}
    return {"run": await svc.serialize_run_detail(db, run)}


@router.get("/short-story/runs/{run_id}")
async def get_run_detail(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await _run_or_404(db, run_id)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/prepare")
async def prepare_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await svc.prepare_run(db, run)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.put("/short-story/runs/{run_id}/contract")
async def save_contract(
    run_id: str, body: ContractIn, db: AsyncSession = Depends(get_db)
):
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await svc.save_contract(db, run, body.story_contract, body.plan)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/audition")
async def audition_run(
    run_id: str, body: AuditionRequest, db: AsyncSession = Depends(get_db)
):
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await svc.audition_run(
            db, run,
            scene_id=body.scene_id,
            story_contract=body.story_contract,
            plan=body.plan,
        )
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/start")
async def start_run(
    run_id: str, body: StartRequest, db: AsyncSession = Depends(get_db)
):
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run, _task = await svc.start_run(
            db, run,
            story_contract=body.story_contract,
            plan=body.plan,
            style_approved=body.style_approved,
        )
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/cancel")
async def cancel_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await _run_or_404(db, run_id)
    try:
        run = await svc.cancel_run(db, run)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/resume")
async def resume_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run, _task = await svc.resume_run(db, run)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


# ============================================================
# 局部修订（剧情地图工作台 MVP）：候选 → 采纳 / 放弃
# ============================================================

@router.post("/short-story/runs/{run_id}/scenes/{scene_id}/revise")
async def revise_scene(
    run_id: str, scene_id: str, body: ReviseRequest, db: AsyncSession = Depends(get_db)
):
    """生成该场收紧/放慢候选（不写 Chapter）。"""
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await rev.revise_scene(
            db, run, scene_id=scene_id, mode=body.mode, instruction=body.instruction,
        )
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.post("/short-story/runs/{run_id}/scenes/{scene_id}/revision/apply")
async def apply_scene_revision(
    run_id: str, scene_id: str, db: AsyncSession = Depends(get_db)
):
    """采纳 pending 候选：原子 CAS 替换该场（候选后改稿 409 / 重复采纳 409）。"""
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await rev.apply_revision(db, run, scene_id=scene_id)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)


@router.delete("/short-story/runs/{run_id}/scenes/{scene_id}/revision")
async def discard_scene_revision(
    run_id: str, scene_id: str, db: AsyncSession = Depends(get_db)
):
    """放弃 pending 候选（不改正文）。"""
    run = await _run_or_404(db, run_id, writable=True)
    try:
        run = await rev.discard_revision(db, run, scene_id=scene_id)
    except ShortStoryError as e:
        raise _http(e)
    return await svc.serialize_run_detail(db, run)
