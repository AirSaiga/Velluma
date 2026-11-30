/**
 * 故事画布——「想开篇 / 想下一步」与「展开这一场」（AI 只产临时建议，不落图）。
 *
 * 守卫（设计 04 §4.1）：建议不写正式图、不改正文；作者选定/保留才经 changes 写入；
 * 切节点、切章或图结构版本变化后旧建议丢弃；建议失败不影响正文与亲笔写作
 * （错误作者语言、可重试或自己添加）。
 */
import { computed, ref } from 'vue'
import type { ChangeOperation, ExpansionBeat, NextScenesResult, ProposalCandidate, SceneExpansionResult, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import { describeGraphError } from '../engine/graph'
import type { StoryGraphState } from './useStoryGraph'

export function useStoryProposals(state: StoryGraphState, api = storyGraphApi) {
  const nextResult = ref<NextScenesResult | null>(null)
  const expansion = ref<SceneExpansionResult | null>(null)
  const expansionNodeId = ref<string | null>(null)
  const busyNext = ref(false)
  const busyExpand = ref(false)
  const error = ref<string | null>(null)
  const stale = ref(false)

  /** 建议是否仍对得上当前结构（版本变化/切章即过期） */
  const nextStale = computed(
    () => !!nextResult.value && (nextResult.value.graph_revision !== state.revision.value || nextResult.value.chapter_id !== state.currentChapterId.value),
  )
  // 展开属于「提出时那一场」：工作区切到别的场就只对那一场显示（不是破坏性过期，切回来仍在）
  const expansionStale = computed(
    () => !!expansion.value && (expansion.value.graph_revision !== state.revision.value || expansionNodeId.value !== state.currentNodeId.value),
  )

  function invalidate() {
    nextResult.value = null
    expansion.value = null
    expansionNodeId.value = null
  }

  async function proposeNext(input: { instruction?: string; anchorNodeId?: string | null; count?: number } = {}): Promise<NextScenesResult | null> {
    if (!state.graphId.value || busyNext.value) return null
    const token = state.epoch.begin()
    const chapterId = state.currentChapterId.value
    busyNext.value = true
    error.value = null
    stale.value = false
    try {
      const out = await api.proposeNextScenes(state.graphId.value, {
        chapter_id: chapterId ?? undefined,
        anchor_node_id: input.anchorNodeId ?? undefined,
        instruction: input.instruction?.trim() || undefined,
        count: input.count ?? 3,
      })
      if (!state.epoch.isCurrent(token) || chapterId !== state.currentChapterId.value) {
        stale.value = true
        return null
      }
      if (out.graph_revision !== state.revision.value) stale.value = true
      nextResult.value = out
      return out
    } catch (e) {
      if (!state.epoch.isCurrent(token)) return null
      error.value = describeGraphError(e, undefined, 'analysis')
      return null
    } finally {
      busyNext.value = false
    }
  }

  async function proposeExpansion(node: StoryNode, input: { instruction?: string } = {}): Promise<SceneExpansionResult | null> {
    if (!state.graphId.value || busyExpand.value) return null
    const token = state.epoch.begin()
    busyExpand.value = true
    error.value = null
    try {
      const out = await api.proposeSceneExpansion(state.graphId.value, { node_id: node.id, instruction: input.instruction?.trim() || undefined })
      if (!state.epoch.isCurrent(token)) return null
      expansion.value = out
      expansionNodeId.value = node.id
      return out
    } catch (e) {
      if (!state.epoch.isCurrent(token)) return null
      error.value = describeGraphError(e, undefined, 'analysis')
      return null
    } finally {
      busyExpand.value = false
    }
  }

  /** 作者明确「保留建议」：写为 proposed 节点（不接正式路径、不改正文） */
  async function keepAsProposed(candidates: ProposalCandidate[], chapterId: string): Promise<boolean> {
    const ops: ChangeOperation[] = candidates.map((c, i) => ({
      op: 'add_node',
      node: {
        client_id: `keep-${i}`,
        title: c.title,
        summary: c.summary,
        change: c.change ?? undefined,
        goal: c.goal ?? undefined,
        participants: c.participants,
        chapter_id: chapterId,
        direction_state: 'proposed',
        origin: 'ai',
      },
    }))
    const out = await state.applyChanges(ops)
    return !!out
  }

  /** 选定一个候选：建为场景并接到出发场之后（作者确认方向） */
  async function approveCandidate(c: ProposalCandidate, chapterId: string, fromNodeId?: string | null): Promise<boolean> {
    const ops: ChangeOperation[] = [
      {
        op: 'add_node',
        node: {
          client_id: 'pick',
          title: c.title,
          summary: c.summary,
          change: c.change ?? undefined,
          goal: c.goal ?? undefined,
          participants: c.participants,
          chapter_id: chapterId,
          direction_state: 'proposed',
          origin: 'ai',
        },
      },
      { op: 'approve_next', node_id: 'pick', from_node_id: fromNodeId ?? undefined },
    ]
    const out = await state.applyChanges(ops)
    if (out) {
      nextResult.value = null
      return true
    }
    return false
  }

  /** 作者自己写一个下一步（不经 AI） */
  async function addOwnScene(input: { title: string; summary: string; change?: string; chapterId: string; approve: boolean; fromNodeId?: string | null }): Promise<boolean> {
    const ops: ChangeOperation[] = [
      { op: 'add_node', node: { client_id: 'own', title: input.title, summary: input.summary, change: input.change, chapter_id: input.chapterId, direction_state: 'proposed', origin: 'author' } },
    ]
    if (input.approve) ops.push({ op: 'approve_next', node_id: 'own', from_node_id: input.fromNodeId ?? undefined })
    const out = await state.applyChanges(ops)
    return !!out
  }

  /** 确认一个建议场的方向：approved + 接到出发场（缺省 = 章创作前沿）之后 */
  async function confirmDirection(node: StoryNode, fromNodeId?: string | null): Promise<boolean> {
    const ops: ChangeOperation[] = [{ op: 'approve_next', node_id: node.id, from_node_id: fromNodeId ?? undefined }]
    const out = await state.applyChanges(ops)
    return !!out
  }

  /** 场景层：保留为建议（proposed 内部节点）；写这一场时由调用方把确认后的 beats 传给候选请求 */
  async function keepExpansion(node: StoryNode, beats: ExpansionBeat[]): Promise<boolean> {
    const ops: ChangeOperation[] = beats.map((b, i) => ({
      op: 'add_node',
      node: {
        client_id: `beat-${i}`,
        kind: 'beat',
        parent_id: node.id,
        beat_kind: b.kind,
        title: b.title,
        summary: b.summary,
        participants: b.participants,
        visual: b.visual ?? undefined,
        direction_state: 'proposed',
        origin: 'ai',
      },
    }))
    const out = await state.applyChanges(ops)
    if (out) expansion.value = null
    return !!out
  }

  return {
    nextResult, expansion, expansionNodeId, busyNext, busyExpand, error, stale,
    nextStale, expansionStale, invalidate, proposeNext, proposeExpansion,
    keepAsProposed, approveCandidate, addOwnScene, confirmDirection, keepExpansion,
  }
}

export type StoryProposalsApi = ReturnType<typeof useStoryProposals>
