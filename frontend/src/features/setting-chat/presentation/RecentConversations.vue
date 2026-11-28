<script setup lang="ts">
/**
 * 会话索引带（纯 props/emits + 本地展开态）：Studio 工作壳的顶部横向带。
 *
 * 收起态：一行「当前会话 + 最近几条的索引签」，不占纵向空间；
 * 展开态：全部历史会话的横向索引网格（新会话按钮在带首）。
 * 新建会话 / 切换历史会话（持久会话重开可续）仍全部上抛。
 *
 * variant="menu"（2026-11-23 dock 对稿）：同一份数据与事件，只换壳——
 * 头部一枚「当前会话 ▾」触发钮，点开向下弹会话列表（新会话在弹层头行）。
 * 不复制交互逻辑：emit 的仍是同一个 new / select。
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { SettingChatDomain, SettingConversation } from '../../../services/api/domain/settingChat.api'
import Icon from '../../../components/Icon.vue'
import { statusLabel } from '../engine/settingChatEngine'
import { conversationDisplayName, sessionMenuLabel } from '../engine/workspaceMode'

const props = defineProps<{
  conversations: SettingConversation[]
  activeId: string
  domain: SettingChatDomain
  busy: boolean
  /** 渲染壳：band=顶部索引带（默认）；menu=头部下拉菜单（dock） */
  variant?: 'band' | 'menu'
}>()

const emit = defineEmits<{
  new: []
  select: [id: string]
}>()

const DOMAIN_TITLES: Record<SettingChatDomain, string> = {
  world: '世界设定',
  outline: '章节大纲',
  style: '文风',
}

/** 本地带展开态（纯视觉，不涉会话数据/业务） */
const expanded = ref(false)

const activeConversation = computed(() => props.conversations.find((c) => c.id === props.activeId) ?? null)
/** 收起态索引签：当前会话以外的最近 4 条 */
const peekList = computed(() =>
  props.conversations.filter((c) => c.id !== props.activeId).slice(0, 4),
)
const othersCount = computed(() => Math.max(0, props.conversations.length - 1 - peekList.value.length))

function formatTime(iso: string): string {
  if (!iso) return ''
  return iso.replace('T', ' ').slice(0, 16)
}

// ===== menu 壳（dock 头部）：触发钮文案 + 点外/Esc 收起，焦点回触发钮 =====
const rootRef = ref<HTMLElement | null>(null)
const triggerRef = ref<HTMLButtonElement | null>(null)
const menuLabel = computed(() => sessionMenuLabel(props.conversations, props.activeId))

/** 副作用：展开期间挂 window pointerdown，点在菜单之外即收起（卸载必摘） */
function onDocPointerDown(e: PointerEvent) {
  if (!expanded.value) return
  const el = e.target as Node | null
  if (el && rootRef.value?.contains(el)) return
  expanded.value = false
}
watch(expanded, (open) => {
  if (open) window.addEventListener('pointerdown', onDocPointerDown)
  else window.removeEventListener('pointerdown', onDocPointerDown)
})
onBeforeUnmount(() => window.removeEventListener('pointerdown', onDocPointerDown))

function closeMenu(refocus = false) {
  if (!expanded.value) return
  expanded.value = false
  if (refocus) triggerRef.value?.focus()
}
function choose(id: string) {
  emit('select', id)
  closeMenu()
}
function createNew() {
  emit('new')
  closeMenu(true)
}
function onMenuKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.stopPropagation()
    closeMenu(true)
  }
}
</script>

<template>
  <!-- menu 壳（dock 头部）：当前会话 ▾ + 向下弹层 -->
  <section
    v-if="variant === 'menu'"
    ref="rootRef"
    class="smenu"
    :class="{ 'is-open': expanded }"
    aria-label="会话"
    @keydown="onMenuKeydown"
  >
    <button
      ref="triggerRef"
      type="button"
      class="smenu-trigger"
      :aria-expanded="expanded"
      aria-haspopup="menu"
      title="切换或新建会话（收起窗口不会删除会话）"
      @click="expanded = !expanded"
    >
      <Icon name="chat-bubble-left-right" :size="12" />
      <span class="smenu-label">{{ menuLabel }}</span>
      <Icon name="chevron-down" :size="10" class="smenu-caret" />
    </button>
    <div v-if="expanded" class="smenu-pop" role="menu" aria-label="会话列表">
      <div class="smenu-head">
        <span>会话 · {{ conversations.length }}</span>
        <button type="button" class="smenu-new" role="menuitem" :disabled="busy" @click="createNew">
          <Icon name="plus" :size="11" />新会话
        </button>
      </div>
      <div class="smenu-list">
        <button
          v-for="(c, i) in conversations"
          :key="c.id"
          type="button"
          class="smenu-item"
          :class="{ 'is-active': c.id === activeId }"
          role="menuitemradio"
          :aria-checked="c.id === activeId"
          :disabled="busy"
          @click="choose(c.id)"
        >
          <span class="smenu-item-title">{{ conversationDisplayName(c, i) }}</span>
          <span class="smenu-item-meta">
            {{ statusLabel(c.status) }}<template v-if="c.updated_at"> · {{ formatTime(c.updated_at) }}</template>
          </span>
        </button>
        <p v-if="!conversations.length" class="smenu-empty">还没有会话——点「新会话」开始商量。</p>
      </div>
      <p class="smenu-note">收起窗口不会删除会话；未采纳的提案也会保留，随时回来继续。</p>
    </div>
  </section>

  <section v-else class="band" :class="{ 'is-open': expanded }" aria-label="会话索引带">
    <div class="band-row">
      <button
        type="button"
        class="band-toggle"
        :aria-expanded="expanded"
        :aria-label="expanded ? '收起会话索引' : '展开会话索引'"
        @click="expanded = !expanded"
      >
        <span class="band-label">{{ DOMAIN_TITLES[domain] }} · 会话</span>
        <span class="band-count tnum" aria-hidden="true">{{ conversations.length }}</span>
        <span class="band-caret" aria-hidden="true">{{ expanded ? '▲' : '▼' }}</span>
      </button>

      <!-- 收起态：当前会话 + 邻近索引签（一眼知位、一击直达） -->
      <div v-if="!expanded" class="band-peek">
        <button
          v-if="activeConversation"
          type="button"
          class="band-chip is-active"
          :disabled="busy"
          :aria-current="'true'"
          :title="`${activeConversation.title}（当前）`"
          @click="emit('select', activeConversation.id)"
        >{{ activeConversation.title || '(未命名会话)' }}</button>
        <button
          v-for="c in peekList"
          :key="c.id"
          type="button"
          class="band-chip"
          :disabled="busy"
          :title="`${c.title} · ${statusLabel(c.status)}${c.updated_at ? ' · ' + formatTime(c.updated_at) : ''}`"
          @click="emit('select', c.id)"
        >{{ c.title || '(未命名会话)' }}</button>
        <span v-if="othersCount > 0" class="band-more tnum">+{{ othersCount }}</span>
      </div>

      <div class="band-actions">
        <span v-if="expanded" class="band-note">关闭窗口不会删除会话；未采纳的提案也会保留，随时回来继续。</span>
        <button type="button" class="band-new" :disabled="busy" @click="emit('new')">＋ 新会话</button>
      </div>
    </div>

    <!-- 展开态：横向索引网格 -->
    <div v-if="expanded" class="band-grid">
      <button
        v-for="c in conversations"
        :key="c.id"
        type="button"
        class="band-item"
        :class="{ 'is-active': c.id === activeId }"
        :disabled="busy"
        :aria-current="c.id === activeId ? 'true' : undefined"
        @click="emit('select', c.id)"
      >
        <span class="band-item-title">{{ c.title || '(未命名会话)' }}</span>
        <span class="band-item-meta">
          <span>{{ statusLabel(c.status) }}</span>
          <span v-if="c.updated_at" class="tnum">{{ formatTime(c.updated_at) }}</span>
        </span>
      </button>
    </div>
  </section>
</template>

<style scoped>
/* ===== menu 壳（dock 头部）：一枚会话签 + 向下弹层；哑光近实色，长文本不糊 ===== */
.smenu {
  position: relative;
  flex: none;
  min-width: 0;
  max-width: 46%;
}
.smenu-trigger {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: var(--text-xs);
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.smenu-trigger:hover,
.smenu.is-open .smenu-trigger {
  border-color: var(--hover-line);
  background: var(--state-hover);
  color: var(--text-primary);
}
.smenu-trigger:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.smenu-trigger svg:first-child { color: var(--accent-500); flex: none; }
.smenu-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 9em;
  font-weight: 600;
}
.smenu-caret { flex: none; color: var(--text-muted); transition: transform var(--dur-1) var(--ease-out); }
.smenu.is-open .smenu-caret { transform: rotate(180deg); }
.smenu-pop {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 30;
  width: min(272px, 72vw);
  padding: 6px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-float);
  box-shadow: var(--shadow-lg);
  animation: smenu-in var(--dur-2) var(--ease-out);
}
@keyframes smenu-in {
  from { opacity: 0; transform: translateY(-4px); }
  to { opacity: 1; transform: translateY(0); }
}
.smenu-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 6px 8px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  border-bottom: 1px solid var(--line-faint);
}
.smenu-new {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px 8px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-primary);
  font-family: inherit;
  font-size: var(--text-xs);
  cursor: pointer;
}
.smenu-new:hover:not(:disabled) { border-color: var(--accent-500); color: var(--accent-600, var(--accent-500)); }
.smenu-new:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.smenu-new:disabled { opacity: 0.5; cursor: not-allowed; }
.smenu-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 304px;
  overflow-y: auto;
  padding: 4px 0;
}
.smenu-item {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-height: 40px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}
.smenu-item:hover:not(:disabled) { background: var(--state-hover); }
.smenu-item:focus-visible { outline: none; border-color: var(--accent-500); box-shadow: var(--ring-soft); }
.smenu-item.is-active {
  border-color: color-mix(in srgb, var(--accent-500) 24%, transparent);
  background: var(--state-selected);
}
.smenu-item:disabled { opacity: 0.6; cursor: wait; }
.smenu-item-title {
  overflow: hidden;
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.smenu-item-meta {
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.smenu-empty,
.smenu-note {
  margin: 0;
  padding: 6px 8px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}
.smenu-note { border-top: 1px solid var(--line-faint); padding-top: 8px; }
@media (prefers-reduced-motion: reduce) {
  .smenu-pop { animation: none; }
}
.motion-low .smenu-pop { animation: none; }

/* 顶部索引带：细线围合的浅台面；收起一行，展开铺一层索引网格 */
.band {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  background: var(--surface-panel);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
}
.band-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-width: 0;
}
.band-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  border: none;
  background: transparent;
  padding: 2px 4px;
  cursor: pointer;
  color: var(--text-secondary);
  border-radius: var(--radius-xs);
}
.band-toggle:hover { color: var(--text-primary); background: var(--state-hover); }
.band-toggle:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.band-label {
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-eyebrow);
}
.band-count {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.band-caret {
  font-size: 8px;
  color: var(--text-muted);
}

/* 收起态索引签：细线小签，当前会话以 accent 细边定音 */
.band-peek {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
}
.band-chip {
  max-width: 12rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  padding: 3px 10px;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out);
}
.band-chip:hover:not(:disabled) {
  color: var(--text-primary);
  border-color: var(--line-strong);
}
.band-chip:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.band-chip.is-active {
  color: var(--accent-600, var(--accent-500));
  border-color: color-mix(in srgb, var(--accent-500) 40%, transparent);
  font-weight: 600;
}
.band-chip:disabled { opacity: 0.6; cursor: wait; }
.band-more {
  font-size: var(--text-xs);
  color: var(--text-muted);
  flex-shrink: 0;
}

.band-actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin-left: auto;
  flex-shrink: 0;
}
.band-note {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.band-new {
  flex-shrink: 0;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-primary);
  font-size: var(--text-xs);
  padding: 2px 10px;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out);
}
.band-new:hover:not(:disabled) { border-color: var(--accent-500); color: var(--accent-600, var(--accent-500)); }
.band-new:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.band-new:disabled { opacity: 0.5; cursor: not-allowed; }

/* 展开态索引网格：自适应列，签式卡 */
.band-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(13rem, 1fr));
  gap: 6px;
  padding-top: var(--space-2);
  border-top: 1px solid var(--line-faint);
}
.band-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  text-align: left;
  border: 1px solid var(--line-faint);
  border-left: 2px solid var(--line-faint);
  border-radius: var(--radius-xs);
  background: var(--surface-card);
  padding: var(--space-2) var(--space-3);
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out);
}
.band-item:hover:not(:disabled) { background: var(--state-hover); }
.band-item:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.band-item.is-active {
  border-left-color: var(--accent-500);
  background: var(--state-selected);
}
.band-item:disabled { opacity: 0.6; cursor: wait; }
.band-item-title {
  font-size: var(--text-sm);
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.band-item.is-active .band-item-title { font-weight: 600; }
.band-item-meta {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  font-size: var(--text-xs);
  color: var(--text-muted);
}

/* 窄屏：索引签行允许换行，动作钮不挤丢 */
@media (max-width: 720px) {
  .band-row { flex-wrap: wrap; }
  .band-peek { flex-wrap: wrap; }
  .band-actions { margin-left: 0; }
}
</style>
