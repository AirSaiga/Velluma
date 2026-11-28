<script setup lang="ts">
/**
 * 编辑板章卡（网格版）：单章规划卡（纯展示，编辑态只透传草稿）。
 *
 * 卡内自上而下：章号行（编辑钮）/ 标题 + 状态签 / 打算一句话 /
 * 关键情节兑现进度 / 伏笔·真相签 / 大纲摘要；展开后是大纲就地编辑区
 * （草稿与落盘由容器管）。点击卡身进写作台；编辑中不抢跳（避免误触丢焦点）。
 */
import Icon from '../../../components/Icon.vue'

export interface ChapterCardData {
  id: string
  number: number
  title: string
  status: string
  wordCount: number
  outline: string
  intentText: string
  anchorDone: number
  anchorTotal: number
  revealLabels: string[]
  planted: number
  resolved: number
}

defineProps<{
  chapter: ChapterCardData
  editing: boolean
  /** 一书一权威：启用故事画布的书，章大纲只读——隐藏就地编辑钮 */
  readonly?: boolean
  draft: string
  saveState: 'idle' | 'saving' | 'saved' | 'error'
  /** 首屏轻进入序号（0..5）；null = 不播进入（首屏外/滚动加载的卡直接呈现） */
  enterIndex?: number | null
}>()

const emit = defineEmits<{
  open: []
  'toggle-edit': []
  'draft-input': [text: string]
  'draft-blur': []
}>()

function displayTitle(ch: ChapterCardData): string {
  return ch.title || '(未命名)'
}

function anchorChipClass(done: number, total: number): string {
  if (total === 0) return ''
  return done >= total ? 'done' : ''
}
</script>

<template>
  <article
    :id="`oc-${chapter.id}`"
    class="oc-card"
    :class="{ editing, 'oc-enter': enterIndex != null }"
    :style="enterIndex != null ? { animationDelay: `${enterIndex * 40}ms` } : undefined"
  >
    <div class="oc-toprow">
      <button
        v-if="!readonly"
        type="button"
        class="oc-edit-btn"
        :title="editing ? '收起大纲编辑' : '就地编辑本章大纲'"
        :aria-label="editing ? `收起第 ${chapter.number} 章大纲编辑` : `就地编辑第 ${chapter.number} 章大纲`"
        :aria-expanded="editing"
        @click.stop="emit('toggle-edit')"
      >
        <Icon :name="editing ? 'chevron-up' : 'pencil'" :size="14" />
      </button>
      <span v-if="chapter.wordCount" class="oc-words tnum">{{ chapter.wordCount }} 字</span>
    </div>

    <button
      type="button"
      class="oc-open"
      :disabled="editing"
      :aria-label="`进入第 ${chapter.number} 章写作台`"
      :title="editing ? '收起大纲编辑后可进入写作台' : `进入第 ${chapter.number} 章写作台`"
      @click="emit('open')"
    >
      <span class="oc-num">第 {{ chapter.number }} 章</span>
      <span class="oc-title" role="heading" aria-level="3">{{ displayTitle(chapter) }}</span>
      <span class="oc-chips">
        <span v-if="chapter.status" class="oc-chip">{{ chapter.status }}</span>
        <span
          v-if="chapter.anchorTotal > 0"
          class="oc-chip"
          :class="anchorChipClass(chapter.anchorDone, chapter.anchorTotal)"
          :title="`非写不可的情节：已兑现 ${chapter.anchorDone}/${chapter.anchorTotal}`"
        >关键情节 {{ chapter.anchorDone }}/{{ chapter.anchorTotal }}</span>
        <span
          v-if="chapter.revealLabels.length"
          class="oc-chip zhu"
          :title="`计划本章揭示：${chapter.revealLabels.join('；')}`"
        >真相 {{ chapter.revealLabels.length }}</span>
        <span v-if="chapter.planted" class="oc-chip" :title="`本章埋下 ${chapter.planted} 条伏笔`">埋 {{ chapter.planted }}</span>
        <span v-if="chapter.resolved" class="oc-chip" :title="`本章收拢 ${chapter.resolved} 条伏笔`">收 {{ chapter.resolved }}</span>
      </span>
      <span v-if="chapter.intentText" class="oc-intent">打算：{{ chapter.intentText }}</span>
      <span v-if="chapter.outline" class="oc-outline">{{ chapter.outline }}</span>
      <span v-else class="oc-outline muted">暂无大纲</span>
    </button>

    <!-- M4：展开/收起只动 opacity/translate（150ms），不做高度动画；
         内容高度由 v-if 直接呈现，reduced-motion 毯式自动归零 -->
    <Transition name="oc-expand">
      <div v-if="editing" class="oc-editor" @click.stop>
        <textarea
          class="oc-textarea"
          :value="draft"
          :aria-label="`第 ${chapter.number} 章大纲编辑框`"
          placeholder="写本章大纲：这章要发生什么、走到哪……"
          rows="6"
          @input="emit('draft-input', ($event.target as HTMLTextAreaElement).value)"
          @blur="emit('draft-blur')"
        ></textarea>
        <p class="oc-save-state" :class="saveState" aria-live="polite">
          <template v-if="saveState === 'saving'">保存中…</template>
          <template v-else-if="saveState === 'saved'">已保存</template>
          <template v-else-if="saveState === 'error'">保存失败，改动未落盘（可重试：改一个字即可再存）</template>
          <template v-else>每 2 秒自动保存 · 失焦立即保存</template>
        </p>
      </div>
    </Transition>
  </article>
</template>

<style scoped>
/* Studio 章卡：独立圆角内容面，hover 用柔影与浅蓝边，editing 保留清晰焦点 */
.oc-card {
  display: flex;
  flex-direction: column;
  padding: 0;
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  transition:
    border-color var(--dur-2) var(--ease-out),
    background-color var(--dur-2) var(--ease-out),
    box-shadow var(--dur-2) var(--ease-out);
}

.oc-card:hover {
  border-color: color-mix(in srgb, var(--accent-400) 24%, var(--line-faint));
  box-shadow: var(--shadow-md);
}

.oc-card.editing {
  border-color: color-mix(in srgb, var(--accent-500) 55%, transparent);
  background: var(--surface-panel);
  box-shadow: var(--ring-soft);
}

/* 首屏轻进入（M4 §3：最多 6 项，fade + 4px 上移；一次性，无循环） */
.oc-card.oc-enter {
  animation: oc-card-in var(--dur-3) var(--ease-out) backwards;
}

@keyframes oc-card-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
}

/* 展开/收起：150ms 只动 opacity/translateY，不强改内容高度 */
.oc-expand-enter-active,
.oc-expand-leave-active {
  transition:
    opacity 150ms var(--ease-out),
    transform 150ms var(--ease-out);
}

.oc-expand-enter-from,
.oc-expand-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* 顶行：编辑钮靠左（目标大而易点），字数靠右 */
.oc-toprow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-2) 0;
}

.oc-edit-btn {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--control-h-sm);
  height: var(--control-h-sm);
  background: transparent;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  color: var(--text-muted);
  cursor: pointer;
  transition:
    background var(--dur-1) var(--ease-out),
    color var(--dur-1) var(--ease-out),
    border-color var(--dur-1) var(--ease-out);
}

.oc-edit-btn:hover {
  background: var(--state-hover);
  color: var(--text-primary);
}

.oc-edit-btn:active {
  transform: translateY(1px);
  background: color-mix(in srgb, var(--accent-500) 12%, transparent);
}

.oc-edit-btn:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 1px;
}

.oc-words {
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.oc-open {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.25rem;
  padding: var(--space-2);
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out);
}
.oc-open:hover:not(:disabled) {
  background: var(--surface-well);
}
.oc-open:active:not(:disabled) {
  background: var(--state-active);
}
.oc-open:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.oc-open:disabled {
  cursor: default;
}

.oc-num {
  font-family: var(--font-heading);
  font-size: var(--text-xs);
  letter-spacing: 0.04em;
  color: var(--accent-600, var(--accent-500));
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.oc-title {
  font-family: var(--font-heading);
  font-size: 0.9375rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.oc-chips {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  flex-wrap: wrap;
}

/* chip：轻量胶囊小签 */
.oc-chip {
  font-size: var(--text-xs);
  padding: 0.0625rem 0.4375rem;
  background: transparent;
  color: var(--text-secondary);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  white-space: nowrap;
}

.oc-chip.done {
  color: var(--accent-600, var(--accent-500));
  border-color: color-mix(in srgb, var(--accent-500) 28%, transparent);
}

.oc-chip.zhu {
  background: color-mix(in srgb, var(--cinnabar) 8%, transparent); /* 朱砂语义（真相层视觉签名） */
  color: var(--cinnabar);
  border-color: color-mix(in srgb, var(--cinnabar) 28%, transparent);
}

.oc-intent {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.oc-outline {
  font-size: 0.75rem;
  color: var(--text-secondary);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.oc-outline.muted {
  color: var(--text-muted);
  font-style: italic;
}

/* 编辑态：同卡内的凹槽编辑区，不再用硬左线割裂 */
.oc-editor {
  border-top: 1px solid var(--line-faint);
  padding: 0.75rem 0.875rem 0.625rem 0.875rem;
  background: var(--surface-well);
  border-bottom-left-radius: var(--radius-lg);
  border-bottom-right-radius: var(--radius-lg);
}

.oc-textarea {
  width: 100%;
  min-height: 6rem;
  max-height: 20rem;
  resize: vertical;
  font-family: var(--font-body);
  font-size: 0.8125rem;
  line-height: 1.6;
  color: var(--text-primary);
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  padding: 0.5rem 0.625rem;
  box-sizing: border-box;
  transition: border-color var(--dur-1) var(--ease-out);
}

.oc-textarea:focus {
  outline: none;
  border-color: var(--accent-500);
  box-shadow: var(--ring-soft);
}

.oc-save-state {
  font-size: var(--text-xs);
  color: var(--text-muted);
  margin: 0.375rem 0 0;
  letter-spacing: 0.02em;
}

.oc-save-state.saving {
  color: var(--accent-500);
}

.oc-save-state.saved {
  color: var(--text-secondary);
}

.oc-save-state.error {
  color: var(--cinnabar);
  font-weight: 500;
}
</style>
