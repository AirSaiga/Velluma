<script setup lang="ts">
/**
 * 模型服务双卡总览（presentation）：写作模型 / 分析模型各一张卡，永远说真话——
 * 模型名、服务厂商、配置状态、Key 状态、未保存修改、最近一次测试结论与原因。
 * 点卡切换当前编辑对象（容器持有 activeRole）；卡上不出现「有模型名 = 可用」的误导。
 */
import Icon from '../Icon.vue'
import type { SlotStatus, ProfileRole } from './modelSlotStatus'

defineProps<{
  slots: SlotStatus[]
  activeRole: ProfileRole
  testing: boolean
  /** 服务端合并原文（上次测试），按需展开，不再做页脚结果墙 */
  rawMessage: string
}>()
const emit = defineEmits<{ (e: 'select', role: ProfileRole): void }>()

const TEST_ICON: Record<SlotStatus['testState'], string> = {
  none: 'minus',
  untested: 'question-mark-circle',
  passed: 'check-circle',
  failed: 'x-circle',
  stale: 'arrow-path',
}
</script>

<template>
  <section class="slot-overview" aria-label="模型服务总览">
    <div class="slot-overview__cards" role="tablist" aria-label="模型槽位（点击切换编辑对象）">
      <button
        v-for="s in slots"
        :key="s.role"
        type="button"
        role="tab"
        class="slot-card"
        :class="[`slot-card--${s.testState}`, { active: s.role === activeRole, 'is-dirty': s.dirty, 'is-testing': testing }]"
        :aria-selected="s.role === activeRole"
        :aria-label="`${s.label}：${s.modelName}，${s.vendorLabel}，${s.configLabel}，${s.keyLabel}，${s.testLabel}${s.dirty ? '，有未保存修改' : ''}`"
        :data-role="s.role"
        :data-test-state="s.testState"
        @click="emit('select', s.role)"
      >
        <header class="slot-card__head">
          <span class="slot-card__role" :class="s.role"><Icon :name="s.role === 'creative' ? 'pencil' : 'sparkles'" :size="14" /></span>
          <strong>{{ s.label }}</strong>
          <span v-if="s.role === activeRole" class="slot-card__editing">正在编辑</span>
        </header>
        <div class="slot-card__model" :class="{ placeholder: !s.modelName || s.modelName.startsWith('（') }" :title="s.modelName">{{ s.modelName }}</div>
        <div class="slot-card__vendor">{{ s.vendorLabel }}</div>
        <ul class="slot-card__chips" aria-label="状态">
          <li class="chip" :class="`chip--${s.configState}`">{{ s.configLabel }}</li>
          <li class="chip" :class="s.keyReady ? 'chip--ok' : 'chip--muted'" :title="s.keyLabel">{{ s.keyLabel }}</li>
          <li class="chip chip--test" :class="`chip--${s.testState}`">
            <Icon :name="TEST_ICON[s.testState]" :size="12" :class="{ 'spin spin-reduced': testing }" />
            {{ testing ? '测试中…' : s.testLabel }}
          </li>
          <li v-if="s.dirty" class="chip chip--dirty">有未保存修改</li>
        </ul>
        <p v-if="s.testDetail" class="slot-card__detail" :class="`slot-card__detail--${s.testState}`">{{ s.testDetail }}</p>
      </button>
    </div>
    <details v-if="rawMessage" class="slot-overview__raw">
      <summary>查看上次测试的服务返回信息</summary>
      <p>{{ rawMessage }}</p>
    </details>
  </section>
</template>

<style scoped>
.slot-overview { display: grid; gap: 10px; margin-bottom: 16px; }
.slot-overview__cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.slot-card { display: flex; flex-direction: column; gap: 7px; min-width: 0; padding: 13px 14px 12px; border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--surface-card); color: var(--text-primary); font-family: inherit; text-align: left; cursor: pointer; transition: border-color var(--dur-2) var(--ease-out), background var(--dur-2) var(--ease-out), box-shadow var(--dur-2) var(--ease-out); }
.slot-card:hover { border-color: var(--hover-line); }
.slot-card:focus-visible { outline: none; box-shadow: var(--ring-strong); }
.slot-card.active { border-color: color-mix(in srgb, var(--accent-500) 55%, transparent); background: color-mix(in srgb, var(--accent-500) 5%, var(--surface-card)); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent-500) 22%, transparent); }
.slot-card__head { display: flex; align-items: center; gap: 8px; color: var(--text-secondary); font-size: var(--text-xs); }
.slot-card__role { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: var(--radius-sm); background: var(--surface-panel); color: var(--text-muted); }
.slot-card.active .slot-card__role { background: color-mix(in srgb, var(--accent-500) 14%, transparent); color: var(--accent-500); }
.slot-card__head strong { font-size: var(--text-sm); font-weight: 650; color: var(--text-primary); }
.slot-card__editing { margin-left: auto; padding: 2px 7px; border-radius: var(--radius-pill); background: color-mix(in srgb, var(--accent-500) 14%, transparent); color: var(--accent-500); font-size: var(--text-xs); font-weight: 600; }
.slot-card__model { overflow: hidden; font-family: var(--font-heading); font-size: var(--text-lg); font-weight: 650; letter-spacing: -.01em; text-overflow: ellipsis; white-space: nowrap; }
.slot-card__model.placeholder { color: var(--text-muted); font-family: inherit; font-size: var(--text-md); font-weight: 500; }
.slot-card__vendor { overflow: hidden; color: var(--text-muted); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.slot-card__chips { display: flex; flex-wrap: wrap; gap: 5px; margin: 2px 0 0; padding: 0; list-style: none; }
.chip { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; padding: 3px 8px; border: 1px solid var(--line-faint); border-radius: var(--radius-pill); background: var(--surface-panel); color: var(--text-muted); font-size: var(--text-xs); white-space: nowrap; }
.chip--configured { color: var(--text-secondary); }
.chip--follow { color: var(--accent-500); border-color: color-mix(in srgb, var(--accent-500) 30%, transparent); }
.chip--unconfigured { color: var(--text-muted); border-style: dashed; }
.chip--ok { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 30%, transparent); background: color-mix(in srgb, var(--ok) 6%, transparent); }
.chip--muted { color: var(--text-muted); }
.chip--test.chip--passed { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 35%, transparent); background: color-mix(in srgb, var(--ok) 6%, transparent); }
.chip--test.chip--failed { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 35%, transparent); background: color-mix(in srgb, var(--danger) 6%, transparent); }
.chip--test.chip--stale, .chip--test.chip--untested { color: var(--warn); border-color: color-mix(in srgb, var(--warn) 40%, transparent); background: color-mix(in srgb, var(--warn) 6%, transparent); }
.chip--test.chip--none { color: var(--text-muted); border-style: dashed; }
.chip--dirty { color: var(--warn); border-color: color-mix(in srgb, var(--warn) 45%, transparent); font-weight: 600; }
.slot-card__detail { margin: 0; font-size: var(--text-xs); line-height: 1.55; color: var(--text-muted); }
.slot-card__detail--failed { color: var(--danger); }
.slot-card__detail--stale { color: var(--warn); }
.slot-card__detail--passed { color: var(--ok); }
.slot-overview__raw { color: var(--text-muted); font-size: var(--text-xs); }
.slot-overview__raw summary { cursor: pointer; }
.slot-overview__raw p { margin: 6px 0 0; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-well); line-height: 1.55; word-break: break-word; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@container (max-width: 40rem) {
  .slot-overview__cards { grid-template-columns: 1fr; }
}
</style>
