/**
 * 故事画布 engine：请求纪元与 Chapter 级写入 Epoch（纯函数式单例，测试对拍面）。
 *
 * 契约（设计 03 §6 / 04 §3.2）：
 * - 每次切书、切章、切图、删节点、结构变化都推进请求纪元；晚到响应的纪元不等于
 *   当前纪元即丢弃（不写入新现场、不覆盖 dirty 草稿）；
 * - Chapter 级写入 Epoch 是「该章正文提交权」的客户端计数：图 apply / 亲笔落稿 /
 *   稿纸保存任一写入成功后递增；旧失败保存重试、旧幽灵晚到 commit、旧图结果
 *   持有的旧 Epoch 一律拒绝——CAS 是服务端最后保险，这里是前端的第一道闸。
 * - 纯选中、平移、缩放不推进纪元（不使候选失效）。
 */

export interface RequestEpoch {
  /** 当前纪元号 */
  current(): number
  /** 开一轮请求：返回本轮纪元号 */
  begin(): number
  /** 纪元是否仍是当前（晚到响应守卫） */
  isCurrent(token: number): boolean
  /** 推进纪元（切书/切章/删节点/结构变化） */
  advance(): number
}

export function createRequestEpoch(): RequestEpoch {
  let n = 0
  return {
    current: () => n,
    begin: () => n,
    isCurrent: (token) => token === n,
    advance: () => ++n,
  }
}

/** 章级写入 Epoch 登记处（模块级单例：桌面单窗一章一现场） */
const chapterEpochs = new Map<string, number>()
/** 上次外部写入（图 apply / 亲笔落稿）后的章节正文，供稿纸失败重试守卫对照 */
const lastExternalWrite = new Map<string, string>()

export function chapterEpoch(chapterId: string): number {
  return chapterEpochs.get(chapterId) ?? 0
}

/** 图 apply / 亲笔落稿成功后调用：递增该章写入 Epoch 并记下写入后的正文 */
export function bumpChapterWriteEpoch(chapterId: string, contentAfterWrite?: string | null): number {
  const next = (chapterEpochs.get(chapterId) ?? 0) + 1
  chapterEpochs.set(chapterId, next)
  if (contentAfterWrite !== undefined) lastExternalWrite.set(chapterId, contentAfterWrite)
  return next
}

export function lastExternalWriteOf(chapterId: string): string | null {
  return lastExternalWrite.get(chapterId) ?? null
}

export function isChapterEpochCurrent(chapterId: string, epoch: number): boolean {
  return chapterEpoch(chapterId) === epoch
}

/** 测试用：清空登记处 */
export function resetChapterWriteEpochs(): void {
  chapterEpochs.clear()
  lastExternalWrite.clear()
}

/**
 * 稿纸失败保存的重试守卫：失败时记下当时库内正文（baseContent），重试前若该章
 * 已被别处写入（图 apply / 亲笔落稿/ 另一窗口保存），旧载荷不得覆盖新稿。
 * 返回 true = 可以重试；false = 这份重试已被更新的正文取代。
 */
export function canRetryChapterSave(input: {
  baseContent: string | null
  currentContent: string | null
}): boolean {
  const base = input.baseContent ?? ''
  const cur = input.currentContent ?? ''
  return base === cur
}

/**
 * 判断一个「失败保存载荷」是否已被更新的正文取代（稿纸重试前调用）。
 * - failed.baseContent 缺失（旧记录形态）→ 放行（保持旧行为）；
 * - 当前正文 ≠ 失败时的库内正文 → 说明有别的写入成功过 → 拒绝重试。
 */
export function isStaleRetryPayload(
  failed: { id: string; updates: Record<string, unknown>; baseContent?: string | null } | null,
  currentContent: string | null,
): boolean {
  if (!failed) return false
  if (!('content_text' in failed.updates)) return false
  if (failed.baseContent === undefined) return false
  return !canRetryChapterSave({ baseContent: failed.baseContent, currentContent })
}
