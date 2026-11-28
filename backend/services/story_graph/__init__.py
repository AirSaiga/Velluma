# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布领域（设计稿 docs/next-phase/21-story-canvas/，契约 docs/agent/story-graph.md）。

模块分工：
- scene_blocks.py   场景块（稳定场景身份）纯函数：解析/定位/追加/替换/净化
- structure.py      图结构纯函数：正式路径推导、成环/歧义、创作前沿、字段清洗
- graph_service.py  图 IO：建图 / changes 事务 / view / 一致化 / 快照 / 导入 / 导出
- proposals.py      AI 下一步建议与场景层临时展开（不落正式图）
- candidates.py     当前场正文候选：write/tighten/expand/rewrite、PATCH、apply CAS、
                    cancel/discard、写后对账
- graph_context.py  图任务上下文装配（底层复用 assemble_stitch_context +
                    render_system_blocks，禁止平行实现）
- prompts.py        图任务 prompt（只新增任务说明，不重排事实/秘密/文风块）
- lifecycle.py      lifespan 钩子：遗留 generating 标 interrupted，不自动续跑
"""
