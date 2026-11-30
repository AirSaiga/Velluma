# Velluma AI 小说写作助手

**作者主导、AI 柔性协作的本地小说写作桌面应用。支持长篇与短篇，从一个念头到故事画布、正文、世界设定与文风管理。**

[![Python](https://img.shields.io/badge/Python-3.12+-blue.svg)](https://www.python.org/)
[![Vue.js](https://img.shields.io/badge/Vue-3.4-green.svg)](https://vuejs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109-red.svg)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-PolyForm%20Shield%201.0.0-informational.svg)](LICENSE)

Velluma 使用 **Vue 3 + TipTap + Electron** 构建写作界面，以 **FastAPI + SQLAlchemy** 提供本地服务。默认使用 SQLite，无需安装数据库；模型接入 OpenAI 兼容服务。

项目的重点不是“一键代笔成书”，而是让作者始终掌握方向、正文与采纳权：AI 可以提出走向、生成候选、协助续写和检查一致性，但不会替作者静默决定故事。

---

## 核心功能

### 从一个念头开始

- **统一新建作品**：在案头选择短篇或长篇，书名可留空、一个念头必填，创建后直接进入故事画布。
- **短篇 / 长篇不同呈现**：长篇按章节组织，可在故事画布与稿纸间切换；短篇以单篇正文为中心，不显示章号、章节目录、新建章或稿纸切换入口。
- **创建前题材灵感**：可选的联网调研功能，根据题材偏好与作品类型整理公开榜单、RSS 来源和创作方向；采纳点子只回填书名与念头，不会自动建书。
- **来源与边界可见**：构思附来源编号及本次来源范围内的重合检查，不把结果包装成“全网原创保证”或市场成绩预测。

### 故事画布：先确定方向，再写当前场

故事画布是写作工作区的一种工作形态，适合用场景和步骤掌控故事：

- 用场景节点、先后顺序与分支管理故事方向，AI 可提供下一场建议或将一场展开为内部步骤。
- 方向经作者确认后才进入正式路径；AI 建议不会自动成为大纲，也不会自动写入正文。
- 当前场支持 **写完整场、只写当前步、写完剩余步骤** 三种范围，每次生成与采纳都会停下，不自动连写下一步或下一场。
- AI 正文先进入独立候选，可手编、加快节奏、放慢节奏或重写；只有作者采纳后才原子写入章节。
- 支持写后核对、本章检查、全文阅读、分镜参考、操作快照、用量查看，以及稿件 / 分镜导出。
- 可将旧大纲导入画布。启用画布后，旧大纲板转为只读历史，避免同一本书出现两套剧情结构权威。

正文始终保存在 `Chapter.content_text` 中；图结构保存方向与场景身份，不复制第二份已采纳正文。

### NLE-ADF 3.0 自适应写作台：作者写，AI 在旁协作

稿纸是另一种写作形态，也是 NLE-ADF 3.0 的主要工作现场。作者输入至少 4 字后激活辅助层，不运行整章代笔管线：

| 操作 | 能力 |
|------|------|
| `Tab` | 唤出卡舱，获取接着写、通往就近情节、呼应前情或氛围类挂件；有幽灵草稿时采纳草稿 |
| `Space` | 生成 stitch / continue 幽灵续写；burst / open / outline 分别由走向卡、空章点火和细纲胶囊承载 |
| `Enter` / `Esc` | 暂留 / 丢弃幽灵草稿；丢弃后短时间内可找回 |
| `Ctrl+Space` | 通过走向卡引导后续写作 |
| `[[` 或 `Alt+O` | 插入细纲胶囊，把作者亲笔速记扩写到正文中 |
| `??`（全角亦可） | 问书：查询线头、该揭内容、人物上次出场、谁知道某事、相关章节等，并附出处 |
| `Alt+N` | 世界速记：先解析为事件草稿，作者确认后才入账 |
| `Ctrl+Enter` | 手动沉淀，从正文提取候选实体与事件，经作者裁决后回流世界设定 |

写作台还提供开章卡、章级打算与情节节拍、残句修复、选区优化、段落清脂和完稿检查。检查覆盖残句、必达情节、真相一致性、读者清单与 AI 审阅；模型不可用时会如实降级，不伪报“审阅通过”。

### 世界设定：地图、时间与真相共用同一事实源

- **活舆图**：在 3D 全息地形与 2D 平面之间切换，查看人物、地点、事件、关系和疆域；支持搜索、聚焦与详情抽屉。
- **事件溯源**：以 append-only 世界事件推演任意叙事时刻的状态，包括谁在哪里、是否存活、关系与疆域变化。
- **编年时间轴**：拖动游标、缩放视野、步进或播放事件，并将章节叙事时间与伏笔弧线放在同一时间坐标中。
- **世界档案**：维护人物、势力、资产、地点树、时变关系、世界观与地图比例尺。
- **真相与期待**：管理 Canon 表里真相、伏笔和读者期待；私有设定通过独立秘密通道供 AI 知晓，不直接注入公开正文语境。
- **一致性辅助**：提供确定性事实检查、正文候选事件回流和撤销；候选经作者确认后才成为正式事实。
- **AI 共创副驾**：可围绕当前世界对象交流、预览变更，采纳前可在地图和时间轴上查看未入账预演。

世界页有数据时，写作上下文优先使用世界层；旧角色、资产和地点表仅作为无世界数据时的兼容回退。

### 文风：用亲笔样本与明确底线塑造表达

- **样本库**：粘贴作者原文后自动切片与场景分类；支持本书样本和跨书“我的笔迹库”，本书样本优先。
- **笔迹指纹**：统计句长、节奏、对话、段落、标点、词汇、重复与质感密度，并提供逐章对账。
- **负面清单**：区分提醒与硬禁，支持系统陈词库、本书禁词、替代建议与单条豁免；硬禁也只提示，绝不自动修改作者正文。
- **写作规矩**：按书维护白描、假感官、台词抢跑等写作约束。
- **A/B 试写**：对照无文风装载与当前文风装载的输出，可试听尚未保存的文风草稿。
- **章级特例**：某一章可使用独立文风卡，整卡覆盖书级设置。
- **可选 deai 小模型**：对符合条件的短幽灵草稿做去 AI 味抛光；未配置时零调用，失败或事实闸不通过时回退原文。

### 对话式设定工坊

世界、大纲和文风均可通过对话共创。世界页使用默认收起的右侧副驾，大纲与文风默认进入全页共创，传统手编视图仍可切换：

```text
作者交流 → AI 结构化提案 → 确定性校验 → 变更预览
→ 作者逐项 / 整批采纳 → 单事务写入
```

AI 只产提案，不会直接修改业务数据。预览与采纳共用校验逻辑；内容已变化时会要求重新校验，避免旧提案覆盖新设定。传统手编界面仍保留。

### 审读、用量与数据归属

- **审读中心**：查看章节质量报告、模型成本与各生成链路用量。
- **记忆检索**：默认组合结构化前情与词法召回；配置 Embedding 后可叠加向量增强，检索范围限制在当前章之前。
- **本地优先**：默认数据库为 `data/velluma.db`，没有账号、分享或多人协作依赖。
- **整书备份**：从案头导出 `.vellumabook`，包含书籍数据、世界底图与相关本地台账，可删除后按原 ID 还原。
- **导入与导出**：支持长篇 Markdown 章节导入，以及故事画布稿件 / 分镜导出。

> 本地优先不等于所有请求都离线。调用 LLM、Embedding、deai 或题材调研时，相应上下文和请求会发送到你配置的外部服务；不配置模型时不会发起模型调用。

---

## 技术架构

现行功能入口、模块职责、事实源与历史兼容边界见 [架构模块地图](docs/architecture-current.md)；ADF 时代的旧总览仅作历史设计追溯。

```text
┌────────────────────────────────────────────────────┐
│ Electron 桌面容器                                  │
│ Vue 3 + TypeScript + TipTap                        │
│ 案头 / 故事画布 / 稿纸 / 大纲 / 世界 / 文风 / 审读 │
└──────────────────────┬─────────────────────────────┘
                       │ HTTP + SSE
┌──────────────────────▼─────────────────────────────┐
│ FastAPI 路由层                                     │
│ adaptive / story-graph / world / style / setting…  │
├────────────────────────────────────────────────────┤
│ 业务服务层                                         │
│ 上下文装配 · 生成与候选 · 世界推演 · 文风 · RAG    │
│ 观测与用量 · 备份还原 · 模型厂商适配               │
├────────────────────────────────────────────────────┤
│ SQLAlchemy 异步 ORM + Repository                   │
├──────────────────────┬─────────────────────────────┤
│ SQLite（默认）       │ PostgreSQL + pgvector（可选）│
└──────────────────────┴─────────────────────────────┘

外部服务：OpenAI 兼容 LLM / Embedding、可选 deai、可选公开题材来源
```

### 关键设计

- **两种写作形态，同一正文事实源**：稿纸与故事画布通过章节级写入版本与正文哈希避免互相覆盖。
- **候选与正文隔离**：画布生成、取消或放弃不会修改章节；采纳时才在一个事务中更新正文与候选状态。
- **同源上下文**：写作预览与真实生成共用上下文装配；故事画布复用 NLE-ADF 的装配与系统块渲染，不维护平行提示词数据链。
- **作者采纳线**：AI 提案可以被检查和修改；进入作者正文或正式设定后，自动系统只提示，不擅自改写。
- **可降级的记忆与模型能力**：未配置 Embedding 时使用结构化 + 词法记忆；未配置 deai 时幽灵文本保持原样。

### 技术栈

| 层 | 技术 |
|----|------|
| 桌面 | Electron 28 |
| 前端 | Vue 3、TypeScript、Vite 5、Tailwind CSS、TipTap 2 |
| 地图与可视化 | Leaflet、Three.js |
| 后端 | FastAPI 0.109、Uvicorn、Pydantic 2 |
| 数据 | SQLAlchemy 2 异步 ORM、SQLite / aiosqlite（默认）、PostgreSQL 14+ / asyncpg / pgvector（可选） |
| 模型 | OpenAI SDK 与 OpenAI 兼容协议、可选 DashScope deai 部署 |
| 测试 | pytest、Vitest、vue-tsc、真实 Electron 验收脚本 |

前端 `features/` 采用 `containers` 状态编排与 `presentation` 展示分层；业务 API、SSE 与底层 HTTP 分别位于 `services/api/domain`、`stream` 与 `transport`。后端按 `routes`、`services`、`repositories`、`models` 分层，生成引擎只共享底层 LLM、观测、上下文、世界与文风设施。

---

## 快速开始

### 环境要求

- Python **3.12+**
- Node.js **18+** 与 npm
- 默认无需数据库服务；仅 PostgreSQL 路径需要 PostgreSQL 14+ 和 pgvector

### 1. 克隆并安装依赖

Windows PowerShell：

```powershell
git clone <repo-url>
cd Velluma
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item model_config.example.json model_config.json
cd frontend
npm install
cd ..
```

macOS / Linux：

```bash
git clone <repo-url>
cd Velluma
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp model_config.example.json model_config.json
cd frontend && npm install && cd ..
```

### 2. 配置模型

启动后打开顶栏 **「模型与 API」**，填写并测试连接：

- **写作模型**（`llm.creative`）：正文、续写、挂件等生成任务。
- **分析模型**（`llm.reasoning`）：审阅、诊断、抽取等判断任务；未完整配置时回退到写作模型。
- **Embedding（可选）**：位于高级选项，用于向量记忆增强，不是基础使用的前提。
- **连接预设**：独立分区，用于保存和切换模型连接。
- **其他高级选项**：去 AI 味（deai）与网络代理；**模型价目**位于「审读 → 用量 → 价格」。

也可以直接编辑项目根目录的 `model_config.json`。字段模板见 [`model_config.example.json`](model_config.example.json)，厂商能力与思考参数说明见 [`docs/model-vendor-matrix.md`](docs/model-vendor-matrix.md)。

> API Key 只从 `model_config.json` 读取，不读取 `OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 等环境变量。该文件已加入 `.gitignore`，请勿提交或外发。

### 3. 启动桌面应用

Windows：

```powershell
# 开发：后端热重载 + Vite + Electron，自动打开 DevTools
.\scripts\dev\start-all.bat

# 生产体验：构建前端，Electron 直接加载 dist，无 Vite
.\scripts\prod\start-all.bat

# 停止本项目启动的全部服务
.\scripts\stop-velluma.bat
```

macOS / Linux：

```bash
# 开发 / 生产体验
./scripts/macos/dev/start-all.sh
./scripts/macos/prod/start-all.sh

# 停止全部服务
./scripts/stop-velluma.sh
```

开发启动器支持 `-Force`、`-SkipBackend`、`-SkipFrontend`、`-ElectronOnly`、`-DryRun`；macOS / Linux 对应 `--force`、`--skip-backend` 等长选项。单独启动三端、后台监控台及完整启动契约见 [`scripts/README.md`](scripts/README.md)。

### 4. 手动启动（可选）

分别在三个终端执行：

```bash
# 终端 1：后端，项目根目录
python backend/main.py

# 终端 2：前端开发服务器
cd frontend
npm run dev

# 终端 3：Electron，frontend 目录
npm run electron:nobuild
```

默认服务地址：

| 服务 | 地址 / 端口 |
|------|-------------|
| 后端 API | `http://127.0.0.1:8002`，占用时扫描 `8002~8100` |
| 前端开发服务器 | `http://127.0.0.1:5175`，由启动脚本在 `5175~5285` 中协商 |
| API 文档 | `http://127.0.0.1:8002/docs` |
| 健康检查 | `http://127.0.0.1:8002/api/health` |

实际端口分别写入 `data/port.txt` 与 `data/frontend_port.txt`。可用 `VELLUMA_PORT` 固定后端端口。

### 5. 构建与打包

```bash
cd frontend
npm run build          # 仅构建 Web 资源到 frontend/dist
npm run electron:build # 再次构建 Web 资源并打包当前平台安装包
```

Electron Builder 配置位于 [`frontend/package.json`](frontend/package.json)，支持 Windows NSIS、macOS DMG 和 Linux AppImage，产物输出到 `frontend/dist-electron/`。项目不使用 Docker。

---

## 数据、配置与备份

### 数据库

- **默认 SQLite**：未设置 `DATABASE_URL` 时使用 `data/velluma.db`，首次启动自动建表并执行增量迁移。
- **可选 PostgreSQL**：显式设置 `DATABASE_URL=postgresql+asyncpg://…`，用于 pgvector 向量记忆等专业级场景。
- PostgreSQL 手动建库时需启用扩展：

  ```sql
  CREATE EXTENSION IF NOT EXISTS vector;
  ```

- 存量 PostgreSQL 数据可用 `python scripts/migrate_pg_to_sqlite.py` 一次性搬迁到 SQLite。

> **注意：PostgreSQL 路径的向量维度迁移具有破坏性。** 如果 Embedding 维度与现有数据库列不一致，启动迁移可能删列重建并清空向量数据。切换模型或维度前请先备份。

### 环境变量

`.env` 可留空；常用覆盖项如下：

| 变量 | 用途 | 默认 |
|------|------|------|
| `DATABASE_URL` | 显式切换 PostgreSQL | 未设置时使用 SQLite |
| `VELLUMA_DATA_DIR` | 覆盖 SQLite 数据、端口文件等运行时数据目录 | 项目根 `data/` |
| `VELLUMA_PORT` | 固定后端端口并跳过扫描 | 从 `8002` 起扫描 |
| `DB_POOL_PRE_PING` | PostgreSQL 连接池预检 | Windows 关闭，其他平台开启 |
| `VELLUMA_LOG_LEVEL` | 后端业务日志级别 | `INFO` |

代理由 `model_config.json` 的 `proxy` 节配置，不读取 `PROXY_URL` 或 `DISABLE_PROXY`。启动器内部传递的 `VELLUMA_BACKEND_PORT`、`VELLUMA_FRONTEND_PORT` 等变量无需手动配置。

### 备份与恢复

在案头对作品执行 **备份**，会生成单个 `.vellumabook` JSON 文件；之后可通过 **还原** 恢复整书。恢复保留原始 ID，以维持正文场景标识、世界引用和画布节点之间的关联；同 ID 已存在时会拒绝覆盖。

新增书籍级数据表必须同步注册到 `backend/services/book_archive/tables.py`，否则备份会静默漏表。

---

## 项目结构

```text
Velluma/
├── backend/
│   ├── main.py                     # FastAPI 入口、路由、观测、SPA 静态服务
│   ├── models/                     # ORM 模型包，按叙事/世界/文风/画布等领域拆分
│   ├── database.py                 # 异步引擎与启动迁移
│   ├── db_sqlite/                  # SQLite 方言兼容、建表与迁移
│   ├── routes/
│   │   ├── chapter_generation/
│   │   │   ├── adaptive/           # NLE-ADF 3.0 自适应写作端点
│   │   │   └── adf.py              # ADF API（引擎保留，前端无入口）
│   │   ├── story_graph.py          # 故事画布 API
│   │   ├── setting_chat.py         # 对话式设定工坊 API
│   │   └── world.py / style/       # 世界与文风 API
│   └── services/
│       ├── adaptive/               # 感知、续写后处理、观测与静音学习
│       ├── story_graph/            # 图结构、场景身份、候选、建议与同源装配
│       ├── context/                # 设定加载、上下文装配与世界桥接
│       ├── world/                  # 世界推演、问书、读者清单与写作桥
│       ├── style/                  # 样本、指纹、负面清单与写作规矩
│       ├── setting_chat/           # 提案协议、校验、预览与单事务采纳
│       ├── rag/                    # 结构化 / 词法 / 向量记忆召回
│       ├── llm/                    # 模型调用、厂商适配、Embedding 与价目
│       ├── book_archive/           # 整书备份与还原
│       └── workflows/              # ADF、章节优化与共享工作流设施
├── frontend/
│   ├── electron/                   # Electron 主进程与 preload
│   └── src/
│       ├── features/               # library / story-graph / workspace / world / style …
│       ├── components/             # 通用组件
│       ├── extensions/             # TipTap 编辑器扩展
│       ├── services/api/           # domain / stream / transport
│       └── shared/                 # 跨模块类型与工具
├── scripts/
│   ├── dev/  prod/                 # Windows 开发与生产启动器
│   ├── macos/dev/  macos/prod/     # macOS / Linux 对称入口
│   ├── monitor/                    # 独立后台监督者与网页监控台
│   └── stop-velluma.*              # 全局停止脚本
├── deai/                           # 去 AI 味小模型子项目（独立训练与契约档案）
├── docs/                           # 现行领域档案、设计稿、路线图与事故记录
├── data/                           # 本地数据库、端口文件与运行数据（不入库）
└── logs/                           # 请求、生成、Prompt 与 trace 日志（不入库）
```

---

## 开发与验证

### 常用命令

```bash
# 后端测试（必须排除归档引擎）
python -m pytest backend --ignore=backend/_deprecated -q

# 前端测试、类型检查与生产构建
cd frontend
npm run test
npm run typecheck
npm run build

# 启动器跨端契约检查（在仓库根目录）
cd ..
python scripts/check_launcher_contract.py
```

Windows 后端全量测试推荐显式使用虚拟环境解释器：

```powershell
.\.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q
```

前端 Vitest 只收集 `src/**/__tests__/**` 中的测试。当前测试基线、目录约定、勿删清单和 Electron 验收说明统一维护在 [`docs/testing-guide.md`](docs/testing-guide.md)，本 README 不复制易过期的用例数量。

### 调试入口

- **请求日志**：控制台或 `logs/dev_backend.log` 中的 `[REQ]`、`[LLM]`、`[HTTP]` 行；响应带 `X-Request-ID`。
- **生成追踪**：`logs/trace_{run_id}.jsonl`；自适应写作按章写入 `logs/trace_adaptive_{chapter_id}.jsonl`。
- **Prompt 日志**：`logs/prompt_log_*.json`。
- **启动日志**：`logs/dev_backend.log`、`dev_vite.log`、`dev_electron.log`、`dev_sys.log`。
- **详细业务日志**：设置 `VELLUMA_LOG_LEVEL=DEBUG` 后重启后端。

### 常见问题

**前端无法连接后端**

先访问 `/api/health`，再核对 `data/port.txt` 与 `data/frontend_port.txt`。若端口被旧实例占用，Windows 可用 `.\scripts\dev\start-all.bat -Force`，macOS / Linux 可用 `./scripts/macos/dev/start-all.sh --force`。

**模型未配置或连接失败**

在「模型与 API」中分别检查写作 / 分析模型的模型名、服务地址和 Key，并重新运行连接测试。模型配置变更后若测试状态显示“已变更待重测”，不能视为连接已通过。

**切换作品或工作形态后正文冲突**

不要同时用多个实例编辑同一章。稿纸与画布已有写入版本和正文哈希保护；遇到冲突时保留当前库内版本，再基于最新正文重新生成或保存，不要强行覆盖。

**部署到非本机环境**

当前 CORS 配置允许任意来源并允许凭据，适合本地开发，不应原样暴露到公网。部署前必须收紧允许来源，并另行评估认证、TLS 与模型 Key 保护。

---

## 当前引擎与兼容状态

| 能力 | 当前状态 |
|------|----------|
| **NLE-ADF 3.0** | 前端默认且唯一的自适应写作路径 |
| **故事画布** | 现役完整创作工作区，支持长篇与短篇 |
| **选区优化 / 段落清脂** | 现役共享能力 |
| **章节重写** | `/optimize_chapter` 后端 API 保留，前端无入口 |
| **ADF V3.2** | 引擎与 `/generate-adf` API 保留，前端已无 UI 入口 |
| **旧短篇一次性交付原型** | 前端已退役；后端仅为历史数据与备份兼容保留，不应重新接回 UI |
| **BS-ADF / Refinery / V3.0 Detonation / V3.1 Unified / V4.0 DualTrack** | 已归档或拔除，不属于现行产品路径；归档位于 `backend/_deprecated/` |

开发时应以代码与现行领域档案为准，不要把 `docs/architecture-overview.md` 等已标注历史快照的文档当作当前架构说明。

---

## 文档导航

- [`AGENTS.md`](AGENTS.md)：全局开发契约、架构速查与领域档案索引
- [`docs/agent/nle-adf.md`](docs/agent/nle-adf.md)：自适应写作台完整契约
- [`docs/agent/story-graph.md`](docs/agent/story-graph.md)：故事画布、候选与正文归属
- [`docs/agent/world.md`](docs/agent/world.md)：世界事件、地图、时间轴与真相层
- [`docs/agent/style.md`](docs/agent/style.md)：文风样本、指纹、负面清单与试写
- [`docs/agent/setting-chat.md`](docs/agent/setting-chat.md)：对话提案、校验与采纳协议
- [`docs/agent/topic-inspiration.md`](docs/agent/topic-inspiration.md)：创建前题材调研与来源边界
- [`docs/deai-integration.md`](docs/deai-integration.md)：deai 宿主集成
- [`docs/testing-guide.md`](docs/testing-guide.md)：测试运行与维护规范
- [`docs/iteration-roadmap.md`](docs/iteration-roadmap.md)：产品演进路线图

## 许可证

本项目**源码可见**，采用 [PolyForm Shield License 1.0.0](LICENSE)。你可以阅读、运行、修改并用它创作自己的小说（包括商业出版）；不得将本项目或其修改版作为与项目方竞争的产品或服务提供。Shield 不是 OSI 认可的开源许可证。

授权范围、竞品限制与商业许可说明见 [`LICENSING.md`](LICENSING.md)。

Copyright (C) 2026 Velluma Project Contributors.
