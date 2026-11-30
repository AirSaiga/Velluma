<script setup lang="ts">
/**
 * 正文层（presentation）：AI 候选、作者正文、变化对账与局部修订。
 *
 * 候选正文优先进入首屏；写后核对默认收成一行摘要，展开后仍可逐条看证据、忽略或
 * 「改回原方向」。候选草稿可直接编辑（刷新后恢复，收下前不进正式正文）；作者手写
 * 走同一个事实源（服务端 CAS）。AI 原始版本只作历史候选。
 * 对账只是带证据提示（标「AI」），失败显示「未检查」，降级警告不折叠，不伪报无偏离。
 */
import { computed, nextTick, ref, watch } from 'vue'
import type { NodeText, ReconcileChange, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { reconcileSummary } from '../engine/graph'
import {
  applyLabel, candidateTitle, reviseLabel, scopeOfCandidate, scopeStageLabel, type ProgressionView, type WritingScope,
} from '../engine/progression'
import { charCount } from '../engine/sceneBlocks'
import SceneBlockEditor from './SceneBlockEditor.vue'
import { describeCandidateError } from '../engine/graph'
import { buildAnnotatedParagraphs, type AnnotationItem } from '../engine/annotations'
import HelpHint from '../../../components/HelpHint.vue'

const props = defineProps<{
  node: StoryNode
  candidate: StoryCandidate | null
  latestCandidate: StoryCandidate | null
  nodeText: NodeText | null
  unowned: Array<{ index: number; preview: string; chars: number }>
  handwriteStatus: 'idle' | 'dirty' | 'saving' | 'saved' | 'error' | 'conflict'
  handwriteHtml: string
  handwriteError: string | null
  patchStatus: string
  busyCreating: boolean
  busyApplying: boolean
  busyCancelling: boolean
  error: string | null
  canWrite: boolean
  writeHint?: string
  chapterNeedsRecheck: boolean
  /** 生成进度（写正文 / 压缩 / 核对 + 已完成的模型调用数）；同步请求返回前只有它 */
  progress?: { stage: string | null; calls: number } | null
  /** 步骤进度视图：范围化文案、剩余步骤主行动与「认可这一场」时机（纯函数推导） */
  progression?: ProgressionView | null
  /** 在飞生成的写作范围（等待候选 id 之前） */
  creatingScope?: WritingScope | null
}>()
const emit = defineEmits<{
  (e: 'write'): void
  (e: 'write-step'): void
  (e: 'write-remaining'): void
  (e: 'revise', mode: 'tighten' | 'expand' | 'rewrite', instruction: string): void
  (e: 'apply'): void
  (e: 'cancel'): void
  (e: 'discard'): void
  (e: 'edit-candidate', html: string): void
  (e: 'edit-text', html: string): void
  (e: 'retry-save'): void
  (e: 'retry-with-mine'): void
  (e: 'revert-change', label: string): void
  (e: 'accept-node'): void
  (e: 'ownership', action: 'keep_direction' | 'rebind', blockIndex?: number): void
  (e: 'open-paper'): void
  (e: 'run-check'): void
  (e: 'discard-candidate', id: string): void
}>()

const instruction = ref('')
const showInstruction = ref(false)
const decision = ref<Record<string, 'keep' | 'ignore'>>({})
/** 写后核对默认只露摘要条：先看正文，需要裁决时再展开 AI 提示。 */
const recOpen = ref(false)
const candidateEditor = ref<InstanceType<typeof SceneBlockEditor> | null>(null)
/** 打开批注时取实时编辑器快照；显式空稿也是有效快照。 */
const annotationHtml = ref('')

const generating = computed(() => props.candidate?.status === 'generating' || props.busyCreating)
/** 本次范围：在飞时取创建范围，已有候选取快照范围；旧候选按整场解释 */
const effectiveScope = computed<WritingScope>(() =>
  props.creatingScope
  ?? ((props.candidate?.structure_snapshot as { writing_scope?: WritingScope } | null | undefined)?.writing_scope)
  ?? 'scene',
)
const approvedSteps = computed(() => props.progression?.approved ?? [])
const candidateName = computed(() => candidateTitle(props.candidate, approvedSteps.value))
const applyText = computed(() => applyLabel(props.candidate))
const rewriteText = computed(() => reviseLabel(props.candidate, 'rewrite'))
const tightenText = computed(() => reviseLabel(props.candidate, 'tighten'))
const expandText = computed(() => reviseLabel(props.candidate, 'expand'))
/** 生成阶段的作者语言（22 文档 P2-9 + 逐步范围）：不用一条「正在写」盖住压缩与核对 */
const stageLabel = computed(() => scopeStageLabel(effectiveScope.value, props.progress?.stage ?? null))
const progressNote = computed(() => {
  if (effectiveScope.value === 'beat') return '只写当前这一步，写完即停'
  if (effectiveScope.value === 'remaining') return '只写剩下的步骤，写完即停'
  return '只写当前这一场，写完即停'
})
const partialProgress = computed(() => !!props.progression?.hasProgress && !props.progression?.allDone)
/** 空场已有正式步骤时，默认只写当前步；整场生成保留为明确的次级选择。 */
const hasPlannedSteps = computed(() => (props.progression?.total ?? 0) > 0)
const allStepsDone = computed(() => !!props.progression?.allDone)
const pending = computed(() => props.candidate?.status === 'pending')
const effectiveHtml = computed(() => props.candidate?.author_edited_html ?? props.candidate?.candidate_html ?? '')
const rec = computed(() => reconcileSummary(props.candidate))
const changes = computed<ReconcileChange[]>(() => props.candidate?.reconcile?.changes ?? [])
const allHints = computed(() => [...(props.candidate?.reconcile?.hints ?? []), ...(props.candidate?.reconcile?.quality ?? [])])
type QualityHint = (typeof allHints.value)[number]
const changeKey = (c: ReconcileChange) => `${props.candidate?.id ?? 'candidate'}:change:${changes.value.indexOf(c)}`
const hintKey = (h: QualityHint) => `${props.candidate?.id ?? 'candidate'}:hint:${allHints.value.indexOf(h)}`
const hints = computed(() => allHints.value.filter((h) => decision.value[hintKey(h)] !== 'ignore'))
const visibleChanges = computed(() => changes.value.filter((c) => decision.value[changeKey(c)] !== 'ignore'))
const annotationItems = computed<AnnotationItem[]>(() => [
  ...visibleChanges.value.map((c) => ({ id: changeKey(c), kindLabel: c.kind_label, label: c.label, detail: c.detail, evidence: c.evidence, change: c })),
  ...hints.value.map((h) => ({ id: hintKey(h), kindLabel: h.label, label: h.detail || h.label, evidence: h.evidence })),
])
const annotated = computed(() => buildAnnotatedParagraphs(annotationHtml.value, annotationItems.value))
const recIssueCount = computed(() => visibleChanges.value.length + hints.value.length)
const recTag = computed(() => {
  if (rec.value.degraded) return '未完成'
  if (rec.value.status !== 'checked') return '核对中'
  return recIssueCount.value ? `${recIssueCount.value} 条` : '已核对'
})
const hasText = computed(() => (props.nodeText?.chars ?? 0) > 0)
/** 归属失效只看节点身上的「正文归属」需复核原因（随图载荷实时刷新）；
 *  nodeText.status 是打开页签那一刻的快照，不能据此判定 */
const ownershipLost = computed(
  () => props.node.content_state === 'needs_review' && !!props.node.needs_review_reason?.startsWith('正文归属'),
)
const failed = computed(() => !!props.latestCandidate && ['failed', 'interrupted', 'cancelled'].includes(props.latestCandidate.status) && !props.candidate)
const failedTitle = computed(() => ({ failed: '这一次没有写出来', interrupted: '上次的生成被中断', cancelled: '这次生成已取消' }[props.latestCandidate?.status ?? 'failed'] || '这一次没有写出来'))
const failedBody = computed(() => props.latestCandidate?.status === 'cancelled' ? '你取消了这次生成；晚到的结果不会上屏。正文和这一场的方向都没动。' : describeCandidateError(props.latestCandidate?.error, 'creative'))

const saveLabel = computed(() => {
  switch (props.handwriteStatus) {
    case 'dirty': return '有未保存的改动…'
    case 'saving': return '正在保存…'
    case 'saved': return '已保存'
    case 'error': return '保存失败：这一段还在本页'
    case 'conflict': return '正文在别处改过：你的文字还在本页'
    default: return ''
  }
})

function submitRevise(mode: 'tighten' | 'expand' | 'rewrite') {
  emit('revise', mode, instruction.value.trim())
  instruction.value = ''
  showInstruction.value = false
}
/** 失败 / 中断 / 取消后的重试沿用原写作范围，不能把单步失败改成整场生成。 */
function retryFailed() {
  const scope = scopeOfCandidate(props.latestCandidate)
  if (scope === 'beat') emit('write-step')
  else if (scope === 'remaining') emit('write-remaining')
  else emit('write')
}
function decide(c: ReconcileChange, d: 'keep' | 'ignore') {
  // 作者裁决只记在本页（保留 = 不动；忽略 = 收起提示）；改回原方向是明确的重写动作
  decision.value = { ...decision.value, [changeKey(c)]: d }
}
function ignoreQualityHint(h: QualityHint) {
  decision.value = { ...decision.value, [hintKey(h)]: 'ignore' }
}
function openAnnotations() {
  annotationHtml.value = candidateEditor.value?.getHTML() ?? effectiveHtml.value
  recOpen.value = true
}
async function closeAnnotations() {
  recOpen.value = false
  await nextTick()
  candidateEditor.value?.focusCurrent()
}
function toggleAnnotations() {
  if (recOpen.value) void closeAnnotations()
  else openAnnotations()
}
watch(
  () => [props.node.id, props.candidate?.id] as const,
  () => {
    instruction.value = ''
    decision.value = {}
    recOpen.value = false
  },
)
</script>

<template>
  <div class="sg-text">
    <!-- 归属失效：不猜范围，作者处理 -->
    <section v-if="ownershipLost" class="sg-text__block sg-text__block--warn" role="alert">
      <h4>正文归属需要重新指定</h4>
      <p>{{ node.needs_review_reason || '这一场在正文里的场景块找不到了。' }}</p>
      <ul v-if="unowned.length" class="sg-text__unowned">
        <li v-for="b in unowned" :key="b.index">
          <span>第 {{ b.index + 1 }} 段亲笔：「{{ b.preview }}」{{ b.chars }} 字</span>
          <button type="button" class="sg-link" @click="emit('ownership', 'rebind', b.index)">这是这一场</button>
        </li>
      </ul>
      <div class="sg-text__tools">
        <button type="button" class="btn-secondary btn-ghost" @click="emit('ownership', 'keep_direction')">只保留方向，文字留作普通正文</button>
        <button type="button" class="sg-link" @click="emit('open-paper')">到稿纸里整理</button>
      </div>
    </section>

    <!-- 正在生成：可取消，前文可读 -->
    <section v-else-if="generating" class="sg-text__block" aria-live="polite">
      <div class="sg-text__progress" role="status" aria-live="polite" :data-stage="progress?.stage ?? 'write'">
        <span class="sg-text__pulse" aria-hidden="true"></span>
        <span data-testid="sg-stage-label">{{ stageLabel }}</span>
        <span v-if="progress" class="muted" data-testid="sg-stage-calls">已调用模型 {{ progress.calls }} 次</span>
        <span class="muted">{{ progressNote }}</span>
      </div>
      <div class="sg-text__tools">
        <button type="button" class="btn-secondary btn-ghost" :disabled="busyCancelling" @click="emit('cancel')">取消这次生成</button>
      </div>
    </section>

    <!-- 候选：对账 + 编辑 + 收下/修改/重写/放弃 -->
    <section v-else-if="pending && candidate" class="sg-text__block" aria-label="当前场候选">
      <header class="sg-text__head">
        <span class="sg-text__mode">{{ candidateName }} · 还没有收进正文</span>
        <span class="muted">{{ charCount(effectiveHtml) }} 字</span>
      </header>
      <p v-if="candidate.instruction" class="sg-text__note">按你的要求：{{ candidate.instruction }}</p>
      <!-- 对账默认一行摘要。批注模式只读，不改 TipTap 文档；返回后原编辑器、光标与撤销历史仍在。 -->
      <div class="sg-rec sg-rec--inline" :class="`sg-rec--${rec.status}`">
        <button
          v-if="rec.status === 'checked'"
          type="button"
          class="sg-rec__head sg-rec__head--button"
          :aria-expanded="recOpen"
          aria-controls="sg-rec-details"
          data-testid="sg-rec-toggle"
          @click="toggleAnnotations"
        >
          <span class="sg-rec__heading"><strong>AI 提示</strong><span class="sg-rec__tag">{{ recTag }}</span></span>
          <span class="sg-rec__toggle">{{ recOpen ? '回到正文修改' : '查看 AI 标出的变化和问题' }}</span>
        </button>
        <div v-else class="sg-rec__head">
          <span class="sg-rec__heading"><strong>AI 提示</strong><span class="sg-rec__tag">{{ recTag }}</span></span>
        </div>
        <p v-if="rec.degraded" class="sg-rec__degraded" role="status">{{ rec.message }}</p>
        <p v-else-if="rec.status !== 'checked'" class="muted" aria-live="polite">正在对账：核对正文是否偏离你确认的方向…</p>
      </div>
      <SceneBlockEditor ref="candidateEditor" v-show="!recOpen" :model-value="effectiveHtml" :aria-label="`编辑「${node.title}」的候选正文`" @update:model-value="emit('edit-candidate', $event)" />
      <div v-if="rec.status === 'checked'" v-show="recOpen" id="sg-rec-details" class="sg-annotated" aria-label="当前场只读批注视图" @keydown.esc.stop="closeAnnotations">
        <p class="sg-rec__summary">{{ rec.summary || '没有发现需要额外裁决的新增变化。' }}</p>
        <template v-for="p in annotated.paragraphs" :key="p.key">
          <p class="sg-annotated__paragraph">{{ p.text }}</p>
          <aside v-for="a in p.annotations" :key="a.id" class="sg-annotation">
            <strong>{{ a.kindLabel }}</strong>
            <span>{{ a.label }}</span>
            <span v-if="a.detail" class="muted">—— {{ a.detail }}</span>
            <blockquote v-if="a.evidence">「{{ a.evidence }}」</blockquote>
            <div class="sg-rec__tools">
              <button v-if="a.change" type="button" class="sg-link" @click="decide(a.change, 'ignore')">忽略提示</button>
              <button v-else type="button" class="sg-link" @click="ignoreQualityHint(allHints.find((h) => hintKey(h) === a.id)!)" >忽略提示</button>
              <button v-if="a.change" type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'rewrite', `改回原方向：去掉「${a.change.label}」`)" title="只重写当前场，其他正文不变">按原设定重写</button>
            </div>
          </aside>
        </template>
        <p v-if="!annotated.paragraphs.length" class="muted">当前草稿没有正文；已有提示保留在下方，返回编辑后可以继续写。</p>
        <div v-if="annotated.unmatched.length" class="sg-annotated__unmatched">
          <strong>其他提示（没有可定位的原文）</strong>
          <aside v-for="a in annotated.unmatched" :key="a.id" class="sg-annotation">
            <strong>{{ a.kindLabel }}</strong><span>{{ a.label }}</span><span v-if="a.detail" class="muted">—— {{ a.detail }}</span>
            <blockquote v-if="a.evidence">「{{ a.evidence }}」</blockquote>
            <div class="sg-rec__tools">
              <button v-if="a.change" type="button" class="sg-link" @click="decide(a.change, 'ignore')">忽略提示</button>
              <button v-else type="button" class="sg-link" @click="ignoreQualityHint(allHints.find((h) => hintKey(h) === a.id)!)">忽略提示</button>
              <button v-if="a.change" type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'rewrite', `改回原方向：去掉「${a.change.label}」`)">按原设定重写</button>
            </div>
          </aside>
        </div>
      </div>
      <p class="sg-text__save" :class="`sg-text__save--${patchStatus}`" aria-live="polite">
        <template v-if="patchStatus === 'saving'">正在保存你的修改…</template>
        <template v-else-if="patchStatus === 'saved'">修改已保存，刷新后也能恢复</template>
        <template v-else-if="patchStatus === 'conflict'">其他地方也改过这份草稿；你的修改仍保留在本页，刷新前请先复制</template>
        <template v-else-if="patchStatus === 'dirty'">有尚未保存的修改…</template>
      </p>
      <div class="sg-text__tools">
        <button type="button" class="btn-primary btn-primary-instrument" :disabled="busyApplying" @click="emit('apply')">{{ applyText }}</button>
        <button type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'rewrite', '')">{{ rewriteText }}</button>
        <button type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'tighten', '')">{{ tightenText }}</button>
        <button type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'expand', '')">{{ expandText }}</button>
        <HelpHint label="查看修改方式说明" align="end">
          <div class="sg-help-copy">
            <p v-if="effectiveScope === 'beat'"><strong>这一步</strong>：本次草稿只覆盖当前这一步；收进正文时只追加到这一场已写正文之后，不替换已写前缀。</p>
            <p v-else-if="effectiveScope === 'remaining'"><strong>剩余步骤</strong>：本次草稿覆盖从当前步起的全部剩余步骤；收进正文时只追加，不替换已写前缀。</p>
            <p><strong>加快节奏</strong>：保留事件、人物反应、关键意象与结果，删减重复解释和冗余描写，不新增情节。</p>
            <p><strong>放慢节奏</strong>：保留已有事件顺序，补充必要的动作、感知和人物反应，不增加新的事件或转折。</p>
            <p><strong>{{ effectiveScope === 'scene' ? '重写这一场' : '重写这份草稿' }}</strong>：按当前确认的走向重新生成一份草稿，不改变其他场，也不直接把新稿收进正文。</p>
            <p><strong>按原设定重写</strong>：去掉草稿中偏离原设定的新事件、新人物和新信息，只处理{{ effectiveScope === 'scene' ? '当前这一场' : '当前范围' }}。</p>
            <p><strong>补一句修改要求</strong>：写下希望保留或改变的地方，再生成一份新草稿。</p>
          </div>
        </HelpHint>
        <button type="button" class="sg-link" @click="showInstruction = !showInstruction">补一句修改要求</button>
        <button type="button" class="sg-link sg-link--danger" @click="emit('discard')">放弃这份 AI 草稿</button>
      </div>
      <div v-if="showInstruction" class="sg-text__instruction">
        <input v-model="instruction" class="sg-input" placeholder="比如：让她在这里发现，但不要说破" @keydown.enter.prevent="submitRevise('rewrite')" />
        <button type="button" class="btn-secondary btn-ghost" :disabled="busyCreating" @click="submitRevise('rewrite')">按这句要求{{ rewriteText }}</button>
      </div>
    </section>

    <!-- 失败/中断/取消：原文与节点保留，可重试或改为亲笔写（不自动续跑） -->
    <section v-else-if="failed && latestCandidate" class="sg-text__block sg-text__block--warn" role="alert" :data-status="latestCandidate.status">
      <h4>{{ failedTitle }}</h4>
      <p>{{ failedBody }}</p>
      <p class="muted">正文和这一场的方向都没动。</p>
      <div class="sg-text__tools">
        <button type="button" class="btn-secondary btn-ghost" :disabled="busyCreating" data-testid="sg-retry-failed" @click="retryFailed">重试</button>
        <button type="button" class="sg-link" @click="emit('discard-candidate', latestCandidate.id)">知道了</button>
      </div>
    </section>

    <!-- 作者正文 / 亲笔写作 -->
    <section v-else class="sg-text__block" aria-label="这一场的正文">
      <header class="sg-text__head">
        <span class="sg-text__mode">{{ hasText ? (node.content_state === 'accepted' ? '已写' : node.content_state === 'draft' ? '亲笔草稿' : '正文') : '亲笔写这一场' }}</span>
        <span class="sg-text__save" :class="`sg-text__save--${handwriteStatus}`" aria-live="polite">{{ saveLabel || (nodeText?.chars ? `${nodeText.chars} 字` : '') }}</span>
      </header>
      <p v-if="node.needs_review_reason" class="sg-text__note sg-text__note--warn">{{ node.needs_review_reason }}</p>
      <SceneBlockEditor :model-value="handwriteHtml" :aria-label="`「${node.title}」的正文`" @update:model-value="emit('edit-text', $event)" />
      <p v-if="handwriteError" class="sg-text__error" role="alert">
        {{ handwriteError }}
        <button v-if="handwriteStatus === 'conflict'" type="button" class="sg-link" @click="emit('retry-with-mine')">以我的版本重新保存</button>
        <button v-else type="button" class="sg-link" @click="emit('retry-save')">重试保存</button>
      </p>
      <p v-if="!hasText && node.content_state === 'empty'" class="muted">亲手写下第一个字，这一场就有了自己的位置；也可以让 AI 写。</p>
      <!-- 普通稿纸写的、还没归属到任何场景的亲笔正文：可绑定为这一场（作者明确动作） -->
      <div v-if="node.content_state === 'empty' && unowned.length" class="sg-text__unowned-wrap">
        <p class="muted">本章有 {{ unowned.length }} 处亲笔正文（连续的段落算一处）还没归属到场景。如果是这一场，可以绑定为这一场的正文：</p>
        <ul class="sg-text__unowned">
          <li v-for="b in unowned" :key="b.index">
            <span>第 {{ b.index + 1 }} 段：「{{ b.preview }}」{{ b.chars }} 字</span>
            <button type="button" class="sg-link" @click="emit('ownership', 'rebind', b.index)">绑定为这一场</button>
          </li>
        </ul>
      </div>
      <p v-if="progression && !progression.trusted" class="sg-text__note sg-text__note--warn" role="alert">
        正文与步骤进度需要重新确认：这一场标了已写的步骤，但正文里找不到这一场唯一且非空的场景块。
        请先找回正文，或在左栏「重置步骤进度」把未完成进度重置到第一步；系统不会自动清空步骤状态。
      </p>
      <div class="sg-text__tools">
        <button v-if="!hasText && node.content_state === 'empty' && hasPlannedSteps" type="button" class="btn-primary btn-primary-instrument" :disabled="!progression?.canWriteStep || busyCreating" :title="progression?.stepHint" @click="emit('write-step')">让 AI 写第 {{ progression?.currentNumber }} 步</button>
        <button v-if="!hasText && node.content_state === 'empty' && !hasPlannedSteps" type="button" class="btn-primary btn-primary-instrument" :disabled="!canWrite || busyCreating" :title="writeHint" @click="emit('write')">让 AI 写完整场</button>
        <button v-if="!hasText && node.content_state === 'empty' && hasPlannedSteps" type="button" class="sg-link" :disabled="!canWrite || busyCreating" :title="writeHint || '不使用当前步骤，一次生成本场完整草稿'" @click="emit('write')">不按步骤，直接写完整场</button>
        <button v-if="partialProgress" type="button" class="btn-primary btn-primary-instrument" :disabled="!progression?.canWriteRemaining || busyCreating" :title="progression?.remainingHint" @click="emit('write-remaining')">让 AI 写完剩余步骤</button>
        <button v-if="partialProgress" type="button" class="sg-link" :disabled="!progression?.canWriteStep || busyCreating" :title="progression?.stepHint" @click="emit('write-step')">让 AI 只写第 {{ progression?.currentNumber }} 步</button>
        <template v-if="hasText">
          <template v-if="!progression?.hasProgress">
            <button type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'tighten', '')">加快节奏</button>
            <button type="button" class="sg-link" :disabled="busyCreating" @click="emit('revise', 'expand', '')">放慢节奏</button>
            <button type="button" class="sg-link" :disabled="busyCreating" @click="showInstruction = !showInstruction">补一句修改要求</button>
          </template>
          <button v-if="node.content_state === 'draft'" type="button" class="btn-primary btn-primary-instrument" :disabled="handwriteStatus === 'dirty' || handwriteStatus === 'saving'" title="认可后这一场成为后续依据；不会自动写下一场" @click="emit('accept-node')">认可这一场</button>
        </template>
      </div>
      <p v-if="progression?.hasProgress && !progression?.allDone && node.content_state === 'draft'" class="muted">
        当前是第 {{ progression.currentNumber }} 步（共 {{ progression.total }} 步）。每写完一步都会停下；下一步由你决定。
      </p>
      <p v-if="allStepsDone && node.content_state === 'draft'" class="muted">
        全部步骤都已写。请通读连续正文，再「认可这一场」；不会自动进入下一场。
      </p>
      <p v-if="progression?.hasProgress" class="muted">
        已按步骤写入的内容没有稳定的段落范围：要修改已写文字，请直接在右侧正文里改。
      </p>
      <div v-if="showInstruction && hasText && !progression?.hasProgress" class="sg-text__instruction">
        <input v-model="instruction" class="sg-input" placeholder="比如：保留这个结果，换种到达方式" @keydown.enter.prevent="submitRevise('rewrite')" />
        <button type="button" class="btn-secondary btn-ghost" :disabled="busyCreating" @click="submitRevise('rewrite')">按这句要求{{ rewriteText }}</button>
      </div>
      <p v-if="node.content_state === 'draft'" class="muted">亲笔写的稿子保存成功后就是草稿；点「想下一步」或「认可」都表示以最近保存的版本继续。</p>
      <div class="sg-text__tools sg-text__tools--end">
        <button type="button" class="sg-link" @click="emit('open-paper')">在稿纸里看整章</button>
        <button v-if="chapterNeedsRecheck" type="button" class="sg-link sg-link--warn" @click="emit('run-check')">本章改动过：运行本章检查</button>
      </div>
    </section>

    <p v-if="error" class="sg-text__error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.sg-text { display: flex; flex-direction: column; gap: var(--space-3); }
.sg-text__block {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--surface-card);
}
.sg-text__block--warn { border-color: var(--warn); background: var(--warn-bg); }
.sg-text__block h4 { margin: 0; font-size: var(--text-base); }
.sg-text__block p { margin: 0; font-size: var(--text-sm); line-height: 1.6; }
.sg-text__head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.sg-text__mode { font-size: var(--text-sm); color: var(--mint-ink); font-weight: 600; }
.sg-text__progress { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-sm); }
.sg-text__pulse {
  width: 8px; height: 8px; border-radius: 50%;
  background: var(--mint);
  animation: sg-pulse 1.2s ease-in-out infinite;
}
@keyframes sg-pulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }
.sg-text__tools { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
.sg-text__tools--end { justify-content: flex-end; }
.sg-text__label { font-size: var(--text-xs); color: var(--text-muted); }
.sg-text__note { font-size: var(--text-sm); color: var(--text-secondary); }
.sg-text__note--warn { color: var(--warn); }
.sg-text__save { font-size: var(--text-xs); color: var(--text-muted); }
.sg-text__save--error, .sg-text__save--conflict { color: var(--warn); }
.sg-text__error { margin: 0; font-size: var(--text-sm); color: var(--warn); display: flex; gap: var(--space-2); flex-wrap: wrap; align-items: center; }
.sg-text__unowned { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.sg-text__unowned-wrap { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-2); border: 1px dashed var(--line-strong); border-radius: var(--radius-md); }
.sg-text__unowned li { display: flex; justify-content: space-between; gap: var(--space-2); align-items: center; }
.sg-text__instruction { display: flex; gap: var(--space-2); }
.sg-input {
  flex: 1;
  font: inherit;
  font-size: var(--text-sm);
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-primary);
}
.sg-rec {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
}
.sg-rec--degraded { border-color: var(--warn); }
.sg-rec__head { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-sm); }
.sg-rec__head--button {
  width: 100%;
  justify-content: space-between;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-primary);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.sg-rec__head--button:focus-visible { outline: 2px solid var(--accent-400); outline-offset: 3px; border-radius: var(--radius-sm); }
.sg-rec__heading { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.sg-rec__toggle { flex: none; color: var(--accent-600); font-size: var(--text-xs); }
.sg-rec__content { display: flex; flex-direction: column; gap: var(--space-2); padding-top: var(--space-1); }
.sg-rec__tag {
  font-size: var(--text-xs);
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  background: var(--mint-bg);
  color: var(--mint-ink);
  border: 1px solid var(--mint-line);
}
.sg-rec__summary, .sg-rec__degraded { margin: 0; font-size: var(--text-sm); line-height: 1.6; }
.sg-rec__degraded { color: var(--warn); }
.sg-rec__changes, .sg-rec__hints { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.sg-rec__change { display: flex; gap: var(--space-2); flex-wrap: wrap; font-size: var(--text-sm); align-items: baseline; }
.sg-rec__kind {
  font-size: var(--text-xs);
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  background: var(--warn-bg);
  color: var(--warn);
  border: 1px solid var(--warn);
}
.sg-rec__evidence, .sg-rec__hints blockquote {
  margin: 2px 0 0;
  padding-left: var(--space-3);
  border-left: 2px solid var(--line-strong);
  font-size: var(--text-sm);
  color: var(--text-secondary);
}
.sg-rec__tools { display: flex; gap: var(--space-1); }
.sg-rec__hints li { font-size: var(--text-sm); display: flex; flex-direction: column; gap: 2px; }
.sg-rec--inline { padding: 3px 0; background: transparent; border: 0; }
.sg-text__head { padding-bottom: 2px; border-bottom: 1px solid var(--line-faint); }
.sg-text__head .muted { font-size: var(--text-xs); }
.sg-annotated { display: flex; flex-direction: column; gap: var(--space-2); }
.sg-annotated__paragraph { margin: 0; color: var(--text-primary); font-family: var(--editor-font-family, inherit); font-size: var(--text-md); line-height: 1.9; }
.sg-annotation {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin: 0 0 var(--space-4);
  padding: var(--space-2) var(--space-3);
  color: var(--text-secondary);
  background: var(--warn-bg);
  border-left: 3px solid var(--warn);
  border-radius: 0 var(--radius-md) var(--radius-md) 0;
  font-size: var(--text-sm);
}
.sg-annotation strong { color: var(--warn); font-size: var(--text-xs); }
.sg-annotation blockquote { margin: 2px 0; color: var(--text-muted); }
.sg-annotated__unmatched { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-4); padding-top: var(--space-3); border-top: 1px solid var(--line-faint); }
.sg-link {
  font: inherit;
  font-size: var(--text-xs);
  background: none;
  border: 0;
  padding: 3px 8px;
  color: var(--accent-600);
  cursor: pointer;
  border-radius: var(--radius-sm);
}
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-link:not(:disabled):hover { background: var(--surface-well); }
.sg-link--danger { color: var(--warn); }
.sg-link--warn { color: var(--warn); }
.muted { color: var(--text-muted); }
</style>
