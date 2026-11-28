/**
 * 顶层导航注册表（M2 Mac 工作壳，09-macos-production-motion-plan §6 M2）。
 *
 * 纯数据 + 纯函数：AppRail / AppTopbar 与测试共用同一份事实源。
 * 契约：
 * - 六个真实现有能力（案头/写作/大纲/世界/文风/审读），文案可映射，
 *   但 routeName 与 router/index.ts 完全一致——不新增、不重命名路由，
 *   旧深链（/bible /canon 的 redirect）不受影响；
 * - requiresBook 语义与旧 AppRail 相同：无书时除案头外全部禁用；
 * - Source List 折叠偏好 localStorage 读写异常安全（存储被禁用只影响持久化）。
 */
import type { RouteLocationNamedRaw } from 'vue-router'

export interface NavDestination {
  /** 与路由 meta.railKey 对齐的 active key */
  key: string
  /** 上屏文案（M2 映射：书架→案头、写作台→写作、数据→审读） */
  label: string
  /** Icon.vue 图标名 */
  icon: string
  /** 无书时禁用 */
  requiresBook: boolean
  /** router.push 目标路由 name（不重命名，保深链兼容） */
  routeName: string
}

export const NAV_DESTINATIONS: readonly NavDestination[] = [
  { key: 'library', label: '案头', icon: 'book', requiresBook: false, routeName: 'library' },
  { key: 'workspace', label: '写作', icon: 'pencil-square', requiresBook: true, routeName: 'workspace' },
  { key: 'outline', label: '大纲', icon: 'document', requiresBook: true, routeName: 'outline' },
  { key: 'world', label: '世界', icon: 'map', requiresBook: true, routeName: 'world' },
  { key: 'style', label: '文风', icon: 'paint-brush', requiresBook: true, routeName: 'style' },
  { key: 'insights', label: '审读', icon: 'sparkles', requiresBook: true, routeName: 'insights' },
]

/** 无书时的禁用原因（可访问提示用）；可用返回 null */
export function navDisabledReason(item: NavDestination, hasBook: boolean): string | null {
  if (!item.requiresBook) return null
  return hasBook ? null : `${item.label}（需先在案头选择作品）`
}

/**
 * 构造 router.push 目标。requiresBook 未满足或参数缺失时返回 null（不导航）。
 * workspace 额外携带 selectedChapterId（旧 AppRail 行为不变）。
 */
export function buildNavTarget(
  item: NavDestination,
  currentBookId: string | null,
  selectedChapterId: string | null,
): RouteLocationNamedRaw | null {
  if (item.requiresBook && !currentBookId) return null
  if (item.key === 'library') return { name: 'library' }
  if (!currentBookId) return null
  if (item.key === 'workspace') {
    return {
      name: 'workspace',
      params: {
        bookId: currentBookId,
        chapterId: selectedChapterId || undefined,
      },
    }
  }
  return { name: item.routeName, params: { bookId: currentBookId } }
}

/** 从 route.meta.railKey 解析当前项；非法/缺失安全回 null */
export function activeNavKey(railKey: unknown): string | null {
  if (typeof railKey !== 'string' || !railKey) return null
  return NAV_DESTINATIONS.some((d) => d.key === railKey) ? railKey : null
}

// ============================================================
// Source List 折叠偏好（localStorage 异常安全）
// ============================================================

export const SOURCE_LIST_COLLAPSED_KEY = 'velluma:source-list-collapsed'

/** 最小存储接口：测试可注入内存实现，localStorage 天然满足形状 */
export interface PrefStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

export function parseCollapsedPref(raw: string | null): boolean {
  return raw === '1'
}

/** 读取折叠偏好；存储异常安全回退展开（false） */
export function readCollapsedPref(storage: PrefStorage): boolean {
  try {
    return parseCollapsedPref(storage.getItem(SOURCE_LIST_COLLAPSED_KEY))
  } catch {
    return false
  }
}

/** 写入折叠偏好；存储被禁用仅影响持久化，不抛 */
export function writeCollapsedPref(storage: PrefStorage, collapsed: boolean): void {
  try {
    storage.setItem(SOURCE_LIST_COLLAPSED_KEY, collapsed ? '1' : '0')
  } catch {
    // 本次会话仍由组件状态生效；下次启动安全回退展开。
  }
}

/** localStorage 安全包装（存储被禁用时返回 no-op 形状而非抛出） */
export function safeLocalStorage(): PrefStorage {
  try {
    if (typeof window !== 'undefined' && window.localStorage) return window.localStorage
  } catch {
    // fallthrough
  }
  const mem = new Map<string, string>()
  return {
    getItem: (k) => mem.get(k) ?? null,
    setItem: (k, v) => void mem.set(k, v),
  }
}
