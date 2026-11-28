<script setup lang="ts">
/**
 * 世界状态影响预览（设计稿 15 §7.1）：后端推演快照 diff（谁在哪/生死/关系增减）。
 * 前端只渲染后端 diff，绝不自跑推演（前后端漂移红线）。纯 props。
 */
import type { SettingChatWorldImpact } from '../../../services/api/domain/settingChat.api'
import { formatFieldValue } from '../engine/settingChatEngine'

defineProps<{
  impacts: SettingChatWorldImpact[]
}>()
</script>

<template>
  <section v-if="impacts.length" class="wsi" aria-label="世界状态影响">
    <h2 class="wsi-title">世界状态影响</h2>
    <div v-for="(w, i) in impacts" :key="i" class="wsi-row">
      <div class="wsi-head">
        <span class="wsi-time">{{ w.time }}</span>
        <span class="wsi-kind">{{ w.kind }}</span>
        <span class="wsi-summary">{{ w.summary }}</span>
      </div>
      <div class="wsi-diff">
        <div v-if="w.before !== null && w.before !== undefined" class="wsi-cell">
          <span class="wsi-tag">推演前</span>
          <span>{{ formatFieldValue(w.before) }}</span>
        </div>
        <div v-if="w.after !== null && w.after !== undefined" class="wsi-cell">
          <span class="wsi-tag">推演后</span>
          <span>{{ formatFieldValue(w.after) }}</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.wsi {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  padding: var(--space-2) var(--space-3);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.wsi-title {
  margin: 0;
  font-family: var(--font-heading);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.14em;
  color: var(--text-secondary);
}
.wsi-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.wsi-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}
.wsi-time {
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--accent-500);
}
.wsi-kind {
  font-size: var(--text-xs);
  color: var(--text-muted);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  padding: 0 6px;
}
.wsi-summary {
  font-size: var(--text-xs);
  color: var(--text-primary);
}
.wsi-diff {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.wsi-cell {
  display: flex;
  gap: 6px;
  font-size: var(--text-xs);
  line-height: 1.6;
  color: var(--text-primary);
  word-break: break-all;
}
.wsi-tag {
  color: var(--text-muted);
}
</style>
