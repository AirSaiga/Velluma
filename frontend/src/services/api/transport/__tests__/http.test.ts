/**
 * transport/http.ts 错误体兼容测试（setting-chat 集成修复）：
 * 后端统一错误 detail={code,message} 时不得变成 '[object Object]'。
 * 禁真网络：mock base 模块（getApiBase）+ stub global.fetch。
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('../base', () => ({
  getApiBase: vi.fn().mockResolvedValue('http://127.0.0.1:8002/api'),
}))

import { requestJson } from '../http'

const originalFetch = global.fetch

function stubFetch(status: number, body: unknown) {
  global.fetch = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

afterEach(() => {
  global.fetch = originalFetch
  vi.clearAllMocks()
})

async function captureError(p: Promise<unknown>) {
  try {
    await p
    return null
  } catch (e) {
    return e as Error & { status?: number; code?: string }
  }
}

describe('requestJson 错误 detail 兼容（409 stale 分类依赖）', () => {
  it('detail 为字符串：保持原文（既有行为零回归）', async () => {
    stubFetch(422, { detail: '章节锚点不合法' })
    const err = await captureError(requestJson('/books/b1/canonical'))
    expect(err).not.toBeNull()
    expect(err!.message).toBe('章节锚点不合法')
    expect(err!.status).toBe(422)
    expect(err!.code).toBeUndefined()
  })

  it('detail 为对象且带中文 message：message 优先上屏', async () => {
    stubFetch(400, { detail: { code: 'invalid_target', message: '不支持的操作对象' } })
    const err = await captureError(requestJson('/x'))
    expect(err!.message).toBe('不支持的操作对象')
    expect(err!.code).toBe('invalid_target')
    expect(err!.status).toBe(400)
  })

  it('detail 为对象且 code=stale_proposal：无 message 时用 code，409 分类可用', async () => {
    stubFetch(409, { detail: { code: 'stale_proposal' } })
    const err = await captureError(requestJson('/x'))
    expect(err!.message).toBe('stale_proposal')
    expect(err!.code).toBe('stale_proposal')
    expect(err!.status).toBe(409)
    // 引擎 409 分类可直接命中
    expect(/stale|基线过期/.test(err!.message)).toBe(true)
  })

  it('detail 为无 message/code 对象：JSON.stringify 兜底，绝不出 [object Object]', async () => {
    stubFetch(500, { detail: { foo: 'bar' } })
    const err = await captureError(requestJson('/x'))
    expect(err!.message).toBe('{"foo":"bar"}')
    expect(err!.message).not.toContain('[object')
  })

  it('detail 为 FastAPI 422 数组：中文人话上屏，code=validation_error', async () => {
    stubFetch(422, {
      detail: [
        { loc: ['body', 'operations', 0, 'target'], msg: 'Input should be ...', type: 'enum' },
      ],
    })
    const err = await captureError(requestJson('/x'))
    expect(err!.message).toBe('请求参数不完整或格式不正确，请检查后重试')
    expect(err!.message).not.toContain('loc')
    expect(err!.message).not.toContain('Input should')
    expect(err!.code).toBe('validation_error')
    expect(err!.status).toBe(422)
  })

  it('无 detail / 空对象：回退「请求失败」且保留 status', async () => {
    stubFetch(502, {})
    const err = await captureError(requestJson('/x'))
    expect(err!.message).toBe('请求失败')
    expect(err!.status).toBe(502)
  })

  it('成功响应不受影响', async () => {
    stubFetch(200, { ok: true })
    const data = await requestJson<{ ok: boolean }>('/x')
    expect(data).toEqual({ ok: true })
  })
})
