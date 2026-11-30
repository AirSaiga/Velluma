# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——图任务上下文装配（唯一装配入口；AI 所见预览与此同源）。

红线（设计 03 §7.1）：图任务专用装配函数只负责「正式路径、当前场方向、前后场
边界、作者保留点」；世界、真相、秘密、前情、记忆、文风与样本全部复用
assemble_stitch_context + render_system_blocks（禁止平行实现）。图任务的
「AI 所见」预览调用同一个 build_scene_task，拿到的块与真实调用逐字节同源。

生成输入边界（§7.2）：可见 = 当前章作者已保存正文尾部、正式路径上的必要前情、
当前场方向与内部节点、保留点/暂不写出、长篇需要的世界/真相/秘密/前情、当前
生效文风；不可见 = 未选分支（proposed/discarded/superseded 一律不进）、
未采纳候选、未来场内部细节（只给标题作边界）、别书内容。
"""
from __future__ import annotations

import html as _html
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from backend.models import Chapter
from backend.services.context.stitch_context import assemble_stitch_context
from backend.services.prompts.adaptive_prompts import _base_system, render_system_blocks
from backend.services.utils.html_text import html_to_plain
from backend.services.workflows.short_story.prompts import _blocks_to_system  # noqa: F401（库形式复用）
from backend.services.workflows.short_story.style_snapshot import build_style_snapshot

from . import scene_blocks as SB
from . import structure as S

logger = logging.getLogger("backend.services.story_graph")

# 已写正文尾窗（喂 prompt 的纯文本尾窗；与短故事同口径）
TAIL_PROMPT_CHARS = 1200


@dataclass
class SceneTask:
    """一次图任务的完整输入（system / user / 知识块 / 结构快照 / 文风快照）。"""

    system_prompt: str
    user_prompt: str
    task_system: str
    blocks: List[Tuple[str, str]] = field(default_factory=list)
    structure_snapshot: Dict[str, Any] = field(default_factory=dict)
    style_snapshot: Dict[str, Any] = field(default_factory=dict)
    bundle: Any = None
    tail_plain: str = ""
    inputs: Dict[str, Any] = field(default_factory=dict)


def _plain(html: Optional[str]) -> str:
    return html_to_plain(SB.strip_scene_markers(html or ""))


def scene_text_plain(chapter_html: Optional[str], node_id: str) -> Tuple[Optional[str], str]:
    """按稳定场景标识取该场当前作者文字（纯文本）。返回 (plain | None, ownership_status)。"""
    block, st = SB.unique_block(chapter_html or "", node_id)
    if block is None:
        return None, st["status"]
    return _html.unescape(html_to_plain(SB.scene_inner(chapter_html or "", block))), "ok"


def chapter_tail_plain(chapter_html: Optional[str], *, node: Optional[Dict[str, Any]] = None) -> str:
    """写作承接的尾窗：默认整章尾部；给定 node 且其在正文里有唯一块时，取到该场
    之前的内容尾部（修订/重写时「前文」= 这一场之前的作者正文）。"""
    html = chapter_html or ""
    if node is not None:
        block, st = SB.unique_block(html, str(node.get("id")))
        if block is not None:
            return _plain(html[: block.start])[-TAIL_PROMPT_CHARS:]
    return _plain(html)[-TAIL_PROMPT_CHARS:]


def path_context(
    nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], chapters: List[Chapter], node: Dict[str, Any],
) -> Dict[str, Any]:
    """正式路径上的前后文（纯函数式投影）：本章已写前场、前面各章摘要、后场标题。

    只取 approved 场景；未选分支永不出现在任何列表里。
    """
    chapter_order = [(str(c.id), int(c.chapter_number or 0)) for c in chapters]
    paths = S.formal_paths(nodes, edges, chapter_order)
    by_id = {n["id"]: n for n in nodes}
    order = paths["order"]
    nid = str(node.get("id"))
    idx = order.index(nid) if nid in order else -1
    before = order[:idx] if idx >= 0 else []
    after = order[idx + 1:] if idx >= 0 else order
    cid = node.get("chapter_id")
    prev_scenes = [by_id[x] for x in before if by_id.get(x) and by_id[x].get("chapter_id") == cid
                   and by_id[x].get("content_state") in S.WRITTEN_STATES]
    chapter_titles = {str(c.id): (c.title or c.chapter_name or f"第{c.chapter_number}章") for c in chapters}
    chapter_summaries: Dict[str, List[str]] = {}
    for x in before:
        n = by_id.get(x)
        if n is None or n.get("chapter_id") == cid:
            continue
        if n.get("content_state") in S.WRITTEN_STATES and n.get("change"):
            chapter_summaries.setdefault(str(n.get("chapter_id")), []).append(str(n.get("change"))[:120])
    prev_chapters = [
        {"id": k, "title": chapter_titles.get(k, ""), "summary": "；".join(v[-3:])}
        for k, v in chapter_summaries.items()
    ]
    future_titles = [by_id[x].get("title") or "" for x in after if by_id.get(x) and (by_id[x].get("title") or "")]
    return {
        "prev_scenes": prev_scenes,
        "prev_chapters": prev_chapters,
        "future_titles": future_titles,
        "path_before": before,
        "ambiguous": paths["by_chapter"].get(cid or "", {}).get("ambiguous", False),
    }


async def build_scene_task(
    db,
    *,
    mode: str,
    premise: str,
    chapter: Chapter,
    node: Dict[str, Any],
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    beats: List[Dict[str, Any]],
    chapters: List[Chapter],
    instruction: str = "",
    style_snapshot: Optional[Dict[str, Any]] = None,
    current_text_override: Optional[str] = None,
    writing_scope: str = "scene",
    completed_beat_titles: Optional[List[str]] = None,
    upcoming_beat_titles: Optional[List[str]] = None,
    step_number: Optional[int] = None,
    step_total: Optional[int] = None,
    target_chars: Optional[int] = None,
) -> SceneTask:
    """装配当前场任务（整场 / 当前步 / 剩余步骤共用；AI 所见预览同源）。

    current_text_override：修订对象是待处理候选（含作者手编）时，当前文字取
    候选而不是 Chapter（节点在正文里可能还没有场景块）。

    writing_scope=beat/remaining：beats 只放本次要写的步骤（完整细节）；已完成 /
    后续步骤只给标题边界（§8.1）；本场已写正文单独作为「不要重复」的输入。
    """
    from . import prompts as P

    revise_target = mode != "write" and (current_text_override is not None)
    ctx = await assemble_stitch_context(
        str(chapter.id), mode="stitch", fragment="",
        rolling_prefix=chapter_tail_plain(chapter.content_text),
        db=db,
    )
    snapshot = style_snapshot or await build_style_snapshot(db, str(chapter.book_id), str(chapter.id))
    # 知识块：与短故事同一渲染入口（render_system_blocks 唯一权威；文风面用快照冻结）
    negative_lines = [p["pattern"] for p in (snapshot.get("negative_patterns") or []) if p.get("pattern")]
    kg = getattr(ctx, "kg", None)
    # 知识平面的「提及扫描」只看章正文（前缀冻结纪律）；画布任务的单位是作者确认的
    # 这一场：场景简介（标题/一句话事件/变化/出场）里点名的公开实体同样算提及——
    # 用同一选择器、同一渲染器，只把扫描文本补上这一场的简介（不平行实现）。
    # 私有实体不受影响：它们从不进实体块，只走 secrets 通道。
    brief = "。".join(str(node.get(k) or "").strip() for k in ("title", "summary", "change", "goal", "onstage") if str(node.get(k) or "").strip())
    brief = "。".join(x for x in (brief, "、".join(str(p.get("name") or "").strip() for p in (node.get("participants") or []) if isinstance(p, dict) and str(p.get("name") or "").strip())) if x)
    if kg is not None and brief:
        try:
            import copy as _copy

            from backend.services.context import knowledge_plane as KP

            # 稿纸的「提及只进后缀」是为其逐键前缀缓存服务的；画布任务是单次生成，
            # 没有前缀冻结顾虑——本场简介点名的公开实体整条进实体块（宁多勿漏）。
            probe = _copy.copy(ctx.bundle)
            entries = KP.build_knowledge_entries(probe)
            selected, unselected, mentioned = KP.select_knowledge(entries, probe, brief)
            chosen = {e.key for e in selected}
            extra = [e for e in entries if e.kind in ("entity", "asset") and e.title in mentioned and e.key not in chosen]
            if extra:
                for e in extra:
                    e.selector = "本场简介提及"
                drop = {e.key for e in extra}
                kg = KP.render_knowledge_view(
                    probe, selected + extra, [u for u in unselected if u.get("key") not in drop], "",
                    mentioned=mentioned, active_scene=getattr(ctx, "active_scene", None),
                )
        except Exception as e:  # pragma: no cover - 降级=沿用章正文的扫描结果
            logger.debug(f"[StoryGraph] 场景简介提及选择降级: {e}")
    kg_kwargs = _kg_block_kwargs(kg) if kg is not None else {}
    kg_kwargs["negative_constraints"] = "、".join(negative_lines) if negative_lines else kg_kwargs.get("negative_constraints", "")
    kg_kwargs.setdefault("entities_text", "")
    kg_kwargs.setdefault("worldview_text", "")
    kg_kwargs.setdefault("relations_text", "")
    if not kg_kwargs.get("scene_identity"):
        # 与知识平面场景身份块同标题同分隔符（无场景钉/无地点时那边为空，这里补章·场）
        bits = [x for x in (chapter.title or chapter.chapter_name or f"第{chapter.chapter_number}章", node.get("title") or "") if x]
        kg_kwargs["scene_identity"] = "# 场景身份（事实层，生成以此为准）\n" + "｜".join(bits)
    kg_kwargs.setdefault("warm_card", "")
    texture_body = str(snapshot.get("texture_contract_body") or "")
    overrides = {"anti_pseudo_sensory": {"body": texture_body}} if texture_body.strip() else None
    blocks = render_system_blocks(
        style_positive=str(snapshot.get("style_positive") or ""),
        author_samples=[s.get("content", "") for s in snapshot.get("samples", []) if s],
        proper_nouns=list(getattr(ctx, "proper_nouns", []) or []),
        canon_context=ctx.bundle.canon_context,
        character_secrets=ctx.bundle.character_secrets,
        memory_echoes=list(getattr(ctx, "memory_echoes", []) or []),
        spatial_brief=ctx.bundle.spatial_brief,
        mode="short_scene",
        texture_contract_overrides=overrides,
        **kg_kwargs,
    )
    system_prompt = _base_system()
    for _key, text in blocks:
        system_prompt += text

    pc = path_context(nodes, edges, chapters, node)
    scoped = writing_scope in ("beat", "remaining")
    # 单步 / 剩余修订同时需要两种文字，不能用一个 current_text 互相覆盖：
    # Chapter 里已写前缀负责承接，pending 候选才是本次修订对象。尤其第二场位于
    # 已写后场之前时，整章末尾会含未来正文，scoped 任务必须按当前场切块取前文。
    tail = chapter_tail_plain(
        chapter.content_text,
        node=(node if (scoped or (mode != "write" and not revise_target)) else None),
    )
    current_plain, ownership = scene_text_plain(chapter.content_text, str(node["id"]))
    current_scene_plain = current_plain or ""
    if revise_target:
        current_plain, ownership = current_text_override, "candidate"
    task_system, user_prompt = P.build_scene_task_prompt(
        mode=mode, premise=premise or "",
        chapter_title=chapter.title or chapter.chapter_name or f"第{chapter.chapter_number}章",
        node=node, beats=beats, prev_scenes=pc["prev_scenes"], prev_chapters=pc["prev_chapters"],
        future_titles=pc["future_titles"], tail_plain=tail,
        current_text_plain=current_plain or "", instruction=instruction,
        writing_scope=writing_scope,
        current_scene_plain=current_scene_plain if scoped else "",
        completed_beat_titles=completed_beat_titles,
        upcoming_beat_titles=upcoming_beat_titles,
        step_number=step_number, step_total=step_total,
        target_chars=target_chars,
    )
    snap = S.scene_snapshot(node, beats)
    snap["writing_scope"] = writing_scope if writing_scope in ("scene", "beat", "remaining") else "scene"
    return SceneTask(
        system_prompt=system_prompt, user_prompt=user_prompt, task_system=task_system,
        blocks=[(k, t) for k, t in blocks],
        structure_snapshot=snap,
        style_snapshot=snapshot, bundle=ctx.bundle, tail_plain=tail,
        inputs={
            "prev_scene_ids": [x["id"] for x in pc["prev_scenes"]],
            "future_titles": pc["future_titles"],
            "beat_ids": [b.get("id") for b in beats],
            "ownership": ownership,
            "writing_scope": writing_scope,
            "target_beat_ids": [str(b.get("id")) for b in beats if b.get("id")],
            "current_scene_chars": len((current_plain or "").strip()) if scoped else 0,
            "proposed_nodes_excluded": sorted(
                n["id"] for n in nodes if n.get("direction_state") != S.DIRECTION_APPROVED
            ),
        },
    )


def _kg_block_kwargs(kg) -> Dict[str, str]:
    from backend.services.context.knowledge_plane import kg_block_kwargs

    return dict(kg_block_kwargs(kg))


def blocks_for_preview(task: SceneTask) -> List[Dict[str, str]]:
    """AI 所见预览：知识块 + 任务块（与真实调用同源）。"""
    from backend.services.context.stitch_context import _BLOCK_TITLES  # 复用展示标题表

    titles = {**_BLOCK_TITLES, "texture": "写作规矩", "task": "这一场的任务"}
    out = [{"key": k, "title": titles.get(k, k), "text": t} for k, t in task.blocks if t]
    out.append({"key": "task", "title": titles["task"], "text": task.task_system + "\n\n" + task.user_prompt})
    return out
