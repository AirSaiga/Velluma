# 对话式设定工坊（Conversational Settings Studio）设计稿 15

> 状态：**施工与独立审查完成，最终全量验收通过（2026-11-21）**（契约唯一权威已迁 `docs/agent/setting-chat.md`，施工/审查叙事 `docs/incidents/setting-chat.md`；真实模型提案质量与真实 Electron 体验仍未验收，另走人工试用）。承接 07 议程的工程备选方向。
> 目标一句话：把书籍世界/设定/演变/大纲/文风相关页面全部升级为「**作者与 AI 交流 → 严格结构化变更提案 → 确定性静态校验 → 实时 before/after 与世界状态预览 → 作者逐项/整批采纳 → 单事务写入 → 刷新生成消费链**」的共创闭环；保留全部手编兜底与现有 API 兼容。

---

## 0. 非目标（首版明确不做）

1. **不做自动落库**：AI 永远只产出提案（proposal），任何写库动作必须由作者显式采纳触发。AI 输出未经校验/未经作者确认直接写库属于最高级红线违规。
2. **不做对话内生成地图图片/手绘**：地图底图与手绘笔画（`world_map_layers`/`world_map_strokes`）仍是专门视觉工具（活舆图画布），不伪装成对话可生成图片；对话只能结构化编辑地点坐标与 geometry 等元数据。
3. **不做 AI 自创文风样本**：`style_sample.intake` 只收作者原文（可复用现有智能切片设施），禁止把 AI 生成文本混入作者样本库（采纳线不变量：AI 文本永不成为「这像我」的标尺）。
4. **不做修订历史改写**：`world_event` 修订走 append/supersede（事件溯源 append-only 红线），绝不 PUT/DELETE 已有事件。
5. **不做自动 undo**：首版不提供提案级自动回滚——理由见 §9.3；既有手编路径（事件撤销、候选 undo-accept 等）不受影响。
6. **不做正文写作**：不改 NLE-ADF 3.0 写作台任何行为；本特性只消费/维护静态设定与文风数据。
7. **不用真实付费模型做测试**：全部测试走 mock/纯函数，真实模型效果另走人工试用验收（同 14 号稿纪律：mock 测试不得冒充真实模型效果验收）。
8. **不做多书并发会话聚合**：setting_conversations 是书籍级，不做跨书批量操作；跨书引用一律校验拒绝。
9. **不写 legacy 旧表**：`characters`/`character_relationships`/`assets`/`map_locations` 是无世界数据时的**只读回退**层（world_bridge 兜底语义），本特性绝不对其产生任何写操作；快照中也仅作参考只读。
10. **样本管理动作保持手编**：`author_samples` 的 patch/delete/recall/from-chapters/from-golden 属样本库管理动作，不进对话协议；对话只允许 `style_sample.intake`（§3.3 两种作者原文来源）。
11. **BulkImport 不收编**：批量导入（BulkImport）保持专门批量工具，不伪装成对话入口；本特性操作数上限 25，不是批量管道。

---

## 1. 现状问题与范围矩阵

### 1.1 现状问题

| # | 问题 | 具体表现 |
|---|------|----------|
| P1 | 设定修改是纯表单劳作 | 世界页/大纲板/文风页全部 CRUD 靠作者逐字段手填；长篇设定量上来后「补一个角色关系+挪两场+改一条伏笔」要开五六个抽屉 |
| P2 | AI 能力与设定编辑割裂 | 现有 AI 触点（速记 parse-event、候选回流、spine-suggest）各自孤立、只覆盖单点，没有一个「跟 AI 商量着把设定改顺」的统一入口 |
| P3 | 生成消费链滞后 | 设定改完不自动反映到下一章生成上下文以外的页面；worldview/style/outline 各页数据互不联动刷新 |
| P4 | 大批量修改无事务 | 作者一次改十条数据要十次请求十次失败面，中途失败留下半拉子状态 |
| P5 | 无 before/after 预览 | 「把某角色年龄改成 14 且同步三处提及」这类复合变更，改前看不到全貌影响 |

### 1.2 范围矩阵（逐页面 / 数据域）

| 页面 | 数据域（表/列） | 现有编辑入口 | 本期升级 | target 枚举 |
|------|----------------|--------------|----------|-------------|
| 世界页（活舆图） | `world_entities` | 详情抽屉表单 | ✅ 对话共创 | `world_entity` |
| 世界页 | `world_locations`（name/kind/parent_id 树/coord_x/coord_y/geometry/intro/tags） | 抽屉+地图 | ✅（坐标与 geometry 等元数据结构化编辑；画布视觉仍走原工具；scene_scope_ids 是派生场景作用域，非可编辑列） | `world_location` |
| 世界页 | `world_relations` | 地图手势 | ✅ | `relation` |
| 世界页 | `world_events`（append-only 事实源） | 事件表单/速记 | ✅ 仅 append/supersede | `world_event` |
| 世界页·真相 | `canon_nodes` | 真相账本抽屉 | ✅ | `canon_node` |
| 世界页·伏笔线 | `plot_ledgers`（伏笔账本，entry_type=foreshadow） | 伏笔面板 | ✅ | `plot_ledger` |
| 世界页·期待 | `books.reader_mirror`（expectations 账本，ReaderMirrorService 唯一现役权威） | 伏笔面板/reader-mirror | ✅（expectation 操作映射 reader_mirror.expectations，与 ReaderMirrorService 同一写路径） | `expectation` |
| 世界页·世界观 | `books.worldview_settings`（JSON） | 世界观账本 | ✅ merge 语义 | `worldview` |
| 大纲板（outline） | `chapters.outline_text` + `chapters.spine` | 大纲表格 | ✅ update（outline+spine 同步语义） | `chapter_outline` |
| 大纲板·故事线 | storyline 为 `engine/storyline.ts` 纯函数折叠视图 | 只读 | ✅ 数据落 chapters，视图随 apply 后刷新 | —（消费方） |
| 文风页 | `style_cards`（书级文风卡，locked_keys/章级整卡语义） | 文风表单 | ✅ update（尊重 locked_keys） | `style_card` |
| 文风页 | `style_cards`（章级特例 = `chapter_id` 非空的行，整卡覆盖语义，统一入口 `get_effective_card`） | 章级卡表单 | ✅ update（整卡覆盖语义） | `style_card`（data.chapter_id 非空） |
| 文风页 | `books.texture_contracts`（写作规矩覆盖） | 规矩表单 | ✅ update | `texture_contracts` |
| 文风页·样本库 | `author_samples`（仅作者原文）+ 样本收件箱 | 样本库/intake | ✅ 仅 intake（可复用智能切片）；patch/delete/recall/from-chapters/from-golden 等管理动作保持手编 | `style_sample` |
| 书籍元数据 | `books.genre` / `books.core_motifs_taboos` | 书架/书籍表单 | ✅ update（仅此二字段；title 不在对话可改范围） | `book_meta` |
| 世界页·比例尺 | `books.map_scale`（CRS.Simple 坐标→现实距离换算锚，docs/reports/map-scale-spatial.md） | 比例尺标定工具 | ✅ merge/update（refs/detour_factor/modes 结构化编辑） | `map_scale` |
| 文风页·陈词豁免 | `books.style_cliche_exemptions`（本书豁免的 SystemCliche pattern 列表） | 文风表单 | ✅ update/merge | `cliche_exemptions` |
| 不在范围 | 正文、地图底图图片、手绘笔画内容、memory_chunks、generation_runs、短篇 runs、world_intents/depictions/digest 等内部层 | — | ❌ 只读快照可参考，不可操作 | — |
| 不在范围（只读回退） | legacy `characters`/`character_relationships`/`assets`/`map_locations` | — | ❌ **本特性绝不写**，快照只读参考（world_bridge 兜底层） | — |
| 不在范围（专门工具） | BulkImport 批量导入；author_samples 管理动作（patch/delete/recall/from-chapters/from-golden） | — | ❌ 保持手编/专门工具 | — |

---

## 2. 用户旅程

### 2.1 主旅程：世界域补一场历史

1. 作者在世界页点头部「AI 共创」按钮（默认 domain=world），右侧弹出大尺寸 Dock。
2. 作者输入：「给铁匠铺加一个学徒小满，14 岁，三年前从南村来；她其实是南村惨案的目击者，这件事只有她自己知道。」
3. AI 返回 envelope：`reply`（人话总结）+ `operations`（3 条：create world_entity 小满；append world_event「三年前小满迁居」；create canon_node「小满目击惨案」visibility=private）+ `questions`（可选：需要给她定分组吗？）。
4. 界面实时渲染提案卡：每条操作一个 diff 面板（字段级 before/after）+ 世界状态影响预览（推演快照：谁在哪/关系图变化/时间轴新增点）。
5. 作者逐项勾选（默认全选），点「采纳」→ 单事务写入，进度与结果显示在时间线；采纳结果作为 system 消息留在对话里审计。
6. 世界页 load/broadcast（`velluma:world-refresh`），生成消费链（settings_bundle→world_bridge）下次心跳即吃到新数据。

### 2.2 分歧旅程：歧义引用

作者说「把老陈的年龄改成 50」，书里有两个「老陈」（本名+别名命中两个实体）。AI 若引用歧义，校验器对该操作返回 `ambiguous_ref`（fatal），该项在 UI 禁选、其余干净项不受牵连；`reply` 中 AI 或系统须向作者澄清。作者可补充「铁匠铺那个老陈」，AI 用 `key` 前缀锁定本批新建对象后再引用。

### 2.3 大纲旅程

作者在大纲板点「AI 共创」（默认 domain=outline）：「把第 3 章的打算重排一下：前半的关键情节提前，给小满留一条复线」。提案 = 1 条 `chapter_outline.update`（第 3 章 `outline_text`+`spine` 同步改写，spine 意图源标注），预览含故事线 storyline 影子重排。采纳后刷新 chapters/storyline。注意：`chapter_outline` 只支持对**已存在章**的 update，不支持新建/删除/拆章（拆章走手编大纲表）。

### 2.4 文风旅程

作者在文风页（默认 domain=style）：「把正面画像里『多用具体名词』改成『每段至少两个可触摸的细节』，并在负面清单里加一条『不许用＂仿佛＂开头的比喻』。再把我刚写的第 5 章开头收进样本库」。提案 = 1 条 `style_card.update`（改 positive_profile 允许字段 + negative_list；若命中 locked_keys 字段则该项被标错「该字段已锁定」）+ 1 条 `style_sample.intake`（作者原文来源：消息逐字子串或既有章节文本定位，§3.3）。

---

## 3. 协议设计

### 3.1 LLM envelope

```json
{
  "reply": "（给作者看的人话总结，1-4 句）",
  "operations": [
    {
      "action": "create",
      "target": "world_entity",
      "key": "xm",                      // 可选：本批内部引用键（后跟操作可用 {"ref_key": "xm"} 引用）
      "data": { "name": "小满", "entity_type": "character", "props": {"age": 14}, "visibility": "private" },
      "summary": "新建角色·小满"
    },
    {
      "action": "append",
      "target": "world_event",
      "data": { "event_type": "move", "time": {"year": 2021}, "participants": [{"ref_key": "xm"}], "to_location_ref": "南村→铁匠铺", "description": "三年前迁居" },
      "summary": "追加历史事件·迁居"
    },
    {
      "action": "update",
      "target": "canon_node",
      "ref": "小满目击惨案",             // 引用：UUID / 名字或别名 / 本批 key
      "data": { "canon_text": "……" },
      "summary": "补全真相里文"
    }
  ],
  "questions": ["需要给小满定分组吗？默认未分组。"]
}
```

### 3.2 结构约束（服务端硬闸）

- **Pydantic 模型全部 `model_config = ConfigDict(extra="forbid")`**：envelope、operation、各域 data 一层不落。
- `action` 严格枚举：`create | update | delete | append | supersede | merge | intake`；`target` 严格枚举：§1.2 表列出的 target 值。**target×action 合法组合也是封闭枚举**（见 §3.3 矩阵），非法组合在校验层直接拒绝。
- 单次 `operations ≤ 25`，超出整体拒绝（不截断——截断会造成作者误读）。
- 每个域 `data` 是**逐域字段白名单**（如 `world_entity` 只许 name/entity_type/aliases/props/group_name/visibility/...；`style_card` 只许白名单键且逐键过 locked_keys 检查）；白名单之外的字段名出现即拒。
- 引用 `ref` 三形态：UUID / 名字或别名 / `{"ref_key": "…"}` 指向本批 key；`key` 在批内唯一。
- **JSON Schema 进 prompt**：把 3.1 的 schema 文本注入 system prompt；LLM 调用要求 `json_object` 输出模式；解析失败或 Pydantic 校验失败时**允许一次**「纠正重试」（把校验错误回喂给 LLM 修一版）；二次仍失败则回复降级错误消息。**任何失败路径都不写库**。
- LLM 输出**只是提案**：服务端收到后先跑确定性校验器（§6），校验结果与提案一起存入 setting_conversations，状态机见 §5.2。

### 3.3 target × action 矩阵

| target | create | update | delete | append | supersede | merge | intake |
|--------|--------|--------|--------|--------|-----------|-------|--------|
| world_entity | ✅ | ✅ | ✅ | — | — | — | — |
| world_location | ✅ | ✅（name/kind/parent/coord_x/coord_y/geometry/intro/tags 等） | ✅ | — | — | — | — |
| relation | ✅ | ✅ | ✅ | — | — | — | — |
| world_event | — | ❌（红线） | ❌（红线） | ✅ | ✅（修订=新事件 supersede 旧事件） | — | — |
| canon_node | ✅ | ✅ | ✅ | — | — | — | — |
| plot_ledger | ✅ | ✅ | ✅ | — | — | — | — |
| expectation | ✅ | ✅ | ✅ | — | — | — | — |
（expectation 的落点= `books.reader_mirror.expectations`，读写都经 ReaderMirrorService，与现役唯一权威一致；`plot_ledgers` 只承载伏笔 entry_type=foreshadow，勿混写。）
| worldview | — | — | — | — | — | ✅（键级 merge） | — |
| chapter_outline | — | ✅（仅已存在章的 outline_text+spine 同步；新建/删除/拆章走手编） | ❌ | — | — | — | — |
| style_card | — | ✅（locked_keys 逐键校验；章级=整卡覆盖语义） | ❌ | — | — | — | — |
| texture_contracts | — | ✅ | — | — | — | — | — |
| style_sample | — | — | — | — | — | — | ✅（仅作者原文，两种来源：A) `data.content` 必须是**当前作者消息的逐字子串**（服务端硬校验当次 author_message，禁止 AI 自创）；B) 既有章节文本定位 `chapter_id+start+length`。两者都不接受 AI 自由文本） |
| book_meta | — | ✅（仅 `genre`/`core_motifs_taboos` 两字段，映射 `books.genre`/`books.core_motifs_taboos` 列；**title 禁改**——白名单外字段一律 fatal） | — | — | — | — | — |
| map_scale | — | ✅（整体改写，映射 `books.map_scale`） | — | — | — | ✅（键级 merge：refs 追加/替换、detour_factor、modes） | — |
| cliche_exemptions | — | ✅（整体替换 pattern 列表，映射 `books.style_cliche_exemptions`） | — | — | — | ✅（列表并集 merge，只增不删；删条目走手编或 update） | — |

---

## 4. 数据模型与端点

### 4.1 新表：`setting_conversations`（书籍级）

进 `backend/models/world.py` 或独立 `backend/models/setting_chat.py`（建议独立子模块，`__init__.py` re-export；同 flush 父子关系按 AGENTS 纪律补 relationship 依赖边）：

| 列 | 类型 | 说明 |
|----|------|------|
| id | UUID PK | |
| book_id | UUID FK books | 书籍级隔离 |
| domain | String 枚举 | world / outline / style |
| title | String | 会话标题（首条消息摘要） |
| messages | JSONB | 对话消息数组（见 §5.2 消息类型），含 AI 提案、校验结果、采纳决定与结果 |
| proposal | JSONB | 当前活跃提案（envelope 原文 + 解析后的规范化 operations + 逐项 id） |
| base_revision | String | 提案生成时的数据内容哈希（canonical JSON SHA-256，见 §4.2） |
| status | String 枚举 | draft / proposed / partially_applied / applied / rejected / superseded / failed |
| created_at / updated_at | DateTime | |

- **必须进 `services/book_archive/tables.py` 注册表**（直接 book_id 圈行谓词），否则备份静默漏表（AGENTS 红线）。
- `database.py` MIGRATIONS 无需加列（新表建表由 init_db 负责），SQLite 路径 `db_sqlite/schema.py` 同步建表。

### 4.2 数据基线（乐观并发：内容哈希）

- **base_revision 是字符串内容哈希**：对提案涉及的书籍相关结构化数据做 canonical JSON（键排序、去空白、稳定类型序列化）后取 SHA-256。快照来源覆盖各 target 域的现有行/列（world 各表、canon_nodes、plot_ledgers、reader_mirror、worldview_settings、相关 chapters 的 outline_text/spine、style_cards、texture_contracts、books.genre/core_motifs_taboos/map_scale/style_cliche_exemptions 等），只取提案 domain 相关切片以控成本。
- **不新增 books.setting_revision 列、不要求手编路径递增任何计数器**：手编 CRUD 改了数据，canonical JSON 自然变化，哈希自然漂移——零侵入。
- apply 前重算哈希与 `base_revision` 比对，不一致即 409 `stale_proposal`；revalidate 即重算哈希+重跑校验+刷新预览，作者可继续采纳。

### 4.3 端点（`backend/routes/setting_chat.py`，`main.py` 注册）

```text
GET    /api/books/{book_id}/setting-chat/conversations            # 列会话（含 status）
POST   /api/books/{book_id}/setting-chat/conversations            # 建会话（domain 必填）
GET    /api/setting-chat/conversations/{id}                        # 会话详情（messages+proposal）
DELETE /api/setting-chat/conversations/{id}                        # 删会话
POST   /api/setting-chat/conversations/{id}/messages               # 作者发言 → LLM → envelope → 校验 → 落提案
POST   /api/setting-chat/conversations/{id}/revalidate             # 重跑校验器（刷新 base_revision 与预览）
POST   /api/setting-chat/conversations/{id}/apply                  # 采纳（body: 选中操作 id 列表；全选可省略）
POST   /api/setting-chat/conversations/{id}/reject                 # 整批拒绝
GET    /api/setting-chat/conversations/{id}/preview                # before/after diff + 世界状态推演预览（只读，不落库）
```

- `/messages` 是唯一调 LLM 的端点；`/apply`、`/revalidate`、`/preview` 全部纯代码（preview 与 apply 共用同一 validator——红线：**禁止平行实现**）。
- 现有各域 CRUD API（world/canon/style/books worldview/texture 等）零改动，手编兜底完整保留。

---

## 5. 服务结构（backend/services/setting_chat/）

```text
services/setting_chat/
├── __init__.py
├── schemas.py          # Pydantic：envelope/operation/各域 data 白名单模型（extra=forbid）
├── protocol.py         # JSON Schema 导出（进 prompt）+ json 解析 + 一次纠正重试
├── context_snapshot.py # 受限结构化快照装配（§5.1）
├── resolver.py         # ref 解析（UUID/名字别名/ref_key）→ 具体行 + 歧义/悬空检测
├── validator.py        # 确定性静态校验（§6 规则矩阵）；preview/apply 同源调用
├── differ.py           # generic diff items + 世界状态 before/after diff
├── applier.py          # 依赖拓扑排序 + 单事务 apply + 全量重校验 + 审计消息
└── test_*.py           # 协议/校验/引用/拓扑/原子性/并发/隔离（LLM 全 mock）
```

### 5.1 LLM 上下文：受限结构化快照

- 快照只含**结构化设定摘要**：当前 domain 相关的实体/地点/关系/事件（近 N 条+时间范围）、canon 标题与可见性标记、plot_ledger 概览、outline/spine 概览、style_card 键名（不含值超长文本）、texture_contracts 键集。**不注入章节正文**（`layer1_facts 不得代替正文进 prompt` 同源纪律反向也成立：正文不进设定对话 prompt）。
- **私可见性双轨**：`visibility=private` 实体/canon 在快照中只以「存在+名字+标记 private」出现，canon_text 私内容不喂（除非操作本身要求 update 且作者消息已含该上下文）；secrets 通道纪律与 world_bridge 一致。
- 不泄密到公开通道：private 档案的 diff 预览对「世界状态影响」也只显示名字级变化。
- **模型槽位**：走 `llm.reasoning` 槽（default 模型），不占用 creative 槽；`reasoning_config=REASONING_DISABLED`（传空 dict `{}` 无效——AGENTS 红线）；经 `reasoning_adapter.py` 厂商适配。
- **观测**：书籍级会话不强挂 GenerationRun（它是 chapter scoped）；首版落 trace `logs/trace_setting_chat_{conversation_id}.jsonl`（run_start/llm_call 含 system+user+响应+usage/proposal/apply 事件），控制台走既有 `[LLM]`/`[REQ]` 链路日志即可；将来若对话携带明确章节上下文（如从写作页深链进入）再评估扩 chapter 级 GenerationRun 分账。

### 5.2 会话消息类型（messages JSONB 内）

`role ∈ {author, assistant, system}`；assistant 消息携带 `proposal_id`（= proposal 更新纪元）；system 消息记录：校验摘要（逐项 issues）、采纳决定（选中项 id 列表）、apply 结果（成功项/失败原因/新 base_revision 哈希）——这就是审计台账。状态机：

```text
draft → proposed（messages 产出提案并校验）
proposed → applied（全选采纳成功）/ partially_applied（部分选中且成功）
proposed/partially_applied → superseded（作者继续对话产出新提案）
proposed/partially_applied → rejected（整批拒绝）
apply 失败 → failed（事务已全滚，数据零变化，会话可 revalidate 复活）
```

---

## 6. 校验规则矩阵（validator.py，preview/apply 同源）

| 规则 | 级别 | 说明 |
|------|------|------|
| 协议结构 | fatal | extra 字段、非法枚举、>25 操作、批内 key 重复 |
| 引用悬空 | fatal | ref 解析不到任何行（UUID 不存在/名字无命中） |
| 引用歧义 | fatal | 名字/别名命中多行 → `ambiguous_ref`（列出候选让作者澄清） |
| 跨书引用 | fatal | UUID 属于其他书（书隔离） |
| 地点成环 | fatal | world_location parent 链含环（沿本批+存量 parent 边检测） |
| 关系自环 | fatal | relation 两端同一实体 |
| 事件类型非法 | fatal | event_type 不在 11 种内；supersede 目标不是事件或指向自己 |
| 事件时间非法 | fatal | time 结构非法；远期事件（超出叙事最大锚过多）降为 warning 提示 |
| 字段层非法 | fatal | field_layers 结构/层名非法（五条消费线契约） |
| 私可见性 | warning | AI 必须**显式**携带 `visibility` 字段才能改可见性（缺省即不改动，防顺手变更）；放宽 private→public/partial 的操作逐项醒目标警（「此操作会公开原私有内容」），作者知情采纳后才放行——既避免误公开又不一刀切 fatal；canon 泄密对齐 canon_watch |
| locked_keys | fatal | style_card.update 命中锁定键 → 逐项标错「该字段已锁定」 |
| 白名单字段 | fatal | 各域 data 出现白名单外字段 |
| 章级整卡语义 | fatal | chapter_id 非空的 style_card.update 必须整卡数据（对齐 `get_effective_card` 统一入口） |
| 样本 intake 来源 | fatal | 两种作者原文来源二选一：A) `data.content` 必须是**当次作者消息的逐字子串**（服务端对当次 author_message 做去空白前硬校验，AI 改写/自创即废）；B) 既有章节文本定位 `chapter_id+start+length`（越界/跨段截断校验）。其余任何自由文本 fatal |
| book_meta 字段白名单 | fatal | 仅 `genre`/`core_motifs_taboos`；出现 `title` 或任何其他字段 → fatal（书名是书架层身份，不进对话协议） |
| map_scale 结构 | fatal | refs 元素必须含 ax/ay/bx/by 数值坐标+days_foot 正数+label；detour_factor ∈ [1,10]；modes 键合法；与既有 refs 键冲突时 merge 语义按 label 去重 |
| cliche_exemptions 合法性 | fatal | pattern 必须能对上既有 SystemCliche 库的 pattern 集合（防 AI 编造不存在的陈词条目）；merge 后列表去重 |
| 删除被引用对象 | warning→fatal | 删除被关系/canon 引用的实体：warning 列出影响；被活跃 plot_ledger 引用则 fatal |
| 删除非空 | warning | 删除有子地点的地点须先迁移子级（fatal 若不处理） |
| 乐观并发 | apply-time fatal | 重算内容哈希 ≠ base_revision → 409 stale_proposal |
| 零变化 | warning | update 后值与现值相同 → 标记「无实际变化」项（可静默剔除） |

校验结果**逐操作给出**（每条操作带自己的 issues 列表）：含 fatal 的项在 UI 中**禁选**，其余无错误项可单独勾选采纳；「整批 valid=false」只表示不能整批采纳，不阻止干净项。**validator 是纯函数**（输入：规范化提案 + 数据库只读快照），preview 与 apply 调用同一实现。

---

## 7. 预览与事务

### 7.1 预览（`/preview` 与提案生成即时返回同构）

- **generic diff items**：每条操作 → `{op_id, target, action, fields: [{path, before, after, kind: added|removed|changed}]}`，前端逐项渲染字段级 diff。
- **世界状态 before/after**：对 world 域，apply 模拟器在内存里执行提案后分别跑 `compute_world_state_from_events` 纯函数（服务端权威实现），输出状态差（谁在哪变化/生死/关系增减/疆域），并在叙事时刻抽样点（本章锚/事件最大时刻）对比。**模拟器不写库**。
- 预览结果缓存于会话（proposal 内），revalidate 刷新。

### 7.2 apply 事务（applier.py）

1. **全量重校验**：锁内重跑 validator（preview 同源），含内容哈希乐观并发检查。
2. **依赖拓扑排序**：按操作依赖排序——ref_key 引用先于引用者；create 先于 update/delete 同对象；world_location 子级删除序；worldview merge 幂等放最后。环=fatal。
3. **单事务**：一个 DB 事务内执行全部**选中**操作；任一步异常 → **全量回滚**（包括已成功的），返回首个错误与已回滚说明。
4. **事件溯源红线**：world_event 修订=append 一条新事件行，**新行的 `supersedes` 指向旧事件**（旧行不做任何 UPDATE），绝无 UPDATE/DELETE 痕迹。
5. **审计**：事务提交后写 system 消息（选中项、逐项结果、新的 base_revision 哈希）；trace 落 `trace_setting_chat_{conversation_id}.jsonl` 的 apply 事件。
6. **通知**：按域广播既有事件（`velluma:world-refresh` 等）。

### 7.3 为什么首版不做自动 undo（写明理由）

- 全部 target 域的手编撤销/修正路径已存在（事件可再 supersede、实体可手改回、style 可重编辑、备份/还原闭环兜底），自动 undo 的收益主要是省几次手点。
- 自动 undo 需要为全部 15 个 target 的 target×action 合法组合各造逆操作，其中 worldview merge、supersede 链、样本 intake（切片已进收件箱流程）的逆语义复杂且易引入新的不一致；错误逆操作比没有 undo 更危险。
- 结论：首版提供「已采纳项清单（审计消息可复制回对话让 AI 反向提案）」作为半自动撤销路径；**既有手编 undo（如候选 undo-accept）不受影响**；备份/还原仍是全量兜底。

---

## 8. 前端设计（features/setting-chat/）

```text
features/setting-chat/
├── containers/SettingChatContainer.vue   # 会话状态、domain API 编排、入口集成
├── presentation/SettingChatDock.vue      # 统一大尺寸非破坏 Dock/Modal（不遮挡/不替换原页面）
│   ├── ConversationTimeline.vue          # 对话时间线（author/assistant/system 三态气泡）
│   ├── ProposalPanel.vue                 # 提案逐项选择（勾选/全选/单看）
│   ├── OperationDiffCard.vue             # 字段 diff（added/removed/changed 三色）
│   ├── ValidationIssueList.vue           # 校验错误/警告分级列表
│   ├── WorldStateImpact.vue              # 世界状态 before/after 影响预览
│   ├── PreviewPane.vue                   # 实时预览聚合
│   └── ApplyProgress.vue                 # 采纳进度与结果（成功/失败/回滚说明）
├── composables/useSettingChat.ts         # 会话状态机 + 轮询/重试
├── composables/proposalSelection.ts      # 纯函数：选择集/依赖联动勾选
└── engine/proposalDiff.ts                # 纯函数：diff items → 渲染模型；影子预览
```

- 分层纪律：presentation 只收 props/emits，经 `services/api/domain/settingChat.api.ts` 通信（新 domain API 文件）。
- **三个入口**：World/Outline/Style 三页头部各加显眼「AI 共创」按钮，携带默认 domain 打开 Dock。三入口**均可触达书籍级 target**（按域归属路由：`map_scale` 归 world、`cliche_exemptions` 归 style、`book_meta` 三域皆可），不因入口限制可操作的 target 集合。**关闭 Dock 只销毁页面内临时 UI 状态**（滚动位置/临时输入草稿/展开态）；会话与未采纳提案按表持久化（`setting_conversations`），重开可续；未采纳的提案**绝不写任何业务表**。
- **应用后刷新**：World 页 `load()`+broadcast；Outline 页刷新 chapters + storyline（`engine/storyline.ts`）；Style 页 `loadAll()`。
- **保留原表单**：Dock 是叠加层，原抽屉/表单一律不动（手编兜底）。
- 可访问性：Dock 焦点圈（打开 focus trap、Esc 关闭并确认未采纳提案）、逐项勾选可键盘操作（复用 inboxKeyboard 模式）、diff 色不只靠颜色（added/removed/changed 配图标与文字标记）、校验 fatal/warning 用语义角色（role=alert / status）、操作数≤25 与选中数实时播报（aria-live=polite）。

---

## 9. 性能 / 安全 / 故障降级

### 9.1 性能

- LLM 单次调用即出整批提案（≤25 操作），不逐操作调模型；一次纠正重试上限使最坏 2 次调用。
- 快照装配有预算上限（域相关条目数/字符数封顶），纯代码可缓存到会话纪元。
- preview/apply 校验是纯函数+只读快照，毫秒级；世界状态推演复用现有 `compute_world_state_from_events`。

### 9.2 安全

- prompt 只含结构化快照（§5.1），不含正文、不泄密到公开通道；private 双轨纪律与 world_bridge 一致。
- API Key 不进 prompt/不进会话表；trace 日志按既有脱敏纪律。
- CORS 现状（无条件 `*`）是既有全局问题，本特性不扩大也不修复（记入风险表）。
- 书隔离：所有端点以 book_id/会话归属校验，跨书引用 fatal。

### 9.3 故障降级

| 故障 | 行为 |
|------|------|
| LLM 调用失败/超时 | tenacity 既有退避；最终失败 → assistant 消息降级为错误说明，会话保留，可重发 |
| 输出非 JSON / 校验失败 | 一次纠正重试；再失败 → 降级消息（附首错摘要），永不写库 |
| apply 事务失败 | 全滚 + failed 状态 + 错误详情；会话可 revalidate |
| 乐观并发冲突 | 409 stale_proposal → 前端提示并提供「重新校验」（刷新 base_revision 与预览） |
| 快照装配失败 | 该次消息失败但会话不损；世界为空域走空快照照常 |
| 前端 Dock 崩溃 | 只销毁叠加层，原页面/原表单不受影响 |

---

## 10. 文件改动地图

```text
新增：
backend/models/setting_chat.py                    # setting_conversations ORM（__init__ re-export）
backend/routes/setting_chat.py                    # 4.3 端点（main.py 注册）
backend/services/setting_chat/*                   # §5 全套 + tests
backend/services/prompts/setting_chat_prompts.py  # 含 JSON Schema 注入模板
frontend/src/features/setting-chat/*              # §8 全套
frontend/src/services/api/domain/settingChat.api.ts
docs/agent/world.md（或新档案）末尾追加契约指针    # 施工后补（本稿先不动）
修改（最小侵入）：
backend/main.py                                   # 注册路由
backend/models/__init__.py                        # re-export 新模型
backend/services/book_archive/tables.py           # 注册 setting_conversations（红线）
backend/db_sqlite/schema.py                       # 建表同源
frontend/src/features/world|outline|style 各页头部 # 「AI 共创」入口按钮（不碰原表单）
docs/next-phase/README.md                         # 索引行（施工拍板时）
不改动：现有各域 CRUD 路由、world_bridge、settings_bundle、生成链、NLE-ADF 一切
```

---

## 11. 分批实施顺序

| 批 | 内容 | 交付判据 |
|----|------|----------|
| M1 协议与校验内核 | schemas/protocol/validator/resolver/differ 纯函数 + 全套 pytest（LLM mock） | 校验矩阵全规则有测试；零 LLM 依赖可跑 |
| M2 持久化与端点 | setting_conversations 表 + 路由 + 备份注册 + 书隔离测试 | 备份→删除→还原含会话；pytest 绿 |
| M3 apply 事务 | applier（拓扑/单事务/全量重校验/审计）+ 原子性/并发/零变化测试 | 任一步失败全滚；base_revision 409 |
| M4 LLM 接线 | prompts（JSON Schema 进 prompt）+ 快照装配 + 一次纠正重试 + reasoning 槽/REASONING_DISABLED + 观测 | mock LLM 全链：发言→提案→校验→预览 |
| M5 前端 Dock | feature 全套 + 三页入口 + 应用后刷新 + 可访问性 | vue-tsc/vitest 绿；手测旅程 |
| M6 验收收尾 | 测试矩阵全跑 + launcher contract + build + 文档回填（AGENTS/领域档案指针） | §13 验收全过 |

---

## 12. 测试矩阵

| 层 | 覆盖 | 位置 |
|----|------|------|
| 协议 | envelope/operation 解析、extra=forbid、>25 拒绝、枚举、一次纠正重试、二次失败降级不写库 | `services/setting_chat/test_protocol.py` |
| 校验 | §6 矩阵逐规则 fatal/warning 定级 | `test_validator.py` |
| 引用 | UUID/名字/别名/ref_key 三态 + 歧义/悬空/跨书 | `test_resolver.py` |
| 书籍级 target | book_meta 仅 genre/core_motifs_taboos（title fatal）；map_scale refs 结构/detour_factor 界/merge 按 label 去重；cliche_exemptions 须匹配既有 SystemCliche pattern、merge 去重只增不删 | `test_validator.py` |
| 拓扑 | ref_key 依赖排序、create 先于 update、环=fatal | `test_applier.py` |
| append-only | world_event 绝无 UPDATE/DELETE（supersede 语义对拍） | `test_applier.py` |
| 原子性 | 中途异常全滚（注错第 N 步断言零变化） | `test_applier.py` |
| 并发 | base_revision 冲突 409 | `test_applier.py` |
| 书隔离 | 跨书 ref/端点 403/404 | `test_routes.py` |
| 备份 | 备份→删除→还原往返含 setting_conversations | `test_book_archive.py` 增例 |
| 零变化 | 无关书 prompt 逐字节不变（对齐 test_style_injection 精神）+ update 同值标 warning | 上述各件 |
| 前端纯函数 | proposalDiff 渲染模型、proposalSelection 依赖联动、标签映射 | `features/setting-chat/__tests__/` |
| API 类型 | settingChat.api.ts 与后端 schema 类型对拍 | 同上 |
| 全量门 | vue-tsc、vitest、pytest（venv、排除 _deprecated）、npm run build、`scripts/check_launcher_contract.py` | CI 同现基线（后端 1752+ / 前端 580+ 基线只增不减） |

**纪律**：所有 LLM 一律 mock（不调真实付费模型）；**mock 测试只验证协议/流程/校验正确性，不得当作真实模型提案质量的验收**——提案质量（信噪比、reply 可读性、操作切分合理性）需真实模型人工试用后另行判定（同 14 号稿口径）。

---

## 13. 验收（Given/When/Then）

1. **G** 世界页有 2 实体 **W** 作者经「AI 共创」描述复合变更并采纳 **T** 单事务落库、世界页刷新、对话留审计消息、生成下次心跳吃到新数据。
2. **G** 提案含歧义名字引用 **W** 校验 **T** 该项 fatal 禁用且错误列出候选（其余无错误项仍可单独采纳）；作者澄清后复检通过。
3. **G** 提案 25+ 操作 **W** 提交 **T** 整批拒绝且 reply 说明。
4. **G** apply 第 5 步注错 **W** 采纳 **T** 前 4 步全部回滚，数据库零变化，会话 failed。
5. **G** 提案生成后作者手编改了世界数据 **W** 采纳 **T** 409 stale_proposal；revalidate 后可重采。
6. **G** style_card 某键 locked **W** AI 提案改该键 **T** 该项 fatal「字段已锁定」，其余项不受牵连可单独采纳。
7. **G** AI 提案修订已有事件 **W** 采纳 **T** 库中只有 append+supersedes，无 UPDATE/DELETE 痕迹。
8. **G** 文风页 **W** 作者请求收样本：对话里粘贴自己的原文 / 引用第 5 章开头 **T** 两种来源（消息逐字子串 / chapter_id+start+length）均能 intake 成功；AI 改写或自创的文本被 fatal 拒绝。
9. **G** 任意书 **W** 备份→删除→还原 **T** setting_conversations 完整往返。
10. **G** 未配置/关闭功能 **W** 三页原有表单编辑 **T** 行为与现状逐字节一致（手编兜底零回归）。
11. **G** 全仓 **W** 跑测试矩阵全量门 **T** pytest/vitest/vue-tsc/build/launcher contract 全绿。
12. **G** 对话中 AI 提案改书名 **W** 校验 **T** 该项 fatal（title 不在 book_meta 白名单）；改 genre/core_motifs_taboos 则通过并落 `books` 对应列。
13. **G** 比例尺已有锚 A **W** AI merge 一个新锚（label 不同） **T** `books.map_scale` 两锚并存、旧锚未被改写；label 撞名按替换语义在预览中明示。
14. **G** 对话提案豁免一个陈词条 **W** 采纳 **T** `books.style_cliche_exemptions` 追加该 pattern 且扫描/审计消费线跳过该条；AI 编造不存在的 pattern 被 fatal。
15. **G** 无世界数据的书（legacy characters/assets 层在用） **W** 任意对话操作 **T** legacy 表零写（对拍行数不变），world_bridge 回退语义与现状一致。

---

## 14. 风险与回滚

| 风险 | 缓解 | 回滚 |
|------|------|------|
| LLM 提案质量差（信噪比低/操作切分烂） | 一次纠正重试+确定性校验兜底；质量验收走人工试用不进 CI | 质量不达标=特性不发布（纯叠加层，摘除入口即回滚 UI） |
| 提案协议被 AI 绕（夹带白名单外字段/超量） | extra=forbid+枚举+白名单三层硬闸，绕过即整批拒绝 | 无需回滚（防御性设计） |
| apply 事务在 SQLite 长事务锁竞争 | 操作≤25、单事务毫秒级；SQLite NullPool 既有忙等 pragma | 失败即全滚，无半状态 |
| 新表漏备份 | tables.py 注册 + 往返测试锁定 | 测试红即阻断 |
| 世界状态推演前后端漂移 | 推演只用服务端权威纯函数；前端只渲染后端 diff | 不引入第二实现 |
| 与手编路径并发互踩 | base_revision 内容哈希乐观并发（手编改动自然使哈希漂移，零侵入） | 冲突可 revalidate 复活 |
| 功能整体回滚 | 路由/feature/表全为新增，摘路由注册+前端入口即可；表留存无害 | 备份/还原兼容存量表（books 级注册保留） |
| CORS 既有全局风险 | 不在本期范围，记录待办 | — |
