/**
 * 故事画布 engine 对拍：默认摆放 / 候选分支摆放 / 合并已保存摆放 / 缩放居中 /
 * 全图取景 / 回到当前位置 / 连线几何与形态。
 */
import { describe, expect, it } from 'vitest'
import type { StoryEdge } from '../../../services/api/domain/storyGraph.api'
import {
  CARD_H,
  CARD_W,
  centerOn,
  edgePath,
  edgeStyleOf,
  fitRects,
  mergePositions,
  pathPositions,
  proposalPositions,
  rectOf,
  savedPositions,
  tidyPositions,
  zoomAt,
} from '../engine/layout'

describe('layout', () => {
  it('正式路径横向排开，候选分支排在出发场下方', () => {
    const pp = pathPositions(['a', 'b', 'c'])
    expect(pp.a).toEqual({ x: 32, y: 96 })
    expect(pp.b.x - pp.a.x).toBe(CARD_W + 64)
    const groups = [
      { from: { id: 'a' } as never, nodes: [{ id: 'p1' } as never, { id: 'p2' } as never, { id: 'p3' } as never] },
      { from: null, nodes: [{ id: 'loose' } as never] },
    ]
    const pos = proposalPositions(groups, pp)
    expect(pos.p1.y).toBeGreaterThan(pp.a.y)
    expect(pos.p2.y).toBeGreaterThan(pos.p1.y) // 一行只放得下 1 张：叠到下一行
    expect(pos.p3.y).toBeGreaterThan(pos.p2.y)
    expect(pos.loose.y).toBeGreaterThan(pp.a.y)
  })

  it('已保存摆放优先，缺失用默认补齐；坏数据忽略', () => {
    const merged = mergePositions({ a: [10, 20], bad: [NaN, 1] as unknown as [number, number] }, { a: { x: 1, y: 2 }, b: { x: 3, y: 4 } })
    expect(merged.a).toEqual({ x: 10, y: 20 })
    expect(merged.b).toEqual({ x: 3, y: 4 })
    expect('bad' in merged).toBe(false)
    expect(savedPositions(null)).toEqual({})
    expect(savedPositions({ graph: { view_state: { positions: { a: [1, 2] } } } } as never)).toEqual({ a: [1, 2] })
  })

  it('以鼠标点为中心缩放，缩放钳位', () => {
    const v = zoomAt({ x: 0, y: 0, zoom: 1 }, { x: 100, y: 50 }, 1.5)
    expect(v.zoom).toBe(1.5)
    // 点 (100,50) 下的画布坐标 (100,50) 在新视口仍映射到 (100,50)
    expect(100 * v.zoom + v.x).toBeCloseTo(100)
    expect(50 * v.zoom + v.y).toBeCloseTo(50)
    expect(zoomAt(v, { x: 0, y: 0 }, 99).zoom).toBe(1.6)
    expect(zoomAt(v, { x: 0, y: 0 }, 0.01).zoom).toBe(0.4)
  })

  it('全图取景与回到当前位置', () => {
    const rects = [rectOf({ x: 0, y: 0 }), rectOf({ x: 1000, y: 400 })]
    const v = fitRects(rects, 1200, 800, 48)
    expect(v.zoom).toBeLessThan(1)
    const fit = fitRects([], 1200, 800)
    expect(fit).toEqual({ x: 0, y: 0, zoom: 1 })
    const c = centerOn(rectOf({ x: 100, y: 100 }), 1200, 800, 1)
    expect(100 + CARD_W / 2 + c.x).toBeCloseTo(600)
    expect(100 + CARD_H / 2 + c.y).toBeCloseTo(400)
  })

  it('连线：前进取右边→左边，倒退取下边→上边并下绕', () => {
    const fwd = edgePath(rectOf({ x: 0, y: 0 }), rectOf({ x: 400, y: 0 }))
    expect(fwd.backward).toBe(false)
    expect(fwd.d.startsWith(`M ${CARD_W} ${CARD_H / 2}`)).toBe(true)
    const back = edgePath(rectOf({ x: 400, y: 0 }), rectOf({ x: 0, y: 0 }))
    expect(back.backward).toBe(true)
    expect(back.d).toContain(`M ${400 + CARD_W / 2} ${CARD_H}`)
  })

  it('连线形态：正式实线、候选虚线、并行带标记、参照点线、非活跃弱化', () => {
    const e = (p: Partial<StoryEdge>): StoryEdge => ({ id: 'e', source_node_id: 'a', target_node_id: 'b', kind: 'sequence', direction_state: 'approved', ...p }) as StoryEdge
    expect(edgeStyleOf(e({}))).toBe('solid')
    expect(edgeStyleOf(e({ direction_state: 'proposed' }))).toBe('dashed')
    expect(edgeStyleOf(e({ kind: 'parallel' }))).toBe('parallel')
    expect(edgeStyleOf(e({ kind: 'parallel', direction_state: 'proposed' }))).toBe('dashed')
    expect(edgeStyleOf(e({ kind: 'reference' }))).toBe('dotted')
    expect(edgeStyleOf(e({ direction_state: 'discarded' }))).toBe('muted')
  })

  it('整理摆放 = 路径 + 候选的默认位置（只改视图）', () => {
    const t = tidyPositions(['a', 'b'], [{ from: { id: 'a' } as never, nodes: [{ id: 'p' } as never] }])
    expect(Object.keys(t).sort()).toEqual(['a', 'b', 'p'])
  })
})
