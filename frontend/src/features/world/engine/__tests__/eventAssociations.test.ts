import { describe, expect, it } from 'vitest'
import { eventInvolvesEntity } from '../eventAssociations'
import type { WorldEvent } from '../types'

function ev(payload: Record<string, unknown> = {}, extra?: Partial<WorldEvent>): WorldEvent {
  return {
    id: 'e1', book_id: 'b1', sequence_num: 1, event_type: 'custom',
    time_start: 0, time_end: 0, location_id: null,
    participant_ids: [], faction_ids: [], payload,
    causes: [], chapter_ref: null, tags: [], note: '', ...extra,
  }
}

describe('事件—实体显示关联判据', () => {
  it('通用参与者与势力名单命中', () => {
    expect(eventInvolvesEntity(ev({}, { participant_ids: ['c1'] }), 'c1')).toBe(true)
    expect(eventInvolvesEntity(ev({}, { faction_ids: ['f1'] }), 'f1')).toBe(true)
  })

  it('出生/死亡与移动的结构化角色字段命中', () => {
    expect(eventInvolvesEntity(ev({ character_id: 'c1' }), 'c1')).toBe(true)
    expect(eventInvolvesEntity(ev({ character_ids: ['c2', 'c1'] }), 'c1')).toBe(true)
  })

  it('疆域与建立/毁灭目标字段命中', () => {
    expect(eventInvolvesEntity(ev({ faction_id: 'f1' }), 'f1')).toBe(true)
    expect(eventInvolvesEntity(ev({ target_id: 'a1' }), 'a1')).toBe(true)
  })

  it('其他角色、空 id 与缺省名单不误报', () => {
    expect(eventInvolvesEntity(ev({ character_ids: ['c2'] }), 'c1')).toBe(false)
    expect(eventInvolvesEntity(ev({ character_id: 'c1' }), '')).toBe(false)
    expect(eventInvolvesEntity({ participant_ids: undefined, faction_ids: undefined, payload: {} } as unknown as WorldEvent, 'c1')).toBe(false)
  })
})
