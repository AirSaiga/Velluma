<script setup lang="ts">
/**
 * 世界页搜索框（纯 props/emits）：顶栏里的一个输入 + 下拉结果。
 * Ctrl/⌘+K 全局唤起；↑↓ 选择、Enter 直达、Esc 收起、点外收起。
 * 拼音引擎经 ensurePinyin 懒加载（首次唤起才拉取），未就绪前退化为子串匹配。
 * 选中只 emit select——开抽屉 / 飞过去由容器决定。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Icon from '../../../components/Icon.vue'
import { ensurePinyin } from '../engine/pinyinMatch'
import { searchWorld, type WorldSearchItem } from '../engine/worldSearch'

const props = defineProps<{
  index: WorldSearchItem[]
}>()

const emit = defineEmits<{
  select: [item: WorldSearchItem]
}>()

const open = ref(false)
const draft = ref('')
const active = ref(0)
const rootRef = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLInputElement | null>(null)

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || '')
const shortcutLabel = isMac ? '⌘ K' : 'Ctrl K'

const results = computed(() => searchWorld(props.index, draft.value))
watch(results, () => {
  active.value = 0
})

function show() {
  open.value = true
  void ensurePinyin()
  void nextTick(() => inputRef.value?.focus())
}
function hide() {
  open.value = false
  active.value = 0
}
function choose(item: WorldSearchItem) {
  emit('select', item)
  draft.value = ''
  hide()
  inputRef.value?.blur()
}

function onKeydown(e: KeyboardEvent) {
  if (e.isComposing) return
  const n = results.value.length
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    if (n) active.value = (active.value + 1) % n
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    if (n) active.value = (active.value - 1 + n) % n
  } else if (e.key === 'Enter') {
    const item = results.value[active.value]
    if (open.value && item) {
      e.preventDefault()
      choose(item)
    }
  } else if (e.key === 'Escape') {
    if (open.value) {
      e.stopPropagation()
      hide()
      inputRef.value?.blur()
    }
  }
}
function onDocKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    show()
  }
}
function onDocPointerDown(e: PointerEvent) {
  if (!open.value) return
  const el = e.target as Node | null
  if (el && rootRef.value?.contains(el)) return
  hide()
}

onMounted(() => {
  window.addEventListener('keydown', onDocKeydown)
  window.addEventListener('pointerdown', onDocPointerDown)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onDocKeydown)
  window.removeEventListener('pointerdown', onDocPointerDown)
})

defineExpose({ show })
</script>

<template>
  <div ref="rootRef" class="wsearch" :class="{ 'is-open': open }" role="search">
    <Icon name="magnifying-glass" :size="14" class="wsearch-icon" />
    <input
      ref="inputRef"
      v-model="draft"
      class="wsearch-input"
      type="text"
      placeholder="搜索人物、地点或事件"
      aria-label="搜索人物、地点或事件"
      role="combobox"
      :aria-expanded="open"
      aria-controls="world-search-list"
      :aria-activedescendant="open && results[active] ? `world-search-opt-${active}` : undefined"
      autocomplete="off"
      spellcheck="false"
      @focus="show"
      @keydown="onKeydown"
    />
    <kbd class="wsearch-kbd">{{ shortcutLabel }}</kbd>
    <div v-if="open" id="world-search-list" class="wsearch-pop" role="listbox" aria-label="搜索结果">
      <template v-if="results.length">
        <button
          v-for="(item, i) in results"
          :id="`world-search-opt-${i}`"
          :key="item.kind + ':' + item.id"
          type="button"
          class="wsearch-item"
          :class="{ 'is-active': i === active }"
          role="option"
          :aria-selected="i === active"
          @mousedown.prevent
          @mouseenter="active = i"
          @click="choose(item)"
        >
          <span class="wsearch-badge" :data-kind="item.kind">{{ item.badge }}</span>
          <span class="wsearch-copy">
            <span class="wsearch-title">{{ item.title }}</span>
            <small v-if="item.sub">{{ item.sub }}</small>
          </span>
          <Icon name="chevron-right" :size="12" class="wsearch-go" />
        </button>
      </template>
      <p v-else class="wsearch-empty">
        {{ draft.trim() ? `没有找到「${draft.trim()}」` : '输入名字，或拼音首字母' }}
      </p>
    </div>
  </div>
</template>

<style scoped>
/* 顶栏搜索：仪器面输入框 + 近实色下拉；窄栏下整件隐藏（≥1100px 才出现） */
.wsearch {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: 236px;
  height: 32px;
  padding: 0 8px 0 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-well);
  color: var(--text-muted);
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.wsearch:focus-within,
.wsearch.is-open {
  border-color: color-mix(in srgb, var(--accent-500) 48%, transparent);
  background: var(--surface-card);
  box-shadow: var(--ring-soft);
}
.wsearch-icon { flex: none; }
.wsearch-input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--text-primary);
  font-family: inherit;
  font-size: var(--text-sm);
  outline: none;
}
.wsearch-input::placeholder { color: var(--text-muted); }
.wsearch-kbd {
  flex: none;
  padding: 1px 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  background: var(--surface-card);
  color: var(--text-muted);
  font-family: inherit;
  font-size: var(--text-xs);
  line-height: 1.4;
  white-space: nowrap;
}
.wsearch-pop {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 770;
  width: min(360px, 80vw);
  padding: 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-float);
  box-shadow: var(--shadow-lg);
  animation: wsearch-in var(--dur-2) var(--ease-out);
}
@keyframes wsearch-in {
  from { opacity: 0; transform: translateY(-4px); }
  to { opacity: 1; transform: translateY(0); }
}
.wsearch-item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-height: 40px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}
.wsearch-item.is-active {
  border-color: color-mix(in srgb, var(--accent-500) 22%, transparent);
  background: var(--state-selected);
}
.wsearch-item:focus-visible { outline: none; box-shadow: var(--ring-soft); }
/* 类型徽标：人物/势力/资产中性灰（不随主题色染色），地点靛蓝，事件暖金——与地图上的色彩角色一致 */
.wsearch-badge {
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 6px;
  border-radius: var(--radius-pill);
  background: var(--bg-tertiary);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  line-height: 1;
  white-space: nowrap;
}
.wsearch-badge[data-kind='location'] { color: var(--accent-600, var(--accent-500)); background: color-mix(in srgb, var(--accent-500) 9%, transparent); }
.wsearch-badge[data-kind='event'] { color: var(--warn); background: var(--warn-bg); }
.wsearch-copy { display: flex; min-width: 0; flex-direction: column; gap: 1px; }
.wsearch-title {
  overflow: hidden;
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wsearch-copy small {
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wsearch-go { flex: none; color: var(--text-muted); }
.wsearch-item.is-active .wsearch-go { color: var(--accent-600, var(--accent-500)); }
.wsearch-empty {
  margin: 0;
  padding: 10px 10px;
  color: var(--text-muted);
  font-size: var(--text-xs);
}
@media (prefers-reduced-motion: reduce) {
  .wsearch-pop { animation: none; }
}

/* ===== 2026-11-24 清透全息搜索 ===== */
.wsearch {
  width: 100%;
  height: 36px;
  padding: 0 9px 0 11px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 11px;
  background: var(--holo-panel-soft, var(--surface-well));
  color: var(--holo-muted, var(--text-muted));
  box-shadow: inset 0 1px 0 var(--holo-topline, transparent);
}
.wsearch:focus-within,
.wsearch.is-open {
  border-color: var(--holo-line-strong, var(--accent-400));
  background: var(--holo-panel-strong, var(--surface-card));
  box-shadow: var(--holo-glow, var(--ring-soft));
}
.wsearch-input { color: var(--holo-text, var(--text-primary)); font-size: var(--text-base); }
.wsearch-input::placeholder { color: var(--holo-muted, var(--text-muted)); }
.wsearch-kbd { border-color: var(--holo-line, var(--line-faint)); border-radius: 6px; background: var(--holo-panel-strong, var(--surface-card)); color: var(--holo-muted, var(--text-muted)); }
.wsearch-pop {
  padding: 7px;
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 13px;
  background: var(--holo-panel-strong, var(--surface-float));
  box-shadow: var(--holo-shadow, var(--shadow-lg));
  backdrop-filter: blur(22px) saturate(140%);
  -webkit-backdrop-filter: blur(22px) saturate(140%);
}
.wsearch-item { border-radius: 9px; }
.wsearch-item.is-active { border-color: var(--holo-line, var(--line-faint)); background: color-mix(in srgb, var(--holo-accent, var(--accent-500)) 11%, var(--holo-panel-soft, var(--state-selected))); }
.wsearch-title { color: var(--holo-text, var(--text-primary)); }
.wsearch-copy small,
.wsearch-empty { color: var(--holo-muted, var(--text-muted)); }
.wsearch-badge { border-radius: 6px; background: var(--holo-panel-soft, var(--bg-tertiary)); }
.wsearch-badge[data-kind='location'] { color: var(--holo-accent-strong, var(--accent-600)); background: color-mix(in srgb, var(--holo-accent, var(--accent-500)) 10%, transparent); }
</style>
