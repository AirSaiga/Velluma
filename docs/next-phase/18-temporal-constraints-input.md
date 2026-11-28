# 叙事事实层扩展：先后约束与明确时间录入

> 状态：**M1+M2 已实现，并通过全量测试与真实 Electron 验收**（2026-11-27）。
>
> 前置：`docs/next-phase/17-verifiable-narrative-facts-mvp.md` 已实现并完成全量与真实 Electron 验收。本文只定义下一版范围，未经用户确认不得动生产代码。

## 1. 现状与施工理由

17 已能确定性检查 `world_event_edges` 与 `time_precision`，但审计确认：

- `WorldEventEdge` 只有 ORM、备份注册与检查消费，**没有列表、创建、删除 API，也没有前端写入口**；
- `WorldEvent.time_precision` 只有 ORM/迁移与事实检查响应，**不在 `WorldEventBase` / `WorldEventUpdate` / 前端 `WorldEvent` 中**；
- 事件表单只录一个开始日，移动事件默认把结束日写成开始日 +30，作者无法明确选择点事件或区间事件；
- 现有 fold 仍按 `sequence_num` 回放，**不消费时序边排序**。因此不能把「日期不详的事件已经靠约束参与状态推演」当成已成立能力。

本阶段只补一个闭环：

> 正式事件 → 作者明确录入先后约束 / 点或区间时间 → 17 的事实检查能够实际核到这些记录 → 作者可定位并移除自己录错的约束

## 2. 范围

### M1：先后约束录入与管理

- 新增书级时序边列表、创建、删除 API；
- 在现有事件列表提供低频「排先后」入口，不新增常驻仪表盘；
- 作者可选择两条事件及 `before|after`，保存后可运行事实检查；
- 同一弹窗列出与当前事件有关的既有约束，允许删除作者录错的约束；
- 跨书、悬空端点、自指、非法 kind、重复约束均有明确处理；
- 创建和删除只影响约束记录，不修改事件正文、参与者、地点或数值时间。

### M2：明确点时间与区间时间录入

- REST 与前端类型补齐 `time_precision`；
- 事件表单提供两种作者语言选项：
  - **明确一天**：`time_precision="exact"` 且 `time_end == time_start`；
  - **一段时期**：`time_precision="interval"` 且 `time_end >= time_start`；
- 「一段时期」显示结束年月日；移动事件保留现有持续时间默认值，新建移动默认选「一段时期」；
- 存量 `time_precision IS NULL` 的事件不迁移、不强制改写，继续按 17 的既有可判定数值时间处理；
- 响应与事实检查能够显示既有 `unknown` 数据，但本阶段**不提供 unknown 新建入口**。

## 3. 明确非目标

本阶段不做：

- `time_precision="unknown"` 的新建/编辑界面；
- fold 消费时序边进行拓扑排序或未知日期状态推演；
- 正文 LLM 抽取、因果 `causes` 编辑或把时序边当因果边；
- 新增硬校验类别、复活/物件持有等推断规则；
- 自动修复时序环、自动改日期、自动收编候选；
- 新表或平行时间数据库；
- 多时间线、跨作品共享事件；
- 把 `after` 与 `before` 的显示同义改写当成两条不同事实。

**为什么 unknown 延后**：当前 fold 不消费时序边。只补 unknown 表单会让作者误以为约束已经影响世界状态，实际上回放仍按序号进行。未知日期参与推演必须另设设计与前后端同构测试，不能在本阶段夹带。

## 4. 关键契约决策

### 4.1 时序边不是事件本体，允许删除

现有模型注释称时序边 append-only，但没有修订链或撤回字段。若机械禁止删除，作者任何误录都会永久形成冲突。

本版明确：**事件本体 append-only 纪律不变；时序边属于可维护的约束记录，允许作者删除。** 删除边不删除事件，不伪造 supersede，不新增撤回列。备份/还原继续复用现有 `WorldEventEdge` 注册，无迁移。

> 此项是对现有注释语义的显式收窄，实施时同步修订 `models/world.py`、`docs/agent/world.md`，不得悄悄绕过。

### 4.2 写入规范化与幂等

服务端统一把约束规范化成单一方向：

```text
A before B → (subject=A, object=B, kind=before)
A after B  → (subject=B, object=A, kind=before)
```

- `after` 仅作为输入与显示语义，落库规范形为 `before`；17 对既有 `after` 数据的检查保持兼容；
- 同一规范形重复创建返回既有记录，不重复写行；
- 两端必须属于当前书且在当前正式事件集内；superseded 端点拒绝；
- 自指拒绝；`kind` 非 `before|after` 由 Schema 拒绝；
- 跨书/悬空引用返回 400 或 404，绝不静默改写到另一本书。

### 4.3 成环处理

创建新约束前，在本书当前正式事件的规范方向图上试加该边：

- 若会形成有向环，返回 **409**，中文说明「这条先后要求会与已有记录形成矛盾」，并携带相关事件 ID；
- 不在写接口自动删旧边或调整日期；作者可取消，或到约束管理中手动移除旧边；
- 环检测与 17 使用同一图语义，禁止再写一套方向相反的判断。优先把图规范化/成环辅助抽成共享纯函数，17 的既有六类 finding 不变。

### 4.4 时间与精度

- `exact`：`time_end == time_start`；`interval`：`time_end >= time_start`；缺省/未传保持旧行为；
- 非移动事件默认「明确一天」；移动新建默认「一段时期」，持续天数沿用现有默认 30；
- 编辑时保留原精度；切到「明确一天」会把结束日收拢到开始日，界面须明确预览这一变化，不静默丢失原区间；
- 结束日早于开始日前端禁提交、后端 422；
- 本版 Create/Update 只接受 `null|exact|interval`；Response 可返回既有 `unknown`，不伪造或迁移旧值。

## 5. API 草案

```text
GET    /api/books/{book_id}/world/event-edges
POST   /api/books/{book_id}/world/event-edges
DELETE /api/books/{book_id}/world/event-edges/{edge_id}
```

创建请求：

```json
{
  "subject_event_id": "uuid",
  "object_event_id": "uuid",
  "kind": "before"
}
```

响应至少包含：

```json
{
  "id": "uuid",
  "book_id": "uuid",
  "subject_event_id": "uuid",
  "object_event_id": "uuid",
  "kind": "before",
  "created_at": "..."
}
```

- 列表只返回本书记录，并附带可显示的事件标题或另由前端用已加载事件索引映射；
- 创建重复规范形返回既有记录及 `deduplicated: true`（可用外层响应包装，避免另造状态码）；
- 删除不存在或不属于本书的边返回 404；
- 事件 CRUD 的请求/响应 Schema 同步增加 `time_precision`；
- 全部写路径零 LLM，路由测试走真实 SQLite，不用浅 FakeDb 代替查询。

## 6. 最小界面

### 6.1 入口

- 世界索引 → 事件 → 每条事件现有操作区增加「排先后」；
- 不在地图常驻新面板，不在顶栏增加新主按钮；
- 入口采用作者语言「排先后」，不上屏「时序边」「有向图」「拓扑」等术语。

### 6.2 弹窗

纯展示组件 `TemporalEdgeModal.vue`（props/emits），容器负责 API：

1. 当前事件标题固定显示；
2. 选择「在另一事件之前 / 之后」及目标事件；
3. 保存时显示真实进行中、失败与成功反馈；
4. 409 成环时显示中文原因，不自动修复；
5. 下方列出与当前事件有关的既有约束，支持逐条「移除」并二次确认；
6. 提供「检查事实」动作复用 17 的 FactCheckModal，不复制结果界面；
7. 切书、事件被修订或请求晚到时不得把约束写到另一本书。

### 6.3 时间表单

- 在现有「时间」行增加「明确一天 / 一段时期」分段选项；
- 「一段时期」展示起止两行，开始日变化不得悄悄把结束日改早；
- 编辑从区间收成一天时，显示「保存后结束日将与开始日相同」；
- 现有快速创建流程保持少字段默认值，不新增必填大表单。

## 7. 校验与验收矩阵

| 面 | 必须覆盖 |
|---|---|
| 创建 | before、after 规范化、响应 Schema、真实路由注册 |
| 隔离 | 跨书端点、superseded 端点、悬空事件、删除他书边 |
| 输入 | 自指、非法 kind、重复规范形幂等、after 与反向 before 同义幂等 |
| 成环 | 二元环、三元环、试加边成环 409、无环合法创建 |
| 删除 | 作者移除约束、事件不受影响、重复删除 404 |
| 时间 | exact 点事件、interval 合法区间、结束日倒挂 422、移动默认区间、存量 null 零变化 |
| 检查闭环 | 新建约束能被 17 的 fact-check 读到；明确时间冲突能找到关联事件；删除后旧冲突消失 |
| 前端 | API 类型、规范化显示、加载/失败/空约束列表、成环提示、删除确认、切书与晚到响应 |
| 实机 | 创建 A before B → 事实检查可核 → 删除约束 → 再检查无该项；区间保存与日期显示 |

## 8. 测试与交付

后端测试与被测模块同目录，至少覆盖上表全部写路径和旧行为兼容；17 的 `test_fact_check.py` 继续全绿。前端测试只放 `src/**/__tests__/**`，不新增 jsdom，LLM 全 mock。

完成后由主代理终审 diff 并运行：

```powershell
.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q
cd frontend
npm run test
npm run typecheck
npm run build
```

另跑世界定向测试、`git diff --check`、启动器契约（若触碰启动面），并用隔离测试书做真实 Electron 验收；清理测试书与后台服务。按实际改动更新：

- `docs/agent/world.md` 与 `docs/incidents/world.md`；
- `docs/testing-guide.md` 基线；
- `docs/iteration-roadmap.md` 新期次；
- `docs/next-phase/README.md` 与本文状态。

交付须列明 API、页面入口、实际覆盖/未覆盖矩阵、测试数量与退出码、实机证据和已知限制。不得把静态/mock 测试冒充真实交互验收。

## 9. 工作区保护

- 先查 `git status` 与目标文件，保留大量既有未提交修改；
- 不 reset、不 checkout、不全仓格式化、不清理他人文件、不擅自提交；
- 不读取或外发 `model_config.json`；
- 新 Python 文件使用两行 PolyForm Shield SPDX 头，不删除 `backend/services/workflows/conftest.py`；
- 不启动替代 Web 服务，不修改 DSH 配置；
- 若实际源码与本文冲突，先回到用户确认，不自行扩大范围。
