# Velluma macOS M4 · 世界与大纲实施契约

> 日期：2026-11-21  
> 上游：[总计划](09-macos-production-motion-plan.md) · [M3 验收](../design/velluma-one/PRODUCTION-M3-VALIDATION.md) · [World 领域档案](../agent/world.md)  
> 分工：主代理制定契约、审查与验收；GLM-5.3 子代理执行代码搜索和修改。

## 1. 目标与不可变事实

让世界页与大纲进入同一 Mac 工作壳：中央对象清楚、控件状态一致、反馈有来有去、持续运动有语义、窄窗与缩放不破坏地图或编辑。

不改：`compute_world_state_from_events`、任何 engine／fold、事件 append-only、地点 parent_id 树、Canon 三段、字段分层、地图坐标、时间轴视野 PATCH、localStorage 禁令、world bridge、storyline、章节大纲保存、API／schema。

## 2. 世界页施工

### 2.1 布局与尺寸

- 保留「悬浮胶囊工具条＋中央 Leaflet＋底部编年史＋右缘图标栏＋overlay 抽屉」；
- 地图与抽屉仍是页内 overlay，绝不把全局 Source List 或标题栏遮住的规则写反；模态仍归全局层；
- Source List 196↔68 与窗口／DPR 变化会改变地图 CSS 尺寸，必须经 `ResizeObserver` 调 `map.invalidateSize()` 并重绘笔迹；
- `invalidateSize` 用 rAF 合并，卸载时 disconnect＋cancelAnimationFrame；不得新增定时循环或重建地图；
- 详情抽屉开合不改变地图容器宽度，不能借尺寸监听反复 fitBounds；用户既有视野保留。

### 2.2 动效分级

| 类型 | 处理 |
|---|---|
| 角色呼吸、核心星芒旋转、空白卡上下漂浮、罗盘常驻摆动 | 移除常驻循环；改为静态标识或一次性进入／用户触发反馈 |
| 点击「回到全图」 | 保留一次性 compass-home 归北与现有 fitAll；减少动效时直接到位 |
| 面板定位回指、事件涟漪、关系新建 | 保留一次性、有限次数反馈 |
| 行军在途轨迹 | 属叙事状态，可保留流动虚线；仅真实 moving track 使用，不能扩张到装饰线 |
| 加载、通读、导入、模型任务 | 只在真实运行态循环，完成／取消／卸载立即停止 |
| 按钮、菜单、抽屉、列表选择 | 120–220ms 明确属性过渡，禁用 `transition: all` |

### 2.3 控件与抽屉

- 胶囊条、右缘按钮、抽屉关闭、列表、表单补齐 hover／pressed／focus-visible／selected／disabled；
- `DrawerShell` 与世界容器内按钮去除 `transition: all` 和旧暖色硬编码 hover，统一语义 token；
- 清理本批世界文件的 `transition: all` 为必要属性，不借机械替换改变 transform 终态；
- 地图空白卡只保留一次性 fade／scale 入场；核心角色用静态金环，不用旋转吸引注意；
- 1093px 下工具条、抽屉、时间轴操作不裁切，Dark 下文字和焦点保持可读。

## 3. 大纲施工

- 页头改为「大纲板＋真实章数／伏笔／真相摘要＋新建章节」，返回动作指向案头；
- 故事线轴保持章号几何与 seek 行为，容器尺寸变化继续由现有 ResizeObserver 处理；
- 章卡列表统一 Mac 表面、间距、焦点与展开／收起短动效，不强改内容高度；
- 就地编辑 draft、2s 防抖、失焦冲账、保存失败文案不变；
- 首屏最多 6 张卡轻进入，展开不整页 stagger；1093 下 chips 不溢出；
- `seekChapter` 保持瞬时滚动，不新增 smooth；减少动效时信息不减少。

## 4. 验证要求

### 自动化

- 世界 engine、时间轴布局、地点树、字段分层、候选键盘、mapGeometry 等现有测试不得删改；
- outline storyline 全部测试通过；新增代码如涉及纯函数必须放 `__tests__`；
- 全量前端测试、typecheck、build。

### 真实浏览器

- 地图载入后记录中心／zoom，Source List 折叠后容器尺寸改变且地图 `invalidateSize` 被调用，中心／zoom 不被重置；
- 右缘抽屉开合、地点／角色／事件／真相入口、Esc、焦点、工具条菜单；
- 罗盘 fitAll 一次性反馈、地图缩放与拖动；
- 时间轴快捷视野与游标操作不触发额外持久化语义变化；
- 大纲章卡展开、编辑框出现、取消编辑不丢原 draft；
- Light／Dark、1093×700、减少动效、无未捕获错误与横向溢出；
- 常驻装饰动画不再存在，真实任务／行军语义未被误删。

证据写本地 `data/acceptance/macos-m4/`。不以原型或测试数替代地图实际交互，也不以 CSS 审查代替真实 ResizeObserver 验证。

## 5. 暂不处理

- 世界业务功能扩展、资料考证所、隐式图谱、world kernel；
- 文风／审读与所有存量 Modal 的最终收编；
- 真实生成、候选裁决提交、事件创建或删除；
- Electron 最小窗宽、原生标题栏与 GPU 性能终验。
