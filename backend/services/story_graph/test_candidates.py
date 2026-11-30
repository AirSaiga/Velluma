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

from .test_graph_service import _add_scene, _changes_async, _node, _payload, _run, _write_chapter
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


# ============================================================
# 当前步 / 剩余步骤（设计 docs/design/story-canvas-scene-progression.md）
# ============================================================

STEP1 = "第一步：雨落下来，林尘把伞偏向旧友。"
STEP2 = "第二步：旧友忽然停住脚步。"
STEP3 = "第三步：两人走进亮着灯的站台。"
REVISED1 = "改写后的第一步：雨下大了，林尘没有撑伞。"


def _seed_scene_with_beats(maker, ch, gid, titles=("开场", "转折", "收束"), target_chars=None):
    extra = {"target_chars": target_chars} if target_chars else {}
    p, err = _run(_changes_async(maker, gid, [_add_scene("雨夜", ch[0], direction_state="approved", **extra)]))
    assert err is None, err and err.message
    sid = p["nodes"][0]["id"]
    ops = [{"op": "add_node", "node": {"kind": "beat", "parent_id": sid, "direction_state": "approved",
                                       "title": t, "summary": f"{t}的细节"}} for t in titles]
    p, err = _run(_changes_async(maker, gid, ops))
    assert err is None, err and err.message
    beats = [n["id"] for n in sorted([n for n in p["nodes"] if n["kind"] == "beat"],
                                     key=lambda n: (n.get("position") or 0, n["created_at"] or "", n["id"]))]
    return sid, beats


def _node_state(maker, node_id):
    return _run(_node(maker, node_id))


class TestStepScopes:
    def test_write_step_first_then_second_appends_exactly_once(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [
            FakeResult(STEP1), _reconcile_json(STEP1),
            FakeResult(STEP2), _reconcile_json(STEP2),
        ])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s1")
        assert cand["status"] == "pending", cand.get("error")
        snap = cand["structure_snapshot"]
        assert snap["writing_scope"] == "beat"
        assert snap["target_beat_ids"] == [beats[0]]
        assert snap["apply_mode"] == "append_step"
        assert snap["base_beat_revisions"] == {beats[0]: 1}
        # 生成期间 Chapter 零变化；单步 prompt 只给当前步细节、后续步只给标题边界
        assert "section" not in _run(_chapter_html(maker, ch[0]))
        user = calls[0]["user"]
        assert "第 1/3 步" in user and "开场" in user and "开场的细节" in user
        assert "转折" in user and "转折的细节" not in user and "收束" in user
        assert "后面的步骤" in user
        # 单步候选在飞时不能另起整场
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, sid, mode="write", request_id="w-blocked")
        assert ei.value.code == "active_candidate"
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count("<section") == 1 and STEP1 in html
        nodes = {n["id"]: n for n in payload["nodes"]}
        assert nodes[beats[0]]["content_state"] == "accepted"
        assert nodes[sid]["content_state"] == "draft"  # 采纳单步不自动认可整场
        # 第二步：已有正文作为「不要重复」输入；采纳只追加，保留第一步前缀
        calls.clear()
        cand2 = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s2")
        assert cand2["structure_snapshot"]["target_beat_ids"] == [beats[1]]
        assert "第 2/3 步" in calls[0]["user"]
        assert "这一场已经写下的正文" in calls[0]["user"] and STEP1 in calls[0]["user"]
        payload, err = _apply_sync(maker, gid, cand2["id"])
        assert err is None, err and err.message
        html2 = _run(_chapter_html(maker, ch[0]))
        assert html2.count(STEP1) == 1 and html2.count(STEP2) == 1
        assert html2.index(STEP1) < html2.index(STEP2)
        nodes = {n["id"]: n for n in payload["nodes"]}
        assert nodes[beats[1]]["content_state"] == "accepted" and nodes[sid]["content_state"] == "draft"

    def test_write_step_reconcile_filters_unwritten_future_steps(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [
            FakeResult(STEP1),
            _reconcile_json(STEP1, changes=[
                {"kind": "info", "label": "正文未出现后续步骤的错误答案",
                 "detail": "该信息在本步中尚未出现。", "evidence": "第一步：雨落下来"},
                {"kind": "info", "label": "林尘突然公开版主身份",
                 "detail": "方向里没有这一新增揭示。", "evidence": "林尘把伞偏向旧友"},
            ]),
        ])
        sid, _beats = _seed_scene_with_beats(maker, ch, gid)
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="scoped-rec")
        assert [c["label"] for c in cand["reconcile"]["changes"]] == ["林尘突然公开版主身份"]
        assert "不要要求尚未写的后续步骤已经完成" in calls[1]["user"]

    def test_write_remaining_appends_all_targets_and_keeps_prefix(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [
            FakeResult(STEP1), _reconcile_json(STEP1),
            FakeResult(STEP2 + "\n\n" + STEP3), _reconcile_json(),
        ])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        first = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s1")
        _apply_sync(maker, gid, first["id"])
        calls.clear()
        cand = _write_candidate_sync(maker, gid, sid, mode="write_remaining", request_id="rem")
        assert cand["status"] == "pending", cand.get("error")
        snap = cand["structure_snapshot"]
        assert snap["writing_scope"] == "remaining"
        assert snap["target_beat_ids"] == [beats[1], beats[2]]
        assert snap["apply_mode"] == "append_remaining"
        user = calls[0]["user"]
        assert "写完这一场剩下的步骤" in user and "转折" in user and "收束" in user
        assert "这一场已经写下的正文" in user and STEP1 in user
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count(STEP1) == 1 and html.count(STEP2) == 1 and html.count(STEP3) == 1
        nodes = {n["id"]: n for n in payload["nodes"]}
        assert all(nodes[b]["content_state"] == "accepted" for b in beats)
        assert nodes[sid]["content_state"] == "draft"
        assert payload["candidate"]["status"] == "applied"

    def test_scope_rejections(self, monkeypatch):
        # 没有步骤 → 不能写当前步（独立一本书，避免多场景路径歧义干扰）
        maker0, _b0, ch0, gid0 = seed_graph()
        _patch(monkeypatch, [])
        p, _ = _run(_changes_async(maker0, gid0, [_add_scene("无步骤", ch0[0], direction_state="approved")]))
        bare = p["nodes"][0]["id"]
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker0, gid0, bare, mode="write_step", request_id="no-beats")
        assert ei.value.code == "no_beats"

        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(STEP1), _reconcile_json(STEP1), FakeResult(STEP2), _reconcile_json(STEP2)])
        # 有步骤但没有已确认步骤 → 不能写剩余
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, sid, mode="write_remaining", request_id="no-accepted")
        assert ei.value.code == "no_accepted_step"
        # 单步候选待处理 → 不能再起剩余 / 整场
        pending = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="p1")
        for mode, rid in (("write_remaining", "p2"), ("write", "p3")):
            with pytest.raises(G.GraphError) as ei:
                _write_candidate_sync(maker, gid, sid, mode=mode, request_id=rid)
            assert ei.value.code == "active_candidate"
        _apply_sync(maker, gid, pending["id"])
        # 单步全部写完后不能继续写当前步；scene 仍是 draft
        for bid in (beats[1], beats[2]):
            done, err = _run(_changes_async(maker, gid, [
                {"op": "accept_node", "node_id": bid},
            ]))
            assert err is None, err and err.message
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="all")
        assert ei.value.code == "all_steps_done"
        # 认可整场后单步 / 剩余都不可用
        _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": sid}]))
        for mode, rid in (("write_step", "a1"), ("write_remaining", "a2")):
            with pytest.raises(G.GraphError) as ei:
                _write_candidate_sync(maker, gid, sid, mode=mode, request_id=rid)
            assert ei.value.code == "scene_accepted"

    def test_step_revision_inherits_scope_and_does_not_double_append(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [
            FakeResult(STEP1), _reconcile_json(STEP1),
            FakeResult(REVISED1), _reconcile_json(REVISED1),
        ])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        first = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s1")
        rev = _write_candidate_sync(maker, gid, sid, mode="rewrite", request_id="r1")
        snap = rev["structure_snapshot"]
        assert snap["writing_scope"] == "beat"
        assert snap["target_beat_ids"] == [beats[0]]
        assert snap["apply_mode"] == "append_step"
        assert snap["revision_kind"] == "rewrite"
        assert snap["revises_candidate_id"] == first["id"]
        # 修订对象是 pending 候选的有效稿（提示里带原候选文字）；仍写明真实步号
        assert STEP1 in calls[2]["user"]
        assert "第 1/3 步" in calls[2]["user"]
        payload, err = _apply_sync(maker, gid, rev["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count(REVISED1) == 1 and STEP1 not in html
        assert _node_state(maker, beats[0])["content_state"] == "accepted"
        old = [c for c in payload["candidates"] if c["id"] == first["id"]][0]
        assert old["status"] == "discarded"
        # 已采纳步骤没有稳定正文范围：不再提供整场替换式重写
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, sid, mode="rewrite", request_id="r2")
        assert ei.value.code == "beat_rewrite_unsupported"

    def test_second_step_revision_keeps_chapter_prefix_and_candidate_separate(self, monkeypatch):
        """修订第二步时：Chapter 前缀负责承接，pending 第二步才是修订对象。

        旧实现把二者压进同一个 current_text，导致已写第一步从 scoped prompt 消失，
        并把 pending 第二步误称为「本场当前正文」。这里锁住两种输入不可互相覆盖。
        """
        maker, _b, ch, gid = seed_graph()
        revised2 = "改写后的第二步：旧友没有回头，只把脚步放慢。"
        calls = _patch(monkeypatch, [
            FakeResult(STEP1), _reconcile_json(STEP1),
            FakeResult(STEP2), _reconcile_json(STEP2),
            FakeResult(revised2), _reconcile_json(revised2),
        ])
        sid, _beats = _seed_scene_with_beats(maker, ch, gid)
        first = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="prefix-s1")
        _apply_sync(maker, gid, first["id"])
        second = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="prefix-s2")
        assert second["status"] == "pending"
        revised = _write_candidate_sync(maker, gid, sid, mode="rewrite", request_id="prefix-r2")
        assert revised["status"] == "pending", revised.get("error")
        user = calls[4]["user"]
        assert "这一场已经写下的正文" in user and STEP1 in user
        assert "本次范围的当前草稿" in user and STEP2 in user
        assert "本场当前正文（" not in user
        assert "重新写本次列出的步骤草稿" in calls[4]["system"]
        payload, err = _apply_sync(maker, gid, revised["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count(STEP1) == 1 and html.count(revised2) == 1
        assert payload["candidate"]["structure_snapshot"]["writing_scope"] == "beat"

    def test_step_budget_is_shared_not_full_scene_default(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [FakeResult(STEP1), _reconcile_json(STEP1)])
        sid, _beats = _seed_scene_with_beats(maker, ch, gid, target_chars=300)
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="budget")
        # 整场 300 / 3 步 → max(300, 360)/3 = 120（不是整场 300 或默认 900）
        assert cand["structure_snapshot"]["target_chars"] == 120
        assert "约 120 字" in calls[0]["user"]
        assert "900" not in calls[0]["user"]

    def test_step_apply_fails_after_progress_or_beat_changed(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(STEP1), _reconcile_json(STEP1)])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "作者亲笔的第一段。")))
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s1")
        # 亲笔确认当前步 → 进度被推进，旧候选作废且正文不动
        out, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        assert err is None, err and err.message
        before = _run(_chapter_html(maker, ch[0]))
        _p, err = _apply_sync(maker, gid, cand["id"])
        assert err is not None and err.code in ("progress_changed", "graph_changed", "node_changed")
        assert _run(_chapter_html(maker, ch[0])) == before

        async def discard(cid):
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                return await C.discard_candidate(db, graph, cid)
        _run(discard(cand["id"]))
        # 目标步骤被普通编辑（未写步骤可改）后同样不可采纳
        _patch(monkeypatch, [FakeResult(STEP2), _reconcile_json(STEP2)])
        cand2 = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="s2")
        assert cand2["status"] == "pending"
        _run(_changes_async(maker, gid, [{"op": "update_node", "node_id": beats[1], "fields": {"title": "改名"}}]))
        _p, err = _apply_sync(maker, gid, cand2["id"])
        assert err is not None and err.code in ("beat_changed", "graph_changed", "node_changed")
        assert _run(_chapter_html(maker, ch[0])) == before

    def test_cancel_step_candidate_leaves_chapter_and_progress(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        gate = asyncio.Event()

        async def slow(system_prompt, user_prompt, **kwargs):
            await gate.wait()
            return FakeResult(STEP1)

        monkeypatch.setattr(C, "call_llm_with_usage", slow)

        async def _fake_assemble(*a, **k):
            return _fake_ctx()
        monkeypatch.setattr(GC, "assemble_stitch_context", _fake_assemble)
        monkeypatch.setattr(C, "create_trace", lambda *a, **k: None)
        monkeypatch.setattr(C, "clear_trace", lambda: None)
        sid, beats = _seed_scene_with_beats(maker, ch, gid)

        async def scenario():
            async with maker() as db:
                graph = await db.get(m.StoryGraph, gid)
                task = asyncio.ensure_future(C.create_candidate(db, graph, sid, mode="write_step",
                                                                request_id="slow-step"))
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
        assert "section" not in _run(_chapter_html(maker, ch[0]))
        assert _node_state(maker, beats[0])["content_state"] == "empty"


class TestBeatProgress:
    def test_accept_beat_requires_unique_nonempty_scene_and_no_skip(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        # 没有正文 → 阻断
        _p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        assert err is not None and err.code == "progress_untrusted"
        _run(_write_chapter(maker, ch[0], section(sid, "作者亲笔的整场正文。")))
        before = _run(_chapter_html(maker, ch[0]))
        # 跳步 → 409；正文不动
        _p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[2]}]))
        assert err is not None and err.code == "beat_out_of_order"
        assert _run(_chapter_html(maker, ch[0])) == before
        # 确认当前步 → accepted；scene 仍是 draft；正文一字不动
        p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        assert err is None, err and err.message
        assert _node_state(maker, beats[0])["content_state"] == "accepted"
        assert _node_state(maker, sid)["content_state"] == "draft"
        assert _run(_chapter_html(maker, ch[0])) == before
        # 重复确认 → 409
        _p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        assert err is not None and err.code == "already_accepted"

    def test_accepted_beat_cannot_be_edited_deleted_or_reordered(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "亲笔正文。")))
        _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        _p, err = _run(_changes_async(maker, gid, [{"op": "update_node", "node_id": beats[0], "fields": {"title": "改"}}]))
        assert err is not None and err.code == "accepted_beat_locked"
        _p, err = _run(_changes_async(maker, gid, [{"op": "remove_node", "node_id": beats[0]}]))
        assert err is not None and err.code == "accepted_beat_locked"
        _p, err = _run(_changes_async(maker, gid, [{"op": "set_direction", "node_id": beats[0],
                                                    "direction_state": "discarded"}]))
        assert err is not None and err.code == "accepted_beat_locked"
        # 未写步骤仍可改 / 移动 / 删除
        _p, err = _run(_changes_async(maker, gid, [
            {"op": "update_node", "node_id": beats[1], "fields": {"title": "未写步骤改名", "position": 5}},
        ]))
        assert err is None, err and err.message
        _p, err = _run(_changes_async(maker, gid, [{"op": "set_direction", "node_id": beats[2],
                                                    "direction_state": "discarded"}]))
        assert err is None, err and err.message
        # 重新拆步骤时已确认前缀原样保留（即使请求没带回它）
        _p, err = _run(_changes_async(maker, gid, [
            {"op": "add_node", "node": {"kind": "beat", "parent_id": sid, "direction_state": "approved",
                                        "title": "新步骤"}},
        ]))
        assert err is None, err and err.message
        p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[1]}]))
        assert err is None, err and err.message
        assert _node_state(maker, beats[1])["content_state"] == "accepted"

    def test_resplit_steps_keeps_accepted_prefix_and_writes_next(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "作者亲笔的整场开头。")))
        for bid in beats[:2]:
            _p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": bid}]))
            assert err is None, err and err.message
        # AI 重拆步骤：请求只带回剩余计划（没有已确认前缀）——前缀必须原样保留
        calls = _patch(monkeypatch, [FakeResult(STEP2), _reconcile_json(STEP2)])
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="resplit",
                                     beats=[{"title": "重拆后的下一步", "summary": "新的剩余步骤"}])
        assert cand["status"] == "pending", cand.get("error")
        target = cand["structure_snapshot"]["target_beat_ids"]
        assert len(target) == 1 and target[0] not in beats
        payload = _run(_payload(maker, gid))
        nodes = {n["id"]: n for n in payload["nodes"]}
        assert nodes[beats[0]]["content_state"] == "accepted"
        assert nodes[beats[1]]["content_state"] == "accepted"
        assert nodes[beats[0]]["position"] == 0 and nodes[beats[1]]["position"] == 1
        assert nodes[target[0]]["position"] == 2
        assert nodes[beats[2]]["direction_state"] == "discarded"
        assert "已经写过的步骤" in calls[0]["user"]
        payload, err = _apply_sync(maker, gid, cand["id"])
        assert err is None, err and err.message
        html = _run(_chapter_html(maker, ch[0]))
        assert html.count("作者亲笔的整场开头。") == 1 and html.count(STEP2) == 1
        assert nodes[beats[0]]["content_state"] == "accepted"

    def test_reset_beat_progress_only_when_text_lost(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "亲笔正文。")))
        _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        # 正文在 → 不许把 reset 当普通撤销
        _p, err = _run(_changes_async(maker, gid, [{"op": "reset_beat_progress", "node_id": sid}]))
        assert err is not None and err.code == "progress_trusted"
        # 作者清空正文 → 进度不可信；后续生成阻断
        _run(_write_chapter(maker, ch[0], ""))
        with pytest.raises(G.GraphError) as ei:
            _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="blocked")
        assert ei.value.code == "progress_untrusted"
        # 显式修复：approved 步骤回到 empty，正文不动
        p, err = _run(_changes_async(maker, gid, [{"op": "reset_beat_progress", "node_id": sid}]))
        assert err is None, err and err.message
        assert _node_state(maker, beats[0])["content_state"] == "empty"
        assert _run(_chapter_html(maker, ch[0])) == ""
        # 修复后可以重新按步骤推进：首次单步采纳重新建出场景块
        _patch(monkeypatch, [FakeResult(STEP1), _reconcile_json(STEP1)])
        fixed = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="after-reset")
        assert fixed["status"] == "pending", fixed.get("error")
        payload, err = _apply_sync(maker, gid, fixed["id"])
        assert err is None, err and err.message
        assert STEP1 in _run(_chapter_html(maker, ch[0]))
        assert _node_state(maker, beats[0])["content_state"] == "accepted"

    def test_acknowledge_direction_change_returns_partial_scene_to_draft(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "亲笔写完的第一步。")))
        _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        _run(_changes_async(maker, gid, [
            {"op": "update_node", "node_id": sid, "fields": {"summary": "调整后的全场总括"}},
        ]))
        assert _node_state(maker, sid)["content_state"] == "needs_review"
        payload, err = _run(_changes_async(maker, gid, [{"op": "acknowledge_review", "node_id": sid}]))
        assert err is None, err and err.message
        assert _node_state(maker, sid)["content_state"] == "draft"
        assert _node_state(maker, sid)["needs_review_reason"] is None
        assert "section" in _run(_chapter_html(maker, ch[0]))
        # 按新方向继续后仍可写第二个剩余步骤，不被 scene_accepted 封死。
        _patch(monkeypatch, [FakeResult(STEP2), _reconcile_json(STEP2)])
        cand = _write_candidate_sync(maker, gid, sid, mode="write_step", request_id="after-direction-change")
        assert cand["status"] == "pending", cand.get("error")
        assert cand["structure_snapshot"]["target_beat_ids"] == [beats[1]]

    def test_scene_accept_keeps_step_plan_without_fake_progress(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "作者通读后认可。")))
        p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": sid}]))
        assert err is None, err and err.message
        assert _node_state(maker, sid)["content_state"] == "accepted"
        # 直接认可整场不伪造逐步进度：步骤仍是 empty
        for bid in beats:
            assert _node_state(maker, bid)["content_state"] == "empty"
            assert _node_state(maker, bid)["direction_state"] == "approved"
        _p, err = _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        assert err is not None and err.code == "scene_accepted"
