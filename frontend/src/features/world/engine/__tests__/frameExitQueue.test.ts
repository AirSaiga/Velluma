import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FrameExitQueue } from '../frameExitQueue'

describe('地图帧差分延迟删除队列', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('到点只删除一次', () => {
    const queue = new FrameExitQueue(180)
    const remove = vi.fn()
    expect(queue.schedule('event:e1', remove)).toBe(true)
    vi.advanceTimersByTime(179)
    expect(remove).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(remove).toHaveBeenCalledTimes(1)
    expect(queue.size).toBe(0)
  })

  it('同一对象重复退场幂等', () => {
    const queue = new FrameExitQueue()
    const remove = vi.fn()
    expect(queue.schedule('entity:c1', remove)).toBe(true)
    expect(queue.schedule('entity:c1', remove)).toBe(false)
    vi.runAllTimers()
    expect(remove).toHaveBeenCalledTimes(1)
  })

  it('快速回拖重新出现时取消旧删除', () => {
    const queue = new FrameExitQueue()
    const remove = vi.fn()
    queue.schedule('entity:c1', remove)
    expect(queue.cancel('entity:c1')).toBe(true)
    vi.runAllTimers()
    expect(remove).not.toHaveBeenCalled()
    expect(queue.cancel('entity:c1')).toBe(false)
  })

  it('全量重建或卸载时清空全部待删项', () => {
    const queue = new FrameExitQueue()
    const remove = vi.fn()
    queue.schedule('event:e1', remove)
    queue.schedule('entity:c1', remove)
    queue.clear()
    vi.runAllTimers()
    expect(remove).not.toHaveBeenCalled()
    expect(queue.size).toBe(0)
  })
})
