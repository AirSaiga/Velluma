# 16 · AI 共创第一优先级默认入口——设定工作区交互升级（2026-11-21）

> 状态：**施工完成，最终验收通过**（2026-11-21 主代理实测全绿：前端 vitest 648/68 文件、后端 1858、typecheck、build、启动器契约、git diff --check；真实模型提案质量与真实 Electron 体验**未人工验收**——见 §9 边界）。
> 前置：`15-conversational-settings-studio.md`（对话式设定工坊本体——协议/校验/采纳/单事务全在本批之前已落地，本批**零后端改动**）。
> 契约落点：`docs/agent/setting-chat.md` §9（前端入口契约）；施工叙事 `docs/incidents/setting-chat.md`。

## 1. 背景与问题

§41 落地的对话式设定工坊把「AI 共创」做成了世界/大纲/文风三页头部的**一个按钮 + 一个 Modal 弹窗**：

- 入口是「点开才有」的次级动作——传统手编视图仍是默认首屏，AI 共创是附加品；
- 弹窗形态天然是「临时窗口」：关掉即销毁现场（v-if），重开重跑 init；
- 与产品拍板的写作哲学（作者主导、AI 柔性共生、对话先行）不匹配——设定工作理应**默认就在对话里发生**，手编是精修兜底。

## 2. 拍板方案（用户决定）

**三页（世界/大纲/文风）默认首屏改为全页 AI 共创工作台（chat 模式）**；传统视图（活舆图/大纲板/文风档案）降级为**辅助视图**，通过 page 右上「回到 …」按钮与各域胶囊条「AI 共创」按钮双向切换。

- 默认模式常量 `DEFAULT_SETTINGS_WORKSPACE_MODE = 'chat'`（`features/setting-chat/engine/workspaceMode.ts`）——**用户拍板勿改回 manual**；
- 不持久化「留在传统视图」的偏好：每次进入设定页默认 chat（辅助视图内的手编草稿由 v-show 保留，见 §5）；
- 三域辅助视图标签：world=活舆图 / outline=大纲板 / style=文风档案（`AUXILIARY_VIEW_LABELS`，page 标题「AI 共创 · 域标题」）。

## 3. page/modal 双模式（一套交互逻辑）

`SettingChatContainer` 新增 `mode?: 'modal' | 'page'`（默认 modal 向后兼容，非法值经 `resolveChatSurface` 回落 modal）：

- **modal**：保持原 ModalShell 行为（遮罩/焦点陷阱/Esc 栈），存量调用面零变化；
- **page**：全页主工作台——普通 `section`/`h1` 文档流，无遮罩、无焦点陷阱、无 Esc 关闭，右上「回到{辅助视图}」按钮 emit `close`；
- 两种渲染面共用同一 `SettingChatWorkspace`（props/emits 纯展示组件）与 `useSettingChat` 状态机——**禁止两套交互逻辑**；布局类 `workspaceLayoutClass`（`scw-page`/`scw-modal`）只切 CSS，不分支模板逻辑。

## 4. 三栏会话/对话/提案工作区

`SettingChatWorkspace`（`presentation/`，纯 props/emits）：

- page 三栏：左 rail 会话列表（RecentConversations）／中栏对话（ConversationTimeline + AuthorComposer + 起步 chips）／右栏提案预览（ProposalPanel）；
- modal 保持弹窗原双栏（rail 顶部）；
- 响应式（CSS 容器查询 `container-type: inline-size` 分级降列）：page 宽裕三栏 → ≤1080px rail 变顶部横条 → 更窄单列整页滚动（窄屏单列时 `.scp-body` 整列滚动，内容不裁死）；
- a11y：各栏 `aria-label`（对话/提案预览/工作区），底部 `aria-live="polite"` 统一播报 busy/冲突/采纳结果（容器组装 `liveMessage`），错误条 `role="alert"`、空态 `role="status"`。

## 5. 现场与草稿保留（v-show，独立复核拍板）

三页对 `SettingChatContainer` 一律**始终挂载 + `v-show`**：

- `close` 只隐藏 UI（`chat.resetUiState()` + emit），**不重跑 init、不丢 AuthorComposer 未发送草稿**——返回主工作台续聊续写；
- 传统辅助视图同侧 `v-show="!settingChatOpen"`——地图/抽屉/表单草稿等组件状态全部保留（display:contents 不改变既有布局语义）；
- **切书才重建**：`:key="bookId"`——书隔离由组件重建保证，同书内切视图不重建。

## 6. 手编与共创的冲账防线

- **Outline**：`onSettingChatApplied` 先 `flushSave()` 冲掉未保存手编（防旧 draft 防抖自动保存覆盖刚采纳的大纲）；冲账失败**中止刷新**并提示「已中止刷新——请先处理页面上的未保存改动」（selectBook/reload 会用服务端大纲覆盖本地，强刷=静默丢手编）；成功再重取章节+故事线，编辑中章 draft 同步为最新大纲。
- **Style**：`onSettingChatApplied` 清防抖 + dirty 时先 `saveStyleCard()`；失败同律中止刷新并提示；成功再 `loadAll()` + 采纳池重取 + 章级作用域按该章生效卡重放编辑基底。
- **World**：采纳后刷新世界主数据 + 期待摘要 + 候选 + 真相层 + 书级字段，并广播 `world-refresh`。
- 从辅助视图切回主工作台（胶囊条「AI 共创」按钮）：Outline/Style 同样先 flushSave，失败不切（防草稿被后续刷新吞掉）。

## 7. 空会话起步 chips（只填不发）

- 空会话（无消息且不 busy/无 error）中栏展示「从这里开始：」分域 chips，每域 3 条作者语言示例（`STARTER_HINTS`）；
- **点击只 emit fill 回灌 composer 输入框，绝不代替作者发送、不触发任何 LLM 调用**（工程黑话不上屏，测试锁定不含 ref_key/JSON/schema/target/prompt/LLM/API）；
- composer placeholder 随域更具体（`composerPlaceholder`），均含「Enter 发送，Shift+Enter 换行」提示。

## 8. 安全与成本不变量（沿自 §41，本批强化）

- **未发送消息绝不调 LLM**：chips 只填不发；page 模式不自动发送任何消息；LLM 仍只在 `/messages` 端点被作者显式发送时调用；
- **未采纳零写入**：close/applied 只影响 UI 与刷新，业务表仍只经 apply 单事务；
- **后端零改动**：本批纯前端交互升级，无新端点、无 schema、无迁移。

## 9. 测试与验收

- 新增 `features/setting-chat/__tests__/workspaceMode.test.ts` 10 项纯函数测试：默认 chat/解析回落/模式往返/modal·page 归一与布局类/三域辅助标签与页面标题/起步 chips 三域各 3 条且无黑话/placeholder 随域分异；
- 终审补 1 项：`useSettingChat.test.ts`「在飞请求期间重复 init：busy 守卫直接返回，不再发请求（防 reload 竞态）」；
- 前端基线 637→**648 项（68 文件）**，后端 **1858 不变**（详见 `docs/testing-guide.md`）。

### 9.1 终审修复三处（随最终验收合入）

1. **首次 reveal 后 fitAll**（World）：活舆图在 page 模式下 v-show 隐藏期间首次渲染无尺寸，reveal 后 `nextTick` 补一次 `fitAll()` 收拢全图；此后不再干预（保住作者的 viewTouched/缩放）。
2. **Outline `is-chat` 去 padding 滚动**：大纲板根元素挂 `is-chat` 态类——chat 主台在场时传统视图容器去 padding 并修正滚动，避免 v-show 双层滚动残留。
3. **chip 重复 fill 与 init 竞态守卫**（SettingChatContainer/useSettingChat）：同一条 chip 第二次点击时 fillText 值不变、composer watch 不触发——onFill 先清空再回填保证重复点击也能填入；`init` 在在飞请求期间经 busy 守卫直接返回，防 reload 竞态重复发请求。

- **边界**：未做真实模型提案质量试用、未做真实 Electron 验收（page 三栏/响应式降列/v-show 现场保留以代码评审与纯函数测试锁定，不冒充真机验收）。
