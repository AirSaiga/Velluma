<script setup lang="ts">
/**
 * 场景层（presentation）：当前场的内部展开——四类作者语言（推进/反应/氛围/过渡）
 * 的内部节点链，入场状态一行摘要，画面重点挂在可见步骤下；当前唯一主行动
 * 「写这一场」。外层路径退为上下文面包屑（由容器渲染）。
 *
 * 诚实降级（设计 01 §15.3）：没有画面重点就只显示剧情与动作；心理反应没有可见
 * 表现标「内心反应」；无缩略图保留文字卡，不用假图填充。
 */
import { computed } from 'vue'
import type { ExpansionBeat, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { BEAT_KIND_LABELS, castOf } from '../engine/graph'

const props = defineProps<{
  scene: StoryNode
  beats: StoryNode[]
  expansion: ExpansionBeat[] | null
  expansionMajorTurn: { found: boolean; description: string } | null
  busyExpand: boolean
  canWrite: boolean
  writeHint?: string
}>()
const emit = defineEmits<{
  (e: 'write', beats?: ExpansionBeat[]): void
  (e: 'expand'): void
  (e: 'keep-expansion'): void
  (e: 'dismiss-expansion'): void
  (e: 'edit-beat', beat: StoryNode): void
  (e: 'remove-beat', id: string): void
  (e: 'add-beat'): void
  (e: 'move-beat', id: string, dir: -1 | 1): void
  (e: 'remove-expansion-beat', index: number): void
  (e: 'back'): void
}>()

const expansionList = computed(() => props.expansion ?? [])
const showExpansion = computed(() => expansionList.value.length > 0 || !!props.expansionMajorTurn?.found)
const castText = computed(() => castOf(props.scene).join('、'))

function visualOf(b: StoryNode | ExpansionBeat) {
  return (b as StoryNode).visual ?? null
}
</script>

<template>
  <section class="sg-scene" aria-label="当前场的内部展开">
    <header class="sg-scene__head">
      <div>
        <h2 class="sg-scene__title">{{ scene.title || '无题场景' }}</h2>
        <p v-if="scene.summary" class="sg-scene__summary">{{ scene.summary }}</p>
        <p v-if="scene.change" class="sg-scene__change">→ {{ scene.change }}</p>
      </div>
      <div class="sg-scene__actions">
        <button type="button" class="btn-secondary btn-ghost" :disabled="busyExpand" @click="emit('expand')">
          {{ busyExpand ? '正在展开…' : 'AI 展开这一场' }}
        </button>
        <button type="button" class="btn-primary btn-primary-instrument" :disabled="!canWrite" :title="writeHint" @click="emit('write', showExpansion ? expansionList : undefined)">
          写这一场
        </button>
      </div>
    </header>
    <p v-if="scene.entry_state" class="sg-scene__entry">入场状态：{{ scene.entry_state }}</p>
    <p v-if="castText" class="sg-scene__cast">出场：{{ castText }}</p>

    <div v-if="showExpansion" class="sg-scene__expansion" role="region" aria-label="AI 的内部展开（建议，尚未确认）">
      <div class="sg-scene__exp-head">
        <span>AI 的内部展开（建议，尚未确认）</span>
        <span class="sg-scene__exp-tools">
          <button type="button" class="sg-link" @click="emit('keep-expansion')">保留为建议</button>
          <button type="button" class="sg-link" @click="emit('dismiss-expansion')">不要</button>
        </span>
      </div>
      <p v-if="expansionMajorTurn?.found" class="sg-scene__major" role="alert">
        这里出现了作品层的重大转折：{{ expansionMajorTurn.description }} ——需要回作品层先确认方向，这一场不会擅自写进去。
      </p>
      <ol class="sg-beats sg-beats--proposed">
        <li v-for="(b, i) in expansionList" :key="`x${i}`" class="sg-beat sg-beat--proposed">
          <span class="sg-beat__kind">{{ BEAT_KIND_LABELS[b.kind] ?? '推进' }}</span>
          <span class="sg-beat__title">{{ b.title }}</span>
          <span class="sg-beat__body">
            <span v-if="b.summary" class="sg-beat__summary">{{ b.summary }}</span>
            <span v-if="b.visual?.visible_action || b.visual?.focus" class="sg-beat__visual">
              {{ b.visual.visible_action }}<template v-if="b.visual.focus">（画面重点：{{ b.visual.focus }}）</template>
            </span>
            <span v-else-if="b.kind === 'reaction'" class="sg-beat__visual sg-beat__visual--inner">内心反应</span>
          </span>
          <button type="button" class="sg-beat__x" title="去掉这一步" @click="emit('remove-expansion-beat', i)">×</button>
        </li>
      </ol>
    </div>

    <div v-else class="sg-beats-wrap">
      <ol v-if="beats.length" class="sg-beats" aria-label="这一场的内部步骤">
        <li v-for="(b, i) in beats" :key="b.id" class="sg-beat" :class="{ 'sg-beat--proposed': b.direction_state === 'proposed' }">
          <span class="sg-beat__no">{{ String(i + 1).padStart(2, '0') }}</span>
          <span class="sg-beat__kind">{{ BEAT_KIND_LABELS[b.beat_kind ?? 'plot'] ?? '推进' }}</span>
          <button type="button" class="sg-beat__title" title="修改这一步" @click="emit('edit-beat', b)">{{ b.title }}</button>
          <span class="sg-beat__body">
            <span v-if="b.summary" class="sg-beat__summary">{{ b.summary }}</span>
            <span v-if="visualOf(b)?.visible_action || visualOf(b)?.focus" class="sg-beat__visual">
              {{ visualOf(b)?.visible_action }}<template v-if="visualOf(b)?.focus">（画面重点：{{ visualOf(b)?.focus }}）</template>
            </span>
            <span v-else-if="b.beat_kind === 'reaction'" class="sg-beat__visual sg-beat__visual--inner">内心反应</span>
          </span>
          <span class="sg-beat__tools">
            <button type="button" class="sg-link" :disabled="i === 0" title="往前移" @click="emit('move-beat', b.id, -1)">‹</button>
            <button type="button" class="sg-link" :disabled="i === beats.length - 1" title="往后移" @click="emit('move-beat', b.id, 1)">›</button>
            <button type="button" class="sg-link" title="去掉这一步" @click="emit('remove-beat', b.id)">去掉</button>
          </span>
        </li>
      </ol>
      <p v-else class="sg-scene__empty">这一场还没有展开内部步骤。可以让 AI 展开（你随时能删改），也可以直接写这一场，或亲手写。</p>
      <button type="button" class="sg-link" @click="emit('add-beat')">+ 加一步必须出现的动作或反应</button>
    </div>

    <p v-if="writeHint && !canWrite" class="sg-scene__hint">{{ writeHint }}</p>
  </section>
</template>

<style scoped>
.sg-scene {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-5);
  background: var(--surface-card);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  max-width: 1040px;
}
.sg-scene__head {
  display: flex;
  justify-content: space-between;
  gap: var(--space-4);
  align-items: flex-start;
}
.sg-scene__title { margin: 0; font-size: var(--text-xl); }
.sg-scene__summary,
.sg-scene__change,
.sg-scene__entry,
.sg-scene__cast,
.sg-scene__empty,
.sg-scene__hint {
  margin: 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  line-height: 1.6;
}
.sg-scene__change { color: var(--text-primary); }
.sg-scene__actions { display: flex; gap: var(--space-2); flex-shrink: 0; }
.sg-scene__expansion {
  padding: var(--space-3) var(--space-4);
  border: 1px dashed var(--mint-line);
  border-radius: var(--radius-md);
  background: var(--mint-bg);
}
.sg-scene__exp-head {
  display: flex;
  justify-content: space-between;
  font-size: var(--text-sm);
  color: var(--mint-ink);
}
.sg-scene__major {
  margin: var(--space-2) 0 0;
  font-size: var(--text-sm);
  color: var(--warn);
}
.sg-beats {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.sg-beat {
  display: grid;
  grid-template-columns: auto auto 1fr auto;
  grid-template-areas: 'no kind title tools' 'no kind body tools';
  align-items: center;
  gap: var(--space-1) var(--space-2);
  padding: var(--space-2) var(--space-3);
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
}
.sg-beat--proposed { border-style: dashed; }
.sg-beat__no { grid-area: no; font-size: var(--text-xs); color: var(--text-muted); }
.sg-beat__kind {
  grid-area: kind;
  font-size: var(--text-xs);
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  border: 1px solid var(--line);
  color: var(--text-secondary);
}
.sg-beat__title {
  grid-area: title;
  font: inherit;
  font-size: var(--text-base);
  color: var(--text-primary);
  background: none;
  border: 0;
  padding: 0;
  text-align: left;
  cursor: pointer;
}
.sg-beat__title:hover { text-decoration: underline; }
.sg-beat__body {
  grid-area: body;
  display: flex;
  flex-wrap: wrap;
  gap: 0 var(--space-2);
  min-width: 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  line-height: 1.5;
}
.sg-beat__summary,
.sg-beat__visual {
  min-width: 0;
}
.sg-beat__visual--inner { color: var(--text-muted); }
.sg-beat__tools { grid-area: tools; display: flex; gap: var(--space-1); }
.sg-beat__x { grid-area: tools; background: none; border: 0; cursor: pointer; color: var(--text-muted); font-size: var(--text-lg); }
.sg-link {
  font: inherit;
  font-size: var(--text-xs);
  background: none;
  border: 0;
  padding: 2px 6px;
  color: var(--accent-600);
  cursor: pointer;
  border-radius: var(--radius-sm);
}
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-link:not(:disabled):hover { background: var(--surface-well); }
</style>
