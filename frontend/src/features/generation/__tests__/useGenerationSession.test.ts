/**
 * useGenerationSession 契约测试（2026-11-30 批次 2A：旧引擎状态清理后）。
 *
 * 本文件替代原「快照恢复归正」测试——快照机制本身已删除，改为锁定新契约：
 * - 旧 velluma:gensess 快照不再被读取/恢复（历史 stage / engine / stepProgress 一律忽略）；
 * - 不再写入快照（不新增 key、不删旧 key、不改旧值）；
 * - loadForChapter：绑定章节 + 清 error + 复位章节内幽灵/暂留瞬态；
 * - 公开接口不再暴露 stage / generating / engine / stepProgress / isTerminal /
 *   cancel / reset / persist，现行 adaptive 接口与注入器全部保留；
 * - enterAdaptive 的 adaptive 行为不受旧快照影响。
 *
 * 只做行为断言，不断言源码字符串。
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'

vi.mock('../../../services/api/domain', () => ({
  chapterApi: { defatSelection: vi.fn() },
}))

import { useGenerationSession } from '../composables/useGenerationSession'
import { ghostActive, ghostParked } from '../composables/useGhostDraft'

const STORAGE_PREFIX = 'velluma:gensess:'

/** 内存 localStorage 桩：额外记录被访问的 key，用于验证「零读写」 */
class LocalStorageMock {
  private store = new Map<string, string>()
  /** 被 get/set/remove 过的 key（含未命中读） */
  readonly touched: string[] = []

  getItem(key: string): string | null {
    this.touched.push(key)
    return this.store.has(key) ? this.store.get(key)! : null
  }
  setItem(key: string, value: string): void {
    this.touched.push(key)
    this.store.set(key, String(value))
  }
  removeItem(key: string): void {
    this.touched.push(key)
    this.store.delete(key)
  }
  clear(): void { this.store.clear() }
  key(index: number): string | null { return [...this.store.keys()][index] ?? null }
  get length(): number { return this.store.size }

  /** 观察用：当前全部 key */
  keys(): string[] { return [...this.store.keys()] }
  /** 观察用：某 key 的原始串 */
  raw(key: string): string | null { return this.store.has(key) ? this.store.get(key)! : null }
  /** 观察用：是否访问过 velluma:gensess 命名空间 */
  touchedGensess(): boolean { return this.touched.some((k) => k.startsWith(STORAGE_PREFIX)) }
}

let storage: LocalStorageMock

/** 播种一份「旧引擎」快照（含阶段/引擎/进度，以及更早期残留字段） */
function seedLegacySnapshot(chapterId: string, overrides: Record<string, unknown> = {}): string {
  const key = STORAGE_PREFIX + chapterId
  storage.setItem(key, JSON.stringify({
    v: 1,
    chapterId,
    savedAt: Date.now(),
    stage: 'error',
    engine: 'v3.1',
    stepProgress: { label: '蓄势段 1/2', index: 1, total: 2 },
    streamText: '旧版残留的抛光正文……',
    ...overrides,
  }))
  storage.touched.length = 0  // 播种本身不计入被测调用
  return key
}

beforeEach(() => {
  storage = new LocalStorageMock()
  ;(globalThis as Record<string, unknown>).localStorage = storage
  // 幽灵/暂留是模块级单例，逐用例隔离
  ghostActive.value = false
  ghostParked.value = null
})

afterEach(() => {
  ghostActive.value = false
  ghostParked.value = null
})

describe('旧会话快照：不恢复、不读写', () => {
  it('历史快照（stage=error / engine=v3.1 / stepProgress）不再被恢复，也不产生 error', () => {
    seedLegacySnapshot('ch-legacy')
    const session = useGenerationSession()
    session.loadForChapter('ch-legacy')
    expect(session.error.value).toBeNull()
    // 旧字段已从公开接口消失（不是「恢复成 idle」，而是根本不存在）
    expect('stage' in session).toBe(false)
    expect('engine' in session).toBe(false)
    expect('stepProgress' in session).toBe(false)
  })

  it('loadForChapter 完全不碰 velluma:gensess 命名空间（不读、不写、不删）', () => {
    const key = seedLegacySnapshot('ch-a')
    const before = storage.raw(key)
    const session = useGenerationSession()
    session.loadForChapter('ch-a')
    storage.touched.length = 0
    session.loadForChapter('ch-b')  // 切到从未存在过的章
    expect(storage.touchedGensess()).toBe(false)
    expect(storage.keys()).toEqual([key])   // 没有为 ch-b 新增 key
    expect(storage.raw(key)).toBe(before)   // 旧值原样保留（不删不改）
  })

  it('旧快照存在也不影响 enterAdaptive（adaptive 状态只由调用驱动）', () => {
    const key = seedLegacySnapshot('ch-adaptive', { stage: 'done' })
    const before = storage.raw(key)
    const session = useGenerationSession()
    session.enterAdaptive('ch-adaptive')
    expect(session.adaptiveMode.value).toBe(true)
    expect(session.authorLane.value).toBe('composing')
    expect(session.aiLane.value).toBe('dormant')
    expect(session.error.value).toBeNull()
    expect(session.adaptiveSuggestions.value).toEqual([])
    expect(session.planSuggestions.value).toBeNull()
    expect(storage.touchedGensess()).toBe(false)
    expect(storage.raw(key)).toBe(before)
  })
})

describe('loadForChapter 新语义：绑定章节 + 清 error + 复位瞬态', () => {
  it('清掉残留 error', () => {
    const session = useGenerationSession()
    session.error.value = '深度清脂失败：超时'
    session.loadForChapter('ch-1')
    expect(session.error.value).toBeNull()
  })

  it('复位章节内幽灵草稿与暂留段（都不跨章残留）', () => {
    ghostActive.value = true
    ghostParked.value = { source: 'stitch' }
    const session = useGenerationSession()
    session.loadForChapter('ch-1')
    expect(ghostActive.value).toBe(false)
    expect(ghostParked.value).toBeNull()
  })

  it('未激活时 loadForChapter 不会凭空打开 adaptive', () => {
    const session = useGenerationSession()
    session.loadForChapter('ch-1')
    expect(session.adaptiveMode.value).toBe(false)
    expect(session.authorLane.value).toBe('idle')
  })
})

describe('公开接口：旧引擎状态已移出', () => {
  it('不再暴露 stage / generating / engine / stepProgress / isTerminal / cancel / reset / persist', () => {
    const session = useGenerationSession() as unknown as Record<string, unknown>
    for (const key of ['stage', 'generating', 'engine', 'stepProgress', 'isTerminal', 'cancel', 'reset', 'persist']) {
      expect(Object.prototype.hasOwnProperty.call(session, key), key).toBe(false)
    }
  })

  it('保留现行会话接口与 adaptive 注入器', () => {
    const session = useGenerationSession() as unknown as Record<string, unknown>
    for (const key of [
      'error', 'loadForChapter',
      'authorLane', 'aiLane', 'adaptiveMode', 'chapterTargetWords',
      'adaptiveSuggestions', 'planSuggestions', 'dynamicBeats', 'finishReport', 'settleResult',
      'enterAdaptive', 'exitAdaptive',
      'setAdaptiveContinue', 'setAdaptiveSettle', 'setAdaptiveFinish', 'triggerAdaptiveFinish',
      'setAdaptiveBurst', 'setAdaptiveSummon', 'setAdaptiveAbort',
    ]) {
      expect(key in session, key).toBe(true)
    }
  })

  it('enterAdaptive 幂等；exitAdaptive 回到未激活；再次激活清残留 error', () => {
    const session = useGenerationSession()
    session.enterAdaptive('ch-1')
    session.enterAdaptive('ch-1')  // 已激活：早退，不重复初始化
    expect(session.authorLane.value).toBe('composing')

    session.error.value = '残留'
    session.exitAdaptive()
    expect(session.adaptiveMode.value).toBe(false)
    expect(session.authorLane.value).toBe('idle')
    expect(session.aiLane.value).toBe('dormant')

    session.enterAdaptive('ch-2')
    expect(session.authorLane.value).toBe('composing')
    expect(session.error.value).toBeNull()
  })
})
