import type { LatLngTuple } from 'leaflet'
import type { Point } from './types'

/** Three.js 世界坐标：X/Y 与内部坐标同向（Y 向北为正），Z 为高度。 */
export type ThreePoint = [number, number, number]

/** 与 WorldMap 的 BLANK_ATLAS_BOUNDS 同一份几何事实：900×450 内部单位。 */
export const WORLD_ATLAS_BOUNDS = {
  minX: 50,
  maxX: 950,
  minY: 275,
  maxY: 725,
  width: 900,
  height: 450,
  center: [500, 500] as Point,
} as const

/**
 * 世界坐标转换的唯一入口链：Point[x,y] → Leaflet[y,x] → Three(x,y,z)。
 * 顶视相机 up=+Y，因此 Leaflet 的 lat 必须同号进入 Three Y；再取反会把南北半球翻转。
 * 这里只依赖 Leaflet 类型，保证纯函数可在 Node/Vitest 中运行，无需 DOM 或 WebGL。
 */
export function pointToLeaflet(point: Point): LatLngTuple {
  return [point[1], point[0]]
}

export function leafletToThree(latLng: LatLngTuple, z = 0): ThreePoint {
  const [lat, lng] = latLng
  return [lng, lat, z]
}

export function worldPointToThree(point: Point, z = 0): ThreePoint {
  return leafletToThree(pointToLeaflet(point), z)
}

export interface OrthographicViewSize {
  center: Point
  zoom: number
  viewportWidth: number
  viewportHeight: number
}

export interface OrthographicFrustum {
  left: number
  right: number
  top: number
  bottom: number
}

/**
 * Leaflet CRS.Simple 在 zoom z 下是 2^z screen px / 内部单位。
 * 正交相机因此看到 viewport / 2^zoom 个内部单位；DPR 只影响像素密度，不参与世界尺寸。
 */
export function orthographicFrustum(view: OrthographicViewSize): OrthographicFrustum {
  const scale = 2 ** view.zoom
  const width = view.viewportWidth / scale
  const height = view.viewportHeight / scale
  return {
    left: -width / 2,
    right: width / 2,
    top: height / 2,
    bottom: -height / 2,
  }
}

// ---- 透视地形相机：zoom 仍沿用 Leaflet 的中心地面尺度，pitch/bearing 只改变观察方式 ----

export const TERRAIN_CAMERA_FOV = 45
export const DEFAULT_TERRAIN_PITCH = 58
export const MAX_TERRAIN_PITCH = 65

export interface PerspectiveCameraView extends OrthographicViewSize {
  /** 0 = 正上方；65 = 接近地平线。单位：度。 */
  pitch: number
  /** 0 = 正北朝上；正值从东側观察，地图顺时针旋转。单位：度。 */
  bearing: number
}

export interface PerspectiveCameraPose {
  position: ThreePoint
  target: ThreePoint
  distance: number
  fov: number
}

export function clampTerrainPitch(pitch: number): number {
  if (!Number.isFinite(pitch)) return DEFAULT_TERRAIN_PITCH
  return Math.min(MAX_TERRAIN_PITCH, Math.max(0, pitch))
}

export function normalizeTerrainBearing(bearing: number): number {
  if (!Number.isFinite(bearing)) return 0
  return ((bearing + 180) % 360 + 360) % 360 - 180
}

/**
 * 透视相机的目标始终是视图中心的海平面点。相机距离按中心水平尺度标定：
 * zoom z 下，中心处一内部单位仍约等于 2^z 屏幕像素；俯仰不反向改写 Leaflet zoom。
 */
export function perspectiveCameraPose(view: PerspectiveCameraView): PerspectiveCameraPose {
  const pitch = clampTerrainPitch(view.pitch) * Math.PI / 180
  const bearing = normalizeTerrainBearing(view.bearing) * Math.PI / 180
  const scale = 2 ** view.zoom
  const distance = view.viewportHeight / (2 * Math.tan(TERRAIN_CAMERA_FOV * Math.PI / 360) * scale)
  const horizontal = distance * Math.sin(pitch)
  return {
    position: [
      view.center[0] + Math.sin(bearing) * horizontal,
      view.center[1] - Math.cos(bearing) * horizontal,
      distance * Math.cos(pitch),
    ],
    target: [view.center[0], view.center[1], 0],
    distance,
    fov: TERRAIN_CAMERA_FOV,
  }
}
