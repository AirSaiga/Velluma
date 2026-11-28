<script setup lang="ts">
/**
 * 对话时间线（设计稿 15 §8）：author/assistant/system 三态气泡。
 * 纯 props/emits：questions 快捷填充 emit fill；发送失败 emit retry。
 */
import { computed } from 'vue'
import type { SettingChatMessage } from '../../../services/api/domain/settingChat.api'

const props = defineProps<{
  messages: SettingChatMessage[]
  sending: boolean
  /** 最近一条发送失败的消息文本（供重试） */
  failedText: string
  /** 空会话标题：一句问话（引擎 emptyQuestion，2026-11-23 取代旧名「商定处」） */
  emptyTitle: string
}>()

const emit = defineEmits<{
  fill: [text: string]
  retry: [text: string]
}>()

const ROLE_LABELS: Record<string, string> = {
  author: '我',
  assistant: 'AI',
  system: '系统',
}

// 最后一条 assistant 消息的问题快捷填充（其余折叠进气泡内部按钮）
const visibleQuestions = computed(() => {
  const last = [...props.messages].reverse().find((m) => m.role === 'assistant')
  return last?.questions ?? []
})
</script>

<template>
  <div class="sc-timeline" aria-label="对话记录">
    <div v-if="messages.length === 0" class="sc-empty">
      <p class="sc-empty-kicker">{{ emptyTitle }}</p>
      <p class="sc-empty-body">跟 AI 商量着把设定改顺：说一句你想要的改动，AI 会给出逐项提案，你勾选后才动笔。</p>
    </div>
    <div
      v-for="msg in messages"
      :key="msg.id"
      class="sc-msg"
      :class="`is-${msg.role}`"
    >
      <span class="sc-msg-role">{{ ROLE_LABELS[msg.role] ?? msg.role }}</span>
      <div class="sc-msg-body">
        <p class="sc-msg-text">{{ msg.content }}</p>
        <div v-if="msg.role === 'assistant' && msg.questions?.length" class="sc-msg-questions">
          <button
            v-for="(q, i) in msg.questions"
            :key="i"
            type="button"
            class="sc-question-chip"
            @click="emit('fill', q)"
          >
            {{ q }}
          </button>
        </div>
      </div>
    </div>
    <div v-if="sending" class="sc-msg is-assistant">
      <span class="sc-msg-role">AI</span>
      <div class="sc-msg-body"><p class="sc-msg-text sc-typing">AI 正在梳理提案…</p></div>
    </div>
    <div v-if="failedText" class="sc-retry" role="alert">
      <span>上一条消息发送失败。</span>
      <button type="button" class="sc-btn-mini" @click="emit('retry', failedText)">重试</button>
    </div>
  </div>
</template>

<style scoped>
.sc-timeline {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
  flex: 1;
  padding: 4px 2px;
}
.sc-empty {
  margin: auto;
  max-width: 30em;
  text-align: center;
  padding: var(--space-6) var(--space-4);
}
/* 空态题字：编辑部零状态——衬线引题 + 正文说明 */
.sc-empty-kicker {
  margin: 0 0 var(--space-2);
  font-family: var(--font-heading);
  font-size: var(--text-lg);
  font-weight: 600;
  letter-spacing: 0.2em;
  color: var(--text-secondary);
}
.sc-empty-kicker::after {
  content: '';
  display: block;
  width: 2.5rem;
  margin: var(--space-2) auto 0;
  border-top: 1px solid var(--line-faint);
}
.sc-empty-body {
  margin: 0;
  font-size: var(--text-sm);
  line-height: 1.8;
  color: var(--text-muted);
}
.sc-msg {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.sc-msg.is-author {
  flex-direction: row-reverse;
}
.sc-msg-role {
  flex-shrink: 0;
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-eyebrow);
  color: var(--text-muted);
  padding-top: 5px;
}
/* 气泡：柔和圆角对话面，只保留一个小角提示方向 */
.sc-msg-body {
  max-width: 78%;
  border-radius: var(--radius-lg);
  border-bottom-right-radius: var(--radius-sm);
  padding: 8px 12px;
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
}
.is-author .sc-msg-body {
  background: color-mix(in srgb, var(--accent-500) 9%, var(--surface-card));
  border-color: color-mix(in srgb, var(--accent-500) 24%, transparent);
  border-bottom-right-radius: var(--radius-lg);
  border-bottom-left-radius: var(--radius-sm);
}
.is-system .sc-msg-body {
  background: transparent;
  border-style: dashed;
}
.sc-msg-text {
  margin: 0;
  font-size: var(--text-sm);
  line-height: 1.7;
  color: var(--text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}
.is-system .sc-msg-text {
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.sc-typing {
  color: var(--text-muted);
}
.sc-msg-questions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.sc-question-chip {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-float);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  padding: 3px 10px;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.sc-question-chip:hover {
  background: var(--state-hover);
  color: var(--text-primary);
}
.sc-question-chip:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.sc-retry {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-xs);
  color: var(--danger);
  background: var(--danger-bg);
  border-left: 3px solid var(--danger);
  border-radius: var(--radius-xs);
  padding: 6px 10px;
}
.sc-btn-mini {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-float);
  color: var(--text-primary);
  font-size: var(--text-xs);
  padding: 2px 10px;
  cursor: pointer;
}
.sc-btn-mini:hover {
  background: var(--state-hover);
}
.sc-btn-mini:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
</style>
