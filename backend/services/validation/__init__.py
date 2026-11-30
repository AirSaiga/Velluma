# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
# Velluma - AI Novel Writing Assistant
# 验证模块导出

"""
章节质量审计模块 - 统一导出入口。

职责：
- 代码级审计层（code_auditors）：确定性规则审计，零 token
- LLM 级审计层（llm_auditor）：证据链 JSON 审计
- 两层结果合并（merge_audit_results）

消费方：
- routes/chapter_generation/__init__.py 的 quality-report 端点
- services/adaptive/ 质量护栏（如 dock_generator 的语义重叠降级）

子模块：
- code_auditors: 代码级审计流水线
- llm_auditor: LLM 级审计器与结果合并
- ghost_guard / repair_loop / semantic_overlap / thresholds: 质量护栏与阈值
"""

# CP3.1b 新增：代码级审计层
from backend.services.validation.code_auditors import (
    CodeAuditResult,
    CodeAuditPipeline,
    BaseAuditor,
    ClichéAuditor,
    RhythmAuditor,
    DialogueAuditor,
    EntityAuditor,
    RedLineAuditor,
    ContinuityAuditor,
    WordCountAuditor,
)

# CP3.1c 新增：LLM 级审计层
from backend.services.validation.llm_auditor import (
    LLMAuditResult,
    LLMAuditor,
    merge_audit_results,
)

__all__ = [
    # CP3.1b 代码级审计层
    "CodeAuditResult",
    "CodeAuditPipeline",
    "BaseAuditor",
    "ClichéAuditor",
    "RhythmAuditor",
    "DialogueAuditor",
    "EntityAuditor",
    "RedLineAuditor",
    "ContinuityAuditor",
    "WordCountAuditor",

    # CP3.1c LLM 级审计层
    "LLMAuditResult",
    "LLMAuditor",
    "merge_audit_results",
]
