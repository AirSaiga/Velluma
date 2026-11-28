# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""端到端流程测试（routes→service→validator→applier，LLM 全 mock）：
发言→提案→校验→预览→采纳（世界复合变更 / outline / style / expectation /
sample）；书隔离；并发 409+revalidate 复活；LLM 失败降级；reject。

运行：.venv/Scripts/python.exe -m pytest backend/services/setting_chat/test_service.py -v
"""
import asyncio
import json
import unittest
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

import backend.models as m
import backend.routes.setting_chat as routes
from backend.db_sqlite import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite
from backend.services.setting_chat import service as svc


def _stack(tmp_path):
    engine = build_sqlite_engine(tmp_path / "svc.db")
    maker = build_sqlite_sessionmaker(engine)
    asyncio.run(init_db_sqlite(engine, maker))
    return maker


async def _seed(db, *, title="灯塔与雾"):
    book = m.Book(title=title, genre="悬疑", reader_mirror={"expectations": []},
                  worldview_settings={"era": "架空"}, texture_contracts={})
    db.add(book)
    await db.flush()
    ch = m.Chapter(book_id=book.id, chapter_number=1, title="雾", outline_text="抵达",
                   narrative_time=10,
                   content_text="<p>雾从海面爬上来，像一件湿透的斗篷。</p>")
    db.add(ch)
    loc = m.WorldLocation(book_id=book.id, name="铁匠铺", kind="point",
                          coord_x=1.0, coord_y=2.0)
    db.add(loc)
    ent = m.WorldEntity(book_id=book.id, entity_type="character", name="明姐")
    db.add(ent)
    db.add(m.SystemCliche(pattern="眼底闪过一丝", language="zh", severity="warning"))
    await db.commit()
    return {"book": book, "ch": ch, "loc": loc, "ent": ent}


class MockLLM:
    """mock LLM：按脚本吐 envelope JSON（断言零真实付费调用）。"""

    def __init__(self, envelope_dict):
        self.text = json.dumps(envelope_dict, ensure_ascii=False)
        self.calls = 0

    async def __call__(self, system_prompt, user_prompt, schema_text):
        self.calls += 1
        return self.text


WORLD_ENVELOPE = {
    "reply": "给铁匠铺加了学徒小满（14 岁），并追加三年前迁居的历史事件。",
    "operations": [
        {"action": "create", "target": "world_entity", "key": "xm",
         "data": {"name": "小满", "entity_type": "character",
                  "props": {"age": 14}, "visibility": "private"},
         "summary": "新建角色·小满"},
        {"action": "append", "target": "world_event",
         "data": {"event_type": "move", "time": {"year": 2},
                  "participants": [{"ref_key": "xm"}], "location": "铁匠铺",
                  "title": "小满迁居"},
         "summary": "追加历史事件·迁居"},
        {"action": "create", "target": "canon_node",
         "data": {"label": "小满目击惨案", "type": "event",
                  "canon_text": "[private]她是目击者", "visibility": "private"},
         "summary": "新建真相·目击惨案"},
    ],
    "questions": ["需要给小满定分组吗？默认未分组。"],
}

STYLE_ENVELOPE = {
    "reply": "收编了你的原文，并把豁免清单加了一条。",
    "operations": [
        {"action": "intake", "target": "style_sample",
         "data": {"content": "雾从海面爬上来，像一件湿透的斗篷。"},
         "summary": "收编作者原文为样本"},
        {"action": "update", "target": "cliche_exemptions",
         "data": {"exemptions": ["眼底闪过一丝"]}, "summary": "豁免陈词条"},
        {"action": "update", "target": "book_meta",
         "data": {"genre": "悬疑·海岬"}, "summary": "改类型标签"},
    ],
    "questions": [],
}

OUTLINE_ENVELOPE = {
    "reply": "第 1 章的大纲与脉络已重排。",
    "operations": [
        {"action": "update", "target": "chapter_outline",
         "data": {"chapter": 1, "outline_text": "雾夜抵达，灯下初见",
                  "spine": {"intent": {"text": "建立氛围", "source": "outline"}}},
         "summary": "重排第 1 章大纲"},
    ],
    "questions": [],
}


def test_world_composite_full_loop(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv_out = await svc.create_conversation(db, book.id, "world")
            assert conv_out.status == "draft"
            mock = MockLLM(WORLD_ENVELOPE)
            row = await svc.get_conversation(db, conv_out.id)
            result = await svc.send_message(db, row, "给铁匠铺加一个学徒小满……", llm_call=mock)
            assert mock.calls == 1
            proposal = result["proposal"]
            assert proposal.valid is True
            assert len(proposal.operations) == 3
            assert proposal.operations[0]["summary"]  # 服务端兜底非空
            assert proposal.questions == ["需要给小满定分组吗？默认未分组。"]
            assert result["conversation"].status == "proposed"
            # 预览：字段级 diff + 世界状态影响（与 apply 同一 validator）
            prev = await svc.preview(db, await svc.get_conversation(db, row.id))
            assert len(prev.proposal.items) == 3
            kinds = {w.kind for w in prev.proposal.world_diff}
            assert "character_state" in kinds  # 小满迁居 → fold 状态
            # 采纳
            applied = await svc.apply(db, await svc.get_conversation(db, row.id),
                                      None, prev.base_revision)
            assert len(applied["applied"]) == 3
            assert applied["conversation"].status == "applied"
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            xm = next(e for e in entities if e.name == "小满")
            assert xm.visibility == "private"
            events = (await db.execute(select(m.WorldEvent))).scalars().all()
            assert events[0].payload["character_ids"] == [str(xm.id)]
            # 审计台账：author + assistant(proposal_id/questions) + system 摘要 + 采纳结果
            msgs = applied["conversation"].messages
            roles = [m0.role for m0 in msgs]
            assert roles == ["author", "assistant", "system", "system"]
            assert msgs[1].proposal_id is not None
            assert msgs[-1].content.startswith("已采纳 3/3 项操作")
    asyncio.run(run())


def test_unadopted_proposal_writes_nothing(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(
                db, (await svc.list_conversations(db, book.id))[0].id)
            await svc.send_message(db, row, "补一个学徒", llm_call=MockLLM(WORLD_ENVELOPE))
            n_entities = len((await db.execute(select(m.WorldEntity))).scalars().all())
            assert n_entities == 1  # 未采纳不写业务表
            rejected = await svc.reject(db, row)
            assert rejected.status == "rejected"
            assert n_entities == 1
            # proposed（从未采纳）→ 审计如实说「未写任何业务数据」
            assert rejected.messages[-1].content == "提案已整批拒绝（未写任何业务数据）"
    asyncio.run(run())


def test_stale_then_revalidate_revive(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(db, conv.id)
            await svc.send_message(db, row, "改一下明姐", llm_call=MockLLM({
                "reply": "改了", "operations": [
                    {"action": "update", "target": "world_entity", "ref": "明姐",
                     "data": {"intro": "守塔人"}, "summary": "补简介"}],
                "questions": []}))
            # 手编并发改数据 → base_revision 漂移
            seed["ent"].importance = 9
            await db.commit()
            with pytest.raises(HTTPException) as ctx:
                await svc.apply(db, await svc.get_conversation(db, conv.id),
                                None, row.base_revision)
            assert ctx.value.status_code == 409
            assert ctx.value.detail["code"] == "stale_proposal"
            refreshed = await svc.revalidate(db, await svc.get_conversation(db, conv.id))
            outcome = await svc.apply(db, await svc.get_conversation(db, conv.id),
                                      None, refreshed.base_revision)
            assert len(outcome["applied"]) == 1
    asyncio.run(run())


def test_style_domain_sample_and_exemptions(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "style")
            row = await svc.get_conversation(db, conv.id)
            msg = "把我这段收进样本库：雾从海面爬上来，像一件湿透的斗篷。再豁免「眼底闪过一丝」。"
            result = await svc.send_message(db, row, msg, llm_call=MockLLM(STYLE_ENVELOPE))
            assert result["proposal"].valid is True
            outcome = await svc.apply(db, await svc.get_conversation(db, conv.id),
                                      None, row.base_revision)
            await db.commit()
            samples = (await db.execute(select(m.AuthorSample))).scalars().all()
            assert len(samples) == 1
            assert samples[0].source == "manual"
            assert samples[0].scope == "book"
            assert "雾从海面" in samples[0].content
            book_row = await db.get(m.Book, book.id)
            assert book_row.style_cliche_exemptions == ["眼底闪过一丝"]
            assert book_row.genre == "悬疑·海岬"
    asyncio.run(run())


def test_sample_chapter_source_and_fabrication_rejected(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "style")
            row = await svc.get_conversation(db, conv.id)
            envelope = {
                "reply": "两件样本事宜",
                "operations": [
                    {"action": "intake", "target": "style_sample",
                     "data": {"chapter": 1, "start": 0, "length": 3},
                     "summary": "收第 1 章开头"},
                    {"action": "intake", "target": "style_sample",
                     "data": {"content": "这段是 AI 自己编的，并不是作者写的。"},
                     "summary": "自创样本（应被拒）"},
                ],
                "questions": []}
            result = await svc.send_message(db, row, "收一下样本", llm_call=MockLLM(envelope))
            items = result["proposal"].items
            assert items[0].valid is True
            assert items[1].valid is False  # AI 自创 → fatal 禁选
            codes = [i.code for i in result["proposal"].issues]
            assert "sample_not_verbatim" in codes
            # 只采纳干净项
            outcome = await svc.apply(db, await svc.get_conversation(db, conv.id),
                                      ["op-1"], row.base_revision)
            assert len(outcome["applied"]) == 1
            samples = (await db.execute(select(m.AuthorSample))).scalars().all()
            assert len(samples) == 1
            # 章节文本为 html 剥离后的纯文本切片（第 1 章纯文本前 3 字）
            assert samples[0].content == "雾从海面爬上来，像一件湿透的斗篷。"[:3]
    asyncio.run(run())


def test_reject_after_partial_apply_keeps_adopted_content(tmp_path):
    """partially_applied 后 reject 剩余：审计必须说「已采纳内容保持不变」，
    绝不谎称「未写任何业务数据」。"""
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(db, conv.id)
            await svc.send_message(db, row, "给铁匠铺加一个学徒小满……",
                                   llm_call=MockLLM(WORLD_ENVELOPE))
            outcome = await svc.apply(db, await svc.get_conversation(db, conv.id),
                                      ["op-1", "op-2"], row.base_revision)
            assert outcome["conversation"].status == "partially_applied"
            rejected = await svc.reject(db, await svc.get_conversation(db, conv.id))
            assert rejected.status == "rejected"
            assert rejected.messages[-1].content == "剩余提案已整批拒绝；此前已采纳的内容保持不变"
            assert "未写任何业务数据" not in rejected.messages[-1].content
            # 已采纳的角色仍在（拒绝只作用于剩余提案）
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            assert any(e.name == "小满" for e in entities)
    asyncio.run(run())


def test_outline_apply(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "outline")
            row = await svc.get_conversation(db, conv.id)
            result = await svc.send_message(db, row, "重排第 1 章",
                                            llm_call=MockLLM(OUTLINE_ENVELOPE))
            assert result["proposal"].valid is True
            await svc.apply(db, await svc.get_conversation(db, conv.id),
                            None, row.base_revision)
            ch = await db.get(m.Chapter, seed["ch"].id)
            assert ch.outline_text == "雾夜抵达，灯下初见"
            assert ch.spine["intent"]["text"] == "建立氛围"
    asyncio.run(run())


def test_expectation_writes_reader_mirror_not_plot_ledgers(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            envelope = {
                "reply": "登记了读者期待",
                "operations": [
                    {"action": "create", "target": "expectation",
                     "data": {"type": "question", "description": "灯还亮着吗？",
                              "current_tension": 7}, "summary": "新增期待"},
                ],
                "questions": []}
            conv = await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(db, conv.id)
            await svc.send_message(db, row, "加一条期待", llm_call=MockLLM(envelope))
            await svc.apply(db, await svc.get_conversation(db, conv.id),
                            None, row.base_revision)
            book_row = await db.get(m.Book, book.id)
            exps = book_row.reader_mirror["expectations"]
            assert len(exps) == 1 and exps[0]["description"] == "灯还亮着吗？"
            assert exps[0]["source"] == "author_declared"
            ledgers = (await db.execute(select(m.PlotLedger))).scalars().all()
            assert ledgers == []  # 期待绝不写 plot_ledgers
    asyncio.run(run())


def test_book_isolation(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed_a = await _seed(db, title="甲书")
            seed_b = await _seed(db, title="乙书")
            # 甲书的实体名字在乙书会话里引用 → 悬空（书隔离）
            envelope = {
                "reply": "x", "operations": [
                    {"action": "update", "target": "world_entity", "ref": str(seed_a["ent"].id),
                     "data": {"intro": "越权改写"}, "summary": "跨书引用"}],
                "questions": []}
            conv = await svc.create_conversation(db, seed_b["book"].id, "world")
            row = await svc.get_conversation(db, conv.id)
            result = await svc.send_message(db, row, "改甲书的角色", llm_call=MockLLM(envelope))
            assert result["proposal"].valid is False
            codes = [i.code for i in result["proposal"].issues]
            assert "cross_book_ref" in codes
            # 列表只含本书会话
            mine = await svc.list_conversations(db, seed_b["book"].id)
            assert all(c.book_id == seed_b["book"].id for c in mine)
            assert [c.id for c in await svc.list_conversations(db, seed_a["book"].id)] == []
    asyncio.run(run())


def test_llm_failure_degrades_and_keeps_conversation(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(db, conv.id)

            async def boom(*a, **k):
                raise ConnectionError("network down")

            result = await svc.send_message(db, row, "补一个学徒", llm_call=boom)
            assert result["proposal"] is None
            assert result["reply"] == ""
            roles = [m0.role for m0 in result["conversation"].messages]
            assert roles == ["author", "assistant"]  # 作者消息留档 + 降级说明
            # 业务表零变化、会话可继续
            assert len((await db.execute(select(m.WorldEntity))).scalars().all()) == 1
            again = await svc.send_message(
                db, await svc.get_conversation(db, conv.id), "再试一次",
                llm_call=MockLLM(WORLD_ENVELOPE))
            assert again["proposal"] is not None
    asyncio.run(run())


def test_parse_failure_degrades_after_retry(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await svc.create_conversation(db, book.id, "world")
            row = await svc.get_conversation(db, conv.id)
            bad = MockLLM({"reply": "结构错误"})
            bad.text = "不是 JSON 的回复"
            result = await svc.send_message(db, row, "随便说说", llm_call=bad)
            assert bad.calls == 2  # 一次纠正重试
            assert result["proposal"] is None
    asyncio.run(run())


def test_routes_contract(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            # POST 建会话
            created = await routes.create_conversation(
                book.id, routes.ConversationCreate(domain="world"), db=db)
            await routes.create_conversation(
                book.id, routes.ConversationCreate(domain="style"), db=db)
            # GET 列表 = 裸数组 + domain 过滤（A）
            listed = await routes.list_conversations(book.id, domain="world", db=db)
            assert isinstance(listed, list) and len(listed) == 1
            assert listed[0]["domain"] == "world"
            all_list = await routes.list_conversations(book.id, db=db)
            assert len(all_list) == 2
            # messages 用 {text}（A）——mock 掉默认 LLM 调用器（红线：测试零真实调用）
            import backend.services.setting_chat.protocol as proto

            async def fake_llm(system_prompt, user_prompt, schema_text):
                return MockLLM(WORLD_ENVELOPE).text

            original_default = proto._default_llm_caller
            proto._default_llm_caller = fake_llm
            try:
                got = await routes.send_message(
                    created["id"], routes.MessageCreate(text="给铁匠铺加一个学徒小满……"), db=db)
            finally:
                proto._default_llm_caller = original_default
            assert got["reply"].startswith("给铁匠铺")
            assert got["proposal"]["valid"] is True
            # preview / apply / reject 形状
            prev = await routes.preview(created["id"], db=db)
            assert prev["proposal"]["base_revision"] == prev["base_revision"]
            app = await routes.apply(created["id"], routes.ApplyRequest(
                base_revision=prev["base_revision"]), db=db)
            assert {"op_id", "target"} <= set(app["applied"][0])
            assert app["revision"]
            # 已整批采纳的会话不可再拒绝（审计不得撒谎）；对 proposed 会话另测
            with pytest.raises(HTTPException) as rej_ctx:
                await routes.reject(created["id"], None, db=db)
            assert rej_ctx.value.status_code == 422
            assert rej_ctx.value.detail["code"] == "not_rejectable"
            # GET 详情 + DELETE
            detail = await routes.get_conversation(created["id"], db=db)
            assert detail["status"] == "applied"
            deleted = await routes.delete_conversation(created["id"], db=db)
            assert deleted["deleted"] is True
            with pytest.raises(HTTPException) as ctx:
                await routes.get_conversation(created["id"], db=db)
            assert ctx.value.status_code == 404
    asyncio.run(run())


def test_conversation_404_and_bad_domain(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            with pytest.raises(HTTPException) as ctx:
                await svc.get_conversation(db, uuid.uuid4())
            assert ctx.value.status_code == 404
            with pytest.raises(HTTPException) as ctx2:
                await svc.create_conversation(db, seed["book"].id, "nope")
            assert ctx2.value.status_code == 422
    asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
