/**
 * 当前场步骤进度与三种写作范围（纯函数，无 IO；测试对拍面）。
 *
 * 设计 docs/design/story-canvas-scene-progression.md §5/§6/§10：
 * - 步骤进度 = approved 步骤的 content_state 连续前缀；当前步 = 第一个未 accepted；
 * - 三种写作范围 scene / beat / remaining 的可用性、作者语言原因、候选范围文案；
 * - 候选的 structure_snapshot 是范围唯一来源；旧候选（无 writing_scope）按整场解释；
 * - 本模块只做推导与文案，不发起请求、不伪造步骤与正文的段落映射。
 */
import type { NodeText, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'

export type WritingScope = 'scene' | 'beat' | 'remaining'
export type StepStatus = 'written' | 'current' | 'pending' | 'generating' | 'unwritten' | 'needs_review' | 'suggested'

export interface CandidateScopeSnapshot {
  writing_scope?: string | null
  target_beat_ids?: string[] | null
  base_beat_revisions?: Record<string, number> | null
  revision_kind?: string | null
  apply_mode?: string | null
}

export interface StepItem {
  beat: StoryNode
  index: number
  status: StepStatus
  label: string
  current: boolean
  /** accepted 步骤：普通编辑 / 删除 / 重排由服务端拒绝，前端只提示 */
  locked: boolean
}

export interface ProgressionView {
  steps: StepItem[]
  approved: StoryNode[]
  acceptedCount: number
  current: StoryNode | null
  remaining: StoryNode[]
  hasProgress: boolean
  allDone: boolean
  total: number
  /** 当前步的 1-based 序号（全部完成时 = 总步数 + 1） */
  currentNumber: number
  /** 正文与步骤进度是否可信（有已确认步骤却没有唯一非空正文 → 不可信） */
  trusted: boolean
  candidateScope: WritingScope | null
  candidateTargetIds: string[]
  canWriteScene: boolean
  sceneHint: string
  canWriteStep: boolean
  stepHint: string
  canWriteRemaining: boolean
  remainingHint: string
  canAcceptBeat: boolean
  acceptHint: string
}

export interface ProgressionInput {
  node: StoryNode
  /** 当前场内部节点（可含 proposed；本函数只认 approved） */
  beats: StoryNode[]
  candidate: StoryCandidate | null
  nodeText: NodeText | null
  frontier: boolean
  chapterAmbiguous?: boolean
}

// ============================================================
// 序列
// ============================================================

function beatOrder(a: StoryNode, b: StoryNode): number {
  return (a.position ?? 0) - (b.position ?? 0)
    || (a.created_at ?? '').localeCompare(b.created_at ?? '')
    || a.id.localeCompare(b.id)
}

export function approvedBeats(beats: StoryNode[]): StoryNode[] {
  return beats.filter((b) => b.kind === 'beat' && b.direction_state === 'approved').slice().sort(beatOrder)
}

/** 进度是前缀语义：中途出现未确认就截止，不把后面的 accepted 当作已完成。 */
export function acceptedPrefix(beats: StoryNode[]): StoryNode[] {
  const out: StoryNode[] = []
  for (const b of approvedBeats(beats)) {
    if (b.content_state !== 'accepted') break
    out.push(b)
  }
  return out
}

export function currentBeat(beats: StoryNode[]): StoryNode | null {
  for (const b of approvedBeats(beats)) {
    if (b.content_state !== 'accepted') return b
  }
  return null
}

export function remainingBeats(beats: StoryNode[]): StoryNode[] {
  const ordered = approvedBeats(beats)
  const current = currentBeat(beats)
  if (!current) return []
  return ordered.slice(ordered.findIndex((b) => b.id === current.id))
}

// ============================================================
// 候选范围
// ============================================================

export function scopeOfCandidate(candidate: StoryCandidate | null): WritingScope {
  const snap = (candidate?.structure_snapshot ?? null) as CandidateScopeSnapshot | null
  const scope = String(snap?.writing_scope ?? '')
  if (scope === 'beat' || scope === 'remaining') return scope
  // 旧候选没有 writing_scope：一律按整场解释（不把旧整场候选误当单步）
  return 'scene'
}

export function candidateTargetIds(candidate: StoryCandidate | null): string[] {
  const snap = (candidate?.structure_snapshot ?? null) as CandidateScopeSnapshot | null
  return Array.isArray(snap?.target_beat_ids) ? snap!.target_beat_ids.map(String) : []
}

export function candidateRevisionKind(candidate: StoryCandidate | null): 'rewrite' | 'tighten' | 'expand' | null {
  const snap = (candidate?.structure_snapshot ?? null) as CandidateScopeSnapshot | null
  const kind = String(snap?.revision_kind ?? '')
  return kind === 'rewrite' || kind === 'tighten' || kind === 'expand' ? kind : null
}

export function stepNumberOfTarget(approved: StoryNode[], candidate: StoryCandidate | null): number {
  const ids = candidateTargetIds(candidate)
  const first = ids[0]
  const idx = approved.findIndex((b) => b.id === first)
  return idx >= 0 ? idx + 1 : 0
}

// ============================================================
// 推导
// ============================================================

export function buildProgression(input: ProgressionInput): ProgressionView {
  const { node, candidate, nodeText } = input
  const approved = approvedBeats(input.beats)
  const accepted = acceptedPrefix(input.beats)
  const current = currentBeat(input.beats)
  const remaining = remainingBeats(input.beats)
  const hasProgress = accepted.length > 0
  const allDone = approved.length > 0 && !current
  const total = approved.length
  const currentNumber = accepted.length + 1
  const scope = candidate ? scopeOfCandidate(candidate) : null
  const targets = candidate ? candidateTargetIds(candidate) : []
  const acceptedFlag = node.content_state === 'accepted'
  const directionApproved = node.direction_state === 'approved'
  const chapterAmbiguous = !!input.chapterAmbiguous

  const textOk = nodeText?.status === 'ok' && (nodeText?.chars ?? 0) > 0
  const ownershipLost = node.content_state === 'needs_review' && !!node.needs_review_reason?.startsWith('正文归属')
  const trusted = hasProgress ? (textOk && !ownershipLost) : true

  const steps: StepItem[] = approved.map((beat, index) => {
    const targeted = targets.includes(beat.id)
    let status: StepStatus
    let label: string
    if (beat.content_state === 'accepted') { status = 'written'; label = '已写' }
    else if (beat.content_state === 'needs_review') { status = 'needs_review'; label = '需复核' }
    else if (targeted) { status = candidate?.status === 'generating' ? 'generating' : 'pending'; label = candidate?.status === 'generating' ? '正在写' : '草稿待处理' }
    else if (current?.id === beat.id) { status = 'current'; label = '当前步' }
    else { status = 'unwritten'; label = '未写' }
    return {
      beat, index, status, label,
      current: current?.id === beat.id,
      locked: beat.content_state === 'accepted' || beat.content_state === 'needs_review',
    }
  })

  const busy = !!candidate && (candidate.status === 'generating' || candidate.status === 'pending')

  let sceneHint = ''
  let canWriteScene = false
  if (!directionApproved) sceneHint = '先确认这一场的方向'
  else if (hasProgress) sceneHint = '按步骤写入的内容没有独立的整场重写范围：请直接在正文里修改'
  else if (node.content_state !== 'empty') sceneHint = '这一场已经有正文：要改它请用「重写」或直接修改'
  else if (chapterAmbiguous) sceneHint = '这一章的场景顺序还不明确，先明确先后'
  else if (!input.frontier) sceneHint = '前面的场还没写：按顺序先处理它们'
  else if (busy) sceneHint = '这一场还有草稿没处理：先取消、放弃或收进正文'
  else { canWriteScene = true }

  let stepHint = ''
  let canWriteStep = false
  if (!directionApproved) stepHint = '先确认这一场的方向'
  else if (acceptedFlag) stepHint = '这一场已经认可：步骤只作计划，不再逐步生成'
  else if (!total) stepHint = '还没有内部步骤：先让 AI 拆几步或自己加一步'
  else if (allDone) stepHint = '所有步骤都已写：请通读后认可这一场'
  else if (!trusted) stepHint = '正文与步骤进度需要重新确认'
  else if (busy) stepHint = '这一场还有草稿没处理：先取消、放弃或收进正文'
  else if (chapterAmbiguous) stepHint = '这一章的场景顺序还不明确，先明确先后'
  else if (!textOk && !input.frontier) stepHint = '前面的场还没写：按顺序先处理它们'
  else { canWriteStep = true }

  let remainingHint = ''
  let canWriteRemaining = false
  if (!directionApproved) remainingHint = '先确认这一场的方向'
  else if (!hasProgress) remainingHint = '还没有已确认写完的步骤：先写当前步，或亲笔确认第一步'
  else if (allDone) remainingHint = '所有步骤都已写：请通读后认可这一场'
  else if (acceptedFlag) remainingHint = '这一场已经认可：要改它请在正文里直接修改'
  else if (!trusted) remainingHint = '正文与步骤进度需要重新确认'
  else if (node.content_state !== 'draft') remainingHint = '只有已写了部分步骤的草稿才能写剩余步骤'
  else if (busy) remainingHint = '这一场还有草稿没处理：先取消、放弃或收进正文'
  else { canWriteRemaining = true }

  let acceptHint = ''
  let canAcceptBeat = false
  if (acceptedFlag) acceptHint = '这一场已经认可'
  else if (!directionApproved) acceptHint = '先确认这一场的方向'
  else if (!current) acceptHint = total ? '所有步骤都已写' : '还没有内部步骤'
  else if (!textOk) acceptHint = '正文里还没有这一场唯一且非空的场景块：先写下正文'
  else if (!trusted) acceptHint = '正文与步骤进度需要重新确认'
  else if (busy) acceptHint = '这一场还有草稿没处理'
  else { canAcceptBeat = true }

  return {
    steps, approved, acceptedCount: accepted.length, current, remaining, hasProgress, allDone, total,
    currentNumber, trusted, candidateScope: scope, candidateTargetIds: targets,
    canWriteScene, sceneHint, canWriteStep, stepHint, canWriteRemaining, remainingHint, canAcceptBeat, acceptHint,
  }
}

// ============================================================
// 作者语言（§11）
// ============================================================

/** 顶部与抽屉共用的进度摘要：全部完成时没有“下一步”，不能显示第 N+1/N 步。 */
export function progressSummary(view: ProgressionView | null): string {
  if (!view) return ''
  if (!view.hasProgress) return `${view.total} 步`
  if (view.allDone) return `${view.total} 步已写完`
  return `第 ${view.currentNumber}/${view.total} 步`
}

export const SCOPE_WRITE_LABELS: Record<WritingScope, string> = {
  scene: '让 AI 写完整场',
  beat: '让 AI 写这一步',
  remaining: '让 AI 写完剩余步骤',
}

export function candidateTitle(candidate: StoryCandidate | null, approved: StoryNode[] = []): string {
  if (!candidate) return ''
  const scope = scopeOfCandidate(candidate)
  if (scope === 'beat') {
    const n = stepNumberOfTarget(approved, candidate)
    return n ? `第 ${n} 步草稿` : '这一步的草稿'
  }
  if (scope === 'remaining') return '剩余步骤草稿'
  return 'AI 写的整场草稿'
}

export function applyLabel(candidate: StoryCandidate | null): string {
  const scope = scopeOfCandidate(candidate)
  if (scope === 'beat') return '把这一步收进正文'
  if (scope === 'remaining') return '把剩余草稿收进正文'
  return '把草稿收进正文'
}

export function reviseLabel(candidate: StoryCandidate | null, mode: 'rewrite' | 'tighten' | 'expand'): string {
  const scope = scopeOfCandidate(candidate)
  const base = { rewrite: '重写', tighten: '加快节奏', expand: '放慢节奏' }[mode]
  if (scope === 'beat') return mode === 'rewrite' ? '重写这一步' : `${base}（这一步）`
  if (scope === 'remaining') return mode === 'rewrite' ? '重写剩余步骤' : `${base}（剩余步骤）`
  return { rewrite: '重写这一场', tighten: '加快节奏', expand: '放慢节奏' }[mode]
}

export function scopeStageLabel(scope: WritingScope | null, stage: string | null): string {
  const s = scope ?? 'scene'
  if (s === 'beat') {
    if (stage === 'compress') return '这一步草稿超出预算，AI 正在删减'
    if (stage === 'reconcile') return 'AI 正在检查这一步草稿有没有偏离你的设定'
    return 'AI 正在写这一步，写完会停下'
  }
  if (s === 'remaining') {
    if (stage === 'compress') return '剩余草稿超出预算，AI 正在删减'
    if (stage === 'reconcile') return 'AI 正在检查剩余草稿有没有偏离你的设定'
    return 'AI 正在写完剩余步骤，写完会停下'
  }
  if (stage === 'compress') return '草稿超过预期篇幅，AI 正在删减到合适长度'
  if (stage === 'reconcile') return 'AI 正在检查草稿有没有偏离你的设定'
  return 'AI 正在写这一场，写完会停下'
}

export function applyNotice(candidate: StoryCandidate | null): string {
  const scope = scopeOfCandidate(candidate)
  if (scope === 'beat') return '这一步已收进正文；下一步由你决定'
  if (scope === 'remaining') return '剩余草稿已收进正文；请通读后认可这一场'
  return '草稿已收进正文；下一场由你决定'
}

export function stepProgressNote(): string {
  return '只确认写作进度，不会识别或改动正文里的对应段落'
}
