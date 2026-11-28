/**
 * motion.ts 单测（M1：09-macos-production-motion-plan §4.3）。
 * node 环境：window/document 均不存在，需自行 stub 两个全局再逐用例还原。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { prefersReducedMotion, shouldReduceMotion } from '../motion'

function stubWindow(reduce: boolean) {
  vi.stubGlobal('window', {
    matchMedia: vi.fn().mockImplementation((query: string) => ({
      matches: query === '(prefers-reduced-motion: reduce)' ? reduce : false,
      media: query,
    })),
  })
}

function stubDocument(motionLow: boolean) {
  vi.stubGlobal('document', {
    documentElement: {
      classList: {
        contains: (cls: string) => (cls === 'motion-low' ? motionLow : false),
      },
    },
  })
}

beforeEach(() => {
  // 默认：系统不减少动效、应用无 motion-low
  stubWindow(false)
  stubDocument(false)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('prefersReducedMotion', () => {
  it('系统 reduce=true 时为 true', () => {
    stubWindow(true)
    expect(prefersReducedMotion()).toBe(true)
  })

  it('系统 reduce=false 时为 false', () => {
    expect(prefersReducedMotion()).toBe(false)
  })

  it('无 window（node/SSR）时安全 false', () => {
    vi.unstubAllGlobals()
    const win = (globalThis as Record<string, unknown>).window
    delete (globalThis as Record<string, unknown>).window
    try {
      expect(prefersReducedMotion()).toBe(false)
    } finally {
      if (win !== undefined) (globalThis as Record<string, unknown>).window = win
    }
  })

  it('matchMedia 缺失时不抛错', () => {
    vi.stubGlobal('window', {})
    expect(prefersReducedMotion()).toBe(false)
  })
})

describe('shouldReduceMotion', () => {
  it('系统与应用都关时为 false', () => {
    expect(shouldReduceMotion()).toBe(false)
  })

  it('系统 reduce 生效即 true（应用 motion-low 关）', () => {
    stubWindow(true)
    expect(shouldReduceMotion()).toBe(true)
  })

  it('应用 motion-low 生效即 true（系统 reduce 关）——合并查询', () => {
    stubDocument(true)
    expect(shouldReduceMotion()).toBe(true)
  })

  it('两者同时生效为 true', () => {
    stubWindow(true)
    stubDocument(true)
    expect(shouldReduceMotion()).toBe(true)
  })

  it('无 document 时只看系统偏好', () => {
    vi.unstubAllGlobals()
    stubWindow(false)
    const doc = (globalThis as Record<string, unknown>).document
    delete (globalThis as Record<string, unknown>).document
    try {
      expect(shouldReduceMotion()).toBe(false)
      stubWindow(true)
      expect(shouldReduceMotion()).toBe(true)
    } finally {
      if (doc !== undefined) (globalThis as Record<string, unknown>).document = doc
    }
  })
})
