<script setup lang="ts">
/**
 * 操作快照面板（presentation）：高风险结构操作前自动留下的「操作前」快照；恢复是
 * 作者明确操作，恢复前会先保护当前状态；已恢复过的快照不能重复恢复。
 */
import { computed, ref } from 'vue'
import type { SnapshotInfo } from '../../../services/api/domain/storyGraph.api'
import { relativeTime } from '../engine/text'

const props = defineProps<{ snapshots: SnapshotInfo[]; open: boolean; busy: boolean; chapterId: string | null }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'restore', id: string): void
  (e: 'create', reason: string, label: string): void
}>()
const confirmId = computed({
  get: () => confirmFor.value,
  set: (v: string | null) => (confirmFor.value = v),
})
const confirmFor = ref<string | null>(null)
const label = ref('')
</script>

<template>
  <transition name="sg-snap">
    <aside v-if="open" class="sg-snap" aria-label="操作快照" @keydown.esc.stop="emit('close')">
      <header class="sg-snap__head">
        <h3>操作快照</h3>
        <button type="button" class="sg-snap__close" aria-label="关闭快照面板" @click="emit('close')">×</button>
      </header>
      <p class="sg-snap__hint">中间插入、重排、删除已写场、改向前会自动留下操作前的图与正文。恢复前会先保护当前状态。</p>
      <form class="sg-snap__new" @submit.prevent="emit('create', 'redirect', label.trim())">
        <input v-model="label" class="sg-input" placeholder="给当前状态起个名字（可空）" maxlength="60" />
        <button type="submit" class="btn-secondary btn-ghost" :disabled="busy || !chapterId">先存一份</button>
      </form>
      <ul class="sg-snap__list">
        <li v-for="s in snapshots" :key="s.id">
          <div class="sg-snap__row">
            <span class="sg-snap__reason">{{ s.reason_label }}</span>
            <span class="sg-snap__time">{{ relativeTime(s.created_at) }}</span>
          </div>
          <p v-if="s.label" class="sg-snap__label">{{ s.label }}</p>
          <p v-if="s.restored_at" class="sg-snap__restored">已恢复过 · {{ relativeTime(s.restored_at) }}</p>
          <div v-if="confirmFor === s.id" class="sg-snap__confirm" role="alert">
            <span>恢复到这份快照？当前的图与正文会先另存一份。</span>
            <button type="button" class="btn-secondary btn-ghost" :disabled="busy" @click="emit('restore', s.id)">确认恢复</button>
            <button type="button" class="sg-link" @click="confirmFor = null">取消</button>
          </div>
          <button v-else type="button" class="sg-link" :disabled="busy || !!s.restored_at" @click="confirmFor = s.id">恢复</button>
        </li>
        <li v-if="!snapshots.length" class="sg-snap__empty">还没有快照。</li>
      </ul>
    </aside>
  </transition>
</template>

<style scoped>
.sg-snap {
  position: absolute; top: 0; right: 0; bottom: 0; width: 320px; z-index: 22;
  display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3);
  background: var(--surface-panel); border-left: 1px solid var(--line); box-shadow: -12px 0 32px rgba(3,10,22,.18);
}
.sg-snap__head { display: flex; justify-content: space-between; align-items: center; }
.sg-snap__head h3 { margin: 0; font-size: var(--text-base); }
.sg-snap__close { font-size: var(--text-xl); background: none; border: 0; color: var(--text-muted); cursor: pointer; }
.sg-snap__hint { margin: 0; font-size: var(--text-xs); color: var(--text-muted); line-height: 1.6; }
.sg-snap__new { display: flex; gap: var(--space-1); }
.sg-input { flex: 1; font: inherit; font-size: var(--text-sm); padding: 5px 8px; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-card); color: var(--text-primary); }
.sg-snap__list { list-style: none; margin: 0; padding: 0; flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: var(--space-2); }
.sg-snap__list li { padding: var(--space-2); border: 1px solid var(--line-faint); border-radius: var(--radius-md); display: flex; flex-direction: column; gap: 2px; }
.sg-snap__row { display: flex; justify-content: space-between; font-size: var(--text-sm); }
.sg-snap__reason { font-weight: 600; }
.sg-snap__time, .sg-snap__restored { font-size: var(--text-xs); color: var(--text-muted); }
.sg-snap__label { margin: 0; font-size: var(--text-xs); color: var(--text-secondary); }
.sg-snap__confirm { display: flex; flex-wrap: wrap; gap: var(--space-1); align-items: center; font-size: var(--text-xs); color: var(--warn); }
.sg-snap__empty { font-size: var(--text-sm); color: var(--text-muted); border: 0 !important; }
.sg-link { font: inherit; font-size: var(--text-xs); background: none; border: 0; padding: 2px 6px; color: var(--accent-600); cursor: pointer; align-self: flex-start; }
.sg-link:disabled { color: var(--text-faint); cursor: default; }
.sg-snap-enter-active, .sg-snap-leave-active { transition: transform var(--dur-2) var(--ease-out), opacity var(--dur-2) var(--ease-out); }
.sg-snap-enter-from, .sg-snap-leave-to { transform: translateX(12px); opacity: 0; }
</style>
