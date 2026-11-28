import type { LLMProfileConfig } from '../../services/api'
import type { ProfileForm } from './ModelSlotPane.vue'

/** base_url 域名 → 厂商 id（与后端 vendor_profiles.detect_provider 同判据）。 */
const DOMAIN_FRAGMENTS: ReadonlyArray<readonly [string, string]> = [
  ['api.deepseek.com', 'deepseek'],
  ['bigmodel.cn', 'glm'],
  ['moonshot.cn', 'kimi'],
  ['moonshot.ai', 'kimi'],
  ['xiaomimimo.com', 'mimo'],
  ['dashscope.aliyuncs.com', 'qwen'],
  ['maas.aliyuncs.com', 'qwen'],
  ['api.openai.com', 'openai'],
  ['openrouter.ai', 'openrouter'],
  ['localhost', 'local'],
  ['127.0.0.1', 'local'],
]

export function matchVendorByBaseUrl(url: string): string {
  const lowered = url.trim().toLowerCase()
  if (!lowered) return 'custom'
  return DOMAIN_FRAGMENTS.find(([fragment]) => lowered.includes(fragment))?.[1] || 'custom'
}

/** 空地址合法（后端使用厂商默认端点）；非空只接受 http(s)，避免保存后才收到难懂的请求错误。 */
export function connectionUrlError(url: string): string {
  const value = url.trim()
  if (!value) return ''
  try {
    const parsed = new URL(value)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return '服务地址只支持 http:// 或 https://'
    }
    if (!parsed.hostname) return '请填写完整的服务地址'
  } catch {
    return '请输入完整服务地址，例如 https://api.deepseek.com'
  }
  return ''
}

/**
 * Key 输入框是「留空保持」语义：空串不等于清除，也不构成修改。
 * 其余字段与最近一次已保存配置逐项对拍，供保存钮、关闭保护和重置使用。
 */
export function isProfileDirty(form: ProfileForm, saved?: LLMProfileConfig): boolean {
  if (!saved) return false
  return Boolean(form.api_key) ||
    form.model !== saved.model ||
    form.base_url !== saved.base_url ||
    form.enabled !== saved.enabled ||
    form.effort !== saved.effort
}

/** 模型级动态警示（弃用/下线/强制思考），返回空串表示无警示。 */
export function modelWarning(form: Pick<ProfileForm, 'model' | 'base_url' | 'enabled'>): string {
  const model = form.model.trim().toLowerCase()
  const baseUrl = form.base_url.toLowerCase()
  if (!model) return ''
  if (baseUrl.includes('deepseek') && (model === 'deepseek-chat' || model === 'deepseek-reasoner')) {
    return '该模型名已于 2026-07-24 停用，请改用 deepseek-flash。'
  }
  if (baseUrl.includes('deepseek') && (model === 'deepseek-v4-flash' || model === 'deepseek-v4-flash-vision-exp')) {
    return '该旧型号已退役，目前路由到 V4.1 Flash，请改用规范模型名 deepseek-flash。'
  }
  if (baseUrl.includes('moonshot') && (model.startsWith('moonshot-v1') || model === 'kimi-k2.5')) {
    return '该模型已于 2026-08-31 全平台下线，请改用 kimi-k3.1-pro。'
  }
  if (baseUrl.includes('moonshot') && model.startsWith('kimi-k2')) {
    return 'K2 系列已停止向新用户开放，并计划 2026 年 12 月底全部下线；新配置请改用 kimi-k3.1-pro。'
  }
  if (baseUrl.includes('bigmodel') && model.startsWith('glm-5.3') && !form.enabled) {
    return 'GLM-5.3 全系强制思考且无法关闭；此槽若要关闭思考，请改用 glm-5.2。'
  }
  if (baseUrl.includes('aliyuncs.com') && model === 'qwen4-max-preview') {
    return 'Qwen4-Max 正式版已上线，Preview 将于 2026-11-25 下线；请改用 qwen4-max。'
  }
  if (baseUrl.includes('xiaomimimo.com') && (model === 'mimo-v2.5' || model === 'mimo-v2.5-pro')) {
    return `该模型已于 2026-10-21 下线，请改用 ${model === 'mimo-v2.5-pro' ? 'mimo-v2.6-pro' : 'mimo-v2.6-flash'}。`
  }
  return ''
}
