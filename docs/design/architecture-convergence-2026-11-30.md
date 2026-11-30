# Velluma 架构收敛与模块统一施工计划

> 日期：2026-11-30  
> 性质：现行架构基准、分批清理顺序与验收门槛。  
> 原则：先证明，再删除；先收敛入口，再搬文件；每批可独立回退。  
> 本文不是又一份历史设计稿，而是本轮架构收敛的施工索引。领域行为仍以 `AGENTS.md` 与 `docs/agent/*.md` 为准。

## 1. 要解决的问题

本项目经历多轮引擎、创作流程和 UI 迁移后，当前同时存在四类代码：

1. **现役产品代码**：真实页面、API、数据库及备份链路正在使用。
2. **历史兼容代码**：没有现役 UI，但仍承担旧数据、备份还原、迁移或旧书回退职责。
3. **明确归档代码**：不参与运行，只供考古，例如 `_deprecated/`。
4. **待证死代码**：看似无入口，但尚未同时通过静态可达性、消费方检索和运行契约核验。

本轮目标不是把文件数量压得越少越好，而是让每个保留文件都能回答：

- 属于哪个产品域或共享基础设施？
- 从哪个真实入口到达？
- 它持有事实、产生提案，还是只做展示/编排？
- 如果删除，会影响哪条用户旅程、旧数据或备份契约？
- 哪组测试证明它的行为没有变化？

## 2. 现行目标架构

### 2.1 产品形态

- **一个创建入口**：`/story-create`，统一短篇/长篇建书与故事图初始化。
- **两种写作形态**：
  - 故事画布：方向、当前场、步骤与候选采纳。
  - 稿纸：NLE-ADF 3.0 作者主导续写与柔性协作。
- **同一正文事实源**：`Chapter.content_text`；候选和 AI 提案不是正文。
- **一个世界事实源**：世界事件及确定性推演；Canon、地图、时间轴和写作桥是不同消费面。
- **一个文风体系**：亲笔样本、统计指纹、负面清单与写作规矩。
- **一个 AI 设定变更协议**：交流 → 提案 → 校验 → 预览 → 采纳 → 单事务写入。
- **一套共享生成底座**：上下文装配、系统块渲染、LLM 适配、RAG、观测、用量和文本手术。

### 2.2 目标模块地图

| 产品域 / 基础设施 | 前端主入口 | 后端主入口 | 当前定位 |
|---|---|---|---|
| 案头与创建 | `features/library`、`story-graph/StoryCreateView` | books、topic research、story graph | 现役；创建编排只能有一个权威 |
| 故事画布 | `features/story-graph` | `routes/story_graph.py`、`services/story_graph` | 现役；方向与候选域，不复制正文 |
| 稿纸与自适应协作 | `features/workspace`、`generation`、`chapter-editor` | `chapter_generation/adaptive`、`services/adaptive` | 现役；作者主导，不恢复整章代笔主线 |
| 世界与真相 | `features/world` | world、canon、reader_mirror 及对应 services | 现役；世界事实与读者认知消费面 |
| 大纲 | `features/outline` | chapters spine、旧结构 API | 有画布书只读；无画布旧书仍可能使用，不能按“旧 UI”直接删 |
| 文风 | `features/style` | style routes/services | 现役 |
| 对话式设定工坊 | `features/setting-chat` | `services/setting_chat` | 现役跨域提案控制面，不另建事实源 |
| 审读与用量 | `features/insights` | quality、usage、observability | 现役只读观测面 |
| 导入、导出、备份 | import-markdown、案头备份、画布导出 | book_archive、import/export services | 现役数据资产边界 |
| 共享上下文与模型 | services/api、shared | context、llm、rag、prompts、text_surgery | 共享基础设施；禁止平行实现 |
| 数据与仓储 | types | models、repositories、database、db_sqlite | 数据契约；本轮不做破坏性表清理 |
| 历史兼容 | 无现役入口 | short_story 后端、ADF、旧实体/资产回退 | 默认保留并明确标注，逐案证明后再退役 |
| 明确归档 | `_deprecated` | `_deprecated` | 非运行代码，不进入现役 import/打包依赖图 |

## 3. 明确不做的事

1. 不做“全仓大改名”或一次性目录重排。
2. 不根据文件名、代码行数、没有前端按钮等单一证据删除后端能力。
3. 不删除数据库表、历史列、迁移条目或备份注册来换取表面整洁。
4. 不在第一批处理 ADF、short_story、旧大纲和旧实体回退；它们先归类，后逐案裁决。
5. 不改生成提示词、模型参数、上下文注入顺序、候选 CAS、世界推演或保存语义。
6. 不为“架构漂亮”引入微服务、新事件总线、新依赖注入框架或第三套写作工作流。
7. 不把测试引用误当生产可达性，也不因生产无引用就忽略测试所保护的历史兼容契约。
8. 不覆盖当前未提交的故事画布、题材调研与世界页改动；这些文件先视为在途冻结面。

## 4. 判定证据与状态标签

### 4.1 每个模块必须有的清单项

- 运行入口：路由注册、动态组件 import、应用启动、Electron/打包或启动脚本。
- 生产消费者：真实 import、API 调用、字符串路由、动态 monkeypatch 目标。
- 数据消费者：ORM、迁移、备份/还原、删除清理、原 ID 引用。
- 测试契约：行为测试、快照、纯函数对拍、真实 Electron 验收。
- 文档状态：现行领域档案、历史设计、事故记录，不混为一谈。

### 4.2 状态定义

- **ACTIVE**：有真实用户旅程或共享运行依赖，保留并维护。
- **COMPAT**：无现役 UI，但承担旧数据、迁移、备份、旧书或兼容 API；保留且集中标注。
- **ARCHIVED**：已明确退出运行，只在归档目录或 git 历史保留。
- **DEAD_CANDIDATE**：初步无消费者，待补证据，禁止直接删除。
- **DELETE_PROVEN**：生产不可达 + 全仓消费方为零 + 动态入口排除 + 数据/备份无依赖 + 测试与构建通过，可在独立小批删除。
- **SPLIT_ONLY**：仍活跃但文件过大或职责混杂；只做零行为变化拆分，不借拆分改功能。

## 5. 分批施工顺序

### 批次 0：基线与清单（当前）

1. 记录未提交工作区，冻结在途文件，不回退、不格式化。
2. 跑后端全量、前端类型检查与 Vitest，记录真实基线而非沿用文档数字。
3. 从后端 `main.py`、前端 `main.ts` 与路由入口建立生产可达图。
4. 产出模块清单：路径、职责、状态、入口、消费者、数据影响、建议批次。
5. 将“无入口”“历史兼容”“确定死代码”分开，不混成一张删除列表。

**退出门**：所有顶层目录都有状态和职责；所有删除项都有证据；当前在途文件不进入施工面。

### 批次 1：零行为变化的明显死代码与文档纠偏

优先处理：

- 已明确无生产入口、无测试契约、无数据影响的前端组件/纯函数/导出。
- 只被退役功能引用的 API 类型、常量和样式。
- 现行入口文件中的旧品牌、旧引擎、旧许可证和已删端点说明。
- README、路由注释、模块 docstring 中与当前产品明显矛盾的描述。

本批仍不碰 ADF、short_story、数据库、故事画布在途文件和世界页在途文件。

**退出门**：每批 diff 小而可解释；生产构建、类型检查、相关单测通过；无 API/schema/DB 变化。

### 批次 2：共享实现去重与入口收敛

仅对已经证明同语义、同输入输出的重复实现动手：

- 优先收敛到现有唯一权威，不新建“总工具箱”。
- 先保留委托别名，消费者分批迁移，再删除旧导出。
- 上下文装配、世界推演、文风统计等红线模块只按领域档案施工。
- 前端 API 调用按产品域归位，但不通过大规模 barrel 重导出制造隐式依赖。

**退出门**：逐函数对拍；相关领域全量测试；提示词快照与上下文零变化测试不红。

### 批次 3：大文件职责拆分

候选必须标为 `SPLIT_ONLY`，按真实状态机边界拆，不按行数机械切块：

1. 稿纸生成会话与辅助层。
2. 故事画布容器与 composables（等当前在途批结案后）。
3. 世界页容器与地图/时间轴（等当前在途批结案后）。
4. 仍活跃的后端大路由，把确定性纯逻辑下沉到所属服务域。

**退出门**：公开 props/emits、端点、存储与保存语义不变；逐文件行为测试和真实主旅程通过。

### 批次 4：历史兼容域逐案裁决

每项单独出退役单，不打包“一键清旧”：

- ADF：无前端入口不等于无 API/测试/历史价值；需决定是否转为 COMPAT 或 ARCHIVED。
- short_story 后端：先拆分“历史运行数据兼容”与“旧无人值守生成能力”，再决定端点和 runner 的去留。
- 旧大纲、角色、资产、地点回退：必须证明所有旧书已有迁移路径，且世界桥无数据回退仍可删除。
- 归档目录：不参与运行即可；是否物理删除只是仓库策略，不优先于现役代码清晰化。

**退出门**：旧备份恢复、旧书打开、删书清理、启动迁移均有明确验证；必要时保留只读兼容壳。

### 批次 5：架构防回潮

1. 形成一页现行模块地图，入口文件链接到各领域档案。
2. 增加轻量架构检查：禁止 `_deprecated` 进入生产 import、禁止已删除路由复活、检查前端分层和新增书籍级表备份注册。
3. 文档只保留一个“现行架构入口”；旧总览移动或明确标为历史，不继续维护多套现状叙述。
4. 此后新增功能先声明所属域、事实源和采纳边界，禁止在共享区另起平行实现。

## 6. 每批验证矩阵

按影响面选择，不以局部测试冒充全量完成：

| 变更类型 | 最低验证 |
|---|---|
| 前端死组件/类型/样式 | 消费方检索、vue-tsc、Vitest、生产构建 |
| 后端死模块/导出 | 静态可达与全仓检索、import main、相关 pytest、后端全量 |
| API 或路由 | OpenAPI 对拍、路由测试、前端 domain API 检索、全量测试 |
| 数据/备份相关 | SQLite 启动迁移、备份→删除→还原、原 ID/外键对拍；PG 另行说明是否实测 |
| 稿纸或画布结构 | 定向单测 + 全量 + mock 模型真实 Electron 主旅程 |
| 文档纠偏 | 链接与路径核对，不把文档更新算作代码清理完成 |

最终每批还需 `git diff --check`、许可证头检查，以及人工审查最终 diff。不得读取、打印或外发真实模型 Key，不调用真实付费 LLM。

## 7. 本工程完成的定义

只有同时满足以下条件，才能宣称“架构收敛完成”：

- 现役、兼容、归档、死代码四类边界均有清单，不再有“不知道这个目录是做什么”的顶层模块。
- 创建、正文、世界、文风、设定提案各有明确权威入口，没有平行事实源。
- 所有已删除项都有删除证据和回归结果；未删除的兼容项有保留原因。
- 没有为清理而破坏旧书、备份、迁移、正文或作者数据。
- 后端、前端、类型检查、生产构建及受影响的真实主旅程均通过。
- 新 contributor 能从现行架构文档在数分钟内定位任一用户功能的前端入口、后端入口、服务域和测试。

## 8. 批次 0 实测记录（2026-11-30）

- 工作区基线包含未提交的故事画布当前场推进、题材调研、世界页与共享 `autogrow` 改动；本轮不得把这些变更回退或混入格式化。
- 后端：`.venv\\Scripts\\python.exe -m pytest backend --ignore=backend/_deprecated -q` → **2141 passed**。现存 36 条警告（Pydantic 旧式 Config 与文风测试 engine dispose），不是本轮清理引入。
- 前端：`npm run typecheck` 通过；`npm run test -- --run` → **121 files / 1047 tests passed**。测试输出仍有既存 transport 在非浏览器环境解析 URL 的 stderr 与 composable 生命周期警告，退出码为 0。
- 生产构建：`npm run build` 通过，805 modules；既有大 chunk 与 Browserslist 数据提示保留记录，不在架构清理批中顺手改打包策略。
- 启动器：`scripts/check_launcher_contract.py` 全端契约一致。
- 未读取真实模型 Key，未调用真实付费 LLM，未修改用户书籍或真实数据库。

## 9. 批次 1 完成记录（2026-11-30）

### 前端

- 删除 6 个零引用 barrel：`services/index.ts`、`shared/index.ts`、`shared/utils/index.ts` 与 chapter-editor 三层 index。
- 删除 domain 13 个、全局 types 18 个退役类型，共 31 个；`AdfEngine` 与 `BeatSlot` 因 generation session 仍有消费者而保留。
- 修正路由入口、备份表数与 shared 深路径引用说明。
- 验证：vue-tsc、**121 files / 1047 tests**、生产构建、`git diff --check` 全过。

### 后端

- 删除 schemas/validation/world/workflows 中共 **35 个不存在的 `__all__` 名**。
- 删除空 `backend/config`、零消费 `critique_prompts.py` 与 `format_prompts.py`；`world_state_prompts.py` 移入 `_deprecated/services/prompts/`。
- 修正 main、routes、数据库、context/generation/style/observability/prompts 的现役职责说明；OpenAPI title、health service、路由顺序与迁移未改。
- 验证：prompt + formatting 定向 **102 passed**；后端全量 **2144 passed**；import 冒烟与 `git diff --check` 通过。

### 独立路径修复

- 架构审计发现 adaptive 两个本地台账在拆包后默认误指向 `backend/data/`；先新增回归测试并确认两项失败，再修 `parents[4]`。
- 新路径测试 + 清空协作事件 + 开章卡/读者清单 + 整书备份往返 **19 passed**；未迁移或删除任何真实台账。事故记录见 `docs/incidents/nle-adf.md`。

### 文档与下一批边界

- 新增现行模块地图 `docs/architecture-current.md`，并接入 AGENTS 与 README；测试基线同步 testing guide。
- 第一批只证明“明显死代码可安全删除”，不代表 ADF、short_story、旧实体、旧大纲或所有大文件已完成收敛。
- 下一批优先：generation session 恒假旧状态与旧快照类型（单独小批）、`world_state_schemas` 两个消费者迁移、后端重复二传手；冻结的故事画布/世界面继续不碰。

## 10. 批次 2A 完成记录（2026-11-30）

### 前端：生成会话回到 adaptive 单一路径

- `useGenerationSession.ts` 从 910 行降至 **570 行**：删除旧 stage/generating/engine/stepProgress、localStorage 快照、不可达 abort、作者拍与碎片快照状态及恒假键位分支；公开接口只保留 adaptive 现行状态、章节绑定与注入器。
- `loadForChapter` 现为绑定 chapterId + 清 error + 复位幽灵/暂留，不再读写 `velluma:gensess`；旧快照保持原值但不消费。`AdfEngine` 与 `BeatSlot` 随最后消费者删除。
- Workspace 同步删除恒空/恒假的旧状态消费；adaptive 键位、真实 `_adaptiveAbortFn`、清脂、卡舱与幽灵行为不变。
- 新行为测试 9 项覆盖旧快照零读写、接口移除、章节绑定、adaptive 激活与瞬态复位；全量 **121 files / 1052 tests**、vue-tsc、生产构建通过。

### 后端：兼容 shim 与二传手收敛

- chapter_publishing 与 snapshot_extractor 直连 `backend.schemas.world_state`，删除 `backend/world_state_schemas.py`。
- chapter_optimization 直连 `workflows.refining`；generation/chapter 只保留角色动态状态职责，generation barrel 删除 refine/LLM 二传导出。
- 删除仅有死 barrel 消费者的 `expand_inspiration` / `expand_outline`。
- 定向 **7 passed**、后端全量 **2144 passed**、import 冒烟与 `git diff --check` 通过。

## 11. 批次 2B 完成记录（2026-11-30）

- `frontend/src/types/index.ts` 从批次 1 后的 552 行降至 **361 行**：删除 18 个仅簇内互引的旧生成/双轨/抽取/章节卡类型，并清除最后孤立的 `ReasoningConfig`。现役 `ChapterCard.vue` 使用自己的 `ChapterCardData`，旧 `ChapterCard` 接口不再保留。
- 清理恒假的 `aiStateError` 三层 props 透传与对应样式；`aiStateLabel` 的 adaptive 展示不变。
- Vite dev proxy 移除 Refinery/advance-beat 两个已退役 SSE 匹配，保留 stitch-ghost、audition 与 ADF generate。
- 前端 **121 files / 1052 tests**、vue-tsc、生产构建与 `git diff --check` 通过。

### 当前下一步

- 前端共享类型已收敛到现役面；后续不为“精简”继续删有消费者的字段。
- 后端 routes 桶、core/utils 空桶只列候选，不为统一而统一；ADF/short_story 维持兼容边界。
- 启动器/Electron/deai 外围审计完成后补入模块地图；冻结的故事画布与世界功能继续不搬动。

## 12. 外围审计与打包边界（2026-11-30）

- 启动器、Electron 与 deai 模块地图已补入 `docs/architecture-current.md`：dev/prod/monitor/macos 的有意重复不得合并；deai 宿主与模型侧的运行时副本也不得按普通重复代码删除。
- backend `extraResources` 新增 filter：排除 `_deprecated`、`__pycache__`、`.pyc`、`test_*.py`、`conftest.py`、`testkit.py`；源文件全部保留。
- 本地离线 `electron-builder --dir` 实测：resources/backend 313 个文件，运行入口存在，所有排除项为 0；源端过滤集合与产物逐文件一致，app.asar 未形成第二份 backend。未启动 Electron、后端或真实模型。
- 部署边界另案登记：当前打包壳不能独立提供 Python 后端和首次模型配置，不能把本批打包排除宣称为“安装包已可独立运行”。单服务 Electron 的 SERVICES_READY 门控、checker 覆盖缺口和 deai 文档/检查问题均留独立小修，不混入死代码清理。

## 13. 批次 2C：后端空桶收敛（2026-11-30）

- `core/__init__.py` 与 `services/utils/__init__.py` 删除无消费者的全部 re-export，只保留真实子模块索引；`from backend.core import model_config` 等 Python 子模块导入路径不受影响。
- routes 桶删除 short_story 重复导出，main 继续直连并注册同一历史兼容路由，其他路由与注册顺序不变。
- import 冒烟通过；后端全量 **2144 passed**；`git diff --check` 通过。

## 14. 批次 3A：世界观文本脱离 ADF（2026-11-30）

- 新增 `services/context/worldview_text.py`，逐字迁入世界观文本构建、结构化/旧格式/字符串解析与截断逻辑；prompt 文案和边界不变，不反向依赖 ADF。
- adaptive `settings_bundle` 改直用 context；ADF `setting_resolver.build_worldview_text` 保留兼容转出口，ADF route 与归档调用面不变。其余场景设定函数继续通过薄 `_truncate` 委托共享实现。
- 新增 9 项纯函数对拍；新测试 + ADF + stitch 定向 **135 passed**，后端全量 **2153 passed**；import 冒烟与 `git diff --check` 通过。
- 由此解除“adaptive 必须 import 旧 ADF 包”的架构错位。ADF 是否归档仍是独立端点/兼容决策，不借共享件迁移暗删。

## 15. 第二轮：生产不可达项清零（2026-11-30）

### 前端

- 删除 66 行纯透传 `components/ChapterEditor.vue`，Workspace 直连 ChapterEditorContainer；props/listeners/page-top 逐项对拍，容器三层链路文档同步。
- 删除 resetUiPrefs、SceneBlockRef/findSceneBlocks、readFindSearch、IngestResult、BookMenuAction 等零引用辅助导出。
- 删除文件级孤儿 `StorySceneBoard.vue` 与 `mapResize.ts`（后者连同 4 个仅保护死模块的测试）；同时清除 useStoryGraph 只服务旧 openScene 的 CanvasLayer/scene/detail 状态。
- 生产不可达文件仅剩正常环境声明 `vite-env.d.ts`；当前 **120 files / 1048 tests**、vue-tsc、生产构建通过。

### 后端

- generation/workflows/context/rag/text_surgery 的包根 re-export 全部收敛为模块索引，子模块实现保留；删除零消费者 `calculate_time_decay_score`。
- 从 backend.main 复算：非测试不可达模块 **0**，全仓失效 `__all__` 名 **0**。
- memory/stitch/optimization 定向 **128 passed**，后端全量 **2153 passed**；import 冒烟与 `git diff --check` 通过。

### 本阶段结论

- 已完成的不只是文件数量下降：创建、正文、世界观文本、生成会话、共享类型与包入口都有明确现役边界。
- ADF、short_story、旧实体与旧大纲仍以 COMPAT 明示保留，未为追求“零旧代码”破坏旧书、备份或 API。
- 后续主要是活跃大文件拆分、重复实现归并和兼容域逐案裁决，不再把可安全删除的明显死代码列为未决项。

## 16. 架构防回潮（2026-11-30）

- 新增 `scripts/check_architecture_contract.py` 并接入 CI 阻断：退役文件不得回潮、活跃 backend 不得 import `_deprecated`、字面量 `__all__` 必须有真实绑定、presentation 不得直连 transport/stream、backend 打包排除规则必须存在、现行模块地图必须存在。
- 本地 venv 与系统 Python 均实测 **6/6 PASS**，`py_compile` 与 `git diff --check` 通过；脚本索引已补入 `scripts/README.md`。
- 该检查只锁低风险不变量，不在 CI 误算动态可达图；完整静态审计与真实主旅程仍按本计划各批退出门执行。

## 17. 严格重复实现归并（2026-11-30）

- `isStaleRetryPayload` 统一使用 `chapter-editor/saveFailureText.ts`；story-graph 的 `canRetryChapterSave` 与平行守卫已删除，writeEpoch 只管 Epoch 计数。
- 粘贴场景标识净化统一使用 `extensions/SceneBlock.ts::stripSceneMarkersForPasteHtml`；story-graph engine 的平行实现已删除。
- 两个测试文件改为只测正典，定向 **11 passed**；全量 **120 files / 1048 tests**、vue-tsc、生产构建、架构契约与 `git diff --check` 全过。
- QuickEventNote 两版按任务场景区分保留，避免把不同交互职责误判成必须合并的重复组件。
