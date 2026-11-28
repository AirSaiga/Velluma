/**
 * 生成错误文案分类（UX 修复：技术原文不再直达用户）。
 *
 * 后端错误帧格式为 `生成失败: RateLimitError: Error code: 429 - {...}` 这类
 * 异常类名+原文（见 backend/routes/chapter_generation/*.py 的总 catch）。
 * 这里在统一的 toast 出口做一次模式归类，给用户可读文案；原文仍进 console。
 *
 * lane：这次失败属于哪一路模型（故事画布知道任务类型时传入）——余额不足、Key 失效等
 * 「换模型才能解决」的提示要点名是分析模型还是写作模型；不传则两类并列。
 */

export type GenerationLane = 'analysis' | 'creative'

const LANE_LABEL: Record<GenerationLane, string> = { analysis: '分析模型', creative: '写作模型' }

/** 技术原文判据：异常类名 / HTTP 错误码 / request_id / HTML——这类文本必须过归类，不能裸上屏 */
const TECHNICAL_PATTERN = /\b\w*(Error|Exception)\b|Error code:|Traceback|request_id|Method Not Allowed|\b405\b|<!DOCTYPE|<html/i

export function looksTechnicalError(raw: string): boolean {
  return TECHNICAL_PATTERN.test((raw || '').trim())
}

export function formatGenerationError(raw: string, opts: { lane?: GenerationLane } = {}): string {
  const msg = (raw || '').trim()
  if (!msg) return '生成失败，请重试'
  const laneText = opts.lane ? LANE_LABEL[opts.lane] : '分析/写作模型'
  // 新功能遇到旧后端进程时 405 最常见；明确指向后端版本，不甩给网络或模型配置。
  if (/\b405\b|method not allowed/i.test(msg)) {
    return '当前后端还没有这个功能，请重启或更新后端服务后重试'
  }
  // 402 余额不足（DeepSeek/开放平台等：Error code: 402 - Insufficient Balance）：与 429 配额用尽不同，
  // 充值或换模型才能继续；先于 429 判定，避免 "insufficient" 被 quota 分支吞掉
  if (/\b402\b|insufficient[_\s]?balance|余额不足|欠费|arrearage/i.test(msg)) {
    return `模型服务账户余额不足，请充值或更换可用的${laneText}后重试；当前故事内容没有改变`
  }
  if (/429|rate\s?limit|quota|配额|insufficient/i.test(msg)) {
    return 'AI 服务额度已用完，请稍后重试或检查账户额度'
  }
  if (/401|403|unauthorized|invalid[_\s]?api[_\s]?key|api[_\s]?key/i.test(msg)) {
    return `API Key 无效或已过期，请到设置面板检查${laneText}配置`
  }
  if (/timed?\s?out|timeout|超时/i.test(msg)) {
    return '请求超时，请检查网络或代理后重试'
  }
  if (/failed to fetch|network|econnrefused|enotfound|err_|网络/i.test(msg)) {
    return '无法连接后端服务，请确认后端已启动且网络正常'
  }
  if (/content[_\s]?filter|moderation|data_inspection|审查|违规/i.test(msg)) {
    return '内容被安全策略拦截，请调整文本后重试'
  }
  return msg
}

/**
 * 未知错误的统一出口：技术原文（异常类名/错误码/request_id）一律归类；服务端已是作者语言的
 * message 原样保留。故事画布、设定工坊等「服务端 message 已中文化，但异常兜底会带英文原文」的
 * 路径统一走这里。
 */
export function describeErrorText(raw: string | null | undefined, fallback: string, opts: { lane?: GenerationLane } = {}): string {
  const msg = (raw || '').trim()
  if (!msg) return fallback
  return looksTechnicalError(msg) ? formatGenerationError(msg, opts) : msg
}
