/**
 * 先后约束的展示逻辑（docs/next-phase/18-temporal-constraints-input.md M1）。
 *
 * 纯函数：零 Vue、零 transport。与后端 services/world/temporal_edges.py 同构——
 * 「A before B」与「A after B」是同一条事实的两种说法，方向换算只此一处：
 *   A before B → earlier=A, later=B；A after B → earlier=B, later=A
 * 服务端落库一律规范成 before；这里负责把库里的行（含存量 after）说成作者语言。
 */
import type {
  WorldEventEdge,
  WorldEventEdgeCreate,
  WorldEventEdgeKind,
} from '../../../services/api/domain/world.api'
import { formatGenerationError } from '../../../shared/utils/errorText'

export interface EdgeDirection {
  earlier: string
  later: string
}

/** 约束行 → 规范方向；类型无法识别 = null（不猜，与事实检查同口径） */
export function normalizeEdge(
  subjectId: string,
  objectId: string,
  kind: string | null | undefined,
): EdgeDirection | null {
  const normalized = (kind || '').trim().toLowerCase()
  if (normalized === 'before') return { earlier: subjectId, later: objectId }
  if (normalized === 'after') return { earlier: objectId, later: subjectId }
  return null
}

/** 两条约束是否同一条事实（after 与反向 before 同义） */
export function sameConstraint(a: EdgeDirection | null, b: EdgeDirection | null): boolean {
  return !!a && !!b && a.earlier === b.earlier && a.later === b.later
}

/** 「甲」在「乙」之前 / 之后；类型无法识别时不伪造方向 */
export function edgeSentence(
  edge: Pick<WorldEventEdge, 'subject_event_id' | 'object_event_id' | 'kind'>,
  titleOf: (eventId: string) => string,
): string {
  const subject = `「${titleOf(edge.subject_event_id)}」`
  const object = `「${titleOf(edge.object_event_id)}」`
  const kind = (edge.kind || '').trim().toLowerCase()
  if (kind === 'before') return `${subject}在${object}之前`
  if (kind === 'after') return `${subject}在${object}之后`
  return `${subject}与${object}之间有一条先后要求（类型无法识别）`
}

/** 当前事件相对另一端的位置：当前事件在前 / 在后 / 无法识别 */
export type ConstraintSide = 'before' | 'after' | 'unknown'

export interface TemporalConstraintView {
  id: string
  /** 另一端事件 id */
  otherEventId: string
  /** 作者语言句子（已按库里方向换算） */
  text: string
  /** 当前事件在另一事件之前 / 之后 */
  side: ConstraintSide
  /** 另一端是否是当前已载入的正式事件（否则是已修订或不在账上，只显示回退标题） */
  otherLoaded: boolean
}

const UNLOADED_TITLE = '一条已修订的记录'

/**
 * 与某条事件有关的全部约束（当前事件是 subject 或 object），按创建顺序。
 * titleOf：已载入的正式事件 → 稳定标题；已修订 / 不在当前账上 → null（只显示回退标题，不假装可定位）。
 */
export function constraintsTouching(
  edges: readonly WorldEventEdge[],
  eventId: string,
  titleOf: (eventId: string) => string | null,
): TemporalConstraintView[] {
  const out: TemporalConstraintView[] = []
  for (const edge of edges) {
    const isSubject = edge.subject_event_id === eventId
    const isObject = edge.object_event_id === eventId
    if (!isSubject && !isObject) continue
    const otherEventId = isSubject ? edge.object_event_id : edge.subject_event_id
    const otherLoaded = titleOf(otherEventId) !== null
    const direction = normalizeEdge(edge.subject_event_id, edge.object_event_id, edge.kind)
    let side: ConstraintSide = 'before'
    if (direction) side = direction.earlier === eventId ? 'before' : 'after'
    out.push({
      id: edge.id,
      otherEventId,
      text: edgeSentence(edge, (id) => titleOf(id) ?? UNLOADED_TITLE),
      side,
      otherLoaded,
    })
  }
  return out
}

/** 可选的目标事件：除当前事件外的正式事件，按时间正序（同刻按记录顺序）；保留输入类型供调用方取显示名 */
export function candidateTargets<T extends { id: string; time_start: number; sequence_num: number }>(
  events: readonly T[],
  currentEventId: string,
): T[] {
  return events
    .filter((ev) => ev.id !== currentEventId)
    .sort((a, b) => a.time_start - b.time_start || a.sequence_num - b.sequence_num)
}

/** 作者选择「当前事件在目标之前 / 之后」→ 创建请求（服务端规范化落库） */
export function edgeCreateRequest(
  currentEventId: string,
  targetEventId: string,
  kind: WorldEventEdgeKind,
): WorldEventEdgeCreate {
  return { subject_event_id: currentEventId, object_event_id: targetEventId, kind }
}

export const TEMPORAL_CYCLE_CODE = 'temporal_cycle'

/** 约束列表的加载状态（容器状态机与展示组件共用） */
export type TemporalEdgeLoadStatus = 'idle' | 'loading' | 'error' | 'done'

/** 保存失败是不是「会与已有记录形成矛盾」（后端 409 + code） */
export function isCycleConflict(error: unknown): boolean {
  const err = error as { status?: number; code?: string } | null
  return err?.status === 409 || err?.code === TEMPORAL_CYCLE_CODE
}

/** 失败文案：后端给的中文说明优先，网络异常等技术原文经 formatGenerationError 归一 */
export function temporalErrorText(error: unknown, fallback = '未知错误'): string {
  if (error instanceof Error && error.message) return formatGenerationError(error.message)
  return fallback
}

/** 约束列表为空时的一句话（作者语言） */
export function emptyConstraintsText(eventTitle: string): string {
  return `「${eventTitle}」还没有和别的事件排过先后。`
}

/** 保存成功后的一句话：新建 / 已有同一条 */
export function savedConstraintText(text: string, deduplicated: boolean): string {
  return deduplicated ? `这条先后要求已有记录：${text}` : `已记下：${text}`
}
