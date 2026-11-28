export type FrameExitKey = string

/**
 * 地图帧差分的延迟删除队列。
 * 同一对象重新出现时 cancel 旧删除；重复 schedule 幂等；clear 用于全量重建/卸载。
 */
export class FrameExitQueue {
  private timers = new Map<FrameExitKey, ReturnType<typeof setTimeout>>()

  constructor(private readonly delayMs = 180) {}

  has(key: FrameExitKey): boolean {
    return this.timers.has(key)
  }

  schedule(key: FrameExitKey, remove: () => void): boolean {
    if (this.timers.has(key)) return false
    const timer = setTimeout(() => {
      this.timers.delete(key)
      remove()
    }, this.delayMs)
    this.timers.set(key, timer)
    return true
  }

  cancel(key: FrameExitKey): boolean {
    const timer = this.timers.get(key)
    if (timer === undefined) return false
    clearTimeout(timer)
    this.timers.delete(key)
    return true
  }

  clear(): void {
    for (const timer of this.timers.values()) clearTimeout(timer)
    this.timers.clear()
  }

  get size(): number {
    return this.timers.size
  }
}
