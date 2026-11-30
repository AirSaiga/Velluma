<script setup lang="ts">
/**
 * 画布 AI 输入条（presentation）：只服务当前画布的「想开篇 / 想下一步 / 自己添加一场」，
 * 尚无已写场景时用开篇口径，不假装已有前情。只填不发，发送是明确动作；中文输入法组合态
 * 不误发（isComposing）。收起后只留一行。
 */
import { ref } from 'vue'

const props = withDefaults(defineProps<{
  busy: boolean
  collapsed: boolean
  /** 尚无已写场景：输入条帮助作者想第一场，而不是假装已有前情 */
  opening?: boolean
  placeholder?: string
}>(), { opening: false })
const emit = defineEmits<{
  (e: 'submit', text: string, mode: 'ai' | 'own'): void
  (e: 'update:collapsed', v: boolean): void
}>()
const text = ref('')
const mode = ref<'ai' | 'own'>('ai')

function onKey(ev: KeyboardEvent) {
  if (ev.isComposing || ev.keyCode === 229) return
  if (ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault()
    submit()
  } else if (ev.key === 'Escape') {
    emit('update:collapsed', true)
  }
}
function submit() {
  const t = text.value.trim()
  if (!t || props.busy) return
  emit('submit', t, mode.value)
  text.value = ''
}
</script>

<template>
  <div class="sg-aibar" :class="{ 'sg-aibar--collapsed': collapsed }">
    <div class="sg-aibar__modes" role="radiogroup" aria-label="输入条模式">
      <button type="button" role="radio" :aria-checked="mode === 'ai'" :class="{ active: mode === 'ai' }" @click="mode = 'ai'">{{ opening ? '想开篇' : '想下一步' }}</button>
      <button type="button" role="radio" :aria-checked="mode === 'own'" :class="{ active: mode === 'own' }" @click="mode = 'own'">自己写一个</button>
    </div>
    <template v-if="collapsed">
      <button type="button" class="sg-aibar__open" @click="emit('update:collapsed', false)">
        {{ mode === 'ai' ? (opening ? '故事可以怎样开场？可以只写一句。' : '下一步想怎样走？可以只写一句。') : '写下这一场的标题和要发生的事…' }}
      </button>
    </template>
    <template v-else>
      <input
        v-model="text"
        class="sg-aibar__input"
        type="text"
        :placeholder="mode === 'ai' ? (placeholder ?? (opening ? '故事可以怎样开场？可以只写一句。' : '下一步想怎样走？可以只写一句。')) : '一场的标题：要发生什么（一句话）'"
        :aria-label="mode === 'ai' ? (opening ? '对开篇的要求' : '对下一步的要求') : '自己写一场'"
        :disabled="busy"
        @keydown="onKey"
      />
      <button type="button" class="btn-primary btn-primary-instrument" :disabled="busy || !text.trim()" @click="submit">
        {{ mode === 'ai' ? (opening ? '想开篇' : '想下一步') : '添加这一场' }}
      </button>
      <button type="button" class="sg-link" title="收起" @click="emit('update:collapsed', true)">收起</button>
    </template>
  </div>
</template>

<style scoped>
.sg-aibar {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface-float);
  backdrop-filter: blur(10px);
  box-shadow: 0 8px 24px rgba(3, 10, 22, 0.12);
}
.sg-aibar--collapsed { padding: var(--space-1) var(--space-3); }
.sg-aibar__modes {
  display: inline-flex;
  padding: 2px;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
}
.sg-aibar__modes button {
  font: inherit;
  font-size: var(--text-xs);
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  border: 0;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
}
.sg-aibar__modes button.active { background: var(--surface-card); color: var(--text-primary); box-shadow: 0 1px 2px rgba(0,0,0,.08); }
.sg-aibar__input {
  flex: 1;
  min-width: 160px;
  font: inherit;
  font-size: var(--text-base);
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-primary);
}
.sg-aibar__input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.sg-aibar__open {
  flex: 1;
  text-align: left;
  font: inherit;
  font-size: var(--text-sm);
  color: var(--text-muted);
  background: none;
  border: 0;
  padding: 4px 6px;
  cursor: text;
}
.sg-link {
  font: inherit;
  font-size: var(--text-xs);
  background: none;
  border: 0;
  padding: 2px 6px;
  color: var(--text-muted);
  cursor: pointer;
}
</style>
