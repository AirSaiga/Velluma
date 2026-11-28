# 本轮总结与下一轮交接（2026-11-26 ～ 2026-11-27）

> 用途：新会话开工前先读本文，再读 `docs/next-phase/README.md` 索引与对应设计稿。
> 本文只做事实交接：做了什么、验证到什么程度、还有什么没做、下一轮从哪里开始。

## 一、本轮主线

本轮围绕同一件事展开：**把 AI 写作从「生成一大篇再返工」，变成「作者先看懂故事，再决定正文」。**

讨论先收敛到叙事信息基础设施，再落到三个连续期次：

| 期次 | 设计稿 | 解决的问题 |
|---|---|---|
| §53 | `17-verifiable-narrative-facts-mvp.md` | 已确认的世界事实之间，有没有必然成立的矛盾 |
| §54 | `18-temporal-constraints-input.md` | 先后关系怎么录、怎么改、明确时间怎么表达 |
| §55 | `19-story-map-workbench-mvp.md` | 短故事怎么先看成地图，而不是读一万字 |

三期都已实现，并通过全量测试与真实 Electron 验收，证据均留在本地 `data/acceptance/`，不入库。

## 二、各期成果

### §53 可校验叙事事实层 MVP

- 新增只读端点 `GET /api/books/{book_id}/world/fact-check`，零 LLM、零写入、不自动修复。
- 检查范围：悬空与跨书引用、先后自指与有向环、先后关系与明确时间冲突、死亡后的明确行动。
- 资料不足只计数，不判错；被修订旧事件与待确认候选不进入可信集。
- 世界页「更多 → 事实检查」入口，含加载、失败、空态、无冲突、冲突列表五种状态；关联事件可定位。
- 实机修复：失败详情曾直接显示英文 `Failed to fetch`，已中文化。

### §54 先后约束与明确时间录入

- 新增 `GET/POST/DELETE /api/books/{book_id}/world/event-edges(/{edge_id})`。
- `after` 在服务端统一规范为反向 `before`；同义约束幂等；自指、跨书、悬空、已修订端点拒绝；成环返回 409 与环上事件。
- 事件本体仍 append-only；先后约束是作者可维护的记录，允许删除。
- 事件表单支持「明确一天 / 一段时期」及结束日期；部分更新按旧值与请求体合并校验。
- 事件列表新增「排先后」弹窗，可预览、创建、二次确认移除并复用事实检查。
- 主审补修：事件 DELETE 越书防护、约束错误文案中文化、收拢提示使用当前输入的开始日、存量 `null/unknown` 编辑时不迁移精度。

### §55 短故事剧情地图工作台

- `plan.scenes[i].content_cards` 支持四类内容卡：推进、反应、氛围、过渡；空字段不强迫填写。
- 旧 run 没有 `content_cards` 时，从 beats 回退为推进卡，不编造氛围或反应。
- 方案阶段可增删场景与卡片、编辑字段、调整顺序；保存时同步 beats，**地图编辑真实影响后续生成**。
- 工作台新增「剧情地图 / 正文」双视图，有方案时默认地图。
- runner 记录每场在正文 HTML 中的起止偏移，可按场景查看原文；旧 run 无偏移时降级为摘要与全文入口。
- 新增局部修订三端点：`revise`（收紧或放慢，只产候选）、`revision/apply`（作者采纳）、`revision`（放弃）。
- 采纳走 base hash 与 CAS，候选后作者改稿或重复采纳均拒绝；采纳后同步后续偏移、全文字数、检查点，并标记需重新检查。
- 主审实机修复两项真实缺陷：内容卡 Boolean prop 缺省导致不可点击；短篇工作台切书时不重新加载。

## 三、验证结果

| 项目 | 结果 |
|---|---:|
| 后端全量 pytest | 1975 passed，退出码 0 |
| 前端全量 vitest | 946 passed / 102 文件，退出码 0 |
| 前端类型检查 | 通过 |
| 前端生产构建 | 通过 |
| `git diff --check` | 通过 |
| 真实 Electron 验收 | 三期共 21 项断言全部通过，控制台零非预期错误 |

验收目录：

- `data/acceptance/fact-check-2026-11-26/`
- `data/acceptance/temporal-constraints-2026-11-27/`
- `data/acceptance/story-map-2026-11-27/`

三期验收均使用隔离测试书，结束后删除并验证返回 404；验收用后端均已停止；未调用真实 LLM。

## 四、当前状态与注意事项

- **全部改动未提交**。工作区同时存在大量此前批次的未提交改动（世界页视觉、文风、设置工坊等），本轮产物只是其中一部分，不要混为一个提交，也不要 reset、checkout 或全仓格式化。
- 本轮新增或修改的主要文件：
  - 后端：`services/world/fact_check.py`、`services/world/temporal_edges.py`、`services/workflows/short_story/`（`state.py`、`revision.py`、`prompts.py`、`runner.py`）、`routes/world.py`、`routes/short_story.py`、`schemas/world.py`、`repositories/world_repository.py`、`models/world.py`
  - 前端：`features/world/`（`factCheck.ts`、`temporalEdges.ts`、`timePrecision.ts`、`useFactCheck.ts`、`useTemporalEdges.ts`、`FactCheckModal.vue`、`TemporalEdgeModal.vue`、`QuickCapturePanel.vue`、`WorldView.vue`）、`features/short-story/`（`storyMap.ts`、`useSceneRevision.ts`、`StoryMapPanel.vue`、`ContentCardItem.vue`、`SceneRevisionPanel.vue`、`ShortStoryWorkbench*.vue`）、`services/api/domain/world.api.ts`、`shortStory.api.ts`
  - 文档：`docs/agent/world.md`、`docs/agent/short-story.md`、`docs/incidents/world.md`、`docs/incidents/short-story.md`、`docs/testing-guide.md`、`docs/iteration-roadmap.md`、`docs/next-phase/17~19`
- 契约红线见各领域档案：改世界页前读 `docs/agent/world.md`，改短故事前读 `docs/agent/short-story.md`。

## 五、明确未做的事

- 未知日期（`time_precision=unknown`）没有新建入口，fold 也还不消费先后约束做推演。
- 正文不会自动变成世界事实；尚无正文 LLM 抽取闭环。
- 不做自动修复、自动收编、自动改日期。
- 不判断动机、心理、语言真实感、文学价值或叙事节奏。
- 物件已毁后使用、唯一物件同时持有等检查尚未建立明确语义。
- 短故事局部修订：旧 run 无偏移、或作者在写作台手改正文后，按设计拒绝修订。
- 真实模型成稿质量、收紧/放慢候选质量均未评估；所有测试 LLM 全 mock。

## 六、下一轮可选方向

按讨论中已形成、但尚未实现的共识排序：

1. **真实写作试用与质量回看**（最高价值，不是代码工作）：用真实模型各写一篇短故事，回看废话密度、节奏、作者采纳率。这是判断后续方向的唯一数据来源。
2. **正文事实候选回流**：AI 从正文产出增量事实提案，带原文证据，默认忽略、少量呈递、批量采纳；未采纳不升级为世界事实。
3. **生成时约束**：把已确认的正式事实、秘密可见性、未来边界接入生成上下文，而不只是事后检查。
4. **未知日期与 fold 推演**：让先后约束真正参与世界状态推演，需要前后端同构测试，不能夹带在其他期里。
5. **世界页 3D 取景漂移**：已登记的明确缺陷，范围小，可独立处理。

若用户没有指定，建议先做 1，再根据数据决定 2 或 3。
