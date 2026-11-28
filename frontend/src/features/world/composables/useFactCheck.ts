/**
 * 事实检查编排（可校验叙事事实层 MVP，docs/next-phase/17-verifiable-narrative-facts-mvp.md §7）。
 *
 * 低频、只读、按需：作者从世界页「更多 → 事实检查」触发才请求，平时零请求、
 * 不是常驻仪表盘。状态机 idle → loading → done | error。
 * - 失败不静默：出错时清掉旧报告并置 error（不拿上一次的「未发现冲突」冒充本次结论）；
 * - 晚到响应按书丢弃：请求在飞时切书或重开一轮，旧响应不落进新书（与 useWorld 同款守卫）；
 * - 不自动修复、不写任何资料：这里只有 GET。
 */
import { ref } from 'vue'
import { worldApi, type WorldFactCheckResult } from '../../../services/api/domain/world.api'
import { formatGenerationError } from '../../../shared/utils/errorText'

export type FactCheckStatus = 'idle' | 'loading' | 'error' | 'done'

export function useFactCheck(getBookId: () => string) {
  const status = ref<FactCheckStatus>('idle')
  const result = ref<WorldFactCheckResult | null>(null)
  const errorMessage = ref('')
  /** 单调纪元：只有最新一轮请求可以提交结果 */
  let epoch = 0

  async function run(): Promise<void> {
    const requestBookId = getBookId()
    if (!requestBookId) return
    const requestEpoch = ++epoch
    status.value = 'loading'
    errorMessage.value = ''
    try {
      const data = await worldApi.factCheck(requestBookId)
      if (requestEpoch !== epoch || getBookId() !== requestBookId) return
      result.value = data
      status.value = 'done'
    } catch (e) {
      if (requestEpoch !== epoch || getBookId() !== requestBookId) return
      result.value = null
      // 技术原文不直接上屏：网络异常等复用全局中文错误文案映射。
      errorMessage.value = e instanceof Error && e.message ? formatGenerationError(e.message) : '未知错误'
      status.value = 'error'
    }
  }

  /** 切书 / 关闭：作废在飞请求并清空现场 */
  function reset(): void {
    epoch++
    status.value = 'idle'
    result.value = null
    errorMessage.value = ''
  }

  return { status, result, errorMessage, run, reset }
}
