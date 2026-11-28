# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇后台 runner 对拍（真实 SQLite 临时库，LLM 全 mock，零真实调用）。

对拍口径：逐场检查点/接缝转义、每场事务与跳过（恢复不重复追加）、
hash 防覆盖（作者改稿绝不吞）、取消语义、重试有限、审计终态。
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import backend.models as m
from backend.services.workflows.short_story import runner as R
from backend.services.workflows.short_story import state as S

from .testkit import FakeResult, cn_text, make_plan, make_stack, seed_book_chapter

# 每场正文长度（中文），保证全篇达成率落在审计带宽内不误报 length warning
SCENE_TEXT_LEN = 2600


def _fake_ctx():
    return SimpleNamespace(
        kg=None, proper_nouns=[], mode="stitch", scene_hint="",
        memory_echoes=[], style_positive="", author_samples=[], sample_ids=[],
        bundle=SimpleNamespace(canon_context="", character_secrets=[],
                               spatial_brief="", texture_contracts=None),
    )


def _scripted_llm(scene_texts, *, audit=None, fail_first=0):
    """按 prompt 特征分发的 LLM 桩。fail_first=前 N 次场景调用返回截断。"""
    calls = {"scene": 0, "state": 0, "audit": 0}

    async def fake(system_prompt, user_prompt, **kwargs):
        if "场记" in system_prompt:
            calls["state"] += 1
            return FakeResult(json.dumps(
                {"summary": f"第{calls['state']}场摘要", "facts": ["钥匙在手"]},
                ensure_ascii=False))
        if "审稿编辑" in system_prompt:
            calls["audit"] += 1
            return FakeResult(json.dumps(
                audit or {"verdict": "pass", "findings": []}, ensure_ascii=False))
        calls["scene"] += 1
        idx = calls["scene"] - 1
        if idx < fail_first:
            return FakeResult("", finish_reason="length")
        return FakeResult(scene_texts[min(idx, len(scene_texts) - 1)])

    return fake, calls


def _patch_env(monkeypatch, maker, fake_llm):
    monkeypatch.setattr(R, "AsyncSessionLocal", maker)
    monkeypatch.setattr(R, "call_llm_with_usage", fake_llm)
    monkeypatch.setattr(R, "create_trace", lambda *a, **k: None)
    async def _no_flush(recorder, db=None):
        return None
    monkeypatch.setattr(R, "flush_recorder", _no_flush)
    import backend.services.context.stitch_context as sc
    async def _fake_assemble(*a, **k):
        return _fake_ctx()
    monkeypatch.setattr(sc, "assemble_stitch_context", _fake_assemble)


async def _make_run(maker, plan=None, status=S.STATUS_WRITING):
    async with maker() as db:
        book, chapter = await seed_book_chapter(db)
        run = m.ShortStoryRun(
            book_id=book.id, chapter_id=chapter.id, status=status,
            target_chars=6000,
            brief={"premise": "p", "target_chars": 6000},
            story_contract={"premise": "p", "title": "t"},
            plan=plan or make_plan(),
            style_snapshot={"personalized": False, "style_positive": "",
                            "samples": [], "sample_ids": [],
                            "negative_patterns": [],
                            "texture_contract_body": ""},
            story_state=S.new_story_state(),
        )
        db.add(run)
        await db.commit()
        return str(run.id), str(chapter.id), str(book.id)


class TestRunnerHappyPath:
    def test_two_scenes_complete_with_checkpoints(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _book = await _make_run(maker)
            texts = [cn_text("一场。", SCENE_TEXT_LEN), cn_text("二场。", SCENE_TEXT_LEN)]
            fake, calls = _scripted_llm(texts)
            _patch_env(monkeypatch, maker, fake)
            await R.run_short_story(run_id)
            return run_id, chapter_id, calls

        run_id, chapter_id, calls = asyncio.run(scenario())
        assert calls["scene"] == 2 and calls["audit"] == 1

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                chapter = await db.get(m.Chapter, chapter_id)
                return run, chapter

        run, chapter = asyncio.run(verify())
        # 终态：审计 pass 且字数带内（6000±20%）→ completed
        assert run.status in (S.STATUS_COMPLETED, S.STATUS_COMPLETED_WARNINGS)
        assert run.report and run.report["metrics"]["scenes_done"] == 2
        assert run.current_scene == 2
        # 正文：两场都在、escaped HTML、顺序正确
        content = chapter.content_text
        assert content.count("<p>") >= 2
        assert content.index("一场") < content.index("二场")
        # 检查点链完整
        state = S.ensure_story_state(run.story_state)
        assert state["checkpoint"]["scene_index"] == 2
        assert state["checkpoint"]["content_hash"] == S.content_hash(content)
        assert state["generated_chars"] == S.count_chars(content)
        assert state["scenes"]["scene_1"]["status"] == "done"
        # 偏移：每场 [html_start, html_end) 精确切出该场 HTML，首尾相接覆盖全文
        s1, s2 = state["scenes"]["scene_1"], state["scenes"]["scene_2"]
        assert content[s1["html_start"]:s1["html_end"]] == S.scene_text_to_html(
            cn_text("一场。", SCENE_TEXT_LEN))
        assert content[s2["html_start"]:s2["html_end"]] == S.scene_text_to_html(
            cn_text("二场。", SCENE_TEXT_LEN))
        assert s1["html_start"] == 0 and s2["html_end"] == len(content)
        assert s1["html_end"] < s2["html_start"]
        assert S.read_scene_html(content, s1) == S.scene_text_to_html(cn_text("一场。", SCENE_TEXT_LEN))

    def test_retry_then_success_records_attempts(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _ = await _make_run(maker)
            texts = [cn_text("甲", SCENE_TEXT_LEN), cn_text("乙", SCENE_TEXT_LEN)]
            fake, calls = _scripted_llm(texts, fail_first=1)
            _patch_env(monkeypatch, maker, fake)
            await R.run_short_story(run_id)
            return run_id, calls

        run_id, calls = asyncio.run(scenario())
        assert calls["scene"] == 3  # 1 截断 + 2 成功

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                return run

        run = asyncio.run(verify())
        assert run.story_state["scenes"]["scene_1"]["attempts"] == 2


class TestRunnerFailures:
    def test_all_attempts_fail_marks_failed_no_append(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _ = await _make_run(maker)
            fake, _calls = _scripted_llm(["x"], fail_first=99)
            _patch_env(monkeypatch, maker, fake)
            await R.run_short_story(run_id)
            return run_id, chapter_id

        run_id, chapter_id = asyncio.run(scenario())

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                chapter = await db.get(m.Chapter, chapter_id)
                return run, chapter

        run, chapter = asyncio.run(verify())
        assert run.status == S.STATUS_FAILED
        assert "连续" in (run.error or "")
        assert not (chapter.content_text or "")  # 正文零污染
        assert run.story_state["scenes"]["scene_1"]["status"] == "failed"

    def test_cancel_requested_keeps_draft(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _ = await _make_run(maker)
            texts = [cn_text("一场。", SCENE_TEXT_LEN)]
            fake, calls = _scripted_llm(texts)

            async def one_scene_then_cancel():
                # 第一场完成后把 run 置 cancel_requested（模拟作者取消）
                async with maker() as db:
                    r = await db.get(m.ShortStoryRun, run_id)
                    r.cancel_requested = True
                    await db.commit()
            real_fake = fake

            async def wrapper(system_prompt, user_prompt, **kwargs):
                result = await real_fake(system_prompt, user_prompt, **kwargs)
                if "场记" in system_prompt:
                    await one_scene_then_cancel()
                return result
            _patch_env(monkeypatch, maker, wrapper)
            await R.run_short_story(run_id)
            return run_id, chapter_id

        run_id, chapter_id = asyncio.run(scenario())

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                chapter = await db.get(m.Chapter, chapter_id)
                return run, chapter

        run, chapter = asyncio.run(verify())
        assert run.status == S.STATUS_CANCELLED
        assert "一场" in (chapter.content_text or "")  # 已有稿保留

    def test_author_edit_mid_run_never_overwritten(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _ = await _make_run(maker)
            texts = [cn_text("一场。", SCENE_TEXT_LEN), cn_text("二场。", SCENE_TEXT_LEN)]
            fake, _calls = _scripted_llm(texts)
            gate = {"n": 0}

            async def wrapper(system_prompt, user_prompt, **kwargs):
                # 第一场摘要完成后（即第一段已落库）作者插手改正文
                if "场记" in system_prompt:
                    gate["n"] += 1
                    if gate["n"] == 1:
                        result = await fake(system_prompt, user_prompt, **kwargs)
                        async with maker() as db:
                            ch = await db.get(m.Chapter, chapter_id)
                            ch.content_text = (ch.content_text or "") + "<p>作者亲笔加的</p>"
                            await db.commit()
                        return result
                return await fake(system_prompt, user_prompt, **kwargs)
            _patch_env(monkeypatch, maker, wrapper)
            await R.run_short_story(run_id)
            return run_id, chapter_id

        run_id, chapter_id = asyncio.run(scenario())

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                chapter = await db.get(m.Chapter, chapter_id)
                return run, chapter

        run, chapter = asyncio.run(verify())
        assert run.status == S.STATUS_FAILED
        assert "检查点不一致" in (run.error or "")
        content = chapter.content_text or ""
        assert "作者亲笔加的" in content   # 作者稿保留
        assert "二场" not in content      # 第二场绝没写进去

    def test_resume_skips_done_scene_no_duplicate_append(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, chapter_id, _ = await _make_run(maker)
            texts = [cn_text("一场。", SCENE_TEXT_LEN), cn_text("二场。", SCENE_TEXT_LEN)]
            fake, _c = _scripted_llm(texts)
            _patch_env(monkeypatch, maker, fake)
            await R.run_short_story(run_id)
            # 完成后人为破坏成 failed 中途态：删掉第二场（模拟一场失败）
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                run.status = S.STATUS_FAILED
                state = S.ensure_story_state(run.story_state)
                state["scenes"].pop("scene_2")
                state["checkpoint"]["scene_index"] = 1
                run.story_state = state
                ch = await db.get(m.Chapter, chapter_id)
                # 只保留第一场内容，hash 对齐检查点
                first_only = ch.content_text.split("\n")[0]
                ch.content_text = first_only
                state["checkpoint"]["content_hash"] = S.content_hash(first_only)
                state["generated_chars"] = S.count_chars(first_only)
                state["scene_summaries"] = state["scene_summaries"][:1]
                run.story_state = state
                await db.commit()
            # 恢复：重新置 writing（resume_run 语义），scene_1 已 done 应跳过
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                run.status = S.STATUS_WRITING
                run.cancel_requested = False
                await db.commit()
            # 恢复：重新跑，scene_1 已 done 应跳过，只写 scene_2
            fake2, calls2 = _scripted_llm([cn_text("二场。", SCENE_TEXT_LEN)])
            _patch_env(monkeypatch, maker, fake2)
            await R.run_short_story(run_id)
            return run_id, chapter_id, calls2

        run_id, chapter_id, calls2 = asyncio.run(scenario())
        assert calls2["scene"] == 1  # 只生成了第二场

        async def verify():
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                chapter = await db.get(m.Chapter, chapter_id)
                return run, chapter

        run, chapter = asyncio.run(verify())
        content = chapter.content_text
        assert content.count("一场") == 1  # 无重复追加
        assert "二场" in content
        assert run.current_scene == 2
        # 恢复后两场偏移仍各自精确切出本场（scene_1 跳过保留原偏移，scene_2 重新落）
        st = S.ensure_story_state(run.story_state)
        for sid, tag in (("scene_1", "一场。"), ("scene_2", "二场。")):
            seg = S.read_scene_html(content, st["scenes"][sid])
            assert seg == S.scene_text_to_html(cn_text(tag, SCENE_TEXT_LEN))


class TestLifespanHooks:
    def test_mark_interrupted_runs(self, monkeypatch):
        engine, maker = make_stack()

        async def scenario():
            run_id, _, _ = await _make_run(maker, status=S.STATUS_WRITING)
            monkeypatch.setattr(R, "AsyncSessionLocal", maker)
            n = await R.mark_interrupted_runs()
            async with maker() as db:
                run = await db.get(m.ShortStoryRun, run_id)
                return n, run.status

        n, status = asyncio.run(scenario())
        assert n == 1
        assert status == S.STATUS_INTERRUPTED


class TestAuditDeterminism:
    def test_prohibited_severity_split(self):
        snapshot = {
            "negative_patterns": [
                {"pattern": "眼底闪过", "is_regex": False, "severity": "warning"},
                {"pattern": "梦境收尾", "is_regex": False, "severity": "hard"},
            ],
        }
        text = "他眼底闪过一丝迟疑。这竟是一场梦境收尾。"
        results = []
        for severity, pattern, regex in R._banned_patterns(snapshot):
            for mm in regex.finditer(text):
                results.append((severity, mm.group(0)))
        severities = {p: s for s, p in results}
        assert severities["眼底闪过"] == "warning"
        assert severities["梦境收尾"] == "blocker"

    def test_texture_enforcement_regex_respected(self):
        snapshot = {"negative_patterns": []}
        text = "震动顺着刀柄传进掌心。"
        hits = []
        for severity, pattern, regex in R._banned_patterns(snapshot):
            for mm in regex.finditer(text):
                hits.append(mm.group(0))
        assert "震动顺着刀柄传进掌心" in hits
        # 字面项（如「掌心发热」）带正则元字符也不误编译
        text2 = "他掌心发热"
        hits2 = [mm.group(0) for _s, _p, regex in R._banned_patterns(snapshot)
                 for mm in regex.finditer(text2)]
        assert "掌心发热" in hits2
