/**
 * 故事画布 engine：布局与连线几何（纯函数；测试对拍面）。
 *
 * 契约（设计 02 §3 / §5）：
 * - 默认构图「过去—现在—下一步」：正式路径横向排开，当前场在视野中心附近；
 *   候选分支排在其出发场下方；已放弃分支默认折叠；
 * - 作者拖动只改摆放（pos_x/pos_y），不改阅读顺序；
 * - 连线少而有意义：正式顺序实线、候选分支虚线、并行线带标记、参照关联点线；
 * - 视口：平移/缩放是视图变换，不触发模型请求。
 */
import type { GraphPayload, StoryEdge, StoryNode } from '../../../services/api/domain/storyGraph.api'

export const CARD_W = 272
export const CARD_H = 132
export const GAP_X = 64
export const ROW_Y = 96
export const BRANCH_ROW_GAP = 176
export const BRANCH_GAP_X = 24

export interface Point {
  x: number
  y: number
}

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export interface Viewport {
  x: number
  y: number
  zoom: number
}

export const MIN_ZOOM = 0.4
export const MAX_ZOOM = 1.6

/** 正式路径节点默认位置（横向一排，从左到右） */
export function pathPositions(pathIds: string[]): Record<string, Point> {
  const out: Record<string, Point> = {}
  pathIds.forEach((id, i) => {
    out[id] = { x: 32 + i * (CARD_W + GAP_X), y: ROW_Y }
  })
  return out
}

/**
 * 候选分支默认位置：排在出发场下方一行；同组多张横向挤紧（宽度不足则叠到再下一行）。
 * 未接线建议排在最左下。
 */
export function proposalPositions(
  groups: Array<{ from: StoryNode | null; nodes: StoryNode[]; orphan?: boolean }>,
  pathPos: Record<string, Point>,
): Record<string, Point> {
  const out: Record<string, Point> = {}
  const perRow = Math.max(1, Math.floor((CARD_W + GAP_X) / (CARD_W + BRANCH_GAP_X)))
  const usedRows = new Map<string, number>()
  for (const g of groups) {
    const key = g.orphan ? '__orphan' : (g.from?.id ?? '__root')
    const anchor = g.from && pathPos[g.from.id] ? pathPos[g.from.id] : { x: 32, y: ROW_Y }
    const rowBase = (usedRows.get(key) ?? (g.orphan ? 2 : 1))
    g.nodes.forEach((n, i) => {
      const row = rowBase + Math.floor(i / perRow)
      out[n.id] = { x: anchor.x + (i % perRow) * (CARD_W + BRANCH_GAP_X), y: ROW_Y + row * BRANCH_ROW_GAP }
    })
    usedRows.set(key, rowBase + Math.ceil(g.nodes.length / perRow))
  }
  return out
}

/** 合并：服务端已保存的摆放优先，缺失的用默认位置补齐 */
export function mergePositions(
  saved: Record<string, [number, number]> | undefined,
  defaults: Record<string, Point>,
): Record<string, Point> {
  const out: Record<string, Point> = { ...defaults }
  for (const [id, xy] of Object.entries(saved ?? {})) {
    if (Array.isArray(xy) && xy.length === 2 && Number.isFinite(xy[0]) && Number.isFinite(xy[1])) {
      out[id] = { x: xy[0], y: xy[1] }
    }
  }
  return out
}

/** 从 view_state.positions 读出已保存摆放 */
export function savedPositions(payload: GraphPayload | null): Record<string, [number, number]> {
  const pos = payload?.graph.view_state?.positions
  return pos && typeof pos === 'object' ? (pos as Record<string, [number, number]>) : {}
}

export function clampZoom(z: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, z))
}

/** 以屏幕点为中心缩放：保持该点下的画布坐标不变 */
export function zoomAt(view: Viewport, screen: Point, nextZoom: number): Viewport {
  const z = clampZoom(nextZoom)
  const canvasX = (screen.x - view.x) / view.zoom
  const canvasY = (screen.y - view.y) / view.zoom
  return { zoom: z, x: screen.x - canvasX * z, y: screen.y - canvasY * z }
}

/** 画布坐标 ↔ 屏幕坐标 */
export function toScreen(view: Viewport, p: Point): Point {
  return { x: p.x * view.zoom + view.x, y: p.y * view.zoom + view.y }
}

export function toCanvas(view: Viewport, p: Point): Point {
  return { x: (p.x - view.x) / view.zoom, y: (p.y - view.y) / view.zoom }
}

/** 全图取景：让一组矩形适配视口（留边距）；宽高为 0 时返回原视口 */
export function fitRects(rects: Rect[], viewportW: number, viewportH: number, padding = 48): Viewport {
  if (!rects.length || viewportW <= 0 || viewportH <= 0) return { x: 0, y: 0, zoom: 1 }
  const minX = Math.min(...rects.map((r) => r.x))
  const minY = Math.min(...rects.map((r) => r.y))
  const maxX = Math.max(...rects.map((r) => r.x + r.w))
  const maxY = Math.max(...rects.map((r) => r.y + r.h))
  const w = maxX - minX
  const h = maxY - minY
  const zoom = clampZoom(Math.min((viewportW - padding * 2) / Math.max(1, w), (viewportH - padding * 2) / Math.max(1, h), 1))
  const x = (viewportW - w * zoom) / 2 - minX * zoom
  const y = (viewportH - h * zoom) / 2 - minY * zoom
  return { x, y, zoom }
}

/** 回到当前位置：让当前节点卡片居中（缩放不超过 1） */
export function centerOn(rect: Rect, viewportW: number, viewportH: number, zoom = 1): Viewport {
  const z = clampZoom(zoom)
  return {
    zoom: z,
    x: viewportW / 2 - (rect.x + rect.w / 2) * z,
    y: viewportH / 2 - (rect.y + rect.h / 2) * z,
  }
}

/** 连线端点：从源卡右边中点到目标卡左边中点（倒退时取上下边） */
export function edgeEndpoints(a: Rect, b: Rect): { from: Point; to: Point; backward: boolean } {
  const backward = b.x + b.w < a.x
  if (backward) {
    return { from: { x: a.x + a.w / 2, y: a.y + a.h }, to: { x: b.x + b.w / 2, y: b.y }, backward }
  }
  return { from: { x: a.x + a.w, y: a.y + a.h / 2 }, to: { x: b.x, y: b.y + b.h / 2 }, backward }
}

/** 三次贝塞尔路径（正式顺序清晰细线；倒退连线绕下方） */
export function edgePath(a: Rect, b: Rect): { d: string; backward: boolean } {
  const { from, to, backward } = edgeEndpoints(a, b)
  if (backward) {
    const dip = Math.max(a.y + a.h, b.y) + 56
    return {
      backward,
      d: `M ${from.x} ${from.y} C ${from.x} ${dip}, ${to.x} ${dip}, ${to.x} ${to.y}`,
    }
  }
  const dx = Math.max(24, (to.x - from.x) / 2)
  return {
    backward,
    d: `M ${from.x} ${from.y} C ${from.x + dx} ${from.y}, ${to.x - dx} ${to.y}, ${to.x} ${to.y}`,
  }
}

export type EdgeStyle = 'solid' | 'dashed' | 'parallel' | 'dotted' | 'muted'

/** 连线形态：正式=实线；候选=虚线；并行=实线带标记；参照=点线；非活跃=弱化 */
export function edgeStyleOf(edge: StoryEdge): EdgeStyle {
  const active = edge.direction_state === 'approved'
  if (edge.direction_state === 'discarded' || edge.direction_state === 'superseded') return 'muted'
  if (edge.kind === 'reference') return 'dotted'
  if (edge.kind === 'parallel') return active ? 'parallel' : 'dashed'
  return active ? 'solid' : 'dashed'
}

export function edgeLabel(edge: StoryEdge): string {
  if (edge.kind === 'reference') return '呼应'
  if (edge.kind === 'parallel') return '与此同时'
  return edge.direction_state === 'approved' ? '接着发生' : '可能这样走'
}

export function rectOf(p: Point, w = CARD_W, h = CARD_H): Rect {
  return { x: p.x, y: p.y, w, h }
}

/** 自动整理（只调整视图摆放，不重排正文）：按路径重算默认位置并保留候选分组 */
export function tidyPositions(
  pathIds: string[],
  groups: Array<{ from: StoryNode | null; nodes: StoryNode[]; orphan?: boolean }>,
): Record<string, Point> {
  const pathPos = pathPositions(pathIds)
  return { ...pathPos, ...proposalPositions(groups, pathPos) }
}
