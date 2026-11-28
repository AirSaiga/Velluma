# 短故事领域施工日志

> 时效性施工/事故叙事。稳定契约见 `docs/agent/short-story.md` 与 `docs/next-phase/19-story-map-workbench-mvp.md`。

## 剧情地图工作台与两处真实交互缺陷（2026-11-27）

- **MVP 落地**：场景与四类内容卡进入 `plan.scenes`，旧 run 从 beats 回退；方案编辑同步 beats，runner 记录 HTML 码点偏移；局部修订按 pending 候选 → 对照 → CAS 采纳/放弃完成，后续偏移、字数/hash 与未重检标记同步。后端 1938→1975、前端 910→946/102，typecheck、构建、diff 全绿。
- **实机抓获 ①：卡片看似可选，实际全是 DIV**：`ContentCardItem` 的 `selectable` 是 Boolean prop，未传时 Vue 默认 false，导致所有卡片都是静态元素。改为 `withDefaults(..., { selectable: true })` 并加默认按钮契约测试。这个缺陷纯函数和源码结构测试均未发现，直到真实点击才暴露。
- **实机抓获 ②：切书仍显示上一本**：`ShortStoryWorkbenchView` 只在 onMounted 取 latest，路由复用时不会重载。改为按 bookId 调 `loadLatest`，先清旧 run，并沿用 guard 丢弃晚到响应。补两项路由契约测试。
- **验收脚本自身的误导，未当成产品 bug**：直接 API 请求漏 `/api` 前缀拿到 SPA HTML；第二次导航只等通用 `.ss-map`，先读到旧页面；偏移记录证明正确后才定位为脚本问题。最终按书与状态等待并使用应用内导航，方案编辑、原文定位、采纳与放弃全过。
- **实机结果**：`data/acceptance/story-map-2026-11-27/result.json` 为 `pass:true`，四类卡、编辑保存、原文定位、候选对照、采纳与放弃、切书与后续偏移全通过，控制台零错误；两本隔离书 DELETE 后 GET=404，官方后端已停止，未调用真实 LLM。未做真实模型成稿质量评估。
