# Velluma macOS 生产 M3 · 案头与写作台验收记录

> 验收日期：2026-11-21  
> 对象：真实 Vue 生产前端与既有书籍数据（不是原型）  
> 实施契约：[10-macos-writing-desk-implementation](../../next-phase/10-macos-writing-desk-implementation.md)  
> 验收脚本：[validate_production_m3.py](validate_production_m3.py)  
> 结论：**M3A 案头、M3B 写作呈现与 Inspector 几何通过本批验收；全站目标仍未完成。**

## 1. 本批交付

### 案头

- 封面卡片墙改为「01 在写作品＋02 进入作品」双栏；
- 书行选择、当前书真实章节／字数、章节直达、进入写作主行动；
- 新建、编辑、删除确认、备份、还原、Markdown 导入与目标书绑定保留；
- 删除 hover 逐书统计预取及整条 `statsMap/loadBookStats` 路径，不再产生 N+1 请求；
- 无伪造的恢复现场、最近时间、光标或 AI 任务状态；
- 1093px 降单栏，Light／Dark、选中态和管理动作均可达。

### 写作

- 880px 阅读轴、正文排版、ChapterEditor、生成状态机、SSE 与键位全部未改；
- 目录、章节行、右缘按钮与 Inspector 的 hover／pressed／focus／selected 统一；
- 旧「停顿会浮出卡舱」教学改为真实的「Space 续写、Tab 唤起卡舱」；
- Inspector 固定偏好与真实推挤分离：≥1500px 才推挤，1440／1280／1093 保持 overlay；
- Esc 与外点也按 effective pin 判定，窄窗记住 pin 意图时仍可关闭 overlay；
- Inspector 顶部扣除 52px 全局标题栏，不再遮挡全局设置入口；
- 目录 200／120ms、Inspector 220／120ms，减少动效下状态保留、运动停止。

## 2. 自动化证据

| 门禁 | 结果 |
|---|---|
| 全量 Vitest | **57 文件／503 测试通过** |
| 案头展示模型 | 14 项通过 |
| Inspector 1499／1500 与偏好边界 | 7 项通过 |
| M3 相关测试 | 80 项通过 |
| `npm run typecheck` | 通过 |
| `npm run build` | 通过 |
| `git diff --check` | 通过 |

生产构建仍只有既存的大 chunk 与 Browserslist 数据龄期警告；本批没有新增依赖。

## 3. 真实浏览器验收

使用本机 Edge headless + CDP，连接真实 Vite 与既有后端。业务数据只读；新建／编辑／删除只验证打开与取消，不提交变更；实际执行的管理动作仅为现有书籍备份下载。

**31／31 检查通过**：

- 双栏真实区域、无假恢复信息、当前书详情加载；
- hover 前后章节相关资源请求数不变（N+1 消除）；
- 选择作品更新详情、唯一 selected 样式；
- 真实章节进入写作、880px 阅读轴不变；
- 目录位于标题栏下，右缘教学与 Tab 契约一致；
- 1440 overlay、pin 意图不推挤、Esc 可关闭；
- 1500 实际推挤、1280 回 overlay、外点可关闭；
- 新建／编辑／导入弹窗、删除确认、备份下载反馈；
- 完整重载后 Dark 生效、1093 单栏、无横向溢出；
- 减少动效下目录与 Inspector 动画停止；
- 无未捕获浏览器错误、无后端加载失败 Toast。

本地证据：

- [31 项检查明细](../../../data/acceptance/macos-m3/validation.json)
- [案头 Light](../../../data/acceptance/macos-m3/desk-light.png)
- [案头 1093 Dark＋减少动效](../../../data/acceptance/macos-m3/desk-narrow-dark-reduced.png)
- [写作 Light](../../../data/acceptance/macos-m3/writing-light.png)
- [目录抽屉](../../../data/acceptance/macos-m3/writing-toc-light.png)
- [Inspector 1440 overlay](../../../data/acceptance/macos-m3/writing-inspector-overlay-1440.png)
- [Inspector 1500 pin](../../../data/acceptance/macos-m3/writing-inspector-pinned-1500.png)
- [写作 1093 Dark Inspector](../../../data/acceptance/macos-m3/writing-narrow-dark-inspector.png)

## 4. 主代理审查与纠错

1. **新建第一章一致性**：直接 API 建章改为现有 `store.createChapter`，保证章节进入 store 与 selectedChapterId 后再导航；
2. **切书统计串书**：加载期间不再把上一本书的章节统计放在新书名之下；
3. **overlay 行为统一**：Esc／外点从 preferred pin 改为 effective pin，避免窄窗无法关闭；
4. **标题栏遮挡**：Inspector `top` 从 0 改为 52px；
5. **验收脚本自纠**：pin 重开后按钮是「取消固定」；Dark 必须完整重载，不能只改 hash；最终增加真实 Dark 断言，31 项全过；
6. 已人工查看案头、写作、目录、1440 overlay、1500 pin、1093 Dark 与减少动效截图。

## 5. 未完成边界

- 本批没有调用真实 LLM，没有执行幽灵生成、三键、IME 或长正文输入；这些由现有状态机测试兜底，仍需最终写作烟测；
- 新建／编辑／删除未在隔离书籍上提交；新建第一章修复经代码与既有 store 路径核对，后续可补隔离数据验收；
- 保存失败时 localStorage 写失败的真实回执与重试仍是独立体验债；
- M4 世界／大纲、M5 文风／审读／存量弹窗尚未迁移；
- 选区浮层、问书出处、完整保存失败链与 JS smooth scroll 收编仍需后续处理；
- Electron 最小窗宽、原生标题栏与冷启动尚未真机验收；
- 本轮是功能与截图验收，未声称 GPU／60fps 测量完成。

下一批进入 M4「世界＋大纲」，只换 chrome 与动效，不改世界 fold、地图状态、时间窗或 storyline。
