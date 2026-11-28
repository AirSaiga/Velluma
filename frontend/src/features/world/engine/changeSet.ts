import type {
  SettingChatAction,
  SettingChatProposal,
  SettingChatTarget,
} from '../../../services/api/domain/settingChat.api'
import { eventDisplayName } from './eventTemplates'
import { eventPoint } from './eventPoint'
import type {
  EntityType,
  EventType,
  LocationKind,
  Point,
  WorldEntity,
  WorldEvent,
  WorldLocation,
} from './types'

/**
 * 手编 / AI 提案共用的内存预览模型。
 *
 * 本模块没有 API、存储或 Vue 依赖。AI 侧只读取 proposal 已携带的公开
 * operation / preview item（尤其 supersede 的 after），绝不查询原对象或私密档案。
 */

export type ChangeSetSource = 'manual' | 'ai'
export type ChangeSetChange = 'create' | 'update' | 'delete'

export interface ChangeSetEvent extends WorldEvent {
  supersedes: string | null
  operationId: string | null
}

export interface ChangeSetLocation extends WorldLocation {
  change: ChangeSetChange
  operationId: string | null
  refKey: string | null
}

export interface ChangeSetEntity extends WorldEntity {
  change: ChangeSetChange
  operationId: string | null
  refKey: string | null
}

export interface ChangeSetImpact {
  id: string
  operationId: string | null
  kind: string
  summary: string
  /** false 只表示不能直接画在地图上，不代表变更被丢弃。 */
  spatial: boolean
  before: unknown
  after: unknown
}

export interface ChangeSetWarning {
  code: string
  message: string
  operationId: string | null
}

export interface ChangeSet {
  id: string
  source: ChangeSetSource
  summary: string
  events: ChangeSetEvent[]
  locations: ChangeSetLocation[]
  entities: ChangeSetEntity[]
  previewTime: number | null
  impacts: ChangeSetImpact[]
  warnings: ChangeSetWarning[]
}

export interface ChangeSetBuildOptions {
  id?: string
  summary?: string
}

export interface ChangeSetProjectionContext {
  locationsById?: Record<string, WorldLocation>
  entitiesById?: Record<string, WorldEntity>
}

export interface GhostEntityProjection {
  id: string
  entityId: string
  label: string
  position: Point
  status: 'create' | 'update' | 'delete' | 'move' | 'death' | 'found' | 'destroy' | 'event'
  eventId: string | null
  operationId: string | null
}

export interface GhostLocationProjection {
  id: string
  locationId: string
  label: string
  position: Point
  status: ChangeSetChange | 'found' | 'destroy'
  eventId: string | null
  operationId: string | null
}

export interface MovePathProjection {
  id: string
  eventId: string
  entityIds: string[]
  points: Point[]
  label: string
  operationId: string | null
}

export interface EventPointProjection {
  id: string
  eventId: string
  eventType: EventType
  label: string
  position: Point
  operationId: string | null
}

export interface TerritoryProjection {
  id: string
  eventId: string
  factionId: string
  polygon: Point[]
  action: string
  label: string
  operationId: string | null
}

export interface ChangeSetMapProjection {
  ghostEntities: GhostEntityProjection[]
  ghostLocations: GhostLocationProjection[]
  paths: MovePathProjection[]
  eventPoints: EventPointProjection[]
  territories: TerritoryProjection[]
  /** 投影阶段仍无法定位的内容也显式留下警示。 */
  warnings: ChangeSetWarning[]
}

const EVENT_TYPES = new Set<EventType>([
  'birth', 'death', 'move', 'battle', 'territory_change', 'found', 'destroy',
  'alliance', 'war_declare', 'coronation', 'custom',
])
const ENTITY_TYPES = new Set<EntityType>(['character', 'faction', 'asset'])
const LOCATION_KINDS = new Set<LocationKind>(['point', 'region', 'route'])

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null
}

function string(value: unknown, fallback = ''): string {
  return typeof value === 'string' && value.trim() ? value.trim() : fallback
}

function number(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function ref(value: unknown): string | null {
  const direct = string(value)
  if (direct) return direct
  const object = record(value)
  const key = string(object?.ref_key)
  return key ? `new:${key}` : null
}

function refs(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.map(ref).filter((id): id is string => Boolean(id))
}

function point(value: unknown): Point | null {
  if (!Array.isArray(value) || value.length < 2) return null
  const x = number(value[0])
  const y = number(value[1])
  return x !== null && y !== null ? [x, y] : null
}

function points(value: unknown): Point[] {
  if (!Array.isArray(value)) return []
  return value.map(point).filter((p): p is Point => Boolean(p))
}

function warning(code: string, message: string, operationId: string | null = null): ChangeSetWarning {
  return { code, message, operationId }
}

function impact(
  id: string,
  operationId: string | null,
  kind: string,
  summary: string,
  spatial: boolean,
  after: unknown = null,
  before: unknown = null,
): ChangeSetImpact {
  return { id, operationId, kind, summary, spatial, before, after }
}

function emptyChangeSet(id: string, source: ChangeSetSource, summary: string): ChangeSet {
  return {
    id,
    source,
    summary,
    events: [],
    locations: [],
    entities: [],
    previewTime: null,
    impacts: [],
    warnings: [],
  }
}

interface NormalizedEvent {
  event: ChangeSetEvent | null
  warnings: ChangeSetWarning[]
}

/** unknown → record → 标量/引用/坐标逐层收窄；坏草稿不会抛进渲染层。 */
function normalizeEvent(
  input: unknown,
  fallbackId: string,
  operationId: string | null,
): NormalizedEvent {
  const raw = record(input)
  const warnings: ChangeSetWarning[] = []
  if (!raw) {
    return {
      event: null,
      warnings: [warning('invalid_event', '事件草稿不是可读取的结构，已保留为影响项。', operationId)],
    }
  }
  const eventType = string(raw.event_type)
  if (!EVENT_TYPES.has(eventType as EventType)) {
    return {
      event: null,
      warnings: [warning('invalid_event_type', '事件类型无法识别，已保留为影响项。', operationId)],
    }
  }
  const timeStart = number(raw.time_start ?? raw.time)
  if (timeStart === null) {
    return {
      event: null,
      warnings: [warning('invalid_event_time', '事件缺少有效起始时刻，已保留为影响项。', operationId)],
    }
  }
  const rawEnd = number(raw.time_end)
  const timeEnd = rawEnd !== null && rawEnd >= timeStart ? rawEnd : timeStart
  if (raw.time_end !== undefined && raw.time_end !== null && (rawEnd === null || rawEnd < timeStart)) {
    warnings.push(warning('invalid_event_end', '结束时刻无效，预览中先按起始时刻显示。', operationId))
  }
  const rawPayload = record(raw.payload) || {}
  if (raw.payload !== undefined && raw.payload !== null && !record(raw.payload)) {
    warnings.push(warning('invalid_event_payload', '事件细节格式无效，已忽略损坏的细节字段。', operationId))
  }
  const payload: Record<string, unknown> = { ...rawPayload }
  if ('path' in payload) {
    const path = points(payload.path)
    if (!Array.isArray(payload.path) || (payload.path.length > 0 && path.length !== payload.path.length)) {
      warnings.push(warning('invalid_move_path', '移动路径含无效坐标，损坏的点未进入地图预览。', operationId))
    }
    payload.path = path
  }
  if ('polygon' in payload) {
    const polygon = points(payload.polygon)
    if (!Array.isArray(payload.polygon) || (payload.polygon.length > 0 && polygon.length !== payload.polygon.length)) {
      warnings.push(warning('invalid_territory_polygon', '疆域含无效顶点，损坏的顶点未进入地图预览。', operationId))
    }
    payload.polygon = polygon
  }
  if ('point' in payload) {
    const p = point(payload.point)
    if (!p) warnings.push(warning('invalid_event_point', '事件落点无效，未进入地图预览。', operationId))
    if (p) payload.point = p
    else delete payload.point
  }
  for (const key of ['character_id', 'faction_id', 'from_location_id', 'to_location_id', 'target_id', 'location_id']) {
    if (key in payload) payload[key] = ref(payload[key])
  }
  if ('character_ids' in payload) payload.character_ids = refs(payload.character_ids)
  if ('parent_ids' in payload) payload.parent_ids = refs(payload.parent_ids)

  const characterIds = refs(payload.character_ids)
  const participantIds = refs(raw.participant_ids)
  for (const id of characterIds) if (!participantIds.includes(id)) participantIds.push(id)
  const singleCharacter = ref(payload.character_id)
  if (singleCharacter && !participantIds.includes(singleCharacter)) participantIds.push(singleCharacter)
  const factionIds = refs(raw.faction_ids)
  const factionId = ref(payload.faction_id)
  if (factionId && !factionIds.includes(factionId)) factionIds.push(factionId)

  const event: ChangeSetEvent = {
    id: string(raw.id, fallbackId),
    book_id: string(raw.book_id),
    sequence_num: number(raw.sequence_num) ?? 0,
    event_type: eventType as EventType,
    time_start: timeStart,
    time_end: timeEnd,
    location_id: ref(raw.location_id ?? raw.location),
    participant_ids: participantIds,
    faction_ids: factionIds,
    payload,
    causes: refs(raw.causes),
    chapter_ref: ref(raw.chapter_ref),
    tags: Array.isArray(raw.tags) ? raw.tags.filter((tag): tag is string => typeof tag === 'string') : [],
    title: typeof raw.title === 'string' ? raw.title : null,
    note: typeof raw.note === 'string' ? raw.note : '',
    supersedes: ref(raw.supersedes),
    operationId,
  }
  return { event, warnings }
}

function eventSpatial(event: ChangeSetEvent): boolean {
  const payload = event.payload
  switch (event.event_type) {
    case 'move':
      return points(payload.path).length > 0 || Boolean(ref(payload.from_location_id) || ref(payload.to_location_id))
    case 'territory_change':
      return Boolean(ref(payload.faction_id))
    case 'found':
    case 'destroy':
      return Boolean(ref(payload.target_id) || event.location_id || point(payload.point))
    case 'death':
    case 'birth':
      return Boolean(ref(payload.character_id) || event.location_id || point(payload.point))
    default:
      return Boolean(event.location_id || point(payload.point))
  }
}

function eventImpact(event: ChangeSetEvent, id: string, operationId: string | null, summary?: string): ChangeSetImpact {
  const name = eventDisplayName(event)
  const baseSummary = string(summary, `预览事件「${name}」`)
  const spatial = eventSpatial(event)
  return impact(id, operationId, event.event_type, baseSummary, spatial, event)
}

function normalizeLocation(
  input: unknown,
  fallbackId: string,
  operationId: string | null,
  change: ChangeSetChange,
  refKey: string | null,
): ChangeSetLocation | null {
  const raw = record(input)
  if (!raw) return null
  const kind = string(raw.kind, 'point')
  return {
    id: string(raw.id, fallbackId),
    book_id: string(raw.book_id),
    name: string(raw.name, '未命名地点'),
    kind: LOCATION_KINDS.has(kind as LocationKind) ? kind as LocationKind : 'point',
    parent_id: ref(raw.parent_id ?? raw.parent),
    coord_x: number(raw.coord_x),
    coord_y: number(raw.coord_y),
    geometry: record(raw.geometry) || {},
    intro: typeof raw.intro === 'string' ? raw.intro : '',
    tags: Array.isArray(raw.tags) ? raw.tags.filter((tag): tag is string => typeof tag === 'string') : [],
    change,
    operationId,
    refKey,
  }
}

function normalizeEntity(
  input: unknown,
  fallbackId: string,
  operationId: string | null,
  change: ChangeSetChange,
  refKey: string | null,
): ChangeSetEntity | null {
  const raw = record(input)
  if (!raw) return null
  const entityType = string(raw.entity_type, 'character')
  return {
    id: string(raw.id, fallbackId),
    book_id: string(raw.book_id),
    entity_type: ENTITY_TYPES.has(entityType as EntityType) ? entityType as EntityType : 'character',
    name: string(raw.name, '未命名实体'),
    aliases: Array.isArray(raw.aliases) ? raw.aliases.filter((v): v is string => typeof v === 'string') : [],
    importance: number(raw.importance) ?? 1,
    visibility: string(raw.visibility, 'public'),
    canvas_x: number(raw.canvas_x),
    canvas_y: number(raw.canvas_y),
    intro: typeof raw.intro === 'string' ? raw.intro : '',
    tags: Array.isArray(raw.tags) ? raw.tags.filter((v): v is string => typeof v === 'string') : [],
    group_name: typeof raw.group_name === 'string' ? raw.group_name : null,
    // 私密档案不进地图 ChangeSet；公开 diff 中的占位文本也没有投影价值。
    props: {},
    change,
    operationId,
    refKey,
  }
}

function hasLocationGeometry(location: ChangeSetLocation): boolean {
  if (location.coord_x !== null && location.coord_y !== null) return true
  const geometry = record(location.geometry)
  return points(geometry?.points ?? geometry?.polygon ?? geometry?.path).length > 0
}

function nonSpatialImpact(
  result: ChangeSet,
  id: string,
  operationId: string,
  target: string,
  action: string,
  summary: string,
  after: unknown,
) {
  result.impacts.push(impact(id, operationId, `${target}.${action}`, summary, false, after))
  result.warnings.push(warning(
    'non_spatial_operation',
    `「${summary}」不会直接画在地图上，已保留在影响清单中。`,
    operationId,
  ))
}

/** 手编 WorldEvent 草稿 → 统一 ChangeSet；不保存、不推送到任何消费方。 */
export function eventToChangeSet(input: unknown, options: ChangeSetBuildOptions = {}): ChangeSet {
  const raw = record(input)
  const id = string(options.id, string(raw?.id, 'manual-event'))
  const result = emptyChangeSet(id, 'manual', string(options.summary, '手编事件预览'))
  const normalized = normalizeEvent(input, id, null)
  result.warnings.push(...normalized.warnings)
  if (!normalized.event) {
    result.summary = string(options.summary, '事件草稿暂无法预览')
    result.impacts.push(impact(`${id}:impact`, null, 'invalid_event', result.summary, false, input))
    return result
  }
  const event = normalized.event
  result.events.push(event)
  result.previewTime = event.time_start
  result.summary = string(options.summary, `预览事件「${eventDisplayName(event)}」`)
  const item = eventImpact(event, `${id}:impact`, null)
  result.impacts.push(item)
  if (!item.spatial) {
    result.warnings.push(warning(
      'event_without_geometry',
      `事件「${eventDisplayName(event)}」缺少可定位的信息，已保留在影响清单中。`,
    ))
  }
  return result
}

interface ProposalOperationParts {
  operation: Record<string, unknown> | null
  item: Record<string, unknown>
  id: string
  target: string
  action: string
  summary: string
}

function proposalOperation(
  itemValue: unknown,
  operations: Map<string, Record<string, unknown>>,
): ProposalOperationParts | null {
  const item = record(itemValue)
  if (!item || item.valid !== true) return null
  const id = string(item.op_id)
  if (!id) return null
  const operation = operations.get(id) || null
  const target = string(item.target, string(operation?.target))
  const action = string(item.action, string(operation?.action))
  const summary = string(item.summary, string(operation?.summary, '未命名变更'))
  return { operation, item, id, target, action, summary }
}

/**
 * AI proposal + selectedIds → 同一 ChangeSet。
 * 只有「显式选中且 preview item.valid === true」的项进入；proposal.valid、
 * 未选 world_diff 和其他会话数据都不会偷偷扩大预览范围。
 */
export function proposalToChangeSet(
  proposal: SettingChatProposal | unknown,
  selectedIds: readonly string[],
  options: ChangeSetBuildOptions = {},
): ChangeSet {
  const raw = record(proposal)
  const proposalId = string(raw?.id, 'ai-proposal')
  const result = emptyChangeSet(
    string(options.id, proposalId),
    'ai',
    string(options.summary, '未选择 AI 变更'),
  )
  if (!raw) {
    result.warnings.push(warning('invalid_proposal', 'AI 提案结构无效，未生成地图投影。'))
    return result
  }
  const selected = new Set(selectedIds.filter((id): id is string => typeof id === 'string'))
  const operations = new Map<string, Record<string, unknown>>()
  if (Array.isArray(raw.operations)) {
    for (const value of raw.operations) {
      const operation = record(value)
      const id = string(operation?.id)
      if (operation && id) operations.set(id, operation)
    }
  }
  const items = Array.isArray(raw.items) ? raw.items : []
  let selectedValidCount = 0

  for (const itemValue of items) {
    const preliminary = record(itemValue)
    const opId = string(preliminary?.op_id)
    if (!selected.has(opId) || preliminary?.valid !== true) continue
    const parts = proposalOperation(itemValue, operations)
    if (!parts) continue
    selectedValidCount += 1
    const { operation, item, id, target, action, summary } = parts
    const refKey = string(operation?.key) || null
    const fallbackId = refKey ? `new:${refKey}` : `new:${id}`
    // after 是 validator 模拟执行后的完整公开结果。supersede 绝不能拿 operation.data
    // 的局部字段或 before 重建旧事件；只有 after 缺失时才退回公开 operation.data。
    const after = record(item.after)
    const publicValue = after || record(operation?.data)
    const change: ChangeSetChange = action === 'delete' ? 'delete' : action === 'create' || action === 'append' ? 'create' : 'update'

    if (target === 'world_event' && (action === 'append' || action === 'supersede')) {
      const normalized = normalizeEvent(publicValue, fallbackId, id)
      result.warnings.push(...normalized.warnings)
      if (!normalized.event) {
        nonSpatialImpact(result, `${id}:impact`, id, target, action, summary, publicValue)
        continue
      }
      if (action === 'supersede') {
        normalized.event.supersedes = ref(item.after && record(item.after)?.supersedes)
          || ref(operation?.ref)
      }
      result.events.push(normalized.event)
      const itemImpact = eventImpact(normalized.event, `${id}:impact`, id, summary)
      result.impacts.push(itemImpact)
      if (!itemImpact.spatial) {
        result.warnings.push(warning(
          'event_without_geometry',
          `「${summary}」缺少可定位的信息，已保留在影响清单中。`,
          id,
        ))
      }
      continue
    }

    if (target === 'world_location' && ['create', 'update', 'delete'].includes(action)) {
      const value = action === 'delete' ? record(item.before) || publicValue : publicValue
      const existingRef = ref(operation?.ref)
      const location = normalizeLocation(value, existingRef || fallbackId, id, change, refKey)
      if (!location) {
        nonSpatialImpact(result, `${id}:impact`, id, target, action, summary, publicValue)
        continue
      }
      result.locations.push(location)
      const spatial = hasLocationGeometry(location)
      result.impacts.push(impact(`${id}:impact`, id, 'location', summary, spatial, location))
      if (!spatial) {
        result.warnings.push(warning(
          'location_without_geometry',
          `地点「${location.name}」还没有可绘制的坐标或形状，已保留在影响清单中。`,
          id,
        ))
      }
      continue
    }

    if (target === 'world_entity' && ['create', 'update', 'delete'].includes(action)) {
      const value = action === 'delete' ? record(item.before) || publicValue : publicValue
      const existingRef = ref(operation?.ref)
      const entity = normalizeEntity(value, existingRef || fallbackId, id, change, refKey)
      if (!entity) {
        nonSpatialImpact(result, `${id}:impact`, id, target, action, summary, publicValue)
        continue
      }
      result.entities.push(entity)
      const spatial = entity.canvas_x !== null && entity.canvas_y !== null
      result.impacts.push(impact(`${id}:impact`, id, 'entity', summary, spatial, entity))
      if (!spatial) {
        result.warnings.push(warning(
          'entity_without_geometry',
          `实体「${entity.name}」没有画布位置；若被移动事件引用仍可随路径预览。`,
          id,
        ))
      }
      continue
    }

    // relation / canon / plot / worldview 等并非次要变更：保留 impact + warning。
    nonSpatialImpact(result, `${id}:impact`, id, target, action, summary, publicValue)
  }

  const times = result.events.map((event) => event.time_start)
  result.previewTime = times.length ? Math.max(...times) : null
  result.summary = string(
    options.summary,
    selectedValidCount ? `AI 提案 · 已选 ${selectedValidCount} 项变更` : '未选择 AI 变更',
  )
  return result
}

function geometryPoints(location: WorldLocation): Point[] {
  const geometry = record(location.geometry)
  return points(geometry?.points ?? geometry?.polygon ?? geometry?.path)
}

function locationPoint(location: WorldLocation | undefined): Point | null {
  if (!location) return null
  if (location.coord_x !== null && location.coord_y !== null) {
    return [location.coord_x, location.coord_y]
  }
  const shape = geometryPoints(location)
  if (!shape.length) return null
  if (location.kind === 'region') {
    return [
      shape.reduce((sum, p) => sum + p[0], 0) / shape.length,
      shape.reduce((sum, p) => sum + p[1], 0) / shape.length,
    ]
  }
  return shape[0]
}

function entityPoint(entity: WorldEntity | undefined): Point | null {
  if (!entity || entity.canvas_x === null || entity.canvas_y === null) return null
  if (!Number.isFinite(entity.canvas_x) || !Number.isFinite(entity.canvas_y)) return null
  return [entity.canvas_x, entity.canvas_y]
}

function pushUniqueWarning(list: ChangeSetWarning[], item: ChangeSetWarning) {
  if (!list.some((w) => w.code === item.code && w.operationId === item.operationId && w.message === item.message)) {
    list.push(item)
  }
}

/**
 * ChangeSet → 地图幽灵层。投不上图的操作仍留在原 ChangeSet.impacts/warnings；
 * 此函数只增加几何解释，不会过滤或改写 ChangeSet。
 */
export function changeSetMapProjection(
  changeSet: ChangeSet,
  context: ChangeSetProjectionContext = {},
): ChangeSetMapProjection {
  const result: ChangeSetMapProjection = {
    ghostEntities: [],
    ghostLocations: [],
    paths: [],
    eventPoints: [],
    territories: [],
    warnings: changeSet.warnings.map((w) => ({ ...w })),
  }
  const locations: Record<string, WorldLocation> = { ...(context.locationsById || {}) }
  const entities: Record<string, WorldEntity> = { ...(context.entitiesById || {}) }
  for (const location of changeSet.locations) locations[location.id] = location
  for (const entity of changeSet.entities) entities[entity.id] = entity

  const changedLocationGhosts = new Set<string>()
  const changedEntityGhosts = new Set<string>()

  for (const event of changeSet.events) {
    const payload = event.payload
    let eventPosition = eventPoint(event, locations)
    const targetId = ref(payload.target_id)
    if (!eventPosition && targetId) eventPosition = locationPoint(locations[targetId])

    if (event.event_type === 'move') {
      const characterIds = refs(payload.character_ids)
      const explicitPath = points(payload.path)
      const from = locationPoint(locations[ref(payload.from_location_id) || ''])
      const to = locationPoint(locations[ref(payload.to_location_id) || ''])
      const path = explicitPath.length >= 2
        ? explicitPath
        : explicitPath.length === 1
          ? explicitPath
          : from && to
            ? [from, to]
            : from || to
              ? [from || to as Point]
              : []
      if (path.length >= 2) {
        result.paths.push({
          id: `${event.id}:path`,
          eventId: event.id,
          entityIds: characterIds,
          points: path,
          label: eventDisplayName(event),
          operationId: event.operationId,
        })
      } else {
        pushUniqueWarning(result.warnings, warning(
          'move_path_not_projected',
          `移动事件「${eventDisplayName(event)}」缺少可连接的两端或路径，影响项仍保留。`,
          event.operationId,
        ))
      }
      const start = path[0] || eventPosition
      for (const entityId of characterIds) {
        if (!start) continue
        const entity = entities[entityId]
        result.ghostEntities.push({
          id: `${event.id}:entity:${entityId}`,
          entityId,
          label: `${entity?.name || '未命名人物'} · 移动`,
          position: start,
          status: 'move',
          eventId: event.id,
          operationId: event.operationId,
        })
        changedEntityGhosts.add(entityId)
      }
      if (!eventPosition && start) eventPosition = start
    }

    if (event.event_type === 'death') {
      const entityId = ref(payload.character_id)
      const position = eventPosition || entityPoint(entities[entityId || ''])
      if (entityId && position) {
        eventPosition = position
        result.ghostEntities.push({
          id: `${event.id}:entity:${entityId}`,
          entityId,
          label: `${entities[entityId]?.name || '未命名人物'} · 死亡`,
          position,
          status: 'death',
          eventId: event.id,
          operationId: event.operationId,
        })
        changedEntityGhosts.add(entityId)
      }
    }

    if ((event.event_type === 'found' || event.event_type === 'destroy') && targetId) {
      const location = locations[targetId]
      const position = locationPoint(location)
      if (location && position) {
        result.ghostLocations.push({
          id: `${event.id}:location:${targetId}`,
          locationId: targetId,
          label: `${location.name} · ${event.event_type === 'found' ? '建立' : '毁灭'}`,
          position,
          status: event.event_type,
          eventId: event.id,
          operationId: event.operationId,
        })
        changedLocationGhosts.add(targetId)
      }
      const entity = entities[targetId]
      const entityPosition = eventPosition || entityPoint(entity)
      if (entity && entityPosition) {
        result.ghostEntities.push({
          id: `${event.id}:entity:${targetId}`,
          entityId: targetId,
          label: `${entity.name} · ${event.event_type === 'found' ? '建立' : '毁灭'}`,
          position: entityPosition,
          status: event.event_type,
          eventId: event.id,
          operationId: event.operationId,
        })
        changedEntityGhosts.add(targetId)
      }
    }

    if (event.event_type === 'territory_change') {
      const factionId = ref(payload.faction_id)
      if (factionId) {
        result.territories.push({
          id: `${event.id}:territory:${factionId}`,
          eventId: event.id,
          factionId,
          polygon: points(payload.polygon),
          action: string(payload.action, 'gain'),
          label: `${entities[factionId]?.name || '势力'} · 疆域变更`,
          operationId: event.operationId,
        })
      }
    }

    if (eventPosition) {
      result.eventPoints.push({
        id: `${event.id}:point`,
        eventId: event.id,
        eventType: event.event_type,
        label: eventDisplayName(event),
        position: eventPosition,
        operationId: event.operationId,
      })
    } else if (eventSpatial(event) && event.event_type !== 'territory_change') {
      pushUniqueWarning(result.warnings, warning(
        'event_not_projected',
        `事件「${eventDisplayName(event)}」引用的地点或人物没有可用坐标，影响项仍保留。`,
        event.operationId,
      ))
    }
  }

  for (const location of changeSet.locations) {
    if (changedLocationGhosts.has(location.id)) continue
    const position = locationPoint(location)
    if (!position) continue
    result.ghostLocations.push({
      id: `${changeSet.id}:location:${location.id}`,
      locationId: location.id,
      label: `${location.name} · ${location.change === 'create' ? '新建' : location.change === 'delete' ? '删除' : '修改'}`,
      position,
      status: location.change,
      eventId: null,
      operationId: location.operationId,
    })
  }

  for (const entity of changeSet.entities) {
    if (changedEntityGhosts.has(entity.id)) continue
    const position = entityPoint(entity)
    if (!position) continue
    result.ghostEntities.push({
      id: `${changeSet.id}:entity:${entity.id}`,
      entityId: entity.id,
      label: `${entity.name} · ${entity.change === 'create' ? '新建' : entity.change === 'delete' ? '删除' : '修改'}`,
      position,
      status: entity.change,
      eventId: null,
      operationId: entity.operationId,
    })
  }

  return result
}

/** 便于调用方做静态约束：本模块接受的 AI target/action 仍沿用公开协议类型。 */
export type ChangeSetProposalTarget = SettingChatTarget
export type ChangeSetProposalAction = SettingChatAction
