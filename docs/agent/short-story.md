# 短故事领域档案（生成与剧情地图）

> 基础生成契约见 `docs/next-phase/14-short-story-one-shot-prototype.md`；剧情地图契约见 `docs/next-phase/19-story-map-workbench-mvp.md`。**2026-11-29 起前端整体退役**，本文仅记录后端历史数据 / 备份兼容壳；新建短篇唯一路径为 `/story-create` → 故事画布。

## 基础生成不变量

- 一篇短篇 = 一个 `work_kind='short_story'` 的 Book + 一个内部 Chapter 存储容器，`Chapter.content_text` 是唯一正文事实源；**Chapter 只是技术容器，UI 不显示章节**。内部场景只作任务与检查点，不伪装成长篇章节。
- 故事约定/方案与文风试写双确认后才可 start；冻结 `style_snapshot` 供全部正式生成与局部修订使用。
- 后台按 plan.scenes 顺序生成；跳过已 done 场，恢复不重复追加；追加前核对检查点 hash，作者改稿绝不覆盖。
- 不自动发布、不自动 World 写事实、不让 AI 原稿进入作者亲笔样本库。

## 剧情地图数据契约

- `plan.scenes[i].content_cards` 是地图权威内容：`id/kind/title` 必填，其他字段可空；`kind ∈ plot|reaction|atmosphere|transition`。
- 卡片字段：`summary`、`participants[{name, action}]`、`change`、`function`、`preserve[]`。分类只是本作品编辑视图，**不自动成为世界事实**。
- 有 `content_cards` 键的场 beats 由卡片派生（显式空列表=作者删光）；无键的旧场保留 beats 并只回退 plot 卡，不编造氛围/反应。
- 保存方案必须同步卡片与 beats，地图编辑才会影响后续生成；后端 `state.normalize_content_cards` 负责归一与稳定 id。
- `story_state.scenes[id]` 可携带 `html_start/html_end`（Chapter HTML 码点偏移）。旧 run 无偏移时显示摘要与全文入口，不伪造原文范围；手编后的范围不可信。

## 局部修订契约

- 端点：`POST /short-story/runs/{run_id}/scenes/{scene_id}/revise`、`POST …/revision/apply`、`DELETE …/revision`。
- `revise {mode:tighten|expand, instruction?}` 只产 pending 候选存 `story_state.revisions`，**不写 Chapter**。收紧保留事实/反应/意象/结果，放慢不新增剧情。
- 仅 completed/completed_with_warnings 可用；run/chapter/book/scene 归属全校验；旧 run 无偏移或正文已手改均拒绝。
- apply 只接受 pending，重验 `base_content_hash` 与原文范围，再经 `UPDATE … WHERE content_text=原值` CAS 替换该场。候选后作者改稿或别场先采纳都会失效，重复采纳 409。
- 采纳后只平移后续场偏移，目标场更新 end，先前场不动；按新全文重算 generated_chars 与 checkpoint hash，current_scene 不变，报告标 `local_revision.needs_recheck`，completed→completed_with_warnings。
- discard 只摘 pending，不改正文；applied 只留审计不可重复应用。

## 界面与路由

- 有方案默认「剧情地图」，可切「正文」；地图与正文不复制正文状态。
- 内容卡上屏只用「推进 / 反应 / 氛围 / 过渡」，完整字段在详情侧栏，避免信息墙；`ContentCardItem` 未传 `selectable` 时默认必须可点（Boolean prop 缺省陷阱，勿回退）。
- 方案阶段允许编辑场景与卡片并统一保存；完稿态只读，只给收紧/放慢候选。
- `ShortStoryWorkbenchView` 必须按 `bookId` 重新 `loadLatest`，路由复用时先清旧 run；guard 同时约束切书与晚到响应。
- 局部修订 UI 必须显示原文/候选对照、采纳/放弃及「报告需重新检查」，不得直接覆盖或一键整篇重写。

## 与故事画布的关系（2026-11-29：前端退役）

- 用户已清空书籍并拍板不再保留旧入口：案头旧短篇按钮、作品菜单旧工作台、`/short-story/create` 与 `/short-story/:bookId` 前端路由、画布「导入旧短篇」全部退役；`frontend/src/features/short-story/` 与前端 `shortStory.api.ts` 已删除。
- 所有新作统一走 `/story-create`：选择短篇或长篇 → 建书 / 内部 Chapter / 故事图 → 故事画布。短篇仍使用 `work_kind='short_story'`，但不暴露章节概念。
- 后端旧运行链、`ShortStoryRun`、备份注册、类型识别和 `import-short-story` 暂时保留为历史数据 / 备份兼容壳，不再有现役前端调用方；不要把它们重新接回 UI。
- 服务端既有 `legacy_structure_locked` 防护保持不变，避免历史客户端或旧备份恢复后产生双权威写入。

## 验证

- 后端：`test_state.py` / `test_revision.py` / `routes/test_short_story_revision.py`（真实 SQLite + mock LLM）。
- 前端：`storyMap.test.ts` / `useSceneRevision.test.ts` / `contentCardItem.test.ts` / `shortStoryWorkbenchView.test.ts`。
- 真实 Electron 证据：`data/acceptance/story-map-2026-11-27/`（方案编辑、原文定位、候选采纳与放弃、切书、后续偏移；隔离测试书删除后 404）。
