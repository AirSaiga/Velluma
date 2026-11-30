<script setup lang="ts">
/**
 * 新建作品唯一容器：作品类型 + 书名（可空）+ 一个念头 → 一书一章一图 → 进入故事画布。
 * 长期世界、完整大纲、人物档案和文风试写都不是必经步骤；失败可见，不建空演示页。
 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAppStore } from '../../app/useAppStore'
import { useToast } from '../../../composables/useToast'
import Icon from '../../../components/Icon.vue'
import TopicInspirationModal from './TopicInspirationModal.vue'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import type { TopicIdea } from '../../../services/api/domain/topicResearch.api'
import { premiseFromTopicIdea, titleFromTopicIdea } from '../engine/topicIdea'
import { describeGraphError } from '../engine/graph'
import { vAutogrow } from '../../../shared/utils/autogrow'

const router = useRouter()
const store = useAppStore()
const { showToast } = useToast()

const title = ref('')
const premise = ref('')
const workKind = ref<'novel' | 'short_story'>('short_story')
const submitting = ref(false)
const showTopicInspiration = ref(false)
const error = ref<string | null>(null)
const canSubmit = computed(() => !!premise.value.trim() && !submitting.value)

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  error.value = null
  try {
    // 1. 建书（store.createBook 会选中该书并加载）；书名缺省取念头首句
    const bookTitle = title.value.trim() || premise.value.trim().split(/[。！？!?\n]/)[0].slice(0, 24) || '未命名故事'
    const book = await store.createBook({ title: bookTitle, work_kind: workKind.value } as never)
    if (!book?.id) throw new Error('创建书籍失败')
    // 2. 建第一章（走 store：返回值进 chapters 并选中，避免「空目录」竞态）
    const chapter = await store.createChapter({
      chapter_number: 1, chapter_name: '第1章', title: '', outline_text: '', content_text: '', status: 'draft',
    } as never)
    if (!chapter?.id) throw new Error('创建章节失败')
    // 3. 建图（念头作为起点；第一个场景由作者在画布上确认——AI 只给建议）
    await storyGraphApi.createGraph(book.id, { premise: premise.value.trim(), chapter_id: chapter.id })
    try { localStorage.setItem(`velluma:work_form:${book.id}`, 'canvas') } catch { /* 记忆失败只影响下次默认形态 */ }
    showToast('故事已开本：接下来确认第一场的方向', 'success')
    router.push({ name: 'canvas', params: { bookId: book.id, chapterId: chapter.id } })
  } catch (e: any) {
    error.value = describeGraphError(e, '新建作品失败：' + (e?.message || '未知错误'))
    showToast(error.value!, 'error')
  } finally {
    submitting.value = false
  }
}

function applyTopicIdea(idea: TopicIdea) {
  // 采纳只回填当前草稿，不自动建书；作者仍可继续修改后再进入画布。
  workKind.value = idea.work_kind
  title.value = titleFromTopicIdea(idea)
  premise.value = premiseFromTopicIdea(idea)
  error.value = null
  showToast('点子已填入，可以继续改成你自己的故事', 'success')
}

function cancel() {
  router.push({ name: 'library' })
}
</script>

<template>
  <div class="story-create">
    <form class="story-create__card" aria-label="新建作品" @submit.prevent="submit">
      <h1>新建作品</h1>
      <p class="story-create__hint">从一个念头开始就好。世界、大纲、人物档案都可以以后再补；每一场怎么走，由你在画布上决定。</p>
      <button type="button" class="story-create__inspiration" :disabled="submitting" data-testid="story-find-topic" @click="showTopicInspiration = true">
        <span class="story-create__inspiration-icon"><Icon name="sparkles" :size="18" /></span>
        <span class="story-create__inspiration-copy"><strong>还不知道写什么？</strong><small>调研近期热门题材，找到能真正开写的方向</small></span>
        <Icon name="arrow-right" :size="16" />
      </button>
      <label class="story-create__field">书名（可空，缺省取念头的第一句）
        <input v-model="title" class="story-create__input" maxlength="120" :disabled="submitting" />
      </label>
      <fieldset class="story-create__field">
        <legend>作品类型</legend>
        <div class="story-create__kinds" role="radiogroup" aria-label="作品类型">
          <button type="button" role="radio" :aria-checked="workKind === 'short_story'" :class="{ active: workKind === 'short_story' }" :disabled="submitting" @click="workKind = 'short_story'">短篇（单篇正文，不分章）</button>
          <button type="button" role="radio" :aria-checked="workKind === 'novel'" :class="{ active: workKind === 'novel' }" :disabled="submitting" @click="workKind = 'novel'">长篇（按章节组织）</button>
        </div>
      </fieldset>
      <label class="story-create__field">这个故事的念头
        <textarea v-autogrow v-model="premise" class="story-create__input story-create__input--area" rows="4" maxlength="500" :disabled="submitting" placeholder="例：雨夜，一个已经退休的公交司机再次坐上自己过去的线路。" autofocus />
      </label>
      <p v-if="error" class="story-create__error" role="alert">{{ error }}</p>
      <div class="story-create__tools">
        <button type="submit" class="btn-primary btn-primary-instrument" :disabled="!canSubmit">{{ submitting ? '正在开本…' : '进入故事画布' }}</button>
        <button type="button" class="btn-secondary btn-ghost" :disabled="submitting" @click="cancel">取消</button>
      </div>
    </form>
    <TopicInspirationModal
      v-if="showTopicInspiration"
      :work-kind="workKind"
      @close="showTopicInspiration = false"
      @apply="applyTopicIdea"
    />
  </div>
</template>

<style scoped>
.story-create {
  height: 100%;
  overflow-y: auto;
  background: var(--surface-desk);
  padding: 3rem 2.75rem 4rem;
  display: flex;
  justify-content: center;
}
.story-create__card {
  width: 100%;
  max-width: 640px;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-8);
  background: var(--surface-card);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  box-shadow: 0 8px 32px rgba(3, 10, 22, 0.1);
}
.story-create__card h1 { margin: 0; font-size: var(--text-2xl); }
.story-create__hint { margin: 0; font-size: var(--text-sm); color: var(--text-secondary); line-height: 1.6; }
.story-create__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--text-secondary); }
.story-create__input {
  font: inherit;
  font-size: var(--text-base);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-well);
  color: var(--text-primary);
}
.story-create__input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
/* 念头随内容长高（v-autogrow），到上限才内部滚动；页面本身已可滚动，resize 交给自动量高 */
.story-create__input--area { resize: none; line-height: 1.7; overflow-y: hidden; max-height: min(52vh, 420px); }
.story-create__error { margin: 0; font-size: var(--text-sm); color: var(--warn); }
.story-create__kinds { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.story-create__kinds button { padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-well); color: var(--text-secondary); font: inherit; font-size: var(--text-sm); cursor: pointer; }
.story-create__kinds button.active { border-color: var(--accent-400); background: var(--mint-bg); color: var(--accent-600); }
.story-create__inspiration { display: flex; align-items: center; gap: var(--space-3); width: 100%; padding: var(--space-3) var(--space-4); color: var(--accent-600); text-align: left; background: color-mix(in srgb, var(--accent-400) 7%, var(--surface-card)); border: 1px solid color-mix(in srgb, var(--accent-400) 22%, var(--line-faint)); border-radius: var(--radius-md); cursor: pointer; transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out); }
.story-create__inspiration:hover { border-color: var(--accent-400); background: color-mix(in srgb, var(--accent-400) 11%, var(--surface-card)); }
.story-create__inspiration:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 2px; }
.story-create__inspiration-icon { display: inline-flex; align-items: center; justify-content: center; flex: none; width: 2.25rem; height: 2.25rem; background: color-mix(in srgb, var(--accent-400) 12%, transparent); border-radius: var(--radius-sm); }
.story-create__inspiration-copy { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 2px; }
.story-create__inspiration-copy strong { color: var(--text-primary); font-size: var(--text-sm); font-weight: 600; }
.story-create__inspiration-copy small { color: var(--text-muted); font-size: var(--text-xs); line-height: 1.5; }
.story-create__tools { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
@media (max-width: 1093px) {
  .story-create { padding: 2rem 1.5rem 3rem; }
}
</style>
