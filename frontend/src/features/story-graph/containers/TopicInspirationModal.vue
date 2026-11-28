<script setup lang="ts">
/**
 * 创建前题材灵感：作者明确触发后才联网检索并调用分析模型。
 * 网页只提供趋势信号；卡片是原创写作建议，不冒充平台官方结论。
 */
import { computed, ref } from 'vue'
import Icon from '../../../components/Icon.vue'
import ModalShell from '../../../components/ModalShell.vue'
import { topicResearchApi, type TopicIdea, type TopicResearchKind, type TopicResearchResponse } from '../../../services/api/domain/topicResearch.api'
import { describeErrorText } from '../../../shared/utils/errorText'
import type { WorkKind } from '../../../types'

const props = defineProps<{ workKind: WorkKind }>()
const emit = defineEmits<{
  close: []
  apply: [idea: TopicIdea]
}>()

const preference = ref('')
const kind = ref<TopicResearchKind>(props.workKind)
const loading = ref(false)
const error = ref('')
const result = ref<TopicResearchResponse | null>(null)
const sourceById = computed(() => new Map(result.value?.sources.map((s) => [s.id, s]) ?? []))
const kindLabel = (value: WorkKind) => value === 'short_story' ? '适合短篇' : '适合长篇'
const hostname = (url: string) => {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '公开来源' }
}
const researchedAt = computed(() => {
  if (!result.value?.researched_at) return ''
  const date = new Date(result.value.researched_at)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
})

async function research() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    result.value = await topicResearchApi.research({ preference: preference.value.trim() || undefined, work_kind: kind.value })
    if (!result.value.ideas.length) error.value = '这次没有整理出可写方向，可以换个偏好再试一次'
  } catch (e: any) {
    result.value = null
    error.value = describeErrorText(e?.message, '题材调研失败，请稍后重试', { lane: 'analysis' })
  } finally {
    loading.value = false
  }
}

function apply(idea: TopicIdea) {
  emit('apply', idea)
  emit('close')
}
</script>

<template>
  <ModalShell
    title="不知道写什么，先做点题材调研"
    subtitle="检索公开榜单与近期讨论，再整理成能落笔的原创构思。热度只是参考，不是成绩承诺。"
    width="64rem"
    @close="emit('close')"
  >
    <div class="topic-research">
      <form class="topic-research__controls" @submit.prevent="research">
        <label class="topic-research__preference">想靠近什么方向？<span>可留空</span>
          <input v-model="preference" maxlength="200" :disabled="loading" placeholder="如：悬疑、女性成长、轻松日常；也可以只写“不想写系统流”" />
        </label>
        <fieldset class="topic-research__kind">
          <legend>准备写</legend>
          <div role="radiogroup" aria-label="灵感适配的作品类型">
            <button type="button" role="radio" :aria-checked="kind === 'both'" :class="{ active: kind === 'both' }" :disabled="loading" @click="kind = 'both'">都看看</button>
            <button type="button" role="radio" :aria-checked="kind === 'short_story'" :class="{ active: kind === 'short_story' }" :disabled="loading" @click="kind = 'short_story'">短篇</button>
            <button type="button" role="radio" :aria-checked="kind === 'novel'" :class="{ active: kind === 'novel' }" :disabled="loading" @click="kind = 'novel'">长篇</button>
          </div>
        </fieldset>
        <button type="submit" class="btn-primary btn-primary-instrument topic-research__go" :disabled="loading" data-testid="topic-research-run">
          <Icon name="sparkles" :size="16" />
          <span>{{ loading ? '正在调研…' : (result ? '重新调研' : '开始调研') }}</span>
        </button>
      </form>
      <p class="topic-research__privacy">只有你的偏好会随检索请求发出；不会创建作品，也不会把你的其他书稿用于调研。</p>

      <div v-if="loading" class="topic-research__status" role="status">
        <Icon name="arrow-path" :size="20" class="spin" />
        <div><strong>正在联网检索并整理方向</strong><p>先看公开资料，再提炼核心冲突与开篇抓手，请稍候。</p></div>
      </div>
      <div v-else-if="error" class="topic-research__error" role="alert">
        <p>{{ error }}</p>
        <button type="button" class="btn-secondary btn-ghost" @click="research">再试一次</button>
      </div>

      <template v-if="result && !loading">
        <section class="topic-research__summary" aria-label="本次调研摘要">
          <div class="topic-research__summary-head">
            <strong>这次看到的题材信号</strong>
            <span v-if="researchedAt">{{ researchedAt }} 调研</span>
          </div>
          <p>{{ result.summary }}</p>
          <details class="topic-research__sources">
            <summary>查看本次参考的 {{ result.sources.length }} 条公开来源</summary>
            <ul>
              <li v-for="source in result.sources" :key="source.id">
                <span class="topic-research__source-id">{{ source.id }}</span>
                <div><a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.title }}</a><small>{{ hostname(source.url) }}</small><p>{{ source.snippet }}</p></div>
              </li>
            </ul>
          </details>
        </section>

        <p class="topic-research__originality-note"><strong>原创性检查：</strong>自动拦截相同书名、长段照抄、集中复用单一来源的专有细节及同批重复。检查只覆盖本次来源，不等于全网查重，也不是法律意义上的原创鉴定。</p>
        <div class="topic-research__ideas" aria-label="可写方向">
          <article v-for="idea in result.ideas" :key="`${idea.title}-${idea.work_kind}`" class="topic-card">
            <header class="topic-card__head">
              <div><span class="topic-card__genre">{{ idea.genre }}</span><h3>{{ idea.title }}</h3></div>
              <span class="topic-card__kind">{{ kindLabel(idea.work_kind) }}</span>
            </header>
            <p class="topic-card__premise">{{ idea.premise }}</p>
            <dl class="topic-card__details">
              <div><dt>主角</dt><dd>{{ idea.protagonist }}</dd></div>
              <div><dt>核心冲突</dt><dd>{{ idea.core_conflict }}</dd></div>
              <div><dt>开篇抓手</dt><dd>{{ idea.opening_hook }}</dd></div>
              <div><dt>为什么可行</dt><dd>{{ idea.why_now }}<br v-if="idea.why_now && idea.feasibility" />{{ idea.feasibility }}</dd></div>
            </dl>
            <p v-if="idea.originality" class="topic-card__originality" title="只表示通过本次参考来源的文本重合检查，不代表全网无相似作品">本次来源查重通过 · 已比对 {{ idea.originality.checked_sources }} 条资料</p>
            <footer class="topic-card__foot">
              <span class="topic-card__citations">参考
                <template v-for="id in idea.source_ids" :key="id">
                  <a v-if="sourceById.get(id)" :href="sourceById.get(id)!.url" target="_blank" rel="noopener noreferrer" :title="sourceById.get(id)!.title">{{ id }}</a>
                </template>
              </span>
              <button type="button" class="btn-primary btn-primary-instrument" @click="apply(idea)">用这个点子</button>
            </footer>
          </article>
        </div>
      </template>
    </div>
  </ModalShell>
</template>

<style scoped>
.topic-research { display: flex; flex-direction: column; gap: var(--space-4); }
.topic-research__controls { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: end; gap: var(--space-3); }
.topic-research__preference, .topic-research__kind { min-width: 0; color: var(--text-secondary); font-size: var(--text-sm); }
.topic-research__preference { display: flex; flex-direction: column; gap: var(--space-2); }
.topic-research__preference > span { color: var(--text-faint); font-size: var(--text-xs); }
.topic-research__preference input { min-width: 0; padding: var(--space-2) var(--space-3); color: var(--text-primary); background: var(--surface-well); border: 1px solid var(--line); border-radius: var(--radius-sm); font: inherit; }
.topic-research__preference input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.topic-research__kind { margin: 0; padding: 0; border: 0; }
.topic-research__kind legend { margin-bottom: var(--space-2); }
.topic-research__kind > div { display: flex; gap: 2px; padding: 2px; background: var(--surface-well); border: 1px solid var(--line-faint); border-radius: var(--radius-sm); }
.topic-research__kind button { padding: 0.4375rem 0.625rem; color: var(--text-muted); background: transparent; border: 0; border-radius: var(--radius-xs); font: inherit; font-size: var(--text-xs); cursor: pointer; }
.topic-research__kind button.active { color: var(--accent-600); background: var(--surface-card); box-shadow: var(--shadow-sm); }
.topic-research__go { white-space: nowrap; }
.topic-research__privacy { margin: calc(-1 * var(--space-2)) 0 0; color: var(--text-faint); font-size: var(--text-xs); line-height: 1.6; }
.topic-research__status { display: flex; align-items: center; justify-content: center; gap: var(--space-3); padding: var(--space-10) var(--space-4); color: var(--accent-500); text-align: left; }
.topic-research__status strong { color: var(--text-primary); font-size: var(--text-base); }
.topic-research__status p { margin: var(--space-1) 0 0; color: var(--text-muted); font-size: var(--text-sm); }
.topic-research__error { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-4); color: var(--warn); background: color-mix(in srgb, var(--warn) 7%, transparent); border: 1px solid color-mix(in srgb, var(--warn) 22%, transparent); border-radius: var(--radius-md); }
.topic-research__error p { margin: 0; font-size: var(--text-sm); }
.topic-research__summary { padding: var(--space-4); background: color-mix(in srgb, var(--accent-400) 6%, var(--surface-card)); border: 1px solid color-mix(in srgb, var(--accent-400) 16%, var(--line-faint)); border-radius: var(--radius-md); }
.topic-research__summary-head { display: flex; justify-content: space-between; gap: var(--space-3); color: var(--text-primary); font-size: var(--text-sm); }
.topic-research__summary-head span { color: var(--text-faint); font-size: var(--text-xs); }
.topic-research__summary > p { margin: var(--space-2) 0 0; color: var(--text-secondary); font-size: var(--text-sm); line-height: 1.75; }
.topic-research__sources { margin-top: var(--space-3); color: var(--accent-600); font-size: var(--text-xs); }
.topic-research__sources summary { cursor: pointer; }
.topic-research__sources ul { display: flex; flex-direction: column; gap: var(--space-3); max-height: 18rem; margin: var(--space-3) 0 0; padding: 0; overflow-y: auto; list-style: none; }
.topic-research__sources li { display: flex; align-items: flex-start; gap: var(--space-2); }
.topic-research__source-id { flex: none; padding-top: 1px; color: var(--accent-600); font-variant-numeric: tabular-nums; }
.topic-research__sources a { color: var(--text-primary); text-decoration: none; }
.topic-research__sources a:hover { text-decoration: underline; }
.topic-research__sources small { margin-left: var(--space-2); color: var(--text-faint); }
.topic-research__sources li p { margin: 2px 0 0; color: var(--text-muted); line-height: 1.55; }
.topic-research__originality-note { margin: 0; padding: var(--space-2) var(--space-3); color: var(--text-muted); background: var(--surface-well); border-radius: var(--radius-sm); font-size: var(--text-xs); line-height: 1.65; }
.topic-research__originality-note strong { color: var(--text-secondary); }
.topic-research__ideas { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-3); }
.topic-card { display: flex; flex-direction: column; min-width: 0; padding: var(--space-5); background: var(--surface-card); border: 1px solid var(--line-faint); border-radius: var(--radius-lg); box-shadow: var(--shadow-sm); }
.topic-card__head { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-3); }
.topic-card__genre { color: var(--accent-600); font-size: var(--text-xs); }
.topic-card__head h3 { margin: var(--space-1) 0 0; color: var(--text-primary); font-family: var(--font-heading); font-size: var(--text-lg); line-height: 1.45; }
.topic-card__kind { flex: none; padding: 2px 7px; color: var(--text-secondary); background: var(--surface-well); border-radius: var(--radius-xs); font-size: var(--text-xs); }
.topic-card__premise { margin: var(--space-3) 0; color: var(--text-primary); font-size: var(--text-sm); line-height: 1.8; white-space: pre-wrap; }
.topic-card__details { display: flex; flex-direction: column; gap: var(--space-2); margin: 0; padding-top: var(--space-3); border-top: 1px solid var(--line-faint); }
.topic-card__details > div { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: var(--space-2); }
.topic-card__details dt { color: var(--text-faint); font-size: var(--text-xs); }
.topic-card__details dd { margin: 0; color: var(--text-secondary); font-size: var(--text-xs); line-height: 1.7; }
.topic-card__originality { margin: var(--space-3) 0 0; color: var(--ok); font-size: var(--text-xs); }
.topic-card__foot { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); margin-top: auto; padding-top: var(--space-4); }
.topic-card__citations { display: flex; gap: var(--space-1); color: var(--text-faint); font-size: var(--text-xs); }
.topic-card__citations a { color: var(--accent-600); text-decoration: none; }
.spin { animation: topic-spin 1s linear infinite; }
@keyframes topic-spin { to { transform: rotate(360deg); } }
@media (max-width: 760px) {
  .topic-research__controls { grid-template-columns: 1fr; align-items: stretch; }
  .topic-research__go { justify-self: start; }
  .topic-research__ideas { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
</style>
