/**
 * 故事画布——亲笔写这一场（正文层手写落稿）。
 *
 * 契约（设计 03 §6.5）：作者在场景编辑器写下第一个字即建立带稳定标识的场景块，
 * 随防抖落库（服务端 set_scene_text：Chapter CAS + 同一事实源，不走第二份正文）；
 * 保存成功形成 draft（亲笔草稿），不要求 AI 式采纳；保存失败保留编辑内容与重试
 * 载荷、不标已写、不进入下一场；正文版本冲突（别处写过）时保留本地文字并提供
 * 「以我的版本重新保存」。
 */
import { reactive } from 'vue'
import type { NodeText } from '../../../services/api/domain/storyGraph.api'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import { describeGraphError } from '../engine/graph'
import { bumpChapterWriteEpoch, type StoryGraphState } from './useStoryGraph'

export type HandwriteStatus = 'idle' | 'dirty' | 'saving' | 'saved' | 'error' | 'conflict'

export interface HandwriteSlot {
  nodeId: string
  html: string
  baseHash: string | null
  status: HandwriteStatus
  error: string | null
  timer: ReturnType<typeof setTimeout> | null
  inFlight: boolean
}

export function useStoryHandwriting(state: StoryGraphState, api = storyGraphApi, debounceMs = 900) {
  const slots = reactive<Record<string, HandwriteSlot>>({})
  const slot = (nodeId: string): HandwriteSlot => {
    if (!slots[nodeId]) {
      slots[nodeId] = { nodeId, html: '', baseHash: null, status: 'idle', error: null, timer: null, inFlight: false }
    }
    return slots[nodeId]
  }

  /** 打开节点时读取 Chapter 现稿（按稳定场景标识；归属失效时 html 为空、状态可见） */
  async function loadText(nodeId: string): Promise<NodeText | null> {
    try {
      const out = await api.getNodeText(nodeId)
      const s = slot(nodeId)
      if (s.status !== 'dirty' && s.status !== 'saving' && s.status !== 'error' && s.status !== 'conflict') {
        // 外部重读（切换节点/采纳后同步）：文字与基准哈希跟 Chapter 现稿；
        // 「已保存」回执保留——不让刚落稿的确认被重读抹掉
        s.html = out.html ?? ''
        s.baseHash = out.content_hash ?? null
        if (s.status !== 'saved') s.status = 'idle'
        s.error = null
      }
      return out
    } catch (e) {
      slot(nodeId).error = describeGraphError(e)
      return null
    }
  }

  /** 编辑器更新：只记本地，防抖落库 */
  function edit(nodeId: string, html: string) {
    const s = slot(nodeId)
    s.html = html
    s.status = 'dirty'
    s.error = null
    if (s.timer) clearTimeout(s.timer)
    s.timer = setTimeout(() => void flush(nodeId), debounceMs)
  }

  async function flush(nodeId: string): Promise<boolean> {
    const s = slot(nodeId)
    if (s.timer) {
      clearTimeout(s.timer)
      s.timer = null
    }
    // 没有未保存内容（从未改过 / 上次已保存）就是成功；保存中 / 冲突仍需作者处理
    if (s.status === 'idle' || s.status === 'saved') return true
    if (s.status !== 'dirty' && s.status !== 'error') return false
    if (s.inFlight) return false
    s.inFlight = true
    s.status = 'saving'
    const html = s.html
    try {
      await state.flushSaves()
      // 基准哈希缺失（打开节点时未取到或上次失败）：先取当前章正文版本再写
      if (!s.baseHash) {
        const freshHash = await api.getNodeText(nodeId).catch(() => null)
        if (freshHash?.content_hash) s.baseHash = freshHash.content_hash
      }
      const out = await state.applyChanges(
        [{ op: 'set_scene_text', node_id: nodeId, html }],
        { baseContentHash: s.baseHash ?? undefined, syncChapter: false },
      )
      s.inFlight = false
      if (!out) {
        s.status = state.error.value && /并发修改|别处被修改|保存并刷新/.test(state.error.value) ? 'conflict' : 'error'
        s.error = state.error.value || '保存失败：这一段还在本页，请重试'
        if (s.status === 'conflict') {
          // 正文在别处写过：重新取基准哈希，保留本地文字供作者决定
          const fresh = await api.getNodeText(nodeId).catch(() => null)
          if (fresh) s.baseHash = fresh.content_hash ?? null
        }
        return false
      }
      const result = (out.results ?? []).find((r) => r.op === 'set_scene_text') as { content_hash?: string } | undefined
      s.baseHash = result?.content_hash ?? s.baseHash
      if (s.html === html) {
        s.status = 'saved'
        s.error = null
      } else {
        s.status = 'dirty'
        s.timer = setTimeout(() => void flush(nodeId), debounceMs)
      }
      const chapterId = state.currentChapterId.value
      if (chapterId) {
        // 先同步库内正文再记为「上次外部写入」：稿纸据此判定本地草稿是否早于这次亲笔落稿
        const synced = await state.syncChapterToStore(chapterId)
        bumpChapterWriteEpoch(chapterId, synced)
      }
      return true
    } catch (e) {
      s.inFlight = false
      s.status = 'error'
      s.error = describeGraphError(e)
      return false
    }
  }

  /** 作者选择「以我的版本重新保存」（冲突后）：用最新基准重试 */
  async function retryWithMine(nodeId: string): Promise<boolean> {
    const s = slot(nodeId)
    const fresh = await api.getNodeText(nodeId).catch(() => null)
    if (fresh) s.baseHash = fresh.content_hash ?? null
    s.status = 'dirty'
    return flush(nodeId)
  }

  function statusOf(nodeId: string): HandwriteStatus {
    return slots[nodeId]?.status ?? 'idle'
  }

  function errorOf(nodeId: string): string | null {
    return slots[nodeId]?.error ?? null
  }

  /** 离开节点前：冲刷未保存的手写 */
  async function flushAll(): Promise<void> {
    await Promise.all(Object.keys(slots).map((id) => flush(id)))
  }

  return { slot, loadText, edit, flush, flushAll, retryWithMine, statusOf, errorOf }
}

export type StoryHandwritingApi = ReturnType<typeof useStoryHandwriting>
