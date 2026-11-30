<script setup lang="ts">
/**
 * 当前场工作区·「展开」步（presentation）：内部步骤默认收成一条可横向滚动的导轨，
 * 点芯片才展开一个详情；固定提纲可通过 detailTarget 接管详情，但不接管这里的操作状态。
 *
 * - AI 临时展开与已写入步骤保留各自来源；两组同时存在时明确切换，不重复平铺。
 * - AI 建议与已写入步骤都沿用在就地编辑、删除、排序、加一步及全部 emits。
 * - 「保留为建议」与「写这一场」始终携带改过的 expansionList。
 * - 动作 / 画面仍在选中详情里按需折叠，编辑表单字段一个不删。
 */
import { computed, reactive, ref, watch } from 'vue'
import type { ExpansionBeat, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { BEAT_KIND_LABELS } from '../engine/graph'
import { stepProgressNote, type ProgressionView } from '../engine/progression'

const props = defineProps<{
  scene: StoryNode
  beats: StoryNode[]
  expansion: ExpansionBeat[] | null
  expansionMajorTurn: { found: boolean; description: string } | null
  expansionStale: boolean
  busyExpand: boolean
  busy: boolean
  canWrite: boolean
  writeHint?: string
  /** 可选 CSS selector；传入后把唯一详情 / 编辑表送到固定提纲等外部宿主。 */
  detailTarget?: string
  /** 中央聚焦版由正文区提供唯一主行动；独立使用时可保留展开区写入口。 */
  showPrimary?: boolean
  /** 步骤进度视图（accepted 前缀 / 当前步 / 候选占用 / 三种生成可用性） */
  progression?: ProgressionView | null
}>()
const emit = defineEmits<{
  (e: 'write', beats?: ExpansionBeat[]): void
  (e: 'write-step'): void
  (e: 'accept-beat'): void
  (e: 'reset-progress'): void
  (e: 'expand-ai'): void
  (e: 'keep-expansion'): void
  (e: 'dismiss-expansion'): void
  (e: 'save-beat', id: string, fields: { beat_kind: string; title: string; summary: string; visual: Record<string, string | undefined> | null }): void
  (e: 'add-beat', fields: { beat_kind: string; title: string; summary: string; visual: Record<string, string | undefined> | null }): void
  (e: 'remove-beat', id: string): void
  (e: 'move-beat', id: string, dir: -1 | 1): void
  (e: 'update-expansion-beat', index: number, beat: ExpansionBeat): void
  (e: 'remove-expansion-beat', index: number): void
}>()

type RailSource = 'expansion' | 'beats'
type RailItem = {
  key: string
  index: number
  source: RailSource
  beat: StoryNode | ExpansionBeat
}

/** 就地编辑器：key = 已写入步骤的 id，或 `x${i}`（临时展开），或 `new`（加一步） */
const editingKey = ref<string | null>(null)
const selectedKey = ref<string | null>(null)
const selectedSource = ref<RailSource>('expansion')
const draft = reactive({ kind: 'plot', title: '', summary: '', visible_action: '', focus: '' })
const editTitleInput = ref<HTMLInputElement | null>(null)
const editedExpansion = ref<Set<number>>(new Set())

const expansionList = computed(() => props.expansion ?? [])
const showExpansion = computed(() => expansionList.value.length > 0 || !!props.expansionMajorTurn?.found)
const hasLiveExpansion = computed(() => showExpansion.value && !props.expansionStale && expansionList.value.length > 0)
const hasBothSources = computed(() => hasLiveExpansion.value && props.beats.length > 0)
const expansionActionLabel = computed(() => {
  if (props.busyExpand) return 'AI 正在拆步骤…'
  if (props.progression?.hasProgress) return '让 AI 重新规划剩余步骤'
  return (props.beats.length || showExpansion.value) ? '让 AI 把这一场重新拆成几步' : '让 AI 把这一场拆成几步'
})
const railSource = computed<RailSource>(() => {
  if (selectedSource.value === 'expansion' && hasLiveExpansion.value) return 'expansion'
  if (props.beats.length) return 'beats'
  return hasLiveExpansion.value ? 'expansion' : 'beats'
})
const railItems = computed<RailItem[]>(() => {
  const source = railSource.value
  const list: Array<StoryNode | ExpansionBeat> = source === 'expansion' ? expansionList.value : props.beats
  return list.map((beat, index) => ({
    key: source === 'expansion' ? `x${index}` : (beat as StoryNode).id,
    index,
    source,
    beat,
  }))
})
const selectedItem = computed(() => railItems.value.find((item) => item.key === selectedKey.value) ?? null)
const progressSteps = computed(() => props.progression?.steps ?? [])
/** 纵向列表：approved 步骤带进度状态；作者保留为建议的内部节点仍列出（建议，不计进度）。 */
const progressRows = computed(() => {
  const rows = progressSteps.value.slice()
  const known = new Set(rows.map((r) => r.beat.id))
  let index = rows.length
  for (const beat of props.beats) {
    if (beat.kind !== 'beat' || known.has(beat.id) || beat.direction_state !== 'proposed') continue
    rows.push({ beat, index, status: 'suggested', label: '建议', current: false, locked: false })
    index += 1
  }
  return rows
})
const showProgressionList = computed(() =>
  !!props.progression && railSource.value === 'beats' && progressRows.value.length > 0,
)
function stepStateOf(key: string) {
  return progressSteps.value.find((s) => s.beat.id === key) ?? null
}
function isLockedItem(item: RailItem | null): boolean {
  if (!item || item.source !== 'beats') return false
  return !!stepStateOf(item.key)?.locked
}
const LOCK_HINT = '这一步已经写入进度：可以修改后续步骤，或在正文里直接修改'

/** 整场写入被阻断的原因：推进区已经用同一句解释过就不再重复（有草稿没处理 / 章节顺序 / 前面的场没写等）。 */
const repeatsProgressHint = computed(() => {
  if (!props.writeHint) return false
  return props.writeHint === props.progression?.stepHint || props.writeHint === props.progression?.remainingHint
})

function kindLabel(b: StoryNode | ExpansionBeat) {
  const k = (b as StoryNode).beat_kind ?? (b as ExpansionBeat).kind
  return BEAT_KIND_LABELS[k ?? 'plot'] ?? '推进'
}

function visualOf(b: StoryNode | ExpansionBeat) {
  return (b as StoryNode).visual ?? (b as ExpansionBeat).visual ?? null
}

function hasVisual(b: StoryNode | ExpansionBeat) {
  const visual = visualOf(b)
  return !!(visual?.visible_action || visual?.focus)
}

function isReaction(b: StoryNode | ExpansionBeat) {
  return ((b as StoryNode).beat_kind ?? (b as ExpansionBeat).kind) === 'reaction'
}

function closeDetail() {
  selectedKey.value = null
  editingKey.value = null
}

/** 外部固定提纲可用已写入 id 或临时 x${i} 定位；切来源时也只保留这一份详情。 */
function selectBeat(id: string) {
  if (props.beats.some((beat) => beat.id === id)) {
    editingKey.value = null
    selectedSource.value = 'beats'
    selectedKey.value = id
    return
  }
  const match = /^x(\d+)$/.exec(id)
  const index = match ? Number(match[1]) : -1
  if (index < 0 || index >= expansionList.value.length || !hasLiveExpansion.value) return
  editingKey.value = null
  selectedSource.value = 'expansion'
  selectedKey.value = `x${index}`
}

defineExpose({ selectBeat })

function toggleBeat(item: RailItem) {
  if (selectedKey.value === item.key) closeDetail()
  else selectBeat(item.key)
}

function selectSource(source: RailSource) {
  if (railSource.value === source) return
  closeDetail()
  selectedSource.value = source
}

function requestExpansion() {
  closeDetail()
  selectedSource.value = 'expansion'
  emit('expand-ai')
}

function startEdit(key: string, b: StoryNode | ExpansionBeat | null) {
  if (key !== 'new' && stepStateOf(key)?.locked) return
  if (key === 'new') {
    selectedKey.value = null
    selectedSource.value = 'beats'
  } else {
    selectedKey.value = key
    selectedSource.value = key.startsWith('x') ? 'expansion' : 'beats'
  }
  editingKey.value = key
  draft.kind = ((b as StoryNode)?.beat_kind ?? (b as ExpansionBeat)?.kind ?? 'plot') as typeof draft.kind
  draft.title = b?.title ?? ''
  draft.summary = b?.summary ?? ''
  draft.visible_action = (b && visualOf(b)?.visible_action) || ''
  draft.focus = (b && visualOf(b)?.focus) || ''
  requestAnimationFrame(() => editTitleInput.value?.focus())
}

function cancelEdit() {
  editingKey.value = null
}

function draftFields() {
  const visual = { visible_action: draft.visible_action.trim() || undefined, focus: draft.focus.trim() || undefined }
  return {
    beat_kind: draft.kind,
    title: draft.title.trim(),
    summary: draft.summary.trim(),
    visual: Object.values(visual).some(Boolean) ? visual : null,
  }
}

function confirmEdit() {
  if (!draft.title.trim() || !editingKey.value) return
  const key = editingKey.value
  const fields = draftFields()
  if (key === 'new') {
    emit('add-beat', fields)
  } else if (key.startsWith('x')) {
    const i = Number(key.slice(1))
    const current = expansionList.value[i]
    emit('update-expansion-beat', i, {
      ...current,
      kind: fields.beat_kind as ExpansionBeat['kind'],
      title: fields.title,
      summary: fields.summary || undefined,
      visual: (fields.visual ?? undefined) as ExpansionBeat['visual'],
    })
    editedExpansion.value = new Set(editedExpansion.value).add(i)
  } else {
    emit('save-beat', key, fields)
  }
  editingKey.value = null
}

function removeExpansion(i: number) {
  emit('remove-expansion-beat', i)
  editedExpansion.value = new Set()
  // 临时步骤以索引为 id；删任意一条后都收起，避免选择落到移位后的另一步。
  if (selectedKey.value?.startsWith('x')) selectedKey.value = null
  if (editingKey.value?.startsWith('x')) editingKey.value = null
}

function removeBeat(id: string) {
  if (stepStateOf(id)?.locked) return
  emit('remove-beat', id)
  if (selectedKey.value === id) selectedKey.value = null
  if (editingKey.value === id) editingKey.value = null
}

// 属性更新或来源回退后，不让已不存在的步骤留下陈旧详情 / 编辑草稿。
watch(railItems, (items) => {
  if (selectedKey.value && !items.some((item) => item.key === selectedKey.value)) closeDetail()
})
</script>

<template>
  <section class="sg-beats-panel" aria-label="这一场的内部展开">
    <header class="sg-beats-panel__head">
      <strong>{{ progression ? '推进' : '提纲' }}</strong>
      <button type="button" class="sg-link" :disabled="busyExpand || busy || progression?.allDone" :title="progression?.allDone ? '全部步骤已写：可以另加一步，或直接在正文里修改' : ''" @click="requestExpansion">
        {{ expansionActionLabel }}
      </button>
    </header>

    <div v-if="showExpansion && !expansionStale" class="sg-beats-panel__expansion" role="region" aria-label="AI 的内部展开（建议，尚未确认）">
      <div class="sg-beats-panel__exp-head">
        <span>AI 的展开（建议，尚未确认）——可以直接改</span>
        <span class="sg-beats-panel__tools">
          <button type="button" class="sg-link" :disabled="busy" @click="emit('keep-expansion')">保留为建议</button>
          <button type="button" class="sg-link" @click="emit('dismiss-expansion')">不要</button>
        </span>
      </div>
      <p v-if="expansionMajorTurn?.found" class="sg-beats-panel__major" role="alert">
        这里出现了作品层的重大转折：{{ expansionMajorTurn.description }} ——需要先在「方向」里确认，这一场不会擅自写进去。
      </p>
    </div>
    <p v-else-if="showExpansion && expansionStale" class="muted">这一场的方向变过，上次的展开已过期——可以重新展开。</p>

    <div v-if="hasBothSources" class="sg-beat-source" role="group" aria-label="切换内部步骤来源">
      <span class="sg-beat-source__label">步骤来源</span>
      <button type="button" :aria-pressed="railSource === 'expansion'" @click="selectSource('expansion')">
        AI 临时展开（{{ expansionList.length }}）
      </button>
      <button type="button" :aria-pressed="railSource === 'beats'" @click="selectSource('beats')">
        已写入步骤（{{ beats.length }}）
      </button>
    </div>

    <div v-if="hasBothSources && railItems.length" class="sg-beat-rail__caption">
      <span>{{ railSource === 'expansion' ? 'AI 临时展开' : '已写入步骤' }}</span>
      <span v-if="railSource === 'expansion' && editedExpansion.size">含改过的步骤</span>
    </div>
    <p v-if="!railItems.length && !showExpansion" class="sg-beats-panel__empty">还没有步骤。可让 AI 拆步或自己添加；也可直接写完整场。</p>

    <!-- 有步骤进度时用纵向列表：序号 + 标题 + 已写 / 当前步 / 草稿待处理 / 未写 / 需复核 -->
    <ol v-if="showProgressionList" class="sg-beat-list" aria-label="这一场已写入的内部步骤">
      <li v-for="s in progressRows" :key="s.beat.id">
        <button
          type="button"
          class="sg-beat-row"
          :class="{
            'sg-beat-row--current': s.current,
            'sg-beat-row--written': s.status === 'written',
            'sg-beat-row--pending': s.status === 'pending' || s.status === 'generating',
            'sg-beat-row--review': s.status === 'needs_review',
            'sg-beat-row--active': selectedKey === s.beat.id,
          }"
          :aria-pressed="selectedKey === s.beat.id"
          :aria-expanded="selectedKey === s.beat.id"
          :data-beat-id="s.beat.id"
          :data-step-status="s.status"
          :title="selectedKey === s.beat.id ? '收起这一步' : '展开这一步'"
          @click="toggleBeat({ key: s.beat.id, index: s.index, source: 'beats', beat: s.beat })"
        >
          <span class="sg-beat-row__no">{{ String(s.index + 1).padStart(2, '0') }}</span>
          <span class="sg-beat-row__title">{{ s.beat.title }}</span>
          <span class="sg-beat-row__status">{{ s.label }}</span>
        </button>
      </li>
      <li v-if="!editingKey">
        <button
          type="button"
          class="sg-beat-row sg-beat-row--add"
          aria-label="+ 加一步必须出现的动作或反应"
          title="加一步必须出现的动作或反应"
          :disabled="busy || scene.direction_state !== 'approved'"
          @click="startEdit('new', null)"
        >+ 加一步</button>
      </li>
    </ol>

    <!-- AI 临时展开仍用原有单行导轨；两组来源不会同时平铺 -->
    <ol v-else class="sg-beat-rail" :aria-label="railSource === 'expansion' ? 'AI 临时展开步骤' : '这一场已写入的内部步骤'">
      <li v-for="item in railItems" :key="item.key" class="sg-beat-rail__item">
        <button
          type="button"
          class="sg-beat-chip"
          :class="{ 'sg-beat-chip--active': selectedKey === item.key, 'sg-beat-chip--edited': item.source === 'expansion' && editedExpansion.has(item.index) }"
          :aria-pressed="selectedKey === item.key"
          :aria-expanded="selectedKey === item.key"
          :data-beat-id="item.key"
          :title="selectedKey === item.key ? '收起这一步' : '展开这一步'"
          @click="toggleBeat(item)"
        >
          <span class="sg-beat-chip__no">{{ String(item.index + 1).padStart(2, '0') }}</span>
          <span class="sg-beat-chip__title">{{ item.beat.title }}</span>
        </button>
      </li>
      <li v-if="!editingKey" class="sg-beat-rail__item">
        <button
          type="button"
          class="sg-beat-chip sg-beat-chip--add"
          aria-label="+ 加一步必须出现的动作或反应"
          title="加一步必须出现的动作或反应"
          :disabled="busy || scene.direction_state !== 'approved'"
          @click="startEdit('new', null)"
        >+ 加一步</button>
      </li>
    </ol>

    <!-- 推进区：只写当前步 / 亲笔确认当前步 / 进度不可信时显式修复（不自动清空、不跳步） -->
    <div v-if="progression" class="sg-beat-progress">
      <template v-if="progression.hasProgress && !progression.trusted">
        <p class="sg-beat-progress__warn" role="alert">
          正文与步骤进度需要重新确认：正文里找不到这一场唯一且非空的场景块。系统不会自动清空步骤状态。
        </p>
        <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('reset-progress')">重新核对步骤进度</button>
      </template>
      <template v-else-if="progression.current">
        <div class="sg-beat-progress__tools">
          <button v-if="showPrimary !== false" type="button" class="btn-primary btn-primary-instrument" :disabled="!progression.canWriteStep || busy" :title="progression.stepHint" @click="emit('write-step')">
            {{ progression.canWriteStep ? '让 AI 写这一步' : '让 AI 写这一步（暂不可用）' }}
          </button>
          <button type="button" class="btn-secondary btn-ghost" :disabled="!progression.canAcceptBeat || busy" :title="progression.acceptHint" @click="emit('accept-beat')">这一步我已亲笔写好</button>
        </div>
        <p class="sg-beat-progress__hint">
          {{ progression.canWriteStep ? `当前第 ${progression.currentNumber} 步，共 ${progression.total} 步。` : progression.stepHint }}
          <template v-if="progression.canAcceptBeat">{{ stepProgressNote() }}。</template>
        </p>
      </template>
      <p v-else-if="progression.allDone" class="sg-beat-progress__hint">全部步骤已写；下一步由你决定，不会自动写下一场。</p>
    </div>

    <!-- disabled 时详情留在导轨下；有 selector 时同一份详情 / 编辑表送往固定提纲。 -->
    <Teleport v-if="selectedItem || editingKey === 'new'" :to="detailTarget" :disabled="!detailTarget">
      <section class="sg-beat-detail-host" aria-label="内部步骤详情与编辑">
        <article v-if="selectedItem" class="sg-beat-detail" :data-source="selectedItem.source" :data-beat-id="selectedItem.key">
          <header class="sg-beat-detail__top">
            <span class="sg-beat-detail__no">{{ String(selectedItem.index + 1).padStart(2, '0') }}</span>
            <div class="sg-beat-detail__copy">
              <div class="sg-beat-detail__title-row">
                <strong>{{ selectedItem.beat.title }}</strong>
                <span class="sg-beat-detail__tags">
                  <span class="sg-beat-detail__kind">{{ kindLabel(selectedItem.beat) }}</span>
                  <span v-if="stepStateOf(selectedItem.key)" class="sg-beat-detail__status" :data-step-status="stepStateOf(selectedItem.key)?.status">{{ stepStateOf(selectedItem.key)?.label }}</span>
                </span>
              </div>
            </div>
            <button type="button" class="sg-beat-detail__icon sg-beat-detail__close" title="收起这一步" aria-label="收起这一步" @click="closeDetail">
              <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3.5 10 4.5-4 4.5 4" /></svg>
            </button>
            <span class="sg-beat-detail__tools">
              <template v-if="selectedItem.source === 'expansion'">
                <button type="button" class="sg-link" title="修改这一步" :disabled="editingKey === selectedItem.key" @click="startEdit(selectedItem.key, selectedItem.beat)">改</button>
                <button type="button" class="sg-link" title="去掉这一步" @click="removeExpansion(selectedItem.index)">去掉</button>
              </template>
              <template v-else>
                <span v-if="beats.length > 1" class="sg-beat-detail__reorder" role="group" aria-label="调整步骤顺序">
                  <button type="button" class="sg-beat-detail__icon" aria-label="往前移" :disabled="selectedItem.index === 0 || busy || isLockedItem(selectedItem)" :title="isLockedItem(selectedItem) ? LOCK_HINT : '往前移'" @click="emit('move-beat', selectedItem.key, -1)">
                    <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 12.5v-9m-4 4 4-4 4 4" /></svg>
                  </button>
                  <button type="button" class="sg-beat-detail__icon" aria-label="往后移" :disabled="selectedItem.index === beats.length - 1 || busy || isLockedItem(selectedItem)" :title="isLockedItem(selectedItem) ? LOCK_HINT : '往后移'" @click="emit('move-beat', selectedItem.key, 1)">
                    <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3.5v9m-4-4 4 4 4-4" /></svg>
                  </button>
                </span>
                <button type="button" class="sg-link" :disabled="editingKey === selectedItem.key || isLockedItem(selectedItem)" :title="isLockedItem(selectedItem) ? LOCK_HINT : '修改这一步'" @click="startEdit(selectedItem.key, selectedItem.beat)">改</button>
                <button type="button" class="sg-link" :disabled="busy || isLockedItem(selectedItem)" :title="isLockedItem(selectedItem) ? LOCK_HINT : '去掉这一步'" @click="removeBeat(selectedItem.key)">去掉</button>
              </template>
            </span>
          </header>

          <p class="sg-beat-detail__summary" :class="{ 'sg-beat-detail__summary--empty': !selectedItem.beat.summary }">
            {{ selectedItem.beat.summary || '没有补充说明。' }}
          </p>

          <!-- 两个分支互斥，同时保留 AI / 已写入步骤原有的动作与画面折叠。 -->
          <details v-if="selectedItem.source === 'expansion' && hasVisual(selectedItem.beat)" class="sg-beat-detail__visual">
            <summary>动作 / 画面</summary>
            <span>
              {{ visualOf(selectedItem.beat)?.visible_action }}<template v-if="visualOf(selectedItem.beat)?.focus">（画面重点：{{ visualOf(selectedItem.beat)?.focus }}）</template>
            </span>
          </details>
          <details v-if="selectedItem.source === 'beats' && hasVisual(selectedItem.beat)" class="sg-beat-detail__visual">
            <summary>动作 / 画面</summary>
            <span>
              {{ visualOf(selectedItem.beat)?.visible_action }}<template v-if="visualOf(selectedItem.beat)?.focus">（画面重点：{{ visualOf(selectedItem.beat)?.focus }}）</template>
            </span>
          </details>
          <span v-if="!hasVisual(selectedItem.beat) && isReaction(selectedItem.beat)" class="sg-beat-detail__inner">内心反应</span>
        </article>

        <!-- 就地编辑 / 加一步：沿用 draft / confirmEdit，所有字段与 emits 不变。 -->
        <form v-if="editingKey" class="sg-beat-edit" aria-label="修改内部步骤" @submit.prevent="confirmEdit" @keydown.esc.stop="cancelEdit">
          <label class="sg-beat-edit__field sg-beat-edit__field--kind">类型
            <select v-model="draft.kind" class="sg-input">
              <option value="plot">推进</option><option value="reaction">反应</option><option value="atmosphere">氛围</option><option value="transition">过渡</option>
            </select>
          </label>
          <label class="sg-beat-edit__field">这一步
            <input ref="editTitleInput" v-model="draft.title" class="sg-input" maxlength="120" />
          </label>
          <label class="sg-beat-edit__field">说明 <span class="sg-help">留空：写正文时只按这一步的标题推进</span>
            <input v-model="draft.summary" class="sg-input" maxlength="300" />
          </label>
          <label class="sg-beat-edit__field">可见动作 <span class="sg-help">留空：不指定画面，AI 按这一步自行决定</span>
            <input v-model="draft.visible_action" class="sg-input" maxlength="200" />
          </label>
          <label class="sg-beat-edit__field">画面重点 <span class="sg-help">留空：分镜参考里不标注重点，不影响正文</span>
            <input v-model="draft.focus" class="sg-input" maxlength="120" />
          </label>
          <div class="sg-beats-panel__tools sg-beat-edit__actions">
            <button type="submit" class="btn-primary btn-primary-instrument" :disabled="!draft.title.trim() || busy">{{ editingKey === 'new' ? '加一步' : '保存' }}</button>
            <button type="button" class="btn-secondary btn-ghost" @click="cancelEdit">取消</button>
          </div>
        </form>
      </section>
    </Teleport>

    <!-- 写这一场的原因只在推进区没有同一句话时补在底部，避免同一句阻断原因上下各来一遍 -->
    <p v-if="writeHint && !canWrite && !repeatsProgressHint" class="sg-beats-panel__hint">{{ writeHint }}</p>
    <div v-if="showPrimary !== false" class="sg-beats-panel__primary">
      <button type="button" class="btn-primary btn-primary-instrument" :disabled="!canWrite || busy || expansionMajorTurn?.found" :title="expansionMajorTurn?.found ? '展开里有重大转折，先在方向里确认' : writeHint" @click="emit('write', showExpansion && !expansionStale ? expansionList : undefined)">
        写这一场
      </button>
      <span v-if="showExpansion && !expansionStale" class="muted">会带上{{ editedExpansion.size ? '改过的' : '当前' }}展开步骤</span>
    </div>
  </section>
</template>

<style scoped>
.sg-beats-panel { display: flex; flex-direction: column; gap: var(--space-2); }
.sg-beats-panel__head { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-2); }
.sg-beats-panel__head strong { font-size: var(--text-md); font-weight: 600; letter-spacing: .01em; }
.sg-beats-panel__head p, .sg-beats-panel__empty, .sg-beats-panel__hint, .muted { margin: 0; font-size: var(--text-xs); color: var(--text-muted); line-height: 1.6; }
.sg-beats-panel__empty { padding: 12px; border: 1px dashed var(--line); border-radius: var(--radius-sm); background: var(--surface-well); line-height: 1.7; }
.sg-beats-panel__expansion { padding: var(--space-2) var(--space-3); border: 1px dashed var(--mint-line); border-radius: var(--radius-md); background: var(--mint-bg); display: flex; flex-direction: column; gap: var(--space-1); }
.sg-beats-panel__exp-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--space-2); font-size: var(--text-xs); color: var(--mint-ink); }
.sg-beats-panel__major { margin: 0; font-size: var(--text-xs); color: var(--warn); }
.sg-beats-panel__tools { display: flex; gap: var(--space-1); align-items: center; }
.sg-beat-source { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; font-size: var(--text-xs); }
.sg-beat-source__label { margin-right: 2px; color: var(--text-muted); }
.sg-beat-source button { padding: 3px 8px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface-card); color: var(--text-secondary); font: inherit; cursor: pointer; }
.sg-beat-source button[aria-pressed='true'] { border-color: var(--accent-400); background: var(--mint-bg); color: var(--accent-600); }
.sg-beat-rail__caption { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-bottom: -4px; color: var(--text-muted); font-size: var(--text-xs); }
/* 逐步列表（有进度时）：纵向、两位序号、状态文字；当前步高亮，accepted 只在详情里锁操作 */
.sg-beat-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 1px; }
.sg-beat-list > li { min-width: 0; }
.sg-beat-list > li + li { border-top: 1px solid var(--line-faint); }
.sg-beat-row {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 7px 6px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: var(--text-xs);
  text-align: left;
  cursor: pointer;
}
.sg-beat-row:hover:not(:disabled) { background: var(--surface-well); color: var(--text-primary); }
.sg-beat-row--active { border-color: var(--accent-400); background: var(--mint-bg); color: var(--accent-600); }
.sg-beat-row--current { color: var(--accent-600); font-weight: 600; }
.sg-beat-row--current .sg-beat-row__status { color: var(--accent-600); }
.sg-beat-row--written { color: var(--text-secondary); }
.sg-beat-row--pending .sg-beat-row__status, .sg-beat-row--review .sg-beat-row__status { color: var(--warn); }
.sg-beat-row__no { color: var(--text-faint); font-size: 10px; font-variant-numeric: tabular-nums; }
.sg-beat-row__title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sg-beat-row__status { color: var(--text-faint); font-size: 10px; white-space: nowrap; }
.sg-beat-row--add { display: block; color: var(--accent-600); }
.sg-beat-row:disabled { color: var(--text-faint); cursor: default; }
.sg-beat-detail__status { padding: 1px 7px; border: 1px solid var(--line); border-radius: var(--radius-pill); color: var(--text-secondary); font-size: 10px; white-space: nowrap; }
.sg-beat-detail__status[data-step-status='written'] { color: var(--accent-600); border-color: var(--mint-line); background: var(--mint-bg); }
.sg-beat-detail__status[data-step-status='pending'], .sg-beat-detail__status[data-step-status='generating'], .sg-beat-detail__status[data-step-status='needs_review'] { color: var(--warn); border-color: var(--warn); background: var(--warn-bg); }
.sg-beat-progress { display: flex; flex-direction: column; gap: var(--space-2); padding-top: var(--space-2); border-top: 1px solid var(--line-faint); }
.sg-beat-progress__tools { display: flex; flex-wrap: wrap; gap: var(--space-1); }
.sg-beat-progress__hint, .sg-beat-progress__warn { margin: 0; font-size: var(--text-xs); color: var(--text-muted); line-height: 1.6; }
.sg-beat-progress__warn { color: var(--warn); }
.sg-beat-rail { list-style: none; margin: 0; padding: 1px 0 4px; display: flex; flex-direction: row; flex-wrap: nowrap; align-items: center; gap: 0; overflow-x: auto; overflow-y: hidden; scrollbar-width: thin; }
.sg-beat-rail__item { flex: 0 0 auto; min-width: 0; display: inline-flex; align-items: center; }
.sg-beat-rail__item + .sg-beat-rail__item::before { content: ''; width: 1px; height: 12px; margin: 0 2px; background: var(--line-faint); }
.sg-beat-chip { display: inline-flex; align-items: center; gap: 5px; max-width: 200px; padding: 4px 7px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-secondary); font: inherit; font-size: var(--text-xs); cursor: pointer; white-space: nowrap; }
.sg-beat-chip:hover:not(:disabled) { background: var(--surface-well); color: var(--text-primary); }
.sg-beat-chip--active { background: var(--mint-bg); color: var(--accent-600); }
.sg-beat-chip--edited { text-decoration: underline; text-decoration-style: dashed; text-underline-offset: 3px; }
.sg-beat-chip__no { flex: none; color: var(--text-faint); font-size: var(--text-xs); }
.sg-beat-chip__title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sg-beat-chip--add { max-width: none; border-color: transparent; background: transparent; color: var(--accent-600); }
.sg-beat-chip:disabled { color: var(--text-faint); cursor: default; }
.sg-beat-detail-host { min-width: 0; }
.sg-beat-detail { padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface-well); }
.sg-beat-detail[data-source='expansion'] { border-style: dashed; background: var(--mint-bg); }
/* 详情头部：收起固定在标题行右侧；修改 / 删除 / 排序另起一行左对齐。
   单步不渲染排序，多步用完整箭头图标，避免禁用的 ‹ › 在浅底色上像两个逗号。 */
.sg-beat-detail__top { display: flex; align-items: flex-start; flex-wrap: wrap; gap: 2px var(--space-2); }
.sg-beat-detail__no { flex: none; padding-top: 2px; color: var(--text-faint); font-size: var(--text-xs); }
.sg-beat-detail__copy { flex: 1 1 220px; min-width: 0; }
.sg-beat-detail__title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.sg-beat-detail__title-row strong { color: var(--text-primary); font-size: var(--text-sm); }
.sg-beat-detail__tags { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.sg-beat-detail__kind { padding: 1px 7px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface-card); color: var(--text-secondary); font-size: var(--text-xs); white-space: nowrap; }
.sg-beat-detail__summary { margin: 3px 0 0; color: var(--text-secondary); font-size: var(--text-xs); line-height: 1.55; }
.sg-beat-detail__summary--empty { color: var(--text-faint); }
.sg-beat-detail__tools { display: flex; flex: 0 0 100%; align-items: center; justify-content: flex-start; flex-wrap: wrap; gap: 4px; box-sizing: border-box; padding: 2px 0 0 24px; }
.sg-beat-detail__tools > .sg-link { min-height: 26px; padding: 3px 7px; color: var(--text-secondary); }
.sg-beat-detail__tools > .sg-link:not(:disabled):hover { background: var(--surface-card); color: var(--accent-600); }
.sg-beat-detail__reorder { display: inline-flex; align-items: center; gap: 4px; margin-right: 2px; padding-right: 6px; border-right: 1px solid var(--line-faint); }
.sg-beat-detail__icon { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 26px; height: 26px; padding: 5px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-card); color: var(--text-secondary); cursor: pointer; }
.sg-beat-detail__icon svg { width: 14px; height: 14px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.sg-beat-detail__icon:not(:disabled):hover { border-color: var(--accent-400); background: var(--mint-bg); color: var(--accent-600); }
.sg-beat-detail__icon:disabled { color: var(--text-muted); cursor: default; opacity: .45; }
.sg-beat-detail__icon:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.sg-beat-detail__close { margin-left: auto; border-color: transparent; background: transparent; color: var(--text-muted); }
.sg-beat-detail__visual { margin-top: var(--space-2); color: var(--text-secondary); font-size: var(--text-xs); }
.sg-beat-detail__visual summary { width: max-content; color: var(--accent-600); cursor: pointer; list-style-position: inside; }
.sg-beat-detail__visual[open] summary { margin-bottom: 3px; }
.sg-beat-detail__visual > span { display: block; padding-left: var(--space-3); border-left: 2px solid var(--line-faint); line-height: 1.55; }
.sg-beat-detail__inner { display: block; margin-top: var(--space-2); color: var(--text-muted); font-size: var(--text-xs); }
.sg-beat-edit { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: var(--space-2); margin-top: var(--space-2); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface-card); }
.sg-beat-detail-host > .sg-beat-edit:first-child { margin-top: 0; }
.sg-beat-edit__field { display: flex; flex-direction: column; gap: 3px; min-width: 0; font-size: var(--text-xs); color: var(--text-muted); }
.sg-beat-edit__field--kind { flex-direction: row; align-items: center; gap: 6px; }
.sg-beat-edit__field--kind select { width: 110px; }
.sg-beat-edit__actions { grid-column: 1 / -1; }
.sg-help { color: var(--text-faint); }
.sg-input { min-width: 0; font: inherit; font-size: var(--text-sm); padding: 4px 8px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-card); color: var(--text-primary); }
.sg-input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 2px 6px; color: var(--accent-600); cursor: pointer; border-radius: var(--radius-sm); text-align: left; }
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-link:not(:disabled):hover { background: var(--surface-well); }
.sg-beats-panel__primary { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-1); padding-top: var(--space-2); border-top: 1px solid var(--line-faint); }
.sg-beat-rail::-webkit-scrollbar { height: 4px; }
.sg-beat-rail::-webkit-scrollbar-thumb { background: var(--line); border-radius: var(--radius-pill); }
.sg-beat-rail::-webkit-scrollbar-track { background: transparent; }
</style>
