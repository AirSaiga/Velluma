/**
 * useWorld.load / 写动作 过期响应守卫锁（2026-09-01 页面逻辑审查；2026-11-24 扩到同书并发、
 * 视图交互与写入跨书）。
 *
 * 背景：快速切书时两次 load 并发，旧书的响应若后到会整包覆盖新书画面
 * （地点/事件/实体/时间轴视野全串书）。修复 = await 后校验「本请求仍是
 * 当前书」，过期整包丢弃（与心跳章节纪元守卫同款语义）。
 * 2026-11-24 追加：同书并发也有先发后到问题（加单调 loadEpoch，仅最新请求可提交）；
 * 首次加载在飞时作者已拖动游标，旧服务端快照不得覆盖本地输入；写请求在飞时切书，
 * 旧书响应不得写进新书的事件数组或撤销栈。
 * 注意：被测模块在顶层给 window 挂 pagehide 监听、经 services/api 间接拉起
 * transport——node 环境须在 import 前就绪 window 桩（vi.hoisted 先于 import 执行）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const state = vi.hoisted(() => ({
  /** listLocations 的待决解析器，按调用先后入队（同书并发时 bookId 不再唯一） */
  locPending: [] as Array<(v: unknown[]) => void>,
  /** createEvent 的待决解析器 */
  createPending: [] as Array<(v: unknown) => void>,
  /** getTimelineView 的服务端快照 */
  timelineView: {} as Record<string, unknown>,
}))

vi.hoisted(() => {
  ;(globalThis as Record<string, unknown>).window = {
    addEventListener: () => {},
    dispatchEvent: () => {},
  }
  ;(globalThis as Record<string, unknown>).localStorage = {
    getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {},
  }
})

vi.mock('../../../services/api', () => ({
  worldApi: {
    listLocations: () => new Promise((res) => { state.locPending.push(res) }),
    listEvents: () => Promise.resolve([]),
    listEntities: () => Promise.resolve([]),
    listRelations: () => Promise.resolve([]),
    listChapterAnchors: () => Promise.resolve([]),
    listMapLayers: () => Promise.resolve([]),
    listMapStrokes: () => Promise.resolve([]),
    getTimelineView: () => Promise.resolve(state.timelineView),
    patchTimelineView: () => Promise.resolve({}),
    createEvent: () => new Promise((res) => { state.createPending.push(res) }),
    deleteEvent: () => Promise.resolve({}),
  },
  plotLedgerApi: { listByBook: () => Promise.resolve([]) },
}))

import { useWorld } from '../composables/useWorld'
import { useWorldHistory } from '../composables/useWorldHistory'

/** 释放第 index 次（缺省=最后一次）listLocations 调用 */
function releaseLocs(index: number, locs: unknown[]): void
function releaseLocs(locs: unknown[]): void
function releaseLocs(indexOrLocs: number | unknown[], maybeLocs?: unknown[]) {
  const index = typeof indexOrLocs === 'number' ? indexOrLocs : state.locPending.length - 1
  const locs = typeof indexOrLocs === 'number' ? maybeLocs! : indexOrLocs
  state.locPending[index](locs)
}

describe('useWorld.load 过期响应守卫', () => {
  beforeEach(() => {
    state.locPending.length = 0
    state.createPending.length = 0
    state.timelineView = {}
  })

  it('旧书响应后到被丢弃，新书数据不被覆盖', async () => {
    const w = useWorld()
    const loadA = w.load('bookA')
    const loadB = w.load('bookB')
    // B 先回：新书数据落地
    releaseLocs(1, [{ id: 'b-loc', name: 'B书地点' }])
    await loadB
    expect(w.locations.value.map((l) => l.id)).toEqual(['b-loc'])
    // A 后回：过期响应必须整包丢弃
    releaseLocs(0, [{ id: 'a-loc', name: 'A书地点' }])
    await loadA
    expect(w.locations.value.map((l) => l.id)).toEqual(['b-loc'])
    expect(w.loadedBookId.value).toBe('bookB')
  })

  it('无并发时正常落地（守卫不误杀）', async () => {
    const w = useWorld()
    const p = w.load('bookC')
    releaseLocs([{ id: 'c-loc', name: 'C书地点' }])
    await p
    expect(w.locations.value.map((l) => l.id)).toEqual(['c-loc'])
  })

  it('同书并发：先发的旧响应后到，不得覆盖后发的新数据', async () => {
    const w = useWorld()
    const first = w.load('bookS')
    const second = w.load('bookS')
    releaseLocs(1, [{ id: 'fresh', name: '后发先到' }])
    await second
    expect(w.locations.value.map((l) => l.id)).toEqual(['fresh'])
    releaseLocs(0, [{ id: 'stale', name: '先发后到' }])
    await first
    expect(w.locations.value.map((l) => l.id)).toEqual(['fresh'])
    expect(w.loadedBookId.value).toBe('bookS')
  })

  it('首次加载在飞时作者拖动游标：旧服务端快照不得覆盖本地输入', async () => {
    state.timelineView = { cursor: 111 }
    const w = useWorld()
    const p = w.load('bookV')
    // 数据还没回来，作者已经把游标拖到别处
    w.setCurrentTime(500)
    releaseLocs([])
    await p
    expect(w.currentTime.value).toBe(500)
  })

  it('首次加载无本地输入：照常恢复服务端游标（守卫不误杀）', async () => {
    state.timelineView = { cursor: 222 }
    const w = useWorld()
    const p = w.load('bookW')
    releaseLocs([])
    await p
    expect(w.currentTime.value).toBe(222)
  })

  it('写请求在飞时切书：旧书响应不写进新书的事件数组，也不进新书撤销栈', async () => {
    const w = useWorld()
    const history = useWorldHistory()
    const loadE1 = w.load('bookE1')
    releaseLocs([])
    await loadE1

    const created = {
      id: 'ev-old',
      book_id: 'bookE1',
      sequence_num: 1,
      event_type: 'move',
      time_start: 0,
      time_end: 0,
      location_id: null,
      participant_ids: [],
      faction_ids: [],
      payload: {},
      causes: [],
      chapter_ref: null,
      tags: [],
      title: '',
      note: '',
    }
    const writing = w.createEvent('bookE1', { event_type: 'move', time_start: 0 })
    // 写入返回前，作者切到了另一本书
    const loadE2 = w.load('bookE2')
    releaseLocs([])
    await loadE2

    state.createPending[0](created)
    await expect(writing).rejects.toThrow(/过期写入响应/)
    expect(w.events.value.map((e) => e.id)).not.toContain('ev-old')
    expect(w.loadedBookId.value).toBe('bookE2')
    expect(history.canUndo.value).toBe(false)
  })
})
