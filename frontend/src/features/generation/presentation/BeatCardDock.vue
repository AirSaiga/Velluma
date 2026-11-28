<script setup lang="ts">
/**
 * NLE-ADF 走向卡舱（Beat Card Dock）——段落级连写的方向选择器。
 *
 * Ctrl+Space（或卡片舱「多写几段」按钮）唤起，光标处竖排弹出：
 * 2-3 张走向卡（后端层 3 推测的一句话剧情走向）+ 末项「自由发挥」。
 * 数字键 1~4 / 点击选定 → 立即触发 burst 连写（幽灵草稿形态，Enter 收 / Esc 蒸发）。
 *
 * 与卡片舱的分工：卡片舱管句级（镜头碎片），走向卡舱管段落级（剧情走向）。
 */
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { beatDockVisible, beatDockPos, beatCards } from '../composables/useBeatDock'
import { computeCursorDockPos } from '../composables/useSparkDock'
import { spine, flashAnchor } from '../../workspace/composables/useChapterSpine'
import { useFloatingLayer } from '../../../composables/useFloatingLayer'

// 谋篇锚点小签（P1.4 M2）：由 serves_anchor id 查当前脉络的锚点文本（无脉络/已删=空）
function anchorText(id: string): string {
  const a = (spine.value?.anchors || []).find((x) => x.id === id && x.status !== 'dropped')
  return a?.text || ''
}
import type { DirectionCard } from '../../../services/api/domain/adaptive.api'

const emit = defineEmits<{
  /** 选定走向卡（null = 自由发挥） */
  pick: [card: DirectionCard | null]
}>()

// ---- 浮层几何（M6A §1：不再直接用未钳位 beatDockPos）----
// 实际 DOM 尺寸经 ResizeObserver 测量；锚每次重算取光标实况（scroll/resize 时
// 卡舱跟着光标走，而不是停在打开瞬间的旧坐标）；钳位/翻转/maxHeight 由
// useFloatingLayer（shared/utils/floatGeometry 纯函数）承担。
const dockRef = ref<HTMLElement | null>(null)
const dockSize = ref({ width: 420, height: 200 })
let dockResizeObserver: ResizeObserver | null = null

const { pos, maxHeight, recalc } = useFloatingLayer({
  open: beatDockVisible,
  anchor: () => {
    // 优先取光标实况（编辑器滚动后仍贴光标）；取不到（如句柄失效）退回
    // 打开瞬间写入的 beatDockPos。锚点上提 gap，配合 prefer='below' 复原
    // 原 top = 光标下缘 + 8 的语义。
    const live = computeCursorDockPos()
    const p = live ?? beatDockPos.value
    return { x: p.left, y: Math.max(0, p.top - 8) }
  },
  size: dockSize,
  placement: { prefer: 'below', flip: true, align: 'start', gap: 8, margin: 8 },
})

watch(beatDockVisible, async (open) => {
  dockResizeObserver?.disconnect()
  dockResizeObserver = null
  if (!open) return
  await nextTick()
  const el = dockRef.value
  if (!el) return
  dockSize.value = { width: el.offsetWidth, height: el.offsetHeight }
  recalc()
  if (typeof ResizeObserver === 'undefined') return
  dockResizeObserver = new ResizeObserver((entries) => {
    const last = entries[entries.length - 1]?.contentRect
    if (last) dockSize.value = { width: last.width, height: last.height }
    recalc()
  })
  dockResizeObserver.observe(el)
})

onBeforeUnmount(() => {
  dockResizeObserver?.disconnect()
  dockResizeObserver = null
})

function onPick(card: DirectionCard | null) {
  emit('pick', card)
}
</script>

<template>
  <Teleport to="body">
    <Transition name="beat-dock">
      <div
        v-if="beatDockVisible"
        ref="dockRef"
        class="beat-dock elev-2"
        :style="{
          top: pos.top + 'px',
          left: pos.left + 'px',
          maxHeight: maxHeight !== null ? maxHeight + 'px' : undefined,
        }"
        @mousedown.prevent
      >
        <div class="beat-dock__title">接下来几段往哪写？</div>

        <button
          v-for="(card, i) in beatCards"
          :key="i"
          class="beat-dock__card"
          :class="{ 'beat-dock__card--branch': card.is_branch }"
          @click="onPick(card)"
        >
          <span class="beat-dock__num">{{ i + 1 }}</span>
          <span class="beat-dock__body">
            <span class="beat-dock__event">
              <span v-if="card.is_branch" class="beat-dock__branch-mark" title="这个情节你留了几种可能的发展——选一张卡就按它写">⚡</span>
              {{ card.event }}
              <!-- 地图来源小签（W5 桥：世界沙盘喂的卡——让某组相遇发生/错开） -->
              <span
                v-if="card.from_encounter"
                class="beat-dock__anchor-tag beat-dock__anchor-tag--map"
                title="来自世界页地图：同在一处的角色，可能撞出戏"
              >🗺</span>
              <!-- 谋篇锚点小签（P1.4 M2 §3.3）：这条建议服务于作者的哪个锚点——可追溯 -->
              <span
                v-if="card.serves_anchor && anchorText(card.serves_anchor)"
                class="beat-dock__anchor-tag"
                :title="'这条建议帮你写到：' + anchorText(card.serves_anchor)"
                @click.stop="flashAnchor(card.serves_anchor)"
              >⚑ {{ anchorText(card.serves_anchor) }}</span>
            </span>
            <span v-if="card.anchors?.length" class="beat-dock__anchors">
              涉及：{{ card.anchors.join('、') }}
            </span>
          </span>
        </button>

        <!-- 末项固定：自由发挥（不指定走向，顺语气连写） -->
        <button class="beat-dock__card beat-dock__card--free" @click="onPick(null)">
          <span class="beat-dock__num">{{ beatCards.length + 1 }}</span>
          <span class="beat-dock__body">
            <span class="beat-dock__event">✍ 自由发挥</span>
            <span class="beat-dock__anchors">顺着现在的语气往下写</span>
          </span>
        </button>

        <div class="beat-dock__hint">按数字键选 · Esc 关闭 · 打字即收起（当作没问过）</div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
/* 磨砂玻璃浮窗（与 Spark Dock 同族，Cyber-Parchment Dark 双主题自适应） */
.beat-dock {
  position: fixed;
  z-index: var(--z-dock); /* 归表：卡舱带（原 90 表外值） */
  width: min(420px, 80vw);
  border-radius: var(--radius-md);
  background: var(--bg-canvas);
  padding: 8px;
  user-select: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  /* M6A：视口不足时按 useFloatingLayer 给的 maxHeight 截断，卡列表内部滚动 */
  overflow-y: auto;
  overscroll-behavior: contain;
}

:root.dark .beat-dock {
  background: color-mix(in srgb, var(--bg-elevated) 92%, transparent);
  backdrop-filter: blur(8px);
  box-shadow: var(--elev-3-shadow);
}

.beat-dock__title {
  font-size: var(--text-xs);
  color: var(--text-muted);
  padding: 2px 6px;
}

.beat-dock__card {
  display: flex;
  flex-shrink: 0; /* 卡舱内部滚动时卡片不压缩变形 */
  align-items: flex-start;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}

.beat-dock__card:hover {
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  border-color: color-mix(in srgb, var(--accent-500) 30%, transparent);
}

/* 作者声明岔路（P1.4 M3）：硬提示——朱色描边+浅底，视觉权重区别日常柔性建议 */
.beat-dock__card--branch {
  border-color: var(--cinnabar-bright);
  background: color-mix(in srgb, var(--cinnabar-bright) 8%, transparent);
}
.beat-dock__card--branch:hover {
  background: color-mix(in srgb, var(--cinnabar-bright) 16%, transparent);
  border-color: var(--cinnabar-bright);
}
.beat-dock__branch-mark {
  color: var(--cinnabar-bright);
  font-size: var(--text-xs);
  margin-right: 2px;
}
/* 谋篇锚点小签（P1.4 M2）：这条建议服务于哪个锚点 */
.beat-dock__anchor-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border: 1px solid var(--accent-400);
  border-radius: 999px;
  font-size: var(--text-xs);
  color: var(--accent-500);
  cursor: pointer;
  vertical-align: middle;
}
.beat-dock__anchor-tag--map {
  border-color: var(--truth-open); /* 地图小签墨绿 → 三态公开绿档 */
  color: var(--truth-open);
  cursor: default;
}

.beat-dock__card--free {
  border-top: 1px dashed var(--border-color);
  border-radius: 0 0 8px 8px;
}

.beat-dock__num {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
  margin-top: 1px;
  border-radius: var(--radius-xs);
  background: var(--state-hover);
  color: var(--text-muted);
  font-size: var(--text-xs);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.beat-dock__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.beat-dock__event {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-primary);
  word-break: break-word;
}

.beat-dock__anchors {
  font-size: var(--text-xs);
  color: var(--text-muted);
}

.beat-dock__hint {
  font-size: var(--text-xs);
  color: var(--text-muted);
  padding: 2px 6px 0;
}

/* 淡入下滑（150ms，与 Spark Dock 一致） */
.beat-dock-enter-active {
  transition: opacity var(--dur-2) var(--ease-out), transform var(--dur-2) var(--ease-out);
}
.beat-dock-leave-active {
  transition: opacity var(--dur-1) var(--ease-out), transform var(--dur-1) var(--ease-out);
}
.beat-dock-enter-from,
.beat-dock-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
</style>
