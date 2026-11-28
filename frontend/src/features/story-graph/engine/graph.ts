/**
 * 故事画布 engine：图 → 视图模型的纯函数（无 IO；测试对拍面）。
 *
 * 契约（设计 01 §4 状态组合 / 02 §6.3 主行动随状态变化）：
 * - 方向与正文分开判断：建议/已确认/已放弃/被替换 × 未写/亲笔草稿/已写/需复核；
 * - 候选分支 = proposed 节点 + proposed 边，不进正式路径；正式路径由服务端推导
 *   （paths.by_chapter），前端只消费；
 * - 唯一主行动：空作品→形成起点；建议→确认方向；已确认未写→写这一场/亲手写；
 *   有候选→查看并处理正文；已写→想下一步；需复核→查看影响；正在写→取消；
 * - 上屏只用作者语言（建议/已确认/待写/正在写这一场/候选，尚未收下/已写/需复核）。
 */
import type {
  BeatKind,
  CandidateStatus,
  ContentState,
  DirectionState,
  GraphPayload,
  StoryCandidate,
  StoryEdge,
  StoryNode,
} from '../../../services/api/domain/storyGraph.api'
import { describeErrorText, type GenerationLane } from '../../../shared/utils/errorText'

export const BEAT_KIND_LABELS: Record<string, string> = {
  plot: '推进',
  reaction: '反应',
  atmosphere: '氛围',
  transition: '过渡',
}

export const DIRECTION_LABELS: Record<string, string> = {
  proposed: '建议',
  approved: '已确认',
  discarded: '已放弃',
  superseded: '被替换',
}

export const CONTENT_LABELS: Record<string, string> = {
  empty: '未写',
  draft: '亲笔草稿',
  accepted: '已写',
  needs_review: '需复核',
}

export const CANDIDATE_STATUS_LABELS: Record<string, string> = {
  generating: 'AI 正在写这一场',
  pending: 'AI 草稿未收进正文',
  failed: '生成失败',
  interrupted: '生成中断',
  cancelled: '已取消',
  applied: '已收下',
  discarded: '已放弃',
}

export const MODE_LABELS: Record<string, string> = {
  write: '让 AI 写这一场',
  tighten: '加快节奏',
  expand: '放慢节奏',
  rewrite: '重写这一场',
}

export type BadgeKind =
  | 'suggestion' | 'confirmed' | 'writing' | 'candidate' | 'written' | 'review' | 'discarded' | 'handwritten'

export type PrimaryActionKey =
  | 'form_start' | 'approve' | 'write' | 'handwrite' | 'handle_candidate' | 'next' | 'review' | 'cancel' | 'none'

export interface PrimaryAction {
  key: PrimaryActionKey
  label: string
  hint?: string
}

export interface NodeVm {
  node: StoryNode
  badge: BadgeKind
  statusLabel: string
  cast: string[]
  onPath: boolean
  pathIndex: number
  isCurrent: boolean
  isFrontier: boolean
  activeCandidate: StoryCandidate | null
  primary: PrimaryAction
  /** 可访问名称：标题 + 状态 + 所在路径 */
  ariaLabel: string
}

export interface ChapterBoard {
  chapterId: string
  path: StoryNode[]
  /** 候选分支：按出发场分组（接在某场之后）；未接线的归到“未接线”；orphan = 已确认却不在路径上 */
  proposals: Array<{ from: StoryNode | null; nodes: StoryNode[]; orphan?: boolean }>
  discardedCount: number
  ambiguous: boolean
  frontier: StoryNode | null
}

export function nodeMap(payload: GraphPayload | null): Map<string, StoryNode> {
  const m = new Map<string, StoryNode>()
  for (const n of payload?.nodes ?? []) m.set(n.id, n)
  return m
}

export function edgeMap(payload: GraphPayload | null): Map<string, StoryEdge> {
  const m = new Map<string, StoryEdge>()
  for (const e of payload?.edges ?? []) m.set(e.id, e)
  return m
}

export function sceneNodes(payload: GraphPayload | null, chapterId: string | null | undefined): StoryNode[] {
  return (payload?.nodes ?? []).filter(
    (n) => n.kind === 'scene' && (chapterId === undefined || n.chapter_id === (chapterId ?? null)),
  )
}

/** 场景层内部节点：排除已放弃/被替换，按位置排 */
export function beatsOf(payload: GraphPayload | null, sceneId: string): StoryNode[] {
  return (payload?.nodes ?? [])
    .filter((n) => n.kind === 'beat' && n.parent_id === sceneId && (n.direction_state === 'approved' || n.direction_state === 'proposed'))
    .sort((a, b) => (a.position ?? 0) - (b.position ?? 0) || (a.created_at ?? '').localeCompare(b.created_at ?? ''))
}

export function approvedBeats(payload: GraphPayload | null, sceneId: string): StoryNode[] {
  return beatsOf(payload, sceneId).filter((b) => b.direction_state === 'approved')
}

export function activeCandidateFor(candidates: StoryCandidate[] | undefined, nodeId: string): StoryCandidate | null {
  const hits = (candidates ?? []).filter(
    (c) => c.node_id === nodeId && (c.status === 'generating' || c.status === 'pending'),
  )
  return hits[0] ?? null
}

export function latestCandidateFor(candidates: StoryCandidate[] | undefined, nodeId: string): StoryCandidate | null {
  const hits = (candidates ?? []).filter((c) => c.node_id === nodeId)
  return hits[0] ?? null
}

export function castOf(node: StoryNode): string[] {
  const out: string[] = []
  for (const p of node.participants ?? []) {
    const name = (p?.name ?? '').trim()
    if (name && !out.includes(name)) out.push(name)
  }
  return out
}

export interface BadgeInput {
  hasActiveCandidate: boolean
  generating: boolean
}

/** 状态不能只靠颜色：形态由 kind 决定，文字由 statusLabel 决定 */
export function badgeOf(node: StoryNode, input: BadgeInput): { badge: BadgeKind; label: string } {
  const dir = node.direction_state as DirectionState
  const content = node.content_state as ContentState
  if (dir === 'discarded') return { badge: 'discarded', label: DIRECTION_LABELS.discarded }
  if (dir === 'superseded') return { badge: 'discarded', label: DIRECTION_LABELS.superseded }
  if (input.generating) return { badge: 'writing', label: CANDIDATE_STATUS_LABELS.generating }
  if (dir === 'proposed') return { badge: 'suggestion', label: DIRECTION_LABELS.proposed }
  if (input.hasActiveCandidate) return { badge: 'candidate', label: CANDIDATE_STATUS_LABELS.pending }
  if (content === 'needs_review') return { badge: 'review', label: CONTENT_LABELS.needs_review }
  if (content === 'accepted') return { badge: 'written', label: CONTENT_LABELS.accepted }
  if (content === 'draft') return { badge: 'handwritten', label: CONTENT_LABELS.draft }
  return { badge: 'confirmed', label: '待写' }
}

export interface PrimaryInput {
  hasActiveCandidate: boolean
  generating: boolean
  isFrontier: boolean
  hasText: boolean
  chapterAmbiguous: boolean
  graphEmpty: boolean
  /** 已确认却不在正式路径上（接不上前一场） */
  offPath?: boolean
}

/** 唯一主行动随状态变化（设计 02 §6.3） */
export function primaryActionOf(node: StoryNode, input: PrimaryInput): PrimaryAction {
  const dir = node.direction_state as DirectionState
  const content = node.content_state as ContentState
  if (input.generating) return { key: 'cancel', label: '取消这次生成' }
  if (dir === 'discarded' || dir === 'superseded') return { key: 'none', label: '' }
  if (dir === 'proposed') return { key: 'approve', label: '确认这个方向', hint: '确认后 AI 才会写这一场' }
  if (input.offPath) return { key: 'approve', label: '接到路径上', hint: '这一场已确认，但还没接在前一场之后' }
  if (content === 'needs_review') return { key: 'review', label: '查看影响' }
  if (input.hasActiveCandidate) return { key: 'handle_candidate', label: '查看并处理正文' }
  if (content === 'empty') {
    if (input.chapterAmbiguous) return { key: 'review', label: '先明确先后', hint: '这一章的场景顺序还不明确' }
    return { key: 'write', label: '写这一场', hint: input.isFrontier ? undefined : '前面的场还没写' }
  }
  return { key: 'next', label: '想下一步' }
}

export function buildNodeVm(
  payload: GraphPayload,
  node: StoryNode,
  opts: { currentId: string | null; chapterAmbiguousByChapter: Record<string, boolean> },
): NodeVm {
  const chapterId = node.chapter_id ?? ''
  const chapterPath = payload.paths.by_chapter[chapterId] ?? []
  const pathIndex = chapterPath.indexOf(node.id)
  const active = activeCandidateFor(payload.candidates, node.id)
  const generating = active?.status === 'generating'
  const { badge, label } = badgeOf(node, { hasActiveCandidate: !!active && !generating, generating })
  const hasText = node.content_state === 'accepted' || node.content_state === 'draft' || node.content_state === 'needs_review'
  const primary = primaryActionOf(node, {
    hasActiveCandidate: !!active && !generating,
    generating,
    isFrontier: payload.frontiers[chapterId] === node.id,
    hasText,
    chapterAmbiguous: opts.chapterAmbiguousByChapter[chapterId] ?? false,
    graphEmpty: payload.nodes.length === 0,
    offPath: pathIndex < 0 && node.direction_state === 'approved',
  })
  const pathDesc = pathIndex >= 0 ? `第 ${pathIndex + 1} 场` : '未接进路径'
  return {
    node,
    badge,
    statusLabel: label,
    cast: castOf(node),
    onPath: pathIndex >= 0,
    pathIndex,
    isCurrent: opts.currentId === node.id,
    isFrontier: payload.frontiers[chapterId] === node.id,
    activeCandidate: active,
    primary,
    ariaLabel: `${node.title || '无题场景'}，${label}，${pathDesc}`,
  }
}

/** 一章的作品层画布：正式路径 + 候选分支（按出发场分组） */
export function buildChapterBoard(payload: GraphPayload, chapterId: string): ChapterBoard {
  const pathIds = payload.paths.by_chapter[chapterId] ?? []
  const byId = nodeMap(payload)
  const path = pathIds.map((id) => byId.get(id)).filter((n): n is StoryNode => !!n)
  const pathSet = new Set(pathIds)
  const proposals: ChapterBoard['proposals'] = []
  const unattached: StoryNode[] = []
  let discardedCount = 0
  const scenes = sceneNodes(payload, chapterId)
  const outgoing = new Map<string, StoryEdge[]>()
  for (const e of payload.edges) {
    if (e.kind !== 'sequence') continue
    const list = outgoing.get(e.source_node_id) ?? []
    list.push(e)
    outgoing.set(e.source_node_id, list)
  }
  for (const n of scenes) {
    if (n.direction_state === 'discarded' || n.direction_state === 'superseded') {
      discardedCount += 1
      continue
    }
    if (n.direction_state === 'approved') continue
    // 建议场：看是否有 proposed 边接到某场之后
    let from: StoryNode | null = null
    for (const e of payload.edges) {
      if (e.target_node_id === n.id && e.kind === 'sequence' && pathSet.has(e.source_node_id)) {
        const src = byId.get(e.source_node_id)
        if (src) {
          from = src
          break
        }
      }
    }
    if (from) {
      const group = proposals.find((g) => g.from?.id === from!.id)
      if (group) group.nodes.push(n)
      else proposals.push({ from, nodes: [n] })
    } else {
      unattached.push(n)
    }
  }
  if (unattached.length) proposals.push({ from: null, nodes: unattached })
  // 已确认却接不上路径的场景（如被改向挤下路径的下游）：单独一组，主行动是「接到路径上」
  const orphan = scenes.filter((n) => n.direction_state === 'approved' && !pathSet.has(n.id))
  if (orphan.length) proposals.push({ from: null, nodes: orphan, orphan: true })
  proposals.sort((a, b) => {
    // 按出发场在路径上的位置排；未接线的归最后
    const ia = a.from ? pathIds.indexOf(a.from.id) : Number.POSITIVE_INFINITY
    const ib = b.from ? pathIds.indexOf(b.from.id) : Number.POSITIVE_INFINITY
    return ia - ib
  })
  const frontierId = payload.frontiers[chapterId] ?? null
  return {
    chapterId,
    path,
    proposals,
    discardedCount,
    ambiguous: payload.paths.by_chapter[chapterId] ? (payload.chapters.find((c) => c.id === chapterId)?.ambiguous ?? false) : false,
    frontier: frontierId ? byId.get(frontierId) ?? null : null,
  }
}

export function chapterAmbiguities(payload: GraphPayload): Record<string, boolean> {
  const out: Record<string, boolean> = {}
  for (const c of payload.chapters) out[c.id] = !!c.ambiguous
  return out
}

/** 空作品的主行动：形成起点 / 亲手写（二者主次由调用方按默认模式定） */
export function emptyGraphPrimary(hasPremise: boolean): { key: 'form_start' | 'approve'; label: string } {
  return hasPremise
    ? { key: 'form_start', label: '从一个念头形成起点' }
    : { key: 'approve', label: '先写下这个故事的念头' }
}

/** 错误码 → 作者语言（服务端 message 已是作者语言时原样；带异常类名/错误码/request_id 的技术原文
 *  统一过 formatGenerationError——402 余额不足要说「换可用的分析/写作模型」，不裸 APIStatusError）。
 *  lane：这次任务属于哪一路模型（想下一步/对账/展开 = analysis；写这一场/修订 = creative）。 */
export function describeGraphError(e: unknown, fallback = '操作没有完成，可以重试', lane?: GenerationLane): string {
  const err = e as { message?: string; status?: number; code?: string } | null
  return describeErrorText(err?.message, fallback, { lane })
}

/** 候选失败原因上屏：候选行里存的是后端异常兜底原文（生成异常：APIStatusError…），按写作模型口径归类 */
export function describeCandidateError(raw: string | null | undefined, lane: GenerationLane = 'creative'): string {
  return describeErrorText(raw, '模型没有写出正文，可以重试', { lane })
}

/** 候选对账的上屏摘要：status 三态（unchecked 尚未对账 / checked 已对账 / degraded 未检查），
 *  summary 为「这一场实际发生了什么」短摘要，message 为降级时作者可读说明 */
export function reconcileSummary(c: StoryCandidate | null | undefined): {
  status: 'unchecked' | 'checked' | 'degraded'
  summary: string
  message: string
  changes: number
  degraded: boolean
} {
  const r = c?.reconcile
  if (!r || r.status === 'unchecked') return { status: 'unchecked', summary: '', message: '', changes: 0, degraded: false }
  if (r.status === 'degraded') return { status: 'degraded', summary: '', message: r.message || '新增变化未检查', changes: 0, degraded: true }
  return { status: 'checked', summary: r.summary || '已对账，未发现节点之外的重要变化', message: '', changes: r.changes?.length ?? 0, degraded: false }
}

/** 需复核节点清单（本章） */
export function reviewNodes(payload: GraphPayload, chapterId: string): StoryNode[] {
  return sceneNodes(payload, chapterId).filter((n) => n.content_state === 'needs_review')
}

export function beatKindLabel(kind?: string | null): string {
  return BEAT_KIND_LABELS[kind ?? 'plot'] ?? BEAT_KIND_LABELS.plot
}

export function isLiveCandidate(status?: CandidateStatus | string): boolean {
  return status === 'generating' || status === 'pending'
}

export { MODE_LABELS as CANDIDATE_MODE_LABELS }
