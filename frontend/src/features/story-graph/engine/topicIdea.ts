/**
 * 题材灵感 → 新建作品草稿。只整理作者选中的建议，不调用模型、不自动建书。
 */
import type { TopicIdea } from '../../../services/api/domain/topicResearch.api'

export const TOPIC_TITLE_LIMIT = 120
export const TOPIC_PREMISE_LIMIT = 500

function fit(text: string, limit: number): string {
  const value = text.trim()
  if (value.length <= limit) return value
  return value.slice(0, Math.max(0, limit - 1)).trimEnd() + '…'
}

/** 保留可行构思的关键部分；与创建页 textarea 的 500 字上限一致。 */
export function premiseFromTopicIdea(idea: TopicIdea): string {
  const sections = [
    idea.premise.trim(),
    idea.protagonist.trim() ? `主角：${idea.protagonist.trim()}` : '',
    idea.core_conflict.trim() ? `核心冲突：${idea.core_conflict.trim()}` : '',
    idea.opening_hook.trim() ? `开篇：${idea.opening_hook.trim()}` : '',
  ].filter(Boolean)
  return fit(sections.join('\n'), TOPIC_PREMISE_LIMIT)
}

export function titleFromTopicIdea(idea: TopicIdea): string {
  return fit(idea.title, TOPIC_TITLE_LIMIT)
}
