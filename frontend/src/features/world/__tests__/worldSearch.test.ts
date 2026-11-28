import { describe, expect, it } from 'vitest'
import { buildWorldSearchIndex, searchWorld } from '../engine/worldSearch'

/**
 * 世界页搜索纯函数对拍（2026-11-23 重设计）：摊平人物/地点/事件 → 相关度排序 → 上限。
 * 拼音分支依赖懒加载引擎（node 环境不就绪），这里只锁子串/别名口径与排序稳定性。
 */
// biome-ignore lint/suspicious/noExplicitAny: 测试夹具只填被检索的字段
const entities: any[] = [
  { id: 'e1', name: '林尘', entity_type: 'character', aliases: ['小林'], intro: '等身机甲驾驶员', importance: 3 },
  { id: 'e2', name: '统合局', entity_type: 'faction', intro: '', importance: 2 },
  { id: 'e3', name: '白霜', entity_type: 'asset', intro: '一柄旧刀。刀柄缠着褪色的红绳，刀刃上有七道缺口', importance: 1 },
]
// biome-ignore lint/suspicious/noExplicitAny: 测试夹具
const locations: any[] = [
  { id: 'l1', name: '林尘原野享乐生活的村子', kind: 'point', parent_id: null, coord_x: 640, coord_y: 402, intro: '' },
  { id: 'l2', name: '村子里的祠堂', kind: 'point', parent_id: 'l1', coord_x: null, coord_y: null, intro: '' },
  { id: 'l3', name: '北境商路', kind: 'route', parent_id: null, coord_x: 10, coord_y: 20, intro: '往南走到集散地' },
]
// biome-ignore lint/suspicious/noExplicitAny: 测试夹具
const events: any[] = [
  { id: 'v1', event_type: 'escape', title: '逃遁', note: '从基地逃出', time_start: 2177.35, time_end: 2177.35, payload: {} },
]
const index = buildWorldSearchIndex(entities, locations, events)

describe('世界页搜索：摊平', () => {
  it('人物 / 势力 / 资产 / 地点 / 事件全部入表，徽标用作者语言', () => {
    expect(index.map((i) => i.badge)).toEqual(['人物', '势力', '资产', '地点', '地点', '地点', '事件'])
    expect(index[0].sub).toBe('人物 · 等身机甲驾驶员')
    expect(index[1].sub).toBe('势力')
    // 长简介截断，不把整段塞进结果条
    expect(index[2].sub.length).toBeLessThan(32)
  })

  it('地点副文本说明类型、归属与是否落图', () => {
    const child = index.find((i) => i.id === 'l2')!
    expect(child.sub).toContain('属于林尘原野享乐生活的村子')
    expect(child.sub).toContain('未落图')
    expect(index.find((i) => i.id === 'l3')!.sub).toContain('路径')
    expect(index.find((i) => i.id === 'l1')!.sub).not.toContain('未落图')
  })

  it('上屏文案不含工程黑话', () => {
    for (const item of index) {
      expect(`${item.badge} ${item.sub}`).not.toMatch(/entity|location|ref_key|payload|schema/i)
    }
  })
})

describe('世界页搜索：相关度', () => {
  it('全名 > 前缀 > 别名/副文本子串；同分短标题在前，结果稳定', () => {
    const r = searchWorld(index, '林尘')
    expect(r[0].id).toBe('e1')
    expect(r.map((i) => i.id)).toContain('l1')
    expect(searchWorld(index, '林尘').map((i) => i.id)).toEqual(r.map((i) => i.id))
  })

  it('别名、简介、父地点、备注与事件类型都能命中', () => {
    expect(searchWorld(index, '小林')[0].id).toBe('e1')
    expect(searchWorld(index, '机甲')[0].id).toBe('e1')
    expect(searchWorld(index, '祠堂')[0].id).toBe('l2')
    expect(searchWorld(index, '商路')[0].id).toBe('l3')
    expect(searchWorld(index, '逃出')[0].id).toBe('v1')
    expect(searchWorld(index, 'escape')[0].id).toBe('v1')
  })

  it('同分偏向「去处」：地点名与事件标题同为前缀命中时，地点排在事件前', () => {
    // 夹具补一条同样以「林尘」开头的事件标题（前缀 100 分），对 地点「林尘原野享乐生活的村子」（前缀 100 分）
    const idx = buildWorldSearchIndex(entities, locations, [
      ...events,
      { id: 'v2', event_type: 'move', title: '林尘来到村子', note: '', time_start: 2177.36, time_end: 2177.36, payload: {} } as unknown as (typeof events)[number],
    ])
    const r = searchWorld(idx, '林尘')
    expect(r[0].id).toBe('e1') // 全名最高
    expect(r[1].id).toBe('l1') // 同为前缀命中：地点压过事件
    expect(r.findIndex((i) => i.id === 'v2')).toBeGreaterThan(1)
  })

  it('空查询 / 无命中返回空数组，上限生效', () => {
    expect(searchWorld(index, '')).toEqual([])
    expect(searchWorld(index, '   ')).toEqual([])
    expect(searchWorld(index, '不存在的名字')).toEqual([])
    expect(searchWorld(index, '林', 1)).toHaveLength(1)
  })
})
