import type { WorldEvent, WorldLocation } from './types'
import { eventDisplayName } from './eventTemplates'
import { formatTime } from './timeFormat'

/**
 * 世界页统一取景框（纯数据、纯函数）。
 *
 * 对象、时刻、地点与正文出处是正交信息：进入地点内部只换地点，不会把
 * 正在看的事件时刻或「来自第几章 / 哪段正文」冲掉。所有 builder 都返回
 * 新对象，调用方可以直接放进 Vue ref，无需关心 Leaflet 或路由。
 */

export type WorldFocusObjectType = 'entity' | 'location' | 'event' | 'foreshadow' | 'truth'

export interface WorldFocusObject {
  type: WorldFocusObjectType
  id: string
  label: string
}

export interface WorldFocusLocation {
  id: string
  name: string
  parentId: string | null
  point: [number, number] | null
}

export interface WorldFocusChapter {
  chapterId: string
  chapterNumber: number | null
  title: string
}

export interface WorldFocusSelection {
  chapterId: string | null
  start: number
  end: number
  text: string
}

export interface WorldFocus {
  object: WorldFocusObject | null
  time: number | null
  location: WorldFocusLocation | null
  sourceChapter: WorldFocusChapter | null
  sourceSelection: WorldFocusSelection | null
  /** 作者语言的一行式摘要；每次组合后由 worldFocusLabel 重新生成。 */
  label: string
}

export interface WorldFocusChapterInput {
  chapterId?: string
  id?: string
  chapterNumber?: number | null
  chapter_number?: number | null
  title?: string | null
  chapterName?: string | null
  chapter_name?: string | null
}

export interface WorldFocusSelectionInput {
  chapterId?: string | null
  chapter_id?: string | null
  start: number
  end?: number
  length?: number
  text?: string
}

export const EMPTY_WORLD_FOCUS: Readonly<WorldFocus> = Object.freeze({
  object: null,
  time: null,
  location: null,
  sourceChapter: null,
  sourceSelection: null,
  label: '未选择世界对象',
})

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function text(value: unknown, fallback = ''): string {
  return typeof value === 'string' && value.trim() ? value.trim() : fallback
}

function normalizeLocation(location: WorldLocation | WorldFocusLocation): WorldFocusLocation {
  if ('coord_x' in location) {
    const point = finite(location.coord_x) && finite(location.coord_y)
      ? [location.coord_x, location.coord_y] as [number, number]
      : null
    return {
      id: text(location.id),
      name: text(location.name, '未命名地点'),
      parentId: typeof location.parent_id === 'string' ? location.parent_id : null,
      point,
    }
  }
  return {
    id: text(location.id),
    name: text(location.name, '未命名地点'),
    parentId: typeof location.parentId === 'string' ? location.parentId : null,
    point: location.point && finite(location.point[0]) && finite(location.point[1])
      ? [location.point[0], location.point[1]]
      : null,
  }
}

function chapterLabel(chapter: WorldFocusChapter): string {
  const number = chapter.chapterNumber == null ? '' : `第${chapter.chapterNumber}章`
  if (number && chapter.title) return `${number}《${chapter.title}》`
  return number || (chapter.title ? `《${chapter.title}》` : '当前章节')
}

/** 统一生成上屏标签，不把 type、id 等工程字段直接暴露给作者。 */
export function worldFocusLabel(focus: Omit<WorldFocus, 'label'> | WorldFocus): string {
  const parts: string[] = []
  const objectName = focus.object?.label || ''
  const locationName = focus.location?.name || ''
  if (objectName) parts.push(objectName)
  if (locationName && locationName !== objectName) parts.push(locationName)
  if (parts.length === 0) parts.push('此刻此地')
  if (finite(focus.time)) parts.push(formatTime(focus.time))
  if (focus.sourceChapter) parts.push(`出自${chapterLabel(focus.sourceChapter)}`)
  if (focus.sourceSelection) parts.push('正文选段')
  return parts.join(' · ')
}

function compose(
  focus: WorldFocus,
  patch: Partial<Omit<WorldFocus, 'label'>>,
): WorldFocus {
  const next = { ...focus, ...patch }
  return { ...next, label: worldFocusLabel(next) }
}

/** 可从任意已有片段创建；缺省信息保持为空，不伪造时刻或出处。 */
export function createWorldFocus(initial: Partial<WorldFocus> = {}): WorldFocus {
  const base: WorldFocus = {
    ...EMPTY_WORLD_FOCUS,
    ...initial,
    location: initial.location ? normalizeLocation(initial.location) : null,
  }
  return { ...base, label: worldFocusLabel(base) }
}

/** 通用对象入口；具体对象也可用下面的 focusEntity / focusTruth 等语义入口。 */
export function focusObject(focus: WorldFocus, object: WorldFocusObject | null): WorldFocus {
  return compose(focus, { object: object ? { ...object, label: text(object.label, '未命名对象') } : null })
}

export function focusEntity(
  focus: WorldFocus,
  entity: { id: string; name?: string },
): WorldFocus {
  return focusObject(focus, {
    type: 'entity',
    id: entity.id,
    label: text(entity.name, '未命名实体'),
  })
}

export function focusForeshadow(
  focus: WorldFocus,
  foreshadow: { id: string; content?: string; label?: string },
): WorldFocus {
  return focusObject(focus, {
    type: 'foreshadow',
    id: foreshadow.id,
    label: text(foreshadow.label, text(foreshadow.content, '未命名伏笔')),
  })
}

export function focusTruth(
  focus: WorldFocus,
  truth: { id: string; label?: string; content?: string; public_text?: string },
): WorldFocus {
  return focusObject(focus, {
    type: 'truth',
    id: truth.id,
    label: text(truth.label, text(truth.public_text, text(truth.content, '未命名真相'))),
  })
}

export function focusTime(focus: WorldFocus, time: number | null): WorldFocus {
  return compose(focus, { time: finite(time) ? time : null })
}

/**
 * 地点下钻只更新地点。对象、time、sourceChapter、sourceSelection 原样保留；
 * 因而「事件 → 事件地点 → 房间」仍停在事件发生的那一刻。
 */
export function focusLocation(
  focus: WorldFocus,
  location: WorldLocation | WorldFocusLocation | null,
): WorldFocus {
  return compose(focus, { location: location ? normalizeLocation(location) : null })
}

function isLocation(value: WorldLocation | Record<string, WorldLocation>): value is WorldLocation {
  return 'coord_x' in value && 'coord_y' in value && typeof value.id === 'string'
}

/**
 * 事件取景同时固定事件对象、time_start 和地点，绝不只飞地图而漏掉时间。
 * 第二参既可传单个地点，也可传 locationsById；省略时仍保留 location_id。
 * 可选第三参用于保留正文出处等既有上下文。
 */
export function focusEvent(
  event: WorldEvent,
  locationOrLocations?: WorldLocation | Record<string, WorldLocation> | null,
  base: WorldFocus = createWorldFocus(),
): WorldFocus {
  let location: WorldLocation | null = null
  if (locationOrLocations) {
    location = isLocation(locationOrLocations)
      ? locationOrLocations
      : locationOrLocations[event.location_id || ''] || null
  }
  if (!location && event.location_id) {
    // 地点详情尚未载入也不丢关联：保留 id，名称让地点标签让位给事件名。
    return compose(base, {
      object: { type: 'event', id: event.id, label: eventDisplayName(event) },
      time: event.time_start,
      location: { id: event.location_id, name: '', parentId: null, point: null },
    })
  }
  const withLocation = focusLocation(base, location)
  return compose(withLocation, {
    object: { type: 'event', id: event.id, label: eventDisplayName(event) },
    time: event.time_start,
  })
}

export function focusSourceChapter(
  focus: WorldFocus,
  chapter: WorldFocusChapterInput | null,
): WorldFocus {
  if (!chapter) return compose(focus, { sourceChapter: null })
  const rawNumber = chapter.chapterNumber ?? chapter.chapter_number
  return compose(focus, {
    sourceChapter: {
      chapterId: text(chapter.chapterId, text(chapter.id)),
      chapterNumber: finite(rawNumber) ? rawNumber : null,
      title: text(chapter.title, text(chapter.chapterName, text(chapter.chapter_name))),
    },
  })
}

export function focusSourceSelection(
  focus: WorldFocus,
  selection: WorldFocusSelectionInput | null,
): WorldFocus {
  if (!selection || !finite(selection.start)) return compose(focus, { sourceSelection: null })
  const start = Math.max(0, Math.floor(selection.start))
  const inferredEnd = finite(selection.length) ? start + Math.max(0, Math.floor(selection.length)) : start
  const end = Math.max(start, Math.floor(finite(selection.end) ? selection.end : inferredEnd))
  return compose(focus, {
    sourceSelection: {
      chapterId: text(selection.chapterId, text(selection.chapter_id)) || null,
      start,
      end,
      text: typeof selection.text === 'string' ? selection.text : '',
    },
  })
}
