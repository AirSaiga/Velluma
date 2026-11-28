/**
 * 故事画布 engine：旧剧情结构的只读判定（一书一权威，设计 05 §7.3）。
 *
 * 规则：一本书一旦建了故事画布，旧大纲（书级/章级）在该书内只读——
 * 旧页面可读、可导入到画布、可在画布继续；未启用画布的书旧行为不变（该书没有第二
 * 份结构，不存在双权威）。服务端对写入口同闸（409 legacy_structure_locked）。
 */
import type { GraphPayload } from '../../../services/api/domain/storyGraph.api'

export interface LegacyInputs {
  /** 该书是否已有故事画布（GET /books/{id}/story-graph 的 graph 非空） */
  hasGraph: boolean
  /** 书级大纲或任一章大纲是否有内容（可导入为候选场景） */
  hasOutline: boolean
}

export interface LegacyState {
  /** 旧页面是否只读 */
  readonly: boolean
  /** 可执行「导入旧大纲到画布」 */
  canImportOutline: boolean
}

export function legacyState(input: LegacyInputs): LegacyState {
  return {
    readonly: input.hasGraph,
    canImportOutline: input.hasGraph && input.hasOutline,
  }
}

/** 从图载荷判断是否已有画布（{graph: null} → false） */
export function hasStoryGraph(data: { graph: null } | GraphPayload | null | undefined): boolean {
  return !!data && data.graph !== null
}

/** 书里是否还有可导入的大纲（书级大纲或任一章大纲非空） */
export function bookHasOutline(outline: string | null | undefined, chapterOutlines: Array<string | null | undefined>): boolean {
  if ((outline || '').trim()) return true
  return chapterOutlines.some((t) => (t || '').trim().length > 0)
}

/** 旧大纲板顶部提示的作者语言 */
export function legacyNoticeText(): { title: string; body: string } {
  return {
    title: '这本书的剧情结构已在故事画布维护',
    body: '大纲板在这里只读：章节规划、伏笔与张力视图照常可看，但不再就地编辑章大纲，也不再用 AI 共创改写旧大纲。可以导入到画布，或直接在画布继续。',
  }
}
