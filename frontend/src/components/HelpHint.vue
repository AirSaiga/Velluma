<script setup lang="ts">
/**
 * 非模态帮助？号：悬浮、键盘聚焦、触屏点击都可打开，Esc / 点外关闭。
 * 只承载补充规则；删除、覆盖、未保存等关键风险不得藏进此组件。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useEscStack } from '../composables/useEscStack'

const props = withDefaults(defineProps<{
  label: string
  align?: 'start' | 'end'
}>(), { align: 'start' })

let sequence = 0
const id = `help-hint-${++sequence}`
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const open = ref(false)
const { push: pushEsc, remove: removeEsc } = useEscStack()
let escId: symbol | null = null
// window capture 的全局 Esc 先于 Vue 模板执行：打开动作必须同步入栈，
// 不能等 watch 的下一拍，否则父层可能先抢走 Esc。
function setOpen(value: boolean) {
  clearHover()
  if (value === open.value) return
  if (value) {
    open.value = true
    if (!escId) escId = pushEsc(() => { setOpen(false); trigger.value?.focus() }, 'help-hint')
  } else {
    open.value = false
    if (escId) { removeEsc(escId); escId = null }
  }
}
let hoverTimer: ReturnType<typeof setTimeout> | null = null

function clearHover() {
  if (hoverTimer) clearTimeout(hoverTimer)
  hoverTimer = null
}
function showOnHover() {
  clearHover()
  hoverTimer = setTimeout(() => setOpen(true), 250)
}
function close() {
  clearHover()
  setOpen(false)
}
function toggle() {
  setOpen(!open.value)
}
function onEscape() {
  close()
  trigger.value?.focus()
}
function onFocusOut(event: FocusEvent) {
  const next = event.relatedTarget instanceof Node ? event.relatedTarget : null
  if (!root.value?.contains(next)) close()
}
function onDocumentPointerDown(event: PointerEvent) {
  if (root.value && event.target instanceof Node && !root.value.contains(event.target)) close()
}
function onRootFocusIn() { setOpen(true) }
onMounted(() => {
  document.addEventListener('pointerdown', onDocumentPointerDown)
  root.value?.addEventListener('focusin', onRootFocusIn)
})
onBeforeUnmount(() => {
  clearHover()
  if (escId) { removeEsc(escId); escId = null }
  document.removeEventListener('pointerdown', onDocumentPointerDown)
  root.value?.removeEventListener('focusin', onRootFocusIn)
})
</script>

<template>
  <span
    ref="root"
    class="help-hint"
    :class="`help-hint--${props.align}`"
    @mouseenter="showOnHover"
    @mouseleave="close"
    @focusout="onFocusOut"
    @keydown.esc.stop.prevent="onEscape"
  >
    <button
      ref="trigger"
      type="button"
      class="help-hint__trigger"
      :aria-label="label"
      :aria-expanded="open"
      :aria-controls="id"
      :aria-describedby="open ? id : undefined"
      @click="toggle"
    >?</button>
    <span v-if="open" :id="id" class="help-hint__bubble" role="tooltip">
      <slot />
    </span>
  </span>
</template>

<style scoped>
.help-hint { position: relative; display: inline-flex; flex: none; align-items: center; }
.help-hint__trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 19px;
  height: 19px;
  padding: 0;
  border: 1px solid var(--line-strong);
  border-radius: 50%;
  background: var(--surface-card);
  color: var(--text-muted);
  font: 600 12px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  cursor: pointer;
}
.help-hint__trigger:hover, .help-hint__trigger[aria-expanded="true"] { color: var(--accent-600); border-color: var(--accent-400); }
.help-hint__trigger:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 2px; }
.help-hint__bubble {
  position: absolute;
  left: 0;
  top: calc(100% + 7px);
  z-index: 70;
  display: block;
  width: max-content;
  max-width: min(320px, calc(100vw - 24px));
  padding: 10px 12px;
  color: var(--text-secondary);
  background: var(--surface-float);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  box-shadow: var(--elev-3-shadow);
  font-size: var(--text-xs);
  line-height: 1.65;
  white-space: normal;
}
.help-hint--end .help-hint__bubble { left: auto; right: 0; }
.help-hint__bubble :deep(p) { margin: 0 0 8px; }
.help-hint__bubble :deep(p:last-child) { margin-bottom: 0; }
.help-hint__bubble :deep(strong) { color: var(--text-primary); }
@media (prefers-reduced-motion: reduce) {
  .help-hint__bubble { animation: none; }
}
</style>
