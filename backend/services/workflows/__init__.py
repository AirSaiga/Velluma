# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""工作流包（仅模块索引，不做统一重导出）。

引擎现状：
- ADF（V3.2）引擎本体保留在 ``backend.services.workflows.adf``，前端无 UI 入口
- refining：章节优化精修阶段（``refine_draft``），服务 chapter_optimization 路由
- short_story：短篇历史运行兼容与逐场 runner，服务历史端点/故事画布导入
- sentence_integrity：残句门禁，服务 ``/adaptive/fix-sentence``

子模块按需直接导入（例如 chapter_optimization 直接导入 workflows.refining）。
"""
