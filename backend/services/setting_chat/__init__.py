# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""对话式设定工坊服务包（设计稿 docs/next-phase/15-conversational-settings-studio.md）。

模块地图：
- schemas.py          Pydantic 协议/响应模型（extra=forbid）
- protocol.py         target×action 封闭矩阵 + JSON 解析 + 一次纠正重试
- context_snapshot.py 受限结构化快照 + base_revision 内容哈希
- validator.py        确定性静态校验（preview/apply 同源；纯函数）
- differ.py           generic diff + 世界状态 before/after 推演预览
- applier.py          依赖拓扑 + 单事务 apply + 审计
- service.py          会话编排（routes 消费）
- test_*.py           协议/校验/引用/拓扑/原子性/并发/隔离/备份（LLM 全 mock）
"""
