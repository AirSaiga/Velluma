import { getApiBase } from './base'

export interface FetchOptions {
  method?: string
  headers?: Record<string, string>
  /** FormData（文件上传）时不设默认 Content-Type，让浏览器带 multipart boundary */
  body?: string | FormData
  signal?: AbortSignal
}

function createRequestInit(options: FetchOptions): RequestInit {
  const isFormData = options.body instanceof FormData
  const requestInit: RequestInit = {
    headers: {
      ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
      ...(options.headers || {}),
    },
  }

  if (options.method) {
    requestInit.method = options.method
  }

  if (options.body) {
    requestInit.body = options.body
  }

  if (options.signal) {
    requestInit.signal = options.signal
  }

  return requestInit
}

export async function requestJson<T = any>(path: string, options: FetchOptions = {}, timeoutMs = 300000): Promise<T> {
  const baseUrl = await getApiBase()
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)

  try {
    const response = await fetch(`${baseUrl}${path}`, createRequestInit({
      ...options,
      signal: options.signal || controller.signal
    }))

    const contentType = response.headers.get('content-type')
    if (contentType && contentType.includes('text/html')) {
      const text = await response.text()
      console.error(`API 请求返回了 HTML 而不是 JSON。URL: ${baseUrl}${path}`, text.substring(0, 200))
      throw new Error('API 服务异常，返回了 HTML 页面。这通常是因为后端服务未重启或路由配置错误。请重启后端服务。')
    }

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: '请求失败' }))
      // 设计意图：把 HTTP status 挂到错误对象上——消费方（如 useChapterSpine 的
      // e?.status === 422 校验劝阻分支）依赖它分流，此前 throw new Error 不带
      // status 导致该判断恒假。message 文本保持不变，防既有消息匹配逻辑
      // （如 /422|锚点/ 正则兜底）受影响。
      // 兼容后端统一错误体 detail={code,message}：字符串保持原文；对象优先
      // message（中文人话）、再 code（机器码）、最后 JSON.stringify，
      // 避免 '[object Object]'。code 另挂 err.code 供机器分流。
      const detail = (error as { detail?: unknown })?.detail
      let messageText: string
      if (typeof detail === 'string') messageText = detail
      else if (Array.isArray(detail)) {
        // FastAPI 422 校验错误体是数组（loc/msg/type 工程结构）：上屏中文人话，
        // 原始结构不进 UI；code=validation_error 供机器分流
        messageText = '请求参数不完整或格式不正确，请检查后重试'
      } else if (detail && typeof detail === 'object') {
        const d = detail as { message?: unknown; code?: unknown }
        messageText =
          typeof d.message === 'string' && d.message
            ? d.message
            : typeof d.code === 'string' && d.code
              ? d.code
              : JSON.stringify(detail)
      } else messageText = error.detail || '请求失败'
      const err = new Error(messageText) as Error & { status?: number; code?: string }
      err.status = response.status
      if (Array.isArray(detail)) {
        err.code = 'validation_error'
      } else if (detail && typeof detail === 'object') {
        const code = (detail as { code?: unknown }).code
        if (typeof code === 'string') err.code = code
      }
      throw err
    }

    if (response.status === 204) {
      return null as T
    }

    return response.json() as Promise<T>
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error(`请求超时（${timeoutMs / 1000}秒），请检查网络或稍后重试`)
    }
    throw error
  } finally {
    clearTimeout(timeoutId)
  }
}

/**
 * 发起原始 fetch 请求（用于 SSE 流式响应）。
 *
 * @param timeoutMs 总超时（毫秒）。设为 0 表示不设总超时——适用于 SSE 流，
 *   因流的生命周期可能远超普通请求（章节生成可达数分钟）。
 *   设为 0 时仅保留调用方传入的 signal（如用户主动 cancel），
 *   连接保活由后端心跳 + 前端 cancel 共同负责。
 *   默认 300000（300s）保持向后兼容。
 */
export async function requestRaw(path: string, options: FetchOptions = {}, timeoutMs = 300000): Promise<Response> {
  const baseUrl = await getApiBase()

  // timeoutMs=0：流式响应不限总时长，不创建超时 controller（避免误杀长耗时流）
  const controller = timeoutMs > 0 ? new AbortController() : null
  const timeoutId = controller ? setTimeout(() => controller.abort(), timeoutMs) : null

  try {
    const response = await fetch(`${baseUrl}${path}`, createRequestInit({
      ...options,
      signal: options.signal || (controller?.signal)
    }))
    return response
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      // 仅当超时 controller 触发时给出超时文案；用户主动 cancel（options.signal）不应被当作"超时"
      if (timeoutId && controller?.signal.aborted) {
        throw new Error(`请求超时（${timeoutMs / 1000}秒），请检查网络或稍后重试`)
      }
      // 用户主动取消：原样抛出 AbortError，让上层（streamSse/cancel）处理
      throw error
    }
    throw error
  } finally {
    if (timeoutId) clearTimeout(timeoutId)
  }
}
