# Velluma macOS · 全工作台风格变体

> 日期：2026-11-19  
> 状态：**macOS-inspired 独立交互原型；不是生产前端，也不是对 Apple 界面的逐像素复制**  
> 入口：[打开 macOS 风格原型](prototype-macos.html)  
> 基础版本：[Velluma Next](prototype-next.html) · [信息角色说明](NEXT.md)  
> 验收：[9／9 渲染场景、84／84 交互检查](MACOS-VALIDATION.md)

---

## 1. 设计目标

这版把整个工作台迁移为 Mac 式桌面应用结构，而不是仅替换 accent 色：

```text
Mac 标题栏：窗口控制点 · 当前作品 · 命令 · 任务 · 设置
Mac Source List：工作区导航与当前选择
中央内容：稿纸／书目／地图／样本／对照／书页
Mac Inspector：AI、记忆、检查与对象详情
```

同时保留上一轮的四种信息角色：灰边只读档案、薄荷 AI 提案、朱色待裁决摘要、独立操作按钮。改变外观，不让用户重新学习写作。

## 2. macOS 风格映射

| 区域 | 本版处理 |
|---|---|
| 标题栏 | 52px Mac 式标题栏、三枚装饰窗口点、当前书、中央命令入口与右侧工具 |
| Source List | 196px 宽侧栏，横向图标＋文字、分组标题、当前项浅蓝选择；可折叠为 68px |
| 工具栏与按钮 | 系统蓝主行动、8px 控件圆角、次级描边按钮、紧凑图标按钮 |
| Inspector | 右侧浮层、分段页签、只读证据卡与待裁决摘要；宽屏可固定 |
| 字体 | 使用本机 `-apple-system / SF Pro / Segoe UI / PingFang SC` 回退栈，不加载网络字体 |
| 表面 | 标题栏、侧栏和 Inspector 使用克制的半透明与模糊；稿纸保持实色，不做玻璃纸 |
| 稿纸 | 12px 纸页圆角、轻接触影、清楚阅读轴；正文排版与信息角色不变 |
| 分组内容 | 分段控件、列表选择、档案卡、弹窗与任务面板统一 Mac 式表面和间距 |
| Dark | 同一布局与组件，使用深色表面、系统蓝与可读文字，不单独设计另一套皮肤 |
| 动效 | 120ms 级控件反馈，尊重减少动效；无循环装饰动画 |

三枚窗口点只是原型中的视觉装饰，不冒充真实 Electron 最小化／最大化／关闭按钮。生产接入时，应由 Electron 窗口 chrome 或明确的自定义标题栏实现真实行为。

### 2.1 控件与组件细节

| 控件 | 状态与手感 |
|---|---|
| 主／次按钮 | 系统蓝与轻接触影；按下缩放至 97.5%，disabled 不响应；文本不挤行 |
| 焦点 | 统一 2px 系统蓝焦点环与 2px 偏移，不只靠颜色变化 |
| 开关 | 38×22px Mac 滑块，白色带阴影圆钮，160–180ms 滑动与底色切换 |
| 分段控件 | 共享滑动指示块，选中内容不变色块；页签切换时指示块平滑移动 |
| 列表与选择 | 浅蓝选中、轻边界、hover 与 pressed 分离，不让整行文字同时变蓝 |
| 输入与滑杆 | 轻边框、焦点环、Mac 圆形滑杆钮，禁用与错误状态仍可辨 |
| 滚动条 | 9px 细滚动条、透明内边距与圆角滑块 |
| 卡片与纸页 | 控制阴影层级，不用 hover 抬升或持续漂浮制造“现代感” |

### 2.2 macOS 式语义动效

统一使用短时长与 `cubic-bezier(.2,.8,.2,1)` 一类克制的 ease-out：

| 动效 | 时长 | 目的 |
|---|---:|---|
| Inspector 进入／退出 | 220／120ms | 说明面板从右侧来、回右侧去 |
| 左侧目录进入／退出 | 200／120ms | 保留空间方向与层级 |
| Popover／选区工具 | 160／120ms | 轻微位移＋98.5% 缩放，不从屏幕中央突然冒出 |
| Modal 与遮罩 | 200／120ms | 小幅上移与缩放，清楚阻断关系 |
| 分段指示块 | 180ms | 让选择变化有连续位置，而非瞬间换色 |
| 纸内挂件／幽灵 | 180ms | 说明内容在正文流内展开，不抢成模态 |
| 页面与内容切换 | 180ms | 轻淡入，不做大幅横滑 |
| Toast 进入／退出 | 200／160ms | 结果可感知但不长期占据稿纸 |
| 真实任务状态 | 1.4s 循环，仅运行时 | 表示后台仍在工作；完成或取消立即停止 |

`prefers-reduced-motion` 与应用内“减少动效”都会关闭动画与平滑滚动；信息、功能、焦点和任务状态不减少。快速重开同一面板时，会取消尚未完成的退出动画，避免旧计时器误关新面板。

### 2.3 Spotlight、通知与可读性深化（第二轮）

- **Spotlight**：620px 居中浮层、17px 搜索输入、分组结果、蓝色当前项与键盘提示；无结果时 ↑↓／Enter 不会执行空命令；
- **Mac 通知横幅**：右上角 360px 半透明横幅，避开中央稿纸，进入／退出沿水平方向轻移；
- **可读性**：不直接照搬低对比 Apple 蓝。Light 文字级蓝为 `#0066D6`，Dark 为 `#70B6FF`；薄荷与朱色同步调整；
- **实测对比度**：Light 语义文字组合最低 4.77:1，Dark 最低 5.66:1，主按钮白字 5.42:1，均达到 WCAG AA；
- **恢复现场**：“继续写”返回稿纸后将光标恢复到正文末尾；
- **信息字阶**：角色标签与侧栏分组保持 12px，不用过小文字制造 Mac 式密度。

### 2.4 全页面统一骨架与功能分区

针对“页面排版混乱、功能区不清楚”的反馈，各页统一为：**页面标题 → 功能分区标题 → 内容 → 操作**。分区标题采用统一编号、14px 标题、12px 任务说明和底部分隔线，不再让用户从一排排相似卡片里猜功能。

| 页面 | 功能分区 |
|---|---|
| 案头 | 01 在写作品／02 继续上次 |
| 写作 | 中央稿纸＋只读现场；目录、AI、裁决仍归左右 Dock，不另加内容栏 |
| 世界 | 01 空间与地点／02 编年时间 |
| 文风 | 01 选择样本／02 阅读与试写／03 写作底线 |
| 审读 | 01 选择版本／02 对照与裁决 |
| 装订 | 01 配置与检查／02 书页预览 |

统一布局规则：

- 页头下边线与内容区间距统一；页面最大内容宽约 1200px；
- 案头 1.12fr／0.88fr，文风 200px／自适应／260px，审读 210px／自适应，装订 0.9fr／1.1fr；
- 左侧负责选择对象，中央负责当前任务，右侧负责规则、预览或裁决；
- 配置、预览、对照和恢复按钮有独立边界，不与只读正文混排；
- 1080px 下文风先降为两栏，900px 下案头与装订降为单栏，760px 下审读降为单栏；
- 不通过缩小正文字号解决拥挤，保留现有滚动、overlay 与焦点契约。

## 3. 保留的核心体验

- 案头恢复现场与“继续写”；
- Tab 镜头挂件、Ctrl／Cmd+Space 走向卡；
- 幽灵 Tab 采纳、Enter 暂留、Esc 丢弃、本章 60 秒 Space 找回；
- 切章找回失效与 IME 守卫；
- `??` 问书与证据回链；
- 选区浮层跟随、互斥、Alt+F10 键盘入口；
- 保存失败重试、可取消装订与本机 Markdown 演示下载；
- 只读／AI／注意／动作四类信息层级；
- Light／Dark、减少动效与 1093×700 窄窗降级。

详细体验路径与键位见 [Velluma Next 使用说明](NEXT.md)。

## 4. 宽侧栏下的 Inspector 规则

Mac Source List 比原 Rail 更宽，因此 Inspector 固定阈值由 1400px 调整为 **1500px**：

- ≥1500px：作者可固定 Inspector，稿纸为其让位；
- 1440／1280：记住固定偏好，但仍保持 overlay，避免压缩稿纸；
- 窄窗：侧栏先降为图标栏，Inspector 保持单抽屉；
- Inspector 关闭后立即撤销纸面推挤。

## 5. 预览

- [写作台 · Light](previews-macos/writing-light.png)
- [写作台 · Dark](previews-macos/writing-dark.png)
- [今日案头](previews-macos/library-light.png)
- [世界](previews-macos/world-light.png)
- [文风 · Dark](previews-macos/style-dark.png)
- [审读 · Dark](previews-macos/review-dark.png)
- [AI Inspector](previews-macos/writing-assistant-light.png)
- [待裁决与折叠通过项](previews-macos/writing-check-light.png)
- [镜头挂件](previews-macos/writing-spark-light.png)
- [幽灵三键](previews-macos/writing-ghost-light.png)
- [问书证据](previews-macos/writing-ask-light.png)
- [装订与后台任务](previews-macos/export-complete-light.png)
- [Mac 设置与控件细节](previews-macos/macos-settings-light.png)
- [Spotlight 命令面板](previews-macos/macos-spotlight-light.png)
- [Mac 通知横幅](previews-macos/macos-notification-light.png)
- [窄窗 Dark＋减少动效](previews-macos/writing-narrow-dark.png)

URL 参数与基础版一致，例如：

```text
prototype-macos.html?view=writing&mode=light
prototype-macos.html?view=writing&mode=dark
prototype-macos.html?view=library&mode=light
prototype-macos.html?view=style&mode=dark
prototype-macos.html?view=review&mode=dark
prototype-macos.html?view=export&mode=light
prototype-macos.html?view=writing&mode=dark&motion=reduce
```

## 6. 快速启动

原型是纯本地 HTML，无需启动后端、Vite 或 Electron。在仓库根目录执行：

```powershell
# Windows：默认打开写作台 Light
.\scripts\prototype\start-macos.bat

# 直达案头 Dark／写作台减少动效
.\scripts\prototype\start-macos.bat -View library -Mode dark
.\scripts\prototype\start-macos.bat -View writing -ReduceMotion
```

```bash
# macOS / Linux
./scripts/prototype/start-macos.sh
./scripts/prototype/start-macos.sh --view library --mode dark
./scripts/prototype/start-macos.sh --view writing --reduce-motion
```

也可以直接用浏览器打开 [prototype-macos.html](prototype-macos.html)。这是本地演示入口，不是生产应用启动器。

## 7. 验收与复现

在仓库根目录执行：

```powershell
.\.venv\Scripts\python.exe docs\design\velluma-one\render_macos_previews.py
.\.venv\Scripts\python.exe docs\design\velluma-one\validate_macos_interactions.py
```

脚本：[渲染矩阵](render_macos_previews.py) · [交互验收](validate_macos_interactions.py)  
结果：[渲染 JSON](previews-macos/validation.json) · [交互 JSON](previews-macos/interactions.json) · [验收说明](MACOS-VALIDATION.md)

## 8. 边界

- 这是独立风格变体，未修改 Velluma One／Next 基线原型与生产代码。
- 原型不调用真实模型或后端；生成、保存、检查、版本与导出均为本地演示行为。
- macOS 风格不替代 Velluma 的创作契约与信息架构，也不恢复性格主题画廊。
- 生产实施仍需处理 Electron 原生标题栏、Windows／macOS 平台差异、真实窗口控制与系统字体差异。
