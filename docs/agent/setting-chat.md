# 对话式设定工坊（Setting Chat）领域档案

> 编辑本领域代码前必读。设计稿：`docs/next-phase/15-conversational-settings-studio.md`（施工叙事与审查修复见 `docs/incidents/setting-chat.md`）。
> 一句话契约：作者与 AI 交流 → **严格结构化变更提案**（strict JSON envelope）→ 确定性静态校验 → before/after 与世界状态预览 → 作者逐项/整批采纳 → **单事务写入** → 刷新生成消费链。手编兜底与现有 API 全部保留。

## 1. 定位与不可逾越的红线

- **AI 永远只产提案，绝不自动落库**：任何写库动作必须由作者显式采纳（apply）触发；未采纳提案只存在于 `setting_conversations` 表，不写任何业务表。
- **不写 legacy 旧表**：`characters`/`character_relationships`/`assets`/`map_locations` 是无世界数据时的只读回退层（world_bridge 兜底），本特性对其零写操作，快照仅作只读参考。
- **不做正文写作**：不改 NLE-ADF 3.0 写作台任何行为；**正文不进 prompt、不进 revision 哈希**——style 域会加载章节纯文本，但仅供样本 intake 定位校验（chapter_id+start+length 越界判定），不作对话上下文。
- **地图图片/手绘不做**：`world_map_layers`/`world_map_strokes` 的视觉内容仍走活舆图画布；对话只能结构化编辑地点坐标/geometry 等元数据。
- **样本管理动作手编**：`author_samples` 的 patch/delete/recall/from-chapters/from-golden 不进对话协议；对话只允许 `style_sample.intake`，且**只收作者原文**（两种来源见 §5），AI 生成/改写文本混入样本库=fatal（采纳线不变量：AI 文本永不成为「这像我」的标尺）。
- **append-only**：`world_event` 修订=append 新事件 + `supersedes` 指向旧事件，绝无 UPDATE/DELETE 已有事件。
- **私有与文风红线继承**：`visibility=private` 双轨纪律与 world_bridge 一致（私内容不进公开 prompt 通道，diff 预览只显示名字级变化）；style_card locked_keys 逐键校验、章级整卡覆盖语义、负面清单四源/写作规矩注册表等契约见 `docs/agent/style.md`，本域只是受控写入口，不改任何文风消费契约。
- **测试零真实调用**：所有测试 LLM 一律 mock（见 §9 与 incidents——曾有一次真实调用事故，已修，勿回退）。

## 2. 会话与提案（数据模型）

新表 `setting_conversations`（`backend/models/setting_chat.py`，书籍级）：

- `book_id`（书隔离，跨书引用 fatal）/ `domain`（world/outline/style）/ `title` / `messages`（JSONB 对话消息数组）/ `proposal`（JSONB 当前活跃提案：envelope 原文 + 规范化 operations + 逐项 id + 预览缓存）/ `base_revision`（字符串内容哈希）/ `status`。
- 消息类型：`role ∈ {author, assistant, system}`；assistant 消息携带 `proposal_id`；system 消息是审计台账（校验摘要/采纳决定/apply 结果与新 base_revision）。
- 状态机：`draft → proposed →（全选）applied /（部分选中成功）partially_applied；proposed/partially_applied → superseded（作者继续对话出新提案）/ rejected（整批拒绝）；apply 失败 → failed（事务已全滚、数据零变化，可 revalidate 复活）`。reject 只允许在 proposed/partially_applied/failed 态（applied 上拒绝=撒谎、rejected 重复拒绝，一律 422）。reject 审计文案：proposed/failed 上=「提案已整批拒绝（未写任何业务数据）」；**partially_applied 上=「剩余提案已拒绝；此前已采纳内容保持不变」**（已生效内容不能被「整批拒绝」文案否认——审计口径红线）。
- **备份注册**（红线）：`setting_conversations` 已进 `services/book_archive/tables.py` 注册表（直接 book_id 圈行），备份→删除→还原完整往返；SQLite 表数断言 36→37。

## 3. 协议（严格 JSON）

- LLM envelope：`{reply, operations[], questions[]}`；operation=`{action, target, key?, ref?, data, summary}`。
- **Pydantic 全层 `extra="forbid"`**；`action` 严格枚举 `create|update|delete|append|supersede|merge|intake`；单批 operations ≤ 25，超出整批拒绝（不截断）。
- JSON Schema 注入 system prompt，`json_object` 输出模式；解析/校验失败允许**一次**纠正重试（校验错误回喂），二次失败降级为错误消息，**任何失败路径不写库**。
- 引用 `ref` 三形态：UUID / 名字或别名 / `{"ref_key": …}` 指向本批 `key`（批内唯一）；歧义命中多行 → `ambiguous_ref` fatal，悬空/跨书 fatal。
- LLM 走 `llm.reasoning` 槽 + `reasoning_config=REASONING_DISABLED`（传空 dict 无效——AGENTS 红线），经 `reasoning_adapter` 厂商适配；`/messages` 是唯一调 LLM 的端点。

## 4. 15 target × action 矩阵（封闭枚举，以 protocol.py 的 VALID_TARGETS 为准）

target：`world_entity / world_location / relation / world_event / canon_node / plot_ledger / expectation / worldview / chapter_outline / style_card / texture_contracts / style_sample / book_meta / map_scale / cliche_exemptions`（15 类；非法组合校验层直接拒绝）。

| target | 允许的动作 | 关键约束 |
|--------|-----------|----------|
| world_entity | create/update/delete | 逐域字段白名单；删除被关系/canon 引用=warning，被活跃伏笔引用=fatal |
| world_location | create/update/delete | 字段白名单=name/kind/parent/coord_x/coord_y/geometry/intro/tags（模型无 props/field_layers 列，勿加）；parent 链成环 fatal；kind 限 point/region/route；删非空须先迁移子级 |
| relation | create/update/delete | 两端同一实体 fatal |
| world_event | append / supersede | update/delete 是红线；event_type 限 11 种；supersede 目标必须是事件且非自己；**coronation 是角色事件**（加冕者=角色，与 battle 同走 participant_ids/character 通道），只有势力类事件（war_declare 等）才落 faction 参与者 |
| canon_node | create/update/delete | visibility_disclosure=**warning**（显式 visibility 字段+醒目警示+作者知情采纳——有意产品决定，勿沿用旧稿 fatal 口径）：private 改 public 出「请确认不泄露秘密/不构成泄密」警示，作者知情后可采纳 |
| plot_ledger | create/update/delete | 只承载伏笔 entry_type=foreshadow |
| expectation | create/update/delete | 落点 `books.reader_mirror.expectations`；apply 时**同事务直接读写**该 JSON 列（不经任何内部自带 commit 的服务路径——单事务纪律），落点与 ReaderMirrorService 现役权威一致 |
| worldview | merge（键级） | `books.worldview_settings` |
| chapter_outline | update（仅已存在章） | outline_text+spine 同步改写；新建/删除/拆章走手编 |
| style_card | update | locked_keys 逐键校验（命中=fatal「字段已锁定」）；章级=整卡覆盖语义（对齐 `get_effective_card`） |
| texture_contracts | update | `books.texture_contracts`；缺键=系统默认零变化 |
| style_sample | intake（仅此） | 只收作者原文，两种来源见 §5 |
| book_meta | update | 仅 `genre`/`core_motifs_taboos` 两字段；**title 禁改**（白名单外 fatal） |
| map_scale | update / merge（键级） | `books.map_scale`；merge 按 label 去重、**merge 后 refs 总数上限 5（超出 fatal）**；detour_factor ∈ [1,10]；refs 元素须含 ax/ay/bx/by+days_foot 正数+label |
| cliche_exemptions | update / merge | pattern 必须匹配既有 SystemCliche 库（防编造）；merge 只增不删、去重 |

不在范围：正文、地图底图/笔画内容、memory_chunks、generation_runs、短篇 runs、world_intents 等内部层（只读快照可参考）；BulkImport 与样本管理动作保持专门工具/手编。

## 5. 样本 intake 的两种作者原文来源（服务端硬闸）

1. `data.content` 必须是**当次作者消息的逐字子串**（服务端对当次 author_message 做去空白前硬校验；AI 改写/自创即 fatal）。
2. 既有章节文本定位 `chapter_id + start + length`（越界/跨段截断校验）。

其余任何自由文本 fatal。可复用现有智能切片设施（`services/style/sample_intake.py` 同语义）。

## 6. 校验 / 预览 / base_revision（乐观并发）

- **validator 是纯函数**（`validator.py`，输入=规范化提案+数据库只读快照）；**preview 与 apply 共用同一实现——禁止平行实现**（红线）。校验结果逐操作给出 issues（fatal/warning），fatal 项 UI 禁选，其余干净项不受牵连可单独采纳。
- 关系预览等 before/after 推演只基于**模拟执行后**的状态（apply 模拟器内存执行 + `compute_world_state_from_events` 服务端权威纯函数折叠），模拟器不写库；注意预览判据必须按 apply 后状态算（初审曾出「关系预览误报」——见 incidents）。
- **base_revision = 内容哈希**：对提案涉及的书籍结构化数据做 canonical JSON（键排序/去空白）取 SHA-256；不新增 books 计数器列、手编路径零侵入。apply 前锁内重算，不一致 → 409 `stale_proposal`；revalidate 重算哈希+重跑校验+刷新预览后可继续采纳。

## 7. 端点（8 个，`backend/routes/setting_chat.py`，main.py 注册）

```text
GET    /api/books/{book_id}/setting-chat/conversations        # 列会话（?domain= 过滤，裸数组）
POST   /api/books/{book_id}/setting-chat/conversations        # 建会话（domain 必填）
GET    /api/setting-chat/conversations/{id}                   # 详情（messages+proposal）
DELETE /api/setting-chat/conversations/{id}                   # 删会话（业务表零感知）
POST   /api/setting-chat/conversations/{id}/messages          # 唯一调 LLM：发言→envelope→校验→落提案
POST   /api/setting-chat/conversations/{id}/revalidate        # 纯代码：重跑校验+刷新 base_revision/预览
POST   /api/setting-chat/conversations/{id}/apply             # 纯代码：采纳（operation_ids 可省=全选；base_revision 必填）
POST   /api/setting-chat/conversations/{id}/reject            # 整批拒绝（未采纳不写业务表）
GET    /api/setting-chat/conversations/{id}/preview           # 只读：diff+世界状态推演预览
```

错误统一 `{code, message}`。apply 响应 `{conversation, applied:[{op_id,target,id?}], revision}`。

**一书一权威闸（2026-11-28，契约 `docs/agent/story-graph.md`）**：这本书已启用故事画布时，大纲域不能再绕路写旧结构——`POST conversations (domain=outline)` 与大纲域会话的 `apply` 一律 409 `legacy_structure_locked`（世界域/文风域不受影响）。前端大纲板在只读态**不挂载** `SettingChatContainer`（这是「三页始终挂载」规则的唯一例外：该书的大纲已是只读历史，没有可共创的结构）。

## 8. apply 单事务（applier.py）

1. 锁内全量重校验（preview 同源）+ 内容哈希比对。
2. 依赖拓扑排序：ref_key 提供者先于引用者、create 先于同对象 update/delete、子地点删除序、merge 幂等放最后；环=fatal（422，不进事务不标 failed）。
3. **单事务**：全部选中操作 + 部分采纳时「剩余提案」重建 + 审计 system 消息，**一次 commit**；任一步异常全量回滚（含审计）→ failed。⚠ 审计消息必须与操作同一事务（初审曾出「audit 双事务」——审计落库与会话状态分两次 commit，中途失败会留半账，已修，勿回退）。
4. 仓储选择纪律：只用 flush 型路径（直接 ORM/db.add），**禁止混入内部自带 commit 的仓储方法**——混入即破单事务。
5. location/ledger 删除时同事务连带清理挂接的 canon overlay（ref_type+ref_id），防悬空。
6. 提交后按域广播既有事件（`velluma:world-refresh` 等）。

首版不做提案级自动 undo（理由与半自动撤销路径见设计稿 §7.3）；手编 undo 与备份/还原兜底不受影响。

## 9. 服务结构与测试

```text
backend/services/setting_chat/
├── schemas.py          # Pydantic extra=forbid 全层
├── protocol.py         # JSON Schema 进 prompt + 解析 + 一次纠正重试；_default_llm_caller 是唯一真实调用路径（测试必须替换/mock，红线）
├── context_snapshot.py # 受限结构化快照（不注正文；private 只出「存在+名字+private 标记」）
├── validator.py         # 确定性静态校验 + ref 解析（resolver 已并入本文件：UUID/名字别名/ref_key→行+歧义/悬空检测）
├── differ.py / applier.py / service.py
└── test_protocol / test_validator / test_applier / test_service（后端 106 项：14/68/13/11，LLM 全 mock）
```

- 观测：trace 落 `logs/trace_setting_chat_{conversation_id}.jsonl`；不挂 GenerationRun（chapter scoped）。
- 前端 `features/setting-chat/`（containers+presentation 分层，`services/api/domain/settingChat.api.ts` 通信）：`useSettingChat` 状态机 + `engine/settingChatEngine.ts` 纯函数（选择集依赖联动/diff 渲染模型/消息规范化）。**发送失败可重试、预览随重试恢复**——前端状态机不得让一次失败清掉未采纳提案（初审曾出，已修）。
- 前端入口（2026-11-22 世界页融合修订）：大纲/文风仍默认全页 AI 共创（`mode="page"`），传统视图为辅助视图；**世界页改为单一融合工作台**——活舆图与时间轴常驻主画布，AI 共创以 `mode="dock"` 常驻右侧副驾，用户不再进入/返回两个页面。红线：
  - 默认模式 `DEFAULT_SETTINGS_WORKSPACE_MODE='chat'`（`engine/workspaceMode.ts`）——**用户拍板勿改回 manual**；世界页自 2026-11-23 视觉重构起默认收起 dock（新设计经用户确认），展开/收起均不持久化、不销毁会话。
  - 三页对 `SettingChatContainer` 一律**始终挂载 + `v-show`**（`close` 只隐藏不销毁、不重跑 init、不丢 composer 未发送草稿）；`:key=bookId` 仅切书重建。返回主工作台不重复 init、不丢草稿；世界页 `world-body`/时间轴不得再随 `settingChatOpen` 隐藏。
  - `mode` 三渲染面 `modal|page|dock` 共用同一 `SettingChatWorkspace` 与 `useSettingChat`（**禁止两套交互逻辑**）；modal 保持 ModalShell 原行为向后兼容，非法值回落 modal。dock 只改宿主布局，当前对象 `contextLabel/contextPrompt` 一键只填输入，不自动发送。
  - **dock 壳（2026-11-23 对稿 v2「AI 抽屉」）**：会话入口是 `RecentConversations variant="menu"`——同一组件换壳（同一组 new/select 事件），Workspace 在 dock 面不再渲染索引带；宿主头部承载灵珠 / 标题 / 会话菜单 / 收起，其下「当前上下文」芯片（`contextIcon` 按对象类型选图标）+ 一键带入；`AuthorComposer variant="dock"` 与 full 壳共用同一段发送判定 / IME 守卫 / 草稿持有，仅 placeholder 去掉按键括注（`dockComposerPlaceholder`，按键提示改由输入区脚注承载）；触发钮与列表显示名走纯函数 `sessionMenuLabel` / `conversationDisplayName`（归一化层的占位标题「未命名会话」视同无标题，显示「会话 N」）。
  - 空会话起步 chips 分域各 3 条，**点击只填输入不发送、不调 LLM**。2026-11-23（世界页整页方案，用户拍板）：空会话标题改一句问话——引擎 `emptyQuestion(domain)`（世界「想在世界里改点什么？」/ 大纲 / 文风各自点名对象），由 Workspace 以 `emptyTitle` 传给 `ConversationTimeline`，旧名「商定处」已退役；**dock 面**里起步提示做成卡片（`starterLabels(domain)` 小标与 `STARTER_HINTS` 同序同长 + 图标 + 示例句，`.scw-starter-card`，悬停上浮），page/modal 仍是轻胶囊。对拍 `workspaceMode.test.ts`。
  - **Outline/Style 保存失败防线**：`applied` 刷新前先 flushSave 冲掉未保存手编，保存失败则**中止刷新**并提示（selectBook/loadAll 会用服务端数据覆盖本地，强刷=静默丢手编）；从辅助视图切回主工作台同样先 flushSave，失败不切。
  - 三入口均可触达全部书籍级 target（按域归属路由，不因入口限制 target 集合）。关闭只隐藏 UI，会话与未采纳提案按表持久化可续。应用后刷新：World `load()`+broadcast+canon；Outline 冲账后刷新 chapters+storyline 并同步编辑中 draft；Style 冲账后 `loadAll()`+采纳池+章级卡重放。
- **宿主实时预览（2026-11-24 世界垂直切片）**：`SettingChatContainer` 新增 `preview-change {proposal,selectedIds}`，由 `previewProposal`（仅 `hasActiveProposal` 的 proposed/partially_applied/failed）`+ selectedIds` 深 watch 统一覆盖 init/切换/send/retry/revalidate/apply/reject/勾选；applied/rejected/superseded 清空。关闭与卸载显式发空载荷；宿主可调暴露的 `republishPreview()` 强制重发当前有效提案（副驾 `v-show` 重显、手编预演结束）。世界页把手编/AI 归一为 ChangeSet 空间预演，但 AI 采纳仍只能走本档案原 apply 路径，预演本身不落库。对拍 `previewOutput.test.ts`。
- 测试指南与勿删清单见 `docs/testing-guide.md`；施工事故（含一次真实 LLM 调用事故与初审修复）见 `docs/incidents/setting-chat.md`。
