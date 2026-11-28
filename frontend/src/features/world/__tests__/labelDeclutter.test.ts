import { describe, expect, it } from 'vitest'
import { declutterLabels, labelPriority, labelsIntersect, type LabelBox } from '../engine/labelDeclutter'

const box = (id: string, priority: number, x: number, y: number, w = 80, h = 30): LabelBox => ({ id, priority, x, y, w, h })

describe('地图名签碰撞避让（纯函数）', () => {
  it('互不相交时一个都不隐藏', () => {
    const hidden = declutterLabels([box('a', 100, 0, 0), box('b', 60, 200, 0), box('c', 50, 0, 200)])
    expect([...hidden]).toEqual([])
  })

  it('相交时隐藏低优先级的那个；高优先级保留', () => {
    expect([...declutterLabels([box('low', 60, 0, 0), box('high', 100, 40, 10)])]).toEqual(['low'])
  })

  it('隐藏会让位：A 压 B、B 压 C，B 隐藏后 C 不碰 A 即可留下', () => {
    const hidden = declutterLabels([box('A', 100, 0, 0, 100, 30), box('B', 80, 90, 5, 100, 30), box('C', 60, 190, 0, 80, 30)])
    expect([...hidden]).toEqual(['B'])
  })

  it('同分时结果确定：靠上的、靠左的优先，再按 id；输入顺序不影响', () => {
    // 三张同优先级名签互相压：最靠左的 a 留下，b、c 让位
    const a = box('a', 60, 0, 10)
    const b = box('b', 60, 10, 10)
    const c = box('c', 60, 20, 10)
    expect([...declutterLabels([a, b, c])]).toEqual(['b', 'c'])
    expect([...declutterLabels([c, b, a])]).toEqual(['b', 'c'])
    // 完全同位时按 id 定序，结果仍稳定
    const p = box('p', 60, 0, 0)
    const q = box('q', 60, 0, 0)
    expect([...declutterLabels([q, p])]).toEqual(['q'])
  })

  it('呼吸间距：刚好贴边（相距 2px）不算相交，1px 算', () => {
    expect(labelsIntersect(box('a', 1, 0, 0, 100, 30), box('b', 1, 102, 0, 100, 30))).toBe(false)
    expect(labelsIntersect(box('a', 1, 0, 0, 100, 30), box('b', 1, 101, 0, 100, 30))).toBe(true)
  })

  it('优先级口径：在场人物 > 有人在此的地点 > 有事件的地点 > 其他地点 > 不在场的人物', () => {
    const onStage = labelPriority('entity', '当前在场')
    const here = labelPriority('location', '林尘在此')
    const hasEvents = labelPriority('location', '2 起事件')
    const plainLoc = labelPriority('location', '地点')
    const offStage = labelPriority('entity', '角色')
    expect(onStage).toBeGreaterThan(here)
    expect(here).toBeGreaterThan(hasEvents)
    expect(hasEvents).toBeGreaterThan(plainLoc)
    expect(plainLoc).toBeGreaterThan(offStage)
    expect(labelPriority('entity', '在途')).toBe(onStage)
  })

  it('空输入返回空集', () => {
    expect(declutterLabels([]).size).toBe(0)
  })
})
