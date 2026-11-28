import { ref } from 'vue'

/**
 * undo/redo 命令栈（照搬世界绘卷 history.ts，纯 TS + Vue ref 暴露状态）。
 *
 * 设计要点：
 * - 栈是模块级单例（past/future 数组），不放进 ref 避免响应式重建；只把
 *   canUndo/canRedo/lastDesc 作为 ref 暴露给 UI
 * - pushCommand 清空 future（分支后旧 redo 失效）
 * - undo/redo 执行命令不 push 新命令；先 peek，异步成功后才移动栈
 * - undo/redo 共用 busy 锁防重入，失败时命令原位保留
 * - 上限 50 步，超出 shift 最旧
 *
 * 逆命令由调用方（useWorld 的写动作）闭包提供，含快照数据。
 * 注意：Velluma 后端 id 用 generate_uuid（不可重现），redo 重建会生成新 id——
 * M1 接受（单机设定，引用断裂罕见）；后续可让后端 create 支持传 id 保证引用不断。
 */

export interface Command {
  description: string
  undo: () => Promise<void>
  redo: () => Promise<void>
}

const MAX = 50
const past: Command[] = []
const future: Command[] = []

const canUndo = ref(false)
const canRedo = ref(false)
const lastDesc = ref('')
/** 下一条可重做命令的描述（future 栈顶）——重做提示必须用它的文案，而不是 past 栈顶 */
const nextRedoDesc = ref('')
const busy = ref(false)

function syncState() {
  canUndo.value = past.length > 0
  canRedo.value = future.length > 0
  lastDesc.value = past.length > 0 ? past[past.length - 1].description : ''
  nextRedoDesc.value = future.length > 0 ? future[future.length - 1].description : ''
}

export function pushCommand(cmd: Command) {
  past.push(cmd)
  if (past.length > MAX) past.shift()
  future.length = 0
  syncState()
}

/**
 * 撤销栈顶命令。返回是否真正移动了命令（busy / 空栈 / 执行期间切书 = false）；
 * 逆命令抛错时原样抛出且命令留在原栈——调用方据此提示「没撤销成功，可再试」。
 */
export async function undo(): Promise<boolean> {
  if (busy.value) return false
  const cmd = past[past.length - 1]
  if (!cmd) return false
  busy.value = true
  try {
    await cmd.undo()
    // await 期间可能切书 clearHistory；只允许移动仍在栈顶的原命令。
    if (past[past.length - 1] !== cmd) return false
    past.pop()
    future.push(cmd)
    return true
  } finally {
    // 失败不 pop：命令仍在原栈；busy 与派生状态无论成败都恢复一致。
    busy.value = false
    syncState()
  }
}

export async function redo(): Promise<boolean> {
  if (busy.value) return false
  const cmd = future[future.length - 1]
  if (!cmd) return false
  busy.value = true
  try {
    await cmd.redo()
    if (future[future.length - 1] !== cmd) return false
    future.pop()
    past.push(cmd)
    return true
  } finally {
    busy.value = false
    syncState()
  }
}

export function clearHistory() {
  past.length = 0
  future.length = 0
  syncState()
}

export function useWorldHistory() {
  return { canUndo, canRedo, lastDesc, nextRedoDesc, busy, pushCommand, undo, redo, clearHistory }
}

function isInInput(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null
  if (!el) return false
  const tag = el.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable
}

/**
 * Ctrl+Z = undo，Ctrl+Y / Ctrl+Shift+Z = redo。
 * 焦点在 input/textarea/select/contentEditable 内放行（让浏览器原生文本 undo/redo）。
 * 返回卸载函数。
 */
export function useUndoShortcut(onUndo: () => void, onRedo: () => void) {
  function handler(e: KeyboardEvent) {
    const mod = e.ctrlKey || e.metaKey
    if (!mod) return
    if (e.key === 'z' && !e.shiftKey) {
      if (isInInput(e.target)) return
      e.preventDefault()
      onUndo()
    } else if ((e.key === 'z' && e.shiftKey) || e.key === 'y') {
      // redo 与 undo 对齐：输入框内放行浏览器原生文本 redo
      if (isInInput(e.target)) return
      e.preventDefault()
      onRedo()
    }
  }
  window.addEventListener('keydown', handler)
  return () => window.removeEventListener('keydown', handler)
}
