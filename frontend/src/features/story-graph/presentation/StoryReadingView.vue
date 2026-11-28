<script setup lang="ts">
/**
 * 阅读模式（presentation）：按正式顺序排版呈现 Chapter 实际正文（场景段 + 未归属
 * 亲笔段一段不少）；未写节点只做占位或隐藏；未选分支永不混入；以读为主，点
 * 「回到这一场」才进入修改；不自动触发检查或生成。
 */
import { computed, ref } from 'vue'
import type { ReadingChapter } from '../engine/sceneBlocks'

const props = withDefaults(defineProps<{ chapters: ReadingChapter[]; currentChapterId: string | null; shortStory?: boolean }>(), { shortStory: false })
const emit = defineEmits<{
  (e: 'back-to-node', nodeId: string): void
  (e: 'back-to-unowned', chapterId: string, index: number): void
  (e: 'close'): void
}>()
const showUnwritten = ref(true)
const active = computed(() => props.currentChapterId)
const total = computed(() => props.chapters.reduce((s, c) => s + c.chars, 0))

function jump(id: string) {
  const el = document.getElementById(`sg-read-${id}`)
  el?.scrollIntoView({ block: 'start', behavior: 'smooth' })
}
</script>

<template>
  <div class="sg-read">
    <aside class="sg-read__nav" aria-label="阅读导航">
      <header class="sg-read__navhead">
        <strong>阅读全稿</strong>
        <span class="muted">{{ total }} 字</span>
      </header>
      <ol>
        <li v-for="c in chapters" :key="c.chapterId">
          <button type="button" class="sg-read__navlink" :class="{ active: c.chapterId === active }" @click="jump(c.chapterId)">
            {{ shortStory ? '单篇正文' : `第 ${c.number} 章` }} · {{ c.title }} <span class="muted">{{ c.chars }} 字</span>
          </button>
        </li>
      </ol>
      <label class="sg-read__opt"><input v-model="showUnwritten" type="checkbox" /> 显示未写场景占位</label>
      <button type="button" class="btn-secondary btn-ghost" @click="emit('close')">回到画布</button>
    </aside>
    <article class="sg-read__body" aria-label="全稿正文">
      <section v-for="c in chapters" :id="`sg-read-${c.chapterId}`" :key="c.chapterId" class="sg-read__chapter" :class="{ active: c.chapterId === active }">
        <h2>{{ shortStory ? '单篇正文' : `第 ${c.number} 章` }} · {{ c.title }}</h2>
        <div v-if="!c.blocks.length" class="sg-read__empty">{{ shortStory ? '这篇短篇还没有正文。' : '这一章还没有正文。' }}</div>
        <template v-for="b in c.blocks" :key="b.key">
          <div v-if="b.kind === 'scene'" class="sg-read__scene">
            <header class="sg-read__scenehead">
              <span class="sg-read__scenetitle">{{ b.title }}</span>
              <span v-if="!b.written" class="muted">（场景已移除或未认可，文字仍保留）</span>
              <button type="button" class="sg-link" @click="emit('back-to-node', b.nodeId!)">回到这一场</button>
            </header>
            <div class="sg-read__prose" v-html="b.html" />
          </div>
          <div v-else class="sg-read__unowned">
            <div class="sg-read__prose" v-html="b.html" />
            <button type="button" class="sg-link" title="这段文字不属于任何场景（普通稿纸写的）；可到画布为它指定归属" @click="emit('back-to-unowned', c.chapterId, b.index ?? 0)">（未归属的亲笔正文）</button>
          </div>
        </template>
        <p v-for="u in c.unwrittenScenes" :key="u.nodeId" class="sg-read__unwritten">
          〔未写〕{{ u.title }}
          <button type="button" class="sg-link" @click="emit('back-to-node', u.nodeId)">去写</button>
        </p>
      </section>
    </article>
  </div>
</template>

<style scoped>
.sg-read { display: grid; grid-template-columns: 240px minmax(0, 1fr); height: 100%; background: var(--surface-desk); }
.sg-read__nav { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border-right: 1px solid var(--line-faint); background: var(--surface-panel); }
.sg-read__navhead { display: flex; justify-content: space-between; align-items: baseline; font-size: var(--text-sm); }
.sg-read__nav ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 2px; }
.sg-read__navlink {
  width: 100%; text-align: left; font: inherit; font-size: var(--text-sm); padding: 6px 8px; border-radius: var(--radius-sm);
  border: 1px solid transparent; background: transparent; color: var(--text-primary); cursor: pointer;
}
.sg-read__navlink:hover { background: var(--surface-well); }
.sg-read__navlink.active { border-color: var(--accent-500); background: var(--mint-bg); }
.sg-read__opt { font-size: var(--text-xs); color: var(--text-muted); display: flex; gap: 6px; align-items: center; }
.sg-read__body { overflow-y: auto; padding: var(--space-8) var(--space-8) var(--space-12); }
.sg-read__chapter { max-width: 720px; margin: 0 auto var(--space-10); background: var(--paper-bg); padding: var(--space-8); border-radius: var(--radius-md); box-shadow: 0 1px 3px rgba(0,0,0,.08); }
.sg-read__chapter h2 { margin: 0 0 var(--space-5); font-size: var(--text-lg); }
.sg-read__empty { color: var(--text-muted); font-size: var(--text-sm); }
.sg-read__scenehead { display: flex; align-items: baseline; gap: var(--space-2); margin-bottom: var(--space-2); font-size: var(--text-xs); color: var(--text-muted); }
.sg-read__scenetitle { font-weight: 600; color: var(--text-secondary); }
.sg-read__prose { font-size: var(--text-md); line-height: 2; color: var(--text-primary); }
.sg-read__prose :deep(p) { margin: 0 0 1em; text-indent: 2em; }
.sg-read__unowned { margin-bottom: var(--space-4); }
.sg-read__unwritten { font-size: var(--text-sm); color: var(--text-muted); margin: 0 0 var(--space-3); }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 2px 6px; color: var(--accent-600); cursor: pointer; }
.muted { color: var(--text-muted); }
@media (max-width: 1093px) {
  .sg-read { grid-template-columns: 1fr; }
  .sg-read__nav { display: none; }
}
</style>
