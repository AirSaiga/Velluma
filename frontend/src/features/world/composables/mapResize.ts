/**
 * mapResize 协调器（M4 macOS 世界页 §2.1）：Leaflet 容器 CSS 尺寸变化协调。
 *
 * 背景：世界页地图容器宽度随 Source List 折叠（196↔68）、窗口缩放、DPR 变化而变，
 * Leaflet 不会自动感知 CSS 尺寸——必须 map.invalidateSize() 才能重算画布与像素对齐；
 * 手绘笔迹 canvas 也要同步重绘。抽屉是 overlay 不改容器宽度，不在此路径上。
 *
 * 契约：
 * - ResizeObserver 监听容器；多次/连续 resize 回调经 rAF 合并——同一帧内多次通知
 *   只触发一次 onResize；
 * - destroy()：disconnect + cancelAnimationFrame + 移除 window 回退监听，此后任何
 *   残留通知不再回调（防卸载后 invalidate 死地图）；
 * - 环境无 ResizeObserver 时回退 window resize；
 * - 只报告尺寸事实，绝不 fitBounds / 重建地图 / 改用户中心与 zoom（调用方职责边界）。
 *
 * 依赖全部可注入（测试在 node 环境无 DOM 也能跑对拍）。
 */

/** 最小结构类型（避免测试环境无 DOM 类型时炸 import） */
export interface MapResizeWindowLike {
  addEventListener(type: 'resize', cb: () => void): void
  removeEventListener(type: 'resize', cb: () => void): void
}

export interface MapResizeDeps {
  /** ResizeObserver 构造器；缺省取全局，环境无则回退 window resize */
  ResizeObserverCtor?: (new (cb: () => void) => ResizeObserverLike) | null
  /** rAF 句柄泵；缺省取全局 requestAnimationFrame */
  raf?: (cb: () => void) => number
  cancelRaf?: (id: number) => void
  /** window 替身；缺省取全局 */
  win?: MapResizeWindowLike
}

/** 测试可注入的最小 observer 形状（observe 只收目标，通知由测试侧驱动） */
export interface ResizeObserverLike {
  observe(t: unknown): void
  disconnect(): void
}

export interface MapResizeHandle {
  /** 手动触发一次合并重算（如初次挂载后） */
  schedule(): void
  /** 卸载清理：disconnect + cancelAnimationFrame + 摘 window 监听 */
  destroy(): void
}

export function createMapResize(target: Element, onResize: () => void, deps: MapResizeDeps = {}): MapResizeHandle {
  const roCtor =
    deps.ResizeObserverCtor !== undefined
      ? deps.ResizeObserverCtor
      : typeof ResizeObserver !== 'undefined'
        ? ResizeObserver
        : null
  const raf =
    deps.raf ??
    ((cb: () => void) =>
      typeof requestAnimationFrame === 'function' ? requestAnimationFrame(cb) : setTimeout(cb, 0) as unknown as number)
  const cancelRaf =
    deps.cancelRaf ??
    ((id: number) => {
      if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(id)
      else clearTimeout(id as unknown as ReturnType<typeof setTimeout>)
    })
  const win: MapResizeWindowLike | undefined = deps.win ?? (typeof window !== 'undefined' ? window : undefined)

  let rafId: number | null = null
  let observer: ResizeObserverLike | null = null
  let destroyed = false

  /** rAF 合并：一帧内多次通知只跑一次 onResize */
  function schedule() {
    if (destroyed || rafId !== null) return
    rafId = raf(() => {
      rafId = null
      if (destroyed) return
      onResize()
    })
  }

  if (roCtor) {
    observer = new roCtor(schedule)
    observer.observe(target)
  } else if (win) {
    // 回退：无 ResizeObserver 的环境退到窗口尺寸事件（粒度粗于逐元素，聊胜于无）
    win.addEventListener('resize', schedule)
  }

  return {
    schedule,
    destroy() {
      if (destroyed) return
      destroyed = true
      if (rafId !== null) {
        cancelRaf(rafId)
        rafId = null
      }
      observer?.disconnect()
      observer = null
      if (!roCtor && win) win.removeEventListener('resize', schedule)
    },
  }
}
