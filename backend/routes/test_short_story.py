# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇 API 契约冒烟（真实 SQLite 临时库，LLM mock，直调路由函数）。

对拍口径：latest 空 {run:null}、create 归属/brief 校验、prepare→contract→
audition→start 主链、未试写禁 start、改方案后旧试写禁 start（fingerprint
一致性闸）、cancel/resume 状态机、hash 防覆盖 409。
"""
import asyncio
import json
import uuid
from unittest.mock import patch

import pytest
from fastapi import HTTPException

import backend.models as m
import backend.routes.short_story as rt
import backend.services.workflows.short_story.runner as R
import backend.services.workflows.short_story.service as svc
import backend.services.workflows.short_story.state as S

from backend.services.workflows.short_story.testkit import (
    FakeResult, make_plan, make_stack, seed_book_chapter,
)

PREPARE_JSON = json.dumps({
    "story_contract": {
        "title": "灯塔", "premise": "守塔人与雾", "pov": "第三",
        "characters": [{"name": "明姐", "role": "守塔人"}],
        "ending": "灯亮到天明", "questions": ["要圆还是要憾？"],
    },
    "plan": {"scenes": [
        {"title": "雾来", "goal": "登场", "beats": ["抵塔"], "budget_chars": 3000},
        {"title": "灯亮", "goal": "收束", "beats": ["点灯"], "budget_chars": 3000},
    ]},
    "questions": ["要圆还是要憾？"],
}, ensure_ascii=False)

AUDITION_TEXT = "海雾漫上石阶，明姐把手在裤腿上蹭了蹭，侧耳听机器转动。" * 12  # ~320字


def _patch_llm(monkeypatch, prepare=None, audition=None):
    async def fake(system_prompt, user_prompt, **kwargs):
        if "结构编辑" in system_prompt:
            return FakeResult(prepare if prepare is not None else PREPARE_JSON)
        if "代笔" in system_prompt:
            return FakeResult(audition if audition is not None else AUDITION_TEXT)
        return FakeResult("{}")
    monkeypatch.setattr(svc, "call_llm_with_usage", fake)
    monkeypatch.setattr(svc, "bind_trace", lambda run: None)
    monkeypatch.setattr(svc, "unbind_trace", lambda: None)
    started = []
    def fake_start(run_id):
        started.append(run_id)
        return None
    monkeypatch.setattr(R, "start_background_run", fake_start)
    return started


async def _make_book_chapter(maker):
    async with maker() as db:
        return await seed_book_chapter(db)


def _brief_body(chapter_id, **over):
    body = {"chapter_id": str(chapter_id),
            "brief": {"premise": "守塔人与雾", "target_chars": 6000}}
    body["brief"].update(over)
    return rt.CreateRunRequest(**body)


class TestCreateAndLatest:
    def test_latest_empty_returns_null_run(self):
        engine, maker = make_stack()

        async def scenario():
            async with maker() as db:
                book, _ = await _make_book_chapter(maker)
                return await rt.latest_run(str(book.id), db=db)

        resp = asyncio.run(scenario())
        assert resp == {"run": None}

    def test_create_run_detail_contract(self):
        engine, maker = make_stack()

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                return await rt.create_run(
                    str(book.id), _brief_body(chapter.id), db=db), chapter

        detail, chapter = asyncio.run(scenario())
        for key in ("id", "book_id", "chapter_id", "status", "target_chars",
                    "brief", "story_contract", "plan", "style_snapshot", "audition",
                    "story_state", "current_scene", "total_scenes", "generated_chars",
                    "content_text", "report", "error", "created_at", "updated_at"):
            assert key in detail, key
        assert detail["status"] == S.STATUS_CREATED
        assert detail["target_chars"] == 6000
        assert detail["total_scenes"] == 0
        # 快照计数字段（前端展示面）
        snap = detail["style_snapshot"]
        assert snap["personalized"] is False
        assert snap["sample_count"] == 0 and snap["card_present"] is False
        assert isinstance(snap["negative_count"], int)

    def test_create_rejects_foreign_chapter_and_bad_brief(self):
        engine, maker = make_stack()

        async def scenario():
            async with maker() as db:
                book, _chapter = await _make_book_chapter(maker)
                other_book = m.Book(title="别书")
                db.add(other_book)
                await db.flush()
                ch2 = m.Chapter(book_id=other_book.id, chapter_number=1, chapter_name="x")
                db.add(ch2)
                await db.commit()
                return book, ch2

        book, foreign_chapter = asyncio.run(scenario())

        async def run_create(book_id, body):
            async with make_stack()[1] as db:
                pass  # 复用下方独立栈
        # 归属校验：foreign chapter → 404
        engine2, maker2 = make_stack()

        async def s2():
            async with maker2() as db:
                b, ch = await _make_book_chapter(maker2)
                ob = m.Book(title="别书")
                db.add(ob)
                await db.flush()
                fc = m.Chapter(book_id=ob.id, chapter_number=1, chapter_name="x")
                db.add(fc)
                await db.commit()
                with pytest.raises(HTTPException) as ctx:
                    await rt.create_run(str(b.id), _brief_body(fc.id), db=db)
                assert ctx.value.status_code == 404
                # brief 越界 → 422
                with pytest.raises(HTTPException) as ctx2:
                    await rt.create_run(
                        str(b.id), _brief_body(ch.id, target_chars=100), db=db)
                assert ctx2.value.status_code == 422
                # 书不存在 → 404
                with pytest.raises(HTTPException) as ctx3:
                    await rt.create_run(str(uuid.uuid4()), _brief_body(ch.id), db=db)
                assert ctx3.value.status_code == 404

        asyncio.run(s2())


class TestPrepareContractAudition:
    def test_prepare_contract_audition_chain(self, monkeypatch):
        engine, maker = make_stack()
        started = _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                run = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                # prepare
                detail = await rt.prepare_run(run["id"], db=db)
                assert detail["status"] == S.STATUS_CONTRACT_REVIEW
                assert detail["total_scenes"] == 2
                budgets = [s["target_chars"] for s in detail["plan"]["scenes"]]
                assert sum(budgets) == 6000
                assert detail["story_contract"]["questions"]
                run_id = detail["id"]
                # contract（作者编辑透传）
                edited = dict(detail["story_contract"])
                edited["protagonist"] = {"name": "明姐", "want": "守塔"}
                detail = await rt.save_contract(
                    run_id, rt.ContractIn(
                        story_contract=edited, plan=detail["plan"]), db=db)
                assert detail["story_contract"]["protagonist"]["name"] == "明姐"
                # audition（正文不写 Chapter）
                detail = await rt.audition_run(
                    run_id, rt.AuditionRequest(scene_id="scene_1"), db=db)
                assert detail["status"] == S.STATUS_STYLE_REVIEW
                assert detail["audition"]["ok"] is True
                assert detail["audition"]["chars"] >= 200
                ch = await db.get(m.Chapter, chapter.id)
                assert not (ch.content_text or "")  # 试写绝不写章
                return detail, run_id, chapter

        detail, run_id, chapter = asyncio.run(scenario())
        assert started == []  # audition 不启动后台任务


class TestStartGuards:
    def _run_to_style_review(self, maker, db):
        async def _chain():
            book, chapter = await seed_book_chapter(db)
            d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
            d = await rt.prepare_run(d["id"], db=db)
            d = await rt.audition_run(
                d["id"], rt.AuditionRequest(scene_id="scene_1"), db=db)
            return d, chapter
        return _chain()

    def test_start_without_audition_rejected(self, monkeypatch):
        engine, maker = make_stack()
        _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                d = await rt.prepare_run(d["id"], db=db)
                # 未试写 → 409
                with pytest.raises(HTTPException) as ctx:
                    await rt.start_run(
                        d["id"], rt.StartRequest(style_approved=True), db=db)
                assert ctx.value.status_code == 409
                # 试写了但 style_approved=False → 422
                d = await rt.audition_run(
                    d["id"], rt.AuditionRequest(scene_id="scene_1"), db=db)
                with pytest.raises(HTTPException) as ctx2:
                    await rt.start_run(
                        d["id"], rt.StartRequest(style_approved=False), db=db)
                assert ctx2.value.status_code == 422

        asyncio.run(scenario())

    def test_start_with_changed_contract_rejected(self, monkeypatch):
        engine, maker = make_stack()
        started = _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                d, _chapter = await self._run_to_style_review(maker, db)
                # start 带修改过的 plan（预算改了）→ 409 方案已修改
                plan = json.loads(json.dumps(d["plan"]))
                plan["scenes"][0]["goal"] = "被作者改过的目标"
                with pytest.raises(HTTPException) as ctx:
                    await rt.start_run(
                        d["id"], rt.StartRequest(
                            style_approved=True, plan=plan), db=db)
                assert ctx.value.status_code == 409
                assert "重新试写" in ctx.value.detail
                # 原方案 start → writing + 后台任务启动
                detail = await rt.start_run(
                    d["id"], rt.StartRequest(style_approved=True), db=db)
                assert detail["status"] == S.STATUS_WRITING
                return detail

        asyncio.run(scenario())
        assert started  # start_background_run 被调用

    def test_failed_re_audition_with_new_plan_blocks_empty_start(self, monkeypatch):
        """start 空 payload 不能绕过：audition 保存了新方案但试写失败，
        旧 audition 的指纹已对不上当前 run 内方案。"""
        engine, maker = make_stack()
        started = _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                d, _chapter = await self._run_to_style_review(maker, db)
                # 再次 audition：带修改过的 plan，但 LLM 试写失败
                plan = json.loads(json.dumps(d["plan"]))
                plan["scenes"][0]["goal"] = "又一次修改"
                monkeypatch.setattr(svc, "call_llm_with_usage", fail_audition)
                with pytest.raises(HTTPException):
                    await rt.audition_run(
                        d["id"], rt.AuditionRequest(
                            scene_id="scene_1", plan=plan), db=db)
                # 空_PAYLOAD start 必须被指纹闸拦下
                with pytest.raises(HTTPException) as ctx:
                    await rt.start_run(
                        d["id"], rt.StartRequest(style_approved=True), db=db)
                assert ctx.value.status_code == 409
                assert "重新试写" in ctx.value.detail
                assert started == []  # 后台任务从未启动

        async def fail_audition(system_prompt, user_prompt, **kwargs):
            if "代笔" in system_prompt:
                return FakeResult("", finish_reason="length")
            return FakeResult("{}")

        asyncio.run(scenario())

    def test_save_contract_after_audition_invalidates_and_back_to_review(self, monkeypatch):
        engine, maker = make_stack()
        _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                d, _ch = await self._run_to_style_review(maker, db)
                contract = json.loads(json.dumps(d["story_contract"]))
                contract["ending"] = "改成灯灭的结局"
                plan = json.loads(json.dumps(d["plan"]))
                detail = await rt.save_contract(
                    d["id"], rt.ContractIn(story_contract=contract, plan=plan), db=db)
                return detail

        detail = asyncio.run(scenario())
        assert detail["status"] == S.STATUS_CONTRACT_REVIEW
        assert detail["audition"] is None  # 旧确认作废


class TestPlanContentCardsChain:
    """剧情地图内容卡经 prepare → 作者改卡 → 保存 的全链：卡片透传、beats 同步。"""

    CARDS_JSON = json.dumps({
        "story_contract": {"title": "灯塔", "premise": "守塔人与雾"},
        "plan": {"scenes": [
            {"title": "雾来", "goal": "登场", "beats": ["旧要点"],
             "content_cards": [
                 {"kind": "plot", "title": "明姐登塔", "participants": [{"name": "明姐", "action": "提灯上塔"}],
                  "preserve": ["灯是灭的"]},
                 {"kind": "atmosphere", "title": "雾漫石阶"},
             ], "budget_chars": 3000},
            {"title": "灯亮", "goal": "收束", "beats": ["点灯"], "budget_chars": 3000},
        ]},
        "questions": [],
    }, ensure_ascii=False)

    def test_prepare_passthrough_and_save_syncs_beats(self, monkeypatch):
        engine, maker = make_stack()
        _patch_llm(monkeypatch, prepare=self.CARDS_JSON)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                d = await rt.prepare_run(d["id"], db=db)
                s1, s2 = d["plan"]["scenes"]
                # prepare 透传卡片；beats 由卡片派生（LLM 自写的旧要点被取代）
                assert [c["kind"] for c in s1["content_cards"]] == ["plot", "atmosphere"]
                assert s1["content_cards"][0]["preserve"] == ["灯是灭的"]
                assert s1["beats"] == ["明姐登塔（明姐：提灯上塔）", "氛围·雾漫石阶"]
                # 旧式场（无卡）beats 原样、不注入卡片
                assert "content_cards" not in s2 and s2["beats"] == ["点灯"]
                # 作者在地图上改卡：删氛围卡、加一张过渡卡
                plan = json.loads(json.dumps(d["plan"]))
                plan["scenes"][0]["content_cards"] = [
                    plan["scenes"][0]["content_cards"][0],
                    {"kind": "transition", "title": "天亮", "summary": "转到守塔人视角"},
                ]
                d = await rt.save_contract(
                    d["id"], rt.ContractIn(story_contract=d["story_contract"], plan=plan), db=db)
                s1 = d["plan"]["scenes"][0]
                assert [c["kind"] for c in s1["content_cards"]] == ["plot", "transition"]
                assert s1["beats"] == ["明姐登塔（明姐：提灯上塔）", "过渡·天亮：转到守塔人视角"]
                # 试写后保存（同一载荷）指纹一致，start 不被「方案已修改」拦
                d = await rt.audition_run(d["id"], rt.AuditionRequest(scene_id="scene_1"), db=db)
                assert d["status"] == S.STATUS_STYLE_REVIEW
                return d

        d = asyncio.run(scenario())
        assert d["plan"]["scenes"][0]["content_cards"][0]["id"] == "card_01_01"

    def test_legacy_plan_round_trip_keeps_beats(self, monkeypatch):
        """旧式方案（只有 beats）经 contract 保存往返：卡片不凭空出现、beats 不变。"""
        engine, maker = make_stack()
        _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                d = await rt.prepare_run(d["id"], db=db)
                d = await rt.save_contract(
                    d["id"], rt.ContractIn(story_contract=d["story_contract"], plan=d["plan"]), db=db)
                return d

        d = asyncio.run(scenario())
        for s in d["plan"]["scenes"]:
            assert "content_cards" not in s
        assert d["plan"]["scenes"][0]["beats"] == ["抵塔"]


class TestCancelResumeAndHashGuard:
    def test_cancel_and_resume_state_machine(self, monkeypatch):
        engine, maker = make_stack()
        started = _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                # created → cancel → cancelled
                d = await rt.cancel_run(d["id"], db=db)
                assert d["status"] == S.STATUS_CANCELLED
                # cancelled 无计划 → resume 409
                with pytest.raises(HTTPException) as ctx:
                    await rt.resume_run(d["id"], db=db)
                assert ctx.value.status_code == 409

        asyncio.run(scenario())

    def test_start_refuses_author_modified_draft(self, monkeypatch):
        engine, maker = make_stack()
        _patch_llm(monkeypatch)

        async def scenario():
            async with maker() as db:
                book, chapter = await _make_book_chapter(maker)
                d = await rt.create_run(str(book.id), _brief_body(chapter.id), db=db)
                d = await rt.prepare_run(d["id"], db=db)
                d = await rt.audition_run(
                    d["id"], rt.AuditionRequest(scene_id="scene_1"), db=db)
                # 作者先在空章里写了字
                ch = await db.get(m.Chapter, chapter.id)
                ch.content_text = "<p>作者自己写的开头</p>"
                await db.commit()
                with pytest.raises(HTTPException) as ctx:
                    await rt.start_run(d["id"], rt.StartRequest(style_approved=True), db=db)
                assert ctx.value.status_code == 409

        asyncio.run(scenario())
