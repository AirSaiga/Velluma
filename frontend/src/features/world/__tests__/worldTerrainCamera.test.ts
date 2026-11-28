import { describe, expect, it } from 'vitest'
import { createWorldTerrainCamera } from '../containers/worldTerrainCamera'
import { DEFAULT_TERRAIN_PITCH } from '../engine/worldProjection'
import type { Point } from '../engine/types'

const VIEW = {
  center: [500, 500] as Point,
  zoom: 0,
  viewportWidth: 900,
  viewportHeight: 450,
}

describe('透视地形相机与 Leaflet 共用投影', () => {
  it('顶视时中心与地面尺度仍按 2^zoom 对齐 Leaflet', () => {
    const rig = createWorldTerrainCamera(() => 0)
    rig.apply({ ...VIEW, pitch: 0, bearing: 0 })
    expect(rig.project([500, 500])).toMatchObject({ x: 450, y: 225, visible: true })
    expect(rig.project([510, 500]).x - 450).toBeCloseTo(10)
    rig.apply({ ...VIEW, zoom: 1, pitch: 0, bearing: 0 })
    expect(rig.project([510, 500]).x - 450).toBeCloseTo(20)
  })

  it('倾斜后高度产生真实视差，顶视时中心点不漂移', () => {
    const flat = createWorldTerrainCamera(() => 0)
    const elevated = createWorldTerrainCamera(() => 10)
    flat.apply({ ...VIEW, pitch: DEFAULT_TERRAIN_PITCH, bearing: 0 })
    elevated.apply({ ...VIEW, pitch: DEFAULT_TERRAIN_PITCH, bearing: 0 })
    const a = flat.project([540, 540])
    const b = elevated.project([540, 540])
    expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(1)

    flat.apply({ ...VIEW, pitch: 0, bearing: 0 })
    elevated.apply({ ...VIEW, pitch: 0, bearing: 0 })
    expect(elevated.project([500, 500]).x).toBeCloseTo(flat.project([500, 500]).x)
    expect(elevated.project([500, 500]).y).toBeCloseTo(flat.project([500, 500]).y)
  })

  it('倾斜并旋转后，屏幕逆投影再正投影回到原像素', () => {
    const rig = createWorldTerrainCamera(() => 0)
    rig.apply({ ...VIEW, pitch: 55, bearing: 28 })
    const screen: Point = [386, 274]
    const world = rig.unproject(screen)
    expect(world).not.toBeNull()
    const projected = rig.project(world!)
    expect(projected.x).toBeCloseTo(screen[0], 5)
    expect(projected.y).toBeCloseTo(screen[1], 5)
  })

  it('故事点选择离视野中心最近的世界循环副本', () => {
    const rig = createWorldTerrainCamera(() => 0)
    rig.apply({ ...VIEW, center: [1400, 500], pitch: 0, bearing: 0 })
    const projected = rig.project([500, 500])
    expect(projected.x).toBeCloseTo(450)
    expect(projected.y).toBeCloseTo(225)
  })
})
