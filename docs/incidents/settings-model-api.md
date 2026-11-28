# 「模型与 API」设置界面重做（第二轮）施工与事故日志

> 2026-11-28。起因：用户截图反馈当前界面不好用；主代理只读审查后定下「任务结构重做，不是换色」。本文件记设计决定、带日期的真实缺陷与工具坑。契约：`AGENTS.md`「配置」节、`frontend/src/components/api/modelSlotStatus.ts` 头注释、`docs/agent/story-graph.md`（错误归类）。

## 做了什么（任务结构）

1. **模型服务首屏 = 双卡总览**（`components/api/ModelOverviewCards.vue`）：写作模型 / 分析模型各一张卡，永远显示模型名、服务厂商、配置状态（未配置 / 跟随写作模型 / 已配置）、Key 状态（已保存掩码 / 未保存 / 将替换）、测试结论（未测试 / 测试通过 / 测试失败 / 已变更待重测 / 未配置无法测试）、未保存修改。点卡切换编辑对象（`role=tablist`，`aria-selected`）。
2. **「有模型名」不再冒充「可用」**：测试结论绑定被测时的草稿版本（`roleRevision`），之后任一字段变化（含只输入新 Key、改思考强度）旧结论只能显示「已变更待重测」。测试结论在会话内记忆（重开弹窗仍可见；刷新页面后如实回到「未测试」）。
3. **编辑区默认精简**（`ModelSlotPane.vue`）：只露厂商、模型（含推荐模型）、API Key；服务地址、深度思考/强度、厂商说明收进「更多连接设置」（`aria-expanded/aria-controls`），地址校验出错自动展开，不把错误藏在折叠里。保留：自由输入模型名、Key 留空保持、存为连接预设、模型级警示、全部校验。
4. **测试结果落在卡上**：后端 `/system/test-model` 的 `model_info` 新增 `reasoning_error / creative_error`（失败原文完整回传，不再只给截断到 100 字的合并 message），前端按槽位归类成作者语言并点名模型；页脚不再有结果墙，只剩一行摘要「连接状态：写作模型通过 · 分析模型失败」+ 测试 / 真实脏状态 / 重置 / 取消 / 保存。保存错误本来就带角色前缀（`写作模型：服务地址只支持 http(s)`）。
5. **故事画布错误统一出口**（`shared/utils/errorText.ts`）：`formatGenerationError(raw, { lane })` 新增 402 分支「模型服务账户余额不足，请充值或更换可用的分析/写作模型后重试；当前故事内容没有改变」，先于 429 判定（`insufficient_quota` 仍是额度分支）；`describeErrorText` 把带异常类名 / `Error code:` / `request_id` 的技术原文归类、作者语言原样；`describeGraphError(e, fallback, lane)` 与候选失败块（`describeCandidateError`）都走它——想下一步/对账/展开点名分析模型，写这一场/修订点名写作模型。

未动的契约：ModalShell（Esc 栈 / 焦点陷阱）、关闭未保存确认、预设应用安全网（有未保存先确认；服务端自动存档旧配置）、保存并测试同源（先保存再测同一份已生效配置）、向量维度变更确认、去 AI 味试一试、高级选项三页、Key 留空保持与掩码回显。

## 实机抓出的问题

- **验收后端差点写进真实 Key 文件**：`backend/core/model_config.py` 的 `CONFIG_PATH` 是 `PROJECT_ROOT/model_config.json` 口径，**不随 `VELLUMA_DATA_DIR`**。故事画布两轮验收没碰设置弹窗所以没暴露；本轮一开始 GET 就读的是真实配置。修：`serve_mock.py` 在 import `backend.main` 之前把 `mc.CONFIG_PATH` 改到隔离目录并落一份空配置（与 `test_model_presets.py` 打桩同口径）；证据目录 `data/model_config.json` 只含 `sk-acceptance-*` 假 Key；真实文件 mtime 未变。
- 后端 `test-model` 只给合并 message 且失败原文截断到 100 字 → 前端无法把原因指到角色。修：`model_info.reasoning_error / creative_error`（`backend/routes/test_system_model_test.py` 对拍）。
- 候选失败块直接显示后端异常兜底原文（`生成异常：APIStatusError: Error code: 402 - {...}`）。修：`describeCandidateError` 归类。
- `formatGenerationError` 旧版把 `insufficient` 归到 429「额度用完」：余额不足与配额用尽是两件事（充值/换模型 vs 等额度），拆成 402 分支。

## 工具坑

- Electron 验收里点顶栏「模型与 API」按钮：它只有图标没有文字，要按 `aria-label^="模型与 API"` 找，不能按 textContent。
- 弹窗两个编辑卡用 `v-show` 常驻，查询输入框必须限定在可见的 `.slot-pane[aria-label="写作模型"]` 内，否则会改到另一张卡的草稿。
- 验收脚本重跑前要 `POST /_acceptance/reset-model-config` 把隔离配置重置为空，否则第一轮保存过的模型会让「未配置」断言失败（Key 留空=保持，无法用正常 PUT 清掉）。
- mock 后端没有 embedding 桩：`follow_llm=true` 时向量探测会真失败，页脚如实显示「向量记忆失败（见高级选项）」——这是 mock 的局限，不是产品缺陷；真实环境会按厂商探测。

## 独立主审复验（2026-11-28）

主代理在独立端口 8099、独立数据与模型配置目录中重跑，未覆盖执行代理证据：

- 后端全量 **2073 passed**（退出码 0）；前端全量 **1034 passed / 114 文件**（退出码 0）；
- vue-tsc、生产构建、`git diff --check` 全部通过；
- `run-settings.cjs` **31/31** 通过，控制台零非预期错误；隔离书删除后 404，验收后端与临时运行器均已停止／清理；
- 独立证据：`data/acceptance/model-settings-final-2026-11-28/`。

复验覆盖双卡总览、默认精简与展开、草稿切换、保存与预设、测试通过、402 按角色归类、已变更待重测、高级选项、关闭确认、键盘、窄窗与明暗，以及故事画布分析／写作两路 402 中文提示。真实模型连接质量仍未评估；测试结论仍是会话内记忆，刷新后如实回到未测试。
