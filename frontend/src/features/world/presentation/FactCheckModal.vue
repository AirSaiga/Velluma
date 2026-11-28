<script setup lang="ts">
/**
 * 事实检查结果弹窗（可校验叙事事实层 MVP，docs/next-phase/17-verifiable-narrative-facts-mvp.md §7）。
 *
 * 纯展示：状态与报告全部来自 props；关闭 / 重试 / 定位事件只上抛 emit——不碰 API、
 * 不自动修复、不提供「一键修正」。加载、失败、空态、无冲突、冲突列表五种局面都在
 * 这里，界面只说作者语言（不出现 payload / 边 / 图 / 环这类工程词）。
 * 关联事件：已载入的正式事件渲染成按钮（容器经 WorldFocus 定位），其余只显示稳定
 * 标题的纯文本，不假装可点击。按需挂载的低频弹窗，不是常驻仪表盘。
 */
import { computed } from 'vue'
import ModalShell from '../../../components/ModalShell.vue'
import type {
  WorldFactCheckResult,
  WorldFactEventRef,
  WorldFactFinding,
} from '../../../services/api/domain/world.api'
import {
  factCheckCoverageNote,
  factCheckEventLabel,
  factCheckEventsById,
  factCheckHeadline,
  factCheckOutcome,
  factCheckSkippedNote,
  factFindingKindLabel,
  findingEventLinks,
  findingKey,
  type FactCheckEventLink,
} from '../engine/factCheck'

const props = withDefaults(
  defineProps<{
    status: 'idle' | 'loading' | 'error' | 'done'
    result?: WorldFactCheckResult | null
    errorMessage?: string
    /** 当前已载入的正式事件 id：只有这些才能定位到地图与时间轴 */
    loadedEventIds?: readonly string[]
  }>(),
  { result: null, errorMessage: '', loadedEventIds: () => [] },
)

const emit = defineEmits<{ close: []; retry: []; 'locate-event': [eventId: string] }>()

const report = computed<WorldFactCheckResult | null>(() => props.result ?? null)
const outcome = computed(() => (report.value ? factCheckOutcome(report.value) : 'nothing'))
// 报告缺席（理论上 done 必有报告）按「没有可核对的内容」诚实呈现，不显示空白标题
const headline = computed(() => (report.value ? factCheckHeadline(report.value) : '没有可核对的记录'))
const coverageNote = computed(() => (report.value ? factCheckCoverageNote(report.value) : ''))
const skippedNote = computed(() => (report.value ? factCheckSkippedNote(report.value) : ''))
const eventsById = computed(
  () => (report.value ? factCheckEventsById(report.value) : new Map<string, WorldFactEventRef>()),
)
const loaded = computed(() => new Set(props.loadedEventIds))

function linksFor(finding: WorldFactFinding): FactCheckEventLink[] {
  return findingEventLinks(finding, eventsById.value, loaded.value)
}
function labelOf(link: FactCheckEventLink): string {
  return factCheckEventLabel(link.event)
}
function keyOf(finding: WorldFactFinding, index: number): string {
  return findingKey(finding, index)
}
</script>

<template>
  <ModalShell
    title="事实检查"
    subtitle="只核对你已确认的世界记录：引用、先后顺序与生死。不读正文，也不会改动任何资料。"
    width="600px"
    @close="emit('close')"
  >
    <div class="fc-body">
      <p v-if="status === 'loading' || status === 'idle'" class="fc-loading" role="status" aria-live="polite">正在核对世界记录…</p>

      <template v-else-if="status === 'error'">
        <p class="fc-headline is-conflict" role="status" aria-live="polite">事实检查没能完成</p>
        <p class="fc-note">这次没有拿到结果，不代表有或没有冲突。可以重试一次。</p>
        <p class="fc-error-detail">{{ errorMessage || '未知错误' }}</p>
      </template>

      <template v-else-if="outcome === 'nothing'">
        <p class="fc-headline" role="status" aria-live="polite">{{ headline }}</p>
        <p class="fc-note">{{ coverageNote }}</p>
      </template>

      <template v-else>
        <p class="fc-headline" :class="{ 'is-conflict': outcome === 'conflicts' }" role="status" aria-live="polite">{{ headline }}</p>
        <p class="fc-note">{{ coverageNote }}<template v-if="skippedNote"> {{ skippedNote }}</template></p>

        <ol v-if="outcome === 'conflicts' && report" class="fc-list">
          <li v-for="(finding, index) in report.findings" :key="keyOf(finding, index)" class="fc-item">
            <div class="fc-item-head">
              <span class="fc-kind">{{ factFindingKindLabel(finding.kind) }}</span>
              <span class="fc-index">第 {{ index + 1 }} 处</span>
            </div>
            <p class="fc-message">{{ finding.message }}</p>
            <div v-if="linksFor(finding).length" class="fc-events">
              <template v-for="link in linksFor(finding)" :key="link.event.id">
                <button
                  v-if="link.locatable"
                  type="button"
                  class="fc-event"
                  title="在地图与时间轴上定位这条事件"
                  @click="emit('locate-event', link.event.id)"
                >
                  {{ labelOf(link) }}
                </button>
                <span v-else class="fc-event is-static" title="这条记录不在当前账上，只显示标题">
                  {{ labelOf(link) }}
                </span>
              </template>
            </div>
          </li>
        </ol>
      </template>
    </div>

    <template #footer>
      <button v-if="status === 'error'" type="button" class="fc-btn" @click="emit('retry')">重试</button>
      <button type="button" class="fc-btn" @click="emit('close')">关闭</button>
    </template>
  </ModalShell>
</template>

<style scoped>
.fc-body {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.fc-loading,
.fc-note {
  margin: 0;
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-muted);
}
.fc-headline {
  margin: 0;
  font-family: var(--font-heading);
  font-size: var(--text-lg);
  line-height: var(--lh-tight);
  font-weight: 600;
  color: var(--text-primary);
}
.fc-headline.is-conflict {
  color: var(--danger);
}
.fc-error-detail {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-panel);
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
.fc-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}
.fc-item {
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line-faint);
  border-left: 3px solid var(--danger);
  border-radius: var(--radius-md);
  background: var(--surface-panel);
}
.fc-item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}
.fc-kind {
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
  font-weight: 600;
  color: var(--danger);
}
.fc-index {
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
  color: var(--text-muted);
}
.fc-message {
  margin: var(--space-1) 0 0;
  font-size: var(--text-md);
  line-height: var(--lh-normal);
  color: var(--text-primary);
}
.fc-events {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-2);
}
.fc-event {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
  font-variant-numeric: tabular-nums; /* 时间文字用正文字体 + 等宽数字，不用等宽字体 */
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out),
    background-color var(--dur-1) var(--ease-out);
}
.fc-event:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
}
.fc-event:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.fc-event.is-static {
  border-color: transparent;
  background: var(--state-hover);
  color: var(--text-muted);
  cursor: default;
}
.fc-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 16px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-family: inherit;
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out),
    color var(--dur-1) var(--ease-out);
}
.fc-btn:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
}
.fc-btn:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
</style>
