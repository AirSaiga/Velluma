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
}>()
const emit = defineEmits<{
  (e: 'write', beats?: ExpansionBeat[]): void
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
      <strong>提纲</strong>
      <button type="button" class="sg-link" :disabled="busyExpand || busy" @click="requestExpansion">
        {{ busyExpand ? 'AI 正在拆步骤…' : (beats.length || showExpansion ? '让 AI 把这一场重新拆成几步' : '让 AI 把这一场拆成几步') }}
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
    <p v-if="!railItems.length && !showExpansion" class="sg-beats-panel__empty">还没有内部步骤。可以让 AI 把这一场拆成几步，也可以自己加一步；不拆步骤也能直接写正文。</p>

    <!-- 默认唯一的一行步骤导轨；来源切换只替换数据，不渲染第二组列表。 -->
    <ol class="sg-beat-rail" :aria-label="railSource === 'expansion' ? 'AI 临时展开步骤' : '这一场已写入的内部步骤'">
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

    <!-- disabled 时详情留在导轨下；有 selector 时同一份详情 / 编辑表送往固定提纲。 -->
    <Teleport v-if="selectedItem || editingKey === 'new'" :to="detailTarget" :disabled="!detailTarget">
      <section class="sg-beat-detail-host" aria-label="内部步骤详情与编辑">
        <article v-if="selectedItem" class="sg-beat-detail" :data-source="selectedItem.source" :data-beat-id="selectedItem.key">
          <header class="sg-beat-detail__top">
            <span class="sg-beat-detail__no">{{ String(selectedItem.index + 1).padStart(2, '0') }}</span>
            <div class="sg-beat-detail__copy">
              <div class="sg-beat-detail__title-row">
                <strong>{{ selectedItem.beat.title }}</strong>
                <span class="sg-beat-detail__kind">{{ kindLabel(selectedItem.beat) }}</span>
              </div>
              <p :class="{ 'sg-beat-detail__summary--empty': !selectedItem.beat.summary }">
                {{ selectedItem.beat.summary || '没有补充说明。' }}
              </p>
            </div>
            <span class="sg-beat-detail__tools">
              <template v-if="selectedItem.source === 'expansion'">
                <button type="button" class="sg-link" title="修改这一步" :disabled="editingKey === selectedItem.key" @click="startEdit(selectedItem.key, selectedItem.beat)">改</button>
                <button type="button" class="sg-beat-detail__x" title="去掉这一步" @click="removeExpansion(selectedItem.index)">×</button>
              </template>
              <template v-else>
                <button type="button" class="sg-link" :disabled="selectedItem.index === 0 || busy" title="往前移" @click="emit('move-beat', selectedItem.key, -1)">‹</button>
                <button type="button" class="sg-link" :disabled="selectedItem.index === beats.length - 1 || busy" title="往后移" @click="emit('move-beat', selectedItem.key, 1)">›</button>
                <button type="button" class="sg-link" title="修改这一步" :disabled="editingKey === selectedItem.key" @click="startEdit(selectedItem.key, selectedItem.beat)">改</button>
                <button type="button" class="sg-link" title="去掉这一步" :disabled="busy" @click="removeBeat(selectedItem.key)">去掉</button>
              </template>
              <button type="button" class="sg-link sg-beat-detail__close" @click="closeDetail">收起</button>
            </span>
          </header>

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

    <p v-if="writeHint && !canWrite" class="sg-beats-panel__hint">{{ writeHint }}</p>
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
.sg-beats-panel__head strong { font-size: var(--text-sm); }
.sg-beats-panel__head p, .sg-beats-panel__empty, .sg-beats-panel__hint, .muted { margin: 0; font-size: var(--text-xs); color: var(--text-muted); line-height: 1.6; }
.sg-beats-panel__expansion { padding: var(--space-2) var(--space-3); border: 1px dashed var(--mint-line); border-radius: var(--radius-md); background: var(--mint-bg); display: flex; flex-direction: column; gap: var(--space-1); }
.sg-beats-panel__exp-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--space-2); font-size: var(--text-xs); color: var(--mint-ink); }
.sg-beats-panel__major { margin: 0; font-size: var(--text-xs); color: var(--warn); }
.sg-beats-panel__tools { display: flex; gap: var(--space-1); align-items: center; }
.sg-beat-source { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; font-size: var(--text-xs); }
.sg-beat-source__label { margin-right: 2px; color: var(--text-muted); }
.sg-beat-source button { padding: 3px 8px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface-card); color: var(--text-secondary); font: inherit; cursor: pointer; }
.sg-beat-source button[aria-pressed='true'] { border-color: var(--accent-400); background: var(--mint-bg); color: var(--accent-600); }
.sg-beat-rail__caption { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-bottom: -4px; color: var(--text-muted); font-size: var(--text-xs); }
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
.sg-beat-detail__top { display: flex; align-items: flex-start; gap: var(--space-2); }
.sg-beat-detail__no { flex: none; padding-top: 2px; color: var(--text-faint); font-size: var(--text-xs); }
.sg-beat-detail__copy { flex: 1; min-width: 0; }
.sg-beat-detail__title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.sg-beat-detail__title-row strong { color: var(--text-primary); font-size: var(--text-sm); }
.sg-beat-detail__kind { padding: 1px 7px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface-card); color: var(--text-secondary); font-size: var(--text-xs); white-space: nowrap; }
.sg-beat-detail__copy p { margin: 3px 0 0; color: var(--text-secondary); font-size: var(--text-xs); line-height: 1.55; }
.sg-beat-detail__copy p.sg-beat-detail__summary--empty { color: var(--text-faint); }
.sg-beat-detail__tools { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 2px; }
.sg-beat-detail__close { color: var(--text-muted); }
.sg-beat-detail__x { padding: 2px 6px; border: 0; background: none; color: var(--text-muted); font-size: var(--text-lg); line-height: 1; cursor: pointer; }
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
@media (max-width: 560px) {
  .sg-beat-detail__top { flex-wrap: wrap; }
  .sg-beat-detail__copy { flex-basis: calc(100% - 32px); }
  .sg-beat-detail__tools { flex-basis: 100%; justify-content: flex-start; }
}
</style>
