<script setup lang="ts">
/**
 * 故事画布容器（写作工作区的第二种工作形态；设计 docs/next-phase/21-story-canvas/）。
 *
 * 职责：路由 ↔ store ↔ 图状态同步；故事地图 ↔ 中央「当前场聚焦工作区」
 * （方向摘要 + 步骤导轨 + 正文同屏，22 文档 §4.1 + §10：画布 DOM 与视口保留）；
 * 画布平移缩放拖动（只改摆放）；所有作者动作的编排（确认方向 / 想下一步 / 展开这一场 /
 * 写这一场 / 收下 / 修订 / 亲笔 / 结构操作 / 快照 / 导入导出 / 章节目录 / 阅读 / 分镜）。
 *
 * 红线落地：当前场未认可不自动推进；拖动卡片不改阅读顺序；所有模型调用都由作者
 * 显式动作触发（静止画布与拖动零模型费用）；切书/切章/删节点后晚到响应丢弃；
 * 离开前冲刷手写与候选手编；保存失败保留重试。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import { useEscStack } from '../../../composables/useEscStack'
import { useAppStore } from '../../app/useAppStore'
import { chapterApi } from '../../../services/api'
import { adaptiveApi, type FinishReport } from '../../../services/api/domain/adaptive.api'
import type {
  ChangeOperation,
  ExpansionBeat,
  GraphPayload,
  NodeText,
  ProposalCandidate,
  ReconcileChange,
  SnapshotInfo,
  StoryCandidate,
  StoryEdge,
  StoryNode,
  UsageResult,
} from '../../../services/api/domain/storyGraph.api'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import { buildReading, parseSceneSegments, type ReadingChapter } from '../engine/sceneBlocks'
import { describeGraphError, beatsOf, latestCandidateFor } from '../engine/graph'
import { buildProgression, scopeOfCandidate, type ProgressionView } from '../engine/progression'
import { CARD_H, CARD_W, centerOn, fitRects, mergePositions, rectOf, savedPositions, tidyPositions, zoomAt, type Point, type Viewport } from '../engine/layout'
import { downloadTextFile, relativeTime } from '../engine/text'
import { createStoryGraphState } from '../composables/useStoryGraph'
import { useStoryProposals } from '../composables/useStoryProposals'
import { useStoryTextCandidate } from '../composables/useStoryTextCandidate'
import { useStoryHandwriting } from '../composables/useStoryHandwriting'
import StoryNodeCard from '../presentation/StoryNodeCard.vue'
import StoryEdgeLayer from '../presentation/StoryEdgeLayer.vue'
import StoryProposalList from '../presentation/StoryProposalList.vue'
import StoryAiBar from '../presentation/StoryAiBar.vue'
import StoryNodeDetail, { type DetailTab } from '../presentation/StoryNodeDetail.vue'
import StoryChapterDrawer from '../presentation/StoryChapterDrawer.vue'
import StoryReadingView from '../presentation/StoryReadingView.vue'
import StoryboardReference from '../presentation/StoryboardReference.vue'
import StorySnapshotsPanel from '../presentation/StorySnapshotsPanel.vue'
import StoryChapterCheck from '../presentation/StoryChapterCheck.vue'
import { summarizeFinishReport, describeCheckError } from '../engine/check'
import { useAppSettings } from '../../../composables/useAppSettings'
import { vAutogrow } from '../../../shared/utils/autogrow'

const route = useRoute()
const router = useRouter()
const store = useAppStore()
const { showToast } = useToast()
const { show: showConfirm } = useConfirmDialog()
const { push: pushEsc, remove: removeEsc } = useEscStack()

const state = createStoryGraphState()
const cand = useStoryTextCandidate(state)
const proposals = useStoryProposals(state)
const hand = useStoryHandwriting(state)

const WORK_FORM_KEY = 'velluma:work_form:'
function rememberWorkForm(bookId: string | null, form: 'canvas' | 'paper') {
  try {
    if (bookId) localStorage.setItem(WORK_FORM_KEY + bookId, form)
  } catch { /* 存储被禁用只影响记忆 */ }
}

// ============================================================
// 路由 ↔ store ↔ 图状态
// ============================================================
const bookIdFromRoute = computed(() => (route.params.bookId as string) || null)
const chapterIdFromRoute = computed(() => {
  const raw = route.params.chapterId as string | undefined
  return raw && raw !== 'undefined' ? raw : null
})
const loading = computed(() => state.loading.value)
const payload = state.payload
const isEmptyGraph = computed(() => !!state.bookId.value && !state.loading.value && !state.loadError.value && payload.value === null)
const graphIsEmpty = computed(() => !!payload.value && payload.value.nodes.length === 0)
const showStartScreen = computed(() => isEmptyGraph.value || graphIsEmpty.value)
const proposalsHostEl = ref<HTMLElement | null>(null)
/** 只有念头、还没有已写场景时是「想开篇」；已有已写场景才进入「想下一步」。
 * 生成中不能沿用上一批结果的模式；返回后则以服务端 opening 为准。 */
const proposingOpening = computed(() => {
  if (!proposals.busyNext.value && proposals.nextResult.value) return proposals.nextResult.value.opening
  return !(state.chapterSummary.value?.scenes_written ?? 0)
})
/** 本章未归属亲笔正文段数：有图取图载荷；还没建图时直接数章正文（启用画布前也要如实提示） */
const unownedCount = computed(() => {
  const cid = state.currentChapterId.value
  if (!cid) return 0
  if (payload.value) return payload.value.unowned[cid]?.length || 0
  const ch = store.chapters.value.find((c) => c.id === cid)
  return ch?.content_text ? parseSceneSegments(ch.content_text).filter((seg) => seg.type === 'unowned').length : 0
})
async function ensureBookLoaded(bookId: string | null) {
  if (!bookId) return
  if (store.books.value.length === 0) {
    try {
      await store.loadBooks()
    } catch (e: any) {
      showToast('加载书籍失败：' + (e?.message || '未知错误'), 'error')
      return
    }
  }
  if (bookId !== store.currentBookId.value) store.selectBook(bookId)
}

watch(
  bookIdFromRoute,
  async (newBookId) => {
    if (!newBookId) return
    await ensureBookLoaded(newBookId)
    if (newBookId !== state.bookId.value) {
      proposals.invalidate()
      state.setLayer('work')
      detailOpen.value = false
      rememberWorkForm(newBookId, 'canvas')
      await state.load(newBookId, chapterIdFromRoute.value)
      if (state.bookId.value === newBookId) await fitToContent()
    }
  },
  { immediate: true },
)

watch(chapterIdFromRoute, (id) => {
  // 深链/手改 hash 切到同书另一章：必须重载图现场（此前只改 store 选中章，画布仍停在
  // 旧章，随后 state.chapterId 守卫还把路由弹回旧章——实机第二轮验收抓出）
  if (!id || id === state.chapterId.value) return
  void state.load(state.bookId.value!, id).then(() => {
    if (state.chapterId.value === id) void fitToContent()
  })
})

watch(
  () => state.chapterId.value,
  (id) => {
    if (!bookIdFromRoute.value) return
    if (id && id !== store.selectedChapterId.value) store.selectChapter(id)
    if (id !== chapterIdFromRoute.value) {
      // 无章时不带 chapterId 键：`chapterId: undefined` 会被 vue-router 拼成字面量 "undefined"
      // （实机踩坑：直接打开 /canvas/:book 变成 /canvas/:book/undefined，画布空掉）
      router.replace({ name: 'canvas', params: id ? { bookId: bookIdFromRoute.value, chapterId: id } : { bookId: bookIdFromRoute.value } })
    }
  },
)

const hasOutline = computed(() => !!((store.currentBook.value as unknown as { outline?: string | null })?.outline || '').trim())

// ============================================================
// 画布几何：卡片摆放 / 拖动 / 视口
// ============================================================
const positions = computed<Record<string, Point>>(() => {
  if (!payload.value || !state.board.value) return {}
  const defaults = tidyPositions(
    state.board.value.path.map((n) => n.id),
    state.board.value.proposals,
  )
  return mergePositions(savedPositions(payload.value), defaults)
})
const localPositions = reactive<Record<string, Point>>({})
const mergedPositions = computed(() => ({ ...positions.value, ...localPositions }))

const viewport = ref<Viewport>({ x: 0, y: 0, zoom: 1 })
const canvasEl = ref<HTMLElement | null>(null)
const panning = ref(false)
const dragging = ref<{ id: string; startX: number; startY: number; origin: Point } | null>(null)
let panStart: Point | null = null
let fitted = false

function visibleIds(): Set<string> {
  const ids = new Set<string>()
  for (const n of state.board.value?.path ?? []) ids.add(n.id)
  for (const g of state.board.value?.proposals ?? []) for (const n of g.nodes) ids.add(n.id)
  return ids
}
const visibleEdges = computed(() => {
  const ids = visibleIds()
  return (payload.value?.edges ?? []).filter((e) => ids.has(e.source_node_id) && ids.has(e.target_node_id))
})

function onWheel(ev: WheelEvent) {
  if (ev.ctrlKey || ev.metaKey || !ev.shiftKey) {
    ev.preventDefault()
    const rect = canvasEl.value?.getBoundingClientRect()
    if (!rect) return
    const factor = ev.deltaY < 0 ? 1.1 : 1 / 1.1
    viewport.value = zoomAt(viewport.value, { x: ev.clientX - rect.left, y: ev.clientY - rect.top }, viewport.value.zoom * factor)
    scheduleViewSave()
  }
}
function onPointerDown(ev: PointerEvent, nodeId?: string) {
  const target = ev.target as HTMLElement
  if (nodeId && !target.closest('button')) {
    const p = mergedPositions.value[nodeId]
    if (!p) return
    dragging.value = { id: nodeId, startX: ev.clientX, startY: ev.clientY, origin: { ...p } }
    ;(ev.currentTarget as HTMLElement).setPointerCapture?.(ev.pointerId)
    return
  }
  if (!nodeId && (ev.target as HTMLElement) === canvasEl.value) {
    panning.value = true
    panStart = { x: ev.clientX - viewport.value.x, y: ev.clientY - viewport.value.y }
  }
}
function onPointerMove(ev: PointerEvent) {
  if (dragging.value) {
    const d = dragging.value
    const dx = (ev.clientX - d.startX) / viewport.value.zoom
    const dy = (ev.clientY - d.startY) / viewport.value.zoom
    localPositions[d.id] = { x: Math.round(d.origin.x + dx), y: Math.round(d.origin.y + dy) }
  } else if (panning.value && panStart) {
    viewport.value = { ...viewport.value, x: ev.clientX - panStart.x, y: ev.clientY - panStart.y }
  }
}
function onPointerUp() {
  if (dragging.value) {
    const id = dragging.value.id
    const p = localPositions[id]
    if (p) state.saveView({ positions: { [id]: [p.x, p.y] } })
    dragging.value = null
    return
  }
  if (panning.value) {
    panning.value = false
    scheduleViewSave()
  }
}
let viewTimer: ReturnType<typeof setTimeout> | null = null
function scheduleViewSave() {
  if (viewTimer) clearTimeout(viewTimer)
  viewTimer = setTimeout(() => {
    state.saveView({ viewport: { ...viewport.value } })
  }, 500)
}

async function fitToContent() {
  await nextTick()
  const rect = canvasEl.value?.getBoundingClientRect()
  if (!rect) return
  const saved = payload.value?.graph.view_state?.viewport as Partial<Viewport> | undefined
  if (saved && typeof saved.zoom === 'number' && fitted === false && Object.keys(savedPositions(payload.value)).length) {
    viewport.value = { x: saved.x ?? 0, y: saved.y ?? 0, zoom: saved.zoom }
    fitted = true
    return
  }
  const ids = [...visibleIds()]
  const rects = ids.map((id) => rectOf(positions.value[id])).filter((r) => Number.isFinite(r.x))
  viewport.value = fitRects(rects, rect.width, rect.height, 64)
  fitted = true
}
function backToCurrent() {
  const rect = canvasEl.value?.getBoundingClientRect()
  if (!rect) return
  const id = state.currentNodeId.value ?? state.frontier.value?.id ?? state.board.value?.path[0]?.id
  const p = id ? mergedPositions.value[id] : null
  if (!p) return
  viewport.value = centerOn(rectOf(p), rect.width, rect.height, Math.max(viewport.value.zoom, 0.9))
  scheduleViewSave()
}

// ============================================================
// 选择 / 详情 / 键盘
// ============================================================
const detailOpen = ref(false)
const detailTab = ref<DetailTab>('plot')
const nodeText = ref<NodeText | null>(null)
const snapshotsOpen = ref(false)
const chaptersOpen = ref(false)
const aiBarCollapsed = ref(true)
const usage = ref<UsageResult | null>(null)
const usageOpen = ref(false)
// 本章检查：从画布明确运行现有完稿体检（/adaptive/finish），显示真实结果或真实降级
const checkOpen = ref(false)
const checkRunning = ref(false)
const checkReport = ref<FinishReport | null>(null)
const checkError = ref<string | null>(null)
const checkChapterId = ref<string | null>(null)
const checkSummary = computed(() => summarizeFinishReport(checkReport.value))
/** 检查面板的章标题：默认章名（第N章）不重复拼 */
const checkChapterTitle = computed(() => {
  const raw = (state.chapterSummary.value?.title || '').trim()
  if (isShortStory.value) return '这篇短篇'
  const title = raw && !/^第\s*\d+\s*章$/.test(raw) ? raw : ''
  return `第 ${chapterNumber.value} 章${title ? ` · ${title}` : ''}`
})
const { openApi: openModelSettings } = useAppSettings()

function closeTransientPanels() {
  exportOpen.value = false
  usageOpen.value = false
  snapshotsOpen.value = false
  chaptersOpen.value = false
  checkOpen.value = false
}

function openCheck() {
  closeTransientPanels()
  if (checkChapterId.value !== state.currentChapterId.value) {
    checkChapterId.value = state.currentChapterId.value
    checkReport.value = null
    checkError.value = null
  }
  checkOpen.value = true
}

/** 运行本章检查：先冲刷手写/候选手编（检查的是库内正文）；完成后若本章带「需重新运行」
 *  旗标则清除——旗标只在真实运行（含如实降级）后清除，不再由「已重新检查」手动点掉 */
async function runChapterCheck() {
  const chapterId = state.currentChapterId.value
  if (!chapterId || checkRunning.value) return
  openCheck()
  checkRunning.value = true
  checkError.value = null
  checkReport.value = null
  try {
    await hand.flushAll()
    await Promise.all((payload.value?.candidates ?? []).filter((c) => c.status === 'pending').map((c) => cand.flushEdit(c.id)))
    const rep = await adaptiveApi.finish(chapterId)
    if (checkChapterId.value !== chapterId) return // 切章后晚到结果不写进新现场
    checkReport.value = rep
    if (rep.finished) {
      await storyGraphApi.clearRecheck(state.graphId.value!, chapterId).catch(() => null)
      await state.reload()
    }
  } catch (e) {
    if (checkChapterId.value === chapterId) checkError.value = describeCheckError(e)
  } finally {
    checkRunning.value = false
  }
}
const exportOpen = ref(false)
const showDiscarded = ref(false)

const detailNode = computed<StoryNode | null>(() => {
  const id = state.currentNodeId.value
  return id ? (state.byId.value.get(id) ?? null) : null
})
const detailCandidate = computed<StoryCandidate | null>(() =>
  detailNode.value ? (payload.value?.candidates.find((c) => c.node_id === detailNode.value!.id && (c.status === 'generating' || c.status === 'pending')) ?? null) : null,
)
const detailLatest = computed(() => (detailNode.value ? latestCandidateFor(payload.value?.candidates, detailNode.value.id) : null))
const detailBeats = computed(() => (detailNode.value ? beatsOf(payload.value, detailNode.value.id) : []))
const detailOnPath = computed(() => {
  const n = detailNode.value
  if (!n) return false
  return (payload.value?.paths.by_chapter[n.chapter_id ?? ''] ?? []).includes(n.id)
})
const detailPrev = computed(() => {
  const n = detailNode.value
  if (!n) return null
  const path = payload.value?.paths.by_chapter[n.chapter_id ?? ''] ?? []
  const i = path.indexOf(n.id)
  return i > 0 ? (state.byId.value.get(path[i - 1]) ?? null) : null
})
const detailNext = computed(() => {
  const n = detailNode.value
  if (!n) return null
  const path = payload.value?.paths.by_chapter[n.chapter_id ?? ''] ?? []
  const i = path.indexOf(n.id)
  return i >= 0 && i < path.length - 1 ? (state.byId.value.get(path[i + 1]) ?? null) : null
})
const detailIncoming = computed<StoryEdge[]>(() => (detailNode.value ? (payload.value?.edges ?? []).filter((e) => e.target_node_id === detailNode.value!.id) : []))
const detailUnowned = computed(() => payload.value?.unowned[detailNode.value?.chapter_id ?? ''] ?? [])
/** 当前场步骤进度 / 三种写作范围（纯函数；服务端另有真实校验，前端只做可用性与文案） */
const detailProgression = computed<ProgressionView | null>(() => {
  const n = detailNode.value
  if (!n) return null
  return buildProgression({
    node: n,
    beats: detailBeats.value,
    candidate: detailCandidate.value,
    nodeText: nodeText.value,
    frontier: state.frontier.value?.id === n.id,
    chapterAmbiguous: !!state.chapterSummary.value?.ambiguous,
  })
})
const detailCanWrite = computed(() => !!detailProgression.value?.canWriteScene)
const writeHint = computed(() => {
  const n = detailNode.value
  if (!n) return ''
  return detailProgression.value?.sceneHint || ''
})

watch(
  () => detailNode.value?.id,
  async (id) => {
    // 聚焦模式下正文始终可见：进入当前场就加载，不再等待「正文页签」。
    nodeText.value = id ? await hand.loadText(id) : null
  },
  { immediate: true },
)

// 亲笔落稿成功后重读该场现稿（字数/归属随图载荷刷新；「已保存」回执保留）
watch(
  () => (detailNode.value ? hand.statusOf(detailNode.value.id) : 'idle'),
  async (st) => {
    const id = detailNode.value?.id
    if (id && st === 'saved') nodeText.value = await hand.loadText(id)
  },
)
// 章正文在别处写过（候选收下 / 快照恢复 / 结构命令 / 稿纸）：正文页签的现稿与基准哈希
// 跟着刷新——否则收下后编辑器仍显示收下前的空稿（实机踩坑）；作者正在编辑时不动
watch(
  () => state.chapterSummary.value?.content_hash,
  async () => {
    const id = detailNode.value?.id
    if (!id) return
    const st = hand.statusOf(id)
    if (st === 'dirty' || st === 'saving') return
    nodeText.value = await hand.loadText(id)
  },
)

function selectNode(id: string | null) {
  state.selectNode(id)
  if (id && state.layer.value === 'work' && !detailOpen.value) {
    detailTab.value = 'plot'
  }
}
const detailShowVisual = ref(false)
function openDetail(id: string, tab: DetailTab | 'visual') {
  state.selectNode(id)
  // 分镜参考进来的「画面」= 工作区展开步里的画面参考（不再有独立画面页签）
  detailShowVisual.value = tab === 'visual'
  detailTab.value = tab === 'visual' ? 'beats' : tab
  detailOpen.value = true
  // 键盘可达：详情打开即把焦点移进 Dock（tabindex=-1 的容器），Tab 从这里走进页签与动作；
  // Esc 关闭时焦点回到原卡。此前键盘用户要穿过 Dock 的十几个表单才到卡片（实机键盘验收抓出）
  nextTick(() => (document.querySelector('.sg-detail') as HTMLElement | null)?.focus())
}
function closeDetail() {
  detailOpen.value = false
  const id = state.currentNodeId.value
  if (id) nextTick(() => (document.querySelector(`[data-node-id="${id}"]`) as HTMLElement | null)?.focus())
}
function vmOf(n: StoryNode) {
  return state.nodeVm(n)!
}
function onCardPrimary(n: StoryNode) {
  const vm = vmOf(n)
  switch (vm.primary.key) {
    case 'approve': return confirmDirection(n)
    case 'write': return openDetail(n.id, 'text')
    case 'handle_candidate': return openDetail(n.id, 'text')
    case 'next': return proposeNext()
    case 'review': return openDetail(n.id, n.content_state === 'needs_review' ? 'text' : 'plot')
    case 'cancel': if (vm.activeCandidate) void cand.cancel(vm.activeCandidate); return
    default: return openDetail(n.id, 'plot')
  }
}
/** 卡片「展开」= 右侧工作区切到展开步（画布不动） */
function expandScene(n: StoryNode) {
  openDetail(n.id, 'beats')
}
function onCardKey(ev: KeyboardEvent, n: StoryNode) {
  const path = state.board.value?.path ?? []
  const i = path.findIndex((p) => p.id === n.id)
  if (ev.key === 'ArrowRight' && i >= 0 && i < path.length - 1) {
    ev.preventDefault()
    focusNode(path[i + 1].id)
  } else if (ev.key === 'ArrowLeft' && i > 0) {
    ev.preventDefault()
    focusNode(path[i - 1].id)
  } else if (ev.key === 'ArrowDown') {
    const group = state.board.value?.proposals.find((g) => g.from?.id === n.id)
    if (group?.nodes[0]) {
      ev.preventDefault()
      focusNode(group.nodes[0].id)
    }
  } else if (ev.key === 'ArrowUp') {
    const group = state.board.value?.proposals.find((g) => g.nodes.some((x) => x.id === n.id))
    if (group?.from) {
      ev.preventDefault()
      focusNode(group.from.id)
    }
  }
}
function focusNode(id: string) {
  state.selectNode(id)
  nextTick(() => (document.querySelector(`[data-node-id="${id}"]`) as HTMLElement | null)?.focus())
}

// Esc：一次只退最上层（关闭临时面板 → 退出正文详情 → 退出场景层/阅读/分镜 → 收起输入条）
let escId: symbol | null = null
function escTop() {
  if (exportOpen.value || usageOpen.value) { exportOpen.value = false; usageOpen.value = false; return }
  if (checkOpen.value) { checkOpen.value = false; return }
  if (snapshotsOpen.value) { snapshotsOpen.value = false; return }
  if (chaptersOpen.value) { chaptersOpen.value = false; return }
  if (detailOpen.value) { closeDetail(); return }
  if (!aiBarCollapsed.value) { aiBarCollapsed.value = true; return }
  if (state.layer.value === 'read' || state.layer.value === 'storyboard') { state.setLayer('work'); return }
  if (proposals.nextResult.value) { proposals.invalidate(); return }
}
onMounted(() => { escId = pushEsc(escTop, 'story-canvas') })

// ============================================================
// 动作：方向 / 建议 / 候选 / 亲笔
// ============================================================
async function run(ops: ChangeOperation[], opts: { baseContentHash?: string | null } = {}) {
  const out = await state.applyChanges(ops, opts)
  if (!out && state.error.value) showToast(state.error.value, 'error')
  return out
}
/** 正文变更操作的基准哈希：优先取图载荷里当前章的实时版本（随每次结构事务刷新），
 *  其次取打开详情时的节点现稿版本 */
function chapterHash(): string | null {
  return state.chapterSummary.value?.content_hash ?? nodeText.value?.content_hash ?? null
}
async function confirmDirection(n: StoryNode) {
  if (n.direction_state === 'approved') return
  const out = await run([{ op: 'approve_next', node_id: n.id }])
  if (out) {
    showToast(`已确认「${n.title}」的方向；写不写、什么时候写由你决定`, 'success')
    detailTab.value = 'plot'
  }
}
async function discardDirection(n: StoryNode) {
  const ok = await showConfirm({ title: '放弃这个方向', message: `不再按「${n.title}」走？`, warning: '只影响候选方向，不改正文。' })
  if (!ok) return
  await run([{ op: 'set_direction', node_id: n.id, direction_state: 'discarded' }])
  detailOpen.value = false
}
async function proposeNext(instruction = '') {
  const anchor = state.currentNodeId.value && state.byId.value.get(state.currentNodeId.value)?.content_state !== 'empty' ? state.currentNodeId.value : null
  const out = await proposals.proposeNext({ instruction, anchorNodeId: anchor })
  if (!out && proposals.error.value) showToast(proposals.error.value, 'warning')
  return out
}
async function onAiSubmit(text: string, mode: 'ai' | 'own') {
  const chapterId = state.currentChapterId.value
  if (!chapterId) return
  if (mode === 'ai') return proposeNext(text)
  // 自己写一个：「标题：要发生的事」或整句作摘要
  const [title, ...rest] = text.split(/[:：]/)
  const summary = rest.join('：').trim() || text
  const ok = await proposals.addOwnScene({ title: (title || text).trim().slice(0, 60), summary: summary.slice(0, 300), chapterId, approve: false })
  if (ok) {
    const created = payload.value?.nodes[payload.value.nodes.length - 1]
    if (created) { state.selectNode(created.id); detailOpen.value = true; detailTab.value = 'plot' }
  }
}
async function pickProposal(c: ProposalCandidate, fromNodeId?: string | null) {
  const chapterId = state.currentChapterId.value
  if (!chapterId) return
  const ok = await proposals.approveCandidate(c, chapterId, fromNodeId ?? null)
  if (ok) {
    const node = payload.value?.nodes.find((n) => n.title === c.title && n.direction_state === 'approved' && n.created_at)
    if (node) openDetail(node.id, 'plot')
    showToast('已接进正式路径；确认后 AI 才会写这一场', 'info')
  } else if (state.error.value) showToast(state.error.value, 'error')
}
async function keepProposal(c: ProposalCandidate) {
  const chapterId = state.currentChapterId.value
  if (chapterId) await proposals.keepAsProposed([c], chapterId)
}
async function keepAll() {
  const chapterId = state.currentChapterId.value
  if (chapterId && proposals.nextResult.value) await proposals.keepAsProposed(proposals.nextResult.value.candidates, chapterId)
}
async function writeScene(n: StoryNode, beats?: ExpansionBeat[]) {
  if (n.content_state !== 'empty') return
  const out = await cand.create(n, { mode: 'write', scope: 'scene', beats })
  if (out && out.status !== 'failed') {
    detailOpen.value = true
    detailTab.value = 'text'
  } else if (cand.errors[n.id]) showToast(cand.errors[n.id], 'warning')
}
/** 只写当前步：服务端推导当前目标步骤；生成/采纳各停一次，不自动连写下一步。 */
async function writeStep() {
  const n = detailNode.value
  const p = detailProgression.value
  if (!n || !p?.canWriteStep) {
    if (p?.stepHint) showToast(p.stepHint, 'warning')
    return
  }
  if (proposals.expansion.value?.major_turn.found && !proposals.expansionStale.value) {
    showToast('展开里出现了重大转折：先在方向里确认', 'warning')
    return
  }
  const beats = proposals.expansion.value && !proposals.expansionStale.value ? proposals.expansion.value.beats : undefined
  const out = await cand.create(n, { mode: 'write_step', scope: 'beat', beats })
  if (out && out.status !== 'failed') {
    detailOpen.value = true
    detailTab.value = 'text'
  } else if (cand.errors[n.id]) showToast(cand.errors[n.id], 'warning')
}
/** 写完剩余步骤：只追加到这一场已有正文之后，不替换已写前缀。 */
async function writeRemaining() {
  const n = detailNode.value
  const p = detailProgression.value
  if (!n || !p?.canWriteRemaining) {
    if (p?.remainingHint) showToast(p.remainingHint, 'warning')
    return
  }
  const out = await cand.create(n, { mode: 'write_remaining', scope: 'remaining' })
  if (out && out.status !== 'failed') {
    detailOpen.value = true
    detailTab.value = 'text'
  } else if (cand.errors[n.id]) showToast(cand.errors[n.id], 'warning')
}
/** 亲笔确认当前步：只声明进度，不改正文、不伪造段落归属、不自动认可整场。 */
async function acceptBeat() {
  const n = detailNode.value
  const p = detailProgression.value
  if (!n || !p?.current) return
  if (!p.canAcceptBeat) {
    showToast(p.acceptHint, 'warning')
    return
  }
  const out = await run([{ op: 'accept_node', node_id: p.current.id }])
  if (out) showToast('这一步已确认写好；下一步由你决定', 'success')
}
/** 正文丢失 / 清空导致进度不可信时的显式修复（不自动清进度，不碰正文）。 */
async function resetBeatProgress() {
  const n = detailNode.value
  if (!n) return
  const ok = await showConfirm({
    title: '重新核对步骤进度',
    message: '把这一场未完成步骤的进度重置到第一步？',
    warning: '只在正文丢失或清空、进度已不可信时使用；正文一个字都不会动。',
  })
  if (!ok) return
  const out = await run([{ op: 'reset_beat_progress', node_id: n.id }], { baseContentHash: chapterHash() })
  if (out) showToast('步骤进度已重置到第一步；正文没有动', 'success')
}
async function reviseScene(n: StoryNode, mode: 'tighten' | 'expand' | 'rewrite', instruction: string) {
  // 修订待处理的单步 / 剩余草稿：继承原候选范围，只追加一次，不替换已写前缀
  const pending = (payload.value?.candidates ?? []).find((c) => c.node_id === n.id && c.status === 'pending') ?? null
  const scope = pending ? scopeOfCandidate(pending) : undefined
  const out = await cand.create(n, { mode, instruction, scope })
  if (out && out.status !== 'failed') detailTab.value = 'text'
  else if (cand.errors[n.id]) showToast(cand.errors[n.id], 'warning')
}
async function revertChange(label: string) {
  const n = detailNode.value
  if (n) await reviseScene(n, 'rewrite', `改回原方向：${label || '去掉正文新增的重要变化'}`)
}
async function saveFields(fields: Record<string, unknown>) {
  const n = detailNode.value
  if (!n) return
  const out = await run([{ op: 'update_node', node_id: n.id, fields }])
  if (out) showToast('已保存', 'success')
}
async function removeNode(action: 'keep' | 'delete') {
  const n = detailNode.value
  if (!n) return
  const ops: ChangeOperation[] = [{ op: 'remove_node', node_id: n.id, content_action: action }]
  await hand.flush(n.id)
  await run(ops, { baseContentHash: chapterHash() })
  detailOpen.value = false
}
async function duplicateNode() {
  const n = detailNode.value
  if (!n) return
  await hand.flush(n.id)
  await run([{ op: 'duplicate_scene', node_id: n.id }], { baseContentHash: chapterHash() })
}
async function splitNode(paragraphIndex: number) {
  const n = detailNode.value
  if (!n) return
  await hand.flush(n.id)
  const out = await run([{ op: 'split_scene', node_id: n.id, paragraph_index: paragraphIndex }], { baseContentHash: chapterHash() })
  if (out) showToast('已拆成两场', 'success')
}
async function mergeNode(intoNodeId: string) {
  const n = detailNode.value
  if (!n) return
  await hand.flush(n.id)
  await run([{ op: 'merge_scene', node_id: n.id, into_node_id: intoNodeId }], { baseContentHash: chapterHash() })
  detailOpen.value = false
}
async function reorderNode(dir: 'earlier' | 'later') {
  const n = detailNode.value
  if (!n) return
  const anchor = dir === 'earlier' ? detailPrev.value : detailNext.value
  if (!anchor) return
  await hand.flush(n.id)
  const op: ChangeOperation = dir === 'earlier'
    ? { op: 'reorder_node', node_id: n.id, before_node_id: anchor.id }
    : { op: 'reorder_node', node_id: n.id, after_node_id: anchor.id }
  const out = await run([op], { baseContentHash: chapterHash() })
  if (out) showToast('已调整顺序：正文随图序一起移动；后面的场请确认衔接', 'info')
}

async function acknowledge() {
  const n = detailNode.value
  if (n) await run([{ op: 'acknowledge_review', node_id: n.id }])
}
async function acceptNode() {
  const n = detailNode.value
  if (!n) return
  const ok = await hand.flush(n.id)
  if (!ok && hand.statusOf(n.id) !== 'saved') {
    showToast('这一场的文字还没保存成功：先保存再认可', 'warning')
    return
  }
  await run([{ op: 'accept_node', node_id: n.id }])
}
async function ownershipAction(action: 'keep_direction' | 'rebind', blockIndex?: number) {
  const n = detailNode.value
  if (!n) return
  const op: ChangeOperation = { op: 'resolve_ownership', node_id: n.id, action, ...(blockIndex !== undefined ? { block_index: blockIndex } : {}) } as ChangeOperation
  const out = await run([op], { baseContentHash: chapterHash() })
  if (out) {
    nodeText.value = await hand.loadText(n.id)
    showToast(action === 'rebind' ? '已把这段正文绑定为这一场' : '已改为只保留方向，文字留作普通正文', 'success')
  }
}
function onTextEdit(html: string) {
  const n = detailNode.value
  if (n) hand.edit(n.id, html)
}
async function onRunCheck() {
  await runChapterCheck()
}
function openPaper() { void onRunCheck() }

// ---- 当前场工作区·推进步：内部步骤就地编辑（accepted 前缀服务端也会拒绝） ----
const ACCEPTED_BEAT_HINT = '这一步已经写入进度：可以修改后续步骤，或在正文里直接修改'
function beatById(id: string): StoryNode | null {
  return payload.value?.nodes.find((n) => n.id === id) ?? null
}
async function saveBeat(id: string, fields: { beat_kind: string; title: string; summary: string; visual: Record<string, string | undefined> | null }) {
  if (beatById(id)?.content_state === 'accepted') { showToast(ACCEPTED_BEAT_HINT, 'warning'); return }
  await run([{ op: 'update_node', node_id: id, fields }])
}
async function addBeat(fields: { beat_kind: string; title: string; summary: string; visual: Record<string, string | undefined> | null }) {
  const n = detailNode.value
  if (!n) return
  await run([{ op: 'add_node', node: { kind: 'beat', parent_id: n.id, direction_state: 'approved', origin: 'author', ...fields } }])
}
async function removeBeat(id: string) {
  if (beatById(id)?.content_state === 'accepted') { showToast(ACCEPTED_BEAT_HINT, 'warning'); return }
  await run([{ op: 'set_direction', node_id: id, direction_state: 'discarded' }])
}
async function moveBeat(id: string, dir: -1 | 1) {
  const beats = detailNode.value ? beatsOf(payload.value, detailNode.value.id) : []
  const i = beats.findIndex((b) => b.id === id)
  const j = i + dir
  if (i < 0 || j < 0 || j >= beats.length) return
  if (beats[i].content_state === 'accepted' || beats[j].content_state === 'accepted') {
    showToast(ACCEPTED_BEAT_HINT, 'warning')
    return
  }
  const order = beats.map((b) => b.id)
  ;[order[i], order[j]] = [order[j], order[i]]
  await run(order.map((bid, k) => ({ op: 'update_node', node_id: bid, fields: { position: k } })) as ChangeOperation[])
}
async function expandSceneAi() {
  const n = detailNode.value
  if (n) await proposals.proposeExpansion(n)
}
async function keepExpansion() {
  const n = detailNode.value
  if (n && proposals.expansion.value) await proposals.keepExpansion(n, proposals.expansion.value.beats)
}
/** 展开步里的「写这一场」：带上（可能已被作者改过的）展开步骤，原位切到正文步 */
function writeWithBeats(beats?: ExpansionBeat[]) {
  const n = detailNode.value
  if (!n) return
  if (proposals.expansion.value?.major_turn.found && !proposals.expansionStale.value) {
    showToast('展开里出现了重大转折：先在方向里确认', 'warning')
    return
  }
  void writeScene(n, beats)
}
function updateExpansionBeat(i: number, beat: ExpansionBeat) {
  if (proposals.expansion.value) proposals.expansion.value.beats.splice(i, 1, beat)
}
function removeExpansionBeat(i: number) {
  if (proposals.expansion.value) proposals.expansion.value.beats.splice(i, 1)
}

// ============================================================
// 空作品：从一个念头开始 / 先亲手写
// ============================================================
const premiseDraft = ref('')
/** 书名（可空）：从案头「新建故事」直接进画布时在这里起名；留空取念头的第一句（与旧建书页同口径） */
const bookTitleDraft = ref('')
const UNTITLED_STORY_TITLE = '新故事'
const starting = ref(false)
async function applyBookTitle(premise: string) {
  const bookId = state.bookId.value
  if (!bookId) return
  const current = (store.currentBook.value as unknown as { title?: string } | null)?.title ?? ''
  const derived = bookTitleDraft.value.trim() || premise.trim().split(/[。！？!?\n]/)[0].slice(0, 24)
  if (derived && (current === UNTITLED_STORY_TITLE || (bookTitleDraft.value.trim() && bookTitleDraft.value.trim() !== current))) {
    try { await store.updateBook(bookId, { title: derived }) } catch { /* 改名失败不影响创作 */ }
  }
}
// 已有图（启用画布/刷新恢复）时把图上的念头带回输入框，主行动可直接用
watch(
  () => state.premise.value,
  (p) => {
    if (p && !premiseDraft.value.trim()) premiseDraft.value = p
  },
  { immediate: true },
)
// 首屏建议进入文档流后，窄屏可能落在折叠线以下；返回时把建议露到顶栏下方。
// 只滚根容器，念头仍在上方可回看；故事地图的浮层与视口不做任何滚动。
watch(
  () => proposals.nextResult.value,
  async (out) => {
    if (!out || !showStartScreen.value) return
    await nextTick()
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    proposalsHostEl.value?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  },
)
async function formStart() {
  if (!state.bookId.value) return
  starting.value = true
  try {
    await applyBookTitle(premiseDraft.value)
    if (!payload.value) {
      const created = await state.ensureGraph({ premise: premiseDraft.value.trim() || undefined })
      if (!created) {
        if (state.error.value) showToast(state.error.value, 'error')
        return
      }
    } else if (premiseDraft.value.trim() !== state.premise.value) {
      await run([{ op: 'set_premise', premise: premiseDraft.value.trim() }])
    }
    const out = await proposeNext('')
    if (!out && proposals.error.value) showToast(proposals.error.value, 'warning')
  } finally {
    starting.value = false
  }
}
async function handwriteStart() {
  if (!state.bookId.value) return
  const chapterId = state.currentChapterId.value
  if (!chapterId) return
  await applyBookTitle(premiseDraft.value)
  if (!payload.value) {
    const created = await state.ensureGraph({})
    if (!created) return
  }
  const out = await run([
    { op: 'add_node', node: { client_id: 'first', title: '第一场', chapter_id: chapterId, direction_state: 'proposed', origin: 'author' } },
    { op: 'approve_next', node_id: 'first' },
  ])
  if (out) {
    const node = out.nodes.find((n) => n.title === '第一场') ?? out.nodes[out.nodes.length - 1]
    if (node) openDetail(node.id, 'text')
  }
}
async function enableCanvasForBook() {
  if (!state.bookId.value) return
  const created = await state.ensureGraph({})
  if (created) {
    rememberWorkForm(state.bookId.value, 'canvas')
    if (unownedCount.value) showToast('已启用故事画布；本章已有的亲笔正文保留为未归属正文，可随时绑定到场景', 'info')
  } else if (state.error.value) showToast(state.error.value, 'error')
}

// ============================================================
// 章节 / 导入 / 导出 / 快照 / 用量 / 阅读检查
// ============================================================
async function selectChapter(id: string) {
  await hand.flushAll()
  state.setChapter(id)
  chaptersOpen.value = false
  await nextTick()
  fitted = false
  await fitToContent()
}
async function newChapter() {
  if (isShortStory.value) { showToast('短篇只有一篇正文，不能新增章节', 'warning'); return }
  if (!state.bookId.value) return
  const maxNumber = store.chapters.value.length ? Math.max(...store.chapters.value.map((c) => c.chapter_number)) : 0
  try {
    const ch = await store.createChapter({ chapter_number: maxNumber + 1, chapter_name: `第${maxNumber + 1}章`, title: '', outline_text: '', content_text: '', status: 'draft' } as never)
    chaptersOpen.value = false
    await state.reload()
    if (ch) state.setChapter(ch.id)
    await nextTick()
    fitted = false
    await fitToContent()
  } catch (e: any) {
    showToast('新建章节失败：' + (e?.message || '未知错误'), 'error')
  }
}
async function importOutline() {
  const ok = await showConfirm({ title: '导入旧大纲', message: '把书级大纲的每一行导入为候选场景（建议）？', warning: '只生成候选，不改正文，不自动确认方向。' })
  if (!ok) return
  const out = await storyGraphApi.importOutline(state.graphId.value!, state.currentChapterId.value ?? undefined)
  if (out) {
    state.payload.value = out
    showToast(`已导入 ${((out.imported as { node_ids?: string[] })?.node_ids ?? []).length} 个候选场景`, 'success')
  } else if (state.error.value) showToast(state.error.value, 'error')
}
async function doExport(kind: 'manuscript' | 'storyboard') {
  exportOpen.value = false
  if (!state.graphId.value) return
  try {
    const out = await storyGraphApi.exportMarkdown(state.graphId.value, kind)
    const ok = downloadTextFile(out.filename, out.content)
    showToast(ok ? `已导出 ${out.filename}` : '导出失败：浏览器不允许下载', ok ? 'success' : 'error')
  } catch (e) { showToast(describeGraphError(e), 'error') }
}
const snapshots = ref<SnapshotInfo[]>([])
async function toggleSnapshots() {
  snapshotsOpen.value = !snapshotsOpen.value
  if (snapshotsOpen.value && state.graphId.value) {
    try { snapshots.value = (await storyGraphApi.listSnapshots(state.graphId.value)).snapshots } catch { snapshots.value = [] }
  }
}
async function restoreSnapshot(id: string) {
  await hand.flushAll()
  const out = await storyGraphApi.restoreSnapshot(state.graphId.value!, id, { base_content_hash: chapterHash() ?? undefined }).catch((e) => { showToast(describeGraphError(e), 'error'); return null })
  if (out) {
    state.payload.value = out
    snapshotsOpen.value = false
    if (state.currentChapterId.value) await state.syncChapterToStore(state.currentChapterId.value)
    showToast('已恢复到快照（恢复前的状态已另存）', 'success')
  }
}
async function createSnapshot(reason: string, label: string) {
  const out = await storyGraphApi.createSnapshot(state.graphId.value!, { chapter_id: state.currentChapterId.value ?? undefined, reason, label: label || undefined }).catch((e) => { showToast(describeGraphError(e), 'error'); return null })
  if (out) { snapshots.value = [out, ...snapshots.value]; showToast('已存一份快照', 'success') }
}
async function toggleUsage() {
  usageOpen.value = !usageOpen.value
  if (usageOpen.value && state.bookId.value) {
    try { usage.value = await storyGraphApi.bookUsage(state.bookId.value) } catch { usage.value = null }
  }
}

// ---- 阅读模式数据（Chapter 实际内容）----
const reading = computed<ReadingChapter[]>(() =>
  buildReading(
    store.chapters.value.map((c) => ({ id: c.id, number: c.chapter_number, title: (c as { title?: string }).title || c.chapter_name || `第${c.chapter_number}章`, content_text: c.content_text })),
    payload.value,
    { showUnwritten: true },
  ),
)
async function ensureFreshChapters() {
  if (state.bookId.value) {
    try {
      const list = (await chapterApi.getAll(state.bookId.value!)) as never[]
      store.chapters.value = list as never
    } catch { /* 用 store 现有章节 */ }
  }
}
async function openReading() {
  await hand.flushAll()
  await ensureFreshChapters()
  state.setLayer('read')
  detailOpen.value = false
}
function openStoryboard() { state.setLayer('storyboard'); detailOpen.value = false }
function backToNode(nodeId: string) {
  state.setLayer('work')
  nextTick(() => { focusNode(nodeId); detailTab.value = 'text'; detailOpen.value = true })
}
function backToUnowned(chapterId: string) {
  state.setChapter(chapterId)
  state.setLayer('work')
  showToast('这段文字还没有归属到场景：选中或新建一场后，在正文页签里「绑定为这一场」', 'info')
}
function goPaper() {
  if (isShortStory.value) { showToast('短篇只有单篇正文，在画布中编辑整篇即可', 'info'); return }
  if (!state.bookId.value) return
  rememberWorkForm(state.bookId.value, 'paper')
  void hand.flushAll().then(() => router.push({ name: 'workspace', params: { bookId: state.bookId.value!, chapterId: state.currentChapterId.value ?? undefined } }))
}
function goLibrary() { router.push({ name: 'library' }) }

const chapterNumber = computed(() => state.chapterSummary.value?.number ?? 1)
const isShortStory = computed(() => store.currentBook.value?.work_kind === 'short_story')
const layerLabel = computed(() => ({ work: '作品层', scene: '作品层', read: '阅读', storyboard: '分镜参考' })[state.layer.value])
const workLabel = computed(() => isShortStory.value ? '单篇正文' : `第 ${chapterNumber.value} 章 · ${layerLabel.value}`)
/** 顶栏收敛（22 文档 P1-8）：常驻只有当前创作（画布）、阅读、章节；其余进「更多」；稿纸是工作形态切换单独放 */
const moreOpen = ref(false)
const chapterNeedsRecheck = computed(() => !!state.chapterSummary.value?.needs_recheck)
function openMoreItem(fn: () => void) {
  moreOpen.value = false
  fn()
}

/** 正文页签动作分发（模板里经 @text 透传，避免 20 个具名事件 drilling） */
function onTextAction(action: string, payloadArg?: unknown) {
  const n = detailNode.value
  if (!n) return
  const p = payloadArg as { mode?: 'tighten' | 'expand' | 'rewrite'; instruction?: string; action?: 'keep_direction' | 'rebind'; blockIndex?: number } | undefined
  switch (action) {
    case 'write': return writeScene(n)
    case 'write-remaining': return writeRemaining()
    case 'revise': return reviseScene(n, p?.mode ?? 'rewrite', p?.instruction ?? '')
    case 'apply': if (detailCandidate.value) return cand.apply(detailCandidate.value); return
    case 'cancel': if (cand.busy.creating[n.id]) return cand.cancelCreating(n); if (detailCandidate.value) return cand.cancel(detailCandidate.value); return
    case 'discard': if (detailCandidate.value) return cand.discard(detailCandidate.value); return
    case 'discard-candidate': return cand.discard({ id: String(payloadArg) } as StoryCandidate)
    case 'edit-candidate': if (detailCandidate.value) cand.editCandidate(detailCandidate.value, String(payloadArg)); return
    case 'edit-text': return onTextEdit(String(payloadArg))
    case 'retry-save': return hand.flush(n.id)
    case 'retry-with-mine': return hand.retryWithMine(n.id)
    case 'revert-change': return revertChange(String(payloadArg ?? ''))
    case 'accept-node': return acceptNode()
    case 'ownership': return ownershipAction(p?.action ?? 'keep_direction', p?.blockIndex)
    case 'open-paper': return openPaper()
    case 'run-check': return onRunCheck()
  }
}

// 离开：冲刷手写与候选手编、保存视野
onBeforeUnmount(async () => {
  if (escId) { removeEsc(escId); escId = null }
  await state.flushView()
})
</script>

<template>
  <div class="sg-view" :class="{ 'sg-view--narrow': false, 'sg-view--start': showStartScreen }" data-testid="story-canvas">
    <!-- 顶栏：作品 · 章 · 工作形态切换 · 视图 · 章节 · 快照 · 用量 · 导出 -->
    <header class="sg-topbar">
      <button type="button" class="sg-topbar__back" title="回案头" @click="goLibrary"><Icon name="arrow-left" :size="16" /></button>
      <div class="sg-topbar__title">
        <strong>{{ store.currentBook.value?.title || '作品' }}</strong>
        <span class="muted">{{ workLabel }}</span>
        <span v-if="unownedCount" class="sg-topbar__flag" :title="`本章有 ${unownedCount} 处亲笔正文（连续的段落）未归属到场景`">{{ unownedCount }} 处未归属正文</span>
      </div>
      <nav class="sg-topbar__views" role="tablist" aria-label="视图">
        <button type="button" role="tab" :aria-selected="state.layer.value === 'work' && !detailOpen" :class="{ active: state.layer.value === 'work' && !detailOpen }" :disabled="!payload" @click="state.setLayer('work'); detailOpen = false">故事地图</button>
        <button v-if="detailOpen && detailNode" type="button" role="tab" aria-selected="true" class="active">当前场</button>
        <button type="button" role="tab" :aria-selected="state.layer.value === 'read'" :disabled="!payload" @click="openReading">阅读</button>
      </nav>
      <button v-if="chapterNeedsRecheck && payload" type="button" class="sg-topbar__pill" title="本章改动过：上次的检查结果已经过期" data-testid="sg-recheck-pill" @click="runChapterCheck">本章需检查</button>
      <div class="sg-topbar__tools">
        <button v-if="!isShortStory" type="button" class="btn-secondary btn-ghost" :disabled="!payload" title="章节目录：每章已写/未写/需复核" @click="chaptersOpen = !chaptersOpen"><Icon name="book-open" :size="16" /><span>章节</span></button>
        <div class="sg-topbar__menu">
          <button type="button" class="btn-secondary btn-ghost" :disabled="!payload" aria-haspopup="menu" :aria-expanded="moreOpen" data-testid="sg-more-open" @click="moreOpen = !moreOpen">更多</button>
          <div v-if="moreOpen" class="sg-menu" role="menu" aria-label="更多工具" @keydown.esc.stop="moreOpen = false">
            <button type="button" role="menuitem" class="sg-menu__item" data-testid="sg-check-open" @click="openMoreItem(openCheck)"><Icon name="check-circle" :size="14" /> 本章检查</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="openMoreItem(openStoryboard)">分镜参考</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="openMoreItem(toggleSnapshots)">操作快照</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="openMoreItem(toggleUsage)">AI 用量</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="openMoreItem(() => (exportOpen = true))">导出…</button>
          </div>
          <div v-if="exportOpen" class="sg-menu sg-menu--export" role="menu" aria-label="导出" @keydown.esc.stop="exportOpen = false">
            <button type="button" role="menuitem" class="sg-menu__item" @click="exportOpen = false; doExport('manuscript')">纯正文 Markdown（清除过程标识）</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="exportOpen = false; doExport('storyboard')">文字分镜参考 Markdown</button>
            <button type="button" role="menuitem" class="sg-menu__item" @click="exportOpen = false">返回</button>
          </div>
        </div>
        <button v-if="!isShortStory" type="button" class="btn-secondary btn-ghost sg-topbar__paper" title="回到稿纸（普通章节写作形态；亲笔与整章编辑）" @click="goPaper"><Icon name="pencil-square" :size="16" /><span>稿纸</span></button>
      </div>
    </header>

    <!-- 加载 / 失败 -->
    <div v-if="loading" class="sg-state" role="status"><span class="sg-state__pulse" aria-hidden="true"></span>正在打开故事画布…</div>
    <div v-else-if="state.loadError.value" class="sg-state sg-state--error" role="alert">
      <p>{{ state.loadError.value }}</p>
      <div class="sg-state__tools">
        <button type="button" class="btn-secondary btn-ghost" @click="state.load(state.bookId.value!, state.chapterId.value)">重试</button>
        <button type="button" class="btn-secondary btn-ghost" @click="goPaper">到稿纸阅读与编辑</button>
      </div>
    </div>

    <!-- 空作品：一个念头与一个主行动，同时保留「先亲手写」 -->
    <section v-else-if="showStartScreen" class="sg-start" aria-label="开始一个故事">
      <h1 class="sg-start__title">从一个念头开始</h1>
      <p class="sg-start__hint">不需要先建设世界，也不需要完整大纲。写下一句话，AI 先给你几种开篇方式；怎么开始、之后每一步都由你决定。</p>
      <label v-if="!state.graphId.value" class="sg-start__book">书名 <span class="muted">（留空取念头的第一句）</span>
        <input v-model="bookTitleDraft" class="sg-start__input sg-start__input--title" maxlength="80" aria-label="书名（可空）" />
      </label>
      <textarea v-autogrow v-model="premiseDraft" class="sg-start__input sg-start__input--premise" rows="3" maxlength="500" placeholder="例：雨夜，一个已经退休的公交司机再次坐上自己过去的线路。" aria-label="这个故事的念头" />
      <div class="sg-start__tools">
        <button type="button" class="btn-primary btn-primary-instrument" :disabled="starting || !premiseDraft.trim()" @click="formStart">{{ starting ? '正在想开篇…' : '想几种开篇' }}</button>
        <button type="button" class="btn-secondary btn-ghost" :disabled="starting" @click="handwriteStart">先亲手写</button>
        <button v-if="unownedCount && !state.graphId.value" type="button" class="btn-secondary btn-ghost" :disabled="starting" @click="enableCanvasForBook">保留现有正文，启用画布</button>
      </div>
      <p v-if="unownedCount" class="sg-start__hint">这一章已经有 {{ unownedCount }} 处亲笔正文（连续的段落算一处）——它们会原样保留，之后可以绑定到场景。</p>
    </section>

    <!-- 作品层画布 -->
    <section v-else-if="state.layer.value === 'work'" v-show="!detailOpen" class="sg-canvas-wrap" aria-label="故事地图（作品层）">
      <div class="sg-canvas-toolbar">
        <button type="button" class="sg-tool" title="回到当前位置" @click="backToCurrent"><Icon name="crosshair" :size="16" /><span>回到当前位置</span></button>
        <button type="button" class="sg-tool" title="整理摆放（只调整视图，不改正文顺序）" @click="state.saveView({ positions: Object.fromEntries(Object.entries(positions).map(([k, p]) => [k, [p.x, p.y]])) }); Object.keys(localPositions).forEach((k) => delete localPositions[k])"><Icon name="wand" :size="16" /><span>整理摆放</span></button>
        <label class="sg-tool sg-tool--check"><input v-model="showDiscarded" type="checkbox" /> 显示已放弃</label>
        <span class="muted sg-canvas-toolbar__hint">拖动卡片只改摆放；方向键在场景间移动，Enter 打开</span>
      </div>
      <div
        ref="canvasEl"
        class="sg-canvas"
        tabindex="-1"
        @wheel="onWheel"
        @pointerdown="onPointerDown($event)"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
      >
        <div class="sg-canvas__world" :style="{ transform: `translate(${viewport.x}px, ${viewport.y}px) scale(${viewport.zoom})` }">
          <StoryEdgeLayer :edges="visibleEdges" :positions="mergedPositions" :visible-ids="visibleIds()" :selected-id="state.currentNodeId.value" :card-w="CARD_W" :card-h="CARD_H" />
          <template v-for="n in state.board.value?.path ?? []" :key="n.id">
            <StoryNodeCard
              :vm="vmOf(n)"
              :selected="state.currentNodeId.value === n.id"
              :dimmed="!!state.currentNodeId.value && state.currentNodeId.value !== n.id && !visibleEdges.some((e) => e.source_node_id === state.currentNodeId.value || e.target_node_id === state.currentNodeId.value)"
              :style="{ left: `${mergedPositions[n.id]?.x ?? 0}px`, top: `${mergedPositions[n.id]?.y ?? 0}px` }"
              :data-node-id="n.id"
              @pointerdown.stop="onPointerDown($event, n.id)"
              @select="selectNode(n.id)"
              @open="(t) => openDetail(n.id, t)"
              @primary="onCardPrimary(n)"
              @expand="expandScene(n)"
              @keydown="(ev) => onCardKey(ev, n)"
            />
          </template>
          <template v-for="g in state.board.value?.proposals ?? []" :key="g.from?.id ?? 'root'">
            <StoryNodeCard
              v-for="n in g.nodes"
              :key="n.id"
              :vm="vmOf(n)"
              :selected="state.currentNodeId.value === n.id"
              :dimmed="!!state.currentNodeId.value && state.currentNodeId.value !== n.id"
              :style="{ left: `${mergedPositions[n.id]?.x ?? 0}px`, top: `${mergedPositions[n.id]?.y ?? 0}px` }"
              :data-node-id="n.id"
              @pointerdown.stop="onPointerDown($event, n.id)"
              @select="selectNode(n.id)"
              @open="(t) => openDetail(n.id, t)"
              @primary="onCardPrimary(n)"
              @expand="expandScene(n)"
              @keydown="(ev) => onCardKey(ev, n)"
            />
          </template>
        </div>
      </div>
      <p v-if="!(state.board.value?.path.length || state.board.value?.proposals.length)" class="sg-canvas__empty">这一章还没有场景——在下面写一句话加一场，或选「{{ proposingOpening ? '想开篇' : '想下一步' }}」让 AI 给几种可能。</p>

    </section>

    <!-- 阅读全稿 -->
    <StoryReadingView v-else-if="state.layer.value === 'read'" :chapters="reading" :current-chapter-id="state.currentChapterId.value" :short-story="isShortStory" @back-to-node="backToNode" @back-to-unowned="backToUnowned" @close="state.setLayer('work')" />

    <!-- 分镜参考 -->
    <StoryboardReference v-else-if="state.layer.value === 'storyboard' && payload && state.currentChapterId.value" :payload="payload" :chapter-id="state.currentChapterId.value" :current-chapter-number="chapterNumber" :short-story="isShortStory" @back-to-node="backToNode" @export="doExport('storyboard')" @edit-scene="(id) => { state.setLayer('work'); openDetail(id, 'visual') }" @back="state.setLayer('work')" />

    <!-- 开篇 / 下一步建议 + AI 输入条：空作品首屏走同一滚动流；故事地图保留浮层（不写正式图） -->
      <div v-if="state.layer.value === 'work' && !detailOpen && (proposals.nextResult.value || proposals.busyNext.value || proposals.error.value)" ref="proposalsHostEl" class="sg-proposals-host">
        <StoryProposalList
          :candidates="proposals.nextResult.value?.candidates ?? []"
          :busy="proposals.busyNext.value || state.busy.value"
          :error="proposals.error.value"
          :stale="proposals.nextStale.value"
          :opening="proposingOpening"
          @pick="(c) => pickProposal(c, proposals.nextResult.value?.anchor_node_id)"
          @pick-edited="(c, edits) => pickProposal({ ...c, title: edits.title, summary: edits.summary, change: edits.change || undefined }, proposals.nextResult.value?.anchor_node_id)"
          @keep="keepProposal"
          @keep-all="keepAll"
          @dismiss="proposals.invalidate()"
          @retry="proposeNext('')"
        />
      </div>
    <StoryAiBar v-if="state.layer.value === 'work' && !detailOpen && !loading && !state.loadError.value" v-model:collapsed="aiBarCollapsed" :busy="proposals.busyNext.value || state.busy.value || starting" :opening="proposingOpening" @submit="onAiSubmit" />
    <!-- 详情 Dock -->
    <StoryNodeDetail
      v-if="detailOpen && detailNode"
      :node="detailNode"
      :tab="detailTab"
      :prev-node="detailPrev"
      :next-node="detailNext"
      :incoming-edges="detailIncoming"
      :beats="detailBeats"
      :expansion="proposals.expansion.value?.beats ?? null"
      :expansion-major-turn="proposals.expansion.value?.major_turn ?? null"
      :expansion-stale="proposals.expansionStale.value"
      :busy-expand="proposals.busyExpand.value"
      :show-visual="detailShowVisual"
      :path-connected="detailOnPath"
      :can-write="detailCanWrite"
      :write-hint="writeHint"
      :busy="state.busy.value"
      :candidate="detailCandidate"
      :latest-candidate="detailLatest"
      :node-text="nodeText"
      :unowned="detailUnowned"
      :handwrite-status="hand.statusOf(detailNode.id)"
      :handwrite-html="hand.slot(detailNode.id).html"
      :handwrite-error="hand.errorOf(detailNode.id)"
      :patch-status="cand.patchStatus(detailCandidate?.id ?? '')"
      :busy-creating="!!cand.busy.creating[detailNode.id]"
      :busy-applying="!!detailCandidate && !!cand.busy.applying[detailCandidate.id]"
      :busy-cancelling="!!detailCandidate && !!cand.busy.cancelling[detailCandidate.id]"
      :text-error="cand.errors[detailNode.id] || null"
      :chapter-needs-recheck="!!state.chapterSummary.value?.needs_recheck"
      :draft-dirty="hand.statusOf(detailNode.id) === 'dirty'"
      :progress="cand.progress[detailNode.id] ?? null"
      :progression="detailProgression"
      :creating-scope="cand.creatingScope[detailNode.id] ?? null"
      @update:tab="(t) => (detailTab = t)"
      @close="closeDetail"
      @save-fields="saveFields"
      @confirm-direction="confirmDirection(detailNode)"
      @discard-direction="discardDirection(detailNode)"
      @remove-node="removeNode"
      @duplicate="duplicateNode"
      @split="splitNode"
      @merge="mergeNode"
      @reorder="reorderNode"
      @acknowledge="acknowledge"
      @expand-ai="expandSceneAi"
      @keep-expansion="keepExpansion"
      @dismiss-expansion="proposals.expansion.value = null"
      @write-with-beats="writeWithBeats"
      @write-step="writeStep"
      @write-remaining="writeRemaining"
      @accept-beat="acceptBeat"
      @reset-progress="resetBeatProgress"
      @save-beat="saveBeat"
      @add-beat="addBeat"
      @remove-beat="removeBeat"
      @move-beat="moveBeat"
      @update-expansion-beat="updateExpansionBeat"
      @remove-expansion-beat="removeExpansionBeat"
      @text="onTextAction"
    />

    <!-- 章节目录 / 快照 / 用量 -->
    <StoryChapterDrawer
      v-if="!isShortStory"
      :open="chaptersOpen"
      :chapters="state.chapters.value"
      :current-id="state.currentChapterId.value"
      :busy="state.busy.value"
      :has-outline="hasOutline"
      @select="selectChapter"
      @close="chaptersOpen = false"
      @new-chapter="newChapter"
      @import-outline="importOutline"
      @run-check="runChapterCheck"
    />
    <!-- 本章检查（真实运行；结果或降级） -->
    <div v-if="checkOpen" class="sg-check-host">
      <StoryChapterCheck :summary="checkSummary" :running="checkRunning" :error="checkError" :chapter-title="checkChapterTitle" :short-story="isShortStory" @run="runChapterCheck" @close="checkOpen = false" />
    </div>
    <StorySnapshotsPanel :snapshots="snapshots" :open="snapshotsOpen" :busy="state.busy.value" :chapter-id="state.currentChapterId.value" @close="snapshotsOpen = false" @restore="restoreSnapshot" @create="createSnapshot" />
    <div v-if="usageOpen" class="sg-usage" role="dialog" aria-label="故事画布用量" @keydown.esc.stop="usageOpen = false">
      <header><strong>故事画布的 AI 用量</strong><button type="button" class="sg-link" @click="usageOpen = false">关闭</button></header>
      <p class="muted">画布用与稿纸相同的模型设置（想下一步/对账走分析模型，写这一场走写作模型）。</p>
      <button type="button" class="btn-secondary btn-ghost" data-testid="sg-model-settings" @click="openModelSettings(); usageOpen = false">模型与 API 设置…</button>
      <p v-if="!usage">正在统计…</p>
      <template v-else>
        <p class="muted">共 {{ usage.totals.calls }} 次 · {{ usage.totals.total_tokens }} token · 只有你的动作才会产生调用</p>
        <ul>
          <li v-for="s in usage.by_stage" :key="s.stage"><span>{{ s.label }}</span><span>{{ s.calls }} 次 · {{ s.total_tokens }} token</span></li>
          <li v-if="!usage.by_stage.length" class="muted">还没有调用</li>
        </ul>
      </template>
    </div>
  </div>
</template>



<style scoped>
.sg-view { position: relative; display: flex; flex-direction: column; height: 100%; min-height: 0; background: var(--surface-desk); overflow: hidden; color: var(--text-primary); }
.sg-topbar { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-2) var(--space-4); border-bottom: 1px solid var(--line-faint); background: var(--surface-panel); flex-wrap: wrap; }
.sg-topbar__back { background: none; border: 0; color: var(--text-muted); cursor: pointer; padding: 4px; border-radius: var(--radius-sm); }
.sg-topbar__back:hover { background: var(--surface-well); }
.sg-topbar__title { display: flex; align-items: baseline; gap: var(--space-2); min-width: 0; }
.sg-topbar__title strong { font-size: var(--text-base); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 260px; }
.sg-topbar__title .muted { font-size: var(--text-xs); white-space: nowrap; }
.sg-topbar__flag { font-size: var(--text-xs); color: var(--accent-600); background: var(--mint-bg); border: 1px solid var(--mint-line); border-radius: var(--radius-pill); padding: 0 8px; white-space: nowrap; }
.sg-topbar__views { display: inline-flex; padding: 2px; border-radius: var(--radius-pill); background: var(--surface-well); }
.sg-topbar__views button { font: inherit; font-size: var(--text-xs); padding: 3px 12px; border-radius: var(--radius-pill); border: 0; background: transparent; color: var(--text-secondary); cursor: pointer; }
.sg-topbar__views button.active { background: var(--surface-card); color: var(--text-primary); }
.sg-topbar__views button:disabled { color: var(--text-faint); cursor: default; }
.sg-topbar__tools { margin-left: auto; display: flex; align-items: center; justify-content: flex-end; gap: var(--space-1); flex-shrink: 0; flex-wrap: wrap; }
.sg-topbar__tools > * { flex-shrink: 0; white-space: nowrap; }
.sg-topbar__title { flex: 1 1 auto; }
.sg-topbar__menu { position: relative; }
.sg-topbar__pill { font: inherit; font-size: var(--text-xs); padding: 2px 10px; border-radius: var(--radius-pill); border: 1px solid color-mix(in srgb, var(--warn) 45%, transparent); background: color-mix(in srgb, var(--warn) 8%, transparent); color: var(--warn); cursor: pointer; white-space: nowrap; }
.sg-topbar__paper { margin-left: var(--space-2); }
.sg-menu--export { right: 0; }
.sg-menu__item > svg { vertical-align: -2px; margin-right: 4px; }
.sg-start__book { display: flex; flex-direction: column; gap: 4px; align-items: center; font-size: var(--text-xs); color: var(--text-muted); }
.sg-start__input--title { width: min(320px, 100%); font-size: var(--text-sm); padding: 6px 10px; text-align: center; }

.sg-menu { position: absolute; right: 0; top: calc(100% + 4px); z-index: 30; min-width: 220px; padding: 4px; background: var(--surface-float); border: 1px solid var(--line); border-radius: var(--radius-md); box-shadow: 0 12px 32px rgba(3,10,22,.18); display: flex; flex-direction: column; }
.sg-menu__item { font: inherit; font-size: var(--text-sm); text-align: left; padding: 6px 10px; border: 0; background: none; color: var(--text-primary); cursor: pointer; border-radius: var(--radius-sm); }
.sg-menu__item:hover { background: var(--surface-well); }

.sg-state { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-3); font-size: var(--text-md); color: var(--text-secondary); }
.sg-state--error { color: var(--warn); }
.sg-state__pulse { width: 10px; height: 10px; border-radius: 50%; background: var(--mint); animation: sg-pulse 1.2s ease-in-out infinite; }
.sg-state__tools { display: flex; gap: var(--space-2); }
@keyframes sg-pulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }

.sg-start { flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: safe center; gap: var(--space-3); padding: var(--space-8) var(--space-8) 7rem; overflow-y: auto; }
.sg-start__title { margin: 0; font-size: var(--text-3xl); }
.sg-start__hint { margin: 0; max-width: 560px; text-align: center; font-size: var(--text-sm); color: var(--text-secondary); line-height: 1.6; }
.sg-start__input { width: min(560px, 100%); font: inherit; font-size: var(--text-md); line-height: 1.7; padding: var(--space-3) var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-primary); }
/* 念头随内容长高（v-autogrow）：写多长就多高，到上限才内部滚动；手动拖拽会与自动量高打架，resize 必须关掉。
   flex: none 是硬要求——首屏是 flex 列，不加就会被挤回三行、把长念头裁掉。 */
.sg-start__input--premise { flex: none; display: block; resize: none; overflow-y: hidden; max-height: min(52vh, 420px); }
.sg-start__input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.sg-start__tools { display: flex; gap: var(--space-2); flex-wrap: wrap; justify-content: center; }

.sg-canvas-wrap { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; }
.sg-canvas-toolbar { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-1) var(--space-4); border-bottom: 1px solid var(--line-faint); }
.sg-canvas-toolbar__hint { font-size: var(--text-xs); margin-left: auto; }
.sg-tool { display: inline-flex; align-items: center; gap: 4px; font: inherit; font-size: var(--text-xs); padding: 3px 8px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-card); color: var(--text-secondary); cursor: pointer; }
.sg-tool:hover { background: var(--surface-well); }
.sg-tool--check { border: 0; background: none; cursor: default; }
.sg-canvas { position: relative; flex: 1; min-height: 0; overflow: hidden; cursor: grab; background: radial-gradient(circle at 1px 1px, var(--line-faint) 1px, transparent 0) 0 0 / 24px 24px, var(--surface-desk); touch-action: none; }
.sg-canvas:active { cursor: grabbing; }
.sg-canvas:focus-visible { outline: 2px solid var(--accent-400); inset: -2px; }
.sg-canvas__world { position: absolute; left: 0; top: 0; width: 0; height: 0; transform-origin: 0 0; }
.sg-proposals-host { position: absolute; left: 50%; transform: translateX(-50%); bottom: 76px; width: min(760px, calc(100% - 32px)); z-index: 12; max-height: 46vh; overflow-y: auto; }
.sg-view > :deep(.sg-aibar) { position: absolute; left: 50%; transform: translateX(-50%); bottom: var(--space-3); width: min(760px, calc(100% - 32px)); z-index: 11; }

/* 念头首屏是「念头 → 建议 → 输入条」的单滚动内容流，绝不用浮层互相遮盖。
   无建议时 start 继续撑满剩余高度并安全居中；建议出现后按内容自然增高，由根容器滚动。
   故事地图仍使用上面的浮层，画布的视口与缩放交互不变。 */
.sg-view--start { overflow-y: auto; }
.sg-view--start .sg-topbar { position: sticky; top: 0; z-index: 20; flex: none; }
.sg-view--start .sg-start { flex: 1 0 auto; overflow: visible; padding: var(--space-8) var(--space-8) var(--space-5); }
.sg-view--start .sg-proposals-host {
  position: relative;
  left: auto;
  bottom: auto;
  transform: none;
  z-index: auto;
  flex: none;
  width: min(960px, calc(100% - 32px));
  max-height: none;
  margin: 0 auto var(--space-3);
  overflow: visible;
  scroll-margin-top: 72px;
}
.sg-view--start > :deep(.sg-aibar) {
  position: relative;
  left: auto;
  bottom: auto;
  transform: none;
  z-index: auto;
  flex: none;
  width: min(960px, calc(100% - 32px));
  margin: auto auto var(--space-3);
}

.sg-canvas__empty { position: absolute; left: 50%; top: 44%; transform: translate(-50%, -50%); margin: 0; padding: 10px 16px; border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-muted); font-size: var(--text-md); border: 1px dashed var(--line); white-space: nowrap; pointer-events: none; }
.sg-check-host { position: absolute; right: var(--space-4); top: 56px; z-index: 25; width: min(440px, calc(100% - 32px)); max-height: calc(100% - 72px); overflow-y: auto; }
.sg-usage { position: absolute; right: var(--space-4); top: 52px; z-index: 30; width: 320px; padding: var(--space-3); background: var(--surface-float); border: 1px solid var(--line); border-radius: var(--radius-md); box-shadow: 0 12px 32px rgba(3,10,22,.18); display: flex; flex-direction: column; gap: var(--space-2); }
.sg-usage header { display: flex; justify-content: space-between; align-items: center; font-size: var(--text-sm); }
.sg-usage ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; font-size: var(--text-xs); }
.sg-usage li { display: flex; justify-content: space-between; gap: var(--space-2); }
.sg-usage p { margin: 0; font-size: var(--text-xs); }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 2px 6px; color: var(--accent-600); cursor: pointer; }
.muted { color: var(--text-muted); }
</style>
