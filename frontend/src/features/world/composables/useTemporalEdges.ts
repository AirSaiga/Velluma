/**
 * 先后约束编排（docs/next-phase/18-temporal-constraints-input.md M1 §6.2）：
 * 世界页「排先后」弹窗的容器侧状态机（presentation 只吃 props / 抛 emits，API 全在这里）。
 *
 * - 书级隔离：每个请求带发起时的 bookId；await 后书已变 → 丢弃，不落进新书（与 useWorld 同款守卫）；
 * - 晚到响应：单调纪元，只有最新一轮 load 可以提交列表；切书 reset 作废在飞请求；
 * - 失败不静默：加载失败清掉旧列表并置 error；创建失败的 409（会与已有记录形成矛盾）由调用方按
 *   isCycleConflict 分流显示中文原因——这里不自动修复、不删旧边、不改日期。
 */
import { ref } from 'vue'
import {
  worldApi,
  type WorldEventEdge,
  type WorldEventEdgeCreate,
  type WorldEventEdgeCreateResult,
} from '../../../services/api/domain/world.api'
import type { TemporalEdgeLoadStatus } from '../engine/temporalEdges'
import { isCycleConflict } from '../engine/temporalEdges'
import { formatGenerationError } from '../../../shared/utils/errorText'

export type { TemporalEdgeLoadStatus }

export function useTemporalEdges(getBookId: () => string) {
  const edges = ref<WorldEventEdge[]>([])
  const status = ref<TemporalEdgeLoadStatus>('idle')
  const loadErrorMessage = ref('')
  const saving = ref(false)
  const saveErrorMessage = ref('')
  /** 最近一次保存失败是否为「会与已有记录形成矛盾」（后端 409） */
  const saveConflict = ref(false)
  const removingId = ref<string | null>(null)
  const removeErrorMessage = ref('')
  /** 单调纪元：只有最新一轮 load 可以提交列表 */
  let epoch = 0

  async function load(): Promise<void> {
    const requestBookId = getBookId()
    if (!requestBookId) return
    const requestEpoch = ++epoch
    status.value = 'loading'
    loadErrorMessage.value = ''
    try {
      const data = await worldApi.listEventEdges(requestBookId)
      if (requestEpoch !== epoch || getBookId() !== requestBookId) return
      edges.value = data
      status.value = 'done'
    } catch (e) {
      if (requestEpoch !== epoch || getBookId() !== requestBookId) return
      edges.value = []
      loadErrorMessage.value = e instanceof Error && e.message ? formatGenerationError(e.message) : '未知错误'
      status.value = 'error'
    }
  }

  /** 创建；切书后的晚到响应返回 null（约束已落在发起时的那本书，本地不再更新） */
  async function create(input: WorldEventEdgeCreate): Promise<WorldEventEdgeCreateResult | null> {
    const requestBookId = getBookId()
    if (!requestBookId) return null
    saving.value = true
    saveErrorMessage.value = ''
    saveConflict.value = false
    try {
      const result = await worldApi.createEventEdge(requestBookId, input)
      if (getBookId() !== requestBookId) return null
      if (!edges.value.some((edge) => edge.id === result.id)) edges.value = [...edges.value, result]
      return result
    } catch (e) {
      if (getBookId() !== requestBookId) return null
      saveConflict.value = isCycleConflict(e)
      saveErrorMessage.value = e instanceof Error && e.message ? formatGenerationError(e.message) : '未知错误'
      throw e
    } finally {
      saving.value = false
    }
  }

  /** 移除；切书后的晚到响应返回 false（不提示、不改本地） */
  async function remove(edgeId: string): Promise<boolean> {
    const requestBookId = getBookId()
    if (!requestBookId) return false
    removingId.value = edgeId
    removeErrorMessage.value = ''
    try {
      await worldApi.deleteEventEdge(requestBookId, edgeId)
      if (getBookId() !== requestBookId) return false
      edges.value = edges.value.filter((edge) => edge.id !== edgeId)
      return true
    } catch (e) {
      if (getBookId() !== requestBookId) return false
      removeErrorMessage.value = e instanceof Error && e.message ? formatGenerationError(e.message) : '未知错误'
      throw e
    } finally {
      removingId.value = null
    }
  }

  /** 切书 / 关闭：作废在飞请求并清空现场 */
  function reset(): void {
    epoch++
    edges.value = []
    status.value = 'idle'
    loadErrorMessage.value = ''
    saving.value = false
    saveErrorMessage.value = ''
    saveConflict.value = false
    removingId.value = null
    removeErrorMessage.value = ''
  }

  return {
    edges,
    status,
    loadErrorMessage,
    saving,
    saveErrorMessage,
    saveConflict,
    removingId,
    removeErrorMessage,
    load,
    create,
    remove,
    reset,
  }
}
