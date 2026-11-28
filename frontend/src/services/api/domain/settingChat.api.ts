/**
 * 对话式设定工坊（Conversational Settings Studio，设计稿 15）前端 API。
 *
 * 端点（见 docs/next-phase/15-conversational-settings-studio.md §4.3）：
 * - GET    /books/{book_id}/setting-chat/conversations            列会话（可按 domain 过滤）
 * - POST   /books/{book_id}/setting-chat/conversations            建会话（domain 必填）
 * - GET    /setting-chat/conversations/{id}                       会话详情（messages+proposal）
 * - DELETE /setting-chat/conversations/{id}                       删会话
 * - POST   /setting-chat/conversations/{id}/messages              作者发言 → LLM → envelope → 校验 → 落提案
 * - POST   /setting-chat/conversations/{id}/revalidate            重跑校验（刷新 base_revision 与预览）
 * - POST   /setting-chat/conversations/{id}/apply                 采纳（选中操作 id 列表 + base_revision）
 * - POST   /setting-chat/conversations/{id}/reject                整批拒绝
 * - GET    /setting-chat/conversations/{id}/preview               before/after diff + 世界状态推演预览
 *
 * ⚠ 未采纳绝不触发任何业务 CRUD：本文件只与 setting-chat 端点通信。
 * 非流式：结构化 envelope 原子返回，不做假流式。
 */

import { requestJson } from '../transport'

// ============================================================
// 类型定义（与后端 schemas 严格对拍，设计稿 15 §3/§4/§7）
// ============================================================

export type SettingChatDomain = 'world' | 'outline' | 'style'

export type SettingChatAction =
  | 'create'
  | 'update'
  | 'delete'
  | 'append'
  | 'supersede'
  | 'merge'
  | 'intake'

export type SettingChatTarget =
  | 'world_entity'
  | 'world_location'
  | 'relation'
  | 'world_event'
  | 'canon_node'
  | 'plot_ledger'
  | 'expectation'
  | 'worldview'
  | 'chapter_outline'
  | 'style_card'
  | 'texture_contracts'
  | 'style_sample'
  /** 范围复核新增（lead 2026-11-21）：book_meta=update(genre/core_motifs_taboos)；map_scale=merge|update；cliche_exemptions=update|merge */
  | 'book_meta'
  | 'map_scale'
  | 'cliche_exemptions'

export interface SettingChatOperation {
  id: string
  action: SettingChatAction
  target: SettingChatTarget
  ref?: string | { ref_key: string }
  key?: string
  data: Record<string, unknown>
  summary: string
}

export interface SettingChatIssue {
  op_id?: string
  code: string
  severity: 'error' | 'warning'
  message: string
  path?: string
}

export interface SettingChatFieldDiff {
  path: string
  label: string
  before: unknown
  after: unknown
  kind: 'added' | 'removed' | 'changed'
}

export interface SettingChatPreviewItem {
  op_id: string
  target: SettingChatTarget
  action: SettingChatAction
  summary: string
  before: unknown
  after: unknown
  fields: SettingChatFieldDiff[]
  valid: boolean
}

export interface SettingChatWorldImpact {
  /** 后端世界日计数可能是 int，字符串时间（如 '2021-03'）也兼容 */
  time: string | number
  kind: string
  summary: string
  before: unknown
  after: unknown
}

export interface SettingChatProposal {
  id: string
  reply: string
  operations: SettingChatOperation[]
  issues: SettingChatIssue[]
  items: SettingChatPreviewItem[]
  world_diff: SettingChatWorldImpact[]
  base_revision: string
  valid: boolean
  questions: string[]
}

export interface SettingChatMessage {
  id: string
  role: 'author' | 'assistant' | 'system'
  content: string
  created_at: string
  proposal_id?: string
  questions?: string[]
}

export type SettingConversationStatus =
  | 'draft'
  | 'proposed'
  | 'partially_applied'
  | 'applied'
  | 'rejected'
  | 'superseded'
  | 'failed'

export interface SettingConversation {
  id: string
  book_id: string
  domain: SettingChatDomain
  title: string
  messages: SettingChatMessage[]
  proposal: SettingChatProposal | null
  base_revision: string
  status: SettingConversationStatus | string
  created_at: string
  updated_at: string
}

/** 列表行的轻量形态（后端可能不回 messages/proposal 全量，normalize 兜底） */
export interface SettingConversationSummary {
  id: string
  book_id: string
  domain: SettingChatDomain
  title: string
  status: SettingConversationStatus | string
  created_at: string
  updated_at: string
  messages?: SettingChatMessage[]
  proposal?: SettingChatProposal | null
  base_revision?: string
}

/** POST /messages 响应 envelope */
export interface SendMessageResult {
  conversation: SettingConversation
  reply: string
  proposal: SettingChatProposal | null
}

/** POST /apply 请求体 */
export interface ApplyRequestBody {
  /** 省略 = 全选（后端语义）；显式传数组 = 逐项采纳 */
  operation_ids?: string[]
  base_revision: string
}

export interface AppliedOperation {
  op_id: string
  target: SettingChatTarget
  id?: string
}

/** POST /apply 响应 */
export interface ApplyResult {
  conversation: SettingConversation
  applied: AppliedOperation[]
  revision: string
}

/** revalidate / preview / reject 响应：`{conversation}` 包装或裸 conversation 均兼容（normalize 在 feature engine） */
export type ConversationResult = SettingConversation | { conversation: SettingConversation }

/** preview 响应与 revalidate 同形态：裸 Conversation 或 {conversation} 包装（后端实际返回裸 Conversation） */
export type PreviewResult = ConversationResult

// ============================================================
// API
// ============================================================

export const settingChatApi = {
  /** 列出书籍会话（可选 domain 过滤，前端用于「该域最近会话」恢复） */
  listConversations: (bookId: string, domain?: SettingChatDomain) => {
    const qs = domain ? `?domain=${domain}` : ''
    return requestJson<SettingConversationSummary[]>(
      `/books/${bookId}/setting-chat/conversations${qs}`,
    )
  },

  /** 新建会话（domain 必填） */
  createConversation: (bookId: string, domain: SettingChatDomain) =>
    requestJson<SettingConversation>(`/books/${bookId}/setting-chat/conversations`, {
      method: 'POST',
      body: JSON.stringify({ domain }),
    }),

  /** 会话详情（messages + proposal 全量） */
  getConversation: (conversationId: string) =>
    requestJson<SettingConversation>(`/setting-chat/conversations/${conversationId}`),

  /** 删除会话（仅显式删除；关闭 Dock 绝不调它） */
  deleteConversation: (conversationId: string) =>
    requestJson<{ deleted: boolean }>(`/setting-chat/conversations/${conversationId}`, {
      method: 'DELETE',
    }),

  /** 作者发言 → LLM → envelope → 确定性校验 → 落提案（原子返回，非流式） */
  sendMessage: (conversationId: string, text: string) =>
    requestJson<SendMessageResult>(`/setting-chat/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),

  /** 重跑校验器（刷新 base_revision 与预览；409 冲突后的复活路径） */
  revalidate: (conversationId: string) =>
    requestJson<ConversationResult>(`/setting-chat/conversations/${conversationId}/revalidate`, {
      method: 'POST',
    }),

  /** 采纳选中操作（单事务写入；body 带 base_revision 做乐观并发） */
  apply: (conversationId: string, body: ApplyRequestBody) =>
    requestJson<ApplyResult>(`/setting-chat/conversations/${conversationId}/apply`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  /** 整批拒绝当前提案 */
  reject: (conversationId: string) =>
    requestJson<ConversationResult>(`/setting-chat/conversations/${conversationId}/reject`, {
      method: 'POST',
    }),

  /** before/after diff + 世界状态推演预览（只读，不落库） */
  getPreview: (conversationId: string) =>
    requestJson<PreviewResult>(`/setting-chat/conversations/${conversationId}/preview`),
}
