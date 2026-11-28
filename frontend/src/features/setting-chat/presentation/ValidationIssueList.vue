<script setup lang="ts">
/**
 * 校验问题分级列表（设计稿 15 §6）：error（致命，不可采纳）/ warning（警示，可采纳）。
 * 语义角色：error 区 role=alert，warning 区 role=status。纯 props。
 */
import { computed } from 'vue'
import type { SettingChatIssue } from '../../../services/api/domain/settingChat.api'
import { groupIssues } from '../engine/settingChatEngine'

const props = defineProps<{
  issues: SettingChatIssue[]
  /** 只展示某条操作的问题（op_id 过滤）；缺省展示全部 */
  opId?: string
}>()

const scoped = computed(() =>
  props.opId ? props.issues.filter((i) => i.op_id === props.opId) : props.issues,
)
const grouped = computed(() => groupIssues(scoped.value))
</script>

<template>
  <div v-if="scoped.length" class="issues" aria-label="校验提示">
    <ul v-if="grouped.errors.length" class="issue-list is-error" role="alert">
      <li v-for="(e, i) in grouped.errors" :key="`e${i}`" class="issue">
        <span class="issue-tag">错误</span>
        <span class="issue-text">{{ e.message }}<template v-if="e.path">（{{ e.path }}）</template></span>
      </li>
    </ul>
    <ul v-if="grouped.warnings.length" class="issue-list is-warn" role="status">
      <li v-for="(w, i) in grouped.warnings" :key="`w${i}`" class="issue">
        <span class="issue-tag">警示</span>
        <span class="issue-text">{{ w.message }}<template v-if="w.path">（{{ w.path }}）</template></span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.issue-list {
  margin: 0;
  padding: 8px 12px;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  border-radius: var(--radius-xs);
  font-size: var(--text-xs);
  line-height: 1.6;
}
.issue-list.is-error {
  background: var(--danger-bg);
  color: var(--danger);
  border-left: 3px solid var(--danger);
}
.issue-list.is-warn {
  background: var(--warn-bg);
  color: var(--warn);
  border-left: 3px solid var(--warn);
}
.issue {
  display: flex;
  gap: 6px;
  align-items: baseline;
}
.issue-tag {
  flex-shrink: 0;
  font-weight: 600;
  letter-spacing: var(--tracking-label);
  border: 1px solid currentColor;
  border-radius: var(--radius-xs);
  padding: 0 6px;
  font-size: var(--text-xs);
}
.issue-text {
  color: var(--text-primary);
}
</style>
