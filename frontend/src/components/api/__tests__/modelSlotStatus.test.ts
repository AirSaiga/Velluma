/**
 * 模型服务双卡总览的状态推导对拍（模型与 API 第二轮）。
 *
 * 契约：「有模型名」≠「已测试可用」。配置 / Key / 测试 / 未保存四件事分开说；测试结论绑定
 * 被测时的草稿版本，字段一变只能显示「已变更待重测」；失败原因经 formatGenerationError 归类
 * 并点名模型（402 余额不足不裸 APIStatusError）。
 */
import { describe, expect, it } from 'vitest'
import { parseLegacyError, roleRevision, slotStatus, slotTestRecords, testSummaryLine, type SlotTestRecord } from '../modelSlotStatus'

const form = (over: Partial<Parameters<typeof roleRevision>[0]> = {}) => ({
  model: '', api_key: '', base_url: '', enabled: false, effort: 'medium', ...over,
})
const meta = (has = false, masked = '') => ({ has_api_key: has, api_key_masked: masked })

describe('slotStatus', () => {
  it('未配置：没有模型也没有 Key；分析模型在写作模型可用时显示「跟随写作模型」', () => {
    const empty = slotStatus({ role: 'creative', form: form(), meta: meta(), dirty: false, siblingConfigured: false, vendorLabel: '自定义 / 其他', test: null })
    expect(empty).toMatchObject({ configState: 'unconfigured', configLabel: '未配置', testState: 'none', testLabel: '未配置，无法测试', keyLabel: '未保存 Key' })
    expect(empty.modelName).toBe('（未填模型名）')
    const follow = slotStatus({ role: 'reasoning', form: form(), meta: meta(), dirty: false, siblingConfigured: true, vendorLabel: '自定义 / 其他', test: null })
    expect(follow).toMatchObject({ configState: 'follow', configLabel: '跟随写作模型', testState: 'untested', testLabel: '未测试' })
    expect(follow.modelName).toBe('（留空，使用写作模型）')
  })

  it('已配置但未测试：有模型名不算可用', () => {
    const s = slotStatus({ role: 'creative', form: form({ model: 'kimi-k3.1-pro' }), meta: meta(true, 'sk-***abc'), dirty: false, siblingConfigured: false, vendorLabel: 'Moonshot', test: null })
    expect(s).toMatchObject({ configState: 'configured', testState: 'untested', testLabel: '未测试', keyLabel: '已保存 sk-***abc', keyReady: true, vendorLabel: 'Moonshot' })
    expect(s.testDetail).toContain('有模型名不等于可用')
  })

  it('测试通过 / 失败：结论绑定被测时的草稿版本', () => {
    const f = form({ model: 'deepseek-flash', api_key: 'sk-new' })
    const rev = roleRevision(f)
    const passed = slotStatus({ role: 'reasoning', form: f, meta: meta(), dirty: false, siblingConfigured: false, vendorLabel: 'DeepSeek', test: { success: true, revision: rev, testedAt: 1, timeMs: 812 } })
    expect(passed.testState).toBe('passed')
    expect(passed.testDetail).toBe('最近一次测试通过 · 812ms')
    expect(passed.keyLabel).toBe('使用新输入的 Key')
    const failed = slotStatus({ role: 'reasoning', form: f, meta: meta(), dirty: false, siblingConfigured: false, vendorLabel: 'DeepSeek', test: { success: false, revision: rev, testedAt: 1, error: "Error code: 402 - {'error': {'message': 'Insufficient Balance'}, 'request_id': 'abc'}" } })
    expect(failed.testState).toBe('failed')
    expect(failed.testLabel).toBe('测试失败')
    expect(failed.testDetail).toBe('模型服务账户余额不足，请充值或更换可用的分析模型后重试；当前故事内容没有改变')
  })

  it('已变更待重测：被测后任一字段变化（含 Key 输入、思考强度）旧结论不再冒充当前配置', () => {
    const tested = form({ model: 'deepseek-flash', enabled: true, effort: 'high' })
    const rev = roleRevision(tested)
    const changed = { ...tested, effort: 'low' }
    const s = slotStatus({ role: 'creative', form: changed, meta: meta(), dirty: true, siblingConfigured: false, vendorLabel: 'DeepSeek', test: { success: true, revision: rev, testedAt: 1 } })
    expect(s.testState).toBe('stale')
    expect(s.testLabel).toBe('已变更待重测')
    expect(s.testDetail).toContain('修改前的配置')
    expect(s.dirty).toBe(true)
    // 只输入新 Key 也算版本变化
    expect(roleRevision({ ...tested, api_key: 'sk-x' })).not.toBe(rev)
    expect(roleRevision(tested)).toBe(rev)
  })

  it('厂商说明上屏只用作者语言；未保存修改独立一枚', () => {
    const s = slotStatus({ role: 'creative', form: form({ model: 'x', base_url: 'https://api.deepseek.com/v1' }), meta: meta(), dirty: true, siblingConfigured: false, vendorLabel: 'DeepSeek', test: null })
    expect(s.dirty).toBe(true)
    expect(s.configLabel).toBe('已配置')
  })
})

describe('slotTestRecords / parseLegacyError / testSummaryLine', () => {
  it('从 model_info 拆出各槽位结论，失败原文优先取新字段', () => {
    const revisions = { reasoning: 'r1', creative: 'c1' }
    const out = slotTestRecords({
      model_info: { reasoning_success: false, creative_success: true, reasoning_error: 'Error code: 402 - Insufficient Balance', creative_model: 'writer' },
      response_time_ms: 1200,
      message: '推理模型 (a): 连接失败 - Error code: 402; 创意模型 (writer): 连接成功',
    }, revisions)
    expect(out.reasoning).toMatchObject({ success: false, error: 'Error code: 402 - Insufficient Balance', revision: 'r1', timeMs: 1200 })
    expect(out.creative).toMatchObject({ success: true, revision: 'c1', model: 'writer' })
    expect(slotTestRecords(null, revisions)).toEqual({ reasoning: null, creative: null })
  })

  it('旧后端只给合并 message 时按片段兜底解析', () => {
    const msg = '推理模型 (deepseek-flash): 连接失败 - Error code: 401 - bad key; 创意模型 (kimi): 连接成功; 向量模型: 未配置'
    expect(parseLegacyError(msg, 'reasoning')).toBe('Error code: 401 - bad key')
    expect(parseLegacyError(msg, 'creative')).toBe('')
    const legacy = slotTestRecords({ model_info: { reasoning_success: false }, message: msg }, { reasoning: 'r', creative: 'c' })
    expect(legacy.reasoning?.error).toBe('Error code: 401 - bad key')
  })

  it('页脚摘要一行说清每张卡的测试状态', () => {
    const line = testSummaryLine([
      { label: '写作模型', testState: 'passed' },
      { label: '分析模型', testState: 'failed' },
    ])
    expect(line).toBe('连接状态：写作模型通过 · 分析模型失败')
    const record: SlotTestRecord = { success: false, revision: 'x', testedAt: 0 }
    expect(record.success).toBe(false)
  })
})
