# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布——场景块（稳定场景身份）纯函数：解析 / 定位 / 追加 / 替换 / 净化。

正文事实源唯一是 Chapter.content_text；场景归属 = 正文里的容器标记：

    <section data-story-node-id="稳定 UUID"><p>这一场的作者正文……</p></section>

本模块只做字符串级解析与拼装（无 IO、无 LLM），是后端一切「按场读正文 /
按场写正文」的唯一权威：

- 解析对属性顺序、大小写与 TipTap 可能附加的空白宽容；无 id 的 <section>
  只当透明包装（不算场景）；
- 同一 node_id 出现多次 = 重复、嵌套在另一场景内 = 嵌套——两者都让
  「唯一归属」判定失败（ownership_status 报告，调用方降级为「归属需要重新
  指定」，不猜范围、不用旧候选复活）；
- 追加/替换/拆分/合并/移动都基于解析出的区间，调用方负责 Chapter CAS；
- strip_scene_markers 把过程性容器净化（导出纯正文、稿纸降级显示用），
  里面的段落一字不少（未归属亲笔正文同样保留）。

对拍：services/story_graph/test_scene_blocks.py。
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from backend.services.utils.html_text import html_to_plain

# 过程性标识属性（唯一）；TipTap renderHTML 固定输出 data-story-node-id
NODE_ID_ATTR = "data-story-node-id"

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SECTION_TAG_RE = re.compile(r"<(/?)section\b([^>]*)>", re.IGNORECASE)
_ID_ATTR_RE = re.compile(r"""data-story-node-id\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


# ============================================================
# 解析结果
# ============================================================

@dataclass
class SceneBlock:
    """正文里的一个带 id 场景容器区间（字符偏移，基于传入的 html 字符串）。"""

    node_id: str
    start: int          # '<section …>' 起点
    inner_start: int    # 容器内文起点
    inner_end: int      # 内文终点（'</section>' 起点）
    end: int            # '</section>' 终点（未闭合时 = len(html)）
    nested: bool = False
    unclosed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id, "start": self.start, "end": self.end,
            "nested": self.nested, "unclosed": self.unclosed,
        }


@dataclass
class SceneIndex:
    """一次解析的全部结果。"""

    blocks: List[SceneBlock] = field(default_factory=list)
    issues: List[Dict[str, Any]] = field(default_factory=list)
    # 全部 section 容器区间（含无 id 透明包装与嵌套），供 unowned 切分
    spans: List[Tuple[int, int]] = field(default_factory=list)


def is_node_id(value: Any) -> bool:
    """稳定节点标识形态校验（UUID）。"""
    return isinstance(value, str) and bool(_UUID_RE.match(value))


def parse_scene_blocks(html: Optional[str]) -> SceneIndex:
    """解析正文里的场景容器。

    栈式配对 <section>/</section>：带 id 的帧记为场景块；无 id 的帧只记区间
    （透明包装）。issues 报告：section_without_id / stray_close / unclosed。
    嵌套：带 id 的帧开在另一带 id（或无 id）帧之内 → nested=True。
    """
    text = html or ""
    idx = SceneIndex()
    stack: List[Dict[str, Any]] = []
    for m in _SECTION_TAG_RE.finditer(text):
        closing = m.group(1) == "/"
        attrs = m.group(2) or ""
        if not closing:
            found = _ID_ATTR_RE.search(attrs)
            node_id = found.group(1) if found else None
            stack.append({
                "node_id": node_id, "start": m.start(), "inner_start": m.end(),
                "nested": bool(stack),
            })
            if node_id is None:
                idx.issues.append({"kind": "section_without_id", "pos": m.start()})
        else:
            if not stack:
                idx.issues.append({"kind": "stray_close", "pos": m.start()})
                continue
            frame = stack.pop()
            frame["inner_end"] = m.start()
            frame["end"] = m.end()
            _commit(idx, frame)
    for frame in stack:  # 未闭合：吞到文末（TipTap 正常不会落盘这种形态）
        frame["inner_end"] = len(text)
        frame["end"] = len(text)
        frame["unclosed"] = True
        idx.issues.append({"kind": "unclosed", "pos": frame["start"]})
        _commit(idx, frame)
    idx.blocks.sort(key=lambda b: b.start)
    idx.spans.sort()
    return idx


def _commit(idx: SceneIndex, frame: Dict[str, Any]) -> None:
    idx.spans.append((frame["start"], frame["end"]))
    if frame["node_id"]:
        idx.blocks.append(SceneBlock(
            node_id=frame["node_id"], start=frame["start"],
            inner_start=frame["inner_start"], inner_end=frame["inner_end"],
            end=frame["end"], nested=bool(frame["nested"]),
            unclosed=bool(frame.get("unclosed")),
        ))


def scene_inner(html: Optional[str], block: SceneBlock) -> str:
    """取场景容器内文 HTML（含段落标签，不含 section 标签）。"""
    text = html or ""
    return text[max(0, min(block.inner_start, len(text))):max(0, min(block.inner_end, len(text)))]


# ============================================================
# 归属判定
# ============================================================

def ownership_status(index: SceneIndex, node_id: str) -> Dict[str, Any]:
    """某节点在正文里的归属状态。

    ok：恰好一个、未嵌套、已闭合；missing：无；duplicate：多个；
    nested：嵌套在别的容器里；unclosed：未闭合。
    """
    hits = [b for b in index.blocks if b.node_id == node_id]
    if not hits:
        return {"status": "missing", "count": 0}
    if len(hits) > 1:
        return {"status": "duplicate", "count": len(hits)}
    b = hits[0]
    if b.nested:
        return {"status": "nested", "count": 1}
    if b.unclosed:
        return {"status": "unclosed", "count": 1}
    return {"status": "ok", "count": 1, "block": b}


def unique_block(html: Optional[str], node_id: str) -> Tuple[Optional[SceneBlock], Dict[str, Any]]:
    """唯一归属的场景块 + 状态；非 ok 时块为 None（不猜范围）。"""
    index = parse_scene_blocks(html)
    st = ownership_status(index, node_id)
    return (st.get("block") if st["status"] == "ok" else None), st


def scene_ids_in_order(html: Optional[str]) -> List[str]:
    """正文里场景块出现的顺序（含重复项原样列出）。"""
    return [b.node_id for b in parse_scene_blocks(html).blocks]


def unowned_blocks(html: Optional[str]) -> List[Dict[str, Any]]:
    """未被任何场景容器归属的正文块（亲笔稿纸写作的产物——仍是作者正文）。

    按容器区间切出顶层连续段；剥掉空白后非空的才算一块，附预览与字数，
    供「归属处理入口」逐块绑定。阅读与导出绝不能漏掉这些文字。
    """
    text = html or ""
    spans = parse_scene_blocks(text).spans
    out: List[Dict[str, Any]] = []
    cursor = 0
    raw_segments: List[Tuple[int, int]] = []
    for start, end in spans:
        if start > cursor:
            raw_segments.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < len(text):
        raw_segments.append((cursor, len(text)))
    for start, end in raw_segments:
        seg = text[start:end]
        plain = html_to_plain(seg)
        if not plain.strip():
            continue
        out.append({
            "index": len(out),
            "start": start,
            "end": end,
            "html": seg.strip(),
            "preview": re.sub(r"\s+", " ", plain.strip())[:40],
            "chars": visible_chars(seg),
        })
    return out


def visible_chars(html: Optional[str]) -> int:
    """可见字数：剥标签后不计空白（段落换行不算字）。"""
    return len(re.sub(r"\s+", "", html_to_plain(html or "")))


# ============================================================
# 拼装：建容器 / 追加 / 插入 / 替换 / 移动 / 拆合
# ============================================================

def build_scene_section(node_id: str, inner_html: str) -> str:
    """场景容器 HTML（标识只做归属元数据，正文仍在里面的段落里）。"""
    return f'<section {NODE_ID_ATTR}="{node_id}">{(inner_html or "").strip()}</section>'


def append_scene_section(html: Optional[str], node_id: str, inner_html: str) -> str:
    """在 Chapter 末尾追加一个场景容器（初次采纳的默认位置）。"""
    existing = (html or "").strip()
    section = build_scene_section(node_id, inner_html)
    if not existing:
        return section
    return existing + "\n" + section


def insert_scene_section_after(html: Optional[str], anchor_node_id: str, node_id: str, inner_html: str) -> Optional[str]:
    """在 anchor 场景容器之后插入新场景（中间插入不退化为末尾追加）。

    anchor 归属非唯一 → None（调用方拒绝，不猜位置）。
    """
    text = html or ""
    anchor, st = unique_block(text, anchor_node_id)
    if anchor is None:
        return None
    section = "\n" + build_scene_section(node_id, inner_html)
    return text[:anchor.end] + section + text[anchor.end:]


def prepend_scene_section(html: Optional[str], node_id: str, inner_html: str) -> str:
    """插到章正文最前（路径首位且前面没有任何已写场景时）。"""
    text = html or ""
    section = build_scene_section(node_id, inner_html)
    if not text.strip():
        return section
    return section + "\n" + text


def replace_scene_inner(html: Optional[str], node_id: str, new_inner_html: str) -> Optional[str]:
    """替换唯一场景容器的内文（修订采纳）；归属非唯一 → None。"""
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    return text[:block.inner_start] + (new_inner_html or "").strip() + text[block.inner_end:]


def append_scene_inner(html: Optional[str], node_id: str, inner_html: str) -> Optional[str]:
    """把一段新内文追加到唯一场景容器内文末尾（逐步 / 剩余步骤采纳的唯一拼接口径）。

    - 归属非唯一 → None（调用方拒绝，不猜范围）；
    - 已有内文非空 → 追加在末尾（保留已写前缀，一次只追加一份新内文）；
    - 已有内文为空 → 直接写入（首次单步采纳建出的空场同样适用）。
    调用方负责 Chapter CAS 与「候选只采纳一次」的状态机；本函数不做去重猜测。
    """
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    existing = scene_inner(text, block)
    addition = (inner_html or "").strip()
    if not addition:
        return None
    if not existing.strip():
        merged = addition
    else:
        merged = existing.rstrip() + "\n" + addition
    return text[:block.inner_start] + merged + text[block.inner_end:]


def remove_scene_section(html: Optional[str], node_id: str) -> Optional[str]:
    """整个摘掉场景容器（含里面的正文——只在作者明确「删除正文」时调用）。

    归属非唯一 → None（不动正文）。
    """
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    before = text[:block.start]
    after = text[block.end:]
    # 收掉摘除后留下的连续空行
    return re.sub(r"\n{3,}", "\n\n", before.rstrip() + ("\n" + after.lstrip() if after.strip() else "")).strip()


def move_scene_section(html: Optional[str], node_id: str, *, before_node_id: Optional[str] = None,
                       after_node_id: Optional[str] = None) -> Optional[str]:
    """把一个场景容器搬到另一个场景之前/之后（已写场重排；正文随图序一起动）。

    目标或被移动场景归属非唯一 → None。
    """
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    if before_node_id == node_id or after_node_id == node_id:
        return text
    section = text[block.start:block.end]
    rest = text[:block.start] + text[block.end:]
    rest = re.sub(r"\n{3,}", "\n\n", rest).strip()
    if not rest.strip():
        return section
    anchor_id = before_node_id or after_node_id
    if anchor_id is None:
        return section + "\n" + rest if before_node_id else rest + "\n" + section
    anchor, _ast = unique_block(rest, anchor_id)
    if anchor is None:
        return None
    if before_node_id:
        return rest[:anchor.start] + section + "\n" + rest[anchor.start:]
    return rest[:anchor.end] + "\n" + section + rest[anchor.end:]


def split_scene_section(html: Optional[str], node_id: str, new_node_id: str, paragraph_index: int) -> Optional[Tuple[str, str]]:
    """把场景从第 paragraph_index 个顶层段落起拆成新场景（新标识 new_node_id）。

    返回 (新正文, 拆出的内文)；归属非唯一或段落越界 → None。
    """
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    inner = scene_inner(text, block)
    parts = _split_top_level_blocks(inner)
    if paragraph_index <= 0 or paragraph_index >= len(parts):
        return None
    head = "".join(parts[:paragraph_index])
    tail = "".join(parts[paragraph_index:])
    new_text = (
        text[:block.start]
        + build_scene_section(node_id, head)
        + "\n"
        + build_scene_section(new_node_id, tail)
        + text[block.end:]
    )
    return new_text, tail


def merge_scene_sections(html: Optional[str], source_node_id: str, target_node_id: str) -> Optional[Tuple[str, str]]:
    """把 source 场景的内文并进 target 场景（source 容器摘除；正文一字不少）。

    返回 (新正文, 合并后的 target 内文)；任一归属非唯一 → None。
    """
    text = html or ""
    src, _s = unique_block(text, source_node_id)
    if src is None or source_node_id == target_node_id:
        return None
    stripped = remove_scene_section(text, source_node_id)
    if stripped is None:
        return None
    inner = scene_inner(text, src)
    tgt, _t = unique_block(stripped, target_node_id)
    if tgt is None:
        return None
    merged = (scene_inner(stripped, tgt).strip() + "\n" + inner.strip()).strip()
    return stripped[:tgt.inner_start] + merged + stripped[tgt.inner_end:], merged


_TOP_BLOCK_RE = re.compile(r"<(p|h[1-6]|ul|ol|blockquote|pre|div)\b[^>]*>.*?</\1>|<hr\b[^>]*>|<[^>]+>", re.IGNORECASE | re.DOTALL)


def _split_top_level_blocks(inner_html: str) -> List[str]:
    """把容器内文切成顶层块序列（段落/标题/列表/引用/分隔线/其他标签）。"""
    out: List[str] = []
    pos = 0
    text = inner_html or ""
    for m in _TOP_BLOCK_RE.finditer(text):
        if m.start() > pos:
            gap = text[pos:m.start()]
            if gap.strip():
                out.append(gap.strip())
        out.append(m.group(0))
        pos = m.end()
    if pos < len(text) and text[pos:].strip():
        out.append(text[pos:].strip())
    return out


def rebind_unowned_block(html: Optional[str], block_index: int, node_id: str) -> Optional[str]:
    """把第 block_index 个未归属正文块包进场景容器（作者明确重新指定归属）。

    块不存在或节点已有归属 → None（同一 Chapter 内同一标识必须唯一）。
    """
    text = html or ""
    blocks = unowned_blocks(text)
    target = next((b for b in blocks if b["index"] == block_index), None)
    if target is None or ownership_status(parse_scene_blocks(text), node_id)["status"] != "missing":
        return None
    seg = text[target["start"]:target["end"]]
    lead = seg[: len(seg) - len(seg.lstrip())]
    trail = seg[len(seg.rstrip()):]
    wrapped = lead + build_scene_section(node_id, target["html"]) + trail
    return text[:target["start"]] + wrapped + text[target["end"]:]


def clear_scene_section_keep_text(html: Optional[str], node_id: str) -> Optional[str]:
    """摘掉容器但保留里面的正文为未归属亲笔块（删除图节点 ≠ 删除正文）。"""
    text = html or ""
    block, _st = unique_block(text, node_id)
    if block is None:
        return None
    return (text[:block.start] + scene_inner(text, block) + text[block.end:]).strip()


# ============================================================
# 净化（导出 / 稿纸降级显示 / 粘贴剥标识）
# ============================================================

def strip_scene_markers(html: Optional[str]) -> str:
    """去掉全部 section 容器标签（含过程性 story_node_id），内文一字不少。"""
    text = html or ""
    text = _SECTION_TAG_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


_BLOCK_TAG_TO_MD = {"h1": "#", "h2": "##", "h3": "###", "h4": "####", "h5": "#####", "h6": "######"}


def html_to_markdown(html: Optional[str]) -> str:
    """画布 HTML → 纯正文 Markdown（导出口径）。

    先 strip_scene_markers（过程标识零残留）；段落/标题/分隔线转 Markdown，
    列表项转「- 」，粗体/斜体转 **/*，其余标签剥除，实体还原。未归属亲笔
    正文与场景内文同样保留（按正文实际顺序）。
    """
    text = strip_scene_markers(html)
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<hr\b[^>]*>", "\n---\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<(h[1-6])\b[^>]*>(.*?)</\1>", lambda m: f"\n\n{_BLOCK_TAG_TO_MD[m.group(1).lower()]} {_strip_inline(m.group(2)).strip()}\n\n", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<li\b[^>]*>(.*?)</li>", lambda m: f"\n- {_strip_inline(m.group(1)).strip()}", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<(p|div|blockquote|ul|ol|pre)\b[^>]*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|blockquote|ul|ol|pre)>", "\n\n", text, flags=re.IGNORECASE)
    text = _strip_inline(text)
    text = _html.unescape(text)
    paragraphs = [re.sub(r"[ \t]+\n", "\n", p).strip() for p in re.split(r"\n\s*\n", text)]
    paragraphs = [p for p in paragraphs if p]
    return "\n\n".join(paragraphs)


def _strip_inline(text: str) -> str:
    text = re.sub(r"<(strong|b)\b[^>]*>(.*?)</\1>", lambda m: f"**{m.group(2).strip()}**", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<(em|i)\b[^>]*>(.*?)</\1>", lambda m: f"*{m.group(2).strip()}*", text, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"<[^>]+>", "", text)


def plain_chars(html: Optional[str]) -> int:
    """正文字数口径：净化容器后剥标签、不计空白（与前端 countChapterWords 同尺）。"""
    return visible_chars(strip_scene_markers(html))


def contains_scene_markers(html: Optional[str]) -> bool:
    """正文里是否存在场景容器（稿纸/导出前的快速判断）。"""
    return bool(_ID_ATTR_RE.search(html or ""))
