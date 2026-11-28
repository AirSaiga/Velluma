/**
 * 当前场正文批注纯函数：只负责把带证据的提示定位到对应段落。
 * 不修改 HTML、不进入 TipTap 文档、不改候选；批注视图是只读投影。
 */
import { plainText } from './sceneBlocks'

export interface AnnotationItem {
  id: string
  kindLabel: string
  label: string
  detail?: string
  evidence?: string
  /** 有 change 时允许「改回原方向」；普通质量提示只报告 */
  change?: import('../../../services/api/domain/storyGraph.api').ReconcileChange
}

export interface AnnotatedParagraph {
  key: string
  text: string
  annotations: AnnotationItem[]
}

/** 按块级标签切段；<br> 留在段内，不把软换行误拆成新段。 */
export function annotationParagraphTexts(html: string | null | undefined): string[] {
  const prepared = (html || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(?:p|div|h[1-6]|li|blockquote)>/gi, '\n\n')
  return plainText(prepared)
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean)
}

export function buildAnnotatedParagraphs(html: string | null | undefined, items: AnnotationItem[]): {
  paragraphs: AnnotatedParagraph[]
  unmatched: AnnotationItem[]
} {
  const paragraphs = annotationParagraphTexts(html).map((text, index) => ({ key: `p${index}`, text, annotations: [] as AnnotationItem[] }))
  const unmatched: AnnotationItem[] = []
  for (const item of items) {
    const evidence = item.evidence?.trim()
    const matches = evidence ? paragraphs.filter((p) => p.text.includes(evidence)) : []
    // 只有唯一命中才就近；重复证据与跨段/失配都不猜位置。
    if (matches.length === 1) matches[0].annotations.push(item)
    else unmatched.push(item)
  }
  return { paragraphs, unmatched }
}
