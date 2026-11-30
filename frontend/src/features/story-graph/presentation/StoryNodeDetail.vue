<script setup lang="ts">
/**
 * 当前场聚焦工作区（presentation）：宽屏「总括 / 推进」左栏 + 连续正文右栏；中窄屏保活抽屉。
 *
 * 设计 docs/design/story-canvas-scene-progression.md §3/§4：
 * - 正文明为首屏主区域：默认左右布局，左栏承载总括摘要 + 方向全部字段（原位展开）+
 *   推进步骤 + 低频结构/画面工具；正文仍在右栏独立纸面（约 720–760px）。
 * - 中窄屏左栏回收为「总括与推进」入口 + 一行摘要，点击以保活抽屉打开（v-show），
 *   同一份组件与状态，开合不丢 dirty 表单；Esc 先关上层？号、再关抽屉、最后返回地图，
 *   关闭后焦点回触发按钮。
 * - 写作范围（整场 / 当前步 / 剩余步骤）由 progression 纯函数推导；本组件只上抛
 *   明确事件，不发起请求、不伪造步骤—段落映射。
 * - 全部原有字段、保存与结构操作、AI 展开双来源、正文候选 / 亲笔 / 对账事件不变。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import type { ExpansionBeat, StoryCandidate, StoryEdge, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { useEscStack } from '../../../composables/useEscStack'
import { CONTENT_LABELS, DIRECTION_LABELS, castOf } from '../engine/graph'
import { detailDirty, formToFields, formToVisual, nodeToForm, targetLabel, type DetailForm } from '../engine/detailForm'
import { progressSummary, type ProgressionView, type WritingScope } from '../engine/progression'
import StoryTextPanel from './StoryTextPanel.vue'
import StoryBeatsPanel from './StoryBeatsPanel.vue'

export type DetailTab = 'plot' | 'beats' | 'text'

const props = defineProps<{
  node: StoryNode
  /** 卡片深链的初始关注点，不再是互斥页签 */
  tab: DetailTab
  prevNode: StoryNode | null
  nextNode: StoryNode | null
  incomingEdges: StoryEdge[]
  pathConnected: boolean
  canWrite: boolean
  writeHint?: string
  busy: boolean
  beats: StoryNode[]
  expansion: ExpansionBeat[] | null
  expansionMajorTurn: { found: boolean; description: string } | null
  expansionStale: boolean
  busyExpand: boolean
  showVisual: boolean
  candidate: StoryCandidate | null
  latestCandidate: StoryCandidate | null
  nodeText: import('../../../services/api/domain/storyGraph.api').NodeText | null
  unowned: Array<{ index: number; preview: string; chars: number }>
  handwriteStatus: 'idle' | 'dirty' | 'saving' | 'saved' | 'error' | 'conflict'
  handwriteHtml: string
  handwriteError: string | null
  patchStatus: string
  busyCreating: boolean
  busyApplying: boolean
  busyCancelling: boolean
  textError: string | null
  chapterNeedsRecheck: boolean
  draftDirty: boolean
  progress: { stage: string | null; calls: number } | null
  /** 当前场步骤进度与三种写作范围（纯函数推导，服务端另有校验） */
  progression: ProgressionView | null
  /** 在飞生成的写作范围（等待候选 id 之前） */
  creatingScope?: WritingScope | null
}>()
const emit = defineEmits<{
  (e: 'update:tab', t: DetailTab): void
  (e: 'close'): void
  (e: 'save-fields', fields: Record<string, unknown>): void
  (e: 'confirm-direction'): void
  (e: 'discard-direction'): void
  (e: 'remove-node', action: 'keep' | 'delete'): void
  (e: 'duplicate'): void
  (e: 'split', paragraphIndex: number): void
  (e: 'merge', intoNodeId: string): void
  (e: 'reorder', dir: 'earlier' | 'later'): void
  (e: 'acknowledge'): void
  (e: 'text', action: string, payload?: unknown): void
  (e: 'expand-ai'): void
  (e: 'keep-expansion'): void
  (e: 'dismiss-expansion'): void
  (e: 'write-with-beats', beats: ExpansionBeat[] | undefined): void
  (e: 'write-step'): void
  (e: 'write-remaining'): void
  (e: 'accept-beat'): void
  (e: 'reset-progress'): void
  (e: 'save-beat', id: string, fields: Record<string, unknown>): void
  (e: 'add-beat', fields: Record<string, unknown>): void
  (e: 'remove-beat', id: string): void
  (e: 'move-beat', id: string, dir: -1 | 1): void
  (e: 'update-expansion-beat', index: number, beat: ExpansionBeat): void
  (e: 'remove-expansion-beat', index: number): void
}>()

// ---- 本地表单（显式保存；避免每个键都递增图版本）----
const form = reactive<DetailForm>(nodeToForm(props.node))
const splitIndex = ref(1)
const mergeInto = ref('')
const confirmRemove = ref(false)
const directionOpen = ref(props.tab === 'plot')
const fineOpen = ref(false)
const targetMode = ref<'auto' | 'custom'>(props.node.target_chars ? 'custom' : 'auto')
const visualOpen = ref(props.showVisual)

// ---- 自适应：宽屏常驻左栏 / 中窄屏保活抽屉（同一份 DOM 与状态）----
const wide = ref(true)
const railCollapsed = ref(false)
const drawerOpen = ref(false)
const railEl = ref<HTMLElement | null>(null)
const railTrigger = ref<HTMLElement | null>(null)
const { push: pushEsc, remove: removeEsc } = useEscStack()
let drawerEscId: symbol | null = null
let media: MediaQueryList | null = null
function syncWide() { wide.value = media?.matches ?? true }
function closeDrawer(focus = true) {
  if (!drawerOpen.value) return
  drawerOpen.value = false
  if (focus) void nextTick(() => railTrigger.value?.focus())
}
function toggleRail() {
  if (wide.value) railCollapsed.value = !railCollapsed.value
  else drawerOpen.value = !drawerOpen.value
}
const railVisible = computed(() => (wide.value ? !railCollapsed.value : drawerOpen.value))
// 抽屉打开即入全局 Esc 栈（在「当前场」层之上）：第一次 Esc 只关抽屉并回焦，
// 第二次才让容器关当前场；？号自己 stop/prevent 后不会连带关抽屉。
watch(drawerOpen, (open) => {
  if (open && !wide.value) {
    if (!drawerEscId) drawerEscId = pushEsc(() => closeDrawer(), 'scene-rail-drawer')
  } else if (drawerEscId) {
    removeEsc(drawerEscId)
    drawerEscId = null
  }
})
const stepSummary = computed(() => progressSummary(props.progression))
const railSummary = computed(() => {
  const flow = `${props.node.summary || '还没有写这一场要发生什么'} → ${props.node.change || '不额外指定变化'}`
  const steps = stepSummary.value
  return steps ? `${flow} · ${steps}` : flow
})
/** 点击抽屉外部关闭（不静默重置 dirty 表单）；触发按钮与抽屉内部不算外部。 */
function onDocumentPointerDown(event: PointerEvent) {
  if (wide.value || !drawerOpen.value) return
  const target = event.target instanceof Node ? event.target : null
  if (!target) return
  if (railEl.value?.contains(target) || railTrigger.value?.contains(target)) return
  closeDrawer()
}
onMounted(() => {
  media = window.matchMedia('(min-width: 1094px)')
  syncWide()
  media.addEventListener('change', syncWide)
  document.addEventListener('pointerdown', onDocumentPointerDown)
})
onBeforeUnmount(() => {
  media?.removeEventListener('change', syncWide)
  document.removeEventListener('pointerdown', onDocumentPointerDown)
  if (drawerEscId) { removeEsc(drawerEscId); drawerEscId = null }
})
watch(wide, (isWide) => {
  if (isWide) closeDrawer(false)
})
watch(() => props.node.id, () => { closeDrawer(false) })

function loadForm(n: StoryNode) {
  Object.assign(form, nodeToForm(n))
  targetMode.value = n.target_chars ? 'custom' : 'auto'
}
watch(() => props.node, (n) => {
  loadForm(n)
  directionOpen.value = props.tab === 'plot'
}, { immediate: true })
watch(() => props.tab, (t) => { directionOpen.value = t === 'plot' })
watch(() => props.showVisual, (v) => { if (v) visualOpen.value = true })

const dirtyInfo = computed(() => detailDirty(form, props.node))
const dirty = computed(() => dirtyInfo.value.plot)
const visualDirty = computed(() => dirtyInfo.value.visual)
function savePlot() { emit('save-fields', formToFields(form)) }
function saveVisual() { emit('save-fields', formToVisual(form)) }

const statusLabel = computed(() => CONTENT_LABELS[props.node.content_state] ?? props.node.content_state)
const dirLabel = computed(() => DIRECTION_LABELS[props.node.direction_state] ?? props.node.direction_state)
const isWritten = computed(() => ['accepted', 'draft', 'needs_review'].includes(props.node.content_state))
const isProposed = computed(() => props.node.direction_state === 'proposed')
const isDiscarded = computed(() => ['discarded', 'superseded'].includes(props.node.direction_state))
const preserveCount = computed(() => (props.node.preserve ?? []).length)
const withholdCount = computed(() => (props.node.withhold ?? []).length)
const castText = computed(() => castOf(props.node).join('、') || '未限定')
function textAction(action: string, payload?: unknown) { emit('text', action, payload) }
/** 全局 Esc 栈已消费（例如关闭？号 / 抽屉）时，当前场不得在同一次按键里再次关闭。 */
function onDetailEscape(event: KeyboardEvent) {
  if (event.defaultPrevented) return
  emit('close')
}
/** 中央版只在正文区提供默认生成主行动；临时展开若有改动，仍按当前步骤生成。 */
function writeWithCurrentSteps() {
  emit('write-with-beats', props.expansion && !props.expansionStale ? props.expansion : undefined)
}
</script>

<template>
  <section class="sg-detail" tabindex="-1" aria-label="当前场聚焦工作区" @keydown.esc.stop="onDetailEscape">
    <header class="sg-focus-head">
      <div class="sg-focus-head__title">
        <h2 :title="node.title">{{ node.title || '无题场景' }}</h2>
        <p class="sg-focus-head__status">
          <span>{{ dirLabel }}</span><span>·</span><span>{{ candidate ? 'AI 草稿未收进正文' : statusLabel }}</span>
          <span v-if="node.needs_review_reason" class="sg-focus-head__review">· 需复核</span>
          <span v-if="progression?.hasProgress" class="sg-focus-head__steps">· {{ stepSummary }}</span>
        </p>
      </div>
      <button
        v-if="wide"
        type="button"
        class="sg-focus-tool"
        data-testid="sg-rail-collapse"
        :aria-expanded="!railCollapsed"
        aria-controls="sg-rail"
        @click="toggleRail"
      >{{ railCollapsed ? '打开总括与推进' : '收起总括与推进' }}</button>
      <button type="button" class="sg-focus-close" aria-label="返回故事地图" title="返回故事地图" @click="emit('close')">×</button>
    </header>

    <p v-if="node.needs_review_reason" class="sg-focus-reason" role="status">{{ node.needs_review_reason }}</p>

    <!-- 中窄屏：左栏回收为顶部入口 + 一行摘要（点击开保活抽屉，hover 不是入口） -->
    <div v-if="!wide" class="sg-rail-entry">
      <button
        ref="railTrigger"
        type="button"
        class="sg-rail-entry__trigger"
        data-testid="sg-rail-toggle"
        :aria-expanded="drawerOpen"
        aria-controls="sg-rail"
        @click="toggleRail"
      >总括与推进<span aria-hidden="true">{{ drawerOpen ? '收起' : '展开' }}</span></button>
      <p class="sg-rail-entry__summary" :title="railSummary">{{ railSummary }}</p>
    </div>

    <div class="sg-focus-body">
      <div v-if="!wide && drawerOpen" class="sg-rail-backdrop" aria-hidden="true" @click="closeDrawer()"></div>
      <aside
        v-show="railVisible"
        id="sg-rail"
        ref="railEl"
        class="sg-rail"
        :class="{ 'sg-rail--drawer': !wide }"
        aria-label="总括与推进"
      >
        <!-- 总括：默认只显示发生什么 → 造成什么变化 与关键设置；完整表单原位展开 -->
        <section class="sg-rail__section" aria-label="总括">
          <div class="sg-rail__head">
            <h3>总括</h3>
            <button
              type="button"
              class="sg-link"
              data-testid="sg-direction-toggle"
              :aria-expanded="directionOpen"
              aria-controls="sg-direction-editor"
              @click="directionOpen = !directionOpen"
            >{{ directionOpen ? '收起修改' : '修改总括' }}</button>
          </div>
          <div class="sg-direction-summary">
            <div class="sg-direction-summary__flow">
              <section class="sg-direction-summary__item">
                <span class="sg-direction-summary__label">发生什么</span>
                <p class="sg-direction-summary__text">{{ node.summary || '还没有写这一场要发生什么' }}</p>
              </section>
              <section class="sg-direction-summary__item sg-direction-summary__item--change">
                <span class="sg-direction-summary__label">造成什么变化</span>
                <p class="sg-direction-summary__text">{{ node.change || '不额外指定变化，由 AI 按事件决定' }}</p>
              </section>
            </div>
          </div>
          <ul class="sg-rail__facts">
            <li><span>目标</span><p>{{ node.goal || '未设置' }}</p></li>
            <li><span>人物</span><p>{{ castText }}</p></li>
            <li><span>约束</span><p>保留点 {{ preserveCount }} 条 · 暂不写出 {{ withholdCount }} 条</p></li>
            <li><span>篇幅</span><p>{{ targetLabel(node.target_chars ?? 0) }}</p></li>
          </ul>

          <div v-if="isProposed" class="sg-focus-callout">
            <p>这是<strong>建议</strong>，还不是正式故事：确认方向后 AI 才会写，未选分支不会进正文。</p>
            <div class="sg-focus-tools">
              <button type="button" class="btn-primary btn-primary-instrument" :disabled="busy" @click="emit('confirm-direction')">确认这个方向</button>
              <button type="button" class="sg-link sg-link--danger" :disabled="busy" @click="emit('discard-direction')">不要这个方向</button>
            </div>
          </div>
          <p v-else-if="isDiscarded" class="sg-focus-callout muted">这个方向已被放弃或替换（默认折叠，不影响正文）。</p>
          <div v-else-if="!pathConnected && node.direction_state === 'approved'" class="sg-focus-callout">
            <p>这一场已确认，但还没有接在前一场之后——接上路径后才能写正文。</p>
            <button type="button" class="btn-primary btn-primary-instrument" :disabled="busy" @click="emit('confirm-direction')">接到路径上</button>
          </div>

          <!-- 方向编辑在左栏原位展开；保存与字段口径不变 -->
          <section v-if="directionOpen" id="sg-direction-editor" class="sg-direction-editor" aria-label="编辑当前场方向">
            <label class="sg-focus-field">标题
              <input v-model="form.title" class="sg-input" maxlength="120" :disabled="isDiscarded" />
              <span class="sg-help">留空：自动取「发生什么」的第一句作标题</span>
            </label>
            <label class="sg-focus-field">发生什么
              <textarea v-model="form.summary" class="sg-input" rows="2" maxlength="600" :disabled="isDiscarded" />
              <span class="sg-help">留空：AI 只按标题、前后文与念头来写这一场</span>
            </label>
            <label class="sg-focus-field">造成什么变化
              <textarea v-model="form.change" class="sg-input" rows="2" maxlength="600" placeholder="例：发现密信，但没有声张 → 决定单独核对旧友的身份" :disabled="isDiscarded" />
              <span class="sg-help">留空：不指定这一场要改变什么，由 AI 按事件决定</span>
            </label>

            <div class="sg-fine">
              <button type="button" class="sg-fine__toggle" :aria-expanded="fineOpen" aria-controls="sg-fine-body" @click="fineOpen = !fineOpen">
                <Icon name="settings" :size="14" />
                <span><strong>精细控制</strong><small>出场人物、保留点、暂不写出等——都可以留空</small></span>
                <Icon :name="fineOpen ? 'chevron-up' : 'chevron-down'" :size="14" class="sg-fine__chevron" />
              </button>
              <div v-show="fineOpen" id="sg-fine-body" class="sg-fine__body">
                <label class="sg-focus-field">出场人物（每行一个，可写「姓名：在做什么」）
                  <textarea v-model="form.participants" class="sg-input" rows="2" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不限定出场人物，由 AI 按方向与前文决定；正文里新出现的重要人物会在写后核对里提示</span>
                </label>
                <label class="sg-focus-field">保留点（写正文时绝不能丢的事实、反应或意象；每行一条）
                  <textarea v-model="form.preserve" class="sg-input" rows="2" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不额外增加限制，已确认的方向仍然有效</span>
                </label>
                <label class="sg-focus-field">暂不写出（本场不能提前泄露或发生；每行一条）
                  <textarea v-model="form.withhold" class="sg-input" rows="2" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不额外设禁区；作者真相里的秘密与后面已确认的场景边界仍然有效</span>
                </label>
                <label class="sg-focus-field">入场状态（这一场开始时人物处境）
                  <textarea v-model="form.entry_state" class="sg-input" rows="2" maxlength="400" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不特别说明，AI 按前面几场的结果推导入场状态</span>
                </label>
                <label class="sg-focus-field">当下目标（这一场谁想要什么）
                  <textarea v-model="form.goal" class="sg-input" rows="2" maxlength="400" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不指定目标，AI 按事件与变化自行把握这一场要达成什么</span>
                </label>
                <label class="sg-focus-field">为什么此时发生
                  <textarea v-model="form.reason" class="sg-input" rows="2" maxlength="400" :disabled="isDiscarded" />
                  <span class="sg-help">留空：不解释原因，AI 只按前面已发生的事推进</span>
                </label>
                <div class="sg-focus-field">篇幅
                  <div class="sg-segment" role="radiogroup" aria-label="篇幅">
                    <button type="button" role="radio" :aria-checked="targetMode === 'auto'" :class="{ active: targetMode === 'auto' }" @click="targetMode = 'auto'; form.target_chars = 0">自动</button>
                    <button type="button" role="radio" :aria-checked="targetMode === 'custom'" :class="{ active: targetMode === 'custom' }" @click="targetMode = 'custom'; form.target_chars = form.target_chars || 900">指定</button>
                  </div>
                  <input v-if="targetMode === 'custom'" v-model.number="form.target_chars" class="sg-input sg-input--n" type="number" min="100" max="6000" step="50" aria-label="指定篇幅（字）" />
                  <span class="sg-help" data-testid="sg-target-help">{{ targetMode === 'auto' ? targetLabel(0) : targetLabel(form.target_chars) }}</span>
                </div>
              </div>
            </div>

            <p v-if="isWritten && dirty" class="sg-focus-warn">这一场已有正文：改动方向会让它和后面的场进入「需复核」，原文不会自动改。</p>
            <div class="sg-focus-tools">
              <button type="button" class="btn-primary btn-primary-instrument" :disabled="busy || !dirty || isDiscarded" data-testid="sg-save-plot" @click="savePlot">保存方向</button>
              <button v-if="dirty" type="button" class="sg-link" @click="loadForm(node)">撤销修改</button>
            </div>

            <div class="sg-focus-path">
              <h4>路径</h4>
              <p class="muted">
                <template v-if="prevNode">接在「{{ prevNode.title }}」之后</template>
                <template v-else>路径起点</template>
                <template v-if="nextNode">，下一场「{{ nextNode.title }}」</template>
                <template v-else-if="isWritten">，后面还没有确认的场</template>
              </p>
              <p v-if="incomingEdges.some((e) => e.direction_state === 'proposed')" class="muted">有一条候选连线指向这一场（尚未接进正式路径）。</p>
            </div>

            <details class="sg-focus-structure">
              <summary>结构与正文操作</summary>
              <div v-if="pathConnected && node.direction_state === 'approved'" class="sg-focus-tools sg-focus-tools--reorder">
                <button type="button" class="sg-link" :disabled="busy || !prevNode" title="正文随图序一起移动（先建快照）；后面的场会标需复核" @click="emit('reorder', 'earlier')">移到前一场之前</button>
                <button type="button" class="sg-link" :disabled="busy || !nextNode" title="正文随图序一起移动（先建快照）；后面的场会标需复核" @click="emit('reorder', 'later')">移到后一场之后</button>
              </div>
              <div class="sg-focus-tools">
                <template v-if="isWritten">
                  <button type="button" class="sg-link" :disabled="busy" @click="emit('duplicate')">复制场景</button>
                  <label class="sg-focus-inline">从第
                    <input v-model.number="splitIndex" type="number" min="1" class="sg-input sg-input--n" :disabled="busy" />段拆分
                    <button type="button" class="sg-link" :disabled="busy" @click="emit('split', splitIndex)">拆分</button>
                  </label>
                  <label class="sg-focus-inline">并入
                    <select v-model="mergeInto" class="sg-input" :disabled="busy || !prevNode">
                      <option value="">前一场</option>
                      <option value="prev">{{ prevNode?.title ?? '前一场' }}</option>
                    </select>
                    <button type="button" class="sg-link" :disabled="busy || !prevNode" @click="emit('merge', prevNode?.id ?? '')">合并</button>
                  </label>
                  <button v-if="node.content_state === 'needs_review' && !node.needs_review_reason?.startsWith('正文归属')" type="button" class="sg-link" :disabled="busy" @click="emit('acknowledge')">{{ progression?.hasProgress && !progression.allDone ? '按新方向继续' : '无需修改（已知并继续）' }}</button>
                </template>
              </div>
              <div v-if="!confirmRemove" class="sg-focus-tools">
                <button type="button" class="sg-link sg-link--danger" :disabled="busy || isDiscarded" @click="confirmRemove = true">删除这一场…</button>
              </div>
              <div v-else class="sg-focus-callout sg-focus-callout--warn" role="alert">
                <template v-if="isWritten">
                  <p>这一场已有正文。删除图节点与删除正文是两个独立决定：</p>
                  <div class="sg-focus-tools">
                    <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('remove-node', 'keep')">只移除节点，文字留作普通正文</button>
                    <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('remove-node', 'delete')">连正文一起删除（先建快照）</button>
                    <button type="button" class="sg-link" @click="confirmRemove = false">取消</button>
                  </div>
                </template>
                <template v-else>
                  <p>删除这个{{ isProposed ? '建议' : '场景' }}？（没有正文，不影响其他场）</p>
                  <div class="sg-focus-tools">
                    <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('remove-node', 'keep')">删除</button>
                    <button type="button" class="sg-link" @click="confirmRemove = false">取消</button>
                  </div>
                </template>
              </div>
            </details>
          </section>
        </section>

        <!-- 推进：纵向步骤列表 + 三种写作范围的真实可用性；已确认前缀不可普通编辑 -->
        <section class="sg-rail__section" aria-label="推进">
          <StoryBeatsPanel
            :key="node.id"
            :scene="node"
            :beats="beats"
            :expansion="expansionStale ? null : expansion"
            :expansion-major-turn="expansionStale ? null : expansionMajorTurn"
            :expansion-stale="expansionStale"
            :busy-expand="busyExpand"
            :busy="busy"
            :can-write="canWrite"
            :write-hint="writeHint"
            :show-primary="false"
            :progression="progression"
            @write="(b) => emit('write-with-beats', b)"
            @write-step="emit('write-step')"
            @accept-beat="emit('accept-beat')"
            @reset-progress="emit('reset-progress')"
            @expand-ai="emit('expand-ai')"
            @keep-expansion="emit('keep-expansion')"
            @dismiss-expansion="emit('dismiss-expansion')"
            @save-beat="(id, f) => emit('save-beat', id, f)"
            @add-beat="(f) => emit('add-beat', f)"
            @remove-beat="(id) => emit('remove-beat', id)"
            @move-beat="(id, d) => emit('move-beat', id, d)"
            @update-expansion-beat="(i, b) => emit('update-expansion-beat', i, b)"
            @remove-expansion-beat="(i) => emit('remove-expansion-beat', i)"
          />
        </section>

        <!-- 画面参考：低频，按需展开 -->
        <details class="sg-visual" :open="visualOpen" @toggle="visualOpen = ($event.target as HTMLDetailsElement).open">
          <summary>画面参考（分镜用，可留空）</summary>
          <div class="sg-visual__body">
            <p class="muted">留空不影响正文，只用于分镜；系统也不会编造镜头。</p>
            <label class="sg-focus-field">地点与画面主体
              <input v-model="form.location" class="sg-input" maxlength="80" :disabled="isDiscarded" />
              <span class="sg-help">留空：分镜参考里不标地点</span>
            </label>
            <label class="sg-focus-field">可见动作或反应
              <textarea v-model="form.visible_action" class="sg-input" rows="2" maxlength="300" placeholder="例：林尘把伞悄悄偏向旧友，自己半边肩膀淋在雨里" :disabled="isDiscarded" />
              <span class="sg-help">留空：分镜参考里这一场没有画面提示</span>
            </label>
            <label class="sg-focus-field">画面重点
              <input v-model="form.focus" class="sg-input" maxlength="120" placeholder="例：手指停在旧友惯用的记号上" :disabled="isDiscarded" />
              <span class="sg-help">留空：不标注重点</span>
            </label>
            <label class="sg-focus-field">情绪或关系变化
              <input v-model="form.emotion" class="sg-input" maxlength="80" :disabled="isDiscarded" />
              <span class="sg-help">留空：不标注情绪；出场人物按「方向」里的名单（{{ castText }}）</span>
            </label>
            <div class="sg-focus-tools">
              <button type="button" class="btn-secondary btn-ghost" :disabled="busy || !visualDirty || isDiscarded" @click="saveVisual">保存画面</button>
            </div>
          </div>
        </details>
      </aside>

      <main class="sg-focus-manuscript" aria-label="当前场正文">
        <StoryTextPanel
          :node="node"
          :candidate="candidate"
          :latest-candidate="latestCandidate"
          :node-text="nodeText"
          :unowned="unowned"
          :handwrite-status="handwriteStatus"
          :handwrite-html="handwriteHtml"
          :handwrite-error="handwriteError"
          :patch-status="patchStatus"
          :busy-creating="busyCreating"
          :busy-applying="busyApplying"
          :busy-cancelling="busyCancelling"
          :error="textError"
          :can-write="canWrite"
          :write-hint="writeHint"
          :chapter-needs-recheck="chapterNeedsRecheck"
          :progress="progress"
          :progression="progression"
          :creating-scope="creatingScope"
          @write="writeWithCurrentSteps"
          @write-step="emit('write-step')"
          @write-remaining="emit('write-remaining')"
          @revise="(m, i) => textAction('revise', { mode: m, instruction: i })"
          @apply="textAction('apply')"
          @cancel="textAction('cancel')"
          @discard="textAction('discard')"
          @edit-candidate="(h) => textAction('edit-candidate', h)"
          @edit-text="(h) => textAction('edit-text', h)"
          @retry-save="textAction('retry-save')"
          @retry-with-mine="textAction('retry-with-mine')"
          @revert-change="(l) => textAction('revert-change', l)"
          @accept-node="textAction('accept-node')"
          @ownership="(a, i) => textAction('ownership', { action: a, blockIndex: i })"
          @open-paper="textAction('open-paper')"
          @run-check="textAction('run-check')"
          @discard-candidate="(id) => textAction('discard-candidate', id)"
        />
      </main>
    </div>
  </section>
</template>

<style scoped>
/* 宽屏左右布局：正文优先、左栏独立滚动；中窄屏左栏变保活抽屉（同一 DOM）。 */
.sg-detail {
  position: relative;
  flex: 1;
  min-height: 0;
  width: min(1440px, calc(100% - 40px));
  margin: 20px auto;
  display: flex;
  flex-direction: column;
  color: var(--text-primary);
  background: var(--surface-panel);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  box-shadow: var(--elev-2-shadow);
  overflow: hidden;
}
.sg-focus-head {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5) var(--space-2);
  background: var(--surface-card);
}
.sg-focus-head__title { flex: 1; min-width: 0; }
.sg-focus-head__title h2 { margin: 0; font-size: var(--text-lg); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sg-focus-head__status { margin: 3px 0 0; display: flex; align-items: center; flex-wrap: wrap; gap: 4px; color: var(--text-muted); font-size: var(--text-xs); }
.sg-focus-head__review { color: var(--warn); }
.sg-focus-head__steps { color: var(--accent-600); }
.sg-focus-tool {
  flex: none;
  padding: 5px 10px;
  font: inherit;
  font-size: var(--text-xs);
  color: var(--text-secondary);
  background: var(--surface-card);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.sg-focus-tool[aria-expanded="false"] { color: var(--accent-600); border-color: var(--mint-line); background: var(--mint-bg); }
.sg-focus-close { flex: none; border: 0; background: none; color: var(--text-muted); font-size: var(--text-xl); cursor: pointer; padding: 0 4px; }
.sg-focus-reason { flex: none; margin: 0; padding: var(--space-2) var(--space-5); color: var(--warn); background: var(--warn-bg); font-size: var(--text-sm); }
.sg-focus-body { flex: 1; min-height: 120px; display: flex; min-width: 0; position: relative; }
.sg-rail {
  flex: 0 0 340px;
  width: 340px;
  min-height: 0;
  max-height: 100%;
  overflow-y: auto;
  padding: var(--space-4);
  background: var(--surface-well);
  border-right: 1px solid var(--line-faint);
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.sg-rail--drawer {
  position: absolute;
  z-index: 20;
  top: 0;
  left: 0;
  bottom: 0;
  width: min(360px, 88vw);
  max-height: none;
  background: var(--surface-panel);
  border-right: 1px solid var(--line);
  box-shadow: var(--elev-3-shadow);
  padding: var(--space-3);
}
.sg-rail-backdrop { position: absolute; inset: 0; z-index: 15; background: rgba(8, 15, 28, .22); }
.sg-rail-entry {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-card);
  min-width: 0;
}
.sg-rail-entry__trigger {
  flex: none;
  padding: 4px 10px;
  font: inherit;
  font-size: var(--text-xs);
  color: var(--accent-600);
  background: var(--mint-bg);
  border: 1px solid var(--mint-line);
  border-radius: var(--radius-pill);
  cursor: pointer;
}
.sg-rail-entry__trigger span { margin-left: 6px; color: var(--text-muted); }
.sg-rail-entry__summary { flex: 1; min-width: 0; margin: 0; color: var(--text-muted); font-size: var(--text-xs); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sg-rail__section {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  padding: 14px;
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
}
.sg-rail__section + .sg-rail__section { margin-top: 0; }
.sg-rail__head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.sg-rail__head h3 { margin: 0; font-size: var(--text-md); font-weight: 600; letter-spacing: .01em; }
.sg-rail__facts { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.sg-rail__facts li { display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: 8px; padding: 7px 0; border-top: 1px solid var(--line-faint); }
.sg-rail__facts li:last-child { padding-bottom: 0; }
.sg-rail__facts li > span { padding-top: 1px; color: var(--text-faint); font-size: 11px; line-height: 1.65; }
.sg-rail__facts li > p { margin: 0; color: var(--text-secondary); font-size: var(--text-xs); line-height: 1.65; }
.sg-direction-summary { padding: 12px; border-radius: var(--radius-sm); background: var(--surface-well); }
.sg-direction-summary__flow { display: flex; flex-direction: column; }
.sg-direction-summary__item { min-width: 0; }
.sg-direction-summary__item--change { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--line-faint); }
.sg-direction-summary__label { display: block; margin-bottom: 5px; color: var(--text-faint); font-size: 11px; font-weight: 500; line-height: 1.4; }
.sg-direction-summary__text { margin: 0; color: var(--text-primary); font-size: var(--text-sm); line-height: 1.8; overflow-wrap: anywhere; }
.sg-direction-editor { margin-top: 2px; padding-top: 12px; display: flex; flex-direction: column; gap: 10px; border-top: 1px solid var(--line-faint); }
.sg-focus-manuscript { flex: 1; min-width: 0; overflow-y: auto; padding: clamp(var(--space-4), 3vw, var(--space-8)) clamp(var(--space-4), 4vw, var(--space-10)) var(--space-6); background: var(--surface-well); }
.sg-focus-manuscript > :deep(.sg-text) { width: min(760px, 100%); margin: 0 auto; }
.sg-focus-manuscript :deep(.sg-text__block) {
  padding: clamp(var(--space-5), 3vw, var(--space-8));
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: 0 5px 18px rgba(3, 10, 22, .045);
}
.sg-focus-manuscript :deep(.sg-text__block--warn) { background: var(--warn-bg); border-color: var(--warn); }
.sg-focus-manuscript :deep(.sg-text__tools) { position: sticky; bottom: -1px; z-index: 3; margin: 0; padding: var(--space-3) 0 var(--space-2); background: var(--surface-card); }
.sg-direction-editor__grid { display: grid; grid-template-columns: 1fr; gap: var(--space-2); }
.sg-focus-field { display: flex; flex-direction: column; gap: 3px; color: var(--text-muted); font-size: var(--text-xs); }
.sg-help { color: var(--text-faint); font-size: 11px; line-height: 1.5; }
.sg-input { min-width: 0; font: inherit; font-size: var(--text-sm); padding: 6px 9px; color: var(--text-primary); background: var(--surface-card); border: 1px solid var(--line); border-radius: var(--radius-sm); resize: vertical; }
.sg-input:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 1px; }
.sg-input--n { width: 84px; }
.sg-fine { border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--surface-card); }
.sg-fine__toggle { display: flex; align-items: center; gap: 8px; width: 100%; padding: 8px 10px; border: 0; background: transparent; color: var(--text-secondary); font: inherit; text-align: left; cursor: pointer; }
.sg-fine__toggle > span { display: flex; flex-direction: column; min-width: 0; }
.sg-fine__toggle strong { color: var(--text-primary); font-size: var(--text-sm); }
.sg-fine__toggle small { color: var(--text-muted); font-size: var(--text-xs); }
.sg-fine__chevron { margin-left: auto; }
.sg-fine__body { display: grid; grid-template-columns: 1fr; gap: var(--space-3); padding: 4px 10px 10px; }
.sg-segment { display: inline-flex; width: max-content; padding: 2px; background: var(--surface-well); border-radius: var(--radius-pill); }
.sg-segment button { padding: 2px 10px; border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--text-secondary); font: inherit; font-size: var(--text-xs); cursor: pointer; }
.sg-segment button.active { color: var(--text-primary); background: var(--surface-card); }
.sg-focus-tools { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1); }
.sg-focus-tools--reorder { padding-bottom: 4px; border-bottom: 1px dashed var(--line-faint); }
.sg-focus-inline { display: inline-flex; align-items: center; gap: 4px; color: var(--text-muted); font-size: var(--text-xs); }
.sg-focus-callout { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-1); padding: var(--space-2) var(--space-3); border: 1px dashed var(--mint-line); border-radius: var(--radius-md); background: var(--mint-bg); }
.sg-focus-callout p { margin: 0; font-size: var(--text-sm); }
.sg-focus-callout--warn { border-color: var(--warn); background: var(--warn-bg); }
.sg-focus-warn { margin: 0; color: var(--warn); font-size: var(--text-sm); }
.sg-focus-path { padding-top: var(--space-2); border-top: 1px solid var(--line-faint); }
.sg-focus-path h4 { margin: 0; font-size: var(--text-sm); }
.sg-focus-path p { margin: 2px 0; font-size: var(--text-xs); }
.sg-focus-structure { border-top: 1px solid var(--line-faint); padding-top: var(--space-2); }
.sg-focus-structure summary { color: var(--text-muted); font-size: var(--text-sm); cursor: pointer; }
.sg-focus-structure[open] summary { margin-bottom: var(--space-2); }
.sg-visual { padding: 0 14px; background: var(--surface-card); border: 1px solid var(--line-faint); border-radius: var(--radius-md); }
.sg-visual summary { padding: 14px 0; color: var(--text-secondary); font-size: var(--text-sm); font-weight: 500; cursor: pointer; }
.sg-visual__body { display: grid; grid-template-columns: 1fr; gap: var(--space-3); padding: 14px 0; border-top: 1px solid var(--line-faint); }
.sg-link { padding: 3px 7px; border: 0; border-radius: var(--radius-sm); background: none; color: var(--accent-600); font: inherit; font-size: var(--text-xs); cursor: pointer; }
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-link--danger { color: var(--warn); }
.muted { color: var(--text-muted); }
@media (max-width: 1093px) {
  .sg-detail { width: calc(100% - 20px); margin: 10px auto; }
  .sg-focus-tool { display: none; }
  .sg-focus-manuscript { padding: var(--space-3) var(--space-4) var(--space-5); }
}
@media (max-width: 620px) {
  .sg-focus-head { padding: var(--space-3); }
  .sg-focus-head__title h2 { font-size: var(--text-base); }
  .sg-rail--drawer { width: 88vw; }
}
</style>
