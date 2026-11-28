> 本文自 AGENTS.md 拆分而来（编辑本领域代码前必读）

# 世界设定层（World，★ 静态设定的唯一编辑源与生成数据源）

事件溯源式世界建模器。已有设计文档（勿重复，此处只收契约）：`docs/reports/location-interior.md`、`docs/world-writing-bridge.md`、`docs/reports/canon-world-fusion.md`、`docs/reports/implicit-graph-projection-feasibility.md`、`docs/reports/scene-transit-feasibility.md`、`docs/design/canon-fusion/`、`docs/design/truth-ux/`。时效施工/事故叙事见 `docs/incidents/world.md`。

## 数据模型与推演内核

- `world_events`：append-only 事实源，11 种事件类型；`title` 可编辑显示名，前端 `eventDisplayName` 唯一回退链：title→事件类型模板 label。
- `world_entities`：人物/势力/资产固有属性，档案在 `props` JSONB 表驱动。
  - 单分组 `group_name`：详情抽屉「分组」输入失焦即存 + 既有组 datalist 候选；资产面板按组折叠、未分组恒居首、全未分组零视觉变化；纯组织元数据**不进 prompt 档案装配**。
  - ⚠ 清空靠 repo update 白名单 `_ENTITY_EXPLICIT_NULLABLE`——显式 null 才写 NULL，勿回退成裸 `if v is not None` 跳过。
  - 分组判据纯函数 `engine/entityGroups.ts`（带对拍）。
- `world_locations`：内部构造 `parent_id` 树（`docs/reports/location-interior.md`）。
  - 渲染不变量：上图权 = `parent_id IS NULL`。
  - LocationDetailDrawer 二级面板面包屑下钻；速记/事件表单/场景钉/浮卡全房间级可达。
  - 场景作用域 `scene_scope_ids`：钉房间时祖先算在场；场景身份块带地点档案（无 intro 零变化）。
- `world_relations`：static 或事件锚定的时变关系。
- 另有地图底图表 + 候选事件池 `world_event_candidates`。
- 世界状态推演：任意时刻状态（谁在哪/生死/疆域/关系）由 `compute_world_state_from_events` 纯函数折叠推演；前后端同构（前端 `features/world/engine/`）。
  - 生死语义「出场即活」：无 birth 事件但被推演回放（move 等）的角色默认活、death 才死（有 birth 的书零变化）。同构实现：`world_repository.compute_world_state_from_events` + 前端 `engine/computeWorldState.ts`，改任一侧必须同步。
- 世界内核配套（B 系列）：事件源 v2（时序边/supersedes/time_precision）+ intent 统一存储（world_intents）+ belief 认知域 + provenance 信封与 finish 现实校验（run_reality_check）+ Depiction 呈现层（`POST /world/depictions/backfill` 回填气闸 + confirm/reject）+ 冷层 digest（world_digest_sections，stitch 双门未签发）+ salience 热层影子（trace-only，dock 具名提示走 `SALIENCE_DOCK_LANE` 单车道）+ 认知浮现三时机（`GET /world/cognition-surface` + `books.cognition_surfacing` 总开关）。设计文档：`docs/world-kernel-foundation.md` + `world-kernel-construction-plan.md`。
- 事实检查（只读，2026-11-26）：`GET /world/fact-check` 确定性核对**正式事实集内部**的引用 / 先后 / 生死冲突（零 LLM、零写入、不自动修复）——契约见下文「可校验叙事事实层 MVP：事实检查」节。

## 活舆图画布（UI）

- 单一画布（M6「活舆图」）：地图（Leaflet）承载全部实体/关系/事件；脑图透镜已退役，⇧拖建关系等手势平移至地图。**当前视觉唯一权威见下文「透视地形与中性工作台」（2026-11-25）**——默认 Three.js 全息虚拟投影（浅色明亮房间 / 深色经典全息）：可倾斜/旋转的 PerspectiveCamera + 发光网格与等高线铺在真实起伏上 + 随视图移动的投影场；地形是光，不是实体材料；2D 数字网格矢量档可选。外围退回瓷白／石墨中性面，不再全页蓝色覆盖。此前云白/手绘/柔光/仪器片/冰晶与顶视透明平面方案均为历史，不再作为现行风格；羊皮纸/烛光/古典罗盘/鎏金游标全部退役。
- **主舞台命令栏**（记录合并历史/地点/实体；AI 共创按需展开；世界观进更多）+ **世界索引弹出层**（待确认/伏笔/期待/真相/地点/事件/角色/势力/资产）；原右缘九格常驻栏退役，低频图层与底图编辑同样收进弹出菜单。
- **找东西不翻菜单 + 此刻在场 + 空态行动卡（2026-11-23 超级升级第一批，分析 `docs/design/world-redesign/audit-2026-11-23.md`）**：
  - **顶栏搜索**：`engine/worldSearch.ts` 纯函数——`buildWorldSearchIndex` 摊平人物/势力/资产/地点/事件（徽标与副文本用作者语言：人物/势力/资产/地点/事件），`searchWorld` 相关度 = 全名 > 标题前缀 > 别名/备注前缀 > 子串 > 拼音（复用 `pinyinMatch` 懒加载，未就绪退化子串）；同分偏向「去处」（人物 +6、地点 +4、事件 0），再短标题在前——⚠ 去掉类型加成，搜「村子」会被事件标题「林尘来到村子」压过地点。`presentation/WorldSearch.vue` 纯 props/emits：Ctrl/⌘+K 全局唤起、↑↓ 选、Enter 直达、Esc/点外收起、结果钮 `@mousedown.prevent` 不抢输入焦点。容器 `onSearchSelect` 按类型分流：地点 `focusLocation` + 开详情 / 事件 `focusEvent` / 实体开档案并经 `WorldMap.focusEntity(id)` 飞到此刻位置。
  - **此刻在场条**：`onstage` = 活着且此刻有推演位置的人物 + 最近顶层地点名（容差 3 个内部坐标单位，与地点标签「X在此」同口径；在途给「在途」；最多 6 人），点击 `focusAt`。旧「世界状态已同步」零信息量片不得回流。
  - **空态行动卡**：`wm-blankcard` 只上抛 `create-location` / `open-ai`，建地点（进入点选）与展开副驾由 WorldView 执行；空态必须有可点的第一步（「空态体验就是产品的第一小时」）。
  - **命名与避让**：WorldView 的拖放包裹层是 `.world-map-drop`（⚠ 勿再与 WorldMap 根 `.world-map-wrap` 同名——会嵌套出两个同名元素，全局样式重复落在外层）；详情/账本抽屉在场时「全图」钮避让 `right: 414px`（抽屉声明宽 340 + 内边距实占约 380；按 340 算会被压住一角）。地点三类配色走中性色（`#667e92 / #4f7f8f / #8c7a55`），建关系橡皮筋 `#667e92`；疆域紫按语义保留。右上角图注首行显此刻时间（`formatTime(currentTime)`），次行显地形档位。
  - 对拍 `worldSearch.test.ts`（纯函数）+ `worldRedesignUpgrade.test.ts`（跨组件接线）。
- **名签碰撞避让（2026-11-23，问题清单 #6）**：`engine/labelDeclutter.ts` 纯函数——按优先级贪心放置（`labelPriority`：在场/在途人物 100 > 「X在此」的地点 80 > 「N起事件」的地点 70 > 其他地点 60 > 不在场人物 50），相交（含 2px 呼吸间距）即隐藏，隐藏会让位给后面的名签，同分按上→左→id 定序。`WorldMap.declutterLabelsNow` 在地点/实体全量渲染、`syncEntitiesOnFrame` 收尾、`addFrameMarker`、`zoomanim` 各经 `scheduleLabelDeclutter` 调度一次（rAF 合并）。⚠ 量测前必须先把所有名签的 `wm-label-hidden` 摘掉——隐藏的名签尺寸为 0 量不到；摘类→量→隐藏在同一帧回调里完成，不过绘制。只藏名签不藏点：`.wm-label-hidden` 只作用于 `.wm-loc-name / .wm-char-name`，`.leaflet-marker-icon:hover` 时临时显出。既有「人物置左、地点置右」规则保留（它让相邻的人物/地名签天然分向两边，减少需要避让的情形）。
- **首屏包体（2026-11-23，问题清单 #16）**：`WorldView.vue` 里 `v-if` 才需要的十个重组件走 `defineAsyncComponent(() => import(...))`——事件表单 `QuickCapturePanel`、四个详情抽屉（实体 / 地点 / 伏笔 / 真相）、`BulkImportDialog` / `ReaderMirrorModal` / `WorldviewModal` / `BatchAcceptModal` / `ReadBookModal`，首次打开才拉分片（WorldView 分片 519→446KB）。⚠ 两类必须保持同步导入：①带模板 ref 的组件（`QuickEventNote` 的 `quickNoteRef` 要调它的方法，异步包装下实例类型会退化）；②一打开索引就要在场的三节 `ForeshadowSection` / `CanonSection` / `EventSpineList` 与顶栏常驻的 `WorldSearch`。对拍 `worldRedesignUpgrade.test.ts`。
- **视觉契约（2026-11-23 视觉复核，清单 `audit-2026-11-23.md` 补录 #21–#28）**：
  - **色序**：`NODE_COLOR` 人物 `#0891b2`（冷青蓝）、势力 `#2563eb`、资产 `#64748b`；地点三类走中性色；**暖金整族（`var(--warn)` 一族）只留给事件**。⚠ 人物色曾用 `var(--warn)`——与事件同族，主角和落在同处的事件叠成一个橙团。新加颜色字面量的**色相必须落在蓝区（≥185°）或暖区（<70°）**：全产品靛蓝配色，`themeCleanup.test.ts` 把 70–185° 判为绿。核心角色（重要度 ≥ 7）星环用角色自己的颜色（白描边 + `0 0 0 2px var(--c)` + 细冷环），不用金。
  - **同点叠放**：「这里」归人物/地点，「这里发生的事」是事件——事件点 `.wm-evt` 抬到落点上方（`translate(-4.5px, -22px)`）并以 `::after` 细针指回落点，`::before` 加大命中区；层级 `zIndexOffset` 人物 500 > 事件 200 > 地点 0。
  - **名签**：近实色略透（surface-card 90%）、浅边、接触影（不用大投影）；副标题 10px；悬停显出规则必须排在避让隐藏规则**之后**（曾因追加样式把它挤掉）。
  - **时间文字**：一律正文字体 + `font-variant-numeric: tabular-nums`，不得用 `var(--font-mono)`（等宽渲染中文有代码感）。
  - **顶栏**：搜索框靠右与「记录 / AI 共创」成组（`.sb-search { margin-left: auto }`，主命令组不再 auto）。
  - **地形晕渲**：细尺度权重 12%、粗尺度 σ=9、`lum = 0.70 + 0.36·shade + 0.05·plateau`；深色走 `mode: relief`（以平地受光量 `sin(ALTITUDE_DEG)` 为零点）。改参数后重跑 `make_terrain_relief.py`；**离屏取证前清缓存并让页面自己解码纹理对拍像素**——磁盘 HTTP 缓存与陈旧模块会让「改了没变」的假象持续好几轮。
- **整页方案落地（2026-11-23，用户逐项拍板，设计 `world-redesign/interface-plan-2026-11-23.md` §6）**：
  - **舞台顶部只有两枚仪器片**：左上索引片（含「N 地点 · N 事件 · N 实体」与待确认数——顶栏不再重复统计）；中央「此刻」片 = `formatTime(currentTime)` │ 在场 + 人物小片（`onstageShown`，多于 `ONSTAGE_INLINE = 3` 人折成 +N）。右上角图注 `.wm-map-caption` 已退役。⚠ 旧规则 `.wm-sync-chip > span` 会把片内每个 span 画成 5px 蓝点——往片里加 span 必须显式摘掉（`.wm-onstage-sep` / `.wm-onstage-word`）。
  - **同侧规则**：AI 副驾（`z-index 760`）在场时，新开的索引抽屉 `.atlas-drawer` 与四个详情抽屉盖在副驾上面（`.world-body.has-ai-dock` 下 `z-index: 770`，详情抽屉 `right: calc(18px - var(--ai-dock-width))` 伸到副驾之上），关掉后副驾原样回来——**勿改回「抽屉左移让位」**（地图会被挤两次）。窄窗（<800px）副驾本就是浮层，`--ai-dock-width: 0px` 时规则自然退化为 `right: 18px`。
  - **快捷键**：Ctrl K 搜索、**Ctrl J 开关副驾**（`onKeydown` 最前，输入框内同样生效）。
  - **左下工具条**：带文字的钮必须按内容定宽——`.wm-toolbar .wm-tool--text { width: auto; flex: none }` + 容器 `width: max-content`。⚠ 作用域规则 `.wm-tool[data-v] { width: 30px }` 优先级高于 `.wm-tool--text { width: auto }`，只写后者会被卡在 34px、图标文字外溢压到邻钮（用户截图「这里挤在一起了」）；往工具条加文字钮时勿再只靠 `.wm-tool--text`。（`.wt-seg-btn` 各绑一个方向 + aria-pressed，旧 `.wt-expand` 单钮已退役）；轨道可操作提示 `showHint`（进页 3.2 秒自动消失、按下/滚轮即没、不落盘、`shouldReduceMotion` 不出）；事件签避让此刻游标（`CURSOR_GAP = 6`，游标落在标签右半则左移、反之右移）；步进钮 28px 圆钮、播放 34px 圆钮；**单击轨道空白处本就定位游标**（未过拖动阈值即点击）。
- **索引可读目录与书籍现场隔离（2026-11-23）**：索引按「收件/账本/名册」直接显示名称、用途与数量，待确认数同时浮出到入口；记录/更多/索引三类浮层互斥，Esc 关闭后焦点返回触发钮。路由内切书先清旧抽屉、表单、点选与候选现场再消费新书深链；候选/期待摘要的晚到响应按书丢弃，候选拒绝失败必须显式 toast，不得静默。
- **地图工具条合一与主舞台聚焦环（2026-11-23）**：左下只有一条悬浮工具条「图层｜2.5D / 平面（并列分段，`aria-pressed` 暴露当前档位）｜＋ －｜图例」，图例弹层走 hover / focus-within，不再单独漂浮。画布带 `tabindex`（Leaflet 键盘平移），**聚焦环必须内嵌**：`.world-map.leaflet-container:focus-visible { outline-offset: -2px }`——警示：改回外扩轮廓（全局 `:focus-visible` 默认 +2px），三边被工作壳盖住，底缘就会在页面背景上露出一条来历不明的 accent 蓝线。
- **Depth/Motion（SVG 兜底与历史施工约束）**：空白地理底图的静态兜底渲染**单层主地形**（`world-depth-plane`，整份 Natural Earth 路径的 SVG），显式 `shape-rendering="geometricPrecision"`。三层重复线稿与 `rotateX + scale` CSS 透视栅格化均已退役，**不得再用多份轮廓或 CSS 透视变形假装真 3D；现役 Three 透视地形见上文现行权威**。
  - **⚠ 深度模式下 Leaflet 线稿层被移除，地形平面是唯一的地理底图——必须逐帧对齐「图集边界在当前视图里的容器矩形」**（2026-11-23 事故：为治糊边把缩放一并删成「只平移、按视口定尺寸」后，任何非初始缩放级标记都漂离地形，滚两档东亚的标记整簇漂到印度洋）。`syncDepthCamera(final)` 三档：①同缩放级（拖动帧）只写位移，零重排；②跨缩放级的动画中间帧——`zoomanim` 以 Leaflet 同曲线（`transform 0.25s cubic-bezier(0,0,0.25,1)`）过渡到终态矩形、flyTo 逐帧等比缩放——绕平面左上角缩放既有布局（合成器缩位图，廉价）；③终态（`zoomend` / `moveend` / `resize` / 首帧）按当前缩放级**重新布局**（宽 = 900·2^zoom px，矢量按新尺寸重新栅格才清晰；布局缩放级封顶 2.75 防超大栅格，超出部分 transform ≤1.19×）。宽高按缩放级精确计算、位置走 NW 容器点——Leaflet 容器点取整到整像素，两端点相减会带进 ~0.5px 误差。
  - **上过缩放过渡必须自清**：两次取景挤进同一帧时，Leaflet 自己的 zoomanim 处理器发现「目标 == 当前视图」会同步收尾（zoomend 先于本页处理器触发），此后再无 zoomend——只上过渡不收，下一次拖动就拖尾 250ms。故上过渡后下一帧自检 + 260ms 看门狗（Leaflet 自身兜底 250ms）。
  - **Leaflet 标记图标不得吃 transform 过渡**：图标带 `role="button"`，会命中全局 `:where(button, [role='button'])` 的 0.12s transform 过渡，flyTo 逐帧重定位与缩放动画收尾的 `update()` 都会被拖成滑行（浮标漂移的另一半）。用 `:where(.world-map) .leaflet-marker-icon`（特异性 0,1,1）摘掉；⚠ 不得写成 `.world-map .leaflet-marker-icon`（0,2,0）——会反超 Leaflet 的 `.leaflet-zoom-anim .leaflet-zoom-animated`，标记在缩放动画起步即跳到终点、与地形错开。
  - 拖动帧直接写 `depthPlaneRef.style.transform`，不走 Vue diff，`world-depth-plane` 常态 `transition: none`（旧 420ms 会拖尾）；标记与地图工具浮层关闭 backdrop-filter 保帧率。**此句仅适用于 SVG 兜底**：现役透视 3D 的 Leaflet marker/popup/绘制统一走 Three 正逆投影，不再停留在独立平面坐标系。工具条可切换立体/平面且共用世界坐标，普通卡片不做悬停倾斜，系统/应用减少动效时全部静态降级。对拍 `worldDepthAtlas.test.ts`。
- **空白舆图**（无底图时铺 Natural Earth 冷灰蓝线稿）：
  - `blankAtlas.ts` 的 `BLANK_ATLAS_INNER` 是生成物——由 `scripts/make_blank_atlas.py` 从 Natural Earth 50m 海岸线/湖泊/河流/国界生成；改轮廓/装饰锚点先改脚本再重跑。
  - 等距圆柱投影·中央经线 40°E（欧亚大陆居视觉中心，切线 140°W 过东太平洋，阿拉斯加/阿留申分列两缘）。⚠ 切线穿过陆地（阿拉斯加/育空 60°N–70°N）——跨切线的**闭合环**必须先还原成连续坐标再处理、最后裁回画布，两个生成器同此一条红线（见下文「立体地形是默认底图」与「顶视正交真三维」）。
  - svgOverlay 随图缩放，viewBox 与 bounds 必须同为 2:1 防纵向变形；运行时统一替换为冷灰蓝线稿并去毛边（不改生成物）；国界点状虚线/山河/经纬网；提示为现代行动卡；首个实体落地即退场。
  - 空白态初始视野框住世界平面，用户拖/缩后不再插手；数据缓存 `data/atlas-src/` 已 gitignore。
  - **P2 地形材质（2026-11-23）**：不换设计稿图片、不改 Natural Earth 坐标；单层主地形使用 `atlas-land-relief` 渐变与 `last-of-type` 接触影，不再叠加重复轮廓；赤道实线用 `path:nth-of-type(2)` 移除（defs 插入后仍准确），平面模式陆地填充 16%。有内容时初始视野优先 `fitAll` 贴近对象；地点/人物使用「名称＋类型或当前状态」双行近实色标签，人物标签置左、地点置右防重叠。时间坞与 AI dock 使用稳定哑光阅读面，解决线稿被白雾洗掉、重复描边晃眼与节点漂浮。
  - **雕塑地形与「舞台只放故事」（2026-11-23 重设计第一批，设计 `docs/design/world-redesign/README.md`）**：陆地填充 = `scripts/make_terrain_relief.py` 生成的晕渲（`containers/terrain/relief-{light,dark}.webp`，4096×2048，各约 400KB；原料 = Solar System Scope 地球贴图海拔通道 **CC BY 4.0 署名见脚本头** + Natural Earth 陆地多边形），经 `ATLAS_RELIEF_DEFS` 定义为 SVG pattern `atlas-land-relief` / `atlas-land-relief-dark`，回退用 `atlas-land-flat` 渐变；CSS 切换顺序即优先级（默认 → `.dark` → `.no-relief`）。⚠ 晕渲与 `blankAtlas.ts` 必须**同投影**（中央经线 40°E 等距圆柱）——改投影两侧一起改并重跑脚本；重跑 `python scripts/make_terrain_relief.py --preview`。**现实地理装饰默认退场**：国界 / 山地符号 / 南方大陆虚影 / 浪花由 `tagRealGeo` 按生成物描边属性打 `wm-real-geo` 类（改 `make_blank_atlas.py` 的描边属性须同步），图层菜单「底图」组可开（`baseLayers`：`relief` 默认开、`realGeo` 默认关，与数据图层 `layerVisible` 分开）。**取景贴着故事**：`fitAll` 的 `maxZoom 2.4` + 非对称留白（避开命令栏与时间坞）——勿回退到 1.35（首屏会被卡在整颗地球）。**地点标签说真话**：`locationSubtitle` 按 内部构造 >「X在此 / N人在此」（`presenceByLocation`：人物此刻推演位置落在 3 个内部坐标单位内）>「N起事件」（`eventCountByLocation`：直挂 `location_id` 或移动事件 `to_location_id`）> 类型词。**地形平面是 v-if 挂载**：立体/平面切换换元素，`watch(depthPlaneRef)` 必须把 `planeZoom` 归零再终态同步——否则地形缩成一小块并与标记错位。
- **罗盘**（实功能）：点击「回到全图」视野收拢到内容包围盒；针平时轻摆、点击大摆归北。
- 表单体验：textarea 统一走共享指令 `v-autogrow`（`presentation/autogrow.ts`，随内容长高、max-height 封顶）。
- **P1 对象—时间—地点联动（2026-11-23）**：点地图实体触发 2.4s 关联事件脉冲（独立瞬态，不依赖详情抽屉可见），时间轴节点/时长条/标签同步高亮且关联标签优先；关联判据唯一权威 `engine/eventAssociations.ts`，实体编年史共用。点事件经 `focusAt → flyTo` 按屏幕距离飞行 350–900ms，系统/应用减少动效时直接到位。游标帧差分只对实体/事件标记的新增/消失做 180ms 过渡，`FrameExitQueue` 支持回拖取消旧删除与全量重建/卸载清理；语义翻转仍立即重建，**不碰 fold、在途插值与 timeline_view 持久化**。

## 透视地形与中性工作台（2026-11-25，当前唯一视觉权威）

> 用户明确指出此前「3D」只是平面等高线，要求真实山脉与遮挡；随后否定实心、半透明、磨砂和稀疏线稿等方向。2026-11-25 最新拍板：「把目标定位 3D 全息投影的感觉」。现行视觉因此不再是「带发光线的地图」，而是**一台正在投射三维地形的全息装置**：悬浮地形 + 投影光束 + 发光基座。高度源仍是离线视觉高程纹理，适合小说世界的视觉地形，不宣称测绘级 DEM。

- **外围中性化**：`WorldView.vue` 的 `--holo-panel*` 浅色为瓷白／雾灰、深色为石墨；文字回归全局中性色。冷青只表示当前状态、焦点、游标与人物，事件暖金、待确认朱色。AI 主按钮用低饱和石板色。时间坞、索引、AI 与详情抽屉沿用既有布局。
- **透视真三维与悬浮高度**：`worldTerrainCamera.ts` 使用 `PerspectiveCamera`（FOV 45°），默认 `pitch=58°`、正北朝上，俯仰钳在 0..65°；`TERRAIN_HEIGHT_SCALE=42`，低地由 1.12 次幂压低。地形 mesh 在基座上方悬浮 `HOLOGRAM_BASE_LIFT=5`，基座 `HOLOGRAM_STAGE_Z=-.75`。⚠ `createWorldTerrainCamera` 必须接收 `sampleTerrainHeight(point) + HOLOGRAM_BASE_LIFT`，几何、人物/地点/事件正投影与点击逆投影共享同一悬浮高度；只移动 mesh 会让故事点陷地。
- **全息装置三件套**：① **单面发光地形**（640×320，`FrontSide`，`depthWrite:true`）——疏网格 + 约十条高度带 + 连续海岸线，面只是随海拔增强的淡光层与菲涅尔 `rim`；② **稀疏投影光束**（`createProjectionBeamGeometry`，32×16 个陆地候选点，`LineSegments + AdditiveBlending`）——从基座连到 `elevation + HOLOGRAM_BASE_LIFT`，不得逐顶点拉成光幕；③ **投影基座**（着色器平面，见下）。**不得复制 `BackSide` pass**，开放高度场的背坡不是「内部」，双画只会叠成指纹；不得回到 `MeshStandardMaterial`、法线贴图、灯光或画布柔化。
- **线条契约**：地形网格为 96×48 弱细格与 48×24 主格，细格强度仅主格 .22；高度带 `vElevation * .24`，不再回到 1.1 的几十级。宽度完全由 `fwidth(level)` 决定，禁止固定世界宽度下限；海岸线取蒙版 `mask=.5` 等值线并用 `fwidth(mask)` 抗锯齿，不得改回邻 texel 硬比较。亮芯 = 遮罩 × 线芯强度，总强度 = max(亮芯, 遮罩 × 光晕强度)。
- **投影基座**：一块 19200×19200 平面（`STAGE_SPAN`），着色器画径向投影区域、细/粗网格（图集宽 `/48` 与 `/12`）以及「连续外圈 + 刻度内圈」。中心随视图走，`fadeRadius = max(viewport) / 2^zoom × .5`、`ringRadius = fadeRadius × .95`；不得固定在世界某一点。浅色主题是**明亮房间 + 青色投影基座**：`bgInner 0x2f7090 / bgOuter 0xf4fafc`（2026-11-26 由近黑 `0x062b3f` 调浅——用户：「我指的是你的背景这一圈太深了」；基座越深，这段过渡里的中灰越像一圈脏阴影，调浅后外缘自然柔和；再调深浅只改这一个值，`0x1a4d66` 偏深、`0x4a92ac` 已浅到线条与基座分不开），在 `.65–1.1 × fadeRadius` 内过渡回浅底；深色主题 `0x0a2b42 / 0x020810` 未动。地形 alpha 另按 `projectionCenter/projectionRadius` 在 `.98–1.12 × ringRadius` 衰减，基座外不得残留高亮陆地。
- **远景雾与扫描纹**：雾 near/far = 相机到视图中心距离 × 1.0 / 2.8，只减 alpha；扫描纹周期 3 CSS px，按 DPR 换算，浅色强度 .16、深色 .14，**静态**，禁止常驻 RAF / 流动扫描线。颜色经 `#include <colorspace_fragment>` 输出，全息 `toneMapped:false`。
- **故事层同一投影**：`worldTerrainCamera.project/unproject` 与 `terrain/leafletPerspectiveProjection.ts` 统一接管 Leaflet `latLngToLayerPoint/layerPointToLatLng`；人物、地点、事件、Popup、Polyline、疆域和预演仍使用原 Leaflet 图层，**禁止为各类标记平行实现第二套屏幕坐标换算**。正投影按同一悬浮高度采样贴坡面，逆投影迭代射线贴地，点击/拖拽不得再按海平面猜点。
- **切换生命周期红线**：3D 停用 Leaflet CSS zoom 仿射变换；挂载与恢复前都必须 `map.stop()` + 当前 center/zoom `setView(..., {animate:false})` 收尾并归位 mapPane。2D 或 WebGL 兜底必须恢复原投影和 zoomAnimation，不能留下透视像素坐标。⚠ 恢复时还要遍历地图上的**全部**图层并按平面投影重排 `ImageOverlay/SVGOverlay`（`layer.setBounds(layer.getBounds())`）：切回 2D 时 Vue 监听器先于 3D 卸载重建线稿，那一刻透视投影还在，线稿会被算成十万像素、甩到视口外（2026-11-25 实机抓获）。静止没有常驻 RAF。
- **镜头手势**：普通拖动平移、滚轮缩放、右键建实体、⇧建关系保持原义；**Alt/Option + 左拖**调俯仰/旋转。工具条「视角」提供倾斜/旋转滑杆、归北与复位。状态只在组件内，不用 localStorage；减少动效时相机动画直接到终态。
- **平面线稿边界**：2D 与 WebGL 兜底保留三份循环 `SVGOverlay`；透视 3D 不叠平面 SVG 线稿，由随地形遮挡的结构线承担。**图集外成海、左右循环、Y 向北不取反、跨接缝闭合环不得经取模后处理**这些几何红线不变。
- **2D 是独立数字纹理**：`ATLAS_RELIEF_DEFS` 内含 `atlas-holo-grid{,-dark}`，`makeBlankAtlasEl()` 必须以 `ATLAS_RELIEF_DEFS + HAND_ATLAS_DEFS + …` 注入；缺 defs 会得到无纹理轮廓图。2D 底色随主题：浅色是冰蓝海面（`#e2eff5→#c5dbe6`）配近白陆地网格（`atlas-holo-grid` 填充 `#eef6f9`）与较深青蓝线稿（`rgba(47,128,152,.8)`），深色才是深海底 + 深蓝填充——陆地要比海面略浅才分得开；交互不变。
- **双主题色板**：浅色是明亮房间里的全息装置——光线 `0x9bf8ff`、光晕 `0x27c8ed`、淡光层 `0x18b9e5`、光束 `0x7df3ff`（.22），投影基座色见上；深色是经典全息——光线 `0x86f5ff`、光晕 `0x2ed3f2`、淡光层 `0x2cc4ea`、光束 `0x49dcef`（.18）。**2026-11-26 线条色未动**：当天用户说「这个青色是不是颜色有点重……有点太亮了」，我先把线条调淡并构建，用户纠正「我指的是你的背景这一圈太深了」——指的是浅色主题那圈投影基座，线条改动已撤回，只调浅基座（见上文「投影基座」条）。⚠ 这类颜色反馈先确认说的是哪个元素再动手；`worldTerrainScene.test.ts` 锁着两套底色（`bgInner/bgOuter`）与浅色线色，改这些值须同步该断言。名签/点位描边仍按主题分两套，人物冷青、事件暖金、地点中性不变。`.world-terrain-scene` 与 `.world-depth-scene` 的 CSS 兜底色保持既有浅/深底色，WebGL 内的径向基座才负责局部明暗对比。
- **故事层随地图舞台走**：名签/点位描边按主题分两套（`.dark` 覆盖）——浅色是瓷白磨砂片（`rgba(252,253,254,.9)`、字 `#1f3a4a`）配白描边点位，深色才是紧凑深底高对比（`rgba(8,24,36,.9)`）；地点中性、人物冷青、事件暖金的色序不变。人物置左/地点置右、碰撞避让、事件针脚、zIndexOffset 与全部点击区不变。相机每帧刷新后重新调度名签避让。
- **时间控制台与 AI**：保留中性玻璃面板与交互；AI 全息覆盖仍只在 dock，page/modal 零变化；起步卡只填输入，提案仍走原校验/单事务采纳。
- **响应式/溢出**：副驾在场且整窗 ≤1600px 时中央「此刻」退场，≤1500px 搜索可折回；`.world-view { overflow:clip }` 不变，窄窗与抽屉同侧规则不变。
- **性能/动效**：地形线全在主地形着色器里画（不建 `WireframeGeometry`）；单面 640×320 网格 + 一份稀疏光束几何，循环副本共享几何/材质，全息不加载 `normal.webp`、不建灯光。扫描纹静态，禁止常驻 RAF / 流动扫描线。地图名签、工具条、图层/视角菜单与预演托盘不启用 backdrop-filter。对拍 `worldTerrainCamera` / `worldProjection` / `worldTerrainScene` / `worldDepthAtlas` / `worldModernTheme` / `worldVerticalSlice`。

## 世界垂直切片：统一焦点、ChangeSet 预演与真三维（2026-11-24）

- **WorldFocus 唯一工作焦点**：`engine/worldFocus.ts` 组合对象 / 时刻 / 地点 / 来源章节 / 来源选区，五类对象=entity/location/event/foreshadow/truth。搜索、地图事件点与时间轴节点统一走 `focusEvent`：同时设事件对象、`time_start` 与发生地，不再只 `flyTo`；地点抽屉面包屑下钻经 `context-location` 只换地点，保留时间与正文出处。AI 副驾上下文吃同一焦点标签，而非在多个选中 ref 中按优先级取一个。问书出处深链必须携带 `chapter`，保证「返回本章」可达。
- **ChangeSet 未入账预演**：`engine/changeSet.ts` 把手编 `WorldEvent` 草稿与 Setting Chat `proposal + selectedIds` 归一为同一预览模型（events/locations/entities/impacts/warnings），支持 move/death/territory_change/found/destroy 与地点、实体创建；AI 只消费 **selected 且 valid** 的公开 after，supersede 不用局部 operation.data 代替完整 after，非空间操作保留影响项而非静默丢弃。
  - `WorldChangeSetPanel` 提供「改动前 / 叠加对比 / 改动后」。手编移动可改人物、起终点、日期、时长，或在地图点终点；**确认才走既有 `createEvent`**，Ctrl+Z 撤销沿用 `useWorldHistory`。AI 虚影只读，修改与采纳必须回副驾原校验/单事务路径，禁止从托盘旁路写库。
  - 地图 `previewLayer` 只画路径、目的地、事件点、疆域、新地点/实体虚影；时间轴画空心节点与虚线时长。预览可临时扩大自动视野，**绝不修改正式 currentTime 或持久化 timeline_view**；「改动前」只是隐藏虚影，不把正式数据回滚。
  - `SettingChatContainer` 新增 `preview-change`，仅 proposed/partially_applied/failed 输出提案（`hasActiveProposal`）；applied/rejected/superseded 立即清虚影。关闭副驾清舞台；重开由宿主调 `republishPreview()` 主动重发（`v-show` 重显不触发深 watch），手编预演结束后同样重发当前有效提案。
  - **地图只渲染统一投影器的结果**：`WorldView` 用 `changeSetMapProjection(changeSet, {locationsById, entitiesById})` 生成 `previewProjection` 传给 `WorldMap`，**禁止在地图组件里另写一套路径/落点推导**（首版地图内简化实现漏掉无地点的死亡落点、found/destroy 目标与地点形状）。呈现约定：移动 = 起点人物虚影（标签左上，让位给「人物置左」的真实名签）+ 虚线路径 + 终点标记「将到达这里」（右上）；与人物/地点虚影同坐标的事件点不重复叠卡；`eventPoint` 协议本身不改（移动=起点，真实事件标记仍依赖）。
  - **时间轴预演**：窗内画空心节点与虚线时长；落在视野外的按侧归并成边缘标记（带方向与笔数，title 列出条目），不再被静默滤掉。两者都不推动正式游标、不写 `timeline_view`。
  - **取景**：预演第一次有了范围（起终点分开 / 出现落点）时取景一次，之后的字段微调与逐项勾选不拽动相机；上方留白 200px 越过命令栏与「此刻」片，下方留白让出预演托盘的实际高度——起点与终点必须完整可见（取证以「不与任何页面浮层相交」为准）。
  - **采纳后的游标**：只在手动视野容得下结束时刻时才把游标带到那里；容不下时保持原位，不把游标推出窗外。
- **撤销不再被同书刷新误清**：`useWorld.load()` 只在真正切书时 `clearHistory()`。速记、候选、AI 采纳后的同书全量刷新不再抹掉此前手编撤销栈；历史仍是内存命令栈，未宣称跨应用重启持久化。
- **撤销栈语义（`useWorldHistory`）**：`undo/redo` 先 peek 栈顶、逆命令成功后才移动命令；失败原样抛出且命令留在原栈，可再试；两者共用 `busy` 锁，在飞期间再次调用返回 `false` 不并发弹出；执行期间切书清栈则不再移动。返回 `boolean` 表示是否真正执行——`WorldView` 只在 `true` 时提示「已撤销/已重做」，失败显式 toast；重做文案取 `nextRedoDesc`（future 栈顶），不得用 past 栈顶。
- **加载与写入竞态**：`useWorld.load` 以单调 `loadEpoch` 保证同书并发也仅最新请求可提交（bookId 守卫只防串书）；`viewInteractionVersion` 记录游标/视野输入，首次加载在飞时作者已拖动则不套用旧服务端快照；书籍级写动作 await 后 `assertLoadedBook`，切书后的晚到响应抛错、不写本地数组、不进撤销栈。时间轴 `zoomTimer` 捕获书 id 执行前复核，`watch(loadedBookId)` 统一取消旧手势、游标 rAF、播放与防抖——旧书计时器不得向新书写视野。
- **切书现场**：`WorldView.resetBookScopedUi` 先 `cancelChangeSet(false)` 并重建 `worldFocus`，再清抽屉/表单；手编入账请求捕获 `requestBookId` 与草稿引用，await 后书或草稿已变则不碰新现场。移动换人经 `characterStarts` 同步 `participant_ids` 并按新人物此刻位置重建路径，绝不沿用旧人物起点。
- **WebGL 上下文丢失**：`mountWorldTerrain(container, { onDispose, onFrame })` 在成功挂载后才回调 `onDispose`；宿主先恢复 Leaflet 原投影，再置 `terrainReady=false`，原单层 SVG 地形与三份循环线稿立即接管，后续 `syncView` 不再空转。
- **透视 3D 不叠平面线稿**：`renderBlankAtlas` 以 `showVectorAtlas = blankAtlas && (!showDepthAtlas || !terrainReady)` 决定三份 `.wm-hand-atlas` 的去留。2D 与 WebGL 兜底保留；透视 3D 用全息投影自己的线（发光网格 + 等高线，见「透视地形与中性工作台」）。此前「两种档位都叠 SVG 线稿」是顶视透明地形时代的契约，已退役。
- **全息投影是默认底图**：`depthMode` 默认 `true`，工具条「3D / 2D / 视角」并列。主地形 640×320 保留真实起伏并悬浮 5 单位，疏网格、高度带与海岸线在单面主地形着色器里绘制；光束与投影基座共享相机和循环副本。完整色板、悬浮高度与投影边界红线以「透视地形与中性工作台」为准。
    - **背景/循环不变量**：`scene.background = bgOuter`，投影场平面 19200×19200、之外是同色背景，倾斜后不得露边；地形正面与投影场的循环副本成对。全息不建灯光、不经色调映射。
    - **图集之外是投影场**：投影场的中心与半径随视图走（不在世界坐标里固定），径向渐变到 `fadeRadius × 1.1` 处沉入 `bgOuter`，地形光在投影环外缘同步衰减。⚠ 不得回到「图集大小的海面 + 页面底色」；`.world-terrain-scene` 的 CSS 兜底色同步为 `bgOuter`。
    - **世界左右循环**：地形挂 ±6 份副本（`TERRAIN_WRAP_COPIES`，共享几何与材质、视野外被视锥剔除），2D/兜底线稿挂 ±1 份副本（`ATLAS_WRAP_OFFSETS`）。`worldTerrainCamera.project` 为故事对象选择离视野中心最近的循环副本，接缝处不能把标记投到另一张世界。`minZoom -1` 不变。
- **历史配色说明**：下文「手绘世界地图」「柔（第三版）」只继续作为几何简化、反经线断行、单层线稿与深色选择器事故的红线记录；其中 `#eeedea/#dde5e8`、纸质/柔光描述与旧描边策略**均被「深海全息地图与中性工作台」取代**，不得按那些色值覆盖现役 2D/3D 样式。
- **手绘世界地图（可选档位，2026-11-24）**：`depthMode=false` 时平面模式走 `makeBlankAtlasEl()` → Leaflet `svgOverlay`，svg 带稳定类名 `.wm-hand-atlas`（样式只命中它，不碰其它线稿）。**生成物 4 组 `<g>` 依次为：海岸线（= 陆地多边形）/ 湖泊 / 河流 / 国界**——改样式按序号定位，勿按「含 fill 属性」猜（湖泊河流都是 `fill:none` 线条）。⚠ **闭合环必须在连续坐标上做面积 / 简化 / 平滑**（同日晚勘误并改写）：`project()` 只回答「点画在哪」，它的 `% 360` 会把跨过画布边缘（140°W）的环撕成两半——在撕开的环上做闭合 Chaikin，会沿裂口的弦插值出一串点，成一条横穿画布的假直线（实机抓获于 59.7°N / 69.6°N，立体档首屏与缩小视图都看得见；当日曾记为「Douglas-Peucker 过度简化」，是误判——`max_seg=60` 留作保险）。`build_land` / `build_lakes` 顺序：`unwrap_ring` 还原连续坐标 → 碎屑过滤 → DP → `chaikin` → `ring_pieces` 裁回画布（跨边缘的环按周期复制，裁口取在 viewBox 外 0.5 单位，闭合边描不到画内、填充仍铺到图缘）。源数据在 180° 处切环留下的直边（`dateline_run`，判据是**整段连续点**而非「一条恰好等于 180° 的边」）把环展开成开曲线：SVG 填充按闭合处理，描边不沿它画。对拍 `worldDepthAtlas.test.ts`「海岸线几何已简化…」——按**线段**查「又长又平」与日期线竖边；旧的「单个子路径 y 几乎不变且 x 跨度 > 800」查不到它（假直线被切成多段，逐段都不满足）。设计取舍：陆地干净色块、一道柔和描边、极淡接触影；经纬网退到几乎看不见（首版方格比国界还显眼，像方格纸）；**没有地形皱褶、没有真实海岸细节——故事在哪里，重点就在哪里**。⚠ 深色下旧规则 `.dark .world-map .leaflet-overlay-pane svg path` 特异性更高会把陆地组内每条 path 压成亮白铁丝网，必须用 `.dark .wm-hand-atlas > g:first-of-type > path` 显式压回并收细线宽。
  - **柔（第三版，调研驱动，2026-11-24）**：用户两轮反馈「太生硬」后停止调参，改做调研（`docs/design/world-redesign/research-softness-2026-11-24.md`）。**根因是几何噪声不是颜色**：Natural Earth 50m 投到 1000 宽画布后，海岸线中位转角 79.5°、44% 拐角 >90°，是亚像素碎屑——给锯齿线换颜色九轮当然无效。三条结构性规则：① **几何简化**（`make_blank_atlas.py`：碎屑阈值 `SPECK_MIN_AREA/EXTENT = 4.0` + Douglas-Peucker + **Chaikin 切角**，中位转角降到 12.5°、>90° 拐角降到 3.9%）；② **去描边**（陆地 `stroke: none`，海陆只靠面色明度差——Mapbox Basic v9 实测无 stroke）；③ **同色系低饱和**（陆地 `#eeedea` 对海 `#dde5e8` 灰调只差明度，不要「暖白撞冷蓝」）。内阴影滤镜 `HAND_ATLAS_DEFS` 只留体积暗示（flood-opacity .18）。⚠ **反经线断行必须先于 Chaikin**（`split_antimeridian` → 逐段 `chaikin_open`）：顺序反了会把跨经线远点插值成一条横穿地图、穿过地点标签的假直线（实机抓获，深色下尤其明显）。深色下经纬网/南方大陆/浪花退场（alpha .05 的长连续线在深底上仍读成亮线）。**是柔光质感，不是真实地形皱褶**——别再往「更真实」的方向加细节。
- **两种档位可切换**（3D 是默认，见上文）：工具条「3D / 2D」并列分段（旧「2.5D / 平面 / 手绘」文案已退役），切到 3D 才按需 `import('./worldTerrainScene')`，切回 2D 时 canvas 干净卸载；2D 使用 `atlas-holo-grid` 数字纹理，不回退纸质手绘。
- **透视真三维（默认档，实现细节）**：`containers/worldTerrainScene.ts` 按需动态 import Three.js，`worldTerrainCamera.ts` 持有 PerspectiveCamera；Leaflet 继续承载视图输入和 DOM 图层，但正逆投影统一交给 Three。无 OrbitControls，也不复制第二套 center/zoom；`pitch/bearing` 只作为组件内观察状态。唯一坐标链仍为 `Point[x,y] → Leaflet[y,x] → Three(x,y,z)`，**Y 同号向北，禁止再取反**。高度来自 `terrain/height.png` 的真实 R 通道，`terrainElevation + HOLOGRAM_BASE_LIFT` 同时供几何顶点、光束与故事点采样。陆地用一份自写着色器画全息（疏网格 + 高度带 + 海岸线 + 淡光层，`toneMapped:false`），只画正面并写深度；全息不受光，不加载 `normal.webp`。投影场是独立的不透明着色器平面。`albedo-neutral.webp`（无损）的 alpha 仍作陆地蒙版。组成、线条合成、投影场与雾见上文。
  - **陆地掩膜（albedo 的 alpha）**：`make_terrain_relief.py` 的 `land_mask()` 在源数据自带的 ±180° 坐标系里画完，再整体平移到中央经线 40°E。⚠ **多边形栅格化不得经过取模的 `project()`**——这是线稿侧那场撕环事故的另一半：60°N–70°N 横贯全图的假陆地横带（首屏 60°N 一条横穿舞台的直线）、南极内陆整片丢失只剩阶梯状尾巴、阿拉斯加西半侧被切掉（2026-11-24 用户截图抓获）。产出后 `assert_mask_sane` 以**源多边形面积**为基准自检（几处大洋中心必须是海 / 画布接缝两侧陆地必须连续 / 60°N–70°N 不得近整行是陆 / 南极整片退场）。⚠ 两条容易写错的自检假设：等距圆柱会拉大极区，不能拿「地球陆地 29%」当基准；Natural Earth 的 land 层不含罗斯 / 龙尼冰架，那些海湾本来就是海。南极不进掩膜，与线稿同一规则（`ANTARCTICA_MEAN_LAT = -63`）。资产契约由 `backend/services/world/test_terrain_assets.py` 用 Pillow 实际解码无损 WebP 读 alpha，`worldTerrainScene.test.ts` 另锁 VP8L 尺寸、生成器几何自检与保存前后 RGBA 逐像素对拍——此前只有「文件存在 + 尺寸正确」的检查，坏图一路放行到用户截图。静止按需渲染，仅相机过渡使用 RAF。
  - 当前覆盖**空白 Natural Earth 图集**；自定义图片/笔迹底图仍走既有平面路径，不从图片明暗猜测海拔。WebGL/纹理失败回退原单层 SVG 地形并恢复 Leaflet 原投影，平面模式功能完整；明暗主题、resize、Alt 镜头手势、zoom/move/flyTo 均经统一相机投影同步。
  - 减少动效时相机动画、路径流动、事件涟漪和疆域 morph 全部静态落终态，静态三维仍可查看；卸载/切书释放 renderer、几何、材质、纹理、RAF 与 observer。
- 对拍：`worldFocus.test.ts` / `changeSet.test.ts` / `worldProjection.test.ts`（位姿纯函数）/ `worldTerrainCamera.test.ts`（透视视差、正逆投影往返、循环副本）/ `worldTerrainScene.test.ts`（深度材质、资源释放、切换归位）/ `worldVerticalSlice.test.ts`（接线契约）/ `previewOutput.test.ts`，以及行为级异步对拍 `useWorldHistory.test.ts` 与 `useWorldLoadRace.test.ts`。实机验收还需覆盖默认倾斜、Alt 旋转、2D⇄3D 后 mapPane 与标记坐标不变、地点 Popup、搜索/时间轴聚焦；证据仅本地 `data/acceptance/`，不入库。

## 时间轴（编年史带）

底部悬浮时间坞：含章节叙事锚 `chapters.narrative_time` + 伏笔弧线带。2026-11-23 起柱状密度图退役，改为事件节点式时间长河；本地 `expanded=false` 控制紧凑/展开（不持久化），事件标签按像素横向避让（紧凑≤3/展开≤8），章节锚与伏笔弧线只在展开态出现。

**紧凑态是单行时间坞（2026-11-23 对稿收口）**：网格「步进播放｜此刻块（此刻 / 日期 / 视野注脚）｜开放时间长河｜视界菜单｜编年展开」，坞高约 100px、轨道无内嵌凹槽（轴线即坞的脊线，日期落在脊线下方）。视界预设收进「当前跨度 ▴」向上弹层——点外 / Esc 收起并回焦触发钮，选中经 `applyPreset` 落盘；展开态平铺为分段组。视野注脚（事件数 · 窗口 · 窗外）挂在此刻块下，仍是「框定视野」入口；悬空伏笔过滤只作用于展开态的弧线带。坞宽 <820px（副驾展开 / 小窗）由 ResizeObserver 量**坞本身**打 `data-narrow` 降两行、长河独占第二行：量轨道会在两种排布间来回翻转；状态更新须推迟一帧（否则 Chromium 报 ResizeObserver loop）；**勿改用容器查询**——`container-type` 带布局包含，页内 fixed 遮罩会被改锚。排布变化不触碰手势、落盘与标签避让数学。

### 布局纯函数

- 自动视野贴合内容时刻集（事件起止/章节锚/伏笔埋收 ±8% 边距、最小 2 年窗，不再是创世 0 年起铺满）；像素自适应刻度/分行同走 `engine/timelineLayout.ts` 纯函数（对拍 `__tests__/timelineLayout.test.ts`）。
- 同时刻事件点/章节片纵向贪心分行，时长事件画起讫横条；悬停预览线+时刻气泡、◂▸ 上/下一事件步进、空事件书轨道内引导文案。

### 缩放与刻度

- Ctrl/Cmd+滚轮缩放可精确到日（悬停点为锚、×1.3/档、最小 7 天窗，缩到比自动窗还宽即回自动）。
- 刻度三档降档：年档（>3 年，对齐步长整数倍）/ 月档（>62 天，年界恒选 major；**13 月=年末 5 天残月不出刻度**——标签会与 5 天后的年界主刻度撞车，日档仍如实标）/ 日档（月初 major+日网格 minor）。

### 手势分工

- 轨道拖拽=平移窗口（>4px 阈值防误触，未过阈值=点击定位游标，触底保跨度；自动窗下拖拽即物化手动窗）。
- 游标柄拖拽=移动游标（`.wt-cursor` 带 ±6px 隐形抓取带）。

### 持久化契约（⚠ 高频事故区）

- 视野窗口以浮点年持久化：窗口日计数=[round((start-1)*365), round(end*365))——start=1+起日/365（1 基年坐标）、end=止日/365（0 基坐标）；整数年与旧语义逐日等价、存量零迁移。
- ⚠ 浮点窗口落在单年内时 start 可大于 end 近 1 年，合法性只看日空间非空（end>start-1 且跨度≥1 天），**勿改回 start<end**。
- ⚠ PATCH 必须携带 `{cursor, range}` 全量快照（`useWorld.buildViewPatch`）——服务端是读-改-写键级合并，两键分头发 PATCH 并发必丢键；滚轮走 pendingRange 本地即时生效 + 600ms 防抖落盘。
- 时间轴 UI 状态（游标时刻+手动视野窗口）按书持久化于 `books.timeline_view`：`GET/PATCH /books/{id}/timeline-view`（键级合并、显式 null 删键，前后端校验同构 `engine/timelineView.ts`）。
- ⚠ 勿用 localStorage 存世界页状态：启动脚本端口扫描换 origin 即漂移。旧 `velluma:tl-*` 键仅作一次性迁移来源。
- 快捷视界胶囊：头部快捷视界组=以游标为中心的跨度预设（含「全局=回自动视野」档），点击走 `setTimelineRange` 立即落盘（与「框定视野」表单同路径）。

## 生成桥接（world_bridge，已接通）

- `services/context/world_bridge.py`：世界页有实体时 settings_bundle 走 **world 优先**——实体/关系经鸭子类型适配器包装成旧 Character/Asset 形状（下游 hard/soft/nutrients 零改动）。
- `dynamic_state` 自动携带叙事时刻推演状态（「位于北岸要塞」「在途（进度 40%）」「已死亡」）。
- 叙事时间四级降级：本章锚→前序最近锚→事件最大时刻→0；切片条显示来源小字+「锚定本章」快捷入口；建远期事件时表单内联警示。
- 在场提权（P5）：角色名单排序键=在场（命中本章场景钉，**死者不进在场集**）→有事态→重要度；无场景钉零变化。
- 私有语义（P5）：`visibility=private` 实体档案不进 prompt 文本装配，改入 secrets 通道（第七块「你知晓但绝不能直接写出」，对齐 canon `[private]`）；内部算法消费者仍吃全量——双轨纪律。
- `bundle.world_state/world_time/world_sourced` 携带切片快照。
- 桥接失败/世界为空 → 旧表兜底（未迁移书行为不变）。

## 章级在场改推演

- 原角色/资产/地点勾选绑定（chapter_entities 等）退役——「本章在场」由事件按叙事时刻推演：`GET /world/state-for-chapter/{chapter_id}`（SceneSettingsPanel 只读展示）。
- entity-mention（@/#）建议与创建均走 world（无世界数据回退旧表），不再写章级绑定。

## 写作桥（world-writing-bridge，W1-W5lite 已上线）

设计唯一权威：`docs/world-writing-bridge.md`。

- ① **此刻此地切片条**：`GET /world/scene-slice`（副驾抽屉「此刻」tab，替换旧 SceneSettingsPanel；在场/脚下含疆域控制方/相遇/头顶的线，与生成上下文同源）。
- ② **情境浮卡**：`GET /world/context-card`（选中文本/点击提及）。
- ③ **世界速记**：`POST /world/parse-event`（Alt+N；**解析/落库分离红线**——只产草稿，作者过目才入账）。
  - `chapter_id` 可空：世界页速记入口缺省书级此刻（最大章锚→事件最远处→0）。
  - 响应带 `new_entities`/`new_locations`（速记里名单外的名字草拟：名字+类型猜测+`evidence` 原文逐字子串过后端硬闸）与既有实体 `aliases` 口述原词自动回填。
- ④ **候选回流**：`event_scout` 独立组件（orchestrator 注册，settle 带段/finish 带整章各触发一次，auto_read 为主产源）→ `world_event_candidates` 待确认池（与事件账本物理隔离）→ 切片条收件箱 + 世界页「待确认」分区 ✓/✗/撤销。**02 候选回流修缮四件套（2026-09-18，设计稿 `docs/next-phase/02-candidate-reflow-repairs.md`）**：
  - **候选补出处（M1）**：抽取 prompt 要求 LLM 给 `evidence`（正文原句逐字摘录 ≤60 字）；event_scout 落池前 `verify_evidence` 校验（去空白子串——标点不同=改写判废；剥除+`evidence_invalid` 计数，候选保留降级无出处档）；前端三面展示（收件箱行悬停/批量模态引文行/世界页卡片悬停）；旧候选无 evidence 零报错。
  - **单事务撤销（P2b）**：`POST /world/candidates/{id}/undo-accept` 删转正产物+回 pending 一个 commit 完成；accept 时产物 id 记入 draft（`accepted_event_id`/`accepted_canon_node_id`），存量候选请求体显式 id 兜底，产物已被单独删除幂等 reopen，非 accepted 态 409。
  - **拒绝史防重（P3）**：`WorldCandidateRepository.list_recent_rejected`（30 天窗/近 200 条，updated_at 倒序）进归一化判重（`auto_reject` 系统假拒绝不计）；命中不入箱静默落台账 + `suppressed_rejected` 计数（auto-read 响应带出——「重复投递拦截次数」度量口径）；池加载失败按空池继续。
  - **键盘裁决（M3）**：↑↓ 移动 / →·Enter ✓ / ←·Delete ✗ 全键盘批候选（纯函数 `composables/inboxKeyboard.ts` 对拍锁定；批量模态另支持 Space 勾选剔除 + Enter 确认；鼠标路径不变）。
- ⑤ **保鲜三时机**：章节切换/心跳 `world_version`/窗口聚焦（`useWorldSlice` 单例）。
- ⑥ **深链往返**：世界页 URL `?entity|loc|fs=&time=&from=chapter&chapter=`（世界页「返回本章」）；`?fs=` 开伏笔详情抽屉；`?panel=expectations|worldview|canon` 开对应账本/真相格；写作页「头顶的线」伏笔/期待行可点击。
- ⑦ **本章场景钉**：`chapters.scene_location_id`。
- ⑧ **光标派生取景框**（`docs/reports/scene-transit-feasibility.md` 唯一权威）：`services/world/active_scene.py` 纯函数 `resolve_active_scene`。
  - 光标前 ≤2000 字窗逆扫「转场动词×名册地点名（含别名/无坐标房间）」最近命中；动词表=`LOCATION_JUMP_VERBS` 11 词+室内扩充推门/跨进/拐进/摸进/闪进。
  - 命中句须已完结（地名后到尾有句末标点=无状态滞回防抖）+闪回豁免（`FLASHBACK_WORDS` 跳过继续向左）；无命中回退本章钉。
  - `pre_cursor_window`=recent_text 尾锚定章文本取窗，找不到锚回章尾。
  - 接流四线：orchestrator stage 签名/`presence_fingerprint` 换派生景（extra `active_loc_id` 直供 dock 防重算）；dock `onstage_projection` 提及窗从当前段 500 扩为光标前窗（**随身物随行**：上一场提及的工具包换场在册）+心跳响应带 `active_scene`（前端切片条「此刻取景（正文推导）」微标+一键钉定）；stitch_context 派生（rolling+fragment）→ kg 场景身份块渲染面换「当前场景：X（按正文推导）」+地点档案链随派生地（选择面/前缀冻结不破）+`ctx.active_loc_id` 供 location_jump 穿越闭包换中心（进屋后脸盆不再误报）。
  - 对拍 `test_active_scene.py`（18 项）+ `test_dock_onstage.py` 随行物用例。
- 事件解耦：`velluma:world-version` / `velluma:world-refresh` / `velluma:quick-note` / `velluma:active-scene`。

## 真相层（Canon 融合 C1/C2/C3）

设计文档：`docs/reports/canon-world-fusion.md` + UX 稿 `docs/design/canon-fusion/`、`docs/design/truth-ux/`。信息层（作者真相 vs 读者认知）并入活舆图，图标栏账本族第四格「真相」。

### 真相账本与详情抽屉

- `CanonSection`：表里三态过滤 秘密/半露/公开 + **句子优先录入**「＋ 记一条真相」（C1 过渡期建「叙事」自由节点）。
- `CanonTruthDetailDrawer`：按「读者现在知道吗？/打算怎么抖出来？」两问组织——**表**（读者目前看到的版本，`public_text`）/ **里**（实际真相 · AI 死守，`canon_text`）两卡就地编辑失焦即存；表/里退居角标，「里」朱晕+密印+泄密警示。
- 句子录入不自动弹详情（行落账顶闪朱+toast 闭环）；问二/标签收「补充」折叠区有值自动展开。
- 第几章揭带提醒回声：写到 N−2 章感知带提醒（canon_watch ≤2 章既有规则显性化）。
- 动作行只剩「贴段正文查泄密」（09-03 起此名，原「查片段」）+删除。
- 已退役：因果图谱模态（`CausalityGraphModal` 删除、cytoscape 依赖同卸）与连锁分析；详情「钩子」字段区（存量 hook 条目显示迁移指引行）、已挂接条目类型下拉（只读徽标，类型随对象推演）。
- ⚠ 保留勿删：后端边表/CRUD 与 `/impact` 路由保留零数据风险；`useCanon` 边契约同步保留（注释标勿删）。
- **后端零改动红线**：canon.py / canonApi / 生成消费链 `[private]/[public]/[hook]` 三段格式冻结不动；泄密检测（canon_checks/canon_watch）与 CanonHighlight 零感知。
- 旧入口退役：AppRail「脑图」删除；`/canon/:bookId` redirect → `/world/:bookId?panel=canon`；`features/canon/` 目录删除。
- `useCanon` 在 `world/composables`（ensureLoaded 幂等 + CRUD 后广播 world-refresh）。

### C2 信息面挂接

- `canon_nodes.ref_type/ref_id`：label/type 读取时由世界对象推演（根治名字漂移）。
- hook 并入 `plot_ledgers`（canon_text/public_text/reveal_plan 列）。
- `/world/migrate-canon`：预览确认迁移。
- `build_canon_context_for_prompt` 换源——往返契约单测 `services/canon/test_context_contract.py` 锁三段格式。
- EntityDetailDrawer「读者认知」分区为实体 overlay 唯一创建口（create 幂等护栏）。

### C3 揭示与候选

- 提取候选入待确认池：`source=canon_extract`，accept 分流建 tentative 真相节点。
- 时间轴揭示朱点 + 心跳揭示临近提醒（`expected_reveal_chapter` 距本章≤2 章）。

### 字段级真相分层

- 档案单字段与「一句话」intro 可标 半露/秘密（EntityDetailDrawer 字段旁 chip 循环 公开→半露→秘密）；**字段内容本身即「里」**，半露只需内联补「表」+可选「第几章揭」。
- 存 `world_entities.field_layers` JSONB：`{field_key:{level,public_text?,reveal_chapter?}}`，缺键=公开零存储；key=intro 时全文取 `ent.intro` 非 props。
- **派生感知取代物料迁移**：不建真相节点副本，单一事实源在档案。
- 五条消费线：
  1. 档案拼装拆分：`static_prompt_from_world_entity` respect_layers——秘密字段隐去/半露以表顶替/表空按秘密安全缺省；整人私有走 secrets 通道时 respect_layers=False 不拆；资产走 `WorldAssetAdapter.static_description` 的 intro→description 回退链逐层拆（faction 字段不进适配器文本、仅经 ② 注入）。
  2. canon [private] 段虚拟条目注入（`- 实体名·字段名：里（读者目前只知：表）`，`_collect_field_layer_entries`；整人私有实体跳过防重复注入）。
  3. `check_consistency` 泄密短语源扩展（partial 抽取集=全文短语−表短语，表里共词豁免）。
  4. ghost_guard 3b 字段秘密检（`bundle.field_layer_secrets` 由 overlay 适配器派生零额外查询，secret_leak 同款判据→返修环 rewrite 资格贯通）。
  5. `read_merge_reveals` 第三来源（字段 reveal_chapter 走同一 ≤2 章窗+逾期 1 章，source=field_layer）。
- 真相账本「来自角色档案」派生分组（受三态过滤不计 counts，点击深链实体抽屉）。
- 共享判据双权威同构：后端 `services/world/field_layers.py` / 前端 `engine/fieldLayers.ts`。
- 零变化契约：无 field_layers 的书 prompt 逐字节不变。
- 对拍 `services/world/test_field_layers.py`（17 项）+ `engine/__tests__/fieldLayers.test.ts`（8 项）。
- 「读者认知」overlay 分区保留——承载不属于任何字段的整人真相，与字段分层互补。

## AI 写路径（M4）

- `content_extractor.commit_extraction` 与 adaptive 沉淀落库改写 world_*。
- 角色档案全文进 `props.background`——**迁移而非兼容**：历史 `props.legacy_profile` 已并入 background 并摘键，读写两侧均无 legacy 回退。
- 未迁移书首次 AI 落库前自动执行幂等迁移（防 world 优先切换后旧角色从生成上下文失踪）。
- 伏笔（PlotLedger 共享表）与向量记忆不变。

## 编辑入口收敛与设定中心退役

- 设定页角色/资产/地图（M4）+ 伏笔账本/期待账本/世界观（M5）分区已退役为跳转卡，随后「创作笔记」随 global_sys_prompt 死线整线退役。
- `features/bible/` 与 `components/NotesPanel.vue` 删除（清单 frontend/_deprecated/README.md）；AppRail「设定」项移除；`/bible/:bookId` 重定向世界页（canon 先例）；后端 V3 生成链 prompt 模块+`/clarify-outline`+ClarifyOutline schema 同批归档（backend/_deprecated/README.md）；`books.global_sys_prompt` 列冻结只读。
- 文风已迁独立文风页 `/style/:bookId`（见文风域档案）。
- 设置拆三入口：「外观」左缘无遮罩抽屉 `AppearancePanel.vue`（主题/明暗/背景/稿纸排版/动效，即时生效无保存钮）；「API」独立弹窗 `ApiSettingsModal.vue`（双模型槽/预设/厂商目录/向量/deai/代理/连接测试）；「设置」瘦身弹窗 `AppSettingsModal.vue`（仅通知偏好）——`useAppSettings` 单例三路开关，任何页面可达。
- 旧面板已删除：CharacterPanel/MapSettings/asset-panel/ForeshadowingPanel/ReaderMirrorPanel/WorldviewSettings/SettingsPanel。
- M5 世界页承载（M6 起位于图标栏抽屉/胶囊条）：「伏笔」抽屉（`ForeshadowSection` 全量账本+状态筛选，未锚定伏笔的唯一可见处）+ `ForeshadowDetailDrawer`（就地编辑/未锚定一键锚游标/回收/废弃/删除 undo）；「期待」摘要 + `ReaderMirrorModal`（火候看板/张力曲线整面板迁入）；胶囊条「世界观」+ `WorldviewModal`（2s 防抖自动保存/导入导出）。
- 伏笔/期待/世界观编辑后统一广播 `velluma:world-refresh` 刷新写作页切片。

## 数据库卫生批

- `scripts/check_db_hygiene.py`：检测+修复二合一幂等脚本；五检测项（R1 格式/R2 记忆/R3 伏笔/R4 摘要/R5 报告项），`--fix` 自动备份（`data/backups/velluma.pre-hygiene-*.db`），幂等二跑全绿。
- 五类修复（各含存量修复+读/写侧防御）：
  1. **事件 id 引用格式归一**：events/candidates 的 JSONB 引用列统一带连字符 str(UUID)——读侧 fold/world_bridge/前端 engine 全按此匹配；写入侧防御 `routes/world.py _normalize_event_fields`（payload 深层同归一）。
  2. **fold 生死语义「出场即活」**：见「数据模型与推演内核」节（与 ① 同批，防归一后无 birth 事件的批量导入书全部出场角色显形判死）。
  3. **RAG 陈旧记忆清重**：清掉与当前正文对不上的 memory_chunks，走 `index_chapter_memories` 章级替换按当前正文重建；⚠ 检测比对的剥 HTML 必须用 `html_to_plain` 唯一权威（自写剥标签因换行规则不同会把重建块误判陈旧）。
  4. **伏笔账本复本删除**：`-2` 同内容复本会导致开放伏笔素材块双份注入。
  5. **假前情摘要置 NULL**：专有名词现正文零命中的旧版摘要会经 previous_summary 接力棒把假「上一章结尾」注入下一章。

## 隐式图谱投影器（原型，消费方暂无）

- 调研：`docs/reports/implicit-graph-projection-feasibility.md`。`services/world/implicit_graph.py` 三件：
  - 数据契约：`EventCard` 超边原子 / `SubgraphNode` / `SubgraphSlice`。
  - `project_active_subgraph` 纯函数（事件流→在场连通子图）：1 跳在场共现 + 2 跳仅 `MAJOR_TYPES`{death/battle/territory_change/destroy/coronation}∪近 90 天窗外扩；**EventCard 超边永不展开 N² 点对**（battle 十人混战=1 张卡）；三道帽=每根 per_root_cards 张 / 2 跳每成员一卡且总数 ≤second_hop_cards_cap / 全局 node_cap=40；时态纪律同 fold：`time_start≤t` + supersedes 排除 + `(time_start,sequence_num)` 倒序最新优先。
  - `format_subgraph_for_prompt`：空卡空串零变化契约；时刻换算与前端 `timeFormat.ts` 同构（365 日/年 30 日/月创世元年）；note 缺失回退参与者名单。
- ⚠ 消费方暂无（纯原型）：P1 接 knowledge_plane event_card 通道/前缀签名并入事件哈希待拍板；红线=提及驱动卡走 recency 后缀防击穿前缀缓存。
- 同批补漏：`world_repository.list_all_by_book` 读侧排除 superseded（fold 推演/编年史/RAG 结构化召回/世界页列表五消费方一处生效；当前库零使用=行为逐字节不变）。
- 对拍 `services/world/test_implicit_graph.py` 19 项（时态单调/未来与 superseded 不入图/超边防爆节点线性/2 跳过滤/上限截断/格式含时刻对拍/性能 500 事件×100 次均值 <2ms/repo 过滤真实栈）。

## 可校验叙事事实层 MVP：事实检查（2026-11-26）

设计稿 `docs/next-phase/17-verifiable-narrative-facts-mvp.md`。只回答一类问题：依据已确认的结构化事实，能否指出一个**必然成立**的冲突并给出可回查证据。只读、零 LLM、零写入、不自动修复；未知是合法值——资料不足只计数（`unknown_count`），绝不判错；不读正文。实现 `services/world/fact_check.py`（`load_fact_snapshot` 只读组装快照 + `check_facts` 纯函数，同输入同输出）。

- **端点**：`GET /api/books/{book_id}/world/fact-check`（`routes/world.py`，随 world_router 注册）→ `{book_id, checked, findings[], unknown_count, unknown_reasons{}, excluded{superseded_events, candidates, edges_on_superseded}, scope{events, entities, locations, relations, edges}, events[]}`。
  - finding = `{kind, severity:"error", message, event_ids[], entity_ids[], location_ids[], evidence{}}`；`events[]` 是 findings 引用到的事件（稳定标题 title→类型标签、数值时间与精度、`chapter_ref` 有才带），供前端不依赖已载入数据也能显示标题。`entity_ids` = 显式当事人（含供回查的失效 id）+ 牵涉事件的现存人物；`location_ids` = 牵涉事件的发生地，只收本书现存地点（别书 / 悬空 id 不进）。
  - 空世界与不存在的书都返回全零报告（与同级只读端点同契约，不报 404）；非法 book_id 走 422；服务异常 500 不吞成「未发现冲突」。响应里没有时间戳，重复请求逐字节一致。
  - `checked` = 已能下结论的核对项数（引用槽位 / 先后约束 / 生死核对），`unknown_count` = 资料不足本版不下结论的项数；`unknown_reasons` 按原因计数（稳定键、按数量降序：`death_without_subject` / `action_time_unknown` / `ambiguous_mention` / `edge_time_unknown` / `edge_kind_unknown` / `unparsable_reference`），前端折成一句「另有 N 处资料不足，未作判断（2 条死亡记录没写明是谁）」——让作者知道差在哪，但不逐条列、不算错误。
- **稳定 kind**（前端只按 kind 分流，不解析 message）：`action_after_death` / `temporal_time_conflict` / `temporal_cycle` / `temporal_self_loop` / `cross_book_reference` / `dangling_reference`。
- **可信集边界**：正式事实集 = `WorldRepository.events.list_all_by_book`（superseded 旧代天然不在集内，与 fold / 编年史同一入口）；候选池 pending / rejected 只计数不读内容（`excluded.candidates`）；碰到被修订事件的先后约束不计入（`excluded.edges_on_superseded`），排除先于自指 / 成环 / 时间对账，旧代自指不得报冲突或触发旧 id 索引错误。
- **判据**（全部保守：两个不同值不天然构成冲突）：
  - 引用：事件一等列（`location_id` / `participant_ids` / `faction_ids` / `causes` / `supersedes`）、payload 里**既有消费方已定义语义**的键（含 `birth.parent_ids`；fold / setting_chat validator / belief.py / 前端 eventAssociations、changeSet 同一套；`custom` 等自由结构不扫）、关系两端与事件锚、地点父级、先后约束的端点与归属。本书解析不到再查全库归属：在别的书 = `cross_book_reference`，全库都没有 = `dangling_reference`。引用值按读侧口径归一（hex32 存量不误报）；解析不了的值只计 unknown。
  - 先后（`world_event_edges.before|after`）：约束指向自己 = 自指；强连通分量 ≥2 = 有向环（每环一条，列出全部事件）；与数值时间冲突取保守口径——`A before B` 仅当 `A.time_start > B.time_end`、`A after B` 仅当 `A.time_end < B.time_start` 才判，区间重叠 / 首尾相接 / 同日一律不判。`time_precision` 不在 {空, exact, interval} 或时间不全只计 unknown。
  - 生死（fold 语义「出场即活、death 才死」，不重算状态）：死者 = death 事件 `payload.character_id`（缺当事人 = fold 同样不生效，只计 unknown）；明确行动 = move 的 `payload.character_ids ∪ participant_ids`（批量导入与对话采纳两条写路径上即移动者本人）、battle / coronation 的 `payload.character_ids`（setting_chat 契约）；行动 `time_start` 晚于死亡 `time_end` 才判。死前 / 同日 / 死前出发的区间移动不判；行动或死亡时间不明、battle / coronation / custom 等仅以 `participant_ids` 提及死者 → 只计 unknown。**不发明复活**：现有 fold 里死过就一直死，没有复活豁免，也没有「死后又出生」的新规则。
- **红线**：
  - 时序边与 `causes` 不混用：causes 只核引用存在性，不推先后、不报成环。
  - 与 `reality_check` 分工：那边查**派生物**（知识视图 / 场景卡）对 fold 真相的谎言；这边查**正式事实集内部**。禁止把两者写成同一检查的两份实现。
  - 别书内容不外泄：cross_book 证据只带 id 与所属 `book_id`，不带别书名字。
  - message 是作者语言（对拍锁工程词不出现）；日期与显示名复用 `implicit_graph._format_day` / `_display_title`（与前端 timeFormat / eventDisplayName 同构），勿另写第三份。
  - 零写入：会话只发 SELECT（对拍用代理会话拦全部写方法与非 SELECT 语句）。
- **写入口说明（2026-11-27 更新）**：17 落地时 `world_event_edges` 与 `time_precision` 只有模型层；18 期 M1/M2 补齐了录入与管理（下文「先后约束录入与明确时间」节）。事实检查仍只读：按数据层如实校验，不替作者修任何东西；写路径与本检查共用 `services/world/temporal_edges.py` 的方向规范化与成环辅助（同一张图、同一个方向，禁止平行实现）。
- **世界页入口**：命令栏「更多 → 事实检查」（低频、按需：`presentation/FactCheckModal.vue` 走 defineAsyncComponent + `v-if`，不是常驻仪表盘）。
  - 展示组件纯 props/emits：加载 / 失败 / 空态 / 无冲突 / 冲突列表五态，只有「关闭」「重试」，无自动修复；界面不出现「边 / 图 / 环 / payload」等工程词。
  - `composables/useFactCheck.ts` 状态机：失败清旧报告（不拿上一次的「未发现冲突」冒充本次）、晚到响应按书丢弃、切书 `reset`；网络异常等技术原文经 `formatGenerationError` 归一为中文，不直接上屏 `Failed to fetch`。
  - `engine/factCheck.ts` 纯函数：结论三分 / 折叠说明 / 关联事件可定位判定。关联事件只有**已载入的正式事件**才渲染成按钮并走 `WorldView.focusEvent`（WorldFocus：事件 + 时刻 + 发生地），其余只显示稳定标题，不假装可点击。
- **本版未覆盖**（明确留待后续，不为清单臆造规则）：物件已毁后使用、唯一物件同时持有（现有 found / destroy 只翻 `location_exists`，没有持有 / 使用事件语义）；出生晚于死亡、同一人物多条死亡、修订链分叉或互指；canon 命题引用（told / misbelieve 的 `proposition_ref`）；正文层面的任何判断。
- 对拍：`services/world/test_fact_check.py`（真实 SQLite 栈：隔离 / 时序 / unknown / 生死 / 可信集 / 只读稳定 / 纯函数顺序无关）+ `routes/test_fact_check_route.py`（TestClient 走完 HTTP → 依赖注入 → 查询全链，不设 FakeDb）+ 前端 `engine/__tests__/factCheck.test.ts` / `composables/__tests__/useFactCheck.test.ts` / `__tests__/factCheckEntry.test.ts`（路径、入口、分层、五态、不假装可点击的静态契约）。另已做真实 Electron 八项验收（空世界 / 重复只读 / 冲突+unknown / 事件定位 / 重开一致 / 失败 / 重试 / 控制台清洁），证据留 `data/acceptance/fact-check-2026-11-26/` 本地目录，隔离测试书删除后验证 404。

## 先后约束录入与明确时间（2026-11-27）

设计稿 `docs/next-phase/17-verifiable-narrative-facts-mvp.md` 的下一版 `docs/next-phase/18-temporal-constraints-input.md`（M1+M2）。只补一个闭环：正式事件 → 作者明确录入先后约束 / 点或区间时间 → 17 的事实检查能实际核到 → 作者可定位并移除录错的约束。**不做**：`unknown` 新建入口、fold 消费时序边做拓扑排序或未知日期推演、因果边编辑、新增硬校验类别、自动修复、新表（`world_event_edges` 仍是 B1 的表，备份还原注册不变）。

- **append-only 边界收窄（§4.1）**：事件本体 `world_events` 仍 append-only（只 append / supersede）；`world_event_edges` 是**作者可维护的约束记录，允许删除**——删边不删事件、不伪造 supersede、不新增撤回列。`models/world.py` 注释与本节同步，不得悄悄绕过。
- **方向规范化与幂等（`services/world/temporal_edges.py` 唯一权威）**：`A before B → (earlier=A, later=B)`，`A after B → (earlier=B, later=A)`；写路径落库一律 `before`，`after` 只是输入与显示语义。查重按规范形比对——同一先后要求的任何写法、库里存量 `after` 边的同义创建都命中既有记录（`deduplicated: true`，不重复写行）。**事实检查与写路径共用同一份 `canonical_direction` / `strongly_connected_components` / `cycle_through`**，禁止再写一套方向相反的判断（对拍 `test_temporal_edges.py` 随机图：检查报环 ⇔ 预检拒绝）。
- **端点**（`routes/world.py`，随 world_router 注册，零 LLM）：
  - `GET /api/books/{book_id}/world/event-edges`：本书名下全部约束（存量 `after` 如实返回，前端按方向换算）；
  - `POST …/event-edges` `{subject_event_id, object_event_id, kind: before|after}`：自指 422、非法 kind Schema 422、悬空 404、跨书 400、**被修订（superseded）端点 400**（两端必须同书且在当前正式事件集 `events.list_all_by_book` 内）；试加边成环 **409**，错误体 `{code:"temporal_cycle", message, event_ids[]}`（中文「这条先后要求会与已有记录形成矛盾，排不出一致的顺序：「甲」、「乙」」+ 环上事件 id）——不自动删旧边、不改日期；图里别处早已存在的环不拿来挡新边（由事实检查另报）；
  - `DELETE …/event-edges/{edge_id}`：只删本书边，不存在 / 他书 / 重复删除一律 404。
  - 副作用：创建只写 `world_event_edges` 一行，不动事件正文、参与者、地点与数值时间；删除事件会经外键 `ondelete=CASCADE` 级联删掉它的约束（见 useWorld 撤销栈）。
- **时间精度（M2）**：`WorldEventBase/Response.time_precision` 如实返回存量值（`null` / `exact` / `interval` / `unknown` 都不失败）；`WorldEventCreate/Update` 只接受 `null|exact|interval`（Schema `Literal`，`unknown` 422）。校验 Create 自身（`model_validator`）与 **Update 的合并值**（部分更新：路由取旧事件，按「旧事件 + 请求体」判断——只改精度、只改一端日期都按合并后算）：`exact` 要 `time_end == time_start`，`interval` 要 `time_end >= time_start`，否则 422 中文；存量 `null` / `unknown` 不新增约束（旧行为不变），Update 显式 `null` = 清回不指定。`update_event` / `delete_event` 均校验事件属于本书（别书 id 404，不得越书改写或删除）。
- **世界页入口**：
  - 事件列表（索引 → 事件）每条操作区带文字的低频入口「排先后」→ `presentation/TemporalEdgeModal.vue`（纯 props/emits，`defineAsyncComponent` + `v-if`，不是常驻面板）。弹窗：当前事件标题固定；选「在另一事件之前 / 之后」+ 目标事件（提交前先显示将记下的句子）；真实进行中 / 失败 / 成功；409 显示中文原因并指路「到下方移除相冲的旧记录」，不自动修复；下方列出与当前事件有关的约束，逐条「移除」**二次确认**（第一次点只展开确认）；「检查事实」复用 17 的 `FactCheckModal`（容器仍是唯一挂载点，不复制结果界面）。界面不说「时序边 / 有向图 / 拓扑」。
  - 容器 `composables/useTemporalEdges.ts`（容器 → services/api）：书级隔离 + 单调纪元——请求带发起时的 bookId，切书 / reset 后晚到响应丢弃；`WorldView.resetBookScopedUi` 关弹窗并 `reset()`；事件被修订 / 删除（不在当前账上）时关弹窗，不往别的事件或别的书上写。
  - 事件表单 `QuickCapturePanel`「时间」行加分段「明确一天 / 一段时期」（只有两项）：非移动新建默认明确一天，移动新建默认一段时期（默认 30 天）；一段时期显示结束年月日；**开始日变化不会悄悄改早作者填过的结束日**（只有仍是默认值的结束日才跟着开始日走）；结束倒挂前端禁提交 + 后端 422；编辑保留原精度（存量 null / unknown 按既有起止形状推导但**不随保存迁移**，Create/Update 请求不带精度键），从区间收成一天时按**当前输入的新开始日**明示「保存后结束日将与开始日相同」。纯函数 `engine/timePrecision.ts` / `engine/temporalEdges.ts`。
  - 撤销栈（`useWorld`）：创建 / 编辑的快照与逆命令都带 `time_precision`（存量 `unknown` 不带键——本版不接受 unknown 写入，撤销不得被 422 打断）；**删事件前先 `listEventEdges` 取相关约束，undo 恢复事件（原 id）后逐条恢复约束，redo 删事件时约束再次级联消失**（否则 Ctrl+Z 会静默丢约束）。
- **已知限制**：存量 `unknown` 精度事件被删后撤销 / 重做只能以 `null` 恢复（无 unknown 创建路径，设计非目标）；约束创建 / 移除不进 Ctrl+Z 栈（弹窗内二次确认）；事实检查对规范形（`before`）措辞，「甲在乙之后」的冲突显示为「乙被标在甲之前」。
- 对拍：后端 `services/world/test_temporal_edges.py`（规范化 / 成环 / 与 17 同源随机图）+ `routes/test_event_edges_route.py`（真实 SQLite + TestClient 全链：§7 创建 / 隔离 / 输入 / 成环 / 删除 / 检查闭环）+ `routes/test_event_time_precision_route.py`（Create / Response 容忍 unknown / Update 合并校验）；前端 `engine/__tests__/temporalEdges.test.ts` / `timePrecision.test.ts`、`composables/__tests__/useTemporalEdges.test.ts`（切书竞态 / 409 / 失败）、`__tests__/temporalEdgeEntry.test.ts`（入口 / 分层 / 二次确认 / 复用 FactCheckModal）、`__tests__/quickCaptureTimePrecision.test.ts`（表单静态契约 + useWorld 撤销栈行为级对拍）。另已完成真实 Electron 七项验收（规范化创建 / 事实检查命中 / 删除后空态 / 成环 409 / 区间保存 / 当前开始日收拢 / 控制台清洁），证据留 `data/acceptance/temporal-constraints-2026-11-27/` 本地目录，隔离测试书删除后验证 404。

## 对话式设定工坊（世界域对话写入口）

世界页为**单一融合工作台**（2026-11-22）：活舆图/时间轴始终在主画布，`SettingChatContainer domain=world mode="dock"` 作为右侧可收起副驾，不再以 page 覆盖传统视图；当前角色/地点/伏笔/真相/时间游标可一键只填对话输入，采纳后原地刷新。副驾壳对稿 v2（2026-11-23）：头部 = 灵珠 + 标题 + 会话菜单（`RecentConversations variant="menu"`——与 page/modal 索引带同一组件、同一组 new/select 事件；触发钮给「会话 N ▾」，占位标题「未命名会话」视同无标题）+ 收起；其下「当前上下文」芯片（`contextIcon` 按对象类型：clock / map-pin / user / link / book-open）+ 一键带入；输入区为 `variant="dock"` 紧凑壳，发送判定与 IME 守卫同一段代码。可经对话提案创建/更新/删除 world_entities/locations/relations/canon_nodes/plot_ledgers 与 append/supersede world_events。**完整契约唯一权威 `docs/agent/setting-chat.md`（编辑前必读）**，施工/事故史 `docs/incidents/setting-chat.md`。本域相关红线速查：

- AI 只产提案不落库；采纳走单事务（preview 与 apply 共用同一 validator）；world_event 绝无 UPDATE/DELETE（append+supersedes）。
- 预览的世界状态推演复用本档案的 `compute_world_state_from_events` 服务端权威纯函数，且判据按模拟执行后的状态算（勿按存量状态，会误报）。
- 本对话写路径遵守全部世界域契约：parent 成环 fatal、跨书引用 fatal、`visibility=private` 双轨（放宽可见性=warning+醒目警示+作者知情采纳）、expectation 落点同事务直写 `books.reader_mirror`（落点与现役权威一致）、legacy 旧表（characters/assets/map_locations）零写。
- 应用后世界页 `load()`+`velluma:world-refresh`，生成消费链下次心跳生效。

## 故事画布对世界的消费（2026-11-27，设计稿 21；契约 `docs/agent/story-graph.md`）

- 画布任务（想下一步 / 展开这一场 / 写这一场 / 修订 / 对账）不另拼世界资料：底层经 `assemble_stitch_context` + `render_system_blocks` 走同一套 world 优先、`visibility=private` 双轨、在场推演与真相/秘密边界；一次性短故事零世界数据可完整运行。
- 图节点不是世界事实：AI 建议、候选分支、正文候选都不写 world_events/entities/canon；画布没有任何 World 写接口调用。正文到长期世界仍是另一道作者确认（既有沉淀/候选收件箱），R1 未接图。
- 旧大纲导入（`import-outline`）只产 proposed 场景，不碰 `Book.outline` 与正文。
- 公开实体进画布 prompt 的判据（2026-11-28）：知识平面「在场/死亡才进前缀、提及只进后缀」服务于稿纸逐键缓存；画布任务是单次生成，**这一场简介（含出场人物）点名的公开实体整条进「在场与相关」块**——同一条 `build_knowledge_entries → select_knowledge → render_knowledge_view`，只把扫描文本换成简介；未点名不进（按需生效）。私有实体从不进实体块，只走「作者私有设定」通道；Canon `[private]` 进 canon 块并带「绝不许在正文直接写出」规则。对拍 `services/story_graph/test_graph_context.py`。

## 待办

- 旧表冻结声明已落 8 处在役模块（下次实质改造换源 world）。
- 写作桥 W5 余项：全图读者滤镜（等切片条读者档使用数据）；相遇→走向卡桥的采纳率验证（`encounter_card_burst_rate` 度量已埋）。
