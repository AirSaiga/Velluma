# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""上下文包（仅模块索引，不做统一重导出）。

- loader.py: 旧式章节上下文加载函数（ADF/旧生成链与部分测试直接导入）
- settings_bundle.py: NLE-ADF 3.0 设定数据共享加载器
- stitch_context.py: 稿纸续写上下文装配唯一入口
- worldview_text.py: 世界观文本共享件（纯函数，零 LLM/DB；ADF/adaptive 共用）
- world_bridge.py / knowledge_plane.py / budget.py / scene_visibility.py:
  世界桥接、知识检索平面、预算与场景可见性
- 其他子模块按域直接导入

依赖：backend.models、backend.repositories。
"""
