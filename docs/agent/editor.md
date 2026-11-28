# 编辑器本体优化（领域档案）

> 2026-09-19 自 `docs/agent/nle-adf.md` 拆出（编辑器 TipTap 扩展与生成引擎零耦合，独立成档）；写作台/生成侧契约见 `docs/agent/nle-adf.md`。

编辑器自有的输入规范化、粘贴净化、查找替换与排版契约。全部为纯前端 TipTap 扩展层，不依赖任何后端端点。

## 中文标点规范化（`extensions/chineseTypography.ts`）

- 判据铁律=**只在中日韩上下文动手**（`3.5`/`1,000`/`Mr. Smith`/`Hello... world` 一律原样）。
- 输入侧 InputRules 打字即正：`...`→`……`、`--`→`——`、半角 `,.?!:;()` 前一位是中文时转全角、直双引号按段内左右引号数判开闭；正则一律**零宽后顾**（range 只覆盖标点本身，不重建前一个汉字的文本节点）。
- 批处理侧 `normalizeDocumentPunctuation`（⋯ 菜单「整理标点」，零 LLM/零 API Key，单事务一次 Ctrl+Z 反悔，**保留命中处行内格式**）。
- 两消费面共用逐字符单遍扫描的 `punctuationEdits`（**按位置升序返回是契约**——引号规则会先记右引号的账，不排会让拼接错位）。

## 粘贴净化 + 清除外来样式（`extensions/foreignStyles.ts`）

- `transformPastedHTML` 剥长相类样式 color/background/font-family/font-size（粗斜下划线等排版意图保留）。
- ⋯ 菜单「清除外来样式」治存量——**带预检**（区间内真有无外来标记）决定提示语；整篇清理靠 selectAll 后**必须还原原选区**（否则作者回正文一打字替换整章）。

## 查找替换

- `extensions/editorFind.ts`（插件：搜索态 + Decoration 纯视图命中高亮，未搜索零成本短路）+ `composables/useEditorFind.ts`（状态机）+ `presentation/EditorFindBar.vue`（纸面右上浮出单行条，Esc 走全局 Esc 栈不自行处理）。
- 块内扫描不跨段、原子节点占位挡住、跨文本节点命中位置映射走共享 `extensions/blockTextMap.ts`（与标点归一同一底座）。
- 替换逐条独立事务、全部替换单事务；跳转只移选区不抢焦点（**查找条开着时屏蔽选区浮窗**）；替换走 JSON 内容/裸 `tr.insertText`（字符串会被当 HTML 解析）。
- **关条焦点用 `ed.view.focus()` 而非 `commands.focus()`**（后者把 view.focus() 推迟进 rAF，窗口不可见时 rAF 被节流→焦点停在 body）。

## 排版

- `RichTextEditor.vue` 的 scoped `:deep(.ProseMirror)` 不重复声明 font-family/size/line-height——排版唯一权威= `--editor-*` token。
- `--editor-font-family` 栈底补 `SimSun`（栈里一个中文衬线都命中不到时，`“”…` 会被 Georgia 先抓走致字与标点对不齐）。

## 场景块 SceneBlock（故事画布·稳定场景身份，`extensions/SceneBlock.ts`）

- 形态 `<section data-story-node-id="稳定 UUID"><p>…</p></section>`：只是正文归属元数据（文字仍从 `Chapter.content_text` 读），由画布采纳/亲笔落稿写入；稿纸注册该扩展是为了让标识随输入/删除/撤销/自动保存/备份还原存活。契约唯一权威 `docs/agent/story-graph.md`「稳定场景身份」。
- `addAttributes()` **必须返回对象**（键=属性名）——返回数组会把属性名变成 `"0"`，稿纸一保存全书场景身份即被抹掉（2026-11-27 实机事故，见 incidents/story-graph.md）；规则级 `parseHTML.getAttrs` 显式带回 `{ storyNodeId }`。
- 粘贴（含同编辑器内复制）一律解包：`transformPasted` 把 slice 顶层 sceneBlock 捍为子块，`transformPastedHTML` 把 `<section>` 变 `<div>` 并剥 `data-story-node-id`（`stripSceneMarkersForPasteHtml` 纯函数）；复制场景必须走画布的「复制场景」命令（服务端分配新节点与新标识）。兜底 `appendTransaction` 发现重复标识时只保留第一个。
- 无 `data-story-node-id` 的 `<section>` 不解析为场景块（透明包装）；`defining: true` 段首 Backspace 不会把整场并进上一场。
- 画布内的单场景编辑器 `features/story-graph/presentation/SceneBlockEditor.vue` 复用 StarterKit/标点归一/粘贴净化，但不注册全局 `chapterEditorHandle`、不挂幽灵/卡舱/心跳。

## 稿纸 ↔ 故事画布入口

稿纸页右上角「故事画布」入口（`WorkspaceView.openStoryCanvas`）：离开前冲刷本章防抖保存并等待写库（画布按库内正文取基准哈希），记住本次工作形态供案头「继续写」恢复。契约见 `docs/agent/story-graph.md`。

2026-11-28 加固（故事画布第二轮实机抓出）：

- 旧失败保存**重试**走 `retrySaveWithCas`：先过客户端守卫 `isStaleRetryPayload`，再带 `base_content_hash`（`contentHash.ts` sha256，与后端 `content_hash` 同口径）让服务端做最终 CAS；409 `content_changed` → 清失败态、刷新正文、提示「没有覆盖新稿」，本地草稿保留（作者的打字不丢）。
- 本地草稿恢复 watch 改 `immediate`（从画布/别的页回到稿纸时 store 里章已选中，否则不触发）；草稿早于画布写入（`isStaleLocalDraft`：`lastExternalWriteOf(chapterId)` 非空且 ≠ 草稿）时对话框切「发现一份旧版本的本地草稿」，默认动作「保留画布版本」，恢复须明确选择覆盖。
- `composables/useConfirmDialog.ts` 的请求带发起组件 owner：组件卸载只收回自己发起的对话框。此前任意调用方卸载都 `cleanupAll`，会把别的组件正在显示的对话框按「取消」结清（画布→稿纸导航时恢复框被静默取消、草稿被丢）。

## 入口与对拍

⋯ 章节动作菜单「查找替换（Ctrl+F）/整理标点/清除外来样式」+ 快捷键速查表补 Ctrl+F。对拍 `extensions/__tests__/{chineseTypography,editorFind,foreignStyles}.test.ts`（34 项）。

选区工具条（M6）：`fixed` 浮层使用 `currentSelection.from/to → coordsAtPos` 活锚，resize／scroll 重算并钳位/翻转；`Alt+F10` 在正文与工具条间双向移动焦点。Esc 复用 `handleEscapeShortcut` 并注册全局 Esc 栈（打开入栈/关闭摘栈）：正文或工具条焦点都可关闭，window 捕获层的幽灵/走向舱/Dock 优先，一次只剥一层。工具条语义为 `role="toolbar" aria-label="选区操作"`，真实 Electron 验收见 `validate_writing_m6.py`。
