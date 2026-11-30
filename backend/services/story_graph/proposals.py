# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——AI 开篇 / 下一步建议与场景层临时展开（只返回临时建议，永不落正式图）。

- scope=next_scenes：只有念头、尚无已写场景时，给彼此独立的第一场方案（opening=true），
  不得把念头当成已发生的前情；已有已写场景时，才基于认可正文与正式路径给 2～3 个
  真正不同的下一步方向（每条带 why/difference）；不给「最佳」，不一次补出整张大纲；
- scope=scene_expansion：把作者已确认的一场展开成少量内部步骤（四类作者语言），
  重大转折不写进步骤而是标 major_turn 交回作者确认；
- 两者都不写 Chapter、不写 StoryNode/StoryEdge、不自动批准；作者明确「保留」
  才经 changes 写为 proposed，确认方向才 approved；
- 所有真实模型任务在调用前绑定真实 Chapter（书级用量可归属），stage=
  story_graph.propose / story_graph.expand，run_id=story_graph_{graph_id}。

对拍：services/story_graph/test_proposals.py。
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any, Dict, List, Optional

from backend.models import Chapter, StoryGraph, StoryNode
from backend.services.llm.client import call_llm_with_usage
from backend.services.observability.run_recorder import RunRecorder
from backend.services.observability.run_trace import clear_trace, create_trace, trace_event
from backend.services.utils.json_safe import parse_json_safe
from backend.services.workflows.short_story.service import flush_recorder, result_ok

from . import graph_service as G
from . import progression as PG
from . import prompts as P
from . import structure as S
from .candidates import trace_run_id
from .graph_context import _plain

logger = logging.getLogger("backend.services.story_graph")

MAX_CANDIDATES = 3
DEFAULT_CANDIDATES = 3
INSTRUCTION_MAX = 500


async def _llm_json(db, graph: StoryGraph, chapter: Chapter, *, stage: str, system_prompt: str, user_prompt: str,
                    max_tokens: int = 4000) -> Any:
    """reasoning 槽单次调用 + 记账 + trace；返回解析后的 JSON（失败抛 GraphError 502）。"""
    create_trace(trace_run_id(graph), "story_graph", str(chapter.id))
    recorder = RunRecorder(chapter_id=str(chapter.id), run_id=trace_run_id(graph))
    try:
        trace_event("proposal_start", stage=stage)
        async with recorder.record_call(stage=stage, model_slot="reasoning") as ctx:
            result = await call_llm_with_usage(system_prompt, user_prompt, model_type="reasoning",
                                               temperature=0.6, max_tokens=max_tokens)
            ctx.set_result(result)
        await flush_recorder(recorder, db=db)
        if not result_ok(result):
            raise G.GraphError("AI 没有给出可用的建议（输出为空或被截断）：正式路径不变，可以重试或自己添加", 502, code="empty_output")
        data = parse_json_safe(result.content or "")
        if not isinstance(data, dict):
            raise G.GraphError("AI 的建议无法解析：正式路径不变，可以重试或自己添加", 502, code="unparsable")
        trace_event("proposal_done", stage=stage)
        return data
    except asyncio.CancelledError:
        raise
    except G.GraphError:
        raise
    except Exception as e:
        raise G.GraphError(f"建议生成失败：{type(e).__name__}: {e}（正式路径不变，可以重试或自己添加）", 502) from e
    finally:
        try:
            await flush_recorder(recorder, db=db)
        except Exception:  # pragma: no cover
            pass
        clear_trace()


async def _chapter(db, graph: StoryGraph, chapter_id: Optional[str]) -> Chapter:
    chapters = await G.load_chapters(db, str(graph.book_id))
    if not chapters:
        raise G.GraphError("这本书还没有章节", 409)
    if chapter_id:
        chapter = next((c for c in chapters if str(c.id) == str(chapter_id)), None)
        if chapter is None:
            raise G.GraphError("章节不存在或不属于这本书", 404)
        return chapter
    return chapters[0]


def _recent_path(nodes: List[Dict[str, Any]], order: List[str], chapter_id: str) -> List[Dict[str, Any]]:
    by_id = {n["id"]: n for n in nodes}
    return [by_id[x] for x in order if by_id.get(x) and by_id[x].get("chapter_id") == chapter_id
            and by_id[x].get("content_state") in S.WRITTEN_STATES]


# ============================================================
# next_scenes
# ============================================================

async def propose_next_scenes(
    db, graph: StoryGraph, *, chapter_id: Optional[str] = None, anchor_node_id: Optional[str] = None,
    instruction: str = "", count: int = DEFAULT_CANDIDATES,
) -> Dict[str, Any]:
    """无已写场景时返回开篇方案，否则返回下一步建议（均不落图）。anchor 缺省 = 章内最新已写场景。"""
    instruction = (instruction or "").strip()[:INSTRUCTION_MAX]
    count = max(1, min(MAX_CANDIDATES, int(count or DEFAULT_CANDIDATES)))
    chapter = await _chapter(db, graph, chapter_id)
    chapters = await G.load_chapters(db, str(graph.book_id))
    orm_nodes = await G.load_nodes(db, str(graph.id))
    stale = G.reconcile_states(orm_nodes, {str(c.id): c for c in chapters})
    if stale:
        for node, state, reason in stale:
            node.content_state = state
            node.needs_review_reason = reason
        await db.commit()
    nodes = [S.node_dict(n) for n in orm_nodes]
    edges = [S.edge_dict(e) for e in await G.load_edges(db, str(graph.id))]
    paths = S.formal_paths(nodes, edges, [(str(c.id), int(c.chapter_number or 0)) for c in chapters])
    order = paths["order"]
    node_map = {n["id"]: n for n in nodes}
    if anchor_node_id:
        anchor = node_map.get(str(anchor_node_id))
        if anchor is None:
            raise G.GraphError("出发场景不存在或不属于这张图", 404)
        if anchor.get("content_state") == S.CONTENT_NEEDS_REVIEW:
            raise G.GraphError("出发场景需要复核：先处理它，再想下一步", 409, code="needs_review")
        if anchor.get("content_state") not in S.WRITTEN_STATES:
            raise G.GraphError("出发场景还没有正文：先写或认可这一场，AI 才能基于它想下一步", 409, code="no_text")
        chapter_id = str(anchor.get("chapter_id") or "")
    recent = _recent_path(nodes, order, str(chapter.id))
    if not recent and not (graph.premise or "").strip():
        raise G.GraphError(
            "这一章还没有任何已写或认可的场景，也没有写下这个故事的念头：先写下念头或第一场，AI 才想得出接得上的下一步",
            409, code="no_written_scenes",
        )
    # 只有念头、还没有任何已写场景 → 从念头形成起始场景建议（不补整张大纲）
    if not recent and anchor_node_id:
        raise G.GraphError("出发场景还没有正文：先写或认可这一场，AI 才能基于它想下一步", 409, code="no_text")
    # 锚定：只看锚点场景之前（含）的已写路径；未选分支与未写后场不进输入
    if anchor_node_id and str(anchor_node_id) in [x["id"] for x in recent]:
        recent = recent[: [x["id"] for x in recent].index(str(anchor_node_id)) + 1]
    tail = _plain(chapter.content_text or "")
    if anchor_node_id:
        from . import scene_blocks as SB

        block, _st = SB.unique_block(chapter.content_text or "", str(anchor_node_id))
        if block is not None:
            tail = _plain((chapter.content_text or "")[: block.end])
    opening = not recent
    system_prompt, user_prompt = P.build_next_scenes_prompt(
        premise=graph.premise or "", chapter_title=chapter.title or chapter.chapter_name or f"第{chapter.chapter_number}章",
        recent_path=recent, tail_plain=tail, instruction=instruction, count=count, opening=opening,
    )
    data = await _llm_json(db, graph, chapter, stage="story_graph.propose", system_prompt=system_prompt,
                           user_prompt=user_prompt)
    candidates = P.normalize_next_scenes(data, count)
    if not candidates:
        kind = "开篇" if opening else "下一步"
        raise G.GraphError(f"AI 没有给出可用的{kind}建议：正式路径不变，可以重试或自己添加", 502, code="empty_output")
    return {
        "scope": "next_scenes",
        "chapter_id": str(chapter.id),
        "anchor_node_id": str(anchor_node_id) if anchor_node_id else (recent[-1]["id"] if recent else None),
        "opening": opening,
        "graph_revision": graph.revision,
        "candidates": candidates,
        "saved": False,
    }


# ============================================================
# scene_expansion
# ============================================================

async def propose_scene_expansion(
    db, graph: StoryGraph, *, node_id: str, instruction: str = "",
) -> Dict[str, Any]:
    """把作者已确认的一场展开成少量内部步骤（临时）；重大转折标 major_turn。"""
    instruction = (instruction or "").strip()[:INSTRUCTION_MAX]
    try:
        node = await db.get(StoryNode, uuid.UUID(str(node_id)))
    except (ValueError, TypeError, AttributeError):
        node = None
    if node is None or str(node.graph_id) != str(graph.id):
        raise G.GraphError("节点不存在或不属于这张图", 404)
    if node.kind != S.KIND_SCENE:
        raise G.GraphError("只有作品层场景可以展开", 422)
    if node.direction_state != S.DIRECTION_APPROVED:
        raise G.GraphError("这一场还是建议：先确认方向，再展开内部步骤", 409, code="not_approved")
    if not node.chapter_id:
        raise G.GraphError("这一场没有归属章节", 409)
    chapter = await db.get(Chapter, node.chapter_id)
    if chapter is None:
        raise G.GraphError("章节不存在", 404)
    tail = _plain(chapter.content_text or "")
    from . import scene_blocks as SB

    block, _st = SB.unique_block(chapter.content_text or "", str(node.id))
    current_scene_plain = ""
    if block is not None:
        tail = _plain((chapter.content_text or "")[: block.start])
        current_scene_plain = _plain(SB.scene_inner(chapter.content_text or "", block))
    child_dicts = [S.node_dict(b) for b in await G._children(db, node.id)]
    accepted = PG.accepted_prefix(child_dicts)
    remaining_only = bool(accepted)
    if remaining_only and not PG.remaining_beats(child_dicts):
        raise G.GraphError("这一场的步骤都已写完：可以修改正文，或另加一个新步骤后再规划", 409, code="all_steps_done")
    system_prompt, user_prompt = P.build_scene_expansion_prompt(
        premise=graph.premise or "", node=S.node_dict(node), tail_plain=tail, instruction=instruction,
        remaining_only=remaining_only, current_scene_plain=current_scene_plain,
        completed_beat_titles=[str(b.get("title") or "") for b in accepted],
    )
    data = await _llm_json(db, graph, chapter, stage="story_graph.expand", system_prompt=system_prompt,
                           user_prompt=user_prompt)
    out = P.normalize_scene_expansion(data)
    return {
        "scope": "scene_expansion",
        "node_id": str(node.id),
        "chapter_id": str(chapter.id),
        "graph_revision": graph.revision,
        "beats": out["beats"],
        "major_turn": out["major_turn"],
        "remaining_only": remaining_only,
        "completed_beat_ids": [str(b.get("id")) for b in accepted],
        "saved": False,
    }
