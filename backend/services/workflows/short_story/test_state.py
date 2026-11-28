# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇状态/预算/接缝纯逻辑对拍。

对拍口径：锁 normalize_plan 确定性预算（和恒等/末场预留/字段透传/
target_chars 键）、normalize_contract 不丢作者字段、checkpoint 语义
（空稿仅对全新 run 合法）、HTML 转义与追加接缝。改 state.py 前先跑本文件。
"""
import copy

import pytest

from backend.services.workflows.short_story import state as S


# ============================================================
# validate_brief
# ============================================================

class TestValidateBrief:
    def test_minimal(self):
        out = S.validate_brief({"premise": "灯塔与雾", "target_chars": 8000})
        assert out == {"premise": "灯塔与雾", "target_chars": 8000}

    def test_ai_freedom_list(self):
        out = S.validate_brief({
            "premise": "p", "target_chars": 6000,
            "ai_freedom": ["结局可自由发挥", " 可加支线 "],
        })
        assert out["ai_freedom"] == ["结局可自由发挥", "可加支线"]

    def test_ai_freedom_string_still_works(self):
        out = S.validate_brief({"premise": "p", "target_chars": 6000, "ai_freedom": "自由"})
        assert out["ai_freedom"] == "自由"

    @pytest.mark.parametrize("bad", [
        {"target_chars": 8000},                                  # 缺 premise
        {"premise": "p"},                                        # 缺 target
        {"premise": "p", "target_chars": 5999},                  # 下界
        {"premise": "p", "target_chars": 20001},                 # 上界
        {"premise": "  ", "target_chars": 8000},                 # 空梗概
    ])
    def test_rejects(self, bad):
        with pytest.raises(ValueError):
            S.validate_brief(bad)


# ============================================================
# normalize_plan：确定性预算 + 字段契约
# ============================================================

class TestNormalizePlan:
    def _scenes(self, n, budget=1500, **extra):
        return [
            {"id": f"s{i}", "title": f"场{i}", "goal": "g",
             "beats": ["b"], "budget_chars": budget, **extra}
            for i in range(1, n + 1)
        ]

    def test_sum_always_equals_target(self):
        for target in (6000, 7777, 20000):
            plan = S.normalize_plan({"scenes": self._scenes(5)}, target)
            budgets = [s["target_chars"] for s in plan["scenes"]]
            assert sum(budgets) == target
            assert all("budget_chars" not in s for s in plan["scenes"])

    def test_final_scene_reserve(self):
        plan = S.normalize_plan({"scenes": self._scenes(6, budget=3000)}, 8000)
        final = plan["scenes"][-1]["target_chars"]
        assert final >= int(8000 * S.FINAL_SCENE_MIN_RATIO)

    def test_scene_ids_unique_even_if_llm_duplicates(self):
        raw = [{"id": "same", "budget_chars": 1000, "title": "a"},
               {"id": "same", "budget_chars": 1000, "title": "b"},
               {"budget_chars": 1000, "title": "c"}]  # 缺 id
        plan = S.normalize_plan({"scenes": raw}, 6000)
        ids = [s["id"] for s in plan["scenes"]]
        assert len(ids) == len(set(ids))
        assert ids == ["scene_1", "scene_2", "scene_3"]

    def test_scene_count_bounds(self):
        # 超长截断到 MAX_SCENES
        plan = S.normalize_plan({"scenes": self._scenes(30)}, 20000)
        assert len(plan["scenes"]) == S.MAX_SCENES
        assert sum(s["target_chars"] for s in plan["scenes"]) == 20000
        # 过少报错
        with pytest.raises(ValueError):
            S.normalize_plan({"scenes": self._scenes(1)}, 6000)

    def test_per_scene_budget_bounded(self):
        raw = [{"budget_chars": 99999, "title": "a"}, {"budget_chars": 0, "title": "b"},
               {"budget_chars": 0, "title": "c"}]
        plan = S.normalize_plan({"scenes": raw}, 6000)
        for s in plan["scenes"]:
            assert S.MIN_SCENE_BUDGET <= s["target_chars"] <= S.MAX_SCENE_BUDGET
        assert sum(s["target_chars"] for s in plan["scenes"]) == 6000

    def test_passthrough_scene_fields(self):
        raw = [{
            "id": "x1", "title": "雨夜", "goal": "相遇", "beats": ["相遇"],
            "budget_chars": 3000,
            "pov": "第三人称", "entry_state": "落魄", "exit_state": "起疑",
            "must_include": ["钥匙"], "withhold": ["真凶身份"],
            "scene_type": "dialogue", "unknown_future_field": {"k": 1},
        }, {
            "id": "x2", "title": "天晴", "goal": "收束", "target_chars": 3000,
        }]
        plan = S.normalize_plan({"scenes": raw, "note": "meta"}, 6000)
        s1 = plan["scenes"][0]
        for field in ("pov", "entry_state", "exit_state", "must_include",
                      "withhold", "scene_type", "unknown_future_field"):
            assert field in s1, field
        # target_chars 输入键也被接受
        assert "target_chars" in plan["scenes"][1]
        # plan 顶层元数据保留
        assert plan["note"] == "meta"

    def test_llm_budget_ratios_respected(self):
        # 原始预算 3:1 → 归一后仍大致 3:1（末场预留优先扣）
        raw = [{"budget_chars": 3000, "title": "a"}, {"budget_chars": 1000, "title": "b"},
               {"budget_chars": 1000, "title": "c"}]
        plan = S.normalize_plan({"scenes": raw}, 8000)
        b = [s["target_chars"] for s in plan["scenes"]]
        assert b[0] > b[1]  # 比例关系保留

    # ---- 内容卡（剧情地图工作台 MVP）----

    def test_content_cards_passthrough_and_beats_sync(self):
        """新 prepare 透传：卡片原样进 plan，beats 由卡片派生（卡片是唯一权威）。"""
        cards = [
            {"id": "card_01_01", "kind": "plot", "title": "林尘发现密信",
             "summary": "林尘认出旧友留下的联络暗号",
             "participants": [{"name": "林尘", "action": "发现密信并辨认暗号"},
                              {"name": "旧友", "action": "试图隐瞒"}],
             "change": "担保与信任 → 信任出现裂缝", "function": "让下一场求情成立",
             "preserve": ["密信内容", "林尘没有立即声张"]},
            {"id": "card_01_02", "kind": "atmosphere", "title": "雾漫石阶"},
            {"kind": "transition", "title": "天亮", "summary": "视角转到守塔人"},
            {"kind": "reaction", "title": "林尘的犹豫", "participants": ["林尘：攥紧信纸"]},
        ]
        raw = [{"id": "s1", "title": "雨夜", "goal": "相遇", "beats": ["LLM 自己写的旧要点"],
                "content_cards": cards, "budget_chars": 3000},
               {"id": "s2", "title": "天晴", "goal": "收束", "beats": ["收束要点"], "budget_chars": 3000}]
        plan = S.normalize_plan({"scenes": raw}, 6000)
        s1, s2 = plan["scenes"]
        out = s1["content_cards"]
        assert [c["kind"] for c in out] == ["plot", "atmosphere", "transition", "reaction"]
        assert out[0]["participants"] == [{"name": "林尘", "action": "发现密信并辨认暗号"},
                                          {"name": "旧友", "action": "试图隐瞒"}]
        assert out[0]["preserve"] == ["密信内容", "林尘没有立即声张"]
        assert out[0]["change"] == "担保与信任 → 信任出现裂缝"
        assert out[3]["participants"] == [{"name": "林尘", "action": "攥紧信纸"}]
        # LLM 的旧 beats 被卡片派生的 beats 取代
        assert s1["beats"] == [
            "林尘发现密信：林尘认出旧友留下的联络暗号（林尘：发现密信并辨认暗号；旧友：试图隐瞒）",
            "氛围·雾漫石阶",
            "过渡·天亮：视角转到守塔人",
            "反应·林尘的犹豫（林尘：攥紧信纸）",
        ]
        # 不带卡的场：beats 原样、不注入任何卡片（不编造氛围/反应）
        assert "content_cards" not in s2
        assert s2["beats"] == ["收束要点"]

    def test_legacy_scene_without_cards_falls_back_to_beats_untouched(self):
        """旧 run（无 content_cards）从 beats 回退：normalize 不改 beats、不造其他类型。"""
        raw = [{"title": "a", "beats": ["要点一", "要点二"], "budget_chars": 3000},
               {"title": "b", "beats": ["x"], "budget_chars": 3000}]
        plan = S.normalize_plan({"scenes": raw}, 6000)
        for s in plan["scenes"]:
            assert "content_cards" not in s
        assert plan["scenes"][0]["beats"] == ["要点一", "要点二"]
        # 非列表的垃圾值也按「无卡」处理，不动 beats
        raw2 = [{"title": "a", "beats": ["要点"], "content_cards": "garbage", "budget_chars": 3000},
                {"title": "b", "budget_chars": 3000}]
        plan2 = S.normalize_plan({"scenes": raw2}, 6000)
        assert "content_cards" not in plan2["scenes"][0]
        assert plan2["scenes"][0]["beats"] == ["要点"]

    def test_explicit_empty_cards_clears_beats(self):
        """作者把一场的卡删光（显式空列表）：beats 同步为空——卡片与 beats 一致。"""
        raw = [{"title": "a", "beats": ["旧要点"], "content_cards": [], "budget_chars": 3000},
               {"title": "b", "budget_chars": 3000}]
        plan = S.normalize_plan({"scenes": raw}, 6000)
        assert plan["scenes"][0]["content_cards"] == []
        assert plan["scenes"][0]["beats"] == []

    def test_four_kinds_empty_fields_and_unknown_fields(self):
        cards = S.normalize_content_cards([
            {"kind": "plot", "title": "推进卡"},
            {"kind": "reaction", "title": "反应卡", "summary": "  ", "change": None},
            {"kind": "atmosphere", "title": "氛围卡", "unknown_field": {"k": 1}, "note": "保留我"},
            {"kind": "transition", "title": "过渡卡", "preserve": ["", "  ", "时间跳到次日", "时间跳到次日"]},
            {"kind": "climax", "title": "未知类型按推进"},
            {"kind": "plot", "summary": "没有标题的卡取摘要当标题"},
            {"kind": "plot"},
            42,
            "纯字符串卡",
        ], scene_no=2)
        assert [c["kind"] for c in cards] == [
            "plot", "reaction", "atmosphere", "transition", "plot", "plot", "plot",
        ]
        # 空字段不落键
        assert set(cards[0].keys()) == {"id", "kind", "title"}
        assert set(cards[1].keys()) == {"id", "kind", "title"}
        # 未知字段原样透传
        assert cards[2]["unknown_field"] == {"k": 1} and cards[2]["note"] == "保留我"
        # preserve 去空去重
        assert cards[3]["preserve"] == ["时间跳到次日"]
        assert cards[5]["title"] == "没有标题的卡取摘要当标题"
        assert "summary" not in cards[5]  # 摘要与标题相同不重复落
        assert cards[6]["title"] == "纯字符串卡"
        # id 重排：card_{场:02d}_{原列表下标+1:02d}（空卡不占号但保留原位序）
        assert cards[0]["id"] == "card_02_01" and cards[6]["id"] == "card_02_09"
        # 同 id 去重：保留首个，后者重排
        dup = S.normalize_content_cards([{"id": "c", "title": "a"}, {"id": "c", "title": "b"}], 1)
        assert [c["id"] for c in dup] == ["c", "card_01_02"]
        # 非列表/None → 空
        assert S.normalize_content_cards(None) == [] and S.normalize_content_cards(42) == []

    def test_single_dict_cards_wrapped(self):
        cards = S.normalize_content_cards({"kind": "plot", "title": "单卡"}, 3)
        assert cards == [{"id": "card_03_01", "kind": "plot", "title": "单卡"}]

    def test_cards_affect_contract_fingerprint(self):
        """编辑地图必须真实改变方案指纹（试写确认后改卡=旧试写作废）。"""
        base = {"scenes": [{"title": "a", "beats": ["b"], "budget_chars": 3000},
                           {"title": "b", "budget_chars": 3000}]}
        with_cards = S.normalize_plan({"scenes": [
            {"title": "a", "beats": ["b"], "budget_chars": 3000, "content_cards": []},
            {"title": "b", "budget_chars": 3000}]}, 6000)
        assert S.contract_fingerprint({}, base) != S.contract_fingerprint({}, with_cards)


# ============================================================
# normalize_contract：不丢作者字段
# ============================================================

class TestNormalizeContract:
    def test_preserves_unknown_and_structured_fields(self):
        contract = {
            "title": "灯塔", "premise": "p", "pov": "第三",
            "protagonist": {"name": "明姐", "want": "守塔"},
            "conflict": ["人与海"],
            "setting": "海岬镇",
            "ai_freedom": ["可改支线"],
            "must_include": ["灯亮"], "forbidden": ["梦境收尾"],
            "characters": [{"name": "小满", "role": "学生"}],
            "questions": ["结局要圆还是要憾？"],
        }
        out = S.normalize_contract(contract)
        for key in contract:
            assert key in out, key
        assert out["protagonist"]["name"] == "明姐"

    def test_strips_empty_values(self):
        out = S.normalize_contract({"title": "t", "empty_str": "", "none": None,
                                    "empty_list": [], "blank": "  "})
        assert out == {"title": "t"}

    def test_rejects_non_dict(self):
        with pytest.raises(ValueError):
            S.normalize_contract("合同")


# ============================================================
# prepare 输出解析
# ============================================================

class TestParsePrepareOutput:
    def _payload(self):
        return ('{"story_contract": {"premise": "p"}, '
                '"plan": {"scenes": [{"title": "a"}]}, "questions": ["q"]}')

    def test_plain_json(self):
        assert S.parse_prepare_output(self._payload())["questions"] == ["q"]

    def test_fenced_json(self):
        assert S.parse_prepare_output("```json\n" + self._payload() + "\n```") is not None

    def test_garbage_returns_none(self):
        assert S.parse_prepare_output("这不是 JSON") is None
        assert S.parse_prepare_output('{"plan": {}}') is None  # 缺 contract
        assert S.parse_prepare_output("") is None


# ============================================================
# HTML 接缝与检查点
# ============================================================

class TestHtmlSeam:
    def test_escapes_special_chars(self):
        html = S.scene_text_to_html("a < b & c")
        assert "&lt;" in html and "&amp;" in html
        assert "<" not in html.replace("<p>", "").replace("<br>", "").replace("</p>", "")

    def test_paragraph_split_and_br(self):
        html = S.scene_text_to_html("第一段\n第二行\n\n第二段")
        assert html.count("<p>") == 2
        assert "<br>" in html

    def test_append_seam(self):
        assert S.append_scene_html(None, "<p>a</p>") == "<p>a</p>"
        assert S.append_scene_html("", "<p>a</p>") == "<p>a</p>"
        assert S.append_scene_html("<p>a</p>", "<p>b</p>") == "<p>a</p>\n<p>b</p>"
        # 空追加不产生脏接缝
        assert S.append_scene_html("<p>a</p>", "  ") == "<p>a</p>"

    def test_count_chars_ignores_tags(self):
        assert S.count_chars("<p>雾来了。</p>") == 4


class TestCheckpoint:
    def test_fresh_run_empty_draft_ok(self):
        assert S.checkpoint_matches(S.new_story_state(), "") is True
        assert S.checkpoint_matches(S.new_story_state(), None) is True

    def test_progress_plus_empty_draft_is_conflict(self):
        # 作者删光正文 ≠ 回到起点
        state = S.record_scene_done(
            S.new_story_state(), "scene_1", sample_ids=[], attempts=1,
            chars=500, summary="s", new_hash=S.content_hash("<p>x</p>"),
            scene_index=1,
        )
        assert S.checkpoint_matches(state, "") is False

    def test_matching_hash_ok_and_mismatch_rejected(self):
        content = "<p>正文</p>"
        state = S.record_scene_done(
            S.new_story_state(), "scene_1", sample_ids=[], attempts=1,
            chars=2, summary="s", new_hash=S.content_hash(content), scene_index=1,
        )
        assert S.checkpoint_matches(state, content) is True
        assert S.checkpoint_matches(state, content + "<p>作者加的</p>") is False


class TestStoryStateRecords:
    def test_record_scene_done_accumulates(self):
        state = S.new_story_state()
        state = S.record_scene_done(
            state, "scene_1", sample_ids=["s1"], attempts=2, chars=100,
            summary="第一场", new_hash="h1", scene_index=1,
        )
        assert state["scenes"]["scene_1"]["attempts"] == 2
        assert state["scene_summaries"] == ["第一场"]
        assert state["generated_chars"] == 100
        assert state["checkpoint"] == {"scene_index": 1, "content_hash": "h1"}
        assert S.remaining_budget(6000, 100) == 5900


class TestContractFingerprint:
    def test_fingerprint_order_insensitive_but_content_sensitive(self):
        c1 = {"premise": "p", "ending": "e"}
        c2 = {"ending": "e", "premise": "p"}
        assert S.contract_fingerprint(c1, {"scenes": []}) == \
            S.contract_fingerprint(c2, {"scenes": []})
        assert S.contract_fingerprint(c1, {"scenes": []}) != \
            S.contract_fingerprint({"premise": "p2", "ending": "e"}, {"scenes": []})


class TestShortSceneTextureContract:
    """short_scene 档显式接入质感契约；旧模式渲染零变化（stitch/continue 不变、
    burst/open/outline 仍为空）。"""

    def test_mode_gating(self):
        from backend.services.style.texture_contracts import render_texture_contract

        ss = render_texture_contract("anti_pseudo_sensory", "short_scene", None)
        assert ss and "白描" in ss or "绝对禁止" in ss  # 渲染了契约块
        stitch = render_texture_contract("anti_pseudo_sensory", "stitch", None)
        assert stitch == ss  # 与 stitch 同文（系统默认无覆盖时）
        assert render_texture_contract("anti_pseudo_sensory", "burst", None) == ""
        assert render_texture_contract("anti_pseudo_sensory", "open", None) == ""
        assert render_texture_contract("anti_pseudo_sensory", "outline", None) == ""

    def test_book_override_applies_to_short_scene(self):
        from backend.services.style.texture_contracts import render_texture_contract

        overrides = {"anti_pseudo_sensory": {"body": "本书规矩。"}}
        assert "本书规矩。" in render_texture_contract(
            "anti_pseudo_sensory", "short_scene", overrides)


# ============================================================
# 原文偏移（剧情地图按场定位）与局部修订候选状态
# ============================================================

class TestSceneHtmlRange:
    def test_range_matches_append_seam(self):
        """偏移 = 追加后全文里的 [start, end)，content[start:end] 正是该场 HTML。"""
        s1 = S.scene_text_to_html("第一场。\n\n第二段")
        s2 = S.scene_text_to_html("第二场。")
        assert S.scene_html_range("", s1) == (0, len(s1))
        full1 = S.append_scene_html("", s1)
        start, end = S.scene_html_range(full1, s2)
        full2 = S.append_scene_html(full1, s2)
        assert full2[start:end] == s2
        assert full2[:start] == full1 + "\n"  # 先前场不动（只多一个接缝换行）
        # 已有正文带首尾空白：与 append 同一套 strip 规则
        start, end = S.scene_html_range("  <p>x</p>  ", s2)
        assert S.append_scene_html("  <p>x</p>  ", s2)[start:end] == s2
        # 空场：零宽范围
        assert S.scene_html_range("<p>a</p>", "  ") == (len("<p>a</p>"), len("<p>a</p>"))

    def test_record_scene_done_stores_offsets_only_when_valid(self):
        state = S.record_scene_done(
            S.new_story_state(), "scene_1", sample_ids=[], attempts=1, chars=3,
            summary="s", new_hash="h", scene_index=1, html_start=0, html_end=11,
        )
        assert state["scenes"]["scene_1"]["html_start"] == 0
        assert state["scenes"]["scene_1"]["html_end"] == 11
        # 旧 run：不传偏移 → 无键
        legacy = S.record_scene_done(
            S.new_story_state(), "scene_1", sample_ids=[], attempts=1, chars=3,
            summary="s", new_hash="h", scene_index=1,
        )
        assert "html_start" not in legacy["scenes"]["scene_1"]
        # 倒置范围不落
        bad = S.record_scene_done(
            S.new_story_state(), "scene_1", sample_ids=[], attempts=1, chars=3,
            summary="s", new_hash="h", scene_index=1, html_start=5, html_end=2,
        )
        assert "html_start" not in bad["scenes"]["scene_1"]

    def test_read_scene_html_degrades_without_offsets(self):
        content = "<p>一场</p>\n<p>二场</p>"
        assert S.read_scene_html(content, {"html_start": 0, "html_end": 9}) == "<p>一场</p>"
        assert S.read_scene_html(content, {"status": "done"}) is None      # 旧 run 无偏移
        assert S.read_scene_html(content, {"html_start": "0", "html_end": 4}) is None
        assert S.read_scene_html(content, {"html_start": 0, "html_end": 999}) is None  # 越界
        assert S.read_scene_html(content, {"html_start": 9, "html_end": 3}) is None   # 倒置
        assert S.read_scene_html(content, None) is None
        assert S.read_scene_html(None, {"html_start": 0, "html_end": 0}) == ""

    def test_scene_html_to_plain_round_trips(self):
        html = '<p>a &lt; b &amp; c<br>第二行</p>\n<p>第二段 "引号"</p>'
        plain = S.scene_html_to_plain(html)
        assert "&lt;" not in plain and "< b & c" in plain
        assert S.scene_text_to_html(plain) == html


class TestRevisionState:
    def _state_with_three_scenes(self):
        h1, h2, h3 = (S.scene_text_to_html(t) for t in ("一场。", "二场。", "三场。"))
        c1 = S.append_scene_html("", h1)
        c2 = S.append_scene_html(c1, h2)
        c3 = S.append_scene_html(c2, h3)
        state = S.new_story_state()
        r1, r2, r3 = (S.scene_html_range("", h1), S.scene_html_range(c1, h2),
                      S.scene_html_range(c2, h3))
        state = S.record_scene_done(
            state, "scene_1", sample_ids=[], attempts=1, chars=3, summary="摘一",
            new_hash=S.content_hash(c1), scene_index=1,
            html_start=r1[0], html_end=r1[1])
        state = S.record_scene_done(
            state, "scene_2", sample_ids=[], attempts=1, chars=3, summary="摘二",
            new_hash=S.content_hash(c2), scene_index=2,
            html_start=r2[0], html_end=r2[1])
        state = S.record_scene_done(
            state, "scene_3", sample_ids=[], attempts=1, chars=3, summary="摘三",
            new_hash=S.content_hash(c3), scene_index=3,
            html_start=r3[0], html_end=r3[1])
        return state, c3, h2

    def _pending(self, state, content, scene_id="scene_2", idx=2, candidate="二场改短。"):
        rec = state["scenes"][scene_id]
        return S.new_revision(
            scene_id=scene_id, scene_index=idx, mode="tighten", instruction="别重复解释",
            original_html=S.read_scene_html(content, rec),
            html_start=rec["html_start"], html_end=rec["html_end"],
            base_content_hash=S.content_hash(content), candidate_plain=candidate,
        )

    def test_upsert_pending_replaces_same_scene_and_keeps_one(self):
        state, content, _ = self._state_with_three_scenes()
        state = S.upsert_pending_revision(state, self._pending(state, content))
        state = S.upsert_pending_revision(
            state, self._pending(state, content, candidate="二场再改。"))
        pend = [r for r in state["revisions"] if r["status"] == S.REVISION_PENDING]
        assert len(pend) == 1 and pend[0]["candidate_text"] == "二场再改。"
        assert S.pending_revision(state, "scene_2")["candidate_text"] == "二场再改。"
        assert S.pending_revision(state, "scene_1") is None

    def test_apply_shifts_only_later_scenes_and_recomputes(self):
        state, content, _ = self._state_with_three_scenes()
        before = {k: dict(v) for k, v in state["scenes"].items()}
        record = self._pending(state, content, candidate="二场改得更长更长更长。")
        state = S.upsert_pending_revision(state, record)
        rec = state["scenes"]["scene_2"]
        new_content = content[:rec["html_start"]] + record["candidate_html"] + content[rec["html_end"]:]
        delta = len(record["candidate_html"]) - len(record["original_html"])
        assert delta > 0
        state = S.apply_revision_to_state(
            state, record, new_content_html=new_content, summary="新摘要")
        s1, s2, s3 = (state["scenes"][k] for k in ("scene_1", "scene_2", "scene_3"))
        # 先前场不动
        assert (s1["html_start"], s1["html_end"]) == (before["scene_1"]["html_start"], before["scene_1"]["html_end"])
        # 目标场：start 不变、end=候选长度；chars 按候选重算；摘要更新
        assert s2["html_start"] == before["scene_2"]["html_start"]
        assert s2["html_end"] == s2["html_start"] + len(record["candidate_html"])
        assert s2["chars"] == S.count_chars(record["candidate_html"])
        assert s2["summary"] == "新摘要"
        assert state["scene_summaries"][1] == "新摘要"
        # 后续场：整体平移 delta
        assert s3["html_start"] == before["scene_3"]["html_start"] + delta
        assert s3["html_end"] == before["scene_3"]["html_end"] + delta
        # 新全文里按偏移取回的正是各场 HTML
        assert new_content[s2["html_start"]:s2["html_end"]] == record["candidate_html"]
        assert new_content[s3["html_start"]:s3["html_end"]] == S.scene_text_to_html("三场。")
        # generated_chars 按新全文重算；checkpoint hash 同步；scene_index 不动
        assert state["generated_chars"] == S.count_chars(new_content)
        assert state["checkpoint"]["content_hash"] == S.content_hash(new_content)
        assert state["checkpoint"]["scene_index"] == 3
        # 记录置 applied、不可再采纳；local_revision 标未重检
        assert S.pending_revision(state, "scene_2") is None
        applied = [r for r in state["revisions"] if r["status"] == S.REVISION_APPLIED]
        assert len(applied) == 1 and applied[0]["applied_at"]
        lr = state["local_revision"]
        assert lr["needs_recheck"] is True and lr["applied_scenes"] == ["第 2 场"]
        assert "未重新做整篇检查" in lr["note"]
        # 偏移连续覆盖全文且首尾相接
        assert s1["html_end"] < s2["html_start"] < s2["html_end"] < s3["html_start"]

    def test_remove_pending_only_drops_candidate(self):
        state, content, _ = self._state_with_three_scenes()
        snapshot = copy.deepcopy(state)
        record = self._pending(state, content)
        state = S.upsert_pending_revision(state, record)
        state, removed = S.remove_pending_revision(state, "scene_2")
        assert removed["id"] == record["id"]
        assert state["revisions"] == []
        # 正文相关的一切（偏移/字数/hash/摘要）与候选前逐值相同
        assert state["scenes"] == snapshot["scenes"]
        assert state["generated_chars"] == snapshot["generated_chars"]
        assert state["checkpoint"] == snapshot["checkpoint"]
        assert S.remove_pending_revision(state, "scene_2")[1] is None

    def test_mark_report_recheck_flags_stale_verdict(self):
        report = {"metrics": {"chars": 100, "scenes_done": 3}, "warnings": [
            {"severity": "warning", "category": "length", "detail": "旧提醒"}], "llm_verdict": "pass"}
        out = S.mark_report_recheck(report, "采纳了 1 处局部修订，未重新做整篇检查")
        assert out["local_revision"] == {"needs_recheck": True, "note": "采纳了 1 处局部修订，未重新做整篇检查"}
        cats = [w["category"] for w in out["warnings"]]
        assert cats == ["length", "local_revision"]
        assert out["llm_verdict"] == "pass"  # 旧结论保留但已标注
        assert report["warnings"] == [{"severity": "warning", "category": "length", "detail": "旧提醒"}]  # 不改入参
        # 同类提醒只保留一条（按最新 note 更新）
        again = S.mark_report_recheck(out, "采纳了 2 处局部修订")
        assert [w["detail"] for w in again["warnings"] if w["category"] == "local_revision"] == ["采纳了 2 处局部修订"]
        # 无报告的 run 也能标
        assert S.mark_report_recheck(None, "x")["local_revision"]["needs_recheck"] is True

    def test_revision_summary_is_deterministic_and_labels_mode(self):
        assert S.revision_summary("  他 把 信 纸 攥 紧 。\n\n转身。", "tighten") == "收紧后：他 把 信 纸 攥 紧 。 转身。"
        assert S.revision_summary("", "expand") == "放慢后"
