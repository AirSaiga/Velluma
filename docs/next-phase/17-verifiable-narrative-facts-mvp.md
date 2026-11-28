# 可校验叙事事实层 MVP

> 状态：已实现，并通过主代理全量测试与真实 Electron 验收（2026-11-26）。指定实现者：`zai-coding-cn/glm-5.4`，`reasoning_effort=high`。
>
> 本文是新会话/子智能体交接契约。实现前仍须阅读 `AGENTS.md`、`docs/agent/world.md`、`docs/testing-guide.md` 与实际源码；若现状与本文不一致，以源码和既有契约为准，并在交付中说明收窄理由。

## 1. 背景与问题边界

写作台需要区分文学价值与叙事价值，也需要区分设定逻辑与真实逻辑。叙事安排（伏笔、揭示、节奏、读者期待）与 AI 生成高度耦合，动机、心理和语言是否可信也很难作绝对判断，因此都不进入本版硬校验。

本版只回答一类问题：**依据已经确认的结构化事实，能否指出一个必然成立的冲突，并给出可回查证据？**

原则：

- 默认忽略低价值细节，不让作者逐条处理噪声；
- 未知是合法值，资料不足不等于冲突；
- 只报告确定错误，不把编辑偏好包装成事实错误；
- 校验只读，不自动改正文或世界资料；
- AI 提案、待确认候选和废弃版本不进入可信事实集；
- 结构化复杂度由系统承担，不变成作者的大表单。

## 2. 最小可用闭环

> 正式实体 / 地点 / 事件 / 时序边 → 确定性校验 → 结构化 findings → 世界页“事实检查”结果

本版不做：

- 正文 LLM 自动抽取；
- 动机、心理、语言真实感判断；
- 叙事节奏、伏笔质量、主题或文学价值判断；
- 自动修复、自动收编或自动覆盖；
- 跨作品共享世界重构；
- 为追求字段齐全而新增一套平行世界数据库。

## 3. 必须复用的现有底座

实现前先审计下列实现：

- `backend/models/world.py`
  - `WorldEvent`：append-only 事件事实源，含 `supersedes`、`time_precision`、数值时间、参与者、地点、payload 和因果引用；
  - `WorldEventEdge`：`before|after` 时序约束；
  - `WorldEntity` / `WorldLocation` / `WorldRelation`：正式对象；
  - `WorldEventCandidate`：与正式事件物理隔离的候选池。
- `backend/services/world/fold.py` 与 `backend/repositories/world_repository.py`：现有状态折叠和时序语义。
- `backend/services/world/belief.py`：已有 `told/discover/witness/misbelieve` 与四值认知语义；本版无需重写。
- `backend/services/world/reality_check.py`：已有派生论断回查；新增校验应明确分工或复用，禁止平行实现同一检查。
- `backend/routes/world.py`：路由前缀 `/api/books/{book_id}/world/...`。
- 前端 `features/world/` 与 `services/api/domain/world.api.ts`：既有世界页与 API 分层。

对象、事实、事件、时空、认知和规则是逻辑视图，不要求机械映射成六张新表。只有证明现有模型无法承载且确属 MVP 必需时才允许新增持久化结构；新增书籍级表必须同步备份注册与迁移。

## 4. 数据结构要求

所有校验输入按实际 ORM/Schema 形成明确的内部快照，至少保留：

```text
scope: book_id（本版书级隔离）
status: confirmed / superseded / candidate 等既有状态
entity/location/event 稳定 ID
数值时间与 time_precision（允许 unknown）
事件先后约束边
原文/章节出处（现有字段存在时携带，缺失不伪造）
```

校验输出建议统一为：

```json
{
  "checked": 0,
  "findings": [
    {
      "kind": "stable_machine_kind",
      "severity": "error",
      "message": "作者可直接理解的中文说明",
      "event_ids": [],
      "entity_ids": [],
      "location_ids": [],
      "evidence": {}
    }
  ],
  "unknown_count": 0
}
```

字段可按仓库惯例调整，但必须满足：稳定分类、明确证据、可定位相关对象、无工程黑话上屏。不得用虚构百分比或 AI 置信度代替证据。

## 5. 第一版硬校验

实现者应先核对事件折叠语义，再至少覆盖以下能够由现有数据确定判断的项目：

### A. 引用与书级隔离

- 服务层发现事件引用了不存在的对象或事件时给出结构化错误；
- 任何跨 `book_id` 的实体、地点、事件、时序边引用必须拒绝或报告；
- 空世界正常返回，不报错。

### B. 时序约束

- `before/after` 自环；
- 时序边形成有向环；
- 时序边与两端明确数值时间冲突；
- `time_precision=unknown`、缺时间或资料不全不得判错；
- 时序边与 `world_events.causes` 语义不得混用。

### C. 生死与后续行动

- 按现有 fold 的“出场即活、death 才死”语义识别已确认死亡后的明确移动/行动冲突；
- 修订链、复活或世界特殊规则只有在现有结构明确支持时才纳入豁免；不得自行发明复活规则；
- 不能确定参与者、时间或事件语义时归入 unknown，不制造警报。

### D. 可信集边界

- `superseded` 事件不作为当前可信事实参与硬冲突；
- pending/rejected 候选不进入正式事实检查；
- 重复执行结果稳定，且不产生数据库写入。

### E. 可选收窄项

只有在现有 `found/destroy`、资产归属和事件 payload 已具备明确语义时，才增加物件已毁后使用、唯一物件同时持有等检查。否则明确留到后续，不为完成清单臆造业务规则。

## 6. 校验结果语义

内部与 UI 都应区分：

- **确定冲突**：能够引用被违反的记录和规则；
- **信息不足**：只计数或折叠说明，不显示为错误；
- **无法判断**：不进入本版硬校验。

比较时必须考虑范围、对象、属性、有效时间、修订链和确认状态。两个不同值不天然构成冲突。

## 7. API 与最小界面

### API

新增只读端点，建议：

```text
GET /api/books/{book_id}/world/fact-check
```

实现者可按既有命名微调，但要求：

- 只读，无 LLM；
- 书级隔离；
- 使用正式事实集；
- 响应 Schema 明确；
- 路由实际注册并可执行，不停留在纯函数层；
- 路由测试不能因 Fake DB 过浅而漏掉导入/查询错误。

### 世界页

在现有世界索引或命令区增加低频入口“事实检查”，不要新增常驻仪表盘。

最小流程：

1. 作者点击“事实检查”；
2. 显示真实加载、失败与空态；
3. 无冲突时显示“未发现明确冲突”；
4. 有冲突时逐条显示中文说明与关联事件；
5. 点击关联事件可复用现有 WorldFocus/事件定位能力；若本版未接深链，至少显示稳定事件标题，不假装可点击；
6. 不提供“自动修复”。

遵守 `presentation → props/emits`、`containers → services/api/domain` 分层，禁止展示组件直接访问 transport。界面不得使用“命题闭包”“图遍历”等工程术语。

## 8. 测试要求

后端新增测试与被测模块同目录，至少覆盖：

- 时序自环与环；
- 明确数值时间和时序边冲突；
- unknown 时间不误报；
- 死亡后明确行动冲突及合法/未知情形不误报；
- superseded 与候选隔离；
- 跨书引用；
- 空世界；
- 重复检查无副作用；
- 路由成功、空结果与错误边界。

前端测试只放 `src/**/__tests__/**`，覆盖 API 类型/纯逻辑和结果展示所需的分支；不新增 jsdom 依赖。

所有测试 LLM 全 mock（本版原则上应零 LLM 调用）。新 Python 文件使用两行 PolyForm Shield SPDX 头。不得删除 `backend/services/workflows/conftest.py`。

## 9. 交付验收

实现者交付：

- 改动文件与责任说明；
- API 路径和页面入口；
- 实际覆盖/明确未覆盖的校验矩阵；
- 新增测试清单；
- 测试命令、退出码与结果数量；
- 已知限制，不得把静态/mock 测试冒充真实模型质量验收。

主代理终审必须阅读最终 diff，并运行：

```powershell
.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q
cd frontend
npm run test
npm run typecheck
npm run build
```

另跑世界相关定向测试、启动器契约自检（若触碰启动面）和 `git diff --check`。按实际改动更新 `docs/agent/world.md` 与 `docs/testing-guide.md` 基线。

## 10. 工作区保护

当前工作区存在大量与既有功能相关的未提交修改和未跟踪文件。实现者必须：

- 先查看 `git status` 与目标文件现状；
- 只改任务所需文件；
- 不执行 `git reset`、`git checkout --`、全仓格式化或清理命令；
- 不覆盖他人并行编辑；
- 不读取、提交或外发 `model_config.json` 中的真实 Key；
- 不启动替代 Web 服务，不修改 DSH 自身配置。
