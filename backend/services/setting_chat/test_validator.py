# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""校验器/引用解析测试：§6 规则矩阵逐规则 fatal/warning 定级 + 引用三态。

快照用内存构造（BookSnapshot 纯数据），零 DB、零 LLM。
运行：.venv/Scripts/python.exe -m pytest backend/services/setting_chat/test_validator.py -v
"""
import unittest
import uuid

from backend.services.setting_chat.context_snapshot import BookSnapshot
from backend.services.setting_chat.validator import evaluate

BOOK = str(uuid.uuid4())
MSG = "把小满的年龄改成 14，我的原文是：雾从海面爬上来，像一件湿透的斗篷。"


def _snap(**overrides) -> BookSnapshot:
    snap = BookSnapshot(book_id=BOOK, domain="world")
    snap.entities = [
        {"id": "e-xm", "entity_type": "character", "name": "小满",
         "aliases": ["满仔"], "importance": 1, "visibility": "public", "intro": "",
         "tags": [], "group_name": None, "props": {"age": 12}, "field_layers": {},
         "canvas_x": None, "canvas_y": None},
        {"id": "e-lc1", "entity_type": "character", "name": "老陈", "aliases": [],
         "importance": 1, "visibility": "public", "intro": "", "tags": [],
         "group_name": None, "props": {}, "field_layers": {},
         "canvas_x": None, "canvas_y": None},
        {"id": "e-lc2", "entity_type": "character", "name": "老陈", "aliases": [],
         "importance": 1, "visibility": "public", "intro": "", "tags": [],
         "group_name": None, "props": {}, "field_layers": {},
         "canvas_x": None, "canvas_y": None},
    ]
    snap.locations = [
        {"id": "l-town", "name": "海岬镇", "kind": "region", "parent_id": None,
         "coord_x": 0.0, "coord_y": 0.0, "geometry": {}, "intro": "", "tags": []},
        {"id": "l-smith", "name": "铁匠铺", "kind": "point", "parent_id": "l-town",
         "coord_x": 1.0, "coord_y": 2.0, "geometry": {}, "intro": "", "tags": []},
    ]
    snap.relations = []
    snap.events = [
        {"id": "ev-1", "sequence_num": 1, "event_type": "move", "time_start": 0,
         "time_end": 0, "location_id": "l-town", "participant_ids": ["e-xm"],
         "faction_ids": [], "payload": {"character_ids": ["e-xm"]},
         "title": "小满进镇", "note": "", "supersedes": None},
    ]
    snap.canon_nodes = [
        {"id": "c-1", "type": "event", "label": "小满目击惨案",
         "canon_text": "[private]她是目击者", "public_text": "", "visibility": "private",
         "tags": [], "reveal_plan": "", "expected_reveal_chapter": None,
         "ref_type": "entity", "ref_id": "e-xm"},
    ]
    snap.plot_ledgers = [
        {"id": "p-1", "ledger_key": "k1", "hook_id": None, "entry_type": "foreshadow",
         "content": "钥匙的下落", "status": "open", "canon_text": "", "public_text": "",
         "reveal_plan": "", "chapter_id": None, "created_at_chapter": None},
    ]
    snap.chapters = [
        {"id": "ch-1", "chapter_number": 1, "title": "雾", "chapter_name": "第一章",
         "outline_text": "抵达", "spine": None, "narrative_time": 10},
        {"id": "ch-2", "chapter_number": 2, "title": "灯", "chapter_name": "第二章",
         "outline_text": "", "spine": None, "narrative_time": 400},
    ]
    snap.book = {
        "worldview_settings": {"era": "架空"},
        "reader_mirror": {"expectations": [
            {"id": "x1", "type": "question", "description": "灯还亮着吗",
             "status": "setup", "current_tension": 5, "related_character_ids": ["e-xm"]},
        ]},
        "texture_contracts": {}, "map_scale": None, "genre": "悬疑",
        "core_motifs_taboos": None, "style_cliche_exemptions": [],
        "cliche_patterns": ["眼底闪过一丝", "嘴角勾起"],
    }
    snap.style_cards = [
        {"id": "s-book", "chapter_id": None, "positive_profile": {"tone": "冷"},
         "negative_list": [], "locked_keys": ["tone"], "paragraph_rhythm": None,
         "notes": None},
    ]
    snap.samples = []
    for key, value in overrides.items():
        setattr(snap, key, value)
    return snap


def _op(i=1, **kw):
    base = {"id": f"op-{i}", "action": "update", "target": "world_entity",
            "key": None, "ref": None, "data": {}, "summary": ""}
    base.update(kw)
    return base


def _run(ops, snap=None, domain="world", message=MSG):
    return evaluate(ops, snap or _snap(), message, domain)


def _codes(ev):
    return [i.code for i in ev.issues]


class WhitelistTest(unittest.TestCase):
    def test_unknown_field_fatal(self):
        r = _run([_op(ref="小满", data={"age": 14})])
        self.assertIn("field_not_allowed", _codes(r.ops[0]))

    def test_entity_update_via_alias(self):
        r = _run([_op(ref="满仔", data={"props": {"age": 14}})])
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["entity_id"], "e-xm")

    def test_no_change_warning(self):
        r = _run([_op(ref="小满", data={"props": {"age": 12}})])
        self.assertIn("no_change", _codes(r.ops[0]))
        self.assertFalse(r.ops[0].has_error)


class RefTest(unittest.TestCase):
    def test_uuid_ref(self):
        real = str(uuid.uuid4())
        snap = _snap()
        snap.entities.append({**snap.entities[0], "id": real, "name": "UUID角色"})
        r = _run([_op(ref=real, data={"props": {"age": 14}})], snap)
        self.assertEqual(r.ops[0].intent["entity_id"], real)

    def test_ambiguous_ref_fatal(self):
        r = _run([_op(ref="老陈", data={"props": {"age": 50}})])
        self.assertIn("ambiguous_ref", _codes(r.ops[0]))
        self.assertTrue("老陈" in r.ops[0].issues[0].message)

    def test_dangling_ref_fatal(self):
        r = _run([_op(ref="不存在的人", data={"props": {}})])
        self.assertIn("dangling_ref", _codes(r.ops[0]))

    def test_cross_book_ref_fatal(self):
        foreign = str(uuid.uuid4())
        snap = _snap()
        snap.foreign_uuids = {foreign}
        r = _run([_op(ref=foreign, data={"props": {}})], snap)
        self.assertIn("cross_book_ref", _codes(r.ops[0]))

    def test_ref_key_to_earlier_create(self):
        ops = [
            _op(1, action="create", target="world_entity", key="aq",
                data={"name": "阿七", "entity_type": "character"}),
            _op(2, action="append", target="world_event",
                data={"event_type": "move", "time": {"year": 2},
                      "participants": [{"ref_key": "aq"}], "location": "铁匠铺"}),
        ]
        r = _run(ops)
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(_codes(r.ops[1]), [])
        self.assertEqual(r.ops[1].intent["participant_ids"], ["new:aq"])

    def test_ref_key_dangling(self):
        ops = [
            _op(1, action="create", target="relation",
                data={"source": {"ref_key": "ghost"}, "target": "小满"}),
        ]
        r = _run(ops)
        self.assertIn("dangling_ref", _codes(r.ops[0]))


class WorldRulesTest(unittest.TestCase):
    def test_relation_self_loop_fatal(self):
        r = _run([_op(action="create", target="relation",
                      data={"source": "小满", "target": "小满", "relation_type": "custom"})])
        self.assertIn("relation_self_loop", _codes(r.ops[0]))

    def test_location_parent_cycle_fatal(self):
        ops = [
            _op(1, action="update", target="world_location", ref="海岬镇",
                data={"parent": "铁匠铺"}),
        ]
        r = _run(ops)
        self.assertIn("location_cycle", _codes(r.ops[0]))

    def test_location_delete_with_children_fatal(self):
        r = _run([_op(action="delete", target="world_location", ref="海岬镇")])
        self.assertIn("delete_nonempty", _codes(r.ops[0]))

    def test_location_delete_after_reparent_ok(self):
        ops = [
            _op(1, action="update", target="world_location", ref="铁匠铺",
                data={"parent": None}),
            _op(2, action="delete", target="world_location", ref="海岬镇"),
        ]
        r = _run(ops)
        self.assertEqual(_codes(r.ops[1]), [])

    def test_entity_delete_canon_overlay_fatal(self):
        r = _run([_op(action="delete", target="world_entity", ref="小满")])
        codes = _codes(r.ops[0])
        self.assertIn("delete_referenced_active", codes)

    def test_event_time_fromYMD_alignment(self):
        # 第 2 年元旦 = (2-1)*365 = 365 日
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "custom", "time": {"year": 2}})])
        self.assertEqual(r.ops[0].intent["time_start"], 365)

    def test_event_move_payload_fold_keys(self):
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "move", "time": 100,
                            "participants": ["小满"], "location": "铁匠铺"})])
        it = r.ops[0].intent
        self.assertEqual(it["payload"]["character_ids"], ["e-xm"])
        self.assertEqual(it["payload"]["to_location_id"], "l-smith")
        self.assertEqual(it["location_id"], "l-smith")

    def test_event_supersede_by_title(self):
        r = _run([_op(action="supersede", target="world_event", ref="小满进镇",
                      data={"event_type": "move", "time": 5,
                            "participants": ["小满"], "location": "铁匠铺"})])
        self.assertEqual(r.ops[0].intent.get("supersedes"), "ev-1")

    def test_event_bad_type_fatal(self):
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "爆炸", "time": 1})])
        self.assertIn("invalid_event_type", _codes(r.ops[0]))

    def test_far_future_warning_only(self):
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "custom", "time": 400 + 51 * 365})])
        self.assertIn("far_future_event", _codes(r.ops[0]))
        self.assertFalse(r.ops[0].has_error)

    def test_field_layers_invalid_level(self):
        r = _run([_op(ref="小满", data={"field_layers": {"age": {"level": "secret"}}})])
        self.assertIn("field_layer_invalid", _codes(r.ops[0]))

    def test_visibility_public_ok_with_warning(self):
        snap = _snap()
        snap.entities[0]["visibility"] = "private"
        r = _run([_op(ref="小满", data={"visibility": "public"})], snap)
        codes = _codes(r.ops[0])
        self.assertIn("visibility_disclosure", codes)
        self.assertFalse(r.ops[0].has_error)


class PlotExpectationTest(unittest.TestCase):
    def test_plot_ledger_key_optional_generated(self):
        r = _run([_op(action="create", target="plot_ledger",
                      data={"content": "灯下埋着信"})])
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertTrue(r.ops[0].intent["fields"]["ledger_key"].startswith("fs-"))

    def test_plot_ledger_duplicate_key_fatal(self):
        r = _run([_op(action="create", target="plot_ledger",
                      data={"ledger_key": "k1", "content": "重复"})])
        self.assertIn("duplicate_ledger_key", _codes(r.ops[0]))

    def test_plot_ledger_non_foreshadow_fatal(self):
        r = _run([_op(action="create", target="plot_ledger",
                      data={"content": "期待混写", "entry_type": "expectation"})])
        self.assertIn("invalid_value", _codes(r.ops[0]))

    def test_expectation_update_lands_reader_mirror(self):
        r = _run([_op(action="update", target="expectation", ref="x1",
                      data={"current_tension": 8})])
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["expectation_id"], "x1")


class BookLevelTest(unittest.TestCase):
    def test_worldview_merge_free_keys_allowed(self):
        r = _run([_op(action="merge", target="worldview",
                      data={"magic": "低魔"})])
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["merge"], {"magic": "低魔"})

    def test_book_meta_title_forbidden(self):
        r = _run([_op(action="update", target="book_meta", data={"title": "新书名"})])
        self.assertIn("field_not_allowed", _codes(r.ops[0]))

    def test_book_meta_genre_ok(self):
        r = _run([_op(action="update", target="book_meta", data={"genre": "武侠"})])
        self.assertEqual(_codes(r.ops[0]), [])

    def test_map_scale_update_structure(self):
        good_ref = {"ax": 0, "ay": 0, "bx": 3, "by": 4, "days_foot": 5, "label": "官道"}
        r = _run([_op(action="update", target="map_scale",
                      data={"refs": [good_ref], "detour_factor": 1.4})])
        self.assertEqual(_codes(r.ops[0]), [])
        bad = _op(action="update", target="map_scale",
                  data={"refs": [{"ax": 0, "ay": 0, "bx": 3, "by": 4}], "detour_factor": 99})
        r2 = _run([bad])
        self.assertIn("map_scale_invalid", _codes(r2.ops[0]))

    def test_map_scale_merge_label_dedup(self):
        snap = _snap()
        snap.book["map_scale"] = {"refs": [
            {"ax": 0, "ay": 0, "bx": 1, "by": 1, "days_foot": 2, "label": "官道"}]}
        r = _run([_op(action="merge", target="map_scale", data={"refs": [
            {"ax": 5, "ay": 5, "bx": 6, "by": 6, "days_foot": 3, "label": "官道"},
            {"ax": 0, "ay": 0, "bx": 2, "by": 2, "days_foot": 4, "label": "山路"},
        ]})], snap)
        self.assertEqual(_codes(r.ops[0]), [])
        refs = r.ops[0].intent["value"]["refs"]
        self.assertEqual(len(refs), 2)  # 官道被替换、山路追加
        self.assertEqual({r_["label"] for r_ in refs}, {"官道", "山路"})
        self.assertEqual(refs[0]["days_foot"], 3)  # 新官道

    def test_cliche_exemptions_unknown_pattern_fatal(self):
        r = _run([_op(action="update", target="cliche_exemptions",
                      data={"exemptions": ["编造的词"]})])
        self.assertIn("unknown_cliche_pattern", _codes(r.ops[0]))

    def test_cliche_exemptions_merge_union(self):
        snap = _snap()
        snap.book["style_cliche_exemptions"] = ["眼底闪过一丝"]
        r = _run([_op(action="merge", target="cliche_exemptions",
                      data={"exemptions": ["眼底闪过一丝", "嘴角勾起"]})], snap,
                 domain="style")
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["exemptions"], ["眼底闪过一丝", "嘴角勾起"])

    def test_domain_gate(self):
        # cliche_exemptions 不属于 world 域
        r = _run([_op(action="update", target="cliche_exemptions",
                      data={"exemptions": ["眼底闪过一丝"]})])
        self.assertIn("target_out_of_domain", _codes(r.ops[0]))
        # book_meta 三域皆可
        for domain in ("world", "outline", "style"):
            r = _run([_op(action="update", target="book_meta", data={"genre": "武侠"})],
                     domain=domain)
            self.assertNotIn("target_out_of_domain", _codes(r.ops[0]))


class StyleDomainTest(unittest.TestCase):
    def _style_ops(self, **kw):
        return _op(**{**dict(action="update", target="style_card",
                             data={"positive_profile": {"tone": "冷峻"}}), **kw})

    def _style_snap(self):
        snap = _snap()
        snap.domain = "style"
        return snap

    def test_locked_key_fatal(self):
        r = _run([self._style_ops()], self._style_snap(), domain="style")
        self.assertIn("locked_key", _codes(r.ops[0]))

    def test_frozen_fields_fatal(self):
        r = _run([self._style_ops(data={"style_knobs": {"warmth": 3}})],
                 self._style_snap(), domain="style")
        self.assertIn("frozen_field", _codes(r.ops[0]))

    def test_book_card_upsert_when_missing(self):
        snap = self._style_snap()
        snap.style_cards = []
        r = _run([self._style_ops()], snap, domain="style")
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertIsNone(r.ops[0].intent["card_id"])

    def test_chapter_card_requires_full_card(self):
        r = _run([self._style_ops(data={
            "chapter": 1, "positive_profile": {"tone": "冷"}})],
            self._style_snap(), domain="style")
        self.assertIn("missing_field", _codes(r.ops[0]))  # 缺 negative_list

    def test_chapter_card_full_ok(self):
        r = _run([self._style_ops(data={
            "chapter": 1, "positive_profile": {"tone": "冷"},
            "negative_list": [{"word": "仿佛", "alternative": "像", "severity": "warning"}]})],
            self._style_snap(), domain="style")
        self.assertEqual(_codes(r.ops[0]), [])

    def test_texture_unknown_key_fatal(self):
        r = _run([_op(action="update", target="texture_contracts",
                      data={"不存在的规矩": {"body": "x"}})],
                 self._style_snap(), domain="style")
        self.assertIn("unknown_contract_key", _codes(r.ops[0]))

    def test_texture_known_key_ok(self):
        r = _run([_op(action="update", target="texture_contracts",
                      data={"anti_pseudo_sensory": {"body": "少写假感官"}})],
                 self._style_snap(), domain="style")
        self.assertEqual(_codes(r.ops[0]), [])

    def test_sample_message_verbatim(self):
        r = _run([_op(action="intake", target="style_sample",
                      data={"content": "雾从海面爬上来，像一件湿透的斗篷。"})],
                 self._style_snap(), domain="style")
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["source"], "message")

    def test_sample_ai_fabrication_fatal(self):
        r = _run([_op(action="intake", target="style_sample",
                      data={"content": "AI 自创的文本不是作者原文"})],
                 self._style_snap(), domain="style")
        self.assertIn("sample_not_verbatim", _codes(r.ops[0]))

    def test_sample_chapter_slice_out_of_range(self):
        snap = self._style_snap()
        snap.chapters[0]["content_text"] = "很短"
        snap.chapters[0]["draft_text"] = ""
        r = _run([_op(action="intake", target="style_sample",
                      data={"chapter": 1, "start": 0, "length": 100})],
                 snap, domain="style")
        self.assertIn("sample_out_of_range", _codes(r.ops[0]))

    def test_sample_chapter_slice_ok(self):
        snap = self._style_snap()
        snap.chapters[0]["content_text"] = "雾从海面爬上来，像一件湿透的斗篷。"
        snap.chapters[0]["draft_text"] = ""
        r = _run([_op(action="intake", target="style_sample",
                      data={"chapter": 1, "start": 0, "length": 5})],
                 snap, domain="style")
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["source"], "chapter")


class OutlineDomainTest(unittest.TestCase):
    def test_outline_update_existing_chapter(self):
        r = _run([_op(action="update", target="chapter_outline",
                      data={"chapter": 2, "outline_text": "灯亮了",
                            "spine": {"intent": {"text": "揭灯", "source": "outline"}}})],
                 domain="outline")
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["chapter_id"], "ch-2")

    def test_outline_missing_chapter_fatal(self):
        r = _run([_op(action="update", target="chapter_outline",
                      data={"chapter_number": 9, "outline_text": "x"})],
                 domain="outline")
        self.assertIn("dangling_ref", _codes(r.ops[0]))

    def test_outline_chapter_id_alias(self):
        r = _run([_op(action="update", target="chapter_outline",
                      data={"chapter_id": "ch-1", "outline_text": "改写"})],
                 domain="outline")
        self.assertEqual(_codes(r.ops[0]), [])


class CanonTest(unittest.TestCase):
    def test_canon_update_by_label(self):
        r = _run([_op(action="update", target="canon_node", ref="小满目击惨案",
                      data={"canon_text": "[private]补充细节"})])
        self.assertEqual(_codes(r.ops[0]), [])
        self.assertEqual(r.ops[0].intent["canon_id"], "c-1")

    def test_canon_soft_ref_dangling_warning(self):
        r = _run([_op(action="create", target="canon_node",
                      data={"label": "新条目", "ref_type": "entity",
                            "ref_id": str(uuid.uuid4())})])
        self.assertIn("soft_ref_dangling", _codes(r.ops[0]))
        self.assertFalse(r.ops[0].has_error)

    def test_canon_soft_ref_bad_type_fatal(self):
        r = _run([_op(action="create", target="canon_node",
                      data={"label": "新条目", "ref_type": "chapter"})])
        self.assertIn("invalid_value", _codes(r.ops[0]))




class StaticConstraintTest(unittest.TestCase):
    """终审 8：关键字段静态约束（preview 标错，不留到 flush）。"""

    def test_entity_importance_bounds(self):
        r = _run([_op(ref="小满", data={"importance": 11})])
        self.assertIn("invalid_value", _codes(r.ops[0]))
        r2 = _run([_op(ref="小满", data={"aliases": "满仔"})])
        self.assertIn("invalid_value", _codes(r2.ops[0]))

    def test_event_negative_time_fatal(self):
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "custom", "time": -1})])
        self.assertIn("invalid_event_time", _codes(r.ops[0]))

    def test_relation_static_false_requires_event_ref_create(self):
        r = _run([_op(action="create", target="relation",
                      data={"source": "小满", "target": "老陈",
                            "relation_type": "custom", "static": False})])
        self.assertIn("relation_requires_anchor", _codes(r.ops[0]))

    def test_relation_static_false_update_merges_current(self):
        snap = _snap()
        real_rel = str(uuid.uuid4())
        snap.relations = [{"id": real_rel, "source_entity_id": "e-xm",
                           "target_entity_id": "e-lc1", "relation_type": "custom",
                           "label": "", "affinity": None, "note": "", "static": True,
                           "event_ref": None}]
        # 现值 static=True 无锚：update 拨到 false 且不带 event_ref → fatal
        r = _run([_op(action="update", target="relation", ref=real_rel,
                      data={"static": False})], snap)
        self.assertIn("relation_requires_anchor", _codes(r.ops[0]))
        # 带锚则通过（锚事件用真实 UUID——event_ref 只收 UUID）
        real_ev = str(uuid.uuid4())
        snap.events[0]["id"] = real_ev
        r2 = _run([_op(action="update", target="relation", ref=real_rel,
                       data={"static": False, "event_ref": real_ev})], snap)
        self.assertEqual(_codes(r2.ops[0]), [])

    def test_relation_affinity_bounds(self):
        r = _run([_op(action="create", target="relation",
                      data={"source": "小满", "target": "老陈",
                            "relation_type": "x", "affinity": 200})])
        self.assertIn("invalid_value", _codes(r.ops[0]))

    def test_expectation_payoff_chapter_dangling(self):
        r = _run([_op(action="create", target="expectation",
                      data={"description": "灯", "expected_payoff_chapter": 9})])
        self.assertIn("dangling_ref", _codes(r.ops[0]))

    def test_expectation_tension_bounds(self):
        r = _run([_op(action="create", target="expectation",
                      data={"description": "灯", "current_tension": 11})])
        self.assertIn("invalid_value", _codes(r.ops[0]))

    def test_canon_reveal_chapter_must_exist(self):
        r = _run([_op(action="create", target="canon_node",
                      data={"label": "x", "expected_reveal_chapter": 99})])
        self.assertIn("dangling_ref", _codes(r.ops[0]))

    def test_spine_shape(self):
        r = _run([_op(action="update", target="chapter_outline",
                      data={"chapter": 1, "spine": {"intent": {"no_text": 1}}})],
                 domain="outline")
        self.assertIn("invalid_value", _codes(r.ops[0]))

    def test_negative_list_structure(self):
        r = _run([_op(action="update", target="style_card",
                      data={"negative_list": [{"word": ""}]})],
                 _snap(), domain="style")
        self.assertIn("invalid_value", _codes(r.ops[0]))

    def test_map_scale_merge_refs_cap_and_modes(self):
        base = {"refs": [{"ax": 0, "ay": 0, "bx": 1, "by": 1, "days_foot": 1,
                          "label": f"L{i}"} for i in range(4)]}
        snap = _snap()
        snap.book["map_scale"] = dict(base)
        r = _run([_op(action="merge", target="map_scale", data={"refs": [
            {"ax": 0, "ay": 0, "bx": 1, "by": 1, "days_foot": 2, "label": "新锚"},
            {"ax": 0, "ay": 0, "bx": 2, "by": 2, "days_foot": 3, "label": "又锚"},
        ]})], snap)
        self.assertIn("map_scale_invalid", _codes(r.ops[0]))  # 4-0+2=6 > 5
        r2 = _run([_op(action="update", target="map_scale",
                       data={"modes": {"walk": -1}})], _snap())
        self.assertIn("map_scale_invalid", _codes(r2.ops[0]))

    def test_coronation_is_character_event(self):
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "coronation", "time": 1,
                            "participants": ["小满"]})])
        it = r.ops[0].intent
        self.assertEqual(it["payload"].get("character_ids"), ["e-xm"])
        self.assertNotIn("faction_id", it["payload"])

    def test_ledger_key_deterministic(self):
        ops = [_op(action="create", target="plot_ledger", data={"content": "同一段内容"})]
        k1 = _run(ops).ops[0].intent["fields"]["ledger_key"]
        k2 = _run([_op(action="create", target="plot_ledger", data={"content": "同一段内容"})]).ops[0].intent["fields"]["ledger_key"]
        self.assertEqual(k1, k2)  # 同书+同 op_id+同内容 → 完全一致
        k3 = _run([_op(action="create", target="plot_ledger", data={"content": "另一段"})]).ops[0].intent["fields"]["ledger_key"]
        self.assertNotEqual(k1, k3)


class OverlayCleanupWarningTest(unittest.TestCase):
    def test_location_delete_warns_overlay(self):
        snap = _snap()
        snap.canon_nodes.append({"id": "c-2", "type": "place", "label": "铺下密室",
                                 "canon_text": "", "public_text": "", "visibility": "public",
                                 "tags": [], "reveal_plan": "", "expected_reveal_chapter": None,
                                 "ref_type": "location", "ref_id": "l-smith"})
        r = _run([_op(action="update", target="world_location", ref="铁匠铺",
                      data={"parent": None}),
                  _op(2, action="delete", target="world_location", ref="海岬镇")], snap)
        # 铁匠铺脱钩后海岬镇无子级；但铁匠铺自身删除才有 overlay——直接删铁匠铺：
        r2 = _run([_op(action="delete", target="world_location", ref="铁匠铺")], snap)
        codes = _codes(r2.ops[0])
        self.assertIn("overlay_cleanup", codes)


class WorldDiffTest(unittest.TestCase):
    """终审 1：before 必须带当前 relations；疆域/地点存废 diff。"""

    def test_existing_relation_not_reported_new(self):
        snap = _snap()
        snap.relations = [{"id": "r-1", "source_entity_id": "e-xm",
                           "target_entity_id": "e-lc1", "relation_type": "friend",
                           "label": "同乡", "affinity": None, "note": "",
                           "static": True, "event_ref": None}]
        from backend.services.setting_chat import differ

        r = _run([_op(action="create", target="world_entity",
                      data={"name": "阿七", "entity_type": "character"})], snap)
        diff = differ.build_world_diff(r, snap)
        self.assertEqual([w.kind for w in diff if w.kind == "relation"], [])

    def test_delete_relation_reports_only_that_edge(self):
        """删除一条既有关系 → 仅报该边移除；其他存量边不误报新增/移除。"""
        from backend.services.setting_chat import differ

        r_keep, r_drop = str(uuid.uuid4()), str(uuid.uuid4())
        snap = _snap()
        snap.relations = [
            {"id": r_keep, "source_entity_id": "e-xm", "target_entity_id": "e-lc1",
             "relation_type": "friend", "label": "同乡", "affinity": None, "note": "",
             "static": True, "event_ref": None},
            {"id": r_drop, "source_entity_id": "e-lc1", "target_entity_id": "e-lc2",
             "relation_type": "rival", "label": "对头", "affinity": None, "note": "",
             "static": True, "event_ref": None},
        ]
        r = _run([_op(action="delete", target="relation", ref=r_drop)], snap)
        self.assertEqual(_codes(r.ops[0]), [])
        diff = differ.build_world_diff(r, snap)
        rel = [w for w in diff if w.kind == "relation"]
        self.assertEqual(len(rel), 1)
        self.assertIsNone(rel[0].after)  # 移除（非新增）
        self.assertEqual(rel[0].before["type"], "rival")

    def test_new_relation_reported(self):
        from backend.services.setting_chat import differ

        snap = _snap()
        snap.entities = [e for e in snap.entities if e["name"] != "老陈"][:1] + \
            [e for e in snap.entities if e["name"] == "小满"]
        r = _run([_op(action="create", target="relation",
                      data={"source": "小满", "target": "e-lc1",
                            "relation_type": "friend", "label": "同乡"})], snap)
        # e-lc1 非 UUID 非名字会悬空——直接用小满 vs 唯一化后的老陈
        snap2 = _snap()
        snap2.entities = [e for e in snap2.entities
                          if e["name"] != "老陈" or e["id"] == "e-lc1"]
        r2 = _run([_op(action="create", target="relation",
                       data={"source": "小满", "target": "老陈",
                             "relation_type": "friend", "label": "同乡"})], snap2)
        diff = differ.build_world_diff(r2, snap2)
        self.assertTrue(any(w.kind == "relation" and w.after for w in diff))

    def test_territory_and_location_impacts(self):
        from backend.services.setting_chat import differ

        snap = _snap()
        snap.entities[0]["entity_type"] = "faction"
        r = _run([_op(action="append", target="world_event",
                      data={"event_type": "territory_change", "time": 100,
                            "participants": ["小满"],
                            "payload": {"polygon": [[0, 0], [1, 1]]}}),
                  _op(2, action="append", target="world_event",
                      data={"event_type": "destroy", "time": 100,
                            "location": "铁匠铺"})], snap)
        diff = differ.build_world_diff(r, snap)
        kinds = {w.kind for w in diff}
        self.assertIn("territory", kinds)
        self.assertIn("location", kinds)


if __name__ == "__main__":
    unittest.main()
