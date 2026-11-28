# Velluma Next · 原型验收记录

> 验收日期：2026-11-19  
> 对象：[prototype-next.html](prototype-next.html)  
> 结论：**通过。9／9 浏览器渲染场景、60／60 交互检查全部通过。**

## 1. 验收方式

使用本机 Microsoft Edge headless 与 Chrome DevTools Protocol，直接打开本地 HTML：无本地服务器、无外部依赖、无网络资源。

- 渲染脚本：[render_next_previews.py](render_next_previews.py)
- 交互脚本：[validate_next_interactions.py](validate_next_interactions.py)
- 场景结果：[previews-next/validation.json](previews-next/validation.json)
- 交互结果：[previews-next/interactions.json](previews-next/interactions.json)

复现命令（仓库根目录）：

```powershell
.\.venv\Scripts\python.exe docs\design\velluma-one\render_next_previews.py
.\.venv\Scripts\python.exe docs\design\velluma-one\validate_next_interactions.py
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

每个场景均验证：页面加载完成、Velluma 内容存在、URL 指定视图与明暗正确生效、文档无横向溢出。交互末轮另以 DPR 1.25 验证 1093×700。

## 3. 60 项交互检查

### 共享壳、恢复与导航（15 项）

- 初始写作台与 Light；
- Light → Dark → Light；
- 专注模式进入与 Esc 退出；
- 案头切换书目同步恢复现场；
- “继续写”返回写作台；
- AI Dock 默认 overlay；
- AI 前情记忆页签；
- 宽窗固定面板；
- 1280 固定偏好自动降级为 overlay；
- Esc 关闭 AI 并归还触发按钮焦点；
- Ctrl／Cmd+K 命令打开、筛选、执行与焦点返回。

### 幽灵、挂件与章节安全（13 项）

- Enter 暂留；
- 暂留后 Tab／按钮采纳；
- 丢弃后出现本章找回入口；
- Space 在本章原样找回；
- 切章使找回载荷失效；
- 切章后 Space 不重复插入旧章文字；
- 无幽灵时 Tab 打开挂件舱；
- 挂件生成幽灵；
- IME Tab 不采纳；
- IME Enter 不暂留；
- IME 结束后 Tab 正常采纳；
- Ctrl／Cmd+Space 走向卡生成幽灵。

### 问书、选区与浮层（9 项）

- `??` 打开问书并聚焦输入；
- 回答包含第八章证据；
- 证据进入匹配审读版本；
- 选区工具显示；
- 工具完整位于视口内；
- 滚动后工具跟随；
- Alt+F10 键盘进入工具；
- 选区工具与情境卡互斥，Esc 只关闭最上层。

### 保存、任务与页面能力（16 项）

- 保存失败持续可见并提供重试；
- 重试后恢复已保存；
- 装订任务显示进行中；
- 取消任务安全、无半成品承诺；
- 再次导出完成并显示可下载结果；
- 文风样本切换；
- 试衣间只影响试写区域；
- 命名版本创建；
- 恢复前安全确认；
- 恢复副本不替换当前正文；
- 世界地点详情与 Esc；
- 应用内减少动效；
- 设置 Esc；
- 窄窗 Dark 无横向溢出；
- 全流程无未捕获 JavaScript 错误。

### 信息角色与组件区分（7 项）

- 纸内只读现场与 AI 提案角色明确；
- AI 记忆标记为只读证据；
- 检查只显示一条朱色待裁决卡，通过项默认折叠；
- 幽灵采纳／暂留／丢弃有不同视觉优先级；
- 挂件具有明确操作卡边界与 AI 标签；
- 作者原文与写作底线角色分离；
- 正文对照标记为只读。

**合计：60／60 通过。** 分类项按独立用户行为计数，完整名称与结果以 JSON 为准。

## 4. 人工视觉检查

已查看：

- 写作 Light／Dark；
- 今日案头与恢复现场；
- AI Dock 固定与覆盖；
- 镜头挂件完整进入视野；
- 幽灵与本章找回；
- 问书证据；
- 世界、文风、审读；
- 装订完成与后台任务；
- 1093×700 窄窗 Dark。

最后一轮调整：

1. 现场摘要、挂件说明、证据与情境标签的信息文字提高到 12px；
2. 固定 Dock 关闭后不再保留纸面推挤；
3. 挂件舱唤起时滚动到完整可见位置；
4. 案头恢复卡补充“此刻／本章打算”，切换书目同步更新；
5. 任务面板关闭同步恢复触发按钮状态与焦点；
6. 根据可读性反馈统一只读／AI／注意／动作四类容器，检查通过项默认折叠，消除重复问题说明。

色彩沿用已认可并通过对比度检查的 Velluma One token，本次未新增另一套主题色；不把这句话冒充一次新的全量 WCAG 测量。

## 5. 测试过程中修正的脚本问题

两项首轮失败经定位为测试脚本问题，而非原型行为问题：

- 跨章断言误把此前已经采纳到正文的相同句子计入，改为比较 Space 前后的出现次数；
- 模拟选区事件误发到 `document`，改为发送到实际正文节点。

修正后完整重跑为 60／60。没有通过删除或放宽行为断言获得通过。

## 6. 预览索引

- [写作 Light](previews-next/writing-light.png)
- [写作 Dark](previews-next/writing-dark.png)
- [写作 1280](previews-next/writing-1280-light.png)
- [窄窗 Dark＋减少动效](previews-next/writing-narrow-dark.png)
- [镜头挂件](previews-next/writing-spark-light.png)
- [幽灵找回](previews-next/writing-ghost-light.png)
- [AI Dock](previews-next/writing-assistant-light.png)
- [需要注意与折叠通过项](previews-next/writing-check-light.png)
- [问书证据](previews-next/writing-ask-light.png)
- [今日案头](previews-next/library-light.png)
- [世界](previews-next/world-light.png)
- [文风 Dark](previews-next/style-dark.png)
- [审读 Dark](previews-next/review-dark.png)
- [装订完成](previews-next/export-complete-light.png)

## 7. 尚未覆盖的生产事项

本验收只证明独立原型的视觉与交互可评审，不代表生产功能已经完成。仍需在真实产品验证：

- TipTap、SSE、LLM 与后端状态机；
- 真实书籍、章节、世界、Canon、样本与版本数据；
- Electron CSP、最小窗尺寸、文件下载与冷启动；
- 全站存量弹窗、导入、备份与模型配置；
- 大书性能、更多 DPR／Windows 缩放组合和读屏人工走查。
