import * as THREE from 'three'
import { WORLD_ATLAS_BOUNDS } from '../../engine/worldProjection'
import type { Point } from '../../engine/types'

// 全息档需要明确的山体体积；低地仍压低，避免所有陆地都像厚板/冰架。
export const TERRAIN_HEIGHT_SCALE = 42
/** 地形与故事点共同悬浮在投影场上方；任何一侧改动都会造成标记悬空或陷地。 */
export const HOLOGRAM_BASE_LIFT = 5
export const HOLOGRAM_STAGE_Z = -0.75
export const HEIGHT_WIDTH = 1024
export const HEIGHT_HEIGHT = 512
export const DETAIL_NORMAL_WIDTH = 4096
export const DETAIL_NORMAL_HEIGHT = 2048
export const ALBEDO_WIDTH = 4096
export const ALBEDO_HEIGHT = 2048

export interface TerrainImages {
  height: HTMLImageElement
  albedo: HTMLImageElement
  /** 仅受光材质需要；全息投影不传 normalUrl，就不会下载和解码这张 3MB 的图。 */
  normal: HTMLImageElement | null
}

interface HeightField {
  width: number
  height: number
  /** 源图 R 通道，每像素 0..255；不是晕渲亮度。 */
  samples: Uint8Array
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.decoding = 'async'
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error(`地形纹理加载失败：${url}`))
    image.src = url
  })
}

export async function loadTerrainImages(heightUrl: string, albedoUrl: string, normalUrl?: string): Promise<TerrainImages> {
  const [height, albedo, normal] = await Promise.all([
    loadImage(heightUrl),
    loadImage(albedoUrl),
    normalUrl ? loadImage(normalUrl) : Promise.resolve(null),
  ])
  if (
    height.naturalWidth !== HEIGHT_WIDTH ||
    height.naturalHeight !== HEIGHT_HEIGHT
  ) {
    throw new Error('地形高度必须为 1024×512')
  }
  if (albedo.naturalWidth !== ALBEDO_WIDTH || albedo.naturalHeight !== ALBEDO_HEIGHT) {
    throw new Error('陆地 albedo 必须为 4096×2048')
  }
  if (normal && (normal.naturalWidth !== DETAIL_NORMAL_WIDTH || normal.naturalHeight !== DETAIL_NORMAL_HEIGHT)) {
    throw new Error('细尺度地形法线必须为 4096×2048')
  }
  return { height, albedo, normal }
}

/** 解码真实 R 通道高度。Canvas 仅作一次性解码，不进入渲染循环。 */
function readHeightField(image: HTMLImageElement): HeightField {
  const canvas = document.createElement('canvas')
  canvas.width = HEIGHT_WIDTH
  canvas.height = HEIGHT_HEIGHT
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) throw new Error('无法解码地形高度纹理')
  context.drawImage(image, 0, 0)
  const rgba = context.getImageData(0, 0, HEIGHT_WIDTH, HEIGHT_HEIGHT).data
  const samples = new Uint8Array(HEIGHT_WIDTH * HEIGHT_HEIGHT)
  for (let i = 0; i < samples.length; i += 1) samples[i] = rgba[i * 4]
  return { width: HEIGHT_WIDTH, height: HEIGHT_HEIGHT, samples }
}

function sampleHeight(field: HeightField, u: number, v: number): number {
  // PlaneGeometry 的 v=1 在顶部，而 PNG 第 0 行也在顶部。
  const x = THREE.MathUtils.clamp(u, 0, 1) * (field.width - 1)
  const y = THREE.MathUtils.clamp(1 - v, 0, 1) * (field.height - 1)
  const x0 = Math.floor(x)
  const y0 = Math.floor(y)
  const x1 = Math.min(x0 + 1, field.width - 1)
  const y1 = Math.min(y0 + 1, field.height - 1)
  const tx = x - x0
  const ty = y - y0
  const at = (px: number, py: number) => field.samples[py * field.width + px]
  const top = at(x0, y0) * (1 - tx) + at(x1, y0) * tx
  const bottom = at(x0, y1) * (1 - tx) + at(x1, y1) * tx
  return top * (1 - ty) + bottom * ty
}

export function terrainElevation(sample: number): number {
  const normalized = THREE.MathUtils.clamp(sample / 255, 0, 1)
  return (normalized ** 1.12) * TERRAIN_HEIGHT_SCALE
}

export type TerrainHeightSampler = (point: Point) => number

/**
 * 故事层与网格共用同一份双线性高度采样。X 按图集循环，Y 只钳到图集边界；
 * 图集之外仍是海，不把南侧/北侧陆地向无限远处拉伸。
 */
export function createTerrainHeightSampler(heightImage: HTMLImageElement): TerrainHeightSampler {
  const field = readHeightField(heightImage)
  return (point) => {
    const x = WORLD_ATLAS_BOUNDS.minX + THREE.MathUtils.euclideanModulo(
      point[0] - WORLD_ATLAS_BOUNDS.minX,
      WORLD_ATLAS_BOUNDS.width,
    )
    if (point[1] < WORLD_ATLAS_BOUNDS.minY || point[1] > WORLD_ATLAS_BOUNDS.maxY) return 0
    const u = (x - WORLD_ATLAS_BOUNDS.minX) / WORLD_ATLAS_BOUNDS.width
    const v = (point[1] - WORLD_ATLAS_BOUNDS.minY) / WORLD_ATLAS_BOUNDS.height
    return terrainElevation(sampleHeight(field, u, v))
  }
}

/**
 * 以高度 PNG 的真实 R 通道位移 PlaneGeometry 顶点，再由位移后的网格算法线。
 * 几何只创建一次；相机同步/动画不会重建它。
 */
export function createTerrainGeometry(
  heightImage: HTMLImageElement,
  widthSegments = 640,
  heightSegments = 320,
): THREE.PlaneGeometry {
  const field = readHeightField(heightImage)
  const geometry = new THREE.PlaneGeometry(
    WORLD_ATLAS_BOUNDS.width,
    WORLD_ATLAS_BOUNDS.height,
    widthSegments,
    heightSegments,
  )
  const positions = geometry.attributes.position as THREE.BufferAttribute
  for (let i = 0; i < positions.count; i += 1) {
    const u = (positions.getX(i) + WORLD_ATLAS_BOUNDS.width / 2) / WORLD_ATLAS_BOUNDS.width
    const v = (positions.getY(i) + WORLD_ATLAS_BOUNDS.height / 2) / WORLD_ATLAS_BOUNDS.height
    positions.setZ(i, terrainElevation(sampleHeight(field, u, v)))
  }
  positions.needsUpdate = true
  geometry.computeVertexNormals()
  geometry.computeBoundingBox()
  geometry.computeBoundingSphere()
  return geometry
}

/**
 * 稀疏投影光束：从基座连到陆地表面。只采样 32×16 个候选点，不逐顶点拉线，
 * 否则光束会重新变成满屏噪点。几何、故事点共用 HOLOGRAM_BASE_LIFT，旋转时关系不漂。
 */
export function createProjectionBeamGeometry(
  heightImage: HTMLImageElement,
  albedoImage: HTMLImageElement,
): THREE.BufferGeometry {
  const heights = readHeightField(heightImage)
  const canvas = document.createElement('canvas')
  canvas.width = ALBEDO_WIDTH
  canvas.height = ALBEDO_HEIGHT
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) throw new Error('无法解码全息投影陆地蒙版')
  context.drawImage(albedoImage, 0, 0)
  const mask = context.getImageData(0, 0, ALBEDO_WIDTH, ALBEDO_HEIGHT).data
  const positions: number[] = []
  const columns = 32
  const rows = 16
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const u = (column + 0.5) / columns
      const v = (row + 0.5) / rows
      const maskX = Math.min(ALBEDO_WIDTH - 1, Math.floor(u * ALBEDO_WIDTH))
      const maskY = Math.min(ALBEDO_HEIGHT - 1, Math.floor((1 - v) * ALBEDO_HEIGHT))
      if (mask[(maskY * ALBEDO_WIDTH + maskX) * 4 + 3] < 160) continue
      const elevation = terrainElevation(sampleHeight(heights, u, v))
      if (elevation < 1.2) continue
      const x = WORLD_ATLAS_BOUNDS.minX + u * WORLD_ATLAS_BOUNDS.width
      const y = WORLD_ATLAS_BOUNDS.minY + v * WORLD_ATLAS_BOUNDS.height
      positions.push(x, y, HOLOGRAM_STAGE_Z, x, y, elevation + HOLOGRAM_BASE_LIFT)
    }
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.computeBoundingSphere()
  return geometry
}

export function createNormalTexture(image: HTMLImageElement, maxAnisotropy: number): THREE.Texture {
  const texture = new THREE.Texture(image)
  // 法线纹理是向量数据，不能走 sRGB 解码，否则坡面方向与光照都会被非线性扭曲。
  texture.colorSpace = THREE.NoColorSpace
  texture.wrapS = THREE.ClampToEdgeWrapping
  texture.wrapT = THREE.ClampToEdgeWrapping
  texture.magFilter = THREE.LinearFilter
  texture.minFilter = THREE.LinearMipmapLinearFilter
  texture.anisotropy = Math.min(8, maxAnisotropy)
  texture.needsUpdate = true
  return texture
}

export function createAlbedoTexture(image: HTMLImageElement, maxAnisotropy: number): THREE.Texture {
  const texture = new THREE.Texture(image)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.wrapS = THREE.ClampToEdgeWrapping
  texture.wrapT = THREE.ClampToEdgeWrapping
  texture.magFilter = THREE.LinearFilter
  texture.minFilter = THREE.LinearMipmapLinearFilter
  texture.anisotropy = Math.min(4, maxAnisotropy)
  texture.needsUpdate = true
  return texture
}
