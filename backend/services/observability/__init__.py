# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""
Velluma - AI Novel Writing Assistant
Copyright (C) 2026 Velluma Project Contributors

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

"""
观测层（Observability）模块。

职责：
- 记录单次 LLM 调用到 generation_runs 表（run_recorder.RunRecorder）
- 写生成链路 trace JSONL（run_trace；adaptive 按章单文件）
- 为用量面板/成本报告提供物理载体

业务场景：
- adaptive 心跳/续写/沉淀/完稿，故事画布候选与建议，短篇/ADF 生成等链路，
  通过 RunRecorder 包装 call_llm_with_usage 自动落库调用计量
- 降级点由调用方写入 degraded 字段/事件

本文件仅作包说明，不提供稳定重导出；请直接导入子模块。
"""
