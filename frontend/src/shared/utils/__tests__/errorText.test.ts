import { describe, expect, it } from 'vitest'
import { describeErrorText, formatGenerationError, looksTechnicalError } from '../errorText'

describe('formatGenerationError', () => {
  it('空文案 → 通用兜底', () => {
    expect(formatGenerationError('')).toBe('生成失败，请重试')
    expect(formatGenerationError('   ')).toBe('生成失败，请重试')
  })

  it('429/限流/配额 → 额度文案', () => {
    expect(formatGenerationError('生成失败: RateLimitError: Error code: 429')).toContain('额度')
    expect(formatGenerationError('quota exceeded for this key')).toContain('额度')
  })

  it('401/403/API Key → 配置文案', () => {
    expect(formatGenerationError('Error code: 401 - invalid api key')).toContain('API Key')
  })

  it('timeout → 超时文案', () => {
    expect(formatGenerationError('Request timed out after 30s')).toContain('超时')
    expect(formatGenerationError('请求超时')).toContain('超时')
  })

  it('网络类 → 连接文案', () => {
    expect(formatGenerationError('TypeError: failed to fetch')).toContain('后端')
    expect(formatGenerationError('ECONNREFUSED 127.0.0.1:8002')).toContain('后端')
  })

  it('内容审查 → 拦截文案', () => {
    expect(formatGenerationError('content_filter: 数据检测不通过')).toContain('拦截')
  })

  it('未知错误 → 原文透传（原文仍可达用户，console 另有记录）', () => {
    expect(formatGenerationError('生成失败: SomeUnknownError')).toBe('生成失败: SomeUnknownError')
  })

  it('优先级：429 命中先于 401（按检查顺序）', () => {
    // 同时含 429 与 key 字样 → 走第一分支
    expect(formatGenerationError('429 rate limit, check api key')).toContain('额度')
  })
})

describe('402 余额不足（模型与 API 第二轮：故事画布错误统一归类）', () => {
  const raw402 = "建议生成失败：APIStatusError: Error code: 402 - {'error': {'message': 'Insufficient Balance', 'type': 'insufficient_balance', 'code': 'insufficient_balance'}, 'request_id': '0a1b2c3d'}（正式路径不变，可以重试或自己添加）"

  it('402 / insufficient balance → 余额不足中文，点名模型并声明故事内容没有改变；不裸 APIStatusError/request_id', () => {
    const out = formatGenerationError(raw402)
    expect(out).toBe('模型服务账户余额不足，请充值或更换可用的分析/写作模型后重试；当前故事内容没有改变')
    expect(out).not.toMatch(/APIStatusError|request_id|Error code/)
  })

  it('lane 决定点名哪一路模型', () => {
    expect(formatGenerationError('Error code: 402 - Insufficient Balance', { lane: 'analysis' })).toContain('更换可用的分析模型')
    expect(formatGenerationError('Insufficient Balance', { lane: 'creative' })).toContain('更换可用的写作模型')
  })

  it('OpenAI 的 insufficient_quota 仍是 429 额度分支；中文「余额不足」也命中 402', () => {
    expect(formatGenerationError('Error code: 429 - insufficient_quota')).toContain('额度')
    expect(formatGenerationError('您账户余额不足，请充值')).toContain('余额不足')
  })

  it('401 分支点名模型', () => {
    expect(formatGenerationError('Error code: 401 - invalid api key', { lane: 'creative' })).toContain('写作模型配置')
  })

  it('describeErrorText：技术原文归类、作者语言原样、空值回退', () => {
    expect(describeErrorText('正文在候选生成后被修改过', '回退')).toBe('正文在候选生成后被修改过')
    expect(describeErrorText(raw402, '回退', { lane: 'analysis' })).toContain('余额不足')
    expect(describeErrorText('', '回退')).toBe('回退')
    expect(describeErrorText(null, '回退')).toBe('回退')
    expect(looksTechnicalError('生成异常：TypeError: bad argument')).toBe(true)
    expect(looksTechnicalError('这一场还没有确认方向')).toBe(false)
    expect(describeErrorText('Method Not Allowed', '回退')).toBe('当前后端还没有这个功能，请重启或更新后端服务后重试')
    expect(looksTechnicalError('Method Not Allowed')).toBe(true)
  })
})
