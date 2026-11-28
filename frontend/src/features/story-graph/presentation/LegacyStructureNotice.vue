<script setup lang="ts">
/**
 * 旧剧情结构只读提示（presentation）：一书一权威——启用故事画布后，旧大纲板只读。
 * 提示里只放真实动作：在故事画布继续 / 导入旧大纲到画布。
 */
import { computed } from 'vue'
import { legacyNoticeText } from '../engine/legacy'

const props = defineProps<{
  canImport: boolean
  importing?: boolean
  importLabel?: string
  importDone?: boolean
  error?: string | null
}>()
const emit = defineEmits<{
  (e: 'open-canvas'): void
  (e: 'import'): void
}>()

const text = legacyNoticeText()
const label = computed(() => props.importLabel ?? '导入旧大纲到画布')
</script>

<template>
  <section class="sg-legacy" role="status" aria-live="polite">
    <div class="sg-legacy__text">
      <strong>{{ text.title }}</strong>
      <p>{{ text.body }}</p>
      <p v-if="importDone" class="sg-legacy__done">已导入到画布（旧数据保留，可随时回看）。</p>
      <p v-else-if="canImport" class="sg-legacy__hint">检测到旧的剧情内容，可以导入成画布上的候选场景——导入只生成候选，不改正文，方向由你逐个确认。</p>
      <p v-if="error" class="sg-legacy__error" role="alert">{{ error }}</p>
    </div>
    <div class="sg-legacy__tools">
      <button type="button" class="btn-primary btn-primary-instrument" @click="emit('open-canvas')">在故事画布继续</button>
      <button
        v-if="canImport && !importDone"
        type="button"
        class="btn-secondary btn-ghost"
        :disabled="importing"
        @click="emit('import')"
      >
        {{ importing ? '正在导入…' : label }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.sg-legacy {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--mint-line);
  border-radius: var(--radius-md);
  background: var(--mint-bg);
}
.sg-legacy__text { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1 1 360px; }
.sg-legacy__text strong { font-size: var(--text-base); color: var(--mint-ink); }
.sg-legacy__text p { margin: 0; font-size: var(--text-sm); color: var(--text-secondary); line-height: 1.6; }
.sg-legacy__hint { color: var(--text-muted) !important; }
.sg-legacy__done { color: var(--ok) !important; }
.sg-legacy__error { color: var(--warn) !important; }
.sg-legacy__tools { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
</style>
