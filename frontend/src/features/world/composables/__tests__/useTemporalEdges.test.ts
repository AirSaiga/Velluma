/**
 * 对拍口径：useTemporalEdges 状态机（docs/next-phase/18-temporal-constraints-input.md M1 §6.2 / §7「前端」）。
 * - 加载：在飞 loading，回来才 done；失败清掉旧列表并置 error（不拿旧列表冒充本次）；
 * - 晚到响应按书丢弃：切书并 reset 后回来的响应不落地；同书两轮先发后到的旧响应不覆盖；
 * - 创建：成功追加并返回；409 标记为「会与已有记录形成矛盾」且保留后端中文；切书后的晚到响应返回 null；
 * - 移除：成功从列表移除；失败抛出且列表不动；切书后返回 false；reset 作废在飞请求。
 * worldApi 整体 mock（真实模块会经 transport 拉起 window，node 环境不需要）。
 */
import { describe, expect, it, vi } from 'vitest'
import type { WorldEventEdge } from '../../../../services/api/domain/world.api'

const state = vi.hoisted(() => ({
  listPending: [] as Array<{ bookId: string; resolve: (v: unknown) => void; reject: (e: unknown) => void }>,
  createPending: [] as Array<{ bookId: string; resolve: (v: unknown) => void; reject: (e: unknown) => void }>,
  deletePending: [] as Array<{ bookId: string; edgeId: string; resolve: (v: unknown) => void; reject: (e: unknown) => void }>,
  calls: [] as string[],
}))

vi.mock('../../../../services/api/domain/world.api', () => ({
  worldApi: {
    listEventEdges: (bookId: string) =>
      new Promise((resolve, reject) => {
        state.calls.push(`list:${bookId}`)
        state.listPending.push({ bookId, resolve, reject })
      }),
    createEventEdge: (bookId: string) =>
      new Promise((resolve, reject) => {
        state.calls.push(`create:${bookId}`)
        state.createPending.push({ bookId, resolve, reject })
      }),
    deleteEventEdge: (bookId: string, edgeId: string) =>
      new Promise((resolve, reject) => {
        state.calls.push(`delete:${bookId}:${edgeId}`)
        state.deletePending.push({ bookId, edgeId, resolve, reject })
      }),
  },
}))

import { useTemporalEdges } from '../useTemporalEdges'

function edgeOf(id: string): WorldEventEdge {
  return { id, book_id: 'bookA', subject_event_id: 's', object_event_id: 'o', kind: 'before', created_at: '' }
}

function resetState() {
  state.listPending.length = 0
  state.createPending.length = 0
  state.deletePending.length = 0
  state.calls.length = 0
}

describe('useTemporalEdges 状态机', () => {
  it('初始 idle；空书 id 不发请求', async () => {
    resetState()
    const te = useTemporalEdges(() => '')
    expect(te.status.value).toBe('idle')
    await te.load()
    await expect(te.create({ subject_event_id: 'a', object_event_id: 'b', kind: 'before' })).resolves.toBeNull()
    expect(await te.remove('e1')).toBe(false)
    expect(state.calls).toEqual([])
  })

  it('加载：在飞 loading，回来才 done 并落列表', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const running = te.load()
    expect(te.status.value).toBe('loading')
    expect(te.edges.value).toEqual([])
    state.listPending[0].resolve([edgeOf('e1')])
    await running
    expect(te.status.value).toBe('done')
    expect(te.edges.value.map((e) => e.id)).toEqual(['e1'])
    expect(te.loadErrorMessage.value).toBe('')
  })

  it('加载失败：置 error、清掉上一次的列表', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const first = te.load()
    state.listPending[0].resolve([edgeOf('e1')])
    await first
    const second = te.load()
    state.listPending[1].reject(new Error('Failed to fetch'))
    await second
    expect(te.status.value).toBe('error')
    expect(te.edges.value).toEqual([])
    expect(te.loadErrorMessage.value).toBe('无法连接后端服务，请确认后端已启动且网络正常')
  })

  it('请求在飞时切书并 reset：旧书响应晚到被丢弃', async () => {
    resetState()
    let current = 'bookA'
    const te = useTemporalEdges(() => current)
    const running = te.load()
    current = 'bookB'
    te.reset()
    state.listPending[0].resolve([edgeOf('e1')])
    await running
    expect(te.status.value).toBe('idle')
    expect(te.edges.value).toEqual([])
  })

  it('同书两轮：先发后到的旧响应不覆盖新一轮列表', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const first = te.load()
    const second = te.load()
    state.listPending[1].resolve([edgeOf('fresh')])
    await second
    state.listPending[0].resolve([edgeOf('stale')])
    await first
    expect(te.edges.value.map((e) => e.id)).toEqual(['fresh'])
  })

  it('创建成功：在飞 saving，回来追加并返回结果', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const creating = te.create({ subject_event_id: 'a', object_event_id: 'b', kind: 'after' })
    expect(te.saving.value).toBe(true)
    state.createPending[0].resolve({ ...edgeOf('e9'), kind: 'before', deduplicated: false })
    const result = await creating
    expect(result?.id).toBe('e9')
    expect(te.saving.value).toBe(false)
    expect(te.saveErrorMessage.value).toBe('')
    expect(te.edges.value.map((e) => e.id)).toEqual(['e9'])
  })

  it('创建 409：标记成环冲突并保留后端中文，列表不动', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const creating = te.create({ subject_event_id: 'a', object_event_id: 'b', kind: 'before' })
    state.createPending[0].reject(Object.assign(new Error('这条先后要求会与已有记录形成矛盾'), { status: 409, code: 'temporal_cycle' }))
    await expect(creating).rejects.toThrow(/形成矛盾/)
    expect(te.saveConflict.value).toBe(true)
    expect(te.saveErrorMessage.value).toBe('这条先后要求会与已有记录形成矛盾')
    expect(te.edges.value).toEqual([])
  })

  it('创建非 409 失败：不是成环冲突；下一次创建先清掉旧错误', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const bad = te.create({ subject_event_id: 'a', object_event_id: 'b', kind: 'before' })
    state.createPending[0].reject(Object.assign(new Error('排先后只能用同一本书里的事件'), { status: 400 }))
    await expect(bad).rejects.toThrow()
    expect(te.saveConflict.value).toBe(false)
    const again = te.create({ subject_event_id: 'a', object_event_id: 'c', kind: 'before' })
    expect(te.saveErrorMessage.value).toBe('')
    state.createPending[1].resolve({ ...edgeOf('e2'), deduplicated: true })
    await again
  })

  it('创建在飞时切书：返回 null，本地列表不动', async () => {
    resetState()
    let current = 'bookA'
    const te = useTemporalEdges(() => current)
    const creating = te.create({ subject_event_id: 'a', object_event_id: 'b', kind: 'before' })
    current = 'bookB'
    state.createPending[0].resolve({ ...edgeOf('e1'), deduplicated: false })
    expect(await creating).toBeNull()
    expect(te.edges.value).toEqual([])
  })

  it('移除成功：从列表移除；失败抛出且列表不动；切书后返回 false', async () => {
    resetState()
    let current = 'bookA'
    const te = useTemporalEdges(() => current)
    te.edges.value = [edgeOf('e1'), edgeOf('e2')]

    const removing = te.remove('e1')
    expect(te.removingId.value).toBe('e1')
    state.deletePending[0].resolve({ deleted: true })
    expect(await removing).toBe(true)
    expect(te.edges.value.map((e) => e.id)).toEqual(['e2'])
    expect(te.removingId.value).toBeNull()

    const failing = te.remove('e2')
    state.deletePending[1].reject(new Error('先后约束不存在'))
    await expect(failing).rejects.toThrow('先后约束不存在')
    expect(te.removeErrorMessage.value).toBe('先后约束不存在')
    expect(te.edges.value.map((e) => e.id)).toEqual(['e2'])

    const late = te.remove('e2')
    current = 'bookB'
    state.deletePending[2].resolve({ deleted: true })
    expect(await late).toBe(false)
    expect(te.edges.value.map((e) => e.id)).toEqual(['e2'])
  })

  it('reset 作废在飞请求并清空全部现场', async () => {
    resetState()
    const te = useTemporalEdges(() => 'bookA')
    const running = te.load()
    te.saveErrorMessage.value = '旧错误'
    te.reset()
    state.listPending[0].reject(new Error('迟到的失败'))
    await running
    expect(te.status.value).toBe('idle')
    expect(te.edges.value).toEqual([])
    expect(te.loadErrorMessage.value).toBe('')
    expect(te.saveErrorMessage.value).toBe('')
    expect(te.saveConflict.value).toBe(false)
    expect(te.removingId.value).toBeNull()
  })
})
