# 测试指南与「改码后更新测试」纪律

> 唯一权威：本文档管**测试怎么写、放哪里、怎么跑、改完代码后要更新哪些测试**。
> 各模块行为契约的对拍单测条目散见 `AGENTS.md` 各节（如「同一把尺子」fingerprint 对拍），那些条目声明**行为契约**，本文档声明**测试纪律**——冲突时以 AGENTS.md 的契约条目为准并在两处同步。
>
> 建立日期 2026-09-15（全量测试补全批，见 §6）；维护规则：**每次改测试基建（配置/目录约定/运行命令）必须同步本文档。**

---

## 1. 当前覆盖面（2026-11-30 基线）

| 面 | 数量 | 运行方式 |
|---|---|---|
| 后端 pytest | **2153 项** | `.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q` |
| 前端 vitest | **1048 项**（120 文件） | `cd frontend && npm run test` |
| 前端类型 | vue-tsc 零错 | `cd frontend && npm run typecheck` |

- 2026-11-30 基线追加（**架构收敛第二轮：生产不可达项清零**）：前端 1052/121→**1048/120**，删除 `StorySceneBoard.vue`、`mapResize.ts` 及其 4 个仅保护死模块的测试，useStoryGraph 的旧 openScene/detail 状态同步移除；另删 66 行纯透传 ChapterEditor 包装和 5 组零引用辅助导出。全量 vitest、vue-tsc、生产构建通过。后端 **2153** 不变：generation/workflows/context/rag/text_surgery 包根 re-export 收敛为模块索引，删除零消费 `calculate_time_decay_score`；memory/stitch/optimization 定向 **128 passed**，全量 pytest 通过。两端非测试生产不可达项均为 0（前端 `vite-env.d.ts` 环境声明除外）。新增 `scripts/check_architecture_contract.py` 并接入 CI 阻断，锁退役文件回潮、归档 import、字面量 `__all__`、presentation 分层、backend 打包过滤与现行模块地图；本地 **6/6 PASS**。随后将 `isStaleRetryPayload` 与粘贴场景净化各收敛为一个正典，定向 **11 passed**，全量前端基线不变。

- 2026-11-30 基线追加（**架构收敛批次 3A**）：后端 2144→**2153**（+9：`services/context/test_worldview_text.py` 锁空值、历史 global_sys、items/旧 dict/字符串/JSON 容错、截断与尾注）。世界观文本从 ADF setting_resolver 迁到 context，adaptive 直用、ADF 兼容转出口不变；新测试 + ADF + stitch 定向 **135 passed**，全量 pytest 通过。离线 `electron-builder --dir` 产物核验 resources/backend **313** 文件，运行入口齐全，`_deprecated`/测试/`__pycache__`/`.pyc` 均为 0，app.asar 无第二份 backend；未启动 Electron 或真实模型。

- 2026-11-30 基线追加（**架构收敛批次 2A**）：前端 1047→**1052/121**（`useGenerationSession.test.ts` 4→9，改锁旧 `velluma:gensess` 快照零读写、章节绑定清 error 与幽灵瞬态复位、旧公开字段移除、adaptive 激活/退出）。生成会话 910→570 行，旧 stage/快照/作者拍与恒假分支删除；全量 vitest、vue-tsc、生产构建通过。后端 **2144** 不变：world-state 两个消费者直连 schemas 后删 shim，refine_draft 直连 workflows.refining，generation 二传手与两个无消费 expand_* 删除；定向 **7 passed**，全量 pytest 通过。

- 2026-11-30 基线追加（**架构收敛首批 + 本地台账路径修复**，模块地图 `docs/architecture-current.md`）：后端 2139→**2144**（+3：`routes/chapter_generation/adaptive/test_ledger_paths.py` 锁 collab/opening-card 默认项目根 data 与 `VELLUMA_DATA_DIR` 覆盖；修复拆包后误写 `backend/data/`）。删除空 `backend/config`、两个零消费 prompt、35 个不存在的 `__all__` 名，旧 world-state prompt 移入 `_deprecated`；prompt + formatting 定向 **102 passed**，路径/清空/读者清单/备份定向 **19 passed**，后端全量 **2144 passed**。前端删除 6 个零引用 barrel 与 31 个退役类型，未增删测试；含在途改动后的全量基线为 **1047/121**，vue-tsc、生产构建、`git diff --check` 通过。模块职责与保留原因见现行地图，ADF/short_story/旧实体不因无 UI 被误删。未连接真实 DB、未调用真实 LLM。

- 2026-11-29 基线追加（**当前场总括 / 推进与三种写作范围**，设计 `docs/design/story-canvas-scene-progression.md`，契约 `docs/agent/story-graph.md`「当前场三种写作范围与步骤进度」）：后端 2104→**2139**（+35）——`services/story_graph/test_progression.py` 16（approved 连续前缀 / 当前步 / 剩余 / 目标对拍 / 篇幅分配 / 旧候选快照按整场）、`test_scene_blocks.py` +3（场景内文追加保留前缀且只追加一次、空内文、缺失/重复拒绝）、`test_candidates.py` +14（write_step 首步与第二步只追加一次、write_remaining 追加本批且前缀不变、范围 409 守卫（无步骤/无已确认步骤/在飞候选/全写完/已认可）、单步修订继承范围不重复拼接且提示仍带真实步号、单步预算 120 与 prompt 预算、候选后进度推进或步骤改动拒绝且正文不动、单步取消晚到丢弃、亲笔确认不跳步/不改正文/不伪造进度、accepted 步骤改删排 409、重拆步骤保留前缀、进度不可信阻断与显式修复、直接认可整场不伪造逐步进度）、`test_proposals.py` +1（已有进度只重排剩余步骤）、`routes/test_story_graph.py` +1（三种范围 HTTP 全链：服务端推导目标、单步/剩余采纳、认可后 409）。前端 1029/120→**1044/121**（+15）——新增 `__tests__/progression.test.ts` 11（序列 / 范围 / 候选范围文案 / 可用性与作者语言原因 / 旧候选按整场 / 生成阶段与采纳通知）、`composables.test.ts` +2（创建前上报 scope、等待期间 `creatingScope` 可见、单步/剩余采纳通知；认可前冲刷把「从未改过/已保存」视为成功、冲突不静默通过）、`copyWriting.test.ts` +1（失败重试继承范围、部分场景按新方向继续）、`workspaceDensity.test.ts` 改为左栏 340px + 正文右栏 / 中窄屏保活抽屉 / Esc 全局栈让位与焦点返回契约、`storyBeatRail.test.ts` 改为纵向步骤列表 + accepted 锁定 + 新事件。全量实测后端 **2139**（退出码 0）、前端 **1044/121**、vue-tsc、生产构建、`git diff --check` 通过。真实 Electron 隔离数据 + mock 模型验收 **39/39**（宽屏左栏/正文、整场/当前步/剩余范围、取消、单步候选改写、亲笔进度零正文改动、只追加不重复、认可整场不自动下一场、刷新一致、窄屏抽屉/Esc/焦点、深色、200% 缩放、控制台零错误、隔离书删除后 404，未读取真实 Key），证据 `data/acceptance/scene-progression-2026-11-29/` 本地留存。

- 2026-11-29 基线追加（**步骤详情卡排版收口**，作者截图反馈：340px 左栏里「‹ › 改 去掉 收起」与标题抢宽，标题折行、类型 / 状态各占一行、说明被挤成每行 6 字且右侧大片空白；同一句「这一场还有草稿没处理」在推进区与面板底部各出现一次）：纯 presentation，后端 **2139** 不变。`storyBeatRail.test.ts` +1 锁头部可换行 + 标题列 220px 下限、类型 / 状态成组、说明为头部之外的整行阅读块、同一句阻断原因不重复（`repeatsProgressHint`）；进度提示里的「只确认写作进度…」只在「这一步我已亲笔写好」真实可用时出现。前端 1044→**1045/121**；全量 vitest、vue-tsc、生产构建、`git diff --check` 通过。真实 Electron 隔离数据 + mock 模型量测 **19/19**（340 左栏 / 360 抽屉：标题列 223 / 244、说明整行 3 行 / 2 行、5 个操作同行右对齐、阻断原因只出现 1 次、零横向溢出、控制台零错误、隔离书删除后 404），证据 `data/acceptance/rail-beat-detail-2026-11-29/` 本地留存。

- 2026-11-29 基线追加（**当前场左栏长文本视觉层级续修**）：总括 / 推进 / 画面参考改为 14px 内边距的独立区域，方向摘要改上下阅读块，目标 / 人物 / 约束 / 篇幅改定义列表，去掉推进重复标题并压缩空步骤说明；左栏 320→340px。仅 presentation 与视觉契约测试调整，前端总数仍为 **1044/121**，全量 vitest、vue-tsc、生产构建、`git diff --check` 通过；真实 Electron 长文本视觉验收 `rail-visual.cjs` **10/10**（上下方向块、区域留白、单推进标题、空步骤、画面默认折叠、宽 / 窄零横向溢出、控制台零错误），隔离书删除后 404。证据 `data/acceptance/scene-progression-2026-11-29/rail-*` 本地留存。

- 2026-11-29 基线追加（**异步回填念头也必须立即自适应**，作者截图反馈：长念头仍卡在 rows 高度，除非重启）：根因是自定义指令 `mounted` 先于 `v-model` 写入初值，首量后没有第二拍修正；`updated` 只管后续输入。`shared/utils/autogrow.ts` 在挂载后 `nextTick(() => fit(el))`，`autogrow.test.ts` +1 锁晚写初值，前端 1028→**1029/120**；全量 vitest、vue-tsc、生产构建、`git diff --check` 通过。真实 Electron 隔离书（创建后立即删除、零模型调用）复现并验证：新建页输入 235 字=208px；画布回填修复前 103px / 实际内容 228px，修复后 230px 完整显示；追加至 268 字后 256px，无需重启。证据 `data/acceptance/autogrow-live-2026-11-29/` 本地留存。
- 2026-11-29 基线追加（**念头首屏建议不再遮挡念头**，作者截图反馈：绝对定位的建议区与输入条覆盖长念头）：纯前端，后端 **2104** 基线不变。`showStartScreen` 下改为「念头 → 建议 → 输入条」的单一根滚动内容流，建议与输入条脱离 absolute 浮层，建议宽度 760→960px；无建议时首屏仍安全居中，有建议时自然撑高，AI 返回后自动露到 sticky 顶栏下并尊重减少动效；故事地图浮层与视口不变。`startCompose.test.ts` +1，前端 1027→**1028/120**；全量 vitest、vue-tsc、生产构建、`git diff --check` 通过。真实 Electron 几何核对 **13/13**（1440×900 / 760×700：念头与建议、建议与输入条均无交叠，无横向溢出，滚到底输入条完整可见）；证据 `data/acceptance/start-flow-2026-11-29/` 本地留存。
- 2026-11-29 基线追加（**念头首轮是开篇，不是下一步**，作者截图反馈：只有念头、尚未决定怎么开始时，界面与模型都误按续写处理）：后端 `test_proposals.py` +1，锁 `opening=true/false` 两套提示词——首轮每个候选都能独立作为第一场、彼此并列、不虚构已有开场、不快进到后续情节，已有已写场景才保留下一步与「为什么接得上」；前端 `copyWriting.test.ts` +1，锁 `NextScenesResult.opening` 接入首屏 / 建议卡 / 输入条，`scenes_written=0` 时含生成中与重试均显示「想开篇 / 可以这样开篇 / 选定这个开篇」，有已写场景后恢复「想下一步」。全量实测后端 **2104**、前端 **1027/120**、vue-tsc、生产构建、`git diff --check` 通过；模型调用全部 mock，提示词契约通过不等于真实模型成稿质量验收。
- 2026-11-29 基线追加（**念头输入框自适应高度**，作者反馈截图：500 字的念头只露出三行半 + 内部滚动条）：纯前端，后端未改。`vAutogrow` 由 `features/world/presentation/autogrow.ts` 迁入 `shared/utils/autogrow.ts`（world 四个详情抽屉改 import；指令补「只有宽度变化才重排」的 ResizeObserver 与 `unmount` 断开）；空作品首屏与新建页的念头输入框改用 `v-autogrow`：`rows` 只作下限、`max-height: min(52vh, 420px)` 之后才内部滚动、`resize: none`（手动拖拽与自动量高互相覆盖）、flex 列里 `flex: none`（否则量好的高度被挤回三行）；首屏 `justify-content: safe center` + `overflow-y: auto`，放不下时从顶部滚动而不是裁掉标题。前端 1019→**1026**（118→**120 文件**，+7：`shared/utils/__tests__/autogrow.test.ts` 3 锁内容高度 / 上限回滚 / 无上限，`features/story-graph/__tests__/startCompose.test.ts` 4 锁两处念头输入口径与共享件单份）。全量实测前端 **1026/120**、vue-tsc 通过；真实样式单页渲染（Electron 载入 `style.css` + SFC scoped 样式，1225×808）核对：120 字念头由「裁到三行半」变为整段可见、475 字 14 行整段可见且按钮仍在视野内、760×700 窄窗回到上限内滚动且首屏可滚。证据 `data/acceptance/autogrow-premise-2026-11-29/` 本地留存。
- 2026-11-29 基线追加（**题材调研取巧：榜单骨架 + 详情页**，事故 `docs/incidents/story-graph.md` 同日傍晚条，契约 `docs/agent/topic-inspiration.md` §调研链 2/4）：后端 2099→**2103**（+4，`services/generation/test_topic_research.py`）：榜单内嵌 JSON 取名次 / 在读数 / 连载态、详情页取书名 / 标签 / 简介、详情页被混淆则丢弃该书、`_fetch_board` 还原榜单（含「在读」与标签出现次数）、6 小时缓存命中后零请求、假 `httpx.AsyncClient` 下「榜单排 S1」与「榜单整条丢弃只剩 RSS」两条路径。全量实测后端 **2103**（退出码 0）。前端未改未重跑（**1019/118** 基线不变）。真实联网只读复验：22 请求 / 1.6–1.8 秒，男频新书榜前十「西方奇幻 10、穿越 8、异世大陆 6、系统 5」，女频新书榜前十「古风世情 10、古代言情 10、穿越 5」，两条榜单来源 0 私用区码位；未调用真实 LLM。
- 2026-11-29 基线追加（**题材调研字体混淆收口**，事故 `docs/incidents/story-graph.md` 同日 17:08 条）：后端 2094→**2099**（+5，`services/generation/test_topic_research.py`）：私用区 / `U+FFFD` 清洗、字体混淆榜单整条拒绝、RSS 摘要成段私用区被丢弃、假 `httpx.AsyncClient` 下四个榜单全丢只剩可读 RSS 且编号连续、模型返回文本兜底剔除；全量实测后端 **2099**（退出码 0）。前端未改未重跑（**1019/118** 基线不变）。真实联网只读复验：四个番茄榜单全部按「字体混淆」拒绝，剩 6 条可读来源、摘要 0 私用区码位，未调用真实 LLM。
- 2026-11-29 基线追加（**本地变更审查收口**）：后端 2093→**2094**（+1：`services/world/test_terrain_assets.py` 用 Pillow 实际解码无损 WebP，锁海洋 / 接缝 / 南极 alpha 像素回归；Pillow 是地形生成器可选依赖，未安装时跳过）；前端 **1019/118** 不变——首帧 Light 兜底与 `--bg-primary` 对齐，`useTemporalEdges` 的 Promise 断言显式 `await`。`albedo-neutral.png` 5.10MB 迁移为无损 `albedo-neutral.webp` 1.36MB，生成器锁保存前后 RGBA 逐像素一致；备份注释统一 41 张表，故事画布五模型补入 `models.__all__`。
- 2026-11-29 基线追加（**创建前题材灵感调研**，roadmap §65，契约 `docs/agent/topic-inspiration.md`）：后端 `test_topic_research.py` +5 / `test_inspiration_research.py` +2，搜索与 LLM 全 mock，全量后端 **2093**（退出码 0）；前端新增 `topicInspiration.test.ts` 4 项，锁草稿长度、入口、采纳不建书、来源安全。全量前端 **1019/118**、vue-tsc、生产构建通过；真实联网只读取得 9 条来源，Electron mock 10/10。注意 Electron `executeJavaScript` 返回复杂对象时须页内 `JSON.stringify` 再解析，不能返回 DOM / 函数。追加实机 405 事故后，`errorText` 补「Method Not Allowed / 405 → 重启或更新后端」归类；新增后端路由必须对运行中实例查 OpenAPI 或发零模型副作用探针，不能只靠 pytest。原创性检查追加 6 个后端用例：相同书名 / 长段照抄 / 轻插入 ngram / 通用短标签不误伤 / 同批重复 / 响应 schema；Electron 扩至 12/12，锁卡片实际比对数与「不等于全网查重」边界。单源换皮再 +3：三来源专有词簇拒绝、少来源不误启、通用词与跨源组合通过；定向累计 16 项。
- 2026-11-29 基线追加（**新作入口统一与旧短篇前端退役**，roadmap §64）：案头唯一「新建作品」→ `/story-create`，短篇 / 长篇与建书建章建图编排归 `StoryCreateView`；删除旧短篇 `features/short-story/` 5 个测试文件共 66 项、旧路由 / 前端 API / 作品管理入口及画布旧短篇导入。`canvasEntry` 改锁唯一 testid、无快速创建与旧路由，`workKind` 改锁统一创建页类型提交，`legacy` 收回大纲单用途，`settingsCardContract` 移除已删旧表单断言。全量实测前端 **1015/117**、vue-tsc、生产构建通过；后端未改，作品类型 + 故事画布定向 **11 passed**。真实 Electron 只读 / 取消路径 **12/12**（证据 `data/acceptance/creation-refactor-2026-11-29/`），未调用真实模型，未创建或修改用户书籍。
- 2026-11-28 基线追加（**短篇单篇与长篇分章**，设计 `docs/next-phase/22-story-canvas-interaction-simplification-review.md` §13）：后端 2075→**2077**（+2：`routes/test_book_work_kind.py` 类型创建/更新/校验 + 旧 run 识别与显式选择保留）；前端 1076→**1081**（121→**122 文件**，+5：`workKind.test.ts` 4 + `displayModel.test.ts` 类型 1）。全量实测后端 **2077**（退出码 0）、前端 **1081/122**（退出码 0）、vue-tsc、生产构建、`git diff --check` 通过。真实 Electron **57/57**：新版短篇写入 `work_kind=short_story`、顶栏单篇正文、无第 N 章/章节目录/稿纸、切到长篇恢复章节视图、再切回短篇、既有？号与编辑回归，控制台零错误，隔离书删除后 404。证据 `data/acceptance/story-canvas-copy-help-2026-11-28/` 本地留存。
- 2026-11-28 基线追加（**作者文案与？号帮助**，设计 `docs/design/story-canvas-copy-and-help.md`）：前端 1070→**1076**（119→**121 文件**，+6：`components/__tests__/helpHint.test.ts` 2 锁悬浮/聚焦/点击/Esc/点外与 ARIA，`copyWriting.test.ts` 4 锁直白动作、完整状态、？号规则及模型提示词同义）。全量实测前端 **1076/121**、vue-tsc、生产构建、`git diff --check` 通过；后端提示词定向 **22 passed**。真实 Electron 隔离 mock **53/53**：完整说明、Esc 只关？号并回焦、当前场不随之关闭、键盘到？号、点外关闭、实时批注零请求、撤销、窄窗与深色，控制台零错误，隔离书删除后 404。证据 `data/acceptance/story-canvas-copy-help-2026-11-28/` 本地留存。
- 2026-11-28 基线追加（**当前场视觉降噪**，设计 `docs/next-phase/22-story-canvas-interaction-simplification-review.md` §11）：纯 presentation，后端未改未重跑。前端 1067→**1070**（118→**119 文件**，+3：`visualCalm.test.ts` 锁单行方向摘要、文字步骤导轨、候选元信息压缩与独立正文纸面）。全量实测 **1070/119**、vue-tsc、生产构建通过；真实 Electron 隔离 mock **49/49** 仍全绿，候选编辑器首屏位置由 475.7px 前移至 417.1px，实时批注零请求、撤销、窄窗、深色与控制台零错误，隔离书删除后 404。证据 `data/acceptance/story-canvas-visual-calm-2026-11-28/` 本地留存。
- 2026-11-28 基线追加（**当前场中央聚焦 UX**，设计 `docs/next-phase/22-story-canvas-interaction-simplification-review.md` §10，原型 `docs/design/story-canvas-focus-mock.html`）：纯前端 + engine 纯函数，后端未改未重跑。前端 1057→**1067**（116→**118 文件**，+10：workspaceDensity 4 + storyBeatRail 4 + annotations 5；原 workspaceDensity 3 项改写为聚焦契约）。全量实测 **1067/118**、vue-tsc、生产构建、`git diff --check` 通过；真实 Electron 隔离 mock **49/49**：中央同屏、地图 DOM/视口保留、步骤单详情与固定提纲、逐字段保存、唯一主行动、实时批注零请求、返回编辑与撤销、键盘、窄窗、深色、控制台零错误，隔离书删除后 404。证据 `data/acceptance/story-canvas-focus-ux-2026-11-28/` 本地留存。
- 2026-11-28 基线追加（**当前场信息密度续修**，设计 `docs/next-phase/22-story-canvas-interaction-simplification-review.md` §9）：纯 presentation，后端未改未重跑。前端 1054→**1057**（115→**116 文件**，+3：`workspaceDensity.test.ts` 锁三档 Dock 宽度与窄窗、写后核对默认折叠及可访问性、忽略后计数、步骤动作/画面按需展开且编辑能力不删）。全量实测前端 **1057/116**、vue-tsc、生产构建通过；真实 Electron 隔离 mock `run-editability.cjs` **48/48**，实测方向 / 展开 / 正文 460 / 640 / 860px、候选正文首屏可见、对账展开操作、画布视口不变、键盘、1000px 全宽抽屉、深色与控制台零错误，隔离书删除后 404。证据 `data/acceptance/story-canvas-density-2026-11-28/` 本地留存。
- 2026-11-28 基线追加（**故事画布交互减负期**，设计 `docs/next-phase/22-story-canvas-interaction-simplification-review.md` §7 三条，契约 `docs/agent/story-graph.md`、事故 `docs/incidents/story-graph.md` 第三轮）：后端 2073→**2075**（+2：`test_graph_service.py::TestUpdateNodeFields`——标题空取事件短句、`target_chars` 0/None 存 None 自动、指定↔自动往返、只改出场人物独立成立；`test_story_graph.py`——`GET /story-nodes/{id}/text-candidates/progress` 空闲/在飞阶段与调用数/404；`test_structure.py` 改锁 `clean_target_chars` 自动语义）。前端 1034→**1054**（114→**115 文件**，+20）：`detailForm.test.ts` 17（任一字段单独修改都算脏——含此前漏掉的出场人物 / 保留点 / 暂不写出 / 篇幅；多行字段解析后比较；篇幅自动不传数字、上屏不用 0；画面字段独立）+ `canvasEntry.test.ts` +3（单屏工作区：场景层与独立表单移除、三步在 Dock、分镜画面入口映射；可编辑性：全部字段进脏检测、精细控制默认折叠、每项留空后果文案、建议改一句含变化与过时说明、展开就地编辑；顶栏「更多」与「本章需检查」胶囊、生成阶段与调用次数、进度轮询）。全量实测后端 **2075**、前端 **1054/115**、vue-tsc、生产构建、`git diff --check` 全绿。真实 Electron 新增 `run-editability.cjs` **43 项**（新建故事直进画布且书名取自起点、建议 AI 说明默认折叠、「改一句」含变化 + 过时说明 + 按改过的方向确认、方向默认三字段、精细控制默认折叠、每项留空说明、篇幅自动不显示 0、逐字段改→保存→API 对拍 10 项、标题留空取事件短句、指定 1200↔自动、方向→展开→正文画布 DOM 同一且视口不变且无场景层、AI 展开就地改并保留、已写入步骤就地改、加一步、生成阶段「正在写正文 / 正在核对」与调用次数、用量两次各记 1、键盘 Shift+Tab 回页签 + Enter 切换、窄窗无溢出、深色）；回归：主旅程 36→**39**（新增打开展开步时画布视口不变）、第二轮 57 + 真实重启 4、全键盘 5、视觉矩阵 8 全过。**验收脚本坑（补充）**：保存按钮在 busy 时立刻禁用——等待「禁用」会把未落库当已保存，要等 changes 请求真正发出（页面挂 fetch 探针计数）；`executeJavaScript` 返回 DOM 元素会报「An object could not be cloned」，条件一律布尔化。
- 2026-11-28 基线追加（**「模型与 API」配置界面任务结构重做**，事故 `docs/incidents/settings-model-api.md`，期次 roadmap §57）：后端 2072→**2073**（+1：`routes/test_system_model_test.py`——`/system/test-model` 的 `model_info.reasoning_error / creative_error` 完整回传各槽位失败原文、合并 message 旧格式不变、向量未配置不算失败，LLM 全 mock）。前端 1012→**1034**（112→**114 文件**，+22）：`components/api/__tests__/modelSlotStatus.test.ts` 10（未配置 / 跟随写作模型 / 已配置未测试 / 通过 / 失败 / 已变更待重测的推导与版本绑定、失败原因点名模型、旧后端 message 兜底解析、页脚摘要）+ `components/__tests__/apiSettingsLayout.test.ts` 9（静态契约：双卡总览先于编辑区、默认精简 + 明确展开 + 出错自动展开、页脚无结果墙、保存错误指到角色、ModalShell / 未保存确认 / 预设安全网 / 保存并测试同源不丢）+ `shared/utils/__tests__/errorText.test.ts` +5（402 余额不足先于 429、lane 点名分析/写作模型、`insufficient_quota` 仍额度、`describeErrorText` 技术原文归类）。全量实测后端 **2073**、前端 **1034/114**、vue-tsc、生产构建、`git diff --check` 全绿。真实 Electron `run-settings.cjs` **31 项**（隔离数据目录 + mock 连接测试：总览/切换/草稿不丢/默认精简与展开/保存/预设/测试成功与 402 失败/待重测/关闭确认/重开/高级选项回归/键盘/1093 窄窗/深色/故事画布 402 文案点名模型），回归：故事画布主旅程 38、第二轮 57 + 真实重启 4。证据 `data/acceptance/story-canvas-2026-11-27/settings-*.png`、`settings-result.json`。**Electron 验收脚本注意（补充）**：`model_config.json` 不随 `VELLUMA_DATA_DIR`——验收后端必须先把 `mc.CONFIG_PATH` 改到隔离目录并落空配置（控制端点 `/_acceptance/reset-model-config`），顶栏「模型与 API」按钮只有图标要按 `aria-label` 找，两个编辑卡 `v-show` 常驻时输入框要限定在可见 `.slot-pane[aria-label=…]` 内。
- 2026-11-28 基线追加（**故事画布 R1 第二轮：按主代理独立复测补齐退出门**，契约 `docs/agent/story-graph.md`、事故 `docs/incidents/story-graph.md`）：后端 2065→**2072**（+7）——`services/story_graph/test_graph_context.py` 1（公开实体按本场简介点名进实体块、私有只走 secrets、Canon 规则、同源预览）+ `routes/test_story_graph.py` +4（按幂等键取消含「取消先于创建」意图；一书一权威闸：书级/章级大纲、设定工坊大纲域、旧短篇 6 条写入口 409 且非结构字段照常；章保存 `base_content_hash` CAS）+ `services/adaptive/components/test_post_process.py` 2（软约束 list/dict 不让审阅崩）。前端 994→**1012**（109→**112 文件**，+18）——`legacy` 4 / `check` 7 / `chapter-editor/contentHash` 3（与后端 sha256 同口径、过期草稿判定）/ `composables` +2（在飞生成按幂等键取消）/ `canvasEntry` +2（只读态、真实检查、重试 CAS 静态契约）。全量实测后端 **2072**、前端 **1012/112**、vue-tsc、生产构建、`git diff --check` 全绿；真实 Electron 第二轮：`run-round2.cjs` PHASE 1 **57 项**（旧大纲/旧短篇只读 + 导入 + 服务端闸、旧章绑定、两章独立路径与目录状态、mock 调用日志证明的 prompt 边界、本章检查真实运行（正文不足→未运行 / 216 字→AI 审阅 + 必达情节覆盖）、模型设置入口、改向→需复核、重排 + CAS 冲突、取消晚到、稿纸保存失败→旧重试被拒→旧草稿默认保留画布版本、键盘）+ PHASE 2 **4 项**（**真实重启后端**后遗留 generating 显示中断、不自动续跑、零模型调用、删书 404）；`run-keyboard.cjs` **6 项**（只用 Tab/Enter/insertText 完成新建→念头→起点建议→选定→写→收下）；`run-visual.cjs` **8 项 × 系统缩放 1/1.5/2**；主旅程 `run.cjs` 36→**38 项**（加入从画布真实运行本章检查）。实机抓出并修复 13 项真实缺陷（见事故档案第二轮，含存量 `useConfirmDialog` 卸载误取消、`post_process` 审阅崩溃、取消不可达、深链切章被弹回）。证据 `data/acceptance/story-canvas-2026-11-27/` 本地留存，隔离书删除后 404，未读取真实 Key。**Electron 验收脚本注意（补充）**：mount 的子应用不跑 lifespan（`root.router.lifespan_context = app.router.lifespan_context`）；方向键键码用 `Left/Right/Up/Down`，原生按钮的 Enter 要补 `char` 事件；Electron `minWidth/minHeight` 是 CSS 像素，缩放矩阵不要把窗口缩到产品支持范围外。
- 2026-11-27 基线追加（**故事画布完整创作版 R1 核心旅程**，设计 `docs/next-phase/21-story-canvas/`，契约 `docs/agent/story-graph.md`）：后端 1975→**2065**（+90）——`services/story_graph/test_scene_blocks.py` 21 + `test_structure.py` 17 + `test_graph_service.py` 26 + `test_candidates.py` 12 + `test_proposals.py` 10 + `routes/test_story_graph.py` 4（真实 SQLite + mock LLM：场景块解析/追加/插入/替换/移动/拆合/净化、正式路径边与两端均 approved、多起点/成环只报歧义、changes 事务（确认方向接线到路径末尾、改接时下游连线一并退回候选、删除两决定、重排/拆合/复制的 Chapter CAS、亲笔落稿、归属重绑）、一致化（丢失/重复/嵌套/亲笔→draft）、候选 write/tighten/expand/rewrite 不改正文、对账证据必须是正文子串、超预算压缩重试、取消晚到丢弃、重启 interrupted、apply 三重基准与中间插入落点、建议不落图/起点建议/重大转折、导入旧大纲与旧短篇、导出净化、路由全链与用量记账）；`test_book_archive.py` 并入五表原 ID 往返与正文标识对拍、`test_db_sqlite.py` 表数 42。前端 946→**994**（102→**109 文件**，+48）——`graph` 10 / `layout` 7 / `sceneBlocks` 7 / `writeEpoch` 4 / `composables` 11 / `storyGraph.api` 4 / `canvasEntry` 5（状态徽标与唯一主行动、候选分支分组与孤儿、摆放/视口/连线几何、阅读切分与粘贴净化、请求纪元与 Chapter 级写入 Epoch、图状态/候选/建议/亲笔落稿的晚到丢弃与冲突重试、API 契约、路由与入口静态契约）。全量实测后端 **2065**、前端 **994/109**、vue-tsc、生产构建、`git diff --check` 全绿；真实 Electron（隔离数据目录 + mock 模型）主旅程 36 项 + 视觉矩阵 8 项（Light/Dark × 1440×900 / 1093×700 × 减少动效）通过，实机抓获并修复 15 项真实缺陷（`docs/incidents/story-graph.md`），证据 `data/acceptance/story-canvas-2026-11-27/` 本地留存，隔离书删除后 404，未读取真实 Key。**Electron 验收脚本注意**：本会话环境带 `ELECTRON_RUN_AS_NODE=1` 须先移除；脚本放 `data/acceptance/` 时 `require('electron')` 解析不到，需临时复制进 `frontend/`；页面未加载时 `capturePage()` 会永久挂起。
- 2026-11-27 基线追加（**短故事剧情地图工作台**，设计 `docs/next-phase/19-story-map-workbench-mvp.md`）：后端 1938→**1975**（+37）——场景内容卡归一/偏移/局部修订状态与 HTTP 全链；前端 910→**946**（98→**102 文件**，+36）——`storyMap` 23 + `useSceneRevision` 10 + `contentCardItem` 1 + `shortStoryWorkbenchView` 2。覆盖四类内容卡与 beats 回退/同步、方案编辑、原文码点偏移、revise 不改正文、候选后改稿 409、重复采纳、放弃与偏移/字数/hash 更新。主审实机补修 Boolean prop 默认致内容卡不可点，以及路由复用时短篇工作台不按 bookId 重载两项真实缺陷。全量实测后端 **1975**、前端 **946/102**、vue-tsc、生产构建、`git diff --check` 全绿；真实 Electron 验收：四类卡、编辑保存、原文定位、候选对照、采纳与放弃、切书加载、后续偏移和重检提示，证据 `data/acceptance/story-map-2026-11-27/` 本地留存，隔离测试书删除后验证 404，未调用真实 LLM。
- 2026-11-27 基线追加（**先后约束与明确时间录入**，设计 `docs/next-phase/18-temporal-constraints-input.md`，契约 `docs/agent/world.md` 同名节）：后端 1893→**1938**（+45）——`services/world/test_temporal_edges.py` 12 + `routes/test_event_edges_route.py` 19 + `routes/test_event_time_precision_route.py` 14；前端 854→**910**（93→**98 文件**，+56）——`temporalEdges` 10 / `timePrecision` 10 / `useTemporalEdges` 11 / `temporalEdgeEntry` 14 / `quickCaptureTimePrecision` 11。覆盖 before/after 同义规范化与幂等、二/三元环 409、书级隔离、删边、Create/Update 合并精度校验、撤销恢复约束与切书竞态。主审补修事件 DELETE 越书防护、约束错误文案中文化、收拢提示用当前开始日、存量 null/unknown 编辑不迁移。主代理实测：后端全量 **1938**、前端全量 **910/98**、vue-tsc、生产构建、`git diff --check` 全绿；真实 Electron 七项验收通过（规范化创建、事实检查命中、删除后空态、成环 409、区间保存、当前开始日收拢、控制台清洁），证据 `data/acceptance/temporal-constraints-2026-11-27/` 本地留存，测试书删除后验证 404，未调用真实 LLM。
- 2026-11-26 基线追加（**可校验叙事事实层 MVP**，设计 `docs/next-phase/17-verifiable-narrative-facts-mvp.md`，契约 `docs/agent/world.md`「事实检查」）：后端 1862→**1893**（+31）——`services/world/test_fact_check.py` 23 项 + `routes/test_fact_check_route.py` 8 项，真实 SQLite 覆盖引用/跨书、时序自指与环、明确时间冲突、unknown 不误报、死后明确行动、superseded/候选隔离、空世界、重复只读及 HTTP 全链；前端 823→**854**（90→**93 文件**，+31）——`factCheck.test.ts` 13 + `useFactCheck.test.ts` 7 + `factCheckEntry.test.ts` 11。主代理审查补修旧代时序自指先排除防 500、`birth.parent_ids` 引用与非标准未知精度日期兜底。主代理实测：后端全量 **1893**、前端全量 **854/93**、vue-tsc、生产构建、世界定向 **286**、`git diff --check` 全绿。随后完成**真实 Electron 八项验收**：空世界、重复只读、冲突+unknown、WorldFocus 事件定位、重开一致、失败态、重试、控制台清洁；实机抓出英文 `Failed to fetch` 直显，已复用 `formatGenerationError` 中文化并无数量变化地复测全绿。证据 `data/acceptance/fact-check-2026-11-26/` 本地留存不入库；隔离测试书删除后验证 404，未调用真实 LLM。
- 2026-11-25 基线追加（世界页 **3D 全息投影装置**：用户明确「把目标定位3D全息投影的感觉」）：数量 **823 不变**（90 文件）——`worldTerrainScene.test.ts` 改锁 42 山高、地形/故事点共享 `HOLOGRAM_BASE_LIFT=5`、32×16 候选点稀疏光束、`LineSegments + AdditiveBlending`、连续外圈 + 刻度内圈、浅色「明亮外围 + 深色局部基座」及投影环外 alpha 衰减；保留单面深度、统一正逆投影与资源释放红线。实机验收必须等待视图稳定，不能在异步挂载/首屏取景中间帧数 canvas 或量坐标；稳定后 3D→2D→3D 的 view、pane、四个地点环逐值一致，浅/深主题零控制台错误。全量实测前端 **823/90**（vitest 退出码 0）、vue-tsc、生产构建全绿；证据仅本地 `data/acceptance/world-hologram-device/`。后端未改未跑，未写世界数据、未调用真实 LLM。
- 2026-11-25 基线追加（世界页 **稀疏单面全息地形**：用户针对密集线框截图指出「这个3D效果还是不行」）：数量 **823 不变**（90 文件）——`worldTerrainScene.test.ts` 改锁「开放高度场只画 `FrontSide`，禁止 `BackSide` / `terrainBack` / `backFactor` 双画」「96×48 弱细格 + 48×24 主格、高度带 .24、屏幕导数线宽」「蒙版 0.5 等值海岸线 + `fwidth` 抗锯齿」「34 高度 + 640×320 几何」「投影场 /48 与 /12」；`worldProjection.test.ts` 默认俯仰更新为 58°。全量实测前端 **823/90**（vitest 退出码 0）、vue-tsc、生产构建全绿；后端未改未跑。Electron 只读验收浅/深 3D、3D→2D→3D：canvas 1→0→1、循环线稿 0→3→0、mapPane 归位、四个地点环坐标往返逐值一致、零控制台错误；证据仅本地 `data/acceptance/world-hologram-sparse/`。未写世界数据、未调用真实 LLM。
- 2026-11-25 基线追加（世界页 **全息虚拟投影**：用户明确「我不是要浮雕感，你见过那种未来的虚拟投影吗」，前几轮的材质方向作废）：数量 **823 不变**（90 文件）——`worldTerrainScene.test.ts` 的材质断言整体改写：不再要求 Standard 材质 / 法线贴图 / 灯光 / ACES，改为锁「不加载 normal.webp、不建灯光」「正面写深度、背面不写且先画」「线条亮芯与光晕分开合成（首版把遮罩分量错位相乘，线芯反而比光晕弱）」「投影场随视图中心走、网格格长整除图集宽」「雾只减 alpha、扫描纹静态且按 DPR 换算」「颜色经 colorspace 片段输出」；`worldModernTheme.test.ts` 改锁地形画布不得加柔化。⚠ 教训：`npx vitest run | tail` 之后取到的 `$?` 是 `tail` 的退出码——本轮曾因此把「1 项失败」误读成通过，须把输出重定向后单独取 vitest 的退出码。**后端未改未跑**；全量实测前端 **823/90**（vitest 退出码 0）、vue-tsc、生产构建全绿。
- 2026-11-25 基线追加（世界页 **浅色陆地透明材质**：用户指出「太清晰过头了……我要的是那种透明质感，材质太实在了」）：前端 822→**823**（90 文件不变）——`worldTerrainScene.test.ts` +1（alpha 按视角变 `rimTransparency` / 法线强度随主题 / 浅色低不透明度与等高线退场 / 深色 `rimTransparency: 0` 不受影响），并把「直接把 `fadeAlphaWithFog` 赋给 `onBeforeCompile`」锁成禁止（three 的第二个参数会被当成 tail 拼进着色器）；色板断言同步到新海面色。`worldModernTheme.test.ts` 补「柔化只给浅色主题的地形画布、`.dark` 关闭」。**后端未改未跑**；全量实测前端 **823/90**、vue-tsc、生产构建全绿。
- 2026-11-25 基线追加（世界页 **Light 主题冰蓝色板**：用户指出「Light 主题下颜色太深」）：前端 821→**822**（90 文件不变）——`worldModernTheme.test.ts` +1（浅色瓷白名牌 / 深色才有深底名牌 / 浅色兜底底色 / 旧「地图恒为深海舞台」不得回流），并把 2D 底色与线稿断言换成按主题取值；`worldTerrainScene.test.ts` 的色板锁改成「浅色冰蓝 + 深色深海」并禁止深海军蓝回到浅色主题，另在恢复投影的测试里补「遍历全部图层、重排 Image/SVGOverlay」；`worldDepthAtlas.test.ts` 的画布兜底色改为两主题逐值。**后端未改未跑**；全量实测前端 **822/90**、vue-tsc、生产构建全绿。浏览器亲验浅色/深色 × 3D/2D 四套，修掉 3D→2D 线稿十万像素的回归（第一轮只数了图层数没看画面）。
- 2026-11-25 基线追加（世界页**真 3D 半透明虚化**：用户指出「现在太实了，我需要 3D 是那种透明的虚化」）：前端 820→**821**（90 文件不变）——`worldTerrainScene.test.ts` +1（正面半透明仍写深度 / `BackSide` 虚影不写深度且先画 / 雾距按相机距离等比 / 雾在混色同时减 alpha），旧「`transparent:false`」断言改为「`transparent:true` + `depthWrite:true`」。**后端未改未跑**；全量实测前端 **821/90**、vue-tsc、生产构建全绿。浏览器亲验浅色 / 深色 / 最高缩放级，重挂载零着色器报错。
- 2026-11-25 基线追加（世界页**高德式透视真 3D**：用户明确否定顶视平面等高线，要求真实山脉与地势起伏）：前端 812→**820**（89→**90 文件**，+8）——新增 `worldTerrainCamera.test.ts` 4（顶视中心尺度 / 倾斜高度视差 / 旋转后正逆投影往返 / 最近循环副本），`worldProjection.test.ts` +3（俯仰/旋转归一 / 透视位姿 / zoom 距离律），`worldTerrainScene.test.ts` +1（挂载与 2D 恢复均收尾动画并归位 mapPane）；旧正交、透明不写深度、3D 叠平面 SVG 等断言同步改为现役透视契约，陆地掩膜/接缝/资源释放红线保持。**后端 1862 基线不变，本批未改后端也未重跑**；全量实测前端 **820/90**、vue-tsc、生产构建全绿。浏览器亲验默认与旋转 35° 山体、视角滑杆、2D⇄3D 资源释放与标记坐标一致、上海 Popup；标准 PointerEvent 验证 Alt 手势 bearing 0→-10 / pitch 52→58.4（IAB CUA 拖动未发 pointerdown，不能据此判产品失效）。未写世界数据、未调用真实 LLM。
- 2026-11-25 基线追加（世界页**深海全息结构纠偏**：用户指出上一版「全页蓝色、地图没怎么改」，本轮不再把换色当结构改造）：前端 811→**812**（89 文件不变）——`worldDepthAtlas.test.ts` +1（2D `atlas-holo-grid` 必须实际注入 SVG defs，不能留空 pattern 引用）；`worldTerrainScene.test.ts` 改锁透明主地形 / 同源 96×48 低精度线框 / albedo 蒙版 / 静态 position.z 等高线 / ACES 主题同步与资源释放；`worldModernTheme.test.ts` 改锁瓷白／石墨外围与深海地图。实机另修复海床被三角网覆盖（线框补 `map: albedo + alphaTest`）和 2D 纹理未注册（`makeBlankAtlasEl` 注入 `ATLAS_RELIEF_DEFS`）两处问题。**后端 1862 不变**；全量实测后端 1862、前端 812/89、vue-tsc、生产构建全绿。浏览器亲验 3D 透明沙盘、2D 数字网格、2D⇄3D 往返、AI 中性副驾与横向零溢出；未发送消息、未调用真实 LLM、未写世界数据，验收后恢复浅色与副驾默认收起。
- 2026-11-24 晚基线追加（世界页**清透全息整页重塑**：用户明确不采用任何历史风格，2D/3D 地图、顶栏、名签、时间控制台、AI dock、索引与详情抽屉统一新视觉）：前端 809→**811**（89 文件不变）——`worldModernTheme.test.ts` +1（窄窗副驾不叠片 / 搜索折叠展开 / 地图 SVG 不撑出页面横向滚动）与 `worldFusion.test.ts` +1（全息只作用世界 dock，page/modal 零变化）；旧色板、档位文案与仪器片断言同步更新为现役契约，几何、投影、掩膜、循环、避让与同侧层级测试保持。**后端 1862 不变**；全量实测后端 1862、前端 811/89、vue-tsc、生产构建全绿。内置浏览器实测浅色/深色、AI 开合、2D/3D、紧凑/编年、索引与待确认抽屉、1280×800 窄窗；修复实测抓获的 SVG 横向溢出（`.world-view overflow:clip`）与副驾窄窗叠片，搜索 36px⇄292px 及 Esc 收回实测通过。未发送消息、未调用真实 LLM、未采纳提案、未写世界数据；验收后恢复浅色与副驾默认收起。
- 2026-11-24 晚基线追加（世界舆图「改得太奇怪了」排查修复：投影取模撕环 / 图集外成海与左右循环 / 陆地发灰）：前端 807→**809**（89 文件不变）——`worldTerrainScene.test.ts` +2（色调映射契约 / **陆地掩膜资产**：测试内置最小 PNG 解码读 alpha，查大洋中心必须是海、60°N–70°N 不得近整行是陆、画布接缝两侧陆地连续、南极整片退场），`worldDepthAtlas.test.ts` 改锁（假直线检查由「单个子路径跨度 > 800」改为**逐线段**「又长又平」+ 日期线竖边；生成器 `unwrap_ring` / `ring_pieces` / `dateline_run` 契约；线稿循环副本与 `minZoom -1`）。**在备份的旧坏资产上实跑会判红**（掩膜 10 处违规 / 假直线 10 条）。**后端 1862 不变**；全量实测后端 1862、前端 809/89、vue-tsc、生产构建全绿。教训两条：① 生成物资产只查「文件存在 + 尺寸正确」查不出坏图——资产契约必须读到像素 / 线段；② 假直线会被切成多段子路径，按「单个子路径的跨度」查必然漏。取证坑（隐藏面板无帧致 Leaflet 缩放动画不收尾、合成器残影、标签页累积）见 `docs/incidents/world.md`。
- 2026-11-24 基线追加（世界页垂直切片：统一 WorldFocus / ChangeSet 预演 / 顶视正交真三维；含独立复核后的竞态与撤销收口）：前端 744→**802**（82→**89 文件**，+58）——新增 `worldFocus.test.ts` 5、`changeSet.test.ts` 8、`worldProjection.test.ts` 6、`worldTerrainScene.test.ts` 7、`worldVerticalSlice.test.ts` 15（接线契约）、`previewOutput.test.ts` 8；**行为级异步对拍** `useWorldHistory.test.ts` 5（撤销/重做失败不丢命令·在飞让位·切书不移动·重做文案取 future 栈顶）与 `useWorldLoadRace.test.ts` 2→6（同书并发先发后到·加载在飞时拖游标不被旧快照覆盖·写入在飞时切书不进新书数组与撤销栈）。**后端 1862 不变**；全量实测后端 1862、前端 802/89、vue-tsc、生产构建全绿。Electron 实机三脚本均 `pass`（`capture` 预演三态与不与浮层相交、`apply-undo` 写→撤且「此刻」不变、`switch-book` 草稿未关切书清空）。⚠ 在真实库上跑写入型验收必须前后快照并存回 `timeline_view`（曾把测试书的游标推走 60 天，已还原，见 `docs/incidents/world.md`）。契约唯一权威 `docs/agent/world.md`「世界垂直切片」节。
- 2026-11-23 基线追加（世界页整页方案落地，用户对 6 项逐个拍板）：前端 735→**744**（82 文件不变）——`worldRedesignUpgrade.test.ts` +5（顶部三件并两件 / 统计移入索引片与仪器片材质 / 同侧规则 770>760 且不得回流左移让位 / Ctrl J / 时间坞并排切换·提示 3 秒消失·事件签避让游标·步进圆钮），`workspaceMode.test.ts` +3（空会话标题是问话 / 起步卡小标同序同长 / 时间线标题由工作区传入且模板不再上屏「商定处」+ 副驾起步卡只 emit fill），`worldChronicle.test.ts` 的展开钮锁改为并排切换锁。**纯前端，后端零改动**；全量实测前端 743/82、vue-tsc、生产构建全绿；离屏取证 `capture-plan.cjs`：Ctrl J 开合、索引抽屉与详情抽屉盖在副驾上方（层级与位置量测）、起步卡填入输入框且消息数仍为 0；六套脚本零控制台错误。证据仅留 `data/acceptance/world-reshape-2026-11-23/`（方案示意 `mock-plan*.png`、落地实景 `plan-*.png`）不入库。
- 2026-11-23 基线追加（世界页视觉复核批，清单补录 #21–#28）：前端 732→**735**（82 文件不变）——`worldRedesignUpgrade.test.ts` +3 视觉契约（色序：人物冷青蓝且 `NODE_COLOR` 不得回流 `var(--warn)`、星环用角色色 / 事件点抬升与针脚、人物压在事件之上 / 时间坞无等宽字体、搜索靠右成组、名签悬停显出规则排在避让规则之后）。**纯样式与生成物，后端零改动**；全量实测前端 735/82、vue-tsc、生产构建全绿；五套离屏取证零控制台错误。⚠ 离屏取证涉及纹理类静态资源时，先 `session.clearCache()` 并让页面自己解码资源对拍像素——磁盘缓存与陈旧模块会让「改了没变」的假象持续多轮。证据仅留 `data/acceptance/world-reshape-2026-11-23/`（`vis-*.png` 为放大裁块）不入库。
- 2026-11-23 基线追加（世界页首屏包体第一刀，问题清单 #16）：前端 730→**732**（82 文件不变）——`worldRedesignUpgrade.test.ts` +2（十个重组件必须走 `defineAsyncComponent` 且不得回流同步导入 / 带模板 ref 的 `QuickEventNote` 与索引三节、顶栏搜索必须保持同步）。**纯前端构建形态，后端零改动**；全量实测前端 732/82、vue-tsc、生产构建全绿（WorldView 分片 519→446KB）。离屏取证 `capture-async.cjs` 逐个打开异步件：实体/地点/真相详情、期待账本、世界观、批量导入、事件表单七件在场、零控制台错误；伏笔详情因测试书无条目未实测，通读本书与批量采纳按「不触发真实调用」纪律不打开。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。
- 2026-11-23 基线追加（世界页名签碰撞避让，问题清单 #6）：前端 721→**730**（81→82 文件）——新增 `labelDeclutter.test.ts` 7 项纯函数（不相交不隐藏 / 低优先级让位 / 隐藏会给后面名签让位 / 同分定序且与输入顺序无关 / 2px 呼吸间距边界 / 优先级口径 / 空输入），`worldRedesignUpgrade.test.ts` +2（五个调度点与「先全显再隐藏」的顺序 / 只藏名签不藏点与悬停显出），`worldDepthAtlas.test.ts` 的 zoomanim 锁改为「地形同步必调（真实事件透传）+ 顺手调度避让」。**纯前端，后端零改动**；全量实测前端 730/82、vue-tsc、生产构建全绿。离屏取证 `capture-declutter.cjs`：轮滚逐档缩小每档可见名签两两不相交；zoom 0 时「村子」被在场人物名签压住而让位，悬停其点显出名签。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。
- 2026-11-23 基线追加（世界页超级升级第一批：顶栏搜索 / 此刻在场条 / 空态行动卡 / 一致性清债，分析 `docs/design/world-redesign/audit-2026-11-23.md`）：前端 707→**721**（79→81 文件）——新增 `worldSearch.test.ts` 7 项纯函数（摊平与徽标口径 / 地点副文本 / 无工程黑话 / 相关度与稳定性 / 别名·简介·父地点·备注·事件类型命中 / 同分偏向「去处」/ 空查询·上限）与 `worldRedesignUpgrade.test.ts` 7 项跨组件契约（在场条 / 空态行动卡只上抛 / 搜索接线与分流 / 快捷键与点外收起 / 地点配色去紫 / 包裹层改名 / 全图钮避让 414）。**纯前端，后端零改动**；全量实测前端 721/81、vue-tsc、生产构建全绿。离屏取证脚本 `capture-upgrade.cjs` 断言 Ctrl+K 唤起并聚焦、搜「村子」回车开地点详情且「全图」钮整体让在抽屉左侧、现实国界开关往返、页内只剩一个 `.world-map-wrap`。⚠ 新展示组件的界面字号不得低于 12px（`chromeFontSize.test.ts` 全局契约，仅三个世界容器豁免）。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。
- 2026-11-23 基线追加（世界页重设计第一批，设计 `docs/design/world-redesign/README.md`）：前端 706→**707**（79 文件不变）——`worldDepthAtlas.test.ts` +1（雕塑地形 pattern 与回退渐变及其 CSS 优先级顺序 / `tagRealGeo` 与 `baseLayers` 默认值 / `fitAll` 取景参数且 1.35 不得回流 / 地形平面 v-if 重挂载归零 / 地点标签三函数）。**纯前端排布与材质，后端零改动**；全量实测前端 707/79、vue-tsc、生产构建全绿。离屏 Electron 全态脚本新增「平面→2.5D 往返后地形与 Leaflet 偏差 ≤1px 且陆地填深色浮雕」断言（抓过一次地形缩成小块的回归）。地形生成器 `scripts/make_terrain_relief.py` 为离线生成物工具，当时不入测试（输出尺寸与文件存在由构建与截图覆盖）——**2026-11-24 晚起其陆地掩膜资产由 `worldTerrainScene.test.ts`「陆地掩膜资产」解码 PNG 读 alpha 把关**，当天的坏图正是从这里一路放行到用户截图的。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。
- 2026-11-23 基线追加（滚轮缩放对齐修复，用户反馈「浮标漂移」）：前端 704→**706**（79 文件不变）——`worldDepthAtlas.test.ts` +2（缩放过渡必须自检收尾 / 标记图标不吃 transform 过渡且特异性不反超 Leaflet），并把「地形只平移」的旧锁改锁「图集边界容器矩形对齐 + 宽高按缩放级精确计算 + 终态按缩放级重新布局 + 布局缩放级封顶」。**纯前端几何修复，后端零改动**；全量实测前端 706/79、vue-tsc、生产构建全绿。量测口径：探针逐档缩放 −2→3、放大态拖动、回全图，地形平面盒与 Leaflet 投影的图集矩形偏差 ≤0.6px、标记地理点与图标原点 ≤1px；可见窗口逐帧采样滚轮动画 ≤0.3px、flyTo ≤0.7px（离屏渲染的合成器帧稀疏，中途帧不可信）。⚠ 静态断言匹配多行源码时用 `\s*`——工作区副本是 CRLF。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。
- 2026-11-23 基线变动（世界舆图次世代重塑·对稿收口批，设计稿 `docs/design/world-nextgen/v2`）：前端 696→**704**（79 文件不变）——`workspaceMode.test.ts` +3（会话菜单触发钮文案 / 列表显示名 / dock 输入区 placeholder 去括注，纯函数）、`worldModernTheme.test.ts` +2（主舞台聚焦环内嵌 / 工具条合一）、`worldChronicle.test.ts` +2（单行时间坞 / 降行判据不用容器查询）、`worldFusion.test.ts` +1（dock 头部会话菜单 / 上下文芯片 / 紧凑输入区静态契约）；`worldDepthAtlas.test.ts` 的地形切换锁由单枚切换钮改为「2.5D / 平面」分段（数量不变）。**纯前端排布与材质，后端零改动**；全量实测后端 1862、前端 704/79、vue-tsc、生产构建全绿。离屏 Electron（1780×1100）对拍浅色默认 / 视界菜单 / 副驾 / 会话菜单 / 编年展开 / 焦点环 / 平面地形与深色两态，另 1280×800 窄窗副驾展开，脚本断言：坞高 100px 单行、弹层贴齐在坞内、点外收起、焦点环 `outline-offset:-2px` 且地图底缘外侧无 accent 像素（CDP 强制伪类——合成 Tab 不触发 Chromium 键盘模态判定，属工具边界），控制台零错误。证据仅留 `data/acceptance/world-reshape-2026-11-23/` 不入库。**范围说明**：静态契约 + 离屏截图不等于真实鼠标键盘的全流程验收；编年三泳道、顶栏搜索与地形浮雕未做。
- 2026-11-23 基线变动（地图拖动去浮层拖尾批）：前端 **696 不变**（79 文件）——`worldDepthAtlas.test.ts` 锁拖动帧直接写 DOM、`will-change: transform` 与禁 420ms 过渡；全量实测后端 1862、前端 696/79、vue-tsc、生产构建全绿。Electron 原生连续拖动确认 transform 同步变化、transitionDuration=0s、浮层 blur 均为 none，截图不入库。
- 2026-11-23 基线变动（地形矢量清晰化批）：前端 **696 不变**（79 文件）——`worldDepthAtlas.test.ts` 改锁只平移、禁 `rotateX + scale` 透视栅格化与 `geometricPrecision`，解决用户实机「太糊」反馈。全量实测前端 696/79、vue-tsc、生产构建全绿；Electron 明暗默认截图确认矢量边缘恢复清晰，截图不入库。
- 2026-11-23 基线变动（v2 五图参考校准批）：前端 **696 不变**（79 文件）——`worldDepthAtlas.test.ts` 扩充单层渐变、`nth-of-type` 赤道、内容优先取景与双行标记/人物置左契约。全量实测后端 1862、前端 696/79、vue-tsc、生产构建全绿；Electron 对拍浅色默认/编年/AI 与深色默认/编年五状态，控制台零错误，截图不入库。
- 2026-11-23 基线变动（单层地形去重影批）：前端 695→696（79 文件不变）——`worldDepthAtlas.test.ts` +1，锁三层重复线稿退役、单层清晰主地形与环境影；原三层焦距测试改为单层契约。**纯视觉修复，后端零新增**；全量实测前端 696/79、vue-tsc、生产构建全绿，Electron 明暗单层对拍控制台零错误；截图不入库。
- 2026-11-23 基线变动（世界页 P2 地形材质批）：前端 694→695（79 文件不变）——`worldDepthAtlas.test.ts` +1，锁主地形 `last-of-type` 接触影、赤道退场、陆地填充与标记底板。**纯视觉修复，后端零新增**；全量实测后端 1862、前端 695/79、vue-tsc、生产构建全绿。Electron 对拍浅色立体/平面与深色立体，计算样式确认赤道隐藏、主地形 filter 生效，控制台零错误；截图不入库。
- 2026-11-23 基线变动（世界页 P1 对象—时间—地点联动批）：前端 680→694（75→79 文件）——新增 `eventAssociations.test.ts` 4（共享关联判据）、`mapMotion.test.ts` 3（距离时长钳制/减少动效）、`frameExitQueue.test.ts` 4（幂等/回拖取消/清理）、`worldLinkage.test.ts` 3（跨组件接线静态契约）。**纯前端优化，后端零新增**；全量实测后端 1862、前端 694/79、vue-tsc、生产构建全绿。Electron 实测关联节点与标签高亮、事件落点、快速回拖同节点保留且零残留退场态；截图不入库。
- 2026-11-23 基线变动（世界索引可读性与书籍现场隔离批）：前端 675→680（74→75 文件）——`worldModernTheme.test.ts` +2（可读目录/浮层互斥与 Esc 回焦），新增 `worldViewReliability.test.ts` 3（切书清现场/晚到响应书守卫/丢弃失败反馈与定时器清理）。**纯前端优化，后端零新增**；全量实测后端 1862（较 11-22 文字基线多出的 4 项来自既有样本 intake 工作，非本批）、前端 680/75、vue-tsc、生产构建全绿。另以本地 Electron 复核明暗索引、Esc 回焦与开抽屉，控制台零错误；截图不入库。
- 2026-11-22 基线变动（Studio 配色与材质批）：前端 648→650（68 文件不变）——`src/__tests__/themeCleanup.test.ts` +2 项：生产源码/Electron 颜色字面量色相扫描，锁定黄绿至青绿色段不得回流；全局材质 token 契约锁定 4/8/12/16/20 圆角、静态环境光、控件渐变与分层柔影。`mint` 仅作为存量草稿 `data-variant` 兼容标识保留，实际显示统一为蓝色。全量实测：前端 650/68、vue-tsc、生产构建通过。
- 2026-11-21 基线变动（AI 共创第一优先级默认入口批，设计 `docs/next-phase/16-ai-first-settings-workspace.md`，契约 `docs/agent/setting-chat.md` §9）：**纯前端交互升级，后端 1858 不变**。前端 637→648（+11，文件 67→68）——新增 `features/setting-chat/__tests__/workspaceMode.test.ts` 10 项纯函数：①默认工作区模式=`'chat'`（AI 共创第一入口）与 `resolveInitialWorkspaceMode` 非法回落；②chat↔manual 往返切换；③`resolveChatSurface` 非法值回落 modal（向后兼容）与 `workspaceLayoutClass` page/modal 布局类；④三域辅助视图标签（world=活舆图/outline=大纲板/style=文风档案）与页面标题；⑤起步 chips 三域各 3 条且不含工程黑话（ref_key/JSON/schema/target/prompt/LLM/API 正则锁定）；⑥composer placeholder 随域分异且含发送提示。终审补 `useSettingChat.test.ts` 1 项：**在飞请求期间重复 init，busy 守卫直接返回不再发请求（防 reload 竞态）**；配套终审修复三处见设计稿 §9.1（首次 reveal 后 fitAll / Outline `is-chat` 去 padding 滚动 / chip 重复 fill 先清后填）。**双模式/默认入口说明**：世界/大纲/文风三页默认首屏=全页 AI 共创工作台（`SettingChatContainer mode="page"`，`v-show` 常驻保现场与草稿，`:key=bookId` 切书重建），传统视图为辅助视图；modal/page 共用同一 Workspace 与状态机（禁止两套）；chips 只填不发不调 LLM。测试范围说明：本批 11 项锁纯函数契约与文案口径，page 三栏布局/响应式降列/v-show 现场保留未做组件渲染测试；**主代理最终全量验收通过**（前端 648/68、后端 1858、typecheck、build、启动器契约、git diff --check 实测全绿）；未做真实模型提案质量试用与真实 Electron 验收。
- 2026-11-21 基线变动（对话式设定工坊，设计 `docs/next-phase/15-conversational-settings-studio.md`，契约 `docs/agent/setting-chat.md`）：后端 1752→1858（+106）——`backend/services/setting_chat/` 四件（test_protocol 14 / test_validator 68 / test_applier 13 / test_service 11：协议 extra=forbid/一次纠正重试/校验矩阵/引用三态与歧义/拓扑排序/append-only 对拍/原子性全滚/并发 409/书隔离/备份注册，SQLite 表数断言 36→37），LLM 全 mock；前端 580→637（+64，文件 63→67）——`features/setting-chat/__tests__/` 三件 +57（engine 纯函数 32 / useSettingChat 状态机 11 / settingChat.api 类型对拍 7 等）+ transport 测试新文件 +7（基线原无该文件）。**本批测试范围说明**：mock 只验证协议/流程/校验/事务正确性，不作为真实模型提案质量验收；主代理最终全量验收实测全绿（后端 1858、前端 637/67、typecheck、build、compileall、启动器契约、git diff --check）。
- ⚠ **勿删/关键测试**（本批新增）：`backend/services/setting_chat/test_protocol.py`/`test_validator.py`/`test_applier.py`/`test_service.py`——test_service 内经路由的用例必须 monkeypatch `protocol._default_llm_caller`（曾有未注入 mock 误触发一次真实 LLM 调用的事故，见 `docs/incidents/setting-chat.md`；凡经路由打 `/messages` 的测试不加此替换=静默烧钱）。

- 2026-11-21 基线变动（短篇一次性交付原型）：后端 +57（short_story state/style_snapshot/runner/routes，含原子 CAS 防覆盖与备份注册）且 SQLite 表数断言 35→36；前端 +30（shortStoryModel：创建规范/状态白名单/方案与预算/中文约定与报告）。整合实测：后端 1752、前端 63 文件 580、vue-tsc、生产构建与启动器契约全绿；未以 mock 测试冒充真实模型成稿质量验收。
- 2026-11-21 基线变动（Velluma One M1–M6 生产视觉与最终加固）：前端增至 62 文件 550 项；M6 新增保存回执/两态失败文案/重试载荷与新草稿保护、首帧 CSP、外观 v2、主题清理、浮层几何与键盘纯函数对拍。全量实测：后端 1698、前端 62 文件 550、vue-tsc 三绿；真实 Electron 与隔离写作验收口径见 `docs/next-phase/13-macos-final-hardening.md`。
- 2026-11-17 基线变动（长文智能入册批）：+8 后端——新增 `services/style/test_sample_intake.py` 6 项（短文本单段/长文均衡切片/句界/超长单句硬上限/逐段场景/空输入）与 `routes/style/test_samples_intake.py` 2 项（批量向量+默认归属/短文本自动分类+global 透传）；+2 前端——新增 `sampleIntake.test.ts`（默认 recent/book 与显式覆盖）。全量实测：后端 1698、前端 51 文件 436、vue-tsc 三绿。
- 2026-10-14 基线变动（外来样本收回修复批）：+4 后端——`routes/style/test_samples_scope.py` 7→11 项（recall 端点：book 副本字段对拍/原行不动/本书样本 422/缺失 404×2/内容去重 409 幂等，桩补 embedding 字段）；+4 前端——`sampleBuckets.test.ts` 12→15 项（`extractPrefillCandidates` 外来样本过滤纯函数）+ `patchSampleScope.test.ts` 2→3 项（`recallSample` 独立端点对拍）。

- 2026-10-05 基线变动（文风双跑实验批）：+24 后端——`services/style/test_scene_hint.py` 18→40 项（v2 四档扩档+v3 fragment 优先两段式+显式 `scene_type` 优先链）；新增 `routes/style/test_samples_favorite.py`（favorite 落库链路，2 项）。

- 2026-10-05 基线变动（全局笔迹库 scope 批）：+16 后端净增——`test_cross_book_fallback.py` 整体改写为新语义（补位不抢位/零变化/门票迁移/卡层隔离，旧 3→6 项）；新增 `services/style/test_global_scope_vector.py`（向量流档位对拍，6 项）与 `routes/style/test_samples_scope.py`（scope 路由契约+422 双闸，7 项）；+14 前端（`features/style/__tests__/`：`sampleBuckets.test.ts` 12 项分桶纯函数+`patchSampleScope.test.ts` 2 项，48→50 文件）。

- 2026-09-24 基线变动（next-phase 06 prompt 治理批）：+28 后端（`services/prompts/test_stitch_base_snapshot.py` stitch 基座 SHA256 快照锁 17 块 +20；`services/llm/test_embedding_batching.py` embedding 20 条/批透明分批对拍 +8）；配套阈值定档落码（扫描 0.72 / 抢拍 shadow 0.78，依据 `docs/reports/semantic-threshold-calibration.md`）与新工具 `scripts/prompt_snapshot.py`/`prompt_replay.py`（快照对拍+双跑对照）。

- 2026-09-23 基线变动（语义后文闸 shadow 批）：+3 后端（`test_governance.py` registry 登记对拍 +1；`test_dock_onstage.py` 桥接语义撞车 shadow 双跑「命中落台账不丢件」+ 无 suffix 零调用 +2）；另 +1 系工作区既有 vendor_profiles 批（非本批）。前端 416/48 实测（指南原记 413/47 系基线陈旧，非本批改动——本批零前端代码）。

- 2026-09-20 基线变动（请求级链路日志批）：+16 后端（`core/test_request_observability.py`——[REQ] 完成行/X-Request-ID 头/降噪策略/异常落日志/流式不缓冲/VELLUMA_LOG_LEVEL 解析语义锁）；`test_view_rebalance.py` 的 `_FakeResult` 补 `finish_reason` 与真实 LLMResult 同形。
- 2026-09-19 基线变动（书籍备份批）：书级备份/还原/删除清理 +11 后端（`services/book_archive/test_book_archive.py` 真实 SQLite 往返对拍 + `routes/test_book_backup_routes.py` 路由冒烟）+ 前端备份预览纯逻辑 +12（`features/library/__tests__/backupPreview.test.ts`）；配套 `scripts/smoke_book_backup.py` 真实库副本冒烟（隔离承诺见脚本头）。
- 2026-09-18 基线变动（next-phase 五稿批）：候选回流修缮 +31 后端 +11 前端；埋点瘦身零增净删（拆 summary 端点与协作面板，机制测试保留）；开章卡 +6 后端（`test_reader_ledger.py`）；问书 +17 后端（`test_ask_book.py`）；幽灵三键/自动捕获 +17 前端（`ghostPairTracker.test.ts`——决策纯函数/映射三形态/覆盖语义/上膛窗）。2026-09-19 GUI 交叉验证轮：+1 后端（问书「知道」语气词回归用例，缺陷 #2 修复配套——旧断言太松假绿的教训：断言必须钉分支专属措辞）。

- 后端测试与被测模块**同目录 colocate**：`services/style/fingerprint.py` ↔ `services/style/test_fingerprint.py`。跨模块的接缝测试也放在主要消费方目录下（如 `routes/chapter_generation/test_collab_clear.py`）。
- 前端测试**只收集 `src/**/__tests__/**/*.test.ts`**（`vitest.config.js` include）——新测试必须放 `__tests__/` 目录，放别处会被**静默跳过**（distance.test.ts 曾中招，156573c）。
- `backend/_deprecated/` 不参与任何 import 链，测试同理不跑（全量命令必须带 `--ignore`，否则收集错误中断）。

## 2. 运行命令与已知坑

```powershell
# 后端全量（Windows；必须用 venv 解释器——裸 python 缺 aiosqlite 会报收集 ERROR 假回归）
.venv\Scripts\python.exe -m pytest backend --ignore=backend/_deprecated -q

# 后端单文件
.venv\Scripts\python.exe -m pytest backend/services/style/test_fingerprint.py -q

# 前端
cd frontend
npm run test          # vitest run 全量
npm run typecheck     # vue-tsc --noEmit
```

坑（实测踩过，勿重查）：

- **pytest 一律用 `.venv/Scripts/python.exe`**：裸 python 缺依赖，报错形态像代码坏了，其实是环境。
- **全量 pytest 必须排除 `_deprecated`**：归档引擎的旧测试无法收集（import 链已断），不排除会以 9 个收集错误中断整轮。
- **shell 里跑 vue-tsc 输出须重定向**（管道/后台），否则长输出可能挂起终端。
- **bash 的 cwd 跨调用持久化**：`cd frontend` 之后下一条命令已在 frontend 里，再 `cd frontend` 会失败；跑 git diff 见空前先 `pwd` 自查。
- vitest 是 **node 环境无 jsdom**：需要 DOM/window 的用例用 `vi.stubGlobal`（见 §4）。
- CI（`.github/workflows/ci.yml`）现为三 job 全阻断：`backend-check`（py_compile + 启动契约 + 架构契约 + 非阻断 SPDX 统计）、`backend-tests`（pytest 全量）、`frontend-check`（vue-tsc + vitest 全量）。后端测试 job 用 **`requirements-ci.txt`**（本地全量 2153 passed 的版本锁定，见该文件头说明）一次安装 `requirements.txt` 的历史钉死版本在 Python 3.13 上装不上/不兼容：pydantic-core 编译失败、SQLAlchemy TypingOnly 断言、老 starlette + httpx 0.28 的 `TestClient(app=)` 报 `unexpected keyword argument 'app'`；逐个 sed 覆盖会因遗漏而脆弱。跑测试前从 `model_config.example.json` 复制占位 `model_config.json`（语义匹配测试读配置，该文件已 gitignore）。前端固定 Node 22（测试桩依赖其原生 `CustomEvent`/`EventTarget`，Node 18 报 `ReferenceError`）。`backend-check` 不装依赖，不要开 pip cache，否则 post 阶段因缓存目录不存在而失败。生产依赖事实源仍是 `requirements.txt`，CI 文件不反向影响它。改 CI 加测试步骤时同步更新本表与 `requirements-ci.txt`。
- **源码文本断言须行尾无关**：CI checkout 为 LF、Windows 工作区（`core.autocrlf=true`）为 CRLF。测试中读源码做 `toContain` 时不可把跨行 `\n` 硬编码进字符串，改用 `toMatch(/...\s+.../)`；否则本地绿、CI 红（`worldChronicle` / `canvasEntry` 曾踩）。

## 3. 改码后测试更新纪律（核心）

**每次修改代码后，按下表更新对应测试用例，然后跑全量三绿再收工。**

| 你改了什么 | 必须更新什么 | 验证命令 |
|---|---|---|
| 纯函数 / engine / 表驱动数据（`engine/*.ts`、`services/**` 纯算法、词表/模板表） | 同目录对拍单测：改行为的更新既有断言，加新分支的加新用例；表结构（key 唯一性/字段完整性）跑表完整性对拍 | 对应 `test_*.py` / `*.test.ts` |
| Prompt 模板 / 注入块措辞 | 对应对拍（`services/prompts/test_*`：零变化契约逐字节比对、分节编译、剂量计数）——**改 prompt 不跑对拍 = 违约** | prompts 目录测试 |
| 统计口径 / 指纹算法 | 先跑「同一把尺子」对拍 `services/style/test_fingerprint.py`（锁定 fingerprint 与审计侧同值），再动两侧 | 该文件 |
| API 路由（新增/改参数/改响应字段） | `routes/` 下的路由测试补用例；schema 变更同步前端 `services/domain` 类型与相关 `.test.ts` 夹具（历史坑：cached_tokens 加字段时前端夹具漏补） | 路由测试 + vitest |
| 数据库模型 / 迁移 | `db_sqlite/` 迁移测试补迁移用例；**SQLite 冒烟必须走 `init_db_sqlite`**（直接建表会漏迁移路径） | db_sqlite 测试 |
| 前端 composable / 组件逻辑 | 放对应 feature 的 `__tests__/`；模块级单例（useEscStack/useSparkDock 等）记得 `vi.resetModules()` 隔离 | vitest |
| **删除/归档模块** | 其测试同批删除/随迁 `_deprecated`；全量数字变化记入本文档 §1 基线行 | 全量三绿 |
| 文档声明的行为契约（AGENTS.md 各节） | 契约对应的对拍单测同步改——**文档、代码、测试三者一处动两处跟** | 对应测试 |

**收工门槛**：后端全量 + 前端 vitest + vue-tsc 三绿；本批新增/修改的测试文件在提交说明里点名。测试失败不修复不提交（「先合再说」历史上每次都还债）。

### 勿删测试清单（契约锁定，删=回归）

- `backend/services/workflows/conftest.py`：autouse fixture 防 asyncio 事件循环污染，**跨文件跑 pytest 时删了会随机失败**（详见 AGENTS.md「测试」节）。
- `backend/services/style/test_fingerprint.py`：同一把尺子——改任一侧统计算法先跑它（19 项锁同值）。
- `backend/services/canon/test_context_contract.py`：canon 三段格式 `[private]/[public]/[hook]` 冻结契约的往返单测。
- `backend/services/context/test_chapter_style_override.py` / `test_style_injection.py`：**零变化契约**（无配置的书 prompt 逐字节不变）锁定。
- `backend/services/adaptive/test_dock_*.py` 四件 + `test_contradiction_pairs.py`：dock 槽位/接缝裁剪/别名归一的行为对拍（AGENTS 多处引用）。
- `frontend/src/features/workspace/__tests__/contextBlockFormat.test.ts`：保字不变式（字不增不删红线）是合入前置。
- 每个测试文件头部的「对拍口径」注释块：写明该文件锁什么契约，更新断言时先读它。

## 4. 测试写法规范

**后端（pytest）**

- 纯函数直接测；**LLM 一律 mock**——monkeypatch **被测模块命名空间里的符号**（`monkeypatch.setattr(extractor_mod, "call_llm", fake)`），不要 patch client 底层（历史上 mock 错层导致用例空转，见 §6 教训）。
- mock 的返回值形状必须与真实 API 一致：`call_llm` 返回裸 `str`，`call_llm_with_usage` 返回带 `.content/.prompt_tokens` 的结果对象——mock 错形状会让被测函数走异常兜底分支，测试**假绿**。
- 测「失败不阻塞」路径（降级/回退原文/兜底）与成功路径同等重要——这是本仓库的显式设计（Phase 0 失败不静默）。
- 异步用 `@pytest.mark.asyncio`；需要 DB 的用现有 fixtures（参考 `routes/test_world_kernel_routes.py`），不要自建引擎。
- 带随机性/分词依赖的模块（jieba 等）：测纯函数入口（喂 `(word, flag)` 序列而不是整句），把分词不确定性挡在测试外。

**前端（vitest，node 环境无 jsdom）**

- 只测纯逻辑层（engine/composables/utils）；组件渲染测试目前不做（历史决定：IAB 实机验证代替）。
- 需要 `window`/`document` 的：`vi.stubGlobal('window', fake)`，fake 里注意 addEventListener 第三参可能是布尔 `true` 而非 `{capture}` 对象（useEscStack 测试踩过：`opts?.capture` 对 `true` 是 undefined，监听器收不进列表、断言全空）。
- 模块级单例（栈/缓存/状态）：每个用例 `vi.resetModules()` + `await import(...)` 取新实例，否则状态跨用例泄漏。
- 事件对象 stub 要补全被消费的方法（`preventDefault`/`defaultPrevented`），缺方法会 TypeError 淹没真实断言。

## 5. 有意不测的（缺口台账，补齐前先看这里）

| 模块 | 不测原因 | 何时补 |
|---|---|---|
| `services/adaptive/orchestrator.py`、`components/dock_generator.py` 等重 LLM 管线 | 心跳全链路的正确性靠 **trace 实测**（`logs/trace_adaptive_*.jsonl`）+ 组件级对拍（test_dock_* 已覆盖纯函数面）；mock 整条管线测不出真问题 | 组件抽纯函数时随迁测试 |
| `services/canon/impact.py` | 连锁分析前端已退役（建边零入口实证），路由保留零数据风险 | 路由重新启用时 |
| `services/utils/logging.py` / `prompt_logger.py` / `sse.py` | IO 副作用薄封装，行为由消费方间接覆盖 | 加逻辑时 |
| `services/context/loader.py`、`budget.py` 旧常量 | budget 的 allocate 机制保留但默认恒等（P5 后），已有 test_budget_allocate 锁行为 | 启用预算分配时 |
| 前端 `bulkImport.ts` / `markdown-parser.ts` / `motion.ts` / `useToast` 等 UI 绑定模块 | 薄 UI 胶水，IAB 实机验证 | 抽出纯逻辑时 |
| `_deprecated/` 全部 | 归档不参与 import 链 | 永不 |

新增「有意不测」条目必须写原因——台账不是不测的借口，是显式决策的记录。

## 6. 本批补全记录（2026-09-15）

全量缺口扫描（源模块 vs 测试文件对拍 + grep 跨名覆盖核实）后补 14 个测试文件、167 项，全部一次写完三绿收口：

**后端（8 文件 113 项）**

| 新文件 | 锁什么 |
|---|---|
| `services/utils/test_html_text.py` | 剥 HTML 唯一权威：标签→换行、空行折叠、`<p></p>`→空串（from-chapters 判空依赖）、无标签字符残留 |
| `services/utils/test_json_safe.py` | LLM JSON 容错解析三段降级（直接/剥围栏/截括号），全失败 None 不抛 |
| `services/nlg/test_text_sanitizer.py` | 确定性裁剪：黑名单/微操删除、标点收敛、rolling 比喻去重保首次、尾部截断 |
| `services/nlg/test_local_preprocessor.py` | 对话保护（引号内不抽脂）、叠修饰只留最后、>40 字硬断句只切一次、删减过半回退原文 |
| `services/nlg/test_de_ai_washer.py` | 洗涤处置分支：未触发零 LLM、失败/空回退轻裁、洗后改善/更糟分流、must_keep/负面清单注入 prompt |
| `services/style/test_extractor.py` | 提炼降级三路（无样本/LLM 异常/解析失败）永不抛、成功路径、dialogue_ratio 钳制 |
| `services/text_surgery/test_planner.py` | 手术规划纯算法：重叠/相邻合并、全局问题独立、severity 序、op_type 判定 |
| `services/text_surgery/test_surgeon.py` | 应用层纯函数（多段拆填/空段过滤/不改原 list）+ LLM 失败保原文分支 |

**前端（6 文件 54 项）**

| 新文件 | 锁什么 |
|---|---|
| `shared/utils/__tests__/defat.test.ts` | 清脂拨盘：零命中零变化、整词删净、叠标点收敛 |
| `shared/utils/__tests__/errorText.test.ts` | 错误文案分类优先序、未知错误原文透传 |
| `shared/utils/__tests__/htmlText.test.ts` | 字数口径统一（标签不虚增）、escapeHtml 四字符实体化 |
| `features/world/engine/__tests__/interpolate.test.ts` | move 弧长插值 ≠ 顶点比例（对拍判例）、端点/单点/零长防御 |
| `features/world/engine/__tests__/schemaTables.test.ts` | 三张表驱动表完整性：key/type/value 唯一、模板必填字段契约、未知类型兜底 |
| `composables/__tests__/useEscStack.test.ts` | Esc 栈纪律：只关栈顶、defaultPrevented 让位、栈空摘监听、remove 幂等 |

**本批实测教训（写新测试前扫一眼）**：

1. mock 形状错（`call_llm` 该返回裸 str 却给了对象）→ 被测函数走异常兜底 → 测试**假绿**（hybrid ±30% 门三个用例曾全部空转）。
2. 短文快路径门槛（<50 字直返）会吃掉你以为会触发的 LLM 调用——测「调用了 LLM」的用例先确认输入过门槛。
3. 模块级单例 + 模块级 `listenerAttached` 类标志：跨用例泄漏,必须 `resetModules`。
4. 写断言前先跑一遍真实行为（`.venv/Scripts/python.exe -c "..."`）——本批 5 处「想当然断言」与实际行为不符（html_to_plain 行内标签也换行、全黑名单段残留标点、全局问题排序恒居首等），**测试锁的是现有契约，不是想象中的契约**；若现行为本身可疑，报给维护者而不是在测试里替它圆场。
