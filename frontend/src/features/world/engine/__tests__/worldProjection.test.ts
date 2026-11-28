import { describe, expect, it } from 'vitest'
import {
  clampTerrainPitch,
  DEFAULT_TERRAIN_PITCH,
  MAX_TERRAIN_PITCH,
  normalizeTerrainBearing,
  perspectiveCameraPose,
  WORLD_ATLAS_BOUNDS,
  leafletToThree,
  orthographicFrustum,
  pointToLeaflet,
  worldPointToThree,
} from '../worldProjection'
import type { Point } from '../types'

describe('worldProjection 唯一坐标转换链', () => {
  it('Point[x,y] → Leaflet[y,x] → Three(x,y,z)，北向不再翻转', () => {
    const point: Point = [120.5, 640.25]
    const leaflet = pointToLeaflet(point)
    expect(leaflet).toEqual([640.25, 120.5])
    expect(leafletToThree(leaflet, 7)).toEqual([120.5, 640.25, 7])
    expect(worldPointToThree(point, 7)).toEqual([120.5, 640.25, 7])
    expect(point).toEqual([120.5, 640.25])
  })

  it('保留负数、小数与默认海平面高度', () => {
    expect(worldPointToThree([-12.75, -3.5])).toEqual([-12.75, -3.5, 0])
    expect(pointToLeaflet([0, 0])).toEqual([0, 0])
  })

  it('图集四角与 900×450 内部单位同 WorldMap 几何一致', () => {
    expect(WORLD_ATLAS_BOUNDS.width).toBe(900)
    expect(WORLD_ATLAS_BOUNDS.height).toBe(450)
    expect(worldPointToThree([WORLD_ATLAS_BOUNDS.minX, WORLD_ATLAS_BOUNDS.minY])).toEqual([50, 275, 0])
    expect(worldPointToThree([WORLD_ATLAS_BOUNDS.maxX, WORLD_ATLAS_BOUNDS.maxY])).toEqual([950, 725, 0])
    expect(worldPointToThree(WORLD_ATLAS_BOUNDS.center)).toEqual([500, 500, 0])
  })
})

describe('Leaflet CRS.Simple 对齐的正交视锥', () => {
  it('zoom 0 时一内部单位等于一屏幕像素', () => {
    expect(orthographicFrustum({
      center: [500, 500], zoom: 0, viewportWidth: 900, viewportHeight: 450,
    })).toEqual({ left: -450, right: 450, top: 225, bottom: -225 })
  })

  it('zoom 每增一档可见世界尺寸减半，中心平移不改变视锥大小', () => {
    const atOrigin = orthographicFrustum({
      center: [0, 0], zoom: 2, viewportWidth: 1200, viewportHeight: 800,
    })
    const panned = orthographicFrustum({
      center: [700, 300], zoom: 2, viewportWidth: 1200, viewportHeight: 800,
    })
    expect(atOrigin).toEqual({ left: -150, right: 150, top: 100, bottom: -100 })
    expect(panned).toEqual(atOrigin)
  })

  it('支持分数缩放级，DPR 不属于世界视锥计算', () => {
    const frustum = orthographicFrustum({
      center: [500, 500], zoom: 0.5, viewportWidth: 900, viewportHeight: 450,
    })
    expect(frustum.right - frustum.left).toBeCloseTo(900 / Math.SQRT2)
    expect(frustum.top - frustum.bottom).toBeCloseTo(450 / Math.SQRT2)
  })
})

describe('透视相机位姿', () => {
  it('默认倾斜 58°，俯仰钳在 0..65°，旋转归一到 -180..180°', () => {
    expect(DEFAULT_TERRAIN_PITCH).toBe(58)
    expect(clampTerrainPitch(-5)).toBe(0)
    expect(clampTerrainPitch(90)).toBe(MAX_TERRAIN_PITCH)
    expect(clampTerrainPitch(Number.NaN)).toBe(DEFAULT_TERRAIN_PITCH)
    expect(normalizeTerrainBearing(270)).toBe(-90)
    expect(normalizeTerrainBearing(-540)).toBe(-180)
  })

  it('顶视位置在中心正上方，倾斜后向后拉且目标仍是中心海平面', () => {
    const top = perspectiveCameraPose({
      center: [500, 500], zoom: 0, viewportWidth: 900, viewportHeight: 450, pitch: 0, bearing: 0,
    })
    expect(top.position[0]).toBeCloseTo(500)
    expect(top.position[1]).toBeCloseTo(500)
    expect(top.position[2]).toBeCloseTo(top.distance)
    const tilted = perspectiveCameraPose({
      center: [500, 500], zoom: 0, viewportWidth: 900, viewportHeight: 450, pitch: 52, bearing: 0,
    })
    expect(tilted.position[1]).toBeLessThan(500)
    expect(tilted.position[2]).toBeGreaterThan(0)
    expect(tilted.target).toEqual([500, 500, 0])
  })

  it('zoom 每增一档相机距离减半，DPR 不进入位姿', () => {
    const base = {
      center: [500, 500] as Point,
      viewportWidth: 900,
      viewportHeight: 450,
      pitch: 52,
      bearing: 0,
    }
    const z0 = perspectiveCameraPose({ ...base, zoom: 0 })
    const z1 = perspectiveCameraPose({ ...base, zoom: 1 })
    expect(z1.distance).toBeCloseTo(z0.distance / 2)
  })
})
