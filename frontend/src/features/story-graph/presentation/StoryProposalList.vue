<script setup lang="ts">
/**
 * 开篇 / 下一步建议列表（presentation）：首轮展示彼此独立的第一场，有已写场景后展示
 * 续写方向；默认只显示「发生什么 / 会改变什么」，AI 说明按需展开（22 文档 P1-7）。不给「最佳」结论。
 * 作者处理方式：选定、改一句再确认（标题 / 事件 / 变化都能改；改过事件或变化后 AI 说明标为可能过时）、
 * 保留为建议、全部不要。建议过期（结构变了/切章）只提示不冒充。
 */
import { computed, ref } from 'vue'
import type { ProposalCandidate } from '../../../services/api/domain/storyGraph.api'

const props = withDefaults(defineProps<{
  candidates: ProposalCandidate[]
  busy: boolean
  error: string | null
  stale: boolean
  /** 只有念头时的第一批建议：每个候选都是可独立采用的第一场 */
  opening?: boolean
}>(), { opening: false })
const emit = defineEmits<{
  (e: 'pick', c: ProposalCandidate): void
  (e: 'pick-edited', c: ProposalCandidate, edits: ProposalEdits): void
  (e: 'keep', c: ProposalCandidate): void
  (e: 'keep-all'): void
  (e: 'dismiss'): void
  (e: 'retry'): void
}>()

export interface ProposalEdits { title: string; summary: string; change: string }

const editing = ref<number | null>(null)
const editTitle = ref('')
const editSummary = ref('')
const editChange = ref('')
const list = computed(() => props.candidates.slice(0, 3))

function startEdit(i: number, c: ProposalCandidate) {
  editing.value = i
  editTitle.value = c.title
  editSummary.value = c.summary
  editChange.value = c.change ?? ''
}
/** 改过事件或变化 → AI 的「适合开篇 / 接得上 / 差别」是基于修改前的方向写的，只能当参考 */
function notesMayBeStale(c: ProposalCandidate): boolean {
  return (editSummary.value.trim() || c.summary) !== c.summary || (editChange.value.trim() || c.change || '') !== (c.change ?? '')
}
function confirmEdit(i: number, c: ProposalCandidate) {
  emit('pick-edited', c, { title: editTitle.value.trim() || c.title, summary: editSummary.value.trim() || c.summary, change: editChange.value.trim() })
  editing.value = null
}
</script>

<template>
  <section class="sg-proposals" aria-live="polite" :aria-label="opening ? '开篇建议' : '下一步建议'">
    <header class="sg-proposals__head">
      <span>{{ opening ? '可以这样开篇' : '下一步可以往哪走' }}</span>
      <span class="sg-proposals__tools">
        <button type="button" class="sg-link" :disabled="busy || !list.length" @click="emit('keep-all')">都保留为建议</button>
        <button type="button" class="sg-link" :disabled="busy" @click="emit('dismiss')">都不要</button>
      </span>
    </header>
    <p v-if="busy" class="sg-proposals__status">{{ opening ? '正在想几种开篇方式…' : '正在想接下来的几种可能…' }}</p>
    <p v-else-if="error" class="sg-proposals__error" role="alert">
      {{ error }}
      <button type="button" class="sg-link" @click="emit('retry')">重试</button>
    </p>
    <p v-else-if="stale" class="sg-proposals__status">故事结构变过，这批建议已经过期——可以重新{{ opening ? '想开篇' : '想下一步' }}，或自己添加一场。</p>
    <ol v-else class="sg-proposals__list">
      <li v-for="(c, i) in list" :key="i" class="sg-proposal">
        <template v-if="editing === i">
          <label class="sg-proposal__field">标题
            <input v-model="editTitle" class="sg-input" maxlength="60" />
          </label>
          <label class="sg-proposal__field">发生什么
            <textarea v-model="editSummary" class="sg-input" rows="2" maxlength="300" />
          </label>
          <label class="sg-proposal__field">造成什么变化
            <textarea v-model="editChange" class="sg-input" rows="2" maxlength="300" />
            <span class="sg-proposal__help">留空：不指定变化，AI 按事件决定</span>
          </label>
          <p v-if="notesMayBeStale(c)" class="sg-proposal__stale" role="status" data-testid="sg-proposal-notes-stale">你改了事件或变化：下面 AI 的「{{ opening ? '适合开篇' : '接得上' }} / 差别」是按修改前的方向写的，可能已经过时，只作参考。</p>
          <div class="sg-proposal__tools">
            <button type="button" class="btn-primary btn-primary-instrument" @click="confirmEdit(i, c)">{{ opening ? '按这个开篇确认' : '按这个方向确认' }}</button>
            <button type="button" class="sg-link" @click="editing = null">取消</button>
          </div>
        </template>
        <template v-else>
          <h4 class="sg-proposal__title">{{ c.title }}</h4>
          <p class="sg-proposal__line">{{ c.summary }}</p>
          <p v-if="c.change" class="sg-proposal__line">→ {{ c.change }}</p>
          <details v-if="c.why || c.difference" class="sg-proposal__notes">
            <summary>{{ opening ? 'AI 说明：为什么适合开篇、与其他方向的差别' : 'AI 说明：为什么接得上、与其他方向的差别' }}</summary>
            <p v-if="c.why" class="sg-proposal__why">{{ opening ? '适合开篇' : '接得上' }}：{{ c.why }}</p>
            <p v-if="c.difference" class="sg-proposal__why">差别：{{ c.difference }}</p>
          </details>
          <div class="sg-proposal__tools">
            <button type="button" class="btn-primary btn-primary-instrument" :disabled="busy" @click="emit('pick', c)">{{ opening ? '选定这个开篇' : '选定这个方向' }}</button>
            <button type="button" class="sg-link" @click="startEdit(i, c)">改一句再确认</button>
            <button type="button" class="sg-link" @click="emit('keep', c)">先留着</button>
          </div>
        </template>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.sg-proposals {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--mint-line);
  border-radius: var(--radius-md);
  background: var(--mint-bg);
}
.sg-proposals__head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: var(--text-sm);
  color: var(--mint-ink);
}
.sg-proposals__tools { display: flex; gap: var(--space-1); }
.sg-proposals__status,
.sg-proposals__error {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}
.sg-proposals__error { color: var(--warn); }
.sg-proposals__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-2);
}
.sg-proposal {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-3);
  background: var(--surface-card);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.sg-proposal__title { margin: 0; font-size: var(--text-base); }
.sg-proposal__line,
.sg-proposal__why { margin: 0; font-size: var(--text-sm); color: var(--text-secondary); line-height: 1.5; }
.sg-proposal__why { color: var(--text-muted); }
.sg-proposal__tools { display: flex; flex-wrap: wrap; gap: var(--space-1); margin-top: var(--space-1); align-items: center; }
.sg-proposal__field { display: flex; flex-direction: column; gap: 2px; font-size: var(--text-xs); color: var(--text-muted); }
.sg-proposal__help { color: var(--text-faint); }
.sg-proposal__stale { margin: 0; font-size: var(--text-xs); color: var(--warn); line-height: 1.5; }
.sg-proposal__notes summary { font-size: var(--text-xs); color: var(--text-muted); cursor: pointer; }
.sg-proposal__notes[open] summary { margin-bottom: 2px; }
.sg-input {
  font: inherit;
  font-size: var(--text-sm);
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-primary);
}
.sg-link {
  font: inherit;
  font-size: var(--text-xs);
  background: none;
  border: 0;
  padding: 2px 6px;
  color: var(--accent-600);
  cursor: pointer;
  border-radius: var(--radius-sm);
}
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-link:not(:disabled):hover { background: var(--surface-well); }
</style>
