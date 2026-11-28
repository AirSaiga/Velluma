# Velluma macOS 生产 M4 · 世界与大纲验收记录

> 验收日期：2026-11-21  
> 对象：真实 Vue 生产前端与既有世界数据（不是原型）  
> 实施契约：[11-macos-world-outline-implementation](../../next-phase/11-macos-world-outline-implementation.md)  
> 验收脚本：[validate_production_m4.py](validate_production_m4.py)  
> 结论：**M4 世界与大纲通过本批 28 项真实浏览器验收；全站目标仍未完成。**

## 1. 本批交付

### 世界

- 新增可注入的 `mapResize` 协调器：Source List、窗口和 DPR 改变容器尺寸时，rAF 合并 `invalidateSize` 与笔迹重绘；不重建地图、不 fitBounds、不改用户中心／zoom；
- 移除罗盘常驻摆动、角色呼吸、核心星芒旋转、空白卡漂浮和悬空尾标脉冲；
- 保留一次性归北、定位、事件涟漪、关系生长，以及真实行军在途轨迹；
- 胶囊条、右缘按钮、抽屉、时间轴、表单和详情组件统一明确属性过渡与交互状态；
- 修复 `.world-map` 与 `.leaflet-container` 同元素时，后者 `background: transparent` 清空古卷底色的问题；Dark 下地图恢复作品原色与可读性。

### 大纲

- 页头保留真实书名、章数、伏笔与真相摘要，返回案头和新建章节不变；
- 故事线轴保持几何、ResizeObserver 和瞬时 seek，补 Enter／Space 键盘定位与可读图例；
- 章卡统一实色表面、焦点与编辑态，展开／收起 150ms 轻动效，不强制高度动画；
- draft、2s 防抖、失焦冲账、保存状态和正文导航全部不变。

## 2. 编码事故与恢复（主代理独立复核）

施工初期，子代理使用 PowerShell 默认编码做批量替换，导致 12 个 presentation 文件出现 mojibake。主代理在 diff 阶段发现并立即恢复 `EntityDetailDrawer.vue`，随后要求停止相关写入。子代理将全部受影响文件恢复到 HEAD，改用 UTF-8 行级编辑。

独立复核结果：

- 无异常增行残留；世界文件均为小范围行级 diff；
- mojibake 特征扫描为 0，类型检查恢复通过；
- 实体详情重新打开后中文内容完整，无乱码；
- `EntityDetailDrawer.vue` 最终仅由主代理补 3 行明确 transition 属性，未保留事故版本；
- 临时替换脚本已删除，无 `scripts/tmp*` 残留；
- `git diff --check` 通过。

**事故版本未进入验收，也未被视为交付。**

## 3. 自动化证据

| 门禁 | 结果 |
|---|---|
| 全量 Vitest | **58 文件／507 测试通过** |
| mapResize 协调 | 4 项通过（同帧合并、观察目标、destroy、window 回退） |
| 世界与大纲相关测试 | **24 文件／194 测试通过** |
| `npm run typecheck` | 通过 |
| `npm run build` | 通过 |
| `git diff --check` | 通过 |

## 4. 真实浏览器验收

使用本机 Edge headless + CDP 与真实 Vite／后端。未提交事件、实体、章节或时间轴视野变更。

**28／28 检查通过**：

- 地图与九格右缘入口加载、无横向溢出；
- Source List 折叠后地图宽度增加 128px，展开后恢复；既有比例尺文本不变；
- 罗盘仅一次性归北，无常驻摆动；
- 角色呼吸、星芒旋转、空白卡漂浮均不存在，真实行军虚线语义保留；
- 地点抽屉 overlay、关闭、角色面板、实体详情 UTF-8 完整；
- 真相账本可到达；
- 大纲轴与章卡加载、编辑展开／收起、Space 键盘 seek；
- Dark 完整生效，地图计算背景恢复 `rgb(231,215,182)`；
- 1093 下抽屉位于视口内，减少动效停止；
- 无未捕获浏览器错误、无后端加载失败 Toast。

本地证据：

- [28 项检查明细](../../../data/acceptance/macos-m4/validation.json)
- [世界 Light](../../../data/acceptance/macos-m4/world-light.png)
- [地点抽屉](../../../data/acceptance/macos-m4/world-location-drawer-light.png)
- [实体详情（编码复核）](../../../data/acceptance/macos-m4/world-entity-detail-light.png)
- [大纲编辑](../../../data/acceptance/macos-m4/outline-editor-light.png)
- [Dark 地图与抽屉（背景修复后）](../../../data/acceptance/macos-m4/world-narrow-dark-drawer.png)
- [大纲 1093 Dark](../../../data/acceptance/macos-m4/outline-narrow-dark-reduced.png)

## 5. 主代理补充纠错

1. 修正验收脚本对“侧栏折叠后地图变宽”的方向判断；
2. 动画名兼容 Vue scoped 哈希，避免把真实一次性动画误判为失败、或把带后缀循环误判为不存在；
3. 为故事线轴补 Space 键，保留图例的可读屏文本；
4. 将实体详情 3 处 `transition: all` 改为明确属性；
5. 发现并修复 Dark 地图背景被 `background: transparent` 清空的问题，增加计算背景断言。

## 6. 未完成边界

- 本批没有创建／删除世界对象，没有提交候选裁决或时间轴视野 PATCH；
- 未执行真实生成、长地图交互压力或 GPU 帧率测量；
- M5 文风、审读与全部存量弹窗仍需迁移；
- 保存失败回执、选区浮层与部分 JS smooth scroll 仍是独立体验债；
- Electron 最小窗宽、原生标题栏和冷启动仍需真机终验。

下一批进入 M5「文风＋审读＋存量弹窗」，保护在途样本采集、统计口径和真实数据面板。
