/**
 * 世界页撤销栈对拍（2026-11-24 垂直切片复核补齐）：
 * - 逆命令失败不丢命令，busy 复位，可再次撤销/重做；
 * - 在飞期间再次撤销/重做直接让位（返回 false），不并发弹出两条；
 * - 执行期间切书清栈，命令不再被塞进新书的重做栈；
 * - 重做文案取 future 栈顶（nextRedoDesc），而不是 past 栈顶。
 * 栈是模块级单例：每个用例 resetModules 后重新 import，避免跨用例泄漏。
 */
import { describe, expect, it, vi } from 'vitest'
import type * as HistoryModule from '../useWorldHistory'

type History = typeof HistoryModule

async function fresh(): Promise<History> {
  vi.resetModules()
  return (await import('../useWorldHistory')) as History
}

function deferred(): { promise: Promise<void>; resolve: () => void } {
  let resolve!: () => void
  const promise = new Promise<void>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

describe('useWorldHistory：失败不丢命令', () => {
  it('撤销失败：命令留在原栈、busy 复位、仍可再次撤销', async () => {
    const h = await fresh()
    let attempts = 0
    h.pushCommand({
      description: '记录移动',
      undo: async () => {
        attempts += 1
        if (attempts === 1) throw new Error('网络断了')
      },
      redo: async () => {},
    })
    const state = h.useWorldHistory()
    await expect(h.undo()).rejects.toThrow('网络断了')
    expect(state.canUndo.value).toBe(true)
    expect(state.canRedo.value).toBe(false)
    expect(state.busy.value).toBe(false)
    expect(state.lastDesc.value).toBe('记录移动')

    await expect(h.undo()).resolves.toBe(true)
    expect(state.canUndo.value).toBe(false)
    expect(state.canRedo.value).toBe(true)
    expect(state.nextRedoDesc.value).toBe('记录移动')
  })

  it('重做失败：命令留在重做栈，仍可再次重做', async () => {
    const h = await fresh()
    let attempts = 0
    h.pushCommand({
      description: '建立地点',
      undo: async () => {},
      redo: async () => {
        attempts += 1
        if (attempts === 1) throw new Error('基线冲突')
      },
    })
    const state = h.useWorldHistory()
    await expect(h.undo()).resolves.toBe(true)
    await expect(h.redo()).rejects.toThrow('基线冲突')
    expect(state.canRedo.value).toBe(true)
    expect(state.canUndo.value).toBe(false)
    expect(state.busy.value).toBe(false)
    expect(state.nextRedoDesc.value).toBe('建立地点')

    await expect(h.redo()).resolves.toBe(true)
    expect(state.canRedo.value).toBe(false)
    expect(state.lastDesc.value).toBe('建立地点')
  })
})

describe('useWorldHistory：并发与切书', () => {
  it('撤销在飞时再次撤销/重做直接让位，不并发弹出两条命令', async () => {
    const h = await fresh()
    const state = h.useWorldHistory()
    const gate = deferred()
    h.pushCommand({ description: '第一步', undo: async () => {}, redo: async () => {} })
    h.pushCommand({ description: '第二步', undo: () => gate.promise, redo: async () => {} })

    const inFlight = h.undo()
    expect(state.busy.value).toBe(true)
    await expect(h.undo()).resolves.toBe(false)
    await expect(h.redo()).resolves.toBe(false)

    gate.resolve()
    await expect(inFlight).resolves.toBe(true)
    expect(state.busy.value).toBe(false)
    expect(state.lastDesc.value).toBe('第一步')
    expect(state.nextRedoDesc.value).toBe('第二步')
  })

  it('撤销在飞时切书清栈：命令不再被塞进新书的重做栈', async () => {
    const h = await fresh()
    const state = h.useWorldHistory()
    const gate = deferred()
    h.pushCommand({
      description: '旧书的一步',
      undo: async () => {
        await gate.promise
        h.clearHistory()
      },
      redo: async () => {},
    })
    const pending = h.undo()
    gate.resolve()
    await expect(pending).resolves.toBe(false)
    expect(state.canUndo.value).toBe(false)
    expect(state.canRedo.value).toBe(false)
    expect(state.nextRedoDesc.value).toBe('')
    expect(state.busy.value).toBe(false)
  })

  it('空栈时撤销/重做返回 false 且不报错', async () => {
    const h = await fresh()
    await expect(h.undo()).resolves.toBe(false)
    await expect(h.redo()).resolves.toBe(false)
    const state = h.useWorldHistory()
    expect(state.lastDesc.value).toBe('')
    expect(state.nextRedoDesc.value).toBe('')
  })
})
