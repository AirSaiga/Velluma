<script setup lang="ts">
/**
 * 作者输入区（纯 props/emits）：Enter 发送 / Shift+Enter 换行；
 * questions 快捷填充由父级回灌 v-model 文本。
 *
 * variant="dock"（2026-11-23 世界页重塑）：副驾窄栏里的紧凑输入——
 * 无边框文本域 + 脚注（按键提示 / 图标发送钮）。只是换壳：发送判定、
 * IME 守卫（isComposing）、草稿持有与 full 完全同一段代码。
 */
import { computed, ref, watch } from 'vue'
import Icon from '../../../components/Icon.vue'

const props = defineProps<{
  disabled: boolean
  placeholder?: string
  /** 快捷填充文本（问题 chip 点击后回灌输入框） */
  fillText?: string
  /** 渲染壳：full=完整手稿框（默认）；dock=副驾紧凑输入 */
  variant?: 'full' | 'dock'
}>()

const emit = defineEmits<{
  send: [text: string]
}>()

const isDock = computed(() => props.variant === 'dock')
const draft = ref('')

watch(
  () => props.fillText,
  (t) => {
    if (t) draft.value = t
  },
)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

function submit() {
  const text = draft.value.trim()
  if (!text || props.disabled) return
  emit('send', text)
  draft.value = ''
}
</script>

<template>
  <div class="composer" :class="{ 'composer--dock': isDock }">
    <textarea
      v-model="draft"
      class="composer-input field"
      :rows="isDock ? 2 : 3"
      :disabled="disabled"
      :placeholder="placeholder ?? '用一句话描述你想要的设定改动…（Enter 发送，Shift+Enter 换行）'"
      aria-label="给 AI 的设定改动描述"
      @keydown="onKeydown"
    ></textarea>
    <div class="composer-foot">
      <span class="composer-hint">
        {{ isDock ? 'Enter 发送 · Shift + Enter 换行' : 'Enter 发送 · Shift+Enter 换行 · 未采纳前不会改动任何设定' }}
      </span>
      <button
        v-if="isDock"
        type="button"
        class="composer-send composer-send--dock"
        :disabled="disabled || !draft.trim()"
        title="发送（Enter）"
        aria-label="发送"
        @click="submit"
      >
        <Icon name="arrow-up-tray" :size="14" />
      </button>
      <button v-else type="button" class="composer-send btn-primary-instrument" :disabled="disabled || !draft.trim()" @click="submit">
        发送
      </button>
    </div>
  </div>
</template>

<style scoped>
/* 输入区：独立凹槽手稿框，聚焦时保留清晰蓝色焦点环 */
.composer {
  padding: var(--space-3);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
}
.composer-input {
  width: 100%;
  resize: vertical;
  min-height: 64px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--field-bg);
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: var(--lh-normal);
  padding: var(--space-3);
  font-family: inherit;
  transition: border-color var(--dur-2) var(--ease-out);
}
.composer-input:hover:not(:disabled) {
  border-color: var(--line-strong);
}
.composer-input:focus-visible {
  outline: none;
  border-color: color-mix(in srgb, var(--accent-500) 48%, transparent);
  box-shadow: var(--ring-soft);
}
.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.composer-hint {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.composer-send {
  flex-shrink: 0;
  min-width: 4.5rem;
  min-height: var(--control-h-lg);
}

/* ===== dock 紧凑输入（对稿 v2「AI 抽屉」）：一张哑光圆角卡，文本域融入卡面，
   脚注左按键提示、右图标发送钮；焦点环落在卡上而不是文本域里 ===== */
.composer--dock {
  gap: 4px;
  padding: 8px 8px 6px 12px;
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: 14px;
  box-shadow: var(--hl-top), 0 10px 28px color-mix(in srgb, var(--text-primary) 8%, transparent);
  transition: border-color var(--dur-2) var(--ease-out), box-shadow var(--dur-2) var(--ease-out);
}
.composer--dock:focus-within {
  border-color: color-mix(in srgb, var(--accent-500) 48%, transparent);
  box-shadow: var(--hl-top), var(--ring-soft);
}
.composer--dock .composer-input {
  min-height: 44px;
  max-height: 160px;
  padding: 6px 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  resize: none;
  font-size: var(--text-sm);
}
.composer--dock .composer-input:hover:not(:disabled) { border-color: transparent; }
.composer--dock .composer-input:focus-visible { border-color: transparent; box-shadow: none; }
.composer--dock .composer-hint { font-size: 10px; }
.composer-send--dock {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  min-width: 0;
  min-height: 0;
  border: 1px solid color-mix(in srgb, var(--accent-500) 16%, transparent);
  border-radius: 9px;
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  color: var(--accent-600, var(--accent-500));
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), transform var(--dur-1) var(--ease-out);
}
.composer-send--dock:hover:not(:disabled) { background: var(--accent-500); color: var(--accent-contrast); }
.composer-send--dock:active:not(:disabled) { transform: scale(0.94); }
.composer-send--dock:disabled { opacity: 0.4; cursor: default; }
.composer-send--dock:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 2px; }

/* ===== 2026-11-24 清透全息输入舱（仅 dock）===== */
.composer--dock {
  gap: 6px;
  padding: 10px 10px 8px 12px;
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 14px;
  background: linear-gradient(145deg, var(--holo-panel-strong, var(--surface-card)), var(--holo-panel-soft, var(--surface-card)));
  box-shadow: var(--holo-shadow-soft, var(--shadow-md));
}
.composer--dock:focus-within {
  border-color: var(--holo-accent-bright, var(--accent-400));
  box-shadow: var(--holo-glow, var(--ring-soft));
}
.composer--dock .composer-input {
  min-height: 48px;
  padding: 7px 0;
  color: var(--holo-text, var(--text-primary));
  font-size: var(--text-base);
  line-height: 1.6;
}
.composer--dock .composer-input::placeholder { color: var(--holo-muted, var(--text-muted)); }
.composer--dock .composer-hint { color: var(--holo-muted, var(--text-muted)); font-size: var(--text-xs); }
.composer-send--dock {
  width: 32px;
  height: 32px;
  border: 1px solid var(--holo-line-strong, var(--accent-400));
  border-radius: 9px;
  background: linear-gradient(135deg, var(--holo-accent-bright, var(--accent-400)), var(--holo-accent, var(--accent-500)));
  color: var(--accent-contrast, #fff);
  box-shadow: 0 5px 14px color-mix(in srgb, var(--holo-accent, var(--accent-500)) 24%, transparent);
}
.composer-send--dock:hover:not(:disabled) { background: linear-gradient(135deg, var(--holo-accent-bright, var(--accent-400)), var(--holo-accent-strong, var(--accent-600))); color: var(--accent-contrast, #fff); box-shadow: var(--holo-glow, var(--shadow-md)); }
.composer-send--dock:disabled { border-color: var(--holo-line, var(--line-faint)); background: var(--holo-panel-soft, var(--surface-well)); color: var(--holo-muted, var(--text-muted)); box-shadow: none; opacity: .55; }
</style>
