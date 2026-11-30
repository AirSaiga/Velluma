# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""世界设定与推演服务命名空间。

本包不是统一函数出口，也不提供稳定的 ``from backend.services.world import X``
重导出；请按领域直接导入具体子模块，例如：

- ``backend.services.world.event_parser``：正文/速记事件解析
- ``backend.services.world.event_scout``：事件候选侦察
- ``backend.services.world.fact_check``：世界事实核查
- ``backend.services.world.digest``：世界总账编译
- ``backend.services.world.scene_slice``：此刻场景切片
- ``backend.services.world.ask_book``：问书材料聚合
- ``backend.services.world.reader_ledger``：开章卡/读者清单
- ``backend.services.world.belief`` / ``fold`` / ``temporal_edges`` / ``spatial`` /
  ``location_tree`` / ``implicit_graph`` / ``negative_space`` / ``field_layers`` /
  ``lexical_presence`` / ``active_scene`` / ``reality_check``：推演与认知面纯函数/服务

世界状态的数据契约在 ``backend.schemas.world_state``。
"""
