# Velluma macOS M3 · 案头与写作台纵切实施契约

> 日期：2026-11-21  
> 上游：[总计划](09-macos-production-motion-plan.md) · [M1／M2 验收](../design/velluma-one/PRODUCTION-M1-M2-VALIDATION.md) · [NLE-ADF 领域档案](../agent/nle-adf.md)  
> 分工：主代理制定契约并终审；GLM-5.3 子代理执行代码检索与修改；主代理做浏览器验收与纠错。

## 1. 本批目标与边界

把 M1／M2 的 token、微交互与工作壳推进到两个最高频页面：

- **案头**：从封面卡片墙变为「在写作品列表＋当前作品真实详情」；
- **写作**：保持纸在中央，统一目录、右缘助手与 Inspector 的 Mac 式表面、几何和动效。

不修改 NLE-ADF、TipTap 文档、SSE、Tab／Enter／Esc、Space 找回、Ctrl+Enter、自动阅读、保存请求、世界 fold、文风统计或任何 API／schema。

## 2. M3A · 案头

### 2.1 信息架构

```text
页头：案头 / 真实作品数 / 还原备份 / 新建作品
01 在写作品                 02 进入作品
书名、题材、真实设定摘要     当前书真实章节与字数
单击选择作品                单击章节进入写作
                            进入写作（主行动）
                            导入章节 / 编辑 / 备份 / 删除（管理动作）
```

- 不编造“上次光标、最近写作时间、待处理 AI 结果、恢复现场”；
- 当前章节数据只来自 `useAppStore` 已加载的真实 `chapters`；
- 选书使用 `store.selectBook` 并加载当前书数据；章节进入使用 `store.selectChapter` 与现有 workspace 路由；
- 无章节时提供真实“进入纸面目录／新建第一章”路径，不生成假进度；
- 空书、加载失败、长书名、长题材、无题材均有明确降级。

### 2.2 功能不可回退清单

新建轻表单、一句话打算、编辑、删除确认、整书备份、备份还原、Markdown 导入及导入目标书绑定全部保留。主行动只有一个“进入写作”，危险动作不得与它同权重。

### 2.3 性能与动效

- 删除 `@mouseenter="loadBookStats(book)"` 逐书 N+1 预取；非当前书不显示伪造的 0 章／0 字；
- 当前书统计使用 `countChapterWords`，列表只展示选择、内容更新所需的真实数据；
- 列表选择用 120–180ms 背景／边界过渡；详情切换用短淡入；首屏最多前 6 项轻 stagger，不能每次选书都重放整页动画；
- 卡片不 hover 抬升，书封只是内容缩略，不再占据主视觉面积；
- 1093px 下双栏降单栏，主行动和管理按钮保持可达，无全局横向滚动。

## 3. M3B · 写作台

### 3.1 冻结契约

1. `--editor-max-width`、正文字体／字号／行高不动；
2. `ChapterEditor`、 `useGenerationSession`、 `useAdaptiveAssist`、 `InlineDock`、 `CursorLayer` 调用与事件不改；
3. SparkDock 保持正文 WidgetDecoration，绝不退回 fixed 浮窗；
4. 助手默认 overlay；作者 pin 的偏好继续持久化，但只有视口 ≥1500px 才实际推挤；
5. 1440／1280／1093 可记住 pin 意图但仍 overlay；扩到 1500 才允许纸面让位，关面板立即撤销推挤；
6. 保存状态、章节纪元和快速切章逻辑不动；本批不做会改变正文的事务或自动滚动。

### 3.2 呈现优化

- 目录纸页与章节纸页使用同一阅读轴、实色纸、柔化纸缘和接触影；
- 目录条目、目录抽屉、右缘按钮、Inspector 使用统一 hover／pressed／focus-visible／selected／disabled；
- 目录抽屉 200／120ms 左向进出，Inspector 220／120ms 右向进出；减少动效时只去运动，不删状态；
- 去除当前范围组件的 `transition: all`，只保留必要属性；
- 修正可见教学：自动弹舱已退役，应写“Space 续写、Tab 唤起卡舱”，不得再教“停顿会浮出卡舱”；
- 纸内内容不做横向滑入，不用持续呼吸或漂浮吸引注意。

### 3.3 可测试的 pin 规则

提取纯函数：

```ts
canPinInspector(width) = width >= 1500
effectiveInspectorPinned(preferred, width) = preferred && canPinInspector(width)
```

1499／1500 边界、偏好 false、窄窗记住 true 均有单测。根 class 只消费 effective 值，持久化仍写 preferred 值。

## 4. 验收矩阵

### 案头

- 真实四书数据下选择切换、章节统计、进入章节、编辑、备份、导入、删除确认路径可达；
- 无 hover 逐书统计请求；无假“恢复现场”；
- 空态、长书名、Light／Dark、1093×700、减少动效、新建／编辑弹窗位置正确。

### 写作

- 目录页→选章→目录抽屉开合→AI 分区切换→Esc／外点关闭；
- 1440 pin 意图保留但 padding-right=0；1500 才出现预期推挤；回 1280 立即归零；
- 正文 `--editor-max-width`、TipTap 光标与文本不变；
- 右缘按钮全部有真实动作与可访问名称；旧“停顿浮出卡舱”教学消失；
- Light／Dark、1093、减少动效无未捕获错误与横向溢出。

本批不能用原型结果代替生产结果，也不能以“未修改状态机”替代真实写作烟测。GUI 证据继续写入本地 `data/acceptance/`，不进入版本库。

## 5. 暂不处理

- 完整保存失败回执与 localStorage 写失败重试链；
- 选区浮层统一几何与 Alt+F10 全链；
- 世界／大纲／文风／审读页面迁移；
- Electron 原生标题栏与 1093 最小窗宽；
- GPU 帧率测量和真实生成任务性能终验。

这些项目保留到后续对应批次，不因本批视觉完成而宣告全站目标完成。
