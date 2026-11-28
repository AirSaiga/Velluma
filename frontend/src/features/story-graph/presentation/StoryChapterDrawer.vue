<script setup lang="ts">
/**
 * 章节目录抽屉（presentation）：书的对象导航——每章已写/未写/需复核的真实状态、
 * 前沿位置、场景定位；不与剧情网络争夺中央空间。新建章、导入旧大纲入口。
 */
import type { ChapterSummary } from '../../../services/api/domain/storyGraph.api'

defineProps<{
  open: boolean
  chapters: ChapterSummary[]
  currentId: string | null
  busy?: boolean
  hasOutline?: boolean
}>()
const emit = defineEmits<{
  (e: 'select', chapterId: string): void
  (e: 'close'): void
  (e: 'new-chapter'): void
  (e: 'import-outline'): void
  (e: 'run-check'): void
}>()
</script>

<template>
  <transition name="sg-drawer">
    <nav v-if="open" class="sg-drawer" aria-label="章节目录" @keydown.esc.stop="emit('close')">
      <header class="sg-drawer__head">
        <h3>章节</h3>
        <button type="button" class="sg-drawer__close" aria-label="关闭章节目录" @click="emit('close')">×</button>
      </header>
      <ol class="sg-drawer__list">
        <li v-for="c in chapters" :key="c.id">
          <button type="button" class="sg-ch" :class="{ 'sg-ch--active': c.id === currentId }" :aria-current="c.id === currentId ? 'page' : undefined" @click="emit('select', c.id)">
            <span class="sg-ch__no">第 {{ c.number }} 章</span>
            <span class="sg-ch__title">{{ c.title }}</span>
            <span class="sg-ch__meta">
              <span>{{ c.chars }} 字</span>
              <span>已写 {{ c.scenes_written }} / {{ c.scenes_written + c.scenes_empty }} 场</span>
              <span v-if="c.scenes_total - c.scenes_written - c.scenes_empty > 0">{{ c.scenes_total - c.scenes_written - c.scenes_empty }} 个建议</span>
              <span v-if="c.needs_review" class="sg-ch__review">需复核 {{ c.needs_review }}</span>
              <span v-if="c.ambiguous" class="sg-ch__review">顺序待明确</span>
              <span v-if="c.unassigned_run_id" class="sg-ch__flag">有未归属的旧稿</span>
            </span>
          </button>
          <!-- 重检旗标行放在章按钮之外：按钮不能嵌套按钮（嵌套会让点击冒泡成「选章」） -->
          <div v-if="c.needs_recheck" class="sg-ch__recheck" role="status">
            <span>本章改动过，上次的检查结果已经过期</span>
            <button type="button" class="sg-link" @click="emit('run-check')">运行本章检查</button>
          </div>
        </li>
      </ol>
      <footer class="sg-drawer__foot">
        <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('new-chapter')">新建一章</button>
        <button type="button" class="sg-link" :disabled="busy || !hasOutline" :title="hasOutline ? '旧大纲 → 作品层候选场景（不碰正文）' : '这本书还没有书级大纲'" @click="emit('import-outline')">导入旧大纲</button>
      </footer>
    </nav>
  </transition>
</template>

<style scoped>
.sg-drawer {
  position: absolute;
  top: 0;
  left: 0;
  bottom: 0;
  width: 300px;
  z-index: 20;
  display: flex;
  flex-direction: column;
  background: var(--surface-panel);
  border-right: 1px solid var(--line);
  box-shadow: 0 12px 32px rgba(3, 10, 22, 0.18);
}
.sg-drawer__head { display: flex; align-items: center; justify-content: space-between; padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--line-faint); }
.sg-drawer__head h3 { margin: 0; font-size: var(--text-base); }
.sg-drawer__close { font-size: var(--text-xl); background: none; border: 0; color: var(--text-muted); cursor: pointer; }
.sg-drawer__list { list-style: none; margin: 0; padding: var(--space-2); flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
.sg-ch {
  width: 100%;
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-areas: 'no title' 'meta meta';
  gap: 2px var(--space-2);
  text-align: left;
  font: inherit;
  padding: var(--space-2) var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-primary);
  cursor: pointer;
}
.sg-ch:hover { background: var(--surface-well); }
.sg-ch--active { border-color: var(--accent-500); background: var(--mint-bg); }
.sg-ch:focus-visible { outline: 2px solid var(--accent-400); }
.sg-ch__no { grid-area: no; font-size: var(--text-xs); color: var(--text-muted); }
.sg-ch__title { grid-area: title; font-size: var(--text-sm); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sg-ch__meta { grid-area: meta; display: flex; gap: var(--space-2); font-size: var(--text-xs); color: var(--text-muted); flex-wrap: wrap; }
.sg-ch__review { color: var(--warn); }
.sg-ch__flag { color: var(--accent-600); }
.sg-ch__recheck { font-size: var(--text-xs); color: var(--warn); display: flex; gap: var(--space-2); align-items: center; padding: 2px var(--space-3) var(--space-1); }
.sg-drawer__foot { display: flex; flex-wrap: wrap; gap: var(--space-1); padding: var(--space-2) var(--space-3); border-top: 1px solid var(--line-faint); align-items: center; }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 3px 8px; color: var(--accent-600); cursor: pointer; border-radius: var(--radius-sm); }
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-drawer-enter-active, .sg-drawer-leave-active { transition: transform var(--dur-2) var(--ease-out), opacity var(--dur-2) var(--ease-out); }
.sg-drawer-enter-from, .sg-drawer-leave-to { transform: translateX(-12px); opacity: 0; }
</style>
