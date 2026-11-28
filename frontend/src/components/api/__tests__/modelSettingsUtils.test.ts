import { describe, expect, it } from 'vitest'
import { connectionUrlError, isProfileDirty, matchVendorByBaseUrl, modelWarning } from '../modelSettingsUtils'
import type { ProfileForm } from '../ModelSlotPane.vue'
import type { LLMProfileConfig } from '../../../services/api'

const saved: LLMProfileConfig = {
  model: 'deepseek-flash',
  base_url: 'https://api.deepseek.com',
  enabled: false,
  effort: 'medium',
  has_api_key: true,
  api_key_masked: 'sk-****72f',
}
const form = (patch: Partial<ProfileForm> = {}): ProfileForm => ({
  model: saved.model,
  base_url: saved.base_url,
  enabled: saved.enabled,
  effort: saved.effort,
  api_key: '',
  ...patch,
})

describe('模型服务地址识别与校验', () => {
  it('按服务域名识别厂商，未知与空地址回退自定义', () => {
    expect(matchVendorByBaseUrl('https://api.deepseek.com/v1')).toBe('deepseek')
    expect(matchVendorByBaseUrl('HTTPS://API.MOONSHOT.CN/v1')).toBe('kimi')
    expect(matchVendorByBaseUrl('http://127.0.0.1:11434/v1')).toBe('local')
    expect(matchVendorByBaseUrl('https://example.com')).toBe('custom')
    expect(matchVendorByBaseUrl('')).toBe('custom')
  })

  it('允许空默认端点和 http(s)，在保存前拒绝不完整或其他协议', () => {
    expect(connectionUrlError('')).toBe('')
    expect(connectionUrlError('http://127.0.0.1:4780')).toBe('')
    expect(connectionUrlError('https://api.deepseek.com/v1')).toBe('')
    expect(connectionUrlError('api.deepseek.com')).toContain('完整服务地址')
    expect(connectionUrlError('socks5://127.0.0.1:1080')).toContain('只支持')
  })
})

describe('未保存修改判定', () => {
  it('空 Key 是保持语义，不把打开弹窗误判为已修改', () => {
    expect(isProfileDirty(form(), saved)).toBe(false)
  })

  it('新 Key、模型、地址与思考选项逐项进入脏状态', () => {
    expect(isProfileDirty(form({ api_key: 'sk-new' }), saved)).toBe(true)
    expect(isProfileDirty(form({ model: 'kimi-k2.6' }), saved)).toBe(true)
    expect(isProfileDirty(form({ base_url: '' }), saved)).toBe(true)
    expect(isProfileDirty(form({ enabled: true }), saved)).toBe(true)
    expect(isProfileDirty(form({ effort: 'high' }), saved)).toBe(true)
  })
})

describe('模型动态警示', () => {
  it('停用与迁移模型给出人话提示，现役旗舰不显示过期下线警告', () => {
    expect(modelWarning(form({ model: 'deepseek-chat' }))).toContain('停用')
    expect(modelWarning(form({ model: 'deepseek-v4-flash' }))).toContain('deepseek-flash')
    expect(modelWarning(form({ model: 'deepseek-v4-pro' }))).toBe('')
    expect(modelWarning(form({ model: 'kimi-k2.6', base_url: 'https://api.moonshot.cn/v1' }))).toContain('kimi-k3.1-pro')
    expect(modelWarning(form({ model: 'kimi-k3.1-pro', base_url: 'https://api.moonshot.cn/v1' }))).toBe('')
    expect(modelWarning(form({ model: 'qwen4-max-preview', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1' }))).toContain('qwen4-max')
    expect(modelWarning(form({ model: 'mimo-v2.5', base_url: 'https://api.xiaomimimo.com/v1' }))).toContain('mimo-v2.6-flash')
    expect(modelWarning(form({ model: 'mimo-v2.5-pro', base_url: 'https://api.xiaomimimo.com/v1' }))).toContain('mimo-v2.6-pro')
  })

  it('GLM-5.3 关闭思考时提示冲突，开启思考或现役 DeepSeek 不打扰', () => {
    expect(modelWarning(form({ model: 'glm-5.3', base_url: 'https://open.bigmodel.cn' }))).toContain('强制思考')
    expect(modelWarning(form({ model: 'glm-5.3', base_url: 'https://open.bigmodel.cn', enabled: true }))).toBe('')
    expect(modelWarning(form())).toBe('')
  })
})
