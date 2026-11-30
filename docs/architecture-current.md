# Velluma 现行模块地图

> 更新：2026-11-30。  
> 用途：回答“一个功能住在哪里、谁是事实源、哪些旧代码仍不能删”。  
> 全局契约见 `AGENTS.md`；领域行为以 `docs/agent/*.md` 为准；本轮收敛顺序与证据门槛见 `docs/design/architecture-convergence-2026-11-30.md`。  
> `docs/architecture-overview.md` 是 ADF 时代历史快照，不是现行架构入口。

## 1. 一句话架构

Velluma 是一个本地优先的作者写作系统：**一个创建入口、两种写作形态、同一正文事实源；世界与文风提供设定约束，AI 只生成候选或提案，作者采纳后才进入正式数据。**

## 2. 状态口径

- **ACTIVE**：真实用户旅程或共享运行依赖正在使用。
- **COMPAT**：没有现役 UI，但仍服务旧书、迁移、备份、兼容 API 或被现役模块复用。
- **ARCHIVED**：退出运行，只供历史追溯。
- **SPLIT_ONLY**：活跃但职责/文件过大，只允许零行为变化拆分。
- **DEAD_CANDIDATE**：初步无消费者，证据未闭环前不得删除。

“前端无入口”不等于 COMPAT 可删；COMPAT 也不等于可删。

## 3. 产品功能定位

| 功能 | 前端入口 | 后端入口 / 服务域 | 事实与边界 |
|---|---|---|---|
| 案头与统一创建 | `features/library`；`story-graph/containers/StoryCreateView.vue`；路由 `/story-create` | books、story graph、topic research | 短篇/长篇只有这一套建书编排；题材灵感只回填念头，不自动建书 |
| 故事画布 | `features/story-graph`；`/canvas/:bookId/:chapterId?` | `routes/story_graph.py`；`services/story_graph/` | 图保存方向、场景身份和候选；`Chapter.content_text` 是唯一正文；采纳经 CAS |
| 稿纸写作台 | `features/workspace` + `generation` + `chapter-editor`；`/workspace/*` | `routes/chapter_generation/adaptive/`；`services/adaptive/` | NLE-ADF 3.0 作者主导；幽灵/挂件不直接成为正文；不运行整章代笔管线 |
| 大纲 | `features/outline`；`/outline/:bookId` | chapters/spine、旧结构 API | 无画布旧书仍可使用；启用画布后旧结构只读，`Chapter.spine` 不在此锁内 |
| 世界、地图与编年 | `features/world`；`/world/:bookId` | `routes/world.py`；`services/world/`；`repositories/world_repository.py` | 世界事件为事实源，确定性推演为唯一状态口径；前后端推演需同构 |
| 真相与读者认知 | 世界页 Canon/期待等消费面 | canon、reader_mirror routes/services | 不是另一套世界正文；私有信息走独立秘密通道 |
| 文风 | `features/style`；`/style/:bookId` | `routes/style/`；`services/style/` | 亲笔样本、指纹、负面清单、写作规矩；硬禁也不自动修改作者正文 |
| 对话式设定工坊 | `features/setting-chat`，嵌入世界/大纲/文风 | `routes/setting_chat.py`；`services/setting_chat/` | AI 只产提案；预览/采纳共用校验；单事务写入；不另建事实源 |
| 审读与用量 | `features/insights`；`/insights/:bookId` | quality/cost/usage routes；`services/observability/` | 观测与报告消费面，不是新生成引擎 |
| 导入、导出与备份 | import-markdown、案头备份、画布导出 | `services/book_archive/`、导入导出服务 | 原 ID 直复；新增书籍级表必须进入备份注册表 |
| 应用壳与设置 | `features/app`；`components/` 中共享壳件 | system/model config routes | 导航、外观、模型连接、Esc/Toast/确认框等共享交互 |

## 4. 前端目录职责

| 目录 | 状态 | 职责与注意事项 |
|---|---|---|
| `features/app` | ACTIVE | 应用壳、导航、全局 store |
| `features/library` | ACTIVE | 案头、备份还原入口；创建跳转而非第二套建书编排 |
| `features/story-graph` | ACTIVE / SPLIT_ONLY | 创建、画布、当前场、候选、阅读、快照、导出；在途改动未结案前不大拆 |
| `features/workspace` | ACTIVE / SPLIT_ONLY | 稿纸容器、Inspector、章级打算、世界写作桥展示 |
| `features/generation` | ACTIVE / SPLIT_ONLY | adaptive 会话、心跳、幽灵、挂件与辅助交互；旧会话快照与旧阶段已清除 |
| `features/chapter-editor` | ACTIVE | 编辑器容器、草稿、保存哈希、查找等；WorkspaceView 直接接入 `ChapterEditorContainer` |
| `features/world` | ACTIVE / SPLIT_ONLY | 世界页、地图、时间轴、推演 engine、composables 与详情抽屉 |
| `features/outline` | ACTIVE/COMPAT | 旧书大纲编辑与有画布书只读提示 |
| `features/style` | ACTIVE / SPLIT_ONLY | 文风页与各任务 section |
| `features/setting-chat` | ACTIVE | 三域共用的会话、提案、预览、采纳状态机 |
| `features/insights` | ACTIVE | 成本、质量、用量面板 |
| `features/import-markdown` | ACTIVE | Markdown 导入流程 |
| `features/extraction` | ACTIVE | 正文逆向抽取弹窗 |
| `components/` | ACTIVE | 跨域共享组件；历史分层约束较宽，新代码避免继续扩大反向依赖 |
| `extensions/` | ACTIVE | TipTap 扩展；Node 通过 VueRenderer 挂载 chip 是真实动态入口 |
| `services/api/domain` | ACTIVE | 业务 API；按域文件优先，旧 `index.ts` 仍是若干核心 API 的家 |
| `services/api/stream`、`transport` | ACTIVE | SSE 与 HTTP 底座，不承载产品状态机 |
| `shared/types`、`types/` | ACTIVE | 共享类型；旧引擎类型按消费证据逐簇清理 |
| `shared/utils/` | ACTIVE | 纯函数工具，按文件深路径引用，不设统一 barrel |
| `_deprecated/` | ARCHIVED | 只保留退役清单，代码从 git 历史追溯 |

### 前端依赖红线

- 页面容器可以编排 domain API、composables 与 shared；展示组件不得直接依赖 transport/stream。
- 动态 `import()`、`defineAsyncComponent`、VueRenderer、字符串路由和全局 CustomEvent 都是可达性证据的一部分。
- 测试引用不是生产入口；test-only 导出若要删除，必须与测试一起评审。
- 不用“统一 barrel”替代模块边界；无消费者的 re-export 层应删除而不是继续维护。

## 5. 后端目录职责

| 目录 / 文件 | 状态 | 职责与注意事项 |
|---|---|---|
| `main.py` | ACTIVE | 唯一 FastAPI 应用装配入口、路由注册、lifespan、SPA；部分路由经 routes 桶，部分直连 |
| `routes/chapter_generation/adaptive/` | ACTIVE / SPLIT_ONLY | NLE-ADF 3.0 端点包；stitch 等质量红线不得借清理改行为 |
| `services/adaptive/` | ACTIVE / SPLIT_ONLY | 感知、取源、挂件、沉淀、静音学习、观测与确定性闸门 |
| `routes/story_graph.py`、`services/story_graph/` | ACTIVE / SPLIT_ONLY | 图事务、当前场推进、候选 CAS、快照、导入导出 |
| `routes/world.py`、`services/world/` | ACTIVE / SPLIT_ONLY | 世界事件、推演、地图/时间轴支撑、事实核查、问书、读者清单 |
| canon、reader_mirror routes/services | ACTIVE | 真相、认知与期待消费面；保留文档明确的边表/CRUD/impact 能力 |
| `routes/style/`、`services/style/` | ACTIVE | 文风 API 与统计/检索/负面清单/样本设施 |
| `routes/setting_chat.py`、`services/setting_chat/` | ACTIVE | 提案协议、校验、预览、单事务采纳 |
| `services/context/` | ACTIVE | 设定加载、世界桥、续写上下文装配、预算与知识平面；禁止平行实现 |
| `services/llm/` | ACTIVE | LLM/Embedding 调用、厂商方言、参数整形、价目与代理 |
| `services/rag/` | ACTIVE | 唯一检索入口 recall、词法与写侧索引；结构化+词法可独立降级 |
| `services/prompts/` | ACTIVE/COMPAT | adaptive、ADF、审计、抽取、设定工坊等模板；`__init__` 只保留稳定精修导出 |
| `services/validation/` | ACTIVE | 代码级/LLM 级审计、ghost guard、修复环与阈值 |
| `services/generation/` | ACTIVE/COMPAT | 发布、角色抽取、题材调研/原创性及少量历史 facade |
| `services/observability/` | ACTIVE | GenerationRun 与 trace 物理载体 |
| `services/book_archive/` | ACTIVE | 备份、还原、删书文件清理、台账与表注册 |
| `models/`、`repositories/` | ACTIVE | ORM 与数据访问；跨表 flush 依赖和原 ID 引用不能靠重排“优化” |
| `database.py`、`db_sqlite/` | ACTIVE | SQLite 默认、PG 显式路径、启动迁移；旧表列和迁移不是普通死代码 |
| `services/workflows/refining.py` | ACTIVE | 章节优化，不是已拔除的 Refinery |
| `services/workflows/sentence_integrity.py` | ACTIVE | 残句门禁与单条修复 |
| `services/deai/` | ACTIVE（可选） | deai 宿主集成；未配置零调用，失败回退原文 |
| `services/workflows/adf/`、`routes/chapter_generation/adf.py` | COMPAT | ADF 引擎与路由本体；adaptive 所需世界观文本已迁到 context，原 setting_resolver 保留兼容导出 |
| `services/text_surgery/` | COMPAT | 当前唯一生产消费者是 ADF 一致性守卫，随 ADF 裁决 |
| `routes/short_story.py`、`services/workflows/short_story/` | COMPAT + ACTIVE 依赖 | 历史运行/备份/lifespan；故事画布仍复用 state/prompts/style_snapshot/runner/service 等件 |
| assets、characters、relationships、chapter_entities | ACTIVE/COMPAT | 仍有前端回退、迁移、备份或上下文消费者 |
| maps、memories | COMPAT | 无直接现役 UI 不代表无迁移、RAG、ADF 或备份依赖 |
| `_deprecated/` | ARCHIVED | 不参与生产 import；pytest 排除；内部旧 import 路径不构成活跃消费者 |
| `services/workflows/conftest.py` | 测试基础设施 | autouse 事件循环重置，勿删 |

## 6. 共享事实与唯一权威

| 关注点 | 唯一权威 / 入口 |
|---|---|
| 已采纳正文 | `Chapter.content_text` |
| 场景身份 | 正文 `<section data-story-node-id>` + 故事图节点；候选物理隔离 |
| 世界状态 | `compute_world_state_from_events` 及前后端同构推演 |
| 续写上下文 | `assemble_stitch_context` + `render_system_blocks`；预览与真实生成同源 |
| 世界观文本 | `services/context/worldview_text.py`；adaptive 直用，ADF setting_resolver 兼容转出口 |
| 当前段落取源 | `services/adaptive/paragraph_source.py` |
| 记忆检索 | `services/rag/recall.py::recall_memories` |
| 文风统计 | `services/style/fingerprint.py` |
| 负面清单 | `services/style/prohibitions.py` |
| 写作规矩 | `services/style/texture_contracts.py` |
| 书籍级备份表 | `services/book_archive/tables.py` |
| 端口与启动器契约 | `scripts/README.md` + `scripts/check_launcher_contract.py` |
| 架构防回潮 | `scripts/check_architecture_contract.py`（CI 阻断：退役路径/归档 import/导出/分层/打包过滤） |

新增能力先找这里的权威入口，不在路由、组件或新 shared 文件中复制一套。

## 7. 已登记的后续收敛项

### 重复实现与后续拆分

- `StorySceneBoard.vue` 与 `mapResize.ts` 已删除；文件级生产不可达项已清零（`vite-env.d.ts` 环境声明除外）。
- `isStaleRetryPayload` 已统一到 chapter-editor，粘贴场景标识净化已统一到 TipTap 扩展。QuickEventNote 的写作现场速记与世界地图编辑承担不同任务，保留两种交互形态，不为形式统一强并。

### 后续独立小批

- 大文件只做 `SPLIT_ONLY`，一次一个状态机/领域，不按行数切碎。

### 批次 4 逐案裁决

- ADF：世界观文本共享件已迁到 context；后续只需按端点保留策略、场景 resolver 与 text_surgery 依赖裁决整包去留。
- short_story：先拆故事画布共享 helper，再区分历史数据/导入兼容与旧无人值守生成能力。
- 旧实体、地图、记忆和大纲：先证明旧书迁移与所有回退消费者消失，再转只读壳或归档。

## 8. 文档阅读顺序

1. 找功能位置：本文件。
2. 改全局契约：`AGENTS.md`。
3. 改具体领域：对应 `docs/agent/*.md`；事故背景再查 `docs/incidents/*.md`。
4. 做架构清理：`docs/design/architecture-convergence-2026-11-30.md`。
5. 看演进原因：`docs/iteration-roadmap.md`；已完结长叙事在 roadmap archive。
6. 旧架构图、next-phase 设计稿只解释当时决策，不自动代表现状。

## 9. 启动器、桌面打包与 deai 外围

### 9.1 真实运行入口

| 模块 | 状态 | 职责与边界 |
|---|---|---|
| `scripts/dev/` | ACTIVE | Windows 开发四入口：后端热重载、Vite、Electron、一键三端 |
| `scripts/prod/` | ACTIVE | Windows 生产体验四入口：构建 Web、Electron 载入 dist、后端直连 |
| `scripts/macos/{dev,prod}/` | ACTIVE | POSIX 对称实现，与 Windows 各自成文 |
| `scripts/monitor/` | ACTIVE | 后台 supervisor + 8180 段网页监控台；`dev_dashboard.py` 是私有副本 |
| `scripts/stop-velluma.*` | ACTIVE | 全局收摊；状态 JSON 新鲜度与端口/进程双闸 |
| `scripts/check_launcher_contract.py` | ACTIVE | 端口段与 `electron:nobuild` 的 CI 阻断契约 |
| `scripts/prototype/` | ACTIVE（非产品运行） | 独立 HTML 设计原型预览，不是产品后端或第三套应用入口 |
| 其他 `scripts/*.py` | ACTIVE（手工）/部分 COMPAT | 迁移、DB 体检、prompt 对拍、阈值校准、舆图与图标生成等；有写副作用的脚本不得当只读验收运行 |
| `frontend/electron/main.cjs` | ACTIVE / SPLIT_ONLY | 窗口、CSP、端口文件、开发期后端自启与通知 |
| `frontend/electron/preload.cjs` | ACTIVE | 只暴露白名单完成通知能力 |
| `frontend/package.json` | ACTIVE | npm 启动别名与 electron-builder 配置；`electron:nobuild` 是启动器统一入口 |
| `deai/` | ACTIVE（独立子项目） | 训练、六闸、评测、部署与数据；模型侧契约独立于宿主 |
| `backend/services/deai/` | ACTIVE（可选） | 宿主抛光与训练对台账；未配置零调用，失败回退原文 |

**有意重复、禁止去重的部分**：dev/prod/monitor/macos 编排核心、monitor 私有 dashboard、平台收摊脚本，以及 deai 模型侧 `validate_pairs` 与宿主运行时 `gates.py`。后者存在是因为打包只带 backend，宿主不能 import 仓库根 deai；判据修改仍须双向对拍。

### 9.2 打包事实源与边界

- backend 实际通过 `frontend/package.json` 的 `extraResources` 进入安装目录。该条目使用 filter 排除 `_deprecated`、测试文件、`testkit`/`conftest`、`__pycache__` 与 `.pyc`；**排除打包不等于删除归档或测试**。
- 2026-11-30 离线 `electron-builder --dir` 核验：resources/backend 保留 `main.py` 等运行文件，排除项为零，源端过滤集合与产物一致；`files: ../backend/**/*` 未在 app.asar 形成第二份 backend。
- deai 不随 backend 打包是正确的，宿主使用自己的运行时副本。
- **当前安装包不是完整的独立桌面运行时**：打包后的 Electron 只载入 Web 壳，不会自行拉起带 Python 运行时的后端，也不会自动提供 `model_config.json`。部署目标若要“安装即可用”，需要另行设计 Python 运行时、首次配置和后端生命周期；这不是代码删除能解决的问题。
- `electron:dev` / `electron:preview` 是低成本手工别名，暂不因相似就删；`electron:nobuild` 的启动器契约不变。

### 9.3 已登记但不混入清理批的外围问题

- 单服务 Electron 脚本预设 `SERVICES_READY=1`，后端未启动时不会按文档描述自启；需单独修正门控或文档，并做隔离验收。
- 启动器契约 checker 尚未覆盖 package.json script 存在性、Electron/Vite fallback 与 POSIX 收摊端口段；当前实测值正确，但漂移时可能不被 CI 抓住。
- deai `check_stage1.py` 仍要求当前不存在的 `data/dpo`，且会写历史报告；需在临时目录复现后单独裁决，不能覆盖历史证据。
- deai 个别操作文档仍有旧绝对路径、旧 API 模式和 ft-ID 示例；只修文档，不改训练数据、日志或部署契约。
- 运行日志、`data/acceptance`、deai 数据与历史验收证据都不是死代码清理对象。
