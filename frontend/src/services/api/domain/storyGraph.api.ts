/**
 * 故事画布 API（设计稿 docs/next-phase/21-story-canvas/，契约 docs/agent/story-graph.md）。
 *
 * 契约（后端字段可缺省，消费方一律按可空处理）：
 * - GET  /api/books/{book_id}/story-graph               -> {graph: null} | GraphPayload
 * - POST /api/books/{book_id}/story-graph               {premise?, chapter_id?, first_scene?} -> GraphPayload
 * - POST /api/story-graphs/{graph_id}/changes           {base_revision, operations, base_content_hash?} -> GraphPayload
 * - PATCH /api/story-graphs/{graph_id}/view             {current_node_id?, positions?, viewport?…}
 * - POST /api/story-graphs/{graph_id}/proposals         {scope, …} -> ProposalResult（临时建议，不落图）
 * - GET  /api/story-nodes/{node_id}/text                -> NodeText
 * - GET  /api/story-nodes/{node_id}/context-preview     -> {blocks[], inputs}
 * - POST /api/story-nodes/{node_id}/text-candidates     {mode, request_id, instruction?, beats?, target_chars?} -> Candidate
 * - PATCH /api/story-text-candidates/{id}               {author_edited_html, revision} -> Candidate
 * - POST /api/story-text-candidates/{id}/apply          -> GraphPayload + {candidate}
 * - POST /api/story-text-candidates/{id}/cancel         -> Candidate
 * - DELETE /api/story-text-candidates/{id}              -> Candidate
 * - GET  /api/story-graphs/{graph_id}/export?kind=…     -> {filename, content, …}
 * - POST /api/story-graphs/{graph_id}/import-outline {chapter_id?}
 * - GET/POST /api/story-graphs/{graph_id}/snapshots；POST …/snapshots/{id}/restore
 * - POST /api/story-graphs/{graph_id}/chapters/{chapter_id}/clear-recheck
 * - GET  /api/books/{book_id}/story-graph/usage ；GET /api/chapters/{chapter_id}/story-graph/usage
 *
 * 分层：本文件属 services/api/domain，只经 transport（requestJson）。
 * 错误体 detail={code,message}（requestJson 已把 message 挂到 err.message、code 挂到 err.code）。
 */
import { requestJson } from '../transport'

// ============================================================
// 类型
// ============================================================

export type NodeKind = 'scene' | 'beat'
export type DirectionState = 'proposed' | 'approved' | 'discarded' | 'superseded'
export type ContentState = 'empty' | 'draft' | 'accepted' | 'needs_review'
export type BeatKind = 'plot' | 'reaction' | 'atmosphere' | 'transition'
export type EdgeKind = 'sequence' | 'parallel' | 'reference'
export type CandidateMode = 'write' | 'write_step' | 'write_remaining' | 'tighten' | 'expand' | 'rewrite'
export type WritingScope = 'scene' | 'beat' | 'remaining'
export type CandidateStatus = 'generating' | 'pending' | 'failed' | 'interrupted' | 'cancelled' | 'applied' | 'discarded'

export interface Participant {
  name: string
  action?: string
}

/** 画面信息（可全空；首版不收景别/机位等专业参数） */
export interface SceneVisual {
  location?: string
  subject?: string
  visible_action?: string
  focus?: string
  emotion?: string
}

export interface StoryNode {
  id: string
  book_id?: string
  graph_id?: string
  chapter_id: string | null
  parent_id: string | null
  kind: NodeKind | string
  beat_kind?: BeatKind | string | null
  title: string
  summary?: string
  change?: string | null
  goal?: string | null
  entry_state?: string | null
  reason?: string | null
  participants?: Participant[]
  preserve?: string[]
  withhold?: string[]
  visual?: SceneVisual | null
  target_chars?: number | null
  origin?: 'author' | 'ai' | string
  direction_state: DirectionState | string
  content_state: ContentState | string
  needs_review_reason?: string | null
  revision: number
  position?: number
  pos_x?: number | null
  pos_y?: number | null
  created_at?: string | null
  updated_at?: string | null
}

export interface StoryEdge {
  id: string
  source_node_id: string
  target_node_id: string
  kind: EdgeKind | string
  direction_state: DirectionState | string
  revision?: number
}

export interface CandidateScopeSnapshot {
  writing_scope?: WritingScope
  target_beat_ids?: string[]
  base_beat_revisions?: Record<string, number>
  revision_kind?: 'rewrite' | 'tighten' | 'expand' | null
  apply_mode?: 'write' | 'append_step' | 'append_remaining' | 'replace'
}

export interface StoryCandidate {
  id: string
  request_id?: string
  node_id: string
  chapter_id?: string | null
  mode: CandidateMode | string
  instruction?: string | null
  base_node_revision?: number
  base_graph_revision?: number
  base_content_hash?: string
  structure_snapshot?: Record<string, unknown> | null
  candidate_html?: string | null
  author_edited_html?: string | null
  revision: number
  status: CandidateStatus | string
  style_snapshot?: { personalized?: boolean; sample_count?: number; card_present?: boolean; negative_count?: number }
  reconcile?: ReconcileResult | null
  error?: string | null
  created_at?: string | null
  applied_at?: string | null
}

export interface ReconcileChange {
  kind: string
  kind_label: string
  label: string
  detail?: string
  evidence: string
}

export interface ReconcileResult {
  status: 'checked' | 'unchecked' | 'degraded' | string
  summary?: string
  message?: string
  consistent?: string[]
  changes?: ReconcileChange[]
  quality?: Array<{ kind: string; label: string; detail?: string; evidence?: string }>
  hints?: Array<{ kind: string; label: string; detail?: string; evidence?: string }>
  degraded?: Array<Record<string, unknown>>
}

export interface ChapterSummary {
  id: string
  number: number
  title: string
  chars: number
  /** 整章正文版本（正文变更操作的 base_content_hash 来源） */
  content_hash?: string
  scenes_total: number
  scenes_written: number
  scenes_empty: number
  needs_review: number
  frontier_node_id: string | null
  path: string[]
  ambiguous: boolean
  has_scene_markers: boolean
  unassigned_run_id?: string | null
  needs_recheck: boolean
}

export interface GraphPayload {
  graph: {
    id: string
    book_id: string
    revision: number
    premise: string
    current_node_id: string | null
    view_state: Record<string, unknown>
    chapter_flags: Record<string, Record<string, unknown>>
    created_at?: string | null
    updated_at?: string | null
  }
  nodes: StoryNode[]
  edges: StoryEdge[]
  path: string[]
  paths: {
    by_chapter: Record<string, string[]>
    ambiguous: boolean
    ambiguities: Array<{ chapter_id: string | null; candidates: string[] }>
    cycle: string[]
  }
  frontiers: Record<string, string | null>
  chapters: ChapterSummary[]
  ownership: Record<string, { status: string; chars?: number }>
  unowned: Record<string, Array<{ index: number; preview: string; chars: number }>>
  candidates: StoryCandidate[]
  results?: Array<Record<string, unknown>>
  candidate?: StoryCandidate
  imported?: Record<string, unknown>
  restore?: Record<string, unknown>
}

export interface ProposalCandidate {
  title: string
  summary: string
  change?: string
  why?: string
  difference?: string
  goal?: string
  participants?: Participant[]
}

export interface ExpansionBeat {
  kind: BeatKind | string
  title: string
  summary?: string
  participants?: Participant[]
  visual?: SceneVisual | null
}

export interface NextScenesResult {
  scope: 'next_scenes'
  chapter_id: string
  anchor_node_id: string | null
  /** true = 只有念头、尚无已写场景：候选是彼此独立的第一场，而非续写方向 */
  opening: boolean
  graph_revision: number
  candidates: ProposalCandidate[]
  saved: boolean
}

export interface SceneExpansionResult {
  scope: 'scene_expansion'
  node_id: string
  chapter_id: string
  graph_revision: number
  beats: ExpansionBeat[]
  major_turn: { found: boolean; description: string }
  /** 已有逐步进度时只重排剩余步骤；accepted 前缀由服务端保留 */
  remaining_only?: boolean
  completed_beat_ids?: string[]
  saved: boolean
}

export interface NodeText {
  node_id: string
  kind?: NodeKind | string
  content_state?: ContentState | string
  needs_review_reason?: string | null
  status: 'ok' | 'missing' | 'duplicate' | 'nested' | 'unclosed' | 'na' | string
  html?: string | null
  plain?: string
  chars?: number
  content_hash?: string
  unowned?: Array<{ index: number; preview: string; chars: number }>
}

export interface ContextPreviewBlock {
  key: string
  title: string
  text: string
}

export interface SnapshotInfo {
  id: string
  graph_id: string
  chapter_id: string | null
  reason: string
  reason_label: string
  label: string
  related_node_ids: string[]
  restored_at: string | null
  created_at?: string | null
}

export interface ExportResult {
  kind: string
  filename: string
  content: string
  scenes?: number
  written_scenes?: number
  cards?: number
  chapters?: number
  chars?: number
  scene_markers_removed?: boolean
}

export interface UsageBucket {
  calls: number
  prompt_tokens: number
  completion_tokens: number
  thinking_tokens: number
  total_tokens: number
  cost: number
  unpriced_tokens: number
}

export interface UsageStage extends UsageBucket {
  stage: string
  label: string
  lane: string
  lane_label: string
}

export interface UsageResult {
  totals: UsageBucket
  by_stage: UsageStage[]
  by_lane: Array<{ lane: string; label: string; calls: number; total_tokens: number; share: number }>
  by_model: Array<Record<string, unknown>>
  by_date?: Array<Record<string, unknown>>
}

/** changes 操作（联合类型只约束已知字段；未知 op 由服务端 422） */
export type ChangeOperation =
  | { op: 'add_node'; node: Record<string, unknown> & { client_id?: string } }
  | { op: 'update_node'; node_id: string; fields: Record<string, unknown> }
  | { op: 'set_direction'; node_id: string; direction_state: DirectionState }
  | { op: 'approve_next'; node_id: string; from_node_id?: string }
  | { op: 'reorder_node'; node_id: string; before_node_id?: string; after_node_id?: string }
  | { op: 'set_chapter_order'; chapter_id: string; order: string[] }
  | { op: 'add_edge'; source_node_id: string; target_node_id: string; kind?: EdgeKind; direction_state?: DirectionState }
  | { op: 'update_edge'; edge_id: string; direction_state?: DirectionState; kind?: EdgeKind }
  | { op: 'remove_edge'; edge_id: string }
  | { op: 'remove_node'; node_id: string; content_action?: 'keep' | 'delete' }
  | { op: 'duplicate_scene'; node_id: string }
  | { op: 'split_scene'; node_id: string; paragraph_index: number }
  | { op: 'merge_scene'; node_id: string; into_node_id: string }
  | { op: 'accept_node'; node_id: string }
  | { op: 'reset_beat_progress'; node_id: string }
  | { op: 'acknowledge_review'; node_id: string }
  | { op: 'resolve_ownership'; node_id: string; action: 'keep_direction' | 'rebind'; block_index?: number }
  | { op: 'set_scene_text'; node_id: string; html: string }
  | { op: 'set_premise'; premise: string }

// ============================================================
// API
// ============================================================

function err(e: unknown): never {
  throw e
}

export const storyGraphApi = {
  getGraph: async (bookId: string): Promise<{ graph: null } | GraphPayload> =>
    requestJson(`/books/${bookId}/story-graph`) as Promise<{ graph: null } | GraphPayload>,

  createGraph: async (bookId: string, payload: { premise?: string; chapter_id?: string; first_scene?: Record<string, unknown> }): Promise<GraphPayload> =>
    requestJson(`/books/${bookId}/story-graph`, { method: 'POST', body: JSON.stringify(payload) }),

  applyChanges: async (graphId: string, payload: { base_revision: number; operations: ChangeOperation[]; base_content_hash?: string }): Promise<GraphPayload> =>
    requestJson(`/story-graphs/${graphId}/changes`, { method: 'POST', body: JSON.stringify(payload) }),

  saveView: async (graphId: string, payload: Record<string, unknown>): Promise<{ revision: number; view_state: Record<string, unknown> }> =>
    requestJson(`/story-graphs/${graphId}/view`, { method: 'PATCH', body: JSON.stringify(payload) }),

  proposeNextScenes: async (graphId: string, payload: { chapter_id?: string; anchor_node_id?: string; instruction?: string; count?: number }): Promise<NextScenesResult> =>
    requestJson(`/story-graphs/${graphId}/proposals`, {
      method: 'POST', body: JSON.stringify({ scope: 'next_scenes', ...payload }),
    }) as Promise<NextScenesResult>,

  proposeSceneExpansion: async (graphId: string, payload: { node_id: string; instruction?: string }): Promise<SceneExpansionResult> =>
    requestJson(`/story-graphs/${graphId}/proposals`, {
      method: 'POST', body: JSON.stringify({ scope: 'scene_expansion', ...payload }),
    }) as Promise<SceneExpansionResult>,

  getNodeText: async (nodeId: string): Promise<NodeText> => requestJson(`/story-nodes/${nodeId}/text`),

  getContextPreview: async (nodeId: string): Promise<{ node_id: string; blocks: ContextPreviewBlock[]; inputs?: Record<string, unknown> }> =>
    requestJson(`/story-nodes/${nodeId}/context-preview`),

  createCandidate: async (nodeId: string, payload: { mode: CandidateMode; request_id: string; instruction?: string; beats?: ExpansionBeat[]; target_chars?: number }): Promise<StoryCandidate> =>
    requestJson(`/story-nodes/${nodeId}/text-candidates`, { method: 'POST', body: JSON.stringify(payload) }),

  patchCandidate: async (candidateId: string, payload: { author_edited_html: string; revision: number }): Promise<StoryCandidate> =>
    requestJson(`/story-text-candidates/${candidateId}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  applyCandidate: async (candidateId: string): Promise<GraphPayload> =>
    requestJson(`/story-text-candidates/${candidateId}/apply`, { method: 'POST', body: JSON.stringify({}) }),

  /** 生成进度（同步请求返回前只有 request_id）：当前阶段 code（write/compress/reconcile）与已完成的模型调用数 */
  candidateProgress: async (nodeId: string, requestId: string): Promise<{ stage: string | null; calls: number; elapsed_ms: number | null }> => {
    return requestJson(`/story-nodes/${nodeId}/text-candidates/progress?request_id=${encodeURIComponent(requestId)}`)
  },
  /** 写这一场还在等模型时按 request_id 取消（此时还没有候选 id） */
  cancelCandidateByRequest: async (nodeId: string, requestId: string) => {
    return requestJson(`/story-nodes/${nodeId}/text-candidates/cancel`, { method: 'POST', body: JSON.stringify({ request_id: requestId }) })
  },
  cancelCandidate: async (candidateId: string): Promise<StoryCandidate> =>
    requestJson(`/story-text-candidates/${candidateId}/cancel`, { method: 'POST', body: JSON.stringify({}) }),

  discardCandidate: async (candidateId: string): Promise<StoryCandidate> =>
    requestJson(`/story-text-candidates/${candidateId}`, { method: 'DELETE' }),

  exportMarkdown: async (graphId: string, kind: 'manuscript' | 'storyboard'): Promise<ExportResult> =>
    requestJson(`/story-graphs/${graphId}/export?kind=${kind}`),

  importOutline: async (graphId: string, chapterId?: string): Promise<GraphPayload> =>
    requestJson(`/story-graphs/${graphId}/import-outline`, { method: 'POST', body: JSON.stringify({ chapter_id: chapterId ?? null }) }),

  listSnapshots: async (graphId: string): Promise<{ snapshots: SnapshotInfo[] }> => requestJson(`/story-graphs/${graphId}/snapshots`),

  createSnapshot: async (graphId: string, payload: { chapter_id?: string; reason: string; label?: string; related_node_ids?: string[] }): Promise<SnapshotInfo> =>
    requestJson(`/story-graphs/${graphId}/snapshots`, { method: 'POST', body: JSON.stringify(payload) }),

  restoreSnapshot: async (graphId: string, snapshotId: string, payload: { base_content_hash?: string } = {}): Promise<GraphPayload> =>
    requestJson(`/story-graphs/${graphId}/snapshots/${snapshotId}/restore`, { method: 'POST', body: JSON.stringify(payload) }),

  clearRecheck: async (graphId: string, chapterId: string): Promise<{ chapter_id: string; needs_recheck: boolean }> =>
    requestJson(`/story-graphs/${graphId}/chapters/${chapterId}/clear-recheck`, { method: 'POST', body: JSON.stringify({}) }),

  bookUsage: async (bookId: string): Promise<UsageResult> => requestJson(`/books/${bookId}/story-graph/usage`),
  chapterUsage: async (chapterId: string): Promise<UsageResult> => requestJson(`/chapters/${chapterId}/story-graph/usage`),

  /** 便于调用方在 catch 里拿状态码/机器码（requestJson 已挂 err.status / err.code） */
  rethrow: err,
}
