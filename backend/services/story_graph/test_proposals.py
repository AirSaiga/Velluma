# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""下一步建议与场景层展开对拍（真实 SQLite，LLM 全 mock）。

对拍口径（设计 04 §4.1–4.2）：建议不写正式图、不改正文；只有念头时给彼此独立的
开篇第一场，已有正文才给下一步；没有念头且没有已写场景 409；出发场需复核 409；
只返回约定数量；未选建议不进任何持久化；场景层默认只返回
临时建议；重大转折标 major_turn；AI 建议失败有作者可执行的下一步（可见错误）。
"""
import asyncio
import json

import pytest

import backend.models as m
import backend.services.story_graph.graph_context as GC
import backend.services.story_graph.graph_service as G
import backend.services.story_graph.proposals as PR
import backend.services.story_graph.prompts as P
from backend.services.workflows.short_story.testkit import FakeResult

from .test_candidates import _fake_ctx, _seed_scene_with_beats
from .test_graph_service import _add_scene, _changes_async, _payload, _run, _write_chapter
from .testkit import section, seed_graph

NEXT = {
    "candidates": [
        {"title": "她原谅旧友", "summary": "关系暂时缓和，外部冲突仍在", "change": "主动权转向是否再次信任",
         "why": "承接雨里同行", "difference": "不揭真相", "participants": ["林尘", "旧友"]},
        {"title": "她隐瞒已经知道真相", "summary": "表面关系不变，暗中观察", "change": "积累揭示风险", "why": "密信未说破", "difference": "保留信息差"},
        {"title": "她当场质问", "summary": "冲突爆发", "change": "秘密提前进入明面", "why": "情绪到顶", "difference": "立即爆发"},
        {"title": "第四个不该出现的候选", "summary": "超出数量"},
    ]
}
EXPAND = {
    "beats": [
        {"kind": "plot", "title": "辨认暗号", "summary": "他看见了记号", "visual": {"location": "旧货摊", "visible_action": "手指停在记号上", "focus": "手指"}},
        {"kind": "reaction", "title": "没有声张", "summary": "心里起了疑", "visual": {"shot": "特写"}},
        "bad", {},
        {"kind": "weird", "title": "按推进兜底"},
    ],
    "major_turn": {"found": False, "description": ""},
}
EXPAND_MAJOR = {"beats": [{"kind": "plot", "title": "旧友被杀"}],
                "major_turn": {"found": True, "description": "旧友在这一场死亡——这是作品层重大转折"}}


def _patch(monkeypatch, responses):
    calls = []

    async def fake(system_prompt, user_prompt, **kwargs):
        calls.append({"system": system_prompt, "user": user_prompt, "kwargs": kwargs})
        item = responses.pop(0) if responses else FakeResult("")
        return item(system_prompt, user_prompt) if callable(item) else item
    monkeypatch.setattr(PR, "call_llm_with_usage", fake)

    async def _fa(*a, **k):
        return _fake_ctx()
    monkeypatch.setattr(GC, "assemble_stitch_context", _fa)
    monkeypatch.setattr(PR, "create_trace", lambda *a, **k: None)
    monkeypatch.setattr(PR, "clear_trace", lambda: None)
    return calls


def _next(maker, gid, **kw):
    async def go():
        async with maker() as db:
            graph = await db.get(m.StoryGraph, gid)
            return await PR.propose_next_scenes(db, graph, **kw)
    return _run(go())


def _expand(maker, gid, node_id, **kw):
    async def go():
        async with maker() as db:
            graph = await db.get(m.StoryGraph, gid)
            return await PR.propose_scene_expansion(db, graph, node_id=node_id, **kw)
    return _run(go())


class TestNormalize:
    def test_next_scenes_clamped_and_cleaned(self):
        out = P.normalize_next_scenes(NEXT, 3)
        assert [c["title"] for c in out] == ["她原谅旧友", "她隐瞒已经知道真相", "她当场质问"]
        assert out[0]["participants"] == [{"name": "林尘"}, {"name": "旧友"}]
        assert P.normalize_next_scenes("x", 3) == [] and P.normalize_next_scenes({"candidates": []}, 3) == []
        assert P.normalize_next_scenes({"candidates": ["只有摘要"]}, 3)[0]["title"] == "只有摘要"

    def test_expansion_cleaned(self):
        out = P.normalize_scene_expansion(EXPAND)
        assert [b["title"] for b in out["beats"]] == ["辨认暗号", "没有声张", "bad", "按推进兜底"]
        assert out["beats"][0]["visual"] == {"location": "旧货摊", "visible_action": "手指停在记号上", "focus": "手指"}
        assert "visual" not in out["beats"][1]  # shot 不是首版画面信息，不编造镜头参数
        assert out["beats"][3]["kind"] == "plot"
        assert out["major_turn"] == {"found": False, "description": ""}
        assert P.normalize_scene_expansion("x")["beats"] == []
        assert P.normalize_scene_expansion(EXPAND_MAJOR)["major_turn"]["found"] is True

    def test_reconcile_requires_evidence(self):
        text = "旧友没有说话。雨越下越大，伞面在抖。"
        out = P.normalize_reconcile({"summary": "s", "changes": [
            {"kind": "info", "label": "a", "detail": "d", "evidence": "旧友没有说话"},
            {"kind": "info", "label": "b", "detail": "d", "evidence": "不存在的证据"},
            {"kind": "nope", "label": "c", "detail": "d", "evidence": "雨越下越大，伞面在抖"},
        ]}, text)
        assert [c["label"] for c in out["changes"]] == ["a", "c"] and out["changes"][1]["kind"] == "event"
        assert P.normalize_reconcile(None, text)["status"] == "degraded"

    def test_scoped_reconcile_drops_future_omissions_but_keeps_real_additions(self):
        text = "陈默删掉引战回复。有人发了现场视频的截图。陈默突然公开了版主身份。"
        raw = {"summary": "s", "changes": [
            {"kind": "info", "label": "正文未出现系统弹出凶手身份这一关键信息",
             "detail": "核心信息在本步中完全没有出现，陈默尚未获得该提示。", "evidence": "陈默删掉引战回复"},
            {"kind": "event", "label": "正文未出现外卖群里的电梯视频",
             "detail": "该事件在本步中未发生，陈默没有接触该视频。", "evidence": "有人发了现场视频的截图"},
            {"kind": "object", "label": "陈默保存了一张疑似现场照片的截图",
             "detail": "方向只写整理帖子，未提及保存现场截图这一关键物件。", "evidence": "有人发了现场视频的截图"},
        ]}
        for scope in ("beat", "remaining"):
            out = P.normalize_reconcile(raw, text, scope=scope)
            # 详情里的「方向未提及」是在说明真实新增，不能误伤这条有效提示。
            assert [c["label"] for c in out["changes"]] == ["陈默保存了一张疑似现场照片的截图"]
        # 完整场不做这套逐步专用过滤，既有行为不变。
        assert len(P.normalize_reconcile(raw, text, scope="scene")["changes"]) == 3


class TestNextScenes:
    def test_opening_and_continuation_prompts_are_distinct(self):
        common = dict(premise="退休司机收到一张明天日期的旧车票", chapter_title="第一章", instruction="", count=3)
        system, user = P.build_next_scenes_prompt(**common, recent_path=[], tail_plain="", opening=True)
        assert "还没有确定怎样开篇" in system
        assert "每个候选都必须能独立作为故事正文的第一场" in user
        assert "不是先后连续的三场" in user
        assert "不要虚构已有开场" in user and "不要提前解决核心矛盾" in user
        assert "第一场发生什么" in user and "为什么适合作为开篇" in user
        assert "下一步" not in system + user

        system, user = P.build_next_scenes_prompt(
            **common,
            recent_path=[{"title": "雨夜回站", "summary": "司机认出旧车票", "change": "决定查清来历"}],
            tail_plain="他把车票翻到背面。",
            opening=False,
        )
        assert "接下来可能发生的几场戏" in system
        assert "真正不同的下一步方向" in user
        assert "他把车票翻到背面" in user and "为什么接得上" in user
        assert "每个候选都必须能独立作为故事正文的第一场" not in user

    def test_requires_written_scene(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("雨夜", ch[0], direction_state="approved")]))
        nid = p["nodes"][0]["id"]
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0], anchor_node_id=nid)
        assert ei.value.code == "no_text"
        # 没有念头也没有已写场景 → 409；有念头 → 从念头形成起始场景建议
        _run(_changes_async(maker, gid, [{"op": "set_premise", "premise": ""}]))
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0])
        assert ei.value.code == "no_written_scenes"
        assert calls == []

    def test_opening_from_premise(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [FakeResult(json.dumps(NEXT, ensure_ascii=False))])
        out = _next(maker, gid, chapter_id=ch[0])
        assert out["opening"] is True and out["anchor_node_id"] is None and len(out["candidates"]) == 3
        assert "雨夜，退休司机" in calls[0]["user"] and len(calls) == 1
        assert "真正不同的开篇方向" in calls[0]["user"] and "下一步" not in calls[0]["user"]

    def test_proposes_without_persisting(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [FakeResult(json.dumps(NEXT, ensure_ascii=False))])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("雨夜", ch[0], direction_state="approved")]))
        nid = p["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(nid, "林尘在雨里把伞偏向旧友。")))
        before_nodes = len(_run(_payload(maker, gid))["nodes"])
        out = _next(maker, gid, chapter_id=ch[0])
        assert out["scope"] == "next_scenes" and out["saved"] is False
        assert len(out["candidates"]) == 3 and out["anchor_node_id"] == nid and out["graph_revision"] == 2
        assert calls[0]["kwargs"]["model_type"] == "reasoning"
        assert "林尘在雨里把伞偏向旧友" in calls[0]["user"] and "雨夜" in calls[0]["user"]
        after = _run(_payload(maker, gid))
        assert len(after["nodes"]) == before_nodes and after["graph"]["revision"] == 2  # 不落图、不递增
        assert _run(_chapter_html(maker, ch[0])) == section(nid, "林尘在雨里把伞偏向旧友。")

    def test_anchor_must_be_written_and_not_needs_review(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("一", ch[0], direction_state="approved"),
                                               _add_scene("二", ch[0], direction_state="approved")]))
        a, b = [n["id"] for n in p["nodes"]]
        _run(_write_chapter(maker, ch[0], section(a, "第一场亲笔")))
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0], anchor_node_id=b)
        assert ei.value.code == "no_text"
        _run(_changes_async(maker, gid, [{"op": "update_node", "node_id": a, "fields": {"summary": "改向"}}]))
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0], anchor_node_id=a)
        assert ei.value.code == "needs_review"
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0], anchor_node_id="00000000-0000-4000-8000-000000000000")
        assert ei.value.status_code == 404

    def test_failure_is_visible(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult("不是 JSON")])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("一", ch[0], direction_state="approved")]))
        a = p["nodes"][0]["id"]
        _run(_write_chapter(maker, ch[0], section(a, "第一场亲笔")))
        with pytest.raises(G.GraphError) as ei:
            _next(maker, gid, chapter_id=ch[0])
        assert ei.value.status_code == 502 and "自己添加" in ei.value.message


class TestSceneExpansion:
    def test_expansion_temporary_and_major_turn_flag(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [FakeResult(json.dumps(EXPAND, ensure_ascii=False)),
                            FakeResult(json.dumps(EXPAND_MAJOR, ensure_ascii=False))])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("发现密信", ch[0], direction_state="approved")]))
        nid = p["nodes"][0]["id"]
        out = _expand(maker, gid, nid)
        assert out["scope"] == "scene_expansion" and out["saved"] is False
        assert len(out["beats"]) == 4 and out["major_turn"]["found"] is False
        assert len(_run(_payload(maker, gid))["nodes"]) == 1  # 默认不写 approved 正式图
        out = _expand(maker, gid, nid)
        assert out["major_turn"]["found"] is True and "死亡" in out["major_turn"]["description"]

    def test_expansion_with_progress_replans_only_remaining_steps(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        calls = _patch(monkeypatch, [FakeResult(json.dumps(EXPAND, ensure_ascii=False))])
        sid, beats = _seed_scene_with_beats(maker, ch, gid)
        _run(_write_chapter(maker, ch[0], section(sid, "已经亲笔写完的第一步正文。")))
        _run(_changes_async(maker, gid, [{"op": "accept_node", "node_id": beats[0]}]))
        before = _run(_payload(maker, gid))
        out = _expand(maker, gid, sid)
        assert out["remaining_only"] is True and out["completed_beat_ids"] == [beats[0]]
        user = calls[0]["user"]
        assert "只重新规划还没写的剩余步骤" in calls[0]["system"]
        assert "只给出尚未完成的剩余步骤" in user
        assert "已经亲笔写完的第一步正文" in user
        assert "已完成步骤" in user and "开场" in user
        after = _run(_payload(maker, gid))
        assert len(after["nodes"]) == len(before["nodes"])
        assert after["graph"]["revision"] == before["graph"]["revision"]
        assert _run(_chapter_html(maker, ch[0])) == section(sid, "已经亲笔写完的第一步正文。")

    def test_requires_approved_scene(self, monkeypatch):
        maker, _b, ch, gid = seed_graph()
        _patch(monkeypatch, [])
        p, _ = _run(_changes_async(maker, gid, [_add_scene("建议场", ch[0], direction_state="proposed")]))
        nid = p["nodes"][0]["id"]
        with pytest.raises(G.GraphError) as ei:
            _expand(maker, gid, nid)
        assert ei.value.code == "not_approved"


async def _chapter_html(maker, chapter_id):
    async with maker() as db:
        return (await db.get(m.Chapter, chapter_id)).content_text or ""
