# Prompts 模块索引

本目录包含 LLM 提示词（Prompt）模板构建函数。改后即时生效，无需重建。

> 2026-11-30 批次 1 清理：`critique_prompts.py` / `format_prompts.py` 零消费方，
> 已删除；`world_state_prompts.py` 仅旧 V3 链引用，已归档至
> `backend/_deprecated/services/prompts/`。本索引按当前真实文件与消费方维护。

## 在役文件

| 文件 | 职责 | 主要消费方 |
|------|------|-----------|
| `adaptive_prompts.py` | ★ NLE-ADF 3.0 自适应流全部 prompt（五模式/dock/感知/沉淀等） | `routes/chapter_generation/adaptive/`（包）、`services/adaptive/`、`services/context/`、`services/style/`、`services/validation/`、`services/story_graph/graph_context.py` |
| `adf_prompts.py` | ADF（V3.2）引擎 prompt（COMPAT，前端无 UI 入口，引擎本体保留） | `services/workflows/adf/` |
| `nle_prompts.py` | NLE 引擎配套模板（涌现事实抽取等） | `services/adaptive/emergent_facts.py` |
| `review_prompts.py` | 仅 `build_refine_agent_prompt`（精修重写 prompt） | `services/workflows/refining.py` |
| `review_prompts_utils.py` | 边界基线渲染/审查结果解析工具 | `review_prompts.py` |
| `audit_prompts.py` | LLM 级质量审计 | `services/validation/llm_auditor.py` |
| `style_extract_prompts.py` | 文风样本提炼 | `services/style/extractor.py` |
| `character_extraction.py` | 角色/关系抽取 | `services/generation/character_extraction.py`、`routes/chapter_publishing.py` |
| `content_extraction.py` | 正文内容抽取 | `services/extraction/content_extractor.py` |
| `world_event_prompts.py` | 世界事件解析（速记/事件侦察） | `services/world/event_parser.py`、`services/world/event_scout.py` |
| `setting_chat_prompts.py` | 对话式设定工坊系统/用户 prompt | `services/setting_chat/service.py` |
| `prompt_version.py` | Prompt 版本号（进 trace 与快照） | `routes/chapter_generation/adaptive/stitch.py` |
| `__init__.py` | 仅稳定导出 `build_refine_agent_prompt` | `services/workflows/refining.py` |

测试：本目录当前有 **7** 个 `test_*.py`（prompt 契约/快照/边界对拍），
`python -m pytest backend/services/prompts -q`。

## 使用方式

稳定入口只有一条：

```python
from backend.services.prompts import build_refine_agent_prompt
```

其余按模块直接导入，例如：

```python
from backend.services.prompts.adaptive_prompts import build_dock_generator_prompt
from backend.services.prompts.world_event_prompts import build_parse_event_prompt
```

不要在 `__init__.py` 里新增“聚合所有 prompt”的重导出。

## 命名规范

- `build_*_prompt`: 构建提示词；返回 `(system_prompt, user_prompt)` 或已渲染字符串，
  以函数自身 docstring 为准。
- `parse_*_result`: 解析 LLM 返回的结果。
- `*_utils.py`: 工具函数，不直接构建提示词。

## 版本历史

- **V3.x 生成链**（chapter/draft/review 全家）：已随 global_sys_prompt 死线归档（2026-09-05）。
- **V4.0 双轨对抗**：已废弃，stitch/sketch 等模板随引擎归档。
- **V4.1 Refinery**：引擎已拔除，相关 prompt 不再在役。
- **现役**：NLE-ADF 3.0（adaptive）为唯一写作主线；ADF（V3.2）为 COMPAT 引擎。
