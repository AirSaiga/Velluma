# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""章节生成/发布服务包（仅模块索引，不做统一重导出）。

子模块按需直接导入：
- chapter.py: 角色动态状态更新
- publish.py: 章节摘要/向量/角色状态发布（V3 路径）
- publish_v2.py: 增量角色状态更新（CP3.3）
- character_extraction.py: 角色/关系抽取
- inspiration.py: 灵感上下文加载与灵感生成
- memory_scorer.py: 记忆评分纯函数
- originality.py: 题材原创性查重
- topic_research.py: 公开榜单/RSS 题材调研

依赖：backend.services.llm、backend.services.prompts、backend.models。
"""
