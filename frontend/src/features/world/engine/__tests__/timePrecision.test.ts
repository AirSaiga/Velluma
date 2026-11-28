/**
 * 对拍口径：明确时间录入的表单逻辑纯函数（docs/next-phase/18-temporal-constraints-input.md M2 §4.4 / §6.3）。
 * - 默认：移动新建默认一段时期（默认 30 天），其余默认明确一天；
 * - 编辑保留原精度；存量 null / unknown 按既有起止形状推导，不改日期；
 * - exact 结束日 = 开始日；interval 结束日 ≥ 开始日，倒挂给中文提示；
 * - 从一段时期收成明确一天要明示「保存后结束日将与开始日相同」；
 * - 只有两种模式：没有「日期不详」（unknown）入口。
 */
import { describe, expect, it } from 'vitest'
import {
  MOVE_DEFAULT_DURATION_DAYS,
  TIME_MODE_OPTIONS,
  collapseNotice,
  defaultDurationDays,
  defaultTimeMode,
  eventTimeLabel,
  isWritablePrecision,
  submitTimes,
  timeModeOf,
  timeRangeProblem,
} from '../timePrecision'

describe('新建默认', () => {
  it('移动 = 一段时期（默认 30 天），其余 = 明确一天', () => {
    expect(defaultTimeMode('move')).toBe('interval')
    for (const type of ['birth', 'death', 'battle', 'territory_change', 'found', 'destroy', 'alliance', 'war_declare', 'coronation', 'custom']) {
      expect(defaultTimeMode(type)).toBe('exact')
    }
    expect(MOVE_DEFAULT_DURATION_DAYS).toBe(30)
    expect(defaultDurationDays('move')).toBe(30)
    expect(defaultDurationDays('battle')).toBe(0)
  })
})

describe('编辑预填：保留原精度', () => {
  it('显式精度原样保留', () => {
    expect(timeModeOf({ time_precision: 'interval', time_start: 100, time_end: 100 })).toBe('interval')
    expect(timeModeOf({ time_precision: 'exact', time_start: 100, time_end: 130 })).toBe('exact')
  })

  it('存量 null / unknown 按既有起止形状推导，日期不被改写', () => {
    expect(timeModeOf({ time_precision: null, time_start: 100, time_end: 130 })).toBe('interval')
    expect(timeModeOf({ time_precision: null, time_start: 100, time_end: 100 })).toBe('exact')
    expect(timeModeOf({ time_start: 100, time_end: 130 })).toBe('interval')
    expect(timeModeOf({ time_precision: 'unknown', time_start: 500, time_end: 501 })).toBe('interval')
    expect(timeModeOf({ time_precision: 'circa', time_start: 500, time_end: 500 })).toBe('exact')
  })

  it('只有 exact / interval 可写；unknown 等只读值不进写路径', () => {
    expect(isWritablePrecision('exact')).toBe(true)
    expect(isWritablePrecision('interval')).toBe(true)
    expect(isWritablePrecision('unknown')).toBe(false)
    expect(isWritablePrecision(null)).toBe(false)
  })
})

describe('起止与精度', () => {
  it('一段时期结束倒挂给提示，同一天合法；明确一天不会倒挂', () => {
    expect(timeRangeProblem('interval', 100, 99)).toBe('结束日不能早于开始日，请调整后再记录')
    expect(timeRangeProblem('interval', 100, 100)).toBe('')
    expect(timeRangeProblem('interval', 100, 130)).toBe('')
    expect(timeRangeProblem('exact', 100, 50)).toBe('')
  })

  it('提交形状：明确一天把结束日收到开始日；一段时期保留结束日并带精度', () => {
    expect(submitTimes('exact', 100, 130)).toEqual({ time_start: 100, time_end: 100, time_precision: 'exact' })
    expect(submitTimes('interval', 100, 130)).toEqual({ time_start: 100, time_end: 130, time_precision: 'interval' })
  })
})

describe('收成一天的提示', () => {
  it('编辑既有区间、切到明确一天：明示结束日将收拢到开始日', () => {
    expect(collapseNotice('exact', { time_start: 10, time_end: 50 })).toBe('保存后结束日将与开始日相同：第1年2月21日 收拢为 第1年1月11日')
  })

  it('仍是一段时期、既有记录本就是一天、或新建：都不提示', () => {
    expect(collapseNotice('interval', { time_start: 10, time_end: 50 })).toBe('')
    expect(collapseNotice('exact', { time_start: 10, time_end: 10 })).toBe('')
    expect(collapseNotice('exact', null)).toBe('')
  })
})

describe('分段选项', () => {
  it('只有「明确一天 / 一段时期」两项，没有日期不详入口', () => {
    expect(TIME_MODE_OPTIONS.map((o) => o.value)).toEqual(['exact', 'interval'])
    expect(TIME_MODE_OPTIONS.map((o) => o.label)).toEqual(['明确一天', '一段时期'])
    expect(TIME_MODE_OPTIONS.some((o) => /不详|unknown/i.test(`${o.label}${o.value}`))).toBe(false)
  })
})

describe('时刻文案', () => {
  it('可判定精度显示数值日期；存量 unknown 等显示「日期不详」，不伪造日期', () => {
    expect(eventTimeLabel({ time_start: 100, time_precision: 'exact' })).toBe('第1年4月11日')
    expect(eventTimeLabel({ time_start: 100, time_precision: 'interval' })).toBe('第1年4月11日')
    expect(eventTimeLabel({ time_start: 100, time_precision: null })).toBe('第1年4月11日')
    expect(eventTimeLabel({ time_start: 100 })).toBe('第1年4月11日')
    expect(eventTimeLabel({ time_start: 500, time_precision: 'unknown' })).toBe('日期不详')
    expect(eventTimeLabel({ time_start: 500, time_precision: 'circa' })).toBe('日期不详')
  })
})
