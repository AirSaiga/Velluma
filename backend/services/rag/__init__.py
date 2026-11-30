# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""RAG 记忆检索包（仅模块索引，不做统一重导出）。

2026-09-01 死代码归档：旧检索器全家（retriever/scoring/编排链/context_packager/
enhanced 子包/伏笔追踪器/explainability 等 18 文件）确认零运行路径，整体迁至
`backend/_deprecated/rag/`（静态可达性分析 + 消费方 grep 双重验证）。

在役三件：
- recall: 前情召回唯一入口（A 结构化 + V 向量增强 + B 词法，三层合并）
- lexical: 默认记忆流纯函数（jieba 关键词/覆盖分/事件回响格式化）
- memory_indexing: 章级记忆索引写入侧（章级替换语义）

子模块按需直接导入；``from backend.services.rag import recall`` 的子模块机制不变。
"""
