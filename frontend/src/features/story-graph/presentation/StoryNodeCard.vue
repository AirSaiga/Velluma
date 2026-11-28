<script setup lang="ts">
/**
 * 作品层场景卡（presentation：只消费 props / 抛交互事件）。
 *
 * 卡片内容顺序（设计 02 §4.1）：标题 + 状态 → 一句话事件 → → 一句话变化 → 人物
 * 短名单 → 正文入口 / 待裁决提示。无缩略图用紧凑文字卡；未填字段不占空白行。
 * 状态不只靠颜色：徽标带文字 + 形态（虚线边 = 建议；实线边 = 已确认；朱色小签 = 需复核）。
 */
import { computed } from 'vue'
import type { NodeVm } from '../engine/graph'

const props = defineProps<{
  vm: NodeVm
  selected?: boolean
  dimmed?: boolean
  focused?: boolean
  width?: number
}>()
const emit = defineEmits<{
  (e: 'select'): void
  (e: 'open', tab: 'plot' | 'visual' | 'text'): void
  (e: 'primary'): void
  (e: 'expand'): void
  (e: 'keydown', ev: KeyboardEvent): void
}>()

const node = computed(() => props.vm.node)
const castText = computed(() => props.vm.cast.slice(0, 3).join('、') + (props.vm.cast.length > 3 ? ` 等 ${props.vm.cast.length} 人` : ''))
const badgeClass = computed(() => `sg-card__badge--${props.vm.badge}`)
const cardClass = computed(() => [
  'sg-card',
  `sg-card--${props.vm.badge}`,
  {
    'sg-card--selected': props.selected,
    'sg-card--dimmed': props.dimmed,
    'sg-card--path': props.vm.onPath,
    'sg-card--current': props.vm.isCurrent,
  },
])

function onKey(ev: KeyboardEvent) {
  if (ev.isComposing) return
  if (ev.key === 'Enter') {
    ev.preventDefault()
    emit('select')
    emit('open', props.vm.node.content_state === 'empty' ? 'plot' : 'text')
    return
  }
  emit('keydown', ev)
}
</script>

<template>
  <article
    :class="cardClass"
    :style="{ width: `${width ?? 272}px` }"
    tabindex="0"
    role="button"
    :aria-label="vm.ariaLabel"
    :aria-current="vm.isCurrent ? 'step' : undefined"
    :aria-pressed="selected"
    @click.stop="emit('select')"
    @dblclick.stop="emit('expand')"
    @keydown="onKey"
  >
    <header class="sg-card__head">
      <span class="sg-card__badge" :class="badgeClass">{{ vm.statusLabel }}</span>
      <span v-if="vm.onPath" class="sg-card__no">第 {{ vm.pathIndex + 1 }} 场</span>
      <span v-else class="sg-card__no">建议</span>
    </header>
    <h3 class="sg-card__title" :title="node.title">{{ node.title || '无题场景' }}</h3>
    <p v-if="node.summary" class="sg-card__line">{{ node.summary }}</p>
    <p v-if="node.change" class="sg-card__line sg-card__line--change">→ {{ node.change }}</p>
    <p v-else-if="!node.summary" class="sg-card__line sg-card__line--muted">还没写这一场要发生什么</p>
    <p v-if="castText" class="sg-card__cast">{{ castText }}</p>
    <p v-if="node.needs_review_reason" class="sg-card__review" :title="node.needs_review_reason">
      需复核：{{ node.needs_review_reason.slice(0, 42) }}{{ node.needs_review_reason.length > 42 ? '…' : '' }}
    </p>
    <footer class="sg-card__foot">
      <button type="button" class="sg-card__link" @click.stop="emit('open', 'text')">
        {{ node.content_state === 'empty' ? '方向' : '正文' }}
      </button>
      <button v-if="vm.primary.key !== 'none'" type="button" class="sg-card__primary" @click.stop="emit('primary')">
        {{ vm.primary.label }}
      </button>
      <button type="button" class="sg-card__link" title="展开这一场（场景层）" @click.stop="emit('expand')">展开</button>
    </footer>
  </article>
</template>

<style scoped>
.sg-card {
  position: absolute;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-3) var(--space-4) var(--space-2);
  min-height: 132px;
  background: var(--surface-card);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-1, 0 1px 2px rgba(0, 0, 0, 0.06));
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), opacity var(--dur-2) var(--ease-out);
}
.sg-card:focus-visible {
  outline: 2px solid var(--accent-500);
  outline-offset: 2px;
}
.sg-card--selected {
  border-color: var(--accent-500);
  box-shadow: 0 0 0 3px var(--mint-soft);
}
.sg-card--current {
  box-shadow: 0 0 0 3px var(--accent-400), 0 8px 24px rgba(3, 10, 22, 0.12);
}
.sg-card--dimmed {
  opacity: 0.5;
}
.sg-card--suggestion {
  background: var(--surface-well);
  border-style: dashed;
}
.sg-card--discarded {
  opacity: 0.45;
}
.sg-card--candidate {
  border-color: var(--mint-line);
}
.sg-card--writing {
  border-color: var(--mint-line);
  box-shadow: 0 0 0 3px var(--mint-soft);
}
.sg-card--review {
  border-color: var(--warn);
}
.sg-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.sg-card__badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  font-size: var(--text-xs);
  line-height: 1.5;
  border: 1px solid transparent;
  white-space: nowrap;
}
.sg-card__badge::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.sg-card__badge--suggestion { color: var(--text-secondary); background: var(--surface-well); border-color: var(--line); }
.sg-card__badge--confirmed { color: var(--accent-600); background: var(--mint-bg); border-color: var(--mint-line); }
.sg-card__badge--writing { color: var(--mint-ink); background: var(--mint-bg); border-color: var(--mint-line); }
.sg-card__badge--candidate { color: var(--mint-ink); background: var(--mint-bg); border-color: var(--mint-line); }
.sg-card__badge--written { color: var(--ok); background: var(--surface-well); border-color: var(--line); }
.sg-card__badge--handwritten { color: var(--text-secondary); background: var(--surface-well); border-color: var(--line-strong); }
.sg-card__badge--review { color: var(--warn); background: var(--warn-bg); border-color: var(--warn); }
.sg-card__badge--discarded { color: var(--text-muted); background: transparent; border-color: var(--line-faint); }
.sg-card__no {
  font-size: var(--text-xs);
  color: var(--text-muted);
}
.sg-card__title {
  margin: 0;
  font-size: var(--text-base);
  font-weight: 600;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sg-card__line {
  margin: 0;
  font-size: var(--text-sm);
  line-height: 1.5;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.sg-card__line--change { color: var(--text-primary); }
.sg-card__line--muted { color: var(--text-faint); }
.sg-card__cast,
.sg-card__review {
  margin: 0;
  font-size: var(--text-xs);
  line-height: 1.5;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sg-card__review { color: var(--warn); }
.sg-card__foot {
  margin-top: auto;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding-top: var(--space-1);
}
.sg-card__link,
.sg-card__primary {
  font: inherit;
  font-size: var(--text-xs);
  border-radius: var(--radius-sm);
  padding: 2px 8px;
  cursor: pointer;
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-secondary);
}
.sg-card__link:hover { background: var(--surface-well); color: var(--text-primary); }
.sg-card__primary {
  margin-left: auto;
  color: var(--accent-contrast);
  background: var(--accent-500);
  border-color: var(--accent-500);
}
.sg-card__primary:hover { background: var(--accent-600); }
.sg-card--review .sg-card__primary { background: var(--warn); border-color: var(--warn); }
.sg-card--suggestion .sg-card__primary { background: var(--accent-600); }
</style>
