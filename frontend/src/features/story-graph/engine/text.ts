/**
 * 故事画布 engine：导出落盘与文本小工具（纯函数）。
 */

/** 把 Markdown 文本作为文件下载（Electron/浏览器同路径；返回是否成功发起） */
export function downloadTextFile(filename: string, content: string, mime = 'text/markdown;charset=utf-8'): boolean {
  try {
    if (typeof document === 'undefined') return false
    const blob = new Blob([content], { type: mime })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.rel = 'noopener'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    return true
  } catch {
    return false
  }
}

/** 幂等请求键（双击与网络重试不重复烧模型） */
export function makeRequestId(prefix: string, now: number = Date.now(), rand: number = Math.random()): string {
  return `${prefix}-${now.toString(36)}-${rand.toString(36).slice(2, 8)}`
}

/** 候选 HTML → 可读纯文本（对账/对照用；复用 sceneBlocks.plainText） */
export { plainText, charCount } from './sceneBlocks'

/** 字数上屏（作者语言） */
export function charsLabel(n: number | null | undefined): string {
  if (!n) return '0 字'
  return `${n} 字`
}

/** 相对时间上屏（快照列表） */
export function relativeTime(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return ''
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return ''
  const diff = Math.max(0, now - t)
  const m = Math.floor(diff / 60000)
  if (m < 1) return '刚刚'
  if (m < 60) return `${m} 分钟前`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h} 小时前`
  const d = Math.floor(h / 24)
  if (d < 30) return `${d} 天前`
  return new Date(iso).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' })
}
