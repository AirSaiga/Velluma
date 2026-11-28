# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""局部修订候选服务对拍（真实 SQLite 临时库，LLM 全 mock，零真实调用）。

对拍口径（设计 docs/next-phase/19-story-map-workbench-mvp.md §7）：revise 只产
候选不写 Chapter、候选持久化、模式/归属/状态校验、坏产出 502 不留假候选；
apply 原子替换该场、只平移后续场偏移、generated_chars 按新全文重算、checkpoint
hash/摘要/报告同步、候选后作者改稿 409、重复采纳 409、别场先采纳同样 409；
discard 不改正文。
"""
import asyncio
import copy
from types import SimpleNamespace

import pytest

import backend.models as m
import backend.services.context.stitch_context as sc
from backend.services.workflows.short_story import revision as R
from backend.services.workflows.short_story import service as svc
from backend.services.workflows.short_story import state as S
from backend.services.workflows.short_story.service import ShortStoryError

from .testkit import FakeResult, make_plan, make_stack, seed_book_chapter

SNAPSHOT = {
    "personalized": False, "style_positive": "", "samples": [], "sample_ids": [],
    "negative_patterns": [], "texture_contract_body": "",
}
PRESERVE = ["密信内容", "林尘没有立即声张"]


def _patch(monkeypatch, candidate="", *, result=None):
    """LLM 桩（经被测模块命名空间 svc.call_llm_with_usage）+ 设定装配桩。"""
    calls = []

    async def fake(system_prompt, user_prompt, **kwargs):
        calls.append({"system": system_prompt, "user": user_prompt, "kwargs": kwargs})
        if result is not None:
            return result
        return FakeResult(candidate)

    monkeypatch.setattr(svc, "call_llm_with_usage", fake)
    monkeypatch.setattr(svc, "bind_trace", lambda run: None)
    monkeypatch.setattr(svc, "unbind_trace", lambda: None)

    async def _fake_assemble(*a, **k):
        return SimpleNamespace(
            kg=None, proper_nouns=[], mode="stitch", scene_hint="", memory_echoes=[],
            style_positive="", author_samples=[], sample_ids=[],
            bundle=SimpleNamespace(canon_context="", character_secrets=[],
                                   spatial_brief="", texture_contracts=None),
        )

    monkeypatch.setattr(sc, "assemble_stitch_context", _fake_assemble)
    return calls


async def _seed_completed(maker, *, status=S.STATUS_COMPLETED, with_offsets=True):
    """种一个三场已完稿的 run：正文 = 三场 HTML 顺序拼接，story_state 带检查点。"""
    async with maker() as db:
        book, chapter = await seed_book_chapter(db)
        plan = make_plan(n_scenes=3)
        plan["scenes"][1]["content_cards"] = [{
            "id": "card_02_01", "kind": "plot", "title": "密信", "preserve": PRESERVE,
        }]
        plan["scenes"][1]["beats"] = S.beats_from_cards(plan["scenes"][1]["content_cards"])
        texts = ("一场正文。", "二场正文，写得很长很长。", "三场正文。")
        content = ""
        state = S.new_story_state()
        for i, (scene, txt) in enumerate(zip(plan["scenes"], texts)):
            html = S.scene_text_to_html(txt)
            start, end = S.scene_html_range(content, html)
            prev = content
            content = S.append_scene_html(content, html)
            state = S.record_scene_done(
                state, scene["id"], sample_ids=[], attempts=1,
                # 与 runner 同口径：场字数 = 全文字数增量（含接缝换行）
                chars=S.count_chars(content) - S.count_chars(prev),
                summary=f"摘要{i + 1}",
                new_hash=S.content_hash(content), scene_index=i + 1,
                html_start=start if with_offsets else None,
                html_end=end if with_offsets else None,
            )
        chapter.content_text = content
        run = m.ShortStoryRun(
            book_id=book.id, chapter_id=chapter.id, status=status, target_chars=6000,
            brief={"premise": "p", "target_chars": 6000},
            story_contract={"premise": "p", "title": "灯塔"},
            plan=plan, style_snapshot=dict(SNAPSHOT), story_state=state,
            current_scene=3,
            report={"metrics": {"chars": S.count_chars(content), "scenes_done": 3},
                    "warnings": [], "llm_verdict": "pass"},
        )
        db.add(run)
        await db.commit()
        return str(run.id), str(chapter.id), content


async def _load(maker, run_id, chapter_id):
    async with maker() as db:
        run = await db.get(m.ShortStoryRun, run_id)
        chapter = await db.get(m.Chapter, chapter_id)
        return run, chapter


def _snapshot(maker, run_id, chapter_id):
    async def go():
        run, chapter = await _load(maker, run_id, chapter_id)
        return (chapter.content_text, copy.deepcopy(run.story_state), run.status,
                copy.deepcopy(run.report), run.current_scene)
    return asyncio.run(go())


async def _revise(maker, run_id, scene_id, mode, *, instruction=None):
    async with maker() as db:
        run = await db.get(m.ShortStoryRun, run_id)
        return await R.revise_scene(
            db, run, scene_id=scene_id, mode=mode, instruction=instruction)


async def _apply(maker, run_id, scene_id):
    async with maker() as db:
        run = await db.get(m.ShortStoryRun, run_id)
        return await R.apply_revision(db, run, scene_id=scene_id)


async def _discard(maker, run_id, scene_id):
    async with maker() as db:
        run = await db.get(m.ShortStoryRun, run_id)
        return await R.discard_revision(db, run, scene_id=scene_id)


class TestRevise:
    def test_tighten_stores_pending_and_never_touches_chapter(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, content = asyncio.run(_seed_completed(maker))
        before = _snapshot(maker, run_id, chapter_id)
        calls = _patch(monkeypatch, "二场改短。")

        run = asyncio.run(_revise(maker, run_id, "scene_2", "tighten", instruction="别重复解释"))

        after = _snapshot(maker, run_id, chapter_id)
        assert after[0] == content == before[0]              # 正文一字不动
        assert after[2] == S.STATUS_COMPLETED                 # 状态不动
        assert after[3] == before[3]                          # 报告不动
        state = S.ensure_story_state(run.story_state)
        rec = S.pending_revision(state, "scene_2")
        assert rec and rec["status"] == S.REVISION_PENDING
        assert rec["mode"] == "tighten" and rec["instruction"] == "别重复解释"
        assert rec["scene_index"] == 2
        assert rec["original_html"] == S.scene_text_to_html("二场正文，写得很长很长。")
        assert rec["candidate_html"] == S.scene_text_to_html("二场改短。")
        assert rec["candidate_text"] == "二场改短。"
        assert rec["base_content_hash"] == state["checkpoint"]["content_hash"] == S.content_hash(content)
        s2 = state["scenes"]["scene_2"]
        assert (rec["html_start"], rec["html_end"]) == (s2["html_start"], s2["html_end"])
        assert rec["chars_before"] > rec["chars_after"]
        # 候选生成没有动任何场记录 / 字数 / 检查点
        assert state["scenes"] == before[1]["scenes"]
        assert state["generated_chars"] == before[1]["generated_chars"]
        assert state["checkpoint"] == before[1]["checkpoint"]
        assert len(calls) == 1
        # prompt：冻结文风块在前（同一装配面）+ 任务块 + 原文 + 作者要求 + 保留点 + creative 槽
        call = calls[0]
        assert "局部修订" in call["system"] and "收紧" in call["user"]
        assert "二场正文，写得很长很长。" in call["user"]
        assert "别重复解释" in call["user"]
        for item in PRESERVE:
            assert item in call["user"]
        assert call["kwargs"]["model_type"] == "creative"

    def test_expand_prompt_and_regenerate_replaces_pending(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        calls = _patch(monkeypatch, "三场正文，展开成一个更长更长的时刻。")
        asyncio.run(_revise(maker, run_id, "scene_3", "expand"))
        assert "放慢" in calls[0]["user"] and "不新增剧情" in calls[0]["user"]
        # 重新生成：同场只留一条 pending（新的）
        _patch(monkeypatch, "三场另一个候选。")
        asyncio.run(_revise(maker, run_id, "scene_3", "expand", instruction="多写停顿"))
        run, _ = asyncio.run(_load(maker, run_id, chapter_id))
        state = S.ensure_story_state(run.story_state)
        pendings = [r for r in state["revisions"] if r["status"] == S.REVISION_PENDING]
        assert len(pendings) == 1 and pendings[0]["candidate_text"] == "三场另一个候选。"
        assert pendings[0]["mode"] == "expand" and pendings[0]["instruction"] == "多写停顿"

    def test_author_edit_after_completion_blocks_revise(self, monkeypatch):
        """完稿后作者手改过正文（与检查点不符）→ 409，不调模型、不留候选。"""
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        calls = _patch(monkeypatch, "候选。")

        async def author_edit():
            async with maker() as db:
                ch = await db.get(m.Chapter, chapter_id)
                ch.content_text = (ch.content_text or "") + "<p>作者亲笔</p>"
                await db.commit()
        asyncio.run(author_edit())

        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert ctx.value.status_code == 409 and "检查点" in ctx.value.message
        assert calls == []
        run, _ = asyncio.run(_load(maker, run_id, chapter_id))
        assert S.ensure_story_state(run.story_state)["revisions"] == []

    def test_legacy_run_without_offsets_409(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker, with_offsets=False))
        calls = _patch(monkeypatch, "候选。")
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert ctx.value.status_code == 409 and "原文定位" in ctx.value.message
        assert calls == []

    @pytest.mark.parametrize("label,candidate,result", [
        ("empty", "", None),
        ("truncated", "候选。", "length"),
        ("identical", "二场正文，写得很长很长。", None),
        ("tighten_longer", "二场正文，写得很长很长，而且变得更长更长了。", None),
    ])
    def test_bad_outputs_502_leave_no_candidate(self, monkeypatch, label, candidate, result):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, candidate,
               result=FakeResult(candidate, finish_reason=result) if result else None)
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert ctx.value.status_code == 502
        run, _ = asyncio.run(_load(maker, run_id, chapter_id))
        assert S.ensure_story_state(run.story_state)["revisions"] == []

    def test_status_scene_and_ownership_guards(self, monkeypatch):
        engine, maker = make_stack()
        calls = _patch(monkeypatch, "候选。")
        # 非 完稿 态 → 409
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker, status=S.STATUS_WRITING))
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert ctx.value.status_code == 409
        # completed_with_warnings 允许
        run_id, chapter_id, _ = asyncio.run(_seed_completed(
            maker, status=S.STATUS_COMPLETED_WARNINGS))
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert len(calls) == 1
        # 场不存在 → 404；非法 mode → 422
        with pytest.raises(ShortStoryError) as ctx2:
            asyncio.run(_revise(maker, run_id, "scene_99", "tighten"))
        assert ctx2.value.status_code == 404
        with pytest.raises(ShortStoryError) as ctx3:
            asyncio.run(_revise(maker, run_id, "scene_2", "rewrite"))
        assert ctx3.value.status_code == 422
        # 场未完成（state 里不是 done）→ 409
        async def break_scene():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                st = S.ensure_story_state(run.story_state)
                st["scenes"]["scene_3"] = {"status": "failed"}
                run.story_state = st
                await db.commit()
        asyncio.run(break_scene())
        with pytest.raises(ShortStoryError) as ctx4:
            asyncio.run(_revise(maker, run_id, "scene_3", "expand"))
        assert ctx4.value.status_code == 409
        assert len(calls) == 1

    def test_foreign_chapter_ownership_404(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "候选。")

        async def rebind_chapter_to_other_book():
            async with maker() as db:
                other = m.Book(title="别书")
                db.add(other)
                await db.flush()
                ch = await db.get(m.Chapter, chapter_id)
                ch.book_id = other.id     # run 指向的章不再属于 run 的书
                await db.commit()
        asyncio.run(rebind_chapter_to_other_book())
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        assert ctx.value.status_code == 404


class TestApply:
    def test_apply_replaces_scene_and_updates_bookkeeping(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, content = asyncio.run(_seed_completed(maker))
        before = _snapshot(maker, run_id, chapter_id)
        candidate = "二场改短。"
        _patch(monkeypatch, candidate)
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))

        run = asyncio.run(_apply(maker, run_id, "scene_2"))

        chapter, after_state = None, None
        run2, chapter = asyncio.run(_load(maker, run_id, chapter_id))
        new_content = chapter.content_text
        cand_html = S.scene_text_to_html(candidate)
        old_s2 = before[1]["scenes"]["scene_2"]
        assert new_content == content[:old_s2["html_start"]] + cand_html + content[old_s2["html_end"]:]
        st = S.ensure_story_state(run2.story_state)
        s1, s2, s3 = (st["scenes"][k] for k in ("scene_1", "scene_2", "scene_3"))
        assert s1 == before[1]["scenes"]["scene_1"]                       # 先前场不动
        assert s2["html_start"] == old_s2["html_start"]                   # 目标场起点不动
        assert s2["html_end"] == s2["html_start"] + len(cand_html)
        assert new_content[s2["html_start"]:s2["html_end"]] == cand_html
        assert s2["chars"] == S.count_chars(cand_html)
        assert s2["summary"].startswith("收紧后：二场改短")
        delta = len(cand_html) - (old_s2["html_end"] - old_s2["html_start"])
        assert delta < 0
        assert s3["html_start"] == before[1]["scenes"]["scene_3"]["html_start"] + delta  # 后续场平移
        assert s3["html_end"] == before[1]["scenes"]["scene_3"]["html_end"] + delta
        assert new_content[s3["html_start"]:s3["html_end"]] == S.scene_text_to_html("三场正文。")
        # 字数按新全文重算；检查点 hash 同步；current_scene 不动
        assert st["generated_chars"] == S.count_chars(new_content)
        assert st["checkpoint"]["content_hash"] == S.content_hash(new_content)
        assert st["checkpoint"]["scene_index"] == 3
        assert run2.current_scene == 3
        # 候选置 applied，不可重复采纳
        assert S.pending_revision(st, "scene_2") is None
        applied = [r for r in st["revisions"] if r["status"] == S.REVISION_APPLIED]
        assert len(applied) == 1 and applied[0]["new_content_hash"] == S.content_hash(new_content)
        # 报告标「局部修订未重检」，完稿「通过」降为带提醒完成
        assert run2.status == S.STATUS_COMPLETED_WARNINGS
        assert run2.report["local_revision"]["needs_recheck"] is True
        assert run2.report["metrics"]["chars"] == S.count_chars(new_content)
        flagged = [w for w in run2.report["warnings"] if w["category"] == "local_revision"]
        assert len(flagged) == 1 and "第 2 场" in flagged[0]["detail"]
        assert run2.report["llm_verdict"] == "pass"  # 旧结论保留但已标注
        assert st["local_revision"]["applied_scenes"] == ["第 2 场"]
        # 序列化看到的正文是新稿（会话内对象已刷新）
        assert run.story_state["generated_chars"] == S.count_chars(new_content)

    def test_repeat_apply_409_and_no_candidate_404(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        asyncio.run(_apply(maker, run_id, "scene_2"))
        content_after_first = _snapshot(maker, run_id, chapter_id)[0]
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_apply(maker, run_id, "scene_2"))
        assert ctx.value.status_code == 409 and "重复采纳" in ctx.value.message
        assert _snapshot(maker, run_id, chapter_id)[0] == content_after_first
        # 从未生成候选的场 → 404
        with pytest.raises(ShortStoryError) as ctx2:
            asyncio.run(_apply(maker, run_id, "scene_1"))
        assert ctx2.value.status_code == 404

    def test_author_edit_after_candidate_409_keeps_author_text(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))

        async def author_edit():
            async with maker() as db:
                ch = await db.get(m.Chapter, chapter_id)
                ch.content_text = (ch.content_text or "") + "<p>候选生成后作者亲笔</p>"
                await db.commit()
        asyncio.run(author_edit())
        edited = _snapshot(maker, run_id, chapter_id)

        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_apply(maker, run_id, "scene_2"))
        assert ctx.value.status_code == 409 and "拒绝覆盖" in ctx.value.message
        after = _snapshot(maker, run_id, chapter_id)
        assert after == edited                           # 正文/状态/报告/进度全部原样
        assert "二场改短" not in after[0]               # 候选没写进去
        assert S.pending_revision(after[1], "scene_2") is not None  # 候选仍 pending（可放弃后重生成）

    def test_other_scene_applied_first_invalidates_stale_candidate(self, monkeypatch):
        """两场各有候选，先采纳前一场：后一场候选的基线已过期 → 409 不覆盖。"""
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        _patch(monkeypatch, "三场改短。")
        asyncio.run(_revise(maker, run_id, "scene_3", "tighten"))
        asyncio.run(_apply(maker, run_id, "scene_2"))
        after_first = _snapshot(maker, run_id, chapter_id)[0]
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_apply(maker, run_id, "scene_3"))
        assert ctx.value.status_code == 409
        after = _snapshot(maker, run_id, chapter_id)
        assert after[0] == after_first and "三场改短" not in after[0]
        assert S.pending_revision(after[1], "scene_3") is not None

    def test_apply_keeps_completed_with_warnings(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(
            _seed_completed(maker, status=S.STATUS_COMPLETED_WARNINGS))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        run = asyncio.run(_apply(maker, run_id, "scene_2"))
        assert run.status == S.STATUS_COMPLETED_WARNINGS


class TestDiscard:
    def test_discard_drops_candidate_without_touching_anything(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        before = _snapshot(maker, run_id, chapter_id)

        run = asyncio.run(_discard(maker, run_id, "scene_2"))

        after = _snapshot(maker, run_id, chapter_id)
        assert after[0] == before[0]                    # 正文一字不动
        assert after[2] == before[2] and after[3] == before[3]
        assert after[1]["scenes"] == before[1]["scenes"]
        assert after[1]["checkpoint"] == before[1]["checkpoint"]
        assert after[1]["generated_chars"] == before[1]["generated_chars"]
        assert after[1]["revisions"] == []              # 候选已放弃
        # 再放弃 → 404（没有可放弃的候选）
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_discard(maker, run_id, "scene_2"))
        assert ctx.value.status_code == 404

    def test_discard_after_apply_has_nothing_pending(self, monkeypatch):
        engine, maker = make_stack()
        run_id, chapter_id, _ = asyncio.run(_seed_completed(maker))
        _patch(monkeypatch, "二场改短。")
        asyncio.run(_revise(maker, run_id, "scene_2", "tighten"))
        asyncio.run(_apply(maker, run_id, "scene_2"))
        applied_content = _snapshot(maker, run_id, chapter_id)[0]
        with pytest.raises(ShortStoryError) as ctx:
            asyncio.run(_discard(maker, run_id, "scene_2"))
        assert ctx.value.status_code == 404
        assert _snapshot(maker, run_id, chapter_id)[0] == applied_content
