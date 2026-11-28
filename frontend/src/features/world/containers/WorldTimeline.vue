<script setup lang="ts">
/**
 * 世界时间轴（自绘：刻度 + 事件密度直方图 + 事件标记点 + 章节锚刻度 + 指示线 + 拖动 + 播放）。
 *
 * 拖动轨道改 currentTime → worldState computed 自动重算 → 地图人物/疆域/事件回放。
 * 事件标记点：每条历史一个类型色圆点，点击跳到该时刻并聚焦地图——
 * 「哪段历史事多」看直方图，「具体什么事」点标记。
 * 视觉契约（2026-11-22 用户拍板）：现代浅色时间轴，白底轨道、靛蓝游标与胶囊控件。
 * 章节锚刻度（M1）：narrative_time 已设的章节显示为「第N章」小片，点击游标跳到该章
 * 叙事时间——章节轴↔世界轴的桥（docs/reports/world-unified-settings.md §2.4）。
 * 右键菜单：在此时刻记录事件 / 标记章节叙事时间 / 埋伏笔（M3）。
 */
import { ref, computed, onBeforeUnmount, onMounted, watch, nextTick } from 'vue'
import Icon from '../../../components/Icon.vue'
import { useWorld } from '../composables/useWorld'
import { useCanon } from '../composables/useCanon'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import { useFloatingLayer } from '../../../composables/useFloatingLayer'
import { useEscStack } from '../../../composables/useEscStack'
import { shouldReduceMotion } from '../../../shared/utils/motion'
import ArcBand from '../presentation/ArcBand.vue'
import { yearOf, formatTime } from '../engine/timeFormat'
import { fitWindowToContent, buildScaleTicks, formatWindowLabel, assignRows } from '../engine/timelineLayout'
import type { TimelineRange } from '../engine/timelineView'
import { EVENT_TYPE_COLOR, eventDisplayName } from '../engine/eventTemplates'
import { eventInvolvesEntity } from '../engine/eventAssociations'
import type { WorldEvent, ChapterAnchor, Foreshadow } from '../engine/types'

const props = defineProps<{
  /** 当前实体：其相关事件在节点、标签与时长条上同步高亮；不改变游标与视野。 */
  highlightEntityId?: string | null
  /** 未入账事件投影：空心节点只用于预演，不推动正式游标、不进撤销/落盘。 */
  previewEvents?: WorldEvent[]
  previewCompare?: 'overlay' | 'before' | 'after'
}>()

const emit = defineEmits<{
  'focus-event': [ev: WorldEvent]
  'new-event-at': [t: number]
  /** M5：弧线详情「编辑详情」→ WorldView 开伏笔详情抽屉 */
  'edit-foreshadow': [foreshadowId: string]
}>()

const { currentTime, events, setCurrentTime, chapterAnchors, setChapterAnchor, foreshadows, createForeshadow, updateForeshadowTimes, resolveForeshadow, dropForeshadow, deleteForeshadow, loadedBookId, timelineRange, setTimelineRange } =
  useWorld()

const { showToast } = useToast()
const { show: showConfirm } = useConfirmDialog()

/** 空书缺省窗口终点（下限 5 年） */
const maxTime = computed(() =>
  Math.max(events.value.reduce((m, e) => Math.max(m, e.time_end), 0) + 365, 365 * 5),
)

/** 内容时刻全集（事件起止 + 章节锚 + 伏笔埋/收）——自动视野贴合它们 */
const contentTimes = computed(() => {
  const ts: number[] = []
  for (const e of events.value) ts.push(e.time_start, e.time_end)
  // 预演事件只临时扩大可视窗口，便于看到未来/区间外变化；不写 timeline_view。
  if (props.previewCompare !== 'before') {
    for (const e of props.previewEvents || []) ts.push(e.time_start, e.time_end)
  }
  for (const c of chapterAnchors.value) if (c.narrative_time != null) ts.push(c.narrative_time)
  for (const f of foreshadows.value) {
    if (f.world_time_planted != null) ts.push(f.world_time_planted)
    if (f.world_time_resolved != null) ts.push(f.world_time_resolved)
  }
  return ts
})

/** 自动视野：贴合内容 + 边距（旧行为=从创世 0 年铺满，稀疏史书大半是空白带） */
const autoWindow = computed(
  () => fitWindowToContent(contentTimes.value) ?? { start: 0, end: maxTime.value },
)

// ===== 视野窗口：可手动框定起止年份 / Ctrl+滚轮缩放（默认自动贴合内容；按书持久化到服务端 books.timeline_view）=====
// 状态在 useWorld 单例（timelineRange），随 load() 从服务端恢复；localStorage 旧键仅作一次性迁移来源。
/** 滚轮缩放的未落盘窗口（600ms 防抖写回；与 timelineRange 同形，浮点年=日精度） */
const pendingRange = ref<TimelineRange | null>(null)
const effRange = computed(() => pendingRange.value ?? timelineRange.value)
// range 年 → 窗口日计数：[round((start-1)*365), round(end*365))；整数年与旧语义逐日等价
const DAYS_PER_YEAR = 365
const viewStart = computed(() =>
  effRange.value ? Math.round((effRange.value.start - 1) * DAYS_PER_YEAR) : autoWindow.value.start,
)
const viewEnd = computed(() =>
  effRange.value ? Math.round(effRange.value.end * DAYS_PER_YEAR) : autoWindow.value.end,
)
const span = computed(() => Math.max(1, viewEnd.value - viewStart.value))
/** 时刻 → 轨道百分比（窗外夹到缘） */
const pctOf = (t: number) =>
  Math.min(100, Math.max(0, ((t - viewStart.value) / span.value) * 100))
const pct = computed(() => pctOf(currentTime.value))

const rangeForm = ref<{ x: number; y: number; start: string; end: string } | null>(null)

function openRangeForm(e: MouseEvent) {
  rangeForm.value = {
    // 02 期 §3.4：视口夹紧由 placeFloating 接管，这里只存原始锚点（表单是年粒度，
    // 日精度窗口向上取整到覆盖它的整年）
    x: e.clientX,
    y: e.clientY,
    start: String(yearOf(viewStart.value)),
    end: String(yearOf(Math.max(viewStart.value, viewEnd.value - 1))),
  }
}

function applyRange() {
  const f = rangeForm.value
  if (!f) return
  const s = parseInt(f.start, 10)
  const e = parseInt(f.end, 10)
  if (!Number.isFinite(s) || !Number.isFinite(e) || s < 1 || e <= s) {
    showToast('需为整数年份，且终止年大于起始年', 'error')
    return
  }
  pendingRange.value = null
  setTimelineRange({ start: s, end: e })
  // 游标夹进新窗口，防失落到视野外
  if (currentTime.value < viewStart.value || currentTime.value > viewEnd.value) {
    setCurrentTime(Math.min(viewEnd.value, Math.max(viewStart.value, currentTime.value)))
  }
  rangeForm.value = null
}

function resetRange() {
  pendingRange.value = null
  setTimelineRange(null)
  rangeForm.value = null
}

// 外部/落盘的窗口变更生效后，滚轮暂存即作废（同值切换无视觉跳变）
watch(timelineRange, () => {
  pendingRange.value = null
})

/** 手动窗口外的事件数（视野截断提醒，显示在头部） */
const hiddenCount = computed(() =>
  effRange.value
    ? events.value.filter(
        (e) => e.time_start < viewStart.value || e.time_start >= viewEnd.value,
      ).length
    : 0,
)

// ===== 编年展开态（2026-11-23 事件节点式时间长河）：本地 UI 状态，不持久化 =====
// 紧凑态=完整操作面（播放/步进/游标/刻度/视野）；展开态额外露出 ArcBand、章节锚
// chips、更高的轨道与更多事件标签。纯展示开关，不影响任何数据/手势/持久化契约。
const expanded = ref(false)

/** 轨道可操作提示（2026-11-23 拍板）：进页面淡入 3 秒后自动消失，任何操作（按下 / 滚轮）立即消失；纯本地 UI 状态，不落盘。 */
const showHint = ref(false)
let hintTimer: ReturnType<typeof setTimeout> | null = null
onMounted(() => {
  if (shouldReduceMotion()) return
  showHint.value = true
  hintTimer = setTimeout(() => (showHint.value = false), 3200)
})
function dismissHint() {
  if (!showHint.value) return
  showHint.value = false
  if (hintTimer) clearTimeout(hintTimer)
}
onBeforeUnmount(() => {
  if (hintTimer) clearTimeout(hintTimer)
})

// 轨道像素宽（刻度步长 / 标记分行都吃它；ArcBand 同款 ResizeObserver 模式）
const trackRef = ref<HTMLDivElement | null>(null)
const trackWidth = ref(0)
let resizeObs: ResizeObserver | null = null

// 单行时间坞的降行判据（纯 UI）：坞宽不足 WT_NARROW_W（AI 副驾展开 / 小窗）时长河独占第二行。
// 量的是坞本身而不是轨道——量轨道会在「一行 ⇄ 两行」两种排布间来回翻转。
const WT_NARROW_W = 820
const wtRef = ref<HTMLElement | null>(null)
const wtNarrow = ref(false)
let wtObs: ResizeObserver | null = null
let wtRaf: number | null = null

// 事件标记（类型色信标 + 时长条；像素级重叠的纵向分行，保证每枚都可点）。
// 针脚（beacon stem）：信标底垂直虚线扎到基线，消灭「空中悬浮」——同像素列去重
// （同列多事件针脚本就完全共线，只画最靠上行=最长那根）+ 密度闸（事件过密时整体
// 收针，密度由节点与标签自然承载）。纯视觉层：行位/位置与原实现逐字节一致。
const DOT_TOP0 = 2 // 与 CSS .wt-evt 行 0 top 对齐
const DOT_ROW_H = 9 // 与 CSS 行距对齐
const DOT_H = 8 // 与 CSS .wt-evt 尺寸对齐（命中区恒 8px）
const BASELINE_Y = 50 // 与 CSS .wt-baseline（bottom:14px @ 轨道高 64px）对齐
const previewRowOffset = computed(() => props.previewCompare !== 'before' && (props.previewEvents?.length || 0) > 0 ? 10 : 0)
/** 视野外的预演事件按侧归并：每侧只留一枚带方向的边缘标记，标题列出全部窗外条目。 */
const previewEdgeMarkers = computed(() => {
  const sides: Record<'before' | 'after', WorldEvent[]> = { before: [], after: [] }
  for (const e of props.previewEvents || []) {
    if (e.time_start < viewStart.value) sides.before.push(e)
    else if (e.time_start >= viewEnd.value) sides.after.push(e)
  }
  return (['before', 'after'] as const)
    .filter((side) => sides[side].length > 0)
    .map((side) => ({
      side,
      count: sides[side].length,
      title: `${side === 'before' ? '视野之前' : '视野之后'}还有 ${sides[side].length} 笔未入账预演：${sides[side].map((e) => `${eventDisplayName(e)} · ${formatTime(e.time_start)}`).join('；')}`,
    }))
})
const previewDots = computed(() => {
  if (props.previewCompare === 'before') return []
  return (props.previewEvents || [])
    // 窗外的交给边缘标记；窗内的照常画空心节点（窗外若硬夹到边缘会与真实节点混淆）
    .filter((e) => e.time_start >= viewStart.value && e.time_start < viewEnd.value)
    .map((e) => ({
      ev: e,
      left: pctOf(e.time_start),
      right: pctOf(Math.max(e.time_end, e.time_start)),
      isSpan: e.time_end > e.time_start,
      color: EVENT_TYPE_COLOR[e.event_type] || 'var(--accent-500)',
      label: eventDisplayName(e),
    }))
})
const STEM_DENSITY_MAX = 48
const STEM_MIN_GAP_PX = 6

const relatedEventIds = computed(() => {
  const id = props.highlightEntityId
  if (!id) return new Set<string>()
  return new Set(events.value.filter((ev) => eventInvolvesEntity(ev, id)).map((ev) => ev.id))
})
const relatedEventCount = computed(() => relatedEventIds.value.size)

const inWinDots = computed(() => {
  const inWin = events.value
    .filter((e) => e.time_start >= viewStart.value && e.time_start < viewEnd.value)
    .map((e) => ({
      ev: e,
      left: pctOf(e.time_start),
      right: pctOf(Math.max(e.time_end, e.time_start)),
      isSpan: e.time_end > e.time_start,
      color: EVENT_TYPE_COLOR[e.event_type] || 'var(--text-muted)',
      label: eventDisplayName(e),
      related: relatedEventIds.value.has(e.id),
    }))
  const w = trackWidth.value || 900
  const rows = assignRows(inWin.map((d) => (d.left / 100) * w), 8, 3)
  return inWin.map((d, i) => ({ ...d, row: rows[i] }))
})

/** 针脚密度闸：窗内事件过多或像素中位邻距过窄 → 收针（防「栅栏条形码」） */
const stemsOn = computed(() => {
  const dots = inWinDots.value
  if (dots.length > STEM_DENSITY_MAX) return false
  const pxs = dots
    .map((d) => (d.left / 100) * (trackWidth.value || 900))
    .sort((a, b) => a - b)
  const gaps: number[] = []
  for (let i = 1; i < pxs.length; i++) gaps.push(pxs[i] - pxs[i - 1])
  gaps.sort((a, b) => a - b)
  const med = gaps.length ? gaps[Math.floor(gaps.length / 2)] : Infinity
  return med >= STEM_MIN_GAP_PX
})

const eventDots = computed(() => {
  const w = trackWidth.value || 900
  const colMinRow = new Map<number, number>()
  if (stemsOn.value) {
    for (const d of inWinDots.value) {
      const col = Math.round(((d.left / 100) * w) / 3)
      const prev = colMinRow.get(col)
      if (prev === undefined || d.row < prev) colMinRow.set(col, d.row)
    }
  }
  return inWinDots.value.map((d) => {
    const col = Math.round(((d.left / 100) * w) / 3)
    const dotBottom = DOT_TOP0 + previewRowOffset.value + d.row * DOT_ROW_H + DOT_H
    return {
      ...d,
      stem: stemsOn.value && colMinRow.get(col) === d.row,
      stemTop: dotBottom,
      stemH: Math.max(0, BASELINE_Y - dotBottom),
      // 信标同色光晕（hex 色追加 alpha8；非 hex 兜底色不吃光晕）
      glow: /^#[0-9a-fA-F]{6}$/.test(d.color)
        ? `0 0 0 2.5px ${d.color}30, 0 0 9px 1px ${d.color}4d`
        : 'none',
    }
  })
})

function dotTitle(d: (typeof eventDots.value)[number]): string {
  const timePart = d.isSpan
    ? `${formatTime(d.ev.time_start)} → ${formatTime(d.ev.time_end)}`
    : formatTime(d.ev.time_start)
  const note = (d.ev.note || '').trim().slice(0, 40)
  return `${d.label} · ${timePart}${note ? '\n' + note : ''}`
}

function onDotClick(ev: WorldEvent) {
  setCurrentTime(ev.time_start)
  emit('focus-event', ev)
}

// ===== 事件标签（事件节点式时间长河，2026-11-23）：从 inWinDots/eventDots 派生少量不重叠标签 =====
// 紧凑态约 2-3 枚、展开态约 6-8 枚；同一标签带内贪心横向占位（宁缺毋滥，不抬高避让），
// 点击与事件点同走 onDotClick；边缘整体夹进轨道防裁切。响应 trackWidth / viewStart /
// viewEnd / expanded（前三者经 eventDots 的 pctOf 链、后者经 cap），纯派生无本地状态。
const LABEL_CJK_W = 12 // 12px 字号下 CJK 字宽估算（含字距余量）
const LABEL_PAD = 10 // chip 左右内边距合计
const LABEL_GAP = 8 // 相邻标签最小间隙
const LABEL_TOP = 34 // 标签带 top（事件分行区之下、基线之上；展开态轨道更高同样适用）
const CURSOR_GAP = 6 // 标签与此刻游标线之间留的空隙
const eventLabels = computed(() => {
  const w = trackWidth.value || 900
  const cap = expanded.value ? 8 : 3
  const dots = [...eventDots.value].sort(
    (a, b) => Number(b.related) - Number(a.related) || a.ev.time_start - b.ev.time_start,
  )
  const out: { ev: WorldEvent; leftPx: number; topPx: number; label: string; title: string; related: boolean }[] = []
  let cursorPx = 0 // 标签带内下一枚可占用的最左像素
  for (const d of dots) {
    if (out.length >= cap) break
    const text = d.label.length > 6 ? d.label.slice(0, 5) + '…' : d.label
    const estW = text.length * LABEL_CJK_W + LABEL_PAD
    const anchor = (d.left / 100) * w
    // 边缘防裁切：标签盒整体夹进轨道（左右各留 2px 呼吸）
    let left = Math.min(Math.max(anchor - estW / 2, 2), Math.max(2, w - estW - 2))
    // 避让此刻游标（2026-11-23 视觉方案）：标签不骑在游标线上——游标落在标签右半则标签左移，反之右移
    const cx = (pct.value / 100) * w
    if (cx > left - CURSOR_GAP && cx < left + estW + CURSOR_GAP) {
      left = cx > left + estW / 2 ? cx - estW - CURSOR_GAP : cx + CURSOR_GAP
      left = Math.min(Math.max(left, 2), Math.max(2, w - estW - 2))
    }
    if (left < cursorPx) continue // 与前一枚重叠 → 让位（不硬塞）
    left = Math.max(left, cursorPx)
    cursorPx = left + estW + LABEL_GAP
    out.push({ ev: d.ev, leftPx: left, topPx: LABEL_TOP + previewRowOffset.value, label: text, title: dotTitle(d), related: d.related })
  }
  return out
})

// ===== 上/下一事件步进（稀疏史书的主导航：事件聚簇间跳跃，不用扫空白带）=====
const eventTimesInView = computed(() => {
  const ts = new Set<number>()
  for (const e of events.value) {
    if (e.time_start >= viewStart.value && e.time_start < viewEnd.value) ts.add(e.time_start)
  }
  return [...ts].sort((a, b) => a - b)
})
const hasPrevEvent = computed(() => eventTimesInView.value.some((t) => t < currentTime.value - 1e-6))
const hasNextEvent = computed(() => eventTimesInView.value.some((t) => t > currentTime.value + 1e-6))

function stepEvent(dir: 1 | -1) {
  const cur = currentTime.value
  const ts = eventTimesInView.value
  let target: number | undefined
  if (dir === 1) {
    target = ts.find((t) => t > cur + 1e-6)
  } else {
    for (let i = ts.length - 1; i >= 0; i--) {
      if (ts[i] < cur - 1e-6) {
        target = ts[i]
        break
      }
    }
  }
  if (target != null) setCurrentTime(target)
}

// 刻度（年/月/日三档自动降档：>3年窗年档、>62天月档、否则日档；步长按像素宽自适应）
const ticks = computed(() =>
  buildScaleTicks(viewStart.value, viewEnd.value, trackWidth.value || 900).map((tk) => ({
    pct: pctOf(tk.t),
    label: tk.label,
    major: tk.major,
  })),
)

/** 头部视野文案（≥1年「第 X–Y 年」；亚年出月/日粒度） */
const windowLabel = computed(() => formatWindowLabel(viewStart.value, viewEnd.value))

// 拖动（rAF 节流）+ 悬停预览（不拖动时淡线 + 时刻气泡跟随）
// 手势分工（2026-09-02 平移轮）：轨道拖拽=平移视野窗口（>4px 阈值，未达阈值=点击定位游标）；
// 游标柄拖拽=拖动游标。缩放后窗口比内容窄时没有平移手段曾是死路（用户实测）。
const dragging = ref(false)
const panning = ref(false)
const hoverT = ref<number | null>(null)
let rafId: number | null = null
let panState: { id: number; x: number; start: number; end: number; moved: boolean } | null = null

function posToTime(clientX: number): number {
  const el = trackRef.value
  if (!el) return 0
  const r = el.getBoundingClientRect()
  const p = Math.min(1, Math.max(0, (clientX - r.left) / r.width))
  return Math.round(viewStart.value + p * span.value)
}
function scheduleSet(t: number) {
  if (rafId !== null) return
  rafId = requestAnimationFrame(() => {
    rafId = null
    setCurrentTime(t)
  })
}
function onDown(e: PointerEvent) {
  if (e.button !== 0) return
  dismissHint()
  ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
  // 不立即动游标——先记下起点，等移动阈值判定「平移 vs 点击」
  panState = { id: e.pointerId, x: e.clientX, start: viewStart.value, end: viewEnd.value, moved: false }
}
// 游标柄按下：进入游标拖拽（stopPropagation 防被轨道判成平移）
function onCursorDown(e: PointerEvent) {
  if (e.button !== 0) return
  e.stopPropagation()
  dragging.value = true
  trackRef.value?.setPointerCapture?.(e.pointerId)
  scheduleSet(posToTime(e.clientX))
}
function onMove(e: PointerEvent) {
  if (dragging.value) {
    scheduleSet(posToTime(e.clientX))
    return
  }
  const ps = panState
  if (ps && e.pointerId === ps.id) {
    const dx = e.clientX - ps.x
    if (!ps.moved && Math.abs(dx) < 4) return // 阈值内=仍是点击候选
    ps.moved = true
    panning.value = true
    hoverT.value = null
    // 拖动内容跟随指针：右拖=窗口向过去移（映射惯例）
    const w = trackRef.value?.getBoundingClientRect().width || 1
    const spanD = ps.end - ps.start
    let ns = Math.round(ps.start - (dx / w) * spanD)
    let ne = ns + spanD
    if (ns < 0) {
      ns = 0
      ne = spanD // 触底保跨度（与 fitWindowToContent 同规约）
    }
    pendingRange.value = { start: 1 + ns / DAYS_PER_YEAR, end: ne / DAYS_PER_YEAR }
    return
  }
  hoverT.value = posToTime(e.clientX)
}
function onUp(e: PointerEvent) {
  if (dragging.value) {
    dragging.value = false
    return
  }
  const ps = panState
  if (!ps || e.pointerId !== ps.id) return
  panState = null
  if (ps.moved) {
    panning.value = false
    scheduleZoomCommit() // 复用防抖落盘 + 游标夹窗
  } else {
    setCurrentTime(posToTime(e.clientX)) // 未过阈值=点击定位游标
  }
}
function onLeave() {
  hoverT.value = null
}

// Ctrl/Cmd+滚轮缩放视野（以悬停点为锚，日精度；普通滚轮不劫持，留给页面滚动）
// 窗口以浮点年持久化（日计数 = [round((start-1)*365), round(end*365))），600ms 防抖落盘；
// 缩到比自动视野还宽 = 回自动。最小窗口 7 天（再窄日刻度也无信息增量）。
const MIN_SPAN_DAYS = 7
let zoomTimer: ReturnType<typeof setTimeout> | null = null

function onWheel(e: WheelEvent) {
  dismissHint()
  if (!e.ctrlKey && !e.metaKey) return
  e.preventDefault()
  const autoSpan = autoWindow.value.end - autoWindow.value.start
  const factor = e.deltaY > 0 ? 1.3 : 1 / 1.3
  const newSpan = span.value * factor
  if (newSpan >= autoSpan * 0.98 && e.deltaY > 0) {
    // 缩到比内容贴合窗还宽 → 「恢复自动」手势
    if (timelineRange.value || pendingRange.value) {
      pendingRange.value = null
      scheduleZoomCommit()
    }
    return
  }
  const clampedSpan = Math.max(MIN_SPAN_DAYS, newSpan)
  const anchor = posToTime(e.clientX)
  const frac = Math.min(1, Math.max(0, (anchor - viewStart.value) / span.value))
  const ns = Math.max(0, Math.round(anchor - frac * clampedSpan))
  const ne = Math.round(ns + clampedSpan)
  pendingRange.value = { start: 1 + ns / DAYS_PER_YEAR, end: ne / DAYS_PER_YEAR }
  scheduleZoomCommit()
}

function scheduleZoomCommit() {
  if (zoomTimer) clearTimeout(zoomTimer)
  const timerBookId = loadedBookId.value
  zoomTimer = setTimeout(() => {
    zoomTimer = null
    if (timerBookId !== loadedBookId.value) return // 旧书防抖不得写入新书
    const p = pendingRange.value
    if (!p && !timelineRange.value) return // 双 null 不发空写
    setTimelineRange(p)
    // 游标夹进落定后的窗口
    const t = currentTime.value
    if (t < viewStart.value || t > viewEnd.value) {
      setCurrentTime(Math.min(viewEnd.value, Math.max(viewStart.value, t)))
    }
  }, 600)
}

/** 切书统一取消旧手势、播放与防抖；不能只靠 timelineRange 值变化触发清理。 */
watch(loadedBookId, (id, previous) => {
  if (!id || id === previous) return
  if (zoomTimer) clearTimeout(zoomTimer)
  zoomTimer = null
  if (rafId !== null) cancelAnimationFrame(rafId)
  rafId = null
  if (animTimer) clearTimeout(animTimer)
  animTimer = null
  pendingRange.value = null
  panState = null
  dragging.value = false
  panning.value = false
  hoverT.value = null
  trackAnim.value = false
  rangeForm.value = null
  zoomMenu.value = false
  stopPlayback()
})

// ===== 快捷视界胶囊（以游标为中心展开；点击低频走 setTimelineRange 立即落盘——与「框定视野」表单同路径）=====
type ZoomPreset = 'd7' | 'd30' | 'y1' | 'all'
const PRESETS: { key: ZoomPreset; label: string; days: number | null }[] = [
  { key: 'd7', label: '7天', days: 7 },
  { key: 'd30', label: '30天', days: 30 },
  { key: 'y1', label: '1年', days: 365 },
  { key: 'all', label: '全局', days: null },
]
/** 预设切换的平滑过渡窗（380ms 后自动摘除；任何按压/滚轮经 capture 即时摘除，平移缩放手感零污染） */
const trackAnim = ref(false)
let animTimer: ReturnType<typeof setTimeout> | null = null
function killAnim() {
  if (!trackAnim.value && !animTimer) return
  trackAnim.value = false
  if (animTimer) {
    clearTimeout(animTimer)
    animTimer = null
  }
}
const activePreset = computed<ZoomPreset | null>(() => {
  if (!effRange.value) return 'all'
  const s = span.value
  if (Math.abs(s - 7) < 1) return 'd7'
  if (Math.abs(s - 30) < 2) return 'd30'
  if (Math.abs(s - 365) < 8) return 'y1'
  return null
})
/** 紧凑态视界菜单（纯 UI 状态）：预设组收进「当前跨度 ▴」弹层，展开态平铺不收。
 *  副作用：仅本组件本地 ref，不触碰 timeline_view 持久化（落盘仍只经 applyPreset）。 */
const zoomMenu = ref(false)
const zoomTriggerRef = ref<HTMLButtonElement | null>(null)
/** 触发钮文案：命中预设给预设名；手动窗给实际跨度；自动窗=全局 */
const zoomTriggerLabel = computed(() => {
  const preset = PRESETS.find((p) => p.key === activePreset.value)
  return preset ? preset.label : effRange.value ? windowLabel.value : '全局'
})
function closeZoomMenu(refocus = false) {
  if (!zoomMenu.value) return
  zoomMenu.value = false
  if (refocus) void nextTick(() => zoomTriggerRef.value?.focus())
}
// 切到编年展开态时预设组改为平铺，弹层随之收起
watch(expanded, () => {
  zoomMenu.value = false
})
function applyPreset(days: number | null) {
  closeZoomMenu(true)
  if (days == null) {
    setTimelineRange(null) // 与「缩到最宽即回自动」滚轮手势同语义
  } else {
    // 以游标时刻为中心展开（游标=作者正在端详的时刻，居中不丢焦）；触 0 保跨度
    const ns = Math.max(0, Math.round(currentTime.value - days / 2))
    const ne = ns + days
    setTimelineRange({ start: 1 + ns / DAYS_PER_YEAR, end: ne / DAYS_PER_YEAR })
    // 游标夹窗（中心展开恒在窗内；防御性同 applyRange）
    if (currentTime.value < viewStart.value || currentTime.value > viewEnd.value) {
      setCurrentTime(Math.min(viewEnd.value, Math.max(viewStart.value, currentTime.value)))
    }
  }
  killAnim()
  trackAnim.value = true
  animTimer = setTimeout(killAnim, 380)
}
onBeforeUnmount(() => {
  if (animTimer) clearTimeout(animTimer)
})

// 播放（~6s 播完窗口全程，到尾循环回窗口起点；窄窗放慢到每天一帧，防日级窗口频闪）
const playing = ref(false)
let timer: ReturnType<typeof setInterval> | null = null
function stopPlayback() {
  playing.value = false
  if (timer) clearInterval(timer)
  timer = null
}
function togglePlay() {
  if (playing.value) {
    stopPlayback()
    return
  }
  playing.value = true
  if (playing.value) {
    const step = Math.max(1, Math.ceil(span.value / 360))
    const interval = Math.max(16, Math.round(6000 / (span.value / step)))
    timer = setInterval(() => {
      if (currentTime.value >= viewEnd.value || currentTime.value < viewStart.value)
        setCurrentTime(viewStart.value)
      else setCurrentTime(Math.min(viewEnd.value, currentTime.value + step))
    }, interval)
  }
}
onBeforeUnmount(() => {
  stopPlayback()
  if (rafId !== null) cancelAnimationFrame(rafId)
  // 组件卸载体感：滚轮缩放暂存立即落盘，不丢最后一次手势
  if (zoomTimer) {
    clearTimeout(zoomTimer)
    zoomTimer = null
    if (pendingRange.value || timelineRange.value) setTimelineRange(pendingRange.value)
  }
  resizeObs?.disconnect()
  wtObs?.disconnect()
  if (wtRaf !== null) cancelAnimationFrame(wtRaf)
  window.removeEventListener('mousedown', onGlobalMousedown)
})

// ===== 章节锚刻度层（M1：章节轴↔世界轴的桥）=====

const anchoredChapters = computed(() =>
  chapterAnchors.value.filter(
    (c) =>
      c.narrative_time != null &&
      c.narrative_time >= viewStart.value &&
      c.narrative_time < viewEnd.value,
  ),
)

// ===== C3 揭示投影：真相条目的 expected_reveal_chapter 挂到章节锚刻度（朱点） =====
const { nodes: canonNodes, ensureLoaded: ensureCanon } = useCanon()
watch(
  loadedBookId,
  (id) => { if (id) void ensureCanon(id) },
  { immediate: true },
)
const revealMarksByChapter = computed(() => {
  const by: Record<number, { id: string; label: string; plan: string }[]> = {}
  for (const n of canonNodes.value || []) {
    const ch = n.expected_reveal_chapter
    if (ch && ch > 0) {
      ;(by[ch] ||= []).push({ id: n.id, label: n.label, plan: (n.reveal_plan || '').slice(0, 60) })
    }
  }
  return by
})

function onChapterChipClick(c: ChapterAnchor) {
  if (c.narrative_time != null) setCurrentTime(c.narrative_time)
}

// 章节片横向重叠时纵向分行（按标签长度估算片宽，最多 3 行；密集叙事不再糊成一坨）
const chapterChips = computed(() => {
  const list = anchoredChapters.value.map((c) => ({
    c,
    left: pctOf(c.narrative_time!),
    reveals: revealMarksByChapter.value[c.chapter_number] || [],
  }))
  const w = trackWidth.value || 900
  const widths = list.map(
    (d) => String(d.c.chapter_number).length * 7 + 24 + d.reveals.length * 8,
  )
  const rows = assignRows(
    list.map((d) => (d.left / 100) * w),
    widths,
    3,
  )
  return list.map((d, i) => ({ ...d, row: rows[i] }))
})
const chapterRows = computed(() => chapterChips.value.reduce((m, d) => Math.max(m, d.row + 1), 1))

// ===== 年份关键帧（保留轻量状态反馈，不再叠加章节闪现装饰）=====
const nowKey = ref(0)
let lastYear = 0
watch(currentTime, (t) => {
  const y = yearOf(t)
  if (lastYear && y !== lastYear) nowKey.value++
  lastYear = y
})

// ===== 右键菜单：在此时刻 记录事件 / 标记章节叙事时间 =====

const ctxMenu = ref<{ x: number; y: number; t: number } | null>(null)
const showAnchorPicker = ref(false)

function onTrackContext(e: MouseEvent) {
  e.preventDefault()
  ctxMenu.value = { x: e.clientX, y: e.clientY, t: posToTime(e.clientX) }
  showAnchorPicker.value = false
}

function onGlobalMousedown(e: MouseEvent) {
  // 点击菜单外部关闭（菜单/弹层自身 stop mousedown）
  const el = e.target as HTMLElement
  // 视界菜单：弹层与触发钮同属 .wt-zooms，点在其外即收（不抢焦点）
  if (zoomMenu.value && !el.closest('.wt-zooms')) closeZoomMenu()
  if (!ctxMenu.value && !fsForm.value && !arcDetail.value && !rangeForm.value) return
  if (
    !el.closest('.wt-ctx') &&
    !el.closest('.wt-fs') &&
    !el.closest('.wt-arc') &&
    !el.closest('.wt-range')
  ) {
    closeCtx()
    fsForm.value = null
    arcDetail.value = null
    rangeForm.value = null
  }
}

function closeCtx() {
  ctxMenu.value = null
  showAnchorPicker.value = false
}

function ctxNewEvent() {
  if (!ctxMenu.value) return
  emit('new-event-at', ctxMenu.value.t)
  closeCtx()
}

function ctxForeshadow() {
  if (!ctxMenu.value) return
  const { x, y, t } = ctxMenu.value
  closeCtx()
  openForeshadowForm(t, x, y)
}

function ctxAnchor() {
  showAnchorPicker.value = true
}

async function pickChapter(ch: ChapterAnchor) {
  if (!ctxMenu.value) return
  await setChapterAnchor(ch.id, ctxMenu.value.t)
  closeCtx()
}

// ===== 伏笔弧线带（M3）=====

const onlyOpen = ref(false)
const openCount = computed(
  () => foreshadows.value.filter((f) => f.status === 'open' && f.world_time_planted != null).length,
)
const hasPlaced = computed(
  () => foreshadows.value.some((f) => f.status !== 'dropped' && f.world_time_planted != null),
)

async function onUpdateTimes(
  id: string,
  patch: { world_time_planted?: number; world_time_resolved?: number },
) {
  if (!loadedBookId.value) return
  await updateForeshadowTimes(loadedBookId.value, id, patch)
}

// 埋伏笔内联表单（时间轴右键 → 落右键时刻）
const fsForm = ref<{ x: number; y: number; t: number; content: string; entryType: string } | null>(null)

function openForeshadowForm(t: number, x: number, y: number) {
  fsForm.value = { x, y, t, content: '', entryType: 'foreshadow' }
}

async function submitForeshadow() {
  const f = fsForm.value
  if (!f || !f.content.trim() || !loadedBookId.value) return
  await createForeshadow(loadedBookId.value, {
    content: f.content.trim(),
    entryType: f.entryType,
    planted: f.t,
  })
  fsForm.value = null
  showToast('伏笔已埋——回收时机可后补（拖弧线端点）', 'success')
}

// 弧线详情弹层
const arcDetail = ref<{ f: Foreshadow; x: number; y: number } | null>(null)

// ===== 02 期 §3.4：四弹层统一接 placeFloating（点锚、向上优先+翻转+视口夹紧）+ Esc 栈 =====
// 归位决定（§3.2）：弹层保持页内 DOM、不 teleport、z:800 保留——隔离上下文内层级序正确。
const escStack = useEscStack()

const ctxEl = ref<HTMLElement | null>(null)
const fsEl = ref<HTMLElement | null>(null)
const arcEl = ref<HTMLElement | null>(null)
const rangeEl = ref<HTMLElement | null>(null)

/** 实测尺寸优先（内容行数影响高度），未挂载时用设计兜底包围盒（§3.4） */
function measuredSize(el: HTMLElement | null, fallback: { width: number; height: number }) {
  if (el && el.offsetWidth > 0 && el.offsetHeight > 0) return { width: el.offsetWidth, height: el.offsetHeight }
  return fallback
}
const ctxSize = computed(() => measuredSize(ctxEl.value, { width: 240, height: 320 }))
const fsSize = computed(() => measuredSize(fsEl.value, { width: 280, height: 230 }))
const arcSize = computed(() => measuredSize(arcEl.value, { width: 260, height: 240 }))
const rangeSize = computed(() => measuredSize(rangeEl.value, { width: 236, height: 210 }))

// 时间轴贴视口底缘，向上展开是自然方向；flip 保险朝上空间不足时落下方
const WT_FLOAT_PLACEMENT = { gap: 8, margin: 8, prefer: 'above' as const, flip: true, align: 'start' as const }

const ctxLayer = useFloatingLayer({
  anchor: () => (ctxMenu.value ? { x: ctxMenu.value.x, y: ctxMenu.value.y } : null),
  size: ctxSize,
  placement: WT_FLOAT_PLACEMENT,
  open: computed(() => !!ctxMenu.value),
})
const fsLayer = useFloatingLayer({
  anchor: () => (fsForm.value ? { x: fsForm.value.x, y: fsForm.value.y } : null),
  size: fsSize,
  placement: WT_FLOAT_PLACEMENT,
  open: computed(() => !!fsForm.value),
})
const arcLayer = useFloatingLayer({
  anchor: () => (arcDetail.value ? { x: arcDetail.value.x, y: arcDetail.value.y } : null),
  size: arcSize,
  placement: WT_FLOAT_PLACEMENT,
  open: computed(() => !!arcDetail.value),
})
const rangeLayer = useFloatingLayer({
  anchor: () => (rangeForm.value ? { x: rangeForm.value.x, y: rangeForm.value.y } : null),
  size: rangeSize,
  placement: WT_FLOAT_PLACEMENT,
  open: computed(() => !!rangeForm.value),
})
const { pos: ctxPos, maxHeight: ctxMaxH } = ctxLayer
const { pos: fsPos, maxHeight: fsMaxH } = fsLayer
const { pos: arcPos, maxHeight: arcMaxH } = arcLayer
const { pos: rangePos, maxHeight: rangeMaxH } = rangeLayer

// Esc 栈：打开时入栈（一次 Esc 只关栈顶一层），关闭时摘除（幂等）。wt-ctx 首次获得 Esc 关闭能力
let ctxEscId: symbol | undefined
watch(ctxMenu, (v) => {
  if (v && !ctxEscId) ctxEscId = escStack.push(closeCtx, 'wt-ctx')
  else if (!v && ctxEscId) {
    escStack.remove(ctxEscId)
    ctxEscId = undefined
  }
})
let fsEscId: symbol | undefined
watch(fsForm, (v) => {
  if (v && !fsEscId) fsEscId = escStack.push(() => (fsForm.value = null), 'wt-fs')
  else if (!v && fsEscId) {
    escStack.remove(fsEscId)
    fsEscId = undefined
  }
})
let arcEscId: symbol | undefined
watch(arcDetail, (v) => {
  if (v && !arcEscId) arcEscId = escStack.push(() => (arcDetail.value = null), 'wt-arc')
  else if (!v && arcEscId) {
    escStack.remove(arcEscId)
    arcEscId = undefined
  }
})
let rangeEscId: symbol | undefined
watch(rangeForm, (v) => {
  if (v && !rangeEscId) rangeEscId = escStack.push(() => (rangeForm.value = null), 'wt-range')
  else if (!v && rangeEscId) {
    escStack.remove(rangeEscId)
    rangeEscId = undefined
  }
})

// v-if 挂载后用实测尺寸重算一次（首帧用兜底包围盒）；同层内换锚（再右键他处）也经此重算
watch([ctxMenu, fsForm, arcDetail, rangeForm], () => {
  nextTick(() => {
    if (ctxMenu.value) ctxLayer.recalc()
    if (fsForm.value) fsLayer.recalc()
    if (arcDetail.value) arcLayer.recalc()
    if (rangeForm.value) rangeLayer.recalc()
  })
})

async function onArcResolve() {
  const d = arcDetail.value
  if (!d || !loadedBookId.value) return
  await resolveForeshadow(loadedBookId.value, d.f.id, currentTime.value)
  showToast(`已在 ${formatTime(currentTime.value)} 回收`, 'success')
  arcDetail.value = null
}

async function onArcDrop() {
  const d = arcDetail.value
  if (!d || !loadedBookId.value) return
  await dropForeshadow(loadedBookId.value, d.f.id)
  arcDetail.value = null
}

async function onArcDelete() {
  const d = arcDetail.value
  if (!d || !loadedBookId.value) return
  const ok = await showConfirm({
    title: '删除伏笔',
    message: `确定删除「${d.f.content.slice(0, 24)}」吗？（Ctrl+Z 可撤销）`,
    confirmText: '删除',
  })
  if (!ok) return
  await deleteForeshadow(loadedBookId.value, d.f.id)
  arcDetail.value = null
}

onMounted(() => {
  window.addEventListener('mousedown', onGlobalMousedown)
  if (trackRef.value) {
    resizeObs = new ResizeObserver((entries) => {
      trackWidth.value = entries[0].contentRect.width
    })
    resizeObs.observe(trackRef.value)
  }
  if (wtRef.value) {
    wtObs = new ResizeObserver((entries) => {
      const narrow = entries[0].contentRect.width < WT_NARROW_W
      if (narrow === wtNarrow.value) return
      // 警示：不在观察回调里同步改布局——降行会反过来改轨道宽度，同一帧再触发另一个
      // ResizeObserver，Chromium 会报「loop completed with undelivered notifications」；推迟一帧落定。
      if (wtRaf !== null) cancelAnimationFrame(wtRaf)
      wtRaf = requestAnimationFrame(() => {
        wtRaf = null
        wtNarrow.value = narrow
      })
    })
    wtObs.observe(wtRef.value)
  }
})
</script>

<template>
  <div ref="wtRef" class="wt" :class="{ 'is-expanded': expanded }" :data-narrow="wtNarrow ? '' : null">
    <div class="wt-head">
      <div class="wt-nav">
        <button
          class="wt-step"
          title="上一事件"
          :disabled="!hasPrevEvent"
          @click="stepEvent(-1)"
        >
          <Icon name="chevron-left" :size="12" />
        </button>
        <button
          class="wt-play"
          :class="{ playing }"
          :title="playing ? '暂停' : '播放世界演变'"
          @click="togglePlay"
        >
          <Icon :name="playing ? 'pause' : 'play'" :size="13" />
        </button>
        <button
          class="wt-step"
          title="下一事件"
          :disabled="!hasNextEvent"
          @click="stepEvent(1)"
        >
          <Icon name="chevron-right" :size="12" />
        </button>
      </div>
      <!-- 此刻块（单行时间坞的左锚）：此刻 → 日期 → 视野注脚；相关事件徽标随「此刻」同行 -->
      <div class="wt-now-wrap">
        <span class="wt-now-label">
          此刻
          <span v-if="highlightEntityId" class="wt-related" title="只高亮与当前实体有关的事件，不改变此刻与视野">
            相关事件 {{ relatedEventCount }}
          </span>
        </span>
        <div :key="nowKey" class="wt-now">{{ formatTime(currentTime) }}</div>
        <!-- 视野注脚兼视野窗口入口：事件数 · 窗口 · 窗外（点击框定起止年份） -->
        <button
          class="wt-meta"
          :class="{ manual: effRange }"
          title="视野窗口：点击框定起止年份；拖拽轨道平移；Ctrl+滚轮缩放（可精确到日）；缩到最宽即回自动"
          @click="openRangeForm"
        >
          {{ events.length }} 事件 · {{ windowLabel }}
          <template v-if="effRange && hiddenCount"> · 窗外 {{ hiddenCount }}</template>
        </button>
      </div>
      <!-- 悬空伏笔过滤只作用于展开态的弧线带：紧凑态不占位 -->
      <button
        v-if="expanded && openCount"
        class="wt-open-badge"
        :class="{ active: onlyOpen }"
        :title="onlyOpen ? '显示全部弧线' : '只看悬空伏笔'"
        @click="onlyOpen = !onlyOpen"
      >
        悬空伏笔 {{ openCount }}
      </button>
      <!-- 快捷视界（以游标为中心的跨度预设；全局=回自动视野）：
           紧凑态收成一枚「当前跨度 ▴」菜单钮，展开态平铺为分段组。同一组按钮，落盘路径不变。 -->
      <div
        class="wt-zooms"
        :class="{ 'is-open': zoomMenu }"
        role="group"
        aria-label="快捷视界"
      >
        <button
          ref="zoomTriggerRef"
          type="button"
          class="wt-zoom-trigger"
          :class="{ manual: effRange && !activePreset }"
          :aria-expanded="zoomMenu"
          title="快捷视界：以此刻为中心展开到 7 天 / 30 天 / 1 年，或回到全局"
          @click="zoomMenu = !zoomMenu"
        >
          {{ zoomTriggerLabel }}<Icon name="chevron-up" :size="10" />
        </button>
        <div class="wt-zoom-list" @keydown.esc.stop="closeZoomMenu(true)">
          <button
            v-for="p in PRESETS"
            :key="p.key"
            class="wt-zoom"
            :class="{ active: activePreset === p.key }"
            :title="p.days == null ? '回到自动全局视野' : `以游标时刻为中心展开到${p.label}`"
            @click="applyPreset(p.days)"
          >{{ p.label }}</button>
        </div>
      </div>
      <!-- 编年视图切换（2026-11-23 拍板）：并排的「紧凑｜编年」两枚，一眼看出有两种看法与当前是哪一种 -->
      <div class="wt-seg" role="group" aria-label="时间坞视图">
        <button
          class="wt-seg-btn"
          :class="{ active: !expanded }"
          :aria-pressed="!expanded"
          title="紧凑轨道：一行看此刻与前后"
          @click="expanded = false"
        >紧凑</button>
        <button
          class="wt-seg-btn"
          :class="{ active: expanded }"
          :aria-pressed="expanded"
          title="展开编年长河：伏笔弧线、章节锚与更多事件标签"
          @click="expanded = true"
        >编年</button>
      </div>
    </div>

    <!-- 伏笔弧线带（M3：plant→payoff 弧线，悬空渐隐；拖端点改锚）——仅展开态 -->
    <ArcBand
      v-if="expanded && hasPlaced"
      :foreshadows="foreshadows"
      :min-time="viewStart"
      :max-time="viewEnd"
      :only-open="onlyOpen"
      @arc-click="(f, at) => (arcDetail = { f, x: at.x, y: at.y })"
      @update-times="onUpdateTimes"
    />
    <!-- 章节锚刻度层（第N章 ↔ 世界时间，点击跳该章叙事时间）——仅展开态 -->
    <div
      v-if="expanded && chapterChips.length"
      class="wt-chapters"
      :style="{ height: chapterRows * 15 + 1 + 'px' }"
    >
      <div
        v-for="d in chapterChips"
        :key="d.c.id"
        class="wt-chap-wrap"
        :class="{ base: d.row === chapterRows - 1 }"
        :style="{ left: d.left + '%', top: d.row * 15 + 'px' }"
      >
        <button
          class="wt-chap"
          :title="`${d.c.chapter_name || '第' + d.c.chapter_number + '章'} · ${formatTime(d.c.narrative_time!)}`"
          @click="onChapterChipClick(d.c)"
        >
          {{ d.c.chapter_number }}章
          <!-- C3 揭示投影：该章预期揭示的真相（朱点，悬停看条目与计划） -->
          <span
            v-for="r in d.reveals"
            :key="r.id"
            class="wt-reveal"
            :title="`◉ 揭示：${r.label}${r.plan ? ' · ' + r.plan : ''}`"
          >◉</span>
        </button>
      </div>
    </div>
    <div
      ref="trackRef"
      class="wt-track"
      :class="{ panning, anim: trackAnim }"
      @pointerdown="onDown"
      @pointerdown.capture="killAnim"
      @pointermove="onMove"
      @pointerup="onUp"
      @pointercancel="onUp"
      @pointerleave="onLeave"
      @contextmenu="onTrackContext"
      @wheel="onWheel"
      @wheel.capture="killAnim"
    >
      <div class="wt-baseline"></div>
      <!-- 未入账事件：空心节点 + 虚线时长，点击不移动正式游标。 -->
      <span
        v-for="marker in previewEdgeMarkers"
        :key="`preview-edge-${marker.side}`"
        class="wt-preview-edge"
        :class="marker.side === 'before' ? 'is-before' : 'is-after'"
        :style="{ top: previewRowOffset + 'px' }"
        :title="marker.title"
        :aria-label="marker.title"
      >{{ marker.count }}</span>
      <template v-for="d in previewDots" :key="`preview-${d.ev.id}`">
        <div
          v-if="d.isSpan"
          class="wt-preview-span"
          :style="{ left: d.left + '%', width: Math.max(0.5, d.right - d.left) + '%', borderColor: d.color }"
        ></div>
        <div
          class="wt-preview-dot"
          :style="{ left: d.left + '%', borderColor: d.color }"
          :title="`${d.label} · ${formatTime(d.ev.time_start)} · 未入账预演`"
          aria-hidden="true"
        ></div>
      </template>
      <!-- 可操作提示（2026-11-23 拍板）：首次进入淡入 3 秒，一有操作即消失；纯本地 UI 状态，不落盘 -->
      <div v-if="showHint" class="wt-hint" aria-hidden="true">拖动游标 · 滚轮缩放视野</div>
      <template v-for="d in eventDots" :key="d.ev.id">
        <div
          v-if="d.isSpan"
          class="wt-span"
          :class="{ 'is-related': d.related, 'is-muted': highlightEntityId && !d.related }"
          :style="{
            left: d.left + '%',
            width: Math.max(0.5, d.right - d.left) + '%',
            top: 4 + previewRowOffset + d.row * 9 + 'px',
            background: d.color,
          }"
        ></div>
        <div
          class="wt-evt"
          :class="{ 'is-related': d.related, 'is-muted': highlightEntityId && !d.related }"
          :style="{ left: d.left + '%', top: 2 + previewRowOffset + d.row * 9 + 'px', background: d.color, boxShadow: d.glow }"
          :title="dotTitle(d)"
          @pointerdown.stop
          @click.stop="onDotClick(d.ev)"
        ></div>
        <!-- 针脚：信标底虚线垂到基线（悬停由相邻选择器联动点亮为金线；密度闸控制渲染） -->
        <div
          v-if="d.stem"
          class="wt-stem"
          :style="{ left: d.left + '%', top: d.stemTop + 'px', height: d.stemH + 'px' }"
        ></div>
      </template>
      <!-- 事件标签（事件节点式时间长河）：少量不重叠；点击与事件点同走 onDotClick -->
      <button
        v-for="l in eventLabels"
        :key="'lb-' + l.ev.id"
        class="wt-label"
        :class="{ 'is-related': l.related, 'is-muted': highlightEntityId && !l.related }"
        :style="{ left: l.leftPx + 'px', top: l.topPx + 'px' }"
        :title="l.title"
        @pointerdown.stop
        @click.stop="onDotClick(l.ev)"
      >{{ l.label }}</button>
      <div v-if="!events.length" class="wt-empty">
        还没有事件——右键在任意时刻记录第一笔，拖动移动「此刻」
      </div>
      <div
        v-if="hoverT != null && !dragging"
        class="wt-hoverline"
        :style="{ left: pctOf(hoverT) + '%' }"
      ></div>
      <div
        v-if="hoverT != null && !dragging"
        class="wt-hovertip"
        :class="{ edgeL: pctOf(hoverT) < 6, edgeR: pctOf(hoverT) > 94 }"
        :style="{ left: pctOf(hoverT) + '%' }"
      >{{ formatTime(hoverT) }}</div>
      <div
        v-if="dragging"
        class="wt-hovertip dragging"
        :class="{ edgeL: pct < 6, edgeR: pct > 94 }"
        :style="{ left: pct + '%' }"
      >{{ formatTime(currentTime) }}</div>
      <div
        class="wt-cursor"
        :style="{ left: pct + '%' }"
        title="拖动移动此刻"
        @pointerdown="onCursorDown"
      ></div>
      <div class="wt-ticks">
        <span
          v-for="(t, i) in ticks"
          :key="i"
          class="wt-tick"
          :class="{ edgeL: t.pct < 4, edgeR: t.pct > 96, major: t.major }"
          :style="{ left: t.pct + '%' }"
        ><i class="wt-tick-mark"></i>{{ t.label }}</span>
      </div>
    </div>

    <!-- 右键菜单：在此时刻……（02 期 §3.4：定位/钳位由 placeFloating 接管） -->
    <div
      v-if="ctxMenu"
      ref="ctxEl"
      class="wt-ctx"
      :style="{ left: ctxPos.left + 'px', top: ctxPos.top + 'px', maxHeight: ctxMaxH != null ? ctxMaxH + 'px' : undefined }"
      @mousedown.stop
      @contextmenu.prevent
    >
      <div class="wt-ctx-time">在此时刻（{{ formatTime(ctxMenu.t) }}）</div>
      <template v-if="!showAnchorPicker">
        <button class="wt-ctx-item" @click="ctxNewEvent">
          <Icon name="flag" :size="13" />
          记录事件
        </button>
        <button class="wt-ctx-item" @click="ctxAnchor">
          <Icon name="book-open" :size="13" />
          标记章节叙事时间…
        </button>
        <button class="wt-ctx-item" @click="ctxForeshadow">
          <Icon name="link" :size="13" />
          埋伏笔…
        </button>
      </template>
      <template v-else>
        <div class="wt-ctx-title">哪一章发生在此时刻？</div>
        <div class="wt-ctx-list">
          <button
            v-for="ch in chapterAnchors"
            :key="ch.id"
            class="wt-ctx-item wt-ctx-chap"
            @click="pickChapter(ch)"
          >
            <span class="wt-ctx-chapname">{{ ch.chapter_name || `第${ch.chapter_number}章` }}</span>
            <span v-if="ch.narrative_time != null" class="wt-ctx-chaptime">
              已锚 {{ formatTime(ch.narrative_time) }}
            </span>
          </button>
        </div>
      </template>
    </div>

    <!-- 埋伏笔内联表单（右键时刻落锚） -->
    <div
      v-if="fsForm"
      ref="fsEl"
      class="wt-fs"
      :style="{ left: fsPos.left + 'px', top: fsPos.top + 'px', maxHeight: fsMaxH != null ? fsMaxH + 'px' : undefined }"
      @mousedown.stop
      @contextmenu.prevent
    >
      <div class="wt-fs-title">在 {{ formatTime(fsForm.t) }} 埋伏笔</div>
      <textarea
        v-model="fsForm.content"
        rows="2"
        class="wt-fs-input"
        placeholder="一句话：草蛇灰线，伏脉千里…"
        @keydown.enter.prevent="submitForeshadow"
      ></textarea>
      <div class="wt-fs-row">
        <select v-model="fsForm.entryType" class="wt-fs-select">
          <option value="foreshadow">伏笔</option>
          <option value="callback">回响</option>
          <option value="twist">反转</option>
        </select>
        <button class="wt-fs-cancel" @click="fsForm = null">取消</button>
        <button class="wt-fs-ok" :disabled="!fsForm.content.trim()" @click="submitForeshadow">
          埋下（Enter）
        </button>
      </div>
      <div class="wt-fs-hint">回收时机可后补：拖弧线端点，或在详情里「在此回收」</div>
    </div>

    <!-- 伏笔弧线详情 -->
    <div
      v-if="arcDetail"
      ref="arcEl"
      class="wt-arc"
      :style="{ left: arcPos.left + 'px', top: arcPos.top + 'px', maxHeight: arcMaxH != null ? arcMaxH + 'px' : undefined }"
      @mousedown.stop
      @contextmenu.prevent
    >
      <div class="wt-arc-status">
        <span class="wt-arc-dot" :class="arcDetail.f.status"></span>
        {{ arcDetail.f.status === 'open' ? '悬空中' : arcDetail.f.status === 'closed' ? '已回收' : '已废弃' }}
      </div>
      <div class="wt-arc-content">{{ arcDetail.f.content }}</div>
      <div class="wt-arc-times">
        埋 {{ formatTime(arcDetail.f.world_time_planted ?? 0) }}
        <template v-if="arcDetail.f.world_time_resolved != null">
          · 收 {{ formatTime(arcDetail.f.world_time_resolved) }}
        </template>
      </div>
      <div class="wt-arc-acts">
        <button
          v-if="arcDetail.f.status === 'open'"
          class="wt-arc-act wt-arc-act--primary"
          :title="`在游标时刻（${formatTime(currentTime)}）闭合`"
          @click="onArcResolve"
        >
          在此回收
        </button>
        <button
          class="wt-arc-act"
          title="编辑内容 / 类型 / 锚（详情抽屉）"
          @click="emit('edit-foreshadow', arcDetail.f.id); arcDetail = null"
        >
          编辑详情
        </button>
        <button v-if="arcDetail.f.status === 'open'" class="wt-arc-act" @click="onArcDrop">
          废弃
        </button>
        <button class="wt-arc-act wt-arc-act--danger" @click="onArcDelete">删除</button>
      </div>
    </div>

    <!-- 视野窗口设置：手动起止年份（头部「N 事件 · …」按钮唤起） -->
    <div
      v-if="rangeForm"
      ref="rangeEl"
      class="wt-range"
      :style="{ left: rangePos.left + 'px', top: rangePos.top + 'px', maxHeight: rangeMaxH != null ? rangeMaxH + 'px' : undefined }"
      @mousedown.stop
      @contextmenu.prevent
    >
      <div class="wt-range-title">时间轴视野</div>
      <div class="wt-range-row">
        第
        <input
          v-model="rangeForm.start"
          class="wt-range-input"
          inputmode="numeric"
          @keydown.enter.prevent="applyRange"
        />
        年 —
        第
        <input
          v-model="rangeForm.end"
          class="wt-range-input"
          inputmode="numeric"
          @keydown.enter.prevent="applyRange"
        />
        年
      </div>
      <div class="wt-range-actions">
        <button v-if="timelineRange" class="wt-range-reset" @click="resetRange">恢复自动</button>
        <button class="wt-range-ok" @click="applyRange">框定视野</button>
      </div>
      <div class="wt-range-hint">窗口只收拢视野、不动史实；窗外事件数会标注在上方。</div>
    </div>
  </div>
</template>

<style scoped>
/* M6 编年史带：纸面渐层 + 衬线日期 + 鎏金游标 */
.wt {
  position: relative;
  border-top: 1px solid rgba(107, 90, 68, 0.3);
  background: linear-gradient(to top, rgba(236, 228, 211, 0.98), rgba(244, 238, 225, 0.92));
  padding: 10px 22px 8px;
  user-select: none;
}
.wt-head {
  display: flex;
  align-items: baseline;
  gap: 14px;
  margin-bottom: 6px;
}
.wt-nav {
  display: flex;
  align-items: center;
  gap: 5px;
  align-self: center;
}
.wt-step {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: 1px solid rgba(74, 68, 56, 0.35);
  background: rgba(255, 252, 245, 0.55);
  border-radius: 9999px;
  cursor: pointer;
  color: rgba(74, 68, 56, 0.85);
  transition: border-color 0.12s var(--ease-out, ease), background-color 0.12s var(--ease-out, ease), opacity 0.12s var(--ease-out, ease);
}
.wt-step:hover:not(:disabled) {
  border-color: rgba(74, 68, 56, 0.7);
  background: rgba(255, 252, 245, 0.9);
}
.wt-step:active:not(:disabled) {
  transform: scale(0.92);
}
.wt-step:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}
.wt-step:disabled {
  opacity: 0.35;
  cursor: default;
}
.wt-play {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 29px;
  height: 29px;
  border: 1px solid rgba(74, 68, 56, 0.7);
  background: rgba(74, 68, 56, 0.92);
  border-radius: 9999px;
  cursor: pointer;
  color: #f4eee1;
  align-self: center;
  transition: background-color 0.15s var(--ease-out, ease), border-color 0.15s var(--ease-out, ease), box-shadow 0.15s var(--ease-out, ease);
}
.wt-play:hover {
  background: rgba(74, 68, 56, 1);
  box-shadow: 0 3px 10px rgba(96, 72, 36, 0.3);
}
.wt-play:active {
  transform: scale(0.94);
}
.wt-play:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 2px;
}
.wt-play.playing {
  background: var(--accent-600);
  border-color: var(--accent-600);
  box-shadow: var(--ring-soft, 0 0 0 3px rgba(124, 106, 173, 0.18));
}
.wt-now {
  /* 蓝图 §5：衬线纪年放大 15% */
  font-size: calc(var(--text-lg) * 1.15);
  font-weight: 600;
  letter-spacing: 0.05em;
  color: rgba(51, 48, 42, 0.92);
  font-family: inherit; /* 古地图字体恒定衬线（主题系统 01 §7 豁免） */
  min-width: 190px;
  animation: wt-flip 0.38s ease-out;
  transform-origin: 50% 60%;
}
@keyframes wt-flip {
  from {
    transform: rotateX(84deg);
    opacity: 0;
    filter: blur(2px);
  }
  to {
    transform: rotateX(0);
    opacity: 1;
    filter: blur(0);
  }
}
/* 头部「N 事件 · …」兼作视野窗口入口（点击框定起止年份）；右距权已移交快捷视界组 */
.wt-meta {
  font-size: var(--text-xs);
  letter-spacing: 0.18em;
  color: var(--text-muted);
  padding: 2px 7px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.12s ease, border-color 0.12s ease, background-color 0.12s ease;
}
.wt-meta:hover {
  color: var(--text-secondary);
  border-color: var(--border-color);
  background: rgba(90, 70, 40, 0.07);
}
.wt-meta:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}
/* 手动态：点出「这不是全程」（2026-11-23 归 token） */
.wt-meta.manual {
  color: var(--accent-600);
  border-color: color-mix(in srgb, var(--accent-500) 40%, transparent);
  background: color-mix(in srgb, var(--accent-500) 8%, transparent);
}

/* ===== 快捷视界胶囊（以游标为中心展开；active 金态与游标同色系） ===== */
.wt-zooms {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  align-self: center;
}
.wt-zoom {
  padding: 2px 9px;
  border: 1px solid rgba(107, 90, 68, 0.3);
  border-radius: 9999px;
  background: rgba(255, 252, 245, 0.55);
  color: rgba(74, 68, 56, 0.8);
  font-size: var(--text-xs);
  font-family: inherit;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.05em;
  cursor: pointer;
  transition: border-color 0.12s ease, color 0.12s ease, background-color 0.12s ease, box-shadow 0.12s ease;
}
.wt-zoom:hover {
  border-color: color-mix(in srgb, var(--accent-500) 60%, transparent);
  color: var(--accent-600);
  background: var(--surface-card, rgba(255, 252, 245, 0.92));
}
.wt-zoom:active {
  transform: scale(0.96);
}
.wt-zoom:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}
.wt-zoom.active {
  border-color: color-mix(in srgb, var(--accent-500) 75%, transparent);
  background: color-mix(in srgb, var(--accent-500) 14%, transparent);
  color: var(--accent-600);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent-500) 8%, transparent);
}
/* 轨道带：内框带底，与头部区分（编年史「带」的实体感） */
.wt-track {
  position: relative;
  height: 64px;
  cursor: grab; /* 拖拽=平移窗口；游标柄上另为 ew-resize */
  touch-action: none;
  user-select: none;
  border: 1px solid rgba(107, 90, 68, 0.18);
  border-radius: 10px;
  background: rgba(255, 252, 245, 0.42);
  box-shadow: inset 0 1px 3px rgba(96, 72, 36, 0.06);
}
.wt-track.panning {
  cursor: grabbing;
}
/* 基线：刻度尺脊线——针脚的扎线目标，微加重（蓝图 §4） */
.wt-baseline {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 14px;
  height: 1px;
  background: rgba(107, 90, 68, 0.4);
  pointer-events: none;
}
/* 信标（蓝图 §1）：1px 衬边让出视觉芯（8px 命中区=6px 芯+2px 衬），同色光晕经内联
   boxShadow 注入；8px 元素尺寸恒为命中区，命中手感与旧圆点逐像素一致 */
.wt-evt {
  position: absolute;
  width: 8px;
  height: 8px;
  margin-left: -4px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 252, 245, 0.85);
  box-sizing: border-box;
  cursor: pointer;
  transition: transform 0.12s ease-out, box-shadow 0.12s ease-out;
  z-index: 2;
}
.wt-evt:hover {
  transform: scale(1.6);
  z-index: 3;
}
/* 针脚：信标底虚线垂到基线——消灭「空中悬浮」；不接事件（纯视觉连接） */
.wt-stem {
  position: absolute;
  width: 0;
  border-left: 1px dashed rgba(107, 90, 68, 0.35);
  pointer-events: none;
  z-index: 1;
}
/* 悬停联动：针脚点亮为实体金线（相邻兄弟选择器，DOM 序=span→信标→针脚） */
.wt-evt:hover + .wt-stem {
  border-left-style: solid;
  border-left-color: rgba(176, 141, 62, 0.9);
}
/* 时长条：time_end > time_start 的事件画起讫横段（类型色半透） */
.wt-span {
  position: absolute;
  height: 4px;
  border-radius: 2px;
  opacity: 0.4;
  pointer-events: none;
  z-index: 1;
}
/* 悬停预览线（不拖动时跟随鼠标的淡竖线） */
.wt-hoverline {
  position: absolute;
  top: 2px;
  bottom: 14px;
  width: 1px;
  background: rgba(74, 68, 56, 0.35);
  pointer-events: none;
  z-index: 3;
}
/* 悬停/拖动时刻气泡（轨道上方跟随） */
.wt-hovertip {
  position: absolute;
  top: -24px;
  transform: translateX(-50%);
  padding: 2px 8px;
  border-radius: 6px;
  background: rgba(74, 68, 56, 0.88);
  color: #f4eee1;
  font-size: var(--text-xs);
  font-family: ui-monospace, monospace;
  white-space: nowrap;
  pointer-events: none;
  z-index: 6;
}
.wt-hovertip.edgeL {
  transform: translateX(0);
}
.wt-hovertip.edgeR {
  transform: translateX(-100%);
}
.wt-hovertip.dragging {
  background: var(--accent-600);
  box-shadow: var(--shadow-sm, 0 2px 8px rgba(15, 23, 42, 0.25));
}
/* 空态引导（无事件书的轨道上屏提示） */
.wt-empty {
  position: absolute;
  left: 0;
  right: 0;
  top: 8px;
  text-align: center;
  font-size: var(--text-xs);
  letter-spacing: 0.08em;
  color: rgba(109, 90, 60, 0.55);
  pointer-events: none;
}
/* 游标（2026-11-23 归 token）：顶部圆珠抓手；可拖拽移动此刻 */
.wt-cursor {
  position: absolute;
  top: 0;
  bottom: 14px;
  width: 2px;
  margin-left: -1px;
  background: var(--accent-500);
  box-shadow:
    0 0 6px color-mix(in srgb, var(--accent-500) 55%, transparent),
    0 0 14px color-mix(in srgb, var(--accent-500) 25%, transparent);
  cursor: ew-resize;
  z-index: 4;
}
/* 隐形加宽抓取带（2px 细线太难捏，左右各扩 6px） */
.wt-cursor::after {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  left: -6px;
  right: -6px;
}
/* 游标顶珠：accent 实芯+衬边（包络与旧圆珠同量级，命中面增量≈0） */
.wt-cursor::before {
  content: '';
  position: absolute;
  top: -2px;
  left: 50%;
  width: 7px;
  height: 7px;
  box-sizing: border-box;
  transform: translateX(-50%) rotate(45deg);
  background: var(--accent-500);
  border: 1px solid var(--bg-canvas, rgba(255, 252, 245, 0.92));
  box-shadow: var(--control-shadow, 0 0 8px rgba(15, 23, 42, 0.35));
}
.wt-ticks {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 14px;
  font-size: var(--text-xs);
  color: var(--text-secondary); /* 02 期 §4：主刻度数字归 token（原墨色 rgba 0.75 过淡） */
  font-family: inherit;
  font-variant-numeric: tabular-nums;
  pointer-events: none;
}
.wt-tick {
  position: absolute;
  bottom: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1px;
  transform: translateX(-50%);
  white-space: nowrap;
}
.wt-tick-mark {
  display: block;
  width: 1px;
  height: 4px;
  background: rgba(107, 90, 68, 0.45);
}
/* 刻度分档（蓝图 §4 精工层次）：major（年界/月界）松烟墨加重线，minor（日网格）淡一度 */
.wt-tick.major {
  font-weight: 600;
  color: #5c4a32;
}
.wt-tick.major .wt-tick-mark {
  height: 7px;
  width: 1.5px;
  background: rgba(92, 74, 50, 0.75);
}
.wt-tick:not(.major) {
  font-size: var(--text-xs);
  color: var(--text-muted); /* 02 期 §4：次刻度数字归 token */
}
/* 缘标签防裁切（首末枚贴缘对齐而非居中出界） */
.wt-tick.edgeL {
  transform: translateX(0);
  align-items: flex-start;
}
.wt-tick.edgeR {
  transform: translateX(-100%);
  align-items: flex-end;
}

/* ===== 章节书签（蓝图 §3：燕尾缎带，轴线经 wrap 居中精确对齐章始时刻） ===== */
.wt-chapters {
  position: relative;
  margin-bottom: 3px;
}
/* wrap 承绝对定位与居中（原 .wt-chap 的 left/translateX 职责），z 序随之迁移 */
.wt-chap-wrap {
  position: absolute;
  transform: translateX(-50%);
  z-index: 2;
}
.wt-chap-wrap:hover {
  z-index: 3;
}
/* 底行书签垂尾：桥接章节区与轨道顶缘（区高冗余 2px + 区距 3px，净增高度为零） */
.wt-chap-wrap.base::after {
  content: '';
  position: absolute;
  top: 100%;
  left: 50%;
  width: 1px;
  height: 7px;
  background: linear-gradient(to bottom, rgba(126, 87, 194, 0.6), rgba(126, 87, 194, 0.08));
}
.wt-chap {
  position: relative;
  display: flex;
  align-items: center;
  height: 14px;
  box-sizing: border-box;
  padding: 0 7px;
  border: none;
  /* 燕尾：底缘中央内凹 4px 指向章始时刻；filter 阴影沿裁剪后形状描边（border 会被 clip 吃掉） */
  clip-path: polygon(0 0, 100% 0, 100% 100%, 50% calc(100% - 4px), 0 100%);
  background: linear-gradient(to bottom, rgba(126, 87, 194, 0.2), rgba(126, 87, 194, 0.36));
  filter: drop-shadow(0 1px 1.5px rgba(80, 60, 140, 0.22));
  color: #6b4fa8;
  font-size: var(--text-xs);
  font-family: ui-monospace, monospace;
  cursor: pointer;
  transition: background 0.12s ease-out, filter 0.12s ease-out;
  white-space: nowrap;
}
.wt-chap:hover {
  background: linear-gradient(to bottom, rgba(126, 87, 194, 0.32), rgba(126, 87, 194, 0.5));
  filter: drop-shadow(0 1px 3px rgba(80, 60, 140, 0.35));
}

/* ===== 右键菜单 ===== */
/* 弹层层级：世界页浮层内部刻度到 760（罗盘 660/图标栏 750），瞬态菜单须压过全部 */
.wt-ctx {
  position: fixed;
  z-index: 800;
  min-width: 200px;
  max-height: 320px;
  overflow-y: auto;
  background: var(--bg-canvas);
  border: 1px solid var(--line-faint);
  border-radius: 10px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 6px;
}
.wt-ctx-time {
  padding: 4px 8px 6px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  border-bottom: 1px solid var(--line-faint);
  margin-bottom: 4px;
}
.wt-ctx-title {
  padding: 2px 8px 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
}
.wt-ctx-item {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  padding: 6px 8px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.1s;
}
.wt-ctx-item:hover:not(:disabled) {
  background: var(--hover-bg);
  color: var(--text-primary);
}
.wt-ctx-item:disabled {
  opacity: 0.45;
  cursor: default;
}
.wt-ctx-soon {
  margin-left: auto;
  font-size: var(--text-xs);
  padding: 0 5px;
  border-radius: 4px;
  background: var(--bg-tertiary);
  color: var(--text-muted);
}
.wt-ctx-list {
  display: flex;
  flex-direction: column;
}
.wt-ctx-chap {
  justify-content: flex-start;
}
.wt-ctx-chapname {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wt-ctx-chaptime {
  flex-shrink: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-family: ui-monospace, monospace;
}

/* ===== 悬空伏笔徽标 ===== */
.wt-open-badge {
  padding: 2px 10px;
  border: 1px solid rgba(168, 85, 247, 0.5);
  border-radius: 9999px;
  background: rgba(168, 85, 247, 0.1);
  color: #a855f7;
  font-size: var(--text-xs);
  font-family: ui-monospace, monospace;
  cursor: pointer;
  transition: background-color 0.12s ease, border-color 0.12s ease;
  align-self: center;
}
.wt-open-badge:hover,
.wt-open-badge.active {
  background: rgba(168, 85, 247, 0.22);
  border-color: #a855f7;
}
.wt-open-badge:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}

/* ===== 埋伏笔内联表单 ===== */
.wt-fs {
  position: fixed;
  z-index: 800;
  width: 280px;
  background: var(--bg-canvas);
  border: 1px solid var(--line-faint);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 12px;
}
.wt-fs-title {
  font-size: 12px;
  font-weight: 600;
  color: #a855f7;
  margin-bottom: 8px;
}
.wt-fs-input {
  width: 100%;
  box-sizing: border-box;
  padding: 7px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 13px;
  font-family: inherit;
  outline: none;
  resize: none;
}
.wt-fs-input:focus {
  border-color: #a855f7;
}
.wt-fs-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}
.wt-fs-select {
  padding: 5px 6px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: 12px;
  font-family: inherit;
  outline: none;
}
.wt-fs-cancel {
  margin-left: auto;
  padding: 5px 10px;
  border: 1px solid var(--line-faint);
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}
.wt-fs-ok {
  padding: 5px 10px;
  border: none;
  border-radius: 7px;
  background: #a855f7;
  color: #fff;
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}
.wt-fs-ok:disabled {
  opacity: 0.45;
  cursor: default;
}
.wt-fs-hint {
  margin-top: 8px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  line-height: 1.5;
}

/* ===== 弧线详情弹层 ===== */
.wt-arc {
  position: fixed;
  z-index: 800;
  width: 260px;
  background: var(--bg-canvas);
  border: 1px solid var(--line-faint);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 12px;
}
.wt-arc-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  margin-bottom: 6px;
}
.wt-arc-dot {
  width: 8px;
  height: 8px;
  border-radius: 9999px;
}
.wt-arc-dot.open {
  background: #a855f7;
}
.wt-arc-dot.closed {
  background: var(--text-secondary);
}
.wt-arc-dot.dropped {
  background: #9ca3af;
}
.wt-arc-content {
  font-size: 13px;
  color: var(--text-primary);
  line-height: 1.6;
  margin-bottom: 6px;
}
.wt-arc-times {
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-family: ui-monospace, monospace;
  margin-bottom: 10px;
}
.wt-arc-acts {
  display: flex;
  gap: 6px;
}
.wt-arc-act {
  flex: 1;
  padding: 6px 0;
  border: 1px solid var(--line-faint);
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.12s ease, color 0.12s ease, background-color 0.12s ease;
}
.wt-arc-act:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.wt-arc-act:active {
  transform: scale(0.97);
}
.wt-arc-act:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}
.wt-arc-act--primary {
  border-color: #a855f7;
  color: #a855f7;
}
.wt-arc-act--primary:hover {
  background: rgba(168, 85, 247, 0.12);
}
.wt-arc-act--danger:hover {
  border-color: var(--danger);
  color: var(--danger);
}

/* ===== 视野窗口设置弹层（鎏金，与时间轴游标同色系） ===== */
.wt-range {
  position: fixed;
  z-index: 800;
  width: 236px;
  background: var(--bg-canvas);
  border: 1px solid var(--line-faint);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 12px;
}
.wt-range-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--accent-600);
  margin-bottom: 8px;
}
.wt-range-row {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}
.wt-range-input {
  width: 58px;
  padding: 5px 6px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 13px;
  font-family: ui-monospace, monospace;
  text-align: center;
  outline: none;
}
.wt-range-input:focus {
  border-color: var(--accent-500);
  box-shadow: var(--ring-soft, 0 0 0 3px rgba(124, 106, 173, 0.12));
}
.wt-range-actions {
  display: flex;
  gap: 6px;
  margin-top: 10px;
}
.wt-range-reset {
  flex: 1;
  padding: 6px 0;
  border: 1px solid var(--line-faint);
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.12s ease, border-color 0.12s ease;
}
.wt-range-reset:hover {
  color: var(--text-secondary);
  border-color: var(--text-muted);
}
.wt-range-reset:active {
  transform: scale(0.97);
}
.wt-range-ok {
  flex: 1;
  padding: 6px 0;
  border: none;
  border-radius: 8px;
  background: var(--accent-500);
  color: var(--accent-contrast, #fff);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
}
.wt-range-hint {
  margin-top: 8px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  line-height: 1.5;
}

/* C3 揭示投影：书签上的朱点（预期揭示的真相条目），朱晕反衬 */
.wt-reveal {
  color: #c25a4a;
  font-size: var(--text-xs);
  margin-left: 1px;
  pointer-events: auto;
  text-shadow: 0 0 5px rgba(194, 90, 74, 0.5);
}

/* ===== 预设切换平滑过渡（仅预设点击后 380ms 内挂载；任何按压/滚轮 capture 即摘除，平移/缩放手感零污染） ===== */
.wt-track.anim .wt-evt {
  transition:
    left 0.32s ease-out,
    top 0.32s ease-out,
    transform 0.12s ease-out,
    box-shadow 0.12s ease-out;
}
.wt-track.anim .wt-stem {
  transition:
    left 0.32s ease-out,
    top 0.32s ease-out,
    height 0.32s ease-out;
}
.wt-track.anim .wt-span,
.wt-track.anim .wt-cursor,
.wt-track.anim .wt-chap-wrap {
  transition:
    left 0.32s ease-out,
    top 0.32s ease-out;
}
.wt-track.anim .wt-tick {
  transition: left 0.32s ease-out;
}
.wt-track.anim .wt-label {
  transition: left 0.32s ease-out, top 0.32s ease-out;
}

/* ===== 2026-11-22 现代时间轴（末态覆盖） ===== */
.wt {
  padding: 12px 18px 10px;
  border-top: 1px solid var(--line-faint);
  background: var(--surface-card);
}
.wt-head { align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 8px; }
.wt-now-wrap { display: flex; min-width: 0; flex-direction: column; gap: 1px; }
.wt-now-label { color: var(--accent-600); font-size: 9px; font-weight: 600; letter-spacing: .12em; }
.wt-now {
  min-width: 0;
  color: var(--text-primary);
  font-family: inherit;
  font-variant-numeric: tabular-nums;
  font-size: var(--text-md);
  font-weight: 650;
  letter-spacing: 0;
  animation: none;
}
.wt-nav { gap: 4px; }
.wt-step {
  width: 26px;
  height: 26px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-muted);
}
.wt-step:hover:not(:disabled) { border-color: var(--hover-line); background: var(--state-hover); color: var(--text-primary); }
.wt-play {
  width: 30px;
  height: 30px;
  border: 1px solid var(--accent-600);
  border-radius: var(--radius-sm);
  background: var(--accent-500);
  color: var(--accent-contrast);
  box-shadow: var(--control-shadow);
}
.wt-play:hover { background: var(--accent-600); box-shadow: var(--control-shadow-hover); }
.wt-play.playing { background: var(--accent-600); border-color: var(--accent-600); box-shadow: var(--ring-soft); }
.wt-zooms {
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-well);
}
.wt-zoom {
  padding: 3px 9px;
  border: 0;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: var(--text-xs);
  letter-spacing: 0;
}
.wt-zoom:hover { background: var(--state-hover); color: var(--text-primary); }
.wt-zoom.active { background: var(--surface-card); color: var(--accent-600); box-shadow: var(--control-shadow); }
.wt-meta {
  padding: 4px 8px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-muted);
  font-size: var(--text-xs);
  letter-spacing: 0;
}
.wt-meta:hover { border-color: var(--hover-line); background: var(--state-hover); color: var(--text-primary); }
.wt-meta.manual { border-color: color-mix(in srgb, var(--accent-500) 30%, transparent); background: var(--state-selected); color: var(--accent-600); }
.wt-open-badge {
  border: 1px solid color-mix(in srgb, var(--accent-500) 28%, transparent);
  border-radius: var(--radius-pill);
  background: var(--state-selected);
  color: var(--accent-600);
  font-family: inherit;
}
.wt-open-badge:hover,
.wt-open-badge.active { border-color: var(--accent-500); background: color-mix(in srgb, var(--accent-500) 18%, transparent); }
.wt-track {
  height: 68px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-well);
  box-shadow: none;
}
.wt-baseline { background: var(--line); }
.wt-evt { border: 1px solid var(--bg-canvas); box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22); }
.wt-stem { border-left-color: var(--line); }
.wt-evt:hover + .wt-stem { border-left-color: var(--accent-500); }
.wt-hoverline { background: color-mix(in srgb, var(--accent-500) 45%, transparent); }
.wt-hovertip { border-radius: var(--radius-sm); background: var(--text-primary); color: var(--bg-canvas); font-family: inherit; font-variant-numeric: tabular-nums; }
.wt-hovertip.dragging { background: var(--accent-600); box-shadow: var(--shadow-sm); }
.wt-cursor { width: 2px; background: var(--accent-500); box-shadow: 0 0 0 1px color-mix(in srgb, var(--accent-500) 12%, transparent); }
.wt-cursor::before {
  width: 10px;
  height: 10px;
  border: 2px solid var(--bg-canvas);
  border-radius: 50%;
  background: var(--accent-500);
  box-shadow: var(--control-shadow);
  transform: translateX(-50%);
}
.wt-empty { color: var(--text-muted); letter-spacing: 0; }
.wt-tick-mark { background: var(--line); }
.wt-tick.major { color: var(--text-primary); }
.wt-tick.major .wt-tick-mark { background: var(--text-secondary); }
.wt-chap {
  height: 18px;
  padding: 0 8px;
  border: 1px solid color-mix(in srgb, var(--accent-500) 25%, transparent);
  border-radius: var(--radius-pill);
  background: var(--state-selected);
  color: var(--accent-600);
  font-family: inherit;
  clip-path: none;
  filter: none;
}
.wt-chap:hover { background: color-mix(in srgb, var(--accent-500) 20%, transparent); filter: none; }
.wt-chap-wrap.base::after { background: color-mix(in srgb, var(--accent-500) 35%, transparent); }
.wt-reveal { color: var(--danger); text-shadow: none; }
.wt-range-title,
.wt-fs-title { color: var(--accent-600); }
.wt-fs-input:focus { border-color: var(--accent-500); }
.wt-range-input:focus { border-color: var(--accent-500); box-shadow: var(--ring-soft); }
.wt-range-ok,
.wt-fs-ok { background: var(--accent-500); color: var(--accent-contrast); }
.wt-arc-dot.open { background: var(--accent-500); }
.wt-arc-act--primary { border-color: var(--accent-500); color: var(--accent-500); }
.wt-arc-act--primary:hover { background: var(--state-selected); }

/* Depth/Motion：轨道与事件的空间层级，动画只发生在指针/游标交互时。 */
.wt-track { transform-style: preserve-3d; box-shadow: var(--depth-1); }
.wt-evt:hover { box-shadow: var(--depth-2); }
.wt-cursor::before { box-shadow: var(--depth-2); }
.wt-chap { transition: box-shadow var(--dur-1) var(--ease-out); }
.wt-chap:hover { box-shadow: var(--depth-1); }
.wt-step,
.wt-play,
.wt-zoom { transition: transform var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out); }
.wt-step:hover:not(:disabled),
.wt-play:hover,
.wt-zoom:hover { box-shadow: var(--depth-1); }
/* ===== 事件节点式时间长河（2026-11-23）：编年展开/收起 + 事件标签（末态，全 token） ===== */
.wt-expand {
  padding: 4px 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-family: inherit;
  align-self: center;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.wt-expand:hover {
  border-color: var(--hover-line);
  background: var(--state-hover);
  color: var(--text-primary);
  box-shadow: var(--depth-1);
}
.wt-expand:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
.wt-expand.active {
  border-color: color-mix(in srgb, var(--accent-500) 35%, transparent);
  background: var(--state-selected);
  color: var(--accent-600);
}
/* 展开态：轨道更高的「时间长河」（紧凑 68px → 120px），悬浮时间坞材质 */
.wt.is-expanded .wt-track {
  height: 120px;
  background: var(--surface-card);
  box-shadow: var(--depth-2);
}
.wt.is-expanded .wt-evt {
  box-shadow: var(--depth-1);
}
/* 事件标签 chip：悬浮时间坞里的可点节点名（点击与事件点同路径） */
.wt-label {
  position: absolute;
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-size: 12px;
  font-family: inherit;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  z-index: 3;
  box-shadow: var(--depth-1);
  transition: border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.wt-label:hover {
  border-color: var(--accent-500);
  background: var(--surface-card);
  color: var(--accent-600);
  box-shadow: var(--depth-2);
  z-index: 5;
}
.wt-label:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}
.wt.is-expanded .wt-label {
  height: 20px;
}

/* 时间坞与地图共享同一悬浮材质，不再以贴底白块切断画布。 */
.wt {
  margin: 0 24px 16px;
  padding: 12px 18px 11px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  background: color-mix(in srgb, var(--surface-card) 94%, transparent);
  backdrop-filter: blur(12px) saturate(112%);
  -webkit-backdrop-filter: blur(12px) saturate(112%);
  box-shadow: var(--hl-top), 0 18px 46px color-mix(in srgb, var(--text-primary) 10%, transparent);
}
.wt-track { background: color-mix(in srgb, var(--surface-well) 84%, transparent); }
.wt.is-expanded { background: color-mix(in srgb, var(--surface-card) 96%, transparent); box-shadow: var(--hl-top), var(--shadow-lg); }
.wt-label { font-size: var(--text-xs); }

/* P1 对象—时间联动：只弱化非关联项，不隐藏历史，也不抢游标。 */
.wt-related {
  padding: 2px 7px;
  border: 1px solid color-mix(in srgb, var(--accent-500) 24%, transparent);
  border-radius: var(--radius-pill);
  background: var(--state-selected);
  color: var(--accent-600);
  font-size: var(--text-xs);
  white-space: nowrap;
}
.wt-evt,
.wt-span,
.wt-label { transition: opacity var(--dur-2) var(--ease-out), transform var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out); }
.wt-evt.is-related {
  z-index: 4;
  outline: 2px solid color-mix(in srgb, var(--accent-500) 52%, transparent);
  outline-offset: 2px;
  transform: scale(1.35);
}
.wt-span.is-related { filter: drop-shadow(0 0 3px color-mix(in srgb, var(--accent-500) 55%, transparent)); }
.wt-label.is-related {
  z-index: 5;
  border-color: var(--accent-500);
  background: var(--state-selected);
  color: var(--accent-600);
  box-shadow: var(--depth-2);
}
.wt-evt.is-muted,
.wt-span.is-muted { opacity: .2; }
.wt-label.is-muted { opacity: .32; }

@media (max-width: 900px) {
  .wt { padding-inline: 12px; margin-inline: 12px; }
}

/* ===== 2026-11-23 单行时间坞（紧凑态）：此刻块 + 开放时间长河 + 视界菜单 =====
 * 紧凑态不再是「两行头部 + 内嵌凹槽轨道」：一行内 [步进/播放][此刻][时间长河][视界][编年展开]，
 * 轨道去掉凹槽边框直接落在坞面上，轴线就是时间坞的脊线。展开态仍走完整编年头行 + 平铺视界分段。
 * 只改排布与材质：手势（拖拽/滚轮/游标）、落盘（setTimelineRange）与标签避让数学零变化。 */
.wt:not(.is-expanded) {
  display: grid;
  grid-template-columns: auto auto minmax(0, 1fr) auto auto;
  grid-template-areas: "nav now track zooms expand";
  align-items: center;
  column-gap: 16px;
  padding: 10px 18px 12px;
}
/* 头部容器退成网格的透明壳：其子项直接落进时间坞的网格区 */
.wt:not(.is-expanded) .wt-head { display: contents; }
.wt-nav { grid-area: nav; }
.wt-now-wrap { grid-area: now; }
.wt-track { grid-area: track; }
.wt-zooms { grid-area: zooms; }
.wt-expand { grid-area: expand; display: inline-flex; align-items: center; gap: 4px; }

/* 此刻块：小标 → 日期 → 视野注脚（注脚不再是独立胶囊，仍是框定视野的入口） */
.wt-now-wrap { gap: 0; }
.wt-now-label { display: inline-flex; align-items: center; gap: 6px; }
.wt-now-label::before {
  content: '';
  flex: none;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--accent-500);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent-500) 14%, transparent);
}
.wt-related { padding: 0 6px; font-size: 10px; line-height: 16px; }
.wt-meta {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  text-align: left;
  line-height: 1.5;
}
.wt-meta:hover {
  border: 0;
  background: transparent;
  color: var(--text-primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.wt-meta.manual { border: 0; background: transparent; color: var(--accent-600); }
.wt-meta:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; border-radius: var(--radius-xs); }

/* 步进钮退为幽灵图标，播放钮保持主色方块 */
.wt:not(.is-expanded) .wt-step { border-color: transparent; background: transparent; }
.wt:not(.is-expanded) .wt-step:hover:not(:disabled) { border-color: transparent; background: var(--state-hover); }

/* 视界：紧凑态一枚「当前跨度 ▴」菜单钮 + 向上弹层；展开态平铺为分段组 */
.wt-zoom-trigger {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  font-family: inherit;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.wt-zoom-trigger:hover,
.wt-zooms.is-open .wt-zoom-trigger { border-color: var(--hover-line); background: var(--state-hover); color: var(--text-primary); }
.wt-zoom-trigger.manual { color: var(--accent-600); }
.wt-zoom-trigger:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.wt:not(.is-expanded) .wt-zooms { position: relative; margin-left: 0; padding: 0; border: 0; background: transparent; }
.wt.is-expanded .wt-zoom-trigger { display: none; }
.wt.is-expanded .wt-zoom-list { display: flex; flex-direction: row; gap: 2px; }
.wt-zoom-list { display: none; flex-direction: column; gap: 2px; }
.wt:not(.is-expanded) .wt-zoom-list {
  position: absolute;
  right: 0;
  bottom: calc(100% + 8px);
  z-index: 12;
  min-width: 112px;
  padding: 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-float);
  box-shadow: var(--shadow-lg);
}
.wt:not(.is-expanded) .wt-zooms.is-open .wt-zoom-list { display: flex; }
.wt:not(.is-expanded) .wt-zoom { padding: 5px 10px; text-align: left; border-radius: var(--radius-xs); }
.wt:not(.is-expanded) .wt-zoom.active { background: var(--state-selected); color: var(--accent-600); box-shadow: none; }

/* 长河：去凹槽，日期落在脊线下方，游标珠落在脊线上 */
.wt:not(.is-expanded) .wt-track {
  height: 76px;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  align-self: center;
}
.wt:not(.is-expanded) .wt-baseline {
  bottom: 20px;
  background: linear-gradient(90deg, transparent, var(--line-strong) 5%, var(--line-strong) 95%, transparent);
}
.wt:not(.is-expanded) .wt-cursor,
.wt:not(.is-expanded) .wt-hoverline { bottom: 20px; }
.wt:not(.is-expanded) .wt-cursor {
  background: linear-gradient(180deg, color-mix(in srgb, var(--accent-500) 8%, transparent), var(--accent-500) 48%);
  box-shadow: none;
}
.wt:not(.is-expanded) .wt-cursor::before { top: auto; bottom: -5px; width: 8px; height: 8px; }
.wt:not(.is-expanded) .wt-ticks { bottom: 0; height: 20px; }
.wt:not(.is-expanded) .wt-hovertip { top: -4px; }

/* 画布列过窄（AI 副驾展开 / 小窗）：坞宽 < 820px 时由 ResizeObserver 打 data-narrow——
 * 长河独占第二行，头行只留导航、此刻、视界与展开；视野注脚让位（预设菜单与手势仍可改视野）。
 * 不用容器查询：container-type 会带来布局包含，页内 fixed 遮罩会被改锚到画布列。 */
.wt:not(.is-expanded)[data-narrow] {
  grid-template-columns: auto minmax(0, 1fr) auto auto;
  grid-template-areas:
    "nav now zooms expand"
    "track track track track";
  row-gap: 4px;
}
.wt:not(.is-expanded)[data-narrow] .wt-meta { display: none; }

/* ===== 2026-11-23 视觉复核（用户：先看视觉）=====
 * 时间文字用正文字体 + 等宽数字：等宽字体渲染中文是代码感，日期读起来像终端；
 * 事件名签压在游标线之上，不再被游标线从字中间切开。 */
.wt-now {
  font-family: inherit;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: .01em;
  font-variant-numeric: tabular-nums;
}
.wt-now-label { font-size: 10px; }
.wt-ticks { font-size: var(--text-xs); color: var(--text-muted); }
.wt-ticks .wt-tick.major,
.wt-ticks .wt-tick.is-major { color: var(--text-secondary); }
.wt-hovertip { font-family: inherit; font-variant-numeric: tabular-nums; }
.wt-label { z-index: 5; }
.wt-label.is-related { z-index: 6; }

/* ===== 2026-11-23 整页方案落地（时间坞）：三钮同族同尺寸、轨道加粗、「紧凑｜编年」并排切换、可操作提示 ===== */
.wt-step {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--text-primary) 16%, transparent);
  background: var(--surface-card);
  color: var(--text-secondary);
  display: grid;
  place-items: center;
  cursor: pointer;
}
.wt-step:disabled { color: var(--text-muted); opacity: .55; cursor: default; }
.wt-step:not(:disabled):hover { border-color: var(--accent-500); color: var(--accent-600); }
.wt-play { width: 34px; height: 34px; border-radius: 999px; }
.wt-baseline { height: 1.5px; background: color-mix(in srgb, var(--text-primary) 18%, transparent); }
.wt-seg {
  grid-area: expand;
  display: inline-flex;
  height: 30px;
  padding: 2px;
  border-radius: 9px;
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
}
.wt-seg-btn {
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: var(--text-xs);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.wt-seg-btn.active {
  background: var(--surface-card);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(42, 62, 72, .12);
}
.wt-seg-btn:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.wt-hint {
  position: absolute;
  right: 8px;
  top: 2px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  pointer-events: none;
  animation: wt-hint-in var(--dur-2) var(--ease-out);
}
@keyframes wt-hint-in {
  from { opacity: 0; transform: translateY(2px); }
  to { opacity: 1; transform: translateY(0); }
}
@media (prefers-reduced-motion: reduce) {
  .wt-hint { animation: none; }
}
/* ChangeSet 预演节点：空心、虚线、最高一层；不响应点击，绝不推动正式游标。 */
.wt-preview-dot {
  position: absolute;
  top: 1px;
  z-index: 8;
  width: 9px;
  height: 9px;
  margin-left: -4px;
  border: 2px dashed var(--accent-500);
  border-radius: 50%;
  background: var(--surface-card);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--surface-card) 80%, transparent);
  pointer-events: none;
}
.wt-preview-span {
  position: absolute;
  top: 5px;
  z-index: 7;
  height: 3px;
  border-top: 2px dashed var(--accent-500);
  pointer-events: none;
}
/* 窗外预演的边缘标记：贴在轨道一侧、带方向小箭头与笔数，提示作者「视野外还有未入账的一笔」。 */
.wt-preview-edge {
  position: absolute;
  z-index: 8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 16px;
  padding: 0 4px;
  border: 1px dashed var(--accent-500);
  border-radius: 999px;
  background: var(--surface-card);
  color: var(--accent-600);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  line-height: 1;
  pointer-events: none;
}
.wt-preview-edge.is-before { left: 2px; }
.wt-preview-edge.is-after { right: 2px; }
.wt-preview-edge::after {
  content: '';
  width: 5px;
  height: 5px;
  margin-left: 3px;
  border-top: 1.5px solid currentColor;
  border-left: 1.5px solid currentColor;
  transform: rotate(-45deg);
}
.wt-preview-edge.is-after::after {
  order: -1;
  margin-right: 3px;
  margin-left: 0;
  transform: rotate(135deg);
}

/* ===== 2026-11-24 全息时间控制台 =====
 * 仅改视觉表面：拖拽 / 滚轮 / 游标命中带、标签避让数学与 timeline_view 落盘不变。 */
.wt {
  margin: 0 16px 14px;
  padding: 12px 16px 13px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 16px;
  background: linear-gradient(145deg, var(--holo-panel-strong), var(--holo-panel));
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(22px) saturate(140%);
  -webkit-backdrop-filter: blur(22px) saturate(140%);
}
.wt::before {
  content: '';
  position: absolute;
  top: -1px;
  right: 18px;
  left: 18px;
  height: 1px;
  pointer-events: none;
  background: linear-gradient(90deg, transparent, var(--holo-accent-bright) 36%, rgba(71, 128, 213, .45) 72%, transparent);
  opacity: .72;
}
.wt:not(.is-expanded) { column-gap: 14px; padding: 11px 14px 12px; }
.wt-now-wrap {
  gap: 1px;
  min-width: 176px;
  padding: 7px 11px;
  border: 1px solid var(--holo-line);
  border-radius: 11px;
  background: color-mix(in srgb, var(--holo-accent) 5%, var(--holo-panel-soft));
  box-shadow: inset 2px 0 0 color-mix(in srgb, var(--holo-accent-bright) 70%, transparent);
}
.wt-now-label { color: var(--holo-accent-strong); font-size: var(--text-xs); font-weight: 650; letter-spacing: .06em; }
.wt-now-label::before {
  width: 5px;
  height: 5px;
  border-radius: 1px;
  background: var(--holo-accent-bright);
  box-shadow: 0 0 8px color-mix(in srgb, var(--holo-accent) 52%, transparent);
  transform: rotate(45deg);
}
.wt-now {
  min-width: 0;
  color: var(--holo-text);
  font-family: inherit;
  font-size: 18px;
  font-weight: 650;
  line-height: 1.3;
  letter-spacing: .01em;
  font-variant-numeric: tabular-nums;
}
.wt-meta { color: var(--holo-muted); font-size: var(--text-xs); }
.wt-meta:hover { color: var(--holo-accent-strong); }
.wt-related { border-color: var(--holo-line); border-radius: 6px; background: color-mix(in srgb, var(--holo-accent) 9%, transparent); color: var(--holo-accent-strong); font-size: var(--text-xs); }

.wt-nav {
  gap: 3px;
  padding: 4px;
  border: 1px solid var(--holo-line);
  border-radius: 12px;
  background: var(--holo-panel-soft);
  box-shadow: inset 0 1px 0 var(--holo-topline);
}
.wt-step {
  width: 28px;
  height: 28px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--holo-muted);
}
.wt:not(.is-expanded) .wt-step { border-color: transparent; background: transparent; }
.wt-step:not(:disabled):hover { border-color: var(--holo-line); background: var(--holo-panel-strong); color: var(--holo-accent-strong); box-shadow: none; }
.wt-play {
  width: 34px;
  height: 34px;
  border: 1px solid var(--holo-line-strong);
  border-radius: 10px;
  background: linear-gradient(135deg, var(--holo-accent-bright), var(--holo-accent));
  color: var(--accent-contrast);
  box-shadow: 0 5px 16px color-mix(in srgb, var(--holo-accent) 28%, transparent), inset 0 1px 0 rgba(255, 255, 255, .32);
}
.wt-play:hover { background: linear-gradient(135deg, var(--holo-accent-bright), var(--holo-accent-strong)); box-shadow: var(--holo-glow); }
.wt-play.playing { background: var(--holo-accent-strong); border-color: var(--holo-accent-bright); }

.wt:not(.is-expanded) .wt-track { height: 76px; }
.wt:not(.is-expanded) .wt-baseline {
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--holo-line-strong) 7%, color-mix(in srgb, var(--holo-accent) 48%, transparent) 52%, var(--holo-line-strong) 93%, transparent);
}
.wt-ticks { color: var(--holo-muted); font-size: var(--text-xs); }
.wt-tick-mark { background: var(--holo-line-strong); }
.wt-ticks .wt-tick.major,
.wt-ticks .wt-tick.is-major { color: var(--holo-text-secondary); }
.wt-cursor {
  width: 2px;
  background: linear-gradient(180deg, transparent, var(--holo-accent-bright) 42%, var(--holo-accent));
  box-shadow: 0 0 9px color-mix(in srgb, var(--holo-accent) 50%, transparent);
}
.wt:not(.is-expanded) .wt-cursor::before {
  bottom: -5px;
  width: 9px;
  height: 9px;
  border: 1px solid var(--holo-panel-strong);
  border-radius: 2px;
  background: var(--holo-accent-bright);
  box-shadow: 0 0 12px color-mix(in srgb, var(--holo-accent) 58%, transparent);
  transform: translateX(-50%) rotate(45deg);
}
.wt-hoverline { background: color-mix(in srgb, var(--holo-accent) 36%, transparent); }
.wt-hovertip,
.wt-hovertip.dragging {
  border: 1px solid var(--holo-line-strong);
  border-radius: 8px;
  background: var(--holo-panel-strong);
  color: var(--holo-text);
  box-shadow: var(--holo-shadow-soft);
  font-family: inherit;
  font-variant-numeric: tabular-nums;
}
.wt-evt { border: 1px solid var(--holo-panel-strong); box-shadow: 0 0 10px color-mix(in srgb, var(--warn) 58%, transparent); }
.wt-stem { border-left-color: color-mix(in srgb, var(--warn) 38%, transparent); }
.wt-label {
  height: 20px;
  padding: 0 7px;
  border: 1px solid color-mix(in srgb, var(--warn) 30%, var(--holo-line));
  border-radius: 7px;
  background: var(--holo-panel-strong);
  color: var(--holo-text-secondary);
  box-shadow: 0 4px 12px rgba(31, 100, 133, .1);
  font-size: var(--text-xs);
}
.wt-label:hover { border-color: var(--warn); background: var(--holo-panel-strong); color: var(--holo-text); box-shadow: 0 5px 16px color-mix(in srgb, var(--warn) 18%, transparent); }
.wt-label.is-related { border-color: var(--holo-accent-bright); background: color-mix(in srgb, var(--holo-accent) 12%, var(--holo-panel-strong)); color: var(--holo-accent-strong); }
.wt-empty { color: var(--holo-muted); letter-spacing: 0; }

.wt-zoom-trigger {
  height: 30px;
  border: 1px solid var(--holo-line);
  border-radius: 9px;
  background: var(--holo-panel-soft);
  color: var(--holo-text-secondary);
}
.wt-zoom-trigger:hover,
.wt-zooms.is-open .wt-zoom-trigger { border-color: var(--holo-line-strong); background: var(--holo-panel-strong); color: var(--holo-accent-strong); }
.wt-seg {
  height: 32px;
  padding: 3px;
  border: 1px solid var(--holo-line);
  border-radius: 10px;
  background: var(--holo-panel-soft);
}
.wt-seg-btn { border-radius: 7px; color: var(--holo-muted); }
.wt-seg-btn.active { background: color-mix(in srgb, var(--holo-accent) 13%, var(--holo-panel-strong)); color: var(--holo-accent-strong); box-shadow: inset 0 0 0 1px var(--holo-line); }
.wt:not(.is-expanded) .wt-zoom-list,
.wt-range,
.wt-ctx,
.wt-fs,
.wt-arc {
  border: 1px solid var(--holo-line-strong);
  border-radius: 12px;
  background: var(--holo-panel-strong);
  color: var(--holo-text);
  box-shadow: var(--holo-shadow);
  backdrop-filter: blur(20px) saturate(140%);
  -webkit-backdrop-filter: blur(20px) saturate(140%);
}
.wt:not(.is-expanded) .wt-zoom.active { background: color-mix(in srgb, var(--holo-accent) 12%, transparent); color: var(--holo-accent-strong); }
.wt-open-badge { border-color: var(--holo-line); border-radius: 8px; background: var(--holo-panel-soft); color: var(--holo-accent-strong); }
.wt-chap { border-color: var(--holo-line); border-radius: 7px; background: var(--holo-panel-soft); color: var(--holo-accent-strong); }
.wt-chap:hover { background: color-mix(in srgb, var(--holo-accent) 13%, var(--holo-panel-strong)); }
.wt-hint { color: var(--holo-muted); }
.wt-preview-dot,
.wt-preview-edge { border-color: var(--holo-accent-bright); background: var(--holo-panel-strong); color: var(--holo-accent-strong); }
.wt-preview-span { border-top-color: var(--holo-accent-bright); }

.wt.is-expanded {
  background: linear-gradient(145deg, var(--holo-panel-strong), var(--holo-panel));
  box-shadow: var(--holo-shadow);
}
.wt.is-expanded .wt-track {
  border: 1px solid var(--holo-line);
  border-radius: 12px;
  background: color-mix(in srgb, var(--holo-panel-soft) 74%, transparent);
  box-shadow: inset 0 1px 0 var(--holo-topline);
}
.wt-range-title,
.wt-fs-title { color: var(--holo-accent-strong); }
.wt-range-ok,
.wt-fs-ok { background: linear-gradient(135deg, var(--holo-accent-bright), var(--holo-accent)); color: var(--accent-contrast); }

@media (max-width: 900px) {
  .wt { margin-inline: 12px; padding-inline: 12px; }
  .wt-now-wrap { min-width: 154px; padding-inline: 9px; }
  .wt-now { font-size: 16px; }
}
.wt:not(.is-expanded)[data-narrow] .wt-now-wrap { min-width: 0; }
</style>
