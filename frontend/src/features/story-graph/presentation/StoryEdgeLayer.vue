<script setup lang="ts">
/**
 * 连线层（presentation）：SVG 画在卡片下方，只画当前章相关的 sequence/parallel/
 * reference 边。形态（设计 02 §5.1）：正式顺序 = 清晰细实线；候选分支 = 虚线；
 * 并行 = 实线带「∥」标记；参照 = 点线（默认隐藏，开启后显示）；选中节点时直接
 * 前后关系增强、其余降对比但不消失。
 */
import { computed } from 'vue'
import type { StoryEdge } from '../../../services/api/domain/storyGraph.api'
import { edgeLabel, edgePath, edgeStyleOf, rectOf, type Point } from '../engine/layout'

export interface EdgeView {
  edge: StoryEdge
  d: string
  style: ReturnType<typeof edgeStyleOf>
  label: string
  fromId: string
  toId: string
  related: boolean
  markerPos: Point | null
}

const props = defineProps<{
  edges: StoryEdge[]
  positions: Record<string, Point>
  visibleIds: Set<string>
  selectedId: string | null
  showReference?: boolean
  cardW?: number
  cardH?: number
}>()

const views = computed<EdgeView[]>(() => {
  const out: EdgeView[] = []
  for (const e of props.edges) {
    if (!props.visibleIds.has(e.source_node_id) || !props.visibleIds.has(e.target_node_id)) continue
    const style = edgeStyleOf(e)
    if (style === 'dotted' && !props.showReference) continue
    const a = props.positions[e.source_node_id]
    const b = props.positions[e.target_node_id]
    if (!a || !b) continue
    const { d } = edgePath(rectOf(a, props.cardW, props.cardH), rectOf(b, props.cardW, props.cardH))
    const related = !!props.selectedId && (e.source_node_id === props.selectedId || e.target_node_id === props.selectedId)
    const markerPos = style === 'parallel' ? { x: (a.x + b.x) / 2, y: Math.min(a.y, b.y) + (props.cardH ?? 132) / 2 } : null
    out.push({ edge: e, d, style, label: edgeLabel(e), fromId: e.source_node_id, toId: e.target_node_id, related, markerPos })
  }
  return out
})

const bounds = computed(() => {
  let maxX = 0
  let maxY = 0
  for (const p of Object.values(props.positions)) {
    maxX = Math.max(maxX, p.x)
    maxY = Math.max(maxY, p.y)
  }
  return { w: maxX + (props.cardW ?? 272) * 2 + 200, h: maxY + (props.cardH ?? 132) * 2 + 200 }
})
</script>

<template>
  <svg class="sg-edges" :width="bounds.w" :height="bounds.h" aria-hidden="true">
    <defs>
      <marker id="sg-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" class="sg-edges__arrow" />
      </marker>
      <marker id="sg-arrow-muted" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" class="sg-edges__arrow sg-edges__arrow--muted" />
      </marker>
    </defs>
    <g v-for="v in views" :key="v.edge.id" :class="['sg-edges__g', `sg-edges__g--${v.style}`, { 'sg-edges__g--related': v.related, 'sg-edges__g--dim': selectedId && !v.related }]">
      <path :d="v.d" class="sg-edges__hit" />
      <path :d="v.d" class="sg-edges__line" :marker-end="v.style === 'muted' ? 'url(#sg-arrow-muted)' : 'url(#sg-arrow)'" />
      <text v-if="v.style === 'parallel' && v.markerPos" :x="v.markerPos.x" :y="v.markerPos.y - 6" class="sg-edges__mark">与此同时</text>
      <text v-if="v.related" class="sg-edges__label" :x="positions[v.fromId].x + (cardW ?? 272) + 4" :y="positions[v.fromId].y - 10">{{ v.label }}</text>
    </g>
  </svg>
</template>

<style scoped>
.sg-edges {
  position: absolute;
  left: 0;
  top: 0;
  overflow: visible;
  pointer-events: none;
}
.sg-edges__hit {
  fill: none;
  stroke: transparent;
  stroke-width: 14;
  pointer-events: stroke;
}
.sg-edges__line {
  fill: none;
  stroke: var(--line-strong);
  stroke-width: 1.5;
}
.sg-edges__arrow { fill: var(--line-strong); }
.sg-edges__arrow--muted { fill: var(--line-faint); }
.sg-edges__g--dashed .sg-edges__line { stroke-dasharray: 6 5; stroke: var(--text-muted); }
.sg-edges__g--dotted .sg-edges__line { stroke-dasharray: 2 4; stroke: var(--text-faint); }
.sg-edges__g--parallel .sg-edges__line { stroke: var(--accent-500); stroke-width: 2; }
.sg-edges__g--muted { opacity: 0.35; }
.sg-edges__g--related .sg-edges__line { stroke: var(--accent-500); stroke-width: 2; }
.sg-edges__g--dim { opacity: 0.45; }
.sg-edges__label,
.sg-edges__mark {
  font-size: 12px;
  fill: var(--text-muted);
}
.sg-edges__mark { fill: var(--accent-600); font-weight: 600; }
</style>
