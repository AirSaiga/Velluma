# Velluma One · 原型验收记录

> 验收日期：2026-11-19  
> 对象：[prototype.html](prototype.html)  
> 结论：**通过。9／9 浏览器渲染场景通过，31／31 交互检查通过。**

## 1. 验收方式

使用本机 Microsoft Edge headless 与 Chrome DevTools Protocol，直接打开本地 HTML，无本地服务器、无外部依赖、无网络资源。

- 渲染脚本：[render_previews.py](render_previews.py)
- 交互脚本：[validate_interactions.py](validate_interactions.py)
- 场景结果：[previews/validation.json](previews/validation.json)
- 交互结果：[previews/interactions.json](previews/interactions.json)

复现命令（在仓库根目录执行）：

```powershell
.\.venv\Scripts\python.exe docs\design\velluma-one\render_previews.py
.\.venv\Scripts\python.exe docs\design\velluma-one\validate_interactions.py
```

## 2. 浏览器渲染矩阵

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

每个场景均验证：页面成功加载、Velluma 内容存在、URL 指定的 Light／Dark 正确生效、文档无横向溢出。

## 3. 交互检查

### 共享壳与导航

- Light → Dark → Light 切换；
- 目录打开、章节选择、目录自动关闭与章题更新；
- AI Dock 打开、记忆页签切换、Esc 关闭，保持 overlay；
- 专注模式进入与 Esc 退出；
- 命令面板打开、搜索、执行与 Ctrl／Cmd+K；
- 设置打开与 Esc 关闭；
- 模态关闭后焦点返回原触发对象；
- 全流程无横向溢出。

### 写作与幽灵

- 暂留后显示正确状态；
- 暂留后采纳，正文接收幽灵内容；
- 丢弃后显示恢复入口；
- 再次续写恢复完整三键按钮；
- Tab 键盘采纳；
- Toast 连续触发时最多保留两条。

### 世界与文风

- 地图地点点击与详情显示；
- 地点详情 Esc 关闭；
- 作者样本切换；
- 试衣间生成只影响试写区域。

### 审读与装订

- 命名版本弹窗与创建；
- 恢复前安全确认与恢复副本提示；
- 配置 → 检查 → 预览 → 完成四步；
- 最终导出完成状态；
- 减少动效开关及状态同步。

**合计：31／31 通过。**

## 4. 可读性与视觉检查

- 原型 JavaScript 经 Node `vm.Script` 编译检查通过；
- Light／Dark 主文字、辅助文字、交互色、AI 薄荷、朱色与主按钮组合均达到 WCAG AA；
- Light 辅助文字修正后对比度为 **5.36:1**；
- 原型信息文字统一提升到最低 12px；
- Light 与 Dark 使用同一布局、组件和交互，不出现主题专属性格皮肤；
- 已人工查看写作、书架、世界、文风、审读、装订、AI Dock、幽灵及窄窗截图。

## 5. 验收中发现并修复的问题

1. **幽灵续写按钮恢复缺失**：暂留后采纳，再次请求续写时只恢复了文本块，没有恢复完整三键按钮。已修复并加入回归检查。
2. **Toast 连续堆叠**：连续操作会在稿纸中央堆积提示。已限制为最多两条，并在预览图中清理测试过程提示。
3. **Light 辅助文字对比度不足**：原值约 4.31:1，已加深至 5.36:1。
4. **信息文字偏小**：原型中的 11px 信息文字已统一提升至 12px，并完成重新渲染与交互复验。

## 6. 预览索引

- [Light／Dark 并排对比](previews/writing-light-dark.png)
- [写作台 · Light](previews/writing-light.png)
- [写作台 · Dark](previews/writing-dark.png)
- [写作台 · 1280](previews/writing-1280-light.png)
- [写作台 · 窄窗 Dark＋减少动效](previews/writing-narrow-dark.png)
- [AI Dock](previews/writing-assistant-light.png)
- [幽灵三键](previews/writing-ghost-light.png)
- [今日案头](previews/library-light.png)
- [世界地图](previews/world-light.png)
- [文风 · Dark](previews/style-dark.png)
- [审读 · Dark](previews/review-dark.png)
- [装订配置](previews/export-light.png)
- [装订完成](previews/export-complete-light.png)

## 7. 尚未覆盖的生产事项

本验收证明原型的视觉和交互可评审，不代表生产功能已经完成。后续实施仍需验证：

- 真实书籍、章节、世界与版本数据；
- TipTap、SSE、LLM 与后端状态机；
- 旧主题偏好迁移与生产防白闪；
- 全站所有存量弹窗、导入、备份与模型配置；
- Ctrl／Cmd+K 与编辑器现有键位的最终分配；
- 真实长书、复杂浮层及更多 DPR／系统缩放组合。
