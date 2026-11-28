import * as THREE from 'three'
import type { Point } from '../engine/types'
import {
  DEFAULT_TERRAIN_PITCH,
  WORLD_ATLAS_BOUNDS,
  worldPointToThree,
} from '../engine/worldProjection'
import heightUrl from './terrain/height.png'
import albedoUrl from './terrain/albedo-neutral.webp'
import {
  HOLOGRAM_BASE_LIFT,
  HOLOGRAM_STAGE_Z,
  TERRAIN_HEIGHT_SCALE,
  createAlbedoTexture,
  createProjectionBeamGeometry,
  createTerrainGeometry,
  createTerrainHeightSampler,
  loadTerrainImages,
} from './terrain/terrainMesh'
import { createWorldTerrainCamera, type TerrainScreenPoint } from './worldTerrainCamera'

export interface WorldTerrainView {
  center: Point
  zoom: number
  pitch?: number
  bearing?: number
  viewportWidth: number
  viewportHeight: number
  dpr?: number
  theme?: 'light' | 'dark'
  /** 仅相机过渡使用 RAF；0 表示直接到位（减少动效由调用方显式传 0）。 */
  animateMs?: number
}

export interface WorldTerrainHandle {
  syncView(view: WorldTerrainView): void
  projectPoint(point: Point): TerrainScreenPoint
  unprojectPoint(screen: Point): Point | null
  dispose(): void
}

export interface WorldTerrainOptions {
  onDispose?: () => void
  /** 每次相机渲染后同步 Leaflet 故事层；静止时不调用。 */
  onFrame?: () => void
}

/**
 * 视觉 = 全息虚拟投影（2026-11-25 用户：「我不是要浮雕感，你见过那种未来的虚拟投影吗」）。
 * 目标是一台正在投射地形的 3D 全息装置，不是给普通地图加青光。地形与故事点共同悬浮，
 * 稀疏网格、高度带和海岸线组成发光表面，投影光束连接基座与坡面；圆环/网格共享真实透视。
 * 开放高度场只画正面，体积来自悬浮、遮挡和光束，不来自实体材质或双重线框。
 */

/** 投影场平面的边长：覆盖最小缩放 −1、最斜视角下能看到的地面；平面之外是纯背景色（= outerColor）。 */
const STAGE_SPAN = 19200
/** 投影场只保留疏朗的坐标参照：细格 /48、主格 /12，均整除图集宽，循环接缝仍能连续。 */
const STAGE_MINOR_CELL = WORLD_ATLAS_BOUNDS.width / 48
const STAGE_MAJOR_CELL = WORLD_ATLAS_BOUNDS.width / 12
/** 雾从视野中心之后开始，远景先退成光雾；不能让整幅大陆以同一对比度压在故事层下面。 */
const FOG_NEAR_RATIO = 1.0
const FOG_FAR_RATIO = 2.8
/** 横向扫描纹的周期（CSS 像素）：全息投影的标志性细纹。静态、不随时间移动——项目约定静止时不常驻 RAF。 */
const SCAN_PERIOD_PX = 3
/** 地形左右循环的副本序号（× 图集宽）：接缝在 140°W，阿拉斯加/育空在此被切成两半，只画一份的话
 *  大陆会带着一道直切口漂在海上。±6 份覆盖到 2560 宽窗口的最小缩放；视野外的副本被视锥剔除。 */
const TERRAIN_WRAP_COPIES = Array.from({ length: 13 }, (_, i) => i - 6)

const THEME = {
  light: {
    // 明亮房间 + 青色投影基座：全息光靠基座与外围的明度差取得对比，外围 UI 与远景仍保持浅色。
    // 2026-11-26 用户嫌基座太深（原 0x062b3f）：只调浅基座底色；深色与浅色一混合会经过一段中灰，
    // 基座越深外缘越像一圈脏阴影，调浅后过渡带自然变回青蓝渐变。线条色不随此改动。
    bgInner: 0x2f7090,
    bgOuter: 0xf4fafc,
    tintColor: 0x18b9e5,
    tintOpacity: 0.16,
    rimColor: 0xa5f8ff,
    rimStrength: 0.8,
    lineColor: 0x9bf8ff,
    haloColor: 0x27c8ed,
    contourCore: 0.24,
    contourHalo: 0.08,
    gridCore: 0.72,
    gridHalo: 0.26,
    elevationGain: 0.75,
    scanStrength: 0.16,
    stageLineColor: 0x62e8ff,
    stageHaloColor: 0x1aa7d0,
    minorGridOpacity: 0.16,
    majorGridOpacity: 0.32,
    ringOpacity: 0.72,
    beamColor: 0x7df3ff,
    beamOpacity: 0.22,
  },
  dark: {
    // 深色主题 = 经典全息：近黑的深海底，亮青光线与光晕。
    bgInner: 0x0a2b42,
    bgOuter: 0x020810,
    tintColor: 0x2cc4ea,
    tintOpacity: 0.14,
    rimColor: 0xb0f7ff,
    rimStrength: 0.68,
    lineColor: 0x86f5ff,
    haloColor: 0x2ed3f2,
    contourCore: 0.26,
    contourHalo: 0.08,
    gridCore: 0.58,
    gridHalo: 0.2,
    elevationGain: 0.7,
    scanStrength: 0.14,
    stageLineColor: 0x49cfee,
    stageHaloColor: 0x1a8fc0,
    minorGridOpacity: 0.16,
    majorGridOpacity: 0.3,
    ringOpacity: 0.6,
    beamColor: 0x49dcef,
    beamOpacity: 0.18,
  },
} as const

type TerrainPalette = (typeof THEME)[keyof typeof THEME]

const TERRAIN_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  varying float vElevation;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  varying float vViewDepth;
  void main() {
    vUv = uv;
    vElevation = position.z;
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vWorldPosition = worldPosition.xyz;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    vec4 mvPosition = viewMatrix * worldPosition;
    vViewDepth = -mvPosition.z;
    gl_Position = projectionMatrix * mvPosition;
  }
`

const TERRAIN_FRAGMENT_SHADER = /* glsl */ `
  uniform sampler2D landMask;
  uniform vec3 tintColor;
  uniform vec3 rimColor;
  uniform vec3 lineColor;
  uniform vec3 haloColor;
  uniform float tintOpacity;
  uniform float rimStrength;
  uniform float contourCore;
  uniform float contourHalo;
  uniform float gridCore;
  uniform float gridHalo;
  uniform float elevationGain;
  uniform float maxHeight;
  uniform float scanPeriod;
  uniform float scanStrength;
  uniform float fogNear;
  uniform float fogFar;
  uniform vec2 projectionCenter;
  uniform float projectionRadius;
  uniform float opacityScale;
  varying vec2 vUv;
  varying float vElevation;
  varying vec3 vWorldNormal;
  varying vec3 vWorldPosition;
  varying float vViewDepth;

  // 单位网格线：x = 线芯，y = 线芯 + 光晕。宽度以像素计，随视距抗锯齿；
  // 格子小到分不清时整体淡出，避免缩小时满屏摩尔纹。
  vec2 gridLines(vec2 uv, vec2 cells, float corePx, float haloPx) {
    vec2 c = uv * cells;
    vec2 fw = max(fwidth(c), vec2(1e-6));
    float d = min(abs(fract(c.x - 0.5) - 0.5) / fw.x, abs(fract(c.y - 0.5) - 0.5) / fw.y);
    float fade = smoothstep(0.6, 2.5, 1.0 / max(fw.x, fw.y));
    return vec2(1.0 - smoothstep(corePx * 0.5, corePx, d), 1.0 - smoothstep(corePx, corePx + haloPx, d)) * fade;
  }

  void main() {
    float mask = texture2D(landMask, vUv).a;
    if (mask < 0.035) discard;
    float land = smoothstep(0.2, 0.75, mask);

    // 一片光，不是着色的实体：正对相机的面只是淡色层，掠射角（山脊轮廓）才亮起来；地势越高越亮。
    vec3 n = normalize(gl_FrontFacing ? vWorldNormal : -vWorldNormal);
    float facing = clamp(dot(n, normalize(cameraPosition - vWorldPosition)), 0.0, 1.0);
    float rim = pow(1.0 - facing, 3.0);
    float elevation = smoothstep(0.0, maxHeight, vElevation);

    // 只画一套疏网格；开放高度场不再复制一个背面 pass 把第二套线叠成「指纹」。
    // 线芯与光晕分开合成：亮芯 = 遮罩 × 线芯强度，总强度 = max(亮芯, 遮罩 × 光晕强度)。
    vec2 minor = gridLines(vUv, vec2(96.0, 48.0), 0.75, 2.0);
    vec2 major = gridLines(vUv, vec2(48.0, 24.0), 0.95, 2.5);
    float gridCoreAlpha = max(minor.x * gridCore * 0.22, major.x * gridCore);
    float gridTotalAlpha = max(gridCoreAlpha, max(minor.y * gridHalo * 0.22, major.y * gridHalo));

    // 约十条高度带，而非几十条等密等高线。线宽由屏幕导数决定，不能在缓坡上靠固定世界宽度扩成色带。
    float level = vElevation * 0.24;
    float levelWidth = max(fwidth(level), 0.0005);
    float distanceToLine = min(fract(level), 1.0 - fract(level));
    float contourFade = 1.0 - smoothstep(0.12, 0.38, levelWidth);
    float line = 1.0 - smoothstep(levelWidth * 0.35, levelWidth * 0.85, distanceToLine);
    float glow = 1.0 - smoothstep(levelWidth * 0.85, levelWidth * 2.8, distanceToLine);
    float contourCoreAlpha = line * contourCore * contourFade;
    float contourTotalAlpha = (line * contourCore + glow * contourHalo * (1.0 - line)) * contourFade;

    // 海岸线落在蒙版 0.5 等值线上，并用屏幕导数抗锯齿；直接比较相邻 texel 会在远景形成断续黑点。
    float maskWidth = max(fwidth(mask), 0.004);
    float coast = 1.0 - smoothstep(maskWidth * 0.35, maskWidth * 1.25, abs(mask - 0.5));
    float coastCoreAlpha = coast * 0.82;

    float core = min(max(max(gridCoreAlpha, contourCoreAlpha), coastCoreAlpha), 1.0);
    float total = min(max(max(gridTotalAlpha, contourTotalAlpha), coastCoreAlpha), 1.0) * land;

    vec3 rgb = tintColor * (1.0 + elevationGain * elevation) + rimColor * rimStrength * rim * land;
    // 高处光层略实、低处更透：不用灯光也能读出「山从海平面升起」，浅色主题尤其需要这条明度/透明度阶梯。
    float alpha = tintOpacity * (0.35 + 0.65 * land) * (0.55 + 0.95 * elevation) + rimStrength * 0.36 * rim * land;
    rgb = mix(rgb, mix(haloColor, lineColor, core / max(total, 1e-4)), total);
    alpha = alpha + total * (1.0 - alpha);

    // 横向扫描细纹（静态）与远景雾：越远越淡入背景。
    float scan = 1.0 - scanStrength * (0.5 + 0.5 * cos(gl_FragCoord.y * scanPeriod));
    float fogFactor = smoothstep(fogNear, fogFar, vViewDepth);
    float projectionFade = 1.0 - smoothstep(projectionRadius * 0.98, projectionRadius * 1.12, distance(vWorldPosition.xy, projectionCenter));
    alpha *= opacityScale * scan * (1.0 - fogFactor) * projectionFade;
    if (alpha < 0.004) discard;
    gl_FragColor = vec4(min(rgb, vec3(1.0)), alpha);
    #include <colorspace_fragment>
  }
`

const STAGE_VERTEX_SHADER = /* glsl */ `
  varying vec2 vWorld;
  varying float vViewDepth;
  void main() {
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vWorld = worldPosition.xy;
    vec4 mvPosition = viewMatrix * worldPosition;
    vViewDepth = -mvPosition.z;
    gl_Position = projectionMatrix * mvPosition;
  }
`

const STAGE_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 innerColor;
  uniform vec3 outerColor;
  uniform vec3 lineColor;
  uniform vec3 haloColor;
  uniform vec2 center;
  uniform float fadeRadius;
  uniform float ringRadius;
  uniform float minorCell;
  uniform float majorCell;
  uniform float coreWidth;
  uniform float haloWidth;
  uniform float minorOpacity;
  uniform float majorOpacity;
  uniform float ringOpacity;
  varying vec2 vWorld;
  varying float vViewDepth;

  // x = 线芯，y = 线芯 + 光晕；格子小到分不清时整体淡出。
  vec2 gridLines(vec2 p, float cell) {
    vec2 c = p / cell;
    vec2 fw = max(fwidth(c), vec2(1e-6));
    float d = min(abs(fract(c.x - 0.5) - 0.5) / fw.x, abs(fract(c.y - 0.5) - 0.5) / fw.y);
    float fade = smoothstep(0.6, 2.5, 1.0 / max(fw.x, fw.y));
    return vec2(1.0 - smoothstep(coreWidth * 0.5, coreWidth, d), 1.0 - smoothstep(coreWidth, coreWidth + haloWidth, d)) * fade;
  }

  void main() {
    vec2 offset = vWorld - center;
    float r = length(offset);
    float w = max(fwidth(r), 1e-6);
    // 离视图中心越远越沉入背景色；网格也跟着淡出——像一束只照亮中央的投影。
    vec3 rgb = mix(innerColor, outerColor, smoothstep(fadeRadius * 0.65, fadeRadius * 1.1, r));
    float fade = 1.0 - smoothstep(fadeRadius * 0.5, fadeRadius * 1.3, r);
    vec2 grid = max(gridLines(vWorld, minorCell) * minorOpacity, gridLines(vWorld, majorCell) * majorOpacity) * fade;

    // 外圈是连续的投影台边缘，内圈以刻度形式出现；透视会自然把它压成椭圆。
    float outerBand = 1.0 - smoothstep(coreWidth * 0.7, coreWidth * 1.6, abs(r - ringRadius) / w);
    float innerBand = 1.0 - smoothstep(coreWidth * 0.6, coreWidth * 1.4, abs(r - ringRadius * 0.62) / w);
    float dash = step(fract(atan(offset.y, offset.x) * 11.45915), 0.62);
    float ring = (outerBand + innerBand * dash * 0.65) * ringOpacity * (1.0 - smoothstep(ringRadius * 1.15, ringRadius * 1.5, r));

    float total = min(max(grid.y, ring), 1.0);
    float core = min(max(grid.x, ring), 1.0);
    rgb = mix(rgb, mix(haloColor, lineColor, core / max(total, 1e-4)), total);
    gl_FragColor = vec4(rgb, 1.0);
    #include <colorspace_fragment>
  }
`

type Uniforms = THREE.ShaderMaterial['uniforms']
/** 地形材质与相机同步共用的量：扫描纹周期与雾距只该有一份真相。 */
interface SharedTerrainUniforms {
  scanPeriod: THREE.IUniform
  fogNear: THREE.IUniform
  fogFar: THREE.IUniform
  projectionCenter: THREE.IUniform
  projectionRadius: THREE.IUniform
}

function createTerrainMaterial(
  landMask: THREE.Texture,
  side: THREE.Side,
  shared: SharedTerrainUniforms,
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    uniforms: {
      landMask: { value: landMask },
      tintColor: { value: new THREE.Color() },
      rimColor: { value: new THREE.Color() },
      lineColor: { value: new THREE.Color() },
      haloColor: { value: new THREE.Color() },
      tintOpacity: { value: 0 },
      rimStrength: { value: 0 },
      contourCore: { value: 0 },
      contourHalo: { value: 0 },
      gridCore: { value: 0 },
      gridHalo: { value: 0 },
      elevationGain: { value: 0 },
      maxHeight: { value: TERRAIN_HEIGHT_SCALE },
      scanPeriod: shared.scanPeriod,
      scanStrength: { value: 0 },
      fogNear: shared.fogNear,
      fogFar: shared.fogFar,
      projectionCenter: shared.projectionCenter,
      projectionRadius: shared.projectionRadius,
      opacityScale: { value: 1 },
    },
    vertexShader: TERRAIN_VERTEX_SHADER,
    fragmentShader: TERRAIN_FRAGMENT_SHADER,
    side,
    transparent: true,
    // 正面写深度：最近的地表决定遮挡，透明光层不会让前后山体按三角形绘制顺序乱序。
    depthWrite: side === THREE.FrontSide,
    depthTest: true,
    toneMapped: false,
  })
}

function applyTerrainTheme(uniforms: Uniforms, palette: TerrainPalette, opacityScale: number) {
  uniforms.tintColor.value.setHex(palette.tintColor)
  uniforms.rimColor.value.setHex(palette.rimColor)
  uniforms.lineColor.value.setHex(palette.lineColor)
  uniforms.haloColor.value.setHex(palette.haloColor)
  uniforms.tintOpacity.value = palette.tintOpacity
  uniforms.rimStrength.value = palette.rimStrength
  uniforms.contourCore.value = palette.contourCore
  uniforms.contourHalo.value = palette.contourHalo
  uniforms.gridCore.value = palette.gridCore
  uniforms.gridHalo.value = palette.gridHalo
  uniforms.elevationGain.value = palette.elevationGain
  uniforms.scanStrength.value = palette.scanStrength
  uniforms.opacityScale.value = opacityScale
}

/**
 * 挂载可倾斜、可旋转的透视全息地形。WebGL、图片解码或纹理初始化失败时，
 * 已创建的 renderer/纹理/几何/DOM 会全部释放并返回 null，不抛到地图交互层。
 */
export async function mountWorldTerrain(container: HTMLElement, options?: WorldTerrainOptions): Promise<WorldTerrainHandle | null> {
  const canvas = document.createElement('canvas')
  canvas.className = 'world-terrain-canvas'
  canvas.setAttribute('aria-hidden', 'true')
  canvas.tabIndex = -1
  canvas.style.position = 'absolute'
  canvas.style.inset = '0'
  canvas.style.display = 'block'
  canvas.style.width = '100%'
  canvas.style.height = '100%'
  canvas.style.pointerEvents = 'none'
  container.appendChild(canvas)

  const geometries = new Set<THREE.BufferGeometry>()
  const materials = new Set<THREE.Material>()
  const textures = new Set<THREE.Texture>()
  let renderer: THREE.WebGLRenderer | null = null
  let disposed = false
  let mountSucceeded = false
  let animationFrame: number | null = null

  const onContextLost = () => disposeInternal()
  canvas.addEventListener('webglcontextlost', onContextLost)

  function disposeInternal(notify = true) {
    if (disposed) return
    disposed = true
    if (animationFrame !== null) cancelAnimationFrame(animationFrame)
    animationFrame = null
    canvas.removeEventListener('webglcontextlost', onContextLost)
    for (const geometry of geometries) geometry.dispose()
    for (const material of materials) material.dispose()
    for (const texture of textures) texture.dispose()
    geometries.clear()
    materials.clear()
    textures.clear()
    if (renderer) {
      try {
        renderer.dispose()
        renderer.forceContextLoss()
      } catch {
        // 已丢失的 WebGL 上下文无需再次释放。
      }
    }
    renderer = null
    canvas.remove()
    // 初始化失败仍由 mount 返回 null；只在成功挂载后通知父层切换兜底。
    if (notify && mountSucceeded) options?.onDispose?.()
  }

  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    })
    renderer.outputColorSpace = THREE.SRGBColorSpace

    const scene = new THREE.Scene()
    let activeTheme: 'light' | 'dark' | null = null

    // 全息是「光」不是受光材料：不需要法线贴图，也不加载那张 3MB 的 normal.webp。
    const images = await loadTerrainImages(heightUrl, albedoUrl)
    if (disposed) return null

    const sampleTerrainHeight = createTerrainHeightSampler(images.height)
    // 故事点正投影与点击逆投影必须和地形一样悬浮，不能只移动 Three mesh。
    const sampleHologramHeight = (point: Point) => sampleTerrainHeight(point) + HOLOGRAM_BASE_LIFT
    const cameraRig = createWorldTerrainCamera(sampleHologramHeight)
    const camera = cameraRig.camera
    const albedo = createAlbedoTexture(images.albedo, renderer.capabilities.getMaxAnisotropy())
    textures.add(albedo)
    const shared: SharedTerrainUniforms = {
      scanPeriod: { value: (Math.PI * 2) / SCAN_PERIOD_PX },
      fogNear: { value: 1 },
      fogFar: { value: 2 },
      projectionCenter: { value: new THREE.Vector2(...WORLD_ATLAS_BOUNDS.center) },
      projectionRadius: { value: 400 },
    }
    const frontMaterial = createTerrainMaterial(albedo, THREE.FrontSide, shared)
    materials.add(frontMaterial)
    const terrainGeometry = createTerrainGeometry(images.height)
    geometries.add(terrainGeometry)

    // 图集左右循环：副本共享几何与材质，只是多几个绘制对象。
    const addWrapped = (object: THREE.Mesh | THREE.LineSegments, order: number) => {
      object.renderOrder = order
      scene.add(object)
      for (const k of TERRAIN_WRAP_COPIES) {
        if (k === 0) continue
        const copy = object.clone()
        copy.position.copy(object.position)
        copy.position.x += k * WORLD_ATLAS_BOUNDS.width
        copy.renderOrder = order
        scene.add(copy)
      }
    }

    // 高度场是开放曲面，不是封闭体：只画正面，透视与深度遮挡本身已足以表达体积。
    const terrain = new THREE.Mesh(terrainGeometry, frontMaterial)
    terrain.position.set(...worldPointToThree(WORLD_ATLAS_BOUNDS.center, HOLOGRAM_BASE_LIFT))
    addWrapped(terrain, 1)

    // 真正的投影光束：从基座连到悬浮地形，只有稀疏陆地采样点，不用线条数量伪造体积。
    const beamGeometry = createProjectionBeamGeometry(images.height, images.albedo)
    geometries.add(beamGeometry)
    const beamMaterial = new THREE.LineBasicMaterial({
      color: 0x7df3ff,
      transparent: true,
      opacity: 0.22,
      depthWrite: false,
      depthTest: true,
      blending: THREE.AdditiveBlending,
      toneMapped: false,
    })
    materials.add(beamMaterial)
    const beams = new THREE.LineSegments(beamGeometry, beamMaterial)
    addWrapped(beams, 0.8)

    // 投影场：原「海面 + 经纬网」的替代。一个不透明平面，网格与环都在着色器里按像素抗锯齿地画。
    const stageGeometry = new THREE.PlaneGeometry(STAGE_SPAN, STAGE_SPAN)
    geometries.add(stageGeometry)
    const stageMaterial = new THREE.ShaderMaterial({
      uniforms: {
        innerColor: { value: new THREE.Color() },
        outerColor: { value: new THREE.Color() },
        lineColor: { value: new THREE.Color() },
        haloColor: { value: new THREE.Color() },
        center: { value: new THREE.Vector2(WORLD_ATLAS_BOUNDS.center[0], WORLD_ATLAS_BOUNDS.center[1]) },
        fadeRadius: { value: 400 },
        ringRadius: { value: 380 },
        minorCell: { value: STAGE_MINOR_CELL },
        majorCell: { value: STAGE_MAJOR_CELL },
        coreWidth: { value: 0.9 },
        haloWidth: { value: 2.2 },
        minorOpacity: { value: 0 },
        majorOpacity: { value: 0 },
        ringOpacity: { value: 0 },
      },
      vertexShader: STAGE_VERTEX_SHADER,
      fragmentShader: STAGE_FRAGMENT_SHADER,
      depthWrite: true,
      toneMapped: false,
    })
    materials.add(stageMaterial)
    const stage = new THREE.Mesh(stageGeometry, stageMaterial)
    stage.position.set(...worldPointToThree(WORLD_ATLAS_BOUNDS.center, HOLOGRAM_STAGE_Z))
    stage.renderOrder = 0
    scene.add(stage)

    let currentCenter: Point = [...WORLD_ATLAS_BOUNDS.center]
    let currentZoom = 0
    let currentPitch = DEFAULT_TERRAIN_PITCH
    let currentBearing = 0
    let viewportWidth = Math.max(1, container.clientWidth || 900)
    let viewportHeight = Math.max(1, container.clientHeight || 450)
    let currentDpr = 0

    function applyTheme(theme: 'light' | 'dark') {
      if (activeTheme === theme) return
      activeTheme = theme
      const palette = THEME[theme]
      scene.background = new THREE.Color(palette.bgOuter)
      applyTerrainTheme(frontMaterial.uniforms, palette, 1)
      const stageUniforms = stageMaterial.uniforms
      stageUniforms.innerColor.value.setHex(palette.bgInner)
      stageUniforms.outerColor.value.setHex(palette.bgOuter)
      stageUniforms.lineColor.value.setHex(palette.stageLineColor)
      stageUniforms.haloColor.value.setHex(palette.stageHaloColor)
      stageUniforms.minorOpacity.value = palette.minorGridOpacity
      stageUniforms.majorOpacity.value = palette.majorGridOpacity
      stageUniforms.ringOpacity.value = palette.ringOpacity
      beamMaterial.color.setHex(palette.beamColor)
      beamMaterial.opacity = palette.beamOpacity
    }

    function applyCamera(center: Point, zoom: number, pitch: number, bearing: number) {
      const distance = cameraRig.apply({
        center,
        zoom,
        pitch,
        bearing,
        viewportWidth,
        viewportHeight,
      })
      // 雾距随相机距离等比缩放：任何缩放级下都是「中心清楚、远处淡出」，而不是只在某一档成立。
      shared.fogNear.value = distance * FOG_NEAR_RATIO
      shared.fogFar.value = distance * FOG_FAR_RATIO
      // 投影场跟着视图中心走：中央一圈亮、向外淡出，两圈虚线环是「投影台」的边界。
      const fadeRadius = (Math.max(viewportWidth, viewportHeight) / (2 ** zoom)) * 0.5
      stageMaterial.uniforms.center.value.set(center[0], center[1])
      stageMaterial.uniforms.fadeRadius.value = fadeRadius
      stageMaterial.uniforms.ringRadius.value = fadeRadius * 0.95
      shared.projectionCenter.value.set(center[0], center[1])
      shared.projectionRadius.value = fadeRadius * 0.95
    }

    function render() {
      applyCamera(currentCenter, currentZoom, currentPitch, currentBearing)
      renderer!.render(scene, camera)
      options?.onFrame?.()
    }

    function resize(width: number, height: number, dpr: number) {
      const nextWidth = Number.isFinite(width) ? Math.max(1, width) : 1
      const nextHeight = Number.isFinite(height) ? Math.max(1, height) : 1
      const nextDpr = Number.isFinite(dpr) ? THREE.MathUtils.clamp(dpr, 0.5, 3) : 1
      const ratioChanged = nextDpr !== currentDpr
      const sizeChanged = nextWidth !== viewportWidth || nextHeight !== viewportHeight
      viewportWidth = nextWidth
      viewportHeight = nextHeight
      if (ratioChanged) {
        currentDpr = nextDpr
        renderer!.setPixelRatio(currentDpr)
        // gl_FragCoord 以设备像素计：扫描纹周期要按 DPR 换算，高分屏上才不会细成噪点。
        shared.scanPeriod.value = (Math.PI * 2) / (SCAN_PERIOD_PX * currentDpr)
      }
      if (ratioChanged || sizeChanged) renderer!.setSize(viewportWidth, viewportHeight, false)
    }

    applyTheme(document.documentElement.classList.contains('dark') ? 'dark' : 'light')
    resize(viewportWidth, viewportHeight, window.devicePixelRatio || 1)
    render()
    if (disposed) return null
    mountSucceeded = true

    return {
      syncView(view) {
        if (disposed) return
        if (animationFrame !== null) cancelAnimationFrame(animationFrame)
        animationFrame = null

        resize(view.viewportWidth, view.viewportHeight, view.dpr ?? window.devicePixelRatio ?? 1)
        applyTheme(view.theme ?? activeTheme ?? 'light')

        const targetCenter: Point = [view.center[0], view.center[1]]
        const targetZoom = view.zoom
        const targetPitch = view.pitch ?? currentPitch
        const targetBearing = currentBearing + THREE.MathUtils.euclideanModulo(
          (view.bearing ?? currentBearing) - currentBearing + 180,
          360,
        ) - 180
        const changed = targetCenter[0] !== currentCenter[0] ||
          targetCenter[1] !== currentCenter[1] || targetZoom !== currentZoom ||
          targetPitch !== currentPitch || targetBearing !== currentBearing
        const duration = Number.isFinite(view.animateMs) ? Math.max(0, view.animateMs ?? 0) : 0

        if (!changed || duration === 0) {
          currentCenter = targetCenter
          currentZoom = targetZoom
          currentPitch = targetPitch
          currentBearing = targetBearing
          render()
          return
        }

        const fromCenter: Point = [...currentCenter]
        const fromZoom = currentZoom
        const fromPitch = currentPitch
        const fromBearing = currentBearing
        const startedAt = performance.now()
        const tick = (now: number) => {
          if (disposed) return
          const progress = Math.min(1, Math.max(0, (now - startedAt) / duration))
          const eased = 1 - (1 - progress) ** 3
          currentCenter = [
            fromCenter[0] + (targetCenter[0] - fromCenter[0]) * eased,
            fromCenter[1] + (targetCenter[1] - fromCenter[1]) * eased,
          ]
          currentZoom = fromZoom + (targetZoom - fromZoom) * eased
          currentPitch = fromPitch + (targetPitch - fromPitch) * eased
          currentBearing = fromBearing + (targetBearing - fromBearing) * eased
          render()
          if (progress < 1) animationFrame = requestAnimationFrame(tick)
          else animationFrame = null
        }
        animationFrame = requestAnimationFrame(tick)
      },
      projectPoint: cameraRig.project,
      unprojectPoint: cameraRig.unproject,
      dispose: disposeInternal,
    }
  } catch {
    disposeInternal(false)
    return null
  }
}
