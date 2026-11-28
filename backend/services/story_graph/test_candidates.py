# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""候选与采纳对拍（真实 SQLite 临时库，LLM 全 mock，零真实调用）。

对拍口径（设计 04 §3.1「候选与采纳」「归属与降级」）：生成/放弃不改正文；每次只
写当前场；pending 才可采纳/放弃；重复采纳 409；候选后作者手改 409 且作者稿不动；
候选后节点方向/图结构变化 409；取消后晚到完成不上屏不改正文不回 pending；重启
遗留 generating 标 interrupted；PATCH 只存作者草稿刷新可恢复且不碰 Chapter；
request_id 幂等不重复烧模型；初次采纳只在创作前沿（末尾追加 / 中间插在前一场
之后）；修订采纳要求唯一标识；空输出不形成假候选；超预算压缩重试。
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

import backend.models as m
import backend.services.story_graph.candidates as C
import backend.services.story_graph.graph_context as GC
import backend.services.story_graph.graph_service as G
from backend.services.workflows.short_story.state import content_hash
from backend.services.workflows.short_story.testkit import FakeResult

from .test_graph_service import _add_scene, _changes_async, _payload, _run, _write_chapter
from .testkit import section, seed_graph


def _fake_ctx():
    return SimpleNamespace(
        kg=None, proper_nouns=[], mode="stitch", scene_hint="", memory_echoes=[],
        style_positive="", author_samples=[], sample_ids=[],
        bundle=SimpleNamespace(canon_context="", character_secrets=[], spatial_brief="", texture_contracts=None),
    )


def _patch(monkeypatch, responses):
    """LLM 桩：responses 按调用顺序弹出（candidates 与 proposals 共用一份队列）。"""
    calls = []

    async def fake(system_prompt, user_prompt, **kwargs):
        calls.append({"system": system_prompt, "user": user_prompt, "kwargs": kwargs})
        item = responses.pop(0) if responses else FakeResult("")
        return item(system_prompt, user_prompt) if callable(item) else item

    monkeypatch.setattr(C, "call_llm_with_usage", fake)

    async def _fake_assemble(*a, **k):
        return _fake_ctx()

    monkeypatch.setattr(GC, "assemble_stitch_context", _fake_assemble)
    monkeypatch.setattr(C, "create_trace", lambda *a, **k: None)
    monkeypatch.setattr(C, "clear_trace", lambda: None)
    return calls


GOOD_TEXT = "雨落下来。林尘把伞偏向旧友，自己半边肩膀淋在雨里。\n\n旧友没有说话。"


def _reconcile_json(text=GOOD_TEXT, changes=None):
    return FakeResult(json.dumps({
        "summary": "两人在雨里无言同行",
        "consistent": ["林尘没有声张"],
        "changes": changes if changes is not None else [
            {"kind": "info", "label": "旧友认出了他", "detail": "方向里没有", "evidence": "旧友没有说话"},
            {"kind": "goal", "label": "无证据条目", "detail": "x", "evidence": "这句话不在正文里"},
        ],
    }, ensure_ascii=False))


async def _write_candidate(maker, gid, node_id, mode="write", request_id="r1", **kw):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, gid)
        return await C.create_candidate(db, graph, node_id, mode=mode, request_id=request_id, **kw)


def _write_candidate_sync(maker, gid, node_id, **kw):
    return _run(_write_candidate(maker, gid, node_id, **kw))


async def _apply(maker, gid, cand_id, body=None):
    async with maker() as db:
        graph = await db.get(m.StoryGraph, gid)
        try:
            return await C.apply_candidate(db, graph, cand_id, body), None
        except G.GraphError as e:
            return None, e


def _apply_sync(maker, gid, cand_id, body=None):
    return _run(_apply(maker, gid, cand_id, body))


async def _chapter_html(maker, chapter_id):
    async with maker() as db:
        return (await db.get(m.Chapter, chapter_id)).content_text or ""


def _seed_two(maker, ch, gid):
    p, e = _run(_changes_async(maker, gid, [_add_scene("雨夜", ch[0], direction_state="approved", target_chars=300),
                                            _add_scene("重逢", ch[0], direction_state="approved")]))
    a, b = [n["id"] for n in p["nodes"]]
    _run(_changes_async(maker, gid, [{"op": "add_edge", "source_node_id": a, "target_node_id": b, "kind": "sequence",
                                      "direction_state": "approved"}]))
    return a, b


# ============================================================
# 创建候选
# ============================================================

class TestCreate:
    def test_requires_approved_frontier(self, monkeypatch):
        maker, _b, ch, gid = seed_graph(content="<p>作者手写的开头。</p>")
        calls = _patch(monkeypatch, [])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("雨夜", ch[0], direction_state="proposed")]))
        nid = p["nodes"][0]["id"]
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, nid)
        assert ei.value.code == "not_approved"
        _run(_changes_async(maker, gid, [{"op": "set_direction", "node_id": nid, "direction_state": "approved"}]))
        calls.extend([])
        # 非法 mode → 422；缺 request_id → 422；都不烧模型
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, nid, mode="polish")
        assert ei.value.status_code == 422
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, nid, request_id="")
        assert ei.value.status_code == 422
        assert calls == []

    def test_write_pending_and_idempotent(self, monkeypatch):
        maker, _b, ch, gid = seed_graph(content="<p>作者手写的开头。</p>")
        calls = _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json()])
        a, b = _seed_two(maker, ch, gid)
        before = _run(_chapter_html(maker, ch[0]))
        cand = _write_candidate_sync(maker, gid, a)
        assert cand["status"] == "pending" and "林尘把伞" in cand["candidate_html"]
        assert _run(_chapter_html(maker, ch[0])) == before  # 生成不改正文
        assert len(calls) == 2  # write + reconcile
        write_call = calls[0]
        assert "雨夜" in write_call["user"] and "作者手写的开头" in write_call["user"]
        assert "后面已确认的场景" in write_call["user"] and "重逢" in write_call["user"]
        assert write_call["kwargs"]["model_type"] == "creative"
        rec = cand["reconcile"]
        assert rec["status"] == "checked" and rec["summary"] == "两人在雨里无言同行"
        assert [c["label"] for c in rec["changes"]] == ["旧友认出了他"]  # 无证据条目被丢弃
        assert rec["changes"][0]["kind_label"] == "信息变化" and rec["changes"][0]["evidence"] in GOOD_TEXT
        # request_id 幂等：不重复烧模型
        again = _write_candidate_sync(maker, gid, a)
        assert again["id"] == cand["id"] and len(calls) == 2

    def test_failed_output_forms_no_candidate(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(""), FakeResult("截断", finish_reason="length")])
        a, _b2 = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)
        assert cand["status"] == "failed" and cand["candidate_html"] is None and cand["error"]
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.status_code == 409 and err.code == "not_pending"

    def test_over_budget_triggers_compress_retry(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        long_text = "海雾漫过石阶。" * 120  # 840 字 vs 预算 300
        _patch(monkeypatch, [FakeResult(long_text), FakeResult(GOOD_TEXT), _reconcile_json()])
        a, _b2 = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)
        assert cand["status"] == "pending" and "林尘把伞" in cand["candidate_html"]
        # 压缩后的稿子没有标记降级
        assert cand["reconcile"]["degraded"] == []


# ============================================================
# apply
# ============================================================

class TestApply:
    def test_append_at_end_then_next_scene_reads_author_text(self, monkeypatch):
        maker, _b, ch, gid = seed_graph(content="<p>作者手写的开头。</p>")
        calls = _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json(), FakeResult(GOOD_TEXT), _reconcile_json()])
        a, b = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        inner = "<p>雨落下来。林尘把伞偏向旧友，自己半边肩膀淋在雨里。</p>\n<p>旧友没有说话。</p>"
        assert html.startswith("<p>作者手写的开头。</p>") and f'<section data-story-node-id="{a}">{inner}</section>' in html
        assert "section" not in html.split("</p>", 1)[0]
        node_a = [n for n in payload["nodes"] if n["id"] == a][0]
        assert node_a["content_state"] == "accepted" and payload["candidate"]["status"] == "applied"
        assert payload["graph"]["chapter_flags"][ch[0]]["needs_recheck"] is True
        # 重复采纳 → 409
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.code == "already_applied"
        # 作者在稿纸里手改第一场结尾，再写第二场：请求里带的是作者改后版本
        html2 = html.replace("旧友没有说话。", "旧友忽然叫出了他的名字。")
        _run(_write_chapter(maker, ch[0], html2))
        calls.clear()
        calls_extra = calls
        cand2 = _write_candidate_sync(maker, gid, b, request_id="r2")
        assert cand2["status"] == "pending"
        assert "旧友忽然叫出了他的名字" in calls_extra[0]["user"]
        payload, err = _apply_sync(maker, gid, cand2["id"])
        assert err is None
        assert _run(_chapter_html(maker, ch[0])).count("<section") == 2

    def test_apply_rejections(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json(), FakeResult(GOOD_TEXT), _reconcile_json(),
                            FakeResult(GOOD_TEXT), _reconcile_json()])
        a, b = _seed_two(maker, ch, gid)
        # 候选后图结构变化 → 409
        cand = _write_candidate_sync(maker, gid, a, request_id="g")
        _run(_changes_async(maker, gid, [_add_scene("插入的候选", ch[0], direction_state="proposed")]))
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.code == "graph_changed"
        # 候选后节点方向变化 → 409（未写场景改方向不需复核，可以重新生成）
        cand = _write_candidate_sync(maker, gid, a, request_id="n")
        _run(_changes_async(maker, gid, [{"op": "update_node", "node_id": a, "fields": {"summary": "改了方向"}}]))
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.code in ("node_changed", "graph_changed")
        # 未写场景改了方向不需要复核：可以基于新方向重新生成
        cand = _write_candidate_sync(maker, gid, a, request_id="c")
        authored = "<p>作者改过的开头。</p>"
        _run(_write_chapter(maker, ch[0], authored))
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.code == "content_changed"
        assert _run(_chapter_html(maker, ch[0])) == authored
        # 候选仍在（pending），可放弃；放弃不改正文
        async def discard():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                return await C.discard_candidate(db, graph, cand["id"])
        out = _run(discard())
        assert out["status"] == "discarded" and _run(_chapter_html(maker, ch[0])) == authored

    def test_middle_insertion_goes_after_previous_written_scene(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json(), FakeResult("第二场亲笔。"), _reconcile_json(),
                            FakeResult("新分支正文。"), _reconcile_json()])
        a, b = _seed_two(maker, ch, gid)
        # 两场都写完
        for nid, rid in ((a, "a"), (b, "b")):
            cand = _write_candidate_sync(maker, gid, nid, request_id=rid)
            _apply_sync(maker, gid, cand["id"])
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count("<section") == 2
        # 从第一场分出候选方向并选定（中间插入）
        p, _ = _run(_changes_async(maker, gid, [_add_scene("新分支", ch[0], direction_state="proposed")]))
        c = [n for n in p["nodes"] if n["title"] == "新分支"][0]["id"]
        p, _ = _run(_changes_async(maker, gid, [{"op": "approve_next", "node_id": c, "from_node_id": a}]))
        assert p["path"] == [a, c, b]
        cand = _write_candidate_sync(maker, gid, c, request_id="c")
        assert cand["status"] == "pending", cand["error"]
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None, err and err.message
        html2 = _run(_chapter_html(maker, ch[0]))
        from backend.services.story_graph import scene_blocks as SB
        assert SB.scene_ids_in_order(html2) == [a, c, b]  # 不退化为末尾追加
        assert payload["candidate"]["status"] == "applied"

    def test_revise_written_and_pending(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json(), FakeResult("收紧后的稿子。"), _reconcile_json(),
                            FakeResult("放慢后的稿子，写得很细很细。"), _reconcile_json(), FakeResult("重写后的待处理稿。"), _reconcile_json()])
        a, b = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)
        _apply_sync(maker, gid, cand["id"])
        # tighten 已写场：替换该场范围，别的文字不动
        rev = _write_candidate_sync(maker, gid, a, mode="tighten", request_id="t")
        assert rev["status"] == "pending" and rev["structure_snapshot"]["apply_mode"] == "replace"
        payload, err = _apply_sync(maker, gid, rev["id"])
        assert err is None
        html = _run(_chapter_html(maker, ch[0]))
        assert "收紧后的稿子" in html and "雨落下来" not in html
        # 在待处理候选上再改：当前文字取候选；采纳按初次写落点
        w = _write_candidate_sync(maker, gid, b, request_id="w")
        assert w["status"] == "pending"
        rw = _write_candidate_sync(maker, gid, b, mode="rewrite", request_id="rw")
        assert rw["status"] == "pending" and rw["structure_snapshot"]["apply_mode"] == "write"
        payload, err = _apply_sync(maker, gid, rw["id"])
        assert err is None
        html = _run(_chapter_html(maker, ch[0]))
        assert "重写后的待处理稿" in html and "旧友没有说话" not in html.split("</section>")[-1]
        others = [c for c in payload["candidates"] if c["node_id"] == b and c["status"] == "pending"]
        assert others == []  # 同场其余 pending 作废

    def test_patch_author_edit_persists_without_touching_chapter(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json()])
        a, _b2 = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)
        before = _run(_chapter_html(maker, ch[0]))

        async def patch(body):
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                try:
                    return await C.patch_candidate(db, graph, cand["id"], body), None
                except G.GraphError as e:
                    return None, e
        out, err = _run(patch({"author_edited_html": "<p>作者改过的候选。</p>", "revision": 1}))
        assert err is None and out["author_edited_html"] == "<p>作者改过的候选。</p>" and out["revision"] == 2
        assert _run(_chapter_html(maker, ch[0])) == before
        _out, err = _run(patch({"author_edited_html": "<p>x</p>", "revision": 1}))
        assert err.code == "revision_conflict"
        _out, err = _run(patch({"author_edited_html": section(a, "x"), "revision": 2}))
        assert err.status_code == 422
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None and "作者改过的候选" in _run(_chapter_html(maker, ch[0]))
        _out, err = _run(patch({"author_edited_html": "<p>y</p>", "revision": 3}))
        assert err.code == "not_pending"


# ============================================================
# cancel / 中断
# ============================================================

class TestCancel:
    def test_cancel_drops_late_result(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        gate = asyncio.Event()
        calls = []

        async def slow(system_prompt, user_prompt, **kwargs):
            calls.append(user_prompt)
            await gate.wait()
            return FakeResult(GOOD_TEXT)
        monkeypatch.setattr(C, "call_llm_with_usage", slow)

        async def _fake_assemble(*a, **k):
            return _fake_ctx()
        monkeypatch.setattr(GC, "assemble_stitch_context", _fake_assemble)
        monkeypatch.setattr(C, "create_trace", lambda *a, **k: None)
        monkeypatch.setattr(C, "clear_trace", lambda: None)

        a, _b2 = _seed_two(maker, ch, gid)

        async def scenario():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                task = asyncio.ensure_future(C.create_candidate(db, graph, a, mode="write", request_id="slow"))
                # 等到模型调用已登记在飞（而不是固定 sleep：装配/快照查询耗时随机器负载浮动）
                for _ in range(200):
                    if C._TASKS:
                        break
                    await asyncio.sleep(0.01)
                cand_id = next(iter(C._TASKS))
                async with maker() as db2:
                    graph2 = await db2.get(m.StoryGraph, gid)
                    out = await C.cancel_candidate(db2, graph2, cand_id)
                assert out["status"] == "cancelled"
                gate.set()
                result = await task
                return out, result
        out, result = _run(scenario())
        assert result["status"] == "cancelled" and result["candidate_html"] is None
        assert "<section" not in _run(_chapter_html(maker, ch[0]))

    def test_mark_interrupted(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(GOOD_TEXT), _reconcile_json()])
        a, _b2 = _seed_two(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, a)

        async def force_generating():
            async with maker() as db:
                c = await db.get(m.StoryTextCandidate, cand["id"])
                c.status = "generating"
                await db.commit()
        _run(force_generating())
        n = _run(C.mark_interrupted_candidates(session_factory=maker))
        assert n == 1
        payload = _run(_payload(maker, gid))
        assert payload["candidates"][0]["status"] == "interrupted"
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err.code == "not_pending"


class TestNodeText:
    def test_node_text_reads_chapter_only(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        a, _b2 = _seed_two(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(a, "亲笔一场") + "<p>未归属</p>"))

        async def go(nid):
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                return await C.node_text(db, graph, nid)
        out = _run(go(a))
        assert out["status"] == "ok" and out["plain"] == "亲笔一场" and out["chars"] == 4
        out = _run(go(_b2))
        assert out["status"] == "missing" and out["unowned"][0]["preview"] == "未归属"
