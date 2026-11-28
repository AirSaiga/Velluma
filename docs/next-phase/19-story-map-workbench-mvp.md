# 短故事「剧情地图」工作台 MVP

> 状态：已实现，并通过全量测试与真实 Electron 验收（2026-11-27）。
>
> 目标：把短故事从「连续长文 + 分场表单」升级为「先看懂故事，再决定正文」的可视化创作界面。作者主要与场景和内容卡交互，正文按需展开，不逐句返工。

## 1. 现有基础与缺口

现有短篇已具备：故事约定与分场方案、试写确认、冻结文风、逐场生成、取消恢复、正文 CAS 防覆盖、整篇检查。

现状缺口：

- 分场方案是多字段表单，作者需要逐栏阅读；
- 完稿是整篇连续正文，无法快速看清人物行为、场景变化和节奏；
- 没有推进 / 反应 / 氛围 / 过渡四类内容卡；
- 没有按场景的原文定位与局部修订候选。

已有可复用点：`plan.scenes` 可透传新增字段，无需新表；`story_state.scenes` 可按场扩展；Chapter 正文有 CAS 与 checkpoint hash；快照可复用于局部修订。

## 2. MVP 闭环

```text
一句话/既有方案 → 剧情地图（场景+内容卡） → 作者轻量修改 → 逐场生成
→ 场景原文与地图互相定位 → 收紧/放慢候选 → 作者比较并采纳或放弃
```

### 2.1 剧情地图

- 新增「剧情地图 / 正文」视图切换；有方案时默认剧情地图，无方案保留原创建/准备流程。
- 中央为按序场景路线；场景可增删、上下移动和编辑基本字段。
- 场景内展示内容卡，类型为：
  - `plot`：推进——行为、事件或局势变化；
  - `reaction`：反应——人物心理、关系或选择形成；
  - `atmosphere`：氛围——环境、意象、白描，不强迫产生剧情变化；
  - `transition`：过渡——时间、地点、视角或场景重心转换。
- 卡片默认只显示：类型、标题、摘要、参与者/行为、变化、保留点。
- 选中卡片后在侧栏显示完整字段与对应原文，不把所有信息同时铺开。
- 旧 run 无 `content_cards` 时从 `beats` 安全回退为 plot 卡；不得编造氛围或反应。
- 新 prepare prompt 要求同时输出 beats 与 content_cards；后端 normalize_plan 原样透传。

### 2.2 卡片编辑

- 方案阶段可新增、编辑、删除内容卡和场景；
- 卡片编辑字段：kind/title/summary/participants（姓名+行为）/change/function/preserve，全部除 kind/title 外可空；
- 场景编辑字段沿用现有 goal/entry_state/exit_state/target_chars；
- 不强迫作者填写所有字段，不把未知变成“待补作业”；
- 保存方案时 `content_cards` 写回对应 scene，并同步生成 beats，确保编辑地图会真实影响后续生成，而非只改显示；
- 完稿态方案只读，局部修订走候选流程，不直接改原文或方案。

### 2.3 原文映射

- `story_state.scenes[scene_id]` 新增可选 `html_start/html_end`；
- runner 每场追加时记录该场在 Chapter HTML 中的起止偏移；旧 run 无偏移时显示场摘要与全文入口，不伪造原文范围；
- 点击场景查看该场生成稿；全文仍只有 Chapter.content_text 一个事实源；
- 作者后续手编正文时，偏移只代表当次生成稿，不宣称能识别手工新增段落。

### 2.4 局部修订候选

完稿场景提供两个动作：

- **收紧**：删除复述、合并无效动作，保留事实、关键反应、意象和场景结果；
- **放慢**：只展开已经存在的时刻，不新增剧情、人物、背景或冲突。

流程：

1. 作者选择场景与动作，可补一句自然语言要求；
2. AI 生成候选，**不修改 Chapter**；
3. 展示原文/候选对照与场景目标；
4. 作者选择采纳、放弃或重新生成；
5. 采纳时才替换该场 HTML，并更新后续场偏移、generated_chars、checkpoint hash 和摘要；
6. 候选生成后若作者又改正文，apply 必须拒绝，不覆盖手编；
7. 局部修订不自动重跑整篇，报告明确标注需重新检查。

## 3. 数据契约

### 3.1 `content_cards`（存于 plan.scenes[i]）

```json
{
  "id": "card_03_02",
  "kind": "plot",
  "title": "林尘发现密信",
  "summary": "林尘认出旧友留下的联络暗号",
  "participants": [
    {"name": "林尘", "action": "发现密信并辨认暗号"},
    {"name": "旧友", "action": "试图隐瞒"}
  ],
  "change": "担保与信任 → 信任出现裂缝",
  "function": "让下一场求情成立",
  "preserve": ["密信内容", "林尘没有立即声张"]
}
```

- 除 `id/kind/title` 外均可空；
- 参与者只有姓名与行为，不复制世界实体档案；有正式实体 ID 时可额外携带，但不强制；
- `change` 是展示语义，不自动升级 World 正式事实；
- `preserve` 是修订时必须保留的事实、反应、意象或表达；
- 卡片接受与正文接受、World 事实是三个不同状态，不得混用。

### 3.2 场景生成检查点

`story_state.scenes[scene_id]` 在现有 status/attempts/sample_ids/chars/summary 基础上，允许增加：

```json
{
  "html_start": 1234,
  "html_end": 2876
}
```

### 3.3 局部修订候选（存于 story_state.revisions）

```json
{
  "scene_id": "scene_3",
  "mode": "tighten",
  "instruction": "别重复解释旧友为什么通敌",
  "original_html": "<p>…</p>",
  "candidate_html": "<p>…</p>",
  "candidate_text": "……",
  "base_content_hash": "sha256",
  "status": "pending"
}
```

- pending 可采纳或放弃；
- applied 保留审计信息但不再允许重复应用；
- base hash 用于候选后的作者改稿防护。

## 4. API 草案

```text
POST   /api/short-story/runs/{run_id}/scenes/{scene_id}/revise
POST   /api/short-story/runs/{run_id}/scenes/{scene_id}/revision/apply
DELETE /api/short-story/runs/{run_id}/scenes/{scene_id}/revision
```

- `revise {mode: "tighten"|"expand", instruction?: string}`：LLM 生成候选并保存 pending，不写 Chapter；
- `apply`：原子 CAS 应用候选，作者中途改正文则 409；
- `DELETE`：放弃 pending 候选，不改正文；
- run/book/scene 全部校验归属；只允许 completed/completed_with_warnings；
- 全部复用现有冻结文风与 GenerationRun 记录，不新增模型槽位。

## 5. 界面结构

### 5.1 路线区

- 场景按顺序纵向排列，卡片显示序号、标题、目标、字数预算与真实状态；
- 场景可选中，支持增删和上下移动；
- 内容卡类型用中文标签「推进 / 反应 / 氛围 / 过渡」，不显示英文 kind。

### 5.2 详情区

- 选中场景：编辑/查看目标、人物、进出场状态、内容卡与该场原文；
- 选中内容卡：查看参与者、行为、变化、作用、保留点；
- 方案态允许编辑并统一保存；完稿态只读，只提供收紧/放慢。

### 5.3 修订区

- 原文与候选分栏或上下对照，默认展示候选；
- 明确「采纳这场修改」「放弃候选」；
- 不提供一键整篇重写，不自动反复修订；
- 采纳后显示成功与后续需重新检查提示。

### 5.4 正文视图

- 保留现有完整初稿与报告；
- 地图与正文视图不复制正文状态，不形成第二事实源。

## 6. 非目标

- 不新增平行数据库或新的世界事实写入；
- 不做多作品共享世界重构；
- 不做逐句 LLM 洗涤或全篇自动精修；
- 不做正文自动抽取为正式 World 事实；
- 不做无限分支、自由关系网或多版本并行生成；
- 不用 AI 的“氛围/过渡”分类当作确定事实；只是本作品的编辑视图；
- 不修改 NLE-ADF 默认路径，不复活 ADF/BS-ADF；
- 不以 mock 测试冒充真实模型成稿质量。

## 7. 测试与验收

后端：

- prepare 新卡片透传与旧 beats 回退；
- 四类卡片、空字段、未知字段；
- html 起止偏移与旧 run 无偏移；
- revise 不改正文、候选持久化、模式/归属/状态校验；
- apply 成功、偏移与字数/hash 更新、候选后改稿 409、重复 apply 409、discard 不改正文；
- LLM 全 mock、真实 SQLite 路由全链。

前端：

- plan ↔ map 双向映射、beats 回退与编辑后同步；
- 四类卡片展示、场景/卡片增删改与排序；
- 方案保存真实改变 beats；
- 原文偏移显示、无偏移降级；
- 修订候选、采纳/放弃、错误与晚到响应；
- 测试只放 `src/**/__tests__/**`，不新增 jsdom。

最终由主代理审查 diff，并运行后端全量、前端全量、typecheck、生产构建、世界/短篇定向和 `git diff --check`。真实 Electron 使用隔离测试书与 mock/预置候选，验证：地图显示、编辑保存、原文定位、候选对照、采纳与放弃、清理后 404。不得调用真实付费 LLM。

同步更新 `docs/agent/*` 相关档案、短篇/测试指南、施工叙事、roadmap 与本文状态。交付必须列明功能范围、API、测试数量与退出码、实机证据和未覆盖限制。

## 8. 工作区保护

- 先查 git status 与目标文件，保留既有未提交修改；
- 不 reset/checkout/全仓格式化/擅自提交；
- 新 Python 文件使用两行 PolyForm Shield SPDX 头，不删除 workflows/conftest.py；
- 不读取或外发 model_config.json，不启动替代 Web 服务，不修改 DSH 配置；
- 现状与设计冲突时先收窄并说明，不静默扩大范围。
