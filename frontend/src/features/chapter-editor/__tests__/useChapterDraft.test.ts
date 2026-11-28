/**
 * M6A 保存回执单测：saveChapterDraft 返回真实写入结果，读写异常安全
 * （docs/next-phase/13-macos-final-hardening.md §1「保存回执与重试」）。
 *
 * vitest 环境为 node（无 jsdom），此处手工 stub localStorage——
 * 覆盖成功/写失败/读回/清草稿/异常不抛五类路径。
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { saveChapterDraft, loadChapterDraft, clearChapterDraft } from '../useChapterDraft'

function installLocalStorage(overrides?: { setItem?: (k: string, v: string) => void }) {
  const store = new Map<string, string>()
  const ls = {
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    setItem: (k: string, v: string) => { store.set(k, v) },
    removeItem: (k: string) => { store.delete(k) },
    clear: () => store.clear(),
    ...overrides,
  }
  vi.stubGlobal('localStorage', ls)
  return { store, ls }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('saveChapterDraft（返回真实写入结果）', () => {
  it('写入成功返回 true', () => {
    installLocalStorage()
    expect(saveChapterDraft('ch-1', '<p>正文</p>')).toBe(true)
  })

  it('setItem 抛异常返回 false 且不抛出', () => {
    installLocalStorage({
      setItem: () => { throw new Error('QuotaExceededError') },
    })
    expect(() => saveChapterDraft('ch-1', '<p>正文</p>')).not.toThrow()
    expect(saveChapterDraft('ch-1', '<p>正文</p>')).toBe(false)
  })

  it('localStorage 不可用（getter 抛异常）也不抛、返回 false', () => {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      get() { throw new Error('SecurityError') },
    })
    expect(() => saveChapterDraft('ch-1', 'x')).not.toThrow()
    expect(saveChapterDraft('ch-1', 'x')).toBe(false)
  })
})

describe('loadChapterDraft（读回与异常安全）', () => {
  it('保存后可读回同一内容（往返一致）', () => {
    installLocalStorage()
    saveChapterDraft('ch-2', '<p>雨夜来客</p>')
    const draft = loadChapterDraft('ch-2')
    expect(draft).not.toBeNull()
    expect(draft!.content).toBe('<p>雨夜来客</p>')
    expect(draft!.v).toBe(1)
    expect(typeof draft!.savedAt).toBe('number')
  })

  it('无草稿返回 null', () => {
    installLocalStorage()
    expect(loadChapterDraft('ch-none')).toBeNull()
  })

  it('损坏 JSON / 版本不符 / 非法字段都安全返回 null（不抛）', () => {
    const { store } = installLocalStorage()
    store.set('velluma:draft:bad-json', '{oops')
    store.set('velluma:draft:bad-version', JSON.stringify({ v: 99, content: 'x', savedAt: 1 }))
    store.set('velluma:draft:bad-content', JSON.stringify({ v: 1, content: 42, savedAt: 1 }))
    expect(loadChapterDraft('bad-json')).toBeNull()
    expect(loadChapterDraft('bad-version')).toBeNull()
    expect(loadChapterDraft('bad-content')).toBeNull()
  })
})

describe('clearChapterDraft（清草稿）', () => {
  it('清除后读回 null', () => {
    const { store } = installLocalStorage()
    saveChapterDraft('ch-3', '<p>待清</p>')
    expect(store.has('velluma:draft:ch-3')).toBe(true)
    clearChapterDraft('ch-3')
    expect(loadChapterDraft('ch-3')).toBeNull()
    expect(store.has('velluma:draft:ch-3')).toBe(false)
  })

  it('removeItem 抛异常也不抛出', () => {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: {
        getItem: () => null,
        setItem: () => {},
        removeItem: () => { throw new Error('nope') },
      },
    })
    expect(() => clearChapterDraft('ch-x')).not.toThrow()
  })
})
