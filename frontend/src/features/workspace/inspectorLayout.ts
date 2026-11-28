/**
 * M3B 写作台 Inspector pin 几何规则（纯函数）。
 *
 * 契约（docs/next-phase/10-macos-writing-desk-implementation.md §3.3）：
 * - pin 偏好（preferred）继续经 loadUiPrefs/saveUiPrefs 持久化——窄窗也记住意图；
 * - 但只有视口宽 ≥1500px 才真正 padding-right 推挤纸面；
 * - 1440/1280/1093 记住意图仍 overlay；扩窗到 1500 才推挤；关面板立即解 pin 撤销。
 *
 * 根 class（.workspace-view--drawer-pinned）只消费 effective 值；
 * InspectorPanel 的 pinned 展示可保留 preferred 意图。
 */

/** 助手面板允许实际推挤纸面的最小视口宽（px） */
export const INSPECTOR_PIN_MIN_VIEWPORT = 1500

/** 该视口宽下 pin 是否允许真正推挤（1499=false / 1500=true 边界） */
export function canPinInspector(viewportWidth: number): boolean {
  return viewportWidth >= INSPECTOR_PIN_MIN_VIEWPORT
}

/** 实际推挤 = 作者 pin 偏好 且 视口够宽；二者缺一即 overlay */
export function effectiveInspectorPinned(preferred: boolean, viewportWidth: number): boolean {
  return preferred && canPinInspector(viewportWidth)
}
