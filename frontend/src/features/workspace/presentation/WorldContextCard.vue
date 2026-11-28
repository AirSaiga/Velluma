<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { worldApi } from '../../../services/api/domain/world.api'
import type { ContextCard } from '../../../services/api/domain/world.api'
import { formatTime } from '../../world/engine/timeFormat'
import { eventDisplayName } from '../../world/engine/eventTemplates'
import { useFloatingLayer } from '../../../composables/useFloatingLayer'

/**
 * 情境浮卡（docs/world-writing-bridge.md W2 查询闭环）。
 *
 * 触发：选中文本（1-12 字，按名/别名解析）或点击 @/# 提及（实体 id 直取）。
 * 三秒动作：看一眼此刻状态 + 最近编年史（≤ 叙事时刻，防剧透），或深链跳世界页。
 * 解析不到（选中的不是已知实体/地点）→ 静默缺席（直接关闭，不打扰）。
 * 「记一笔」速记入口留给 W3。
 */
const props = defineProps<{
  bookId: string
  chapterId: string
  x: number
  y: number
  anchor?: () => { x: number; y: number } | null
  keyword: string
  entityId?: string | null
  entityKind?: 'character' | 'asset' | null
}>()

const emit = defineEmits<{ close: [] }>()

const router = useRouter()
const card = ref<ContextCard | null>(null)
const rootRef = ref<HTMLElement | null>(null)

// ---- 浮层几何（M6A：useFloatingLayer 实际尺寸 + 钳位/翻转/maxHeight/跟随）----
// 锚=载荷坐标点；尺寸由 ResizeObserver 实测（宽 280 定宽，高随编年史行数变）。
// 卡体挂载即视为 open（关闭由父级 v-if 卸载），resize/scroll 随监听重算。
const cardOpen = ref(true)
const cardSize = ref({ width: 280, height: 160 })
let cardResizeObserver: ResizeObserver | null = null

const { pos, maxHeight } = useFloatingLayer({
  open: cardOpen,
  anchor: () => props.anchor?.() ?? { x: props.x, y: props.y },
  size: cardSize,
  placement: { prefer: 'below', flip: true, align: 'start', gap: 10, margin: 8 },
})

onMounted(() => {
  document.addEventListener('pointerdown', onOutsidePress, true)
  // 尺寸实测：首帧 + 编年史异步灌入后高度变化都会触发 ResizeObserver 重算
  if (rootRef.value && typeof ResizeObserver !== 'undefined') {
    cardSize.value = { width: rootRef.value.offsetWidth, height: rootRef.value.offsetHeight }
    cardResizeObserver = new ResizeObserver((entries) => {
      const last = entries[entries.length - 1]?.contentRect
      if (last) cardSize.value = { width: last.width, height: last.height }
    })
    cardResizeObserver.observe(rootRef.value)
  }
  void loadCard()
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onOutsidePress, true)
  cardResizeObserver?.disconnect()
  cardResizeObserver = null
})

async function loadCard() {
  try {
    card.value = await worldApi.getContextCard(props.bookId, props.chapterId, {
      name: props.keyword,
      entity_id: props.entityId || undefined,
    })
  } catch {
    // 未解析到（404）或网络失败：静默缺席
    emit('close')
  }
}

function onOutsidePress(e: PointerEvent) {
  if (rootRef.value && e.target instanceof Node && !rootRef.value.contains(e.target)) {
    emit('close')
  }
}

const KIND_BADGES: Record<string, string> = {
  character: '角色',
  faction: '势力',
  asset: '资产',
  location: '地点',
}
const kindBadge = computed(() => KIND_BADGES[card.value?.entity_type || ''] || '实体')

const stateLine = computed(() => {
  if (!card.value) return ''
  const c = card.value
  if (c.kind === 'location') {
    return c.controlling_faction ? `${c.controlling_faction} 控制区` : ''
  }
  if (c.alive === null) return ''
  if (!c.alive) return '已死亡'
  const parts = [c.location_name ? `位于${c.location_name}` : '', c.label || '']
  return parts.filter(Boolean).join(' · ') || '有事态记录'
})

const chronicle = computed(() => {
  if (!card.value) return []
  return card.value.kind === 'entity' ? card.value.chronicle : card.value.recent_events
})

function eventLabel(ev: { event_type: string; title?: string | null }) {
  return eventDisplayName(ev)
}

function openInWorld() {
  if (!card.value) return
  const query: Record<string, string> = {
    time: String(card.value.t),
    from: 'chapter',
    chapter: props.chapterId,
  }
  if (card.value.kind === 'entity') query.entity = card.value.id
  else query.loc = card.value.id
  router.push({ path: `/world/${props.bookId}`, query })
  emit('close')
}

/** W3「记一笔」：唤起速记框并预填该实体名（velluma:quick-note 事件解耦） */
function quickNote() {
  if (!card.value) return
  window.dispatchEvent(
    new CustomEvent('velluma:quick-note', { detail: { keyword: card.value.name } }),
  )
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <!-- @pointerdown.prevent：阻止点击卡片引发编辑器选区塌缩（否则选区事件会
         在按钮 click 派发前把卡片关闭——「记一笔/在世界页打开」全部失效）；
         与既有选区菜单的 @mousedown.prevent 同一惯用法 -->
    <div
      ref="rootRef"
      class="wctx-card elev-2"
      :style="{
        left: pos.left + 'px',
        top: pos.top + 'px',
        maxHeight: maxHeight !== null ? maxHeight + 'px' : undefined,
      }"
      @pointerdown.prevent
    >
      <template v-if="card">
        <div class="wctx-head">
          <span class="wctx-badge" :class="{ loc: card.kind === 'location' }">{{ kindBadge }}</span>
          <span class="wctx-name">{{ card.name }}</span>
          <button class="wctx-close" title="关闭" @click="emit('close')">×</button>
        </div>
        <div v-if="stateLine" class="wctx-state">{{ stateLine }}</div>
        <div v-if="card.intro" class="wctx-intro">{{ card.intro }}</div>
        <div v-if="chronicle.length" class="wctx-chronicle">
          <div class="wctx-chronicle-title">{{ card.kind === 'entity' ? '编年史' : '此地事件' }}</div>
          <div v-for="(ev, i) in chronicle" :key="i" class="wctx-chronicle-row">
            <span class="wctx-chronicle-type">{{ eventLabel(ev) }}</span>
            <span class="wctx-chronicle-note">{{ ev.note || '—' }}</span>
            <span class="wctx-chronicle-time">{{ formatTime(ev.time_start) }}</span>
          </div>
        </div>
        <div v-else class="wctx-chronicle-empty">这个时间之前，还没有事情被记下</div>
        <div class="wctx-actions">
          <button class="wctx-link" @click="quickNote">记一笔</button>
          <button class="wctx-link" @click="openInWorld">在世界页打开 →</button>
        </div>
      </template>
      <div v-else class="wctx-loading">查询中…</div>
    </div>
  </Teleport>
</template>

<style scoped>
/* ==== Studio 森林工作壳：情境浮卡（teleport 到 body，自带令牌块）====
 * 冷白实底 + 细线小圆角 + 轻影（撤毛玻璃重影）；徽章=绿 tint 实信息 chip，
 * 编年史=凹面井行 + 细线分隔，动作钮=细线幽灵。浮层几何/钳位逻辑不动。 */
.wctx-card {
  position: fixed;
  z-index: var(--z-pop);
  width: 280px;
  max-width: calc(100vw - 16px);
  background: var(--surface-card);
  border-radius: var(--radius-md);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05), 0 6px 20px rgba(15, 23, 42, 0.08);
  border: 1px solid var(--line-faint);
  padding: 0.65rem 0.75rem;
  font-size: 0.78rem;
  color: var(--text-primary);
  /* M6A：视口不足时按 useFloatingLayer 给的 maxHeight 截断，卡内容内部滚动 */
  overflow-y: auto;
  overscroll-behavior: contain;
}
.wctx-head {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  padding-bottom: 0.45rem;
  border-bottom: 1px solid var(--line-faint);
}
.wctx-badge {
  flex-shrink: 0;
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 9%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-500) 26%, transparent);
  border-radius: var(--radius-xs);
  padding: 0.05rem 0.4rem;
}
.wctx-badge.loc {
  color: var(--text-secondary);
  background: transparent;
  border-color: var(--line-faint);
}
.wctx-name {
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wctx-close {
  margin-left: auto;
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 1rem;
  cursor: pointer;
  line-height: 1;
  padding: 0 0.15rem;
  border-radius: var(--radius-xs);
}
.wctx-close:hover {
  color: var(--text-primary);
}
.wctx-state {
  margin-top: 0.45rem;
  color: var(--accent-500);
  font-size: var(--text-xs);
  font-weight: 500;
}
.wctx-intro {
  margin-top: 0.35rem;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}
.wctx-chronicle {
  margin-top: 0.55rem;
  padding: 0.4rem 0.45rem;
  background: color-mix(in srgb, var(--surface-well) 55%, transparent);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
}
.wctx-chronicle-title {
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.1em;
  color: var(--text-muted);
  margin-bottom: 0.25rem;
}
.wctx-chronicle-row {
  display: flex;
  align-items: baseline;
  gap: 0.4rem;
  font-size: var(--text-xs);
  padding: 0.2rem 0;
}
.wctx-chronicle-row + .wctx-chronicle-row {
  border-top: 1px solid var(--line-faint);
}
.wctx-chronicle-type {
  flex-shrink: 0;
  color: var(--accent-500);
}
.wctx-chronicle-note {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-primary);
}
.wctx-chronicle-time {
  flex-shrink: 0;
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}
.wctx-chronicle-empty {
  margin-top: 0.55rem;
  padding-top: 0.45rem;
  border-top: 1px solid var(--line-faint);
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-style: italic;
}
.wctx-actions {
  margin-top: 0.55rem;
  padding-top: 0.45rem;
  border-top: 1px solid var(--line-faint);
  display: flex;
  justify-content: flex-end;
  gap: 0.375rem;
}
.wctx-link {
  background: transparent;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  color: var(--accent-500);
  font-size: var(--text-xs);
  font-weight: 500;
  cursor: pointer;
  padding: 0.2rem 0.5rem;
  transition: border-color var(--dur-2) var(--ease-out), color var(--dur-2) var(--ease-out);
}
.wctx-link:hover {
  color: var(--accent-500);
  border-color: color-mix(in srgb, var(--accent-500) 45%, var(--line-faint));
}
.wctx-link:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 1px;
}
.wctx-loading {
  color: var(--text-muted);
  font-size: var(--text-xs);
  padding: 0.2rem 0;
}
</style>
