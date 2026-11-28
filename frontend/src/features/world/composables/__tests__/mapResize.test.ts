/**
 * mapResize 协调器对拍（M4 macOS 世界页 §2.1 验证要求）：
 * - 多次 resize 通知一帧只回调一次（rAF 合并）；
 * - destroy() 后不再回调（disconnect + cancelAnimationFrame）；
 * - 无 ResizeObserver 时回退 window resize，destroy 摘监听。
 *
 * 纯注入依赖（node 环境无 DOM/RAF），手动驱动帧泵。
 */
import { describe, it, expect, vi } from 'vitest'
import { createMapResize, type ResizeObserverLike } from '../mapResize'

/** 手动帧泵：收集回调，flush() 逐个执行 */
function makeFramePump() {
  const pending: Array<() => void> = []
  return {
    raf: (cb: () => void) => {
      pending.push(cb)
      return pending.length // 句柄：递增 id（cancel 按 id 摘除）
    },
    cancelRaf: (id: number) => {
      pending.splice(id - 1, 1)
    },
    flush() {
      const list = [...pending]
      pending.length = 0
      for (const cb of list) cb()
    },
    get size() {
      return pending.length
    },
  }
}

/** 可手动触发的假 ResizeObserver（实现注入所需的 observe/disconnect 形状） */
class FakeRO {
  static instances: FakeRO[] = []
  static observed: unknown[] = []
  static disconnected: FakeRO[] = []
  private cb: () => void
  constructor(cb: () => void) {
    this.cb = cb
    FakeRO.instances.push(this)
  }
  observe(t: unknown) {
    FakeRO.observed.push(t)
  }
  disconnect() {
    FakeRO.disconnected.push(this)
  }
  /** 测试侧模拟浏览器通知 */
  notify() {
    this.cb()
  }
}

function resetFake() {
  FakeRO.instances = []
  FakeRO.observed = []
  FakeRO.disconnected = []
}

function fakeCtor(): new (cb: () => void) => ResizeObserverLike {
  return FakeRO as unknown as new (cb: () => void) => ResizeObserverLike
}

const el = () => ({ tag: 'container' }) as unknown as Element

describe('mapResize 协调器', () => {
  it('同帧多次通知只回调一次（rAF 合并）', () => {
    resetFake()
    const pump = makeFramePump()
    const onResize = vi.fn()
    createMapResize(el(), onResize, { ResizeObserverCtor: fakeCtor(), raf: pump.raf, cancelRaf: pump.cancelRaf })
    const ro = FakeRO.instances[0]
    ro.notify()
    ro.notify()
    ro.notify()
    expect(onResize).not.toHaveBeenCalled()
    expect(pump.size).toBe(1)
    pump.flush()
    expect(onResize).toHaveBeenCalledTimes(1)
    // 下一帧再通知照常工作
    ro.notify()
    pump.flush()
    expect(onResize).toHaveBeenCalledTimes(2)
  })

  it('观察目标 = 传入容器元素', () => {
    resetFake()
    const pump = makeFramePump()
    const target = el()
    createMapResize(target, () => {}, { ResizeObserverCtor: fakeCtor(), raf: pump.raf, cancelRaf: pump.cancelRaf })
    expect(FakeRO.observed).toEqual([target])
  })

  it('destroy：disconnect + 取消在飞帧，此后通知零回调', () => {
    resetFake()
    const pump = makeFramePump()
    const onResize = vi.fn()
    const h = createMapResize(el(), onResize, { ResizeObserverCtor: fakeCtor(), raf: pump.raf, cancelRaf: pump.cancelRaf })
    const ro = FakeRO.instances[0]
    ro.notify() // 帧在飞
    expect(pump.size).toBe(1)
    h.destroy()
    expect(FakeRO.disconnected).toEqual([ro])
    expect(pump.size).toBe(0) // cancelAnimationFrame 已摘
    pump.flush()
    ro.notify() // 卸载后残留通知
    pump.flush()
    expect(onResize).not.toHaveBeenCalled()
    // destroy 幂等
    h.destroy()
    expect(FakeRO.disconnected).toHaveLength(1)
  })

  it('无 ResizeObserver：回退 window resize，destroy 摘监听', () => {
    const pump = makeFramePump()
    const listeners: Array<() => void> = []
    const win = {
      addEventListener: (_t: 'resize', cb: () => void) => listeners.push(cb),
      removeEventListener: (_t: 'resize', cb: () => void) => {
        const i = listeners.indexOf(cb)
        if (i >= 0) listeners.splice(i, 1)
      },
    }
    const onResize = vi.fn()
    const h = createMapResize(el(), onResize, {
      ResizeObserverCtor: null,
      raf: pump.raf,
      cancelRaf: pump.cancelRaf,
      win,
    })
    expect(listeners).toHaveLength(1)
    listeners[0]()
    listeners[0]()
    pump.flush()
    expect(onResize).toHaveBeenCalledTimes(1)
    h.destroy()
    expect(listeners).toHaveLength(0)
    // 摘除后再派发不再回调
    pump.flush()
    expect(onResize).toHaveBeenCalledTimes(1)
  })
})
