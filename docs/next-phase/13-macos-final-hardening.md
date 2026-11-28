# Velluma macOS M6 · 最终加固与退出门

> 日期：2026-11-21  
> 上游：[总计划](09-macos-production-motion-plan.md) · [M5 验收](../design/velluma-one/PRODUCTION-M5-VALIDATION.md) · [编辑器档案](../agent/editor.md) · [NLE-ADF 档案](../agent/nle-adf.md)  
> 分工：主代理制定退出门并终审；GLM-5.3 子代理执行代码搜索与修改。

## 1. M6A · 可信保存、浮层、清理与 Electron 基座

### 保存回执与重试

- `saveChapterDraft` 返回真实写入结果，读写异常安全；
- 保存失败时读取实际草稿，不再无条件承诺“已存本地草稿”：
  - 草稿存在：`保存失败（已存本地草稿）`；
  - 草稿写入失败／不存在：`保存失败（仅保留在本页内存）`；
- 页头持续显示失败状态与“重试保存”，保存当前失败载荷，成功后清除失败态与草稿；
- 重试使用原章节原 updates，不建立第二保存通道，不改变 `trackChapterSave`；
- 添加成功、写失败、读失败、重试与文案纯函数测试。

### 浮层与滚动

- BeatDock、选区工具、WorldContextCard 使用实际尺寸、翻转、钳位、max-height、resize／scroll 跟随；
- 短实体选区最多一个自动浮层；显式“情境”动作才打开另一个并关闭工具条；
- 不改变 SparkDock 行间形态、TipTap 文档、选区内容或 AI 指令状态机；
- WorldView smooth scroll 读取 `shouldReduceMotion()`；
- 清理失效的旧主题 CSS 块与零消费预览文件，不保留永久双 UI。

### Electron 基座

- `minWidth=1093`、`minHeight=700`；
- Windows 使用原生标题栏，macOS 可用 hiddenInset；不为浏览器／Windows 添加装饰性假彩点；
- AppTopbar 支持拖动，按钮和输入均 no-drag；
- 生产 `file://` 也有 CSP：与首帧脚本 hash 对拍，不只 dev header；
- 保持 Key、后端启动、通知和现有窗口生命周期。

## 2. M6B · 真实验收与最终退出门

### 隔离写作烟测

- 使用临时书籍与章节，结束后删除，不接触现有作品；
- 网络保存失败一次：草稿存在、错误持续、重试成功并清草稿；
- localStorage 写失败＋网络失败：只能承诺本页内存，重试后正文仍在；
- ≥4 字激活、IME 组合态不误触、Shift+Tab 退出编辑器、Esc 分层、无跨章文本污染；
- 不调用真实付费 LLM；必要时 mock 仅本测试请求的响应。

### Electron 与窗口

- 真实 Electron 冷启动，Light／Dark 首帧正确、CSP 无阻断；
- 1093×700 可设窗，继续缩小会被 minWidth 钳制；主要操作与关闭钮可达；
- 顶部按钮、外观抽屉、地图和 Inspector 不遮挡原生控制区。

### 键盘与可访问性

- 真实 Tab 焦点环、Shift+Tab、Esc 栈、IME、Alt+F10 如适用；
- 无 hover-only 唯一入口；焦点可见、按钮名称完整。

### 性能

- 记录路由切换、侧栏折叠、弹窗、长正文输入的 rAF cadence 与 Long Task；
- 区分 headless 功能验收与真实窗口性能数据，不把 disable-gpu 截图当 60fps 证明；
- 记录测试环境、窗口、DPR、采样区间、p50／p95／长任务，不能伪造成固定帧率承诺。

## 3. 全目标最终退出条件

1. M1–M5 已通过页面迁移，M6A 代码加固完成；
2. 全量前端测试、后端相关测试、typecheck、build 全绿；
3. M6B 真实写作、Electron、键盘与性能证据通过；
4. 无已知跨章数据污染、假保存承诺、不可达主行动、未捕获异常或乱码；
5. 主代理审查最终 diff，明确哪些为代码完成、哪些为真机验收完成；证据留本地 `data/acceptance/`。

任一条件缺失，目标保持 active，不以“页面看起来完成”代替完成。

---

## 4. 验收结案（2026-11-21）

**状态：M6A 代码加固与 M6B 当前 Windows 真实 Electron 验收全部完成。** 不将 Windows 证据冒充 macOS 真机证据；macOS `hiddenInset` 已完成代码审查，仍需在 macOS 设备上复核原生交通灯内嵌位置。

### 代码终审补充

- 保存成功只在「草稿仍等于本次落库正文」时清草稿：重试旧载荷不会误删失败后新输入的兜底；`shouldClearDraftAfterSave` 4 项对拍补齐。
- 选区工具条与情境浮卡使用活锚；选区工具条注册全局 Esc 栈，Alt+F10 回正文后 Esc 仍可关闭；章节标题补可访问名称与 `:focus-visible` 焦点环。
- 生产 `file://` 额外修复两处真实冷启动阻断：Vite build 使用相对 `./assets`，主进程 `loadFile` 传递协商后的 `backendPort`，渲染进程在 file 协议下直连该后端；生产实测书架真实数据加载成功。
- 旧 `data-theme` 五主题块、零消费预览文件与 `--user-bg-*` 伪元素背景层均清理，无双 UI 残留。

### 自动化退出门

- 后端：**1698 passed**（131 文件，35 条既有弃用/资源警告，无失败）。
- 前端：**62 文件 / 550 passed**；`vue-tsc --noEmit` 零错误；`vite build` 成功。
- `scripts/check_launcher_contract.py` 全端契约一致；两个验收脚本 `py_compile` 通过；`git diff --check` 无格式错误。

### 真实 Electron（Electron 28，Windows，硬件加速开启，DPR 1.25）

- 开发 Vite 与生产 `file://` 各 **15/15**：真实后端书架、Light/Dark 重载首帧、CSP 零阻断、原生 1093×700、继续缩小钳制、无横向溢出、窗口交互采样、零未捕获异常。
- 隔离写作 **30/30**：空章 3/4 字激活边界、两次且仅两次保存失败注入、真实草稿/仅内存两态、重试、跨章无污染、真实鼠标选区、滚动跟随、Alt+F10、Esc 栈、Shift+Tab 焦点环、IME、可访问名称、长文输入与临时书删除。
- 每次写作验收均新建临时书+两章，所有 `/adaptive/*` 请求仅在本 renderer 内 mock 或阻断，**未调用真实付费 LLM**；结束临时书数量为 0，原有 4 本书未修改。

| 采样（约 2.2s） | p50 | p95 | Long Task | 环境 |
|---|---:|---:|---|---|
| 开发：路由/侧栏/外观 | 5.6ms | 5.7ms | 无 | 1093×700，DPR 1.25 |
| 生产：路由/侧栏/外观 | 5.6ms | 22.16ms | 1 次 102ms | 1093×700，DPR 1.25 |
| 真实长文输入 | 5.6ms | 5.7ms | 无 | 1280×800，DPR 1.25 |

这些是本轮本机采样分布，不是固定 60fps 承诺；生产首次复测曾出现一次 151ms 路由初始化 Long Task，原样复跑记录为 102ms，未通过修改阈值隐藏。

### 本地证据

- [开发 Electron validation](../../data/acceptance/electron-m6/development/validation.json) 与 Light/Dark 首帧、窗口截图；
- [生产 Electron validation](../../data/acceptance/electron-m6/production/validation.json) 与对应证据；
- [隔离写作 validation](../../data/acceptance/writing-m6/validation.json)、两种保存失败与最终写作台截图；
- 可复跑脚本：`docs/design/velluma-one/validate_electron_m6.py`（`--production` 切生产）与 `validate_writing_m6.py`。

