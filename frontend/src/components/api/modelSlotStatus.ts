/**
 * 模型与 API：槽位状态的纯函数推导（无 IO；测试对拍面）。
 *
 * 契约（模型与 API 第二轮，用户反馈「不好用」后的任务结构重做）：
 * - 双卡总览永远说真话：「有模型名」≠「已测试可用」。状态拆成三层——
 *   配置（未配置 / 跟随写作模型 / 已配置）、Key（已保存掩码 / 未保存 / 将替换）、
 *   测试（未测试 / 测试通过 / 测试失败 / 已变更待重测）；
 * - 测试结论绑定「被测时的草稿版本」：任一字段变化后旧结论只能显示为「已变更待重测」，
 *   不能继续冒充当前配置的结论；未保存修改单独一枚「有未保存修改」；
 * - 上屏只用作者语言；技术原文（异常类名/错误码）经 formatGenerationError 归类并点名模型。
 */
import type { GenerationLane } from '../../shared/utils/errorText'
import { describeErrorText } from '../../shared/utils/errorText'
import type { ProfileForm } from './ModelSlotPane.vue'

export type ProfileRole = 'reasoning' | 'creative'

export const ROLE_LABELS: Record<ProfileRole, string> = { reasoning: '分析模型', creative: '写作模型' }
export const ROLE_LANES: Record<ProfileRole, GenerationLane> = { reasoning: 'analysis', creative: 'creative' }
export const ROLE_ORDER: ProfileRole[] = ['creative', 'reasoning']

/** 一次连接测试里属于某个槽位的结论（与 model_info 的 *_success / *_error / *_model 对齐） */
export interface SlotTestRecord {
  success: boolean
  error?: string | null
  model?: string | null
  timeMs?: number | null
  /** 被测时的草稿版本（roleRevision）；与当前版本不同 → 已变更待重测 */
  revision: string
  testedAt: number
}

export type SlotConfigState = 'unconfigured' | 'follow' | 'configured'
export type SlotTestState = 'none' | 'untested' | 'passed' | 'failed' | 'stale'

export interface SlotStatusInput {
  role: ProfileRole
  form: ProfileForm
  meta: { has_api_key: boolean; api_key_masked: string }
  dirty: boolean
  /** 另一槽是否已配置（分析模型留空 = 跟随写作模型，只有写作模型可用时才成立） */
  siblingConfigured: boolean
  vendorLabel: string
  test: SlotTestRecord | null
}

export interface SlotStatus {
  role: ProfileRole
  label: string
  modelName: string
  vendorLabel: string
  configState: SlotConfigState
  configLabel: string
  keyLabel: string
  keyReady: boolean
  testState: SlotTestState
  testLabel: string
  /** 失败原因 / 通过耗时 / 待重测说明（作者语言） */
  testDetail: string
  dirty: boolean
}

/** 草稿版本：Key 只看「有没有输新 Key」（留空=保持，不构成版本变化以外的信息） */
export function roleRevision(form: ProfileForm): string {
  return JSON.stringify([form.model.trim(), form.base_url.trim(), Boolean(form.enabled), form.effort, Boolean(form.api_key)])
}

export function slotStatus(input: SlotStatusInput): SlotStatus {
  const { role, form, meta, dirty, siblingConfigured, vendorLabel, test } = input
  const hasModel = Boolean(form.model.trim())
  const hasKeyInput = Boolean(form.api_key)
  const configured = hasModel || hasKeyInput || meta.has_api_key
  const configState: SlotConfigState = configured ? 'configured' : (role === 'reasoning' && siblingConfigured ? 'follow' : 'unconfigured')
  const configLabel = configState === 'configured' ? '已配置' : configState === 'follow' ? '跟随写作模型' : '未配置'

  const keyLabel = hasKeyInput
    ? (meta.has_api_key ? '将替换已保存的 Key' : '使用新输入的 Key')
    : (meta.has_api_key ? `已保存 ${meta.api_key_masked}` : '未保存 Key')

  let testState: SlotTestState = 'none'
  let testLabel = '—'
  let testDetail = ''
  if (configState === 'unconfigured') {
    testState = 'none'
    testLabel = '未配置，无法测试'
  } else if (!test) {
    testState = 'untested'
    testLabel = '未测试'
    testDetail = '有模型名不等于可用：保存后点「测试全部连接」确认'
  } else if (test.revision !== roleRevision(form)) {
    testState = 'stale'
    testLabel = '已变更待重测'
    testDetail = `上次${test.success ? '测试通过' : '测试失败'}的是修改前的配置，请重新测试`
  } else if (test.success) {
    testState = 'passed'
    testLabel = '测试通过'
    testDetail = test.timeMs ? `最近一次测试通过 · ${Math.round(test.timeMs)}ms` : '最近一次测试通过'
  } else {
    testState = 'failed'
    testLabel = '测试失败'
    testDetail = describeErrorText(test.error, '连接失败，请检查模型、服务地址与 Key', { lane: ROLE_LANES[role] })
  }

  return {
    role,
    label: ROLE_LABELS[role],
    modelName: form.model.trim() || (configState === 'follow' ? '（留空，使用写作模型）' : '（未填模型名）'),
    vendorLabel,
    configState,
    configLabel,
    keyLabel,
    keyReady: meta.has_api_key || hasKeyInput,
    testState,
    testLabel,
    testDetail,
    dirty,
  }
}

/** 从 /system/test-model 的 model_info 拆出各槽位结论（失败原文完整回传，前端归类成作者语言） */
export function slotTestRecords(result: {
  model_info?: Record<string, unknown>
  response_time_ms?: number | null
  message?: string
} | null, revisions: Record<ProfileRole, string>): Record<ProfileRole, SlotTestRecord | null> {
  const info = result?.model_info
  const now = Date.now()
  if (!info) return { reasoning: null, creative: null }
  const pick = (role: ProfileRole): SlotTestRecord | null => {
    const success = info[`${role}_success`]
    if (typeof success !== 'boolean') return null
    return {
      success,
      error: (info[`${role}_error`] as string | undefined) || parseLegacyError(result?.message || '', role) || null,
      model: (info[`${role}_model`] as string | undefined) || null,
      timeMs: result?.response_time_ms ?? null,
      revision: revisions[role],
      testedAt: now,
    }
  }
  return { reasoning: pick('reasoning'), creative: pick('creative') }
}

/** 旧后端只在合并 message 里给「推理模型 (x): 连接失败 - …」片段时的兜底解析 */
export function parseLegacyError(message: string, role: ProfileRole): string {
  const key = role === 'reasoning' ? '推理模型' : '创意模型'
  const m = message.match(new RegExp(`${key} \\([^)]*\\): 连接失败 - (.+?)(?=; (推理模型|创意模型|向量模型)|$)`))
  return m ? m[1].trim() : ''
}

/** 页脚单行摘要（不再用结果墙） */
export function testSummaryLine(slots: Array<Pick<SlotStatus, 'label' | 'testState'>>): string {
  const parts = slots.map((s) => `${s.label}${s.testState === 'passed' ? '通过' : s.testState === 'failed' ? '失败' : s.testState === 'stale' ? '待重测' : s.testState === 'untested' ? '未测试' : '未配置'}`)
  return `连接状态：${parts.join(' · ')}`
}
