import { describe, expect, it } from 'vitest'
import {
  changeSetMapProjection,
  eventToChangeSet,
  proposalToChangeSet,
} from '../changeSet'
import type { WorldEvent, WorldLocation } from '../types'

function event(patch: Partial<WorldEvent>): WorldEvent {
  return {
    id: 'event-1',
    book_id: 'book-1',
    sequence_num: 1,
    event_type: 'custom',
    time_start: 10,
    time_end: 20,
    location_id: null,
    participant_ids: [],
    faction_ids: [],
    payload: {},
    causes: [],
    chapter_ref: null,
    tags: [],
    title: null,
    note: '',
    ...patch,
  }
}

const fort: WorldLocation = {
  id: 'fort',
  book_id: 'book-1',
  name: '北岸要塞',
  kind: 'point',
  parent_id: null,
  coord_x: 30,
  coord_y: 40,
  geometry: {},
  intro: '',
  tags: [],
}

function operation(id: string, target: string, action: string, extra: Record<string, unknown> = {}) {
  return { id, target, action, data: {}, summary: id, ...extra }
}

function item(
  opId: string,
  target: string,
  action: string,
  after: unknown,
  valid = true,
  before: unknown = null,
) {
  return { op_id: opId, target, action, after, before, valid, fields: [], summary: `${opId} 摘要` }
}

describe('ChangeSet AI 选择边界', () => {
  it('只使用 selected 且 valid 的 preview item', () => {
    const proposal = {
      id: 'proposal-1',
      operations: [
        operation('move-ok', 'world_event', 'append'),
        operation('location-skip', 'world_location', 'create'),
        operation('relation-bad', 'relation', 'create'),
      ],
      items: [
        item('move-ok', 'world_event', 'append', {
          event_type: 'move', time_start: 100, time_end: 120,
          payload: { character_ids: ['hero'], path: [[0, 0], [10, 0]] },
        }),
        item('location-skip', 'world_location', 'create', { name: '不应出现', coord_x: 1, coord_y: 2 }),
        item('relation-bad', 'relation', 'create', { source: 'a', target: 'b' }, false),
      ],
    }

    const changeSet = proposalToChangeSet(proposal, ['move-ok', 'relation-bad'])
    expect(changeSet.source).toBe('ai')
    expect(changeSet.events).toHaveLength(1)
    expect(changeSet.events[0].operationId).toBe('move-ok')
    expect(changeSet.locations).toEqual([])
    expect(changeSet.impacts).toHaveLength(1)
    expect(changeSet.summary).toContain('已选 1 项')
    expect(changeSet.previewTime).toBe(100)
  })

  it('supersede 使用模拟执行后的 after，并保留 supersedes 引用', () => {
    const proposal = {
      id: 'proposal-s supersede',
      operations: [operation('revise', 'world_event', 'supersede', {
        ref: 'old-event',
        data: { event_type: 'death', time_start: 999, payload: { character_id: 'wrong' } },
      })],
      items: [item('revise', 'world_event', 'supersede', {
        event_type: 'move', time_start: 120, time_end: 140,
        location_id: 'fort', supersedes: 'old-event',
        payload: { character_ids: ['hero'], path: [[1, 2], [3, 4]], to_location_id: 'fort' },
      }, true, {
        event_type: 'death', time_start: 999, payload: { character_id: 'old-hero' },
      })],
    }

    const changeSet = proposalToChangeSet(proposal, ['revise'])
    expect(changeSet.events).toHaveLength(1)
    expect(changeSet.events[0]).toMatchObject({
      event_type: 'move', time_start: 120, supersedes: 'old-event', location_id: 'fort',
    })
    expect(changeSet.events[0].payload.character_ids).toEqual(['hero'])
    expect(changeSet.events[0].payload.character_id).not.toBe('wrong')
    const projection = changeSetMapProjection(changeSet)
    expect(projection.paths[0].points).toEqual([[1, 2], [3, 4]])
  })
})

describe('ChangeSet 空间投影', () => {
  it('move 产出路径、事件点和幽灵人物', () => {
    const changeSet = eventToChangeSet(event({
      id: 'move-1', event_type: 'move', title: '林尘启程', time_start: 0, time_end: 10,
      payload: { character_ids: ['hero'], path: [[0, 0], [5, 5], [15, 5]] },
    }))
    const projection = changeSetMapProjection(changeSet, {
      entitiesById: {
        hero: {
          id: 'hero', book_id: 'book-1', entity_type: 'character', name: '林尘',
          canvas_x: null, canvas_y: null, intro: '', tags: [], props: {},
        },
      },
    })

    expect(projection.paths).toHaveLength(1)
    expect(projection.paths[0]).toMatchObject({ eventId: 'move-1', entityIds: ['hero'] })
    expect(projection.paths[0].points).toEqual([[0, 0], [5, 5], [15, 5]])
    expect(projection.ghostEntities[0]).toMatchObject({
      entityId: 'hero', position: [0, 0], status: 'move', label: '林尘 · 移动',
    })
    expect(projection.eventPoints[0].position).toEqual([0, 0])
  })

  it('death / territory_change / found / destroy 都有对应地图表达', () => {
    const death = changeSetMapProjection(eventToChangeSet(event({
      id: 'death-1', event_type: 'death', location_id: 'fort', payload: { character_id: 'hero' },
    })), { locationsById: { fort } })
    expect(death.ghostEntities[0]).toMatchObject({ entityId: 'hero', status: 'death', position: [30, 40] })
    expect(death.eventPoints[0].position).toEqual([30, 40])

    const territory = changeSetMapProjection(eventToChangeSet(event({
      id: 'territory-1', event_type: 'territory_change',
      payload: { faction_id: 'faction-1', action: 'gain', polygon: [[0, 0], [8, 0], [8, 8]] },
    })))
    expect(territory.territories[0]).toMatchObject({ factionId: 'faction-1', action: 'gain' })
    expect(territory.territories[0].polygon).toHaveLength(3)
    expect(territory.eventPoints[0].position).toEqual([16 / 3, 8 / 3])

    for (const type of ['found', 'destroy'] as const) {
      const projection = changeSetMapProjection(eventToChangeSet(event({
        id: `${type}-1`, event_type: type, payload: { target_id: 'fort' },
      })), { locationsById: { fort } })
      expect(projection.ghostLocations[0]).toMatchObject({ locationId: 'fort', status: type })
      expect(projection.eventPoints[0].position).toEqual([30, 40])
    }
  })

  it('location / entity 创建投出幽灵地点与人物，ref_key 身份稳定且不展开私密档案', () => {
    const proposal = {
      id: 'create-both',
      operations: [
        operation('create-location', 'world_location', 'create', { key: 'new-fort' }),
        operation('create-entity', 'world_entity', 'create', { key: 'new-hero' }),
      ],
      items: [
        item('create-location', 'world_location', 'create', {
          name: '白塔', kind: 'point', coord_x: 7, coord_y: 9,
        }),
        item('create-entity', 'world_entity', 'create', {
          name: '守塔人', entity_type: 'character', canvas_x: 7, canvas_y: 9,
          visibility: 'private', props: { secret: '绝不能进入幽灵层' },
        }),
      ],
    }
    const changeSet = proposalToChangeSet(proposal, ['create-location', 'create-entity'])
    expect(changeSet.locations[0]).toMatchObject({ id: 'new:new-fort', refKey: 'new-fort' })
    expect(changeSet.entities[0]).toMatchObject({ id: 'new:new-hero', refKey: 'new-hero', props: {} })
    expect(JSON.stringify(changeSet)).not.toContain('绝不能进入幽灵层')

    const projection = changeSetMapProjection(changeSet)
    expect(projection.ghostLocations[0]).toMatchObject({ locationId: 'new:new-fort', position: [7, 9], status: 'create' })
    expect(projection.ghostEntities[0]).toMatchObject({ entityId: 'new:new-hero', position: [7, 9], status: 'create' })
  })
})

describe('ChangeSet 非空间操作与坏数据', () => {
  it('关系等非空间操作保留 impact/warning，不会被地图投影静默丢掉', () => {
    const proposal = {
      id: 'relation-only',
      operations: [operation('relation', 'relation', 'create')],
      items: [item('relation', 'relation', 'create', { source: 'hero', target: 'king', relation_type: 'ally' })],
    }
    const changeSet = proposalToChangeSet(proposal, ['relation'])
    expect(changeSet.events).toEqual([])
    expect(changeSet.impacts[0]).toMatchObject({ operationId: 'relation', spatial: false })
    expect(changeSet.warnings.some((w) => w.code === 'non_spatial_operation')).toBe(true)

    const projection = changeSetMapProjection(changeSet)
    expect(projection.paths).toEqual([])
    expect(projection.ghostEntities).toEqual([])
    expect(changeSet.impacts).toHaveLength(1)
    expect(projection.warnings.some((w) => w.code === 'non_spatial_operation')).toBe(true)
  })

  it('unknown 坏数据逐层收窄：无有效时刻时仍返回影响与警示', () => {
    const changeSet = eventToChangeSet({ event_type: 'move', time_start: '昨天', payload: null })
    expect(changeSet.events).toEqual([])
    expect(changeSet.impacts).toHaveLength(1)
    expect(changeSet.impacts[0].spatial).toBe(false)
    expect(changeSet.warnings.some((w) => w.code === 'invalid_event_time')).toBe(true)
    expect(() => proposalToChangeSet(null, ['bad'])).not.toThrow()
    expect(proposalToChangeSet(null, ['bad']).warnings[0].code).toBe('invalid_proposal')
  })

  it('坏路径点不会污染投影；AI 有效标记也不能让损坏 after 变成事件', () => {
    const manual = eventToChangeSet(event({
      event_type: 'move', payload: { character_ids: ['hero'], path: [[0, 0], ['bad', 2], null] },
    }))
    expect(manual.events[0].payload.path).toEqual([[0, 0]])
    expect(manual.warnings.some((w) => w.code === 'invalid_move_path')).toBe(true)
    const projection = changeSetMapProjection(manual)
    expect(projection.paths).toEqual([])
    expect(projection.warnings.some((w) => w.code === 'move_path_not_projected')).toBe(true)

    const ai = proposalToChangeSet({
      id: 'bad-after',
      operations: [operation('bad-event', 'world_event', 'append')],
      items: [item('bad-event', 'world_event', 'append', { event_type: 'not-a-type', time_start: 1 })],
    }, ['bad-event'])
    expect(ai.events).toEqual([])
    expect(ai.impacts[0].spatial).toBe(false)
    expect(ai.warnings.some((w) => w.code === 'invalid_event_type')).toBe(true)
    expect(ai.warnings.some((w) => w.code === 'non_spatial_operation')).toBe(true)
  })
})
