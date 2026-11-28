/**
 * 事实检查的展示逻辑（可校验叙事事实层 MVP，docs/next-phase/17-verifiable-narrative-facts-mvp.md §7）。
 *
 * 纯函数：零 Vue、零 transport。每条冲突的正文（message）由后端拼装，这里只负责
 * - 结论三分：有冲突 / 无冲突 / 没有可核对的内容（空世界，或只有不参与检查的记录）；
 * - 折叠说明：已核对多少处、多少处资料不足未作判断、哪些记录未纳入检查；
 * - 关联事件：只有「当前已载入的正式事件」才可定位（WorldFocus），
 *   其余只显示稳定标题，不假装可点击。
 * 未知是合法值：资料不足只计数，永远不进冲突列表。
 */
import type {
  WorldFactCheckResult,
  WorldFactEventRef,
  WorldFactFinding,
} from '../../../services/api/domain/world.api'
import { formatTime } from './timeFormat'

/** conflicts=有确定冲突；clean=核对过且没有冲突；nothing=没有可核对的内容 */
export type FactCheckOutcome = 'conflicts' | 'clean' | 'nothing'

type OutcomeInput = Pick<WorldFactCheckResult, 'checked' | 'unknown_count' | 'findings'>

/** kind → 作者语言短标（正文是 message；短标只用于扫读与分组） */
export const FACT_FINDING_KIND_LABELS: Readonly<Record<string, string>> = {
  action_after_death: '死后行动',
  temporal_time_conflict: '先后与日期不符',
  temporal_cycle: '先后排不成线',
  temporal_self_loop: '先后排不成线',
  cross_book_reference: '串到了别的书',
  dangling_reference: '引用失效',
}

/** 兜底文案：后端新增分类时前端不至于露出工程名 */
export const UNKNOWN_FACT_KIND_LABEL = '需要核对'

/** 资料不足的原因（后端 unknown_reasons 稳定键）→ 作者语言的量词短语 */
export const FACT_UNKNOWN_REASON_LABELS: Readonly<Record<string, string>> = {
  death_without_subject: '条死亡记录没写明是谁',
  action_time_unknown: '处生死核对的时间不详',
  ambiguous_mention: '处记录提到了死者，但看不出是否在行动',
  edge_time_unknown: '条先后约束的时间不详',
  edge_kind_unknown: '条先后约束的类型无法识别',
  unparsable_reference: '处引用无法识别',
}

export function factFindingKindLabel(kind: string): string {
  return FACT_FINDING_KIND_LABELS[kind] || UNKNOWN_FACT_KIND_LABEL
}

/** 报告结论：有冲突看冲突；没冲突但核对过=干净；一处都没核对到=没有可检查的内容。 */
export function factCheckOutcome(result: OutcomeInput): FactCheckOutcome {
  if (result.findings.length > 0) return 'conflicts'
  if (result.checked + result.unknown_count === 0) return 'nothing'
  return 'clean'
}

export function factCheckHeadline(result: OutcomeInput): string {
  const outcome = factCheckOutcome(result)
  if (outcome === 'conflicts') return `发现 ${result.findings.length} 处明确冲突`
  if (outcome === 'clean') return '未发现明确冲突'
  return '没有可核对的记录'
}

/** 「另有 N 处资料不足，未作判断」+ 折叠的原因计数；没有资料不足则返回空串。 */
export function factCheckUnknownNote(
  result: Pick<WorldFactCheckResult, 'unknown_count' | 'unknown_reasons'>,
): string {
  if (!(result.unknown_count > 0)) return ''
  const reasons = Object.entries(result.unknown_reasons || {})
    .filter(([key, count]) => count > 0 && key in FACT_UNKNOWN_REASON_LABELS)
    .map(([key, count]) => `${count} ${FACT_UNKNOWN_REASON_LABELS[key]}`)
  const head = `另有 ${result.unknown_count} 处资料不足，未作判断`
  return reasons.length ? `${head}（${reasons.join('、')}）` : head
}

/** 覆盖说明：已核对多少处；资料不足只折叠成一句，不显示为错误。 */
export function factCheckCoverageNote(result: OutcomeInput & Pick<WorldFactCheckResult, 'unknown_reasons'>): string {
  if (factCheckOutcome(result) === 'nothing') {
    return '记几条事件、关系或先后约束之后，再回来检查。'
  }
  return [`已核对 ${result.checked} 处`, factCheckUnknownNote(result)].filter(Boolean).join('，') + '。'
}

type ExcludedInput = Pick<WorldFactCheckResult, 'excluded'>

/** 未纳入检查的记录（被修订的旧记录、待确认候选等）：有才说，没有返回空串。 */
export function factCheckSkippedNote(result: ExcludedInput): string {
  const excluded = result.excluded
  const parts: string[] = []
  if (excluded?.superseded_events) parts.push(`${excluded.superseded_events} 条被修订的旧记录`)
  if (excluded?.candidates) parts.push(`${excluded.candidates} 条待确认或已否决的候选`)
  if (excluded?.edges_on_superseded) parts.push(`${excluded.edges_on_superseded} 条碰到旧记录的先后约束`)
  return parts.length ? `未纳入检查：${parts.join('、')}。` : ''
}

export function factCheckEventsById(result: Pick<WorldFactCheckResult, 'events'>): Map<string, WorldFactEventRef> {
  return new Map((result.events || []).map((event) => [event.id, event]))
}

export interface FactCheckEventLink {
  event: WorldFactEventRef
  /** 已载入的正式事件才能定位；未载入（已修订 / 不在当前账上）只显示标题 */
  locatable: boolean
}

/**
 * 一条冲突关联的事件（去重保序）。报告索引里没有的事件不渲染——没有稳定标题可显示，
 * 也不伪造。
 */
export function findingEventLinks(
  finding: Pick<WorldFactFinding, 'event_ids'>,
  eventsById: ReadonlyMap<string, WorldFactEventRef>,
  loadedEventIds: ReadonlySet<string>,
): FactCheckEventLink[] {
  const seen = new Set<string>()
  const links: FactCheckEventLink[] = []
  for (const id of finding.event_ids || []) {
    if (seen.has(id)) continue
    seen.add(id)
    const event = eventsById.get(id)
    if (event) links.push({ event, locatable: loadedEventIds.has(id) })
  }
  return links
}

/** 事件标签：「稳定标题」· 第N年M月D日；日期不详（精度 unknown）不伪造日期。 */
export function factCheckEventLabel(event: Pick<WorldFactEventRef, 'title' | 'time_start' | 'time_precision'>): string {
  // 与后端 _DECIDABLE_PRECISIONS 同口径：只有空值 / exact / interval 可展示数值日期；
  // unknown 以及尚未认识的精度都不能把占位数值伪装成确定日期。
  const precision = event.time_precision
  const decidable = precision == null || precision === '' || precision === 'exact' || precision === 'interval'
  const when = decidable ? formatTime(event.time_start) : '日期不详'
  return `「${event.title}」· ${when}`
}

/** 列表项的稳定 key：同 kind 同来源的冲突靠序号区分，重排不会串行。 */
export function findingKey(finding: WorldFactFinding, index: number): string {
  const source = finding.evidence?.source_id || finding.evidence?.edge_id || ''
  return `${index}:${finding.kind}:${source}:${(finding.event_ids || []).join(',')}`
}
