import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const SRC = join(__dirname, '..', '..')
const map = readFileSync(join(SRC, 'world', 'containers', 'WorldMap.vue'), 'utf-8')
const main = readFileSync(join(SRC, '..', 'main.ts'), 'utf-8')

describe('真实 Z 轴地理场景', () => {
  it('地形平面逐帧对齐图集矩形：同缩放级只平移、跨缩放级先等比缩放再重新布局，不做透视栅格化', () => {
    expect(map).toContain('const showDepthAtlas')
    // 拖动帧仍只写位移（零重排）
    expect(map).toContain('depthPlaneRef.value.style.transform = `translate(${x}px, ${y}px)`')
    expect(map).toContain('will-change: transform;')
    expect(map).not.toContain('transition: transform 0.42s')
    expect(map).not.toContain('rotateX(${Math.max(18, 26 - z * 0.6)}deg)')
    expect(map).not.toContain('cameraZoom.value = map.getZoom()')
    expect(map).toContain('shape-rendering="geometricPrecision"')
    // 几何事实源 = 图集边界的容器矩形（位置走 NW 容器点，宽高按缩放级精确计算）——
    // 不是「中心对齐 + 按视口定尺寸」，也不拿取整后的两端点相减求宽（会冒出 0.9997 的 scale）
    expect(map).toContain('map!.latLngToContainerPoint(BLANK_ATLAS_BOUNDS.getNorthWest())')
    expect(map).toContain('w: ATLAS_W_UNITS * 2 ** map!.getZoom()')
    expect(map).not.toContain('BLANK_ATLAS_BOUNDS.getCenter())')
    expect(map).not.toMatch(/\.world-depth-plane\s*\{[^}]*inset:\s*-\d/)
    // 尺寸随缩放级：终态按当前 zoom 布局（宽 = 900·2^zoom，封顶防超大栅格），动画中间帧才等比缩放
    expect(map).toContain('el.style.width = `${ATLAS_W_UNITS * 2 ** layoutZoom}px`')
    expect(map).toContain('const DEPTH_LAYOUT_MAX_ZOOM = 2.75')
    expect(map).toContain("const DEPTH_ZOOM_TRANSITION = 'transform 0.25s cubic-bezier(0, 0, 0.25, 1)'")
    // 缩放动画起步：地形同步必调（真实事件透传），并顺手调度一次名签避让
    expect(map).toMatch(/map\.on\('zoomanim', \(e: L\.ZoomAnimEvent\) => \{\s*onDepthZoomAnim\(e\)\s*scheduleLabelDeclutter\(\)\s*\}\)/)
    expect(map).toMatch(/map\.on\('zoomend'[^)]*\)\s*=>\s*\{\s*syncDepthCamera\(true\)/)
    expect(map).toMatch(/map\.on\('moveend resize'[^)]*\)\s*=>\s*\{\s*syncDepthCamera\(true\)/)
  })

  it('上过缩放过渡必须自清（退化时序）：Leaflet 同步收尾后 zoomend 先于 zoomanim 处理器触发', () => {
    // 看门狗 + 下一帧自检，二者缺一都会让过渡一直挂着（下一次拖动即拖尾）
    expect(map).toMatch(/requestAnimationFrame\(\(\) => \{\s*if \(!zoomAnimating\(\)\) syncDepthCamera\(true\)/)
    expect(map).toContain('}, 260)')
    expect(map).toContain('if (depthZoomTimer) clearTimeout(depthZoomTimer)')
  })

  it('Leaflet 标记图标不吃全局 transform 过渡（flyTo / 动画收尾的滑行），且特异性不得反超 Leaflet 缩放规则', () => {
    expect(map).toContain(':where(.world-map) .leaflet-marker-icon')
    // 写成 .world-map .leaflet-marker-icon（0,2,0）会盖过 Leaflet 的 .leaflet-zoom-anim .leaflet-zoom-animated
    expect(map).not.toMatch(/\n\s*\.world-map \.leaflet-marker-icon/)
  })

  it('雕塑地形与「舞台只放故事」（2026-11-23 重设计）', () => {
    // 陆地填与舆图同投影的晕渲 pattern（明/暗两张），平涂渐变留作回退；深色与关闭浮雕的规则排在默认规则之后（后写者胜）
    expect(map).toContain("reliefPattern('atlas-land-relief', reliefLightUrl)")
    expect(map).toContain("reliefPattern('atlas-land-relief-dark', reliefDarkUrl)")
    expect(map).toContain('<linearGradient id="atlas-land-flat"')
    expect(map).toMatch(/\.dark \.world-depth-layer:last-of-type > g:first-of-type \{ fill: url\(#atlas-land-relief-dark\) !important; \}\s*\.no-relief \.world-depth-layer:last-of-type > g:first-of-type \{ fill: url\(#atlas-land-flat\) !important; \}/)
    // 现实国界 / 山地符号 / 南方大陆 / 浪花打类退场，图层菜单可找回；默认：雕塑地形开、现实国界关
    expect(map).toContain('function tagRealGeo(')
    expect(map).toContain("const baseLayers = ref({ relief: true, realGeo: false })")
    expect(map).toContain('.world-depth-layer .wm-real-geo,')
    expect(map).toContain('.show-real-geo .world-depth-layer .wm-real-geo,')
    // 取景贴着故事：不再被 maxZoom 1.35 卡在整颗地球，留白避开顶部命令栏与底部时间坞
    expect(map).toContain('paddingTopLeft: [72, 104]')
    expect(map).toContain('paddingBottomRight: [72, 176]')
    expect(map).toContain('maxZoom: 2.4')
    expect(map).not.toContain('maxZoom: 1.35')
    // 地形平面是 v-if 挂载：平面⇄立体切换换了元素，布局状态必须归零再同步（曾把地形缩成顶部一小块）
    expect(map).toMatch(/watch\(\s*depthPlaneRef,\s*\(el\) => \{\s*if \(!el\) return\s*planeZoom = Number\.NaN/)
    // 地点标签第二行说真话：谁在此 > 几起事件 > 类型词
    expect(map).toContain('function locationSubtitle(')
    expect(map).toContain('function presenceByLocation(')
    expect(map).toContain('function eventCountByLocation(')
  })

  it('三层重复线稿退役，只保留单层清晰主地形与环境影', () => {
    expect(map).toMatch(/const DEPTH_LAYERS = \[\s*\{ z: 0, opacity: 0\.96, blur: 0 \},?\s*\]/)
    expect(map).not.toContain('{ z: -36')
    expect(map).not.toContain('{ z: 32')
    expect(map).toContain('单层地形 + 环境影')
  })

  it('手绘与立体可切换，Leaflet 交互层不做变形', () => {
    expect(map).toContain('wm-tool--seg')
    // 地形分段（2026-11-24 改名）：手绘（默认）/ 立体并列两枚，各自显式置位并以 aria-pressed 暴露当前档位
    expect(map).toContain('@click="depthMode = true"')
    expect(map).toContain('@click="depthMode = false"')
    expect(map).toContain(':aria-pressed="depthMode"')
    expect(map).toContain(':aria-pressed="!depthMode"')
    expect(map).toContain('depth-3d')
    // 2026-11-24：renderBlankAtlas 不再按 showDepthAtlas 分叉（两种档位都保留矢量线稿层），
    // 深度模式的判定改由 syncDepthCamera / mountRealTerrain 内部的 terrainReady 守卫承担。
    expect(map).toContain('if (terrainReady.value && terrainHandle)')
    expect(map).toContain('map.fitBounds(blankAtlas.value ? BLANK_ATLAS_BOUNDS : BOUNDS)')
    expect(map).toContain('.depth-3d .world-map,')
    expect(map).toContain('.depth-3d .leaflet-container { position: relative; z-index: 1; background: transparent; }')
    expect(map).toContain('pointer-events: none;')
    // 图集之外是海（2026-11-24）：接缝在 140°W（阿拉斯加/育空），线稿左右各带一份循环副本，
    // 与 3D 地形的 TERRAIN_WRAP_COPIES 成对——两侧必须同在，否则接缝处线稿与地形对不上。
    expect(map).toContain('const ATLAS_WRAP_OFFSETS = [-ATLAS_W_UNITS, 0, ATLAS_W_UNITS] as const')
    expect(map).toContain('L.svgOverlay(makeBlankAtlasEl(), atlasBoundsShifted(offset)).addTo(map)')
    // 循环之后缩得太小会连成一条重复的细带：最小缩放收到 −1（曾 −2，一屏并排十来个世界）
    expect(map).toContain('minZoom: -1,')
    expect(map).not.toContain('minZoom: -2,')
    // 画布出画前的底色 = 该主题的远景海色（浅色冰蓝 / 深色深海），与 worldTerrainScene 的 seaEdge 逐值对应，不用页面底色。
    expect(map).toContain('.world-terrain-scene { background: #d6e7ef; }')
    expect(map).toContain('.dark .world-terrain-scene { background: #020810; }')
    expect(map).not.toContain('background: #e8eff1')
  })

  it('立体地形是默认底图（2026-11-24 用户拍板「倾向有起伏的 3D 版」），手绘退为可选档位', () => {
    // 默认档：Three.js 真三维地形（云白陆地 + 清晰山脊 + 浅蓝海面）
    expect(map).toMatch(/const depthMode = ref\(true\)/)
    expect(map).not.toMatch(/const depthMode = ref\(false\)/)
    // 工具条 3D 在前且默认选中，2D 为同视觉体系的可选平面档
    expect(map).toContain('<span>3D</span>')
    expect(map).toContain('<span>2D</span>')
    expect(map).not.toContain('<span>2.5D</span>')
    // 手绘 svg 带稳定类名供样式精确命中（可选档位仍在）
    expect(map).toContain("el.classList.add('wm-hand-atlas')")
  })

  it('透视 3D 不叠平面 SVG 线稿；2D 与 WebGL 兜底仍保留三份循环线稿', () => {
    expect(map).toContain('const showVectorAtlas = blankAtlas.value && (!showDepthAtlas.value || !terrainReady.value)')
    expect(map).toContain('if (showVectorAtlas && blankOverlays.length === 0)')
    expect(map).toContain('} else if (!showVectorAtlas && blankOverlays.length) {')
    // 平面 SVGOverlay 无法参与透视/地形遮挡，不能重新叠回 3D 顶上。
    expect(map).toContain('平面 SVGOverlay 不能做透视投影')
    expect(map).toContain('L.svgOverlay(makeBlankAtlasEl(), atlasBoundsShifted(offset)).addTo(map)')
  })

  it('2D 数字网格必须实际注入 SVG defs：不能只留下一个不存在的 pattern 引用', () => {
    // 实机曾出现 fill=url(#atlas-holo-grid) 但 defs 只在 3D 分支注册，导致陆地完全无纹理。
    expect(map).toContain('el.innerHTML = ATLAS_RELIEF_DEFS + HAND_ATLAS_DEFS + tagRealGeo(BLANK_ATLAS_INNER)')
    expect(map).toContain('id="atlas-holo-grid"')
    expect(map).toContain('id="atlas-holo-grid-dark"')
    expect(map).toContain('fill: url(#atlas-holo-grid) !important;')
    expect(map).toContain('fill: url(#atlas-holo-grid-dark) !important;')
    // 名牌随主题（2026-11-25 用户：「Light 主题下颜色太深」）：浅色是瓷白磨砂片，深色才是深底高对比。
    expect(map).toContain('background: rgba(252, 253, 254, .9);')
    expect(map).toContain('.dark .wm-loc-name,')
    expect(map).toContain('background: rgba(8, 24, 36, .9);')
  })

  it('海岸线几何已简化：碎屑过滤 + 切角，且不产生跨经线假直线（2026-11-24 调研规则①）', () => {
    const generator = readFileSync(join(SRC, '..', '..', '..', 'scripts', 'make_blank_atlas.py'), 'utf-8')
    // 碎屑阈值从 area<1.4 / extent<2.2 抬到 4.0（实测旧阈值放过了大量 2 单位的锯齿麻花岛）
    expect(generator).toContain('SPECK_MIN_AREA = 4.0')
    expect(generator).toContain('SPECK_MIN_EXTENT = 4.0')
    // Douglas-Peucker 只删点不改形状，删完仍是尖角——必须跟一次 Chaikin 切角
    expect(generator).toContain('def chaikin(')
    expect(generator).toContain('def chaikin_open(')
    expect(generator).toContain('pts = chaikin(pts, 2)')
    // ⚠ 反经线断行必须先于平滑：顺序反了会把跨经线远点插值成横穿地图的假直线（实机抓获）
    expect(generator).toContain('def split_antimeridian(')
    expect(generator).toContain('for seg in split_antimeridian(pts):')
    expect(generator).toContain('subs.extend(path_d(chaikin_open(seg, 2), close=False))')
    expect(generator).not.toContain('pts = chaikin_open(pts, 2)\n            subs.extend(path_d(pts, close=False))')
    // ⚠ DP 必须带最大段长约束：DP 只看「点到弦的距离」，一段长而平的海岸中间点全被删，
    // 两个相距 1000 单位的点直接相连成横穿画布的假直线（2026-11-24 实机抓获于北冰洋沿岸）。
    expect(generator).toContain('def simplify(points: list[tuple[float, float]], tol: float, max_seg: float = 60.0)')
    expect(generator).toContain('if best_d > tol or seg_len > max_seg:')
    // 生成物实测：海岸线环数从 58 降到约 30（碎屑岛被滤掉）
    const atlas = readFileSync(join(SRC, 'world', 'containers', 'blankAtlas.ts'), 'utf-8')
    const coast = atlas.slice(atlas.indexOf('<!-- 海岸线'), atlas.indexOf('</g>', atlas.indexOf('<!-- 海岸线')))
    expect((coast.match(/<path /g) || []).length).toBeLessThan(45)
    // 生成物实测：海岸线里不得有「又长又平」的线段——环被画布边缘撕开后在裂口处补弦的指纹
    // （2026-11-24：美洲环在 59.7°N / 69.6°N 各一条，立体档首屏与缩小视图都看得见）。
    // ⚠ 旧的「单个子路径 y 几乎不变且 x 跨度 > 800」查不到它：假直线被切成多段子路径，逐段都不满足。
    const num = /(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g
    const flatChords: string[] = []
    for (const d of coast.match(/<path d="([^"]+)"/g) || []) {
      for (const sub of d.split('M').slice(1)) {
        const pts = [...sub.matchAll(num)].map((m) => [+m[1], +m[2]])
        const walk = pts.length >= 3 ? [...pts, pts[0]] : pts // Z 闭合的那条弦也要查
        for (let i = 1; i < walk.length; i += 1) {
          const [ax, ay] = walk[i - 1]
          const [bx, by] = walk[i]
          if (Math.abs(bx - ax) > 100 && Math.abs(by - ay) < 1.5) flatChords.push(`${ax},${ay} -> ${bx},${by}`)
        }
      }
    }
    expect(flatChords, '海岸线里的假直线').toEqual([])
    // 生成器侧的真正成因与修法：project() 的取模把跨画布边缘的环撕成两半，闭合平滑沿裂口的弦插值。
    // 环必须在连续坐标上做面积/简化/平滑（unwrap_ring），最后裁回画布（ring_pieces）。
    expect(generator).toContain('def unwrap_ring(')
    expect(generator).toContain('pts = unwrap_ring([project(lo, la) for lo, la in ring])')
    expect(generator).toContain('subs.extend(ring_pieces(pts, close=True))')
    expect(generator).toContain('subs.extend(ring_pieces(pts, close=run is None))')
    // 日期线（180°）上被源数据切开的陆地：直边留给填充的隐式闭合，描边不得沿它画出一道假海岸线。
    // 判据必须是「整段连续点」——只摘第一条恰好等于 180° 的边，一串共线小段的其余部分照样被描出来。
    expect(generator).toContain('def dateline_run(')
    expect(generator).toContain('pts = pts[run[1] + 1:] + pts[:run[0] + 1]')
    expect(generator).toContain('pts = chaikin_open(pts, 2) if run is not None else chaikin(pts, 2)')
    // 生成物实测：画布内不得有沿着 180° 经线（svg x≈888.9）的竖直边
    const datelineChords = [...coast.matchAll(/M([^\"]+)/g)].flatMap((m) =>
      [...m[1].split('M')].flatMap((sub) => {
        const pts = [...sub.matchAll(num)].map((p) => [+p[1], +p[2]])
        return pts.slice(1).filter((p, i) => Math.abs(p[0] - 888.9) < 0.2 && Math.abs(pts[i][0] - 888.9) < 0.2 && Math.abs(p[1] - pts[i][1]) > 0.3)
      }),
    )
    expect(datelineChords, '日期线上的假海岸线').toEqual([])
  })

  it('悬停倾斜指令已退出应用，不再注册到 main', () => {
    expect(main).not.toContain('depthTilt')
    expect(main).not.toContain('depth-tilt')
  })

  it('P2 主地形使用 last-of-type 接触影，赤道退场且标记有稳定底板', () => {
    expect(map).toContain('.world-depth-layer:last-of-type > g:first-of-type')
    expect(map).toContain('.world-depth-layer:last-of-type { filter: drop-shadow')
    expect(map).toContain('.world-depth-layer > path:nth-of-type(2) { display: none; }')
    expect(map).toContain('fill: url(#atlas-land-relief) !important')
    expect(map).toContain('const ATLAS_RELIEF_DEFS')
    expect(map).toContain('background: rgba(8, 24, 36, .9);')
    expect(map).toContain('if (hasVisibleNodes.value) fitAll()')
    expect(map).toContain('function entitySubtitle(')
    expect(map).toContain('<strong>${esc(loc.name)}</strong><small>')
    expect(map).toContain('.wm-node--character .wm-char-name { position: absolute; right: 16px;')
    expect(map).toContain('.replace(/<path d="M0,250H1000"[^>]*\\/>\\s*/, \'\')')
  })
})
