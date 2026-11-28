/**
 * 对话式设定工坊会话状态机（设计稿 15 §8）。
 *
 * 职责：打开即恢复该域最近会话或新建；发言/重试/revalidate/采纳/整批拒绝/
 * 新建会话/切换会话的编排；选中集维护（engine 纯函数）；409 冲突标记。
 * 未采纳绝不调用业务 CRUD；关闭只重置 UI 状态，不删持久会话（delete 需显式调）。
 */

import { computed, ref } from 'vue'
import {
  settingChatApi,
  type AppliedOperation,
  type ConversationResult,
  type SendMessageResult,
  type SettingChatDomain,
  type SettingConversation,
} from '../../../services/api/domain/settingChat.api'
import {
  classifyApplyError,
  defaultSelectedIds,
  hasActiveProposal,
  normalizeConversation,
  toggleAllSelection,
  toggleOperation,
  unwrapConversation,
  type ApplyErrorKind,
} from '../engine/settingChatEngine'

const {
  apply: apiApply,
  createConversation,
  getConversation,
  getPreview,
  listConversations,
  reject: apiReject,
  revalidate: apiRevalidate,
  sendMessage: apiSendMessage,
} = settingChatApi

export type ChatPhase = 'idle' | 'loading' | 'sending' | 'applying' | 'revalidating'

export interface ApplyOutcome {
  applied: AppliedOperation[]
  revision: string
}

/**
 * @param bookId 书籍 id。⚠ bookId/domain 变化必须重挂载整个工坊（三页用
 *   :key=bookId 保证切书重建），本 composable 不监听 props 变化。
 * @param domain 设定域（world/outline/style），随 bookId 一起作为重挂键。
 */
export function useSettingChat(bookId: string, domain: SettingChatDomain) {
  const conversations = ref<SettingConversation[]>([])
  const active = ref<SettingConversation | null>(null)
  const phase = ref<ChatPhase>('idle')
  const error = ref<string>('')
  /** 发言失败标记：时间线上给「重试」入口 */
  const sendFailed = ref(false)
  /** apply 409 冲突：ProposalPanel 顶部横幅 + 一键 revalidate */
  const conflictKind = ref<ApplyErrorKind | null>(null)
  const conflictMessage = ref('')
  /** 最近一次采纳结果（时间线/aria-live 播报） */
  const lastApplied = ref<ApplyOutcome | null>(null)
  const selectedIds = ref<string[]>([])

  const busy = computed(() => phase.value !== 'idle')
  const proposal = computed(() => active.value?.proposal ?? null)

  function syncSelection() {
    if (!proposal.value) {
      selectedIds.value = []
      return
    }
    // 提案变化后回到默认：干净项全选（error 项绝不进默认集）
    selectedIds.value = defaultSelectedIds(proposal.value.items)
  }

  function setActive(raw: unknown) {
    active.value = normalizeConversation(raw as Partial<SettingConversation>)
    syncSelection()
  }

  function mergeConversationList() {
    if (!active.value) return
    const conv = active.value
    const idx = conversations.value.findIndex((c) => c.id === conv.id)
    if (idx >= 0) conversations.value[idx] = conv
    else conversations.value.unshift(conv)
  }

  /** 打开即恢复：该域最近会话（updated_at 最新）或新建；在飞请求期间不重入（防 reload 竞态） */
  async function init() {
    // 空书号（路由异常/书未选定）直接劝阻，不发请求
    if (!bookId) {
      error.value = '请先选择一本书'
      return
    }
    if (busy.value) return
    phase.value = 'loading'
    error.value = ''
    try {
      const list = await listConversations(bookId, domain)
      const normalized = (Array.isArray(list) ? list : []).map((c) => normalizeConversation(c))
      conversations.value = normalized.sort(descByUpdated)
      const latest = conversations.value[0]
      if (latest) {
        // 列表行可能缺 messages/proposal 全量，取详情
        try {
          setActive(await getConversation(latest.id))
        } catch {
          setActive(latest)
        }
      } else {
        setActive(await createConversation(bookId, domain))
        mergeConversationList()
      }
      // 恢复的是活跃提案：调只读 preview 刷新 before/after（失败保留持久预览，可手动 revalidate）
      await refreshActivePreview()
    } catch (err) {
      error.value = err instanceof Error ? err.message : '会话加载失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /**
   * 活跃提案（proposed/partially_applied/failed）恢复后调只读 /preview。
   * ⚠ 基线漂移守卫：preview 算出的 base_revision 与持久会话不一致 = 底层数据
   * 已被手编改动——绝不静默换基线让作者误以为可直接采纳，而是标记 stale、
   * 保留持久提案，引导作者点常驻「重新校验」走正式 revalidate 复活路径。
   * 其他失败静默：持久预览仍可用。
   */
  async function refreshActivePreview() {
    if (!active.value || !hasActiveProposal(active.value)) return
    try {
      const res = await getPreview(active.value.id)
      const fresh = unwrapConversation(res)
      // 只在仍指向同一会话时应用（防竞态：期间切换/新建了会话）
      if (fresh.id !== active.value.id) return
      const persistedRev = active.value.proposal?.base_revision ?? active.value.base_revision
      const freshRev = fresh.proposal?.base_revision ?? fresh.base_revision
      if (persistedRev && freshRev && persistedRev !== freshRev) {
        conflictKind.value = 'stale'
        conflictMessage.value = '设定数据在提案生成后已被修改，提案基线过期。'
        return
      }
      active.value = fresh
      syncSelection()
      mergeConversationList()
    } catch {
      // 预览刷新失败静默：持久预览仍可用，作者可手动「重新校验」
    }
  }

  function descByUpdated(a: SettingConversation, b: SettingConversation): number {
    return (b.updated_at || '').localeCompare(a.updated_at || '')
  }

  /** 作者发言：原子 envelope 返回，不做假流式 */
  async function send(text: string) {
    const trimmed = text.trim()
    if (!trimmed || !active.value || busy.value) return
    phase.value = 'sending'
    error.value = ''
    sendFailed.value = false
    try {
      const res: SendMessageResult = await apiSendMessage(active.value.id, trimmed)
      active.value = normalizeConversation(res.conversation)
      // 兼容回包 conversation 未带全量提案的情况：以顶层 proposal 为准
      if (res.proposal && !active.value.proposal) {
        active.value = { ...active.value, proposal: res.proposal }
      }
      syncSelection()
      mergeConversationList()
    } catch (err) {
      sendFailed.value = true
      error.value = err instanceof Error ? err.message : '发送失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /** 重发上次失败的消息 */
  async function retrySend(text: string) {
    await send(text)
  }

  function consumeConversationResult(res: ConversationResult) {
    active.value = unwrapConversation(res)
    syncSelection()
    mergeConversationList()
  }

  /** 重新校验：409 冲突复活路径，刷新 base_revision 与预览 */
  async function revalidate() {
    if (!active.value || busy.value) return
    phase.value = 'revalidating'
    error.value = ''
    try {
      consumeConversationResult(await apiRevalidate(active.value.id))
      conflictKind.value = null
      conflictMessage.value = ''
    } catch (err) {
      error.value = err instanceof Error ? err.message : '重新校验失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /** 采纳所选（未传 ids = 全选干净项）；空选择直接返回；409 → conflictKind 供一键 revalidate */
  async function applySelected(): Promise<void> {
    if (!active.value || !proposal.value || busy.value) return
    if (selectedIds.value.length === 0) return
    phase.value = 'applying'
    error.value = ''
    conflictKind.value = null
    lastApplied.value = null
    try {
      const res = await apiApply(active.value.id, {
        operation_ids: selectedIds.value,
        base_revision: proposal.value.base_revision,
      })
      active.value = normalizeConversation(res.conversation)
      lastApplied.value = { applied: res.applied ?? [], revision: res.revision ?? '' }
      syncSelection()
      mergeConversationList()
    } catch (err) {
      const classified = classifyApplyError(err)
      if (classified.kind === 'stale') {
        conflictKind.value = 'stale'
        conflictMessage.value = classified.message
      } else {
        error.value = classified.message
      }
    } finally {
      phase.value = 'idle'
    }
  }

  /** 整批拒绝当前提案（未采纳不写任何业务表） */
  async function rejectAll() {
    if (!active.value || busy.value) return
    phase.value = 'applying'
    error.value = ''
    try {
      consumeConversationResult(await apiReject(active.value.id))
    } catch (err) {
      error.value = err instanceof Error ? err.message : '拒绝失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /** 新建会话（旧会话持久保留，可从列表切回） */
  async function newConversation() {
    if (busy.value) return
    phase.value = 'loading'
    error.value = ''
    try {
      setActive(await createConversation(bookId, domain))
      mergeConversationList()
    } catch (err) {
      error.value = err instanceof Error ? err.message : '新建会话失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /** 切换到最近会话列表中的某条（活跃提案恢复后同样刷新只读预览） */
  async function switchConversation(id: string) {
    if (busy.value || id === active.value?.id) return
    phase.value = 'loading'
    error.value = ''
    try {
      setActive(await getConversation(id))
      mergeConversationList()
      await refreshActivePreview()
    } catch (err) {
      error.value = err instanceof Error ? err.message : '会话加载失败'
    } finally {
      phase.value = 'idle'
    }
  }

  /** 选中集操作（委托 engine 纯函数；error 项禁选） */
  function toggleOp(opId: string) {
    if (!proposal.value) return
    selectedIds.value = toggleOperation(
      proposal.value.items,
      proposal.value.operations,
      selectedIds.value,
      opId,
    )
  }

  /** 全选切换：所有干净项已选 → 清空；否则选全干净项（error 项禁选不变） */
  function toggleAll() {
    if (!proposal.value) return
    selectedIds.value = toggleAllSelection(proposal.value.items, selectedIds.value)
  }

  /** 关闭只重置 UI 状态：持久会话/提案留在服务端，重开 init 即恢复 */
  function resetUiState() {
    error.value = ''
    sendFailed.value = false
    conflictKind.value = null
    conflictMessage.value = ''
    lastApplied.value = null
    phase.value = 'idle'
  }

  return {
    conversations,
    active,
    proposal,
    selectedIds,
    phase,
    busy,
    error,
    sendFailed,
    conflictKind,
    conflictMessage,
    lastApplied,
    init,
    send,
    retrySend,
    revalidate,
    applySelected,
    rejectAll,
    newConversation,
    switchConversation,
    toggleOp,
    toggleAll,
    resetUiState,
  }
}
