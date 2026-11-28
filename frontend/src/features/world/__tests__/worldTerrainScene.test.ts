import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const WORLD = join(__dirname, '..')
const ROOT = join(WORLD, '..', '..', '..', '..')
const scene = readFileSync(join(WORLD, 'containers', 'worldTerrainScene.ts'), 'utf-8')
const camera = readFileSync(join(WORLD, 'containers', 'worldTerrainCamera.ts'), 'utf-8')
const projectionAdapter = readFileSync(join(WORLD, 'containers', 'terrain', 'leafletPerspectiveProjection.ts'), 'utf-8')
const mesh = readFileSync(join(WORLD, 'containers', 'terrain', 'terrainMesh.ts'), 'utf-8')
const projection = readFileSync(join(WORLD, 'engine', 'worldProjection.ts'), 'utf-8')
const generator = readFileSync(join(ROOT, 'scripts', 'make_terrain_relief.py'), 'utf-8')

// 仅检查源码/资产生成契约，不创建 WebGL 上下文。
describe('独立 Three.js 世界地形模块', () => {
  it('公开 mount/syncView/正逆投影/dispose API，并统一走 worldProjection 转换', () => {
    expect(scene).toContain('export async function mountWorldTerrain(container: HTMLElement, options?: WorldTerrainOptions): Promise<WorldTerrainHandle | null>')
    expect(scene).toContain('syncView(view)')
    expect(scene).toContain('projectPoint: cameraRig.project')
    expect(scene).toContain('unprojectPoint: cameraRig.unproject')
    expect(scene).toContain('dispose: disposeInternal')
    expect(scene).toContain('worldPointToThree(WORLD_ATLAS_BOUNDS.center, HOLOGRAM_BASE_LIFT)')
    expect(projection).toContain('return [point[1], point[0]]')
    expect(projection).toContain('return [lng, lat, z]')
    expect(projectionAdapter).toContain('map.latLngToLayerPoint = (latlng) =>')
    expect(projectionAdapter).toContain('map.layerPointToLatLng = (point) =>')
  })

  it('透视相机使用 900×450 图集、真实高度网格和全息投影场（无光照、无法线贴图）', () => {
    expect(camera).toContain('new THREE.PerspectiveCamera')
    expect(scene).not.toContain('new THREE.OrthographicCamera')
    expect(scene).toContain('createWorldTerrainCamera(sampleHologramHeight)')
    expect(scene).toContain("import heightUrl from './terrain/height.png'")
    expect(scene).toContain("import albedoUrl from './terrain/albedo-neutral.webp'")
    // 全息是「光」不是受光材料：不加载 3MB 的法线贴图，也不建灯光（2026-11-25 用户：「我不是要浮雕感」）。
    // 只锁 import：源码注释里会提到这张图的名字，按裸文件名判会误伤。
    expect(scene).not.toContain("from './terrain/normal.webp'")
    expect(scene).toContain('loadTerrainImages(heightUrl, albedoUrl)')
    expect(scene).not.toContain('DirectionalLight')
    expect(scene).not.toContain('HemisphereLight')
    expect(scene).toContain('const stageGeometry = new THREE.PlaneGeometry(STAGE_SPAN, STAGE_SPAN)')
    expect(mesh).toContain('WORLD_ATLAS_BOUNDS.width')
    expect(mesh).toContain('WORLD_ATLAS_BOUNDS.height')
    expect(mesh).toContain('positions.setZ(i, terrainElevation(sampleHeight(field, u, v)))')
    expect(mesh).toContain('return terrainElevation(sampleHeight(field, u, v))')
    expect(mesh).toContain('geometry.computeVertexNormals()')
    expect(mesh).toContain('export const TERRAIN_HEIGHT_SCALE = 42')
    expect(mesh).toContain('widthSegments = 640')
    expect(mesh).toContain('heightSegments = 320')
    // 全息不是贴图：地形/故事点共享悬浮高度，稀疏光束从基座连到同一坡面。
    expect(scene).toContain('sampleTerrainHeight(point) + HOLOGRAM_BASE_LIFT')
    expect(scene).toContain('createProjectionBeamGeometry(images.height, images.albedo)')
    expect(scene).toContain('new THREE.LineSegments(beamGeometry, beamMaterial)')
    expect(scene).toContain('blending: THREE.AdditiveBlending')
    expect(mesh).toContain('export const HOLOGRAM_BASE_LIFT = 5')
    expect(mesh).toContain('positions.push(x, y, HOLOGRAM_STAGE_Z, x, y, elevation + HOLOGRAM_BASE_LIFT)')
    expect(mesh).toContain('samples[i] = rgba[i * 4]')
    // 法线贴图改为可选：受光材质才需要，生成器与资产契约保留。
    expect(mesh).toContain('export function createNormalTexture')
    expect(mesh).toContain('texture.colorSpace = THREE.NoColorSpace')
    expect(mesh).toContain('normal.naturalWidth !== DETAIL_NORMAL_WIDTH')
    expect(mesh).toContain('normalUrl?: string')
  })

  it('透视挂载与 2D 恢复都先收尾旧动画并归位地图面板', () => {
    expect(projectionAdapter.match(/map\.stop\(\)/g)).toHaveLength(2)
    expect(projectionAdapter.match(/map\.setView\(map\.getCenter\(\), map\.getZoom\(\), \{ animate: false \}\)/g)).toHaveLength(2)
    expect(projectionAdapter).toContain('zoomState._zoomAnimated = false')
    expect(projectionAdapter).toContain('zoomState._zoomAnimated = previousZoomAnimated')
    // 2026-11-25 实机抓获：切回 2D 时线稿先于 3D 卸载重建，按透视投影被算成十万像素、甩到视口外；
    // 恢复平面投影时必须遍历地图上的全部图层，并按平面投影重排 Image/SVGOverlay。
    expect(projectionAdapter).toContain('if (backToFlat) layer.setBounds(layer.getBounds())')
    expect(projectionAdapter).toMatch(/if \(backToFlat\) \{\s*map\.eachLayer\(visit\)/)
    expect(projectionAdapter).toContain('refreshLayers(true)')
  })

  it('canvas 不抢交互，静止没有永久 RAF，减少动效直接到位', () => {
    expect(scene).toContain("canvas.setAttribute('aria-hidden', 'true')")
    expect(scene).toContain("canvas.style.pointerEvents = 'none'")
    expect(scene).toContain('duration === 0')
    expect(scene).toContain('animationFrame = requestAnimationFrame(tick)')
    expect(scene).not.toContain('setAnimationLoop(')
    // 起步一次 + 续帧一次；静止路径不调用，且没有 setAnimationLoop 永久循环。
    expect(scene.match(/animationFrame = requestAnimationFrame\(tick\)/g)).toHaveLength(2)
  })

  it('webglcontextlost 与手动 dispose 在完整释放后仅通知一次，挂载失败不提前回调', () => {
    expect(scene).toContain('const onContextLost = () => disposeInternal()')
    expect(scene).toContain("canvas.addEventListener('webglcontextlost', onContextLost)")
    expect(scene).toContain("canvas.removeEventListener('webglcontextlost', onContextLost)")
    expect(scene).toMatch(/function disposeInternal\(notify = true\) \{\s*if \(disposed\) return\s*disposed = true/)
    expect(scene).toMatch(/renderer = null\s*canvas\.remove\(\)\s*\/\/[^\n]*\s*if \(notify && mountSucceeded\) options\?\.onDispose\?\.\(\)/)
    expect(scene).toMatch(/if \(disposed\) return null\s*mountSucceeded = true/)
    expect(scene).toMatch(/catch \{\s*disposeInternal\(false\)\s*return null\s*\}/)
  })

  it('失败返回 null，dispose 释放 RAF、几何、材质、纹理、renderer 和 canvas', () => {
    expect(scene).toContain('for (const geometry of geometries) geometry.dispose()')
    expect(scene).toContain('for (const material of materials) material.dispose()')
    expect(scene).toContain('for (const texture of textures) texture.dispose()')
    expect(scene).toContain('renderer.dispose()')
    expect(scene).toContain('renderer.forceContextLoss()')
    expect(scene).toContain('canvas.remove()')
    expect(scene).toContain('cancelAnimationFrame(animationFrame)')
    expect(scene).toMatch(/catch \{\s*disposeInternal\(false\)\s*return null\s*\}/)
  })
})

describe('真实高度资产生成契约', () => {
  it('高度直接来自源图 R 通道，与晕渲亮度分离', () => {
    expect(generator).toContain('elev = rgb[..., 0]  # R = 海拔')
    expect(generator).toContain('"height": elev')
    expect(generator).toContain('HEIGHT_W, HEIGHT_H = 1024, 512')
    expect(generator).toContain('save_height_and_albedo(fields["height"], fields["mask"])')
    expect(generator).toContain('normal_path = OUT_DIR / "normal.webp"')
    expect(generator).toContain('dy, dx = np.gradient(detail)')
    expect(generator).toContain('gradient_scale = DETAIL_HEIGHT_SCALE * (W / 900.0) * DETAIL_NORMAL_EXAGGERATION')
    expect(mesh).not.toContain('relief-light.webp')
    expect(mesh).not.toContain('relief-dark.webp')
  })

  it('全息投影双主题色板（浅色明亮房间 / 深色经典全息）+ 随视图移动的投影场', () => {
    // 2026-11-25 用户：「我不是要浮雕感，你见过那种未来的虚拟投影吗」。
    // 浅色主题是「明亮房间 + 青色投影基座」，外围仍为浅底；深色主题是经典近黑全息。
    // 2026-11-26 用户：「我指的是你的背景这一圈太深了」——浅色基座由近黑 0x062b3f 调浅为 0x2f7090，线条色不动。
    expect(scene).toContain('bgInner: 0x2f7090')
    expect(scene).not.toContain('bgInner: 0x062b3f')
    expect(scene).toContain('lineColor: 0x9bf8ff')
    expect(scene).toContain('bgOuter: 0xf4fafc')
    expect(scene).toContain('bgInner: 0x0a2b42')
    expect(scene).toContain('bgOuter: 0x020810')
    expect(scene).not.toContain('0x071b2d')
    expect(scene).not.toContain('0x030b16')
    expect(scene).toContain('scene.background = new THREE.Color(palette.bgOuter)')
    expect(scene).not.toContain('SEA_PLANE_SPAN')
    expect(scene).not.toContain('CanvasTexture')
    expect(scene).toContain('const STAGE_SPAN = 19200')
    // 网格格长必须整除图集宽，左右循环副本的接缝处网格才连得上。
    expect(scene).toContain('const STAGE_MINOR_CELL = WORLD_ATLAS_BOUNDS.width / 48')
    expect(scene).toContain('const STAGE_MAJOR_CELL = WORLD_ATLAS_BOUNDS.width / 12')
    expect(scene).toContain('const TERRAIN_WRAP_COPIES = Array.from({ length: 13 }, (_, i) => i - 6)')
    expect(scene).toContain('copy.position.x += k * WORLD_ATLAS_BOUNDS.width')
    // 投影场跟着视图中心走：中央亮、向外淡出，两圈虚线环是投影台边界。
    expect(scene).toContain('stageMaterial.uniforms.center.value.set(center[0], center[1])')
    expect(scene).toContain('stageMaterial.uniforms.fadeRadius.value = fadeRadius')
    expect(scene).toContain('stageMaterial.uniforms.ringRadius.value = fadeRadius * 0.95')
    expect(scene).toContain('float outerBand = 1.0 - smoothstep(coreWidth * 0.7, coreWidth * 1.6, abs(r - ringRadius) / w);')
    expect(scene).toContain('float ring = (outerBand + innerBand * dash * 0.65) * ringOpacity')
    // 开放高度场只画正面：真实深度遮挡保留，不再用 BackSide 复制一套错位结构线。
    expect(scene).toContain('transparent: true')
    expect(scene).toContain('depthWrite: side === THREE.FrontSide')
    expect(scene).toContain('depthTest: true')
    expect(scene).not.toContain('terrainShadow')
    expect(scene).not.toContain('new THREE.WireframeGeometry')
    expect(scene).not.toContain('THREE.BackSide')
    expect(scene).not.toContain('terrainBack')
    expect(scene).not.toContain('backFactor')
    expect(scene).toContain('addWrapped(terrain, 1)')
    expect(scene).toContain('landMask: { value: landMask }')
    expect(scene).toContain('vElevation = position.z')
    expect(scene).toContain('float mask = texture2D(landMask, vUv).a;')
    expect(scene).toContain('if (mask < 0.035) discard;')
    expect(scene.match(/animationFrame = requestAnimationFrame\(tick\)/g)).toHaveLength(2)
    expect(scene).toContain('geometries.add(stageGeometry)')
    expect(scene).toContain('materials.add(stageMaterial)')
    expect(scene).not.toContain('sun.position')
    expect(generator).toContain('relief_weight = np.clip((np.sqrt(nx * nx + ny * ny) - 0.025) / 0.18, 0.0, 1.0)')
  })

  it('全息地形只保留疏网格与少量高度带；连续海岸线按屏幕导数抗锯齿', () => {
    // 旧版 192×96 + 96×48 网格、约 29 级等高线和背面透线叠成「蓝色指纹」；现在只由正面画一套稀疏结构。
    expect(scene).toContain('vec2 minor = gridLines(vUv, vec2(96.0, 48.0), 0.75, 2.0);')
    expect(scene).toContain('vec2 major = gridLines(vUv, vec2(48.0, 24.0), 0.95, 2.5);')
    expect(scene).toContain('float gridCoreAlpha = max(minor.x * gridCore * 0.22, major.x * gridCore);')
    expect(scene).toContain('float contourCoreAlpha = line * contourCore * contourFade;')
    expect(scene).toContain('float level = vElevation * 0.24;')
    expect(scene).toContain('float levelWidth = max(fwidth(level), 0.0005);')
    expect(scene).toContain('float contourFade = 1.0 - smoothstep(0.12, 0.38, levelWidth);')
    expect(scene).not.toContain('float width = max(levelWidth * 1.1, 0.012);')
    // 海岸线用蒙版 0.5 等值线 + fwidth，不做邻 texel 硬比较（远景会断成黑点）。
    expect(scene).toContain('float maskWidth = max(fwidth(mask), 0.004);')
    expect(scene).toContain('float coast = 1.0 - smoothstep(maskWidth * 0.35, maskWidth * 1.25, abs(mask - 0.5));')
    expect(scene).toContain('float core = min(max(max(gridCoreAlpha, contourCoreAlpha), coastCoreAlpha), 1.0);')
  })

  it('全息地形的面只是淡光层；远景雾与静态扫描纹只减 alpha', () => {
    // 面不是着色实体：没有受光/背光，只有随高度与掠射角变亮的淡光层。
    expect(scene).toContain('vec3 rgb = tintColor * (1.0 + elevationGain * elevation) + rimColor * rimStrength * rim * land;')
    expect(scene).not.toContain('MeshStandardMaterial')
    // 雾距按相机到视图中心的距离等比缩放：任何缩放级下都是「中心清楚、远处淡出」。
    expect(scene).toContain('const FOG_NEAR_RATIO = 1.0')
    expect(scene).toContain('const FOG_FAR_RATIO = 2.8')
    expect(scene).toContain('shared.fogNear.value = distance * FOG_NEAR_RATIO')
    expect(scene).toContain('shared.fogFar.value = distance * FOG_FAR_RATIO')
    expect(scene).toContain('alpha *= opacityScale * scan * (1.0 - fogFactor) * projectionFade;')
    expect(scene).toContain('shared.projectionRadius.value = fadeRadius * 0.95')
    // 扫描纹是静态的：周期按 DPR 换算，不引入常驻 RAF。
    expect(scene).toContain('const SCAN_PERIOD_PX = 3')
    expect(scene).toContain('shared.scanPeriod.value = (Math.PI * 2) / (SCAN_PERIOD_PX * currentDpr)')
    expect(scene).not.toContain('setAnimationLoop(')
    // 颜色经 colorspace 片段输出：THREE.Color 的线性值不会被当成 sRGB 直接显示而发暗。
    expect(scene.match(/#include <colorspace_fragment>/g)).toHaveLength(2)
  })

  it('主题切换同步正面地形与投影场的全部 uniform', () => {
    expect(scene).toContain('applyTerrainTheme(frontMaterial.uniforms, palette, 1)')
    expect(scene).not.toContain('backMaterial')
    expect(scene).toContain('stageUniforms.innerColor.value.setHex(palette.bgInner)')
    expect(scene).toContain('stageUniforms.outerColor.value.setHex(palette.bgOuter)')
    expect(scene).toContain('stageUniforms.lineColor.value.setHex(palette.stageLineColor)')
    expect(scene).toContain('stageUniforms.ringOpacity.value = palette.ringOpacity')
    expect(scene).toContain('beamMaterial.color.setHex(palette.beamColor)')
    expect(scene).toContain('beamMaterial.opacity = palette.beamOpacity')
    // 全息颜色按色值原样输出，不经色调映射。
    expect(scene).toContain('toneMapped: false')
    expect(scene).not.toContain('ACESFilmic')
  })

  it('陆地掩膜使用无损 WebP，生成器保留几何自检与保存前后 RGBA 对拍', () => {
    const albedo = readFileSync(join(WORLD, 'containers', 'terrain', 'albedo-neutral.webp'))
    expect(albedo.subarray(0, 4).toString('ascii')).toBe('RIFF')
    expect(albedo.subarray(8, 12).toString('ascii')).toBe('WEBP')
    expect(generator).toContain('albedo_path = OUT_DIR / "albedo-neutral.webp"')
    expect(generator).toContain('albedo_path, "WEBP", lossless=True, quality=100, method=6')
    // 生成器侧的把关：栅格化不得经过取模的 project()，且产出后必须自检。
    expect(generator).toContain('((lon + 180.0) / 360.0 * W * ss, (90.0 - lat) / 180.0 * H * ss) for lon, lat in ring')
    expect(generator).toContain('assert_mask_sane(mask, expected_area / (360.0 * 180.0))')
    expect(generator).toContain('ANTARCTICA_MEAN_LAT = -63.0')
    expect(generator).toContain('np.array_equal(np.asarray(saved_albedo.convert("RGBA")), albedo_rgba)')
    // 像素级海洋/接缝/南极回归由 Python 测试用 Pillow 真正解码 WebP 执行。
    const pixelTest = readFileSync(join(ROOT, 'backend', 'services', 'world', 'test_terrain_assets.py'), 'utf-8')
    expect(pixelTest).toContain('def test_albedo_lossless_webp_land_mask()')
  })

  it('已运行生成器产出 1024×512 高度 PNG 与 4096×2048 无损 albedo WebP', () => {
    const height = readFileSync(join(WORLD, 'containers', 'terrain', 'height.png'))
    expect(height.readUInt32BE(16)).toBe(1024)
    expect(height.readUInt32BE(20)).toBe(512)
    const albedo = readFileSync(join(WORLD, 'containers', 'terrain', 'albedo-neutral.webp'))
    // 无损 WebP 使用 VP8L：签名 0x2f 后 28 位打包宽/高（各为实际值减一）。
    expect(albedo.subarray(12, 16).toString('ascii')).toBe('VP8L')
    expect(albedo[20]).toBe(0x2f)
    const dimensions = albedo.readUInt32LE(21)
    expect((dimensions & 0x3fff) + 1).toBe(4096)
    expect(((dimensions >>> 14) & 0x3fff) + 1).toBe(2048)
  })

  it('已生成高分辨率法线 WebP，细尺度地形不依赖低模猜起伏', () => {
    const normal = readFileSync(join(WORLD, 'containers', 'terrain', 'normal.webp'))
    expect(normal.subarray(0, 4).toString('ascii')).toBe('RIFF')
    expect(normal.subarray(8, 12).toString('ascii')).toBe('WEBP')
    expect(normal.byteLength).toBeGreaterThan(100_000)
  })
})
