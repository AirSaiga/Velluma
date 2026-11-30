/**
 * 当前场步骤进度与三种写作范围纯函数对拍
 * （设计 docs/design/story-canvas-scene-progression.md §5/§6/§10）。
 *
 * 锁：approved 连续前缀 / 当前步 / 剩余步骤；accepted 步骤锁定；
 * 三种范围可用性与作者语言原因；候选范围（旧候选按整场）；范围化文案。
 */
import { describe, expect, it } from 'vitest'
import type { NodeText, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'
import {
  acceptedPrefix, applyLabel, applyNotice, approvedBeats, buildProgression, candidateRevisionKind,
  candidateTargetIds, candidateTitle, currentBeat, progressSummary, remainingBeats, reviseLabel, scopeOfCandidate,
  scopeStageLabel, stepNumberOfTarget, stepProgressNote,
} from '../engine/progression'

function scene(p: Partial<StoryNode> = {}): StoryNode {
  return {
    id: 's1', kind: 'scene', chapter_id: 'c1', parent_id: null, title: '雨夜',
    direction_state: 'approved', content_state: 'empty', revision: 1, position: 0,
    summary: '他回到旧线路', change: '决定再开一班', participants: [{ name: '林尘' }], ...p,
  } as StoryNode
}
function beat(id: string, position: number, p: Partial<StoryNode> = {}): StoryNode {
  return {
    id, kind: 'beat', chapter_id: 'c1', parent_id: 's1', title: id,
    direction_state: 'approved', content_state: 'empty', revision: 1, position, ...p,
  } as StoryNode
}
const text = (chars: number, status = 'ok'): NodeText => ({ node_id: 's1', status, chars } as NodeText)
function cand(scope: 'scene' | 'beat' | 'remaining', status = 'pending', targets: string[] = []): StoryCandidate {
  return {
    id: 'k', node_id: 's1', mode: scope === 'scene' ? 'write' : `write_${scope}`, revision: 1, status,
    structure_snapshot: { writing_scope: scope, target_beat_ids: targets },
  } as unknown as StoryCandidate
}
const emptyInput = (p: Partial<Parameters<typeof buildProgression>[0]> = {}) => ({
  node: scene(), beats: [] as StoryNode[], candidate: null, nodeText: null, frontier: true,
  chapterAmbiguous: false, ...p,
})

describe('步骤序列', () => {
  it('只认 approved 并按 position 排序；discarded 永不参与', () => {
    const beats = [beat('b3', 2), beat('b1', 0), beat('b2', 1, { direction_state: 'discarded' })]
    expect(approvedBeats(beats).map((b) => b.id)).toEqual(['b1', 'b3'])
  })

  it('accepted 前缀在中途未确认处截止；当前步与剩余步骤一致', () => {
    const beats = [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1), beat('b3', 2, { content_state: 'accepted' })]
    expect(acceptedPrefix(beats).map((b) => b.id)).toEqual(['b1'])
    expect(currentBeat(beats)?.id).toBe('b2')
    expect(remainingBeats(beats).map((b) => b.id)).toEqual(['b2', 'b3'])
  })

  it('全部写完：当前步为空、剩余为空', () => {
    const beats = [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1, { content_state: 'accepted' })]
    expect(currentBeat(beats)).toBeNull()
    expect(remainingBeats(beats)).toEqual([])
  })
})

describe('进度摘要', () => {
  it('全部完成后显示已写完，不虚构第 N+1/N 步', () => {
    const beats = [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1, { content_state: 'accepted' })]
    const done = buildProgression(emptyInput({ node: scene({ content_state: 'draft' }), beats, nodeText: text(100) }))
    expect(done.currentNumber).toBe(3)
    expect(progressSummary(done)).toBe('2 步已写完')
    expect(progressSummary(done)).not.toContain('3/2')
    const partial = buildProgression(emptyInput({
      node: scene({ content_state: 'draft' }), nodeText: text(60),
      beats: [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1)],
    }))
    expect(progressSummary(partial)).toBe('第 2/2 步')
    expect(progressSummary(buildProgression(emptyInput({ beats: [beat('b1', 0)] })))).toBe('1 步')
  })
})

describe('候选范围', () => {
  it('读 structure_snapshot 的 writing_scope / target_beat_ids / revision_kind', () => {
    const c = cand('beat', 'pending', ['b2'])
    ;(c.structure_snapshot as Record<string, unknown>).revision_kind = 'rewrite'
    expect(scopeOfCandidate(c)).toBe('beat')
    expect(candidateTargetIds(c)).toEqual(['b2'])
    expect(candidateRevisionKind(c)).toBe('rewrite')
    expect(stepNumberOfTarget([beat('b1', 0), beat('b2', 1)], c)).toBe(2)
  })

  it('旧候选没有 writing_scope → 一律按整场解释', () => {
    const legacy = { id: 'k', mode: 'write', status: 'pending', structure_snapshot: { apply_mode: 'write' } } as unknown as StoryCandidate
    expect(scopeOfCandidate(legacy)).toBe('scene')
    expect(candidateTargetIds(legacy)).toEqual([])
    expect(candidateRevisionKind(legacy)).toBeNull()
    expect(scopeOfCandidate(null)).toBe('scene')
  })
})

describe('buildProgression 状态与可用性', () => {
  it('纵向步骤状态：已写 / 当前步 / 草稿待处理 / 正在写 / 未写', () => {
    const beats = [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1), beat('b3', 2)]
    const view = buildProgression(emptyInput({
      node: scene({ content_state: 'draft' }), beats, nodeText: text(80), candidate: cand('beat', 'pending', ['b2']),
    }))
    expect(view.steps.map((s) => s.status)).toEqual(['written', 'pending', 'unwritten'])
    expect(view.steps[0].locked).toBe(true)
    expect(view.steps[1].label).toBe('草稿待处理')
    expect(view.current?.id).toBe('b2')
    expect(view.hasProgress).toBe(true)
    expect(view.trusted).toBe(true)
    const generating = buildProgression(emptyInput({
      node: scene({ content_state: 'draft' }), beats, nodeText: text(80), candidate: cand('beat', 'generating', ['b2']),
    }))
    expect(generating.steps[1].status).toBe('generating')
    expect(generating.steps[1].label).toBe('正在写')
  })

  it('进度不可信：有 accepted 步骤但正文没有唯一非空场景块 → 阻断生成/确认，可显式修复', () => {
    const beats = [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1)]
    for (const nt of [null, text(0), text(10, 'missing')]) {
      const view = buildProgression(emptyInput({ node: scene({ content_state: 'draft' }), beats, nodeText: nt }))
      expect(view.trusted).toBe(false)
      expect(view.canWriteStep).toBe(false)
      expect(view.canWriteRemaining).toBe(false)
      expect(view.canAcceptBeat).toBe(false)
      expect(view.stepHint).toContain('重新确认')
    }
    const restored = buildProgression(emptyInput({ node: scene({ content_state: 'draft' }), beats, nodeText: text(60) }))
    expect(restored.trusted).toBe(true)
    expect(restored.canWriteStep).toBe(true)
    expect(restored.canWriteRemaining).toBe(true)
    expect(restored.canAcceptBeat).toBe(true)
  })

  it('三种范围按状态出现：空场有步骤可整场/当前步；部分完成可剩余；全部完成不再生成', () => {
    const empty = buildProgression(emptyInput({ beats: [beat('b1', 0), beat('b2', 1)] }))
    expect(empty.canWriteScene).toBe(true)
    expect(empty.canWriteStep).toBe(true)
    expect(empty.canWriteRemaining).toBe(false)
    expect(empty.remainingHint).toContain('还没有已确认写完的步骤')

    const partial = buildProgression(emptyInput({
      node: scene({ content_state: 'draft' }), beats: [beat('b1', 0, { content_state: 'accepted' }), beat('b2', 1)],
      nodeText: text(100),
    }))
    expect(partial.canWriteScene).toBe(false)
    expect(partial.canWriteStep).toBe(true)
    expect(partial.canWriteRemaining).toBe(true)

    const done = buildProgression(emptyInput({
      node: scene({ content_state: 'draft' }), beats: [beat('b1', 0, { content_state: 'accepted' })], nodeText: text(100),
    }))
    expect(done.allDone).toBe(true)
    expect(done.current).toBeNull()
    expect(done.canWriteStep).toBe(false)
    expect(done.canWriteRemaining).toBe(false)
    expect(done.canAcceptBeat).toBe(false)
    expect(done.stepHint).toContain('认可这一场')
    expect(done.sceneHint).toContain('直接在正文里修改')
    expect(done.sceneHint).not.toContain('用「重写」')
  })

  it('场景已认可 / 未确认方向 / 非前沿 / 章节顺序歧义 / 有在飞候选时都给出原因', () => {
    const accepted = buildProgression(emptyInput({ node: scene({ content_state: 'accepted' }), beats: [beat('b1', 0)] }))
    expect(accepted.canWriteScene).toBe(false)
    expect(accepted.canWriteStep).toBe(false)
    expect(accepted.stepHint).toContain('已经认可')

    const proposed = buildProgression(emptyInput({ node: scene({ direction_state: 'proposed' }), beats: [beat('b1', 0)] }))
    expect(proposed.canWriteScene).toBe(false)
    expect(proposed.canWriteStep).toBe(false)
    expect(proposed.canAcceptBeat).toBe(false)

    const notFrontier = buildProgression(emptyInput({ beats: [beat('b1', 0)], frontier: false }))
    expect(notFrontier.canWriteScene).toBe(false)
    expect(notFrontier.sceneHint).toContain('前面的场还没写')
    expect(notFrontier.canWriteStep).toBe(false)

    const ambiguous = buildProgression(emptyInput({ beats: [beat('b1', 0)], chapterAmbiguous: true }))
    expect(ambiguous.sceneHint).toContain('顺序还不明确')

    const busy = buildProgression(emptyInput({ beats: [beat('b1', 0)], candidate: cand('beat', 'pending', ['b1']) }))
    expect(busy.canWriteScene).toBe(false)
    expect(busy.canWriteStep).toBe(false)
    expect(busy.stepHint).toContain('还有草稿没处理')
  })
})

describe('范围化文案', () => {
  it('候选标题 / 采纳 / 修订 / 生成阶段都说明真实范围', () => {
    const approved = [beat('b1', 0), beat('b2', 1)]
    expect(candidateTitle(cand('scene'), approved)).toBe('AI 写的整场草稿')
    expect(candidateTitle(cand('beat', 'pending', ['b2']), approved)).toBe('第 2 步草稿')
    expect(candidateTitle(cand('remaining', 'pending', ['b2']), approved)).toBe('剩余步骤草稿')
    expect(candidateTitle(null, approved)).toBe('')

    expect(applyLabel(cand('scene'))).toBe('把草稿收进正文')
    expect(applyLabel(cand('beat'))).toBe('把这一步收进正文')
    expect(applyLabel(cand('remaining'))).toBe('把剩余草稿收进正文')
    expect(reviseLabel(cand('beat'), 'rewrite')).toBe('重写这一步')
    expect(reviseLabel(cand('remaining'), 'tighten')).toBe('加快节奏（剩余步骤）')
    expect(reviseLabel(cand('scene'), 'expand')).toBe('放慢节奏')

    expect(scopeStageLabel('beat', null)).toBe('AI 正在写这一步，写完会停下')
    expect(scopeStageLabel('remaining', 'reconcile')).toContain('检查剩余草稿')
    expect(scopeStageLabel('scene', 'compress')).toContain('删减到合适长度')
    expect(applyNotice(cand('beat'))).toBe('这一步已收进正文；下一步由你决定')
    expect(applyNotice(cand('remaining'))).toBe('剩余草稿已收进正文；请通读后认可这一场')
    expect(stepProgressNote()).toContain('不会识别或改动正文里的对应段落')
  })
})
