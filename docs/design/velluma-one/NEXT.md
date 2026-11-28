# Velluma Next · 新一代交互原型试做

> 日期：2026-11-19  
> 状态：**独立试做原型，可交互评审；不是生产前端，也不替代已认可的 Velluma One 基线**  
> 入口：[打开新一代原型](prototype-next.html)  
> 原认可版本：[Velluma One 原型](prototype.html) · [设计规范](README.md)  
> 验收：[9／9 渲染场景、60／60 交互检查](NEXT-VALIDATION.md)  
> macOS 变体：[prototype-macos.html](prototype-macos.html) · [说明与预览](MACOS.md)

---

## 1. 这次试做什么

新版保留“纸在中央，工具在边缘”的方向，不发明第二套视觉语言，而是把[生产化规划](../../next-phase/08-velluma-one-production-ux.md)中的关键契约做成可操作体验：

1. **从静态页面到连续任务**：案头恢复现场 → 写作／问书／幽灵裁决 → 审读证据 → 装订与下载。
2. **从展示正确状态到验证失败与返回**：保存失败重试、导出取消、跨页返回、跨章找回失效、窄窗面板降级。
3. **从单一幽灵演示到多尺度笔伴**：镜头挂件、走向卡、选区工具、问书与幽灵三键共享同一写作现场。
4. **从“浮层出现了”到“浮层始终可用”**：选区工具钳位、翻转、滚动跟随、互斥、独立键盘入口与 Esc 焦点归还。
5. **从结果提示到任务闭环**：后台任务有进度、取消、部分跳过说明和真实本机演示文件下载。

全部书籍、人物、正文与结果均为虚构演示数据；无网络请求、无外部字体、无第三方前端依赖。

---

## 2. 相比上一版的体验升级

| 方向 | 新一代实现 |
|---|---|
| 共享工作壳 | 更紧凑的 48px Workbar 与 68px Rail；本机任务状态、命令、明暗与设置各就其位 |
| 今日案头 | 恢复卡同时呈现上次正文、此刻、本章打算与光标说明；切换书目会同步更新现场 |
| 写作现场 | 纸内页首以“此刻／打算／前情”一行摘要代替额外仪表盘，点击直达对应 AI 分区 |
| 镜头挂件 | 无幽灵时 Tab 唤起纸内挂件舱；四枚镜头、数字键直选、自定义镜头，舱体自动进入视野 |
| 走向卡 | Ctrl／Cmd+Space 唤起；四种走向生成同一条可裁决幽灵，不另建生成结果页 |
| 问书 | 正文输入 `??` 唤起；回答带章节证据，可进入对应审读版本，不写成正文事实 |
| 幽灵三键 | Tab 采纳、Enter 暂留、Esc 丢弃；直接丢弃与暂留后丢弃共用本章 60 秒 Space 找回 |
| 章节安全 | 找回载荷绑定章节；切章立即失效，不会把上一章文字插入新章 |
| 输入法 | IME 组合态的 Tab／Enter／Space 均不触发采纳、暂留或找回 |
| 选区工具 | 视口钳位与翻转、滚动／resize 跟随；Alt+F10 键盘进入；与情境卡互斥 |
| AI Dock | 默认覆盖；宽窗可固定，1280 等中窗自动回覆盖；关闭后面板不再占据纸面空间 |
| 保存失败 | 设置中可演示下一次失败；错误持续可见、正文保留，提供明确重试 |
| 后台任务 | 装订显示实时进度，可取消；完成后说明 42 章导出、3 个空章跳过，并可下载 Markdown 演示稿 |
| 动效与排版 | Light／Dark 同构；减少动效；16–20px 正文字号实时调整；无循环幽灵呼吸 |

### 2.1 信息角色：先看懂“这是什么”，再决定“要不要处理”

本轮根据可读性反馈，不再只靠说明文字区分组件，而是统一四类容器语言：

| 信息角色 | 视觉形态 | 典型内容 | 用户预期 |
|---|---|---|---|
| **只读档案** | 灰色标签、细灰边、纸面或档案卡 | 此刻、前情记忆、作者原文、正文对照、人物档案 | 可以阅读和点验，不会被编辑 |
| **AI 提案** | 薄荷标签与边界、明确的“未采纳”状态 | 挂件、走向、幽灵、试写、语义解读 | 可忽略；只有采纳后才成为正文 |
| **需要注意** | 独立的朱色摘要块与单一裁决动作 | 秘密穿帮风险、需要作者确认的新事实 | 优先处理；不与通过项或普通说明混在一起 |
| **可执行操作** | 独立按钮区、清楚的主次按钮 | 采纳、暂留、重试、核对、下载 | 一眼知道点哪里，不在正文中寻找动作 |

检查页进一步采用渐进披露：默认只显示一条“需要注意”卡，两个通过项折叠为“无需处理”，避免同一问题重复出现。幽灵采纳、暂留、丢弃也不再是三个相似的文字链接。

---

## 3. 可试的核心路径

### 路径 A：三天后回到作品

1. 左侧进入“案头”。
2. 在书目中切换《借月记》，观察右侧“此刻／本章打算”同步变化。
3. 点“继续写”回到稿纸。
4. 点纸内“前情”，查看只取本章之前的记忆。

### 路径 B：镜头 → 走向 → 幽灵裁决

1. 在写作页采纳或丢弃初始幽灵后，于正文按 **Tab**。
2. 选择一枚镜头，生成幽灵。
3. 按 **Enter** 暂留，再按 **Tab** 采纳。
4. 再按 **Ctrl／Cmd+Space**，选择一条走向。
5. 按 **Esc** 丢弃，然后在 60 秒内按 **Space** 原样找回。
6. 打开目录切章，确认上一章找回入口已经失效。

### 路径 C：选区与问书

1. 选中正文一个名字或一句话，选区工具贴选区出现。
2. 滚动正文，工具继续跟随；点“看看他是谁”，工具与情境卡不会同时抢占屏幕。
3. 按 **Alt+F10**，不经过正文 Tab 也能进入选区工具。
4. 在正文输入 `??`，提出问题并点证据，进入对应审读版本。

### 路径 D：失败、取消与完成

1. 设置 →“下次保存失败”，回到正文编辑，观察持续错误与“重试保存”。
2. 装订 → 配置 → 检查 → 预览 → 导出。
3. 导出中点“取消任务”，确认手稿安全且没有不完整文件。
4. 再次导出，等待完成，下载本机 Markdown 演示书稿。

---

## 4. 键位速查

| 键位 | 行为 |
|---|---|
| Ctrl／Cmd+K | 打开／关闭命令面板 |
| Tab | 有幽灵时采纳；无幽灵时唤起镜头挂件 |
| Enter | 暂留当前幽灵 |
| Esc | 只关闭最上层；无浮层时丢弃幽灵 |
| Space | 本章 60 秒内找回刚丢弃的幽灵 |
| Ctrl／Cmd+Space | 打开走向卡 |
| `??` | 问书 |
| Alt+F10 | 键盘进入选区工具 |
| Ctrl／Cmd+Enter | 沉淀演示，不直接改正文 |
| 数字 1–4 | 挂件／走向直选 |
| ↑／↓／Enter | 命令面板选择与执行 |

---

## 5. 预览

- [写作台 · Light](previews-next/writing-light.png)
- [写作台 · Dark](previews-next/writing-dark.png)
- [镜头挂件舱](previews-next/writing-spark-light.png)
- [幽灵三键与本章找回](previews-next/writing-ghost-light.png)
- [AI 前情记忆](previews-next/writing-assistant-light.png)
- [需要注意与折叠通过项](previews-next/writing-check-light.png)
- [问书与证据](previews-next/writing-ask-light.png)
- [今日案头](previews-next/library-light.png)
- [世界](previews-next/world-light.png)
- [文风 · Dark](previews-next/style-dark.png)
- [审读 · Dark](previews-next/review-dark.png)
- [装订与后台任务](previews-next/export-complete-light.png)
- [窄窗 Dark＋减少动效](previews-next/writing-narrow-dark.png)

也可用 URL 直达：

```text
prototype-next.html?view=writing&mode=light
prototype-next.html?view=writing&mode=dark
prototype-next.html?view=library&mode=light
prototype-next.html?view=world&mode=light
prototype-next.html?view=style&mode=dark
prototype-next.html?view=review&mode=dark
prototype-next.html?view=export&mode=light
prototype-next.html?view=writing&mode=dark&motion=reduce
```

---

## 6. 验收与复现

在仓库根目录执行：

```powershell
.\.venv\Scripts\python.exe docs\design\velluma-one\render_next_previews.py
.\.venv\Scripts\python.exe docs\design\velluma-one\validate_next_interactions.py
```

脚本：[渲染矩阵](render_next_previews.py) · [交互验收](validate_next_interactions.py)  
结果：[渲染 JSON](previews-next/validation.json) · [交互 JSON](previews-next/interactions.json) · [验收说明](NEXT-VALIDATION.md)

---

## 7. 原型边界

- 原型用于评审视觉、任务链和交互契约，不证明 TipTap、SSE、LLM、SQLite 或 Electron 生产集成已完成。
- 原型中的“生成、保存、检查、版本、导出”是确定的本地演示行为，不调用真实模型或后端。
- 生产施工仍须复用现有写作状态机、领域 API、Esc 栈与浮层地基，不能把本文件的演示状态机原样搬入产品。
- 新版试做不修改旧原型、生产前端、API、数据库和真实作品数据。
