/**
 * 创建前题材灵感调研 API。
 * 联网检索与模型整理由后端完成；source id 只能指向本次响应里的真实来源。
 */
import { requestJson } from '../transport'
import type { WorkKind } from '../../../types'

export type TopicResearchKind = WorkKind | 'both'

export interface TopicSource {
  id: string
  title: string
  url: string
  snippet: string
}

export interface TopicOriginality {
  status: 'checked'
  checked_sources: number
  longest_match: number
  matched_source_ids: string[]
}

export interface TopicIdea {
  title: string
  genre: string
  premise: string
  protagonist: string
  core_conflict: string
  opening_hook: string
  why_now: string
  feasibility: string
  work_kind: WorkKind
  source_ids: string[]
  originality?: TopicOriginality
}

export interface TopicResearchResponse {
  researched_at: string
  summary: string
  sources: TopicSource[]
  ideas: TopicIdea[]
}

export const topicResearchApi = {
  research: (payload: { preference?: string; work_kind: TopicResearchKind }): Promise<TopicResearchResponse> =>
    requestJson('/inspiration/research', { method: 'POST', body: JSON.stringify(payload) }),
}
