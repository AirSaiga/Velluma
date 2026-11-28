# 短篇一次性交付原型设计

> 状态：原型已实现并通过 mock/构建验证（2026-11-21）；真实模型成稿质量待人工试用。目标是可运行的纵向切片，不回生长篇旧渲染管线。
> 范围：6000–20000 字短故事；前置充分确认，生成中无人值守，最终一次交付完整初稿。

## 1. 产品定义

「一次性交付」不是一次 LLM 超长输出，也不是一句话零沟通代笔，而是：

1. 作者提供故事念头、篇幅与不可让渡的创作边界；
2. AI 补全故事约定和场景方案，作者修改并确认；
3. 系统加载作者文风，生成代表性试写，作者确认；
4. 锁定故事约定与文风快照，后台顺序生成所有场景；
5. 整篇检查后一次交付初稿，作者进入现有 NLE-ADF 写作台修改。

两道作者闸门：**故事约定确认**、**文风试写确认**。运行中不逐场请求采纳，不自动发布。

## 2. 首版边界

- 一篇短篇仍是一个 Book + 一个 Chapter，Chapter.content_text 是唯一正文事实源；场是内部任务和检查点，不向作者伪装成长篇章节。
- 独立 `ShortStoryRun` 保存故事约定、方案、文风快照、试写、故事状态、当前场、取消标记、错误与检查报告。
- 独立短篇编排，不复活 ADF/BS-ADF，不修改 NLE-ADF 默认行为。
- 规划/审计使用现有 reasoning 槽，试写/正文使用现有 creative 槽；不增加短篇专用模型配置。
- 后台逐场生成并逐场落盘；不用单次 Completion 写全篇，不并行写场。
- 首版不做多版本并行、自动世界设定落库、无限自动返修或整篇推倒重写。

## 3. 数据与状态

核心状态：

```text
draft → contract_review → style_review → writing → auditing
                                             ├→ completed
                                             ├→ completed_with_warnings
                                             ├→ failed
                                             └→ cancelled

writing/auditing 在进程重启后 → interrupted（作者明确恢复，不自动花模型费用）
```

场景至少包含：id/title/goal/pov/entry_state/exit_state/must_include/withhold/target_chars/scene_type/status。方案预算经代码归一，合计等于目标篇幅，末场保留收束空间。

正文落稿前核对检查点哈希：作者已改动正文时停止自动写入，不覆盖、不重复追加。每场独立事务，恢复从当前场继续。

## 4. 文风契约

StyleSnapshot 冻结本次生效的文风卡、正面画像、负面清单、写作规矩和样本池信息。零样本书可以运行，但 `personalized=false`，界面不得宣称按作者个人文风定制。

试写与正式生成共用短篇场景装配语义；每个场景按场景类型使用作者样本，本书优先、全局笔迹库补位，记录实际 sample_ids。短篇 `short_scene` 显式接入写作规矩，旧 stitch 模式保持零变化。

AI 原稿不自动进入作者样本库；deai 短幽灵抛光不扩用于长场景。指纹用于交付报告，不复活参数滑杆或数值硬门。

## 5. API 纵向切片

```text
POST /api/books/{book_id}/short-story/runs
GET  /api/books/{book_id}/short-story/latest
GET  /api/short-story/runs/{run_id}
POST /api/short-story/runs/{run_id}/prepare
PUT  /api/short-story/runs/{run_id}/contract
POST /api/short-story/runs/{run_id}/audition
POST /api/short-story/runs/{run_id}/start
POST /api/short-story/runs/{run_id}/cancel
POST /api/short-story/runs/{run_id}/resume
```

创建/准备/试写是前置交互；start 返回后由后台任务执行。前端轮询真实状态，长连接断开不影响正文检查点。

## 6. 质量与观测

- 场景只允许有限重试；空正文或 finish_reason=length 不算成功。
- 未来场景细节按当前场裁剪，结局场保留预算。
- 运行记录写 GenerationRun，stage 使用 short_story.*，trace 使用 short_<run_id>。
- 整篇检查覆盖结构闭合、人物/时间/视角、禁词和字数；失败明确降级，不伪报全绿。
- 新表进入书籍备份注册表；新增测试不调用真实 LLM，不修改真实数据。

## 7. 首版验收

1. 作者必须确认方案与试写后才能开始；
2. 能创建、准备、试写、生成、取消、恢复并交付一篇初稿；
3. 中断恢复不重复追加，作者改稿不被覆盖；
4. 零样本与有样本两路均可用，实际样本使用可追踪；
5. 书籍备份/还包含短篇运行；
6. 后端 pytest、前端 vitest、vue-tsc 与生产构建通过；真实模型效果另行走人工验收，不由 mock 测试冒充。

## 8. 实施记录（2026-11-21）

- 后端落地 `routes/short_story.py` 与 `services/workflows/short_story/`：九端点、状态机、确定性预算、冻结文风、方案指纹、逐场 runner、原子 CAS、取消恢复、整篇审计和观测分账。
- 前端落地 `features/short-story/` 与 `services/api/domain/shortStory.api.ts`：创建、中文约定与场景编辑、试写确认、2 秒轮询、取消恢复和中文交付报告。
- 数据表 `short_story_runs` 已进 ORM/备份注册；真实 SQLite 备份→删除→还原往返通过。
- 验证：后端 1752、前端 63 文件 580、vue-tsc、生产构建、启动器契约全绿；应用实际挂载九条短篇路由。
- 首版限制：冻结样本池内尚未按场景类型动态选样；审计只报告不做无限自动修复；未调用真实付费模型、未做真实 Electron 成稿验收。
