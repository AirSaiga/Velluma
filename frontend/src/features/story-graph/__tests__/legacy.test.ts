/**
 * 旧剧情结构只读判定对拍（一书一权威，设计 05 §7.3）。
 */
import { describe, expect, it } from 'vitest'
import type { GraphPayload } from '../../../services/api/domain/storyGraph.api'
import { bookHasOutline, hasStoryGraph, legacyNoticeText, legacyState } from '../engine/legacy'

describe('legacyState', () => {
  it('未启用画布：旧页照常可写，无导入动作', () => {
    expect(legacyState({ hasGraph: false, hasOutline: true })).toEqual({ readonly: false, canImportOutline: false })
  })
  it('启用画布：旧页只读；有旧数据才给导入动作', () => {
    expect(legacyState({ hasGraph: true, hasOutline: true })).toEqual({ readonly: true, canImportOutline: true })
    expect(legacyState({ hasGraph: true, hasOutline: false })).toEqual({ readonly: true, canImportOutline: false })
  })
  it('hasStoryGraph / bookHasOutline', () => {
    expect(hasStoryGraph({ graph: null })).toBe(false)
    expect(hasStoryGraph(null)).toBe(false)
    expect(hasStoryGraph({ graph: { id: 'g' } } as unknown as GraphPayload)).toBe(true)
    expect(bookHasOutline('', ['', '  ', null])).toBe(false)
    expect(bookHasOutline('  ', ['', '章大纲'])).toBe(true)
    expect(bookHasOutline('书级大纲', [])).toBe(true)
  })
  it('上屏作者语言：说明只读原因与去处，不出现工程词', () => {
    const t = legacyNoticeText()
    expect(t.title).toContain('故事画布')
    expect(t.body).toContain('只读')
    expect(t.body).not.toMatch(/legacy|readonly|409|短篇工作台/)
  })
})
