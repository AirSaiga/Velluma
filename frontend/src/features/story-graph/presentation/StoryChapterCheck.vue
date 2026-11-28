<script setup lang="ts">
/**
 * 本章检查面板（presentation）：从画布明确运行现有完稿体检，显示真实结果或真实降级。
 * 「运行」是唯一入口；结果只是提示，作者裁决（不改正文、不自动收编世界）。
 */
import { computed } from 'vue'
import type { CheckSummary } from '../engine/check'

const props = withDefaults(defineProps<{
  summary: CheckSummary
  running: boolean
  error: string | null
  chapterTitle: string
  shortStory?: boolean
}>(), { shortStory: false })
const titleText = computed(() => props.shortStory ? '短篇检查' : '本章检查')
const bodyText = computed(() => props.shortStory ? '这篇短篇当前保存的正文' : '这一章当前保存的正文')
const runningText = computed(() => props.shortStory ? '正在检查这篇短篇' : '正在检查这一章')
const actionText = computed(() => props.shortStory ? '检查整篇' : '运行本章检查')
const emit = defineEmits<{
  (e: 'run'): void
  (e: 'close'): void
}>()
</script>

<template>
  <section class="sg-check" role="region" :aria-label="titleText" @keydown.esc.stop="emit('close')">
    <header class="sg-check__head">
      <div>
        <h3>{{ titleText }}</h3>
        <p class="muted">{{ chapterTitle }} · 检查的是{{ bodyText }}</p>
      </div>
      <button type="button" class="sg-check__close" :aria-label="`关闭${titleText}`" @click="emit('close')">×</button>
    </header>
    <p v-if="running" class="sg-check__running" role="status" aria-live="polite">
      <span class="sg-check__pulse" aria-hidden="true"></span>{{ runningText }}（残句、必达情节、真相一致，再由 AI 通读一遍）…
    </p>
    <template v-else>
      <p v-if="error" class="sg-check__error" role="alert">{{ error }}</p>
      <p v-else class="sg-check__headline" :class="`sg-check__headline--${summary.status}`" aria-live="polite">{{ summary.headline }}</p>
      <ul v-if="summary.sections.length" class="sg-check__sections">
        <li v-for="s in summary.sections" :key="s.key" :class="`sg-check__section--${s.tone}`">
          <div class="sg-check__sec-head">
            <span class="sg-check__dot" aria-hidden="true"></span>
            <strong>{{ s.title }}</strong>
            <span class="muted">{{ s.tone === 'ok' ? '无问题' : s.tone === 'info' ? '提示' : `${s.count} 处` }}</span>
          </div>
          <ul v-if="s.lines.length" class="sg-check__lines">
            <li v-for="(line, i) in s.lines" :key="i">{{ line }}</li>
          </ul>
        </li>
      </ul>
      <p v-for="(n, i) in summary.notes" :key="'n' + i" class="sg-check__note">{{ n }}</p>
      <p class="sg-check__hint">检查只给提示，不会改你的正文，也不会把发现写进世界设定。</p>
    </template>
    <footer class="sg-check__foot">
      <button type="button" class="btn-primary btn-primary-instrument" :disabled="running" @click="emit('run')">
        {{ running ? '正在检查…' : summary.status === 'not_run' ? actionText : '重新运行' }}
      </button>
    </footer>
  </section>
</template>

<style scoped>
.sg-check {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--surface-card);
}
.sg-check__head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-2); }
.sg-check__head h3 { margin: 0; font-size: var(--text-base); }
.sg-check__head p { margin: 0; font-size: var(--text-xs); }
.sg-check__close { font-size: var(--text-xl); background: none; border: 0; color: var(--text-muted); cursor: pointer; padding: 0 6px; }
.sg-check__running { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-sm); color: var(--text-secondary); }
.sg-check__pulse { width: 8px; height: 8px; border-radius: 50%; background: var(--mint); animation: sg-check-pulse 1.2s ease-in-out infinite; }
@keyframes sg-check-pulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }
.sg-check__headline { margin: 0; font-size: var(--text-md); font-weight: 600; }
.sg-check__headline--skipped, .sg-check__headline--failed, .sg-check__headline--degraded { color: var(--warn); }
.sg-check__headline--done { color: var(--ok); }
.sg-check__error { margin: 0; font-size: var(--text-sm); color: var(--warn); }
.sg-check__sections { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.sg-check__sections > li { padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); background: var(--surface-well); }
.sg-check__section--warn { background: var(--warn-bg); }
.sg-check__sec-head { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-sm); }
.sg-check__dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ok); }
.sg-check__section--warn .sg-check__dot { background: var(--warn); }
.sg-check__section--info .sg-check__dot { background: var(--text-muted); }
.sg-check__lines { margin: var(--space-1) 0 0; padding-left: var(--space-4); font-size: var(--text-sm); color: var(--text-secondary); line-height: 1.6; }
.sg-check__note { margin: 0; font-size: var(--text-sm); color: var(--warn); line-height: 1.6; }
.sg-check__hint { margin: 0; font-size: var(--text-xs); color: var(--text-muted); }
.sg-check__foot { display: flex; justify-content: flex-end; }
.muted { color: var(--text-muted); }
</style>
