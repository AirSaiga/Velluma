# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""场景块（稳定场景身份）纯函数对拍。

对拍口径（设计 03 §2.2–2.3 / 04 §2.3）：标识创建/读取/替换/移动/拆合往返；
富文本与 Unicode 原样；重复/嵌套/未闭合只报告不猜范围；未归属亲笔正文
照常列出、净化后一字不少；导出 Markdown 过程标识零残留。
"""
import html as _html

import pytest

from backend.services.story_graph import scene_blocks as SB

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
C = "33333333-3333-4333-8333-333333333333"


def _sec(nid, inner):
    return f'<section data-story-node-id="{nid}">{inner}</section>'


# ============================================================
# 解析与归属
# ============================================================

class TestParse:
    def test_empty_and_plain(self):
        assert SB.parse_scene_blocks(None).blocks == []
        assert SB.parse_scene_blocks("<p>亲笔</p>").blocks == []
        assert SB.scene_ids_in_order("<p>亲笔</p>") == []

    def test_single_and_order(self):
        html = _sec(A, "<p>一</p>") + "\n" + _sec(B, "<p>二</p><p>三</p>")
        assert SB.scene_ids_in_order(html) == [A, B]
        block, st = SB.unique_block(html, A)
        assert st["status"] == "ok" and block is not None
        assert SB.scene_inner(html, block) == "<p>一</p>"
        block_b, _ = SB.unique_block(html, B)
        assert SB.scene_inner(html, block_b) == "<p>二</p><p>三</p>"

    def test_attr_order_and_case_tolerant(self):
        html = f'<section class="x" DATA-STORY-NODE-ID="{A}"><p>一</p></SECTION>'
        assert SB.scene_ids_in_order(html) == [A]

    def test_section_without_id_is_transparent(self):
        html = f"<section><p>一</p></section>" + _sec(A, "<p>二</p>")
        idx = SB.parse_scene_blocks(html)
        assert [b.node_id for b in idx.blocks] == [A]
        assert idx.issues and idx.issues[0]["kind"] == "section_without_id"

    def test_duplicate_reported_not_guessed(self):
        html = _sec(A, "<p>一</p>") + _sec(A, "<p>二</p>")
        block, st = SB.unique_block(html, A)
        assert block is None and st == {"status": "duplicate", "count": 2}
        assert SB.replace_scene_inner(html, A, "<p>新</p>") is None

    def test_nested_reported(self):
        html = _sec(A, "<p>外</p>" + _sec(B, "<p>内</p>"))
        _ba, st_a = SB.unique_block(html, A)
        assert st_a["status"] == "ok"  # 外层容器本身唯一
        block_b, st_b = SB.unique_block(html, B)
        assert block_b is None and st_b["status"] == "nested"

    def test_unclosed(self):
        html = f'<section data-story-node-id="{A}"><p>没闭合</p>'
        idx = SB.parse_scene_blocks(html)
        assert idx.blocks[0].unclosed is True
        block, st = SB.unique_block(html, A)
        assert block is None and st["status"] == "unclosed"

    def test_missing(self):
        assert SB.ownership_status(SB.parse_scene_blocks(""), A) == {"status": "missing", "count": 0}

    def test_unicode_and_inline_format_roundtrip(self):
        inner = '<p>雨夜——<strong>林尘</strong>把伞偏过去 &amp; 没说话。</p>'
        html = _sec(A, inner)
        block, _ = SB.unique_block(html, A)
        assert SB.scene_inner(html, block) == inner


# ============================================================
# 拼装
# ============================================================

class TestBuild:
    def test_append_and_replace(self):
        html = SB.append_scene_section("", A, "<p>一</p>")
        html = SB.append_scene_section(html, B, "<p>二</p>")
        assert SB.scene_ids_in_order(html) == [A, B]
        new = SB.replace_scene_inner(html, A, "<p>改</p>")
        assert SB.scene_ids_in_order(new) == [A, B]
        assert "改" in new and "一" not in new

    def test_insert_after_anchor_not_append(self):
        html = SB.append_scene_section("", A, "<p>一</p>") + "\n" + _sec(B, "<p>二</p>")
        new = SB.insert_scene_section_after(html, A, C, "<p>中</p>")
        assert SB.scene_ids_in_order(new) == [A, C, B]
        assert SB.insert_scene_section_after(html, "00000000-0000-4000-8000-000000000000", C, "<p>x</p>") is None

    def test_prepend(self):
        new = SB.prepend_scene_section(_sec(B, "<p>二</p>"), A, "<p>一</p>")
        assert SB.scene_ids_in_order(new) == [A, B]

    def test_move_before_and_after(self):
        html = "\n".join([_sec(A, "<p>一</p>"), _sec(B, "<p>二</p>"), _sec(C, "<p>三</p>")])
        assert SB.scene_ids_in_order(SB.move_scene_section(html, C, before_node_id=A)) == [C, A, B]
        assert SB.scene_ids_in_order(SB.move_scene_section(html, A, after_node_id=B)) == [B, A, C]
        assert SB.move_scene_section(html, A, before_node_id=A) == html

    def test_remove_and_clear(self):
        html = "\n".join([_sec(A, "<p>一</p>"), "<p>散</p>", _sec(B, "<p>二</p>")])
        removed = SB.remove_scene_section(html, A)
        assert SB.scene_ids_in_order(removed) == [B] and "一" not in removed and "散" in removed
        cleared = SB.clear_scene_section_keep_text(html, A)
        assert SB.scene_ids_in_order(cleared) == [B] and "<p>一</p>" in cleared

    def test_split(self):
        inner = "<p>1</p><p>2</p><p>3</p>"
        html = _sec(A, inner)
        out = SB.split_scene_section(html, A, B, 2)
        assert out is not None
        new_html, tail = out
        assert SB.scene_ids_in_order(new_html) == [A, B]
        assert SB.scene_inner(new_html, SB.unique_block(new_html, A)[0]) == "<p>1</p><p>2</p>"
        assert tail == "<p>3</p>"
        assert SB.split_scene_section(html, A, B, 0) is None
        assert SB.split_scene_section(html, A, B, 3) is None

    def test_merge_keeps_every_word(self):
        html = "\n".join([_sec(A, "<p>一</p>"), _sec(B, "<p>二</p>")])
        out = SB.merge_scene_sections(html, B, A)
        assert out is not None
        new_html, merged = out
        assert SB.scene_ids_in_order(new_html) == [A]
        assert merged == "<p>一</p>\n<p>二</p>"


# ============================================================
# 未归属正文 / 重绑 / 净化
# ============================================================

class TestUnowned:
    def test_unowned_blocks_listed(self):
        html = "<p>开头亲笔</p>\n" + _sec(A, "<p>场</p>") + "\n<p>中间亲笔</p><p>第二段</p>\n" + _sec(B, "<p>场二</p>")
        blocks = SB.unowned_blocks(html)
        assert [b["index"] for b in blocks] == [0, 1]
        assert blocks[0]["preview"] == "开头亲笔" and blocks[1]["chars"] == 7
        assert SB.unowned_blocks(_sec(A, "<p>场</p>")) == []

    def test_rebind_unowned_block(self):
        html = "<p>开头亲笔</p>\n" + _sec(A, "<p>场</p>")
        new = SB.rebind_unowned_block(html, 0, B)
        assert SB.scene_ids_in_order(new) == [B, A]
        assert "开头亲笔" in new
        assert SB.rebind_unowned_block(new, 0, A) is None  # 已有归属的节点不能再绑

    def test_strip_markers_keeps_every_word(self):
        html = "<p>散</p>" + _sec(A, "<p>一</p>" + _sec(B, "<p>二</p>")) + "<p>尾</p>"
        stripped = SB.strip_scene_markers(html)
        assert "section" not in stripped and A not in stripped
        assert stripped == "<p>散</p><p>一</p><p>二</p><p>尾</p>"
        assert SB.plain_chars(html) == 4

    def test_html_to_markdown(self):
        html = (
            "<h2>第一章</h2>" + _sec(A, "<p>雨夜。<strong>重点</strong></p><p>第二段<br>换行</p>")
            + "<p>未归属亲笔 &amp; 实体</p><ul><li>项一</li></ul><hr>"
        )
        md = SB.html_to_markdown(html)
        assert "section" not in md and A not in md
        assert md.startswith("## 第一章")
        assert "**重点**" in md and "未归属亲笔 & 实体" in md
        assert "- 项一" in md and "---" in md and "第二段\n换行" in md
        assert SB.html_to_markdown("") == ""

    def test_contains_scene_markers(self):
        assert SB.contains_scene_markers(_sec(A, "<p>x</p>"))
        assert not SB.contains_scene_markers("<p>x</p>")


# ============================================================
# 追加内文（单步 / 剩余步骤采纳的拼接口径）
# ============================================================

class TestAppendInner:
    def test_append_preserves_existing_prefix_exactly_once(self):
        html = _sec(A, "<p>第一步。</p>")
        out = SB.append_scene_inner(html, A, "<p>第二步。</p>")
        assert out is not None
        block = SB.unique_block(out, A)[0]
        assert SB.scene_inner(out, block) == "<p>第一步。</p>\n<p>第二步。</p>"
        assert out.count("第一步。") == 1 and out.count("第二步。") == 1
        # 其他场不受影响
        html2 = "<p>未归属</p>" + html + _sec(B, "<p>别场</p>")
        out2 = SB.append_scene_inner(html2, A, "<p>追加</p>")
        assert SB.scene_ids_in_order(out2) == [A, B]
        assert SB.scene_inner(out2, SB.unique_block(out2, B)[0]) == "<p>别场</p>"

    def test_append_into_empty_scene_inner(self):
        html = _sec(A, "")
        out = SB.append_scene_inner(html, A, "<p>首次</p>")
        assert out is not None and SB.scene_inner(out, SB.unique_block(out, A)[0]) == "<p>首次</p>"

    def test_append_rejects_missing_duplicate_and_empty(self):
        assert SB.append_scene_inner("<p>无场</p>", A, "<p>x</p>") is None
        dup = _sec(A, "<p>一</p>") + _sec(A, "<p>二</p>")
        assert SB.append_scene_inner(dup, A, "<p>x</p>") is None
        assert SB.append_scene_inner(_sec(A, "<p>一</p>"), A, "   ") is None
