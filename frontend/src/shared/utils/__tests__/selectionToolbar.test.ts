import { describe, expect, it } from 'vitest'
import {
  CONTEXT_SELECTION_MAX_CHARS,
  contextSelectionKeyword,
  isToolbarFocusShortcut,
  resolveContextCardState,
} from '../selectionToolbar'
import type { EntityFocusPayload } from '../../types/entityFocus'

/** 便捷构造：默认 selection 来源 */
function payload(over: Partial<EntityFocusPayload> = {}): EntityFocusPayload {
  return { keyword: '', source: 'selection', ...over }
}

describe('contextSelectionKeyword（「情境」动作可发性）', () => {
  it('1-12 字选区可用，返回剥除首尾空白的关键词', () => {
    expect(contextSelectionKeyword('沈青梧')).toBe('沈青梧')
    expect(contextSelectionKeyword('  北境军械库 ')).toBe('北境军械库')
    expect(contextSelectionKeyword('一'.repeat(CONTEXT_SELECTION_MAX_CHARS))).toBe(
      '一'.repeat(CONTEXT_SELECTION_MAX_CHARS),
    )
  })
  it('空/纯空白/超长选区不可用（长选区原规则不破坏）', () => {
    expect(contextSelectionKeyword('')).toBeNull()
    expect(contextSelectionKeyword('   ')).toBeNull()
    expect(contextSelectionKeyword('一'.repeat(CONTEXT_SELECTION_MAX_CHARS + 1))).toBeNull()
  })
})

describe('resolveContextCardState（浮卡闸）', () => {
  it('cursor 载荷维持现状（不触发也不关闭在屏卡）', () => {
    expect(resolveContextCardState(payload({ source: 'cursor', keyword: '沈青梧' }))).toEqual({
      keep: true,
    })
  })
  it('mention 点击（带实体 id）直取浮卡', () => {
    const p = payload({ source: 'mention', keyword: '沈青梧', entityId: 'e1' })
    expect(resolveContextCardState(p)).toEqual({ state: p })
  })
  it('mention 无关键词但有实体 id 仍可开卡', () => {
    const p = payload({ source: 'mention', keyword: '', entityId: 'e2' })
    expect(resolveContextCardState(p)).toEqual({ state: p })
  })
  it('selection 1-12 字开卡；空/超长关卡（不弹第二自动层）', () => {
    const p = payload({ keyword: '沈青梧' })
    expect(resolveContextCardState(p)).toEqual({ state: p })
    expect(resolveContextCardState(payload({ keyword: '' }))).toEqual({ state: null })
    expect(resolveContextCardState(payload({ keyword: '一'.repeat(13) }))).toEqual({
      state: null,
    })
  })
  it('无关键词无实体 id 的载荷关卡（用于关闭在屏卡）', () => {
    expect(resolveContextCardState(payload({ keyword: '' }))).toEqual({ state: null })
  })
})

describe('isToolbarFocusShortcut（Alt+F10 判据）', () => {
  const base = { altKey: true, ctrlKey: false, metaKey: false, shiftKey: false, key: 'F10' }
  it('纯 Alt+F10 命中', () => {
    expect(isToolbarFocusShortcut(base)).toBe(true)
  })
  it('叠加修饰键/其他键不命中', () => {
    expect(isToolbarFocusShortcut({ ...base, ctrlKey: true })).toBe(false)
    expect(isToolbarFocusShortcut({ ...base, metaKey: true })).toBe(false)
    expect(isToolbarFocusShortcut({ ...base, shiftKey: true })).toBe(false)
    expect(isToolbarFocusShortcut({ ...base, key: 'F9' })).toBe(false)
    expect(isToolbarFocusShortcut({ ...base, altKey: false })).toBe(false)
  })
  it('IME 组合态不触发', () => {
    expect(isToolbarFocusShortcut({ ...base, isComposing: true })).toBe(false)
    expect(isToolbarFocusShortcut({ ...base, isComposing: false })).toBe(true)
  })
})
