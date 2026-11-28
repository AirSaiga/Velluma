<script setup lang="ts">
/**
 * AI 提案面板（设计稿 15 §7/§8）：逐项勾选（error 禁选）、全选、字段 diff、
 * 警示/错误列表、世界状态影响、整批拒绝、重新校验、采纳所选。
 * 纯 props/emits，选择集与状态机都在容器/composable。
 */
import { computed } from 'vue'
import type {
  AppliedOperation,
  SettingChatIssue,
  SettingChatPreviewItem,
  SettingChatProposal,
} from '../../../services/api/domain/settingChat.api'
import { isItemSelectable, statusLabel } from '../engine/settingChatEngine'
import OperationDiffCard from './OperationDiffCard.vue'
import ValidationIssueList from './ValidationIssueList.vue'
import WorldStateImpact from './WorldStateImpact.vue'

const props = defineProps<{
  proposal: SettingChatProposal | null
  conversationStatus: string
  selectedIds: string[]
  busy: boolean
  applying: boolean
  revalidating: boolean
  /** 409 冲突横幅 */
  conflict: boolean
  conflictMessage: string
  /** 最近一次采纳结果（成功播报） */
  appliedResult: { applied: AppliedOperation[]; revision: string } | null
}>()

const emit = defineEmits<{
  toggle: [opId: string]
  toggleAll: []
  apply: []
  reject: []
  revalidate: []
}>()

/** 提案仍可被采纳/拒绝：待采纳、部分采纳、采纳失败（可 revalidate 复活） */
const ACTIONABLE_STATUSES = ['proposed', 'partially_applied', 'failed']
const active = computed(() => ACTIONABLE_STATUSES.includes(props.conversationStatus) && !!props.proposal)
const items = computed<SettingChatPreviewItem[]>(() => props.proposal?.items ?? [])
const issues = computed<SettingChatIssue[]>(() => props.proposal?.issues ?? [])
const selectableCount = computed(() => items.value.filter(isItemSelectable).length)
const selectedCount = computed(() => props.selectedIds.length)
const allSelected = computed(
  () => items.value.length > 0 && selectedCount.value === selectableCount.value && selectableCount.value > 0,
)
const canApply = computed(
  () => active.value && !props.busy && selectedCount.value > 0,
)
</script>

<template>
  <div class="pp" aria-label="AI 提案预览">
    <!-- 409 乐观并发冲突横幅：一键重新校验复活 -->
    <div v-if="conflict" class="pp-conflict" role="alert">
      <div class="pp-conflict-text">
        <strong>提案基线过期</strong>
        <span>{{ conflictMessage }} 重新校验后可继续采纳。</span>
      </div>
      <button type="button" class="pp-btn is-primary btn-primary-instrument" :disabled="busy" @click="emit('revalidate')">
        {{ revalidating ? '校验中…' : '重新校验' }}
      </button>
    </div>

    <!-- 采纳结果播报（aria-live 由容器统一承载） -->
    <div v-if="appliedResult" class="pp-applied" role="status">
      已采纳 {{ appliedResult.applied.length }} 项操作。新基线 {{ appliedResult.revision.slice(0, 10) }}…
    </div>

    <template v-if="proposal">
      <section class="pp-head">
        <div class="pp-reply">
          <p class="pp-reply-text">{{ proposal.reply }}</p>
          <div v-if="proposal.questions.length" class="pp-questions">
            <span class="pp-q-title">AI 追问：</span>
            <span v-for="(q, i) in proposal.questions" :key="i" class="pp-q">{{ q }}</span>
          </div>
        </div>
        <div class="pp-meta">
          <span class="pp-status">状态：{{ statusLabel(conversationStatus) }}</span>
          <span aria-live="polite" class="pp-count">{{ selectedCount }}/{{ items.length }} 项选中（可选 {{ selectableCount }}）</span>
        </div>
        <ValidationIssueList :issues="issues" />
      </section>

      <div class="pp-toolbar">
        <label class="pp-all" :class="{ 'is-checked': allSelected }">
          <input
            type="checkbox"
            class="op-check"
            :checked="allSelected"
            :disabled="busy || selectableCount === 0"
            aria-label="全选可采纳项"
            @change="emit('toggleAll')"
          />
          <span>全选可采纳项</span>
        </label>
        <!-- 活跃提案时常驻：手动刷新基线与预览（不只 409 冲突后出现） -->
        <button
          v-if="active"
          type="button"
          class="pp-revalidate"
          :disabled="busy"
          title="重新计算数据基线并刷新预览（提案基线过期后可复活）"
          @click="emit('revalidate')"
        >
          {{ revalidating ? '校验中…' : '重新校验' }}
        </button>
      </div>

      <div class="pp-items">
        <template v-for="item in items" :key="item.op_id">
          <OperationDiffCard
            :item="item"
            :selected="selectedIds.includes(item.op_id)"
            :disabled="busy || !isItemSelectable(item)"
            @toggle="emit('toggle', $event)"
          />
          <ValidationIssueList :issues="issues" :op-id="item.op_id" />
        </template>
      </div>

      <WorldStateImpact :impacts="proposal.world_diff" />
    </template>

    <div v-else class="pp-empty">
      <p class="pp-empty-kicker">提案桌</p>
      <p class="pp-empty-body">还没有提案。在对话里对 AI 说一句你想要的设定改动，提案会出现在这里逐项确认。</p>
    </div>

    <div v-if="proposal" class="pp-actions">
      <button
        type="button"
        class="pp-btn btn-ghost"
        :disabled="busy || !active"
        @click="emit('reject')"
      >
        整批拒绝
      </button>
      <button
        type="button"
        class="pp-btn is-primary btn-primary-instrument"
        :disabled="!canApply"
        :aria-label="`采纳所选 ${selectedCount} 项操作`"
        @click="emit('apply')"
      >
        {{ applying ? '正在采纳…' : `采纳所选（${selectedCount}）` }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.pp {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}
.pp-conflict {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  background: var(--warn-bg);
  color: var(--warn);
  border-left: 3px solid var(--warn);
  border-radius: var(--radius-xs);
  padding: 10px 12px;
}
.pp-conflict-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--text-xs);
}
.pp-conflict-text strong {
  font-size: var(--text-sm);
}
.pp-conflict-text span {
  color: var(--text-secondary);
}
.pp-applied {
  background: var(--ok-bg);
  color: var(--ok);
  border-left: 3px solid var(--ok);
  border-radius: var(--radius-xs);
  padding: 8px 12px;
  font-size: var(--text-xs);
}
.pp-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.pp-reply-text {
  margin: 0;
  font-size: var(--text-sm);
  line-height: 1.7;
  color: var(--text-primary);
  white-space: pre-wrap;
}
/* AI 答复以纸片浮起半档（面板底上的白纸） */
.pp-head .pp-reply-text {
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  padding: var(--space-2) var(--space-3);
  box-shadow: var(--shadow-sm);
}
.pp-questions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-size: var(--text-xs);
  color: var(--text-secondary);
}
.pp-meta {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.pp-toolbar {
  display: flex;
  align-items: center;
  padding: var(--space-2) 0;
  border-top: 1px solid var(--line-faint);
  border-bottom: 1px solid var(--line-faint);
}
.pp-all {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-xs);
  color: var(--text-secondary);
  cursor: pointer;
}
.pp-revalidate {
  margin-left: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius-xs);
  background: var(--surface-float);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  padding: 2px 10px;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}
.pp-revalidate:hover:not(:disabled) {
  background: var(--state-hover);
  color: var(--text-primary);
  border-color: var(--line-strong);
}
.pp-revalidate:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.pp-revalidate:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.op-check {
  accent-color: var(--accent-500);
}
.pp-items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.pp-empty {
  margin: auto;
  max-width: 26em;
  text-align: center;
  padding: var(--space-6) var(--space-4);
}
.pp-empty-kicker {
  margin: 0 0 var(--space-2);
  font-family: var(--font-heading);
  font-size: var(--text-lg);
  font-weight: 600;
  letter-spacing: 0.2em;
  color: var(--text-secondary);
}
.pp-empty-kicker::after {
  content: '';
  display: block;
  width: 2.5rem;
  margin: var(--space-2) auto 0;
  border-top: 1px solid var(--line-strong);
}
.pp-empty-body {
  margin: 0;
  font-size: var(--text-sm);
  line-height: 1.8;
  color: var(--text-muted);
}
.pp-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-faint);
}
</style>
