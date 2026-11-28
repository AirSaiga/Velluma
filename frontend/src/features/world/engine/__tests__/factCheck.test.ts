/**
 * 对拍口径：事实检查的展示逻辑（engine/factCheck.ts 纯函数；可校验叙事事实层 MVP §7）。
 * - 结论三分：有冲突 / 无冲突 / 没有可核对的内容（空世界，或只有不参与检查的记录）；
 * - 折叠说明：资料不足只计数、不显示为错误；未纳入的记录有才说；
 * - 关联事件：只有已载入的正式事件可定位，其余只显示稳定标题；报告索引里没有的不渲染、不伪造；
 * - 上屏文案无工程术语；后端新增分类时前端不露出工程名。
 */
import { describe, expect, it } from 'vitest'
import type {
  WorldFactCheckResult,
  WorldFactEventRef,
  WorldFactFinding,
  WorldFactFindingKind,
} from '../../../../services/api/domain/world.api'
import {
  FACT_FINDING_KIND_LABELS,
  FACT_UNKNOWN_REASON_LABELS,
  UNKNOWN_FACT_KIND_LABEL,
  factCheckCoverageNote,
  factCheckEventLabel,
  factCheckEventsById,
  factCheckHeadline,
  factCheckOutcome,
  factCheckSkippedNote,
  factCheckUnknownNote,
  factFindingKindLabel,
  findingEventLinks,
  findingKey,
} from '../factCheck'

const JARGON = /payload|uuid|superseded|edge|graph|sql|entity_id|event_id|causes|kind|unknown|JSON|API/i

function event(id: string, title: string, time_start = 100, time_precision: string | null = null): WorldFactEventRef {
  return { id, title, event_type: 'custom', time_start, time_end: time_start, time_precision, chapter_ref: null }
}

function finding(patch: Partial<WorldFactFinding> = {}): WorldFactFinding {
  return {
    kind: 'action_after_death',
    severity: 'error',
    message: '「林尘」已在 第1年4月11日 死亡（林尘之死），但 第1年7月21日 的「远行」里林尘仍在移动',
    event_ids: ['e1', 'e2'],
    entity_ids: ['x1'],
    location_ids: [],
    evidence: { source_type: 'event', source_id: 'e2' },
    ...patch,
  }
}

function report(patch: Partial<WorldFactCheckResult> = {}): WorldFactCheckResult {
  return {
    book_id: 'b1',
    checked: 0,
    findings: [],
    unknown_count: 0,
    excluded: { superseded_events: 0, candidates: 0, edges_on_superseded: 0 },
    scope: { events: 0, entities: 0, locations: 0, relations: 0, edges: 0 },
    events: [],
    ...patch,
  }
}

describe('结论三分', () => {
  it('有冲突看冲突数；核对过且没有冲突=未发现；一处都没核对到=没有可核对的内容', () => {
    expect(factCheckOutcome(report({ checked: 2, findings: [finding()] }))).toBe('conflicts')
    expect(factCheckOutcome(report({ checked: 3 }))).toBe('clean')
    expect(factCheckOutcome(report())).toBe('nothing')
    expect(factCheckOutcome(report({ checked: 0, unknown_count: 2 }))).toBe('clean')
  })

  it('标题文案', () => {
    expect(factCheckHeadline(report({ findings: [finding(), finding()] }))).toBe('发现 2 处明确冲突')
    expect(factCheckHeadline(report({ checked: 5 }))).toBe('未发现明确冲突')
    expect(factCheckHeadline(report())).toBe('没有可核对的记录')
  })
})

describe('折叠说明：资料不足不是错误', () => {
  it('已核对多少处；资料不足只在大于 0 时折叠成一句', () => {
    expect(factCheckCoverageNote(report({ checked: 12 }))).toBe('已核对 12 处。')
    expect(factCheckCoverageNote(report({ checked: 12, unknown_count: 3 }))).toBe(
      '已核对 12 处，另有 3 处资料不足，未作判断。',
    )
  })

  it('资料不足带原因计数（后端稳定键 → 作者语言），让作者知道差在哪', () => {
    expect(
      factCheckUnknownNote(report({ unknown_count: 2, unknown_reasons: { death_without_subject: 2 } })),
    ).toBe('另有 2 处资料不足，未作判断（2 条死亡记录没写明是谁）')
    expect(
      factCheckUnknownNote(
        report({ unknown_count: 3, unknown_reasons: { edge_time_unknown: 2, action_time_unknown: 1 } }),
      ),
    ).toBe('另有 3 处资料不足，未作判断（2 条先后约束的时间不详、1 处生死核对的时间不详）')
  })

  it('原因键前端不认识时不露出工程名；全不认识就只报总数', () => {
    expect(factCheckUnknownNote(report({ unknown_count: 2, unknown_reasons: { quantum_fluctuation: 2 } }))).toBe(
      '另有 2 处资料不足，未作判断',
    )
    const mixed = factCheckUnknownNote(
      report({ unknown_count: 3, unknown_reasons: { unparsable_reference: 1, quantum_fluctuation: 2 } }),
    )
    expect(mixed).toBe('另有 3 处资料不足，未作判断（1 处引用无法识别）')
    expect(mixed).not.toMatch(JARGON)
    expect(Object.values(FACT_UNKNOWN_REASON_LABELS).join(' ')).not.toMatch(JARGON)
  })

  it('没有可核对的内容时给下一步，不报「已核对 0 处」', () => {
    expect(factCheckCoverageNote(report())).toBe('记几条事件、关系或先后约束之后，再回来检查。')
  })

  it('未纳入检查的记录：有才说，全零返回空串', () => {
    expect(factCheckSkippedNote(report())).toBe('')
    expect(
      factCheckSkippedNote(report({ excluded: { superseded_events: 0, candidates: 6, edges_on_superseded: 0 } })),
    ).toBe('未纳入检查：6 条待确认或已否决的候选。')
    expect(
      factCheckSkippedNote(report({ excluded: { superseded_events: 2, candidates: 1, edges_on_superseded: 3 } })),
    ).toBe('未纳入检查：2 条被修订的旧记录、1 条待确认或已否决的候选、3 条碰到旧记录的先后约束。')
  })
})

describe('分类短标', () => {
  it('六类稳定分类都有作者语言短标，且不含工程术语', () => {
    const kinds: WorldFactFindingKind[] = [
      'action_after_death',
      'temporal_time_conflict',
      'temporal_cycle',
      'temporal_self_loop',
      'cross_book_reference',
      'dangling_reference',
    ]
    expect(Object.keys(FACT_FINDING_KIND_LABELS).sort()).toEqual([...kinds].sort())
    for (const kind of kinds) {
      expect(factFindingKindLabel(kind)).not.toBe(UNKNOWN_FACT_KIND_LABEL)
      expect(factFindingKindLabel(kind)).not.toMatch(JARGON)
    }
  })

  it('后端新增分类：兜底「需要核对」，不露出工程名', () => {
    expect(factFindingKindLabel('temporal_quantum_paradox')).toBe('需要核对')
    expect(UNKNOWN_FACT_KIND_LABEL).not.toMatch(JARGON)
  })
})

describe('关联事件：能定位的才可点', () => {
  const events = [event('e1', '林尘之死', 100), event('e2', '远行', 200)]

  it('按 event_ids 顺序去重；已载入的才 locatable', () => {
    const links = findingEventLinks(
      finding({ event_ids: ['e2', 'e1', 'e2'] }),
      factCheckEventsById(report({ events })),
      new Set(['e1']),
    )
    expect(links.map((link) => [link.event.id, link.locatable])).toEqual([
      ['e2', false],
      ['e1', true],
    ])
  })

  it('报告索引里没有的事件不渲染——没有稳定标题可显示，也不伪造', () => {
    const links = findingEventLinks(finding({ event_ids: ['e1', 'gone'] }), factCheckEventsById(report({ events })), new Set(['e1', 'gone']))
    expect(links.map((link) => link.event.id)).toEqual(['e1'])
  })

  it('事件标签：稳定标题 + 日期；日期不详的不伪造日期', () => {
    expect(factCheckEventLabel(event('e1', '远行', 200))).toBe('「远行」· 第1年7月21日')
    expect(factCheckEventLabel(event('e1', '日期不详之行', 500, 'unknown'))).toBe('「日期不详之行」· 日期不详')
    expect(factCheckEventLabel(event('e1', '约数日期之行', 500, 'circa'))).toBe('「约数日期之行」· 日期不详')
    expect(factCheckEventLabel(event('e1', '区间之行', 500, 'interval'))).toBe('「区间之行」· 第2年5月16日')
  })

  it('列表项 key 稳定且不同来源不撞', () => {
    const a = findingKey(finding(), 0)
    expect(findingKey(finding(), 0)).toBe(a)
    expect(findingKey(finding({ evidence: { source_id: 'other' } }), 0)).not.toBe(a)
    expect(findingKey(finding(), 1)).not.toBe(a)
  })
})
