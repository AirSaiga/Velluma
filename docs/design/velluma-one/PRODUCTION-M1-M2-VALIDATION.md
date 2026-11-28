# Velluma macOS 生产 M1／M2 验收记录

> 验收日期：2026-11-21  
> 对象：真实 Vue 生产前端（不是独立原型）  
> 施工计划：[09-macos-production-motion-plan](../../next-phase/09-macos-production-motion-plan.md)  
> 验收脚本：[validate_production_shell.py](validate_production_shell.py)  
> 结论：**M1 外观与动效地基、M2 共享工作壳通过本批验收；全站迁移目标尚未完成。**

## 1. 本批交付

- 外观迁移为 v2 `{ mode: light|dark, motionLow }`；旧五种性格主题、背景图／色／纸纹不再影响渲染；v1 system 只解析一次；
- 首帧脚本、运行时和 Electron CSP 哈希同源锁定；localStorage 异常安全回退；
- Light／Dark 默认 token 迁为中性灰、实色纸和系统蓝；chrome 使用本机系统字体；
- 按钮、输入、Modal、Drawer、Toast、Segmented、路由与幽灵静态边界完成第一轮动效治理；
- 新增 52px 标题栏、196px Source List 与 68px 折叠态；案头／写作／大纲／世界／文风／审读六个真实路由全部保留；
- 外观、明暗、API、设置全部迁入真实标题栏，无假 Spotlight、假窗口彩点或未交付入口；
- 1093px 下 Source List 自动折叠，外观抽屉同步跟随；用户手动偏好与媒体降档分离；
- Vite 忽略原子写入临时文件，Windows 下不再因 Chokidar 监听临时产物而 EBUSY 退出。

## 2. 自动化证据

| 门禁 | 结果 |
|---|---|
| 全量 Vitest | **55 文件／482 测试通过** |
| 外观 v2 运行时迁移 | 11 项通过 |
| index.html 首帧 × 运行时 × CSP 对拍 | 11 项通过 |
| 减少动效合并 | 9 项通过 |
| Source List 导航与偏好 | 15 项通过 |
| `npm run typecheck` | 通过 |
| `npm run build` | 通过 |
| `git diff --check` | 通过 |

生产构建仍有既存的大 chunk 与 Browserslist 数据龄期警告；本批没有通过扩大依赖或新增动画库来换取效果。

## 3. 真实浏览器矩阵

使用本机 Microsoft Edge headless + CDP，连接真实 Vite `127.0.0.1:5175` 与既有健康后端。业务数据只读；所有偏好写入一次性浏览器档案。截图与 JSON 保存在本地 `data/acceptance/macos-shell/`，不作为仓库资产。

**33／33 检查通过**：

- 52px 标题栏、196px Source List、六个目的地与四个真实全局动作；
- 1440×900 Light 无横向溢出；
- 手动折叠 68px、展开 196px，折叠后名称与 tooltip 完整；
- 外观抽屉 204／64 几何、v2 控件、分段与开关动效；
- 切换 Dark 并写回 v2；
- 减少动效同步关闭 CSS 动画；
- 1093×700 自动折叠、抽屉跟随 76px、无横向溢出；
- 扩窗恢复用户展开偏好；
- 写作／大纲／世界／文风／审读真实导航与壳层无横向溢出；
- 通用设置与 API 弹窗可到达、位于视口内并可关闭；
- 无未捕获浏览器错误、无书籍加载失败 Toast。

本地证据：

- [检查明细](../../../data/acceptance/macos-shell/validation.json)
- [案头 Light](../../../data/acceptance/macos-shell/library-light.png)
- [案头 Dark](../../../data/acceptance/macos-shell/library-dark.png)
- [Source List 折叠](../../../data/acceptance/macos-shell/library-collapsed-light.png)
- [外观 Light](../../../data/acceptance/macos-shell/appearance-light.png)
- [1093×700 Dark＋减少动效](../../../data/acceptance/macos-shell/appearance-narrow-dark-reduced.png)
- [设置](../../../data/acceptance/macos-shell/settings-light.png)
- [写作壳](../../../data/acceptance/macos-shell/route-workspace-light.png)
- [世界壳](../../../data/acceptance/macos-shell/route-world-light.png)

## 4. 主代理视觉与错误更正

主代理实际查看上述截图并完成以下纠错：

1. 外观抽屉从旧 56px Rail 偏移改为 196px＋52px 标题栏几何；
2. Source List 增加 1199px 以下自动折叠，扩窗不覆盖用户偏好；
3. 修正 Vue scoped `:global()` 误用导致的抽屉选择器丢失，复验由 30／31 提升为 **33／33**；
4. 当前导航改为主文字＋系统蓝图标，避免整行文字同时变蓝；
5. chrome 字体改为本机系统栈，不加载网络字体；
6. Vite 忽略 `*.tmp` 与 `*.tmpdir`，修改后服务保持运行。

关键文字对比度计算（WCAG AA 要求 4.5:1）：

| 组合 | 实测 |
|---|---:|
| Light 主文字／纸 | 16.83:1 |
| Light 次文字／侧栏 | 6.87:1 |
| Light muted／纸 | 5.07:1 |
| Light accent／纸 | 5.42:1 |
| Light 主按钮白字／蓝 | 5.42:1 |
| Dark 主文字／纸 | 13.86:1 |
| Dark 次文字／侧栏 | 8.50:1 |
| Dark muted／纸 | 5.25:1 |
| Dark accent／浮层 | 7.24:1 |
| 薄荷文字／薄荷底 | 5.21:1 |
| 朱色文字／纸 | 6.28:1 |

## 5. 尚未完成（不得据此宣布全站完成）

- M3：案头仍是旧卡片墙；写作纸面、目录、AI Inspector、选区与保存状态仍需纵切；
- M4：世界／大纲的业务 chrome 与永久装饰动画尚未全部迁移；
- M5：文风、审读与所有存量弹窗仍需逐页收编；其他组件仍有 `transition: all` 待清理；
- JS smooth scroll 消费方尚未全部改用合并后的 `shouldReduceMotion`；
- 旧 `data-theme` CSS 块与无消费的预览预设仅停止生效，尚未删除；
- Electron `minWidth` 仍为 1200，真实原生标题栏、1093 窗宽和冷启动尚未真机验收；
- 本轮浏览器使用 headless／disable-gpu 做功能与截图验收，**没有据此声称 60fps 或完成 GPU 性能测量**；
- 全站键盘、IME、DPR、长正文、地图交互和真实生成任务仍需最终矩阵。

下一批从 M3「写作＋案头纵切」开始，保持正文阅读轴、TipTap 光标、保存与三键契约不变。
