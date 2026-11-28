import { describe, expect, it } from 'vitest'
import {
  createWorldFocus,
  focusEntity,
  focusEvent,
  focusForeshadow,
  focusLocation,
  focusSourceChapter,
  focusSourceSelection,
  focusTime,
  focusTruth,
  worldFocusLabel,
} from '../worldFocus'
import type { WorldEvent, WorldLocation } from '../types'

function location(id: string, name: string, parentId: string | null = null): WorldLocation {
  return {
    id,
    book_id: 'book-1',
    name,
    kind: 'point',
    parent_id: parentId,
    coord_x: id === 'room' ? 12 : 10,
    coord_y: id === 'room' ? 24 : 20,
    geometry: {},
    intro: '',
    tags: [],
  }
}

function event(patch: Partial<WorldEvent> = {}): WorldEvent {
  return {
    id: 'event-1',
    book_id: 'book-1',
    sequence_num: 1,
    event_type: 'battle',
    time_start: 730,
    time_end: 731,
    location_id: 'fort',
    participant_ids: [],
    faction_ids: [],
    payload: {},
    causes: [],
    chapter_ref: null,
    tags: [],
    title: '北境保卫战',
    note: '',
    ...patch,
  }
}

describe('WorldFocus 事件取景', () => {
  it('focusEvent 同时给出事件对象、time_start 与事件地点', () => {
    const focus = focusEvent(event(), { fort: location('fort', '北岸要塞') })

    expect(focus.object).toEqual({ type: 'event', id: 'event-1', label: '北境保卫战' })
    expect(focus.time).toBe(730)
    expect(focus.location).toMatchObject({ id: 'fort', name: '北岸要塞', point: [10, 20] })
    expect(focus.label).toContain('北境保卫战')
    expect(focus.label).toContain('北岸要塞')
    expect(focus.label).toContain('第3年1月1日')
  })

  it('地点详情未载入时也保留 location_id，标题缺省回退作者语言', () => {
    const focus = focusEvent(event({ title: null, location_id: 'missing' }))
    expect(focus.object?.label).toBe('战役')
    expect(focus.location).toMatchObject({ id: 'missing', name: '' })
    expect(focus.label).not.toContain('battle')
  })
})

describe('WorldFocus 正交组合', () => {
  it('地点内部下钻只换 location，不丢事件、时间、来源章节与来源选区', () => {
    const original = focusSourceSelection(
      focusSourceChapter(
        focusEvent(event(), location('fort', '北岸要塞')),
        { chapterId: 'chapter-3', chapterNumber: 3, title: '雪夜' },
      ),
      { chapterId: 'chapter-3', start: 18, length: 6, text: '城门缓缓关闭' },
    )
    const next = focusLocation(original, location('room', '守军休息室', 'fort'))

    expect(next).not.toBe(original)
    expect(next.location).toMatchObject({ id: 'room', parentId: 'fort', point: [12, 24] })
    expect(next.object).toEqual(original.object)
    expect(next.time).toBe(730)
    expect(next.sourceChapter).toEqual(original.sourceChapter)
    expect(next.sourceSelection).toEqual(original.sourceSelection)
    expect(original.location?.id).toBe('fort')
    expect(next.label).toContain('出自第3章《雪夜》')
    expect(next.label).toContain('正文选段')
  })

  it('对象、时间和来源可以独立组合，选区 length 正确换算 end', () => {
    let focus = createWorldFocus()
    focus = focusEntity(focus, { id: 'entity-1', name: '林尘' })
    focus = focusTime(focus, 364)
    focus = focusSourceChapter(focus, { id: 'c1', chapter_number: 1, chapter_name: '启程' })
    focus = focusSourceSelection(focus, { chapter_id: 'c1', start: 4, length: 3 })

    expect(focus).toMatchObject({
      object: { type: 'entity', id: 'entity-1' },
      time: 364,
      sourceChapter: { chapterId: 'c1', chapterNumber: 1, title: '启程' },
      sourceSelection: { chapterId: 'c1', start: 4, end: 7 },
    })
    expect(focus.label).toBe('林尘 · 第1年13月5日 · 出自第1章《启程》 · 正文选段')
  })

  it('伏笔与真相有作者可读名称，空取景框不伪造数据', () => {
    const foreshadow = focusForeshadow(createWorldFocus(), { id: 'f1', content: '旧剑开始低语' })
    const truth = focusTruth(createWorldFocus(), { id: 't1', public_text: '王失踪了' })
    expect(foreshadow.object).toMatchObject({ type: 'foreshadow', label: '旧剑开始低语' })
    expect(truth.object).toMatchObject({ type: 'truth', label: '王失踪了' })
    expect(worldFocusLabel(createWorldFocus())).toBe('此刻此地')
    expect(createWorldFocus().time).toBeNull()
    expect(createWorldFocus().sourceChapter).toBeNull()
  })
})
