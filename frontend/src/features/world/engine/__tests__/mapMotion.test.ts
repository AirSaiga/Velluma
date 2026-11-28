import { describe, expect, it } from 'vitest'
import { focusDurationMs } from '../mapMotion'

describe('地图聚焦镜头时长', () => {
  it('近距离与远距离分别钳在 350/900ms', () => {
    expect(focusDurationMs(40)).toBe(350)
    expect(focusDurationMs(5000)).toBe(900)
  })

  it('常规距离按像素映射并取整', () => {
    expect(focusDurationMs(640.4)).toBe(640)
  })

  it('减少动效直接到位，非法距离有稳定兜底', () => {
    expect(focusDurationMs(640, true)).toBe(0)
    expect(focusDurationMs(Number.NaN)).toBe(450)
  })
})
