<script setup lang="ts">
/**
 * 世界设定层主视图：地图画布 + 事实清单侧栏 + 时间轴回放。
 *
 * 设计对齐全局设计语言：CSS 变量暖纸质感 / Icon.vue / ModalShell 模态 /
 * useConfirmDialog 删除确认 / useToast 操作反馈；深色模式随变量自适应。

 * 视觉契约（2026-11-22 用户拍板）：现代浅色世界工作台，统一 Studio 表面与
 * 靛蓝状态色；羊皮纸、烛光暗角、古典罗盘与衬线水印全部退役。
 */
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick, defineAsyncComponent } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import { useWorld } from '../composables/useWorld'
import { worldApi } from '../../../services/api'
import { bookApi } from '../../../services/api/domain'
import { useAppStore } from '../../app/useAppStore'
import { formatTime, displayCandidateTime } from '../engine/timeFormat'
import { getTemplate, eventDisplayName } from '../engine/eventTemplates'
import { eventPoint, stripPointFromNote } from '../engine/eventPoint'
import { childrenIndex, collectSubtree, topLevelLocations } from '../engine/locationTree'
import { groupEntities } from '../engine/entityGroups'
import { ensurePinyin, matchesQuery } from '../engine/pinyinMatch'
import type { WorldEvent, WorldLocation, EventType, DrawMode, Point } from '../engine/types'
import WorldMap from './WorldMap.vue'
import WorldTimeline from './WorldTimeline.vue'
import QuickEventNote from '../presentation/QuickEventNote.vue'
import EntityCard from '../presentation/EntityCard.vue'
import DrawerShell from '../presentation/DrawerShell.vue'
import EventSpineList from '../presentation/EventSpineList.vue'
import WorldSearch from '../presentation/WorldSearch.vue'
import { buildWorldSearchIndex, type WorldSearchItem } from '../engine/worldSearch'
import ModalShell from '../../../components/ModalShell.vue'
import ForeshadowSection from '../presentation/ForeshadowSection.vue'
import CanonSection from '../presentation/CanonSection.vue'
import {
  runBatchAccept,
  undoBatchAccept,
  summarizeBatch,
  type BatchAcceptOutcome,
} from '../composables/batchAccept'
import { useCanon } from '../composables/useCanon'
import { WORLD_REFRESH_EVENT } from '../composables/useWorldSlice'
import SettingChatContainer from '../../setting-chat/containers/SettingChatContainer.vue'
import { useReadBook } from '../composables/useReadBook'
import { inboxNavKey, moveInboxIndex, verdictFromKey } from '../composables/inboxKeyboard'
import { readerMirrorApi } from '../../../services/api/domain/reader-mirror.api'
import {
  createWorldFocus,
  focusEntity as buildEntityFocus,
  focusEvent as buildEventFocus,
  focusLocation as withFocusLocation,
  focusObject as withFocusObject,
  focusTime as withFocusTime,
  focusSourceChapter as withSourceChapter,
} from '../engine/worldFocus'
import { eventToChangeSet, proposalToChangeSet, changeSetMapProjection } from '../engine/changeSet'
import type { SettingChatProposal } from '../../../services/api/domain/settingChat.api'
import WorldChangeSetPanel from '../presentation/WorldChangeSetPanel.vue'

// ===== 重抽屉 / 模态按需加载（2026-11-23，问题清单 #16：世界页首屏包体） =====
// 这些都是 v-if 打开才需要的重组件（约 190KB 源码），改成首次打开才拉分片，首屏只解析舞台所需。
// ⚠ 带模板 ref 的组件不要走异步（QuickEventNote 的 quickNoteRef 要调它的方法，异步包装下实例类型会退化）；
//    顶栏常驻件（WorldSearch）与索引抽屉的三节（伏笔 / 真相 / 事件脊柱）必须同步——一打开索引就要在场。
const QuickCapturePanel = defineAsyncComponent(() => import('../presentation/QuickCapturePanel.vue'))
const EntityDetailDrawer = defineAsyncComponent(() => import('../presentation/EntityDetailDrawer.vue'))
const LocationDetailDrawer = defineAsyncComponent(() => import('../presentation/LocationDetailDrawer.vue'))
const ForeshadowDetailDrawer = defineAsyncComponent(() => import('../presentation/ForeshadowDetailDrawer.vue'))
const CanonTruthDetailDrawer = defineAsyncComponent(() => import('../presentation/CanonTruthDetailDrawer.vue'))
const BulkImportDialog = defineAsyncComponent(() => import('../presentation/BulkImportDialog.vue'))
const ReaderMirrorModal = defineAsyncComponent(() => import('../presentation/ReaderMirrorModal.vue'))
const WorldviewModal = defineAsyncComponent(() => import('../presentation/WorldviewModal.vue'))
const BatchAcceptModal = defineAsyncComponent(() => import('../presentation/BatchAcceptModal.vue'))
const ReadBookModal = defineAsyncComponent(() => import('../presentation/ReadBookModal.vue'))
// 事实检查结果弹窗（可校验叙事事实层 MVP）：「更多」菜单的低频只读入口，打开才拉分片
const FactCheckModal = defineAsyncComponent(() => import('../presentation/FactCheckModal.vue'))
// 「排先后」弹窗（18 期 M1）：事件列表操作区的低频入口，打开才拉分片；检查事实复用 FactCheckModal
const TemporalEdgeModal = defineAsyncComponent(() => import('../presentation/TemporalEdgeModal.vue'))
import { shouldReduceMotion } from '../../../shared/utils/motion'
import { useWorldHistory, useUndoShortcut } from '../composables/useWorldHistory'
import { useMapEdit, editUndo, editRedo } from '../composables/useMapEdit'
import { useFactCheck } from '../composables/useFactCheck'
import { useTemporalEdges } from '../composables/useTemporalEdges'
import {
  candidateTargets,
  constraintsTouching,
  edgeSentence,
  savedConstraintText,
  temporalErrorText,
} from '../engine/temporalEdges'
import { eventTimeLabel } from '../engine/timePrecision'

const route = useRoute()
const router = useRouter()
const bookId = computed(() => route.params.bookId as string)

// 书籍上下文：世界页跟随全局当前书（导航栏「世界」入口带 currentBookId 跳转）。
// 深链/旧地址直达时按路由参数同步当前书（与 BibleView 同模式）——否则页面数据
// 与导航栏高亮会指向两本不同的书。
const store = useAppStore()
const bookTitle = computed(() => store.currentBook.value?.title || '')
watch(
  bookId,
  (id) => {
    if (id && id !== store.currentBookId.value) store.selectBook(id)
  },
  { immediate: true }
)

function goLibrary() {
  router.push({ name: 'library' })
}

const {
  load,
  createLocation,
  renameLocation,
  updateLocationCoords,
  renameEntity,
  deleteLocation,
  locations,
  events,
  createEvent,
  deleteEvent,
  characters,
  factions,
  assets,
  createEntity,
  deleteEntity,
  locationsById,
  currentTime,
  worldState,
  setCurrentTime,
  timelineRange,
  jumpToTime,
  foreshadows,
} = useWorld()

const { showToast } = useToast()
const { show: showConfirm } = useConfirmDialog()

// ===== 事件 =====
const showEventForm = ref(false)
const editingEvent = ref<WorldEvent | null>(null)
/** 新建事件的默认时刻（时间轴右键时刻或游标时刻——游标即输入焦点） */
const eventInitialTime = ref<number | null>(null)
/** 预设事件类型与角色（实体抽屉快捷动作带入） */
const eventInitialType = ref<EventType | null>(null)
const eventPresetCharacterId = ref<string | null>(null)
const sortedEvents = computed(() =>
  [...events.value].sort((a, b) => a.time_start - b.time_start),
)
const eventTypeLabel = (type: string) => getTemplate(type as EventType)?.label || type
const eventLabel = (ev: WorldEvent) => eventDisplayName(ev)
const eventNote = (note: string) => stripPointFromNote(note)

function openEventForm(t?: number) {
  eventInitialTime.value = t ?? currentTime.value
  eventInitialType.value = null
  eventPresetCharacterId.value = null
  showEventForm.value = true
}
function onNewEventAt(t: number) {
  openEventForm(t)
}
/** 实体抽屉快捷事态动作：预填类型与角色，时间默认游标时刻 */
function onQuickEvent(type: EventType, entityId: string) {
  if (type === 'move') {
    startMoveChangeSet(entityId)
    return
  }
  eventInitialTime.value = currentTime.value
  eventInitialType.value = type
  eventPresetCharacterId.value = entityId
  showEventForm.value = true
}

// ===== ChangeSet：手编 / AI 共用未入账预演 =====
const manualChangeDraft = ref<WorldEvent | null>(null)
const aiPreview = ref<{ proposal: SettingChatProposal | null; selectedIds: string[] }>({ proposal: null, selectedIds: [] })
const settingChatRef = ref<InstanceType<typeof SettingChatContainer> | null>(null)
const changeSetCompare = ref<'overlay' | 'before' | 'after'>('overlay')
const applyingChangeSet = ref(false)
let changeSetApplyEpoch = 0

const activeChangeSet = computed(() => {
  if (manualChangeDraft.value) return eventToChangeSet(manualChangeDraft.value)
  if (!aiPreview.value.proposal) return null
  const result = proposalToChangeSet(aiPreview.value.proposal, aiPreview.value.selectedIds)
  return result.impacts.length ? result : null
})
const previewEvents = computed(() => activeChangeSet.value?.events || [])
const worldEntitiesById = computed(() => Object.fromEntries(
  [...characters.value, ...factions.value, ...assets.value].map((ent) => [ent.id, ent]),
))
const mapChangeProjection = computed(() => activeChangeSet.value
  ? changeSetMapProjection(activeChangeSet.value, {
    locationsById: locationsById.value,
    entitiesById: worldEntitiesById.value,
  })
  : null)
const previewImpacts = computed(() => (activeChangeSet.value?.impacts || []).map((item) => item.summary))
const previewWarnings = computed(() => (mapChangeProjection.value?.warnings || activeChangeSet.value?.warnings || []).map((item) => item.message))
const previewSourceLabel = computed(() => activeChangeSet.value?.source === 'ai' ? 'AI 提案' : '手编草稿')
const previewSummary = computed(() => activeChangeSet.value?.summary || '')
/** 预演第一次有了范围（起终点分开 / 出现落点）时取景一次；之后的字段微调不再拽动相机。 */
let changeSetFitPending = false
watch(mapChangeProjection, (projection) => {
  if (!changeSetFitPending || !projection) return
  const pts = [
    ...projection.paths.flatMap((path) => path.points),
    ...projection.ghostEntities.map((item) => item.position),
    ...projection.ghostLocations.map((item) => item.position),
    ...projection.eventPoints.map((item) => item.position),
    ...projection.territories.flatMap((item) => item.polygon),
  ]
  if (pts.length < 2) return
  const xs = pts.map((p) => p[0])
  const ys = pts.map((p) => p[1])
  if (Math.max(...xs) - Math.min(...xs) < 1e-6 && Math.max(...ys) - Math.min(...ys) < 1e-6) return
  changeSetFitPending = false
  void nextTick(() => mapRef.value?.focusChangeSetPreview())
})
const characterStartById = computed<Record<string, { point: Point | null; locationId: string | null }>>(() => {
  const result: Record<string, { point: Point | null; locationId: string | null }> = {}
  for (const ent of characters.value) {
    const state = worldState.value.character_states.find((item) => item.entity_id === ent.id)
    const point = state?.position || (ent.canvas_x != null && ent.canvas_y != null ? [ent.canvas_x, ent.canvas_y] as Point : null)
    result[ent.id] = { point, locationId: state?.location_id || null }
  }
  return result
})

function startMoveChangeSet(entityId: string) {
  const ent = characters.value.find((item) => item.id === entityId)
  if (!ent) return
  aiPreview.value = { proposal: null, selectedIds: [] }
  const state = worldState.value.character_states.find((item) => item.entity_id === entityId)
  const from = state?.position || (ent.canvas_x != null && ent.canvas_y != null ? [ent.canvas_x, ent.canvas_y] as Point : null)
  const fromLocationId = state?.location_id || ''
  const start = currentTime.value
  manualChangeDraft.value = {
    id: 'manual-move-draft',
    book_id: bookId.value,
    sequence_num: 0,
    event_type: 'move',
    time_start: start,
    time_end: start + 30,
    location_id: fromLocationId || null,
    participant_ids: [entityId],
    faction_ids: [],
    payload: {
      character_ids: [entityId],
      from_location_id: fromLocationId,
      to_location_id: '',
      path: from ? [from, from] : [],
    },
    causes: [],
    chapter_ref: returnChapterId.value,
    tags: [],
    title: '',
    note: '',
  }
  changeSetCompare.value = 'overlay'
  changeSetFitPending = true
  // 收起档案给预演托盘让位；统一焦点仍保留该人物，不丢 AI 上下文。
  selectedEntityId.value = null
  void nextTick(() => mapRef.value?.focusChangeSetPreview())
}

function cancelChangeSet(restoreAi = true) {
  manualChangeDraft.value = null
  aiPreview.value = { proposal: null, selectedIds: [] }
  changeSetCompare.value = 'overlay'
  if (pickingMode.value === 'change-set-to') pickingMode.value = null
  if (restoreAi) void nextTick(() => settingChatRef.value?.republishPreview())
}

function onAiPreviewChange(payload: { proposal: SettingChatProposal | null; selectedIds: string[] }) {
  // 只在换了一份提案时重新取景；逐项勾选不拽动相机。
  if (payload.proposal?.id !== aiPreview.value.proposal?.id) changeSetFitPending = true
  aiPreview.value = payload
  changeSetCompare.value = 'overlay'
}

function pickChangeSetDestination() {
  if (!manualChangeDraft.value) return
  exitMapEdit()
  pickingMode.value = 'change-set-to'
  showToast('在地图上点一个终点；只会修改草稿，不会立即入账', 'info')
}

async function applyManualChangeSet() {
  const draft = manualChangeDraft.value
  if (!draft || applyingChangeSet.value) return
  const requestBookId = bookId.value
  const requestEpoch = ++changeSetApplyEpoch
  applyingChangeSet.value = true
  try {
    const saved = await createEvent(requestBookId, {
      event_type: draft.event_type,
      time_start: draft.time_start,
      time_end: draft.time_end,
      // 手编移动默认「一段时期」（开始 + 30 天，18 期 M2 与事件表单同一默认）
      time_precision: draft.time_end > draft.time_start ? 'interval' : 'exact',
      location_id: draft.location_id,
      participant_ids: draft.participant_ids,
      faction_ids: draft.faction_ids,
      payload: draft.payload,
      chapter_ref: draft.chapter_ref,
      note: draft.note,
      title: draft.title || '',
      tags: draft.tags,
    })
    // await 期间切书或继续改草稿：旧请求不得清掉新现场/移动新书游标。
    if (bookId.value !== requestBookId || manualChangeDraft.value !== draft) return
    manualChangeDraft.value = null
    aiPreview.value = { proposal: null, selectedIds: [] }
    changeSetCompare.value = 'overlay'
    // 采纳后把游标带到移动结束时刻，让作者直接看到结果；手动视野容不下时不把游标推出窗外。
    const end = saved.time_end
    const range = timelineRange.value
    const withinWindow = !range || (end >= Math.round((range.start - 1) * 365) && end < Math.round(range.end * 365))
    if (withinWindow) setCurrentTime(end)
    showToast(`已记录「${eventLabel(saved)}」· Ctrl+Z 可撤销`, 'success')
  } catch (error) {
    if (bookId.value === requestBookId) {
      showToast(`这次修改没有入账：${error instanceof Error ? error.message : '请稍后重试'}`, 'error')
    }
  } finally {
    if (changeSetApplyEpoch === requestEpoch) applyingChangeSet.value = false
  }
}

// ===== 世界速记（关联式录入 2026-09-05）=====
// 裸入口（胶囊条「记一笔历史」/事件抽屉「＋ 记一笔」/Alt+N）开速记——一句话把
// 事件与新人物/新地点一次带上；带预设上下文的路径（时间轴右键时刻/实体抽屉快捷
// 事态）仍直达模板表单——有预设时模板比句子快。速记内「按模板逐栏录 →」单向桥接回表单。
const quickNoteRef = ref<InstanceType<typeof QuickEventNote> | null>(null)
function openQuickNote() {
  quickNoteRef.value?.openWith()
}
/** 速记「放到地图」：进点选模式记行号，onPick 里按 quick-note 分流回灌 */
const quickNotePickIndex = ref<number | null>(null)
function onQuickNoteMapPick(index: number) {
  exitMapEdit() // 与底图编辑互斥
  quickNotePickIndex.value = index
  pickingMode.value = 'quick-note'
}
/** 速记标点取消（悬浮条取消 / Esc） */
function onQuickNotePickCancel() {
  quickNotePickIndex.value = null
  if (pickingMode.value === 'quick-note') pickingMode.value = null
}
/** 速记入账/撤销后全量刷新（速记不经 useWorld 的 pushCommand，主数据要手动拉） */
async function onQuickNoteCommitted() {
  if (bookId.value) await load(bookId.value)
}
/** 速记内「按模板逐栏录 →」：游标时刻为默认时刻，直达结构化表单 */
function onQuickNoteToTemplate() {
  openEventForm(currentTime.value)
}

// ===== 实体详情抽屉（M2：档案/编年史/快捷事态的家，三透镜共享选中态）=====
const selectedEntityId = ref<string | null>(null)

// ===== 地点详情抽屉（docs/reports/location-interior.md：内部构造的二级面板）=====
const selectedLocId = ref<string | null>(null)
function openLocDetail(id: string) {
  selectedLocId.value = id
}

// ===== M5：伏笔详情抽屉 / 期待账本 / 世界观模态 =====
const selectedForeshadowId = ref<string | null>(null)
const showExpectations = ref(false)
const showWorldview = ref(false)

// ===== C1 真相层（Canon 融入）：真相详情抽屉（docs/reports/canon-world-fusion.md）=====
// 2026-09-03：因果图谱模态退役（建边零入口——边恒为零，图谱永远是一屏孤立圆点；
// 后端边表/CRUD 保留零数据风险），设计稿 docs/design/truth-ux/
const selectedTruthId = ref<string | null>(null)
const { nodes: canonNodes, ensureLoaded: ensureCanonLoaded, refresh: refreshCanon } = useCanon()

// ===== 统一工作焦点：对象、时刻、地点与正文出处可组合，不再互斥 =====
const worldFocus = ref(createWorldFocus({
  time: currentTime.value,
  sourceChapter: typeof route.query.chapter === 'string'
    ? { chapterId: route.query.chapter, chapterNumber: null, title: '' }
    : null,
}))
watch(currentTime, (time) => {
  worldFocus.value = withFocusTime(worldFocus.value, time)
})
watch(selectedEntityId, (id) => {
  if (!id) return
  const ent = [...characters.value, ...factions.value, ...assets.value].find((item) => item.id === id)
  if (ent) worldFocus.value = buildEntityFocus(worldFocus.value, ent)
})
watch(selectedLocId, (id) => {
  const loc = id ? locationsById.value[id] : null
  if (!loc) return
  worldFocus.value = withFocusObject(
    withFocusLocation(worldFocus.value, loc),
    { type: 'location', id: loc.id, label: loc.name },
  )
})
watch(selectedForeshadowId, (id) => {
  const fs = foreshadows.value.find((f) => f.id === id)
  if (fs) worldFocus.value = withFocusObject(worldFocus.value, { type: 'foreshadow', id: fs.id, label: fs.content })
})
watch(selectedTruthId, (id) => {
  const node = canonNodes.value.find((n: any) => n.id === id) as any
  if (node) worldFocus.value = withFocusObject(worldFocus.value, { type: 'truth', id, label: node.label || node.title || '这条真相' })
})

// ===== AI 共创副驾（domain=world；地图与会话同场，v-show 收起不销毁）=====
// 新版默认收起，让舆图成为首屏主舞台；打开后不销毁会话，地图/时间轴始终可操作。
const settingChatOpen = ref(false)
/** 当前世界对象 → 对话上下文：只填输入，不自动发送；对象变化不会重置会话。
 *  icon 供副驾头部「当前上下文」芯片按对象类型选图标（人物/地点/伏笔/真相/时间）。 */
const worldChatContext = computed(() => {
  const focus = worldFocus.value
  if (focus.object) {
    const kindLabel = focus.object.type === 'entity' ? '当前对象'
      : focus.object.type === 'location' ? '当前地点'
        : focus.object.type === 'event' ? '当前事件'
          : focus.object.type === 'foreshadow' ? '当前伏笔' : '当前真相'
    const icon = focus.object.type === 'entity' ? 'user'
      : focus.object.type === 'location' ? 'map-pin'
        : focus.object.type === 'foreshadow' ? 'link' : 'book-open'
    return {
      label: `${kindLabel}：${focus.label}`,
      prompt: `请结合「${focus.label}」继续：`,
      icon,
    }
  }
  const timeLabel = formatTime(currentTime.value)
  return { label: `时间游标：${timeLabel}`, prompt: `请结合 ${timeLabel} 附近的世界状态：`, icon: 'clock' }
})
/** 采纳后可靠刷新：世界主数据 + 期待摘要 + 候选 + 真相层 + 书级字段（worldview/map_scale/book_meta）
 *  ——selectBook 拉回最新书对象；world-refresh 广播让本页候选/摘要与其他监听者一并重取 */
async function onSettingChatApplied() {
  aiPreview.value = { proposal: null, selectedIds: [] }
  if (bookId.value) {
    await load(bookId.value)
    await store.selectBook(bookId.value)
    await refreshCanon()
  }
  window.dispatchEvent(new CustomEvent(WORLD_REFRESH_EVENT))
}

/** 期待摘要（侧栏「期待」分组：活跃 N · 该收了 M；账本本体在 ReaderMirrorModal） */
const mirrorSummary = ref<{ active: number; due: number } | null>(null)
async function loadMirrorSummary() {
  const requestBookId = bookId.value
  if (!requestBookId) return
  try {
    const data = await readerMirrorApi.get(requestBookId)
    const exps: any[] = data.expectations || []
    const active = exps.filter((e) => ['setup', 'accumulating'].includes(e.status))
    if (bookId.value !== requestBookId) return
    mirrorSummary.value = {
      active: active.length,
      due: active.filter((e) => e.current_tension >= 8).length,
    }
  } catch {
    if (bookId.value === requestBookId) mirrorSummary.value = null
  }
}

// ===== M6 活舆图：图标栏当前抽屉 / ⋯ 菜单 =====
type SidePanelKey = 'cand' | 'fs' | 'exp' | 'canon' | 'loc' | 'evt' | 'character' | 'faction' | 'asset'
interface WorldIndexItem {
  key: SidePanelKey
  icon: string
  label: string
  hint: string
  count: number
  pending?: boolean
}
const activePanel = ref<SidePanelKey | null>(null)
/** 详情抽屉的「上一级」：从图标栏抽屉钻进详情时由下方 watch 记下；返回=恢复来路，关闭=连来路丢弃 */
const detailReturnPanel = ref<SidePanelKey | null>(null)
// 详情抽屉（实体/地点/伏笔/真相）与图标栏抽屉双向互斥——同一时刻画布右缘只存在一层浮层
// （详情抽屉 right:58px 宽 340/360px 与账本抽屉 right:47px 宽 264px 物理重叠，同开必叠）
function closeDetailDrawers() {
  selectedEntityId.value = null
  selectedLocId.value = null
  selectedForeshadowId.value = null
  selectedTruthId.value = null
}
function togglePanel(key: SidePanelKey) {
  const opening = activePanel.value !== key
  activePanel.value = opening ? key : null
  if (opening) closeDetailDrawers()
  detailReturnPanel.value = null
}
const moreOpen = ref(false)
const recordOpen = ref(false)
const indexOpen = ref(false)
const moreButtonRef = ref<HTMLButtonElement | null>(null)
const recordButtonRef = ref<HTMLButtonElement | null>(null)
const indexButtonRef = ref<HTMLButtonElement | null>(null)

/** 命令浮层同一时刻只留一层；Esc 关闭时把焦点还给仍驻留的触发钮。 */
function closePopovers(restoreFocus = false) {
  const focusTarget = indexOpen.value
    ? indexButtonRef.value
    : recordOpen.value
      ? recordButtonRef.value
      : moreOpen.value
        ? moreButtonRef.value
        : null
  indexOpen.value = false
  recordOpen.value = false
  moreOpen.value = false
  if (restoreFocus && focusTarget) void nextTick(() => focusTarget.focus())
}
function toggleRecordMenu() {
  const opening = !recordOpen.value
  closePopovers()
  recordOpen.value = opening
}
function toggleMoreMenu() {
  const opening = !moreOpen.value
  closePopovers()
  moreOpen.value = opening
}
function toggleIndex() {
  const opening = !indexOpen.value
  closePopovers()
  indexOpen.value = opening
}
function selectPanel(key: SidePanelKey) {
  togglePanel(key)
  indexOpen.value = false
}

watch([selectedEntityId, selectedLocId, selectedForeshadowId, selectedTruthId], ([e, l, f, t]) => {
  if (e || l || f || t) {
    // 详情抽屉顶掉面板前记下它来路——「← 返回上一级」凭它恢复（只记第一重，防详情间横跳覆盖）
    if (activePanel.value && !detailReturnPanel.value) detailReturnPanel.value = activePanel.value
    activePanel.value = null
  }
})

function onDetailBack(clear: () => void) {
  const target = detailReturnPanel.value
  detailReturnPanel.value = null
  clear()
  if (target) activePanel.value = target
}
function onDetailClosed(clear: () => void) {
  detailReturnPanel.value = null
  clear()
}

/** 实体抽屉的当前列表（与图标栏选中类型联动，复用实体搜索过滤） */
const panelEntities = computed(() => {
  if (activePanel.value === 'character') return visibleCharacters.value
  if (activePanel.value === 'faction') return visibleFactions.value
  if (activePanel.value === 'asset') return visibleAssets.value
  return []
})
const entityEmptyText = computed(() => {
  const label =
    activePanel.value === 'character' ? '角色' : activePanel.value === 'faction' ? '势力' : '资产'
  const pool =
    activePanel.value === 'character'
      ? characters.value
      : activePanel.value === 'faction'
        ? factions.value
        : assets.value
  if (entityFilter.value && pool.length) return `没有匹配「${entityFilter.value}」的${label}`
  return `还没有${label}。点上方「＋ 新建」创建——它们只存固有属性，位置与生死由事件推演。`
})

function openEditEvent(ev: WorldEvent) {
  editingEvent.value = ev
}
function closeEventForm(wasEdit: boolean, saved: boolean) {
  showEventForm.value = false
  editingEvent.value = null
  drawMode.value = null
  drawResult.value = null
  if (saved) showToast(wasEdit ? '事件已更新' : '事件已记录', 'success')
}

// ===== 地图绘制编排（疆域圈绘 / move 途经点）=====
// 面板发起 draw-start → 收起为悬浮条（保持挂载，表单状态不丢）；
// 完成 → drawResult 回灌面板字段；Esc/取消丢弃草稿。
const drawMode = ref<DrawMode>(null)
const drawResult = ref<{ kind: Exclude<DrawMode, null>; points: Point[] } | null>(null)

function onDrawStart(kind: Exclude<DrawMode, null>) {
  pickingMode.value = null // 与点选建地点互斥
  exitMapEdit() // 与底图编辑互斥
  drawMode.value = kind
}
function onDrawComplete(points: Point[]) {
  if (!drawMode.value) return
  drawResult.value = { kind: drawMode.value, points }
  drawMode.value = null
}
function onDrawCancel() {
  drawMode.value = null // 草稿由 WorldMap watch drawing 时清掉
}
function onDrawFinish() {
  mapRef.value?.finishDraw() // 顶点不足时地图静默忽略，继续画
}

async function removeEvent(ev: WorldEvent) {
  const ok = await showConfirm({
    title: '删除事件',
    message: `确定删除「${eventLabel(ev)} · ${formatTime(ev.time_start)}」吗？`,
    warning: '时变状态由事件推演，删除后相关世界状态会随之改变（可用 Ctrl+Z 撤销）。',
    confirmText: '删除',
  })
  if (!ok) return
  await deleteEvent(bookId.value, ev.id)
  showToast('事件已删除', 'success')
}

// ===== 实体 =====
const showEntityForm = ref(false)
const newName = ref('')
const newType = ref<'character' | 'faction' | 'asset'>('character')
const newIntro = ref('')

// 连续创建：建立后保持模态打开、清空并聚焦名字（Esc / 完成 关闭）
const entityNameInputRef = ref<HTMLInputElement | null>(null)
async function submitEntity() {
  if (!newName.value.trim()) return
  const label = newType.value === 'character' ? '角色' : newType.value === 'faction' ? '势力' : '资产'
  const name = newName.value.trim()
  const ent = await createEntity(bookId.value, {
    entity_type: newType.value,
    name,
    intro: newIntro.value,
  })
  // 建完的桥：toast 带「补全档案」直达详情抽屉——深加工是选项不是强加（轻动作后不自动弹重表单）
  showToast(`${label}「${name}」已建立`, 'success', 6000, {
    label: '补全档案',
    onClick: () => {
      closeEntityForm()
      selectedEntityId.value = ent.id
    },
  })
  newName.value = ''
  newIntro.value = ''
  // 类型保留（连续建同类常见）；焦点回名字输入，Enter 连续建
  await nextTick()
  entityNameInputRef.value?.focus()
}
function closeEntityForm() {
  showEntityForm.value = false
  newName.value = ''
  newIntro.value = ''
  newType.value = 'character'
}
function onEntityEnter(e: KeyboardEvent) {
  if ((e.target as HTMLElement).tagName === 'BUTTON') return
  submitEntity()
}

// 侧栏实体抽屉「＋ 新建」：类型按当前抽屉预选（胶囊工具条「＋ 实体」入口不变，缺省角色）
function createFromEntityPanel() {
  newType.value =
    activePanel.value === 'faction' ? 'faction' : activePanel.value === 'asset' ? 'asset' : 'character'
  showEntityForm.value = true
}
// 侧栏地点抽屉「＋ 新建」：收起抽屉让出全图视野，走同一条点选流（Esc 取消）
function createFromLocPanel() {
  activePanel.value = null
  startPickLocation()
}

async function removeEntity(ent: { id: string; name: string }) {
  const ok = await showConfirm({
    title: '删除实体',
    message: `确定删除「${ent.name}」吗？`,
    warning: '引用该实体的事件不会被删除，但会失去关联（可用 Ctrl+Z 撤销）。',
    confirmText: '删除',
  })
  if (!ok) return
  await deleteEntity(bookId.value, ent.id)
  showToast('实体已删除', 'success')
}

// ===== undo/redo + 批量导入 =====
const { canUndo, canRedo, lastDesc, nextRedoDesc, undo: undoAction, redo: redoAction } = useWorldHistory()
const showBulkImport = ref(false)
let removeShortcut: (() => void) | null = null

// ===== 事实检查（可校验叙事事实层 MVP）：低频、只读、按需——「更多」菜单进入，不常驻 =====
const showFactCheck = ref(false)
const factCheck = useFactCheck(() => bookId.value)
/** 只有已载入的正式事件才能定位（WorldFocus）；已修订 / 不在当前账上的只显示标题 */
const loadedEventIds = computed(() => events.value.map((e) => e.id))
function openFactCheck() {
  moreOpen.value = false
  showFactCheck.value = true
  void factCheck.run()
}
/** 结果里点关联事件：先关弹窗让出地图，再走统一的 focusEvent（事件 + 时刻 + 发生地） */
function locateFactEvent(eventId: string) {
  const ev = events.value.find((e) => e.id === eventId)
  if (!ev) return
  showFactCheck.value = false
  focusEvent(ev)
}

// ===== 排先后（18 期 M1）：事件列表操作区的低频入口；弹窗纯 props/emits，API 经 useTemporalEdges =====
const temporalEdges = useTemporalEdges(() => bookId.value)
/** 正在排先后的事件 id（只存 id：事件被修订 / 删除后 computed 找不到就关弹窗，不往别的事件上写） */
const orderingEventId = ref<string | null>(null)
const orderingEvent = computed(() => events.value.find((e) => e.id === orderingEventId.value) ?? null)
const eventsById = computed(() => new Map(events.value.map((e) => [e.id, e] as const)))
/** 稳定标题：只有已载入的正式事件才有（已修订 / 不在账上的只显示回退文本） */
function eventTitleOf(id: string): string | null {
  const ev = eventsById.value.get(id)
  return ev ? eventLabel(ev) : null
}
/** 目标事件标签：「标题」· 时刻——日期不详（存量 unknown）的不伪造日期，与事实检查同一口径 */
const orderingTargets = computed(() =>
  candidateTargets(events.value, orderingEventId.value ?? '').map((ev) => ({
    id: ev.id,
    label: `${eventLabel(ev)} · ${eventTimeLabel(ev)}`,
  })),
)
const orderingConstraints = computed(() =>
  orderingEvent.value
    ? constraintsTouching(temporalEdges.edges.value, orderingEvent.value.id, eventTitleOf)
    : [],
)
function openOrdering(ev: WorldEvent) {
  orderingEventId.value = ev.id
  void temporalEdges.load()
}
function closeOrdering() {
  orderingEventId.value = null
}
// 事件被修订 / 删除（不在当前账上）时关弹窗：不得把约束写到别的事件或别的书上
watch(orderingEvent, (ev) => {
  if (!ev && orderingEventId.value) closeOrdering()
})
async function submitOrdering(kind: 'before' | 'after', targetId: string) {
  const ev = orderingEvent.value
  if (!ev) return
  try {
    const result = await temporalEdges.create({ subject_event_id: ev.id, object_event_id: targetId, kind })
    if (!result) return   // 切书后的晚到响应：约束落在发起时的那本书，本地不再动
    const text = edgeSentence(result, (id) => eventTitleOf(id) ?? '一条已修订的记录')
    showToast(savedConstraintText(text, result.deduplicated), result.deduplicated ? 'info' : 'success')
  } catch (e) {
    showToast(temporalErrorText(e), 'error')
  }
}
async function removeOrdering(edgeId: string) {
  try {
    if (await temporalEdges.remove(edgeId)) showToast('已移除这条先后要求', 'success')
  } catch (e) {
    showToast(`移除没有成功：${temporalErrorText(e)}`, 'error')
  }
}

// ===== 旧设定中心迁移（幂等；详见后端 migrate_legacy_settings 注释）=====
// ===== D4 比例尺标定（docs/reports/map-scale-spatial.md §3：拉线→选档→完成，≤3 步）=====
const calibDialog = ref<{ points: [number, number][] } | null>(null)
const calibDays = ref('1')
const calibMode = ref<'foot' | 'horse' | 'boat' | 'custom'>('foot')
const calibPrefilled = ref(false)

function startCalibrate() {
  moreOpen.value = false
  window.dispatchEvent(new CustomEvent('velluma:map-calibrate-start'))
}

function onCalibLine(e: Event) {
  const d = (e as CustomEvent<{ points: [number, number][]; suggested_days?: number }>).detail
  if (d?.points?.length !== 2) return
  calibDialog.value = { points: d.points }
  // §2.2 空白舆图预填：选档卡默认 custom + 地球尺度折算值——作者可改可推翻
  if (d.suggested_days && d.suggested_days > 0) {
    calibMode.value = 'custom'
    calibDays.value = d.suggested_days < 10
      ? String(Math.round(d.suggested_days * 10) / 10)
      : String(Math.round(d.suggested_days))
    calibPrefilled.value = true
  } else {
    calibMode.value = 'foot'
    calibDays.value = '1'
    calibPrefilled.value = false
  }
}
onMounted(() => window.addEventListener('velluma:map-calibrate-line', onCalibLine))
onBeforeUnmount(() => window.removeEventListener('velluma:map-calibrate-line', onCalibLine))

/** 选档保存：模式换算为步行日（骑马 1 天 = 2.5 步行日等），refs ≤5 先进先出 */
async function saveCalibration() {
  const cal = calibDialog.value
  if (!cal || !bookId.value) return
  const MODE_TO_DAYS: Record<string, number> = { foot: 1, horse: 2.5, boat: 2 }
  let days = MODE_TO_DAYS[calibMode.value]
  if (calibMode.value === 'custom') days = Math.max(0.1, Number(calibDays.value) || 1)
  else days = Number(calibDays.value) > 0 ? Number(calibDays.value) * days : days
  const [a, b] = cal.points
  const book = store.currentBook.value as any
  const refs = [...((book?.map_scale as any)?.refs || []), {
    ax: a[0], ay: a[1], bx: b[0], by: b[1], days_foot: days,
    label: calibMode.value === 'foot' ? '步行' : calibMode.value === 'horse' ? '骑马' : calibMode.value === 'boat' ? '乘船' : '自定义',
  }].slice(-5)
  try {
    await bookApi.update(bookId.value, { map_scale: { refs, detour_factor: (book?.map_scale as any)?.detour_factor ?? 1.2, modes: (book?.map_scale as any)?.modes ?? { walk: 1, horse: 2.5, boat: 2, caravan: 0.7 } } })
    await store.selectBook(bookId.value)
    showToast('比例尺已标定——距离从此有了诚实的人话', 'success')
  } catch (e: any) {
    showToast('标定失败：' + (e?.message || ''), 'error')
  } finally {
    calibDialog.value = null
  }
}

async function migrateLegacy() {
  const ok = await showConfirm({
    title: '导入旧设定',
    message:
      '将设定中心的角色 / 关系 / 资产 / 地点迁入世界页，并给已有章节锚的旧伏笔补时间锚（出现在弧线带）。',
    warning:
      '角色档案全文会存为「背景」字段（不自动拆分，可随后在详情抽屉里整理）；角色的动态状态不迁（时变状态由事件推演）。可重复执行，已导入的自动跳过；旧表数据不会被修改或删除。',
    confirmText: '开始导入',
  })
  if (!ok) return
  try {
    const r = await worldApi.migrateLegacy(bookId.value)
    await load(bookId.value)
    showToast(
      `已导入 ${r.characters.migrated} 角色 · ${r.relations.migrated} 关系 · ${r.assets.migrated} 资产 · ${r.locations.migrated} 地点` +
        (r.foreshadows_anchored ? ` · 补锚 ${r.foreshadows_anchored} 条伏笔` : '') +
        (r.dynamic_states_skipped ? `（${r.dynamic_states_skipped} 条动态状态未迁，由事件推演）` : ''),
      'success',
    )
  } catch (e) {
    showToast('迁移失败：' + ((e as Error)?.message || '未知错误'), 'error')
  }
}

// 底图编辑（互斥编排：编辑态清拾取/绘制；undo 分流到局部栈）
const { mapEditMode, selectedLayerId, exitMapEdit, removeLayer } = useMapEdit()
watch(mapEditMode, (m) => {
  if (m) {
    pickingMode.value = null
    drawMode.value = null
    if (draftPoint.value) cancelDraft()
  }
})

async function handleUndo() {
  if (mapEditMode.value) {
    await editUndo()
    return
  }
  const d = lastDesc.value
  try {
    if (await undoAction()) showToast(`已撤销：${d}`, 'info')
  } catch {
    showToast(`「${d}」没有撤销成功，这一步仍保留，可以再试一次`, 'error')
  }
}
async function handleRedo() {
  if (mapEditMode.value) {
    await editRedo()
    return
  }
  const d = nextRedoDesc.value
  try {
    if (await redoAction()) showToast(`已重做：${d}`, 'info')
  } catch {
    showToast(`「${d}」没有重做成功，可以再试一次`, 'error')
  }
}

// ===== 地图联动 =====
const mapRef = ref<InstanceType<typeof WorldMap> | null>(null)

/** 顶栏搜索（Ctrl K）的检索表：人物 / 势力 / 资产 / 地点 / 事件摊平，数据变即重建（纯函数） */
const searchIndex = computed(() =>
  buildWorldSearchIndex(
    [...characters.value, ...factions.value, ...assets.value],
    locations.value,
    events.value,
  ),
)
/** 搜索直达（2026-11-23 重设计）：地点飞过去并开详情；事件飞到落点；实体开档案并飞到此刻位置 */
function onSearchSelect(item: WorldSearchItem) {
  if (item.kind === 'location') {
    const loc = locationsById.value[item.id]
    if (!loc) return
    focusLocation(loc)
    openLocDetail(item.id)
    return
  }
  if (item.kind === 'event') {
    const ev = events.value.find((e) => e.id === item.id)
    if (ev) focusEvent(ev)
    return
  }
  selectedEntityId.value = item.id
  mapRef.value?.focusEntity(item.id)
}
let aiFrameTimer: number | undefined
// 抽屉开合会改变主列宽；动画结束后重新收拢内容，避免标记被挤出可视区。
watch(settingChatOpen, async (open) => {
  if (open) settingChatRef.value?.republishPreview()
  await nextTick()
  window.clearTimeout(aiFrameTimer)
  aiFrameTimer = window.setTimeout(() => mapRef.value?.fitAll(), 280)
})
onBeforeUnmount(() => window.clearTimeout(aiFrameTimer))

// 全图按钮：只保留视野动作，不再播放古典罗盘归北动画。
function onCompassClick() {
  mapRef.value?.fitAll()
}
function focusEvent(ev: WorldEvent) {
  // 搜索、地图事件点与时间轴节点统一进入同一个工作焦点：事件 + 时刻 + 发生地。
  worldFocus.value = buildEventFocus(ev, locationsById.value, worldFocus.value)
  if (currentTime.value !== ev.time_start) setCurrentTime(ev.time_start)
  const pt = eventPoint(ev, locationsById.value)
  if (pt) mapRef.value?.focusAt(pt[0], pt[1], eventLabel(ev))
  else showToast('该事件没有可定位的坐标', 'info')
}
/** 「去地图放置」的补坐标目标（2026-09-04 审计修复：无坐标地点此前点击零反应） */
const relocatingLoc = ref<WorldLocation | null>(null)

function focusLocation(loc: WorldLocation) {
  worldFocus.value = withFocusObject(
    withFocusLocation(worldFocus.value, loc),
    { type: 'location', id: loc.id, label: loc.name },
  )
  if (loc.coord_x != null && loc.coord_y != null) {
    mapRef.value?.focusAt(loc.coord_x, loc.coord_y, loc.name)
    pulseLocMarker(loc.id)
    return
  }
  // 无坐标（未上图/内部构造）→ 进拾取模式补坐标（原实现直接 return=死按钮）
  exitMapEdit()
  draftPoint.value = null
  draftName.value = ''
  draftKind.value = 'point'
  relocatingLoc.value = loc
  pickingMode.value = 'location'
}

/** 右缘任一浮层在场（图标栏抽屉或四个详情抽屉）→ 罗盘左移避让。
 *  全高 340px 抽屉（right:58px）与罗盘（right:64px, z:660）物理重叠——旧浮层时代
 *  详情抽屉盖罗盘已有先例，如今外壳统一全高，罗盘主动让位（避让位 58+340+16=414px）。 */
const rightDrawerOpen = computed(
  () =>
    !!(activePanel.value || selectedEntityId.value || selectedLocId.value ||
      selectedForeshadowId.value || selectedTruthId.value),
)

// ===== 地图双向联动（二期）=====
/** 面板 📍 → 地图：地标声呐脉冲（2.4s 自清；null→nextTick→id 分离两次变更，连点同目标也重播） */
const highlightedLocId = ref<string | null>(null)
let locPulseTimer: number | undefined
function pulseLocMarker(id: string) {
  highlightedLocId.value = null
  window.clearTimeout(locPulseTimer)
  void nextTick(() => {
    highlightedLocId.value = id
    locPulseTimer = window.setTimeout(() => (highlightedLocId.value = null), 2400)
  })
}

/** 地图实体 → 时间轴关联事件脉冲；独立瞬态，避免抽屉遮住时间轴后留下永久滤镜。 */
const timelineHighlightEntityId = ref<string | null>(null)
let timelineEntityTimer: number | undefined
function onMapEntityClick(id: string) {
  const clickBookId = bookId.value
  selectedEntityId.value = id
  timelineHighlightEntityId.value = null
  window.clearTimeout(timelineEntityTimer)
  void nextTick(() => {
    if (bookId.value !== clickBookId) return
    timelineHighlightEntityId.value = id
    timelineEntityTimer = window.setTimeout(() => (timelineHighlightEntityId.value = null), 2400)
  })
}

/** 地图标地点击 → 地点面板条目回指：行高亮 + 滚入视野 + 展开被折叠的祖先枝。
 *  仅地点面板开着时联动（面板关着时 popup 已承载信息展示，不硬开面板抢视野）。 */
const highlightedRowLocId = ref<string | null>(null)
let rowHlTimer: number | undefined
function expandLocAncestors(id: string) {
  const byId = locationsById.value
  let cur = byId[id]
  while (cur?.parent_id) {
    collapsedLocs.value.delete(cur.parent_id)
    cur = byId[cur.parent_id]
  }
}
function onMapLocationHighlight(id: string) {
  if (activePanel.value !== 'loc') return
  expandLocAncestors(id)
  highlightedRowLocId.value = null
  window.clearTimeout(rowHlTimer)
  void nextTick(() => {
    highlightedRowLocId.value = id
    rowHlTimer = window.setTimeout(() => (highlightedRowLocId.value = null), 2400)
    // 祖先展开后行才进 DOM——nextTick 后再滚；被搜索词滤掉的行静默跳过（不动用户的搜索词）
    document
      .querySelector(`.atlas-drawer li[data-loc-id="${id}"]`)
      // CSS 毯式 reduced-motion 管不到 JS 侧 scrollIntoView——统一走 shouldReduceMotion
      ?.scrollIntoView({ block: 'nearest', behavior: shouldReduceMotion() ? 'auto' : 'smooth' })
  })
}

// ===== W4 待确认候选（写作回流收件箱的跨章全貌）=====
const pendingCandidates = ref<import('../../../services/api/domain/world.api').WorldEventCandidate[]>([])
const busyCandidateId = ref<string | null>(null)
const totalEntityCount = computed(() => characters.value.length + factions.value.length + assets.value.length)

/** 世界索引是可读目录，不再要求作者记住九枚图标的含义。 */
const worldIndexGroups = computed<{ label: string; items: WorldIndexItem[] }[]>(() => [
  {
    label: '收件',
    items: [{
      key: 'cand' as SidePanelKey,
      icon: 'clock',
      label: '待确认',
      hint: pendingCandidates.value.length ? '正文发现，等你过目' : '从正文发现世界变化',
      count: pendingCandidates.value.length,
      pending: true,
    }],
  },
  {
    label: '账本',
    items: [
      { key: 'fs' as SidePanelKey, icon: 'link', label: '伏笔', hint: '埋设与回收', count: foreshadows.value.length },
      { key: 'exp' as SidePanelKey, icon: 'sparkles', label: '期待', hint: '读者此刻想看什么', count: mirrorSummary.value?.active ?? 0 },
      { key: 'canon' as SidePanelKey, icon: 'truth', label: '真相', hint: '读者看到的与实际真相', count: canonNodes.value.length },
    ],
  },
  {
    label: '名册',
    items: [
      { key: 'loc' as SidePanelKey, icon: 'map-pin', label: '地点', hint: '地点与内部构造', count: topLocationCount.value },
      { key: 'evt' as SidePanelKey, icon: 'flag', label: '事件', hint: '世界事实与编年', count: events.value.length },
      { key: 'character' as SidePanelKey, icon: 'user', label: '角色', hint: '人物档案', count: characters.value.length },
      { key: 'faction' as SidePanelKey, icon: 'users', label: '势力', hint: '组织与阵营', count: factions.value.length },
      { key: 'asset' as SidePanelKey, icon: 'star', label: '资产', hint: '道具与重要资产', count: assets.value.length },
    ],
  },
])

async function loadCandidates() {
  const requestBookId = bookId.value
  if (!requestBookId) return
  try {
    const list = await worldApi.listCandidates(requestBookId, undefined, 'pending')
    if (bookId.value === requestBookId) pendingCandidates.value = list
  } catch {
    if (bookId.value === requestBookId) pendingCandidates.value = []
  }
}
async function acceptCand(c: { id: string; source?: string; draft?: { summary?: string; event_type?: string; label?: string } }) {
  if (!bookId.value || busyCandidateId.value) return
  busyCandidateId.value = c.id
  const isCanon = c.source === 'canon_extract'
  try {
    await worldApi.acceptCandidate(bookId.value, c.id)
    if (isCanon) {
      // C3 分流：canon 候选转正建真相节点——刷新真相账本与候选列表，不动事件推演
      window.dispatchEvent(new CustomEvent('velluma:world-refresh'))
      showToast(`已记入真相：${c.draft?.label || '新条目'}（草稿——记得去真相抽屉核实）`, 'success')
    } else {
      await load(bookId.value) // 转正进入推演：事件/状态全量刷新
      showToast(`已入账：${c.draft?.summary || eventTypeLabel(c.draft?.event_type || 'custom')}`, 'success')
    }
  } catch (e: any) {
    showToast('入账失败：' + (e?.message || '未知错误'), 'error')
  } finally {
    busyCandidateId.value = null
    await loadCandidates()
  }
}
async function rejectCand(c: { id: string }) {
  if (!bookId.value || busyCandidateId.value) return
  busyCandidateId.value = c.id
  try {
    await worldApi.rejectCandidate(bookId.value, c.id)
  } catch (e: any) {
    // 拒绝史会参与后续防重；失败必须显式告诉作者，不能静默留下未处理候选。
    showToast('丢弃失败：' + (e?.message || '未知错误'), 'error')
  } finally {
    busyCandidateId.value = null
    await loadCandidates()
  }
}

// ===== 键盘裁决（02 候选回流修缮 M3）：待确认列表获焦后 ↑↓ 移动 / →·Enter ✓ / ←·Delete ✗ =====
const candCursor = ref(0)
watch(
  () => pendingCandidates.value.length,
  (len) => { if (candCursor.value >= len) candCursor.value = Math.max(0, len - 1) },
)
function onCandListKeydown(ev: KeyboardEvent) {
  if (!pendingCandidates.value.length) return
  const nav = inboxNavKey(ev.key)
  if (nav !== 0) {
    ev.preventDefault()
    ev.stopPropagation()
    candCursor.value = moveInboxIndex(candCursor.value, nav, pendingCandidates.value.length)
    return
  }
  const verdict = verdictFromKey(ev.key)
  if (!verdict) return
  ev.preventDefault()
  ev.stopPropagation()
  const c = pendingCandidates.value[candCursor.value]
  if (!c || busyCandidateId.value) return
  if (verdict === 'accept') void acceptCand(c)
  else void rejectCand(c)
}
/** 出处原句（02 修缮 M1）：悬停见正文原句（后端已校验逐字子串），canon 候选回落既有 title */
function candTitleOf(c: typeof pendingCandidates.value[number]): string {
  const ev = (c.draft as { evidence?: string } | undefined)?.evidence
  if (ev) return `原句：${ev}`
  return c.draft?.note || c.draft?.canon_text || ''
}

// ===== A5b 批量裁决：全部采纳 → 预览剔除 → 串行 accept → toast 6 秒整批撤销 =====
const batchOpen = ref(false)
const batchBusy = ref(false)
const batchProgress = ref<{ done: number; total: number } | null>(null)

// ===== 全书通读（2026-08-25「系统自己去读」存量首秀）：认人 → 过目 → 记事 =====
const readBookOpen = ref(false)
const readBook = useReadBook()

function openReadBook() {
  readBook.reset()
  readBookOpen.value = true
  if (bookId.value) void readBook.start(bookId.value)
}

async function onReadBookConfirmEntities() {
  if (!bookId.value) return
  await readBook.confirmEntities(bookId.value)
}

async function onReadBookConfirmDepictions() {
  if (!bookId.value) return
  await readBook.confirmDepictions(bookId.value)
}

async function onReadBookClose() {
  readBookOpen.value = false
  // 通读可能新建了实体/地点 + 填满了收件箱——全量刷新（实体进推演 + 候选重取）
  if (bookId.value && (readBook.createdEntities.value || readBook.createdCandidates.value)) {
    window.dispatchEvent(new CustomEvent('velluma:world-refresh'))
    await load(bookId.value)
    await loadCandidates()
  }
  readBook.reset()
}

async function onBatchConfirm(ids: string[]) {
  if (!bookId.value) return
  const picked = pendingCandidates.value.filter((c) => ids.includes(c.id))
  if (!picked.length) return
  batchBusy.value = true
  batchProgress.value = { done: 0, total: picked.length }
  let outcomes: BatchAcceptOutcome[] = []
  try {
    outcomes = await runBatchAccept(
      bookId.value,
      picked,
      (done, total) => { batchProgress.value = { done, total } },
    )
  } finally {
    batchBusy.value = false
    batchProgress.value = null
    batchOpen.value = false
    // 转正进入推演：事件/状态全量刷新 + 候选列表重取（canon 候选建节点亦经
    // world-refresh 广播让真相账本刷新）——与单条 acceptCand 的刷新面一致
    window.dispatchEvent(new CustomEvent('velluma:world-refresh'))
    await load(bookId.value)
    await loadCandidates()
  }
  const { ok, failed, dup } = summarizeBatch(outcomes)
  if (ok > 0) {
    showToast(
      `已批量入账 ${ok} 条世界变化` + (dup > 0 ? `（另 ${dup} 条与账本重复，已自动跳过）` : ''),
      'success', 6000, {
      label: '撤销',
      // 撤销闭包捕获本批 outcomes——连开两批时旧 toast 只撤旧批
      onClick: () => { void undoBatch(outcomes) },
    })
  } else if (dup > 0) {
    showToast(`${dup} 条与账本已有事件重复，已自动跳过`, 'info')
  }
  if (failed > 0) showToast(`${failed} 条采纳失败（可能已被处理），可稍后重试`, 'warning')
}

async function undoBatch(outcomes: BatchAcceptOutcome[]) {
  if (!bookId.value) return
  const undone = await undoBatchAccept(bookId.value, outcomes)
  showToast(
    undone > 0 ? `已撤销 ${undone} 条入账（候选回到待确认）` : '撤销未完全成功：可在待确认分区逐条处理',
    undone > 0 ? 'info' : 'warning',
  )
  window.dispatchEvent(new CustomEvent('velluma:world-refresh'))
  await load(bookId.value)
  await loadCandidates()
}

// ===== 地点双击改名 =====
const editingLocId = ref<string | null>(null)
const locEditName = ref('')
const locNameInputRef = ref<HTMLInputElement | null>(null)
function startEditLoc(loc: { id: string; name: string }) {
  editingLocId.value = loc.id
  locEditName.value = loc.name
  nextTick(() => locNameInputRef.value?.focus())
}
function saveLocName(loc: { id: string; name: string }) {
  if (editingLocId.value !== loc.id) return
  editingLocId.value = null
  const n = locEditName.value.trim()
  if (n && n !== loc.name) renameLocation(bookId.value, loc.id, n)
}

const LOC_KIND_LABEL: Record<string, string> = { point: '地点', region: '区域', route: '路径' }

// ===== 事件过滤 =====
const evtFilter = ref('')
const filteredEvents = computed(() => {
  const q = evtFilter.value
  if (!q.trim()) return sortedEvents.value
  return sortedEvents.value.filter((ev) =>
    matchesQuery(q, eventLabel(ev), ev.event_type, eventNote(ev.note)),
  )
})

// ===== 点选建地点 =====
const pickingMode = ref<'location' | 'quick-note' | 'change-set-to' | null>(null)
const draftPoint = ref<[number, number] | null>(null)
const draftName = ref('')
const draftKind = ref<'point' | 'region' | 'route'>('point')

function startPickLocation() {
  exitMapEdit() // 与底图编辑互斥
  pickingMode.value = 'location'
}
async function onPick(point: [number, number]) {
  if (pickingMode.value === 'change-set-to') {
    pickingMode.value = null
    const draft = manualChangeDraft.value
    if (!draft || draft.event_type !== 'move') return
    const oldPath = Array.isArray(draft.payload.path) ? draft.payload.path as Point[] : []
    const from = oldPath[0]
    if (!from) return
    manualChangeDraft.value = {
      ...draft,
      payload: {
        ...draft.payload,
        to_location_id: '',
        path: [from, ...oldPath.slice(1, -1), point],
      },
    }
    void nextTick(() => mapRef.value?.focusAt(point[0], point[1], '移动终点 · 未入账'))
    return
  }
  // 速记新地点标位：坐标回灌速记草稿对应行（模态由 applyMapPoint 恢复显示）
  if (pickingMode.value === 'quick-note') {
    pickingMode.value = null
    const idx = quickNotePickIndex.value
    quickNotePickIndex.value = null
    if (idx !== null) quickNoteRef.value?.applyMapPoint(idx, point)
    return
  }
  // 补坐标拾取：更新既有地点坐标而非新建（来自详情抽屉「去地图放置」）
  if (relocatingLoc.value) {
    const loc = relocatingLoc.value
    relocatingLoc.value = null
    pickingMode.value = null
    try {
      await updateLocationCoords(bookId.value, loc.id, point[0], point[1])
      showToast(`「${loc.name}」已放置到地图`, 'success')
    } catch (e: any) {
      showToast('放置失败：' + (e?.message || ''), 'error')
    }
    return
  }
  draftPoint.value = point
  pickingMode.value = null
}
async function saveDraft() {
  if (!draftPoint.value || !draftName.value.trim()) return
  await createLocation(bookId.value, {
    name: draftName.value.trim(),
    kind: draftKind.value,
    coord_x: draftPoint.value[0],
    coord_y: draftPoint.value[1],
  })
  showToast('已建立——继续点选下一个位置，Esc 结束', 'success')
  draftPoint.value = null
  draftName.value = ''
  draftKind.value = 'point'
  pickingMode.value = 'location' // 连续铺点：建立后直接回到拾取
}
function cancelDraft() {
  draftPoint.value = null
  draftName.value = ''
  pickingMode.value = null
  relocatingLoc.value = null
}

// ===== 地点树（折叠分组 + 搜索 + 顶层计数口径）=====
/** 折叠的顶层节点集（整枝剪除，只折叠自身子树——房间级以下同规则递归） */
const collapsedLocs = ref(new Set<string>())
function toggleLocCollapse(id: string) {
  if (collapsedLocs.value.has(id)) collapsedLocs.value.delete(id)
  else collapsedLocs.value.add(id)
}
function isLocCollapsed(id: string) {
  return collapsedLocs.value.has(id)
}
const locFilter = ref('')
/** 树序展开：顶层在前、子级紧随父后带深度（列表缩进用）；折叠枝剪除；
 *  搜索时改「整枝保留」——自身或后代命中即入列（搜房间能带出父链），折叠态让位自动展开 */
const orderedLocations = computed(() => {
  const kids = locChildren.value
  const q = locFilter.value.trim().toLowerCase()
  const hasMatchIn = (l: WorldLocation): boolean => {
    if (matchesQuery(locFilter.value, l.name)) return true
    return (kids.get(l.id) || []).some(hasMatchIn)
  }
  const out: { loc: WorldLocation; depth: number }[] = []
  const walk = (list: WorldLocation[], depth: number) => {
    for (const l of list) {
      if (q) {
        if (!hasMatchIn(l)) continue
      } else if (collapsedLocs.value.has(l.id)) {
        out.push({ loc: l, depth })
        continue
      }
      out.push({ loc: l, depth })
      walk(kids.get(l.id) || [], depth + 1)
    }
  }
  walk(topLevelLocations(locations.value), 0)
  return out
})
/** 计数徽标只数顶层（内部构造不进「N 地点」——防房间把数字灌虚） */
const topLocationCount = computed(() => topLevelLocations(locations.value).length)
const locChildren = computed(() => childrenIndex(locations.value))

async function removeLoc(loc: WorldLocation) {
  const innerCount = Math.max(0, collectSubtree(locations.value, loc.id).length - 1)
  const ok = await showConfirm({
    title: '删除地点',
    message: `确定删除地点「${loc.name}」吗？`,
    warning:
      (innerCount ? `含 ${innerCount} 个内部构造，将一并删除。` : '') +
      '关联事件的地点引用会被清空（可用 Ctrl+Z 撤销）。',
    confirmText: '删除',
  })
  if (!ok) return
  await deleteLocation(bookId.value, loc.id)
  showToast('地点已删除', 'success')
}

// 键盘编排：底图编辑（Esc 退出 / Del 删选中图）→ 绘制（Esc/Enter/Backspace）→ 拾取 Esc
function onKeydown(e: KeyboardEvent) {
  // Ctrl/⌘+J：开关 AI 副驾（2026-11-23 拍板，与 Ctrl K 搜索配成一对）；输入框里也生效——在副驾里按 J 正是要收起它
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'j') {
    e.preventDefault()
    settingChatOpen.value = !settingChatOpen.value
    return
  }
  // 02 期 §3.4：Esc 栈（window capture 先行）已消费的 Escape 事件让位——防「一次 Esc 同关弹层+退出绘制态」双关
  if (e.defaultPrevented) return
  if (e.key === 'Escape' && (indexOpen.value || recordOpen.value || moreOpen.value)) {
    e.preventDefault()
    closePopovers(true)
    return
  }
  const tag = (e.target as HTMLElement | null)?.tagName
  const inField = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
  if (mapEditMode.value) {
    if (inField) return
    if (e.key === 'Escape') exitMapEdit()
    else if (
      mapEditMode.value === 'images' &&
      e.key === 'Delete' &&
      selectedLayerId.value
    ) {
      removeLayer(bookId.value, selectedLayerId.value)
    }
    return
  }
  if (drawMode.value) {
    if (inField) return
    if (e.key === 'Escape') onDrawCancel()
    else if (e.key === 'Enter') onDrawFinish()
    else if (e.key === 'Backspace') mapRef.value?.undoVertex()
    return
  }
  if (e.key === 'Escape' && pickingMode.value) {
    const wasQuickNote = pickingMode.value === 'quick-note'
    pickingMode.value = null
    relocatingLoc.value = null
    if (wasQuickNote) {
      quickNotePickIndex.value = null
      quickNoteRef.value?.cancelMapPick() // 速记模态从悬浮条恢复
    }
  }
}

// 拖文件进地图导入图片（images 编辑态）
async function onDropMap(e: DragEvent) {
  if (mapEditMode.value !== 'images') return
  const f = e.dataTransfer?.files?.[0]
  if (!f) return
  try {
    await mapRef.value?.importImageAtView(f)
    showToast('图片已导入——拖中心移动，拖角缩放', 'success')
  } catch (err) {
    showToast('导入失败：' + ((err as Error)?.message || '未知错误'), 'error')
  }
}

/** world-refresh：候选列表 + 期待摘要一并静默重取（伏笔/期待/世界观编辑后由 useWorld/账本广播） */
function onWorldRefresh() {
  void loadCandidates()
  void loadMirrorSummary()
}

onMounted(() => {
  if (bookId.value) load(bookId.value)
  consumeRouteQuery()
  removeShortcut = useUndoShortcut(() => handleUndo(), () => handleRedo())
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('velluma:world-refresh', onWorldRefresh)
  void loadCandidates()
  void loadMirrorSummary()
  if (bookId.value) void ensureCanonLoaded(bookId.value)
})
onBeforeUnmount(() => {
  removeShortcut?.()
  window.clearTimeout(locPulseTimer)
  window.clearTimeout(rowHlTimer)
  window.clearTimeout(timelineEntityTimer)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('velluma:world-refresh', onWorldRefresh)
})

/** 路由内切书时清掉旧书现场；随后的 consumeRouteQuery 仍可打开新书深链。 */
function resetBookScopedUi() {
  changeSetApplyEpoch++
  applyingChangeSet.value = false
  cancelChangeSet(false)
  worldFocus.value = createWorldFocus()
  closePopovers()
  closeDetailDrawers()
  activePanel.value = null
  detailReturnPanel.value = null
  pendingLocId.value = null
  pendingFsKey.value = null
  pendingCandidates.value = []
  mirrorSummary.value = null
  timelineHighlightEntityId.value = null
  window.clearTimeout(timelineEntityTimer)
  candCursor.value = 0
  closeEventForm(false, false)
  closeEntityForm()
  cancelDraft()
  onDrawCancel()
  exitMapEdit()
  calibDialog.value = null
  showBulkImport.value = false
  showExpectations.value = false
  showWorldview.value = false
  // 事实检查现场随书作废：在飞请求的晚到响应不落进新书（useFactCheck.reset 抬纪元）
  showFactCheck.value = false
  factCheck.reset()
  // 排先后现场随书作废：关弹窗并作废在飞的约束读写（useTemporalEdges.reset 抬纪元）
  orderingEventId.value = null
  temporalEdges.reset()
  batchOpen.value = false
  readBookOpen.value = false
  readBook.cancel()
  editingLocId.value = null
  entityFilter.value = ''
  evtFilter.value = ''
  locFilter.value = ''
  collapsedLocs.value.clear()
  collapsedGroups.value.clear()
}

watch(bookId, (id) => {
  if (id) {
    resetBookScopedUi()
    load(id)
    consumeRouteQuery()
    void loadCandidates()
    void loadMirrorSummary()
    void ensureCanonLoaded(id)
  }
})

// ===== 深链支持：bible 跳转卡 + W2 写作页往返（?entity=&loc=&time=&from=chapter&chapter=）=====
// 实体选中是纯本地 ref，抽屉按 id 从 useWorld 响应式取——数据晚到也能正确打开。
function consumeRouteQuery() {
  if (typeof route.query.chapter === 'string' && route.query.chapter) {
    worldFocus.value = withSourceChapter(worldFocus.value, {
      chapterId: route.query.chapter,
      chapterNumber: null,
      title: '',
    })
  }
  const ent = route.query.entity
  if (typeof ent === 'string' && ent) selectedEntityId.value = ent
  // 游标跳到指定时刻（写作页「在世界页打开」带本章叙事时刻——回放观察与录入同焦点）。
  // 走 jumpToTime 而非 setCurrentTime：load() 未 await（挂载即消费 query），服务端恢复值
  // 在 await 之后才落——jumpToTime 登记 pendingDeepLinkTime 保证深链值后到后赢
  const time = route.query.time
  if (typeof time === 'string' && time !== '' && Number.isFinite(Number(time))) {
    jumpToTime(Math.max(0, Math.floor(Number(time))))
  }
  // 地点深链：数据可能仍在 load → 挂起，由下方 watch(locations) 兜底消费
  const loc = route.query.loc
  if (typeof loc === 'string' && loc) pendingLocId.value = loc
  // M5 伏笔深链（写作页「头顶的线」点击）：?fs=ledger_key 或 id，watch(foreshadows) 兜底
  const fs = route.query.fs
  if (typeof fs === 'string' && fs) pendingFsKey.value = fs
  // M5 面板深链：?panel=expectations|worldview → 直接开对应模态（账本族内容无独立图标，模态是唯一入口）。
  // 02 期 §9：?panel= 扩展接受图标栏全 8 键 → 走 togglePanel（与点击图标同一路径，开/关/互斥语义一致）；未映射值静默忽略
  const panel = route.query.panel
  if (panel === 'expectations') showExpectations.value = true
  else if (panel === 'worldview') showWorldview.value = true
  else if (typeof panel === 'string' && panel) {
    const panelKeys: SidePanelKey[] = ['cand', 'fs', 'exp', 'canon', 'loc', 'evt', 'character', 'faction', 'asset']
    if (panelKeys.includes(panel as SidePanelKey)) {
      if (activePanel.value !== panel) togglePanel(panel as SidePanelKey)
    }
  }
}

const pendingLocId = ref<string | null>(null)
watch(locations, (list) => {
  if (!pendingLocId.value || !list.length) return
  const loc = list.find((l) => l.id === pendingLocId.value)
  if (loc) {
    pendingLocId.value = null
    // 内部构造不上图——深链进它的唯一「面」是详情抽屉；顶层维持定位地图
    if (loc.parent_id) selectedLocId.value = loc.id
    else focusLocation(loc)
  }
})

// M5 伏笔深链兜底：数据晚到也能正确打开详情抽屉（按 id 或 ledger_key 双匹配）
const pendingFsKey = ref<string | null>(null)
watch(foreshadows, (list) => {
  if (!pendingFsKey.value || !list.length) return
  const hit = list.find((f) => f.id === pendingFsKey.value || f.ledger_key === pendingFsKey.value)
  if (hit) {
    pendingFsKey.value = null
    selectedForeshadowId.value = hit.id
  }
})

// W2 返程：from=chapter 深链携带来源章 → 页头「返回本章」一键回写作台
const returnChapterId = computed(() => {
  const ch = route.query.chapter
  return route.query.from === 'chapter' && typeof ch === 'string' && ch ? ch : null
})

// 临时在场角色建档深链（2026-09-09 涌现角色闭环）：?create_entity=明姐
// &from=chapter&chapter=… → 打开新建实体卡并预填名字（角色档），作者补档案
// 保存；「返回本章」走既有返程，写作台侧恢复光标。
void (() => {
  const name = route.query.create_entity
  if (typeof name === 'string' && name.trim()) {
    newType.value = 'character'
    newName.value = name.trim()
    newIntro.value = typeof route.query.create_intro === 'string' ? route.query.create_intro : ''
    showEntityForm.value = true
    void nextTick(() => entityNameInputRef.value?.focus())
  }
})()
function returnToChapter() {
  if (!returnChapterId.value) return
  router.push({
    name: 'workspace',
    params: { bookId: String(bookId.value), chapterId: returnChapterId.value },
  })
}

// ===== 侧栏实体搜索 + 重要度排序（承接设定页迁移后的查找需求）=====
const entityFilter = ref('')
interface SidebarEntity {
  name: string
  aliases?: any[]
  importance?: number
}
function filterAndSortEntities<T extends SidebarEntity>(list: T[]): T[] {
  const q = entityFilter.value
  const filtered = q.trim()
    ? list.filter((e) => matchesQuery(q, e.name, ...(e.aliases || []).map(String)))
    : [...list]
  filtered.sort(
    (a, b) => (b.importance || 1) - (a.importance || 1) || a.name.localeCompare(b.name, 'zh'),
  )
  return filtered
}
const visibleCharacters = computed(() => filterAndSortEntities(characters.value))
const visibleFactions = computed(() => filterAndSortEntities(factions.value))
const visibleAssets = computed(() => filterAndSortEntities(assets.value))

// ===== 拼音检索懒加载（二期）：任一抽屉搜索框有输入才拉 pinyin-pro（数百 KB，无搜索零成本） =====
watch([entityFilter, evtFilter, locFilter], ([a, b, c]) => {
  if (a.trim() || b.trim() || c.trim()) void ensurePinyin()
})

// ===== 角色存活状态点（worldState 按当前时刻推演；无事件的角色不标 = 默认活着） =====
const charAliveById = computed(() => {
  const m = new Map<string, boolean>()
  for (const cs of worldState.value.character_states) m.set(cs.entity_id, cs.alive)
  return m
})

// ===== 资产抽屉分组（单分组 2026-09-03）：组内保持重要度序，未分组恒居首 =====
const panelEntityGroups = computed(() =>
  activePanel.value === 'asset'
    ? groupEntities(visibleAssets.value)
    : [{ name: null as string | null, entities: panelEntities.value }],
)
/** 全部未分组（或角色/势力面板）→ 平铺渲染不出组头：存量书零视觉变化 */
const showGroupHeaders = computed(
  () => panelEntityGroups.value.length > 1 || panelEntityGroups.value[0]?.name != null,
)
const collapsedGroups = ref(new Set<string>())
function toggleGroup(name: string | null) {
  const key = name ?? ''
  if (collapsedGroups.value.has(key)) collapsedGroups.value.delete(key)
  else collapsedGroups.value.add(key)
}
function isGroupCollapsed(name: string | null) {
  return collapsedGroups.value.has(name ?? '')
}
</script>

<template>
  <div class="world-view">
    <!-- 单一世界工作台：舆图始终在主画布，AI 作为右侧常驻副驾共存。 -->
    <div class="world-body" :class="{ 'has-ai-dock': settingChatOpen }">
      <div class="world-main">
        <div class="world-canvas">
        <!-- 全图：现代明确动作按钮，保留抽屉避让与 fitAll 视野契约。 -->
        <button
          class="atlas-compass"
          :class="{ 'is-avoid': rightDrawerOpen }"
          title="回到全图"
          aria-label="回到全图视野"
          @click="onCompassClick"
        >
          <Icon name="maximize" :size="15" />
          <span class="ac-caption">全图</span>
        </button>

        <!-- 单一画布：实体/关系/事件/疆域全部在地图（脑图已并入，M4 收敛） -->
        <div
          class="world-map-drop"
          :class="{ 'is-picking': pickingMode !== null }"
          @drop.prevent="onDropMap"
          @dragover.prevent
        >
          <WorldMap
            ref="mapRef"
            :book-id="bookId"
            :picking-mode="pickingMode"
            :draw-mode="drawMode"
            :map-scale="(store.currentBook.value as any)?.map_scale ?? null"
            :highlight-location-id="highlightedLocId"
            :preview-projection="mapChangeProjection"
            :preview-compare="changeSetCompare"
            @pick="onPick"
            @draw-complete="onDrawComplete"
            @entity-click="onMapEntityClick"
            @event-click="(id: string) => { const ev = events.find((e) => e.id === id); if (ev) focusEvent(ev) }"
            @location-detail="openLocDetail"
            @location-highlight="onMapLocationHighlight"
            @create-location="startPickLocation()"
            @open-ai="settingChatOpen = true"
          />
        </div>

        <WorldChangeSetPanel
          v-if="activeChangeSet"
          :draft="manualChangeDraft"
          :source-label="previewSourceLabel"
          :summary="previewSummary"
          :impacts="previewImpacts"
          :warnings="previewWarnings"
          :characters="characters"
          :character-starts="characterStartById"
          :locations="locations"
          :busy="applyingChangeSet"
          :ai="activeChangeSet.source === 'ai'"
          :compare="changeSetCompare"
          @update:draft="manualChangeDraft = $event"
          @update:compare="changeSetCompare = $event"
          @apply="applyManualChangeSet"
          @cancel="cancelChangeSet"
          @open-ai="settingChatOpen = true"
          @pick-to="pickChangeSetDestination"
        />

        <!-- 矩形工作台命令栏（Studio 森林工作壳，取代旧悬浮胶囊）：全宽贴顶冷白条，
             左区=导航 / 中区=主命令分组 / 右区=历史与更多；窄屏换行不溢出 -->
        <div class="studio-bar">
          <div class="sb-group">
            <button class="sb-btn sb-btn--icon" title="返回书架（可在此切换书籍）" aria-label="返回书架" @click="goLibrary">
              <Icon name="arrow-left" :size="14" />
            </button>
            <button
              v-if="returnChapterId"
              class="sb-btn"
              title="返回刚才写作的章节（写作台）"
              @click="returnToChapter"
            >
              ↩ 返回本章
            </button>
            <div class="atlas-watermark" aria-label="当前书籍">
              <div class="aw-heading">
                <span class="aw-kicker">世界档案</span>
                <span class="aw-title">{{ bookTitle ? `《${bookTitle}》` : '世界设定' }}</span>
              </div>
              <!-- 统计（地点/事件/实体）2026-11-23 移入左上「世界索引」片：顶栏只留书名，不再两处报数 -->
            </div>
          </div>
          <span class="sb-sep"></span>
          <!-- 找东西不翻菜单（2026-11-23 重设计）：人物 / 地点 / 事件一个入口直达（Ctrl K） -->
          <WorldSearch class="sb-search" :index="searchIndex" @select="onSearchSelect" />
          <div class="sb-group sb-group--main">
            <div class="sb-record">
              <button
                ref="recordButtonRef"
                class="sb-btn"
                title="记录历史、地点或实体"
                aria-controls="world-record-menu"
                :aria-expanded="recordOpen"
                @click="toggleRecordMenu"
              >
                <Icon name="plus" :size="13" />
                记录
                <Icon name="chevron-down" :size="11" />
              </button>
              <div v-if="recordOpen" id="world-record-menu" class="sb-menu sb-record-menu" @click.stop>
                <button class="sb-menu-item" title="一句话记下刚发生的事——新提到的人名地名一并认出（Alt+N）" @click="openQuickNote(); recordOpen = false">
                  <Icon name="flag" :size="13" />记一笔历史
                </button>
                <button class="sb-menu-item" :disabled="pickingMode !== null" @click="startPickLocation(); recordOpen = false">
                  <Icon name="map-pin" :size="13" />{{ pickingMode === 'location' ? '正在点选位置…' : '新建地点' }}
                </button>
                <button class="sb-menu-item" @click="showEntityForm = true; recordOpen = false">
                  <Icon name="plus" :size="13" />新建实体
                </button>
              </div>
            </div>
            <button
              class="sb-btn sb-btn--primary"
              title="对话生成结构化提案，逐项确认后采纳"
              aria-controls="world-ai-dock"
              :aria-expanded="settingChatOpen"
              @click="settingChatOpen = !settingChatOpen"
            >
              <Icon name="sparkles" :size="13" />
              AI 共创
            </button>
          </div>
          <span class="sb-sep sb-sep--grow"></span>
          <div class="sb-group">
            <button
              class="sb-btn sb-btn--icon"
              :disabled="!canUndo"
              :title="canUndo ? '撤销：' + (lastDesc || '上一步') : '无可撤销'"
              aria-label="撤销"
              @click="handleUndo"
            >
              <Icon name="arrow-uturn-left" :size="14" />
            </button>
            <button
              class="sb-btn sb-btn--icon"
              :disabled="!canRedo"
              :title="canRedo ? '重做' : '无可重做'"
              aria-label="重做"
              @click="handleRedo"
            >
              <Icon name="arrow-uturn-right" :size="14" />
            </button>
            <span class="sb-sep"></span>
            <div class="sb-more">
              <button
                ref="moreButtonRef"
                class="sb-btn sb-btn--icon"
                title="更多（标定 / 导入 / 检查）"
                aria-label="更多"
                aria-controls="world-more-menu"
                :aria-expanded="moreOpen"
                @click.stop="toggleMoreMenu"
              >
                <Icon name="ellipsis" :size="14" />
              </button>
              <div v-if="moreOpen" id="world-more-menu" class="sb-menu" @click.stop>
                <button class="sb-menu-item" title="世界观文本（背景/规则/历史——进 AI 生成上下文）" @click="showWorldview = true; moreOpen = false">
                  世界观文本
                </button>
                <button class="sb-menu-item" title="拉一条你有感觉的距离，从此地图上的距离有了人话" @click="startCalibrate()">
                  ⚖ 标定比例尺
                </button>
                <button class="sb-menu-item" @click="(showBulkImport = true), (moreOpen = false)">
                  批量导入 TSV
                </button>
                <button class="sb-menu-item" @click="migrateLegacy(); moreOpen = false">
                  导入旧设定
                </button>
                <button class="sb-menu-item" title="核对世界记录之间的引用、先后顺序与生死——只读，不改动任何资料" @click="openFactCheck">
                  事实检查
                </button>
              </div>
            </div>
          </div>
        </div>
        <div v-if="moreOpen || recordOpen" class="sb-backdrop" @click="closePopovers()"></div>

        <button
          ref="indexButtonRef"
          class="atlas-index-trigger"
          :class="{ 'is-open': indexOpen || activePanel }"
          title="打开世界索引：收件、账本与名册"
          aria-controls="world-index"
          :aria-expanded="indexOpen"
          @click="toggleIndex"
        >
          <Icon name="book-open" :size="15" />
          <span>世界索引</span>
          <small>{{ topLocationCount }} 地点 · {{ events.length }} 事件 · {{ totalEntityCount }} 实体</small>
          <span v-if="pendingCandidates.length" class="atlas-index-alert">
            {{ pendingCandidates.length }} 待确认
          </span>
        </button>
        <div v-if="indexOpen" class="index-backdrop" @click="closePopovers()"></div>

        <!-- 实体详情抽屉（点地图人物/脑图节点/侧栏卡片打开；从面板钻入时带「← 返回上一级」） -->
        <EntityDetailDrawer
          v-if="selectedEntityId"
          :book-id="bookId"
          :entity-id="selectedEntityId"
          :can-go-back="!!detailReturnPanel"
          @close="onDetailClosed(() => (selectedEntityId = null))"
          @back="onDetailBack(() => (selectedEntityId = null))"
          @quick-event="onQuickEvent"
          @focus-event="focusEvent"
        />

        <!-- 地点详情抽屉（地图 popup 详情/地点列表/深链打开——内部构造的家） -->
        <LocationDetailDrawer
          v-if="selectedLocId"
          :book-id="bookId"
          :location-id="selectedLocId"
          :can-go-back="!!detailReturnPanel"
          @close="onDetailClosed(() => (selectedLocId = null))"
          @back="onDetailBack(() => (selectedLocId = null))"
          @locate="(loc: WorldLocation) => focusLocation(loc)"
          @context-location="(loc: WorldLocation) => { worldFocus = withFocusObject(withFocusLocation(worldFocus, loc), { type: 'location', id: loc.id, label: loc.name }) }"
        />

        <!-- 伏笔详情抽屉（M5：侧栏账本行/写作页 ?fs= 深链/弧线带「编辑详情」打开） -->
        <ForeshadowDetailDrawer
          v-if="selectedForeshadowId"
          :book-id="bookId"
          :foreshadow-id="selectedForeshadowId"
          :can-go-back="!!detailReturnPanel"
          @close="onDetailClosed(() => (selectedForeshadowId = null))"
          @back="onDetailBack(() => (selectedForeshadowId = null))"
        />

        <!-- 真相详情抽屉（C1：账本行唤起——表里两面就地编辑） -->
        <CanonTruthDetailDrawer
          v-if="selectedTruthId"
          :book-id="bookId"
          :node-id="selectedTruthId"
          :can-go-back="!!detailReturnPanel"
          @close="onDetailClosed(() => (selectedTruthId = null))"
          @back="onDetailBack(() => (selectedTruthId = null))"
        />
        </div>

        <!-- 时间轴归入地图主列；AI 抽屉拥有完整高度与独立输入区。 -->
        <WorldTimeline
          :highlight-entity-id="timelineHighlightEntityId"
          :preview-events="previewEvents"
          :preview-compare="changeSetCompare"
          @focus-event="focusEvent"
          @new-event-at="onNewEventAt"
          @edit-foreshadow="(id: string) => (selectedForeshadowId = id)"
        />
      </div>

      <!-- AI 副驾：与地图共用书籍与当前对象上下文；收起只隐藏，不销毁会话草稿。 -->
      <Transition name="ai-dock">
        <aside v-show="settingChatOpen" id="world-ai-dock" class="world-ai-dock" aria-label="世界 AI 副驾">
          <SettingChatContainer
            ref="settingChatRef"
            :key="bookId"
            :book-id="bookId"
            domain="world"
            mode="dock"
            :context-label="worldChatContext.label"
            :context-prompt="worldChatContext.prompt"
            :context-icon="worldChatContext.icon"
            @close="settingChatOpen = false"
            @applied="onSettingChatApplied"
            @preview-change="onAiPreviewChange"
          />
        </aside>
      </Transition>

      <!-- 世界索引：名称、用途与数量直接可读；选中后仍走原有抽屉互斥路径。 -->
      <div v-if="indexOpen" id="world-index" class="atlas-index-popover" aria-label="世界索引">
        <div class="wi-head">
          <div>
            <strong>世界索引</strong>
            <span>收件、账本与名册</span>
          </div>
          <span class="wi-total">{{ totalEntityCount }} 实体</span>
        </div>
        <div
          v-for="group in worldIndexGroups"
          :key="group.label"
          class="wi-group"
          role="group"
          :aria-label="group.label"
        >
          <h3 class="wi-group-title">{{ group.label }}</h3>
          <button
            v-for="item in group.items"
            :key="item.key"
            class="wi-item"
            :class="{
              'is-active': activePanel === item.key,
              'is-return': detailReturnPanel === item.key,
            }"
            :aria-pressed="activePanel === item.key"
            @click="selectPanel(item.key)"
          >
            <span class="wi-item-icon"><Icon :name="item.icon" :size="15" /></span>
            <span class="wi-item-copy">
              <span class="wi-item-label">{{ item.label }}</span>
              <small class="wi-item-hint">{{ item.hint }}</small>
            </span>
            <span class="wi-item-count" :class="{ 'is-pending': item.pending && item.count }">
              {{ item.count }}
            </span>
          </button>
        </div>
      </div>

      <!-- 图标栏抽屉（2026-09 外壳重构）：全高 340px 贴边浮层，与详情抽屉形态统一；
           统一骨架 DrawerShell（头部/搜索/滚动区），cand/exp/loc/evt/实体五类挂壳，
           伏笔/真相自带完整分区头直接平铺。互斥与「← 返回上一级」机制不变。 -->
      <Transition name="drawer">
      <aside v-if="activePanel" class="atlas-drawer">
        <!-- 待确认（W4 候选回流：写作沉淀/完稿抽出的候选事件，跨章全貌；A5b 批量裁决） -->
        <template v-if="activePanel === 'cand'">
        <DrawerShell icon="clock" title="待确认" :count="pendingCandidates.length" count-pending @close="activePanel = null">
          <template #actions>
            <button
              class="side-batch-btn"
              title="AI 自己通读全书正文：先认人（你过目后才建），再把发现的世界变化放进这里"
              @click="openReadBook"
            >通读本书</button>
            <button
              v-if="pendingCandidates.length"
              class="side-batch-btn"
              title="逐条预览后批量采纳（可剔除，确认后 6 秒内可整批撤销）"
              @click="batchOpen = true"
            >全部采纳</button>
          </template>
          <ul
            class="side-list cand-kb"
            tabindex="0"
            title="点一下这里就能用键盘批：↑↓ 选条，→ 或 Enter 采纳，← 或 Delete 丢弃"
            aria-label="待确认候选：上下方向键选择，回车采纳，Delete 丢弃"
            @keydown="onCandListKeydown"
          >
            <li
              v-for="(c, i) in pendingCandidates"
              :key="c.id"
              class="side-card"
              :class="{ 'cand-cursor': i === candCursor }"
              :title="candTitleOf(c)"
            >
              <div class="sc-body">
                <span class="sc-name">{{ c.source === 'canon_extract' ? (c.draft?.label || '真相候选') : (c.draft?.summary || eventTypeLabel(c.draft?.event_type || 'custom')) }}</span>
                <span class="sc-badge">
                  <template v-if="c.source === 'canon_extract'">◉ 真相候选 · 待核实</template>
                  <template v-else>{{ eventTypeLabel(c.draft?.event_type || 'custom') }} · {{ displayCandidateTime(c.draft?.time_start || 0, c.chapter_number) }}</template>
                </span>
              </div>
              <div class="sc-actions">
                <button class="sc-act" :title="c.source === 'canon_extract' ? '记入真相账本（草稿，去核实）' : '采纳入账（进入世界推算）'" :aria-label="c.source === 'canon_extract' ? '记入真相账本（草稿，去核实）' : '采纳入账（进入世界推算）'" :disabled="busyCandidateId === c.id" @click.stop="acceptCand(c)">✓</button>
                <button class="sc-act sc-act--danger" title="丢弃" aria-label="丢弃候选" :disabled="busyCandidateId === c.id" @click.stop="rejectCand(c)">✗</button>
              </div>
            </li>
          </ul>
          <!-- 冷启动空态（图标栏改为常驻后，空箱是第一印象场景）：引导通读首秀 -->
          <p v-if="!pendingCandidates.length" class="side-empty">
            还没有待确认的世界变化。点上方「通读本书」，让 AI 自己把已写的章节读一遍——它发现的都会放进这里等你过目。
          </p>
        </DrawerShell>
        </template>

        <!-- 伏笔账本（M5：全量列表——弧线带只渲染有锚的，未锚定的唯一可见处在此；
             自带完整分区头，直接平铺不套壳） -->
        <template v-if="activePanel === 'fs'">
        <div class="drawer-scroll">
          <ForeshadowSection :book-id="bookId" @select="(id: string) => (selectedForeshadowId = id)" />
        </div>
        </template>

        <!-- 期待（M5：摘要 + 打开账本模态；与写作页「头顶的线」同源） -->
        <template v-if="activePanel === 'exp'">
        <DrawerShell icon="sparkles" title="期待" :count="mirrorSummary?.active ?? 0" @close="activePanel = null">
          <div class="exp-summary">
            <p v-if="mirrorSummary?.active" class="exp-summary-text">
              活跃 {{ mirrorSummary.active }} 条<template v-if="mirrorSummary.due">
                · <span class="exp-due">{{ mirrorSummary.due }} 条该收了</span>
              </template>
            </p>
            <p v-else class="exp-summary-text">还没有期待。用一句话记下读者此刻最想知道的事。</p>
            <button class="exp-open" @click="showExpectations = true">打开账本</button>
          </div>
        </DrawerShell>
        </template>

        <!-- 真相账本（C1：Canon 融入——表里三态过滤 + 句子优先录入；详情在真相详情抽屉；
             自带完整分区头，直接平铺不套壳） -->
        <template v-if="activePanel === 'canon'">
        <div class="drawer-scroll">
          <CanonSection
            :book-id="bookId"
            @select="(id: string) => (selectedTruthId = id)"
            @select-entity="(id: string) => (selectedEntityId = id)"
          />
        </div>
        </template>

        <!-- 地点（折叠树：整条点击=开详情抽屉；📍=定位地图（顶层有坐标专属）；
             折叠按顶层整枝剪除，搜索命中时自动展开并整枝保留） -->
        <template v-if="activePanel === 'loc'">
        <DrawerShell icon="map-pin" title="地点" :count="topLocationCount" @close="activePanel = null">
          <template #actions>
            <button class="side-batch-btn" title="收起抽屉，在地图上点选新建" @click="createFromLocPanel">＋ 新建</button>
          </template>
          <template #search>
            <div class="evt-filter">
              <Icon name="magnifying-glass" :size="12" class="evt-filter-icon" />
              <input v-model="locFilter" class="evt-filter-input" placeholder="搜索地点（名字）…" />
            </div>
          </template>
          <ul v-if="orderedLocations.length" class="side-list">
            <li
              v-for="{ loc, depth } in orderedLocations"
              :key="loc.id"
              class="side-card side-card--click"
              :class="{ 'side-card--hl': highlightedRowLocId === loc.id }"
              :data-loc-id="loc.id"
              :style="depth ? { paddingLeft: `${8 + depth * 14}px` } : undefined"
              title="点击看详情与内部构造 · 双击名字改名"
              @click="openLocDetail(loc.id)"
            >
              <span class="loc-caret-slot">
                <button
                  v-if="(locChildren.get(loc.id) || []).length"
                  class="loc-caret"
                  :class="{ 'loc-caret--collapsed': isLocCollapsed(loc.id) }"
                  :title="isLocCollapsed(loc.id) ? `展开内部构造（${(locChildren.get(loc.id) || []).length}）` : '收起内部构造'"
                  aria-label="展开或收起内部构造"
                  @click.stop="toggleLocCollapse(loc.id)"
                >
                  <Icon name="chevron-down" :size="10" />
                </button>
              </span>
              <div class="sc-body">
                <input
                  v-if="editingLocId === loc.id"
                  ref="locNameInputRef"
                  v-model="locEditName"
                  class="sc-name-input"
                  @keyup.enter="saveLocName(loc)"
                  @keyup.esc="editingLocId = null"
                  @blur="saveLocName(loc)"
                  @click.stop
                />
                <span v-else class="sc-name" @dblclick.stop="startEditLoc(loc)">{{ loc.name }}</span>
                <span v-if="depth > 0" class="sc-badge sc-badge--inner">内部</span>
                <span v-else class="sc-badge">{{ LOC_KIND_LABEL[loc.kind] || loc.kind }}</span>
              </div>
              <div class="sc-actions">
                <button
                  v-if="depth === 0 && loc.coord_x != null"
                  class="sc-act sc-act--locate"
                  title="在地图上定位（平移居中）"
                  @click.stop="focusLocation(loc)"
                >
                  <Icon name="map-pin" :size="13" />
                </button>
                <button class="sc-act" title="详情 / 内部构造" @click.stop="openLocDetail(loc.id)">
                  <Icon name="information-circle" :size="13" />
                </button>
                <button class="sc-act sc-act--danger" title="删除" @click.stop="removeLoc(loc)">
                  <Icon name="trash" :size="13" />
                </button>
              </div>
            </li>
          </ul>
          <div v-else class="side-empty">
            {{ locFilter ? `没有匹配「${locFilter}」的地点` : '还没有地点。点上方「＋ 新建」，在地图上点选第一个落脚点。' }}
          </div>
        </DrawerShell>
        </template>

        <!-- 事件（纵向编年脊柱：年份分组头承担年份、卡内短日期；整卡点击=定位地图） -->
        <template v-if="activePanel === 'evt'">
        <DrawerShell icon="flag" title="事件" :count="filteredEvents.length" @close="activePanel = null">
          <template #actions>
            <button class="side-batch-btn" title="一句话记一笔（AI 解析成草稿，你过目后入账）" @click="openQuickNote">＋ 记一笔</button>
          </template>
          <template #search>
            <div class="evt-filter">
              <Icon name="magnifying-glass" :size="12" class="evt-filter-icon" />
              <input v-model="evtFilter" class="evt-filter-input" placeholder="筛选事件（类型 / 备注）…" />
            </div>
          </template>
          <EventSpineList
            v-if="filteredEvents.length"
            :events="filteredEvents"
            @focus="focusEvent"
            @edit="openEditEvent"
            @delete="removeEvent"
            @order="openOrdering"
          />
          <div v-else class="side-empty">
            {{ evtFilter ? '没有匹配的事件' : '还没有事件。事件是世界状态的唯一事实源——点上方「＋ 记一笔」记录第一条。' }}
          </div>
        </DrawerShell>
        </template>

        <!-- 实体（角色/势力/资产）：搜索 + 重要度排序 + 紧凑单行矩阵 -->
        <template v-if="activePanel === 'character' || activePanel === 'faction' || activePanel === 'asset'">
        <DrawerShell
          :icon="activePanel === 'character' ? 'user' : activePanel === 'faction' ? 'users' : 'star'"
          :title="activePanel === 'character' ? '角色' : activePanel === 'faction' ? '势力' : '资产'"
          :count="panelEntities.length"
          @close="activePanel = null"
        >
          <template #actions>
            <button class="side-batch-btn" title="新建实体（类型已按当前抽屉选好，弹窗里可改）" @click="createFromEntityPanel">＋ 新建</button>
          </template>
          <template #search>
            <div class="evt-filter">
              <Icon name="magnifying-glass" :size="12" class="evt-filter-icon" />
              <input v-model="entityFilter" class="evt-filter-input" placeholder="搜索实体（名字 / 别名）…" />
            </div>
          </template>
          <div v-if="panelEntities.length" class="side-list">
            <template v-for="group in panelEntityGroups" :key="group.name ?? '__ungrouped__'">
              <button
                v-if="showGroupHeaders"
                class="side-group-head"
                :title="isGroupCollapsed(group.name) ? '展开分组' : '收起分组'"
                @click="toggleGroup(group.name)"
              >
                <Icon
                  name="chevron-down"
                  :size="10"
                  class="side-group-chevron"
                  :class="{ 'side-group-chevron--collapsed': isGroupCollapsed(group.name) }"
                />
                <span>{{ group.name ?? '未分组' }}</span>
                <span class="side-group-count">{{ group.entities.length }}</span>
              </button>
              <template v-if="!isGroupCollapsed(group.name)">
                <EntityCard
                  v-for="ent in group.entities"
                  :key="ent.id"
                  :entity="ent"
                  :alive="activePanel === 'character' ? (charAliveById.get(ent.id) ?? null) : null"
                  @click="selectedEntityId = ent.id"
                  @update:name="(n: string) => renameEntity(bookId, ent.id, n)"
                  @delete="removeEntity(ent)"
                />
              </template>
            </template>
          </div>
          <div v-else class="side-empty">{{ entityEmptyText }}</div>
        </DrawerShell>
        </template>
      </aside>
      </Transition>
    </div>

    <!-- 事件录入/编辑（绘制期间保持挂载、收起为悬浮条，表单状态不丢） -->
    <QuickCapturePanel
      v-if="showEventForm || editingEvent"
      :book-id="bookId"
      :existing="editingEvent"
      :drawing="!!drawMode"
      :draw-result="drawResult"
      :initial-time="eventInitialTime"
      :initial-type="eventInitialType"
      :preset-character-id="eventPresetCharacterId"
      @saved="closeEventForm(!!editingEvent, true)"
      @cancel="closeEventForm(!!editingEvent, false)"
      @draw-start="onDrawStart"
      @draw-finish="onDrawFinish"
      @draw-cancel="onDrawCancel"
    />

    <!-- 世界速记（关联式录入：一句话带出新人物/新地点；裸入口唤起，Alt+N 页面激活即可） -->
    <QuickEventNote
      ref="quickNoteRef"
      :key="bookId"
      :book-id="bookId"
      :chapter-id="null"
      :enable-map-pick="true"
      @committed="onQuickNoteCommitted"
      @open-template-form="onQuickNoteToTemplate"
      @request-map-pick="onQuickNoteMapPick"
      @request-map-pick-cancel="onQuickNotePickCancel"
    />

    <!-- 实体创建（连续创建：建立后不关，Esc / 完成 关闭） -->
    <ModalShell
      v-if="showEntityForm"
      title="新建实体"
      subtitle="Enter 建立并继续 · Esc 完成"
      width="360px"
      @close="closeEntityForm"
    >
      <div @keydown.enter="onEntityEnter">
      <div class="form-row">
        <label class="form-label">类型</label>
        <div class="type-seg">
          <button
            v-for="t in [
              { v: 'character', label: '角色', icon: 'user' },
              { v: 'faction', label: '势力', icon: 'users' },
              { v: 'asset', label: '资产', icon: 'star' },
            ]"
            :key="t.v"
            class="type-seg-btn"
            :class="{ active: newType === t.v }"
            @click="newType = t.v as typeof newType"
          >
            <Icon :name="t.icon" :size="13" />
            {{ t.label }}
          </button>
        </div>
      </div>
      <div class="form-row">
        <label class="form-label">名字</label>
        <input
          ref="entityNameInputRef"
          v-model="newName"
          class="form-input"
          placeholder="如：莱安娜 / 北境同盟"
        />
      </div>
      <div class="form-row">
        <label class="form-label">简介（可选）</label>
        <input v-model="newIntro" class="form-input" placeholder="一句话说明" />
      </div>
      </div>
      <template #footer>
        <button class="wbtn" @click="closeEntityForm">完成</button>
        <button class="wbtn wbtn--primary" :disabled="!newName.trim()" @click="submitEntity">
          建立（继续）
        </button>
      </template>
    </ModalShell>

    <!-- 批量导入 TSV -->
    <BulkImportDialog
      v-if="showBulkImport"
      :book-id="bookId"
      @done="showBulkImport = false"
      @cancel="showBulkImport = false"
    />

    <!-- 期待账本（M5：侧栏「打开账本」/ ?panel=expectations 深链） -->
    <ReaderMirrorModal
      v-if="showExpectations"
      :book-id="bookId"
      @close="showExpectations = false"
    />

    <!-- 世界观文本（M5：顶栏「世界观」/ ?panel=worldview 深链） -->
    <WorldviewModal
      v-if="showWorldview"
      :book-id="bookId"
      @close="showWorldview = false"
    />

    <!-- A5b 批量裁决模态（待确认分区「全部采纳」唤起） -->
    <BatchAcceptModal
      v-if="batchOpen"
      :candidates="pendingCandidates"
      :busy="batchBusy"
      :progress="batchProgress"
      @confirm="onBatchConfirm"
      @close="batchOpen = false"
    />

    <!-- 全书通读模态（2026-08-25「系统自己去读」存量首秀：认人→过目→记事） -->
    <ReadBookModal
      v-if="readBookOpen"
      :phase="readBook.phase.value"
      :progress="readBook.progress.value"
      :entity-candidates="readBook.entityCandidates.value"
      :location-candidates="readBook.locationCandidates.value"
      :created-entities="readBook.createdEntities.value"
      :created-candidates="readBook.createdCandidates.value"
      :skipped-count="readBook.skippedCount.value"
      :error-msg="readBook.errorMsg.value"
      :review-count="readBook.reviewCount.value"
      :creating="readBook.creating.value"
      :create-progress="readBook.createProgress.value"
      :depiction-candidates="readBook.depictionCandidates.value"
      :confirmed-depictions="readBook.confirmedDepictions.value"
      :depiction-review-count="readBook.depictionReviewCount.value"
      @cancel="readBook.cancel()"
      @confirm-entities="onReadBookConfirmEntities"
      @confirm-depictions="onReadBookConfirmDepictions"
      @close="onReadBookClose"
    />

    <!-- 排先后（18 期 M1）：事件列表操作区的低频入口，打开才挂载；检查事实复用下方 FactCheckModal -->
    <TemporalEdgeModal
      v-if="orderingEvent"
      :event-title="eventLabel(orderingEvent)"
      :event-time-label="eventTimeLabel(orderingEvent)"
      :targets="orderingTargets"
      :constraints="orderingConstraints"
      :load-status="temporalEdges.status.value"
      :load-error-message="temporalEdges.loadErrorMessage.value"
      :saving="temporalEdges.saving.value"
      :save-error-message="temporalEdges.saveErrorMessage.value"
      :save-conflict="temporalEdges.saveConflict.value"
      :removing-id="temporalEdges.removingId.value"
      :remove-error-message="temporalEdges.removeErrorMessage.value"
      @close="closeOrdering"
      @submit="submitOrdering"
      @remove="removeOrdering"
      @retry-load="temporalEdges.load()"
      @fact-check="openFactCheck"
    />

    <!-- 事实检查（可校验叙事事实层 MVP）：「更多」菜单的低频只读入口，打开才挂载，不常驻 -->
    <FactCheckModal
      v-if="showFactCheck"
      :status="factCheck.status.value"
      :result="factCheck.result.value"
      :error-message="factCheck.errorMessage.value"
      :loaded-event-ids="loadedEventIds"
      @close="showFactCheck = false"
      @retry="factCheck.run()"
      @locate-event="locateFactEvent"
    />

    <!-- 新地点（点选坐标后） -->
    <ModalShell
      v-if="draftPoint"
      title="新地点"
      :subtitle="`坐标 (${draftPoint[0].toFixed(0)}, ${draftPoint[1].toFixed(0)})`"
      width="360px"
      @close="cancelDraft"
    >
      <div class="form-row">
        <label class="form-label">地点名</label>
        <input v-model="draftName" class="form-input" placeholder="如：北境关" />
      </div>
      <div class="form-row">
        <label class="form-label">类型</label>
        <select v-model="draftKind" class="form-input">
          <option value="point">点（城市 / 关隘 / 遗迹）</option>
          <option value="region">区域（国家 / 森林 / 海域）</option>
          <option value="route">路径（道路 / 河流）</option>
        </select>
      </div>
      <template #footer>
        <button class="wbtn" @click="cancelDraft">取消</button>
        <button class="wbtn wbtn--primary" :disabled="!draftName.trim()" @click="saveDraft">
          建立
        </button>
      </template>
    </ModalShell>
    <!-- D4 比例尺标定·选档卡（拉线完成弹出：这段路相当于？） -->
    <Teleport to="body">
      <div v-if="calibDialog" class="calib-backdrop" @click.self="calibDialog = null">
        <div class="calib-card">
          <div class="calib-title">这段路相当于？</div>
          <div class="calib-modes">
            <button v-for="m in [{k:'foot',l:'步行一天'},{k:'horse',l:'骑马一天'},{k:'boat',l:'乘船一天'},{k:'custom',l:'自定义'}]" :key="m.k"
              class="calib-mode" :class="{ 'is-on': calibMode === m.k }" @click="calibMode = m.k as any">{{ m.l }}</button>
          </div>
          <div class="calib-custom">
            <input v-model="calibDays" type="number" min="0.1" step="0.5" class="calib-input" />
            <span>{{ calibMode === 'custom' ? '天（步行）' : '× 天数（默认 1）' }}</span>
          </div>
          <div class="calib-actions">
            <button class="calib-btn" @click="calibDialog = null">取消</button>
            <button class="calib-btn calib-btn--primary" @click="saveCalibration">标定</button>
          </div>
          <p class="calib-hint">{{ calibPrefilled
            ? '已按空白舆图地球尺度预填（图宽≈赤道一圈 ≈1336 天步程）——可改可推翻。'
            : '可标多条取平均（≤5）；重标随时，全部距离即时重算。' }}</p>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.world-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-primary);
  /* 页面级层叠隔离（00 期 §3.3）：页内野生 z 值（胶囊条/图标栏/时间轴弹层 640-1200）
     只在本上下文内竞争，必然低于全局模态(110)与 toast(120) */
  isolation: isolate;
}

/* ===== M6 活舆图：水印题字 / 装饰 / 罗盘 ===== */
.atlas-watermark {
  position: absolute;
  left: 40px;
  top: 64px;
  z-index: 640; /* Leaflet pane 内 marker 600 之上、vignette 645 之下——做纸面水印 */
  pointer-events: none;
  user-select: none;
  color: rgba(74, 68, 56, 0.28);
}
.aw-title {
  font-family: inherit; /* 古地图字体恒定衬线（主题系统 01 §7 豁免） */
  font-size: 38px;
  font-weight: 700;
  letter-spacing: 0.22em;
}
.aw-sub {
  margin-top: 6px;
  font-size: var(--text-xs);
  letter-spacing: 0.34em;
  color: rgba(74, 68, 56, 0.48); /* 水印副行保持淡，但要读得出 */
}
.atlas-compass {
  position: absolute;
  right: 64px;
  bottom: 18px;
  width: 64px;
  height: 90px; /* 02 期 §5.1：svg 73.6 + caption 12 + 间距——加高容纳「全图」标签 */
  z-index: 660; /* 越过烛光暗角（645）——角落里的罗盘不该被压暗 */
  padding: 0;
  border: none;
  background: transparent;
  cursor: pointer;
  user-select: none;
  opacity: 0.75;
  /* right 过渡供抽屉避让（transform 军规：常驻位移会半像素位图模糊，只动 right） */
  transition: opacity 0.15s, transform 0.15s, right 0.2s ease;
}
/* 右缘抽屉在场时左移避让：避让位 = 抽屉 right 58 + 宽 340 + 间距 16 */
.atlas-compass.is-avoid {
  right: 414px;
}
.atlas-compass svg {
  display: block;
}
/* 02 期 §5.1 常驻 caption：功能自解释（点击回全图） */
.ac-caption {
  display: block;
  margin-top: 2px;
  font-size: var(--text-xs);
  line-height: 1;
  color: var(--text-muted);
  text-align: center;
}
.atlas-compass:hover {
  opacity: 1;
  transform: scale(1.06);
}
.atlas-compass:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 2px;
  border-radius: var(--radius-md);
}
/* ===== Studio 世界命令栏：局部通透仪器面，覆盖在古地图上 ===== */
.studio-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  z-index: 750;
  display: flex;
  align-items: center;
  flex-wrap: wrap; /* 窄屏换行成第二排，绝不横向溢出 */
  gap: 4px;
  padding: 6px 10px;
  background: var(--surface-veil);
  backdrop-filter: blur(12px) saturate(130%);
  -webkit-backdrop-filter: blur(12px) saturate(130%);
  border-bottom: 1px solid var(--line-faint);
  box-shadow: var(--shadow-sm);
}
.sb-group {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.sb-group--main {
  flex: 1 1 auto;
}
.sb-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 11px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm); /* 矩形工作台按钮 */
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.12s ease, color 0.12s ease, border-color 0.12s ease;
}
.sb-btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--accent-500) 9%, transparent);
  color: var(--accent-600);
}
.sb-btn:disabled {
  opacity: 0.45;
  cursor: default;
}
/* Mac 式按压反馈：轻缩 + 加深底 */
.sb-btn:active:not(:disabled) {
  background: color-mix(in srgb, var(--accent-500) 16%, transparent);
  transform: scale(0.97);
}
.sb-btn--icon {
  width: 30px;
  padding: 0;
  justify-content: center;
}
.sb-btn--primary {
  background: linear-gradient(180deg, color-mix(in srgb, var(--accent-500) 92%, #fff 8%) 0%, var(--accent-600) 100%);
  border-color: var(--accent-600);
  color: var(--accent-contrast);
  box-shadow: inset 0 1px 0 color-mix(in srgb, #fff 24%, transparent), 0 3px 8px color-mix(in srgb, var(--accent-500) 22%, transparent);
  font-weight: 550;
}
.sb-btn--primary:hover:not(:disabled) {
  background: linear-gradient(180deg, color-mix(in srgb, var(--accent-500) 84%, #fff 16%) 0%, var(--accent-500) 100%);
  color: var(--accent-contrast);
}
.sb-btn--primary:active:not(:disabled) {
  background: var(--accent-600);
}
.sb-btn--on {
  border-color: var(--warn);
  background: var(--warn-bg);
  color: var(--warn);
}
.sb-sep {
  width: 1px;
  height: 18px;
  background: var(--line-faint);
  margin: 0 3px;
  flex-shrink: 0;
}
/* 弹性分隔：把右区推到最右 */
.sb-sep--grow {
  flex: 1 1 auto;
  height: 1px;
  margin: 0 4px;
  min-width: 4px;
  background: transparent;
}
.sb-btn:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
.sb-more {
  position: relative;
}
.sb-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  min-width: 168px;
  background: var(--surface-float);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-menu);
  padding: 5px;
  z-index: 760;
}
.sb-menu-item {
  display: block;
  width: 100%;
  padding: 7px 10px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: var(--text-base);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.sb-menu-item:hover:not(:disabled) {
  background: color-mix(in srgb, var(--accent-500) 9%, transparent);
  color: var(--accent-600);
}
.sb-menu-item:active:not(:disabled) {
  background: color-mix(in srgb, var(--accent-500) 16%, transparent);
}
.sb-menu-item:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: -2px;
}
.sb-menu-item:disabled {
  opacity: 0.45;
  cursor: default;
}
.sb-backdrop {
  position: fixed;
  inset: 0;
  z-index: 745;
}

/* ===== 浮出抽屉 ===== */
.sb-btn:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
/* ===== 图标栏抽屉（2026-09 外壳重构）：全高贴边浮层 =====
   与四个详情抽屉像素级对齐（top:48 / right:58 / bottom:12 / 宽 340 / 圆角 14）——
   开合之间无跳变。Overlay 路线（不参与 flex 布局）：地图容器宽度从不变化，
   Leaflet 无需 invalidateSize（WorldMap 侧零改动）。 */
.atlas-drawer {
  position: absolute;
  top: 48px;
  right: calc(58px + var(--ai-dock-width));
  bottom: 12px;
  width: 340px;
  z-index: 740;
  display: flex;
  flex-direction: column;
  background: var(--surface-panel);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  /* 高密度数据抽屉保持近实色，环境影与古地图拉开层级 */
  box-shadow: var(--shadow-lg);
  overflow: hidden;
}
/* 开合过渡：入场末态 transform 归零（浮层 transform 军规禁的是「居中悬浮态常驻」，
   进场动画终态无 transform，不会留下半像素常驻模糊） */
.drawer-enter-active,
.drawer-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}
.drawer-enter-from,
.drawer-leave-to {
  opacity: 0;
  transform: translateX(14px);
}
/* 平铺分区（伏笔/真相自带完整分区头，不套 DrawerShell）的滚动容器 */
.drawer-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
}
/* 世界页滚动区统一：中性细条（Chromium/WebKit） */
.drawer-scroll::-webkit-scrollbar {
  width: 8px;
}
.drawer-scroll::-webkit-scrollbar-thumb {
  background: var(--scrollbar-thumb);
  border-radius: var(--radius-xs);
}
.drawer-scroll::-webkit-scrollbar-thumb:hover {
  background: var(--scrollbar-thumb-hover);
}
.drawer-scroll::-webkit-scrollbar-track {
  background: transparent;
}

/* ===== 布局 ===== */
.wbtn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.15s var(--ease-out, ease-out), background-color 0.15s var(--ease-out, ease-out), color 0.15s var(--ease-out, ease-out), box-shadow 0.15s var(--ease-out, ease-out);
}
.wbtn:active:not(:disabled) {
  background: color-mix(in srgb, var(--accent-500) 12%, transparent);
  transform: scale(0.98);
}
.wbtn:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
.wbtn:hover:not(:disabled) {
  border-color: var(--accent-500);
  color: var(--accent-600);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
}
.wbtn:disabled {
  opacity: 0.45;
  cursor: default;
}
.wbtn--icon {
  width: 30px;
  height: 30px;
  padding: 0;
  justify-content: center;
}
.wbtn--primary {
  background: var(--accent-500);
  border-color: var(--accent-500);
  color: var(--accent-contrast);
}
.wbtn--primary:hover:not(:disabled) {
  background: var(--accent-600);
  border-color: var(--accent-600);
  color: var(--accent-contrast);
  box-shadow: var(--glow-accent);
}
.wbtn--picking {
  border-color: #d97706;
  color: #d97706;
  background: rgba(245, 158, 11, 0.08);
  /* 真实运行态循环（M4 §2.2）：点选建地点模式进行中的提示脉冲——Esc/落点即停，
     非常驻装饰 */
  animation: pulse-pick 1.4s ease-in-out infinite;
}
@keyframes pulse-pick {
  50% {
    box-shadow: 0 0 0 5px rgba(245, 158, 11, 0.14);
  }
}
@media (prefers-reduced-motion: reduce) {
  .wbtn--picking { animation: none; }
}

/* ===== 布局 ===== */
.world-body {
  --ai-dock-width: 0px;
  flex: 1;
  display: flex;
  min-height: 0;
  /* M6：图标栏/浮出抽屉是 body 的直接子级，绝对定位锚在此（漏了会锚到视口） */
  position: relative;
}
.world-body.has-ai-dock { --ai-dock-width: clamp(340px, 32vw, 460px); }
.world-ai-dock {
  position: relative;
  z-index: 760;
  flex: 0 0 var(--ai-dock-width);
  width: var(--ai-dock-width);
  min-width: 0;
  overflow: hidden;
  border-left: 1px solid var(--line-faint);
  background: var(--surface-panel);
  box-shadow: -12px 0 28px color-mix(in srgb, var(--text-primary) 6%, transparent);
}
@media (max-width: 1100px) {
  .world-body.has-ai-dock { --ai-dock-width: clamp(320px, 40vw, 420px); }
}
@media (max-width: 800px) {
  /* 小窗口副驾改为画布上浮层，避免地图被压成窄条；收起仍走同一状态。 */
  .world-body.has-ai-dock { --ai-dock-width: 0px; }
  .world-ai-dock {
    position: absolute;
    top: 48px;
    right: 48px;
    bottom: 12px;
    width: min(420px, calc(100% - 60px));
    border: 1px solid var(--line-faint);
    z-index: 730; /* 传统详情/账本抽屉（740+）打开时优先，不被 AI 浮层盖住 */
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-lg);
  }
}
.world-canvas {
  flex: 1;
  position: relative;
  min-width: 0;
  display: flex;
}
/* 地图拖放包裹层。⚠ 不与 WorldMap 根元素同名（原名也是 .world-map-wrap，嵌套出两个同名元素：
   WorldMap 的全局样式会重复落在包裹层上，探针也常抓到外层诱饵） */
.world-map-drop {
  flex: 1;
  position: relative;
  min-width: 0;
}
.world-map-drop.is-picking :deep(.leaflet-container) {
  cursor: crosshair;
}

/* ===== 抽屉内列表条目（沿用原侧栏条目语言；分区头已由 DrawerShell 承担） ===== */
/* 地点折叠箭头槽：固定占位保持名字列对齐（无子级的行不偏移） */
.loc-caret-slot {
  width: 14px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.loc-caret {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: transform 0.15s ease, background 0.12s ease;
}
.loc-caret:hover {
  background: var(--hover-bg);
  color: var(--text-primary);
}
.loc-caret--collapsed {
  transform: rotate(-90deg);
}
.side-group-head {
  display: flex;
  align-items: center;
  gap: 5px;
  width: 100%;
  padding: 2px;
  margin-top: 5px;
  border: none;
  background: transparent;
  font-size: var(--text-xs);
  font-weight: 600;
  font-family: inherit;
  color: var(--text-muted);
  cursor: pointer;
}
.side-group-head:first-child {
  margin-top: 0;
}
.side-group-head:hover {
  color: var(--text-secondary);
}
.side-group-chevron {
  transition: transform 0.15s ease;
}
.side-group-chevron--collapsed {
  transform: rotate(-90deg);
}
.side-group-count {
  margin-left: auto;
  font-weight: 500;
}
/* A5b 待确认分区「全部采纳」——count 的 margin-left:auto 把右缘让给按钮组 */
.side-batch-btn {
  font-size: var(--text-xs);
  color: var(--accent-600);
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--accent-500) 55%, transparent);
  border-radius: var(--radius-sm);
  padding: 2px 9px;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.side-batch-btn:hover {
  background: var(--accent-500);
  color: var(--accent-contrast);
}
.side-batch-btn:active {
  background: var(--accent-600);
  color: var(--accent-contrast);
}
.side-batch-btn:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
/* 事件过滤 */
.evt-filter {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  padding: 4px 8px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
}
.evt-filter-icon {
  color: var(--text-muted);
  flex-shrink: 0;
}
.evt-filter-input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: inherit;
  outline: none;
}
.evt-filter-input::placeholder {
  color: var(--text-muted);
}
/* M5 期待摘要分组 */
.exp-summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 2px 2px 8px;
}
.exp-summary-text {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
  line-height: 1.6;
}
.exp-due {
  color: var(--danger);
  font-weight: 500;
}
.exp-open {
  align-self: flex-start;
  padding: 4px 12px;
  font-size: var(--text-xs);
  font-family: inherit;
  color: var(--text-secondary);
  background: var(--bg-canvas);
  border: 1px dashed var(--border-color);
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: border-color 0.12s ease, color 0.12s ease, background-color 0.12s ease;
}
.exp-open:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.side-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.side-card {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  background: var(--bg-canvas);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  transition: border-color 0.15s var(--ease-out, ease-out), background-color 0.15s var(--ease-out, ease-out), box-shadow 0.15s var(--ease-out, ease-out);
}
.side-card--click {
  cursor: pointer;
}
.side-card--click:hover {
  border-color: var(--accent-500);
  box-shadow: var(--elev-2-shadow);
}
/* 地图回指行高亮（地标点击 → 面板条目；2.4s 自清） */
.side-card--hl {
  border-color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 8%, transparent);
}
/* 键盘裁决（02 候选回流修缮 M3）：待确认列表获焦态 + 光标行高亮 */
.cand-kb {
  outline: none;
}
.cand-kb:focus-visible {
  outline: 1px solid var(--accent-400);
  outline-offset: 2px;
  border-radius: var(--radius-lg);
}
.side-card.cand-cursor {
  border-color: var(--accent-400);
  background: color-mix(in srgb, var(--accent-400) 8%, transparent);
}
.sc-body {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}
.sc-name {
  font-size: var(--text-base);
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sc-name-input {
  flex: 1;
  min-width: 0;
  padding: 2px 6px;
  border: 1px solid var(--accent-500);
  border-radius: var(--radius-sm);
  font-size: var(--text-base);
  font-weight: 600;
  color: var(--text-primary);
  background: var(--bg-canvas);
  font-family: inherit;
  outline: none;
}
.sc-badge {
  flex-shrink: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
  background: var(--bg-tertiary);
  border-radius: 9999px;
  padding: 1px 7px;
}
/* 内部构造徽标（缩进子级行 / 子数提示）：靛蓝弱底 */
.sc-badge--inner {
  color: var(--accent-600);
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
}
.sc-actions {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
  opacity: 0;
  transition: opacity 0.15s;
}
/* 02 期 §8 H1：hover 显形补键盘对等（focus-within） */
.side-card:hover .sc-actions,
.side-card:focus-within .sc-actions {
  opacity: 1;
}
.sc-act {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.sc-act:hover {
  background: var(--hover-bg);
  color: var(--text-primary);
}
.sc-act:active:not(:disabled) {
  transform: scale(0.92);
}
.sc-act:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
.sc-act:disabled {
  opacity: 0.4;
  cursor: default;
}
.sc-act--danger {
  opacity: 0.45; /* 02 期 §8 H1 规则三：破坏性操作常态低显 */
}
.sc-act--danger:hover,
.sc-act--danger:focus-visible {
  opacity: 1;
  background: rgba(220, 38, 38, 0.08);
  color: var(--danger);
}
/* 地点行定位按钮（📍 地图联动）：与详情按钮同形，靛蓝示「地图动作」 */
.sc-act--locate {
  color: var(--accent-500);
}
.sc-act--locate:hover {
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  color: var(--accent-600);
}

/* 空状态 */
.side-empty {
  border: 1px dashed var(--border-color);
  border-radius: var(--radius-lg);
  padding: 14px 12px;
  font-size: var(--text-sm);
  line-height: 1.6;
  color: var(--text-muted);
  text-align: center;
}

/* ===== 表单（模态内） ===== */
.form-row {
  margin-bottom: 14px;
}
.form-row:last-child {
  margin-bottom: 0;
}
.form-label {
  display: block;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.form-input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: inherit;
  transition: border-color 0.15s;
}
.form-input:focus {
  outline: none;
  border-color: var(--accent-500);
  box-shadow: var(--ring-soft);
}
.type-seg {
  display: flex;
  gap: 6px;
}
.type-seg-btn {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 7px 0;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}
.type-seg-btn.active {
  border-color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 8%, transparent);
  color: var(--accent-600);
  font-weight: 600;
}

/* D4 标定选档卡 */

.calib-backdrop { position: fixed; inset: 0; z-index: var(--z-modal); /* 标定卡 teleport 在 body，隔离罩不住——按模态语义归位（00 期 §3.1/F-02） */ background: rgba(20,18,16,.35); display: flex; align-items: center; justify-content: center; }
.calib-card { width: 300px; background: var(--bg-canvas); border: 1px solid var(--line-faint); border-radius: var(--radius-lg); padding: 16px 18px; box-shadow: 0 10px 32px rgba(0,0,0,.14); }
.calib-title { font-family: var(--font-heading); font-size: 14px; font-weight: 600; color: var(--text-primary); text-align: center; }
.calib-modes { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; justify-content: center; }
.calib-mode { border: 1px solid var(--line-faint); border-radius: 999px; background: none; font-size: var(--text-sm); color: var(--text-secondary); padding: 4px 12px; cursor: pointer; }
.calib-mode.is-on { border-color: var(--accent-500); color: var(--accent-600); }
.calib-custom { display: flex; align-items: center; gap: 6px; margin-top: 10px; font-size: var(--text-sm); color: var(--text-muted); justify-content: center; }
.calib-input { width: 70px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: transparent; font-size: var(--text-sm); color: var(--text-primary); padding: 4px 6px; text-align: center; }
.calib-actions { display: flex; gap: 8px; margin-top: 12px; justify-content: center; }
.calib-btn { border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--bg-secondary); color: var(--text-secondary); font-size: var(--text-sm); padding: 6px 16px; cursor: pointer; }
.calib-btn--primary { background: var(--accent-500); border-color: var(--accent-500); color: var(--accent-contrast); }
.calib-hint { margin: 10px 0 0; font-size: var(--text-xs); color: var(--text-muted); text-align: center; }

/* ===== 2026-11-22 现代世界工作台（末态覆盖） ===== */
.world-view { background: var(--surface-panel); }
.atlas-watermark {
  display: flex;
  align-items: baseline;
  gap: 9px;
  max-width: 320px;
  padding: 0 6px;
  color: var(--text-primary);
}
.aw-title {
  overflow: hidden;
  font-family: inherit;
  font-size: var(--text-sm);
  font-weight: 650;
  letter-spacing: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.aw-sub { flex: none; color: var(--text-muted); font-size: var(--text-xs); letter-spacing: 0; }
.studio-bar {
  gap: 6px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-card);
  box-shadow: var(--shadow-sm);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.sb-btn { border-radius: var(--radius-sm); }
.atlas-compass {
  right: 18px;
  bottom: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  width: auto;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  color: var(--text-secondary);
  box-shadow: var(--shadow-sm);
  opacity: 1;
}
.atlas-compass:hover { color: var(--accent-600); background: var(--state-hover); transform: none; }
.atlas-compass.is-avoid { right: 414px; }
.ac-caption { margin: 0; color: inherit; font-size: var(--text-xs); }
.atlas-index-popover {
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.atlas-drawer { background: var(--surface-card); }
.world-ai-dock { background: var(--surface-panel); }
.calib-backdrop { background: var(--overlay-bg); }

/* Depth/Motion：副驾与抽屉以左侧画布为铰点做 3D 开合，终态不保留旋转。 */
.world-ai-dock { box-shadow: var(--depth-2); }
.atlas-drawer { box-shadow: var(--depth-3); }
.ai-dock-enter-active,
.ai-dock-leave-active,
.drawer-enter-active,
.drawer-leave-active {
  transition: transform var(--dur-3) var(--ease-out), opacity var(--dur-2) var(--ease-out);
  transform-origin: left center;
}
.ai-dock-enter-from { opacity: 0; transform: perspective(var(--depth-perspective)) rotateY(-12deg) translateZ(42px); }
.ai-dock-enter-to,
.ai-dock-leave-from { opacity: 1; transform: perspective(var(--depth-perspective)) rotateY(0) translateZ(0); }
.ai-dock-leave-to { opacity: 0; transform: perspective(var(--depth-perspective)) rotateY(10deg) translateZ(-30px); }
.drawer-enter-from { opacity: 0; transform: perspective(var(--depth-perspective)) rotateY(-10deg) translateZ(36px); }
.drawer-enter-to,
.drawer-leave-from { opacity: 1; transform: perspective(var(--depth-perspective)) rotateY(0) translateZ(0); }
.drawer-leave-to { opacity: 0; transform: perspective(var(--depth-perspective)) rotateY(8deg) translateZ(-24px); }
@media (max-width: 1200px) {
  .aw-sub { display: none; }
}
@media (max-width: 800px) {
  .atlas-watermark { display: none; }
}

/* ===== 2026-11-23 活舆图重构：主舞台 / 时间状态轴 / 按需协作层 ===== */
.world-view { --world-system: var(--info); background: var(--surface-desk); }
.world-main { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.world-main > .world-canvas { flex: 1; min-height: 0; }
.studio-bar {
  flex-wrap: nowrap;
  gap: var(--space-2);
  min-height: 58px;
  padding: 10px 16px;
  border-bottom-color: var(--line-faint);
  background: color-mix(in srgb, var(--surface-veil) 92%, transparent);
  backdrop-filter: blur(18px) saturate(120%);
  -webkit-backdrop-filter: blur(18px) saturate(120%);
  box-shadow: var(--hl-top), 0 8px 28px color-mix(in srgb, var(--text-primary) 5%, transparent);
}
.atlas-watermark { position: static; z-index: auto; max-width: min(360px, 34vw); padding: 0 4px; }
.aw-heading { display: flex; min-width: 0; flex-direction: column; gap: 1px; }
.aw-kicker { color: var(--text-muted); font-size: 9px; font-weight: 550; letter-spacing: .14em; }
.aw-title { font-size: var(--text-md); }
.aw-sub { letter-spacing: .02em; }
.sb-group--main { flex: 0 1 auto; margin-left: 0; }
/* 顶栏搜索：与「记录 / AI 共创」成一组靠右（设计稿位置）；窄栏让位（索引抽屉与图上标签仍可达） */
.sb-search { flex: 0 1 236px; min-width: 0; margin-left: auto; margin-right: 4px; }
@media (max-width: 1100px) {
  .sb-search { display: none; }
}
.sb-sep--grow { flex: 0 0 4px; }
.sb-btn { height: 34px; padding-inline: 12px; border-radius: var(--radius-sm); }
.sb-btn--primary {
  border-color: color-mix(in srgb, var(--world-system) 62%, transparent);
  background: linear-gradient(145deg, color-mix(in srgb, var(--world-system) 84%, #fff 16%), var(--world-system));
  box-shadow: var(--hl-top), 0 6px 18px color-mix(in srgb, var(--world-system) 18%, transparent);
}
.sb-btn--primary:hover:not(:disabled) { background: var(--world-system); }
.sb-record { position: relative; display: flex; }
.sb-record-menu { left: 0; right: auto; min-width: 176px; }
.sb-record-menu .sb-menu-item { display: flex; align-items: center; gap: 8px; }
.atlas-index-trigger {
  position: absolute;
  top: 72px;
  left: 18px;
  z-index: 752;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 12px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-veil);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  color: var(--text-secondary);
  box-shadow: var(--hl-top), var(--shadow-md);
  font-family: inherit;
  font-size: var(--text-sm);
  cursor: pointer;
  transition: color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.atlas-index-trigger:hover,
.atlas-index-trigger.is-open { color: var(--world-system); border-color: color-mix(in srgb, var(--world-system) 28%, transparent); }
.atlas-index-trigger small { color: var(--text-muted); font-size: var(--text-xs); font-variant-numeric: tabular-nums; }
.atlas-index-trigger:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.index-backdrop { position: fixed; inset: 0; z-index: 720; }
.atlas-index-alert {
  display: inline-flex;
  align-items: center;
  min-height: 20px;
  padding: 0 7px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--cinnabar) 10%, transparent);
  color: var(--cinnabar);
  font-size: var(--text-xs);
  font-weight: 600;
  white-space: nowrap;
}
.atlas-index-popover {
  position: absolute;
  top: 120px;
  left: 18px;
  z-index: 760;
  width: min(300px, calc(100% - 36px));
  max-height: calc(100% - 138px);
  overflow-y: auto;
  padding: 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-veil);
  backdrop-filter: blur(20px) saturate(120%);
  -webkit-backdrop-filter: blur(20px) saturate(120%);
  box-shadow: var(--hl-top), var(--shadow-lg);
  color: var(--text-primary);
}
.wi-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 4px 10px;
  border-bottom: 1px solid var(--line-faint);
}
.wi-head > div { display: flex; flex-direction: column; gap: 2px; }
.wi-head strong { font-size: var(--text-md); font-weight: 650; }
.wi-head span { color: var(--text-muted); font-size: var(--text-xs); }
.wi-total {
  flex: none;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--state-hover);
  font-variant-numeric: tabular-nums;
}
.wi-group { padding-top: 8px; }
.wi-group + .wi-group {
  margin-top: 6px;
  border-top: 1px solid var(--line-faint);
}
.wi-group-title {
  margin: 0 6px 4px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-weight: 550;
  letter-spacing: .08em;
}
.wi-item {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-height: 46px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.wi-item:hover { background: var(--state-hover); color: var(--text-primary); }
.wi-item.is-active {
  border-color: color-mix(in srgb, var(--world-system) 22%, transparent);
  background: color-mix(in srgb, var(--world-system) 9%, transparent);
  color: var(--world-system);
}
.wi-item.is-return:not(.is-active) { background: color-mix(in srgb, var(--world-system) 5%, transparent); }
.wi-item:focus-visible { outline: none; border-color: var(--world-system); box-shadow: var(--ring-soft); }
.wi-item-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: var(--radius-sm);
  background: var(--state-hover);
  color: var(--text-muted);
}
.wi-item:hover .wi-item-icon,
.wi-item.is-active .wi-item-icon { color: var(--world-system); }
.wi-item-copy { display: flex; min-width: 0; flex-direction: column; gap: 1px; }
.wi-item-label { color: var(--text-primary); font-size: var(--text-sm); font-weight: 600; }
.wi-item.is-active .wi-item-label { color: var(--world-system); }
.wi-item-hint {
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wi-item-count {
  min-width: 25px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--state-hover);
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  text-align: center;
}
.wi-item-count.is-pending {
  background: color-mix(in srgb, var(--cinnabar) 11%, transparent);
  color: var(--cinnabar);
  font-weight: 650;
}
@media (max-height: 720px) {
  .wi-item { min-height: 36px; }
  .wi-item-hint { display: none; }
}
.atlas-drawer { top: 64px; right: 18px; border-color: var(--line-faint); } /* 2026-11-23：不再为 AI 副驾让位（同侧规则：抽屉盖在副驾上面） */
.atlas-compass { background: var(--surface-veil); backdrop-filter: none; -webkit-backdrop-filter: none; box-shadow: var(--hl-top), var(--shadow-md); }
/* 右侧详情/账本抽屉在场时左移避让：抽屉声明宽 340 + 内边距实占约 380，加右距 18 与间距 16 ≈ 414
   （按 340 算会让「全图」被抽屉压住一角，2026-11-23 实测） */
.atlas-compass.is-avoid { right: 414px; }
.world-ai-dock {
  background: var(--surface-panel);
  border-left-color: var(--line-faint);
  box-shadow: -24px 0 64px color-mix(in srgb, var(--text-primary) 12%, transparent), inset 1px 0 color-mix(in srgb, #fff 5%, transparent);
}
.world-body.has-ai-dock { --ai-dock-width: clamp(360px, 31vw, 480px); }
.ai-dock-enter-active,
.ai-dock-leave-active { transition: transform var(--dur-3) var(--ease-out), opacity var(--dur-2) var(--ease-out); transform-origin: right center; }
.ai-dock-enter-from,
.ai-dock-leave-to { opacity: 0; transform: translateX(24px); }
.ai-dock-enter-to,
.ai-dock-leave-from { opacity: 1; transform: translateX(0); }
@media (max-width: 1100px) {
  .aw-sub { display: none; }
  .atlas-watermark { max-width: 220px; }
}
@media (max-width: 800px) {
  .studio-bar { padding-inline: 10px; }
  .atlas-index-trigger { top: 66px; left: 12px; }
  .atlas-index-popover { top: 112px; left: 12px; width: min(300px, calc(100% - 24px)); }
  .atlas-compass.is-avoid { right: 18px; }
}
@media (prefers-reduced-motion: reduce) {
  .ai-dock-enter-active,
  .ai-dock-leave-active { transition: none; }
}
.motion-low .ai-dock-enter-active,
.motion-low .ai-dock-leave-active { transition: none; }

/* ===== 2026-11-23 整页方案落地（WorldView）=====
 * ① 舞台浮层统一「仪器片」材质：左上索引片与地图上的「此刻」片同一种（高度、圆角、浅边、接触影）；
 * ② 同侧规则（用户拍板）：AI 副驾在场时，新开的抽屉盖在副驾上面，关掉后副驾原样回来——地图不再被挤三次。 */
.atlas-index-trigger {
  height: 34px;
  padding: 0 6px 0 12px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--surface-card) 92%, transparent);
  box-shadow: 0 1px 2px rgba(42, 62, 72, .08), 0 4px 12px rgba(42, 62, 72, .07);
}
.atlas-drawer { right: 18px; } /* 不再为副驾让位 */
.world-body.has-ai-dock .atlas-drawer,
.world-body.has-ai-dock .world-canvas > .edd,
.world-body.has-ai-dock .world-canvas > .ldd,
.world-body.has-ai-dock .world-canvas > .fdd,
.world-body.has-ai-dock .world-canvas > .ctd {
  z-index: 770; /* 副驾 760 之上 */
}
.world-body.has-ai-dock .world-canvas > .edd,
.world-body.has-ai-dock .world-canvas > .ldd,
.world-body.has-ai-dock .world-canvas > .fdd,
.world-body.has-ai-dock .world-canvas > .ctd {
  right: calc(18px - var(--ai-dock-width)); /* 伸到副驾之上，距窗口右缘 18px */
}

/* ===== 2026-11-24 清透全息：整页唯一现役视觉层 =====
 * 只继承颜色 / 材质 / 字阶，不改世界焦点、抽屉互斥与副驾几何契约。
 * 浅色是冰晶玻璃，深色是深空玻璃；光色只属于焦点、当前状态与主动作。 */
.world-view {
  --holo-accent: #079dca;
  --holo-accent-strong: #087cae;
  --holo-accent-bright: #28c7e5;
  --holo-text: #20262f;
  --holo-text-secondary: #4b5563;
  --holo-muted: #64748b;
  --holo-panel: rgba(246, 248, 250, .86);
  --holo-panel-strong: rgba(252, 253, 254, .95);
  --holo-panel-soft: rgba(237, 241, 245, .72);
  --holo-line: rgba(71, 85, 105, .18);
  --holo-line-strong: rgba(71, 125, 160, .42);
  --holo-topline: rgba(255, 255, 255, .86);
  --holo-page: #e7edf1;
  --holo-shadow: 0 18px 48px rgba(30, 41, 59, .14), inset 0 1px 0 var(--holo-topline);
  --holo-shadow-soft: 0 8px 24px rgba(30, 41, 59, .1), inset 0 1px 0 var(--holo-topline);
  --holo-glow: 0 0 0 1px rgba(74, 207, 234, .16), 0 8px 24px rgba(7, 157, 202, .17);
  --world-system: var(--holo-accent);
  --info: var(--holo-accent);
  --accent-400: var(--holo-accent-bright);
  --accent-500: var(--holo-accent);
  --accent-600: var(--holo-accent-strong);
  --accent-contrast: #f4fdff;
  --text-primary: var(--holo-text);
  --text-secondary: var(--holo-text-secondary);
  --text-muted: var(--holo-muted);
  background: var(--holo-page);
  color: var(--holo-text);
  /* Leaflet 的大幅 SVG 只负责画布内呈现；overflow:clip 防止它把外层 app-main 撑出可程序滚动的横向宽度。 */
  overflow: clip;
}
.dark .world-view {
  --holo-accent: #36c9e8;
  --holo-accent-strong: #71def1;
  --holo-accent-bright: #8ce9f7;
  --holo-text: #f5f5f7;
  --holo-text-secondary: #c7c7cc;
  --holo-muted: #98989d;
  --holo-panel: rgba(30, 34, 39, .84);
  --holo-panel-strong: rgba(38, 43, 49, .95);
  --holo-panel-soft: rgba(45, 51, 58, .72);
  --holo-line: rgba(177, 190, 202, .18);
  --holo-line-strong: rgba(83, 184, 214, .45);
  --holo-topline: rgba(220, 232, 240, .12);
  --holo-page: #171b20;
  --holo-shadow: 0 22px 58px rgba(0, 10, 24, .5), inset 0 1px 0 var(--holo-topline);
  --holo-shadow-soft: 0 10px 30px rgba(0, 10, 24, .4), inset 0 1px 0 var(--holo-topline);
  --holo-glow: 0 0 0 1px rgba(80, 216, 241, .14), 0 8px 28px rgba(29, 185, 219, .16);
  --accent-contrast: #062b3c;
}

/* 顶栏是一片连续命令甲板，不再与舞台浮层争夺材质。 */
.studio-bar {
  min-height: 64px;
  gap: 9px;
  padding: 11px 14px;
  border-bottom: 1px solid var(--holo-line-strong);
  background: linear-gradient(180deg, var(--holo-panel-strong), var(--holo-panel));
  box-shadow: 0 12px 34px rgba(27, 103, 140, .13), inset 0 1px 0 var(--holo-topline);
  backdrop-filter: blur(24px) saturate(145%);
  -webkit-backdrop-filter: blur(24px) saturate(145%);
}
.studio-bar::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 1px;
  pointer-events: none;
  background: linear-gradient(90deg, transparent 12%, color-mix(in srgb, var(--holo-accent-bright) 58%, transparent) 48%, transparent 88%);
  opacity: .34;
}
.atlas-watermark { max-width: min(340px, 31vw); padding: 0 7px; }
.aw-heading { gap: 2px; }
.aw-kicker { color: var(--holo-accent-strong); font-size: var(--text-xs); font-weight: 650; letter-spacing: .08em; }
.aw-title { color: var(--holo-text); font-size: 17px; font-weight: 650; letter-spacing: .01em; }
.sb-group { gap: 5px; }
.sb-search { flex: 0 1 292px; margin-right: 2px; }
.sb-btn {
  height: 36px;
  padding-inline: 12px;
  border: 1px solid transparent;
  border-radius: 10px;
  color: var(--holo-text-secondary);
  font-size: var(--text-base);
}
.sb-btn:hover:not(:disabled) {
  border-color: var(--holo-line);
  background: var(--holo-panel-soft);
  color: var(--holo-accent-strong);
  box-shadow: inset 0 1px 0 var(--holo-topline);
}
.sb-btn:active:not(:disabled) { background: color-mix(in srgb, var(--holo-accent) 13%, var(--holo-panel-strong)); }
.sb-btn--icon { width: 34px; }
.sb-btn--primary {
  border-color: color-mix(in srgb, var(--holo-accent-bright) 34%, #43505e);
  background: linear-gradient(135deg, #43505e, #273542);
  color: #f4fdff;
  box-shadow: 0 5px 16px rgba(30, 41, 59, .18), inset 0 1px 0 rgba(255, 255, 255, .2);
  font-weight: 650;
}
.sb-btn--primary:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--holo-accent-bright) 56%, #43505e);
  background: linear-gradient(135deg, #536474, #32465a);
  color: #f4fdff;
  box-shadow: 0 7px 20px rgba(30, 41, 59, .2), inset 0 1px 0 rgba(255, 255, 255, .24);
}
.sb-btn:focus-visible { outline: 2px solid var(--holo-accent-bright); outline-offset: 2px; }
.sb-sep { height: 20px; background: var(--holo-line); }
.sb-sep--grow { background: transparent; }
.sb-menu {
  padding: 7px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 13px;
  background: var(--holo-panel-strong);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(22px) saturate(140%);
  -webkit-backdrop-filter: blur(22px) saturate(140%);
}
.sb-menu-item { border-radius: 8px; color: var(--holo-text-secondary); }
.sb-menu-item:hover:not(:disabled) { background: var(--holo-panel-soft); color: var(--holo-accent-strong); }

/* 世界索引 / 全图：锐边玻璃与一道冷光，不再使用旧胶囊仪器片。 */
.atlas-index-trigger {
  top: 80px;
  left: 16px;
  z-index: 782;
  height: auto;
  min-height: 42px;
  padding: 8px 10px;
  border: 1px solid var(--holo-line);
  border-radius: 13px;
  background: var(--holo-panel-strong);
  color: var(--holo-text);
  box-shadow: var(--holo-shadow-soft);
  font-size: var(--text-base);
}
.atlas-index-trigger::before {
  content: '';
  width: 2px;
  height: 20px;
  flex: none;
  border-radius: 2px;
  background: var(--holo-accent-bright);
  box-shadow: 0 0 10px color-mix(in srgb, var(--holo-accent) 48%, transparent);
}
.atlas-index-trigger > svg { color: var(--holo-accent-strong); }
.atlas-index-trigger small { padding-left: 2px; color: var(--holo-muted); font-size: var(--text-xs); }
.atlas-index-trigger:hover,
.atlas-index-trigger.is-open {
  border-color: var(--holo-line-strong);
  background: var(--holo-panel-strong);
  color: var(--holo-accent-strong);
  box-shadow: var(--holo-glow);
}
.atlas-index-alert { min-height: 22px; border-radius: 7px; }
.atlas-compass {
  right: 16px;
  bottom: 16px;
  height: 38px;
  padding: 0 13px;
  border: 1px solid var(--holo-line);
  border-radius: 12px;
  background: var(--holo-panel-strong);
  color: var(--holo-accent-strong);
  box-shadow: var(--holo-shadow-soft);
}
.atlas-compass:hover { border-color: var(--holo-line-strong); background: var(--holo-panel-strong); color: var(--holo-accent-strong); box-shadow: var(--holo-glow); }
.atlas-compass.is-avoid { right: 414px; }
.ac-caption { color: inherit; font-size: var(--text-xs); font-weight: 600; }

.atlas-index-popover {
  top: 134px;
  left: 16px;
  z-index: 784;
  width: min(324px, calc(100% - 32px));
  max-height: calc(100% - 152px);
  padding: 12px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 16px;
  background: var(--holo-panel-strong);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(24px) saturate(145%);
  -webkit-backdrop-filter: blur(24px) saturate(145%);
}
.wi-head { padding: 3px 4px 12px; border-bottom-color: var(--holo-line); }
.wi-head strong { color: var(--holo-text); font-size: var(--text-lg); }
.wi-head span { color: var(--holo-muted); }
.wi-total { border: 1px solid var(--holo-line); border-radius: 8px; background: var(--holo-panel-soft); }
.wi-group + .wi-group { border-top-color: var(--holo-line); }
.wi-group-title { color: var(--holo-accent-strong); font-size: var(--text-xs); letter-spacing: .06em; }
.wi-item { min-height: 48px; border-radius: 10px; color: var(--holo-text-secondary); }
.wi-item:hover { background: var(--holo-panel-soft); color: var(--holo-text); }
.wi-item.is-active {
  border-color: var(--holo-line-strong);
  background: color-mix(in srgb, var(--holo-accent) 10%, var(--holo-panel-strong));
  color: var(--holo-accent-strong);
  box-shadow: inset 2px 0 0 var(--holo-accent-bright);
}
.wi-item-icon { border: 1px solid var(--holo-line); border-radius: 9px; background: var(--holo-panel-soft); color: var(--holo-accent-strong); }
.wi-item-label { color: var(--holo-text); }
.wi-item-count { border-radius: 7px; background: var(--holo-panel-soft); color: var(--holo-muted); }

/* AI 与抽屉是同一玻璃体系中的高层空间；副驾四周留出海面光隙。 */
.world-ai-dock {
  align-self: flex-start;
  height: calc(100% - 24px);
  margin: 12px 12px 12px 0;
  border: 1px solid var(--holo-line-strong);
  border-radius: 18px;
  background: var(--holo-panel);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(26px) saturate(145%);
  -webkit-backdrop-filter: blur(26px) saturate(145%);
}
.world-body.has-ai-dock { --ai-dock-width: clamp(380px, 31vw, 480px); }
.atlas-drawer {
  top: 76px;
  right: 16px;
  bottom: 16px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 16px;
  background: var(--holo-panel-strong);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(24px) saturate(140%);
  -webkit-backdrop-filter: blur(24px) saturate(140%);
}
.world-body.has-ai-dock .world-canvas > .edd,
.world-body.has-ai-dock .world-canvas > .ldd,
.world-body.has-ai-dock .world-canvas > .fdd,
.world-body.has-ai-dock .world-canvas > .ctd { right: calc(16px - var(--ai-dock-width)); }
.ai-dock-enter-active,
.ai-dock-leave-active { transition: transform 180ms var(--ease-out), opacity 160ms var(--ease-out); }
.ai-dock-enter-from,
.ai-dock-leave-to { opacity: 0; transform: translateX(14px) scale(.99); }

@media (max-width: 1100px) {
  .sb-search { display: none; }
  .atlas-watermark { max-width: 230px; }
}
@media (max-width: 800px) {
  .studio-bar { padding-inline: 10px; }
  .atlas-index-trigger { top: 74px; left: 12px; }
  .atlas-index-popover { top: 126px; left: 12px; width: min(324px, calc(100% - 24px)); }
  .atlas-compass.is-avoid { right: 16px; }
  .world-ai-dock {
    top: 12px;
    right: 12px;
    bottom: 12px;
    width: min(420px, calc(100% - 24px));
    height: auto;
    margin: 0;
    border-radius: 16px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .ai-dock-enter-active,
  .ai-dock-leave-active { transition: none; }
}

/* 四个异步详情抽屉与索引共用同一全息外壳；提高宿主选择器优先级，压住各组件旧背景。 */
.world-view .world-canvas > :deep(.edd),
.world-view .world-canvas > :deep(.ldd),
.world-view .world-canvas > :deep(.fdd),
.world-view .world-canvas > :deep(.ctd) {
  top: 76px;
  right: 16px;
  bottom: 16px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 16px;
  background: var(--holo-panel-strong);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(24px) saturate(140%);
  -webkit-backdrop-filter: blur(24px) saturate(140%);
}
.world-view .world-canvas > :deep(.edd) :is(.edd-head),
.world-view .world-canvas > :deep(.ldd) :is(.ldd-head),
.world-view .world-canvas > :deep(.fdd) :is(.fdd-head),
.world-view .world-canvas > :deep(.ctd) :is(.ctd-head) { border-bottom-color: var(--holo-line); }
.world-body.has-ai-dock .world-canvas > :deep(.edd),
.world-body.has-ai-dock .world-canvas > :deep(.ldd),
.world-body.has-ai-dock .world-canvas > :deep(.fdd),
.world-body.has-ai-dock .world-canvas > :deep(.ctd) {
  z-index: 770;
  right: calc(16px - var(--ai-dock-width));
}

/* 副驾把地图列压窄时，搜索折成图标；点击图标或 Ctrl K 后在命令甲板内展开。 */
@media (max-width: 1500px) {
  .world-body.has-ai-dock .sb-search {
    position: relative;
    display: inline-flex;
    flex: 0 0 36px;
    width: 36px;
    height: 36px;
    margin-left: auto;
    padding: 0;
    justify-content: center;
  }
  .world-body.has-ai-dock .sb-search :deep(.wsearch-input) {
    position: absolute;
    inset: 0;
    width: 100%;
    opacity: 0;
    cursor: pointer;
  }
  .world-body.has-ai-dock .sb-search :deep(.wsearch-kbd) { display: none; }
  .world-body.has-ai-dock .sb-search.is-open {
    position: absolute;
    top: 11px;
    right: 184px;
    z-index: 790;
    display: inline-flex;
    width: min(292px, 58vw);
    padding: 0 9px 0 11px;
    justify-content: flex-start;
  }
  .world-body.has-ai-dock .sb-search.is-open :deep(.wsearch-input) {
    position: static;
    width: auto;
    opacity: 1;
    cursor: text;
  }
  .world-body.has-ai-dock .sb-search.is-open :deep(.wsearch-kbd) { display: block; }
}
</style>
