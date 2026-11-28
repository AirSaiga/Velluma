<script setup lang="ts">
/**
 * 单条操作 diff 卡（设计稿 15 §7.1）：字段级 before/after 三态（新增/删除/修改）。
 * 色不只靠颜色：kind 配文字标记。纯 props/emits，勾选状态由父级管理。
 */
import { computed } from 'vue'
import type { SettingChatFieldDiff, SettingChatPreviewItem } from '../../../services/api/domain/settingChat.api'
import { formatFieldValue, operationLabel } from '../engine/settingChatEngine'

const props = defineProps<{
  item: SettingChatPreviewItem
  selected: boolean
  /** error 项禁选（含警示可勾但醒目提示） */
  disabled: boolean
}>()

const emit = defineEmits<{
  toggle: [opId: string]
}>()

const KIND_LABELS: Record<SettingChatFieldDiff['kind'], string> = {
  added: '新增',
  removed: '删除',
  changed: '修改',
}

const label = computed(() => operationLabel(props.item))
const fieldRows = computed(() => props.item.fields ?? [])
</script>

<template>
  <article class="op-card" :class="{ 'is-invalid': !item.valid, 'is-selected': selected && !disabled }">
    <label class="op-head" :class="{ 'is-disabled': disabled }">
      <input
        type="checkbox"
        class="op-check"
        :checked="selected"
        :disabled="disabled"
        :aria-label="`采纳：${label}——${item.summary}`"
        @change="emit('toggle', item.op_id)"
      />
      <span class="op-badge">{{ label }}</span>
      <span class="op-summary">{{ item.summary }}</span>
      <span v-if="!item.valid" class="op-flag op-flag-error">不可采纳</span>
    </label>
    <dl v-if="fieldRows.length" class="op-fields">
      <div v-for="f in fieldRows" :key="f.path" class="op-field" :class="`kind-${f.kind}`">
        <dt class="op-field-name">
          <span class="op-kind-tag">{{ KIND_LABELS[f.kind] }}</span>
          <span>{{ f.label || f.path }}</span>
        </dt>
        <dd v-if="f.kind !== 'added'" class="op-field-val is-before">
          <span class="op-val-tag">改前</span>
          <span>{{ formatFieldValue(f.before) }}</span>
        </dd>
        <dd v-if="f.kind !== 'removed'" class="op-field-val is-after">
          <span class="op-val-tag">改后</span>
          <span>{{ formatFieldValue(f.after) }}</span>
        </dd>
      </div>
    </dl>
    <p v-else class="op-nofields">（该操作无字段级差异明细）</p>
  </article>
</template>

<style scoped>
/* diff 卡：独立审核卡；选中以柔和蓝边与焦点影定音 */
.op-card {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  overflow: hidden;
}
.op-card.is-selected {
  border-color: color-mix(in srgb, var(--accent-500) 36%, transparent);
  box-shadow: var(--ring-soft);
}
.op-card.is-invalid {
  opacity: 0.85;
}
.op-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
  background: var(--surface-well);
}
.op-head.is-disabled {
  cursor: not-allowed;
}
.op-check {
  accent-color: var(--accent-500);
}
.op-badge {
  flex-shrink: 0;
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-label);
  color: var(--accent-600);
  border: 1px solid color-mix(in srgb, var(--accent-500) 32%, transparent);
  border-radius: var(--radius-pill);
  padding: 1px 8px;
  background: var(--surface-card);
}
.op-summary {
  font-size: var(--text-sm);
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.op-flag {
  flex-shrink: 0;
  margin-left: auto;
  font-size: var(--text-xs);
  border-radius: var(--radius-xs);
  padding: 1px 8px;
}
.op-flag-error {
  color: var(--danger);
  background: var(--danger-bg);
}
.op-fields {
  margin: 0;
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.op-field {
  display: flex;
  flex-direction: column;
  gap: 2px;
  border-left: 2px solid var(--line-faint);
  padding-left: 10px;
}
.kind-added {
  border-left-color: var(--ok);
}
.kind-removed {
  border-left-color: var(--danger);
}
.kind-changed {
  border-left-color: var(--warn);
}
.op-field-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--text-secondary);
}
.op-kind-tag {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.kind-added .op-kind-tag {
  color: var(--ok);
}
.kind-removed .op-kind-tag {
  color: var(--danger);
}
.kind-changed .op-kind-tag {
  color: var(--warn);
}
.op-field-val {
  display: flex;
  gap: 6px;
  font-size: var(--text-xs);
  line-height: 1.6;
  color: var(--text-primary);
  word-break: break-all;
}
.op-val-tag {
  flex-shrink: 0;
  color: var(--text-muted);
}
.op-nofields {
  margin: 0;
  padding: 8px 12px;
  font-size: var(--text-xs);
  color: var(--text-muted);
}
</style>
