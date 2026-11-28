/**
 * 明确时间录入的表单逻辑（docs/next-phase/18-temporal-constraints-input.md M2 §4.4 / §6.3）。
 *
 * 纯函数：零 Vue、零 transport。与后端 schemas/world.py 的 check_time_precision 同构：
 * - exact（明确一天）：time_end == time_start；
 * - interval（一段时期）：time_end >= time_start；
 * - 存量 null / unknown 只读：编辑时按既有起止形状推导表单模式，不迁移、不改写库里别的记录。
 * 本版不提供 unknown 新建入口。
 */
import type { EventTimePrecision } from './types'
import { formatTime } from './timeFormat'

export type TimeMode = EventTimePrecision

export const TIME_MODE_OPTIONS: ReadonlyArray<{ label: string; value: TimeMode }> = [
  { label: '明确一天', value: 'exact' },
  { label: '一段时期', value: 'interval' },
]

/** 移动事件「一段时期」的默认持续天数（沿用既有默认值） */
export const MOVE_DEFAULT_DURATION_DAYS = 30

/** 新建默认：移动 = 一段时期（默认 30 天），其余 = 明确一天 */
export function defaultTimeMode(eventType: string): TimeMode {
  return eventType === 'move' ? 'interval' : 'exact'
}

/** 某类事件「一段时期」的默认结束日偏移：移动 30 天，其余从同一天起（作者再改） */
export function defaultDurationDays(eventType: string): number {
  return eventType === 'move' ? MOVE_DEFAULT_DURATION_DAYS : 0
}

/**
 * 编辑预填：保留原精度；存量 null / unknown 按既有起止形状推导——
 * 结束晚于开始 = 一段时期，否则 = 明确一天。日期原样保留，不因预填而改动。
 */
export function timeModeOf(event: Pick<{ time_precision?: string | null; time_start: number; time_end: number }, 'time_precision' | 'time_start' | 'time_end'>): TimeMode {
  if (event.time_precision === 'interval') return 'interval'
  if (event.time_precision === 'exact') return 'exact'
  return event.time_end > event.time_start ? 'interval' : 'exact'
}

/** 可写精度：只接受 exact | interval；其余（存量 unknown 等）不进写路径 */
export function isWritablePrecision(value: unknown): value is EventTimePrecision {
  return value === 'exact' || value === 'interval'
}

/** 结束日倒挂的提示；合法返回空串（exact 由表单把结束日收到开始日，不会倒挂） */
export function timeRangeProblem(mode: TimeMode, timeStart: number, timeEnd: number): string {
  if (mode === 'interval' && timeEnd < timeStart) return '结束日不能早于开始日，请调整后再记录'
  return ''
}

/** 从「一段时期」收成「明确一天」：保存后结束日将收拢到开始日——必须明说，不静默改 */
export function collapseNotice(mode: TimeMode, existing: Pick<{ time_start: number; time_end: number }, 'time_start' | 'time_end'> | null): string {
  if (!existing || mode !== 'exact' || existing.time_end <= existing.time_start) return ''
  return `保存后结束日将与开始日相同：${formatTime(existing.time_end)} 收拢为 ${formatTime(existing.time_start)}`
}

/** 提交形状：exact 结束日 = 开始日；interval 结束日取表单（调用方已先拦倒挂） */
export function submitTimes(mode: TimeMode, timeStart: number, timeEnd: number): { time_start: number; time_end: number; time_precision: TimeMode } {
  return {
    time_start: timeStart,
    time_end: mode === 'interval' ? timeEnd : timeStart,
    time_precision: mode,
  }
}

/**
 * 事件的时刻文案：只有可判定精度（空 / exact / interval）才显示数值日期，其余（存量 unknown 等）
 * 显示「日期不详」——与事实检查 factCheckEventLabel 同口径，不把占位数值伪装成确定日期。
 */
export function eventTimeLabel(event: { time_start: number; time_precision?: string | null }): string {
  const precision = event.time_precision
  const decidable = precision == null || precision === '' || precision === 'exact' || precision === 'interval'
  return decidable ? formatTime(event.time_start) : '日期不详'
}
