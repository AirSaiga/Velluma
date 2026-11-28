<script setup lang="ts">
/**
 * 世界变更预演托盘。
 *
 * 手编移动草稿与 AI 提案共用同一条「未入账 → 预演 → 确认」呈现线：
 * - 手编草稿可修正人物、起终点、日期与时长，确认后才调世界写接口；
 * - AI 提案只读，采纳仍回到 Setting Chat 的校验/单事务路径，绝不旁路落库。
 */
import { computed } from 'vue'
import Icon from '../../../components/Icon.vue'
import { eventDisplayName } from '../engine/eventTemplates'
import { breakdownTime, fromYMD } from '../engine/timeFormat'
import type { Point, WorldEntity, WorldEvent, WorldLocation } from '../engine/types'

const props = withDefaults(defineProps<{
  draft: WorldEvent | null
  sourceLabel: string
  summary: string
  impacts?: string[]
  warnings?: string[]
  characters: WorldEntity[]
  /** 换人时以新人物此刻位置重建草稿，绝不沿用旧人物路径。 */
  characterStarts: Record<string, { point: Point | null; locationId: string | null }>
  locations: WorldLocation[]
  busy?: boolean
  ai?: boolean
  compare?: 'overlay' | 'before' | 'after'
}>(), {
  impacts: () => [],
  warnings: () => [],
  busy: false,
  ai: false,
  compare: 'overlay',
})

const emit = defineEmits<{
  'update:draft': [draft: WorldEvent]
  apply: []
  cancel: []
  'update:compare': [mode: 'overlay' | 'before' | 'after']
  'open-ai': []
  'pick-to': []
}>()

const isMove = computed(() => props.draft?.event_type === 'move')
const title = computed(() => props.draft ? eventDisplayName(props.draft) : props.summary || '世界变更')
const ymd = computed(() => breakdownTime(props.draft?.time_start ?? 0))
const characterIds = computed(() => stringArray(props.draft?.payload.character_ids))
const fromLocationId = computed(() => stringValue(props.draft?.payload.from_location_id) || props.draft?.location_id || '')
const toLocationId = computed(() => stringValue(props.draft?.payload.to_location_id))
const durationDays = computed(() => Math.max(0, Math.round((props.draft?.time_end ?? 0) - (props.draft?.time_start ?? 0))))
const canApply = computed(() => {
  const d = props.draft
  if (!d || props.busy || props.ai) return false
  if (d.event_type === 'move') {
    const path = pointArray(d.payload.path)
    return characterIds.value.length > 0 && path.length >= 2 && !pointsEqual(path[0], path[path.length - 1])
  }
  return true
})

function stringValue(v: unknown): string {
  return typeof v === 'string' ? v : ''
}
function stringArray(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
}
function pointArray(v: unknown): Point[] {
  if (!Array.isArray(v)) return []
  return v.filter((p): p is Point => Array.isArray(p) && p.length >= 2 && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])))
    .map((p) => [Number(p[0]), Number(p[1])])
}
function pointsEqual(a: Point | undefined, b: Point | undefined): boolean {
  return !!a && !!b && Math.abs(a[0] - b[0]) < 0.001 && Math.abs(a[1] - b[1]) < 0.001
}
function locCoord(id: string): Point | null {
  const loc = props.locations.find((l) => l.id === id)
  return loc?.coord_x != null && loc.coord_y != null ? [loc.coord_x, loc.coord_y] : null
}
function patch(data: Partial<WorldEvent>, payload?: Record<string, unknown>) {
  if (!props.draft) return
  emit('update:draft', { ...props.draft, ...data, payload: { ...props.draft.payload, ...(payload || {}) } })
}
function patchMove(fromId: string, toId: string) {
  if (!props.draft) return
  const oldPath = pointArray(props.draft.payload.path)
  const from = locCoord(fromId) || oldPath[0] || null
  const to = locCoord(toId) || oldPath[oldPath.length - 1] || null
  const middle = oldPath.length > 2 ? oldPath.slice(1, -1) : []
  patch(
    { location_id: fromId || null },
    {
      from_location_id: fromId,
      to_location_id: toId,
      path: from && to ? [from, ...middle, to] : oldPath,
    },
  )
}
function setCharacter(id: string) {
  const start = props.characterStarts[id]
  const fromId = start?.locationId || ''
  patch(
    { participant_ids: [id], location_id: fromId || null },
    {
      character_ids: [id],
      from_location_id: fromId,
      to_location_id: '',
      path: start?.point ? [start.point, start.point] : [],
    },
  )
}
function setDate(part: 'year' | 'month' | 'day', raw: string) {
  if (!props.draft) return
  const n = Number(raw)
  if (!Number.isFinite(n)) return
  const next = { ...ymd.value, [part]: Math.round(n) }
  const start = fromYMD(next.year, next.month, next.day)
  patch({ time_start: start, time_end: start + durationDays.value })
}
function setDuration(raw: string) {
  if (!props.draft) return
  const days = Math.max(0, Math.round(Number(raw) || 0))
  patch({ time_end: props.draft.time_start + days })
}
</script>

<template>
  <section class="wcp" aria-label="世界变更预演">
    <header class="wcp-head">
      <span class="wcp-orb"><Icon name="sparkles" :size="15" /></span>
      <div class="wcp-heading">
        <div class="wcp-kicker">世界预演 <span>未入账</span></div>
        <h2>{{ title }}</h2>
      </div>
      <span class="wcp-source">{{ sourceLabel }}</span>
      <button class="wcp-close" type="button" aria-label="关闭预演" title="关闭预演" @click="emit('cancel')">
        <Icon name="x-mark" :size="14" />
      </button>
    </header>

    <div class="wcp-compare" role="group" aria-label="预演对比方式">
      <button type="button" :class="{ active: compare === 'before' }" :aria-pressed="compare === 'before'" @click="emit('update:compare', 'before')">改动前</button>
      <button type="button" :class="{ active: compare === 'overlay' }" :aria-pressed="compare === 'overlay'" @click="emit('update:compare', 'overlay')">叠加对比</button>
      <button type="button" :class="{ active: compare === 'after' }" :aria-pressed="compare === 'after'" @click="emit('update:compare', 'after')">改动后</button>
      <span>只预演，不写账本</span>
    </div>

    <div class="wcp-scroll">
      <template v-if="draft && isMove && !ai">
        <div class="wcp-grid">
          <label class="wcp-field wcp-field--wide">
            <span>移动人物</span>
            <select :value="characterIds[0] || ''" @change="setCharacter(($event.target as HTMLSelectElement).value)">
              <option value="">选择人物</option>
              <option v-for="c in characters" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
          </label>
          <label class="wcp-field">
            <span>从哪里</span>
            <select :value="fromLocationId" @change="patchMove(($event.target as HTMLSelectElement).value, toLocationId)">
              <option value="">地图上的当前位置</option>
              <option v-for="l in locations" :key="l.id" :value="l.id">{{ l.name }}</option>
            </select>
          </label>
          <label class="wcp-field">
            <span>到哪里</span>
            <select :value="toLocationId" @change="patchMove(fromLocationId, ($event.target as HTMLSelectElement).value)">
              <option value="">地图上的指定点</option>
              <option v-for="l in locations" :key="l.id" :value="l.id">{{ l.name }}</option>
            </select>
          </label>
          <div class="wcp-field wcp-field--wide">
            <span>日期与时长</span>
            <div class="wcp-date">
              第 <input type="number" min="1" :value="ymd.year" aria-label="年" @change="setDate('year', ($event.target as HTMLInputElement).value)" /> 年
              <input type="number" min="1" max="12" :value="ymd.month" aria-label="月" @change="setDate('month', ($event.target as HTMLInputElement).value)" /> 月
              <input type="number" min="1" max="30" :value="ymd.day" aria-label="日" @change="setDate('day', ($event.target as HTMLInputElement).value)" /> 日
              <span>历时</span><input type="number" min="0" :value="durationDays" aria-label="持续天数" @change="setDuration(($event.target as HTMLInputElement).value)" /> 天
            </div>
          </div>
        </div>
        <button type="button" class="wcp-pick" @click="emit('pick-to')">
          <Icon name="map-pin" :size="13" />在地图上点一个终点
        </button>
      </template>

      <p v-if="summary" class="wcp-summary">{{ summary }}</p>
      <ul v-if="impacts.length" class="wcp-impacts">
        <li v-for="(impact, i) in impacts" :key="i">{{ impact }}</li>
      </ul>
      <ul v-if="warnings.length" class="wcp-warnings">
        <li v-for="(warning, i) in warnings" :key="i">{{ warning }}</li>
      </ul>
      <p v-if="ai" class="wcp-ai-note">虚影对应当前勾选的 AI 操作。字段修改与采纳仍在副驾完成，预演不会替代校验。</p>
    </div>

    <footer class="wcp-actions">
      <button v-if="ai" type="button" class="wcp-btn wcp-btn--primary" @click="emit('open-ai')">
        <Icon name="sparkles" :size="13" />去副驾审核与采纳
      </button>
      <template v-else>
        <button type="button" class="wcp-btn" :disabled="busy" @click="emit('cancel')">放弃草稿</button>
        <button type="button" class="wcp-btn wcp-btn--primary" :disabled="!canApply" @click="emit('apply')">
          <Icon name="check" :size="13" />{{ busy ? '正在记入…' : '确认记入世界' }}
        </button>
      </template>
    </footer>
  </section>
</template>

<style scoped>
.wcp {
  position: absolute;
  left: 50%;
  bottom: 18px;
  z-index: 735;
  width: min(590px, calc(100% - 40px));
  max-height: min(620px, calc(100% - 120px));
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  color: var(--text-primary);
  background: color-mix(in srgb, var(--surface-float) 96%, transparent);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
  animation: wcp-in 220ms var(--ease-out);
}
@keyframes wcp-in {
  from { opacity: 0; transform: translate(-50%, 12px) scale(.985); }
  to { opacity: 1; transform: translate(-50%, 0) scale(1); }
}
.wcp-head { display: flex; align-items: center; gap: 10px; padding: 14px 16px 10px; }
.wcp-orb { display: grid; place-items: center; width: 30px; height: 30px; border-radius: 50%; color: var(--accent-600); background: var(--accent-soft); }
.wcp-heading { min-width: 0; flex: 1; }
.wcp-heading h2 { margin: 2px 0 0; font-size: 15px; line-height: 1.35; font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wcp-kicker { font-size: 12px; color: var(--text-secondary); }
.wcp-kicker span { margin-left: 6px; color: var(--accent-600); }
.wcp-source { flex: none; font-size: 12px; color: var(--text-muted); }
.wcp-close { display: grid; place-items: center; width: 30px; height: 30px; border: 0; border-radius: 50%; color: var(--text-muted); background: transparent; cursor: pointer; }
.wcp-close:hover { color: var(--text-primary); background: var(--state-hover); }
.wcp-compare { display: flex; align-items: center; gap: 3px; margin: 0 16px 10px; padding: 3px; border-radius: 9px; background: var(--state-hover); }
.wcp-compare button { min-height: 28px; padding: 3px 10px; border: 0; border-radius: 7px; color: var(--text-secondary); background: transparent; font-size: 12px; cursor: pointer; }
.wcp-compare button.active { color: var(--accent-600); background: var(--surface-card); box-shadow: var(--shadow-sm); }
.wcp-compare > span { margin-left: auto; padding-right: 7px; font-size: 12px; color: var(--text-muted); }
.wcp-scroll { min-height: 0; padding: 0 16px 12px; overflow-y: auto; }
.wcp-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 12px; }
.wcp-field { display: flex; flex-direction: column; gap: 5px; min-width: 0; font-size: 12px; color: var(--text-secondary); }
.wcp-field--wide { grid-column: 1 / -1; }
.wcp-field select, .wcp-field input { min-width: 0; min-height: 32px; padding: 5px 8px; border: 1px solid var(--line); border-radius: 7px; color: var(--text-primary); background: var(--surface-card); font: inherit; }
.wcp-date { display: flex; align-items: center; flex-wrap: wrap; gap: 5px; }
.wcp-date input { width: 48px; }
.wcp-date input:first-of-type { width: 66px; }
.wcp-date > span { margin-left: 8px; }
.wcp-pick { display: inline-flex; align-items: center; gap: 6px; margin-top: 10px; padding: 6px 10px; border: 1px dashed var(--line-strong); border-radius: 8px; color: var(--accent-600); background: transparent; font-size: 12px; cursor: pointer; }
.wcp-summary { margin: 4px 0 8px; font-size: 13px; line-height: 1.65; color: var(--text-primary); white-space: pre-wrap; }
.wcp-impacts, .wcp-warnings { margin: 6px 0 0; padding-left: 18px; font-size: 12px; line-height: 1.65; color: var(--text-secondary); }
.wcp-warnings { color: var(--warn); }
.wcp-ai-note { margin: 8px 0 0; font-size: 12px; line-height: 1.6; color: var(--text-muted); }
.wcp-actions { display: flex; justify-content: flex-end; gap: 8px; padding: 11px 16px; border-top: 1px solid var(--line-faint); }
.wcp-btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 34px; padding: 6px 13px; border: 1px solid var(--line); border-radius: 8px; color: var(--text-secondary); background: var(--surface-card); font-size: 12px; cursor: pointer; }
.wcp-btn--primary { border-color: var(--accent-500); color: #fff; background: var(--accent-500); }
.wcp-btn:disabled { opacity: .45; cursor: not-allowed; }
@media (max-width: 700px) {
  .wcp { bottom: 10px; width: calc(100% - 20px); max-height: calc(100% - 92px); }
  .wcp-grid { grid-template-columns: 1fr; }
  .wcp-field--wide { grid-column: auto; }
  .wcp-compare > span, .wcp-source { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .wcp { animation: none; }
}
:global(.motion-low) .wcp { animation: none; }

/* ===== 2026-11-24 清透全息预演托盘 ===== */
.wcp {
  border: 1px solid var(--holo-line-strong, var(--line));
  border-radius: 16px;
  background: var(--holo-panel-strong, var(--surface-float));
  box-shadow: var(--holo-shadow, var(--shadow-lg));
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.wcp-head { padding: 15px 16px 11px; background: linear-gradient(180deg, var(--holo-panel-strong, transparent), transparent); }
.wcp-orb {
  width: 34px;
  height: 34px;
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 10px;
  background: color-mix(in srgb, var(--holo-accent, var(--accent-500)) 12%, transparent);
  color: var(--holo-accent-strong, var(--accent-600));
  box-shadow: var(--holo-glow, none);
}
.wcp-heading h2 { color: var(--holo-text, var(--text-primary)); }
.wcp-kicker,
.wcp-source { color: var(--holo-muted, var(--text-muted)); }
.wcp-kicker span { color: var(--holo-accent-strong, var(--accent-600)); }
.wcp-close { border-radius: 8px; }
.wcp-close:hover { background: var(--holo-panel-soft, var(--state-hover)); color: var(--holo-accent-strong, var(--accent-600)); }
.wcp-compare { border: 1px solid var(--holo-line, var(--line-faint)); border-radius: 10px; background: var(--holo-panel-soft, var(--state-hover)); }
.wcp-compare button { border-radius: 7px; color: var(--holo-muted, var(--text-secondary)); }
.wcp-compare button.active { background: var(--holo-panel-strong, var(--surface-card)); color: var(--holo-accent-strong, var(--accent-600)); box-shadow: inset 0 0 0 1px var(--holo-line, transparent); }
.wcp-compare > span { color: var(--holo-muted, var(--text-muted)); }
.wcp-field select,
.wcp-field input { border-color: var(--holo-line, var(--line)); border-radius: 8px; background: var(--holo-panel-strong, var(--surface-card)); color: var(--holo-text, var(--text-primary)); }
.wcp-pick { border-color: var(--holo-line-strong, var(--line-strong)); border-radius: 9px; color: var(--holo-accent-strong, var(--accent-600)); }
.wcp-summary,
.wcp-impacts { color: var(--holo-text-secondary, var(--text-secondary)); }
.wcp-actions { border-top-color: var(--holo-line, var(--line-faint)); background: var(--holo-panel-soft, transparent); }
.wcp-btn { border-color: var(--holo-line, var(--line)); border-radius: 9px; background: var(--holo-panel-strong, var(--surface-card)); color: var(--holo-text-secondary, var(--text-secondary)); }
.wcp-btn--primary { border-color: var(--holo-accent, var(--accent-500)); background: linear-gradient(135deg, var(--holo-accent-bright, var(--accent-400)), var(--holo-accent, var(--accent-500))); color: var(--accent-contrast, #fff); box-shadow: var(--holo-glow, none); }
</style>
