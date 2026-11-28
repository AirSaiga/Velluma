# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付（ShortStoryRun）——独立编排服务包。

纵向切片：短篇 = 一个既有 Book + 一个 Chapter（整篇正文），内部按场顺序
生成。前置故事约定（brief）与文风试写（audition）确认后，后台无人值守
逐场写完全文并做整篇检查。规划/审计用 reasoning 槽，试写/正文用 creative
槽（现有 model_config 槽位，不改全局配置）。

- state.py:        纯逻辑（状态机/预算归一/接缝/hash/JSON 结构校验）
- style_snapshot.py: 文风快照冻结装配（复用 get_effective_card /
                   load_prohibition_set / retrieve_author_samples_with_meta /
                   resolve_contract_body）
- prompts.py:      独立 prompt 模块（复用 render_system_blocks，mode=
                   short_scene；质感契约显式接入，旧 stitch 模式零变化）
- service.py:      API 面服务（run 生命周期 + LLM 记录）
- runner.py:       后台 runner（asyncio task + AsyncSessionLocal，逐场检查点）
- revision.py:     完稿后单场局部修订（收紧/放慢候选 → 原子 CAS 采纳，剧情地图
                   工作台 MVP，设计 docs/next-phase/19-story-map-workbench-mvp.md）

不复活 ADF；不复用 spine；正文只写 Chapter.content_text，永不自动发布。
"""
from . import state, prompts, service, runner, style_snapshot, revision  # noqa: F401
from .service import ShortStoryError  # noqa: F401

__all__ = [
    "state", "prompts", "service", "runner", "style_snapshot", "revision", "ShortStoryError",
]
