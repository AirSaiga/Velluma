<script setup lang="ts">
/**
 * 「排先后」弹窗（docs/next-phase/18-temporal-constraints-input.md M1 §6）。
 *
 * 纯展示：当前事件、可选目标、既有约束、加载 / 保存 / 移除状态全部来自 props；
 * 关闭 / 提交 / 移除 / 重试 / 检查事实只上抛 emit——不碰 API、不自动修复。
 * 界面只说作者语言：不说「时序边 / 有向图 / 拓扑」，说「排先后 / 先后要求」。
 * 成环（后端 409）只显示中文原因并指路「到下方移除相冲的旧记录」，不替作者改任何东西。
 * 「检查事实」复用 17 的 FactCheckModal（容器挂载），这里不复制结果界面。
 */
import { computed, ref, watch } from 'vue'
import ModalShell from '../../../components/ModalShell.vue'
import type { WorldEventEdgeKind } from '../../../services/api/domain/world.api'
import type { TemporalConstraintView, TemporalEdgeLoadStatus } from '../engine/temporalEdges'

const props = defineProps<{
  /** 当前事件标题（稳定显示名） */
  eventTitle: string
  /** 当前事件的时刻文案（已由容器按精度折算：日期不详的事件不伪造日期） */
  eventTimeLabel: string
  /** 可选目标：本书其余正式事件（已带显示名） */
  targets: ReadonlyArray<{ id: string; label: string }>
  /** 与当前事件有关的既有约束（已换算成作者语言） */
  constraints: ReadonlyArray<TemporalConstraintView>
  loadStatus: TemporalEdgeLoadStatus
  loadErrorMessage?: string
  saving?: boolean
  saveErrorMessage?: string
  /** 最近一次保存失败是否为「会与已有记录形成矛盾」 */
  saveConflict?: boolean
  removingId?: string | null
  removeErrorMessage?: string
}>()

const emit = defineEmits<{
  close: []
  /** 当前事件在目标「之前 / 之后」 */
  submit: [kind: WorldEventEdgeKind, targetId: string]
  /** 二次确认后的移除 */
  remove: [edgeId: string]
  'retry-load': []
  'fact-check': []
}>()

const kind = ref<WorldEventEdgeKind>('before')
const targetId = ref('')
/** 正在二次确认的约束 id（第一次点「移除」只展开确认，不直接删） */
const confirmingId = ref<string | null>(null)

// 切换目标或改口时清掉二次确认，避免「移除」按钮对着已换的行
watch([targetId, kind], () => {
  confirmingId.value = null
})
// 约束列表变化后，已不存在的确认行收起
watch(
  () => props.constraints,
  (list) => {
    if (confirmingId.value && !list.some((item) => item.id === confirmingId.value)) confirmingId.value = null
  },
)

const targetLabel = computed(() => props.targets.find((t) => t.id === targetId.value)?.label ?? '')
const canSubmit = computed(() => !!targetId.value && !props.saving)

/** 提交前的一句话预览：作者先看见将要记下的句子 */
const preview = computed(() => {
  if (!targetLabel.value) return ''
  const current = `「${props.eventTitle}」`
  const other = `「${targetLabel.value}」`
  return kind.value === 'before' ? `${current}在${other}之前` : `${current}在${other}之后`
})

const saving_ = computed(() => !!props.saving)

function onSubmit() {
  if (!canSubmit.value) return
  emit('submit', kind.value, targetId.value)
}
function onRemoveClick(edgeId: string) {
  if (confirmingId.value === edgeId) {
    emit('remove', edgeId)
    confirmingId.value = null
    return
  }
  confirmingId.value = edgeId
}
</script>

<template>
  <ModalShell
    title="排先后"
    subtitle="只记下哪件事在前、哪件事在后；不改事件的日期与内容。"
    width="520px"
    @close="emit('close')"
  >
    <div class="te-body">
      <p class="te-current">
        <span class="te-current-label">当前事件</span>
        <span class="te-current-title">「{{ eventTitle }}」</span>
        <span class="te-current-time">· {{ eventTimeLabel }}</span>
      </p>

      <div class="te-form">
        <label class="te-label" for="te-target">和另一件事排先后</label>
        <div class="te-form-row">
          <select v-model="targetId" id="te-target" class="te-select" :disabled="saving_">
            <option value="">选择另一件事</option>
            <option v-for="t in targets" :key="t.id" :value="t.id">{{ t.label }}</option>
          </select>
          <select v-model="kind" class="te-select te-select--kind" :disabled="saving_" aria-label="先后位置">
            <option value="before">在它之前</option>
            <option value="after">在它之后</option>
          </select>
        </div>
        <p v-if="!targets.length" class="te-hint te-hint--dim">这本书还没有别的事件，先再记一件事才能排先后。</p>
        <p v-if="preview" class="te-preview">将记下：{{ preview }}</p>
        <button
          type="button"
          class="te-btn te-btn--primary"
          :disabled="!canSubmit"
          @click="onSubmit"
        >
          {{ saving_ ? '正在记下…' : '记下先后' }}
        </button>
        <p v-if="saveErrorMessage" class="te-error" :class="{ 'te-error--conflict': saveConflict }" role="status" aria-live="polite">
          {{ saveErrorMessage }}
          <template v-if="saveConflict">。可以取消，或到下方移除相冲的旧记录后再试。</template>
        </p>
      </div>

      <section class="te-existing" aria-labelledby="te-existing-title">
        <h3 id="te-existing-title" class="te-section-title">已有的先后要求</h3>
        <p v-if="loadStatus === 'loading' || loadStatus === 'idle'" class="te-hint" role="status" aria-live="polite">正在读取…</p>
        <template v-else-if="loadStatus === 'error'">
          <p class="te-error" role="status" aria-live="polite">没能读到已有的先后要求：{{ loadErrorMessage || '未知错误' }}</p>
          <button type="button" class="te-btn" @click="emit('retry-load')">重试</button>
        </template>
        <p v-else-if="!constraints.length" class="te-hint te-hint--dim">这件事还没有和别的事件排过先后。</p>
        <ul v-else class="te-list">
          <li v-for="item in constraints" :key="item.id" class="te-item">
            <div class="te-item-text">
              <span class="te-item-sentence">{{ item.text }}</span>
              <span v-if="!item.otherLoaded" class="te-item-badge">对方记录已修订</span>
            </div>
            <div class="te-item-actions">
              <template v-if="confirmingId === item.id">
                <span class="te-confirm-text">移除这条先后要求？</span>
                <button
                  type="button"
                  class="te-btn te-btn--danger"
                  :disabled="removingId === item.id"
                  @click="onRemoveClick(item.id)"
                >
                  {{ removingId === item.id ? '正在移除…' : '移除' }}
                </button>
                <button type="button" class="te-btn" :disabled="removingId === item.id" @click="confirmingId = null">取消</button>
              </template>
              <button v-else type="button" class="te-btn te-btn--danger" :disabled="removingId != null" @click="onRemoveClick(item.id)">
                移除
              </button>
            </div>
          </li>
        </ul>
        <p v-if="removeErrorMessage" class="te-error" role="status" aria-live="polite">移除没有成功：{{ removeErrorMessage }}</p>
      </section>
    </div>

    <template #footer>
      <button type="button" class="te-btn" @click="emit('fact-check')">检查事实</button>
      <button type="button" class="te-btn" @click="emit('close')">关闭</button>
    </template>
  </ModalShell>
</template>

<style scoped>
.te-body {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.te-current {
  margin: 0;
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-secondary);
}
.te-current-label {
  color: var(--text-muted);
  margin-right: var(--space-2);
}
.te-current-title {
  color: var(--text-primary);
  font-weight: 600;
}
.te-current-time {
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.te-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.te-label {
  font-size: var(--text-xs);
  color: var(--text-secondary);
}
.te-form-row {
  display: flex;
  gap: var(--space-2);
}
.te-select {
  flex: 1;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-family: inherit;
}
.te-select:focus {
  outline: none;
  border-color: var(--accent-500);
  box-shadow: var(--ring-soft);
}
.te-select--kind {
  flex: 0 0 auto;
}
.te-preview {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}
.te-hint {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-muted);
}
.te-hint--dim {
  opacity: 0.85;
}
.te-error {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-panel);
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
.te-error--conflict {
  border-left: 3px solid var(--danger);
}
.te-existing {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-faint);
}
.te-section-title {
  margin: 0;
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--text-muted);
}
.te-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.te-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-panel);
}
.te-item-text {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
}
.te-item-sentence {
  font-size: var(--text-sm);
  color: var(--text-primary);
}
.te-item-badge {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.te-item-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}
.te-confirm-text {
  font-size: var(--text-xs);
  color: var(--text-secondary);
}
.te-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 16px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out),
    color var(--dur-1) var(--ease-out);
}
.te-btn:hover:not(:disabled) {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
}
.te-btn:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.te-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.te-btn--primary {
  align-self: flex-start;
  border-color: transparent;
  background: var(--accent-600);
  color: var(--bg-canvas);
  font-weight: 600;
}
.te-btn--primary:hover:not(:disabled) {
  background: var(--accent-600);
  color: var(--bg-canvas);
  box-shadow: var(--glow-accent);
}
.te-btn--danger {
  color: var(--danger);
}
.te-btn--danger:hover:not(:disabled) {
  border-color: var(--danger);
  color: var(--danger);
  background: rgba(220, 38, 38, 0.08);
}
</style>
