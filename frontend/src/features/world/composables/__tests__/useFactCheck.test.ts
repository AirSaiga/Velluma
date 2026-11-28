/**
 * 对拍口径：useFactCheck 状态机（可校验叙事事实层 MVP §7 的结果流程）。
 * - 加载：请求在飞时 status=loading，回来才落 done；
 * - 失败不静默：置 error、清掉旧报告（不拿上一次的「未发现冲突」冒充本次结论），文案取错误原文；
 * - 晚到响应按书丢弃：切书并 reset 后回来的响应不落地；同书新一轮在先发的旧响应之前完成时，旧响应不覆盖；
 * - 空书 id 不发请求；reset 作废在飞请求并清空现场。
 * worldApi 整体 mock（真实模块会经 transport 拉起 window，node 环境不需要）。
 */
import { describe, expect, it, vi } from 'vitest'
import type { WorldFactCheckResult } from '../../../../services/api/domain/world.api'

const state = vi.hoisted(() => ({
  /** factCheck 的待决解析器，按调用先后入队 */
  pending: [] as Array<{ resolve: (v: unknown) => void; reject: (e: unknown) => void }>,
  fail: null as Error | null,
  calls: [] as string[],
}))

vi.mock('../../../../services/api/domain/world.api', () => ({
  worldApi: {
    factCheck: (bookId: string) =>
      new Promise((resolve, reject) => {
        state.calls.push(bookId)
        if (state.fail) {
          reject(state.fail)
          return
        }
        state.pending.push({ resolve, reject })
      }),
  },
}))

import { useFactCheck } from '../useFactCheck'

function resultOf(bookId: string, checked: number): WorldFactCheckResult {
  return {
    book_id: bookId,
    checked,
    findings: [],
    unknown_count: 0,
    unknown_reasons: {},
    excluded: { superseded_events: 0, candidates: 0, edges_on_superseded: 0 },
    scope: { events: checked, entities: 0, locations: 0, relations: 0, edges: 0 },
    events: [],
  }
}

describe('useFactCheck 状态机', () => {
  it('初始 idle、无报告、无错误；空书 id 不发请求', async () => {
    state.pending.length = 0
    state.fail = null
    state.calls.length = 0
    const fc = useFactCheck(() => '')
    expect(fc.status.value).toBe('idle')
    expect(fc.result.value).toBeNull()
    expect(fc.errorMessage.value).toBe('')
    await fc.run()
    expect(state.calls).toEqual([])
    expect(fc.status.value).toBe('idle')
  })

  it('请求在飞时 loading，回来才 done 并落报告', async () => {
    state.pending.length = 0
    state.calls.length = 0
    let current = 'bookA'
    const fc = useFactCheck(() => current)
    const running = fc.run()
    expect(fc.status.value).toBe('loading')
    expect(fc.result.value).toBeNull()
    expect(state.calls).toEqual(['bookA'])
    state.pending[0].resolve(resultOf('bookA', 7))
    await running
    expect(fc.status.value).toBe('done')
    expect(fc.result.value?.checked).toBe(7)
    expect(fc.errorMessage.value).toBe('')
  })

  it('失败：置 error、清掉上一次的报告，不拿旧的「无冲突」冒充本次', async () => {
    state.pending.length = 0
    state.calls.length = 0
    const fc = useFactCheck(() => 'bookA')
    const ok = fc.run()
    state.pending[0].resolve(resultOf('bookA', 3))
    await ok
    expect(fc.status.value).toBe('done')

    state.fail = new Error('Failed to fetch')
    const failed = fc.run()
    await failed
    state.fail = null
    expect(fc.status.value).toBe('error')
    expect(fc.result.value).toBeNull()
    expect(fc.errorMessage.value).toBe('无法连接后端服务，请确认后端已启动且网络正常')
  })

  it('非 Error 的失败对象：文案兜底「未知错误」', async () => {
    state.pending.length = 0
    state.fail = 'boom' as unknown as Error
    const fc = useFactCheck(() => 'bookA')
    await fc.run()
    state.fail = null
    expect(fc.status.value).toBe('error')
    expect(fc.errorMessage.value).toBe('未知错误')
  })

  it('请求在飞时切书：旧书响应晚到被丢弃，不落进新书', async () => {
    state.pending.length = 0
    state.calls.length = 0
    let current = 'bookA'
    const fc = useFactCheck(() => current)
    const running = fc.run()
    current = 'bookB'
    fc.reset() // WorldView.resetBookScopedUi：切书先清现场
    state.pending[0].resolve(resultOf('bookA', 9))
    await running
    expect(fc.status.value).toBe('idle')
    expect(fc.result.value).toBeNull()
  })

  it('同书连点两轮：先发后到的旧响应不覆盖新一轮结果', async () => {
    state.pending.length = 0
    state.calls.length = 0
    const fc = useFactCheck(() => 'bookA')
    const first = fc.run()
    const second = fc.run()
    state.pending[1].resolve(resultOf('bookA', 2))
    await second
    state.pending[0].resolve(resultOf('bookA', 1))
    await first
    expect(fc.status.value).toBe('done')
    expect(fc.result.value?.checked).toBe(2)
  })

  it('reset 作废在飞请求并清空现场', async () => {
    state.pending.length = 0
    const fc = useFactCheck(() => 'bookA')
    const running = fc.run()
    fc.reset()
    state.pending[0].reject(new Error('迟到的失败'))
    await running
    expect(fc.status.value).toBe('idle')
    expect(fc.result.value).toBeNull()
    expect(fc.errorMessage.value).toBe('')
  })
})
