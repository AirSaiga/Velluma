# Velluma macOS M5 · 文风、审读与共享弹窗实施契约

> 日期：2026-11-21  
> 上游：[总计划](09-macos-production-motion-plan.md) · [M4 验收](../design/velluma-one/PRODUCTION-M4-VALIDATION.md) · [Style 领域档案](../agent/style.md)  
> 分工：主代理制定契约与终审；GLM-5.3 子代理执行代码检索与修改。

## 1. 在途改动保护与禁区

当前工作区已有智能样本入册改动：`StyleView.vue`、`StyleSampleSection.vue`、后端 samples/intake、schema 与 API domain。必须基于当前文件逐行合并，禁止按 HEAD 或旧版本覆盖。

不改：样本来源与 scope、智能切片、指纹统计、四源负面清单、章级整卡覆盖、试衣间 SSE、审计报告、成本／用量聚合、模型配置掩码与保存、API／schema。

## 2. 文风页

- 保留「工坊（亲笔字帖／试写对比／写作底线）＋实验室（全部真实指标）」结构，不另造雷达图、综合风格分或大师评价；
- 页头统一为文风、返回案头、状态保存与分段切换；去除 `transition: all` 和 opening 永久呼吸，状态点改静态或一次性反馈；
- `scrollToSandbox` 使用 `shouldReduceMotion()` 合并系统与应用偏好，其余 openBetaLab／组件常驻逻辑不变；
- 宽窗三栏保留；约 1088px 内容宽时降为「样本＋试写」两栏、底线整行；更窄时单栏，不以缩小正文字号换空间；
- 实验室真实指标保持渐进呈现，所有样本操作按钮、来源标识、锁定字段与禁用原因可见；
- 运行 style 全部现有测试，不修改样本 intake 逻辑。

## 3. 审读

- 页头改为「审读＋真实书名／最近章数＋刷新」，汇总只保留少量真实 token／调用信息，不做 KPI 卡墙；
- 成本／质量／用量改为清晰导航＋中央详情：左侧（窄窗顶部）选择面板，右侧真实内容；
- 面板切换 120–180ms 淡入，当前项浅蓝 selected，焦点与 pressed 完整；
- 质量报告重跑、抓虫候选、价目编辑、用量趋势与空／错／加载状态全部保留；危险清空只经确认，不新增自动动作；
- 1093 下 stage 行、图表与操作按钮不溢出；真实错误不伪装成零数据。

## 4. 共享弹窗

- `ModalShell` 用唯一 id 关联 `role=dialog` 的 `aria-labelledby` 与可选 `aria-describedby`；保留 Esc 栈、焦点陷阱、焦点返回与 minimized 行为；
- ConfirmDialog、通用设置、API 设置、价目及本批相关弹窗统一实色浮层、柔化边界、按钮 hover／pressed／focus／disabled；
- 清理本批 `transition: all`，真实连接测试／保存／导入的 loading 才可循环，完成即停；
- 不改变标题、表单、Key 掩码、连接测试、预设、通知偏好或任何保存行为；
- 1093×700 与 Dark 下标题、关闭钮、主行动均位于视口内。

## 5. 验证

### 自动化

- style 全部样本／范围／intake 测试、insights usage 测试、现有全量测试；
- 新增纯展示逻辑若存在必须放 `__tests__`；
- typecheck、build、diff check，乱码扫描。

### 真实浏览器

- 文风工坊三栏→两栏→单栏、试写入口、Beta 实验室切换、样本按钮与禁用原因；
- 审读三面板切换、质量／成本／用量真实内容、价目弹窗打开关闭；
- 通用设置、API 设置、ConfirmDialog 的 ARIA、Esc、焦点、关闭；
- Light／Dark、1093×700、减少动效、无未捕获错误与横向溢出；
- 不调用真实 LLM，不提交样本修改、质量重跑、用量清空或模型 Key 变更。

证据写 `data/acceptance/macos-m5/`。在途样本代码 diff 必须单独复核，不能以全仓 diff 代替。

## 6. 后续独立事项

- 保存失败真实草稿回执与重试；
- 选区浮层、问书出处和其余页面的剩余 transition 清理；
- 旧主题 CSS 与无消费预览文件清理；
- Electron 最小窗宽、原生标题栏、冷启动、IME 与 GPU 性能终验。
