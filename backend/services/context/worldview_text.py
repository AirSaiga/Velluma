# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""世界观文本共享件（纯函数，零 LLM/DB）。

从 ``services/workflows/adf/setting_resolver.py`` 迁出，供 adaptive 主线
``settings_bundle`` 与 ADF 兼容入口共用；本模块不反向依赖 ADF。
"""

from typing import Any, List

MAX_WORLDVIEW_CHARS = 500           # 世界观设定总文本上限（与双轨 ContextEngine 的 400 对齐，略宽松）
MAX_GLOBAL_SYS_PROMPT_CHARS = 300   # global_sys_prompt 行为基线上限


def truncate_setting_text(text: Any, max_chars: int) -> str:
    """截断文本到指定长度，超长加省略号。"""
    if not text:
        return ""
    text = str(text).strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


def build_worldview_text(book: Any) -> str:
    """构建世界观设定 prompt 文本块。

    从 book 对象读取两个字段：
    - global_sys_prompt：LLM 行为基线（如"你是专写硬核科幻的作家"），作开头角色定位
    - worldview_settings：JSONB {version:1, items:[{title, content}]}，转可读列表

    与双轨 ContextEngine._build_p0 的区别（改进点）：
    - 双轨直接 json.dumps 原始 JSON 注入（LLM 看到 {version:1,...} 结构化数据）
    - 本函数把 items 转成 "- 标题：内容" 的自然语言列表，LLM 更易理解
    - 总文本截断到 MAX_WORLDVIEW_CHARS，防 token 爆炸

    Args:
        book: Book ORM 对象（读 global_sys_prompt / worldview_settings）

    Returns:
        世界观文本块；全空时返回空串

    使用方式（forward_flow_writer，在 Canon prepend 之前）：
        worldview_text = build_worldview_text(book)
        if worldview_text:
            system_prompt = f"# 世界观设定\\n\\n{worldview_text}\\n\\n{system_prompt}"
    """
    if book is None:
        return ""

    parts = []

    # 1. global_sys_prompt：LLLM 行为基线（角色定位）
    global_sys = (getattr(book, "global_sys_prompt", "") or "").strip()
    if global_sys:
        parts.append(truncate_setting_text(global_sys, MAX_GLOBAL_SYS_PROMPT_CHARS))

    # 2. worldview_settings：结构化世界观 → 自然语言列表
    worldview = getattr(book, "worldview_settings", None)
    if worldview:
        worldview_lines = _worldview_to_lines(worldview)
        if worldview_lines:
            worldview_body = "\n".join(worldview_lines)
            parts.append(worldview_body)

    if not parts:
        return ""

    text = "\n\n".join(parts)
    if len(text) > MAX_WORLDVIEW_CHARS:
        text = text[:MAX_WORLDVIEW_CHARS] + "…"

    # 设定堆砌防御
    text += (
        "\n\n--- 以上世界观是你的创作背景，影响世界规则、物理法则、社会制度的描写。"
        "不许在正文里直接复述设定文本，让读者通过故事自然感受到。---"
    )
    return text


def _worldview_to_lines(worldview: Any) -> List[str]:
    """把 worldview_settings（JSONB）转为可读文本行列表。

    支持的结构：
    - {version:1, items:[{title, content}]} → 标准结构化格式
    - {key: value, ...} → 旧格式，key 当标题
    - str → 当作单条无标题内容
    """
    if not worldview:
        return []

    # 字符串：可能是 JSON 或纯文本
    if isinstance(worldview, str):
        s = worldview.strip()
        if not s:
            return []
        # 尝试 JSON 解析
        try:
            import json
            return _worldview_to_lines(json.loads(s))
        except (json.JSONDecodeError, ValueError):
            return [f"- {s[:MAX_WORLDVIEW_CHARS]}"]

    # 标准结构：{version:1, items:[...]}
    if isinstance(worldview, dict):
        items = worldview.get("items")
        if isinstance(items, list) and items:
            lines = []
            for item in items[:12]:  # 最多 12 条，防过长
                if not isinstance(item, dict):
                    continue
                title = (item.get("title") or "").strip()
                content = (item.get("content") or "").strip()
                if not content:
                    continue
                content = truncate_setting_text(content, 80)  # 每条截断
                if title:
                    lines.append(f"- {title}：{content}")
                else:
                    lines.append(f"- {content}")
            return lines

        # 旧格式：{key: value}
        lines = []
        for k, v in list(worldview.items())[:12]:
            if k in ("version",):
                continue
            val = str(v).strip() if v else ""
            if not val:
                continue
            lines.append(f"- {k}：{truncate_setting_text(val, 80)}")
        return lines

    return []
