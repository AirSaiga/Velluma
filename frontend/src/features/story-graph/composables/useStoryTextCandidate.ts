/**
 * 故事画布——当前场正文候选与写后对账（containers 层）。
 *
 * 守卫（设计 01 §8.3 / 03 §6）：每个请求绑定书/图/章/节点/章写入 Epoch；切书、
 * 切章、切节点、结构变化（纪元推进）或章正文被别处写入后，晚到结果不写进新现场。
 * 生成与采纳前先冲刷稿纸保存（库内正文 = 屏上正文），采纳成功后递增章写入 Epoch
 * 并把新正文同步回 store。错误一律作者语言（服务端 message 已是作者语言）。
 */
import { reactive, ref } from 'vue'
import type { ExpansionBeat, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import { describeGraphError } from '../engine/graph'
import { applyNotice, type WritingScope } from '../engine/progression'
import { makeRequestId } from '../engine/text'
import { bumpChapterWriteEpoch, currentChapterEpoch } from './useStoryGraph'
import type { StoryGraphState } from './useStoryGraph'

export type ReconcileDecision = 'keep' | 'revert' | 'ignore'

export interface CandidateBusy {
  creating: Record<string, boolean>
  applying: Record<string, boolean>
  cancelling: Record<string, boolean>
}

export function useStoryTextCandidate(state: StoryGraphState, api = storyGraphApi) {
  const busy = reactive<CandidateBusy>({ creating: {}, applying: {}, cancelling: {} })
  /** 在飞生成的幂等键：同步请求拿到候选 id 之前，取消只能靠它 */
  const pendingRequest = reactive<Record<string, string>>({})
  /** 在飞生成的进度（写正文 / 压缩 / 核对 + 已完成的模型调用数），按节点暴露给正文面板 */
  const progress = reactive<Record<string, { stage: string | null; calls: number }>>({})
  /** 在飞生成的写作范围：等待候选 id 之前也要如实显示「正在写这一步 / 剩余步骤」 */
  const creatingScope = reactive<Record<string, WritingScope>>({})
  const PROGRESS_POLL_MS = 700
  function pollProgress(node: StoryNode, requestId: string) {
    const token = state.epoch.begin()
    const tick = async () => {
      if (pendingRequest[node.id] !== requestId) return
      try {
        const p = await api.candidateProgress(node.id, requestId)
        if (pendingRequest[node.id] === requestId && state.epoch.isCurrent(token)) progress[node.id] = { stage: p.stage, calls: p.calls }
      } catch { /* 进度只是解释等待，失败不打扰 */ }
      if (pendingRequest[node.id] === requestId) setTimeout(tick, PROGRESS_POLL_MS)
    }
    void tick()
  }
  const errors = reactive<Record<string, string>>({})
  const notice = ref<string | null>(null)

  function setError(key: string, message: string | null) {
    if (message) errors[key] = message
    else delete errors[key]
  }

  function snapshotGuard(node: StoryNode) {
    const token = state.epoch.begin()
    const chapterEpoch = currentChapterEpoch(node.chapter_id ?? '')
    return () =>
      state.epoch.isCurrent(token) &&
      state.graphId.value !== null &&
      (node.chapter_id ?? '') === (state.currentChapterId.value ?? '') &&
      currentChapterEpoch(node.chapter_id ?? '') === chapterEpoch
  }

  /** 写这一场 / 写当前步 / 写完剩余步骤 / 收紧 / 放慢 / 重写（每次只产生一个候选） */
  async function create(
    node: StoryNode,
    input: {
      mode: 'write' | 'write_step' | 'write_remaining' | 'tighten' | 'expand' | 'rewrite'
      instruction?: string
      beats?: ExpansionBeat[]
      targetChars?: number
      /** 修订继承原候选范围时由容器显式给出；缺省按 mode 推导 */
      scope?: WritingScope
    },
  ): Promise<StoryCandidate | null> {
    if (busy.creating[node.id]) return null
    const fresh = snapshotGuard(node)
    busy.creating[node.id] = true
    setError(node.id, null)
    notice.value = null
    const requestId = makeRequestId(input.mode)
    const scope: WritingScope = input.scope
      ?? (input.mode === 'write' ? 'scene' : input.mode === 'write_step' ? 'beat' : input.mode === 'write_remaining' ? 'remaining' : 'scene')
    pendingRequest[node.id] = requestId
    creatingScope[node.id] = scope
    progress[node.id] = { stage: null, calls: 0 }
    pollProgress(node, requestId)
    try {
      await state.flushSaves()
      const cand = await api.createCandidate(node.id, {
        mode: input.mode,
        request_id: requestId,
        instruction: input.instruction?.trim() || undefined,
        beats: input.beats,
        target_chars: input.targetChars,
      })
      // 即使现场已切走，候选仍属于原节点：刷新结构让它在原节点上可见
      if (state.graphId.value) await state.reload()
      if (!fresh()) {
        notice.value = '这一场的候选已写好；你已切到别处，回到那一场就能看到'
        return null
      }
      if (cand.status === 'failed') setError(node.id, cand.error || '模型没有写出正文，可以重试')
      return cand
    } catch (e) {
      if (!fresh()) return null
      setError(node.id, describeGraphError(e, undefined, 'creative'))
      return null
    } finally {
      busy.creating[node.id] = false
      delete pendingRequest[node.id]
      delete progress[node.id]
      delete creatingScope[node.id]
    }
  }

  /** 写这一场还在等模型时取消：按幂等键取消，在飞请求随后以 cancelled 候选返回 */
  async function cancelCreating(node: StoryNode): Promise<void> {
    const requestId = pendingRequest[node.id]
    if (!requestId) return
    try {
      await api.cancelCandidateByRequest(node.id, requestId)
    } catch (e) {
      if (busy.creating[node.id]) setError(node.id, describeGraphError(e))
    }
  }

  /** 采纳：Chapter CAS + 候选 applied + 节点 accepted 同一事务（服务端） */
  async function apply(cand: StoryCandidate): Promise<boolean> {
    if (busy.applying[cand.id]) return false
    const node = state.byId.value.get(cand.node_id)
    if (!node) return false
    const fresh = snapshotGuard(node)
    busy.applying[cand.id] = true
    setError(cand.node_id, null)
    try {
      await state.flushSaves()
      const data = await api.applyCandidate(cand.id)
      // 先判现场是否仍是发起时的现场（章写入 Epoch 尚未递增），再递增 Epoch：
      // 采纳成功 = 该章正文提交权刚刚用过，旧失败重试/旧候选一律过期
      const stillHere = fresh()
      // 先同步库内正文（拿到写入后的版本），再把它记为该章「上次外部写入」——
      // 稿纸据此判定本地草稿是否早于画布写入
      const synced = node.chapter_id ? await state.syncChapterToStore(node.chapter_id) : undefined
      bumpChapterWriteEpoch(cand.chapter_id ?? node.chapter_id ?? '', synced)
      if (!stillHere) {
        // 现场已切走：正文已落库，只同步 store（稿纸/别处看到最新稿），不写新现场
        return true
      }
      state.payload.value = data
      notice.value = applyNotice(cand)
      return true
    } catch (e) {
      const err = e as { code?: string; message?: string }
      if (!fresh()) return false
      setError(cand.node_id, describeGraphError(e))
      if (err?.code && err.code !== 'cas_conflict') await state.reload()
      return false
    } finally {
      busy.applying[cand.id] = false
    }
  }

  async function cancel(cand: StoryCandidate): Promise<void> {
    if (busy.cancelling[cand.id]) return
    busy.cancelling[cand.id] = true
    try {
      const out = await api.cancelCandidate(cand.id)
      const list = state.payload.value?.candidates ?? []
      const idx = list.findIndex((c) => c.id === out.id)
      if (idx >= 0 && state.payload.value) {
        const next = [...list]
        next[idx] = out
        state.payload.value = { ...state.payload.value, candidates: next }
      }
      notice.value = '已取消：晚到的结果不会上屏'
    } catch (e) {
      setError(cand.node_id, describeGraphError(e))
    } finally {
      busy.cancelling[cand.id] = false
    }
  }

  async function discard(cand: StoryCandidate): Promise<void> {
    try {
      const out = await api.discardCandidate(cand.id)
      const list = state.payload.value?.candidates ?? []
      const idx = list.findIndex((c) => c.id === out.id)
      if (idx >= 0 && state.payload.value) {
        const next = [...list]
        next[idx] = out
        state.payload.value = { ...state.payload.value, candidates: next }
      }
    } catch (e) {
      setError(cand.node_id, describeGraphError(e))
    }
  }

  // ---- 候选手编：防抖 PATCH（只存 author_edited_html，不碰 Chapter）----
  const timers: Record<string, ReturnType<typeof setTimeout>> = {}
  const pendingHtml: Record<string, string> = {}
  const patchState = reactive<Record<string, 'idle' | 'dirty' | 'saving' | 'saved' | 'conflict'>>({})

  function editCandidate(cand: StoryCandidate, html: string) {
    pendingHtml[cand.id] = html
    patchState[cand.id] = 'dirty'
    if (timers[cand.id]) clearTimeout(timers[cand.id])
    timers[cand.id] = setTimeout(() => void flushEdit(cand.id), 800)
  }

  async function flushEdit(candidateId: string): Promise<void> {
    if (timers[candidateId]) {
      clearTimeout(timers[candidateId])
      delete timers[candidateId]
    }
    const html = pendingHtml[candidateId]
    const list = state.payload.value?.candidates ?? []
    const idx = list.findIndex((c) => c.id === candidateId)
    const current = idx >= 0 ? list[idx] : null
    if (html === undefined || !current || current.status !== 'pending' || !state.payload.value) return
    patchState[candidateId] = 'saving'
    try {
      const out = await api.patchCandidate(candidateId, { author_edited_html: html, revision: current.revision })
      if (state.payload.value) {
        const next = [...state.payload.value.candidates]
        const i = next.findIndex((c) => c.id === candidateId)
        if (i >= 0) next[i] = out
        state.payload.value = { ...state.payload.value, candidates: next }
      }
      if (pendingHtml[candidateId] === html) {
        delete pendingHtml[candidateId]
        patchState[candidateId] = 'saved'
      } else {
        patchState[candidateId] = 'dirty'
      }
    } catch (e) {
      patchState[candidateId] = 'conflict'
      setError(current.node_id, describeGraphError(e, '候选草稿保存在本页；刷新前请先复制'))
    }
  }

  /** 对账裁决：保留（无需动作）/ 改回原方向（重写候选）/ 忽略 */
  async function decideReconcile(cand: StoryCandidate, decision: ReconcileDecision, changeLabel?: string): Promise<void> {
    const node = state.byId.value.get(cand.node_id)
    if (!node) return
    if (decision === 'revert') {
      await create(node, { mode: 'rewrite', instruction: `改回原方向：${changeLabel ?? '去掉正文新增的重要变化'}` })
    }
  }

  function patchStatus(candidateId: string): string {
    return patchState[candidateId] ?? 'idle'
  }

  function pendingEdit(candidateId: string): string | undefined {
    return pendingHtml[candidateId]
  }

  return {
    busy, errors, notice, progress, creatingScope, create, apply, cancel, cancelCreating, discard,
    editCandidate, flushEdit, patchStatus, pendingEdit, decideReconcile,
    setError,
  }
}

export type StoryTextCandidateApi = ReturnType<typeof useStoryTextCandidate>
