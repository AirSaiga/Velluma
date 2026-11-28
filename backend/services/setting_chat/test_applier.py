# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""apply 事务测试：拓扑排序 / append-only / 原子性 / 并发 409 / 部分采纳
/ 依赖闭包（C）/ 显式空集 422（B）。SQLite 临时库，LLM 零调用。

运行：.venv/Scripts/python.exe -m pytest backend/services/setting_chat/test_applier.py -v
"""
import asyncio
import json
import unittest
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

import backend.models as m
from backend.db_sqlite import build_sqlite_engine, build_sqlite_sessionmaker
from backend.db_sqlite.schema import init_db_sqlite
from backend.services.setting_chat import applier as ap
from backend.services.setting_chat import service as svc
from backend.services.setting_chat.validator import OpEval


# ============================================================
# 纯函数：拓扑排序
# ============================================================

def _ev(op_id, *, key=None, intent=None, deps=()):
    return OpEval(op_id=op_id, action="create", target="world_entity",
                  key=key, intent=intent or {})


class TopoTest(unittest.TestCase):
    def test_ref_key_order(self):
        a = _ev("op-1", key="xm")
        b = _ev("op-2", intent={"participant_ids": ["new:xm"], "entity_id": "x"})
        ordered = ap.topo_sort([b, a])
        self.assertEqual([e.op_id for e in ordered], ["op-1", "op-2"])

    def test_cycle_raises(self):
        a = _ev("op-1", key="a", intent={"parent_id": "new:b"})
        b = _ev("op-2", key="b", intent={"parent_id": "new:a"})
        # 手工构造互指依赖（validator 正常不会产出）
        evs = [a, b]
        evs[0].intent = {"parent_id": "new:b"}
        with self.assertRaises(ap.ApplyError):
            ap.topo_sort(evs)

    def test_dependency_not_selected(self):
        provider = _ev("op-1", key="xm")
        consumer = _ev("op-2", intent={"entity_id": "new:xm"})
        with self.assertRaises(ap.ApplyError) as ctx:
            ap.topo_sort([consumer])  # provider 未选中 → 显式报错，不静默悬空
        self.assertEqual(ctx.exception.code, "dependency_not_selected")


# ============================================================
# DB 基建
# ============================================================

def _stack(tmp_path):
    engine = build_sqlite_engine(tmp_path / "sc.db")
    maker = build_sqlite_sessionmaker(engine)
    asyncio.run(init_db_sqlite(engine, maker))
    return maker


async def _seed(db):
    book = m.Book(title="灯塔与雾", genre="悬疑",
                  reader_mirror={"expectations": []}, worldview_settings={"era": "架空"})
    db.add(book)
    await db.flush()
    ch1 = m.Chapter(book_id=book.id, chapter_number=1, title="雾",
                    outline_text="抵达", narrative_time=10, content_text="雾从海面爬上来，像一件湿透的斗篷。")
    db.add(ch1)
    loc = m.WorldLocation(book_id=book.id, name="海岬镇", kind="region")
    db.add(loc)
    await db.flush()
    smith = m.WorldLocation(book_id=book.id, name="铁匠铺", kind="point", parent_id=loc.id,
                            coord_x=1.0, coord_y=2.0)
    db.add(smith)
    ent = m.WorldEntity(book_id=book.id, entity_type="character", name="明姐")
    db.add(ent)
    await db.flush()
    card = m.StyleCard(book_id=book.id, positive_profile={"tone": "冷"},
                       locked_keys=["tone"])
    db.add(card)
    cliche = m.SystemCliche(pattern="眼底闪过一丝", language="zh", severity="warning")
    db.add(cliche)
    await db.commit()
    return {"book": book, "ch1": ch1, "loc": loc, "smith": smith, "ent": ent}


def _op(i, action, target, **kw):
    return {"id": f"op-{i}", "action": action, "target": target,
            "key": None, "ref": None, "data": {}, "summary": f"{action} {target}", **kw}


COMPOSITE = [
    _op(1, "create", "world_entity", key="xm",
        data={"name": "小满", "entity_type": "character", "props": {"age": 14}}),
    _op(2, "append", "world_event",
        data={"event_type": "move", "time": {"year": 2},
              "participants": [{"ref_key": "xm"}], "location": "铁匠铺",
              "title": "小满迁居"}),
    _op(3, "create", "canon_node",
        data={"label": "小满目击惨案", "type": "event", "canon_text": "[private]目击者",
              "visibility": "private"}),
]


async def _make_proposal(db, book_id, ops, domain="world", message="补一个学徒"):
    conv = m.SettingConversation(book_id=book_id, domain=domain, status="proposed")
    from backend.services.setting_chat import context_snapshot

    snap = await context_snapshot.load_snapshot(db, book_id, domain)
    conv.base_revision = snap.revision()
    conv.proposal = {"id": "p1", "reply": "r", "operations": ops,
                     "issues": [], "items": [], "world_diff": [],
                     "base_revision": conv.base_revision, "valid": True, "questions": []}
    conv.messages = [{"id": "m0", "role": "author", "content": message,
                      "created_at": "2026-11-21T00:00:00+00:00"}]
    db.add(conv)
    await db.commit()
    return conv



def test_composite_apply_and_append_only(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await _make_proposal(db, book.id, [dict(o) for o in COMPOSITE])
            outcome = await ap.apply_selected(db, conv, None, conv.base_revision)
            assert len(outcome.applied) == 3
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            xm = next(e for e in entities if e.name == "小满")
            events = (await db.execute(select(m.WorldEvent))).scalars().all()
            assert len(events) == 1
            ev = events[0]
            # fold 消费键落位：participants 经 payload.character_ids 真正到目的地
            assert ev.payload["character_ids"] == [str(xm.id)]
            assert ev.payload["to_location_id"] == str(seed["smith"].id)
            assert ev.participant_ids == [str(xm.id)]
            assert ev.time_start == 365  # 第 2 年元旦 = (2-1)*365
            nodes = (await db.execute(select(m.CanonNode))).scalars().all()
            assert nodes[0].visibility == "private"
            # 推演闭环：fold 能看到小满在铁匠铺
            from backend.repositories.world_repository import compute_world_state_from_events

            state = compute_world_state_from_events(
                events, {str(seed["smith"].id): seed["smith"]}, 1000)
            assert state["character_states"][0]["location_id"] == str(seed["smith"].id)
    asyncio.run(run())


def test_supersede_never_touches_old_row(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            repo_ev = m.WorldEvent(book_id=book.id, sequence_num=1, event_type="custom",
                                   time_start=0, time_end=0, title="旧事", note="v1")
            db.add(repo_ev)
            await db.commit()
            old_updated = repo_ev.updated_at
            ops = [_op(1, "supersede", "world_event", ref="旧事",
                       data={"event_type": "custom", "time": 1, "title": "旧事（修订）"})]
            conv = await _make_proposal(db, book.id, ops)
            await ap.apply_selected(db, conv, None, conv.base_revision)
            events = (await db.execute(select(m.WorldEvent)
                                       .order_by(m.WorldEvent.sequence_num))).scalars().all()
            assert len(events) == 2
            assert events[1].supersedes == repo_ev.id
            # 旧行零变化（append-only 红线：无 UPDATE 痕迹）
            await db.refresh(repo_ev)
            assert repo_ev.note == "v1"
            assert repo_ev.updated_at == old_updated
    asyncio.run(run())


def test_atomicity_rollback(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            ops = [
                _op(1, "create", "world_entity", key="aq",
                    data={"name": "阿七", "entity_type": "character"}),
                _op(2, "append", "world_event",
                    data={"event_type": "custom", "time": 1,
                          "title": "第二步注错"}),
            ]
            conv = await _make_proposal(db, book.id, ops)
            # 第 2 步注错：patch _execute 在 world_event 上抛（校验全过的 apply 期失败）
            original_exec = ap._execute

            async def boom(db_, book_id_, ev, rid_, snap_):
                if ev.target == "world_event":
                    raise RuntimeError("注入的第 2 步故障")
                return await original_exec(db_, book_id_, ev, rid_, snap_)

            ap._execute = boom
            try:
                with pytest.raises(ap.ApplyError) as ctx:
                    await ap.apply_selected(db, conv, None, conv.base_revision)
            finally:
                ap._execute = original_exec
            assert ctx.value.code == "apply_failed"
            # 零变化断言（op-1 虽先执行也全滚）
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            assert [e.name for e in entities] == ["明姐"]
    asyncio.run(run())


def test_stale_proposal_409(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            ops = [_op(1, "update", "world_entity", ref="明姐", data={"intro": "守塔人"})]
            conv = await _make_proposal(db, book.id, ops)
            # 手编并发：提案生成后改了世界数据 → 哈希漂移
            ent = await db.get(m.WorldEntity, seed["ent"].id)
            ent.importance = 5
            await db.commit()
            with pytest.raises(HTTPException) as ctx:
                await ap.apply_selected(db, conv, None, conv.base_revision)
            assert ctx.value.status_code == 409
            assert ctx.value.detail["code"] == "stale_proposal"
            # revalidate 复活 → 可重采
            await svc.revalidate(db, conv)
            outcome = await ap.apply_selected(db, conv, None, conv.base_revision)
            assert len(outcome.applied) == 1
    asyncio.run(run())


def test_body_base_revision_mismatch_409(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            conv = await _make_proposal(db, seed["book"].id,
                                        [_op(1, "update", "world_entity", ref="明姐",
                                             data={"intro": "x"})])
            with pytest.raises(HTTPException) as ctx:
                await ap.apply_selected(db, conv, None, "deadbeef")
            assert ctx.value.detail["code"] == "stale_proposal"
    asyncio.run(run())


def test_empty_selection_422(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            conv = await _make_proposal(db, seed["book"].id, [dict(o) for o in COMPOSITE])
            with pytest.raises(HTTPException) as ctx:
                await ap.apply_selected(db, conv, [], conv.base_revision)
            assert ctx.value.status_code == 422
            assert ctx.value.detail["code"] == "empty_selection"
    asyncio.run(run())


def test_partial_apply_rebuilds_remaining(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            conv = await _make_proposal(db, book.id, [dict(o) for o in COMPOSITE])
            # 只采前两项（建角色 + 追加事件），canon 留待
            outcome = await ap.apply_selected(db, conv, ["op-1", "op-2"], conv.base_revision)
            assert outcome.status == "partially_applied"
            remaining = conv.proposal["operations"]
            assert [o["id"] for o in remaining] == ["op-3"]
            # 剩余提案基于新快照重跑校验（无 ref_key 依赖即可独立成立）
            assert conv.proposal["valid"] is True
            assert conv.proposal["base_revision"] == conv.base_revision
            # 二次采纳剩余项（不重复创建角色/事件）
            await ap.apply_selected(db, conv, None, conv.base_revision)
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            events = (await db.execute(select(m.WorldEvent))).scalars().all()
            nodes = (await db.execute(select(m.CanonNode))).scalars().all()
            assert len([e for e in entities if e.name == "小满"]) == 1
            assert len(events) == 1
            assert len(nodes) == 1
            assert conv.status == "applied"
            # 已整批采纳的会话禁止再采
            with pytest.raises(HTTPException):
                await ap.apply_selected(db, conv, ["op-3"], conv.base_revision)
    asyncio.run(run())


def test_partial_ref_key_substitution(tmp_path):
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            ops = [
                _op(1, "create", "world_entity", key="aq",
                    data={"name": "阿七", "entity_type": "character"}),
                _op(2, "create", "relation",
                    data={"source": {"ref_key": "aq"}, "target": "明姐",
                          "relation_type": "friend", "label": "同乡"}),
            ]
            conv = await _make_proposal(db, book.id, ops)
            await ap.apply_selected(db, conv, ["op-1"], conv.base_revision)
            remaining = conv.proposal["operations"]
            assert remaining[0]["data"]["source"] != {"ref_key": "aq"}  # 已替换为 UUID
            entities = (await db.execute(select(m.WorldEntity))).scalars().all()
            aq = next(e for e in entities if e.name == "阿七")
            assert remaining[0]["data"]["source"] == str(aq.id)
            # 剩余可安全继续采纳（依赖闭包成立）
            await ap.apply_selected(db, conv, None, conv.base_revision)
            rels = (await db.execute(select(m.WorldRelation))).scalars().all()
            assert len(rels) == 1 and str(rels[0].source_entity_id) == str(aq.id)
    asyncio.run(run())




def test_faction_vs_character_event_columns(tmp_path):
    """终审 4：coronation 是角色事件（participant_ids）；只有势力类事件落 faction_ids。"""
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            ops = [
                _op(1, "append", "world_event",
                    data={"event_type": "coronation", "time": 5,
                          "participants": ["明姐"], "title": "明姐加冕"}),
                _op(2, "append", "world_event",
                    data={"event_type": "alliance", "time": 6,
                          "participants": ["明姐"], "title": "结盟"}),
            ]
            conv = await _make_proposal(db, book.id, ops)
            await ap.apply_selected(db, conv, None, conv.base_revision)
            events = (await db.execute(select(m.WorldEvent)
                                       .order_by(m.WorldEvent.sequence_num))).scalars().all()
            coro, alli = events
            assert coro.event_type == "coronation"
            assert coro.participant_ids == [str(seed["ent"].id)]
            assert coro.faction_ids == []
            assert coro.payload["character_ids"] == [str(seed["ent"].id)]
            assert alli.faction_ids == [str(seed["ent"].id)]
            assert alli.participant_ids == []
    asyncio.run(run())


def test_location_and_ledger_delete_purge_canon_overlays(tmp_path):
    """终审 7：location/ledger 删除同事务清理 canon overlay，无悬空。"""
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            db.add(m.CanonNode(book_id=book.id, type="place", label="铺下密室",
                               ref_type="location", ref_id=seed["smith"].id))
            db.add(m.CanonNode(book_id=book.id, type="hook", label="钥匙伏笔",
                               ref_type="ledger", ref_id=None))
            await db.flush()
            ledger = m.PlotLedger(book_id=book.id, ledger_key="k9", content="钥匙",
                                  status="open")
            db.add(ledger)
            await db.flush()
            db.add(m.CanonNode(book_id=book.id, type="hook", label="钥匙真相",
                               ref_type="ledger", ref_id=ledger.id))
            await db.commit()
            ops = [
                _op(1, "delete", "world_location", ref=str(seed["smith"].id)),
                _op(2, "delete", "plot_ledger", ref="k9"),
            ]
            conv = await _make_proposal(db, book.id, ops)
            await ap.apply_selected(db, conv, None, conv.base_revision)
            nodes = (await db.execute(select(m.CanonNode))).scalars().all()
            # 挂接 overlay 全清零悬空；ref_id=None 的自由节点不受影响
            assert {n.label for n in nodes} == {"钥匙伏笔"}
            assert all(n.ref_id is None for n in nodes)
            assert (await db.execute(select(m.WorldLocation))).scalars().all() != []
    asyncio.run(run())


def test_dependency_not_selected_is_422_not_failed(tmp_path):
    """终审 2：拓扑依赖缺 provider 是用户选择错误 → 422，会话不标 failed。"""
    maker = _stack(tmp_path)
    async def run():
        async with maker() as db:
            seed = await _seed(db)
            book = seed["book"]
            ops = [
                _op(1, "create", "world_entity", key="aq",
                    data={"name": "阿七", "entity_type": "character"}),
                _op(2, "create", "relation",
                    data={"source": {"ref_key": "aq"}, "target": "明姐",
                          "relation_type": "friend", "label": "同乡"}),
            ]
            conv = await _make_proposal(db, book.id, ops)
            with pytest.raises(HTTPException) as ctx:
                await ap.apply_selected(db, conv, ["op-2"], conv.base_revision)
            assert ctx.value.status_code == 422
            assert ctx.value.detail["code"] == "dependency_not_selected"
            await db.refresh(conv)
            assert conv.status == "proposed"  # 未标 failed
            # 业务表零变化
            assert len((await db.execute(select(m.WorldRelation))).scalars().all()) == 0
    asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
