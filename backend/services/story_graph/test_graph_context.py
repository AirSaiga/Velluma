# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""当前场任务装配对拍：世界/私有真相/文风的可见性边界与同源装配（真实 SQLite，零 LLM）。

口径（设计 01 §4、`docs/agent/world.md`「故事画布对世界的消费」）：
- 公开实体档案只在「在场或被提及」时进实体块；画布任务的提及扫描文本 = 章正文 + 这一场简介
  （作者确认的方向里点名 = 提及）。未被提及的公开实体不进 prompt。
- 私有实体档案绝不进实体块，只走「作者私有设定」通道（AI 知晓但绝不直接写出）。
- Canon [private] 真相进 canon 块并自带「绝不许在正文直接写出」规则。
- 场景身份块始终存在（此前 setdefault 被空串键挡住，实机抓出）。
"""
import asyncio

import backend.models as m
import backend.services.story_graph.graph_context as GC
import backend.services.story_graph.graph_service as G
from .test_graph_service import _add_scene, _changes_async
from .testkit import seed_graph

SECRET_HEADER = "作者私有设定"


def _seed_world(maker, book_id):
    async def go():
        async with maker() as db:
            from uuid import UUID

            bid = UUID(book_id)
            db.add(m.WorldEntity(book_id=bid, entity_type="character", name="林尘", importance=3,
                                 props={"background": "ENT_PUBLIC_MARKER 退休的公交司机"}))
            db.add(m.WorldEntity(book_id=bid, entity_type="character", name="旧友", importance=3, visibility="private",
                                 props={"background": "ENT_PRIVATE_MARKER 旧友其实是当年事故的肇事者"}))
            db.add(m.CanonNode(book_id=bid, type="secret", label="事故真相", visibility="private",
                               canon_text="CANON_TRUTH_MARKER 司机早已知道事故真相"))
            await db.commit()
    asyncio.run(go())


def _task(maker, graph_id, chapter_id, **node_overrides):
    async def go():
        async with maker() as db:
            graph = await db.get(m.StoryGraph, graph_id)
            payload = await G.load_graph_payload(db, graph)
            chapter = await db.get(m.Chapter, chapter_id)
            scenes = [n for n in payload["nodes"] if n["kind"] == "scene" and str(n.get("chapter_id") or "") == str(chapter_id)]
            assert scenes, payload["nodes"]
            node = dict(scenes[0])
            node = {**node, **node_overrides}
            return await GC.build_scene_task(
                db, mode="write", premise="雨夜，退休司机回到旧线路", chapter=chapter, node=node,
                nodes=payload["nodes"], edges=payload["edges"], beats=[x for x in payload["nodes"] if x["kind"] == "beat"],
                chapters=[chapter], instruction="",
            )
    return asyncio.run(go())


def test_public_entity_selected_only_when_mentioned_and_private_only_in_secrets():
    maker, book_id, chapter_ids, graph_id = seed_graph()
    _seed_world(maker, book_id)
    cid = chapter_ids[0]
    asyncio.run(_changes_async(maker, graph_id, [_add_scene("第一场", cid, direction_state="approved")]))

    # 简介点名林尘 → 公开档案进实体块（在私有块之前）；旧友绝不进实体块
    named = _task(maker, graph_id, cid, summary="林尘回到要塞前的站台")
    sys_named = named.system_prompt
    head, _, tail = sys_named.partition(SECRET_HEADER)
    assert "林尘" in head and "ENT_PUBLIC_MARKER" in head
    assert "ENT_PRIVATE_MARKER" not in head and "ENT_PRIVATE_MARKER" in tail
    assert "旧友" not in head
    # Canon 私有真相带规则进 canon 块；场景身份块存在
    assert "CANON_TRUTH_MARKER" in head and "绝不许在正文直接写出" in head
    assert "场景身份" in sys_named and "第一场" in sys_named  # 章·场标题进场景身份块

    # 简介不点名 → 公开档案不进（按需生效，不是整本世界都塞进 prompt）；私有仍在 secrets
    unnamed = _task(maker, graph_id, cid, summary="站台上的雨下了一夜", title="站台", change="", onstage="")
    head2, _, tail2 = unnamed.system_prompt.partition(SECRET_HEADER)
    assert "ENT_PUBLIC_MARKER" not in head2
    assert "ENT_PRIVATE_MARKER" in tail2 and "ENT_PRIVATE_MARKER" not in head2
    assert "场景身份" in unnamed.system_prompt

    # 出场人物栏点名同样算提及（作者确认的出场名单是最强的相关性信号）
    cast = _task(maker, graph_id, cid, summary="站台上的雨下了一夜", title="站台", change="", onstage="",
                 participants=[{"name": "林尘", "action": "抬头看站牌"}])
    head3 = cast.system_prompt.partition(SECRET_HEADER)[0]
    assert "ENT_PUBLIC_MARKER" in head3 and "ENT_PRIVATE_MARKER" not in head3

    # 同源：预览块与真实调用逐块一致
    preview = GC.blocks_for_preview(named)
    assert [b["text"] for b in preview if b["key"] != "task"] == [t for _k, t in named.blocks if t]
