/**
 * 故事画布 engine 对拍：状态徽标 / 唯一主行动 / 章画布（正式路径 + 候选分支分组）/
 * 节点视图模型 / 候选对账摘要 / 上屏作者语言。
 *
 * 对拍口径（设计 01 §4 关键组合、02 §4.3 状态不能只靠颜色、02 §6.3 主行动随状态变化）。
 */
import { describe, expect, it } from 'vitest'
import type { GraphPayload, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'
import {
  CANDIDATE_STATUS_LABELS,
  activeCandidateFor,
  badgeOf,
  buildChapterBoard,
  buildNodeVm,
  beatsOf,
  describeGraphError,
  emptyGraphPrimary,
  latestCandidateFor,
  primaryActionOf,
  reconcileSummary,
  reviewNodes, describeCandidateError } from '../engine/graph'

function node(partial: Partial<StoryNode> & { id: string }): StoryNode {
  return {
    kind: 'scene', chapter_id: 'c1', parent_id: null, title: '', direction_state: 'approved', content_state: 'empty',
    revision: 1, participants: [], ...partial,
  } as StoryNode
}

function payload(p: Partial<GraphPayload> & { nodes: StoryNode[] }): GraphPayload {
  const chapters = p.chapters ?? [{
    id: 'c1', number: 1, title: '第一章', chars: 0, scenes_total: p.nodes.length, scenes_written: 0, scenes_empty: 0,
    needs_review: 0, frontier_node_id: null, path: [], ambiguous: false, has_scene_markers: false, needs_recheck: false,
  }]
  return {
    graph: { id: 'g1', book_id: 'b1', revision: 3, premise: '', current_node_id: null, view_state: {}, chapter_flags: {} },
    edges: [], path: [], paths: { by_chapter: {}, ambiguous: false, ambiguities: [], cycle: [] }, frontiers: {},
    ownership: {}, unowned: {}, candidates: [], ...p, chapters,
  } as GraphPayload
}

describe('badgeOf / primaryActionOf', () => {
  it('方向与正文分开判断，状态有文字', () => {
    expect(badgeOf(node({ id: 'a', direction_state: 'proposed' }), { hasActiveCandidate: false, generating: false })).toEqual({ badge: 'suggestion', label: '建议' })
    expect(badgeOf(node({ id: 'a' }), { hasActiveCandidate: false, generating: false })).toEqual({ badge: 'confirmed', label: '待写' })
    expect(badgeOf(node({ id: 'a', content_state: 'draft' }), { hasActiveCandidate: false, generating: false }).label).toBe('亲笔草稿')
    expect(badgeOf(node({ id: 'a', content_state: 'accepted' }), { hasActiveCandidate: false, generating: false }).label).toBe('已写')
    expect(badgeOf(node({ id: 'a', content_state: 'needs_review' }), { hasActiveCandidate: false, generating: false }).badge).toBe('review')
    expect(badgeOf(node({ id: 'a' }), { hasActiveCandidate: true, generating: false }).label).toBe(CANDIDATE_STATUS_LABELS.pending)
    expect(badgeOf(node({ id: 'a' }), { hasActiveCandidate: true, generating: true }).label).toBe(CANDIDATE_STATUS_LABELS.generating)
    expect(badgeOf(node({ id: 'a', direction_state: 'discarded' }), { hasActiveCandidate: false, generating: false }).label).toBe('已放弃')
  })

  it('唯一主行动随状态变化', () => {
    const base = { hasActiveCandidate: false, generating: false, isFrontier: true, hasText: false, chapterAmbiguous: false, graphEmpty: false }
    expect(primaryActionOf(node({ id: 'a', direction_state: 'proposed' }), base).key).toBe('approve')
    expect(primaryActionOf(node({ id: 'a' }), base).key).toBe('write')
    expect(primaryActionOf(node({ id: 'a' }), { ...base, chapterAmbiguous: true }).key).toBe('review')
    expect(primaryActionOf(node({ id: 'a' }), { ...base, generating: true }).key).toBe('cancel')
    expect(primaryActionOf(node({ id: 'a' }), { ...base, hasActiveCandidate: true }).key).toBe('handle_candidate')
    expect(primaryActionOf(node({ id: 'a', content_state: 'needs_review' }), base).key).toBe('review')
    expect(primaryActionOf(node({ id: 'a', content_state: 'accepted' }), { ...base, hasText: true }).key).toBe('next')
    expect(primaryActionOf(node({ id: 'a', content_state: 'draft' }), { ...base, hasText: true }).key).toBe('next')
    expect(primaryActionOf(node({ id: 'a', direction_state: 'superseded' }), base).key).toBe('none')
    expect(primaryActionOf(node({ id: 'a' }), { ...base, offPath: true })).toMatchObject({ key: 'approve', label: '接到路径上' })
    expect(emptyGraphPrimary(true)).toEqual({ key: 'form_start', label: '想几种开篇' })
    expect(emptyGraphPrimary(false).key).toBe('approve')
  })
})

describe('buildChapterBoard', () => {
  it('正式路径 + 候选分支按出发场分组；未接线归到 root；已放弃折叠计数', () => {
    const a = node({ id: 'a', title: '一' })
    const b = node({ id: 'b', title: '二', position: 1 })
    const c1 = node({ id: 'c1', title: '分支甲', direction_state: 'proposed' })
    const c2 = node({ id: 'c2', title: '分支乙', direction_state: 'proposed' })
    const loose = node({ id: 'l', title: '未接线', direction_state: 'proposed' })
    const gone = node({ id: 'x', title: '放弃', direction_state: 'discarded' })
    const p = payload({
      nodes: [a, b, c1, c2, loose, gone],
      edges: [
        { id: 'e1', source_node_id: 'a', target_node_id: 'b', kind: 'sequence', direction_state: 'approved' },
        { id: 'e2', source_node_id: 'a', target_node_id: 'c1', kind: 'sequence', direction_state: 'proposed' },
        { id: 'e3', source_node_id: 'a', target_node_id: 'c2', kind: 'sequence', direction_state: 'proposed' },
      ],
      path: ['a', 'b'],
      paths: { by_chapter: { c1: ['a', 'b'] }, ambiguous: false, ambiguities: [], cycle: [] },
      frontiers: { c1: 'a' },
    })
    const board = buildChapterBoard(p, 'c1')
    expect(board.path.map((n) => n.id)).toEqual(['a', 'b'])
    expect(board.proposals).toHaveLength(2)
    expect(board.proposals[0].from?.id).toBe('a')
    expect(board.proposals[0].nodes.map((n) => n.id)).toEqual(['c1', 'c2'])
    expect(board.proposals[1].from).toBeNull()
    expect(board.proposals[1].nodes.map((n) => n.id)).toEqual(['l'])
    expect(board.discardedCount).toBe(1)
    expect(board.frontier?.id).toBe('a')
  })

  it('已确认却接不上路径的场景单独成组（orphan）', () => {
    const a = node({ id: 'a' })
    const orphan = node({ id: 'o', title: '被挤下路径', direction_state: 'approved' })
    const p = payload({ nodes: [a, orphan], path: ['a'], paths: { by_chapter: { c1: ['a'] }, ambiguous: false, ambiguities: [], cycle: [] } })
    const board = buildChapterBoard(p, 'c1')
    expect(board.path.map((n) => n.id)).toEqual(['a'])
    expect(board.proposals).toHaveLength(1)
    expect(board.proposals[0].orphan).toBe(true)
    expect(board.proposals[0].nodes.map((n) => n.id)).toEqual(['o'])
  })
})

describe('buildNodeVm', () => {
  it('可访问名称含标题、状态与路径位置；候选挂到节点', () => {
    const a = node({ id: 'a', title: '雨夜', summary: '司机回线路', participants: [{ name: '林尘' }, { name: '旧友' }, { name: '甲' }, { name: '乙' }] })
    const cand = { id: 'k', node_id: 'a', status: 'pending', revision: 1 } as StoryCandidate
    const p = payload({ nodes: [a], path: ['a'], paths: { by_chapter: { c1: ['a'] }, ambiguous: false, ambiguities: [], cycle: [] }, frontiers: { c1: 'a' }, candidates: [cand] })
    const vm = buildNodeVm(p, a, { currentId: 'a', chapterAmbiguousByChapter: {} })
    expect(vm.onPath).toBe(true)
    expect(vm.pathIndex).toBe(0)
    expect(vm.isCurrent).toBe(true)
    expect(vm.isFrontier).toBe(true)
    expect(vm.activeCandidate?.id).toBe('k')
    expect(vm.primary.key).toBe('handle_candidate')
    expect(vm.ariaLabel).toBe('雨夜，AI 草稿未收进正文，第 1 场')
    expect(vm.cast).toEqual(['林尘', '旧友', '甲', '乙'])
  })
})

describe('候选与对账', () => {
  it('activeCandidateFor 只认 generating/pending；latest 取任意最新', () => {
    const list = [
      { id: '1', node_id: 'a', status: 'applied' },
      { id: '2', node_id: 'a', status: 'pending' },
      { id: '3', node_id: 'a', status: 'generating' },
    ] as StoryCandidate[]
    expect(activeCandidateFor(list, 'a')?.id).toBe('2')
    expect(activeCandidateFor(list, 'b')).toBeNull()
    expect(latestCandidateFor(list, 'a')?.id).toBe('1')
  })
  it('reconcileSummary 三态', () => {
    expect(reconcileSummary(null)).toEqual({ status: 'unchecked', summary: '', message: '', changes: 0, degraded: false })
    expect(reconcileSummary({ reconcile: { status: 'degraded', message: '新增变化未检查' } } as StoryCandidate)).toMatchObject({ status: 'degraded', message: '新增变化未检查', degraded: true })
    const r = reconcileSummary({ reconcile: { status: 'checked', summary: '两人在雨里同行', changes: [{ evidence: 'x' }] } } as unknown as StoryCandidate)
    expect(r).toEqual({ status: 'checked', summary: '两人在雨里同行', message: '', changes: 1, degraded: false })
  })
  it('beatsOf 排除已放弃并按位置排', () => {
    const p = payload({ nodes: [
      node({ id: 's' }),
      { ...node({ id: 'b2', kind: 'beat', parent_id: 's', position: 1 }), direction_state: 'approved' } as StoryNode,
      { ...node({ id: 'b1', kind: 'beat', parent_id: 's', position: 0 }), direction_state: 'proposed' } as StoryNode,
      { ...node({ id: 'b3', kind: 'beat', parent_id: 's', position: 2 }), direction_state: 'discarded' } as StoryNode,
    ] })
    expect(beatsOf(p, 's').map((b) => b.id)).toEqual(['b1', 'b2'])
  })
  it('reviewNodes 只列需复核', () => {
    const p = payload({ nodes: [node({ id: 'a', content_state: 'needs_review' }), node({ id: 'b' })] })
    expect(reviewNodes(p, 'c1').map((n) => n.id)).toEqual(['a'])
  })
  it('describeGraphError 偏好服务端作者语言', () => {
    expect(describeGraphError({ message: '正文在候选生成后被修改过' })).toBe('正文在候选生成后被修改过')
    expect(describeGraphError({}, ' fallback ')).toBe(' fallback ')
    // 技术原文（异常类名/错误码/request_id）统一归类：402 余额不足点名模型；服务端作者语言原样
    const e402 = { message: "建议生成失败：APIStatusError: Error code: 402 - {'error': {'message': 'Insufficient Balance'}, 'request_id': 'abc'}（正式路径不变）", status: 502, code: 'proposal_failed' }
    expect(describeGraphError(e402, '回退', 'analysis')).toBe('模型服务账户余额不足，请充值或更换可用的分析模型后重试；当前故事内容没有改变')
    expect(describeGraphError({ message: '这一场还没有确认方向', status: 409, code: 'not_approved' })).toBe('这一场还没有确认方向')
    expect(describeGraphError({ message: '生成失败: RateLimitError: Error code: 429' })).toContain('额度')
    expect(describeCandidateError('生成异常：APIStatusError: Error code: 402 - Insufficient Balance', 'creative')).toContain('写作模型')
    expect(describeCandidateError('', 'creative')).toBe('模型没有写出正文，可以重试')
  })
})
