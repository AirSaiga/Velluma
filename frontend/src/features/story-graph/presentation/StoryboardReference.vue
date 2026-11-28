<script setup lang="ts">
/**
 * 分镜参考（presentation）：按正式路径列出有序场景/画面卡——场号与标题、地点与
 * 人物、内部可见动作/反应、画面重点、对应正文入口。只消费作者确认（approved）
 * 的作品层与场景层；未写场景明确标「未写」，不伪造正文链接；无图时保留文字卡；
 * 反应没有可见表现标「内心反应」；不自动填景别/机位。
 */
import { computed } from 'vue'
import type { GraphPayload, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { BEAT_KIND_LABELS, approvedBeats, castOf, sceneNodes } from '../engine/graph'

const props = withDefaults(defineProps<{ payload: GraphPayload; chapterId: string; currentChapterNumber: number; shortStory?: boolean }>(), { shortStory: false })
const emit = defineEmits<{
  (e: 'back-to-node', nodeId: string): void
  (e: 'export'): void
  (e: 'edit-scene', nodeId: string): void
  (e: 'back'): void
}>()

interface Card {
  no: number
  scene: StoryNode
  written: boolean
  cast: string
  beats: StoryNode[]
}
const cards = computed<Card[]>(() => {
  const path = props.payload.paths.by_chapter[props.chapterId] ?? []
  const byId = new Map(props.payload.nodes.map((n) => [n.id, n]))
  let no = 0
  return path
    .map((id) => byId.get(id))
    .filter((n): n is StoryNode => !!n)
    .map((scene) => {
      no += 1
      return {
        no,
        scene,
        written: ['accepted', 'draft', 'needs_review'].includes(scene.content_state),
        cast: castOf(scene).join('、'),
        beats: approvedBeats(props.payload, scene.id),
      }
    })
})

const sceneCount = computed(() => cards.value.length)
const cardsCount = computed(() => cards.value.reduce((s, c) => s + c.beats.length, 0))
const otherChapters = computed(() => props.payload.chapters.filter((c) => c.id !== props.chapterId))
const empty = computed(() => sceneNodes(props.payload, props.chapterId).length === 0)

function visual(b: StoryNode) {
  return b.visual ?? null
}
</script>

<template>
  <div class="sg-sb">
    <header class="sg-sb__head">
      <div>
        <h2>分镜参考</h2>
        <p class="muted">{{ shortStory ? '单篇正文' : `第 ${currentChapterNumber} 章` }} · {{ sceneCount }} 场 · {{ cardsCount }} 张画面卡 · 只用你确认过的结构，不编造镜头。</p>
      </div>
      <div class="sg-sb__tools">
        <button type="button" class="btn-secondary btn-ghost" :disabled="!sceneCount" @click="emit('export')">导出文字分镜</button>
        <button type="button" class="btn-secondary btn-ghost" @click="emit('back')">回到画布</button>
      </div>
    </header>
    <p v-if="empty" class="sg-sb__empty">{{ shortStory ? '这篇短篇还没有确认的场景。先在画布上确认几场方向，分镜参考才会出现。' : '这一章还没有确认的场景。先在画布上确认几场方向，分镜参考才会出现。' }}</p>
    <div v-else class="sg-sb__scroll">
      <section v-for="c in cards" :key="c.scene.id" class="sg-sb__scene">
        <header class="sg-sb__scenehead">
          <span class="sg-sb__no">场 {{ String(c.no).padStart(2, '0') }}</span>
          <span class="sg-sb__title">{{ c.scene.title || '无题' }}</span>
          <span class="sg-sb__meta">
            <span v-if="c.scene.visual?.location">地点：{{ c.scene.visual.location }}</span>
            <span v-if="c.cast">人物：{{ c.cast }}</span>
            <span :class="c.written ? 'sg-sb__written' : 'sg-sb__unwritten'">{{ c.written ? '正文：已写' : '正文：未写' }}</span>
          </span>
          <button type="button" class="sg-link" @click="emit('edit-scene', c.scene.id)">编辑这一场</button>
          <button v-if="c.written" type="button" class="sg-link" @click="emit('back-to-node', c.scene.id)">查看原文</button>
        </header>
        <p v-if="c.scene.summary" class="sg-sb__line">事件：{{ c.scene.summary }}</p>
        <p v-if="c.scene.change" class="sg-sb__line">变化：{{ c.scene.change }}</p>
        <p v-if="c.scene.visual?.focus" class="sg-sb__line">画面重点：{{ c.scene.visual.focus }}</p>
        <ol v-if="c.beats.length" class="sg-sb__cards">
          <li v-for="(b, i) in c.beats" :key="b.id" class="sg-sb__card">
            <span class="sg-sb__cardno">{{ String(i + 1).padStart(2, '0') }}</span>
            <span class="sg-sb__kind">{{ BEAT_KIND_LABELS[b.beat_kind ?? 'plot'] }}</span>
            <strong class="sg-sb__cardtitle">{{ b.title }}</strong>
            <span class="sg-sb__cardmeta">
              <span v-if="visual(b)?.location">{{ visual(b)?.location }}</span>
              <span v-if="castOf(b).length">{{ castOf(b).join('、') }}</span>
              <span v-if="b.beat_kind === 'reaction' && !visual(b)?.visible_action" class="sg-sb__inner">内心反应</span>
            </span>
            <span class="sg-sb__desc">{{ visual(b)?.visible_action || b.summary || '' }}</span>
            <span v-if="visual(b)?.focus" class="sg-sb__focus">画面重点：{{ visual(b)?.focus }}</span>
          </li>
        </ol>
        <p v-else class="sg-sb__line sg-sb__inner">这一场还没有展开内部画面。</p>
      </section>
    </div>
    <p v-if="otherChapters.length" class="sg-sb__others muted">其他章：切换章节后查看对应分镜。</p>
  </div>
</template>

<style scoped>
.sg-sb { display: flex; flex-direction: column; height: 100%; background: var(--surface-desk); }
.sg-sb__head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); padding: var(--space-3) var(--space-5); border-bottom: 1px solid var(--line-faint); background: var(--surface-panel); }
.sg-sb__head h2 { margin: 0; font-size: var(--text-lg); }
.sg-sb__head p { margin: 0; font-size: var(--text-sm); }
.sg-sb__tools { display: flex; gap: var(--space-2); }
.sg-sb__empty { margin: var(--space-6) var(--space-5); font-size: var(--text-md); color: var(--text-secondary); }
.sg-sb__scroll { flex: 1; overflow: auto; padding: var(--space-4) var(--space-5); }
.sg-sb__scene { margin-bottom: var(--space-5); }
.sg-sb__scenehead { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-2); margin-bottom: var(--space-2); }
.sg-sb__no { font-size: var(--text-xs); color: var(--text-muted); }
.sg-sb__title { font-size: var(--text-md); font-weight: 600; }
.sg-sb__meta { display: inline-flex; gap: var(--space-2); font-size: var(--text-xs); color: var(--text-muted); }
.sg-sb__written { color: var(--text-secondary); }
.sg-sb__unwritten { color: var(--warn); }
.sg-sb__line { margin: 0 0 2px; font-size: var(--text-sm); color: var(--text-secondary); }
.sg-sb__inner { color: var(--text-muted); }
.sg-sb__cards { list-style: none; margin: var(--space-2) 0 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-2); }
.sg-sb__card {
  display: grid; grid-template-columns: auto auto 1fr; grid-template-areas: 'no kind title' 'meta meta meta' 'desc desc desc' 'focus focus focus';
  gap: 4px var(--space-2); align-items: baseline; padding: var(--space-3); min-height: 132px;
  background: var(--surface-card); border: 1px solid var(--line); border-radius: var(--radius-md);
}
.sg-sb__cardno { grid-area: no; font-size: var(--text-xs); color: var(--text-muted); }
.sg-sb__kind { grid-area: kind; font-size: var(--text-xs); padding: 1px 8px; border-radius: var(--radius-pill); border: 1px solid var(--line); color: var(--text-secondary); }
.sg-sb__cardtitle { grid-area: title; font-size: var(--text-sm); }
.sg-sb__cardmeta { grid-area: meta; display: flex; gap: var(--space-2); font-size: var(--text-xs); color: var(--text-muted); flex-wrap: wrap; }
.sg-sb__desc { grid-area: desc; font-size: var(--text-sm); color: var(--text-primary); line-height: 1.5; }
.sg-sb__focus { grid-area: focus; font-size: var(--text-xs); color: var(--text-secondary); }
.sg-sb__others { margin: 0; padding: 0 var(--space-5) var(--space-3); font-size: var(--text-xs); }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 2px 6px; color: var(--accent-600); cursor: pointer; }
.muted { color: var(--text-muted); }
</style>
