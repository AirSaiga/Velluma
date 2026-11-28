import * as THREE from 'three'
import type { Point } from '../engine/types'
import {
  WORLD_ATLAS_BOUNDS,
  perspectiveCameraPose,
  worldPointToThree,
  type PerspectiveCameraView,
} from '../engine/worldProjection'
import type { TerrainHeightSampler } from './terrain/terrainMesh'

export interface TerrainScreenPoint {
  x: number
  y: number
  /** 是否位于相机前方且在近远裁剪面内；屏幕外但仍可见的点不在此剔除。 */
  visible: boolean
}

export interface WorldTerrainCameraRig {
  camera: THREE.PerspectiveCamera
  /** 返回相机到视图中心的距离；宿主用它按比例标定远景雾，保证任何缩放级下都是「中心清楚、远处淡出」。 */
  apply(view: PerspectiveCameraView): number
  project(point: Point): TerrainScreenPoint
  unproject(screen: Point): Point | null
}

const CAMERA_NEAR = 0.5
const CAMERA_FAR = 40_000

/** Three 相机与 DOM 故事层共用的唯一正/逆投影实现。仅在 3D 动态分片内加载。 */
export function createWorldTerrainCamera(sampleHeight: TerrainHeightSampler): WorldTerrainCameraRig {
  const camera = new THREE.PerspectiveCamera(45, 1, CAMERA_NEAR, CAMERA_FAR)
  camera.up.set(0, 1, 0)
  let center: Point = [...WORLD_ATLAS_BOUNDS.center]
  let viewportWidth = 1
  let viewportHeight = 1

  function apply(view: PerspectiveCameraView) {
    center = [view.center[0], view.center[1]]
    viewportWidth = Math.max(1, view.viewportWidth)
    viewportHeight = Math.max(1, view.viewportHeight)
    const pose = perspectiveCameraPose(view)
    camera.fov = pose.fov
    camera.aspect = viewportWidth / viewportHeight
    camera.position.set(...pose.position)
    camera.up.set(0, 1, 0)
    camera.lookAt(...pose.target)
    camera.updateProjectionMatrix()
    camera.updateMatrixWorld(true)
    return pose.distance
  }

  function project(point: Point): TerrainScreenPoint {
    // 故事对象进入离当前视野中心最近的循环副本，避免接缝附近把标记投到另一张世界。
    const copy = Math.round((center[0] - point[0]) / WORLD_ATLAS_BOUNDS.width)
    const wrappedX = point[0] + copy * WORLD_ATLAS_BOUNDS.width
    const elevation = sampleHeight(point)
    const world = new THREE.Vector3(...worldPointToThree([wrappedX, point[1]], elevation))
    const cameraSpace = world.clone().applyMatrix4(camera.matrixWorldInverse)
    const projected = world.project(camera)
    return {
      x: (projected.x + 1) * 0.5 * viewportWidth,
      y: (1 - projected.y) * 0.5 * viewportHeight,
      visible: cameraSpace.z < -CAMERA_NEAR && projected.z >= -1 && projected.z <= 1,
    }
  }

  function unproject(screen: Point): Point | null {
    const origin = camera.position.clone()
    const direction = new THREE.Vector3(
      (screen[0] / viewportWidth) * 2 - 1,
      1 - (screen[1] / viewportHeight) * 2,
      0.5,
    ).unproject(camera).sub(origin).normalize()
    if (Math.abs(direction.z) < 1e-7) return null

    const intersectAtHeight = (height: number): THREE.Vector3 | null => {
      const distance = (height - origin.z) / direction.z
      if (!Number.isFinite(distance) || distance < 0) return null
      return origin.clone().addScaledVector(direction, distance)
    }

    let world = intersectAtHeight(0)
    if (!world) return null
    // 射线先打海平面，再按采样高度迭代贴近坡面；少量迭代即可覆盖小说地图的点击精度。
    for (let i = 0; i < 4; i += 1) {
      const next = intersectAtHeight(sampleHeight([world.x, world.y]))
      if (!next) return null
      world = next
    }
    return [world.x, world.y]
  }

  return { camera, apply, project, unproject }
}
