/**
 * M3B Inspector pin 几何规则单测（docs/next-phase/10-macos-writing-desk-implementation.md §3.3）。
 * 1499/1500 边界、偏好 false、窄窗记住 true 三类必测。
 */
import { describe, it, expect } from 'vitest'
import { canPinInspector, effectiveInspectorPinned, INSPECTOR_PIN_MIN_VIEWPORT } from '../inspectorLayout'

describe('canPinInspector', () => {
  it('边界：1499 不允许、1500 允许', () => {
    expect(canPinInspector(1499)).toBe(false)
    expect(canPinInspector(1500)).toBe(true)
  })

  it('窄窗 1440/1280/1093 均不允许', () => {
    expect(canPinInspector(1440)).toBe(false)
    expect(canPinInspector(1280)).toBe(false)
    expect(canPinInspector(1093)).toBe(false)
  })

  it('常量与判定一致', () => {
    expect(INSPECTOR_PIN_MIN_VIEWPORT).toBe(1500)
  })
})

describe('effectiveInspectorPinned', () => {
  it('偏好 false：宽窗也不推挤', () => {
    expect(effectiveInspectorPinned(false, 1920)).toBe(false)
    expect(effectiveInspectorPinned(false, 1500)).toBe(false)
  })

  it('偏好 true 且 ≥1500：真正推挤', () => {
    expect(effectiveInspectorPinned(true, 1500)).toBe(true)
    expect(effectiveInspectorPinned(true, 1920)).toBe(true)
  })

  it('窄窗记住 pin 意图（preferred=true）仍 overlay', () => {
    expect(effectiveInspectorPinned(true, 1499)).toBe(false)
    expect(effectiveInspectorPinned(true, 1440)).toBe(false)
    expect(effectiveInspectorPinned(true, 1280)).toBe(false)
    expect(effectiveInspectorPinned(true, 1093)).toBe(false)
  })

  it('扩窗跨过 1500 才出现推挤（1499→1500）', () => {
    expect(effectiveInspectorPinned(true, 1499)).toBe(false)
    expect(effectiveInspectorPinned(true, 1500)).toBe(true)
  })
})
