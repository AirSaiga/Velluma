# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""图服务对拍（真实 SQLite 临时库，零 LLM）：建图 / changes 事务 / 视野与结构版本
分离 / 一致化 / 重排·拆合·删除的正文 CAS 与快照 / 旧数据导入 / 导出净化。

对拍口径（设计 03 §4 不变量、04 §3.1「图结构」「正文归属与降级」）。
"""
import asyncio

import pytest

import backend.models as m
from backend.services.story_graph import graph_service as G
from backend.services.story_graph import scene_blocks as SB
from backend.services.workflows.short_story.state import content_hash

from .testkit import section, seed_graph
from backend.services.workflows.short_story.testkit import make_stack, seed_book_chapter


def _run(coro):
    return asyncio.run(coro)


def _changes(maker, graph_id, ops, base_revision=None, **extra):
    return _run(_changes_async(maker, graph_id, ops, base_revision, **extra))


async def _changes_async(maker, graph_id, ops, base_revision=None, **extra):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, graph_id)
        body = {"base_revision": base_revision if base_revision is not None else graph.revision, "operations": ops, **extra}
        try:
            payload = await G.apply_changes(db, graph, body)
            return payload, None
        except G.GraphError as e:
            return None, e


async def _node(maker, node_id):
    async with maker() as db:
        n = await db.get(m.StoryNode, node_id)
        return G.S.node_dict(n) if n is not None else None


async def _chapter(maker, chapter_id):
    async with maker() as db:
        ch = await db.get(m.Chapter, chapter_id)
        return ch.content_text or ""


async def _payload(maker, graph_id):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, graph_id)
        return await G.load_graph_payload(db, graph)


def _add_scene(title, chapter_id, **extra):
    return {"op": "add_node", "node": {"title": title, "summary": f"{title}的事", "change": "变了",
                                       "chapter_id": chapter_id, **extra}}


# ============================================================
# 建图 / 载荷
# ============================================================

class TestEnsureAndPayload:
    def test_ensure_graph_idempotent_with_first_scene_proposed(self):
        _engine, maker = make_stack()

        async def seed():
            async with maker() as db:
                book, _ch = await seed_book_chapter(db)
                return str(book.id)

        async def go(book_id):
            async with maker() as db:
                g1 = await G.ensure_graph(db, book_id, premise="  雨夜  ", first_scene={"title": "起点"})
                g2 = await G.ensure_graph(db, book_id)
                return g1, g2

        book_id = _run(seed())
        g1, g2 = _run(go(book_id))
        assert g1.id == g2.id and g1.premise == "雨夜"
        payload, _ = _changes(maker, g1.id, [{"op": "set_premise", "premise": "x"}])
        nodes = payload["nodes"]
        assert len(nodes) == 1 and nodes[0]["direction_state"] == "proposed" and nodes[0]["origin"] == "ai"

    def test_payload_shape(self):
        maker, book_id, chapter_ids, graph_id = seed_graph()
        payload, err = _changes(maker, graph_id, [_add_scene("开场", chapter_ids[0], direction_state="approved")])
        assert err is None
        assert payload["graph"]["revision"] == 2
        assert payload["path"] == [payload["nodes"][0]["id"]]
        assert payload["frontiers"][chapter_ids[0]] == payload["nodes"][0]["id"]
        assert payload["chapters"][0]["scenes_total"] == 1 and payload["chapters"][0]["scenes_empty"] == 1
        assert payload["ownership"][payload["nodes"][0]["id"]]["status"] == "missing"
        assert "candidates" in payload and "unowned" in payload


# ============================================================
# changes 校验
# ============================================================

class TestChangesValidation:
    def test_revision_conflict(self):
        maker, _b, ch, gid = seed_graph()
        _p, err = _changes(maker, gid, [_add_scene("一", ch[0])], base_revision=99)
        assert err.status_code == 409 and err.code == "revision_conflict"

    def test_content_state_forbidden(self):
        maker, _b, ch, gid = seed_graph()
        _p, err = _changes(maker, gid, [_add_scene("一", ch[0], content_state="accepted")])
        assert err.status_code == 422 and err.code == "content_state_forbidden"

    def test_approved_scene_requires_chapter(self):
        maker, _b, ch, gid = seed_graph()
        _p, err = _changes(maker, gid, [_add_scene("一", None, direction_state="approved")])
        assert err.status_code == 422
        _p, err = _changes(maker, gid, [_add_scene("一", "00000000-0000-4000-8000-000000000000")])
        assert err.status_code == 404

    def test_beat_rules(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0])])
        scene_id = payload["nodes"][0]["id"]
        _p, err = _changes(maker, gid, [{"op": "add_node", "node": {"kind": "beat", "title": "x"}}])
        assert err.status_code == 422
        payload, _ = _changes(maker, gid, [{"op": "add_node", "node": {
            "kind": "beat", "parent_id": scene_id, "beat_kind": "reaction", "title": "没有声张",
            "visual": "手指停在记号上", "direction_state": "approved"}}])
        beat_id = payload["nodes"][-1]["id"]
        beat = _run(_node(maker, beat_id))
        assert beat["chapter_id"] == ch[0] and beat["beat_kind"] == "reaction"
        assert beat["visual"] == {"visible_action": "手指停在记号上"}
        _p, err = _changes(maker, gid, [{"op": "add_node", "node": {"kind": "beat", "parent_id": beat_id, "title": "嵌套"}}])
        assert err.status_code == 422

    def test_cross_graph_node_rejected(self):
        maker, _b, ch, gid = seed_graph()
        _e, maker2, _b2, _c2, gid2 = (None,) + seed_graph()
        payload, _ = _changes(maker2, gid2, [_add_scene("别书的场", _c2[0])])
        other = payload["nodes"][0]["id"]
        _p, err = _changes(maker, gid, [{"op": "add_edge", "source_node_id": other, "target_node_id": other}])
        assert err.status_code == 404

    def test_edge_rules(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [
            _add_scene("一", ch[0], direction_state="approved"),
            _add_scene("二", ch[0], direction_state="approved"),
        ])
        a, b = payload["nodes"][0]["id"], payload["nodes"][1]["id"]
        _p, err = _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": a}])
        assert err.status_code == 422
        payload, _ = _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"}])
        _p, err = _changes(maker, gid, [{"op": "add_edge", "source_node_id": b, "target_node_id": a, "kind": "sequence"}])
        assert err.status_code == 409 and err.code == "cycle"
        payload, _ = _changes(maker, gid, [{"op": "add_edge", "source_node_id": b, "target_node_id": a, "kind": "reference"}])
        assert payload["paths"]["ambiguous"] is False and payload["path"] == [a, b]
        # 只批准节点不批准边：多起点 = 歧义（只报告不自动选边），前沿不可用
        payload, _ = _changes(maker, gid, [_add_scene("三", ch[0], direction_state="approved")])
        c = [n for n in payload["nodes"] if n["title"] == "三"][0]["id"]
        assert payload["paths"]["ambiguous"] is True
        assert any(c in a["candidates"] for a in payload["paths"]["ambiguities"])
        assert payload["frontiers"][ch[0]] is None
        payload, _ = _changes(maker, gid, [{"op": "set_direction", "node_id": c, "direction_state": "discarded"}])
        assert payload["paths"]["ambiguous"] is False and c not in payload["path"]

    def test_set_direction_and_removal_of_empty(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0])])
        nid = payload["nodes"][0]["id"]
        payload, _ = _changes(maker, gid, [{"op": "set_direction", "node_id": nid, "direction_state": "approved"}])
        assert payload["path"] == [nid]
        payload, _ = _changes(maker, gid, [{"op": "remove_node", "node_id": nid}])
        assert payload["nodes"] == []


# ============================================================
# approve_next：分支选定
# ============================================================

class TestApproveNext:
    def test_wire_from_frontier_and_demote_empty_successor(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved"),
                                           _add_scene("二", ch[0], direction_state="approved")])
        a, b = payload["nodes"][0]["id"], payload["nodes"][1]["id"]
        payload, _ = _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"}])
        assert payload["path"] == [a, b]
        payload, _ = _changes(maker, gid, [_add_scene("分支", ch[0], direction_state="proposed")])
        c = [n for n in payload["nodes"] if n["title"] == "分支"][0]["id"]
        # 缺省接到章路径末尾（最新确认的场景之后）：连续确认多场不会互相挤掉
        payload, _ = _changes(maker, gid, [{"op": "approve_next", "node_id": c}])
        assert payload["path"] == [a, b, c]
        assert payload["results"][0]["from_node_id"] == b
        _run(_changes_async(maker, gid, [{"op": "set_direction", "node_id": c, "direction_state": "proposed"}]))
        # 显式从第一场出发：原未写后继 b 退回候选（保留灵感，不丢），其下游连线一并退回
        payload, _ = _changes(maker, gid, [{"op": "approve_next", "node_id": c, "from_node_id": a}])
        assert payload["path"] == [a, c]
        b_node = _run(_node(maker, b))
        assert b_node["direction_state"] == "proposed"

    def test_demoted_successor_takes_downstream_edges_with_it(self):
        """从第一场改接新分支时，被挤下的未写后继连同它下游的已确认连线一起退回候选
        （下游场景不会以「已确认」的形态悬空成路径孤儿）。"""
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene(t, ch[0], direction_state="approved") for t in ("一", "二", "三")])
        a, b, c = [n["id"] for n in payload["nodes"]]
        _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"},
                              {"op": "add_edge", "source_node_id": b, "target_node_id": c, "kind": "sequence", "direction_state": "approved"}])
        payload, _ = _changes(maker, gid, [_add_scene("新分支", ch[0], direction_state="proposed")])
        d = [n for n in payload["nodes"] if n["title"] == "新分支"][0]["id"]
        payload, _ = _changes(maker, gid, [{"op": "approve_next", "node_id": d, "from_node_id": a}])
        assert payload["path"] == [a, d, c]  # c 仍是 approved：作为第二个起点留在拓扑序里
        assert payload["paths"]["ambiguous"] is True  # 两个起点 = 顺序待明确（只报告不自动选）
        b_node, c_node = _run(_node(maker, b)), _run(_node(maker, c))
        assert b_node["direction_state"] == "proposed"
        assert c_node["direction_state"] == "approved"  # 下游场景本身仍是作者确认过的
        bc = [e for e in payload["edges"] if e["source_node_id"] == b and e["target_node_id"] == c][0]
        assert bc["direction_state"] == "proposed"
        # 接回路径的动作 = approve_next（缺省接到它之外的最后一场之后，不自指）
        payload, _ = _changes(maker, gid, [{"op": "approve_next", "node_id": c}])
        assert payload["path"] == [a, d, c] and payload["paths"]["ambiguous"] is False
        cd = [e for e in payload["edges"] if e["source_node_id"] == d and e["target_node_id"] == c][0]
        assert cd["direction_state"] == "approved"

    def test_written_successor_rewired_and_flagged(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved"),
                                           _add_scene("二", ch[0], direction_state="approved")])
        a, b = payload["nodes"][0]["id"], payload["nodes"][1]["id"]
        _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"}])
        # 作者亲笔写了第一、二场（稿纸路径：直接写 Chapter）
        _run(_write_chapter(maker, ch[0], section(a, "第一场亲笔") + section(b, "第二场亲笔")))
        payload = _run(_payload(maker, gid))
        assert payload["ownership"][b]["status"] == "ok"
        assert payload["frontiers"][ch[0]] == b
        payload, _ = _changes(maker, gid, [_add_scene("新分支", ch[0], direction_state="proposed")])
        c = [n for n in payload["nodes"] if n["title"] == "新分支"][0]["id"]
        payload, _ = _changes(maker, gid, [{"op": "approve_next", "node_id": c, "from_node_id": a}])
        assert payload["path"] == [a, c, b]
        b_node = _run(_node(maker, b))
        assert b_node["content_state"] == "needs_review" and "新分支" in b_node["needs_review_reason"]
        assert _run(_chapter(maker, ch[0])) == section(a, "第一场亲笔") + section(b, "第二场亲笔")  # 正文不自动改
        # 需复核未处理 → 不是前沿，不能在其后初次采纳
        assert payload["frontiers"][ch[0]] == c


async def _write_chapter(maker, chapter_id, html):
    async with maker() as db:
        ch = await db.get(m.Chapter, chapter_id)
        ch.content_text = html
        ch.draft_text = html
        await db.commit()


# ============================================================
# 一致化 / 归属处理
# ============================================================

class TestUpdateNodeFields:
    """逐字段保存（22 文档 P0-1 / P1-6）：标题留空取事件短句；篇幅「自动」真的回到自动（不存 0/900 冒充）。"""

    def test_empty_title_falls_back_to_summary_and_auto_target(self):
        maker, book_id, chapter_ids, gid = seed_graph()
        cid = chapter_ids[0]
        payload, _ = _changes(maker, gid, [_add_scene("旧标题", cid, direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        payload, _ = _changes(maker, gid, [{"op": "update_node", "node_id": nid, "fields": {
            "title": "", "summary": "林尘在站台遇见旧友", "target_chars": 0}}], payload["graph"]["revision"])
        node = next(n for n in payload["nodes"] if n["id"] == nid)
        assert node["title"] == "林尘在站台遇见旧友" and node["target_chars"] is None
        payload, _ = _changes(maker, gid, [{"op": "update_node", "node_id": nid, "fields": {"target_chars": 1200}}], payload["graph"]["revision"])
        assert next(n for n in payload["nodes"] if n["id"] == nid)["target_chars"] == 1200
        payload, _ = _changes(maker, gid, [{"op": "update_node", "node_id": nid, "fields": {"target_chars": None}}], payload["graph"]["revision"])
        assert next(n for n in payload["nodes"] if n["id"] == nid)["target_chars"] is None
        # 只改出场人物 / 保留点 / 暂不写出等精细字段：各自独立成立，不需要顺便改标题
        payload, _ = _changes(maker, gid, [{"op": "update_node", "node_id": nid, "fields": {"participants": ["林尘：撑伞"]}}], payload["graph"]["revision"])
        node = next(n for n in payload["nodes"] if n["id"] == nid)
        assert node["participants"] == [{"name": "林尘", "action": "撑伞"}] and node["title"] == "林尘在站台遇见旧友"


class TestReconcile:
    def test_handwritten_section_becomes_draft_without_ai_apply(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(nid, "亲笔第一场")))
        payload = _run(_payload(maker, gid))
        node = payload["nodes"][0]
        assert node["content_state"] == "draft" and payload["ownership"][nid] == {"status": "ok", "chars": 5}
        assert payload["unowned"] == {}
        payload, _ = _changes(maker, gid, [{"op": "accept_node", "node_id": nid}])
        assert payload["nodes"][0]["content_state"] == "accepted"

    def test_lost_marker_needs_review_and_rebind(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(nid, "亲笔第一场")))
        _run(_payload(maker, gid))
        # 作者在稿纸里把场景块删了，文字变成普通正文
        _run(_write_chapter(maker, ch[0], "<p>亲笔第一场</p>"))
        payload = _run(_payload(maker, gid))
        node = payload["nodes"][0]
        assert node["content_state"] == "needs_review" and node["needs_review_reason"].startswith("正文归属丢失")
        assert payload["unowned"][ch[0]][0]["preview"] == "亲笔第一场"
        _p, err = _changes(maker, gid, [{"op": "acknowledge_review", "node_id": nid}])
        assert err.status_code == 409
        html = _run(_chapter(maker, ch[0]))
        payload, err = _changes(maker, gid, [{"op": "resolve_ownership", "node_id": nid, "action": "rebind", "block_index": 0}],
                                base_content_hash="deadbeef")
        assert err.status_code == 409 and err.code == "content_hash_mismatch"
        payload, _ = _changes(maker, gid, [{"op": "resolve_ownership", "node_id": nid, "action": "rebind", "block_index": 0}],
                              base_content_hash=content_hash(html))
        assert payload["nodes"][0]["content_state"] == "accepted"
        assert _run(_chapter(maker, ch[0])) == section(nid, "亲笔第一场")
        assert payload["unowned"] == {}

    def test_keep_direction_strips_marker_keeps_text(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(nid, "亲笔")))
        html = _run(_chapter(maker, ch[0]))
        payload, _ = _changes(maker, gid, [{"op": "resolve_ownership", "node_id": nid, "action": "keep_direction"}],
                              base_content_hash=content_hash(html))
        assert payload["nodes"][0]["content_state"] == "empty"
        assert _run(_chapter(maker, ch[0])) == "<p>亲笔</p>"

    def test_duplicate_marker_needs_review_and_recovers(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(nid, "甲") + section(nid, "乙")))
        payload = _run(_payload(maker, gid))
        assert payload["nodes"][0]["content_state"] == "needs_review"
        assert payload["ownership"][nid]["status"] == "duplicate"
        _run(_write_chapter(maker, ch[0], section(nid, "甲")))
        payload = _run(_payload(maker, gid))
        assert payload["nodes"][0]["content_state"] == "draft"


# ============================================================
# 视野 vs 结构
# ============================================================

class TestView:
    def test_view_does_not_bump_revision(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved")])
        nid = payload["nodes"][0]["id"]
        rev = payload["graph"]["revision"]

        async def go():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                out = await G.save_view(db, graph, {"current_node_id": nid, "positions": {nid: [10, 20]}, "viewport": {"x": 0, "zoom": 1}})
                return out
        out = _run(go())
        assert out["revision"] == rev and out["view_state"]["current_node_id"] == nid
        assert _run(_node(maker, nid))["pos_x"] == 10.0
        assert _run(_payload(maker, gid))["graph"]["current_node_id"] == nid
        _p, err = _changes(maker, gid, [_add_scene("二", ch[0])], base_revision=rev)
        assert err is None  # 视野操作没有制造结构冲突

        async def bad():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                await G.save_view(db, graph, {"current_node_id": "00000000-0000-4000-8000-000000000000"})
        with pytest.raises(G.GraphError) as ei:
            _run(bad())
        assert ei.value.status_code == 404


# ============================================================
# 重排 / 删除 / 拆合：正文 CAS + 快照
# ============================================================

def _three_written(maker, ch, gid):
    payload, _ = _changes(maker, gid, [_add_scene(t, ch[0], direction_state="approved") for t in ("一", "二", "三")])
    a, b, c = [n["id"] for n in payload["nodes"]]
    _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"},
                          {"op": "add_edge", "source_node_id": b, "target_node_id": c, "kind": "sequence", "direction_state": "approved"}])
    _run(_write_chapter(maker, ch[0], "<p>前言亲笔</p>\n" + section(a, "一场") + "\n" + section(b, "二场") + "\n" + section(c, "三场")))
    return a, b, c, _run(_payload(maker, gid))["graph"]["revision"]


class TestReorderAndContentOps:
    def test_written_reorder_requires_hash_and_moves_sections(self):
        maker, _b, ch, gid = seed_graph()
        a, b, c, rev = _three_written(maker, ch, gid)
        html = _run(_chapter(maker, ch[0]))
        _p, err = _changes(maker, gid, [{"op": "reorder_node", "node_id": c, "before_node_id": b}], base_revision=rev)
        assert err.status_code == 409 and err.code == "content_hash_required"
        _p, err = _changes(maker, gid, [{"op": "reorder_node", "node_id": c, "before_node_id": b}], base_revision=rev,
                           base_content_hash="nope")
        assert err.status_code == 409 and err.code == "content_hash_mismatch"
        payload, err = _changes(maker, gid, [{"op": "reorder_node", "node_id": c, "before_node_id": b}],
                                base_revision=rev, base_content_hash=content_hash(html))
        assert err is None, err and err.message
        assert payload["path"] == [a, c, b]
        new_html = _run(_chapter(maker, ch[0]))
        assert SB.scene_ids_in_order(new_html) == [a, c, b]
        assert "<p>前言亲笔</p>" in new_html and SB.plain_chars(new_html) == SB.plain_chars(html)
        assert [n for n in payload["nodes"] if n["id"] == b][0]["content_state"] == "needs_review"
        assert payload["results"][0]["content_moved"] is True
        snaps = _run(_snaps(maker, gid))
        assert snaps and snaps[0]["reason"] == "reorder"

    def test_unwritten_reorder_needs_no_hash(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene(t, ch[0], direction_state="approved") for t in ("一", "二", "三")])
        a, b, c = [n["id"] for n in payload["nodes"]]
        _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence", "direction_state": "approved"},
                              {"op": "add_edge", "source_node_id": b, "target_node_id": c, "kind": "sequence", "direction_state": "approved"}])
        payload, err = _changes(maker, gid, [{"op": "reorder_node", "node_id": c, "after_node_id": a}])
        assert err is None and payload["path"] == [a, c, b]
        assert payload["results"][0]["content_moved"] is False
        payload, err = _changes(maker, gid, [{"op": "set_chapter_order", "chapter_id": ch[0], "order": [c, b, a]}])
        assert err is None and payload["path"] == [c, b, a] and payload["paths"]["ambiguous"] is False

    def test_remove_written_requires_decision(self):
        maker, _b, ch, gid = seed_graph()
        a, b, c, rev = _three_written(maker, ch, gid)
        _p, err = _changes(maker, gid, [{"op": "remove_node", "node_id": b}])
        assert err.status_code == 409 and err.code == "content_decision_required"
        html = _run(_chapter(maker, ch[0]))
        payload, _ = _changes(maker, gid, [{"op": "remove_node", "node_id": b, "content_action": "keep"}],
                              base_content_hash=content_hash(html))
        assert payload["path"] == [a, c]
        assert "<p>二场</p>" in _run(_chapter(maker, ch[0]))
        # 保留文字的删除同样是高风险结构操作：先快照（图结构与正文都在）
        kept_snaps = [s for s in _run(_snaps(maker, gid)) if s["reason"] == "delete_written"]
        assert len(kept_snaps) == 1 and kept_snaps[0]["related_node_ids"] == [b]
        html = _run(_chapter(maker, ch[0]))
        payload, _ = _changes(maker, gid, [{"op": "remove_node", "node_id": c, "content_action": "delete"}],
                              base_content_hash=content_hash(html))
        assert payload["path"] == [a] and "三场" not in _run(_chapter(maker, ch[0]))
        reasons = [s["reason"] for s in _run(_snaps(maker, gid))]
        assert "delete_written" in reasons

    def test_split_merge_duplicate(self):
        maker, _b, ch, gid = seed_graph()
        a, b, c, rev = _three_written(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], f'<section data-story-node-id="{a}"><p>一</p><p>后段</p></section>'
           + section(b, "二") + section(c, "三")))
        html = _run(_chapter(maker, ch[0]))
        payload, err = _changes(maker, gid, [{"op": "split_scene", "node_id": a, "paragraph_index": 1}],
                                base_content_hash=content_hash(html))
        assert err is None
        new_id = payload["results"][0]["new_node_id"]
        assert payload["path"] == [a, new_id, b, c]
        assert SB.scene_ids_in_order(_run(_chapter(maker, ch[0]))) == [a, new_id, b, c]
        html = _run(_chapter(maker, ch[0]))
        payload, err = _changes(maker, gid, [{"op": "merge_scene", "node_id": new_id, "into_node_id": a}],
                                base_content_hash=content_hash(html))
        assert err is None and payload["path"] == [a, b, c]
        merged_html = _run(_chapter(maker, ch[0]))
        assert SB.scene_ids_in_order(merged_html) == [a, b, c] and "后段" in merged_html
        payload, err = _changes(maker, gid, [{"op": "duplicate_scene", "node_id": a}],
                                base_content_hash=content_hash(merged_html))
        assert err is None
        dup = payload["results"][0]["new_node_id"]
        assert payload["path"] == [a, dup, b, c]
        dup_html = _run(_chapter(maker, ch[0]))
        assert SB.scene_inner(dup_html, SB.unique_block(dup_html, dup)[0]) == "<p>一</p>\n<p>后段</p>"
        assert [n for n in payload["nodes"] if n["id"] == b][0]["content_state"] == "needs_review"


async def _snaps(maker, gid):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, gid)
        return await G.list_snapshots(db, graph)


class TestSnapshots:
    def test_restore_brings_graph_and_content_back_and_protects_current(self):
        maker, _b, ch, gid = seed_graph()
        a, b, c, rev = _three_written(maker, ch, gid)
        html = _run(_chapter(maker, ch[0]))
        _changes(maker, gid, [{"op": "remove_node", "node_id": b, "content_action": "delete"}],
                 base_content_hash=content_hash(html))
        assert "二场" not in _run(_chapter(maker, ch[0]))
        snap = [s for s in _run(_snaps(maker, gid)) if s["reason"] == "delete_written"][0]
        current_hash = content_hash(_run(_chapter(maker, ch[0])))

        async def go():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                return await G.restore_snapshot(db, graph, snap["id"], {"base_content_hash": current_hash})
        payload = _run(go())
        assert payload["path"] == [a, b, c]
        assert "二场" in _run(_chapter(maker, ch[0]))
        assert payload["restore"]["content_restored"] is True
        snaps = _run(_snaps(maker, gid))
        assert snaps[0]["reason"] == "restore_backup"
        _p, err = _changes(maker, gid, [_add_scene("x", ch[0])], base_revision=rev)
        assert err.status_code == 409  # 恢复递增了结构版本
        # 重复恢复同一快照 → 409
        with pytest.raises(G.GraphError) as ei:
            _run(go())
        assert ei.value.status_code == 409


# ============================================================
# 导入 / 导出
# ============================================================

class TestHandwriting:
    def test_set_scene_text_creates_and_replaces_with_hash_guard(self):
        """画布亲笔写作：同一 Chapter 事实源 + CAS；空稿在库里是 NULL 也要能命中。"""
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved"),
                                           _add_scene("二", ch[0], direction_state="approved")])
        a, b = [n["id"] for n in payload["nodes"]]
        _changes(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence",
                               "direction_state": "approved"}])
        rev = payload["graph"]["revision"]
        # 缺正文版本 → 409
        _p, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": "<p>亲笔</p>"}])
        assert err.code == "content_hash_required"
        # 前面的场还没写时不能先写后面的场（前沿保护）
        _p, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": b, "html": "<p>越界</p>"}],
                           base_content_hash=content_hash(""))
        assert err.code == "not_frontier"
        # 空章（NULL）→ 用空串哈希即可写入
        payload, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": "<p>亲笔一场</p>"}],
                                base_content_hash=content_hash(""))
        assert err is None, err and err.message
        assert _run(_chapter(maker, ch[0])) == section(a, "亲笔一场")
        node = [n for n in payload["nodes"] if n["id"] == a][0]
        assert node["content_state"] == "draft"
        assert payload["graph"]["revision"] == rev + 1  # 只有接边那次递增；亲笔落稿不是结构变化
        # 写完第一场后第二场成为前沿，可以写
        html = _run(_chapter(maker, ch[0]))
        payload, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": b, "html": "<p>亲笔二场</p>"}],
                                base_content_hash=content_hash(html))
        assert err is None and SB.scene_ids_in_order(_run(_chapter(maker, ch[0]))) == [a, b]
        # 改写已有场景：替换内文；带场景标识 → 422
        html = _run(_chapter(maker, ch[0]))
        _p, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": section(a, "x")}],
                           base_content_hash=content_hash(html))
        assert err.status_code == 422
        payload, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": "<p>改过的亲笔</p>"}],
                                base_content_hash=content_hash(html))
        assert err is None
        new_html = _run(_chapter(maker, ch[0]))
        assert SB.scene_inner(new_html, SB.unique_block(new_html, a)[0]) == "<p>改过的亲笔</p>"
        assert SB.scene_ids_in_order(new_html) == [a, b]  # 别的场不动
        # 清空内容：保留场景块归属，回 empty
        html = _run(_chapter(maker, ch[0]))
        payload, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": ""}],
                                base_content_hash=content_hash(html))
        assert err is None
        cleared = _run(_chapter(maker, ch[0]))
        assert SB.scene_ids_in_order(cleared) == [a, b]  # 场景块 a 保留（归属保留），b 不动
        assert SB.scene_inner(cleared, SB.unique_block(cleared, a)[0]) == ""
        assert [n for n in payload["nodes"] if n["id"] == a][0]["content_state"] == "empty"
        # 版本过期 → 409
        _p, err = _changes(maker, gid, [{"op": "set_scene_text", "node_id": a, "html": "<p>x</p>"}],
                           base_revision=rev, base_content_hash=content_hash(html))
        assert err.code == "revision_conflict"


class TestImportExport:
    def test_import_outline_makes_candidates_without_touching_text(self):
        maker, book_id, ch, gid = seed_graph(chapters=2, content="<p>作者现稿</p>")

        async def go():
            async with maker() as db:
                book = await db.get(m.Book, book_id)
                book.outline = "第一章 雨夜\n- 司机回到旧线路\n- 遇见旧友\n第二章 重逢\n# 质问"
                graph = await db.get(m.StoryGraph, gid)
                return await G.import_outline(db, graph, chapter_id=None)
        payload = _run(go())
        nodes = payload["nodes"]
        assert len(nodes) == 3 and all(n["direction_state"] == "proposed" for n in nodes)
        assert [n["title"] for n in nodes] == ["司机回到旧线路", "遇见旧友", "质问"]
        assert [n["chapter_id"] for n in nodes] == [ch[0], ch[0], ch[1]]
        assert _run(_chapter(maker, ch[0])) == "<p>作者现稿</p>"
        assert payload["path"] == []

    def test_export_manuscript_sanitizes_and_keeps_unowned(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("一", ch[0], direction_state="approved"),
                                           _add_scene("二", ch[0], direction_state="approved")])
        a, b = [n["id"] for n in payload["nodes"]]
        _run(_write_chapter(maker, ch[0], section(a, "一场") + "\n<p>未归属亲笔</p>" + section(b, "二场")))
        out = _run(_export(maker, gid, "manuscript"))
        assert "section" not in out["content"] and a not in out["content"]
        assert "一场" in out["content"] and "未归属亲笔" in out["content"] and "二场" in out["content"]
        assert out["scene_markers_removed"] is True and out["chars"] == 9

    def test_export_storyboard_uses_confirmed_structure_only(self):
        maker, _b, ch, gid = seed_graph()
        payload, _ = _changes(maker, gid, [_add_scene("发现密信", ch[0], direction_state="approved",
                                                       visual={"location": "旧货摊", "focus": "手指停在记号上"})])
        nid = payload["nodes"][0]["id"]
        payload, _ = _changes(maker, gid, [
            {"op": "add_node", "node": {"kind": "beat", "parent_id": nid, "beat_kind": "plot", "title": "辨认暗号",
                                        "summary": "他看见了记号", "visual": {"visible_action": "手指停在记号上"}, "direction_state": "approved"}},
            {"op": "add_node", "node": {"kind": "beat", "parent_id": nid, "beat_kind": "reaction", "title": "没有声张",
                                        "summary": "心里起了疑", "direction_state": "approved"}},
            {"op": "add_node", "node": {"kind": "beat", "parent_id": nid, "beat_kind": "atmosphere", "title": "被放弃的",
                                        "direction_state": "discarded"}},
            _add_scene("候选分支", ch[0], direction_state="proposed"),
        ])
        out = _run(_export(maker, gid, "storyboard"))
        text = out["content"]
        assert "场 01 · 发现密信" in text and "地点：旧货摊" in text and "正文：未写" in text
        assert "01 推进｜手指停在记号上" in text or "01 推进" in text
        assert "内心反应" in text and "被放弃的" not in text and "候选分支" not in text
        assert out["scenes"] == 1 and out["cards"] == 2


async def _export(maker, gid, kind):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, gid)
        return await G.export_markdown(db, graph, kind)
