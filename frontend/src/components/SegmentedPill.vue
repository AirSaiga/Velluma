<script setup lang="ts">
/**
 * SegmentedPill（05-visual-modernization-plan §8.7 共享控件首批）：
 * pill 轨道（--surface-sunken 底 + --radius-lg 全圆角）+ 滑动 thumb
 * （--surface-float + .elev-1；transform/width 过渡 var(--dur-2) var(--ease-out)）。
 * 选中文字 --text-primary（600），未选 --text-secondary。
 *
 * 用法：<SegmentedPill v-model="mode" :options="[{ label, value }]" />
 * thumb 位置由激活按钮的 offsetLeft/offsetWidth 实测——选项文案变化/字体加载
 * 后用 nextTick 重测；窗口 resize 同步跟。
 */
import { onBeforeUnmount, onMounted, ref, watch, nextTick } from 'vue'
const props = defineProps<{
  options: ReadonlyArray<{ label: string; value: string }>
  modelValue: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const trackRef = ref<HTMLElement | null>(null)
const thumbStyle = ref<{ transform: string; width: string }>({
  transform: 'translateX(2px)',
  width: '0px',
})

function measure() {
  const track = trackRef.value
  if (!track) return
  const idx = props.options.findIndex((o) => o.value === props.modelValue)
  // children[0] 是 thumb，按钮从 children[1] 起
  const btn = idx >= 0 ? (track.children[idx + 1] as HTMLElement | undefined) : undefined
  if (!btn) return
  thumbStyle.value = {
    transform: `translateX(${btn.offsetLeft}px)`,
    width: `${btn.offsetWidth}px`,
  }
}

function onResize() {
  measure()
}

/** N1 §3.4：键盘导航（roving tabindex + ←→/Home/End）——可访问性补齐 */
function onKeydown(e: KeyboardEvent, idx: number) {
  const n = props.options.length
  let next = -1
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (idx + 1) % n
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (idx - 1 + n) % n
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = n - 1
  else return
  e.preventDefault()
  const v = props.options[next].value
  emit('update:modelValue', v)
  const btns = trackRef.value?.querySelectorAll('.seg-pill__btn')
  ;(btns?.[next] as HTMLElement | undefined)?.focus()
}

/** M1：ResizeObserver 观察轨道实测尺寸变化（容器伸缩/字体加载/文案变化触发
 *  布局变化都会冒泡到轨道），替代裸 window resize；不支持 RO 的环境回退 window 监听。 */
let ro: ResizeObserver | null = null

onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(() => measure())
    if (trackRef.value) ro.observe(trackRef.value)
  } else {
    window.addEventListener('resize', onResize)
  }
})
watch(() => [props.modelValue, props.options], () => nextTick(measure), { deep: true })
onBeforeUnmount(() => {
  if (ro) {
    ro.disconnect()
    ro = null
  } else {
    window.removeEventListener('resize', onResize)
  }
})
</script>

<template>
  <div ref="trackRef" class="seg-pill" role="radiogroup">
    <span class="seg-pill__thumb elev-1" :style="thumbStyle" aria-hidden="true"></span>
    <button
      v-for="(opt, i) in options"
      :key="opt.value"
      type="button"
      class="seg-pill__btn"
      :class="{ 'is-on': opt.value === modelValue }"
      role="radio"
      :aria-checked="opt.value === modelValue"
      :tabindex="opt.value === modelValue ? 0 : -1"
      @click="emit('update:modelValue', opt.value)"
      @keydown="onKeydown($event, i)"
    >{{ opt.label }}</button>
  </div>
</template>

<style scoped>
.seg-pill {
  position: relative;
  display: inline-flex;
  width: 100%;
  padding: 3px;
  background: var(--surface-sunken);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  box-shadow: var(--well-inset);
}
.seg-pill__thumb {
  position: absolute;
  top: 3px;
  bottom: 3px;
  left: 0;
  border-radius: var(--radius-sm);
  background: linear-gradient(180deg, color-mix(in srgb, var(--accent-500) 9%, var(--surface-float)) 0%, color-mix(in srgb, var(--accent-500) 15%, var(--surface-float)) 100%);
  border: 1px solid color-mix(in srgb, var(--accent-500) 22%, transparent);
  /* transform/width 双过渡，滑动 thumb（§8.7 规格） */
  transition: transform var(--dur-2) var(--ease-out), width var(--dur-2) var(--ease-out);
  pointer-events: none;
}
.seg-pill__btn {
  position: relative;
  z-index: 1;
  flex: 1;
  min-height: calc(var(--control-h-md) - 6px); /* 轨道 32px：padding 2 + 两侧 border 各 1 */
  padding: 0 var(--space-3);
  font-size: var(--text-sm);
  font-family: inherit;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  white-space: nowrap;
  transition: color var(--dur-2) var(--ease-out);
}
.seg-pill__btn:hover {
  color: var(--text-primary);
}
.seg-pill__btn.is-on {
  color: var(--accent-600);
  font-weight: 600;
}
.seg-pill__btn:active {
  color: var(--accent-600);
}
.seg-pill__btn:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
</style>
