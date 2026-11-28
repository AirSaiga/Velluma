# Velluma macOS 生产 M5 · 文风、审读与共享弹窗验收记录

> 验收日期：2026-11-21  
> 对象：真实 Vue 生产前端与在途样本采集代码（不是原型）  
> 实施契约：[12-macos-style-review-modals-implementation](../../next-phase/12-macos-style-review-modals-implementation.md)  
> 验收脚本：[validate_production_m5.py](validate_production_m5.py)  
> 结论：**M5 通过 28 项真实浏览器验收；全站终验仍有独立事项。**

## 1. 本批交付

### 文风

- 保留工坊与实验室、样本 intake、scope、统计、 SSE 与全部样本操作；
- 移除 opening 永久呼吸，页头统一文风／返回案头；
- `scrollToSandbox` 合并系统与应用减少动效偏好；
- 响应式三档：宽窗三栏、约 1088px 两栏＋底线整行、约 900px 单栏；不缩小正文字号；
- 实验室真实指标、字段锁、负面清单与来源说明保持渐进呈现。

### 审读

- KPI 卡墙改为轻量真实摘要，成本／质量／用量改为「导航＋中央详情」；
- 当前项浅蓝 selected、面板 150ms 淡入，窄窗顶部导航；
- 质量重跑、抓虫候选、价目编辑、趋势、未计价提示与危险清空确认全部保留；
- stage 行、模型名、图表与操作按钮在 1093 下不溢出。

### 共享弹窗与控件

- `ModalShell` 使用唯一 `useId` 关联 `aria-labelledby`／`aria-describedby`；
- ConfirmDialog、通用设置、API 设置、价目、导入、备份还原、灵感与提取相关控件统一明确过渡和焦点状态；
- 全仓 `.vue` 实际 `transition: all` 规则已清零，仅剩注释；
- 补齐焦点陷阱首次初始化、隐藏元素过滤与 v-if 卸载焦点归还。

## 2. 主代理关键纠错

1. **焦点陷阱未初始化**：`useFocusTrap` 的 watch 缺少 `immediate: true`，普通弹窗 active 初始即 true，焦点从未被记录或限制。补上后 Tab 与关闭路径才成立；
2. **隐藏元素**：可焦点查询现在过滤 disabled、visibility 与零几何隐藏项；
3. **卸载归还**：`v-if` 卸载经过 `onScopeDispose` 时也归还触发点，且不拉回已脱离文档的节点；
4. **900px 文风断点**：从 48rem 调整为 56rem，扣除侧栏和页边后确实进入单栏；
5. 验收脚本自纠：允许“关闭／取消”两种安全初始焦点，不使用错误动画名或错误的地图方向断言。

## 3. 自动化证据

| 门禁 | 结果 |
|---|---|
| 全量前端 Vitest | **58 文件／507 测试通过** |
| 后端文风测试 | **270 项通过** |
| 文风前端样本测试 | 20 项通过 |
| 审读 usage 测试 | 18 项通过 |
| M5 相关交互测试 | 86 项通过 |
| `npm run typecheck` | 通过 |
| `npm run build` | 通过 |
| `git diff --check` | 通过 |
| 实际 `transition: all` | 0 条（仅注释残留） |

## 4. 真实浏览器验收

不调用 LLM，不提交样本修改、质量重跑、用量清空、模型 Key 或价目变更。

**28／28 检查通过**：

- 文风三栏、静态薄荷点、样本入册入口、试写滚动；
- 实验室真实指标与工坊往返；
- 1093 两栏＋底线整行、900 单栏、无横向溢出；
- 审读轻量摘要与成本／质量／用量切换；
- 价目弹窗 ARIA、视口与 Esc 触发点归还；
- 设置弹窗标题／副标题关联、Tab 保持可见对话框内；
- 双弹窗 ID 不重复，Esc 只关闭栈顶，API 关闭后焦点回顶部入口；
- ConfirmDialog 安全初始焦点与取消后焦点归还；
- Dark、1093×700、减少动效下布局与动画降级；
- 无未捕获浏览器错误、无后端加载失败 Toast。

本地证据：

- [28 项检查明细](../../../data/acceptance/macos-m5/validation.json)
- [文风工坊](../../../data/acceptance/macos-m5/style-workshop-light.png)
- [文风实验室](../../../data/acceptance/macos-m5/style-lab-light.png)
- [审读用量](../../../data/acceptance/macos-m5/insights-usage-light.png)
- [文风 1093 Dark](../../../data/acceptance/macos-m5/style-narrow-dark-reduced.png)
- [审读 1093 Dark](../../../data/acceptance/macos-m5/insights-narrow-dark-reduced.png)
- [设置 1093 Dark](../../../data/acceptance/macos-m5/settings-narrow-dark.png)

## 5. 未完成边界

- 未执行真实生成、质量重跑、IME 长文输入或 GPU 帧率测量；
- 保存失败时 localStorage 写失败的真实回执与重试仍是独立体验债；
- 选区浮层、问书出处、部分 JS smooth scroll 仍需最终收编；
- 旧主题 CSS 与零消费预览文件待清理；
- Electron `minWidth=1200`、原生标题栏、CSP 冷启动和真实窗口行为仍待 M6；
- 全站键盘、DPR、真实任务与性能终验尚未完成。

下一批进入 M6：清理剩余体验债，完成 Electron、键盘、真实写作烟测与性能终验；未达到终验标准前不宣布整个目标完成。
