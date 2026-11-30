# Velluma AI 小说写作助手 - Agent 开发指南

AI 驱动的长篇小说写作桌面应用（FastAPI + Vue3 + Electron）。许可证：PolyForm Shield 1.0.0（源码公开，禁止竞品商用）。

> **引擎现状**：后端生成设施——**NLE-ADF 3.0 自适应流**（`/adaptive/*`，**前端默认且是未来唯一主线**）；**BS-ADF 已整体归档** `backend/_deprecated/`（2026-08-19，涌现抽取迁出为 `services/adaptive/emergent_facts.py`）；**ADF**（V3.2，引擎本体保留但前端已无 UI 入口）；**Refinery 已拔除**（2026-09-12：手术原语迁 `services/text_surgery/`，读者反馈收编 `/adaptive/reader-feedback`）。
>
> **演进唯一权威**：`docs/iteration-roadmap.md`（已完结期次长叙事归档于 `docs/roadmap-archive.md`）。**各领域带日期的施工/事故叙事**已归入 `docs/incidents/`。本文件只沉淀全局契约与速查：领域细节以「领域档案索引」表所指档案为唯一权威，本文件对应节只留速查红线+指针。
>
> **现行模块地图**：`docs/architecture-current.md`（功能入口 / 服务域 / 事实源 / ACTIVE·COMPAT·ARCHIVED 边界）；架构收敛施工顺序与证据门槛见 `docs/design/architecture-convergence-2026-11-30.md`。

## 领域档案索引（改代码前按需必读）

本文件是全局契约与速查；四大领域的完整细节已拆分为按需加载的档案，**动手改对应领域前必须先读**：

| 要动的领域 | 必读档案 | 施工/事故日志 |
|------------|----------|----------------|
| NLE-ADF：心跳/挂件 dock/stitch 续写/细纲胶囊/沉淀/完稿审计/意图感知/上下文装配/约束治理 | `docs/agent/nle-adf.md` | `docs/incidents/nle-adf.md` |
| 编辑器本体：标点归一/粘贴净化/查找替换/排版 token | `docs/agent/editor.md` | `docs/incidents/nle-adf.md` |
| 世界设定层：活舆图/事件溯源推演/时间轴/world_bridge/写作桥/真相层 Canon | `docs/agent/world.md` | `docs/incidents/world.md` |
| 文风页：指纹/样本库/负面清单/写作规矩/试衣间/语义扫描/章级特例卡 | `docs/agent/style.md` | `docs/incidents/style.md` |
| 对话式设定工坊：会话/提案/严格 JSON/校验/预览/采纳/单事务/15 target 矩阵/8 端点 | `docs/agent/setting-chat.md` | `docs/incidents/setting-chat.md` |
| 创建前题材灵感：公开榜单与 RSS 调研/来源白名单/长短篇过滤/采纳回填 | `docs/agent/topic-inspiration.md` | `docs/incidents/story-graph.md` |
| 故事画布：稳定场景身份/图结构事务/当前场候选与采纳 CAS/按幂等键取消/写后对账/AI 建议/快照/导入导出/Chapter 级写入 Epoch/一书一权威闸/画布内本章检查 | `docs/agent/story-graph.md` | `docs/incidents/story-graph.md` |
| 启动器/监控台/端口契约/日志架构/收摊停止 | `scripts/README.md` | `docs/incidents/launcher.md` |
| deai 去 AI 味小模型集成 | `docs/deai-integration.md` | — |
| 测试怎么写/放哪/怎么跑/改码后更新哪些 | `docs/testing-guide.md` | — |

---

## 技术栈

**后端** (`backend/`)：FastAPI 0.109 · SQLAlchemy 2.0.25（异步）· **SQLite（aiosqlite，默认——不设 DATABASE_URL 即 `data/velluma.db`，零外部依赖）**或 PostgreSQL 14+pgvector（显式设 DATABASE_URL 的专业级路径）· asyncpg 0.29（PG 路径）· OpenAI SDK 1.10（LLM 与 Embedding 同走 OpenAI 兼容协议）· Uvicorn 0.27 · pydantic 2.5.3 / pydantic-settings 2.1.0 / tenacity 8.2.3。根目录 `requirements.txt` 与 `backend/requirements.txt` 内容一致（两份均可，均含 `jieba`/`python-multipart`）。

**前端** (`frontend/`)：Vue 3 ^3.4.15（Composition API）· TypeScript ^5.9.3 · Vite ^5.0.12 · Tailwind ^3.4.1 · TipTap ^2.24 · Electron ^28.3.3。

**环境要求**：Python 3.12+（`.python-version`）· Node 18+。数据库默认 SQLite **零外部依赖**（`data/velluma.db`）；PostgreSQL 14+ 仅在显式设置 `DATABASE_URL` 走 PG 路径时需要（pgvector 为该路径的专业级向量记忆）。

---

## 运行与构建

### 后端
```powershell
.venv\Scripts\activate
pip install -r requirements.txt
python backend/main.py          # 默认端口 8002，被占则扫描 8002~8100，写入 data/port.txt
```
端口可用 `VELLUMA_PORT` 指定跳过扫描。

### 前端
```bash
cd frontend
npm install
npm run dev          # 固定 5175（vite.config.js strictPort: true）
npm run typecheck    # 类型检查
npm run build        # 生产构建
```

### 桌面应用（推荐开发方式）

启动脚本收敛于 `scripts/`，2026-09-19 起按**环境/功能完全隔离**分文件夹（用户拍板）：`scripts/dev/`（开发调试·后端热重载）与 `scripts/prod/`（正式生产）各四入口（后端 / 前端 / Electron / 一键三端），`scripts/monitor/`（.vbs 网页监控台+后台监督者）完全自持，`scripts/macos/{dev,prod}/` 为 macOS 对称实现，收摊脚本 `scripts/stop-velluma.{bat,ps1,sh}` 在 scripts 根全局通用。**每文件夹互不复用、互不引用**（monitor 的 dev_dashboard.py 是私有副本，即使逻辑相同也单独一份）：

```powershell
# Windows
.\scripts\dev\start-all.bat        # 开发调试（后端热重载 + Vite + Electron，自动开 DevTools）
.\scripts\dev\start-backend.bat    # 单独后端（热重载前台直跑；frontend/electron 同款单飞脚本）
.\scripts\prod\start-all.bat       # 生产体验（npm run build + Electron 载入 dist，无 Vite 无 DevTools）
.\scripts\dev\start-all.ps1 -ElectronOnly   # 仅 Electron（前后端已在运行）
.\scripts\dev\start-all.ps1 -SkipBackend    # 跳过后端
.\scripts\dev\start-all.bat -Force          # 清理端口冲突后启动
.\scripts\stop-velluma.bat         # 全局一键收摊（dev/prod/monitor 通用）
```

```bash
# macOS / Linux（bash，编排逻辑与 Windows 对称）
./scripts/macos/dev/start-all.sh   # 开发调试（后端热重载）
./scripts/macos/prod/start-all.sh  # 生产体验
./scripts/macos/dev/start-all.sh --dry-run     # 仅打印将执行的命令
./scripts/stop-velluma.sh          # 全局收摊
```

```powershell
# 网页监控台（scripts/monitor/，与前台启动完全隔离）
wscript scripts\monitor\start-background.vbs          # 后台模式·无热重载（无终端窗口）
wscript scripts\monitor\start-background-debug.vbs    # 后台模式·监督者 mtime 热重载
```

**完整启动器契约见 `scripts/README.md`（编辑启动脚本/监控台前必读），事故史见 `docs/incidents/launcher.md`。**速查三红线：

- **全端契约自检 `scripts/check_launcher_contract.py`（CI 阻断步）**：端口段（后端 8002~8100 / 前端 5175~5285，前端段仅 dev 环境持有）与 electron npm script 名写在 22 个检查面里对拍防漂移；改端口段须同时改全部实现再改该脚本常量。
- **环境/功能隔离纪律（用户拍板勿回退）**：dev / prod / monitor 三文件夹各自成文互不复用（宁可重复不可共享）；新入口进对应文件夹自带一份实现。
- **日志架构=文件为真相源**：编排核心直写 `logs/dev_backend.log`/`dev_vite.log`/`dev_electron.log` + 启动器叙事进 `dev_sys.log`；控制台显示可弃，数据不丢。

其余六条不变量（收摊/停止双闸、`electron:nobuild` 统一、stdin 切断、vbs 纯 ASCII+CRLF、pythonw 两进程对链、.ps1 编码与 `-f` 坑）全文见 `scripts/README.md`。

---

## 目录结构（仅关键标注）

```
backend/
├── main.py                 # 入口、路由注册、静态服务、CORS、asyncio 静默处理器
├── models/                # ★ ORM 模型包（42 表按领域分 10 子模块——_common/narrative/entities/memory/generation/style/canon/world/setting_chat/story_graph，__init__ 全量 re-export，`from backend.models import X` 消费面零变化；跨模块 relationship 挂接在 _links.py）
├── database.py             # 异步引擎 + 启动时自动迁移（MIGRATIONS 列表）+ 向量维度迁移
├── core/  (config 端口扫描 / model_config 读 model_config.json / dependencies / exceptions)
（backend/config/ 已于 2026-11-30 删除：intent_driven/intent_engine 早已无现役文件或消费者；V4.0 参数推导层归档在 _deprecated/config/）
├── routes/                 # API 路由（均在 main.py 注册）
│   └── chapter_generation/ # 包结构：__init__ 合并 adf/adaptive router + extra_router
│       ├── adaptive/      #   ★ NLE-ADF 3.0（前端默认；拆包：schemas/heartbeat/settle_finish/stitch/preview/spine/world_read/events 八子模块 + __init__ 合并 router；确定性闸门/后处理下沉 services/adaptive/stitch_gates.py）；usage.py 同包：/adaptive/usage 章/书两级聚合
│       ├── adf.py          #   /generate-adf（引擎本体保留，前端已无 UI 入口）
├── schemas/  repositories/
└── services/
    ├── llm/ (client.py REASONING_DISABLED / embedding.py OpenAI 兼容向量 / proxy / formatting / pricing.py 价目纯函数 / reasoning_adapter.py 思考方言，云端五厂商方言 docs/model-vendor-matrix.md 唯一事实源)
    ├── observability/ (run_trace.py: logs/trace_*.jsonl / run_recorder.py: GenerationRun 落库)
    ├── nlg/ (去 AI 味洗涤 de_ai_washer.py)
    ├── prompts/            # Prompt 模板（改后即时生效，无需重建）。含 adf/dde/nle/adaptive_prompts 等 + 测试
    ├── context/            # ★ settings_bundle.py（NLE-ADF 3.0 设定数据共享加载器）+ loader.py
    ├── rag/  (三活件：recall.py 唯一检索入口 + lexical.py 纯函数 + memory_indexing.py 写侧)
    ├── style/  (★ 文风体系：extractor.py 样本提炼 / cliche_provider / fingerprint.py 统计规范实现 / retrieval.py 作者样本检索)
    ├── validation/  (代码级 + LLM 级审计，服务 /chapters/{id}/quality-report 路由)
    ├── story_graph/ (★ 故事画布：scene_blocks 稳定场景身份 / structure 图纯函数 / graph_service 结构事务 / candidates 当前场候选与采纳 CAS / proposals AI 建议 / graph_context 同源装配；服务 /story-graph* 路由)
    └── workflows/
    │   ├── adf/            # V3.2 ADF 引擎（自包含，前端无入口）：adf_workflow 主类 + 各 phase 模块 + 3 单测
    │   ├── short_story/    # 短篇一次性交付原型：双确认/冻结文风/逐场 runner/原子 CAS 防覆盖
    │   ├── conftest.py     # ★ autouse fixture，防 asyncio 事件循环污染（见"测试"节，勿删）
    │   ├── sentence_integrity.py  # 残句门禁 + repair_single_defect 单条修复（服务 /adaptive/fix-sentence）
    │   └── refining.py     # ★ 共享（前端在用，非废弃），服务 chapter_optimization 路由
    （refinery/ 已随 Refinery 拔除移除；手术原语现居 services/text_surgery/，见引擎对照表）

frontend/
└── src/
    ├── components/         # 通用组件（⚠ 不受分层约束，部分直接 import services）
    ├── extensions/         # TipTap 扩展
    ├── features/           # 分层架构：*/containers + */presentation
    │   ├── generation/     # useGenerationSession 会话状态机 + useAdaptiveAssist 辅助层 + SparkDock/BeatCardDock/IgnitionCard
    │   ├── workspace/ chapter-editor/ outline/（大纲板=故事线俯视板，engine/storyline.ts 纯函数） library/ insights/ app/ extraction/ import-markdown/（新建唯一入口=LibraryView → /story-create，短篇/长篇统一进故事画布）
    │   ├── world/         # ★ 活舆图（世界+伏笔/期待/世界观+真相层 Canon）
    │   ├── story-graph/   # ★ 故事画布（engine 纯函数 + composables + 三层画布/阅读/分镜/章节/快照；容器 StoryCanvasView）
    │   ├── style/         # ★ 文风页 S1（样本库+笔迹指纹+负面清单+章对账）
    └── services/api/  domain/（业务 API：index.ts 聚合 bookApi/chapterApi + adaptive/world/canon/asset 等 *.api.ts）/ stream/（SSE）/ transport/（HTTP）

deai/                   # ★ 去AI味小模型子项目（自训 Qwen3-4B+LoRA，百炼部署；契约唯一权威 deai/docs/contract.md，docs/deai-integration.md 管宿主集成）
backend/_deprecated/  # 废弃引擎归档（V3.0/V3.1/V4.0 + BS-ADF；不参与 import 链，详见该目录 README）
data/ logs/ .venv/
```

---

## 核心架构要点

引擎各有独立工作流类与精修实现，**互不共享编排代码**（底层 LLM/观测/RAG 共用）。

### 引擎对照

| 引擎 | 端点 | 主类/模块 | 用途 |
|------|------|------|------|
| ★ **NLE-ADF 3.0** | `/adaptive/heartbeat`+`/stitch-ghost`+`/settle`+`/finish`（响应带 `reader_ledger` 读者清单）+`/fix-sentence`+`/spine`+`/spine-suggest`+`/model`+`/context-preview`+`/usage`+`/event`+`/constraints/summary`+`/opening-card`（开章卡：空章四面镜子零 LLM）+`/ask-book`（问书：`??` 行间手势，六类纯代码直答+LLM 笼）等 | `adaptive/` 路由包 + `settings_bundle.py` + `adaptive_prompts.py` + `stitch_gates.py` + `services/world/reader_ledger.py`（开章卡/读者清单聚合）+ `services/world/ask_book.py`（问书混合驱动） | **前端默认**（作者主导写作+AI 柔性共生，无预设拍） |
| **短篇一次性交付（原型，前端已退役）** | `/books/{id}/short-story/runs` 等历史端点 | `services/workflows/short_story/` + `routes/short_story.py` | 2026-11-29 起旧新建页 / 工作台 / 前端 API 全删；后端仅为历史数据与备份兼容暂留，不得接回 UI |
| ★ **故事画布（R1）** | `/books/{id}/story-graph`+`/story-graphs/{id}/changes`+`/view`+`/proposals`+`/export`+`/import-*`+`/snapshots`+`/story-nodes/{id}/text`+`/context-preview`+`/text-candidates`+`/story-text-candidates/{id}/apply|cancel`+`/story-graph/usage` | `services/story_graph/` + `routes/story_graph.py` + 前端 `features/story-graph/` | 作者逐场确认走向、AI 只写当前场、作者改过认可后继续（设计稿 21） |
| **BS-ADF** | （端点已摘除） | （已归档 `backend/_deprecated/bsadf/`） | **已归档 2026-08-19**（思想去向见 `_deprecated/README.md`） |
| ADF | `/generate-adf` | `ADFWorkflow`（`workflows/adf/`） | 引擎本体，前端已无 UI 入口 |
| ~~Refinery~~ | （已拔除 2026-09-12） | 手术原语迁 `services/text_surgery/`；读者反馈迁 `/adaptive/reader-feedback` | **整体退役** |
| 章节优化 | `/optimize_chapter`+`/optimize_selection` | `refine_draft`（`workflows/refining.py`） | 章节重写/局部优化（前端在用） |

### NLE-ADF 3.0 自适应融合写作台（前端默认且唯一写作路径）

作者主导打字 ≥4 字即激活（`authorLane=composing`），AI 柔性共生、不跑整章管线。**完整契约唯一权威 `docs/agent/nle-adf.md`（编辑前必读——端点总表/状态机/挂件铁律/三键阶梯/细纲胶囊/问书/意图/装配/约束治理/关键质量护栏/RAG 记忆流全在档案）**，施工/事故史见 `docs/incidents/nle-adf.md`。速查红线：

- 心跳 `/adaptive/heartbeat` → 挂件四槽位（landing/toward_beat/echo/ambient，note 一律后端拼装不经 LLM）；卡舱入口=Tab 唯一恒 force_refresh；段落停在半句不生发且 `dock_muted=true`。
- 续写 `/adaptive/stitch-ghost` 五模式**追加式契约勿回退拼回**（接缝三护+复读剥离）；FIM 中插桥接 `suffix_anchor`；`reapGhostIfDead` 勿删；三键阶梯 Tab 采纳·Enter 暂留·Esc 丢弃。
- 取源唯一权威 `services/adaptive/paragraph_source.py`（layer1_facts 不得代替正文进 prompt）；装配唯一入口 `services/context/stitch_context.py` 与 `/adaptive/context-preview` **同源共用（红线：禁止平行实现）**；注入序唯一权威 `render_system_blocks`。
- 沉淀 `/adaptive/settle` 纯手动 Ctrl+Enter；意图三级源链（spine 0.9 > 大纲 0.85 > LLM 反推 0.55/0.4，消费阈 0.5，衰老闸 `INTENT_STALE_CHARS=100`）。
- 感知常驻（用户拍板）：切页只 `detach`、心跳用 `_lastCtx` 快照+章节纪元守卫；全量停机只随应用关闭。协作埋点只留机制四件+传感器（05 瘦身）；auto-read 双触发+预算闸；`quiet_learning` 静音派生不落库。

### 对话式设定工坊（Setting Chat）

世界/大纲/文风三页的 AI 共创设定工作台（**默认第一入口**：三页默认首屏=全页共创工作台 `mode="page"`，传统视图为辅助视图；默认常量 `DEFAULT_SETTINGS_WORKSPACE_MODE='chat'` 用户拍板勿改回 manual；三页 `v-show` 常驻不重 init 不丢草稿、`:key=bookId` 仅切书重建；modal/page 共用同一 Workspace 与状态机禁止两套；Outline/Style 采纳刷新前先 flushSave，保存失败中止刷新防静默丢手编——设计 `docs/next-phase/16-ai-first-settings-workspace.md`）：作者与 AI 交流 → 严格 JSON 提案 → 确定性校验 → before/after 预览 → 逐项采纳 → 单事务写入。**完整领域参考 `docs/agent/setting-chat.md`（编辑前必读）**，施工/事故史 `docs/incidents/setting-chat.md`。速查红线：

- AI 永远只产提案不落库；apply 单事务全滚语义；preview 与 apply 共用同一 validator（禁止平行实现）。
- 不写 legacy 旧表（characters/assets 等只读回退）、不写正文、不做地图图片/手绘、样本管理动作手编（对话只允许 `style_sample.intake` 且只收作者原文）。
- world_event 只 append/supersede（append-only）；target×action 封闭枚举 15 类（以 protocol.py 为准）；book_meta 禁改 title。
- 测试 LLM 全 mock——凡经路由的测试必须替换 `protocol._default_llm_caller`（曾因此触发一次真实调用，见 incidents，勿重蹈）。

### 故事画布（Story Canvas，写作工作区的第二种工作形态）

作者用节点掌握方向，AI 只写当前场；**完整契约唯一权威 `docs/agent/story-graph.md`（编辑前必读）**，施工/事故史 `docs/incidents/story-graph.md`。速查红线：

- 稿纸 `/workspace/:bookId/:chapterId?` 不变；画布 `/canvas/:bookId/:chapterId?` 同一 `railKey=workspace`、独立编辑器栈（不挂全局 `chapterEditorHandle`、不触发心跳/幽灵），两形态经 Chapter 级写入 Epoch 互斥（离开稿纸先冲刷保存；图 apply/亲笔落稿后同步 store；旧失败保存重试被 `isStaleRetryPayload` 拒绝）。
- `Chapter.content_text` 仍是唯一正文事实源；图不存第二份正文，候选物理隔离。场景归属 = `<section data-story-node-id>`（`extensions/SceneBlock.ts`：粘贴一律解包不复制标识；`addAttributes` 必须返回对象）。
- 当前场未认可不自动推进；候选 apply 只在 pending 且三重基准（图版本/节点版本/整章哈希）与归属重验后原子写入（Chapter CAS）；取消晚到结果丢弃，重启标 interrupted；AI 建议/展开只返回临时建议不落图。
- 上下文装配复用 `assemble_stitch_context` + `render_system_blocks`（禁止平行实现）；用量独立记账 `story_graph.*` / 链路「故事画布」。
- 五表入备份注册、原 ID 直复（正文标识与节点 UUID 互相引用，不得重映射）；删书清理 `trace_story_graph_{graph_id}.jsonl`。
- **一书一权威**：一本书建了画布后，旧大纲板/设定工坊大纲域只读（服务端 `legacy_structure_locked` 409 闸；旧大纲可导入、可在画布继续；`Chapter.spine` 不在此列）。旧短篇前端已退役，后端历史写端点仍受同一防护。
- 取消在等模型的整段时间里可达：按 `request_id` 取消（取消先于创建 → 记意图、落库即取消、不调模型）；写这一场仍是同步请求（未做 SSE）。
- 「本章检查」从画布真实调用 `/adaptive/finish`（零新增实现）：正文不足如实「未运行」、AI 审阅缺席如实降级；重检旗标只在真实运行后清除，禁止用导航/清旗标冒充检查完成。
- 稿纸旧失败保存重试带 `base_content_hash`（`PUT /chapters/{id}` 服务端 CAS）；本地草稿早于画布写入时默认「保留画布版本」；`useConfirmDialog` 请求归属发起组件（卸载不误取消别人的对话框）。
- **作品类型（`Book.work_kind`，22 文档 §13）**：`novel`=长篇分章，`short_story`=单篇正文；`Chapter` 仅作统一存储容器，短篇 UI 不得出现第 N 章、章节目录、稿纸或新建章。统一创建页为短篇 / 长篇分别写入真实类型，历史短篇运行由数据迁移识别，其他旧书默认长篇且可在「编辑作品资料」纠正；不按章节数猜类型，非 NULL 的显式选择永不覆盖。
- **当前场聚焦工作区（现行设计 `docs/design/story-canvas-scene-progression.md`，取代旧 272px 中央提纲）**：故事地图与当前场在中央切换，正文进入当前场即加载。宽屏 = 340px「总括 / 推进」左栏 + 连续正文右栏（工作区上限 1440px、正文纸面约 760px）；方向全部字段在左栏原位展开，路径 / 结构操作 / 画面参考低频折叠。中窄屏（≤1093px）左栏回收为入口 + 摘要，点开 `min(360px,88vw)` 保活抽屉（同一 DOM 与 dirty 状态），点外 / Esc 关闭并回焦，Esc 仍须给？号让位。写作范围共用同一候选与 Chapter 事务：整场 `write`、当前步 `write_step`、剩余 `write_remaining`；每次生成与采纳都停下，不自动连写下一步 / 下一场。步骤进度 = approved 步骤的 accepted 连续前缀，只由单步 / 剩余采纳、亲笔确认或显式重置写入；**不建立步骤—段落映射、不猜已采纳步骤的正文范围**，单步 / 剩余只追加不替换前缀，accepted 步骤由服务端锁定。写后核对仍取 TipTap 实时草稿只读分段显示、证据唯一命中才就近，原编辑器 `v-show` 保留选区 / 撤销 / 保存；全部可保存字段仍进 `detailDirty`，候选 CAS / 生成 / 取消 / 一书一权威与地图 DOM / 视口不变。**作者文案与帮助**：加快节奏 / 放慢节奏 / 按原设定重写等直白动作名，修改规则集中进 `components/HelpHint.vue`；风险不藏 tooltip，`StoryNodeDetail` 的 Esc 必须 `defaultPrevented` 让位。

### 世界设定层（World，★ 静态设定的唯一编辑源与生成数据源）

事件溯源式世界建模器：`world_events`（append-only 事实源，11 种事件类型）+ `world_entities`/`world_locations`（parent_id 树）/`world_relations` 折叠推演，活舆图单画布（Leaflet+编年史时间轴）。**完整领域参考 `docs/agent/world.md`（编辑前必读）**，施工日志 `docs/incidents/world.md`。速查红线：

- 推演唯一权威 `compute_world_state_from_events` 纯函数，**前后端同构**（`features/world/engine/`，改任一侧必须同步）；生死语义「出场即活」。
- 生成桥接 `services/context/world_bridge.py`：世界有实体即 world 优先；`visibility=private` 档案不进 prompt 文本、改入 secrets 通道（双轨纪律）；桥接失败/世界为空回退旧表。
- 时间轴持久化红线：视野窗口浮点年合法性只看日空间非空（**勿改回 start<end**）；`PATCH /books/{id}/timeline-view` 必须携带 `{cursor, range}` 全量快照；勿用 localStorage 存世界页状态。
- 写作桥：`/world/scene-slice`（此刻切片）/`context-card`（情境浮卡）/`parse-event`（Alt+N 速记，**解析/落库分离红线**——只产草稿绝不落库）/`state-for-chapter/{id}`（在场推演）；光标派生场景 `active_scene.py`。
- 真相层：`[private]/[public]/[hook]` 三段格式**冻结不动**；字段级分层 `field_layers` 五条消费线；因果图谱已退役但后端边表/CRUD 与 `/impact` 路由保留勿删。
- 活舆图底图两条几何红线（2026-11-24）：① `project()` 只回答「点画在哪」，**闭合环不得在它取模之后做面积 / 简化 / 平滑**——跨画布边缘（140°W，阿拉斯加/育空）的环会被撕成两半，纹理掩膜与矢量线稿两个生成器同此一条（当天两处同时发病：假陆地横带 + 横穿画布的假直线）；② 图集之外是海、世界左右循环，3D 地形与矢量线稿的循环副本必须成对。判据见 `docs/agent/world.md`，事故见 `docs/incidents/world.md`。

### 文风页（Style）

作者笔迹独立工作台（`/style/:bookId`，`features/style/`），权威设计 `docs/style-paradigm.md`（三平面分权）/ `docs/style-module-redesign.md`。**完整领域参考 `docs/agent/style.md`（编辑前必读）**，施工日志 `docs/incidents/style.md`。速查红线：

- **同一把尺子**：`services/style/fingerprint.py` 是句长切分/字数/CV/对话统计的规范实现，审计侧从此 import；改统计口径先跑 `test_fingerprint.py`（19 项对拍锁定）。
- 负面清单四源唯一权威 `services/style/prohibitions.py`；severity 两档，硬禁只提示、**绝不自动改正文**。
- 写作规矩（质感契约）唯一权威 `services/style/texture_contracts.py`（按书可覆盖，缺键=系统默认零变化）；执法词表旁路合并不进四源。
- 零变化契约：无文风卡、本书无样本且全局笔迹库为空的书 prompt 逐字节不变（`test_style_injection.py` 锁定）；章级卡=整卡覆盖，统一入口 `get_effective_card`。
- 意图旋钮已退役（字段冻结只读）；收敛两支柱=亲笔样本 few-shot + 负面清单执法；语义扫描挂点**仅在** `/adaptive/finish`（红线）；架构不变量=采纳线：线后作者文本永远只提示。

### deai 去 AI 味小模型（子项目，`deai/`）

自训「去AI味」改写小模型（百炼 SFT Qwen3-4B+LoRA）。**宿主集成唯一权威 `docs/deai-integration.md`、模型侧契约唯一权威 `deai/docs/contract.md`（编辑前必读）**，本节只留三速查：

- 配置节 `model_config.json` 的 `deai`（enabled/api_key/model/base_url）：**未配置=零调用、幽灵文本逐字节零变化**。
- 服务包 `backend/services/deai/`：`polish_fragment` 公共入口 + 契约§6 事实闸保底回退原文 + 宿主侧保名闸；挂点 stitch-ghost 呈现平面（≤100 字契约窗，burst/outline 长稿跳过）。
- ⚠ 调用三要点（勿改）：DashScope **原生**端点 / model 填部署名（非 ft-ID）/ `enable_thinking=false`；超时 8s，超时即保底回退。

### ⚠ 后端运行/落库边界（编辑前必读）

1. **adaptive 观测已接**（`services/adaptive/observing.py`）：chapter 级常驻 RunRecorder（run_id=`adaptive_{chapter_id}`，per-chapter 锁 drain/restore 原子冲账防重复防丢账）；trace 按 chapter 单文件 `logs/trace_adaptive_{chapter_id}.jsonl` 追加；协作埋点本地 `data/collab_events.jsonl`（零上报）。**用量可见**：`GET /chapters/{id}/adaptive/usage` + `GET /books/{id}/adaptive/usage`（`routes/chapter_generation/usage.py`，generation_runs 纯聚合零写，stage 按组件拆账），insights「用量」面板消费（05 瘦身：原「协作」面板已拆，仅存 generation_runs 观测面）。
2. **Refinery 已整体拔除（2026-09-12）**——同名不同实家族只剩 `workflows/refining.py`（章节优化 refine_draft）与 ADF `refiner.py`（Phase 6 补埋器）；`services/text_surgery/` 是 ADF 一致性守卫的手术原语新家。

### ⚠ thinking 关闭的正确姿势（`services/llm/client.py`）

要关 thinking 必须传 `reasoning_config=REASONING_DISABLED`（`{"reasoning":{"enabled":False}}`）。**传空 dict `{}` 无效**——`call_llm_with_usage` 里 `if reasoning_config:` 对 `{}` 为 falsy，推理模型回落服务端默认 thinking 开启，小预算调用必被吃光预算空输出。槽位配置 `enabled: false` 即显式关闭（`get_default_reasoning_config` 返回 REASONING_DISABLED 同形，不返回 None「不表态」）。**中间表示经 `reasoning_adapter.py` 按域名转厂商原生参数**；MiMo 实测只认 `thinking.type`，静默忽略 OpenRouter 的 `reasoning.enabled`（隐藏思考烧光预算，勿删该分支）。

**厂商能力档案（`services/llm/vendor_profiles.py` + `docs/model-vendor-matrix.md` 唯一事实源）**：①`shape_sampling_params` 在两条发送路径前置整形采样参数（Kimi K 系 schema 不含采样参数传了 400、DeepSeek 双 penalty 已废弃、GLM 温度上限 1.0、DeepSeek/MiMo 思考态采样静默无效）；`_PARAM_LOCK_CACHE` 400 自适应降级为最后防线。②强制思考模型收到「关闭」请求时适配层不发参数。③effort 白名单归一。④`GET /system/model-catalog` 喂前端设置弹窗。⑤模型配置预设：`model_config.json` 顶层 `presets` 节 + `GET/POST/DELETE /system/model-presets` + `POST /{id}/apply`；自动存档安全网 `maybe_capture_outgoing_slot`（对拍 `backend/core/test_model_presets.py`）。改档案先改 matrix 文档再改代码，跑 `test_vendor_profiles.py`。

### 关键质量护栏（事故根因，勿回退）

> **全文唯一权威已迁 `docs/agent/nle-adf.md`「关键质量护栏」「RAG / 记忆流」两节**（字数硬闸门 adaptive 现役形态/接缝三护/微镜头免压缩/REFINE 完整性/enrich 幻觉/POV 名/残句门禁/ghost_guard 十检全表/状态卡降级/RAG 三层 A·V·B 细节）；事故经过见 `docs/incidents/nle-adf.md`。速查清单：

- **字数硬闸门**：超 target×1.6 压缩重试、×1.5 句界截断上限（≤1.6）；outline 保尾双闸、stitch/continue 保头截断+压缩改写、微镜头（target ≤60）免压缩；对拍 `test_stitch_gates.py`。
- **ghost_guard 上屏前快检十检**：随 GHOST_DONE 上帧五类（dead_speak/canon_leak/secret_leak/cliche_hit/out_of_scene）+ beat_rush live+rewrite + shadow 四检只落台账（location_jump/cast_roll_call/mind_leak/belief_leak）；repair 资格约束进缝合返修环。
- **残句门禁**（`workflows/sentence_integrity.py`，在役）服务 `/adaptive/fix-sentence`；REFINE 完整性/enrich 幻觉/POV 名/状态卡降级详见档案。
- **RAG / 记忆流**：唯一检索入口 `services/rag/recall.py` 的 `recall_memories`（stitch 五模式 k=3、dock k=2，签名稳定）；A 结构化+B 词法恒在、V 向量已配置时叠加；检索限当前章之前（防未来泄露）。三层与去敏细节见档案。

---

## 数据库与迁移

**双路径（2026-08-19 起 SQLite 默认）**：不设 `DATABASE_URL` → SQLite 文件库 `data/velluma.db`（单机桌面零外部依赖；实现于 `backend/db_sqlite/`——`engine.py` WAL/外键/忙等 pragma 逐连接设置 + NullPool 防锁竞争，`type_compat.py` JSONB/Vector→SQLite 方言编译 + **UUID str 入参容忍补丁（⚠ 勿删：repo 惯约向 UUID 列传 str，PG+asyncpg 驱动层容忍，删此补丁 SQLite 下 world 查询全线 500）**，models 零改动；数据目录可用 `VELLUMA_DATA_DIR` 覆盖）。显式设 `DATABASE_URL=postgresql+asyncpg://…` → PG 原路径全保留（pgvector 向量记忆/连接池/维度迁移，专业级）。存量 PG→SQLite 一次性搬迁：`scripts/migrate_pg_to_sqlite.py`（PG 只读拓扑序，先对源库补齐 MIGRATIONS 缺失列再搬运，行数对照+外键校验）。

**启动时自动迁移**（非 Alembic）：`backend/database.py` 的 `MIGRATIONS` 列表定义增量列变更，`init_db()` 启动时自动补齐（SQLite 路径走 `db_sqlite/schema.py` 的 `init_db_sqlite`：建表+同源列迁移+legacy 数据迁移+种子化）。改 ORM 后须同步加 MIGRATIONS 条目，重启即应用。

**书籍备份/还原闭环（2026-09-19，`services/book_archive/` 唯一权威）**：书架「备份 → 删除 → 还原」。`GET /books/{id}/backup` 导出单 JSON 文件（`.vellumabook`：41 张书籍级表全部行（2026-11-21 起新增 setting_conversations；2026-11-27 起新增 story_graphs 五表） + `data/world_images/{book_id}/` 底图 base64 + 6 个 jsonl 台账按书过滤——collab_events 是四个机制零件的数据源，必须随备份走）；`POST /books/restore` 还原（**原 ID 直复**：canon_nodes.ref_id 软关联、world_intents.source_key 字符串内嵌 ID、Chapter HTML 里的 `data-story-node-id` 都按原 ID 存活，重映射即静默切断；同 ID 已存在 409 拒绝；台账滤旧再追加幂等）。`DELETE /books/{id}` 连带清理文件侧（底图目录/台账本书记录/章级 trace+prompt 日志/故事画布图级 trace）——不清理则「删→还原」后台账双份。不变量：①新增书籍级表必须进 `tables.py` 注册表（圈行谓词三类：直接 book_id/经 chapter/经 character），否则备份静默漏表；②导入逐表按 `sorted_tables` 拓扑序 flush（裸 FK 不进单元工作排序——relationship 缺失即乱序插炸外键）+ 自引用列两阶段回填（world_events.supersedes/world_locations.parent_id/story_nodes.parent_id）；③embedding 走 b64f32 打包、仅 PG 回填（SQLite 方言向量列恒 NULL 契约）。

⚠ **向量维度迁移破坏性**（仅 PG 路径）：启动时 `migrate_vector_dimension` 若 embedding 维度与库列不匹配会**删列重建**（清空全部向量数据）。切维度前注意。

连接池（仅 PG 路径；SQLite 走 NullPool 无池参数）：`pool_size=10`/`max_overflow=20`；`DB_POOL_PRE_PING` Windows 默认关（asyncpg+greenlet），其他平台默认开。PG 手动建表前需 `CREATE EXTENSION IF NOT EXISTS vector;`。

---

## 配置

### model_config.json（主要配置入口，已 gitignore）

LLM/Embedding/代理实际配置来源（schema 见 `backend/core/model_config.py`）：`llm.reasoning`/`llm.creative`/可选 `llm.wash`/`embedding`/`deai`（见 docs/deai-integration.md）/`proxy`/可选 `presets`（模型配置预设）/可选 `prices`（价目节，零默认价）。除手动编辑外可通过前端顶栏「模型与 API」弹窗（`ApiSettingsModal.vue`）经 `GET/PUT /api/system/model-config` 读写（GET 只回掩码，PUT 留空 api_key 表保持）。弹窗结构（2026-11-28 第二轮重做，事故档案 `docs/incidents/settings-model-api.md`）：左栏三组「模型服务 / 连接预设 / 高级选项」；模型服务首屏是**双卡总览**（写作 / 分析各一张：模型名、厂商、配置 / Key / 测试 / 未保存四枚状态，点卡切换编辑对象，`components/api/modelSlotStatus.ts` 纯函数推导）；编辑区默认只露厂商、模型、API Key，服务地址 / 深度思考 / 厂商说明在「更多连接设置」里按需展开（地址出错自动展开）；测试结论落在对应卡上并绑定被测时的草稿版本（改动后只能显示「已变更待重测」，「有模型名」不算可用），页脚只剩一行摘要与测试 / 重置 / 取消 / 保存。`/system/test-model` 的 `model_info.reasoning_error / creative_error` 回传完整失败原文，前端按槽位归类成作者语言。LLM/代理保存即时生效，embedding 维度变更需重启。**embedding 已降级为专业级**：弹窗内独立导航分区（非常驻默认分区）；未配置时记忆流走结构化+词法默认路径（三层细节见 `docs/agent/nle-adf.md`「RAG / 记忆流」节）。⚠ **当前工作区副本含真实 API Key，勿提交或外发**。

### 环境变量（.env 可选，仅以下几个实际生效）

| 变量 | 说明 | 默认 |
|------|------|------|
| `DATABASE_URL` | 显式指定 PG 连接串（切回 PostgreSQL 专业级路径） | 无——**不设即默认 SQLite** `data/velluma.db` |
| `VELLUMA_DATA_DIR` | SQLite 数据目录（打包/便携场景覆盖 `data/`） | 项目根 `data/` |
| `DB_POOL_PRE_PING` | 连接池预检（仅 PG 路径；SQLite NullPool 不涉及） | Win=false / 其他=true |
| `VELLUMA_PORT` | 固定后端端口 | 无（默认 8002 起扫描） |
| `VELLUMA_LOG_LEVEL` | 业务日志级别（backend* 命名空间；非法值回退 INFO） | `INFO` |

⚠ 实际代理配置由 `model_config.json` 的 `proxy` 节决定（`get_active_proxy()`），不读环境变量。代码中**不存在**以下环境变量：`PROXY_URL`/`DISABLE_PROXY`、`DASHSCOPE_API_KEY`/`OPENAI_API_KEY`（Key 全来自 model_config.json）。

---

## 代码规范

**Python**：新 `.py` 必须加 PolyForm Shield 1.0.0 许可证头，统一 SPDX 短形式两行（`# SPDX-License-Identifier: PolyForm-Shield-1.0.0` + `# Copyright (C) 2026 Velluma Contributors`），插在 shebang/coding 声明之后（`_deprecated/` 豁免），存量漏网跑 `python scripts/add_license_headers.py` 幂等补齐，CI 有非阻断计数告警。LLM 调用用 tenacity 指数退避重试；流式错误发 error 帧+done 帧；Windows asyncio 无害连接错误已在 `main.py` 注册静默处理器。注释风格：模块顶用 `====`/`----` 分段，关键逻辑前标设计意图，副作用标 `副作用：`/`警示：`。

**TypeScript 前端分层**（依赖方向）：
```
features/*/presentation → 容器 props/emits（渲染、抛交互事件）
features/*/containers   → services/api/domain（状态整合、事件编排）
services/api/domain     ← 业务 API
services/api/stream     ← SSE
services/api/transport  ← 底层 HTTP
```
❌ `presentation → transport/stream` 禁止（见 `features/README.md`）。该约束 features/ 内执行良好；⚠ 通用组件层 `components/` 不受约束。命名：Feature 目录 kebab-case，容器 `*Container.vue`，展示 `*View.vue`/`*Panel.vue`（弹窗多用 `*Modal.vue`）。

**UI 文案术语口径**：品牌隐喻词保留（幽灵草稿/蒸发、走向卡、清脂、卡舱/挂件/零件、收编、真相·表·里、此刻此地、黄金片段、这不像我、细纲胶囊、沉淀）；⚠「谋篇」「锚点」「岔路」已退出界面词（非作者语言）——上屏分别用「打算」「（非写不可的）情节/关键情节」「（可能的）发展/走向」，代码/文档概念名（spine、anchor、branch）可保留；工程黑话不上屏——用作者语言（完稿体检/检查报告、AI 从正文发现、秘密穿帮、前情记忆、样本统计、AI 用量 等）；英文残留除设置弹窗技术参数外不直接上屏；采纳动词统一「采纳」（05 瘦身：「埋点枚举键上屏须过 COLLAB_KIND_LABELS 映射」纪律随协作面板一并废除）。

---

## 测试

后端 pytest **2153 项**（2026-11-29 念头首轮开篇 / 续写提示词分流 +1；题材调研取巧：榜单骨架 + 详情页还原真实榜单 +4；同日字体混淆收口：私用区清洗与来源级拒绝 +5；此前：地形无损 WebP 像素契约 +1；题材灵感调研与原创 / 单源换皮查重 +16；此前基线：故事画布 R1 两轮 +97、「模型与 API」重做 +1、交互减负期 +2）+ 前端 vitest **1048 项（120 文件）全绿**（2026-11-29 步骤详情头部排版与生成提示去重 +1；念头异步回填挂载后重量 +1；念头首屏无遮挡内容流 +1；念头首轮开篇状态与文案 +1；念头输入框自适应高度 +7/2 文件）（故事画布三轮 +89 / +12 文件、「模型与 API」重做 +22 / +2 文件；此前世界页 3D 全息投影装置批基线见 `docs/testing-guide.md`）。当前实测（2026-11-30 架构收敛第二轮）：后端全量 **2153**、前端 **1048/120**、vue-tsc、生产构建与离线 electron-builder --dir 产物核验全绿；真实 Electron 新作入口 **12/12** + 题材灵感与原创性提示 **12/12**；真实 Electron（隔离数据目录 + mock 模型）：故事画布主旅程 39 项、第二轮 57 项 + 真实重启后 4 项、全键盘、视觉矩阵 8 项 × 缩放 1/1.5/2；交互减负 `run-editability.cjs` 43 项（逐字段保存 / 就地编辑 / 单屏无跳层 / 折叠与留空说明 / 生成阶段 / 键盘 / 窄窗明暗）；信息密度续修 48 项（三档宽度 / 正文首屏 / 对账与画面折叠 / 全宽抽屉）；中央聚焦 49 项（地图往返 / 单详情 Teleport / 实时批注零写 / 撤销保留 / 唯一主行动 / 窄窗明暗）；文案与作品类型 57 项（完整说明 / Esc 分层与回焦 / 原生 focusin / 短篇单篇与长篇分章切换）；「模型与 API」重做 31 项，证据 `data/acceptance/story-canvas-2026-11-27/` 本地留存。**测试怎么写/放哪/怎么跑/改码后更新哪些测试的唯一权威=`docs/testing-guide.md`**，含勿删清单与有意不测台账。后端工作流测试均为纯算法/LLM-mock 单测（不连真实 LLM/DB）：`.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q`（必须 venv 解释器+排除归档）。GUI 测试证据截图不入库、一律本地留存。

- 前端 vitest **只收集 `src/**/__tests__/**`**——新测试文件必须放 `__tests__/` 目录，放别处会被静默跳过
- ADF：`workflows/adf/` 下 `test_consistency_guard`/`test_beat_patcher`/`test_state_tracker`
- `workflows/sentence_integrity.py` + `test_sentence_integrity.py`；`prompts/test_boundary_pacing_prompts.py`；`db_sqlite/test_db_sqlite.py`

⚠ **`workflows/conftest.py`（autouse）勿删**：每个测试结束重置全新 current event loop。存在原因——`IsolatedAsyncioTestCase` 与 `asyncio.run` 收尾会把事件循环策略 `_set_called` 置位且 current loop 置空，污染同进程后续 `asyncio.get_event_loop()`。跨多文件跑 pytest 时删除会随机失败。

**开发验证**：后端 `/api/health`；前端浏览器 DevTools + Vue DevTools；Prompt 日志 `logs/prompt_log_*.json`；生成全流程 trace `logs/trace_{run_id}.jsonl`（adaptive 流按章单文件 `logs/trace_adaptive_{chapter_id}.jsonl`）（JSONL 实时追加，含 run_start/阶段事件/每次 llm_call 的 system+user+响应+usage+延迟/final_text/run_complete；质量 debug 先按 run_id 定位文件再逐事件排查）。**请求级链路日志（2026-09-20，`backend/core/request_observability.py` 唯一权威）**：控制台/dev_backend.log 直读——`[REQ] 方法 路由模板 -> 状态 耗时 req=xxxx handler=... ?query`（每请求一行，响应带 `X-Request-ID` 头可对账）、`[LLM]`（每次 LLM 调用的槽位/模型/耗时/token）、`[HTTP]`（4xx WARNING/未捕获 500 ERROR+traceback）；所有 `backend.*` 业务日志自动携带 `[req=...]` 关联（contextvar 过滤器挂 root handler）；uvicorn access log 与 httpx INFO 行已降噪收编。翻 `VELLUMA_LOG_LEVEL=DEBUG` 可看请求入口行与 adaptive/上下文装配内部链路。

---

## 部署

`electron-builder` 配置在 `frontend/package.json`（appId `com.velluma.app`，win=nsis/mac=dmg/linux=AppImage，`extraResources` 打包 `../backend`）。`cd frontend && npm run build && npm run electron:build`。FastAPI 已配 SPA fallback（`/`→`dist/index.html`，`/api/*`→404，其他→静态文件或 fallback）。**无 Docker**；CI 为 GitHub Actions（`.github/workflows/ci.yml`：后端 `py_compile` 全量编译检查 + 前端 `vue-tsc` 类型检查非阻断）。端口协商（`data/port.txt`）仅本地开发用，生产用 `VELLUMA_PORT` 固定。

---

## 安全

- **API Key 全部来自 `model_config.json`**（gitignore），不读环境变量、不入库。日志不打印完整 Key。⚠ 当前工作区副本含真实可用 Key，勿提交/外发。
- ⚠ `model_config.json` 的路径是 `PROJECT_ROOT` 口径（`backend/core/model_config.py: CONFIG_PATH`），**不随 `VELLUMA_DATA_DIR`**：隔离数据目录的验收后端若不把 `mc.CONFIG_PATH` 改到隔离目录，设置弹窗一保存就会写进真实配置（见 `docs/incidents/settings-model-api.md`）。
- 错误文案出口：生成/画布类错误统一过 `frontend/src/shared/utils/errorText.ts`（`formatGenerationError(raw, { lane })` / `describeErrorText`），402 余额不足与 429 额度用尽是两条分支，禁止把 `APIStatusError`/`request_id` 原文直接上屏。
- **CORS ⚠ 无条件** `allow_origins=["*"]` + `allow_credentials=True`（代码无环境区分），生产必须收紧为具体域名。

---

## Agent 速查

- **加 API 端点**：`schemas/` 定义 → `routes/` 加模块（`chapter_generation` 是包，在包内加并在 `__init__.py` 合并）→ `main.py` 注册（如未注册）→ 前端 `services/api/domain/` 加调用。⚠ NLE-ADF 3.0 的 adaptive 端点 schema 在 `routes/chapter_generation/adaptive/schemas.py`（Pydantic BaseModel）。
- **改数据库模型**：`backend/models/` 对应领域子模块改 ORM（新表进对应模块；⚠ 同一 flush 新建父子表必须补 relationship 依赖边——flush 跨表排序按 relationship 而非裸 FK）→ `database.py` 的 `MIGRATIONS` 加列迁移 → 重启自动应用。⚠ 新增**书籍级**表还须进 `services/book_archive/tables.py` 注册表（否则备份/还原静默漏表）。
- **改 Prompt**：定位 `services/prompts/` 下文件，改后即时生效（无需重建）。**纪律（2026-09-24 起）**：动 stitch/dock prompt 措辞的提交必须递增 `services/prompts/prompt_version.py` 的 `PROMPT_VERSION`（进 trace 与快照，供跨版本归因）；stitch 基座文案有 SHA256 快照锁（`test_stitch_base_snapshot.py`，改一字即红，更新程序见该文件头注释）；改版前后用 `scripts/prompt_snapshot.py` + `scripts/prompt_replay.py` 做快照对拍与双跑对照（设计稿 `docs/next-phase/06-prompt-governance-hardening.md`）。
- **前端加 Feature**：`features/` 建目录，按 `containers/`+`presentation/` 分层，经 `services/api/domain` 通信。
- **改四大领域前先读领域档案**：见顶部「领域档案索引」表（`docs/agent/*.md` + `scripts/README.md`）。

> 废弃/归档清单：`backend/_deprecated/`（V3.0 Detonation / V3.1 Unified / V4.0 DualTrack / BS-ADF 整引擎归档；另有 rag 检索器全家、V4.0 config 参数推导层、orchestration agentic/beat_manager、prompts 三件等死代码批量归档——静态可达性+消费方 grep 双验零运行路径，不参与 import 链，详见该目录 README）；`backend/_deprecated/docs/`（对应废弃引擎的设计文档归档）。
