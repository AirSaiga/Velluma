# Velluma macOS · 原型验收记录

> 验收日期：2026-11-19  
> 对象：[prototype-macos.html](prototype-macos.html)  
> 结论：**通过。9／9 浏览器渲染场景、84／84 交互检查全部通过。**

## 1. 验收方式

使用本机 Microsoft Edge headless 与 Chrome DevTools Protocol，直接打开本地 HTML：无服务器、无外部依赖、无网络资源。

- 渲染脚本：[render_macos_previews.py](render_macos_previews.py)
- 交互脚本：[validate_macos_interactions.py](validate_macos_interactions.py)
- 场景结果：[previews-macos/validation.json](previews-macos/validation.json)
- 交互结果：[previews-macos/interactions.json](previews-macos/interactions.json)

```powershell
.\.venv\Scripts\python.exe docs\design\velluma-one\render_macos_previews.py
.\.venv\Scripts\python.exe docs\design\velluma-one\validate_macos_interactions.py
```

## 2. 渲染矩阵

| 场景 | 模式 | 窗口 | 结果 |
|---|---|---|---|
| 写作台 | Light | 1440×900 | 通过 |
| 写作台 | Dark | 1440×900 | 通过 |
| 写作台 | Light | 1280×800 | 通过 |
| 今日案头 | Light | 1440×900 | 通过 |
| 世界 | Light | 1440×900 | 通过 |
| 文风 | Dark | 1440×900 | 通过 |
| 审读 | Dark | 1440×900 | 通过 |
| 装订 | Light | 1440×900 | 通过 |
| 写作台＋减少动效 | Dark | 1093×700 | 通过 |

每个场景均验证页面加载、Velluma 内容、URL 视图与明暗模式正确、文档无横向溢出。Inspector 固定态另以 1500×900 截图验证。

## 3. 交互检查

### macOS 变体专属（4 项）

- 三枚窗口控制点、196px Source List 与系统蓝 token 正确；
- 侧栏折叠为 68px；
- 侧栏恢复为 196px；
- 1440px 记住固定偏好但不推挤稿纸，1500px 才固定 Inspector。

### 基础交互与信息角色（60 项）

完整继承并通过 [Velluma Next 的 60 项检查](NEXT-VALIDATION.md)，包括：

- Light／Dark、专注、案头恢复与命令面板；
- AI Inspector overlay／固定／降级与焦点返回；
- 幽灵三键、本章找回、切章失效与 IME；
- 挂件、走向、问书证据、选区浮层与 Alt+F10；
- 保存失败重试、装订取消与完成；
- 文风、版本、世界、设置、减少动效与窄窗；
- 只读／AI／注意／动作四类信息角色；
- 无未捕获 JavaScript 错误。

### 控件与语义动效（9 项）

- Mac 控件圆角、开关阴影与表面状态；
- Inspector 进入动画；
- 分段指示块随页签移动；
- Popover 进入动画；
- 真实任务的运行态动画；
- Modal 进入动画；
- 减少动效后动画为 `none`；
- Toast 出现退出态；
- Toast 退出后完整移除。

选区工具另在 160ms 动画结束后读取最终几何，确认没有因动画造成持续越界。快速重开面板会取消旧退出计时器。

### Spotlight、通知、对比度与微交互（6 项）

- Light 下靛蓝／薄荷／朱色文本组合与主按钮均达到 AA；
- Dark 下对应组合均达到 AA；
- “继续写”恢复正文光标；
- Spotlight 使用 16px 浮层圆角与 17px 搜索输入；
- Spotlight 空结果时 ↑↓／Enter 不执行、不报错；
- Mac 通知横幅具有右上角定位与半透明模糊。

实际计算结果：Light 语义文本组合最低 4.77:1，Dark 最低 5.66:1，主按钮白字 5.42:1。

### 全页面功能分区（5 项）

- 案头具有“在写作品／继续上次”两个明确区域；
- 世界具有“空间与地点／编年时间”两个明确区域；
- 文风具有“选择样本／阅读与试写／写作底线”三个明确区域；
- 审读具有“选择版本／对照与裁决”两个明确区域；
- 装订具有“配置与检查／书页预览”两个明确区域。

**合计：84／84 通过。** 没有删除基础版的检查来容纳新样式。

## 4. 人工视觉检查

已查看：

- 写作 Light／Dark 的 Mac 标题栏、Source List 与稿纸；
- 今日案头、世界、文风、审读与装订；
- 1500px Inspector 固定态与 1440px overlay；
- 只读证据卡、朱色待裁决卡、挂件、幽灵与问书；
- 1093×700 窄窗 Dark。

本版明确保留：

1. 只读档案、AI 提案、待裁决与操作按钮的视觉分工；
2. 实色稿纸，不把正文放进玻璃拟态层；
3. 信息文字 12px 为主，Mac 控件不依赖缩小字体制造密度；
4. 系统字体回退，无网络字体与外部资源。

## 5. 预览索引

- [写作 Light](previews-macos/writing-light.png)
- [写作 Dark](previews-macos/writing-dark.png)
- [写作 1280](previews-macos/writing-1280-light.png)
- [今日案头](previews-macos/library-light.png)
- [世界](previews-macos/world-light.png)
- [文风 Dark](previews-macos/style-dark.png)
- [审读 Dark](previews-macos/review-dark.png)
- [AI Inspector](previews-macos/writing-assistant-light.png)
- [待裁决](previews-macos/writing-check-light.png)
- [镜头挂件](previews-macos/writing-spark-light.png)
- [幽灵三键](previews-macos/writing-ghost-light.png)
- [问书证据](previews-macos/writing-ask-light.png)
- [装订完成](previews-macos/export-complete-light.png)
- [Mac 设置与控件细节](previews-macos/macos-settings-light.png)
- [Spotlight 命令面板](previews-macos/macos-spotlight-light.png)
- [Mac 通知横幅](previews-macos/macos-notification-light.png)
- [窄窗 Dark](previews-macos/writing-narrow-dark.png)

## 6. 尚未覆盖的生产事项

- Electron 原生／自定义标题栏与真实窗口控制；
- Windows 与 macOS 的实际系统字体、DPR 与窗口行为差异；
- TipTap、SSE、LLM、SQLite 与真实领域状态；
- 生产端全量页面、读屏人工走查与更多 Windows 缩放组合。

本验收只证明独立 macOS 风格原型的视觉与交互可评审，不代表生产迁移已经完成。
