<script setup lang="ts">
/**
 * 大纲板路由页面（方案 A · 故事线俯视板，2026-09-03 重写）。
 *
 * 书级规划面：一根章号轴俯视全书（张力折线/伏笔弧线/真相揭示朱点），
 * 下方章卡纵列承载每章规划（打算/关键情节进度/伏笔埋收/大纲就地编辑）。
 * 编辑只碰规划层——正文永远回写作台写（画布即事实源不变）；
 * 与世界页时间轴正交：那边按世界时间排设定事实，这边按章号排叙事节奏。
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useAppStore } from '../../app/useAppStore'
import { useToast } from '../../../composables/useToast'
import { useStoryline } from '../composables/useStoryline'
import {
  alignTensionSamples,
  anchorProgress,
  buildStoryArcs,
  chapterMarks,
  spineIntentText,
} from '../engine/storyline'
import StorylineAxis from '../presentation/StorylineAxis.vue'
import ChapterCard, { type ChapterCardData } from '../presentation/ChapterCard.vue'
import SettingChatContainer from '../../setting-chat/containers/SettingChatContainer.vue'
import { DEFAULT_SETTINGS_WORKSPACE_MODE } from '../../setting-chat/engine/workspaceMode'
import { storyGraphApi } from '../../../services/api/domain/storyGraph.api'
import LegacyStructureNotice from '../../story-graph/presentation/LegacyStructureNotice.vue'
import { bookHasOutline, hasStoryGraph } from '../../story-graph/engine/legacy'

const route = useRoute()
const router = useRouter()
const store = useAppStore()
const { showToast } = useToast()

const currentBook = store.currentBook
const sortedChapters = store.sortedChapters

const bookIdFromRoute = computed(() => (route.params.bookId as string) || null)
watch(
  bookIdFromRoute,
  (newBookId) => {
    if (newBookId && newBookId !== store.currentBookId.value) {
      store.selectBook(newBookId)
    }
  },
  { immediate: true }
)

// ===== 数据聚合（spine/伏笔/张力/真相 四路并行）=====

const chapterIds = computed(() => sortedChapters.value.map((c) => c.id))
const { spines, ledgers, tensionSamples, reveals, reload } = useStoryline(bookIdFromRoute, chapterIds)

const numberById = computed(() => {
  const m = new Map<string, number>()
  sortedChapters.value.forEach((c) => m.set(c.id, c.chapter_number))
  return m
})
const validNumbers = computed(() => new Set(sortedChapters.value.map((c) => c.chapter_number)))

const arcs = computed(() => buildStoryArcs(ledgers.value, numberById.value, validNumbers.value))
const tensionAligned = computed(() => alignTensionSamples(tensionSamples.value, validNumbers.value))

const openArcCount = computed(() => arcs.value.filter((a) => !a.resolved).length)
const revealTotal = computed(() => {
  let n = 0
  for (const labels of reveals.value.values()) n += labels.length
  return n
})

const axisChapters = computed(() =>
  sortedChapters.value.map((c) => ({
    id: c.id,
    number: c.chapter_number,
    title: c.title || c.chapter_name || '',
  }))
)

const cards = computed<ChapterCardData[]>(() =>
  sortedChapters.value.map((c) => {
    const n = c.chapter_number
    const spine = spines.value[c.id] ?? null
    const prog = anchorProgress(spine)
    const marks = chapterMarks(arcs.value, n)
    return {
      id: c.id,
      number: n,
      title: c.title || c.chapter_name || '',
      status: c.status,
      wordCount: c.word_count ?? 0,
      outline: c.outline_text || '',
      intentText: spineIntentText(spine),
      anchorDone: prog.done,
      anchorTotal: prog.total,
      revealLabels: reveals.value.get(n) ?? [],
      planted: marks.planted,
      resolved: marks.resolved,
    }
  })
)

// ===== 大纲就地编辑（2s 防抖落盘；失焦/收起立即冲账）=====

const expandedId = ref<string | null>(null)
const draft = ref('')
const saveState = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
let saveTimer: ReturnType<typeof setTimeout> | null = null

function currentOutlineOf(chapterId: string): string {
  return sortedChapters.value.find((c) => c.id === chapterId)?.outline_text || ''
}

/** 冲账落盘：无待存/保存成功 → true；异常 → false（调用方可据此中止切换/刷新，
 *  防止失败的旧 draft 被后续刷新覆盖或悄悄藏掉。不消费返回值的调用方不受影响） */
async function flushSave(): Promise<boolean> {
  if (!expandedId.value) return true
  if (draft.value === currentOutlineOf(expandedId.value)) return true
  const id = expandedId.value
  const text = draft.value
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  saveState.value = 'saving'
  try {
    await store.updateChapter(id, { outline_text: text })
    if (expandedId.value === id && draft.value === text) saveState.value = 'saved'
    return true
  } catch (e: any) {
    saveState.value = 'error'
    showToast('大纲保存失败：' + (e?.message || '未知错误'), 'error')
    return false
  }
}

function onDraftInput(text: string) {
  draft.value = text
  if (saveState.value !== 'idle') saveState.value = 'idle'
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    saveTimer = null
    flushSave()
  }, 2000)
}

function toggleEdit(ch: ChapterCardData) {
  if (legacyReadonly.value) return // 只读：章大纲不就地编辑（旧大纲可导入画布）
  if (expandedId.value === ch.id) {
    flushSave()
    expandedId.value = null
    return
  }
  flushSave()
  expandedId.value = ch.id
  draft.value = ch.outline
  saveState.value = 'idle'
}

onBeforeUnmount(() => {
  if (saveTimer) clearTimeout(saveTimer)
  flushSave()
})

// ===== AI 共创（对话式设定工坊，domain=outline）=====
// AI 共创为第一优先级默认入口（产品拍板）：默认进页即全页 AI 工作台（mode="page"），
// 大纲板传统视图为辅助视图；不持久化 classic，每次进入默认 chat。
// 始终挂载 + v-show：close 只隐藏，不重跑 init、不丢输入草稿；:key 仅切书重建。
const settingChatOpen = ref(DEFAULT_SETTINGS_WORKSPACE_MODE === 'chat')

// ===== 一书一权威（设计稿 21 §7.3）：这本书启用故事画布后，大纲板只读 =====
// 旧大纲可读、可导入画布（候选场景）、可在画布继续；就地编辑与 AI 共创大纲域关闭。
// 服务端对 PUT /books.outline、PUT /chapters.outline_text、设定工坊 outline 域同闸（409）。
const graphId = ref<string | null>(null)
const legacyReadonly = ref(false)
const legacyImporting = ref(false)
const legacyImportDone = ref(false)
const legacyError = ref<string | null>(null)
const legacyCanImportOutline = computed(() =>
  legacyReadonly.value &&
    bookHasOutline((currentBook.value as unknown as { outline?: string | null } | null)?.outline, sortedChapters.value.map((c) => c.outline_text)),
)
let legacyGuard = 0
async function loadLegacyState(bookId: string) {
  const my = ++legacyGuard
  try {
    const data = await storyGraphApi.getGraph(bookId)
    if (my !== legacyGuard) return
    legacyReadonly.value = hasStoryGraph(data)
    graphId.value = hasStoryGraph(data) ? (data as { graph: { id: string } }).graph.id : null
    if (legacyReadonly.value) settingChatOpen.value = false
  } catch {
    if (my !== legacyGuard) return
    legacyReadonly.value = false // 图不可用：不误伤旧页
  }
}
watch(bookIdFromRoute, (id) => {
  legacyImportDone.value = false
  legacyError.value = null
  if (id) void loadLegacyState(id)
}, { immediate: true })

function openCanvas() {
  const bookId = bookIdFromRoute.value || store.currentBookId.value
  if (bookId) router.push({ name: 'canvas', params: { bookId } })
}

async function importOutlineToCanvas() {
  if (!graphId.value || legacyImporting.value) return
  legacyImporting.value = true
  legacyError.value = null
  try {
    const out = await storyGraphApi.importOutline(graphId.value)
    legacyImportDone.value = true
    showToast(`已把旧大纲导入为 ${((out.imported as { node_ids?: string[] })?.node_ids ?? []).length} 个候选场景；到画布逐个确认方向`, 'success')
  } catch (e: any) {
    legacyError.value = e?.message || '导入失败'
  } finally {
    legacyImporting.value = false
  }
}
const activeBookId = computed(() => bookIdFromRoute.value || store.currentBookId.value || '')
/** 从辅助视图进入 AI 主工作台：先冲掉未保存大纲手编（防 2s 防抖后台旧 draft
 *  落盘与 AI 提案快照竞争），保存失败不切换，保留编辑态与 error 由作者处理 */
async function openSettingChat() {
  if (legacyReadonly.value) return // 一书一权威：画布书的 AI 共创大纲域只读
  if (!(await flushSave())) return
  settingChatOpen.value = true
}
/** 采纳后可靠刷新：先冲掉未保存手编（防旧 draft 防抖自动保存覆盖刚采纳的大纲），
 *  冲账失败则中止刷新并提示（selectBook/reload 会用服务端大纲覆盖本地，强刷=静默丢手编），
 *  保留当前视图和编辑态；成功再重取章节（selectBook）与故事线四路数据，
 *  若仍在编辑某章，draft 同步为最新大纲 */
async function onSettingChatApplied() {
  if (!(await flushSave())) {
    showToast('有未保存的大纲改动保存失败，已中止刷新——请先处理页面上的未保存改动', 'error')
    return
  }
  const bookId = bookIdFromRoute.value
  if (bookId) await store.selectBook(bookId)
  await reload()
  if (expandedId.value) {
    if (saveTimer) {
      clearTimeout(saveTimer)
      saveTimer = null
    }
    draft.value = currentOutlineOf(expandedId.value)
    saveState.value = 'idle'
  }
}

// ===== 导航 =====

function backToLibrary() {
  router.push({ name: 'library' })
}

function openChapter(chapterId: string) {
  if (bookIdFromRoute.value) {
    router.push({
      name: 'workspace',
      params: { bookId: bookIdFromRoute.value, chapterId },
    })
  }
}

function seekChapter(chapterId: string) {
  // 瞬时滚动：smooth 依赖 rAF，窗口被遮挡/节流时会被冻结成不滚动
  document.getElementById(`oc-${chapterId}`)?.scrollIntoView({ block: 'center' })
}

const creating = ref(false)

async function newChapter() {
  const bookId = bookIdFromRoute.value || store.currentBookId.value
  if (!bookId) {
    showToast('请先选择一本书', 'warning')
    return
  }
  if (creating.value) return
  creating.value = true
  try {
    const nextNumber =
      sortedChapters.value.reduce((max, c) => Math.max(max, c.chapter_number || 0), 0) + 1
    const chapter = await store.createChapter({
      chapter_number: nextNumber,
      title: `第 ${nextNumber} 章`,
    })
    if (chapter) {
      router.push({
        name: 'workspace',
        params: { bookId, chapterId: chapter.id },
      })
    }
  } catch (e: any) {
    showToast('创建章节失败：' + (e?.message || '未知错误'), 'error')
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <div class="outline-view" :class="{ 'is-chat': settingChatOpen }">
    <!-- AI 共创主工作台（全页 page 模式；applied 后只刷新后台数据不自动跳回，
         close 才切回大纲板辅助视图） -->
    <SettingChatContainer
      v-if="!legacyReadonly"
      v-show="settingChatOpen"
      :key="activeBookId"
      :book-id="activeBookId"
      domain="outline"
      mode="page"
      close-label="大纲板"
      @close="settingChatOpen = false"
      @applied="onSettingChatApplied"
    />

    <!-- 传统大纲板（辅助视图）：v-show 保留章卡/草稿等组件状态；
         display:contents 不改变既有布局语义 -->
    <div class="outline-classic" v-show="!settingChatOpen">
    <header class="outline-header">
      <div class="header-left">
        <button
          class="icon-btn icon-btn-instrument"
          @click="backToLibrary"
          title="返回案头"
          aria-label="返回案头"
        >
          <Icon name="arrow-left" :size="16" />
        </button>
        <div>
          <h1 class="page-title">大纲板</h1>
          <p class="page-subtitle">
            {{ currentBook?.title || '' }} · {{ sortedChapters.length }} 章
            <template v-if="openArcCount">· {{ openArcCount }} 条伏笔未收</template>
            <template v-if="revealTotal">· {{ revealTotal }} 处待揭真相</template>
          </p>
        </div>
      </div>
      <div class="header-actions">
        <button
          v-if="!legacyReadonly"
          class="btn-secondary btn-ghost"
          title="对话生成结构化提案，逐项确认后采纳"
          @click="openSettingChat"
        >
          <Icon name="sparkles" :size="16" />
          <span>AI 共创</span>
        </button>
        <button
          class="btn-primary btn-primary-instrument"
          :disabled="creating || !currentBook"
          :aria-label="creating ? '正在创建章节' : '新建章节'"
          @click="newChapter"
        >
          <Icon name="plus" :size="16" />
          <span>{{ creating ? '创建中…' : '新建章节' }}</span>
        </button>
      </div>
    </header>

    <LegacyStructureNotice
      v-if="legacyReadonly"
      :can-import="legacyCanImportOutline"
      :importing="legacyImporting"
      :import-done="legacyImportDone"
      :error="legacyError"
      @open-canvas="openCanvas"
      @import="importOutlineToCanvas"
    />

    <div class="outline-body" :class="{ 'is-legacy-readonly': legacyReadonly }">
      <div v-if="sortedChapters.length === 0" class="empty-state">
        <h2 class="empty-state__title">暂无章节</h2>
        <p>新建第一个章节开始规划你的故事。</p>
        <button class="btn-primary btn-primary-instrument" :disabled="creating || !currentBook" @click="newChapter">
          <Icon name="plus" :size="16" />
          <span>{{ creating ? '创建中…' : '新建章节' }}</span>
        </button>
      </div>

      <template v-else>
        <StorylineAxis
          :chapters="axisChapters"
          :arcs="arcs"
          :tension="tensionAligned"
          :reveals="reveals"
          @seek="seekChapter"
        />
        <div class="chapter-list">
          <ChapterCard
            v-for="(card, idx) in cards"
            :key="card.id"
            :chapter="card"
            :editing="expandedId === card.id"
            :draft="expandedId === card.id ? draft : ''"
            :save-state="expandedId === card.id ? saveState : 'idle'"
            :enter-index="idx < 6 ? idx : null"
            :readonly="legacyReadonly"
            @open="openChapter(card.id)"
            @toggle-edit="toggleEdit(card)"
            @draft-input="onDraftInput"
            @draft-blur="flushSave"
          />
        </div>
      </template>
    </div>
    </div>

    <!-- AI 共创工作台已上移至页面根部（v-show 常驻挂载） -->
  </div>
</template>

<style scoped>
.outline-view {
  height: 100%;
  overflow-y: auto;
  /* Studio 冷白工作面：无装饰渐变，细线分区 */
  background: var(--surface-desk);
  padding: var(--space-6) var(--space-8);
}

/* AI 共创全页工作台在场：根滚动/padding 让位给 page 工作台自管布局（防双滚） */
.outline-view.is-chat {
  padding: 0;
  overflow: hidden;
}

/* 传统大纲板包裹层：display:contents 保持原布局（header/body 直接参与
   页面流）；v-show 隐藏时内联 display:none 优先级高于 contents，正常整枝隐藏 */
.outline-classic {
  display: contents;
}

/* 一书一权威：只读态的刊头提示落在页头与正文之间，随 .outline-classic 的 contents 布局 */
.outline-view > .sg-legacy {
  max-width: 88rem;
  margin: 0 auto var(--space-4);
}
.outline-body.is-legacy-readonly .chapter-list {
  opacity: 0.92;
}

/* 页头：直接落在环境光桌面的刊头，不再叠加硬竖线与基线 */
.outline-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: var(--space-6);
  max-width: 88rem;
  margin: 0 auto var(--space-4);
  padding-bottom: var(--space-2);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-shrink: 0;
}

.page-title {
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
  line-height: 1.2;
}

.page-subtitle {
  font-size: 0.75rem;
  color: var(--text-muted);
  margin: 0.375rem 0 0;
  letter-spacing: 0.02em;
  font-variant-numeric: tabular-nums;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.75rem;
  height: 1.75rem;
  border-radius: var(--radius-xs);
  color: var(--text-secondary);
  cursor: pointer;
}
.icon-btn {
  border: 1px solid transparent;
  background: transparent;
  transition: background var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}

.icon-btn:hover {
  background: var(--state-hover);
}

.icon-btn:active {
  background: color-mix(in srgb, var(--accent-500) 12%, transparent);
}

.icon-btn:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 1px;
}

.outline-body {
  min-height: 400px;
  max-width: 88rem;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

/* 编辑板：章节网格索引（不再是孤立长条卡）；编辑中的卡在网格内展开 */
.chapter-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(21rem, 1fr));
  gap: var(--space-3);
  align-items: start;
}
/* 编辑中的章卡横跨整行（编辑板上的「摊开稿纸」） */
.chapter-list > :deep(.oc-card.editing) {
  grid-column: 1 / -1;
}

/* 窄屏：网格退单列 */
@media (max-width: 720px) {
  .chapter-list {
    grid-template-columns: minmax(0, 1fr);
  }
}

.empty-state {
  padding: var(--space-12) var(--space-8);
  background:
    radial-gradient(ellipse at 50% 0%, color-mix(in srgb, var(--accent-400) 9%, transparent) 0%, transparent 58%),
    var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-sm);
  text-align: center;
}

.empty-state__title {
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  font-weight: 500;
  letter-spacing: 0.06em;
  color: var(--text-primary);
  margin: 0;
}

.empty-state p {
  font-size: 0.8125rem;
  margin: 0 0 1.25rem;
}
</style>
