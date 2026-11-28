/**
 * 故事画布——图状态容器（containers 层；经 domain API 编排，不直接碰 transport）。
 *
 * 守卫（设计 03 §9.3）：
 * - bookId / graphId / chapterId / nodeId 归属 + 单调请求纪元：切书、切章、
 *   删节点、结构变化后晚到响应一律丢弃；
 * - dirty 草稿不被轮询覆盖（reload 时若本地有未保存的候选手编，由调用方决定）；
 * - 生成与采纳前先冲刷稿纸保存（flushPendingChapterSave + awaitPendingSaveSettled），
 *   保证 base_content_hash 取自库内最新正文；
 * - 图 apply / 亲笔落稿成功后：递增该章写入 Epoch、把新正文同步回 store（稿纸再挂载
 *   看到的是最新稿，旧失败保存重试被 isStaleRetryPayload 拒绝）；
 * - 视口保存（PATCH view）与结构保存（changes）分离，平移缩放不制造结构冲突。
 */
import { computed, ref, type ComputedRef, type Ref } from 'vue'
import { chapterApi } from '../../../services/api'
import { storyGraphApi, type ChangeOperation, type GraphPayload, type StoryNode } from '../../../services/api/domain/storyGraph.api'
import { awaitPendingSaveSettled, flushPendingChapterSave } from '../../chapter-editor/pendingSave'
import { useAppStore } from '../../app/useAppStore'
import { buildChapterBoard, buildNodeVm, chapterAmbiguities, describeGraphError, nodeMap } from '../engine/graph'
import { createRequestEpoch, bumpChapterWriteEpoch, chapterEpoch } from '../engine/writeEpoch'

export type CanvasLayer = 'work' | 'scene' | 'read' | 'storyboard'
export type DetailTab = 'plot' | 'beats' | 'text'

export interface StoreLike {
  chapters: Ref<Array<{ id: string; content_text?: string | null; draft_text?: string | null }>>
  currentBookId: Ref<string | null>
  selectedChapterId: Ref<string | null>
}

export interface UseStoryGraphOptions {
  /** 测试可注入 store（缺省用 useAppStore） */
  store?: StoreLike
  /** 测试可注入 API（缺省 storyGraphApi） */
  api?: typeof storyGraphApi
  /** 测试可注入冲刷函数 */
  flush?: () => Promise<void>
}

function isPayload(d: GraphPayload | { graph: null } | null | undefined): d is GraphPayload {
  return !!d && d.graph !== null
}

export function createStoryGraphState(opts: UseStoryGraphOptions = {}) {
  const store = opts.store ?? (useAppStore() as unknown as StoreLike)
  const api = opts.api ?? storyGraphApi
  const flushSaves = opts.flush ?? (async () => {
    flushPendingChapterSave()
    await awaitPendingSaveSettled()
  })
  const epoch = createRequestEpoch()

  const bookId = ref<string | null>(null)
  const graphId = ref<string | null>(null)
  const chapterId = ref<string | null>(null)
  const payload = ref<GraphPayload | null>(null)
  const loading = ref(false)
  const loadError = ref<string | null>(null)
  const busy = ref(false)
  const error = ref<string | null>(null)
  const notice = ref<string | null>(null)
  const layer = ref<CanvasLayer>('work')
  const sceneNodeId = ref<string | null>(null)
  const currentNodeId = ref<string | null>(null)
  const detailOpen = ref(false)
  const detailTab = ref<DetailTab>('plot')
  const viewDirty = ref(false)

  const revision = computed(() => payload.value?.graph.revision ?? 0)
  const premise = computed(() => payload.value?.graph.premise ?? '')
  const chapters = computed(() => payload.value?.chapters ?? [])
  const byId = computed(() => nodeMap(payload.value))
  const currentChapterId = computed(() => chapterId.value ?? payload.value?.chapters[0]?.id ?? null)
  const ambiguity = computed(() => chapterAmbiguities(payload.value ?? { chapters: [] } as unknown as GraphPayload))
  const board = computed(() =>
    payload.value && currentChapterId.value ? buildChapterBoard(payload.value, currentChapterId.value) : null,
  )
  const frontier = computed(() => board.value?.frontier ?? null)
  const sceneNode = computed<StoryNode | null>(() => (sceneNodeId.value ? byId.value.get(sceneNodeId.value) ?? null : null))
  const chapterSummary = computed(() => chapters.value.find((c) => c.id === currentChapterId.value) ?? null)
  const isEmpty = computed(() => (payload.value?.nodes.length ?? 0) === 0)

  function nodeVm(node: StoryNode) {
    if (!payload.value) return null
    return buildNodeVm(payload.value, node, {
      currentId: currentNodeId.value,
      chapterAmbiguousByChapter: ambiguity.value,
    })
  }

  function setLayer(next: CanvasLayer) {
    layer.value = next
    if (next !== 'scene') sceneNodeId.value = null
  }

  /** 切书/切章：推进纪元，旧现场晚到响应全部丢弃 */
  function invalidate() {
    epoch.advance()
  }

  // 章节正文同步钩子（可替换：测试注入 / 未来换 store 实现）；候选手编、亲笔落稿、采纳都经此
  let syncChapter = _defaultSyncChapter
  function overrideChapterSync(fn: (chapterIdStr: string) => Promise<unknown>) {
    syncChapter = (async (id: string) => {
      await fn(id)
      return undefined
    }) as typeof syncChapter
  }
  /** 把库内最新正文同步回 store；返回同步到的正文（供 Chapter 级写入 Epoch 记账），失败返回 undefined */
  async function syncChapterToStore(chapterIdStr: string): Promise<string | null | undefined> {
    return syncChapter(chapterIdStr)
  }
  async function _defaultSyncChapter(chapterIdStr: string): Promise<string | null | undefined> {
    if (!bookId.value) return undefined
    try {
      const list = (await chapterApi.getAll(bookId.value)) as Array<{ id: string; content_text?: string | null; draft_text?: string | null }>
      const fresh = list.find((c) => c.id === chapterIdStr)
      const idx = store.chapters.value.findIndex((c) => c.id === chapterIdStr)
      if (fresh && idx >= 0) {
        const cur = store.chapters.value[idx] as Record<string, unknown>
        store.chapters.value[idx] = { ...cur, ...fresh } as never
      }
      return fresh ? (fresh.content_text ?? null) : undefined
    } catch {
      /* 同步失败不阻断：下次进稿纸会重新加载章节 */
      return undefined
    }
  }

  async function load(nextBookId: string, nextChapterId: string | null = null): Promise<GraphPayload | null> {
    const token = epoch.advance()
    bookId.value = nextBookId
    chapterId.value = nextChapterId
    loading.value = true
    loadError.value = null
    payload.value = null
    graphId.value = null
    try {
      await flushSaves()
      const data = await api.getGraph(nextBookId)
      if (!epoch.isCurrent(token)) return null
      if (!isPayload(data)) {
        payload.value = null
        return null
      }
      payload.value = data
      graphId.value = data.graph.id
      if (!chapterId.value) chapterId.value = data.chapters[0]?.id ?? null
      const viewCurrent = data.graph.current_node_id
      if (viewCurrent && data.nodes.some((n) => n.id === viewCurrent)) currentNodeId.value = viewCurrent
      return data
    } catch (e) {
      if (!epoch.isCurrent(token)) return null
      loadError.value = describeGraphError(e, '故事画布加载失败：正文仍在，可以从稿纸阅读与编辑')
      return null
    } finally {
      if (epoch.isCurrent(token)) loading.value = false
    }
  }

  /** 刷新结构（不切现场：纪元不变，当前节点与层保留） */
  async function reload(): Promise<GraphPayload | null> {
    if (!bookId.value) return null
    const token = epoch.begin()
    try {
      const data = await api.getGraph(bookId.value)
      if (!epoch.isCurrent(token) || !isPayload(data)) return null
      payload.value = data
      graphId.value = data.graph.id
      if (currentNodeId.value && !data.nodes.some((n) => n.id === currentNodeId.value)) currentNodeId.value = null
      return data
    } catch (e) {
      error.value = describeGraphError(e)
      return null
    }
  }

  async function ensureGraph(input: { premise?: string; chapter_id?: string; first_scene?: Record<string, unknown> }): Promise<GraphPayload | null> {
    if (!bookId.value) return null
    const token = epoch.begin()
    try {
      const data = await api.createGraph(bookId.value, input)
      if (!epoch.isCurrent(token)) return null
      payload.value = data
      graphId.value = data.graph.id
      return data
    } catch (e) {
      error.value = describeGraphError(e)
      return null
    }
  }

  /**
   * 结构事务：base_revision 取当前载荷；需要改正文的操作由调用方传 baseContentHash。
   * 成功后不推进纪元（同一现场的作者动作不应互相作废：旧候选由服务端的图版本/
   * 正文哈希判定失效；建议由 graph_revision 判过期），改正文的操作同步章节正文回 store。
   */
  async function applyChanges(
    operations: ChangeOperation[],
    opts: { baseContentHash?: string | null; syncChapter?: boolean } = {},
  ): Promise<GraphPayload | null> {
    if (!graphId.value) return null
    const gid = graphId.value
    const token = epoch.begin()
    busy.value = true
    error.value = null
    try {
      await flushSaves()
      const body: { base_revision: number; operations: ChangeOperation[]; base_content_hash?: string } = {
        base_revision: revision.value,
        operations,
      }
      if (opts.baseContentHash) body.base_content_hash = opts.baseContentHash
      const data = await api.applyChanges(gid, body)
      if (!epoch.isCurrent(token) || graphId.value !== gid) return null
      const touchedChapter = data.chapters.find((c) => c.chars !== payload.value?.chapters.find((p) => p.id === c.id)?.chars)
      payload.value = data
      if (currentNodeId.value && !data.nodes.some((n) => n.id === currentNodeId.value)) currentNodeId.value = null
      if (opts.syncChapter !== false && currentChapterId.value && (touchedChapter || opts.baseContentHash)) {
        const synced = await syncChapterToStore(currentChapterId.value)
        bumpChapterWriteEpoch(currentChapterId.value, synced)
      }
      return data
    } catch (e) {
      if (!epoch.isCurrent(token)) return null
      error.value = describeGraphError(e)
      return null
    } finally {
      if (epoch.isCurrent(token)) busy.value = false
    }
  }

  let viewTimer: ReturnType<typeof setTimeout> | null = null
  let pendingView: Record<string, unknown> = {}
  /** 视野保存：合并、防抖、与结构保存分离 */
  function saveView(partial: Record<string, unknown>) {
    pendingView = { ...pendingView, ...partial }
    if ('current_node_id' in partial) currentNodeId.value = (partial.current_node_id as string | null) ?? null
    viewDirty.value = true
    if (viewTimer) clearTimeout(viewTimer)
    viewTimer = setTimeout(() => void flushView(), 600)
  }

  async function flushView(): Promise<void> {
    if (viewTimer) {
      clearTimeout(viewTimer)
      viewTimer = null
    }
    if (!graphId.value || !viewDirty.value) return
    const body = pendingView
    pendingView = {}
    viewDirty.value = false
    try {
      await api.saveView(graphId.value, body)
    } catch {
      viewDirty.value = true
      pendingView = { ...body, ...pendingView }
    }
  }

  function selectNode(id: string | null) {
    currentNodeId.value = id
    if (id) saveView({ current_node_id: id })
  }

  function openScene(id: string, tab: DetailTab = 'plot') {
    sceneNodeId.value = id
    currentNodeId.value = id
    layer.value = 'scene'
    detailTab.value = tab
    detailOpen.value = true
  }

  function backToWork() {
    layer.value = 'work'
    sceneNodeId.value = null
  }

  function setChapter(id: string | null) {
    if (chapterId.value === id) return
    chapterId.value = id
    layer.value = 'work'
    sceneNodeId.value = null
    detailOpen.value = false
  }

  function clearError() {
    error.value = null
  }

  return {
    bookId, graphId, chapterId, payload, loading, loadError, busy, error, notice,
    layer, sceneNodeId, currentNodeId, detailOpen, detailTab,
    revision, premise, chapters, byId, currentChapterId, ambiguity, board, frontier, sceneNode, chapterSummary, isEmpty,
    nodeVm, setLayer, invalidate, load, reload, ensureGraph, applyChanges, saveView, flushView,
    selectNode, openScene, backToWork, setChapter, clearError, syncChapterToStore, overrideChapterSync, flushSaves,
    epoch,
  }
}

export type StoryGraphState = ReturnType<typeof createStoryGraphState>

/** 当前章写入 Epoch（供候选/建议/手编守卫对照） */
export function currentChapterEpoch(chapterId: string): number {
  return chapterEpoch(chapterId)
}

export { bumpChapterWriteEpoch }
export type { ComputedRef }
