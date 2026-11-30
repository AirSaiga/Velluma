# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Prompt 稳定导出入口。

本文件只保留跨域稳定导出，不是全部 prompt 的聚合器：
- build_refine_agent_prompt: 章节优化精修 prompt（workflows/refining.py 消费）

其余 prompt 按模块直接导入，例如：
- adaptive_prompts: NLE-ADF 3.0 自适应流
- adf_prompts: ADF V3.2 引擎
- audit_prompts: 质量审计
- style_extract_prompts / world_event_prompts / setting_chat_prompts 等

历史已归档：chapter_prompts / draft_prompts 全家 / review_prompts 死函数 /
clarification_prompts（V3 生成链，见 backend/_deprecated/）。
"""
from backend.services.prompts.review_prompts import build_refine_agent_prompt

__all__ = [
    "build_refine_agent_prompt",
]
