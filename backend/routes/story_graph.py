# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布 API（设计 03 §5；契约 docs/agent/story-graph.md）。

端点（前缀 /api）：
- GET  /books/{book_id}/story-graph                 → {graph: null} | 整图载荷（一致化后）
- POST /books/{book_id}/story-graph                 {premise?, chapter_id?, first_scene?} → 载荷（只建起点/空图）
- GET  /books/{book_id}/story-graph/usage           → 本书图任务用量（按 stage 分账）
- POST /story-graphs/{graph_id}/changes             {base_revision, operations, base_content_hash?} → 载荷
- PATCH /story-graphs/{graph_id}/view               {current_node_id?, positions?, viewport?…}（不递增 revision）
- POST /story-graphs/{graph_id}/proposals           {scope, chapter_id?, anchor_node_id?, node_id?, instruction?, count?}
- GET  /story-nodes/{node_id}/text                  → Chapter 里该场当前文字 / 归属状态
- GET  /story-nodes/{node_id}/context-preview       → 与真实调用同源的「AI 所见」
- POST /story-nodes/{node_id}/text-candidates       {mode, instruction?, request_id, beats?, target_chars?}
  mode = write（整场）| write_step（当前步）| write_remaining（剩余步骤）| tighten | expand | rewrite；
  当前步 / 剩余步骤的目标由服务端从 approved 步骤推导，不信任前端传入的 beat id。
- PATCH /story-text-candidates/{id}                 {author_edited_html, revision}
- POST /story-text-candidates/{id}/apply            → 载荷 + candidate（单步 / 剩余只追加不替换）
- POST /story-text-candidates/{id}/cancel
- DELETE /story-text-candidates/{id}
- GET  /story-graphs/{graph_id}/export?kind=manuscript|storyboard → Markdown 文本
- POST /story-graphs/{graph_id}/import-short-story  {run_id}
- POST /story-graphs/{graph_id}/import-outline      {chapter_id?}
- GET  /story-graphs/{graph_id}/snapshots
- POST /story-graphs/{graph_id}/snapshots           {chapter_id?, reason, label?, related_node_ids?}
- POST /story-graphs/{graph_id}/snapshots/{id}/restore {base_content_hash?}
- POST /story-graphs/{graph_id}/chapters/{chapter_id}/clear-recheck
- GET  /chapters/{chapter_id}/story-graph/usage     → 本章图任务用量

红线：AI 建议端点永不落正式图；changes 不得直接写 content_state=accepted；
候选生成/取消/放弃不碰 Chapter；错误一律作者语言（GraphError.message）。
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_db
from backend.models import ShortStoryRun, StoryGraph, StoryNode
from backend.services.story_graph import candidates as C
from backend.services.story_graph import graph_service as G
from backend.services.story_graph import proposals as PR
from backend.services.story_graph.graph_context import blocks_for_preview, build_scene_task
from backend.services.story_graph.graph_service import GraphError

router = APIRouter(prefix="/api", tags=["story-graph"])


# ============================================================
# Schemas
# ============================================================

class CreateGraphRequest(BaseModel):
    premise: Optional[str] = None
    chapter_id: Optional[str] = None
    first_scene: Optional[Dict[str, Any]] = None


class ChangesRequest(BaseModel):
    base_revision: int
    operations: List[Dict[str, Any]] = Field(min_length=1)
    base_content_hash: Optional[str] = None


class ViewRequest(BaseModel):
    current_node_id: Optional[str] = None
    positions: Optional[Dict[str, List[float]]] = None
    viewport: Optional[Dict[str, Any]] = None
    collapsed: Optional[List[str]] = None
    panel: Optional[str] = None
    layer: Optional[str] = None
    ai_bar_collapsed: Optional[bool] = None


class ProposalRequest(BaseModel):
    scope: str
    chapter_id: Optional[str] = None
    anchor_node_id: Optional[str] = None
    node_id: Optional[str] = None
    instruction: Optional[str] = None
    count: Optional[int] = None


class CandidateRequest(BaseModel):
    mode: str
    request_id: str
    instruction: Optional[str] = None
    beats: Optional[List[Dict[str, Any]]] = None
    target_chars: Optional[int] = None


class PatchCandidateRequest(BaseModel):
    author_edited_html: str
    revision: int


class SnapshotRequest(BaseModel):
    chapter_id: Optional[str] = None
    reason: str
    label: Optional[str] = None
    related_node_ids: Optional[List[str]] = None


class RestoreRequest(BaseModel):
    base_content_hash: Optional[str] = None


class ImportRunRequest(BaseModel):
    run_id: str


class ImportOutlineRequest(BaseModel):
    chapter_id: Optional[str] = None


def _http(e: GraphError) -> HTTPException:
    detail: Dict[str, Any] = {"code": e.code or "graph_error", "message": e.message}
    return HTTPException(status_code=e.status_code, detail=detail)


async def _graph_or_404(db, graph_id: str) -> StoryGraph:
    try:
        graph = await db.get(StoryGraph, graph_id)
    except Exception:
        graph = None
    if graph is None:
        raise HTTPException(status_code=404, detail={"code": "graph_not_found", "message": "这张故事画布不存在"})
    return graph


# ============================================================
# 读取与建图
# ============================================================

@router.get("/books/{book_id}/story-graph")
async def get_story_graph(book_id: str, db: AsyncSession = Depends(get_db)):
    """整图载荷；不存在时返回空态（不伪造起点）。"""
    try:
        graph = await G.get_graph(db, book_id)
    except Exception:
        graph = None
    if graph is None:
        return {"graph": None}
    try:
        return await G.load_graph_payload(db, graph)
    except GraphError as e:
        raise _http(e)


@router.post("/books/{book_id}/story-graph", status_code=201)
async def create_story_graph(book_id: str, body: CreateGraphRequest, db: AsyncSession = Depends(get_db)):
    """建图（已存在则原样返回）；可带起点念头与第一个场景（proposed，作者确认才 approved）。"""
    try:
        graph = await G.ensure_graph(db, book_id, premise=body.premise, chapter_id=body.chapter_id,
                                     first_scene=body.first_scene)
        return await G.load_graph_payload(db, graph)
    except GraphError as e:
        raise _http(e)


@router.post("/story-graphs/{graph_id}/changes")
async def apply_changes(graph_id: str, body: ChangesRequest, db: AsyncSession = Depends(get_db)):
    """作者确认的结构事务（校验/快照/Chapter CAS/需复核同事务）。"""
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.apply_changes(db, graph, body.model_dump(exclude_none=False))
    except GraphError as e:
        raise _http(e)


@router.patch("/story-graphs/{graph_id}/view")
async def save_view(graph_id: str, body: ViewRequest, db: AsyncSession = Depends(get_db)):
    """视野：选中/位置/缩放/折叠/面板——只写 view_state，不递增结构 revision。"""
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.save_view(db, graph, body.model_dump(exclude_none=True))
    except GraphError as e:
        raise _http(e)


# ============================================================
# AI 建议（只返回临时建议，不落图）
# ============================================================

@router.post("/story-graphs/{graph_id}/proposals")
async def propose(graph_id: str, body: ProposalRequest, db: AsyncSession = Depends(get_db)):
    """scope=next_scenes（无已写场景时想开篇，否则想下一步）| scene_expansion（展开这一场）。不写 Chapter、不自动批准。"""
    graph = await _graph_or_404(db, graph_id)
    try:
        if body.scope == "next_scenes":
            return await PR.propose_next_scenes(db, graph, chapter_id=body.chapter_id,
                                                anchor_node_id=body.anchor_node_id, instruction=body.instruction or "",
                                                count=int(body.count or PR.DEFAULT_CANDIDATES))
        if body.scope == "scene_expansion":
            if not body.node_id:
                raise GraphError("scene_expansion 需要 node_id（要展开的场景）", 422)
            return await PR.propose_scene_expansion(db, graph, node_id=body.node_id, instruction=body.instruction or "")
        raise GraphError("scope 只能是 next_scenes 或 scene_expansion", 422)
    except GraphError as e:
        raise _http(e)


# ============================================================
# 节点正文 / AI 所见
# ============================================================

@router.get("/story-nodes/{node_id}/text")
async def get_node_text(node_id: str, db: AsyncSession = Depends(get_db)):
    """按稳定场景标识读 Chapter 里的当前文字；归属丢失返回可识别状态。"""
    try:
        node = await db.get(StoryNode, node_id)
    except Exception:
        node = None
    if node is None:
        raise HTTPException(status_code=404, detail={"code": "node_not_found", "message": "这个场景不存在"})
    graph = await _graph_or_404(db, str(node.graph_id))
    try:
        return await C.node_text(db, graph, node_id)
    except GraphError as e:
        raise _http(e)


@router.get("/story-nodes/{node_id}/context-preview")
async def get_context_preview(node_id: str, db: AsyncSession = Depends(get_db)):
    """「AI 所见」预览：与真实当前场调用同一装配函数（同源红线）。"""
    node = await db.get(StoryNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail={"code": "node_not_found", "message": "这个场景不存在"})
    graph = await _graph_or_404(db, str(node.graph_id))
    try:
        node = await C._load_scene(db, graph, node_id)
        chapter = await C._chapter_of(db, graph, node)
        path = await C._path_state(db, graph, node, chapter)
        beats = await C._approved_beats(db, node)
        chapters = await G.load_chapters(db, str(graph.book_id))
        try:
            task = await build_scene_task(
                db, mode="write" if node.content_state == "empty" else "rewrite", premise=graph.premise or "",
                chapter=chapter, node=G.S.node_dict(node), nodes=path["nodes"], edges=path["edges"],
                beats=[G.S.node_dict(b) for b in beats], chapters=chapters,
            )
        except GraphError:
            raise
        except Exception as e:
            raise GraphError(f"上下文装配失败：{type(e).__name__}: {e}", 502) from e
        return {"node_id": node_id, "chapter_id": str(chapter.id), "blocks": blocks_for_preview(task),
                "inputs": task.inputs}
    except GraphError as e:
        raise _http(e)


# ============================================================
# 候选
# ============================================================

@router.post("/story-nodes/{node_id}/text-candidates")
async def create_text_candidate(node_id: str, body: CandidateRequest, db: AsyncSession = Depends(get_db)):
    """写/收紧/放慢/重写当前场：每次一个候选；不写 Chapter。"""
    node = await db.get(StoryNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail={"code": "node_not_found", "message": "这个场景不存在"})
    graph = await _graph_or_404(db, str(node.graph_id))
    try:
        return await C.create_candidate(db, graph, node_id, mode=body.mode, instruction=body.instruction or "",
                                        request_id=body.request_id, beats=body.beats, target_chars=body.target_chars)
    except GraphError as e:
        raise _http(e)


@router.patch("/story-text-candidates/{candidate_id}")
async def patch_text_candidate(candidate_id: str, body: PatchCandidateRequest, db: AsyncSession = Depends(get_db)):
    cand = await C.get_candidate(db, candidate_id)
    if cand is None:
        raise HTTPException(status_code=404, detail={"code": "candidate_not_found", "message": "这份候选不存在"})
    graph = await _graph_or_404(db, str(cand.graph_id))
    try:
        return await C.patch_candidate(db, graph, candidate_id, body.model_dump())
    except GraphError as e:
        raise _http(e)


@router.post("/story-text-candidates/{candidate_id}/apply")
async def apply_text_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    """采纳 pending 候选：Chapter CAS + 候选 applied + 节点 accepted 同一事务。"""
    cand = await C.get_candidate(db, candidate_id)
    if cand is None:
        raise HTTPException(status_code=404, detail={"code": "candidate_not_found", "message": "这份候选不存在"})
    graph = await _graph_or_404(db, str(cand.graph_id))
    try:
        return await C.apply_candidate(db, graph, candidate_id)
    except GraphError as e:
        raise _http(e)


@router.post("/story-nodes/{node_id}/text-candidates/cancel")
async def cancel_text_candidate_by_request(node_id: str, body: Dict[str, str], db: AsyncSession = Depends(get_db)):
    """写这一场还在等待模型时按 request_id 取消（前端尚无候选 id）。"""
    node = await db.get(StoryNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail={"code": "node_not_found", "message": "这个场景不存在"})
    graph = await _graph_or_404(db, str(node.graph_id))
    try:
        return await C.cancel_candidate_by_request(db, graph, node_id, str(body.get("request_id") or ""))
    except GraphError as e:
        raise _http(e)


@router.get("/story-nodes/{node_id}/text-candidates/progress")
async def get_text_candidate_progress(node_id: str, request_id: str, db: AsyncSession = Depends(get_db)):
    """生成进度（写这一场同步请求返回前，前端只握有 request_id）：当前阶段与已完成的模型调用数。"""
    node = await db.get(StoryNode, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail={"code": "node_not_found", "message": "这个场景不存在"})
    return C.progress_of(request_id)


@router.post("/story-text-candidates/{candidate_id}/cancel")
async def cancel_text_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    cand = await C.get_candidate(db, candidate_id)
    if cand is None:
        raise HTTPException(status_code=404, detail={"code": "candidate_not_found", "message": "这份候选不存在"})
    graph = await _graph_or_404(db, str(cand.graph_id))
    try:
        return await C.cancel_candidate(db, graph, candidate_id)
    except GraphError as e:
        raise _http(e)


@router.delete("/story-text-candidates/{candidate_id}")
async def discard_text_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    cand = await C.get_candidate(db, candidate_id)
    if cand is None:
        raise HTTPException(status_code=404, detail={"code": "candidate_not_found", "message": "这份候选不存在"})
    graph = await _graph_or_404(db, str(cand.graph_id))
    try:
        return await C.discard_candidate(db, graph, candidate_id)
    except GraphError as e:
        raise _http(e)


# ============================================================
# 导出 / 导入 / 快照 / 旗标
# ============================================================

@router.get("/story-graphs/{graph_id}/export")
async def export_story(graph_id: str, kind: str = Query("manuscript"), db: AsyncSession = Depends(get_db)):
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.export_markdown(db, graph, kind)
    except GraphError as e:
        raise _http(e)


@router.post("/story-graphs/{graph_id}/import-short-story")
async def import_short_story(graph_id: str, body: ImportRunRequest, db: AsyncSession = Depends(get_db)):
    """旧短篇 run 显式导入（旧 run 不动，保持可回读）。"""
    graph = await _graph_or_404(db, graph_id)
    run = await db.get(ShortStoryRun, body.run_id)
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found", "message": "短篇运行不存在"})
    if str(run.book_id) != str(graph.book_id):
        raise HTTPException(status_code=409, detail={"code": "cross_book", "message": "这个短篇运行属于另一本书"})
    try:
        return await G.import_short_story(db, graph, run)
    except GraphError as e:
        raise _http(e)


@router.post("/story-graphs/{graph_id}/import-outline")
async def import_outline(graph_id: str, body: ImportOutlineRequest, db: AsyncSession = Depends(get_db)):
    """旧大纲 → 作品层候选场景（proposed，不碰正文）。"""
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.import_outline(db, graph, chapter_id=body.chapter_id)
    except GraphError as e:
        raise _http(e)


@router.get("/story-graphs/{graph_id}/snapshots")
async def list_snapshots(graph_id: str, db: AsyncSession = Depends(get_db)):
    graph = await _graph_or_404(db, graph_id)
    return {"snapshots": await G.list_snapshots(db, graph)}


@router.post("/story-graphs/{graph_id}/snapshots", status_code=201)
async def create_snapshot(graph_id: str, body: SnapshotRequest, db: AsyncSession = Depends(get_db)):
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.create_snapshot(db, graph, chapter_id=body.chapter_id, reason=body.reason, label=body.label or "",
                                       related_node_ids=body.related_node_ids or [])
    except GraphError as e:
        raise _http(e)


@router.post("/story-graphs/{graph_id}/snapshots/{snapshot_id}/restore")
async def restore_snapshot(graph_id: str, snapshot_id: str, body: RestoreRequest, db: AsyncSession = Depends(get_db)):
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.restore_snapshot(db, graph, snapshot_id, body.model_dump(exclude_none=True))
    except GraphError as e:
        raise _http(e)


@router.post("/story-graphs/{graph_id}/chapters/{chapter_id}/clear-recheck")
async def clear_recheck(graph_id: str, chapter_id: str, db: AsyncSession = Depends(get_db)):
    """作者重新运行本章检查后清除「需重新检查」旗标。"""
    graph = await _graph_or_404(db, graph_id)
    try:
        return await G.clear_recheck(db, graph, chapter_id)
    except GraphError as e:
        raise _http(e)


# ============================================================
# 用量（图任务独立聚合，不混入「自适应写作」）
# ============================================================

@router.get("/books/{book_id}/story-graph/usage")
async def book_usage(book_id: str, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from backend.core.model_config import get_model_prices
    from backend.models import Chapter, GenerationRun
    from backend.routes.chapter_generation.usage import aggregate_by_date, aggregate_by_lane, aggregate_by_model, aggregate_by_stage

    runs = (await db.execute(
        select(GenerationRun).join(Chapter, GenerationRun.chapter_id == Chapter.id)
        .where(Chapter.book_id == book_id, GenerationRun.run_id.startswith("story_graph_", autoescape=True))
        .order_by(GenerationRun.created_at.asc())
    )).scalars().all()
    prices = get_model_prices()
    totals, by_stage = aggregate_by_stage(list(runs), prices)
    return {"book_id": book_id, "totals": totals, "by_stage": by_stage,
            "by_lane": aggregate_by_lane(by_stage, totals), "by_model": aggregate_by_model(list(runs), prices),
            "by_date": aggregate_by_date(list(runs), prices)}


@router.get("/chapters/{chapter_id}/story-graph/usage")
async def chapter_usage(chapter_id: str, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from backend.core.model_config import get_model_prices
    from backend.models import GenerationRun
    from backend.routes.chapter_generation.usage import aggregate_by_lane, aggregate_by_model, aggregate_by_stage

    runs = (await db.execute(
        select(GenerationRun).where(GenerationRun.chapter_id == chapter_id,
                                    GenerationRun.run_id.startswith("story_graph_", autoescape=True))
        .order_by(GenerationRun.created_at.asc())
    )).scalars().all()
    prices = get_model_prices()
    totals, by_stage = aggregate_by_stage(list(runs), prices)
    return {"chapter_id": chapter_id, "totals": totals, "by_stage": by_stage,
            "by_lane": aggregate_by_lane(by_stage, totals), "by_model": aggregate_by_model(list(runs), prices)}
