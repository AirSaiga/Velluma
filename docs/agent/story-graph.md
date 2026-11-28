# 故事画布领域档案（图 · 正文归属 · 候选 · 接口）

> 设计稿：`docs/next-phase/21-story-canvas/`（主文 + 分册 01～05）。本文只保留**编辑前必读的现行契约与红线**；施工/事故叙事见 `docs/incidents/story-graph.md`。
> 状态：完整创作版 R1 已施工（2026-11-27），真实 Electron 隔离书 mock 验收证据 `data/acceptance/story-canvas-2026-11-27/`。真实模型成稿质量未评估（全部测试 LLM mock）。

## 一句话定义

作者用节点掌握方向，AI 用正文把节点写活；每向前走一步都保住一段作者已认可的稿。**当前场未认可，不自动推进下一场。**

## 现役入口与工作形态

- 写作工作区有两种工作形态：稿纸 `/workspace/:bookId/:chapterId?`（不变）与故事画布 `/canvas/:bookId/:chapterId?`（同一 `railKey=workspace`，不新增第七个工作区）。画布走独立编辑器栈（`features/story-graph/`），不在 `WorkspaceView` 里挂两套全局状态。
- 「新建作品」（案头唯一新建入口 `/story-create`）：选择短篇或长篇，填写书名（可空）+ 一个念头 → 一书一章一图 → 进入画布。旧稿纸轻表单与旧版一次性交付短篇新建入口已退役。
- 「继续写」按书记忆上次实际使用的工作形态（`localStorage velluma:work_form:{bookId}`）；已有普通章节不自动拆成图，作者明确「启用画布」后才建图（已有文字保留为未归属亲笔正文）。
- 稿纸页右上角「故事画布」入口：离开前 `flushPendingChapterSave + awaitPendingSaveSettled`，画布按库内最新正文取基准哈希。

## 数据模型（`backend/models/story_graph.py`，五张书籍级表，已入备份注册表）

| 表 | 作用 | 红线 |
|---|---|---|
| `story_graphs` | 一书一图；`revision` 结构乐观版本；`premise` 念头；`view_state` 视野；`chapter_flags` 按章旗标（`needs_recheck` / `unassigned_run_id`） | 纯视野变化只写 view_state，**不递增 revision** |
| `story_nodes` | `kind=scene`（作品层，无 parent）/ `beat`（场景层，必须挂同图同章 scene 下）；`direction_state` proposed/approved/discarded/superseded；`content_state` empty/draft/accepted/needs_review | **禁止存 accepted HTML**；`changes` 不得直接写 content_state=accepted（422）；beat 不可嵌套 |
| `story_edges` | `kind=sequence`（接着发生）/`parallel`（与此同时）/`reference`（呼应，默认隐藏）；候选分支 = proposed 节点 + proposed sequence 边 | 正式路径要求**边与两端均 approved**；sequence 不得成环 |
| `story_text_candidates` | 当前场候选：`request_id` 幂等、`base_node_revision/base_graph_revision/base_content_hash` 三重基准、`structure_snapshot`、`candidate_html/author_edited_html`、`reconcile`、`style_snapshot` | 候选与 Chapter **物理隔离**；status 机 generating→pending→applied/discarded（failed/interrupted/cancelled） |
| `story_workspace_snapshots` | 高风险结构操作前的有限操作快照（图结构 + 相关 Chapter 正文） | 恢复前先保护当前状态；原 ID 直复 |

备份：五表在 `services/book_archive/tables.py` 注册（`story_nodes.parent_id` 自引用两阶段回填）；**原 ID 直复是硬依赖**——Chapter HTML 里的 `story_node_id` 与节点 UUID 互相引用，重映射即静默断链。删书清理图级 trace `logs/trace_story_graph_{graph_id}.jsonl`。

## 稳定场景身份（`services/story_graph/scene_blocks.py` 唯一权威）

- 场景归属 = Chapter HTML 里的容器：`<section data-story-node-id="稳定 UUID"><p>…</p></section>`。标识只是元数据：文字仍从 `Chapter.content_text` 读，节点表不复制正文；作者改字不改标识。
- 同一 Chapter 内同一标识必须唯一；重复 / 嵌套 / 未闭合只报告（ownership_status），**不猜范围、不用旧候选复活**，节点进入「正文归属需要重新指定」（`content_state=needs_review`，原因前缀「正文归属」）。
- 稿纸侧 TipTap 扩展 `extensions/SceneBlock.ts`：输入/删除/撤销/保存/备份还原随容器存活；**粘贴（含同编辑器内复制）一律解包成普通段落并剥 `story_node_id`**；复制场景必须走「复制场景」命令（服务端分配新节点与新标识）。
- 画布亲笔写作经 `changes.op=set_scene_text`（Chapter CAS，不递增图版本）；清空内容保留空场归属。普通稿纸写的、未归属的正文块仍是作者正文：阅读、导出、相邻前情装配不得遗漏；可在正文页签「绑定为这一场」（`resolve_ownership.rebind`）或「只保留方向」（`keep_direction`）。
- 导出（`export_markdown`）：纯正文 Markdown 净化全部容器标识，未归属文字一字不少；分镜参考只消费 approved 结构，未写场标「未写」。

## 正式路径与前沿

- 正式路径 = approved 场景 + approved sequence 边的拓扑序（`structure.chapter_path/formal_paths`）；多起点或成环 = 歧义：**只报告、不给前沿**（`frontiers[chapter]=null`），生成与采纳都先「明确先后」（`set_chapter_order`/`reorder_node`）。
- 创作前沿 = 章路径上第一个未写场景；前面的场景未写或需复核 → 不是前沿。`write` 候选与 `set_scene_text` 只允许在前沿；初次采纳落点：后面没有已写场景 → 末尾追加；否则插在前一个已写场景之后（**中间插入不退化为末尾追加**）。

## 候选与采纳（`services/story_graph/candidates.py`）

- 模式：`write`（写这一场，节点须为空且在前沿）/ `tighten` / `expand` / `rewrite`（须有正文或待处理候选）。每次模型任务只产生一个候选；`request_id` 幂等（双击/网络重试不重复烧模型）。
- 质量闸：空输出/截断不形成候选（status=failed）；超预算 1.6 倍压缩重试一次、仍超句界截断 ≤1.5 倍；残句与 ghost_guard（死者/秘密/禁词）只作提示（`reconcile.hints/quality`）。
- 写后对账 `story_graph.reconcile`（reasoning）：`summary/consistent/changes[{kind,label,detail,evidence}]`，**证据必须是候选正文逐字子串否则丢弃**；失败 → `status=degraded`「新增变化未检查」，不伪报无偏离。
- `PATCH` 只保存 pending 候选的 `author_edited_html`（revision 冲突 409，作者输入保留）；不碰 Chapter。
- `apply` 只接受 pending，重验：图版本、节点版本、整章正文哈希、方向仍 approved、归属（write→标识须不存在；修订→唯一标识）。Chapter CAS（`UPDATE … WHERE content_text=原值`，兼容 NULL 空稿）+ 候选 applied + 节点 accepted + 同场其余 pending 作废 **同一事务**；同事务标 `chapter_flags.needs_recheck`。成功不自动请求下一步。
- `cancel` 只取消 generating：服务端 `task.cancel()` 尽力中止；晚到完成以 CAS（status 仍 generating 才写回）丢弃——不上屏、不改 Chapter、不回 pending。应用重启 lifespan 把遗留 generating 标 interrupted，不自动续跑。
- 候选后任何图结构 revision 变化、节点方向变化、作者手改正文、并发保存 → apply 409（`graph_changed/node_changed/content_changed/cas_conflict`），**作者稿不动**，可基于当前版本重新生成。
- 生成进度（22 文档 P2-9）：`_generate` 在写正文 / 压缩 / 核对每步开始前登记 `_PROGRESS[request_id]`（`calls` = 已完成的模型调用数），前端在同步请求返回前按 request_id 轮询；完成或失败即清。三步本就经 RunRecorder 记账（`story_graph.write|revise` / `compress` / `reconcile`），用量不漏。
- 节点字段语义（22 文档 P0-1 / P1-6）：`update_node.fields` 接受 title/summary/change/goal/entry_state/reason/participants/preserve/withhold/visual/target_chars/beat_kind；标题空且 summary 非空 → 自动取 summary 第一句（≤30 字）；`target_chars` None/0/空 → 存 None（自动：写正文时按 `DEFAULT_TARGET_CHARS`=900，允许 ±20%）。
- **取消必须在等模型的整段时间里可达**（2026-11-28 实机第二轮）：写这一场是同步等待模型的请求，前端拿到候选 id 之前只知道 `request_id`，所以取消走 `POST /story-nodes/{id}/text-candidates/cancel {request_id}`（`cancel_candidate_by_request`）；取消先于创建到达时不报错，服务端记 60 秒取消意图（`_CANCEL_INTENT`），候选行落库后立即 cancelled、不调模型。已取消/已结束的再取消原样返回（幂等）。前端 `useStoryTextCandidate.cancelCreating`，正文面板 `generating = 候选 generating || busyCreating`，取消块上屏「这次生成已取消」。

## 本章检查（从画布真实运行现有完稿体检，2026-11-28）

- 画布顶栏「检查」/章节目录「运行本章检查」/正文页签「本章改动过：运行本章检查」都调用 `POST /chapters/{id}/adaptive/finish`（**不新增检查实现**：残句、必达情节覆盖、真相一致、AI 通读全部复用 NLE-ADF 后处理），先冲刷手写与候选手编（检查的是库内正文）。
- 结果由 `engine/check.ts` `summarizeFinishReport` 归一为作者语言：`done`（确定性检查 + AI 审阅都有）/ `degraded`（AI 审阅缺席：模型未配置、失败或超时——明说「不等于审阅通过」）/ `skipped`（正文不足 200 字，检查**未运行**，不伪报通过）/ `failed`（后处理没跑起来，说原因）/ `not_run`。章节卡的必达情节未写到显示在「必达情节覆盖」节。
- `chapter_flags.needs_recheck` 只在真实运行（`finished=true`，含如实降级为「正文不足」）后清除；旧的「已重新检查」手动清旗标入口已删除——导航或清旗标不得冒充检查完成。
- 面板只给提示：不改正文、不收编世界、不自动触发任何修订。

## 上下文装配（`services/story_graph/graph_context.py` 唯一入口）

- 底层复用 `assemble_stitch_context` + `render_system_blocks`（mode=short_scene）+ 文风快照（`build_style_snapshot`）；图函数只负责正式路径前情、当前场方向与内部节点、保留点/暂不写出、后场标题边界。**禁止平行实现**。
- 不可见：未选分支、未采纳候选、未来场内部细节、别书内容。「AI 所见」预览 `GET /story-nodes/{id}/context-preview` 调用同一函数（同源）。
- 公开实体的可见性边界（2026-11-28）：知识平面的「在场/死亡才进前缀、提及只进后缀」是为稿纸逐键前缀缓存服务的；画布任务是单次生成，**这一场简介（标题/一句话事件/变化/目标/出场人物）点名的公开实体整条进「在场与相关」块**（同一个 `build_knowledge_entries → select_knowledge → render_knowledge_view`，只是把扫描文本换成简介；不平行实现）。未点名的公开实体不进 prompt（按需生效）；私有实体从不进实体块，只走「作者私有设定」通道；Canon `[private]` 真相进 canon 块并自带「绝不许在正文直接写出」规则。无场景钉时场景身份块补「章标题｜场标题」（与知识平面同标题格式）。
- 所有真实模型任务（建议/展开/写/修订/对账）调用前绑定真实 Chapter；`run_id=story_graph_{graph_id}`；stage `story_graph.propose/expand/write/revise/compress/reconcile`；用量独立端点（见下），usage.py 新链路「故事画布」。

## AI 建议（`services/story_graph/proposals.py`）

- `scope=next_scenes`：基于已认可正文与正式路径给 1～3 个候选（title/summary/change/why/difference）；只有念头、无已写场景时形成起始场景建议（`opening=true`），不补整张大纲；不给「最佳」。
- `scope=scene_expansion`：把已确认的一场展开为 3～8 个内部步骤（plot/reaction/atmosphere/transition，可带 visual）；重大转折不写进步骤而是 `major_turn` 交回作者确认。
- 两者**只返回临时建议**，不写 StoryNode/Edge、不写 Chapter、不自动批准。作者「保留为建议」→ proposed 节点；「选定」→ `approve_next`（节点 approved + 从前沿/出发场的 sequence 边 approved；原未写后继退回候选，原已写后继改接到新场之后并需复核）。`write` 请求可携带作者确认的 `beats` → 服务端 upsert 为 approved 内部节点并保存进 `structure_snapshot`。

## API（`backend/routes/story_graph.py`，前缀 /api）

```
GET/POST /books/{book_id}/story-graph            读图（一致化后；无则 {graph:null}）/ 建图
POST     /story-graphs/{graph_id}/changes        {base_revision, operations[], base_content_hash?}
PATCH    /story-graphs/{graph_id}/view           视野（不递增 revision）
POST     /story-graphs/{graph_id}/proposals      {scope: next_scenes|scene_expansion, …}
GET      /story-nodes/{node_id}/text             按标识读 Chapter 现稿 / 归属状态
GET      /story-nodes/{node_id}/context-preview  AI 所见（与真实调用同源）
POST     /story-nodes/{node_id}/text-candidates  {mode, request_id, instruction?, beats?, target_chars?}
PATCH    /story-text-candidates/{id}             {author_edited_html, revision}
POST     /story-text-candidates/{id}/apply | /cancel ；DELETE /story-text-candidates/{id}
POST     /story-nodes/{node_id}/text-candidates/cancel {request_id}   等模型期间按幂等键取消（见「候选与采纳」）
GET      /story-nodes/{node_id}/text-candidates/progress?request_id=  生成进度 {stage: write|compress|reconcile|null, calls, elapsed_ms}（内存，重启即清）
GET      /story-graphs/{graph_id}/export?kind=manuscript|storyboard
POST     /story-graphs/{graph_id}/import-outline {chapter_id?}（后端另有历史 import-short-story，仅兼容旧数据，无前端入口）
GET/POST /story-graphs/{graph_id}/snapshots ；POST /snapshots/{id}/restore {base_content_hash?}
POST     /story-graphs/{graph_id}/chapters/{chapter_id}/clear-recheck
GET      /books/{book_id}/story-graph/usage ；/chapters/{chapter_id}/story-graph/usage
```

画布之外但属于本契约的两条闸：

- `PUT /chapters/{id}` 新增可选 `base_content_hash`（sha256(content_text or "")，与短故事 `content_hash` 同口径）：带基准的请求只在库内正文仍是该版本时落盘，否则 409 `content_changed`（正文在别处被修改过……这次旧保存没有覆盖新稿）。稿纸旧失败保存的**重试**带它；普通自动保存不传、行为不变。
- 一书一权威（见下节）：启用画布的书，`PUT /books/{id}.outline`、`PUT /chapters/{id}.outline_text`、设定工坊 `domain=outline` 的建会话/采纳、旧短篇 `runs` 新建与 `prepare/contract/audition/start/resume/revise/apply/discard` 全部 409 `legacy_structure_locked`；读端点、`cancel`、`latest` 与两条导入不受影响。

`changes.operations`：`add_node`（client_id 临时 id 可被后续 op 引用）/`update_node`/`set_direction`/`approve_next`/`reorder_node`/`set_chapter_order`/`add_edge`/`update_edge`/`remove_edge`/`remove_node{content_action}`/`duplicate_scene`/`split_scene`/`merge_scene`/`accept_node`/`acknowledge_review`/`resolve_ownership{action,block_index}`/`set_scene_text{html}`/`set_premise`。错误体 `detail={code,message}`（message 作者语言）。

## 一书一权威：启用画布后旧剧情结构只读（2026-11-29 更新）

- 判定 `graph_service.legacy_structure_locked(db, book_id)` = 该书已有 StoryGraph。未启用画布的书旧行为不变（该书没有第二份结构，不存在双权威）；一旦建图：旧大纲板（`/outline/:bookId`）转只读历史——章节规划/伏笔/张力视图照常可看，就地编辑章大纲与 AI 共创大纲域关闭（服务端同闸，绕过 UI 一律 409）。
- 只读态顶部 `LegacyStructureNotice` 只服务旧大纲板，给「在故事画布继续」；检测到旧大纲时给「导入旧大纲到画布」。导入只生成候选，不自动确认方向、不改正文。
- 旧短篇前端与导入按钮已于 2026-11-29 全部退役；后端旧 run 写端点仍受同一 409 防护，`import-short-story` 仅保留为历史数据兼容 API，不得重新接回 UI。
- 不在此列：`Chapter.spine`（本章打算是稿纸输入不是结构权威）、章节标题/正文/新建章节（非剧情结构）。
- 大纲深链不重定向；「继续写」按书记忆工作形态。

## 不变量（改码前对拍）

1. Chapter.content_text 唯一正文事实源；图与候选都不复制正文。
2. 当前场未认可不自动推进；每次正文任务只处理一个场景。
3. 生成/取消/放弃不碰 Chapter；采纳才原子写入。
4. 未选分支不进正文、不进生成输入、不进世界；AI 建议不自动 approved。
5. 已写场重排/删除/改向前先快照；Chapter CAS 失败 → 图也不改（无半状态）。
6. 作者手改优先：候选后手改 409；后续生成读 Chapter 现稿。
7. 一次性短故事无世界可运行；图任务不自动写 World、不送样本库。
8. 视野不递增结构版本；平移缩放零模型调用。
9. 正文归属丢失只降级不猜；未归属亲笔正文阅读/导出不得漏。

## 前端（`frontend/src/features/story-graph/`）

- `engine/`：`graph.ts`（徽标/唯一主行动/章画布分组、已确认却不在路径的孤儿组）、`layout.ts`（摆放/视口/连线几何）、`sceneBlocks.ts`（阅读切分/粘贴净化）、`writeEpoch.ts`（请求纪元 + Chapter 级写入 Epoch + `lastExternalWriteOf` 上次外部写入正文）、`text.ts`、`legacy.ts`（旧页只读判定与上屏文案）、`check.ts`（本章检查结果归一）、`detailForm.ts`（工作区「方向」表单：全部字段参与脏检测、篇幅自动=0 不上屏、多行字段解析后比较、表单 ↔ update_node 字段）。
- 只读提示 `presentation/LegacyStructureNotice.vue` 只被旧大纲板使用；本章检查面板 `presentation/StoryChapterCheck.vue`；用量面板内「模型与 API 设置…」打开全局 `ApiSettingsModal`（`useAppSettings().openApi()`）。
- **作品类型（22 文档 §13）**：`Book.work_kind` 区分 `novel` 与 `short_story`；`Chapter.content_text` 仍是统一事实源，但短篇 UI 只显示单篇正文，隐藏章号、章节目录、稿纸和新建章。统一创建页为短篇 / 长篇写入真实类型；历史短篇运行由 `_migrate_book_work_kind` 识别，其他 NULL 默认长篇，显式选择不被迁移覆盖。
- **当前场聚焦工作区（22 文档 §4.1 + §10，2026-11-28；UX 原型 `docs/design/story-canvas-focus-mock.html`）**：故事地图与当前场在中央切换，画布 `v-show` 保留 DOM 与视口；不再有右侧三页签，进入当前场即加载正文。默认方向摘要 + 紧凑步骤导轨 + 正文同屏。方向编辑 / 精细控制 / 结构操作在中央顶部原位展开，全部字段仍参与 `detailDirty`、留空后果不变。步骤（`StoryBeatsPanel.vue`）：AI 临时展开与已写入步骤单来源 chips，双来源显式切换；一次一个详情，动作 / 画面折叠，改 / 删 / 排序 / 加一步及原有 emits 不变；`detailTarget` Teleport 可把唯一详情送入 272px 中央固定提纲（先创建宿主再切目标，取消先移回再移除；窄窗回收）。正文区唯一「写这一场」自动携带当前临时展开，组件独立使用时仍可 `showPrimary` 保留原写入口。写后核对：`engine/annotations.ts` 将证据**唯一命中**的提示定位到段落后，重复 / 跨段 / 无证据 / 手编失配均进未定位区，不猜位置；批注打开时取 `SceneBlockEditor.getHTML()` 实时草稿，只读显示，原编辑器 `v-show` 保留，返回 `focusCurrent()`，不 `setContent`、不触发 PATCH，撤销与保存不变；显式空草稿用 `??` 不回退 AI 原稿。忽略键=候选 id + 来源 + 原数组序号；改回原方向仍只产新候选，降级警告不折叠。
- **视觉降噪（22 文档 §11）**：方向为单行摘要，标题状态只保留当前关键状态；步骤用文字分隔导轨而非一排胶囊卡，双来源时才显示来源标签；画面参考说明收进展开区；候选元信息至多两行（候选状态 / AI 提示），不再有第三行「候选正文」重复标签；正文为独立纸面（白底 / 弱边 / 轻影），提纲与正文有明确空间隔离。以上不得牺牲编辑、批注、保存与主行动。
- **作者文案与帮助（22 文档 §12，`docs/design/story-canvas-copy-and-help.md`）：按钮使用「加快节奏 / 放慢节奏 / 重写这一场 / 按原设定重写 / 把草稿收进正文 / 放弃这份 AI 草稿」等直白动作；修改规则集中在一个 `HelpHint`？号，说明与 `backend/services/story_graph/prompts.py` 同义，不写未经验证的保存承诺。帮助组件支持悬浮、原生 focusin、点击、点外与 Esc，Esc 入全局栈并回焦；`StoryNodeDetail` 的 Esc 必须检查 `defaultPrevented`，避免一次按键同时关 tooltip 与当前场。
- 顶栏收敛：常驻 故事画布 / 阅读 / 章节 + 稿纸；检查 / 分镜参考 / 快照 / 用量 / 导出在「更多」菜单；`needs_recheck` 时「本章需检查」胶囊直接运行检查。
- 新建作品：案头只有「新建作品」一个主行动，统一进入 `/story-create`；作者在创建页选择短篇 / 长篇并留下念头，建书 + 第一章 + 图后进入画布。案头与空状态不得再各自维护建书 API 编排。
- 建议（`StoryProposalList.vue`）：默认只显示标题 / 事件 / 变化，「为什么接得上 / 差别」按需展开；「改一句」可改标题 / 事件 / 变化，改过事件或变化后 AI 说明标为可能过时。
- `composables/`：`useStoryGraph`（加载/结构事务/视野/切现场守卫）、`useStoryTextCandidate`（候选/对账/采纳/手编防抖）、`useStoryProposals`（建议/展开/选定）、`useStoryHandwriting`（亲笔落稿防抖 + 冲突重试）。
- `containers/StoryCanvasView.vue`：作品层画布 / 场景层 / 正文详情 Dock / 阅读全稿 / 分镜参考 / 章节目录 / 快照 / 用量 / 导出；`StoryCreateView.vue` 新建故事。
- Chapter 级写入 Epoch（前端）：图 apply / 亲笔落稿成功后**先同步库内正文再递增**该章 Epoch，并把同步到的正文记为 `lastExternalWrite`；稿纸旧失败保存重试带 `base_content_hash`（`chapter-editor/contentHash.ts` sha256，服务端 CAS 为最终闸），409 时清失败态、刷新正文并说明；稿纸本地草稿恢复按 `isStaleLocalDraft`（草稿 ≠ 上次外部写入）切到「发现一份旧版本的本地草稿」口径，默认动作「保留画布版本」。稿纸的草稿恢复 watch 是 `immediate`（从画布回到稿纸时 store 里章已选中，非 immediate 不会触发）。
- 切章：`watch(chapterIdFromRoute)` 直接 `state.load`（深链/手改 hash 切到同书另一章必须重载现场；此前只改 store 选中章，画布停在旧章并被 `state.chapterId` 守卫弹回旧章）。
- 重排：正文详情「结构与正文」给「移到前一场之前 / 移到后一场之后」（`reorder_node`，带整章哈希；正文随图序移动、先建快照、后面的场标需复核）。键盘：方向键 Left/Right 沿路径移动焦点与当前场，Enter 打开，Esc 关闭并回到原卡。
- 上屏作者语言：建议 / 已确认 / 待写 / 正在写这一场 / 候选，尚未收下 / 已写 / 需复核 / 亲笔草稿；英文 stage 不上屏。
- 错误统一出口（2026-11-28）：`describeGraphError(e, fallback, lane)` 与候选失败块 `describeCandidateError` 都走 `shared/utils/errorText.ts` 的 `describeErrorText`——服务端已是作者语言的 message 原样；带异常类名 / `Error code:` / `request_id` 的技术原文过 `formatGenerationError(raw, { lane })`：402 余额不足 →「模型服务账户余额不足，请充值或更换可用的分析/写作模型后重试；当前故事内容没有改变」（先于 429），401 → 点名模型配置。lane：想下一步 / 展开 / 对账 = analysis，写这一场 / 修订 = creative。

## 验证

- 后端：`services/story_graph/test_scene_blocks.py`、`test_structure.py`、`test_graph_service.py`、`test_graph_context.py`（可见性边界 + 同源预览）、`test_candidates.py`、`test_proposals.py`、`routes/test_story_graph.py`（全链 / 守卫 / 导入 / 按幂等键取消 / 一书一权威闸 / 章保存 CAS）、`services/book_archive/test_book_archive.py`（五表原 ID 往返）、`services/adaptive/components/test_post_process.py`（软约束为 list/dict 时审阅不崩）。
- 前端：`features/story-graph/__tests__/`（graph / layout / sceneBlocks / writeEpoch / legacy / check / composables（含在飞取消）/ storyGraph.api / canvasEntry / workspaceDensity（中央聚焦）/ storyBeatRail（紧凑步骤与 Teleport）/ annotations（批注唯一命中与未定位））、`chapter-editor/__tests__/contentHash.test.ts`（哈希与后端同口径 + 过期草稿判定）。
- 实机：`data/acceptance/story-canvas-2026-11-27/`——`run.cjs` 主旅程 38 项、`run-round2.cjs` 第二轮 PHASE 1 57 项 + PHASE 2（真实重启后 interrupted）4 项、`run-visual.cjs` 视觉矩阵 8 项 × DSF 1/1.5/2；信息密度续修 `data/acceptance/story-canvas-density-2026-11-28/` 48 项；中央聚焦 `data/acceptance/story-canvas-focus-ux-2026-11-28/` `run.cjs` 49 项。
