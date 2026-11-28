/**
 * 世界页搜索（纯函数）：把人物 / 地点 / 事件摊成一张可检索的平表，按相关度取前几条。
 *
 * 设计稿 docs/design/world-nextgen/v2（顶栏「搜索人物、地点或事件 Ctrl K」）。
 * 相关度：标题前缀 > 标题子串 > 别名/副文本前缀 > 别名/副文本子串 > 拼音（经 pinyinMatch，
 * 引擎懒加载，未就绪时退化为子串——与索引抽屉的搜索框同一口径）。
 * 无副作用、不碰 DOM：对拍见 __tests__/worldSearch.test.ts。
 */
import type { WorldEntity, WorldEvent, WorldLocation } from './types'
import { eventDisplayName } from './eventTemplates'
import { formatTime } from './timeFormat'
import { matchesQuery } from './pinyinMatch'

export type WorldSearchKind = 'entity' | 'location' | 'event'

export interface WorldSearchItem {
  kind: WorldSearchKind
  id: string
  /** 主标题 */
  title: string
  /** 副文本（类型 · 简介 / 时刻 · 备注） */
  sub: string
  /** 结果条上的类型徽标（人物 / 势力 / 资产 / 地点 / 事件） */
  badge: string
  /** 参与匹配的附加文本（别名、简介、父地点、备注） */
  search: string[]
}

const ENTITY_BADGE: Record<string, string> = { character: '人物', faction: '势力', asset: '资产' }
const LOC_KIND_LABEL: Record<string, string> = { point: '地点', region: '区域', route: '路径' }
/** 同分时的类型加成：人物 / 地点这些「去处」优先于事件 */
const KIND_BONUS: Record<WorldSearchKind, number> = { entity: 6, location: 4, event: 0 }

function clip(text: string | null | undefined, n: number): string {
  const t = (text || '').replace(/\s+/g, ' ').trim()
  return t.length > n ? t.slice(0, n - 1) + '…' : t
}

/** 摊平人物 / 地点 / 事件。数据变了就重建（computed），表很小，不做增量。 */
export function buildWorldSearchIndex(
  entities: WorldEntity[],
  locations: WorldLocation[],
  events: WorldEvent[],
): WorldSearchItem[] {
  const out: WorldSearchItem[] = []
  for (const e of entities) {
    const badge = ENTITY_BADGE[e.entity_type] || '对象'
    const intro = clip(e.intro, 24)
    out.push({
      kind: 'entity',
      id: e.id,
      title: e.name,
      sub: intro ? `${badge} · ${intro}` : badge,
      badge,
      search: [...(e.aliases || []), e.intro || ''],
    })
  }
  const byId = new Map(locations.map((l) => [l.id, l]))
  for (const l of locations) {
    const parent = l.parent_id ? byId.get(l.parent_id)?.name : ''
    const kindLabel = LOC_KIND_LABEL[l.kind] || '地点'
    const placed = l.coord_x != null && l.coord_y != null
    out.push({
      kind: 'location',
      id: l.id,
      title: l.name,
      sub: [kindLabel, parent ? `属于${parent}` : '', placed ? '' : '未落图'].filter(Boolean).join(' · '),
      badge: '地点',
      search: [kindLabel, parent || '', l.intro || ''],
    })
  }
  for (const ev of events) {
    const note = clip(ev.note, 20)
    out.push({
      kind: 'event',
      id: ev.id,
      title: eventDisplayName(ev),
      sub: formatTime(ev.time_start) + (note ? ` · ${note}` : ''),
      badge: '事件',
      search: [ev.note || '', ev.event_type],
    })
  }
  return out
}

/** 按相关度检索；空查询返回空数组（调用方据此决定显示什么）。 */
export function searchWorld(index: WorldSearchItem[], query: string, limit = 8): WorldSearchItem[] {
  const q = query.trim().toLowerCase()
  if (!q) return []
  const scored: { item: WorldSearchItem; score: number }[] = []
  for (const item of index) {
    const title = item.title.toLowerCase()
    let score = 0
    if (title === q) score = 120
    else if (title.startsWith(q)) score = 100
    else if (title.includes(q)) score = 80
    else if (item.search.some((a) => a.toLowerCase().startsWith(q))) score = 70
    else if (item.search.some((a) => a.toLowerCase().includes(q))) score = 60
    else if (matchesQuery(q, item.title, ...item.search)) score = 50
    else continue
    // 同分偏向「名词」：找东西时人物、地点是去处，事件是途中发生的事
    score += KIND_BONUS[item.kind]
    scored.push({ item, score })
  }
  // 同分：标题更短（更接近全名）在前，再按本地化排序——保证结果稳定
  scored.sort(
    (a, b) => b.score - a.score || a.item.title.length - b.item.title.length || a.item.title.localeCompare(b.item.title, 'zh'),
  )
  return scored.slice(0, limit).map((s) => s.item)
}
