/**
 * 故事画布 API 客户端契约对拍：端点路径、动词、请求体（与 routes/story_graph.py 一致）。
 */
import { describe, expect, it, vi } from 'vitest'

vi.mock('../../../services/api/transport', () => ({
  requestJson: vi.fn(async () => ({ ok: true })),
}))

import { requestJson } from '../../../services/api/transport'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'

const last = () => {
  const calls = (requestJson as unknown as { mock: { calls: unknown[][] } }).mock.calls
  return calls[calls.length - 1] as unknown as [string, { method?: string; body?: string }]
}

describe('storyGraphApi 契约', () => {
  it('读取与建图', async () => {
    await storyGraphApi.getGraph('b1')
    expect(last()[0]).toBe('/books/b1/story-graph')
    await storyGraphApi.createGraph('b1', { premise: 'x', chapter_id: 'c1' })
    expect(last()[1].method).toBe('POST')
    expect(JSON.parse(last()[1].body!)).toEqual({ premise: 'x', chapter_id: 'c1' })
  })
  it('changes 携带 base_revision / operations / base_content_hash；view 用 PATCH', async () => {
    await storyGraphApi.applyChanges('g1', { base_revision: 3, operations: [{ op: 'set_premise', premise: 'x' }], base_content_hash: 'h' })
    expect(last()[0]).toBe('/story-graphs/g1/changes')
    expect(JSON.parse(last()[1].body!)).toEqual({ base_revision: 3, operations: [{ op: 'set_premise', premise: 'x' }], base_content_hash: 'h' })
    await storyGraphApi.saveView('g1', { current_node_id: 'a' })
    expect(last()[1].method).toBe('PATCH')
  })
  it('建议 scope / 候选 / 采纳 / 取消 / 放弃', async () => {
    await storyGraphApi.proposeNextScenes('g1', { chapter_id: 'c1', instruction: '更冷' })
    expect(JSON.parse(last()[1].body!)).toEqual({ scope: 'next_scenes', chapter_id: 'c1', instruction: '更冷' })
    await storyGraphApi.proposeSceneExpansion('g1', { node_id: 'n1' })
    expect(JSON.parse(last()[1].body!).scope).toBe('scene_expansion')
    await storyGraphApi.createCandidate('n1', { mode: 'write', request_id: 'r1' })
    expect(last()[0]).toBe('/story-nodes/n1/text-candidates')
    await storyGraphApi.patchCandidate('k', { author_edited_html: '<p>a</p>', revision: 2 })
    expect(last()[0]).toBe('/story-text-candidates/k')
    expect(last()[1].method).toBe('PATCH')
    await storyGraphApi.applyCandidate('k')
    expect(last()[0]).toBe('/story-text-candidates/k/apply')
    await storyGraphApi.cancelCandidate('k')
    expect(last()[0]).toBe('/story-text-candidates/k/cancel')
    await storyGraphApi.discardCandidate('k')
    expect(last()[0]).toBe('/story-text-candidates/k')
    expect(last()[1].method).toBe('DELETE')
  })
  it('导出 / 导入 / 快照 / 旗标 / 用量 / 正文 / 预览', async () => {
    await storyGraphApi.exportMarkdown('g1', 'storyboard')
    expect(last()[0]).toBe('/story-graphs/g1/export?kind=storyboard')
    await storyGraphApi.importOutline('g1')
    expect(JSON.parse(last()[1].body!)).toEqual({ chapter_id: null })
    await storyGraphApi.listSnapshots('g1')
    await storyGraphApi.createSnapshot('g1', { reason: 'redirect', label: 'x' })
    await storyGraphApi.restoreSnapshot('g1', 's1', { base_content_hash: 'h' })
    expect(last()[0]).toBe('/story-graphs/g1/snapshots/s1/restore')
    await storyGraphApi.clearRecheck('g1', 'c1')
    expect(last()[0]).toBe('/story-graphs/g1/chapters/c1/clear-recheck')
    await storyGraphApi.bookUsage('b1')
    expect(last()[0]).toBe('/books/b1/story-graph/usage')
    await storyGraphApi.chapterUsage('c1')
    await storyGraphApi.getNodeText('n1')
    await storyGraphApi.getContextPreview('n1')
    expect(last()[0]).toBe('/story-nodes/n1/context-preview')
  })
})
