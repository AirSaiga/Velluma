/**
 * M2 导航注册契约测试（09-macos-production-motion-plan §6 M2）。
 *
 * 锁三件事：
 * - 六个目的地的路由目标与 router/index.ts 的 name 一一对应（不新增/不重命名路由，
 *   旧深链 redirect 不受影响）；
 * - requiresBook 语义：无书时除案头外禁用且给出人话原因，有书全放行；
 * - active key 只认注册表内 key（非法/缺失 meta.railKey 安全回 null）；
 * - Source List 折叠偏好：解析/读写/存储异常安全。
 * 改 navigation.ts 先跑本文件。
 */
import { describe, expect, it } from 'vitest'
import {
  NAV_DESTINATIONS,
  SOURCE_LIST_COLLAPSED_KEY,
  activeNavKey,
  buildNavTarget,
  navDisabledReason,
  parseCollapsedPref,
  readCollapsedPref,
  safeLocalStorage,
  writeCollapsedPref,
  type PrefStorage,
} from '../navigation'

/** router/index.ts 现存顶层路由 name 事实源（重命名路由必须同步改这里） */
const ROUTER_ROUTE_NAMES = new Set([
  'library',
  'workspace',
  'outline',
  'style',
  'world',
  'insights',
])

function memoryStorage(initial: Record<string, string> = {}): PrefStorage {
  const store = new Map(Object.entries(initial))
  return {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => void store.set(k, v),
  }
}

/** 模拟存储被禁用：任何访问都抛（Safari 隐私模式等） */
const throwingStorage: PrefStorage = {
  getItem: () => {
    throw new Error('storage disabled')
  },
  setItem: () => {
    throw new Error('storage disabled')
  },
}

describe('NAV_DESTINATIONS 路由契约', () => {
  it('六项真实现能力，文案映射 M2 口径', () => {
    expect(NAV_DESTINATIONS.map((d) => d.label)).toEqual([
      '案头',
      '写作',
      '大纲',
      '世界',
      '文风',
      '审读',
    ])
  })

  it('routeName 全部命中现存路由，不新增/不重命名', () => {
    for (const d of NAV_DESTINATIONS) {
      expect(ROUTER_ROUTE_NAMES.has(d.routeName)).toBe(true)
    }
    // 每个 key 与路由 name 一致（meta.railKey 对齐）
    for (const d of NAV_DESTINATIONS) {
      expect(d.key).toBe(d.routeName)
    }
  })

  it('仅案头免书，其余 requiresBook', () => {
    const noBook = NAV_DESTINATIONS.filter((d) => !d.requiresBook)
    expect(noBook.map((d) => d.key)).toEqual(['library'])
  })
})

describe('navDisabledReason', () => {
  it('无书：案头可用，其余给出含作品名指引的原因', () => {
    expect(navDisabledReason(NAV_DESTINATIONS[0], false)).toBeNull()
    for (const d of NAV_DESTINATIONS.slice(1)) {
      const reason = navDisabledReason(d, false)
      expect(reason).toContain(d.label)
      expect(reason).toContain('案头')
    }
  })

  it('有书全放行', () => {
    for (const d of NAV_DESTINATIONS) {
      expect(navDisabledReason(d, true)).toBeNull()
    }
  })
})

describe('buildNavTarget', () => {
  it('无书：requiresBook 目标为 null，案头仍可导航', () => {
    expect(buildNavTarget(NAV_DESTINATIONS[0], null, null)).toEqual({ name: 'library' })
    for (const d of NAV_DESTINATIONS.slice(1)) {
      expect(buildNavTarget(d, null, null)).toBeNull()
    }
  })

  it('有书：workspace 携带 bookId 与已选章节', () => {
    const t = buildNavTarget(
      NAV_DESTINATIONS.find((d) => d.key === 'workspace')!,
      'b1',
      'c9',
    )
    expect(t).toEqual({ name: 'workspace', params: { bookId: 'b1', chapterId: 'c9' } })
  })

  it('有书无选章：workspace chapterId 缺省（回纸面目录页）', () => {
    const t = buildNavTarget(NAV_DESTINATIONS.find((d) => d.key === 'workspace')!, 'b1', null)
    expect(t).toEqual({ name: 'workspace', params: { bookId: 'b1', chapterId: undefined } })
  })

  it('书级页面：bookId 注入 params，路由 name 原样', () => {
    for (const key of ['outline', 'world', 'style', 'insights']) {
      const d = NAV_DESTINATIONS.find((x) => x.key === key)!
      expect(buildNavTarget(d, 'b1', 'c1')).toEqual({ name: d.routeName, params: { bookId: 'b1' } })
    }
  })
})

describe('activeNavKey', () => {
  it('注册表内 key 原样返回', () => {
    expect(activeNavKey('world')).toBe('world')
  })

  it('非法/缺失/未知安全回 null', () => {
    expect(activeNavKey(undefined)).toBeNull()
    expect(activeNavKey('')).toBeNull()
    expect(activeNavKey('bible')).toBeNull() // 已退役路由 key 不得点亮
    expect(activeNavKey(123)).toBeNull()
  })
})

describe('Source List 折叠偏好', () => {
  it('parseCollapsedPref 只认 "1"', () => {
    expect(parseCollapsedPref('1')).toBe(true)
    expect(parseCollapsedPref('0')).toBe(false)
    expect(parseCollapsedPref(null)).toBe(false)
    expect(parseCollapsedPref('true')).toBe(false) // 旧/脏值安全回展开
  })

  it('读写往返', () => {
    const s = memoryStorage()
    writeCollapsedPref(s, true)
    expect(s.getItem(SOURCE_LIST_COLLAPSED_KEY)).toBe('1')
    expect(readCollapsedPref(s)).toBe(true)
    writeCollapsedPref(s, false)
    expect(readCollapsedPref(s)).toBe(false)
  })

  it('存储抛异常安全：读回展开、写不抛', () => {
    expect(readCollapsedPref(throwingStorage)).toBe(false)
    expect(() => writeCollapsedPref(throwingStorage, true)).not.toThrow()
  })

  it('safeLocalStorage：window.localStorage 可用时透传', () => {
    const s = safeLocalStorage()
    writeCollapsedPref(s, true)
    expect(readCollapsedPref(s)).toBe(true)
  })
})
