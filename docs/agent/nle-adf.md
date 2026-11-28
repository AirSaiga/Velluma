# NLE-ADF 3.0 自适应融合写作台（领域档案）

> 本文自 AGENTS.md 拆分而来（编辑本领域代码前必读）

前端默认且唯一的写作路径。核心理念：**作者永远在写，AI 在画布上柔性共生**——不预设拍划分、不跑整章管线前置；作者进章节打字即激活辅助层。与已归档 BS-ADF 步进模式的根本区别在此。施工/事故史见 `docs/incidents/nle-adf.md`。

设计文档唯一权威（本文不重复其内容）：章级谋篇 `docs/chapter-planning-spine.md`；上下文装配 `docs/knowledge-retrieval-plane.md`；约束治理 `docs/constraint-governance.md`；自动阅读与闭嘴 `docs/reports/auto-read-quiet-learning.md`；spine×大纲合流 `docs/reports/spine-outline-merge-feasibility.md`；AI 视角面板 `docs/ai-view-panel-guide.md` + `docs/reports/ai-view-briefing-feasibility.md` + `docs/design/ux-redesign/09-ai-view-redesign.md`；写作台布局 `docs/design/ux-redesign/08-writing-desk-total-redesign.md`；deai 挂点 `docs/deai-integration.md`。字数硬闸门/ghost_guard 十检/RAG 记忆流全文在本文「关键质量护栏」「RAG / 记忆流」节。

## 端点总表

| 端点 | 用途 | 备注 |
|------|------|------|
| `POST /adaptive/heartbeat` | 心跳感知，响应携 dock_parts/direction_cards/canon_hints/意图信息 | 活跃防抖 3s / 停顿 4s+光标段尾 |
| `POST /adaptive/stitch-ghost` | 幽灵草稿（SSE 打字机） | mode 五档：stitch/continue/burst/open/outline |
| `POST /adaptive/settle` | 手动沉淀（Ctrl+Enter，纯手动无自动门槛） | 另触发 event_scout 候选事件 |
| `POST /adaptive/finish` | 完稿审计 | 报告残句条目可走 fix-sentence；响应顶层 `reader_ledger`（01 读者清单：本章新知道/已经知道/还不知道按计划章分桶，零 LLM 纯章号算术，三段全空不设键） |
| `GET /adaptive/opening-card` + `POST …/opening-card/touch` | 开章卡（01 下一阶段 M1）：空章「打算」页顶部四面镜子（该揭/别说破/线头/此刻）+ 专用计数（shown/expand 独立 jsonl，05 瘦身口径） | 零 LLM 纯查表；三规则宪法（真实总数+口径徽标/就地展开/空集零像素）见设计稿；设置弹窗可关 |
| `POST /adaptive/ask-book` | 问书（04 下一阶段 M1-M3）：行间 `??` 手势 → {kind,text,sources} | **图书管理员不是合著者**：六类纯代码直答（线头/该揭/距离/上次出场/谁知道/哪章写过，零 LLM）→ M2 意图解析笼（LLM 只翻译，名单外名字硬闸拒答）→ M3 材料内合成（引用出处 id 必须都在材料袋，编造整稿拒收）；not_found/no_match 是合法答案；问题原文落 data/ask_book_metrics.jsonl |
| `POST /adaptive/fix-sentence` | 残句定点修复 | 只产修复句不改正文，采纳才替换 |
| `GET /adaptive/model` | 世界模型快照 | 副驾「调试」tab（`InspectorPanel.vue`） |
| `GET/PATCH /adaptive/spine` | 章级软脉络 | `chapters.spine` JSONB，部分合并；2s 防抖自动保存 |
| `POST /adaptive/spine-suggest` | 谋篇建议 | 1×creative 建议不落库（D-4 红线） |
| `GET /adaptive/active-beats` | 活跃节拍微标数据 | 与 stitch/dock 同一份 outline_nearby 计算，纯算法，前端防抖 800ms 拉取 |
| `GET /adaptive/context-preview` | AI 所见预览 | 与 stitch 装配同源（见「上下文装配」节） |
| `POST /adaptive/event` | 协作埋点写侧（**05 瘦身**：仅机制四件+传感器，词表见 `adaptive/events.py` 模块头；`GET /events/summary` 聚合端点已拆） | 本地 `data/collab_events.jsonl`，零上报；book_id 服务端解析防伪 |
| `POST /adaptive/auto-read` | 自动阅读（切章离开发枪 + **进章回场补读**双触发） | 哈希幂等 + 同章 300s 间隔 + 每书每日 30 次预算闸 `services/adaptive/read_budget.py` |
| `POST /adaptive/read-entities` | 全书向导阶段 A 认人 | 只产草稿不落库，作者勾选才建 |
| `POST /adaptive/reader-feedback` | 读者反馈（按需触发） | 检查分区消费 |
| `GET /world/context-card` | 情境浮卡 | 选中 1-12 字或点击 @/# 提及；解析不到静默缺席 |
| `POST /world/parse-event` | 世界速记（Alt+N） | 只产草稿绝不落库，作者过目入账 + 6 秒撤销胶囊 |

⚠ 端点以代码为准：**不存在** perceive/detect-branch/plan-suggest——感知与规划建议均由心跳响应携带。

## 状态机与激活

- **双轴状态机**（`useGenerationSession.ts`）：`authorLane`（idle→composing→ghostStitching→settling，前台主线）+ `aiLane`（dormant→perceiving/suggesting/assisting/digesting/analyzing，后台）。两轴并行不阻塞，与旧 `stage` 单轴（legacy step）共存。
- **激活**：作者进章节打字 ≥4 字 → `enterAdaptive(chapterId)` 置 `authorLane=composing`（不跑 startBeat 管线）。辅助层（`useAdaptiveAssist.ts`）据此挂载。
- **Spark Dock 解耦**：gate 从 stage 解绑，`authorLane=composing` 即激活（零件源从拍卡改为心跳供给 + 章级兜底）。
- 所有辅助触发全部柔性可忽略。

## 感知常驻（用户拍板「无论切到哪都不停感知，除非关闭应用」）

- 切页只 `detach`（解除编辑器监听/中止需活编辑器的 stitch SSE），pending 感知计时器照发。
- 卸载后心跳用 `_lastCtx` 上下文快照（带章号防串章，切章后旧快照作废），结果进世界模型缓存，回台秒弹可用。
- **回台秒弹的舱内零件归属闸（2026-09-17）**：写作台无 keep-alive，切页往返=remount——`WorkspaceView` 章切换 watch 首跑（prev=undefined）曾恒清舱，把 detach 保留的零件当场清空（感知链全部重跑）。现 `useSparkDock.setSparkPartsForChapter` 携章 id 记录归属，remount 首跑只清「归属 ≠ 当前章」的存货（换书/换章直落新章仍防旧件串章）。
- 心跳响应带**章节纪元守卫**：发送后切章 = 旧章感知产物整包丢弃（防错章零件污染秒弹 + 生发档让路压制新章刷新的窗口）。
- 全量停机只随应用关闭发生。

## 心跳与挂件铁律（`/adaptive/heartbeat`）

后端 orchestrator 跑感知决策（B7 起方向权重退役——salience 热层影子 trace-only + dock 具名提示单车道，纯算法 0 LLM）+ 组件（意图反推 0-1 LLM / 未来推测 / 挂件生发 / Canon 感知）。

### 挂件功能槽位化（导师裁决：内容分类学→功能分类学）

作者必须能看懂「选这枚会发生什么」。四槽位（五向 direction 标签系已退役，仅存分析面）：

- **landing**：接着写 = 物理落点，恒居首位，固定副行「接着刚才那句写」。
- **toward_beat**：通往大纲就近节拍第一步，副行 note=节拍原文「通往「…」」。
- **echo**：呼应前情/读者期待。模型报 `echo_ref` 序号、后端回查素材原文拼 note「读者在等：…」「呼应前情：…」。**note 一律后端拼装不经 LLM**（模型自由创作出处 = 编造风险铁律）。
- **ambient**：纯氛围，副行留白——留白本身是信息。

槽位拿不到出处即降级 ambient（标签必须承载真实出处否则不标）。`_finalize_parts` 纯函数规整 + 槽位序排序（对拍 `test_dock_slots.py`）。前端 SparkDock 两级层级（主行画面 / 副行 10px 灰功能出处 ▸/⚑/◆）+ 槽位排序；舱顶自解释行「卡住了？点一个画面接着写」。

### 素材纪律

期待/伏笔账本与前情回响素材块带 [N] 序号供 echo_ref 引用（dock prompt 的 echo 槽位分节按 `has_echo_mat` 编译：无及格素材换「允许零呼应」柔性变体，有素材逐字节零变化）：

1. **文流第一**：与当前段最后一句直接衔接。
2. **大纲节拍降位**「几步外目的地」：只给通往它的第一步、绝不呈现节拍场面（对白显式禁）。
3. **场景锚定**（导师裁决两分法）：**氛围件**（光线/灰尘/远景/声响）自由生发不算发明；**上手件**（人物握拿放捡掏开的物件）必须有出处——判据是「作者接了它欠不欠连续性债」。
4. 禁提前搬后段剧情。

**节拍保全检验**（唯一主判据，替换旧「对白禁令」）：写进正文后大纲那一拍还完整可写吗——写不坏节拍的才是第一步；节拍事件与紧接反应（被打断/惊）都是作者的，节拍内其他人物只许「在来的路上」不许「已到达」。**节拍>推测**（冲突时以节拍为准只取情绪）。**第一优先=物理落点**（1 枚必须是作者最后一句的物理落点：抽象感慨→人物主动小动作）。

注入**大纲就近节拍**（`outline_nearby.py` 共享判据；**未来推测组件同源注入**，推测输出带 `stage` 枚举 now/approach/beat/after）。**接缝裁剪** `_prebeat_projections` 把 beat/after 挡在挂件取材池外（切断供给>命令拒绝），dock 缓存签名基于过滤后集合（对拍 `test_dock_prebeat.py`）。**陈词嗅探** `CAMERA_STOCK_PHRASES`（目光失焦/轮廓模糊族不进菜单）。stitch 零件落地「正文事实最高优先」改造出口。

### 停顿档同步钳制

- `SYNC_COMPONENT_TIMEOUT_S=12s`（`orchestrator._activate_sync` wait_for 超时放弃本轮产出、下轮重算）。
- `_sync_inflight` 在飞去重（防慢端点下两个停顿心跳并发双烧 LLM）。
- ⚠ 实测边界：mimo-v2.5 对「节拍对白」禁令三连不服从——prompt 杠杆已尽，归模型 A/B 变量；prompt 已加「优先从当前段落生发不得整句照搬」（mimo 会把推测逐条压缩成挂件）。

### 卡片舱入口 = Tab 唯一（用户拍板）

- 自动弹出全线退役：`useSparkDock.SPARK_DOCK_AUTO_POPUP=false` 总开关封存停顿秒弹/响应侧自动弹/幽灵落定回弹三路（置回 true 整体恢复）。
- Tab 恒**强制重算**唤醒（`force_refresh=true` 跳过后端缓存命中，每次新鲜批次；连按由 `_summonInFlight` 合并）。
- **Tab 重算失败可见化**：本地端点连接错误快速失败不重试（client.py 本地豁免）、重算失败舱内出朱色报错行、命中缓存旧件明示卡龄——失败不再静默。停顿心跳照发（感知/走向卡/保鲜不中断），只是不再自动弹舱。
- **思考指示器**：光标处薄荷绿脉冲点（`ThinkingIndicator`）只随显式动作亮（Space 续写/Tab 点名含在飞挂起期/burst/点火/细纲扩写）；停顿全程光标零反馈、后台感知保持安静（waiting 态已整体删除，对拍 heartbeatSeam 接缝四）。

### 句子级闸门（闭嘴到端）

- 段落停在半句（`paragraph_source.ends_mid_sentence`）时不生发、不回缓存旧件，且响应带 `dock_muted=true`——前端据此清舱收卡。空段=段界不判半句（勿回退）。
- 写完句子是 Space 续写的活；Tab 显式点名（`summoned`）豁免（作者主权）。

### 感知组件杂项

- **canon_watch 出场判定**：实体名字挂在 `ent.character.name` 访问链（旧 ChapterEntity 与 world 适配器同）——**勿再读顶层 `.name`**（恒空）。
- **矛盾检测 `_find_contradiction`**（旧裸子串 `_has_contradiction` 已废）：只留**死活对**（活着×已死/死了/阵亡/牺牲）；≥2 字 + jieba token 边界匹配（连续 token 拼接恰为该词，杜绝嵌词；jieba 缺失退子串柔性红线）；返回 (设定侧词, 正文侧词) 带方向，conflict 带 `pair` 字段；卡片文案点名矛盾「正文写「X」，设定是「Y」——」。对拍 `test_contradiction_pairs.py`（10 项：旧误报全消/真矛盾命中/双向/嵌词不中/pair 贯通）。

## 在场制 × 分镜组 × 临时通行证

- **在场投影 `onstage_projection`**：世界书+场景钉压缩出「本场在册」实体/资产白名单。三档物质性：T1 氛围件自由生发 / T2 上手件须指源 / T3 在册白名单——**代码只执法 T3**。dock prompt 按在册坐标系生发。
- dock 缓存键并入 `presence_fingerprint`（场景钉+叙事时刻）+ `DOCK_PIPELINE_VERSION` 版本盐（现值 `v2.3_suffix300_20260913`；**规则大改递增即全量缓存失效**）+ 实时 word_count（上下文变即重算）。
- **对白分镜组**：末句对白优先（末行整行以开引号起即判对白模板——行首判据天然排除名言）。
  - reply = 受话人接话微前兆（固定 note，锚对白本身无出处义务）。
  - prop = 在场道具/人物特写（`anchor_ref` 指认在册序号、后端回查拼 note，指认失败降级 ambient——echo_ref 同防御哲学）。
- **T3 在场边界影子检 `dock-onstage-boundary`**（registry 登记 shadow 只落台账）：挂件出现非在册名 × 上手动词框架即疑点，正文已提及名豁免。
- **涌现角色临时通行证（Guest Pass）**：正文高频未建档人名入册为素材——jieba 提名 + 子串计数 ≥2 双重核验（分词漂移免疫）、≤2 名封顶、泛称亲属词停用。
- **别名归一拦截 `_is_alias_or_ambiguous`**：阿X/小X/老X 昵称与 X叔/X姐 类尊称的核心字配已知名**尾字**（王叔→「王」命中「工头老王」、不会错绑「王阿婆」——尾字婆）。唯一命中归主不发证、多命中（林尘/周尘并存的阿尘）歧义同样压制、零命中照发（明姐流程不受染——「明」不命中任何尾字）。对拍 `test_dock_onstage.py` TestAliasCanonicalizer。
- 心跳响应带 `onstage_guests`，前端出「录入档案」直达入口（建档往返：模块单例存光标 + pos 钳位 + 指纹失配退文档尾）。
- **意图衰老闸 `INTENT_STALE_CHARS=100`**：反推后正文推进超 100 字未刷新即不绑旧意图。
- 对拍：`test_dock_onstage.py` / `test_subject_lock.py`。

## 续写（Space → `/adaptive/stitch-ghost`）

有零件=缝合续写 / 无零件=顺句续写。SSE 打字机灌幽灵草稿，复用 `useGhostDraft`。S2 起四模式 prompt 均注入文风：正面画像块 + 作者笔迹示范 few-shot（`style/retrieval.py` 按当前上下文检索 k≤2，无样本零变化）。

- **stitch 追加式契约（勿回退拼回）**：幽灵纯追加在光标后、原句已在画布——prompt 只要求从断点直接续（禁复读原句/不重说断点附近的词）；路由侧「拼回」已废除，改**复读剥离** `_strip_fragment_prefix`（等价类前缀匹配，语义变体不剥）。模型复读原句必致屏幕重复。
- **接缝三护**：
  1. **压缩改写首句豁免**——压缩模型看不到作者断点，会把补完断点的首句当修饰删除致半句悬空。`_split_first_sentence` 首句物理摘出、只压缩剩余、产物=首句+压缩稿；压缩 prompt 带断点尾句坐标（首句超 target×0.6 退整稿路径）。
  2. **半句断点尾缀复读 `_strip_fragment_tail_repeat`**——模型从悬空处重启复读的是原句**尾缀**非整句。断点非句末且产出以尾缀开头即剥；句末断点不开此闸（同词开头是新句复用词汇不是复读）；切割点后标点保留。对拍 `test_stitch_gates.py` §6。
  3. **双开引号碰撞剥除 `_strip_colliding_open_quote`**——断点=悬空开引号 × 幽灵以开引号起头，直接拼接会产生成对闭合错乱的双开引号；剥幽灵侧开引号（stitch/continue 双模式）。对拍 `test_stitch_gates.py`。
- **中插桥接（FIM）**：骨架跳写、光标停在上下文之间时请求带 `suffix_anchor`（**光标后 ≤300 字后文锚**；前端 `_suffixAfterCursor` 取 ≤300 带、后端 dock 入口与两 prompt 编译器同口径 `[:300]`；心跳与 stitch 双路上行）。prompt 注入双端边界与桥接铁律、桥接态断点改取光标前文；产出尾部接缝 `_normalize_bridge_seam` 归一（≤24 字最长重叠优先，归一在字数闸/返修环之前）；dock 侧 `dock-bridge-overlap` 闸拦「桥接机位与后文 ≥4 字重叠 = 提前写掉已写事实」；语义版 `dock-bridge-overlap-semantic`（shadow 双跑只落台账，2026-09-23）补字面盲区——改写式预演（「明姐擦干手走向门口」vs 后文「明姐端过来脸盆」字面 <4 字）由向量比对抓，转正前不丢件（对拍 `test_dock_onstage.py` 的 `test_bridge_semantic_shadow_dual_run_keeps_part` / `test_bridge_semantic_shadow_skipped_without_suffix` 两用例）。
- **心跳/挂件侧桥接取源 + 供给切断**：心跳 `recent_text` 桥接态改送光标前 ≤500 字窗口（`_anchorRecentText`，与 stitch fragment 分支同判据；`_lastCtx` 感知常驻快照同口径）。后端 `build_dock_generator_prompt` 桥接态（`is_bridge`）切断推测/方向猜测/就近节拍素材块——三者全以含后文的画布全文推导 = 后文剧透，供给切断>命令拒绝（`intent_guess` 在 dock_generator.run 消费前清零，含 note 拼装兜底）；空 suffix_anchor 逐字节零变化。对拍 `test_dock_prompt_compiler.py` TestBridgeForm + 前端 `heartbeatSeam.test.ts` 接缝三。
- **主体锁 + 白描封杀令**：单焦距主体守恒律 `pick_subject_lock` 三锁——物镜（prop/ambient 只写器物/环境自身物理感官，情绪不走人物走物件）/ 发话（landing/speaker 焦点钉发话者单人，其余人等下一笔）/ 静音（reply 只写受话者开腔前的缓冲）；自定义输入不锁。`render_system_blocks` 末位「白描契约与假感官封杀令」块（stitch/continue 专属、空串拼接零变化，措辞用户逐字拍板）。**唯一权威在文风模块** `services/style/texture_contracts.py`（2026-09 收编批；支持按书覆盖 `books.texture_contracts`，装配链 bundle→builder/预览同参透传），病灶词执法词表经洗层/上屏快检/完稿审计旁路合并——详见 `docs/agent/style.md` 写作规矩节。
- **幽灵死亡收割 `reapGhostIfDead`（勿删）**：作者退格/选删亲手删光幽灵（而非 Esc 蒸发）时 ghostActive 残留真值——僵尸态吃 Tab（结构闸「ghostActive 只吞不唤」）、禁 Space、卡 authorLane 在 ghostStitching、sticky 卡舱恢复等不到落沿。RichTextEditor onUpdate 每个文档事务后扫一次：状态说有幽灵而文档扫不到 ghostDraft 节点即按「作者亲手蒸发」收尾（埋 `ghost_discard` 供学习回流、不弹理由 toast 问第二遍）；部分删除/改词不触发（mark 存活走 ghostDirty 微调语义）。暂留态天然豁免（ghostActive=false 收割不看）。对拍 `__tests__/ghostReap.test.ts`。

## 三键承诺阶梯 + 改稿自动捕获（03 下一阶段，2026-09-18）

- **三键阶梯（防呆交互模型，作者逐点拍板）**：**Tab=采纳**（正承诺：转正为正文，书签开始跟踪；回场光标在暂留段内时也走此键）/**Enter=暂留**（零承诺：幽灵不蒸发停在原地，光标移到其下新行续写；一期一个暂留位——新暂留/新召唤蒸发旧的）/**Esc=丢弃**（负承诺：蒸发；60s 找回窗内重按 Space 原样重现不重新生成，一次性消费）。最易手滑的 Enter 映射到零承诺动作——误触无害。**上屏可见性（引导体系重构 2026-09-20）**：前 3 枚幽灵在幽灵尾随附一行「Tab 采纳 · Enter 暂留 · Esc 蒸发」（CursorLayer 与疑点条同锚，确实显示过的那枚落沿计数，`useProgressiveHint('ghost_three_keys')` 淡出）。
- **上膛纪律**：流式灌出期间按键只打断不采纳（中止在飞 SSE，`session.setAdaptiveAbort` 注入 `abortInflight`）；GHOST_DONE 后 400ms 缓冲窗内同（防生成延迟期误触）。**判据=`useGhostDraft.ghostStreaming`**（beginGhost 起/GHOST_DONE·commit·evaporate·reap 止——session 的 stitching 是旧路径遗物从未置真，交叉验证修正）。
- **暂留终局**：回场 Tab=转正（走 commitGhost 统一出口）/光标在内 Esc=丢弃（「看过了但没要」强信号，`ghost_discard` 带 parked 标记喂学习）；新召唤/复位/切章都清暂留。**暂留位不缓存位置**——一切范围操作现扫 ghostDraft mark（暂留期间编辑会使缓存位置漂移，删错区间=数据损失；交叉验证修正）。
- **改稿自动捕获（deai 数据飞轮零操作化，M1）**：采纳瞬间暂存 AI 原样原文 + 首尾书签（纯内存 ProseMirror position，不进保存的 HTML）；`useGhostPairTracker.mapTrackedPositions` 随每个文档事务映射（RichTextEditor onUpdate 挂点）——插字后移/删句靠拢/整段删除塌缩为零宽守原地（删了重打照样成对）。自动保存时「对比并更新」（同一幽灵只留最新版：POST 新对+DELETE 旧对）；切章定稿聚合提示「本章记下 N 对（可撤销）」。干净采纳静默跳过；塌缩=完全否决不成对。对拍 `__tests__/ghostPairTracker.test.ts`（17 项）。
- **视觉（M3）**：幽灵边界轻增强=mint 点线下划线（边界虚线方案，框体已否决）；转正段「AI 来源·未审」细虚线标记（`extensions/GhostTrack.ts` Decoration=书签可视化，碰过即消）。
- 数据纪律：bad 由构造保证=AI 原样（≤100 字契约窗，一期只收短稿）；source=auto_ghost/capsule/manual_mark 三源同池；六闸与人工过目入库侧不变（`docs/deai-integration.md` §5a）。

## 细纲胶囊

- 入口：Alt+O / 输入 `[[` / 选中文本转换（`extensions/OutlineNoteNode.ts` + `OutlineNoteChip.vue`）。作者亲笔剧情速记以胶囊嵌在正文任意位置 →「落笔扩写」走 stitch-ghost mode=outline。
- 双端锚定：胶囊前 500 字 + 后 300 字；目标字数解析速记中「约N字」，clamp 100-800、缺省 400；×1.6 压缩重试 + ×1.5 句界截断硬闸门（闸门全文见本文「关键质量护栏」节）。
- 扩写启动即塌缩为钉 ⚑ 可再扩写；**会话级，存盘剥除**（与幽灵同契约，`stripGhostDraftHtml` 一并剥 `[data-outline-note]`）。
- 编排经 `velluma:outline-expand` 事件解耦（`useAdaptiveAssist.requestExpandOutline`）。

## 问书（行间手势速查，04 下一阶段）

- 入口：行内输入 `??`（`extensions/AskNoteNode.ts` + `AskNoteChip.vue`，与 `[[` 胶囊同族手势；**半/全角两形态都认**——中文标点规则会把中文后的半角 `?` 即时转 `？`，只认半角则手势永不触发，交叉验证修正）；浮层输入问题 → Enter 派发 `velluma:ask-book`（WorkspaceView 编排调 `/adaptive/ask-book`）→ 答案以幽灵式浅字浮现于行间：**只读、不可采纳、不进正文、Esc 蒸发**（与幽灵同视觉语言，无采纳语义——图书管理员不是合著者）。
- 出处点验：答案逐条 sources 可点（章→就地切章；地点/伏笔/真相→世界页深链）——唯一的跳走动作，只发生在作者主动点击。
- **会话级，存盘剥除**（`stripGhostDraftHtml` 一并剥 `[data-ask-note]`；renderText 空串不污染 word_count/正文提取）。
- 后端六类直答/LLM 笼契约见端点表；零数据书全答「没查到」（零变化契约，不设补偿）。

## 章级谋篇（spine）

- `GET`/`PATCH /adaptive/spine`（`chapters.spine` JSONB，部分合并；2s 防抖自动保存）+ `POST /adaptive/spine-suggest`。
- **叙事引力流面板**（spine×大纲单轨合流，路径 C 见 `docs/reports/spine-outline-merge-feasibility.md`）：🎯方向行（spine.intent 高亮锚）+ 锚点 chips + 📝情节节拍区（outline_text 迁入，InspectorPanel 旧大纲卡已删除）单卡连贯。**数据层双字段与 prompt 剂量位零改动**（分割边界=控件边界，maxlength 拦截整段粘贴进方向行）。
- 活跃节拍微标「▶ 续写正朝这拍走」= `GET /adaptive/active-beats`（与 stitch/dock **同一份** outline_nearby 计算，纯算法，防抖 800ms 拉取）。
- **强制冲刷**：`velluma:flush-planning` 事件——useAdaptiveAssist 的 summonParts/requestContinue 入口 dispatch → InspectorPanel 监听执行 `chapterSpine.flushNow()` + outline 500ms 防抖冲账；双保险=心跳上行本就携带 spine_intent/outline_text；节拍区 blur 也冲刷。
- OutlineView 全书大纲页编辑经 store 响应式回流（textarea 直绑 store 值，draft 仅记作者输入）。
- 走向卡 ⚑ 挂锚点（serves_anchor 写入/提取双侧代码闸）；pending 锚点关键词命中 → 纯算法进度判定进心跳；带 branch 的临近锚点置顶为硬提示卡（选向即决岔）；finish 报告附 spine_note（未兑现锚点仅提示不阻塞）。

## 意图感知

- **层2 意图三级源链**：**spine 打算短路**（confidence 0.9、0 LLM，作者写了打算反推直接让位，纠正即时生效）> **大纲转化**（0.85，卷首致辞过滤：引语/《》/超短指示行不当本章弧线）> **LLM 反推**（0.55/0.4 + 证据回查闸：arc 依据必须逐字出自正文，编造降信跌破 dock 消费阈 0.5）。
- **「不对」纠正手势**：打算 tab 意图行一句话修正落 spine + intent_correct 埋点；下次心跳带 spine_intent 触发层2短路 + dock 缓存签名 bust（纠完舱即换向）。
- dock toward_beat 无大纲节拍时由反推 next_direction 供料，note 后端拼装如实标「AI 猜的」（模型自由创作出处=编造风险铁律不变）。
- **线A stitch 意图兜底链**（assemble_stitch_context）：请求意图 → 大纲就近节拍 → 层2 inferred/baton，置信阈与 dock 同 0.5，纯 SELECT 不走 get_or_create 读路径，仅 stitch/continue 开（burst/outline/open 各有方向载体）。`build_continue_prompt` 按 `intent_source` 分档措辞：inferred「AI 猜的，对不上就忽略」/ baton「承接上一章」/ 目的地框逐字节零变化。
- **线B 意图画像**：反推 prompt 注入前几章 spine 意图轨迹 ≤5 条「第N章：…」——学作者写意图的粒度与口吻不抄内容；纠正量 ≥2 追加「宁答方向不明别硬编」保守指令。
- **线C 章首接力棒**：spine/大纲短路上移到正文体量闸之前——空章写了打算也立刻上桌；无材料且正文 <100 字时 previous_summary 确定性接管（source=baton / 0.6 / 零 LLM 不空猜）。dock 只消费 source==inferred，前端猜测行 v-if inferred——baton 对双侧天然隐身。

## 续写质感治理（治「太显式」）

1. prompt 侧意图块重框「几步之后的目的地」（不给节拍场面）+ recency_pin 在场名单重框「一致性校验资料，不是登场名单」。
2. **双轨生成契约** `texture_contract.pick_contract`——motion（动作推进，旧行为零变化）/ texture（停在当下细写）两档进 stitch prompt；槽位映射 landing/toward_beat→motion、echo/ambient→texture。
3. 输出侧代码闸见「约束治理」节 ghost_guard（beat_rush live+rewrite / cast_roll_call shadow）。
4. 质感密度可测量化进 fingerprint texture 键 + finish 质感样本候选（见文风领域）。

## 关键质量护栏（事故根因，勿回退）

> 各护栏的事故经过见 `docs/incidents/nle-adf.md`；此处只留规则本体。已归档引擎（`_deprecated/bsadf/`）里的护栏仅作迁移取材，不随 live 代码演进。

- **字数硬闸门**：超 target×1.6 带压缩反馈重试，末次仍超句界截断到 target×1.5（截断上限必须 ≤1.6）；末段（结局段）豁免截断。**adaptive 现役形态**：outline 走保尾双闸（`_truncate_keep_tail`）；stitch/continue 走「保头截断 + 压缩改写」——超 ×1.6 先 `_truncate_at_sentence` 保头截到 ×1.5，截取稿发回模型按目标字数压缩改写；压缩产物仍超硬限对压缩稿再句界截一次，空产出回落截取稿（永不劣于纯截断）。**微镜头免压缩**：stitch 且 target ≤60（`MICRO_STITCH_TARGET_MAX`）超硬限保头句界截断即止、不走压缩改写，同窗旁路 deai 抛光与 P2 残留句级修补（残余禁词由 P1 洗层兜底）；先复读剥离后量配额。**burst/open 同进两级闸**（闸只抓 ×1.6 严重超产、正常浮动不碰）。**接缝三护**见「续写」节（①断点衔接首句豁免压缩 ②半句断点尾缀复读剥离 ③双开引号碰撞剥除）。对拍 `test_stitch_gates.py`。
- **REFINE 完整性闸门**：补埋输出采纳前强制句末完整性校验，回退后丢失过半则整段放弃（宁缺勿残）。
- **enrich 幻觉闸门**：空种子禁自由扩写；剧情关键词/零接地双向过滤。
- **POV 名闸门**：状态卡已知 POV 角色时正文必须出现其名至少一次。
- **残句门禁与单条修复**（`workflows/sentence_integrity.py`，在役）：高精确度正则扫残句（宁漏勿误），`repair_single_defect` 定点修复（1×creative + REASONING_DISABLED + max_tokens=1600，批处理上限 5）——现服务 `/adaptive/fix-sentence`。
- **上屏前快检 ghost_guard（`services/validation/ghost_guard.py`）**：stitch-ghost 完整文本生成后、GHOST_DONE 前纯算法扫疑点，共十检。随 GHOST_DONE 上帧五类：①dead_speak 死者开口 ②canon_leak 泄底（private 标签）③secret_leak 私有短语外泄（含 3b 字段级扩展——字段分层档案的秘密/半露字段同判据）④cliche_hit 禁忌面命中 ⑤out_of_scene 人物不在场；**beat_rush 抢拍**（live+rewrite：幽灵字面复用大纲就近节拍措辞进返修环带稿改写，仅 stitch/continue 开，excise 不授权）；**shadow 四检只落台账**：location_jump 地点穿越 / cast_roll_call 名单演出 / mind_leak 思绪泄漏 / belief_leak 信念泄漏。前端感知带疑点条，local_only 由 registry status 驱动。**二期起不再是纯「只提示不拦截」**：repair 字段声明资格的约束（canon_leak/secret_leak/beat_rush=rewrite）进缝合返修环（检出→带稿改写→句级切除→拒稿不上屏，详见「约束治理」节）；无世界数据零报错契约不变。⚠ 零报错契约的反面教训：候选宇宙构造若对生产形态实体必抛异常被静默吞掉，整检会全灭数月不可见——**新检第一轮实测必须确认命中路径可达**。各检详设（promote 门槛/语料库/回归判据）见「约束治理」节与 `docs/constraint-governance.md`。
- **状态卡抽取失败**：沿用旧卡显式记 `result.degraded`（不静默）；max_tokens=1600 兜底。

## RAG / 记忆流（`recall_memories`：默认流始终打底 + 向量流增强叠加）

唯一检索入口 `services/rag/recall.py` 的 `recall_memories`（消费方：stitch-ghost 五模式 k=3、dock_generator k=2，签名稳定），三层按质量序 `merge_echoes` 保序去重截 k：

- **A 结构化前情（始终）**：查询中出现的世界实体（名/别名匹配，≤4 个）× 叙事时刻之前（`resolve_narrative_time`）的 world_events，倒序取 3 条格式化为【前情事件·类型】（世界页无数据自动跳过）。**相关性门 `echo_is_relevant`**：实体名命中≠语境相关——事件与查询段 jieba 共享词（≥2 字）≥2 个或占比 ≥0.3 才放行；无及格事件允许 A 流为空（对拍 `test_recall_gate.py`）。
- **V 向量增强（embedding 已配置时叠加——不替换默认流，A/B 恒在）**：任意 OpenAI 兼容 Embedding 服务（`model_config.json` 的 `embedding` 节：`api_key`/`base_url`/`model` 默认 `text-embedding-v2`/`dimensions` 1536；`follow_llm=true` 时连接跟随文本模型槽——creative 优先、缺 Key 回退 reasoning；`base_url` 留空回退 DashScope 兼容端点；Key 来自 model_config 不读环境变量）；`search_similar` 权重（`repositories/memory_repository.py` 查询 + `services/generation/memory_scorer.py` 计分）：alpha 0.6（语义）/ beta 0.2（时间衰减）/ gamma 0.2（伏笔）/ lambda_decay 0.1。
- **B 词法检索（始终补足）**：`jieba.analyse` 抽关键词（top 8）→ `MemoryRepository.search_lexical`（SQL ILIKE 预筛 ≤60 候选 + Python 重排：`lexical.keyword_coverage` 命中计分单关键词封顶 3 次 + 开放伏笔章 +1 + 新近 tiebreak）。**检索分流去敏**：`mask_entity_names`/`bundle_mask_names` 把书级专名+注册别名（≥2 字）从查询抹除**只喂 V/B 流**（防高频主角名霸屏），A 流保原文（对拍 `test_recall_masking.py`）。
- **写路径**：完稿重索引（`memory_indexing`）/提取确认/发布摘要块——**块文本一律落库**，embedding 仅在已配置时生成（`is_embedding_configured()` 门控），未配置不再整块跳过。检索限当前章之前（防未来信息泄露），三层同规则。

## 沉淀（`/adaptive/settle`）

- **纯手动** Ctrl+Enter，无自动字数门槛；抽涌现实体 + 可选落库（设定逆向生长）。
- 另触发 event_scout 抽候选事件进收件箱——**四道去重闸**（prompt 排除近 15 条已入账事件 + 归一化双向子串预筛 + pending 池幂等 + **拒绝史防重**：近期 30 天/近 200 条作者 ✗ 过的同义候选不再进箱，02 修缮 P3）。
- **候选出处铁律（02 修缮 M1）**：抽取 prompt 要求 LLM 逐字摘录 `evidence` 原句（≤60 字）；event_scout 落池前 `verify_evidence` 校验「去空白后为正文子串」（标点不同=改写判废）——编造出处剥除不上屏（候选保留降级回无出处档，`evidence_invalid` 计数）；前端候选卡悬停见原句、批量预览逐条引文行；旧候选无 evidence 零报错。
- 收件箱**批量裁决**（逐条预览剔除 + 6s 撤销）；积压 >5 走心跳 canon_hints 的 `kind=world_inbox` 感知带提示；settle 完成 toast 直达收件箱。**撤销=单事务端点（02 修缮 P2b）**：`POST /world/candidates/{id}/undo-accept` 删转正产物+回 pending 服务端一个 commit 完成（accept 时产物 id 记入 `draft.accepted_event_id/accepted_canon_node_id`；存量候选请求体显式 id 兜底）——旧「删事件/reopen」两请求链断的孤儿态不再可能。
- 收件箱**键盘裁决（02 修缮 M3）**：列表获焦后 ↑↓ 移动、→/Enter ✓、←/Delete ✗（纯函数 `features/world/composables/inboxKeyboard.ts`；写作页收件箱/世界页待确认/批量模态三宿主；批量模态另支持 Space 勾选剔除+Enter 确认；鼠标路径不变）。

## 完稿审计（`/adaptive/finish`）

残句/覆盖率/Canon 合规/整章审阅 + 记忆重索引 + 整章候选抽取 + **质感样本候选**——`most_textured_window` 挑本章质感最密段直投文风收件箱 `sample_candidate`/`texture_pick`，60 字头幂等去重，作者确认才入样本库。

## 系统自己去读

- 观察触发权交给系统：切章自动阅读刚离开的章（`POST /adaptive/auto-read`，内容哈希幂等 + 同章 300s 间隔 + 每书每日 30 次预算闸 `services/adaptive/read_budget.py`）。
- **回场补读（02 候选回流修缮 M4）**：进章也发枪（前端 `WorkspaceView` 进/离双触发）——覆盖「应用关闭前未切章导致整章未读」盲区；哈希幂等闸照旧兜底（读过未变=unchanged 秒回零成本），预算闸行为不变。
- **read-entities 失败不写幂等锚（02 修缮 P6）**：`extract_emergent_facts` 带 `failed` 标记区分「LLM 失败」与「无涌现」（空响应/不可解析=failed；可解析全空列表=无涌现合法）——失败返回 `skipped.code=llm_failed` 保留重试资格，无涌现照写锚。⚠ 同批顺修预存在隐患：`adaptive/schemas.py` 缺 `Any` 导入（`from __future__ import annotations` 惰性求值掩盖），`ReadEntitiesResponse` 实例化必炸——端点响应此前从未成功过。
- **用量停机冲账（02 修缮 P2a）**：recorder 内存缓冲在 lifespan 关闭钩子 + atexit 兜底双路 `flush_all_adaptive_records`——「落库失败塞回后进程退出」的尾巴不再丢账（单章失败不连坐其余）。
- 世界页待确认抽屉「通读本书」全书向导：阶段 A 认人 `/adaptive/read-entities`（只产草稿不落库 → 作者勾选才建）→ 阶段 B 记事。
- 实体/地点创建服务端按（书+归一化名+类型）幂等。
- 候选池判重全书级归一化子串 + 转正前账本判重闸（命中标 `auto_reject=duplicate` 不建事件）；无叙事锚时候选显示「第 N 章」不伪造默认日期。

## 学着闭嘴（被拒学习）

- 唯一权威 `services/adaptive/quiet_learning.py`。
- 静音集合从行为派生不落库（候选裁决史 + hint_dismiss 埋点史）；`books.assist_mutes` 只存宽恕时间戳。
- 阈值纪律：裁决 ≥3 且零采纳才静音（一次肯定胜过三次否定）；安全类（泄露/矛盾）永不静音。
- 消费=event_scout 生成侧双闸 + 心跳感知带过滤；感知带提醒卡悬停 × 收起；静音清单在副驾收件箱可见可恢复。
- 幽灵蒸发理由条（Esc ≥30 字浮可选 chips，落 `ghost_discard_reason` 攒失败分类学）。

## 生成质量视野配比

- 续写窗 800 字 / burst·outline 1200 字。
- 意图块/点火只给大纲**就近一两拍**（`services/adaptive/outline_nearby.py` 共享判据，dock 挂件同源；防整章地图诱导冲章）。
- 滚动窗句界净截 `sentence_clean_tail`（`paragraph_source.py`，context-preview 同源）。

## 设定数据双向驱动（`settings_bundle.py`）

- 章级绑定 + 书级 Canon（[public]/[private]）+ 世界观，一次加载供所有 adaptive 端点共用。
- **世界设定层优先**（world_bridge）：世界页有实体时 bundle 的角色/资产/地点/关系切换为 world 数据 + 叙事时刻推演状态，无实体回退旧表。
- 写作中感知 + 后台 salience 显著性影子（B7 起取代方向权重规划）两个层面同时利用。

## 上下文装配与预算

- stitch 装配唯一入口 `services/context/stitch_context.py` 的 `assemble_stitch_context`——stitch 路由与 `GET /adaptive/context-preview` 预览**同源共用**（**红线：禁止平行实现**）。设计权威 `docs/knowledge-retrieval-plane.md`。
- **知识平面 `services/context/knowledge_plane.py`**（条目化→选择器→完整渲染）：实体/世界观/伏笔/关系归一为**条目原子**（永不劈开）；选择器=场景恒选/在场/提及（本章全文）/时刻/作者显式（宁多勿漏）；渲染带时态标注（【此刻·t=N】）+ 折叠态优先声明 + user 尾部 recency 重钉。
- **知识字段字符截断与实体数上限已全数退役**（勿再新增：settings_bundle 渲染器、world_bridge 名单 cap、open 世界观 200 字双重截断、轻档画像压缩——「句级轻档」已被实测证伪）。
- 注入序唯一权威 `adaptive_prompts.render_system_blocks`（**事实层前于文风层**）：场景身份→在场实体[取代纯专名块]→canon→secrets→世界观→关系→禁词→回响→空间→画像→样本。
- **专名称呼表按可见文本过滤**：`stitch_context.scene_visible_proper_nouns` = 在场∪死亡∪本章提及∪本次可见文本（就近节拍/滚窗/碎片）点名；块措辞「称呼规范，不是登场清单」。legacy 书零变化；context_manifest 埋点带过滤后名单。
- 五模式+预览消费同一份注入物（任务平权）；负面清单四源合并进禁词块；previous_summary 恒选全量。
- 唯一体量约束=条目级逃逸阀 `KG_BUDGET_CHARS`（丢整条不腰斩、丢弃可见）。
- 预览带「已选/未选（原因）」两栏；路由 trace `kg_selected` 选择集 + `kg_join_dead_speak` 漏选 join 埋点。
- `budget.py` 旧截断常量仅剩历史定义（**勿再新增使用**）；`allocate` 机制保留但默认恒等。

## 约束治理

把「约束」从 prompt 文案升格为注册管理的代码资产。设计权威 `docs/constraint-governance.md`（二期=docs §11）。

- 执法可靠性序 = 供给切断 > 输出代码闸 > 确定性改写 > prompt 偏置 > 事后审计（违约三要素：手段/动机/监护缺位）。
- **`services/constraints/registry.py`** 约束登记册：id/layers/enforcement/surface/status=shadow|live|report-only|retired 是代码内数据；多层执法同 id 关联（首例 dock-no-psych=[prompt,gate]）。
- `events.py`：`data/constraint_events.jsonl`，schema 含 constraint_id/status_at_event/outcome/reason——信用分数据不可补采。
- `prompt_sections.py` 分节编译器（剂量治理通用设施，dock 是第一租户：节拍子句挂 has_outline_nearby、自检清单已删、强措辞 15+→≤4）。
- `persona_drift.py`（B5 report-only）。
- **ghost_guard 第五检 out_of_scene**（shadow）：warning 带 local_only 不进 GHOST_DONE 帧；白名单=称呼表同一产物经 visible_names 透传不重算；判据=非白名单实体×上手级动词框架 ±10 字窗；回归语料库 `validation/regression_corpus/` 准入即测试；promote 门槛=语料库全对 + ≥20 次真实命中 FP<10%。
- **输入侧 `scene_visibility.py`**：称呼表过滤迁此 + after_text 泄漏手术（仅出现于胶囊后文的名字不进称呼表；挂账残留见 docs §8）。
- **event_parser 三级匹配**（精确/双向包含/jieba token 边界——嵌词不成词不命中；名表经 `services/world/jieba_lexicon.py` 注入词典保专名单 token，注入挂点=enrich/心跳/event_scout/detect_guest_names 四处幂等）+ `lexical_presence.py` 词法兜底（participant 缺失实体从事件 note 补在场标 presence_source=lexical；四调用点统一同一函数；死者不复活/歧义不填/不回写事实源）+ 切片条「据正文推断」badge + `scripts/backfill_event_participants.py` 回填工具。
- **明确不做**：constrained decoding / 实时 judge 拦截 / 多轮重试（dock 靠过采样 4-6 枚代替）。
- **缝合返修环 `services/validation/repair_loop.py`**（用户拍板「可慢不可错」）：检出硬违规 → 带稿改写×1 → 确定性验收零违规才采纳 → 句级切除 → 拒稿 GHOST_REJECT。插点=字数闸后 deai 前；单次 stitch creative 3 次封顶；切除三豁免=衔接锚句/outline 末段/剩余≥max(目标×0.6, 80字)。
- **拒稿熔断器**：章级滑窗 10min ≥2 次拒稿 → 降级带病上屏 + 合成 warning quality_breaker（老化自愈）；toast 逃生舱「仍以疑点提示上屏」= materializeRejectedGhost。
- **两级独立开关**：status 管进帧可见性（ghost_guard local_only 读 registry.status_of()，不硬编码）；Constraint.repair 字段管返修资格（fail-closed 缺省 none，repair_eligible 三重门；canon_leak/secret_leak=rewrite 初始登记）。
- **终检移位 wash P2 之后**（旧链修补稿不重检的既有洞已堵）；违规原稿不进任何可回退通道（wash original_text 存过检稿）。
- **第六检 location_jump**（shadow）：转场动词 11 词 + ≤2 字填充紧邻作用域外地点名；闭包=场景钉自身+祖先+后裔；非 world 书/无场景钉/无地点整检关闭零变化；语料 location_jump_cases.json 准入即测试。
- **语义抢拍闸全 shadow 双跑**（`services/validation/semantic_overlap.py` 通用 A-vs-B 余弦比对）：纯 API 比对走 `get_embeddings_api_only()`（绕过 SQLite 存储门控；写侧仍走 get_embeddings 正确空转省钱）；阈值已实测定档（2026-09-24：beat_rush 0.78、suffix 撞车 0.80 维持，依据 `docs/reports/semantic-threshold-calibration.md`）；dock 语义版 + ≥3 字面加强版双跑落台账、stitch 幽灵 vs 就近节拍 shadow；转正只走返修不切除。⚠ embedding 批量超 20 条会整体 400 静默全空——`embedding.py` 已透明分批（EMBEDDING_BATCH_SIZE=20），改发送路径勿绕过。
- GHOST_DONE 增 repaired/breaker_open 字段 + 前端 GhostRepairedChip「已自动修正 N 处穿帮」（薄荷系只展示计数不暴露原稿）。

## 画布即事实源

- 写作台无生成预览层；作者写的即真实文档；沉淀只做后台消化（抽实体+可选落库），不产生第二份文本。落库由 `ChapterEditor` 的 `update-chapter` 机制实时覆盖。
- **「当前段落/已写内容」取源唯一权威 `services/adaptive/paragraph_source.py`**（`resolve_current_paragraph`：实时段→剥 HTML 画布尾/全文；对拍单测 `test_paragraph_source.py` + `test_world_model_liveness.py`）。层 1 事实（layer1_facts）只是沉淀审计账，**不得代替正文**进 prompt/审阅对象/已达成判定。
- `world_model.snapshot` 对事实带**派生活性**（规范化文本仍是画布子串=活，删改后过期、贴回来自动复活，不回写）；`fact_count/total_words/live_facts` 只计活事实。
- fix-sentence 匹配与 post_process 审阅对象同走 `written_text` 口径。

## 写作台「桌上一张纸」布局

设计稿 `docs/design/ux-redesign/08-writing-desk-total-redesign.md`。纸列是唯一常驻主角，三边各司其职。

- **左是书**：左缘书签 `ChapterSpine` 点开目录抽屉 `ChapterTocDrawer`；无选中章时纸面本体即目录页 `TocPage`。
- **右是 AI**：右缘助手栏 `AssistRail`（点击制；栏位序：AI 辅助总开关（带状态点）/打算/此刻/本章/检查/AI 视角/？快捷键一览）+ 浮出助手面板 `InspectorPanel`（单分区壳贴栏左开、Ctrl+\\ 固定；检查图标 6px 朱点=完稿报告到达未看）。
- **中间是我**：纸面上只有作者写的与递到眼前的。

### SparkDock 卡舱行间推挤化

- `extensions/InlineDock.ts`（TipTap Extension + ProseMirror WidgetDecoration）+ `presentation/InlineDockHost.vue`（高度手风琴宿主）把卡舱挂进正文流——锚=光标段后（`useSparkDock.sparkAnchorPos`，sticky 态段落粒度跟锚）；Tab 唤起在段下方撑开 ~200px 推开后文（**0% 遮挡**）。
- 选区安全=装饰纯视图层（文档/undo/getHTML 零触碰）+ `stopEvent`/`ignoreSelection`；关沿经 Host 收折动画 transitionend 后才摘装饰（`requestInlineDockRemoval` 带重开竞态守卫）。
- 舱内事件经 `inlineDockBridge` 模块桥回 WorkspaceView；`.ProseMirror` 加 `overflow-anchor:none` 防原生滚动锚定与 scrollIntoView(nearest) 互搏。
- **幽灵三条（疑点/返修/洗层）仍走 `CursorLayer` fixed 浮层贴幽灵尾**。
- 纸左页边批注点 `PerceptionBand`（圆点轨+覆态读卡右开，不占布局宽）；常驻顶栏已退役，字数进页头 meta 行。
- 列内页面头（`第N章` label + 衬线大标题 input + ⋯ 章节动作菜单：发布/灵感/审阅/全文格式整理，经 `editorHandle.formatWholeDocument`，现居 `ChapterEditorView.vue`）；正文区**无常驻格式工具栏**（选中文字浮窗保留 B/I/U + AI 润色/改写 + 黄金片段 + 这不像我；TipTap 排版扩展仍加载，仅删工具栏 UI，避免旧章节格式在下次保存被剥除）。

### 助手面板四分区

- **打算**（写前规划）：章级软脉络 SpinePanel + 大纲编辑卡 + 意图反推小字行（带「不对」纠正手势）；**开章卡**（01 下一阶段）：空章时置于计划编辑区上方——四面镜子（该揭/别说破/线头/此刻）零 LLM 纯查表，三规则宪法（计数=真实总数+口径徽标/点一下就地展开/空集零像素），设置弹窗「写作台」可关。
- **此刻**：世界场景切片 + 候选收件箱。
- **本章**：字数与出场角色统计、本章文风、真相账本跳转（世界页 `?panel=canon` 深链）。
- **检查**（按 检查→修改→反馈 三组排布）：完稿体检按钮+报告（含 Phase D 加固：编辑审阅注入 Canon 真相 / 世界账本核对卡 / 信息差卡；**读者此刻栏**——`reader_ledger` 三段清单：本章新知道/已经知道/还不知道按计划章分桶，01 下一阶段 M2 零 LLM）、沉淀抽取结果、读者反馈（按需触发，走 /adaptive/reader-feedback）。Refinery 润色全家已拔除（stage-done→handleGenerated 整章覆写监听连带剪断，stage 轴最小拔除仅存 idle 写入点）。

### AI 视角分区

设计稿 `docs/design/ux-redesign/09-ai-view-redesign.md`，使用说明 `docs/ai-view-panel-guide.md`。

- 分区常开去大按钮；块默认折叠只留头行（头行即仪表盘：箭头/标题/N字/来源/预算条），展开即全量无嵌套滚动。
- 块正文**保字排版**（`presentation/contextBlockFormat.ts` 解析 #/##/-/【此刻】/〔在场〕/缩进档案体为排版结构——**字不增不删红线**；保字不变式对拍 `workspace/__tests__/contextBlockFormat.test.ts` 为合入前置；「原文」开关等宽逐字核对兜底）。
- 注入序切三段（事实与设定/约束与记忆/文风与笔感 + other 兜底）；来源文案前端人话化映射 friendlySource（后端零改动）；健康横幅置顶折叠；世界模型结构化摘要。
- 进分区自动装配一次 + 切章复位自动重拉；块折叠态组件内 Set 不持久化（原 ContextPreviewSection 的 open/toggle 契约已退役）。
- **「战局态势」简报卡**（`ContextPreviewResponse.briefing` 增量字段，`stitch_context._build_briefing` 从同一装配快照派生）：场景（active_scene 派生/钉回退 + bridge 中插标记）/ 在场+焦点物件（复用 dock `onstage_projection` 纯函数，legacy 书恒 None）/ 守死秘密（character_secrets+字段级 secret，partial 不入）/ 引力（chapter_intent>spine intent）。零 LLM 零新查询；**行空不入 dict**（简报层不做催收，全空仅「暂无态势」状态行）。
- 底层原始 14 块收进默认折叠手风琴（头行「查看底层原始提示词细节（共 N 字）」；「原文」开关移驻头行点击顺带展开；模式切换/刷新不重置折叠=isReloading 冻结流不置空 preview，仅切章复位）；**空块全量静音**（segments 按 content 过滤；EMPTY_HINTS 与 .blk-empty 样式已退役）。
- **preview 光标真切片**：`GET /adaptive/context-preview` 可选 `before_cursor`(≤600)/`after_cursor`(≤200) query 参——前端 `InspectorPanel._previewCursorWindow` 送光标前 500/后 150 字，传入即以光标前文取代落库章节尾部装配（中插不再读文末语境；after_cursor 只标 briefing.scene.bridge 不进装配，与 stitch 桥接语义一致）。⚠ preview 路由 **db 居第三位是直调兼容契约**（单测 positionally 传 session），新 query 参一律排 db 后。前端 `ContextPreviewBlock.key` 类型 7 键补齐 14 键。

### 快捷键与分区切换

Ctrl+1~4 打开助手面板对应分区、Ctrl+5 打开 AI 视角、Ctrl+\\ 固定/收起；Esc 逐层退出（蒸发幽灵→收卡舱→取消吸附）。切章默认分区按章节状态（空章→打算、有正文→此刻，用户手动切过即尊重）。润色与读者反馈门槛为**本章有正文**（`chapterHasContent`）。

### 已删除（勿复活）

- BS-ADF 步进 UI（GenerationStepper/StoryboardPanel/BranchDecisionPanel/CurrentTaskBar/BeatSlotCardView/FocusAssetsPanel/GhostTimeline/BranchBanner/AutoCutHint/GenerationOverlay/PlanConfirmModal/TierSelector）与 `useGenerationSession` 内步进调用逻辑已整体删除；**adaptive 是唯一写作路径，旧 step 入口不存在**。
- 前端二轮清扫清单见 `frontend/_deprecated/README.md`：session 步进尸体群（currentTask/handleBsadfEvent/轮询自愈/段文本函数族/ADF 产物 ref）、api 层 BS-ADF SSE 分发机、幽灵键位 Ctrl+Backspace、degradation.ts、副驾「结构检查」块（adfAudit 永无新数据）与「出场角色」卡（旧 character_ids 口径）、数据页「兜底记录」面板、pendingSaveText watch；快照只保留 Refinery 产物；「本章」tab 统计只剩字数。

## 编辑器本体优化

标点归一/粘贴净化/查找替换/排版 token 等编辑器自体契约与生成引擎零耦合，已拆出独立档案 **`docs/agent/editor.md`**（改编辑器相关代码前必读）。

## 故事画布与稿纸的共存（2026-11-27，设计稿 21；契约 `docs/agent/story-graph.md`）

写作工作区有两种工作形态：稿纸（本档案全部契约不变）与故事画布 `/canvas/:bookId/:chapterId?`（同一 railKey）。画布是作者显式动作驱动的「确认走向 → AI 只写当前场 → 作者修改 → 认可后继续」，不伪造打字唤醒本档案的任何链路：

- 画布任务（建议/展开/写/修订/对账）底层复用 `assemble_stitch_context` + `render_system_blocks`（mode=short_scene）与文风快照，**禁止平行实现**；「AI 所见」预览与真实调用同源。
- 两边共用 `Chapter.content_text` 唯一事实源与保存协议，通过 **Chapter 级写入 Epoch** 互斥：离开稿纸前 `flushPendingChapterSave + awaitPendingSaveSettled`；图 apply/亲笔落稿成功递增该章 Epoch 并把新正文同步回 store（稿纸再挂载看到最新稿）；稿纸旧失败保存重试前用 `isStaleRetryPayload`（失败时库内正文 ≠ 当前库内正文）拒绝过期重试；画布所有写正文走服务端 CAS（`base_content_hash`）。
- 既有心跳/幽灵/细纲/选段辅助只在稿纸正文层工作，画布不触发；`≥4 字激活`规则未降低。
- 稿纸里的场景块 `<section data-story-node-id>` 随输入/撤销/保存存活（`extensions/SceneBlock.ts`，见 `editor.md`），粘贴一律解包不复制标识；导出纯正文时净化。
- 稿纸失败保存的**重试**带 `PUT /chapters/{id}` 的可选 `base_content_hash`（sha256(content_text or "")）：库内正文已被画布/另一窗口改过 → 409 `content_changed`，旧载荷不覆盖新稿（普通自动保存不传、行为不变）；本地草稿恢复按画布写入判定过期，默认「保留画布版本」。
- 画布的「本章检查」直接调用本档案的 `POST /chapters/{id}/adaptive/finish`（残句/必达情节/真相一致/AI 通读零新增实现），正文不足 200 字时如实显示「未运行」；`post_process._llm_critique` 的软约束字段经 `_soft_text` 归一（世界页来源的 dict/list 不再让审阅崩掉）。
- 用量：图任务独立记账 `run_id=story_graph_{graph_id}`、stage `story_graph.*`、usage 新链路「故事画布」，不混入 `adaptive_{chapter_id}`。
