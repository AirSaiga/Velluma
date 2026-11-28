<script setup lang="ts">
/**
 * 事件录入/编辑面板（去表单化：选模板 → 预填 → ≤15 秒录一条）。
 *
 * 设计（照搬世界绘卷）：
 * - 表驱动模板（EVENT_TEMPLATES），requiredPayloadFields 决定显示哪些字段
 * - move 的 path 默认 from/to 直线，可「点选途经点」升级为折线（弧长插值已支持任意折线）
 * - territory_change 的 polygon 一律「在地图上圈绘」录入（不再手填坐标文本）
 * - 无专属地点字段的类型（death/battle/alliance/war_declare/coronation/custom）共用
 *   「发生地」行：已知地点下拉，或 point 绘制档在地图上单击取点（存 payload.point；
 *   旧数据 note 里的 @x,y 标记在编辑预填时迁移为结构化点，存盘即洗清 note）
 * - 绘制交互：点「圈绘/点选」→ emit draw-start → 面板收起为顶部悬浮条（drawing prop 驱动
 *   ModalShell minimized，表单状态保留）→ 完成 drawResult 回灌对应字段
 * - 编辑模式：传入 existing 预填并走 updateEvent（event_type 不可改——
 *   payload 语义随类型而定，改类型等于换事件，应删除重建）
 * - 时间精度（18 期 M2）：「明确一天 / 一段时期」分段选项——exact 结束日 = 开始日；
 *   interval 显示结束年月日。非移动新建默认明确一天，移动新建默认一段时期（默认 30 天）；
 *   编辑保留原精度（存量 null / unknown 按既有起止形状推导）。开始日变化不会悄悄改早
 *   作者填过的结束日（只有仍是默认值的结束日才跟着开始日走）；结束倒挂禁提交；
 *   从一段时期收成明确一天时明示「保存后结束日将与开始日相同」。不提供「日期不详」入口。
 */
import { ref, computed, watch } from 'vue'
import ModalShell from '../../../components/ModalShell.vue'
import SegmentedPill from '../../../components/SegmentedPill.vue'
import InlineCreate from './InlineCreate.vue'
import { EVENT_TEMPLATES, getTemplate, EVENT_TYPE_COLOR } from '../engine/eventTemplates'
import { parsePointFromNote, stripPointFromNote } from '../engine/eventPoint'
import { locationPath } from '../engine/locationTree'
import type { EventType, WorldEvent, Point, DrawMode } from '../engine/types'
import { fromYMD, breakdownTime } from '../engine/timeFormat'
import { futureEventWarning } from '../engine/narrativeTimeSource'
import {
  TIME_MODE_OPTIONS,
  collapseNotice,
  defaultDurationDays,
  defaultTimeMode,
  isWritablePrecision,
  submitTimes,
  timeModeOf,
  timeRangeProblem,
  type TimeMode,
} from '../engine/timePrecision'
import { useWorld } from '../composables/useWorld'

/** 绘制回灌结果（WorldView 在 draw-complete 后传入，watch 应用到对应字段） */
interface DrawResult {
  kind: Exclude<DrawMode, null>
  points: Point[]
}

const props = defineProps<{
  bookId: string
  existing?: WorldEvent | null
  /** 正在地图上绘制（面板收起为悬浮条） */
  drawing?: boolean
  drawResult?: DrawResult | null
  /** 新建事件的默认时刻（时间轴游标 / 右键时刻——游标即输入焦点） */
  initialTime?: number | null
  /** 预设事件类型（实体抽屉快捷动作：记录移动/死亡/疆域） */
  initialType?: EventType | null
  /** 预设角色（快捷动作带入实体 id） */
  presetCharacterId?: string | null
}>()
const emit = defineEmits<{
  saved: []
  cancel: []
  'draw-start': [kind: Exclude<DrawMode, null>]
  'draw-finish': []
  'draw-cancel': []
}>()

const { locations, characters, factions, createEvent, updateEvent, chapterAnchors, events } = useWorld()

const isEdit = computed(() => !!props.existing)

// ===== A4 录入侧警示（只提示不拦截）=====
// 事件时刻晚于当前叙事基准（有锚书=最大章锚；无锚书=事件流最大时刻，即未锚章节
// 当前所处的③级叙事时刻）→ 提示「未锚定章节的『此刻』将被拉到第 N 日」。
// 章节锚定信息缺席（无章节数据）或全部章节已锚 → 静默不显示（警示语义为空）。
// 编辑模式同样生效且自洽：编辑当前最大事件本身时不超出自身时刻，不误报。
const futureWarn = computed(() => {
  const t = fromYMD(year.value, month.value, day.value)
  const maxEventTime = events.value.reduce((m, e) => Math.max(m, e.time_start || 0), 0)
  return futureEventWarning({ timeStart: t, chapterAnchors: chapterAnchors.value, maxEventTime })
})

// ===== 表单状态（编辑模式预填）=====
const ex = props.existing
const exYmd = ex
  ? breakdownTime(ex.time_start)
  : props.initialTime != null
    ? breakdownTime(props.initialTime)
    : { year: 1, month: 1, day: 1 }

const selectedType = ref<EventType>(
  (ex?.event_type as EventType) || props.initialType || 'birth',
)
const year = ref(exYmd.year)
const month = ref(exYmd.month)
const day = ref(exYmd.day)

// ===== 时间精度（明确一天 / 一段时期）=====
/** 编辑保留原精度（存量 null / unknown 按既有起止形状推导）；新建按类型默认 */
const timeMode = ref<TimeMode>(ex ? timeModeOf(ex) : defaultTimeMode(selectedType.value))
/** 作者是否手动选过模式：没选过时，切换模板按该类型的默认走 */
const modeTouched = ref(false)
const startTime = computed(() => fromYMD(year.value, month.value, day.value))
/** 「一段时期」的默认结束日：移动 = 开始 + 30 天，其余 = 同一天（作者再改） */
const defaultEndTime = computed(() => startTime.value + defaultDurationDays(selectedType.value))
const initialEnd = ex
  ? breakdownTime(ex.time_end)   // 既有记录的结束日是作者数据：原样预填，绝不自动改
  : breakdownTime(fromYMD(exYmd.year, exYmd.month, exYmd.day) + defaultDurationDays(selectedType.value))
const endYear = ref(initialEnd.year)
const endMonth = ref(initialEnd.month)
const endDay = ref(initialEnd.day)
/**
 * 结束日是否由作者（或既有记录）定下：定下的结束日绝不随开始日自动变化——
 * 开始日改晚 / 改早都不会悄悄把结束日改早；只有仍是默认值的结束日才跟着开始日走。
 */
const endTouched = ref(isEdit.value)
const endTime = computed(() => fromYMD(endYear.value, endMonth.value, endDay.value))
const timeInvalid = computed(() => timeRangeProblem(timeMode.value, startTime.value, endTime.value))
/** 从一段时期收成明确一天：明示结束日将收拢（不静默丢失原区间） */
const timeCollapseNotice = computed(() =>
  // 收拢目标必须是作者当前输入的开始日，不是编辑前的旧开始日。
  collapseNotice(timeMode.value, isEdit.value && ex ? { time_start: startTime.value, time_end: ex.time_end } : null),
)
/** 禁提交的原因（悬停提示）：疆域没圈够 / 结束日倒挂 */
const submitBlockedTitle = computed(() =>
  territoryInvalid.value ? '请先在地图上圈绘至少 3 个顶点的疆域' : timeInvalid.value,
)

function setTimeMode(mode: string) {
  const next = (mode === 'interval' ? 'interval' : 'exact') as TimeMode
  modeTouched.value = true
  if (next === timeMode.value) return
  timeMode.value = next
  if (next === 'interval') applyDefaultEnd()   // 刚展开「一段时期」：结束日先给默认值（跟着开始日走，直到作者改它）
}

/** 结束日回到「该类型的默认值」并重新跟随开始日 */
function applyDefaultEnd() {
  endTouched.value = false
  const d = breakdownTime(defaultEndTime.value)
  endYear.value = d.year
  endMonth.value = d.month
  endDay.value = d.day
}

// 默认结束日跟随开始日（只在作者没动过结束日时；既有记录的结束日视为作者数据）
watch([year, month, day, selectedType], () => {
  if (timeMode.value !== 'interval' || endTouched.value) return
  applyDefaultEnd()
})

// 新建切换模板：没手动选过模式就按该类型默认（移动 = 一段时期，其余 = 明确一天）
watch(selectedType, (type) => {
  if (isEdit.value || modeTouched.value) return
  const next = defaultTimeMode(type)
  if (next === timeMode.value) return
  timeMode.value = next
  if (next === 'interval') applyDefaultEnd()   // 切到「一段时期」：按新类型重算默认结束日（移动 = 开始 + 30 天）
})

/** 无专属地点字段、共用「发生地」行的模板类型 */
const GENERIC_LOC_TYPES: EventType[] = [
  'death',
  'battle',
  'alliance',
  'war_declare',
  'coronation',
  'custom',
]
const showGenericLocation = computed(() => GENERIC_LOC_TYPES.includes(selectedType.value))

// 地图点选的发生地（编辑预填：payload.point 优先；旧 note @x,y 标记迁移进来，存盘即洗清 note）
const exIsGenericLoc = !!ex && GENERIC_LOC_TYPES.includes(ex.event_type as EventType)
const pickedPoint = ref<Point | null>(
  (ex?.payload.point as Point | undefined) ||
    (exIsGenericLoc && ex?.note ? parsePointFromNote(ex.note) : null),
)
const note = ref(ex?.note ? (exIsGenericLoc ? stripPointFromNote(ex.note) : ex.note) : '')
const title = ref(ex?.title || '')
const characterId = ref(
  (ex?.payload.character_id as string | undefined) || props.presetCharacterId || '',
)
const selectedCharacterIds = ref<string[]>(
  (ex?.payload.character_ids as string[] | undefined) ||
    (props.initialType === 'move' && props.presetCharacterId ? [props.presetCharacterId] : []),
)
const fromLocId = ref((ex?.payload.from_location_id as string | undefined) || '')
const toLocId = ref((ex?.payload.to_location_id as string | undefined) || '')
const locId = ref(
  (ex?.payload.location_id as string | undefined) || ex?.location_id || '',
)
const targetId = ref((ex?.payload.target_id as string | undefined) || '')

// move 途经点（不含起终点；提交时 path=[from, ...waypoints, to]）
const waypoints = ref<Point[]>(
  ex?.event_type === 'move'
    ? ((ex.payload.path as Point[] | undefined) || []).slice(1, -1)
    : [],
)

// territory_change 字段（polygon 结构化点数组，地图圈绘录入）
const territoryFactionId = ref((ex?.payload.faction_id as string | undefined) || '')
const territoryAction = ref<'gain' | 'lose' | 'establish'>(
  (ex?.payload.action as 'gain' | 'lose' | 'establish' | undefined) || 'gain',
)
const territoryPolygon = ref<Point[]>((ex?.payload.polygon as Point[] | undefined) || [])

// 当前在画哪一类（驱动悬浮条标题；draw-start 时记录，结果回灌/取消后清空）
const activeDrawKind = ref<Exclude<DrawMode, null> | null>(null)

function toggleCharacter(id: string) {
  const i = selectedCharacterIds.value.indexOf(id)
  if (i === -1) selectedCharacterIds.value = [...selectedCharacterIds.value, id]
  else selectedCharacterIds.value = [...selectedCharacterIds.value.filter((c) => c !== id)]
}

const template = computed(() => getTemplate(selectedType.value))
const requires = (field: string) => (template.value?.requiredPayloadFields || []).includes(field)

function locCoord(id: string): Point | null {
  const loc = locations.value.find((l) => l.id === id)
  if (loc && loc.coord_x != null && loc.coord_y != null) return [loc.coord_x, loc.coord_y]
  return null
}

/** 地点下拉选项：内部构造（有父级）带全路径显示——重名消歧 + 一眼看出是房间级 */
const locOptions = computed(() => {
  const byId = new Map(locations.value.map((l) => [l.id, l]))
  return locations.value.map((l) => ({
    id: l.id,
    label: l.parent_id ? locationPath(l, byId) : l.name,
  }))
})

/** move 起终点均有坐标时才允许点选途经点（否则路径无从锚定） */
const canPickWaypoints = computed(
  () => !!(fromLocId.value && toLocId.value && locCoord(fromLocId.value) && locCoord(toLocId.value)),
)

/** territory gain/establish 必须圈出 ≥3 顶点的多边形，否则禁提交 */
const territoryInvalid = computed(
  () =>
    selectedType.value === 'territory_change' &&
    territoryAction.value !== 'lose' &&
    territoryPolygon.value.length < 3,
)

function startDraw(kind: Exclude<DrawMode, null>) {
  activeDrawKind.value = kind
  emit('draw-start', kind)
}

// 绘制完成 → 结果回灌对应字段
watch(
  () => props.drawResult,
  (r) => {
    if (!r) return
    if (r.kind === 'territory') territoryPolygon.value = [...r.points]
    else if (r.kind === 'move-path') waypoints.value = [...r.points]
    else if (r.kind === 'point') pickedPoint.value = r.points[0] ?? null
    activeDrawKind.value = null
  },
)
// 取消/外部结束绘制 → 清标记（结果保留与否由字段本身决定，取消时 draft 被地图丢弃）
watch(
  () => props.drawing,
  (d) => {
    if (!d) activeDrawKind.value = null
  },
)

const modalTitle = computed(() => {
  if (props.drawing) {
    if (activeDrawKind.value === 'territory') return '疆域圈绘中 · 连点加顶点，双击/Enter 闭合'
    if (activeDrawKind.value === 'move-path') return '途经点选择中 · 连点加途经点，双击/Enter 完成'
    return '位置点选中 · 点击地图任意处取点，Esc 取消'
  }
  return isEdit.value ? '编辑事件' : '记录事件'
})

/** Enter 提交（焦点在按钮上时跳过——按钮有自己的点击语义） */
function onEnter(e: KeyboardEvent) {
  if ((e.target as HTMLElement).tagName === 'BUTTON') return
  submit()
}

async function submit() {
  if (territoryInvalid.value || timeInvalid.value) return
  // 明确一天：结束日 = 开始日；一段时期：结束日取表单（倒挂已在上面拦住）
  const times = submitTimes(timeMode.value, startTime.value, endTime.value)
  const t = times.time_start
  let payload: Record<string, unknown> = {}
  let timeEnd = times.time_end
  let eventLocationId: string | null = locId.value || null

  if (selectedType.value === 'birth') {
    payload = { character_id: characterId.value, location_id: locId.value || null }
  } else if (selectedType.value === 'death') {
    payload = { character_id: characterId.value }
  } else if (selectedType.value === 'move') {
    const cids = selectedCharacterIds.value
    const fromC = locCoord(fromLocId.value)
    const toC = locCoord(toLocId.value)
    payload = {
      character_ids: cids,
      from_location_id: fromLocId.value,
      to_location_id: toLocId.value,
      path: fromC && toC ? [fromC, ...waypoints.value, toC] : [],
    }
    // move 的持续区间由「一段时期」的结束日承载（新建默认开始 + 30 天；编辑保留原时长）
    eventLocationId = fromLocId.value || null
  } else if (selectedType.value === 'found' || selectedType.value === 'destroy') {
    payload = { target_id: targetId.value }
    eventLocationId = targetId.value || null
  } else if (selectedType.value === 'territory_change') {
    const polygon = territoryAction.value === 'lose' ? [] : territoryPolygon.value
    payload = {
      faction_id: territoryFactionId.value,
      polygon,
      action: territoryAction.value,
    }
  }

  // 共用「发生地」组的地图点选：结构化存 payload.point（落图优先级见 eventPoint.ts）
  if (GENERIC_LOC_TYPES.includes(selectedType.value) && pickedPoint.value) {
    payload.point = [...pickedPoint.value]
  }

  if (isEdit.value && ex) {
    await updateEvent(props.bookId, ex.id, {
      time_start: t,
      time_end: timeEnd,
      // 存量 null / unknown 只读：编辑其它字段时不顺带迁移精度；exact / interval 才按表单写入。
      time_precision: isWritablePrecision(ex.time_precision) ? times.time_precision : undefined,
      location_id: eventLocationId,
      payload,
      note: note.value,
      title: title.value.trim(),
    })
  } else {
    await createEvent(props.bookId, {
      event_type: selectedType.value,
      time_start: t,
      time_end: timeEnd,
      time_precision: times.time_precision,
      location_id: eventLocationId,
      payload,
      note: note.value,
      title: title.value.trim(),
    })
  }
  emit('saved')
}
</script>

<template>
  <ModalShell
    :title="modalTitle"
    :subtitle="drawing ? '' : '世界的现状都由你记下的事件推算而来——谁在哪、谁活着、疆域如何'"
    width="480px"
    :minimized="drawing"
    @close="emit('cancel')"
  >
    <!-- 收起态悬浮条动作 -->
    <template #bar-actions>
      <button class="bar-btn" @click="emit('draw-cancel')">取消</button>
      <button class="bar-btn bar-btn--primary btn-primary-instrument" @click="emit('draw-finish')">完成</button>
    </template>
    <div class="qc-body" @keydown.enter="onEnter">
    <!-- 模板选择（编辑模式锁定类型） -->
    <div class="qc-row">
      <label class="qc-label">模板</label>
      <div v-if="!isEdit" class="qc-templates">
        <button
          v-for="t in EVENT_TEMPLATES"
          :key="t.type"
          class="qc-tpl"
          :class="{ active: t.type === selectedType }"
          @click="selectedType = t.type"
        >
          <span class="qc-dot" :style="{ background: EVENT_TYPE_COLOR[t.type] }"></span>
          {{ t.label }}
        </button>
      </div>
      <div v-else class="qc-templates">
        <span class="qc-tpl qc-tpl--locked active">
          <span class="qc-dot" :style="{ background: EVENT_TYPE_COLOR[selectedType] }"></span>
          {{ template?.label }}
        </span>
      </div>
      <div class="qc-desc">{{ template?.description }}</div>
    </div>

    <div class="qc-row">
      <label class="qc-label">标题</label>
      <input
        v-model="title"
        :placeholder="`（可选）不起名就显示「${template?.label}」`"
        maxlength="200"
        class="qc-input"
      />
    </div>

    <div class="qc-row">
      <label class="qc-label">时间</label>
      <!-- 明确一天 / 一段时期（18 期 M2）：只有两种选择，不提供「日期不详」 -->
      <SegmentedPill class="qc-time-mode" :options="TIME_MODE_OPTIONS" :model-value="timeMode" @update:model-value="setTimeMode" />
      <div class="qc-time qc-time--row">
        <span v-if="timeMode === 'interval'" class="qc-time-tag">开始</span>
        第 <input v-model.number="year" type="number" min="1" class="qc-num" /> 年
        <input v-model.number="month" type="number" min="1" max="12" class="qc-num" /> 月
        <input v-model.number="day" type="number" min="1" max="30" class="qc-num" /> 日
      </div>
      <div v-if="timeMode === 'interval'" class="qc-time qc-time--row">
        <span class="qc-time-tag">结束</span>
        第
        <input v-model.number="endYear" type="number" min="1" class="qc-num" @input="endTouched = true" /> 年
        <input v-model.number="endMonth" type="number" min="1" max="12" class="qc-num" @input="endTouched = true" /> 月
        <input v-model.number="endDay" type="number" min="1" max="30" class="qc-num" @input="endTouched = true" /> 日
      </div>
      <div v-if="timeInvalid" class="qc-hint qc-hint--warn">{{ timeInvalid }}</div>
      <div v-else-if="timeCollapseNotice" class="qc-hint qc-hint--warn">{{ timeCollapseNotice }}</div>
      <div v-if="futureWarn" class="qc-hint qc-hint--warn">⚠ {{ futureWarn }}</div>
    </div>

    <div v-if="requires('character_id')" class="qc-row">
      <label class="qc-label">角色</label>
      <div class="qc-selrow">
        <select v-model="characterId" class="qc-select">
          <option value="">选择角色</option>
          <option v-for="c in characters" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
        <InlineCreate :book-id="bookId" kind="character" @created="characterId = $event.id" />
      </div>
    </div>

    <div v-if="selectedType === 'birth'" class="qc-row">
      <label class="qc-label">出生地</label>
      <div class="qc-selrow">
        <select v-model="locId" class="qc-select">
          <option value="">（无）</option>
          <option v-for="l in locOptions" :key="l.id" :value="l.id">{{ l.label }}</option>
        </select>
        <InlineCreate :book-id="bookId" kind="location" @created="locId = $event.id" />
      </div>
    </div>

    <template v-if="selectedType === 'move'">
      <div class="qc-row">
        <label class="qc-label">角色（可多选）</label>
        <div class="qc-chips">
          <button
            v-for="c in characters"
            :key="c.id"
            type="button"
            class="qc-chip"
            :class="{ active: selectedCharacterIds.includes(c.id) }"
            @click="toggleCharacter(c.id)"
          >{{ c.name }}</button>
          <span v-if="!characters.length" class="qc-empty-hint">点 ＋ 快速创建角色</span>
          <InlineCreate :book-id="bookId" kind="character" @created="toggleCharacter($event.id)" />
        </div>
      </div>
      <div class="qc-grid2">
        <div class="qc-row">
          <label class="qc-label">从</label>
          <div class="qc-selrow">
            <select v-model="fromLocId" class="qc-select">
              <option value="">起点</option>
              <option v-for="l in locOptions" :key="l.id" :value="l.id">{{ l.label }}</option>
            </select>
            <InlineCreate :book-id="bookId" kind="location" @created="fromLocId = $event.id" />
          </div>
        </div>
        <div class="qc-row">
          <label class="qc-label">到</label>
          <div class="qc-selrow">
            <select v-model="toLocId" class="qc-select">
              <option value="">终点</option>
              <option v-for="l in locOptions" :key="l.id" :value="l.id">{{ l.label }}</option>
            </select>
            <InlineCreate :book-id="bookId" kind="location" @created="toLocId = $event.id" />
          </div>
        </div>
      </div>
      <div v-if="fromLocId && toLocId" class="qc-path-row">
        <template v-if="canPickWaypoints">
          <button
            v-if="waypoints.length === 0"
            type="button"
            class="qc-draw-btn"
            @click="startDraw('move-path')"
          >
            在地图上点选途经点
          </button>
          <div v-else class="qc-draw-summary">
            <span class="qc-draw-ok">✓ 起点 → {{ waypoints.length }} 个途经点 → 终点</span>
            <button type="button" class="qc-link" @click="startDraw('move-path')">重新点选</button>
            <button type="button" class="qc-link" @click="waypoints = []">清除</button>
          </div>
        </template>
        <div class="qc-hint">
          {{ waypoints.length ? '路径沿「起点→途经点→终点」折线，在途位置按弧长插值' : '不点选则自动从「起点→终点」连成直线（在途位置沿路插值）' }}
        </div>
      </div>
    </template>

    <div v-if="requires('target_id')" class="qc-row">
      <label class="qc-label">目标地点</label>
      <div class="qc-selrow">
        <select v-model="targetId" class="qc-select">
          <option value="">选择地点</option>
          <option v-for="l in locOptions" :key="l.id" :value="l.id">{{ l.label }}</option>
        </select>
        <InlineCreate :book-id="bookId" kind="location" @created="targetId = $event.id" />
      </div>
    </div>

    <template v-if="selectedType === 'territory_change'">
      <div class="qc-grid2">
        <div class="qc-row">
          <label class="qc-label">势力</label>
          <div class="qc-selrow">
            <select v-model="territoryFactionId" class="qc-select">
              <option value="">选择势力</option>
              <option v-for="f in factions" :key="f.id" :value="f.id">{{ f.name }}</option>
            </select>
            <InlineCreate :book-id="bookId" kind="faction" @created="territoryFactionId = $event.id" />
          </div>
        </div>
        <div class="qc-row">
          <label class="qc-label">动作</label>
          <select v-model="territoryAction" class="qc-select">
            <option value="gain">获得/设定疆域</option>
            <option value="establish">建立（首次出现）</option>
            <option value="lose">失去全部疆域</option>
          </select>
        </div>
      </div>
      <div v-if="territoryAction !== 'lose'" class="qc-row">
        <label class="qc-label">疆域范围</label>
        <button
          v-if="territoryPolygon.length === 0"
          type="button"
          class="qc-draw-btn"
          @click="startDraw('territory')"
        >
          在地图上圈绘
        </button>
        <div v-else class="qc-draw-summary">
          <span class="qc-draw-ok">✓ 已圈绘 {{ territoryPolygon.length }} 个顶点</span>
          <button type="button" class="qc-link" @click="startDraw('territory')">重新圈绘</button>
          <button type="button" class="qc-link" @click="territoryPolygon = []">清除</button>
        </div>
        <div class="qc-hint" :class="{ 'qc-hint--warn': territoryInvalid }">
          {{ territoryInvalid ? '需要至少 3 个顶点才能构成疆域' : '拖时间线可见疆域随时间变化' }}
        </div>
      </div>
    </template>

    <!-- 无专属地点字段的类型：发生地 = 已知地点下拉 或 地图上点选任意点 -->
    <div v-if="showGenericLocation" class="qc-row">
      <label class="qc-label">发生地</label>
      <div class="qc-selrow">
        <select v-model="locId" class="qc-select">
          <option value="">选择已知地点（可选）</option>
          <option v-for="l in locOptions" :key="l.id" :value="l.id">{{ l.label }}</option>
        </select>
        <InlineCreate :book-id="bookId" kind="location" @created="locId = $event.id" />
      </div>
      <div class="qc-path-row">
        <button
          v-if="!pickedPoint"
          type="button"
          class="qc-draw-btn"
          @click="startDraw('point')"
        >
          在地图上点选位置
        </button>
        <div v-else class="qc-draw-summary">
          <span class="qc-draw-ok">✓ 已在地图上点选位置</span>
          <button type="button" class="qc-link" @click="startDraw('point')">重新点选</button>
          <button type="button" class="qc-link" @click="pickedPoint = null">清除</button>
        </div>
        <div class="qc-hint qc-hint--dim">
          不选也不点，事件只进时间轴不上图；两者都填时以地图点选为准
        </div>
      </div>
    </div>

    <div class="qc-row">
      <label class="qc-label">备注</label>
      <input v-model="note" placeholder="（可选）发生了什么" class="qc-input" />
    </div>
    </div>

    <template #footer>
      <button class="wbtn" @click="emit('cancel')">取消</button>
      <button
        class="wbtn wbtn--primary btn-primary-instrument"
        :disabled="territoryInvalid || !!timeInvalid"
        :title="submitBlockedTitle"
        @click="submit"
      >
        {{ isEdit ? '保存修改' : '记录' }}
      </button>
    </template>
  </ModalShell>
</template>

<style scoped>
.qc-row {
  margin-bottom: 14px;
}
.qc-label {
  display: block;
  font-size: var(--text-xs);
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.qc-templates {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.qc-tpl {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border: 1px solid var(--line-faint);
  border-radius: 9999px;
  background: var(--bg-canvas);
  font-size: var(--text-xs);
  color: var(--text-secondary);
  font-family: inherit;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), opacity var(--dur-1) var(--ease-out);
}
.qc-tpl:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.qc-tpl.active {
  border-color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  color: var(--accent-500);
  font-weight: 600;
}
.qc-tpl--locked {
  cursor: default;
}
.qc-dot {
  width: 7px;
  height: 7px;
  border-radius: 9999px;
}
.qc-desc {
  font-size: var(--text-xs);
  color: var(--text-muted);
  margin-top: 7px;
}
.qc-time {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}
/* 明确一天 / 一段时期 分段选项（SegmentedPill 自带 100% 宽），起止两行各带标签 */
.qc-time-mode {
  margin-bottom: 8px;
}
.qc-time--row {
  margin-bottom: 6px;
}
.qc-time-tag {
  min-width: 2.5em;
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.qc-num {
  width: 56px;
  padding: 6px 8px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: ui-monospace, monospace;
}
.qc-num:focus {
  outline: none;
  border-color: var(--accent-500);
}
.qc-input,
.qc-select {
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
.qc-input:focus,
.qc-select:focus {
  outline: none;
  border-color: var(--accent-500);
  box-shadow: var(--ring-soft);
}
.qc-selrow {
  display: flex;
  align-items: center;
  gap: 6px;
}
.qc-selrow .qc-select {
  flex: 1;
  min-width: 0;
}
.qc-grid2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.qc-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.qc-chip {
  padding: 5px 12px;
  border: 1px solid var(--line-faint);
  border-radius: 9999px;
  background: var(--bg-canvas);
  font-size: var(--text-xs);
  color: var(--text-secondary);
  font-family: inherit;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), opacity var(--dur-1) var(--ease-out);
}
.qc-chip.active {
  border-color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 12%, transparent);
  color: var(--accent-500);
  font-weight: 600;
}
.qc-empty-hint {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.qc-hint {
  font-size: var(--text-xs);
  color: var(--foreshadow);
  margin-top: 5px;
}
.qc-hint--dim {
  color: var(--text-muted);
}
.qc-hint--warn {
  color: var(--warn);
}

/* 绘制入口按钮：虚线框，邀请「去地图上画」 */
.qc-draw-btn {
  width: 100%;
  padding: 9px 12px;
  border: 1.5px dashed var(--accent-500);
  border-radius: 9px;
  background: color-mix(in srgb, var(--accent-500) 5%, transparent);
  color: var(--accent-500);
  font-size: var(--text-sm);
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease, opacity 0.15s ease;
}
.qc-draw-btn:hover {
  background: color-mix(in srgb, var(--accent-500) 12%, transparent);
}
.qc-draw-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--text-xs);
}
.qc-draw-ok {
  color: var(--text-primary);
  font-weight: 600;
}
.qc-link {
  border: none;
  background: none;
  padding: 0;
  font-size: var(--text-xs);
  color: var(--accent-500);
  font-family: inherit;
  cursor: pointer;
}
.qc-link:hover {
  text-decoration: underline;
}
.qc-path-row {
  margin-top: 4px;
}

/* 悬浮条按钮（收起态） */
.bar-btn {
  padding: 5px 14px;
  border: 1px solid var(--line-faint);
  border-radius: 999px;
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), opacity var(--dur-1) var(--ease-out);
}
.bar-btn:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.bar-btn--primary {
}
.bar-btn--primary:hover {
  background: var(--accent-600);
  border-color: var(--accent-600);
  color: var(--bg-canvas);
}
.wbtn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

/* footer 按钮（与 WorldView 同一套 wbtn 体系，模态内局部复刻） */
.wbtn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 16px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.15s ease-out, background-color 0.15s ease-out, color 0.15s ease-out, box-shadow 0.15s ease-out, opacity 0.15s ease-out;
}
.wbtn:hover:not(:disabled) {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
}
.wbtn--primary {
}
.wbtn--primary:hover:not(:disabled) {
  background: var(--accent-600);
  border-color: var(--accent-600);
  color: var(--bg-canvas);
  box-shadow: var(--glow-accent);
}
</style>
