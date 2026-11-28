import { getCurrentInstance, onUnmounted, ref } from 'vue'
import type { ConfirmDialogOptions } from '../components/ConfirmDialog.vue'

interface DialogRequest {
  id: number
  options: ConfirmDialogOptions
  resolve: (value: boolean) => void
  /** 发起对话框的组件实例（按身份比较，不读其字段）：只清理自己的请求 */
  owner: unknown
}

const visible = ref(false)
const options = ref<ConfirmDialogOptions | null>(null)
const queue = ref<DialogRequest[]>([])
let nextId = 0
let currentRequest: DialogRequest | null = null

function processQueue() {
  if (visible.value || queue.value.length === 0) return
  currentRequest = queue.value.shift() || null
  if (currentRequest) {
    options.value = currentRequest.options
    visible.value = true
  }
}

/**
 * 组件卸载时只收回**它自己发起**的对话框请求。
 *
 * 2026-11-28 实机事故（故事画布第二轮验收）：此前卸载任意一个调用过 useConfirmDialog 的
 * 组件都会 cleanupAll——把别的组件正在显示的对话框一律按「取消」结清。作者从画布回到稿纸
 * 时，稿纸刚弹出的「旧草稿恢复」对话框被随后卸载的画布组件按取消收掉，草稿被静默丢弃。
 */
function cleanupOwned(owner: unknown) {
  const mine = (r: DialogRequest) => r.owner === owner
  for (let i = queue.value.length - 1; i >= 0; i--) {
    const req = queue.value[i]
    if (mine(req)) {
      queue.value.splice(i, 1)
      req.resolve(false)
    }
  }
  if (currentRequest && mine(currentRequest)) {
    currentRequest.resolve(false)
    currentRequest = null
    visible.value = false
    options.value = null
    setTimeout(processQueue, 50)
  }
}

/** 全量清空（仅应用级场景使用；普通组件卸载走 cleanupOwned） */
function cleanupAll() {
  while (queue.value.length > 0) {
    const req = queue.value.shift()
    if (req) req.resolve(false)
  }
  if (currentRequest) {
    currentRequest.resolve(false)
    currentRequest = null
  }
  visible.value = false
  options.value = null
}

export function useConfirmDialog() {
  const instance = getCurrentInstance()
  if (instance) {
    onUnmounted(() => cleanupOwned(instance))
  }

  const show = (opts: ConfirmDialogOptions): Promise<boolean> => {
    return new Promise((resolve) => {
      const id = nextId++
      queue.value.push({ id, options: opts, resolve, owner: instance })
      processQueue()
    })
  }

  const handleConfirm = () => {
    visible.value = false
    if (currentRequest) {
      currentRequest.resolve(true)
      currentRequest = null
    }
    options.value = null
    setTimeout(processQueue, 50)
  }

  const handleCancel = () => {
    visible.value = false
    if (currentRequest) {
      currentRequest.resolve(false)
      currentRequest = null
    }
    options.value = null
    setTimeout(processQueue, 50)
  }

  return {
    visible,
    options,
    show,
    handleConfirm,
    handleCancel
  }
}
