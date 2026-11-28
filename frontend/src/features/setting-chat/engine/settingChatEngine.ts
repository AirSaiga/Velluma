/**
 * 对话式设定工坊纯函数引擎（设计稿 15 §8）。
 *
 * 全部为无副作用纯函数：标签映射、字段值格式化、选择集（error 禁选/默认干净项/
 * ref_key 依赖联动）、消息与会话 normalize、apply 错误分类（409 乐观并发等）。
 * 状态机编排在 composables/useSettingChat.ts，渲染在 presentation/*。
 */

import type {
  AppliedOperation,
  ConversationResult,
  SettingChatAction,
  SettingChatIssue,
  SettingChatMessage,
  SettingChatOperation,
  SettingChatPreviewItem,
  SettingChatProposal,
  SettingChatTarget,
  SettingConversation,
  SettingConversationStatus,
} from '../../../services/api/domain/settingChat.api'

// ============================================================
// 标签映射（作者语言上屏，工程黑话不上屏）
// ============================================================

export const ACTION_LABELS: Record<SettingChatAction, string> = {
  create: '新建',
  update: '修改',
  delete: '删除',
  append: '追加',
  supersede: '修订',
  merge: '合并',
  intake: '收编',
}

export const TARGET_LABELS: Record<SettingChatTarget, string> = {
  world_entity: '角色/实体',
  world_location: '地点',
  relation: '关系',
  world_event: '历史事件',
  canon_node: '真相条目',
  plot_ledger: '伏笔',
  expectation: '读者期待',
  worldview: '世界观',
  chapter_outline: '章节大纲',
  style_card: '文风卡',
  texture_contracts: '写作规矩',
  style_sample: '亲笔样本',
  book_meta: '书籍信息',
  map_scale: '地图尺度',
  cliche_exemptions: '禁词豁免',
}

export const STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  proposed: '待采纳',
  partially_applied: '部分采纳',
  applied: '已采纳',
  rejected: '已拒绝',
  superseded: '已被新提案取代',
  failed: '采纳失败（已全部回滚）',
}

export function actionLabel(action: SettingChatAction): string {
  return ACTION_LABELS[action] ?? action
}

export function targetLabel(target: SettingChatTarget): string {
  return TARGET_LABELS[target] ?? target
}

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

/** 操作一行式标签：「新建 · 角色/实体」 */
export function operationLabel(op: { action: SettingChatAction; target: SettingChatTarget }): string {
  return `${actionLabel(op.action)} · ${targetLabel(op.target)}`
}

// ============================================================
// 字段值格式化（diff 渲染前统一）
// ============================================================

/** null/undefined→「（空）」；boolean→是/否；object→紧凑 JSON；长文本截断 */
export function formatFieldValue(value: unknown, maxLen = 120): string {
  if (value === null || value === undefined) return '（空）'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'string') {
    const s = value.length > maxLen ? `${value.slice(0, maxLen)}…` : value
    return s.trim() === '' ? '（空）' : s
  }
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value)
    } catch {
      return String(value)
    }
  }
  return String(value)
}

// ============================================================
// 校验问题分组
// ============================================================

export interface GroupedIssues {
  errors: SettingChatIssue[]
  warnings: SettingChatIssue[]
}

export function groupIssues(issues: SettingChatIssue[]): GroupedIssues {
  const errors: SettingChatIssue[] = []
  const warnings: SettingChatIssue[] = []
  for (const issue of issues) {
    if (issue.severity === 'error') errors.push(issue)
    else warnings.push(issue)
  }
  return { errors, warnings }
}

// ============================================================
// 选择集：error 禁选 / 默认选干净项 / 全选 / ref_key 依赖联动
// ============================================================

/** 含 error 的操作禁选（warning 不禁）；无 items 时回退看 proposal.valid */
export function isItemSelectable(item: SettingChatPreviewItem): boolean {
  return item.valid
}

/** 默认选中全部「无 error」的干净项 */
export function defaultSelectedIds(items: SettingChatPreviewItem[]): string[] {
  return items.filter(isItemSelectable).map((i) => i.op_id)
}

/** 全选：只加干净项，绝不动禁选项（返回新数组） */
export function selectAll(items: SettingChatPreviewItem[]): string[] {
  return defaultSelectedIds(items)
}

/** 该操作 ref 是否引用某 key（{"ref_key": "..."} 形态） */
export function refKeyOf(op: SettingChatOperation): string | null {
  if (op.ref && typeof op.ref === 'object' && typeof op.ref.ref_key === 'string') {
    return op.ref.ref_key
  }
  return null
}

/**
 * 依赖联动：op（含其 data 任意深度）引用某 key 时，依赖它的操作随它联动——
 * 选中前提携依赖者，取消时连带取消依赖者（依赖者先建则被引用者悬空）。
 *
 * 引用不只出现在 op.ref：world_event 的 participants/to_location_ref 等会把
 * {"ref_key": ...} 嵌在 data 内任意深度，统一递归收集。
 */
export function dependentOpIds(operations: SettingChatOperation[], opId: string): string[] {
  const target = operations.find((op) => op.id === opId)
  if (!target || !target.key) return []
  const key = target.key
  return operations
    .filter((op) => op.id !== opId && opReferencesKey(op, key))
    .map((op) => op.id)
}

/** 递归收集一个值（operation/data）内所有深度出现的 ref_key 字符串 */
export function collectRefKeys(value: unknown): string[] {
  const keys: string[] = []
  function walk(node: unknown) {
    if (Array.isArray(node)) {
      for (const el of node) walk(el)
      return
    }
    if (node && typeof node === 'object') {
      const record = node as Record<string, unknown>
      if (typeof record.ref_key === 'string') keys.push(record.ref_key)
      for (const [k, v] of Object.entries(record)) {
        if (k !== 'ref_key') walk(v)
      }
    }
  }
  walk(value)
  return keys
}

/** 本操作是否（经任意深度）引用了给定 key */
export function opReferencesKey(op: SettingChatOperation, key: string): boolean {
  return collectRefKeys(op).includes(key)
}

/**
 * 单项切换（含依赖联动与禁选保护）：
 * - 禁选项（valid=false）不可选入
 * - 选中前提携依赖者；取消时连带取消依赖者
 * - 依赖保护：若本操作（任意深度）引用了本批 key，则该 key 的创建项必须已在选中集
 */
export function toggleOperation(
  items: SettingChatPreviewItem[],
  operations: SettingChatOperation[],
  selectedIds: string[],
  opId: string,
): string[] {
  const item = items.find((i) => i.op_id === opId)
  if (!item || !isItemSelectable(item)) return selectedIds
  const selected = new Set(selectedIds)
  const dependents = dependentOpIds(operations, opId)
  const self = operations.find((op) => op.id === opId)
  if (selected.has(opId)) {
    selected.delete(opId)
    for (const dep of dependents) selected.delete(dep)
  } else {
    if (self) {
      const refs = collectRefKeys(self)
      for (const needed of refs) {
        const provider = operations.find((op) => op.key === needed)
        if (provider && !selected.has(provider.id)) return selectedIds
      }
    }
    selected.add(opId)
    for (const dep of dependents) {
      const depItem = items.find((i) => i.op_id === dep)
      if (depItem && isItemSelectable(depItem)) selected.add(dep)
    }
  }
  return [...selected]
}

/**
 * 全选切换：所有干净项已选 → 清空；否则选全干净项（禁选项绝不动）。
 * 供 ProposalPanel 全选 checkbox 复用（再点一次即全不选）。
 */
export function toggleAllSelection(items: SettingChatPreviewItem[], selectedIds: string[]): string[] {
  const clean = defaultSelectedIds(items)
  const selected = new Set(selectedIds)
  const allCleanSelected = clean.length > 0 && clean.every((id) => selected.has(id))
  return allCleanSelected ? [] : clean
}

// ============================================================
// 消息 / 会话 normalize（服务端各端点回包形态兼容）
// ============================================================

export function normalizeMessage(raw: Partial<SettingChatMessage> | null | undefined): SettingChatMessage {
  return {
    id: String(raw?.id ?? ''),
    role: raw?.role === 'author' || raw?.role === 'system' ? raw.role : 'assistant',
    content: typeof raw?.content === 'string' ? raw.content : '',
    created_at: raw?.created_at ?? '',
    proposal_id: raw?.proposal_id,
    questions: Array.isArray(raw?.questions) ? raw!.questions!.filter((q) => typeof q === 'string') : undefined,
  }
}

export function normalizeMessages(raw: unknown): SettingChatMessage[] {
  if (!Array.isArray(raw)) return []
  return raw.map((m) => normalizeMessage(m as Partial<SettingChatMessage>))
}

export function normalizeProposal(raw: Partial<SettingChatProposal> | null | undefined): SettingChatProposal | null {
  if (!raw) return null
  return {
    id: String(raw.id ?? ''),
    reply: typeof raw.reply === 'string' ? raw.reply : '',
    operations: Array.isArray(raw.operations) ? raw.operations : [],
    issues: Array.isArray(raw.issues) ? raw.issues : [],
    items: Array.isArray(raw.items) ? raw.items : [],
    world_diff: Array.isArray(raw.world_diff) ? raw.world_diff : [],
    base_revision: typeof raw.base_revision === 'string' ? raw.base_revision : '',
    valid: raw.valid === true,
    questions: Array.isArray(raw.questions) ? raw.questions.filter((q) => typeof q === 'string') : [],
  }
}

export function normalizeConversation(raw: Partial<SettingConversation> | null | undefined): SettingConversation {
  return {
    id: String(raw?.id ?? ''),
    book_id: String(raw?.book_id ?? ''),
    domain: raw?.domain === 'outline' || raw?.domain === 'style' ? raw.domain : 'world',
    title: typeof raw?.title === 'string' && raw.title ? raw.title : '未命名会话',
    messages: normalizeMessages(raw?.messages),
    proposal: normalizeProposal(raw?.proposal),
    base_revision: typeof raw?.base_revision === 'string' ? raw.base_revision : (raw?.proposal?.base_revision ?? ''),
    status: typeof raw?.status === 'string' ? (raw.status as SettingConversationStatus) : 'draft',
    created_at: raw?.created_at ?? '',
    updated_at: raw?.updated_at ?? '',
  }
}

/** revalidate/preview/reject 回包兼容：`{conversation}` 包装或裸 conversation */
export function unwrapConversation(result: ConversationResult): SettingConversation {
  if (result && typeof result === 'object' && 'conversation' in result && result.conversation) {
    return normalizeConversation(result.conversation)
  }
  return normalizeConversation(result as SettingConversation)
}

// ============================================================
// 409 / apply 错误分类（乐观并发冲突一键 revalidate 的依据）
// ============================================================

export type ApplyErrorKind = 'stale' | 'failed' | 'network' | 'unknown'

export interface ClassifiedApplyError {
  kind: ApplyErrorKind
  message: string
}

/** 409 且明确 stale（code==='stale_proposal' 或 detail/message 含 stale/基线过期）才判 stale；其他 409 属业务冲突按 failed 处理 */
export function classifyApplyError(err: unknown): ClassifiedApplyError {
  const status = (err as { status?: number } | null)?.status
  const code = (err as { code?: string } | null)?.code
  const message = err instanceof Error ? err.message : String(err ?? '')
  const isStale = status === 409 && (code === 'stale_proposal' || /stale|基线过期/.test(message))
  if (isStale) {
    return { kind: 'stale', message: '设定数据在提案生成后已被修改，提案基线过期。' }
  }
  if (/超时|网络|fetch|Failed to fetch/i.test(message)) {
    return { kind: 'network', message: '网络异常，采纳请求未送达。' }
  }
  return { kind: 'failed', message: message || '采纳失败，已全部回滚。' }
}

// ============================================================
// 采纳结果摘要（时间线 system 消息 + aria-live 播报）
// ============================================================

export function summarizeApplied(applied: AppliedOperation[]): string {
  if (applied.length === 0) return '没有采纳任何操作。'
  const lines = applied.map((a) => `· ${targetLabel(a.target)}${a.id ? `（${a.id.slice(0, 8)}…）` : ''}`)
  return `已采纳 ${applied.length} 项：\n${lines.join('\n')}`
}

/** 会话是否还有可操作的活跃提案（采纳/拒绝/继续对话按钮的可用性依据） */
export function hasActiveProposal(conversation: SettingConversation | null): boolean {
  if (!conversation?.proposal) return false
  return ['proposed', 'partially_applied', 'failed'].includes(conversation.status)
}
