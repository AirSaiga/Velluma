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
文风体系服务包。

模块按职责直接导入（本文件不提供稳定重导出）：
- cliche_provider / default_cliches: 禁词表访问与默认种子
- extractor: StyleCard 文风画像提炼
- fingerprint: 句长/CV/对话统计的规范实现（审计侧同一把尺子）
- retrieval / sample_prior / sample_intake: 作者样本检索、先验与入库
- prohibitions / texture_contracts: 负面清单与写作规矩（四源唯一权威）
- ghost_wash / semantic_match / scene_hint: 幽灵洗涤、语义扫描、场景提示
- events: 文风埋点台账

领域契约见 docs/agent/style.md。
"""
