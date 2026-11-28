import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'

/**
 * 外观 v2 迁移对拍（09-macos-production-motion-plan.md M1）。
 * node 环境无 DOM/localStorage——用 vi.stubGlobal 桩出最小面：
 * document.documentElement（classList/style/attribute）与 localStorage。
 * appearanceRef 是模块级单例：每个用例 resetModules + 动态 import 取全新实例，
 * 避免跨用例状态污染（同 useEscStack.test.ts 纪律）。
 */

interface StubElement {
  classes: Set<string>
  styleProps: Record<string, string>
  attributes: Map<string, string>
  classList: {
    toggle: (name: string, on?: boolean) => void
    add: (name: string) => void
    remove: (name: string) => void
    contains: (name: string) => boolean
  }
  removeAttribute: (name: string) => void
  setAttribute: (name: string, value: string) => void
  getAttribute: (name: string) => string | null
  style: { colorScheme: string; removeProperty: (p: string) => void }
}

function stubElement(): StubElement {
  const classes = new Set<string>()
  const styleProps: Record<string, string> = {}
  const attributes = new Map<string, string>()
  const el: StubElement = {
    classes,
    styleProps,
    attributes,
    classList: {
      toggle: (name, on) => {
        const next = on === undefined ? !classes.has(name) : on
        if (next) classes.add(name)
        else classes.delete(name)
      },
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
    },
    removeAttribute: (name) => attributes.delete(name),
    setAttribute: (name, value) => attributes.set(name, value),
    getAttribute: (name) => attributes.get(name) ?? null,
    style: {
      get colorScheme() {
        return styleProps['color-scheme'] ?? ''
      },
      set colorScheme(v: string) {
        styleProps['color-scheme'] = v
      },
      removeProperty: (p: string) => {
        delete styleProps[p]
      },
    },
  } as unknown as StubElement
  // 暴露给断言用的原始属性表
  Object.defineProperty(el, 'styleProps', { value: styleProps })
  Object.defineProperty(el, 'attributes', { value: attributes })
  return el
}

function stubGlobals(opts: { dark?: boolean; store?: Record<string, string> } = {}) {
  const store: Record<string, string> = { ...opts.store }
  const localStorage = {
    getItem: vi.fn((k: string) => (k in store ? store[k] : null)),
    setItem: vi.fn((k: string, v: string) => {
      store[k] = v
    }),
    removeItem: vi.fn((k: string) => {
      delete store[k]
    }),
  }
  const matchMedia = vi.fn(() => ({ matches: opts.dark === true }))
  const el = stubElement()
  vi.stubGlobal('localStorage', localStorage)
  vi.stubGlobal('window', { matchMedia })
  vi.stubGlobal('document', { documentElement: el })
  return { localStorage, matchMedia, el, store }
}

async function loadModule() {
  const mod = await import('../useAppearance')
  const { useAppearance } = mod
  return { mod, useAppearance: useAppearance as () => ReturnType<typeof mod.useAppearance> }
}

let originalWindow: unknown
let originalDocument: unknown
let originalLocalStorage: unknown

beforeEach(() => {
  vi.resetModules()
  vi.unstubAllGlobals()
  originalWindow = (globalThis as Record<string, unknown>).window
  originalDocument = (globalThis as Record<string, unknown>).document
  originalLocalStorage = (globalThis as Record<string, unknown>).localStorage
})

afterEach(() => {
  vi.unstubAllGlobals()
  ;(globalThis as Record<string, unknown>).window = originalWindow
  ;(globalThis as Record<string, unknown>).document = originalDocument
  ;(globalThis as Record<string, unknown>).localStorage = originalLocalStorage
})

describe('parseAppearance / migrateAppearance 纯函数', () => {
  it('v2 light/dark 原样解析', async () => {
    const { mod } = await loadModule()
    expect(mod.parseAppearance(JSON.stringify({ mode: 'light', motionLow: false }))).toEqual({
      mode: 'light',
      motionLow: false,
    })
    expect(mod.parseAppearance(JSON.stringify({ mode: 'dark', motionLow: true }))).toEqual({
      mode: 'dark',
      motionLow: true,
    })
  })

  it('空值/非法 JSON 回退默认 light', async () => {
    const { mod } = await loadModule()
    expect(mod.parseAppearance(null)).toEqual(mod.DEFAULT_APPEARANCE)
    expect(mod.parseAppearance('')).toEqual(mod.DEFAULT_APPEARANCE)
    expect(mod.parseAppearance('{oops')).toEqual(mod.DEFAULT_APPEARANCE)
    expect(mod.parseAppearance(JSON.stringify({ mode: 'purple' }))).toEqual({ mode: 'light', motionLow: false })
  })

  it('v1 system 按传入 systemDark 当下解析，显式 mode 覆盖，motionLow 继承', async () => {
    const { mod } = await loadModule()
    expect(mod.migrateAppearance(JSON.stringify({ mode: 'system', motionLow: true }), null, true)).toEqual({
      mode: 'dark',
      motionLow: true,
    })
    expect(mod.migrateAppearance(JSON.stringify({ mode: 'system' }), null, false)).toEqual({
      mode: 'light',
      motionLow: false,
    })
    expect(mod.migrateAppearance(JSON.stringify({ mode: 'dark', motionLow: true }), 'light', false)).toEqual({
      mode: 'dark',
      motionLow: true,
    })
    expect(mod.migrateAppearance(JSON.stringify({ theme: 'soft', bg: { kind: 'color', color: '#123' } }), null, true))
      .toEqual({ mode: 'light', motionLow: false })
  })

  it('legacy velluma_theme 明暗键生效；损坏 v1 不覆盖 legacy', async () => {
    const { mod } = await loadModule()
    expect(mod.migrateAppearance(null, 'dark', false)).toEqual({ mode: 'dark', motionLow: false })
    expect(mod.migrateAppearance(null, 'bogus', true)).toEqual({ mode: 'light', motionLow: false })
    expect(mod.migrateAppearance('{corrupt', 'dark', false)).toEqual({ mode: 'dark', motionLow: false })
  })
})

describe('useAppearance 初始化与应用', () => {
  it('无任何存储 → 默认 light 并写回 v2', async () => {
    const { localStorage } = stubGlobals()
    const { useAppearance } = await loadModule()
    useAppearance().initAppearance()
    expect(JSON.parse(localStorage.setItem.mock.calls[0][1] as string)).toEqual({ mode: 'light', motionLow: false })
  })

  it('v1 system → 按 matchMedia 当下解析为 dark 并清理旧键', async () => {
    const { localStorage, el } = stubGlobals({
      dark: true,
      store: { 'velluma:appearance:v1': JSON.stringify({ mode: 'system', motionLow: true }) },
    })
    const { useAppearance } = await loadModule()
    useAppearance().initAppearance()
    expect(el.classes.has('dark')).toBe(true)
    expect(el.classes.has('motion-low')).toBe(true)
    expect(el.style.colorScheme).toBe('dark')
    expect(localStorage.removeItem).toHaveBeenCalledWith('velluma:appearance:v1')
    expect(localStorage.removeItem).toHaveBeenCalledWith('velluma_theme')
    expect(localStorage.setItem).toHaveBeenCalledWith('velluma:appearance:v2', JSON.stringify({ mode: 'dark', motionLow: true }))
  })

  it('legacy velluma_theme=dark 迁移为 dark', async () => {
    const { el } = stubGlobals({ store: { velluma_theme: 'dark' } })
    const { useAppearance } = await loadModule()
    useAppearance().initAppearance()
    expect(el.classes.has('dark')).toBe(true)
  })

  it('v2 存在时 v1/legacy 不参与（旧 theme/bg 不再影响渲染）', async () => {
    const { el } = stubGlobals({
      store: {
        'velluma:appearance:v2': JSON.stringify({ mode: 'light', motionLow: false }),
        'velluma:appearance:v1': JSON.stringify({ mode: 'dark', theme: 'soft', bg: { kind: 'color', color: '#abc' } }),
        velluma_theme: 'dark',
      },
    })
    const { useAppearance } = await loadModule()
    useAppearance().initAppearance()
    expect(el.classes.has('dark')).toBe(false)
    expect(el.attributes.get('data-theme')).toBeUndefined()
  })

  it('applyAppearance 清除 data-theme 与旧背景内联属性', async () => {
    const el = stubElement()
    // 预置 v1 时代残留
    el.setAttribute('data-theme', 'anime')
    ;(el as unknown as { styleProps: Record<string, string> }).styleProps['--user-bg-color'] = '#101010'
    ;(el as unknown as { styleProps: Record<string, string> }).styleProps['--user-bg-image'] = 'url(...)'
    ;(el as unknown as { styleProps: Record<string, string> }).styleProps['--user-bg-veil'] = 'rgba(0,0,0,.5)'
    ;(el as unknown as { styleProps: Record<string, string> }).styleProps['--paper-texture'] = 'url(...)'
    vi.stubGlobal('document', { documentElement: el })
    const { mod } = await loadModule()
    mod.applyAppearance({ mode: 'light', motionLow: false })
    expect(el.attributes.get('data-theme')).toBeUndefined()
    const props = (el as unknown as { styleProps: Record<string, string> }).styleProps
    expect(props['--user-bg-color']).toBeUndefined()
    expect(props['--user-bg-image']).toBeUndefined()
    expect(props['--user-bg-veil']).toBeUndefined()
    expect(props['--paper-texture']).toBeUndefined()
    expect(el.style.colorScheme).toBe('light')
  })

  it('setMode/setMotionLow 更新、持久化并同步 DOM', async () => {
    const { el, store } = stubGlobals()
    const { useAppearance } = await loadModule()
    const api = useAppearance()
    api.initAppearance()
    api.setMode('dark')
    api.setMotionLow(true)
    expect(el.classes.has('dark')).toBe(true)
    expect(el.classes.has('motion-low')).toBe(true)
    expect(JSON.parse(store['velluma:appearance:v2'])).toEqual({ mode: 'dark', motionLow: true })
  })

  it('localStorage 读写全抛错也不阻断启动', async () => {
    vi.stubGlobal('localStorage', {
      getItem: vi.fn(() => {
        throw new Error('denied')
      }),
      setItem: vi.fn(() => {
        throw new Error('denied')
      }),
      removeItem: vi.fn(() => {
        throw new Error('denied')
      }),
    })
    const matchMedia = vi.fn(() => ({ matches: true }))
    const el = stubElement()
    vi.stubGlobal('window', { matchMedia })
    vi.stubGlobal('document', { documentElement: el })
    const { useAppearance } = await loadModule()
    expect(() => useAppearance().initAppearance()).not.toThrow()
    // 回退默认 light（存储不可读），DOM 仍被应用
    expect(el.classes.has('dark')).toBe(false)
    expect(el.style.colorScheme).toBe('light')
  })
})
