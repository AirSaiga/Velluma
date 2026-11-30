# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""worldview_text 纯函数对拍——零 LLM/DB。"""

from types import SimpleNamespace

from backend.services.context.worldview_text import (
    MAX_GLOBAL_SYS_PROMPT_CHARS,
    MAX_WORLDVIEW_CHARS,
    build_worldview_text,
    truncate_setting_text,
)

TAIL = (
    "\n\n--- 以上世界观是你的创作背景，影响世界规则、物理法则、社会制度的描写。"
    "不许在正文里直接复述设定文本，让读者通过故事自然感受到。---"
)


def _book(global_sys_prompt="", worldview_settings=None):
    return SimpleNamespace(
        global_sys_prompt=global_sys_prompt,
        worldview_settings=worldview_settings,
    )


def test_truncate_setting_text_contract():
    assert truncate_setting_text(None, 10) == ""
    assert truncate_setting_text("", 10) == ""
    assert truncate_setting_text("  短文本  ", 10) == "短文本"
    assert truncate_setting_text("正好", 2) == "正好"
    assert truncate_setting_text("超出", 1) == "超…"
    assert truncate_setting_text(12345, 3) == "123…"


def test_empty_book_and_empty_settings():
    assert build_worldview_text(None) == ""
    assert build_worldview_text(_book()) == ""
    assert build_worldview_text(_book(global_sys_prompt="   ", worldview_settings={})) == ""
    assert build_worldview_text(_book(worldview_settings={"version": 1})) == ""


def test_global_sys_prompt_only_and_limit():
    out = build_worldview_text(_book(global_sys_prompt="甲" * 400))
    assert out == "甲" * MAX_GLOBAL_SYS_PROMPT_CHARS + "…" + TAIL


def test_items_standard_structure():
    out = build_worldview_text(
        _book(
            worldview_settings={
                "version": 1,
                "items": [
                    {"title": "地理", "content": "北境终年积雪。"},
                    {"title": "", "content": "王都临河而建。"},
                ],
            }
        )
    )
    assert out == "- 地理：北境终年积雪。\n- 王都临河而建。" + TAIL


def test_legacy_dict_structure():
    out = build_worldview_text(
        _book(
            worldview_settings={
                "version": 1,
                "国家": "雾国",
                "禁忌": "不可直呼真名。",
            }
        )
    )
    assert out == "- 国家：雾国\n- 禁忌：不可直呼真名。" + TAIL


def test_plain_string_and_json_string():
    assert build_worldview_text(_book(worldview_settings="一句话世界观")) == (
        "- 一句话世界观" + TAIL
    )

    json_text = '{"items":[{"title":"势力","content":"三方对峙。"}]}'
    assert build_worldview_text(_book(worldview_settings=json_text)) == (
        "- 势力：三方对峙。" + TAIL
    )


def test_malformed_json_string_falls_back_to_plain():
    raw = "{不是合法 JSON"
    out = build_worldview_text(_book(worldview_settings=raw))
    assert out == f"- {raw[:MAX_WORLDVIEW_CHARS]}" + TAIL


def test_total_length_truncation_and_ellipsis():
    global_sys = "设定" * 200
    items = [{"title": f"条目{i}", "content": "内容" * 50} for i in range(12)]
    body = (
        truncate_setting_text(global_sys, MAX_GLOBAL_SYS_PROMPT_CHARS)
        + "\n\n"
        + "\n".join(
            f"- 条目{i}：" + truncate_setting_text("内容" * 50, 80)
            for i in range(12)
        )
    )
    out = build_worldview_text(
        _book(global_sys_prompt=global_sys, worldview_settings={"items": items})
    )
    assert out == body[:MAX_WORLDVIEW_CHARS] + "…" + TAIL


def test_item_content_limit_80():
    content = "字" * 100
    out = build_worldview_text(
        _book(worldview_settings={"items": [{"title": "长条", "content": content}]})
    )
    assert out == f"- 长条：{'字' * 80}…" + TAIL
