/**
 * 地图名签碰撞避让（纯函数）：给定每个名签的屏幕矩形与优先级，返回该隐藏的名签 id。
 *
 * 贪心：按优先级从高到低（同分按上→左→id，保证结果稳定）逐个尝试放置，
 * 与任何已保留的名签相交即隐藏。隐藏低优先级名签会把位置让给后面的名签
 * （A 压住 B，B 压住 C：B 隐藏后 C 若不碰 A 就能留下）。
 * 不碰 DOM、不读布局——量测由 WorldMap 做，这里只算，对拍见 __tests__/labelDeclutter.test.ts。
 */
export interface LabelBox {
  id: string
  /** 越大越优先保留 */
  priority: number
  x: number
  y: number
  w: number
  h: number
}

/** 名签之间留的呼吸间距（像素） */
const PAD = 2

export function labelsIntersect(a: LabelBox, b: LabelBox): boolean {
  return (
    a.x < b.x + b.w + PAD &&
    a.x + a.w + PAD > b.x &&
    a.y < b.y + b.h + PAD &&
    a.y + a.h + PAD > b.y
  )
}

/** 名签优先级：在场人物 > 有人在此/有事件的地点 > 其他地点 > 不在场的人物。
 *  地点与人物的基线故意错开半档，免得同类全挤在一起时没有确定次序。 */
export function labelPriority(kind: 'entity' | 'location', sub: string): number {
  if (kind === 'entity') return sub.includes('在场') || sub.includes('在途') ? 100 : 50
  if (sub.includes('在此')) return 80
  if (sub.includes('起事件')) return 70
  return 60
}

export function declutterLabels(boxes: LabelBox[]): Set<string> {
  const sorted = [...boxes].sort(
    (a, b) => b.priority - a.priority || a.y - b.y || a.x - b.x || a.id.localeCompare(b.id),
  )
  const kept: LabelBox[] = []
  const hidden = new Set<string>()
  for (const box of sorted) {
    if (kept.some((k) => labelsIntersect(k, box))) hidden.add(box.id)
    else kept.push(box)
  }
  return hidden
}
