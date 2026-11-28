<script setup lang="ts">
/**
 * 世界地图（Leaflet CRS.Simple + 零图片点阵画布）。
 *
 * 图层（自下而上）：底图占位 → move 轨迹线 → 疆域 polygon → 事件 marker → 地点 marker → 人物 marker。
 * 地点/人物/事件用 divIcon 自定义视觉（wm- 前缀样式在底部非 scoped style 块——
 * Leaflet 创建的 DOM 不在 Vue scoped 作用域内）。
 *
 * 坐标约定：Leaflet [lat,lng]，CRS.Simple 下 lat=y、lng=x；内部坐标 Point=[x,y]。
 * 设计意图：事件溯源的世界地图——拖时间轴，人物/疆域/轨迹/历史事件随 currentTime 回放。

 * 视觉契约（2026-11-25 透视真三维）：双主题色板（浅色冰蓝 / 深色深海）+ 真实高度网格 + 可倾斜/旋转的透视相机；
 * Leaflet 的正逆投影统一委托给 Three，故事层保持原有点击、拖拽、弹窗与矢量语义。
 */
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import Icon from '../../../components/Icon.vue'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import { useWorld } from '../composables/useWorld'
import { useMapEdit, resolveImageUrl, editUndo, editRedo } from '../composables/useMapEdit'
import { eventPoint, stripPointFromNote, centroid } from '../engine/eventPoint'
import { childrenIndex } from '../engine/locationTree'
import { EVENT_TYPE_COLOR, eventDisplayName } from '../engine/eventTemplates'
import { formatTime } from '../engine/timeFormat'
import { relationTypeMeta } from '../engine/relationTypes'
import {
  arcControlPoint,
  countSyntheticTail,
  distToSeg,
  pickNearest,
  pickScaleBarDays,
  resampleRing,
} from '../engine/mapGeometry'
import { escapeHtml as esc } from '../../../shared/utils/htmlText'
import { shouldReduceMotion } from '../../../shared/utils/motion'
import { focusDurationMs } from '../engine/mapMotion'
import {
  clampTerrainPitch,
  DEFAULT_TERRAIN_PITCH,
  MAX_TERRAIN_PITCH,
  normalizeTerrainBearing,
} from '../engine/worldProjection'
import { FrameExitQueue } from '../engine/frameExitQueue'
import { declutterLabels, labelPriority, type LabelBox } from '../engine/labelDeclutter'
import {
  installLeafletPerspectiveProjection,
  type LeafletPerspectiveProjection,
} from './terrain/leafletPerspectiveProjection'
import RelationInlineForm from '../presentation/RelationInlineForm.vue'
import { BLANK_ATLAS_INNER, BLANK_ATLAS_VIEWBOX } from './blankAtlas'
import reliefLightUrl from './terrain/relief-light.webp'
import reliefDarkUrl from './terrain/relief-dark.webp'
import type { WorldTerrainHandle } from './worldTerrainScene'
import type { ChangeSetMapProjection } from '../engine/changeSet'
import type { DrawMode, WorldEvent, WorldLocation, WorldMapLayer, WorldRelation, Point } from '../engine/types'

const props = defineProps<{
  bookId: string
  /** 拾取模式：null=浏览, 'location'=点选建地点, 'quick-note'=速记新地点标位（点击 emit pick） */
  pickingMode?: 'location' | 'quick-note' | 'change-set-to' | null
  /** 绘制模式：非 null 时地图点击收集顶点（point 模式单击即完成），双击/Enter/完成闭合后 emit draw-complete */
  drawMode?: DrawMode
  /** D4 比例尺标定（books.map_scale；null=未标定角标显示引导） */
  mapScale?: MapScale | null
  /** 地标脉冲高亮（面板 📍 定位回指；WorldView 定时摘除——class 常驻会在 zoomend 重渲时随机重播） */
  highlightLocationId?: string | null
  /** 未入账变更集的空间投影：由 engine/changeSet 唯一投影器生成，不并入正式 refs。 */
  previewProjection?: ChangeSetMapProjection | null
  previewCompare?: 'overlay' | 'before' | 'after'
}>()

const emit = defineEmits<{
  pick: [point: [number, number]]
  'draw-complete': [points: [number, number][]]
  'entity-click': [entityId: string]
  /** 事件成为一等工作对象：点击同时联动地图、时间游标与统一焦点。 */
  'event-click': [eventId: string]
  'location-detail': [locationId: string]
  /** 地标点击回指（与 popup 并存；父级据此在地点面板内高亮+滚动对应条目） */
  'location-highlight': [locationId: string]
  /** 空态行动卡（2026-11-23 重设计）：「在地图上点一个地点」——父级进入点选建地点 */
  'create-location': []
  /** 空态行动卡：「和 AI 一起想」——父级展开 AI 共创副驾 */
  'open-ai': []
}>()

// ===== D4 比例尺标定：拉线捕获 + 左下角比例尺角标 =====
import { pxPerDay, blankAtlasSuggestedDays, type MapScale } from '../engine/distance'

const calibrating = ref(false)
const calibPoints = ref<[number, number][]>([])
let calibLine: L.Polyline | null = null
const scaleBarText = ref('')

function startCalibrating() {
  calibrating.value = true
  calibPoints.value = []
  if (calibLine && map) { map.removeLayer(calibLine); calibLine = null }
}
function stopCalibrating() {
  calibrating.value = false
}
function renderCalibLine() {
  if (!map) return
  if (calibLine) map.removeLayer(calibLine)
  calibLine = null
  if (calibPoints.value.length) {
    calibLine = L.polyline(
      calibPoints.value.map(([x, y]) => L.latLng(y, x)),
      { color: '#4f46e5', weight: 2, dashArray: '6 4' },
    ).addTo(map)
  }
}

/** 角标：按当前缩放选一个 60~160px 的整数天值画「—— ≈ N 天步程」（玩具感来源） */
function updateScaleBar() {
  const ppd = pxPerDay(props.mapScale)
  if (!map || ppd == null) { scaleBarText.value = ''; return }
  const zoom = map.getZoom()
  // CRS.Simple 覆写了 scale(zoom)=2^zoom（非 EPSG:3857 的 256·2^zoom）：
  // zoom 0 时 1 tile(256px) 恰覆盖 256 内部单位 → 1 screen px = 1/2^z 内部单位
  const unitsPerScreenPx = 1 / (2 ** zoom)
  const days = pickScaleBarDays(ppd, unitsPerScreenPx)
  scaleBarText.value = days == null ? '已标定' : `≈ ${days < 1 ? '半日' : days + ' 天'}步程`
}

function onCalibrateStart() { startCalibrating() }

onMounted(() => {
  window.addEventListener('velluma:map-calibrate-start', onCalibrateStart)
  // 初渲即有角标（2026-09-04 审计修复：此前只在缩放后出现——已标定的书
  // 加载完成时角标为空，必须先缩放一次才渲染）
  nextTick(() => updateScaleBar())
})
onBeforeUnmount(() => window.removeEventListener('velluma:map-calibrate-start', onCalibrateStart))
watch(() => props.mapScale, () => nextTick(() => updateScaleBar()))

const containerRef = ref<HTMLDivElement | null>(null)
let map: L.Map | null = null
/** 容器尺寸观察：标题栏/Source List/Inspector 改变地图可用高宽后同步 Leaflet */
let mapResizeObserver: ResizeObserver | null = null
let mapResizeRaf: number | null = null
let baseImageLayer: L.LayerGroup | null = null
let trackLayer: L.LayerGroup | null = null
let territoryLayer: L.LayerGroup | null = null
let eventLayer: L.LayerGroup | null = null
let markerLayer: L.LayerGroup | null = null
let entityLayer: L.LayerGroup | null = null
let relationLayer: L.LayerGroup | null = null
let rippleLayer: L.LayerGroup | null = null
let drawLayer: L.LayerGroup | null = null
let editHitLayer: L.LayerGroup | null = null
let editSelLayer: L.LayerGroup | null = null
/** 变更集幽灵层：与正式世界账本隔离，预演关闭即整层消失。 */
let previewLayer: L.LayerGroup | null = null
let previewBoundsPoints: Point[] = []
/** 图片层 id → overlay 实例（编辑拖拽时直接 setBounds，避免整层重建闪烁） */
const overlayMap = new Map<string, L.ImageOverlay>()
/** 占位面板的矢量线稿层：左右各带一份循环副本（图集之外是海，接缝两侧要接得上） */
let blankOverlays: L.SVGOverlay[] = []

// ---- 游标帧差分的轻量过渡（只作用于呈现层，不改可见集与推演语义） ----
const frameExits = new FrameExitQueue(180)
function cancelFrameExit(key: string, marker?: L.Marker) {
  frameExits.cancel(key)
  marker?.getElement()?.classList.remove('wm-frame-exit')
}
function addFrameMarker(key: string, layer: L.LayerGroup, marker: L.Marker) {
  cancelFrameExit(key, marker)
  layer.addLayer(marker)
  if (!shouldReduceMotion()) marker.getElement()?.classList.add('wm-frame-enter')
  scheduleLabelDeclutter()
}
function removeFrameMarker(key: string, layer: L.LayerGroup, marker: L.Marker, onRemoved: () => void) {
  if (frameExits.has(key)) return
  if (shouldReduceMotion()) {
    layer.removeLayer(marker)
    onRemoved()
    return
  }
  const el = marker.getElement()
  el?.classList.remove('wm-frame-enter')
  el?.classList.add('wm-frame-exit')
  frameExits.schedule(key, () => {
    layer.removeLayer(marker)
    onRemoved()
  })
}

// ---- 绘制草稿状态 ----
/** 草稿顶点（内部坐标 [x,y] + 时间戳；时间戳用于双击闭合时识别伴随产生的合成顶点） */
const draftPoints = ref<{ p: [number, number]; t: number }[]>([])
/** 橡皮筋连线（最后顶点 → 光标），mousemove 高频更新独立维护 */
let rubberLine: L.Polyline | null = null
const drawing = computed(() => !!props.drawMode)
/** 预览色与最终落图色一致：疆域紫 / 路径蓝（画出来的就是将要得到的） */
const drawColor = computed(() => (props.drawMode === 'territory' ? '#a855f7' : '#3b82f6'))

const { showToast } = useToast()
const { show: showConfirm } = useConfirmDialog()

const {
  locations,
  events,
  worldState,
  entities,
  relations,
  currentTime,
  locationsById,
  updateLocationCoords,
  renameLocation,
  deleteLocation,
  mapLayers,
  mapStrokes,
  createEvent,
  createEntity,
  updateEntityArchive,
} =
  useWorld()

const { mapEditMode, selectedLayerId, queueLayerPatch, removeLayer, reorderLayer, importImage, enterMapEdit, exitMapEdit, penColor, penWidth, eraserMode, canEditUndo, canEditRedo, addStroke, eraseStroke, clearAllStrokes } =
  useMapEdit()

const editingImages = computed(() => mapEditMode.value === 'images')
/** 任何沉浸编辑（疆域绘制 / 底图编辑）时数据层禁交互 */
const inEditMode = computed(() => !!props.drawMode || mapEditMode.value !== null)
const selectedLayer = computed(
  () => mapLayers.value.find((l) => l.id === selectedLayerId.value) || null,
)
const fileInputRef = ref<HTMLInputElement | null>(null)

// 图层显隐（右上工具条）
const layerVisible = ref({
  tracks: true,
  territory: true,
  events: true,
  locations: true,
  characters: true,
  relations: true,
})

const LAYER_TOGGLES: { key: keyof typeof layerVisible.value; icon: string; label: string }[] = [
  { key: 'characters', icon: 'users', label: '实体' },
  { key: 'relations', icon: 'link', label: '关系' },
  { key: 'locations', icon: 'map-pin', label: '地点' },
  { key: 'events', icon: 'flag', label: '事件' },
  { key: 'territory', icon: 'globe', label: '疆域' },
  { key: 'tracks', icon: 'arrows-right-left', label: '移动轨迹' },
]

const entitiesById = computed<
  Record<string, { name: string; entity_type: string; intro: string; importance?: number }>
>(() => {
  const m: Record<string, { name: string; entity_type: string; intro: string; importance?: number }> = {}
  for (const e of entities.value)
    m[e.id] = { name: e.name, entity_type: e.entity_type, intro: e.intro || '', importance: e.importance }
  return m
})

/** zoom 低于此值隐藏地点/人物名字标签（只留色点），避免密集重叠 */
const LABEL_ZOOM = 0
const showLabels = () => (map ? map.getZoom() >= LABEL_ZOOM : true)

// 内部坐标范围 0..1000
const BOUNDS = L.latLngBounds([[0, 0], [1000, 1000]])

/**
 * 空白舆图默认底图：手绘风地球世界平面（无标注——空白即未书写）。
 * 海岸线/湖泊/河流/国界取自 Natural Earth 50m 真实地理数据（等距圆柱投影，
 * scripts/make_blank_atlas.py 生成 → blankAtlas.ts），svgOverlay 绑在内部坐标上
 * 随地图缩放/平移；海岸线走 #wm-ink-soft 细毛边滤镜，纬线/经线 30° 淡虚线，
 * 南缘一道未知的南方大陆虚影。⚠ viewBox 与 BLANK_ATLAS_BOUNDS 必须同为 2:1，
 * 否则大陆纵向变形。
 */

/** 空白舆图 SVG 元素（⚠ Leaflet SVGOverlay 只接受元素——传字符串不会被解析成 DOM，addLayer 直接抛错） */
/**
 * 手绘层的柔光体积滤镜（2026-11-24 用户：「太生硬，希望柔和一点、接近次时代」）。
 * 第三版（调研驱动）几何已简化，内阴影只留一点体积暗示——不再靠它遮锯齿。
 * defs 用 :scope > defs 定位，不参与 nth-of-type，陆地组序号不漂。
 */
const HAND_ATLAS_DEFS = `<defs>
  <filter id="wm-hand-relief" x="-2%" y="-4%" width="104%" height="108%" color-interpolation-filters="sRGB">
    <feGaussianBlur in="SourceAlpha" stdDeviation="4" result="blur"/>
    <feOffset in="blur" dx="0" dy="0" result="off"/>
    <feComposite in="off" in2="SourceAlpha" operator="arithmetic" k1="0" k2="0" k3="-1" k4="1" result="inner"/>
    <feFlood flood-color="#5d7a8a" flood-opacity=".18" result="tint"/>
    <feComposite in="tint" in2="inner" operator="in" result="shade"/>
    <feGaussianBlur in="shade" stdDeviation="3" result="soft"/>
    <feComposite in="soft" in2="SourceAlpha" operator="in" result="clipped"/>
    <feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="clipped"/></feMerge>
  </filter>
  <filter id="wm-hand-relief-dark" x="-2%" y="-4%" width="104%" height="108%" color-interpolation-filters="sRGB">
    <feGaussianBlur in="SourceAlpha" stdDeviation="4" result="blur"/>
    <feOffset in="blur" dx="0" dy="0" result="off"/>
    <feComposite in="off" in2="SourceAlpha" operator="arithmetic" k1="0" k2="0" k3="-1" k4="1" result="inner"/>
    <feFlood flood-color="#041018" flood-opacity=".22" result="tint"/>
    <feComposite in="tint" in2="inner" operator="in" result="shade"/>
    <feGaussianBlur in="shade" stdDeviation="3" result="soft"/>
    <feComposite in="soft" in2="SourceAlpha" operator="in" result="clipped"/>
    <feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="clipped"/></feMerge>
  </filter>
</defs>`

function makeBlankAtlasEl(): SVGElement {
  const el = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  el.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  el.setAttribute('viewBox', BLANK_ATLAS_VIEWBOX)
  // 手绘世界地图（2026-11-24）：稳定类名供样式精确命中，不依赖 Leaflet 的匿名 svg。
  el.classList.add('wm-hand-atlas')
  // 生成物只改运行时表示：地理路径保持原样，暖棕线稿统一替换为冷灰蓝并去毛边。
  el.innerHTML = ATLAS_RELIEF_DEFS + HAND_ATLAS_DEFS + tagRealGeo(BLANK_ATLAS_INNER)
    .replace(/rgba\(110,85,45,/g, 'rgba(71,85,105,')
    .replace(/filter="url\(#wm-ink-soft\)"/g, '')
    .replace(/<path d="M0,250H1000"[^>]*\/>\s*/, '')
    .replace(/rgba\(71,85,105,\.055\)/g, 'rgba(71,85,105,.16)')
  return el
}

// 地点三类配色（空心环点，与实心人物点区分）。
// 2026-11-23 重设计：冷青只留给系统/人物/AI，暖金只留给事件——地点走中性色（2026-11 §51 的旧紫 point 已退役）。
const LOC_KIND_COLOR: Record<string, string> = {
  point: '#667e92',
  region: '#4f7f8f',
  route: '#8c7a55',
}
const LOC_KIND_SUB: Record<string, string> = { point: '地点', region: '区域', route: '路径' }

// ===== 底图：图片拼贴层（常驻最底）+ images 编辑态交互 =====

function layerBounds(l: { x: number; y: number; w: number; h: number }): L.LatLngBounds {
  return L.latLngBounds([
    [l.y - l.h / 2, l.x - l.w / 2],
    [l.y + l.h / 2, l.x + l.w / 2],
  ])
}

async function renderBaseImages() {
  if (!map || !baseImageLayer) return
  baseImageLayer.clearLayers()
  overlayMap.clear()
  for (const l of mapLayers.value) {
    const url = await resolveImageUrl(l.image_url)
    if (!map || !baseImageLayer) return // 卸载竞态
    const ov = L.imageOverlay(url, layerBounds(l), {
      opacity: l.opacity ?? 1,
      interactive: false,
    })
    overlayMap.set(l.id, ov)
    baseImageLayer.addLayer(ov)
  }
  renderBlankAtlas()
}

/** 空白舆图：无底图（图片+笔迹皆空）时铺手绘世界平面，有内容即撤 */
const blankAtlas = computed(() => mapLayers.value.length === 0 && mapStrokes.value.length === 0)
/**
 * 底图档位：depthMode=true 为可倾斜/旋转的透视真实地形；false 为 2D 数字全息矢量档。
 * 镜头状态只留在组件内，不写 localStorage；切书/重开不制造跨 origin 的状态漂移。
 */
const depthMode = ref(true)
const terrainPitch = ref(DEFAULT_TERRAIN_PITCH)
const terrainBearing = ref(0)
const cameraMenuOpen = ref(false)
const cameraOrbiting = ref(false)
const layerMenuOpen = ref(false)
const showDepthAtlas = computed(() => blankAtlas.value && depthMode.value)

// ===== 雕塑地形（2026-11-23 重设计）：陆地不再是平涂渐变，而是与舆图同投影的真实海拔晕渲 =====
// 两张 WebP 由 scripts/make_terrain_relief.py 生成（原料与许可见该脚本头注释），作 SVG pattern 填进
// 陆地多边形；海面透明，由场景背景承担。⚠ 图像与 blankAtlas.ts 必须同一投影（中央经线 40°E 的
// 等距圆柱）——改投影两侧一起改，否则浮雕与海岸线错位。平涂渐变（atlas-land-flat）留作关掉浮雕时的回退。
const reliefPattern = (id: string, href: string) =>
  `<pattern id="${id}" patternUnits="userSpaceOnUse" x="0" y="0" width="1000" height="500" viewBox="0 0 1000 500" preserveAspectRatio="none">` +
  `<image href="${href}" x="0" y="0" width="1000" height="500" preserveAspectRatio="none"/></pattern>`
const ATLAS_RELIEF_DEFS = `<defs>
  ${reliefPattern('atlas-land-relief', reliefLightUrl)}
  ${reliefPattern('atlas-land-relief-dark', reliefDarkUrl)}
  <pattern id="atlas-holo-grid" patternUnits="userSpaceOnUse" width="14" height="14">
    <rect width="14" height="14" fill="#eef6f9" />
    <path d="M14 0H0V14" fill="none" stroke="#7fb0c2" stroke-opacity=".32" stroke-width=".65" />
    <circle cx="0" cy="0" r="1.1" fill="#86b7c8" fill-opacity=".45" />
  </pattern>
  <pattern id="atlas-holo-grid-dark" patternUnits="userSpaceOnUse" width="14" height="14">
    <rect width="14" height="14" fill="#0d3045" />
    <path d="M14 0H0V14" fill="none" stroke="#43bedd" stroke-opacity=".12" stroke-width=".65" />
    <circle cx="0" cy="0" r="1.1" fill="#78dff2" fill-opacity=".26" />
  </pattern>
  <linearGradient id="atlas-land-flat" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="currentColor" stop-opacity=".12" />
    <stop offset=".46" stop-color="currentColor" stop-opacity=".26" />
    <stop offset="1" stop-color="currentColor" stop-opacity=".42" />
  </linearGradient>
</defs>`

/**
 * 给生成物里的「现实地理装饰」打类：国界 / 山地符号 / 南方大陆虚影 / 浪花。
 * 这是 2177 年的虚构世界——现实国界没有叙事意义，默认退场（.wm-real-geo），图层菜单「现实国界」可开。
 * 选择器按 make_blank_atlas.py 的描边属性定位（改生成器需同步）。
 */
function tagRealGeo(svg: string): string {
  return svg
    .replace(
      /<g (filter="url\(#wm-ink-soft\)" stroke="rgba\(110,85,45,\.4\)" stroke-width="0\.9" fill="none" stroke-dasharray="1\.2 3"[^>]*)>/,
      '<g class="wm-real-geo" $1>',
    )
    .replace(
      /<path (d="M[^"]*" stroke="rgba\(110,85,45,\.4\)" stroke-width="0\.9" fill="none")\/>/,
      '<path class="wm-real-geo" $1/>',
    )
    .replace(
      /<path (d="M[^"]*" stroke="rgba\(110,85,45,\.3\)" stroke-width="1\.2"[^>]*stroke-dasharray="6 5")/,
      '<path class="wm-real-geo" $1',
    )
    .replace(
      /<path (d="M[^"]*" stroke="rgba\(110,85,45,\.28\)" stroke-width="1" fill="none")\/>/,
      '<path class="wm-real-geo" $1/>',
    )
}

/** 底图图层（与数据图层 layerVisible 分开）：雕塑地形默认开，现实国界默认关 */
const baseLayers = ref({ relief: true, realGeo: false })

const blankDepthSvg = ATLAS_RELIEF_DEFS + tagRealGeo(BLANK_ATLAS_INNER)
  .replace(/rgba\(110,85,45,/g, 'rgba(71,85,105,')
  .replace(/filter="url\(#wm-ink-soft\)"/g, '')
const depthPlaneRef = ref<HTMLElement | null>(null)
// 真三维按需加载：Three 只消费 Leaflet 视图快照，失败时原单层 SVG 地形继续兜底。
const terrainContainerRef = ref<HTMLElement | null>(null)
const terrainReady = ref(false)
let terrainHandle: WorldTerrainHandle | null = null
let perspectiveProjection: LeafletPerspectiveProjection | null = null
let terrainMounting = false
let terrainMountEpoch = 0
let terrainThemeObserver: MutationObserver | null = null

function currentTerrainTheme(): 'light' | 'dark' {
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light'
}

function syncRealTerrain(view?: { center?: Point; zoom?: number; pitch?: number; bearing?: number; animateMs?: number }) {
  if (!map || !terrainHandle || !containerRef.value) return
  const center = map.getCenter()
  // 保留前三段给既有浏览器几何对拍；俯仰与旋转另用独立 dataset 暴露。
  containerRef.value.dataset.terrainView = `${center.lng},${center.lat},${map.getZoom()}`
  containerRef.value.dataset.terrainPitch = String(terrainPitch.value)
  containerRef.value.dataset.terrainBearing = String(terrainBearing.value)
  terrainHandle.syncView({
    center: view?.center ?? [center.lng, center.lat],
    zoom: view?.zoom ?? map.getZoom(),
    pitch: view?.pitch ?? terrainPitch.value,
    bearing: view?.bearing ?? terrainBearing.value,
    viewportWidth: containerRef.value.clientWidth || 1,
    viewportHeight: containerRef.value.clientHeight || 1,
    dpr: window.devicePixelRatio || 1,
    theme: currentTerrainTheme(),
    animateMs: shouldReduceMotion() ? 0 : view?.animateMs ?? 0,
  })
}

function perspectiveGroups(): (L.LayerGroup | null)[] {
  return [
    trackLayer,
    territoryLayer,
    rippleLayer,
    eventLayer,
    markerLayer,
    entityLayer,
    relationLayer,
    drawLayer,
    editHitLayer,
    editSelLayer,
    previewLayer,
  ]
}

function restorePerspectiveProjection() {
  perspectiveProjection?.restore()
  perspectiveProjection = null
}

async function mountRealTerrain() {
  const container = terrainContainerRef.value
  if (!container || !showDepthAtlas.value || terrainHandle || terrainMounting) return
  terrainMounting = true
  const epoch = ++terrainMountEpoch
  try {
    const { mountWorldTerrain } = await import('./worldTerrainScene')
    const handle = await mountWorldTerrain(container, {
      onFrame: () => {
        if (epoch !== terrainMountEpoch) return
        perspectiveProjection?.refresh()
        scheduleLabelDeclutter()
      },
      onDispose: () => {
        if (epoch !== terrainMountEpoch) return
        restorePerspectiveProjection()
        terrainHandle = null
        terrainReady.value = false // 上下文丢失后由原单层 SVG 立即接管
        renderBlankAtlas()
      },
    })
    if (epoch !== terrainMountEpoch || !showDepthAtlas.value) {
      handle?.dispose()
      return
    }
    terrainHandle = handle
    terrainReady.value = !!handle
    if (handle && map) {
      perspectiveProjection = installLeafletPerspectiveProjection(map, handle, perspectiveGroups)
      renderBlankAtlas()
      syncRealTerrain()
    } else {
      renderBlankAtlas()
    }
  } catch {
    restorePerspectiveProjection()
    terrainHandle = null
    terrainReady.value = false // 静态单层地形兜底，不影响 Leaflet 交互
    renderBlankAtlas()
  } finally {
    terrainMounting = false
  }
}

function disposeRealTerrain() {
  terrainMountEpoch++
  terrainMounting = false
  cameraMenuOpen.value = false
  cameraOrbiting.value = false
  restorePerspectiveProjection()
  const handle = terrainHandle
  terrainHandle = null
  handle?.dispose()
  terrainReady.value = false
}

// ===== 地形平面的几何同步（2026-11-23 修复：滚轮缩放后标记漂离地形） =====
// 深度模式下 Leaflet 线稿层被移除，地形平面是唯一的地理底图——它必须逐帧对齐
// 「图集边界在当前视图里的真实矩形」，否则标记（按缩放级定位）一缩放就漂离地形。
// 做法分三档：①同一缩放级（拖动帧）只写位移，零重排；②跨缩放级的动画中间帧
// 沿用既有布局做绕左上角的等比缩放（合成器缩放已有位图，廉价）；③终态
// （zoomend / moveend）按当前缩放级重新布局，矢量按新尺寸重新栅格，保持清晰。
// 警示：不要回到「只平移」（尺寸按视口定）——任何非初始缩放级都会错位；
// 也不要让 scale 常驻——位图放大即「太糊」（见 incidents 2026-11-23 两条反馈）。

/** 图集边界的内部坐标跨度（lng 50..950 × lat 275..725，与 viewBox 1000×500 同为 2:1） */
const ATLAS_W_UNITS = 900
const ATLAS_H_UNITS = 450
/** 布局缩放级上限：平面宽 = 900·2^z px，封顶 6063px 防超大栅格；超出部分由 transform 放大（≤1.19×） */
const DEPTH_LAYOUT_MAX_ZOOM = 2.75
/** 平面当前布局所用的缩放级（NaN = 尚未布局） */
let planeZoom = Number.NaN
/** 与 Leaflet `.leaflet-zoom-animated` 同曲线同时长，缩放动画期间地形与线稿面板同步走 */
const DEPTH_ZOOM_TRANSITION = 'transform 0.25s cubic-bezier(0, 0, 0.25, 1)'

/**
 * 图集边界在当前视图里的容器矩形（地形平面的唯一几何事实源）。
 * 位置走 latLngToContainerPoint（含拖动中的面板位移）；宽高按缩放级精确计算——
 * Leaflet 的容器点取整到整像素，用两端点相减求宽会带进 ~0.5px 误差，让 scale 冒出 0.9997 这类值。
 */
function atlasRect() {
  const nw = map!.latLngToContainerPoint(BLANK_ATLAS_BOUNDS.getNorthWest())
  return { x: nw.x, y: nw.y, w: ATLAS_W_UNITS * 2 ** map!.getZoom(), h: ATLAS_H_UNITS * 2 ** map!.getZoom() }
}

/** 目标视图（zoomanim 给出的目标缩放级与中心）下的图集矩形——动画开始时即可算出终态 */
function targetAtlasRect(zoom: number, center: L.LatLng) {
  const origin = map!.project(center, zoom).subtract(map!.getSize().divideBy(2))
  const nw = map!.project(BLANK_ATLAS_BOUNDS.getNorthWest(), zoom).subtract(origin)
  return { x: nw.x, y: nw.y, w: ATLAS_W_UNITS * 2 ** zoom }
}

/** 把平面按给定矩形摆放：布局尺寸不变时用等比缩放（绕平面左上角）贴到矩形上。
 *  分数缩放级（zoomSnap 0.25）下 2^z 有浮点误差，|s−1|<1e-4 视为 1——不留给合成器一个无谓的缩放。 */
function placeDepthPlane(r: { x: number; y: number; w: number }) {
  const raw = r.w / (ATLAS_W_UNITS * 2 ** planeZoom)
  const s = Math.abs(raw - 1) < 1e-4 ? 1 : raw
  depthPlaneRef.value!.style.transform =
    s === 1 ? `translate(${r.x}px, ${r.y}px)` : `translate(${r.x}px, ${r.y}px) scale(${s})`
}

/**
 * 同步地形平面。final=false：拖动/动画中间帧（同缩放级只写位移；跨缩放级等比缩放）；
 * final=true：终态——按当前缩放级重新布局（清晰栅格）并清掉过渡。
 * 拖动帧直接写 DOM，避免 Vue diff 与 transform 过渡拖尾。
 */
function syncDepthCamera(final = false) {
  if (!map) return
  if (terrainReady.value && terrainHandle) {
    syncRealTerrain()
    return
  }
  if (!depthPlaneRef.value) return
  const el = depthPlaneRef.value
  const r = atlasRect()
  const z = map.getZoom()
  if (final || !Number.isFinite(planeZoom)) {
    const layoutZoom = Math.min(z, DEPTH_LAYOUT_MAX_ZOOM)
    if (layoutZoom !== planeZoom) {
      planeZoom = layoutZoom
      el.style.width = `${ATLAS_W_UNITS * 2 ** layoutZoom}px`
      el.style.height = `${ATLAS_H_UNITS * 2 ** layoutZoom}px`
    }
    el.style.transition = 'none'
    placeDepthPlane(r)
    return
  }
  if (z === planeZoom) {
    const x = r.x
    const y = r.y
    depthPlaneRef.value.style.transform = `translate(${x}px, ${y}px)`
    return
  }
  el.style.transition = 'none'
  placeDepthPlane(r)
}

/** Leaflet 是否正处于 CSS 缩放动画中（私有字段，仅作时序判据读取，不写入） */
function zoomAnimating() {
  return Boolean((map as unknown as { _animatingZoom?: boolean } | null)?._animatingZoom)
}
/** 看门狗句柄：上过过渡就必须有人负责清（卸载时也清） */
let depthZoomTimer: ReturnType<typeof setTimeout> | null = null

/**
 * 地形平面是 v-if 挂载的：立体/平面来回切换会换一个新 DOM 元素（只有 CSS 默认尺寸 900×450），
 * 而 planeZoom 还留着旧布局的缩放级——不重置就会按旧尺寸摆放新元素，地形缩成一小块并与标记错位。
 * 警示：元素一换，布局状态必须归零并立刻做一次终态同步。
 */
watch(
  depthPlaneRef,
  (el) => {
    if (!el) return
    planeZoom = Number.NaN
    void nextTick(() => syncDepthCamera(true))
  },
  { flush: 'post' },
)

/**
 * CSS 缩放动画（滚轮 / 缩放钮 / setZoom 动画）：与 Leaflet 面板同曲线过渡到终态矩形；
 * zoomend 后 syncDepthCamera(true) 再落回布局尺寸。减少动效时不做过渡，终态直接到位。
 *
 * 警示（退化时序，2026-11-23 实测）：两次取景挤进同一帧时，Leaflet 自己的 zoomanim 处理器
 * 会发现「目标 == 当前视图」并**同步收尾**（zoomend 先于本处理器触发），此后再无 zoomend。
 * 若只在这里上过渡，它就一直挂着——下一次拖动就拖尾 250ms。所以上完过渡必须自检：
 * 下一帧发现已不在动画中就立刻落终态，另留 260ms 看门狗（Leaflet 自身兜底是 250ms）。
 */
function onDepthZoomAnim(e: L.ZoomAnimEvent) {
  if (!map || !showDepthAtlas.value) return
  if (terrainReady.value && terrainHandle) {
    syncRealTerrain({ center: [e.center.lng, e.center.lat], zoom: e.zoom, animateMs: 250 })
    return
  }
  if (!depthPlaneRef.value || !Number.isFinite(planeZoom)) return
  if (shouldReduceMotion()) return
  depthPlaneRef.value.style.transition = DEPTH_ZOOM_TRANSITION
  placeDepthPlane(targetAtlasRect(e.zoom, e.center))
  if (depthZoomTimer) clearTimeout(depthZoomTimer)
  depthZoomTimer = setTimeout(() => {
    depthZoomTimer = null
    if (!zoomAnimating()) syncDepthCamera(true)
  }, 260)
  requestAnimationFrame(() => {
    if (!zoomAnimating()) syncDepthCamera(true)
  })
}
// 实机复核拍板：三层重复线稿会产生重影，纵深只由单层地形 + 环境影承担。
const DEPTH_LAYERS = [
  { z: 0, opacity: 0.96, blur: 0 },
]
function depthLayerStyle(z: number, opacity: number, blur: number) {
  return {
    transform: `translateZ(${z}px)`,
    opacity: String(opacity),
    filter: blur ? `blur(${blur}px)` : undefined,
  }
}
/** 浮动提示卡只在真正一片空白时出现（有了第一个名字，提示就完成使命） */
const showBlankCard = computed(
  () => blankAtlas.value && entities.value.length === 0 && locations.value.length === 0,
)
/** 图例只在图上真有可交互节点时出现（实体可能全未落位——对着空图教拖拽是误导） */
const hasVisibleNodes = computed(
  () =>
    entities.value.some((e) => !!entityDisplayPosition(e.id)) ||
    locations.value.some((l) => l.coord_x != null && l.coord_y != null),
)

/**
 * 空白舆图在内部坐标中的落位：lng 50..950 × lat 275..725 = 2:1，与 viewBox
 * 1000×500 严格同比（等距圆柱不变形），视野初始也框到这里。
 */
const BLANK_ATLAS_BOUNDS = L.latLngBounds([
  [275, 50],
  [725, 950],
])
/** 用户接管过视野（手动拖/缩）后，初始取景不再插手 */
let viewTouched = false
let framing = false // 程序化 fitBounds 期间置位，防止自己的取景被记成用户操作

function frameInitialView() {
  if (!map || viewTouched) return
  framing = true
  // 参考 v2：有世界内容时优先贴近对象，而不是把几个标记缩在整张世界地图里。
  if (hasVisibleNodes.value) fitAll()
  else map.fitBounds(blankAtlas.value ? BLANK_ATLAS_BOUNDS : BOUNDS, { animate: false })
  framing = false
  syncDepthCamera(true)
}

/**
 * 图集左右循环的副本偏移（内部坐标单位，一个图集宽 900）。
 * 图集之外是海（worldTerrainScene），接缝在 140°W——阿拉斯加/育空在这里被切成两半。
 * 不循环的话，缩小后大陆会带着一道直切口漂在海里，两半隔着整个舞台宽；
 * 3D 地形那侧有同样的循环副本（worldTerrainScene 的 TERRAIN_WRAP_COPIES），两侧必须同在。
 */
const ATLAS_WRAP_OFFSETS = [-ATLAS_W_UNITS, 0, ATLAS_W_UNITS] as const

function atlasBoundsShifted(offset: number): L.LatLngBounds {
  return L.latLngBounds([
    [BLANK_ATLAS_BOUNDS.getSouth(), BLANK_ATLAS_BOUNDS.getWest() + offset],
    [BLANK_ATLAS_BOUNDS.getNorth(), BLANK_ATLAS_BOUNDS.getEast() + offset],
  ])
}

function renderBlankAtlas() {
  if (!map) return
  // 2D 与 WebGL 兜底保留原矢量线稿；透视 3D 使用随山体遮挡的结构线框/等高线，
  // 平面 SVGOverlay 不能做透视投影，继续叠在顶上必然与山地错位。
  const showVectorAtlas = blankAtlas.value && (!showDepthAtlas.value || !terrainReady.value)
  if (showVectorAtlas && blankOverlays.length === 0) {
    blankOverlays = ATLAS_WRAP_OFFSETS.map((offset) =>
      L.svgOverlay(makeBlankAtlasEl(), atlasBoundsShifted(offset)).addTo(map),
    )
  } else if (!showVectorAtlas && blankOverlays.length) {
    for (const overlay of blankOverlays) map.removeLayer(overlay)
    blankOverlays = []
  }
  frameInitialView()
}

/** images 编辑态：每图透明点击区（选中）+ 选中框/手柄 */
function renderEditImages() {
  if (!map || !editHitLayer || !editSelLayer) return
  editHitLayer.clearLayers()
  editSelLayer.clearLayers()
  geomRefs.clear()
  if (mapEditMode.value !== 'images') return
  for (const l of mapLayers.value) {
    const hit = L.rectangle(layerBounds(l), {
      stroke: false,
      fill: true,
      fillColor: '#7c6aad',
      fillOpacity: 0.05,
    })
    hit.on('click', (e) => {
      L.DomEvent.stopPropagation((e as unknown) as Event)
      selectedLayerId.value = l.id
    })
    editHitLayer.addLayer(hit)
  }
  renderSelection()
}

/** 选中图层的编辑框几何引用（拖动中直接 setBounds/setLatLng，不重建） */
const geomRefs = new Map<string, { rect: L.Rectangle; handles: L.Marker[] }>()

function makeCenterHandleIcon(): L.DivIcon {
  return L.divIcon({
    className: 'wm-handle-icon',
    html: '<div class="wm-handle wm-handle--center" title="拖动移动"></div>',
    iconSize: [0, 0],
  })
}
function makeCornerIcon(): L.DivIcon {
  return L.divIcon({
    className: 'wm-handle-icon',
    html: '<div class="wm-handle" title="拖动缩放"></div>',
    iconSize: [0, 0],
  })
}

function renderSelection() {
  if (!editSelLayer || !editHitLayer) return
  editSelLayer.clearLayers()
  geomRefs.clear()
  const l = selectedLayer.value
  if (!l || mapEditMode.value !== 'images') return
  const rect = L.rectangle(layerBounds(l), {
    color: '#7c6aad',
    weight: 1.5,
    dashArray: '6 4',
    fill: false,
    interactive: false,
  })
  editSelLayer.addLayer(rect)
  const handles: L.Marker[] = []

  // 中心手柄：拖动整图
  const center = L.marker([l.y, l.x], {
    icon: makeCenterHandleIcon(),
    draggable: true,
    zIndexOffset: 1000,
  })
  let last = { x: l.x, y: l.y, w: l.w, h: l.h }
  center.on('drag', (e) => {
    const ll = (e.target as L.Marker).getLatLng()
    last = { ...last, x: ll.lng, y: ll.lat }
    applyGeom(l.id, last)
  })
  center.on('dragend', () => {
    queueLayerPatch(props.bookId, l.id, { x: last.x, y: last.y })
    renderEditImages()
  })
  editSelLayer.addLayer(center)
  handles.push(center)

  // 4 角手柄：对角锚定自由缩放（w/h 独立，素材可拉伸）
  const anchors: [number, number][] = [
    [l.x + l.w / 2, l.y + l.h / 2], // 左上 → 锚右下
    [l.x - l.w / 2, l.y + l.h / 2], // 右上 → 锚左下
    [l.x - l.w / 2, l.y - l.h / 2], // 右下 → 锚左上
    [l.x + l.w / 2, l.y - l.h / 2], // 左下 → 锚右上
  ]
  const corners: [number, number][] = [
    [l.x - l.w / 2, l.y - l.h / 2],
    [l.x + l.w / 2, l.y - l.h / 2],
    [l.x + l.w / 2, l.y + l.h / 2],
    [l.x - l.w / 2, l.y + l.h / 2],
  ]
  corners.forEach(([cx, cy], i) => {
    const h = L.marker([cy, cx], {
      icon: makeCornerIcon(),
      draggable: true,
      zIndexOffset: 1000,
    })
    const [ax, ay] = anchors[i]
    h.on('drag', (e) => {
      const ll = (e.target as L.Marker).getLatLng()
      const nw = Math.max(20, Math.abs(ll.lng - ax))
      const nh = Math.max(20, Math.abs(ll.lat - ay))
      last = { x: (ax + ll.lng) / 2, y: (ay + ll.lat) / 2, w: nw, h: nh }
      applyGeom(l.id, last)
    })
    h.on('dragend', () => {
      queueLayerPatch(props.bookId, l.id, {
        x: last.x,
        y: last.y,
        w: last.w,
        h: last.h,
      })
      renderEditImages()
    })
    editSelLayer.addLayer(h)
    handles.push(h)
  })

  geomRefs.set(l.id, { rect, handles })
}

/** 拖动中本地几何跟随（overlay + 框 + 手柄）；数据与落库在 dragend */
function applyGeom(
  layerId: string,
  g: { x: number; y: number; w: number; h: number },
) {
  const b = layerBounds(g)
  overlayMap.get(layerId)?.setBounds(b)
  const refs = geomRefs.get(layerId)
  if (!refs) return
  refs.rect.setBounds(b)
  refs.handles[0]?.setLatLng([g.y, g.x])
  const cs: [number, number][] = [
    [g.x - g.w / 2, g.y - g.h / 2],
    [g.x + g.w / 2, g.y - g.h / 2],
    [g.x + g.w / 2, g.y + g.h / 2],
    [g.x - g.w / 2, g.y + g.h / 2],
  ]
  cs.forEach(([cx, cy], i) => refs.handles[i + 1]?.setLatLng([cy, cx]))
}

/** 以当前视图中心放置导入的图片（file 按钮与拖拽 drop 共用） */
async function importImageAtView(file: File) {
  if (!map) return
  const c = map.getCenter()
  const b = map.getBounds()
  const viewW = Math.abs(b.getEast() - b.getWest()) || 600
  await importImage(props.bookId, file, c.lng, c.lat, viewW)
}

async function onFile(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0]
  if (!f) return
  try {
    await importImageAtView(f)
    showToast('图片已导入——拖中心移动，拖角缩放', 'success')
  } catch (err) {
    showToast('导入失败：' + ((err as Error)?.message || '未知错误'), 'error')
  } finally {
    if (fileInputRef.value) fileInputRef.value.value = ''
  }
}

function removeSelected() {
  if (selectedLayer.value) removeLayer(props.bookId, selectedLayer.value.id)
}

function toggleEdit(mode: 'images' | 'draw') {
  if (mapEditMode.value === mode) exitMapEdit()
  else enterMapEdit(mode)
}

// ===== 底图：手绘笔迹（canvas 覆盖层，rAF 全量重绘同步地图）=====

// ⚠ canvas 2D 的 strokeStyle 按 CSS <color> 解析，不支持 var()（非法值被静默忽略，
// 画成上一支笔的颜色，且 var() 字符串会随 addStroke 落库）——画笔必须用固定 hex，
// 勿换主题 token（token 分主题变色，也不适合作为入库数据的颜色语义）
const PEN_COLORS = ['#64748b', '#334155', '#1d4ed8', '#475569', '#b91c1c', '#1c1917']
// 渲染侧兜底：UX 重构期曾有 'var(--info)'/'var(--danger)' 入库，归一回退色
// （只修显示不改库；redo 按原串重建也照样归一）
const _STROKE_COLOR_FIX: Record<string, string> = { 'var(--info)': '#1d4ed8', 'var(--danger)': '#b91c1c' }
const PEN_SIZES = [2, 4, 8]

const strokeCanvasRef = ref<HTMLCanvasElement | null>(null)
/** 正在画的笔（内部坐标，实时预览；pointerup 时落库） */
const draftStroke = ref<[number, number][]>([])
const drawingMap = computed(() => mapEditMode.value === 'draw')
let painting = false
let strokeRafId: number | null = null

function scheduleStrokeRedraw() {
  if (strokeRafId !== null) return
  strokeRafId = requestAnimationFrame(() => {
    strokeRafId = null
    drawStrokes()
  })
}

function drawStrokes() {
  const cv = strokeCanvasRef.value
  if (!cv || !map) return
  const dpr = window.devicePixelRatio || 1
  const w = cv.clientWidth
  const h = cv.clientHeight
  if (w === 0 || h === 0) return
  const pw = Math.round(w * dpr)
  const ph = Math.round(h * dpr)
  if (cv.width !== pw || cv.height !== ph) {
    cv.width = pw
    cv.height = ph
  }
  const ctx = cv.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  // 已存笔迹 + 正在画的草稿笔
  const all: { color: string; width: number; points: [number, number][] }[] = [
    ...mapStrokes.value.map((s) => ({ color: s.color, width: s.width, points: s.points as [number, number][] })),
  ]
  if (draftStroke.value.length > 1) {
    all.push({ color: penColor.value, width: penWidth.value, points: draftStroke.value })
  }
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  for (const s of all) {
    if (s.points.length < 2) continue
    const pts = s.points.map(([x, y]) => {
      const cp = map!.latLngToContainerPoint([y, x])
      return [cp.x, cp.y] as [number, number]
    })
    ctx.strokeStyle = _STROKE_COLOR_FIX[s.color] ?? s.color
    ctx.lineWidth = s.width
    ctx.beginPath()
    ctx.moveTo(pts[0][0], pts[0][1])
    // 中点二次贝塞尔平滑
    for (let i = 1; i < pts.length - 1; i++) {
      const mx = (pts[i][0] + pts[i + 1][0]) / 2
      const my = (pts[i][1] + pts[i + 1][1]) / 2
      ctx.quadraticCurveTo(pts[i][0], pts[i][1], mx, my)
    }
    ctx.lineTo(pts[pts.length - 1][0], pts[pts.length - 1][1])
    ctx.stroke()
  }
}

function canvasToInternal(e: PointerEvent): [number, number] | null {
  const cv = strokeCanvasRef.value
  if (!cv || !map) return null
  const r = cv.getBoundingClientRect()
  const cp = L.point(e.clientX - r.left, e.clientY - r.top)
  const ll = map.containerPointToLatLng(cp)
  return [ll.lng, ll.lat]
}

function onStrokeDown(e: PointerEvent) {
  if (mapEditMode.value !== 'draw') return
  const p = canvasToInternal(e)
  if (!p) return
  ;(e.target as HTMLElement).setPointerCapture?.(e.pointerId)
  painting = true
  if (eraserMode.value) {
    eraseAtPoint(p)
  } else {
    draftStroke.value = [p]
    scheduleStrokeRedraw()
  }
}
function onStrokeMove(e: PointerEvent) {
  if (!painting || mapEditMode.value !== 'draw') return
  const p = canvasToInternal(e)
  if (!p || !map) return
  if (eraserMode.value) {
    eraseAtPoint(p)
    return
  }
  const last = draftStroke.value[draftStroke.value.length - 1]
  if (!last) return
  // 屏幕空间 >1.5px 才收点（降密度）
  const a = map.latLngToContainerPoint([last[1], last[0]])
  const b = map.latLngToContainerPoint([p[1], p[0]])
  if (a.distanceTo(b) > 1.5) {
    draftStroke.value = [...draftStroke.value, p]
    scheduleStrokeRedraw()
  }
}
async function onStrokeUp() {
  if (!painting) return
  painting = false
  const pts = draftStroke.value
  draftStroke.value = []
  scheduleStrokeRedraw()
  if (pts.length >= 2) {
    try {
      await addStroke(props.bookId, penColor.value, penWidth.value, pts)
    } catch (err) {
      showToast('笔迹保存失败：' + ((err as Error)?.message || ''), 'error')
    }
  }
}

/** 橡皮：屏幕空间点到各笔折线距离 < 阈值 → 删除命中的那笔 */
function eraseAtPoint(p: [number, number]) {
  if (!map) return
  const cp = map.latLngToContainerPoint([p[1], p[0]])
  for (const s of [...mapStrokes.value].reverse()) {
    let hit = false
    const pts = s.points as [number, number][]
    for (let i = 0; i < pts.length - 1 && !hit; i++) {
      const a = map.latLngToContainerPoint([pts[i][1], pts[i][0]])
      const b = map.latLngToContainerPoint([pts[i + 1][1], pts[i + 1][0]])
      if (distToSeg(cp, a, b) < 10 + s.width / 2) hit = true
    }
    if (hit) {
      eraseStroke(props.bookId, s.id)
      return
    }
  }
}

/** 地点子级索引（marker 内部构造记号 / popup 计数行共用） */
const locChildren = computed(() => childrenIndex(locations.value))

/**
 * 地点标签第二行说真话（2026-11-23 重设计）：谁在此 > 几起事件 > 类型词。
 * 「在此」= 人物此刻的推演位置落在该地点约 130km 内（3 个内部坐标单位）。
 */
function locationSubtitle(loc: WorldLocation, hereNames: string[], nEvents: number): string {
  if ((locChildren.value.get(loc.id) || []).length) return '内部构造'
  if (hereNames.length === 1) return `${hereNames[0]}在此`
  if (hereNames.length > 1) return `${hereNames.length} 人在此`
  if (nEvents) return `${nEvents} 起事件`
  return LOC_KIND_SUB[loc.kind] || loc.kind
}
function presenceByLocation(): Map<string, string[]> {
  const out = new Map<string, string[]>()
  const placed = locations.value.filter((l) => l.coord_x != null && l.coord_y != null && !l.parent_id)
  for (const cs of worldState.value.character_states) {
    if (!cs.alive || !cs.position) continue
    for (const l of placed) {
      if (Math.hypot(cs.position[0] - l.coord_x!, cs.position[1] - l.coord_y!) <= 3) {
        const name = entitiesById.value[cs.entity_id]?.name
        if (name) out.set(l.id, [...(out.get(l.id) ?? []), name])
        break
      }
    }
  }
  return out
}
/** 各地点发生过的事件数：事件直挂 location_id，或移动事件的到达地 */
function eventCountByLocation(): Map<string, number> {
  const out = new Map<string, number>()
  for (const e of events.value) {
    const ids = [e.location_id, (e.payload as { to_location_id?: string | null } | undefined)?.to_location_id]
    for (const id of ids) if (id) out.set(id, (out.get(id) ?? 0) + 1)
  }
  return out
}

/**
 * 此刻在场（2026-11-23 重设计）：活着且此刻有推演位置的人物，配上最近的顶层地点名——
 * 顶部在场条的数据源，点一下飞过去。「在场」口径与地点标签的「X在此」一致（约 130km 内）；
 * 在途的人给「在途」。最多列 6 人，免得挤成一行小字。
 */
const onstage = computed(() => {
  const placed = locations.value.filter((l) => l.coord_x != null && l.coord_y != null && !l.parent_id)
  const out: { id: string; name: string; place: string; hint: string; x: number; y: number }[] = []
  for (const cs of worldState.value.character_states) {
    if (!cs.alive || !cs.position) continue
    const ent = entitiesById.value[cs.entity_id]
    if (!ent) continue
    let place = ''
    let best = 3
    for (const l of placed) {
      const d = Math.hypot(cs.position[0] - l.coord_x!, cs.position[1] - l.coord_y!)
      if (d <= best) {
        best = d
        place = l.name
      }
    }
    if (!place && cs.label?.includes('在途')) place = '在途'
    out.push({
      id: cs.entity_id,
      name: ent.name,
      place,
      hint: `${ent.name} · ${cs.label || place || '位置未定'}`,
      x: cs.position[0],
      y: cs.position[1],
    })
  }
  return out.slice(0, 6)
})
/** 「此刻」片里直接列几个人，多出的折成「+N」（点开展开；纯本地 UI 状态） */
const ONSTAGE_INLINE = 3
const onstageExpanded = ref(false)
const onstageShown = computed(() =>
  onstageExpanded.value ? onstage.value : onstage.value.slice(0, ONSTAGE_INLINE),
)

// ===== 名签碰撞避让（2026-11-23 重设计）：放不下的名签降为点 =====
// 渲染与逐帧同步后调度一次量测（rAF 合并）。同一帧内先把所有名签显出来量尺寸、算完再隐藏，
// 中间不过绘制，所以不会闪。隐藏只藏名签不藏点：点的 title 始终可悬停看名，悬停时名签临时显出。
// 优先级与「让位」规则在 engine/labelDeclutter.ts（纯函数，有对拍）。
let declutterRaf = 0
function scheduleLabelDeclutter() {
  if (declutterRaf) return
  declutterRaf = requestAnimationFrame(() => {
    declutterRaf = 0
    declutterLabelsNow()
  })
}
function declutterLabelsNow() {
  const items: { icon: HTMLElement; priority: number }[] = []
  const collect = (group: L.LayerGroup | null, kind: 'entity' | 'location') => {
    if (!group) return
    group.eachLayer((layer) => {
      const marker = layer as L.Marker
      if (typeof marker.getElement !== 'function') return
      const icon = marker.getElement()
      const label = icon?.querySelector<HTMLElement>(kind === 'location' ? '.wm-loc-name' : '.wm-char-name')
      if (!icon || !label) return
      icon.classList.remove('wm-label-hidden') // 先显出才量得到
      items.push({ icon, priority: labelPriority(kind, label.textContent || '') })
    })
  }
  collect(markerLayer, 'location')
  collect(entityLayer, 'entity')
  if (items.length < 2) return
  const boxes: LabelBox[] = items.map((it, i) => {
    const r = it.icon.querySelector('.wm-loc-name, .wm-char-name')!.getBoundingClientRect()
    return { id: String(i), priority: it.priority, x: r.left, y: r.top, w: r.width, h: r.height }
  })
  const hidden = declutterLabels(boxes)
  for (const id of hidden) items[Number(id)].icon.classList.add('wm-label-hidden')
}

function renderMarkers() {
  if (!map || !markerLayer) return
  markerLayer.clearLayers()
  if (!layerVisible.value.locations) return
  const withLabel = showLabels()
  // 有子级标记（内部构造提示）：环点内加一点
  const locKids = locChildren.value
  const presence = presenceByLocation()
  const eventCount = eventCountByLocation()
  for (const loc of locations.value) {
    // 上图权 = parent_id IS NULL（docs/reports/location-interior.md 渲染契约）：内部构造只进详情抽屉
    if (loc.parent_id) continue
    if (loc.coord_x == null || loc.coord_y == null) continue
    const color = LOC_KIND_COLOR[loc.kind] || LOC_KIND_COLOR.point
    const hasInner = (locKids.get(loc.id) || []).length > 0
    const icon = L.divIcon({
      className: 'wm-loc-icon',
      html: `<div class="wm-loc${hasInner ? ' wm-loc--inner' : ''}${props.highlightLocationId === loc.id ? ' wm-loc--hl' : ''}" style="--c:${color}"><span class="wm-loc-ring"></span>${
        hasInner ? '<span class="wm-loc-dot"></span>' : ''
      }${
        withLabel
          ? `<span class="wm-loc-name"><strong>${esc(loc.name)}</strong><small>${esc(locationSubtitle(loc, presence.get(loc.id) ?? [], eventCount.get(loc.id) ?? 0))}</small></span>`
          : ''
      }</div>`,
      iconSize: [0, 0],
    })
    // draggable：拖拽微调位置（松手落库，不进 undo）；绘制期禁用交互让点击穿透到地图
    const m = L.marker([loc.coord_y, loc.coord_x], {
      icon,
      title: loc.name,
      draggable: !inEditMode.value,
      interactive: !inEditMode.value,
    })
    m.on('dragend', () => {
      const ll = m.getLatLng()
      updateLocationCoords(props.bookId, loc.id, ll.lng, ll.lat)
    })
    // 点击回指（popup 照常开；父级据此联动地点面板条目）
    m.on('click', () => emit('location-highlight', loc.id))
    m.bindPopup(buildLocPopupHtml(loc))
    markerLayer.addLayer(m)
  }
  scheduleLabelDeclutter()
}

/** 地点 popup：名字 + 类型/简介 + 内部构造行 + 详情/改名/删除（事件在 popupopen 委托绑定） */
function buildLocPopupHtml(loc: WorldLocation): string {
  const innerCount = (locChildren.value.get(loc.id) || []).length
  return (
    `<div class="wm-pop-title">${esc(loc.name)}</div>` +
    `<span class="wm-pop-sub">${esc(loc.kind)}</span>` +
    (loc.intro ? `<div class="wm-pop-intro">${esc(loc.intro)}</div>` : '') +
    (innerCount ? `<div class="wm-pop-inner">内部构造 ${innerCount} ›</div>` : '') +
    `<div class="wm-pop-edit" data-loc-id="${loc.id}">` +
    `<input class="wm-pop-input" data-loc-name value="${esc(loc.name)}" />` +
    `<button class="wm-pop-btn" data-act="detail" title="地点详情与内部构造">详情</button>` +
    `<button class="wm-pop-btn" data-act="save" title="保存改名">改名</button>` +
    `<button class="wm-pop-btn wm-pop-btn--danger" data-act="del" title="删除地点">删除</button>` +
    `</div>`
  )
}

/** move 轨迹线：完成的=点画墨线；在途=青墨虚线流动（行军中） */
let lastTrackSig = ''

/** 轨迹层帧频门控签名：可见 move 集 + 在途样式位——两者只在游标跨过事件
 *  time_start/time_end 边界的离散时刻变化，连续滑动帧间恒等（门控跳过重建） */
function trackSignature(): string {
  const t = currentTime.value
  const parts: string[] = []
  for (const e of events.value) {
    if (e.event_type !== 'move' || e.time_start > t) continue
    if ((((e.payload as { path?: unknown })?.path) as unknown[] | undefined)?.length < 2) continue
    parts.push(`${e.id}:${t < e.time_end ? 1 : 0}`)
  }
  return parts.join('|')
}

function renderTracks() {
  if (!map || !trackLayer) return
  trackLayer.clearLayers()
  if (!layerVisible.value.tracks) return
  const t = currentTime.value
  for (const e of events.value) {
    if (e.event_type !== 'move') continue
    if (e.time_start > t) continue // 还没发生
    const path = (e.payload.path as [number, number][] | undefined) || []
    if (path.length < 2) continue
    const latlngs = path.map(([x, y]) => [y, x] as [number, number])
    const inTransit = t < e.time_end
    const line = L.polyline(
      latlngs,
      inTransit
        ? {
            color: '#4f46e5',
            weight: 2.6,
            opacity: 0.9,
            dashArray: '9 7',
            lineCap: 'round',
            className: 'wm-track-flow',
            interactive: !inEditMode.value,
          }
        : {
            color: '#64748b',
            weight: 2.2,
            opacity: 0.5,
            dashArray: '1 6',
            lineCap: 'round',
            className: 'wm-track-ink',
            interactive: !inEditMode.value,
          },
    )
    trackLayer.addLayer(line)
  }
  lastTrackSig = trackSignature()
}

/** 帧频门控（游标拖动/播放）：签名不变=可见轨迹与在途样式都没变，跳过重建 */
function syncTracksOnFrame() {
  if (!map || !trackLayer || !layerVisible.value.tracks) return
  const sig = trackSignature()
  if (sig === lastTrackSig) return
  renderTracks()
}

// ===== 实体层（单一画布）：所有实体统一上地图 =====
// 位置解析优先级：事件推演位置（人物 state）/ 疆域质心（势力）→ 画布锚位（作者摆位）。
// 拖拽语义分流：有故事的角色受历史约束（拖=录 move 事件，可撤销）；
// 没故事的（无事件角色/资产/无疆域势力）自由摆放（拖=移画布锚位）。
//
// P0 性能治理（2026-09-14 世界页审计）：marker 实例跨帧复用——renderEntities 仍是
// 全量重建入口（数据增删改/缩放/图层开关/高亮走它）；新增 syncEntitiesOnFrame 供
// 游标拖动的帧频路径：只 setLatLng 挪位、moving/生死翻转才换图标或增删单实例，
// 不再每帧销毁重建 DOM 节点（move 沿路径插值的顺滑移动 100% 保持——每帧照常挪位）。

const entityMarkers = new Map<string, L.Marker>()
/** 帧差分快照：位置变了挪 marker；moving 翻转换图标；derived 翻转（故事性变化，
 *  拖拽语义随变）换单实例重建——语义类别不宜动态改绑，重建单枚成本可忽略 */
const entityMeta = new Map<string, { x: number; y: number; moving: boolean; derived: boolean }>()
const highlightEntityId = ref<string | null>(null)

interface EntityDisplay {
  x: number
  y: number
  derived: boolean // true=事态推演位置；false=画布锚位
}

type CharState = (typeof worldState.value)['character_states'][number]
type TerritoryState = (typeof worldState.value)['territory_states'][number]

/** 帧路径预建索引：renderRelations/sync 系列共用，免逐实体 O(states) 线性扫 */
function charStateMap(): Map<string, CharState> {
  return new Map(worldState.value.character_states.map((c) => [c.entity_id, c]))
}
function territoryStateMap(): Map<string, TerritoryState> {
  return new Map(worldState.value.territory_states.map((t) => [t.faction_id, t]))
}

function entityDisplayPosition(
  entId: string,
  csMap: Map<string, CharState> = charStateMap(),
  tsMap: Map<string, TerritoryState> = territoryStateMap(),
): EntityDisplay | null {
  const cs = csMap.get(entId)
  if (cs && !cs.alive) return null // 死者不显示（史书只记生前轨迹；侧栏/抽屉仍可达）
  if (cs?.position) return { x: cs.position[0], y: cs.position[1], derived: true }
  const ts = tsMap.get(entId)
  if (ts?.polygon?.length) {
    const c = centroid(ts.polygon as [number, number][])
    if (c) return { x: c[0], y: c[1], derived: true }
  }
  const ent = entities.value.find((e) => e.id === entId)
  if (ent?.canvas_x != null && ent?.canvas_y != null) {
    return { x: ent.canvas_x, y: ent.canvas_y, derived: false }
  }
  return null
}

// 实体点配色（2026-11-23 视觉复核改）：冷青蓝只给人物，纯蓝给势力，中性石板色给资产——
// 暖金整族留给事件。原人物色 var(--warn) 与事件同族，主角和落在同处的事件叠成一个橙团，主角反而看不见。
// ⚠ 色相必须落在蓝区（≥185°）：全产品是靛蓝配色，绿系字面量会被 themeCleanup 契约判红。
const NODE_COLOR: Record<string, string> = {
  character: '#0891b2',
  faction: '#2563eb',
  asset: '#64748b',
}

/** 高亮的「关联圈」：与高亮实体有关系的伙伴不暗（null=无高亮，全员正常亮） */
function entityRelatedSet(): Set<string> | null {
  const hl = highlightEntityId.value
  if (!hl) return null
  const related = new Set<string>()
  for (const r of relations.value) {
    if (r.source_entity_id === hl) related.add(r.target_entity_id)
    if (r.target_entity_id === hl) related.add(r.source_entity_id)
  }
  return related
}

function entitySubtitle(
  ent: { id: string; entity_type: string },
  csMap: Map<string, CharState>,
): string {
  const state = csMap.get(ent.id)
  if (state?.label?.includes('在途')) return '在途'
  if (state?.position) return '当前在场'
  return ent.entity_type === 'character' ? '角色' : ent.entity_type === 'faction' ? '势力' : '资产'
}

function buildEntityIcon(
  ent: { id: string; name: string; entity_type: string; importance?: number },
  moving: boolean,
  related: Set<string> | null,
  csMap: Map<string, CharState> = charStateMap(),
): L.DivIcon {
  const hl = highlightEntityId.value
  const t = ent.entity_type
  const color = NODE_COLOR[t] || NODE_COLOR.character
  const star = (ent.importance ?? 1) >= 7
  const dimmed = !!hl && ent.id !== hl && !related?.has(ent.id)
  const withLabel = showLabels()
  return L.divIcon({
    className: 'wm-char-icon',
    html: `<div class="wm-node wm-node--${t}${moving ? ' wm-char--moving' : ''}${
      star ? ' wm-char--star' : ''
    }${dimmed ? ' wm-node--dim' : ''}" style="--c:${color}"><span class="wm-node-head"></span>${
      withLabel
        ? `<span class="wm-char-name"><strong>${esc(ent.name)}</strong><small>${esc(entitySubtitle(ent, csMap))}</small></span>`
        : ''
    }</div>`,
    iconSize: [0, 0],
  })
}

function createEntityMarker(
  ent: (typeof entities.value)[number],
  pos: EntityDisplay,
  related: Set<string> | null,
  csMap: Map<string, CharState>,
): L.Marker {
  const moving = !!csMap.get(ent.id)?.label?.includes('在途')
  const icon = buildEntityIcon(ent, moving, related, csMap)
  const [x, y] = [pos.x, pos.y]
  const t = ent.entity_type
  // 有疆域的势力节点不可拖（疆域几何是事实）；其余可拖
  const draggable = !inEditMode.value && !(pos.derived && t === 'faction')
  const m = L.marker([y, x], { icon, zIndexOffset: 500, draggable, interactive: !inEditMode.value })
  entityMarkers.set(ent.id, m)
  entityMeta.set(ent.id, { x, y, moving, derived: pos.derived })

  m.on('click', () => {
    if (inEditMode.value) return
    highlightEntityId.value = ent.id
    emit('entity-click', ent.id)
  })

  // ⇧+按下 = 建关系手势起点（临时禁用拖拽，松手恢复）
  m.on('mousedown', (e) => {
    const oe = e.originalEvent as MouseEvent & { shiftKey?: boolean }
    if (!oe.shiftKey || inEditMode.value) return
    L.DomEvent.stopPropagation(e as unknown as Event)
    e.target.dragging?.disable()
    startLink(ent.id, e)
  })

  if (pos.derived && t === 'character') {
    // 有故事的角色：拖拽松手 = 在游标时刻录 move 事件（直接创建，可撤销）
    let from: L.LatLng | null = null
    m.on('dragstart', (e) => {
      from = (e.target as L.Marker).getLatLng()
    })
    m.on('dragend', async (e) => {
      const to = (e.target as L.Marker).getLatLng()
      if (!from || (Math.abs(to.lng - from.lng) < 2 && Math.abs(to.lat - from.lat) < 2)) return
      await createEvent(props.bookId, {
        event_type: 'move',
        time_start: currentTime.value,
        time_end: currentTime.value,
        payload: {
          character_ids: [ent.id],
          path: [
            [from.lng, from.lat],
            [to.lng, to.lat],
          ],
        },
      })
      showToast(`已记录「${ent.name}」的移动（游标时刻）· Ctrl+Z 撤销`, 'success')
      from = null
    })
  } else if (draggable) {
    // 没故事的实体：拖拽 = 移画布锚位（轻量落库）
    m.on('dragend', async (e) => {
      const to = (e.target as L.Marker).getLatLng()
      await updateEntityArchive(props.bookId, ent.id, { canvas_x: to.lng, canvas_y: to.lat })
    })
  }
  return m
}

function removeEntityMarker(entId: string, animate = false) {
  const m = entityMarkers.get(entId)
  const key = `entity:${entId}`
  if (m && animate && entityLayer) {
    removeFrameMarker(key, entityLayer, m, () => {
      if (entityMarkers.get(entId) !== m) return
      entityMarkers.delete(entId)
      entityMeta.delete(entId)
    })
    return
  }
  cancelFrameExit(key, m)
  if (m) entityLayer?.removeLayer(m)
  if (entityMarkers.get(entId) === m) {
    entityMarkers.delete(entId)
    entityMeta.delete(entId)
  }
}

function renderEntities() {
  if (!map || !entityLayer) return
  for (const id of entityMarkers.keys()) frameExits.cancel(`entity:${id}`)
  entityLayer.clearLayers()
  entityMarkers.clear()
  entityMeta.clear()
  if (!layerVisible.value.characters) return
  const related = entityRelatedSet()
  const csMap = charStateMap()
  const tsMap = territoryStateMap()
  for (const ent of entities.value) {
    const pos = entityDisplayPosition(ent.id, csMap, tsMap)
    if (!pos) continue
    entityLayer.addLayer(createEntityMarker(ent, pos, related, csMap))
  }
  scheduleLabelDeclutter()
}

/** 帧频差分（游标拖动/播放）：挪位为主，增删/换图标为辅——严禁 clearLayers */
function syncEntitiesOnFrame() {
  if (!map || !entityLayer || !layerVisible.value.characters) return
  const related = entityRelatedSet()
  const csMap = charStateMap()
  const tsMap = territoryStateMap()
  const seen = new Set<string>()
  for (const ent of entities.value) {
    const pos = entityDisplayPosition(ent.id, csMap, tsMap)
    if (!pos) continue // 死亡/无位：下方统一按未见清理
    seen.add(ent.id)
    const meta = entityMeta.get(ent.id)
    const m = entityMarkers.get(ent.id)
    if (!m || !meta) {
      addFrameMarker(`entity:${ent.id}`, entityLayer, createEntityMarker(ent, pos, related, csMap))
      continue
    }
    cancelFrameExit(`entity:${ent.id}`, m)
    // 拖拽语义类别翻转（无故事↔有故事）→ 立即单实例重建换绑 handler，不走延迟删除
    if (meta.derived !== pos.derived) {
      removeEntityMarker(ent.id)
      addFrameMarker(`entity:${ent.id}`, entityLayer, createEntityMarker(ent, pos, related, csMap))
      continue
    }
    const moving = !!csMap.get(ent.id)?.label?.includes('在途')
    if (meta.moving !== moving) {
      m.setIcon(buildEntityIcon(ent, moving, related, csMap))
      meta.moving = moving
    }
    if (meta.x !== pos.x || meta.y !== pos.y) {
      m.setLatLng([pos.y, pos.x])
      meta.x = pos.x
      meta.y = pos.y
    }
  }
  // 消失的：死亡翻转/删除/失去位置
  for (const entId of [...entityMarkers.keys()]) {
    if (!seen.has(entId)) removeEntityMarker(entId, true)
  }
  scheduleLabelDeclutter()
}

// ===== 关系层：活跃边画在两端实体当前位置之间，随游标演变 =====
// P0 性能治理（2026-09-14）：polyline 实例跨帧复用——帧频路径 syncRelationsOnFrame
// 只 setLatLngs 随端点伸缩（端点=实体 marker 同款差分挪位），激活/失活增删单线；
// 生长动画语义原样保留（born 仅对帧路径中新激活的边为真）。

let prevActiveRelIds = new Set<string>()
const relationLines = new Map<string, L.Polyline>()

function buildRelationLine(
  r: WorldRelation,
  a: EntityDisplay,
  b: EntityDisplay,
  born: boolean,
): L.Polyline {
  const meta = relationTypeMeta(r.relation_type)
  const hl = highlightEntityId.value
  // 三点轻弧（中点垂直偏移，随端点移动伸缩）
  const { x: cx, y: cy } = arcControlPoint(a, b)
  const dimmed = !!hl && r.source_entity_id !== hl && r.target_entity_id !== hl
  const line = L.polyline(
    [
      [a.y, a.x],
      [cy, cx],
      [b.y, b.x],
    ] as [number, number][],
    {
      color: meta.color,
      weight: 2,
      opacity: dimmed ? 0.1 : 0.72,
      dashArray: r.static ? undefined : '6 5',
      className: born ? 'wm-rel wm-rel-born' : 'wm-rel',
      interactive: !inEditMode.value,
    },
  )
  const label = r.label || meta.label
  line.bindTooltip(`${esc(label)}${r.static ? '' : ' · 事件锚定'}`, { direction: 'top', sticky: true })
  line.on('click', (e) => {
    if (inEditMode.value) return
    L.DomEvent.stopPropagation(e as unknown as Event)
    openRelationForm(r, e.originalEvent as MouseEvent)
  })
  return line
}

function renderRelations() {
  if (!map || !relationLayer) return
  relationLayer.clearLayers()
  relationLines.clear()
  if (!layerVisible.value.relations) {
    prevActiveRelIds = new Set()
    return
  }
  const activeIds = new Set<string>()
  for (const rs of worldState.value.relation_states) if (rs.active) activeIds.add(rs.relation_id)
  for (const r of relations.value) {
    if (!activeIds.has(r.id)) continue
    const a = entityDisplayPosition(r.source_entity_id)
    const b = entityDisplayPosition(r.target_entity_id)
    if (!a || !b) continue
    const born = prevActiveRelIds.size > 0 && !prevActiveRelIds.has(r.id) // 激活瞬间生长
    const line = buildRelationLine(r, a, b, born)
    relationLines.set(r.id, line)
    relationLayer.addLayer(line)
  }
  prevActiveRelIds = activeIds
}

/** 帧频差分（游标拖动/播放）：随实体端点 setLatLngs 伸缩，激活增/失活删——严禁 clearLayers */
function syncRelationsOnFrame() {
  if (!map || !relationLayer) return
  if (!layerVisible.value.relations) {
    if (relationLines.size) {
      relationLayer.clearLayers()
      relationLines.clear()
      prevActiveRelIds = new Set()
    }
    return
  }
  const activeIds = new Set<string>()
  for (const rs of worldState.value.relation_states) if (rs.active) activeIds.add(rs.relation_id)
  for (const [rid, line] of [...relationLines]) {
    if (!activeIds.has(rid)) {
      relationLayer.removeLayer(line)
      relationLines.delete(rid)
    }
  }
  const csMap = charStateMap()
  const tsMap = territoryStateMap()
  for (const r of relations.value) {
    if (!activeIds.has(r.id)) continue
    const a = entityDisplayPosition(r.source_entity_id, csMap, tsMap)
    const b = entityDisplayPosition(r.target_entity_id, csMap, tsMap)
    if (!a || !b) {
      const line = relationLines.get(r.id)
      if (line) {
        relationLayer.removeLayer(line)
        relationLines.delete(r.id)
      }
      continue
    }
    let line = relationLines.get(r.id)
    if (!line) {
      const born = prevActiveRelIds.size > 0 && !prevActiveRelIds.has(r.id) // 激活瞬间生长
      line = buildRelationLine(r, a, b, born)
      relationLines.set(r.id, line)
      relationLayer.addLayer(line)
    } else {
      const { x: cx, y: cy } = arcControlPoint(a, b)
      line.setLatLngs([
        [a.y, a.x],
        [cy, cx],
        [b.y, b.x],
      ] as [number, number][])
    }
  }
  prevActiveRelIds = activeIds
}

// ===== ⇧+拖线建关系（脑图手势平移到地图）=====

interface DraftRelationForm {
  x: number
  y: number
  sourceId: string
  targetId: string
  existing: WorldRelation | null
}
const draftForm = ref<DraftRelationForm | null>(null)
const linkRubber = ref<{ x1: number; y1: number; x2: number; y2: number } | null>(null)
let linking: { sourceId: string; marker: L.Marker } | null = null

function startLink(sourceId: string, e: { target: L.Marker }) {
  linking = { sourceId, marker: e.target }
  const p = map?.latLngToContainerPoint(e.target.getLatLng())
  if (p) linkRubber.value = { x1: p.x, y1: p.y, x2: p.x, y2: p.y }
}

function onLinkPointerMove(e: PointerEvent) {
  if (!linking || !linkRubber.value || !containerRef.value) return
  const r = containerRef.value.getBoundingClientRect()
  linkRubber.value.x2 = e.clientX - r.left
  linkRubber.value.y2 = e.clientY - r.top
}

function onLinkPointerUp(e: PointerEvent) {
  if (!linking) return
  const { sourceId, marker } = linking
  linking = null
  linkRubber.value = null
  marker.dragging?.enable()
  if (!map || !containerRef.value) return
  // 命中最近的其他实体节点（容器坐标 26px 内）
  const r = containerRef.value.getBoundingClientRect()
  const px = e.clientX - r.left
  const py = e.clientY - r.top
  const candidates: Array<[string, { x: number; y: number }]> = []
  for (const [id, mk] of entityMarkers) {
    if (id === sourceId) continue
    candidates.push([id, map.latLngToContainerPoint(mk.getLatLng())])
  }
  const bestId = pickNearest(px, py, candidates, 26)
  if (bestId) {
    const a = entityDisplayPosition(sourceId)
    const b = entityDisplayPosition(bestId)
    const ax = a ? (map.latLngToContainerPoint([a.y, a.x]).x) : px
    const ay = a ? (map.latLngToContainerPoint([a.y, a.x]).y) : py
    const bx = b ? (map.latLngToContainerPoint([b.y, b.x]).x) : px
    const by = b ? (map.latLngToContainerPoint([b.y, b.x]).y) : py
    openRelationFormAt((ax + bx) / 2, (ay + by) / 2, sourceId, bestId, null)
  }
}

function clampFormPos(x: number, y: number): { x: number; y: number } {
  const w = containerRef.value?.clientWidth || 800
  const h = containerRef.value?.clientHeight || 600
  return {
    x: Math.min(Math.max(x - 150, 8), Math.max(8, w - 308)),
    y: Math.min(Math.max(y + 10, 8), Math.max(8, h - 300)),
  }
}

function openRelationForm(r: WorldRelation, oe: MouseEvent) {
  if (!containerRef.value) return
  const rect = containerRef.value.getBoundingClientRect()
  openRelationFormAt(
    oe.clientX - rect.left,
    oe.clientY - rect.top,
    r.source_entity_id,
    r.target_entity_id,
    r,
  )
}

function openRelationFormAt(
  x: number,
  y: number,
  sourceId: string,
  targetId: string,
  existing: WorldRelation | null,
) {
  const p = clampFormPos(x, y)
  draftForm.value = { x: p.x, y: p.y, sourceId, targetId, existing }
}

// ===== 右键空白：在此建实体（地图成为唯一编辑画布）=====

const ctxMenu = ref<{ x: number; y: number; ix: number; iy: number } | null>(null)
const createForm = ref<{ x: number; y: number; ix: number; iy: number; name: string; type: 'character' | 'faction' | 'asset' } | null>(null)

function onMapContextMenu(e: L.LeafletMouseEvent) {
  if (inEditMode.value || props.pickingMode || props.drawMode) return
  L.DomEvent.preventDefault(e as unknown as Event)
  ctxMenu.value = { x: e.containerPoint.x, y: e.containerPoint.y, ix: e.latlng.lng, iy: e.latlng.lat }
  createForm.value = null
}

function ctxCreateEntity() {
  const c = ctxMenu.value
  if (!c) return
  ctxMenu.value = null
  createForm.value = { x: c.x, y: c.y, ix: c.ix, iy: c.iy, name: '', type: 'character' }
}

async function submitCreateEntity() {
  const f = createForm.value
  if (!f || !f.name.trim()) return
  await createEntity(props.bookId, {
    entity_type: f.type,
    name: f.name.trim(),
    canvas_x: f.ix,
    canvas_y: f.iy,
  })
  const t = f.type === 'character' ? '角色' : f.type === 'faction' ? '势力' : '资产'
  showToast(`${t}「${f.name.trim()}」已建立`, 'success')
  createForm.value = null
}

function renderTerritory() {
  if (!map || !territoryLayer) return
  // 时刻大跳（点章节锚/事件点）→ 疆域平滑形变；连续小步（播放/拖游标）→ 即时贴合
  const jump = Math.abs(currentTime.value - lastStateTime) > 45
  lastStateTime = currentTime.value
  if (!layerVisible.value.territory) {
    territoryLayer.clearLayers()
    territoryPolys.clear()
    return
  }
  const desired = new Map(
    worldState.value.territory_states.map((ts) => [ts.faction_id, (ts.polygon || []) as [number, number][]]),
  )
  // 消失的疆域移除
  for (const [fid, entry] of [...territoryPolys]) {
    if (!desired.has(fid)) {
      territoryLayer.removeLayer(entry.poly)
      territoryPolys.delete(fid)
    }
  }
  for (const [fid, polygon] of desired) {
    if (!polygon || polygon.length < 3) continue
    const existing = territoryPolys.get(fid)
    if (!existing) {
      const poly = L.polygon(
        polygon.map(([x, y]) => [y, x] as [number, number]),
        TERRITORY_STYLE(),
      )
      const ent = entitiesById.value[fid]
      poly.bindPopup(`<b>${esc(ent?.name || fid)}</b><br/><span class="wm-pop-sub">疆域</span>`)
      territoryLayer.addLayer(poly)
      territoryPolys.set(fid, { poly, pts: polygon })
    } else if (jump) {
      morphPolygon(existing, polygon)
    } else {
      existing.pts = polygon
      existing.poly.setLatLngs(polygon.map(([x, y]) => [y, x] as [number, number]))
    }
  }
}

/** 疆域样式：墨迹晕染（古卷水彩——SVG 位移滤镜给边界毛边，见模板 wm-ink defs） */
function TERRITORY_STYLE(): L.PolylineOptions {
  return {
    color: '#6d5a86',
    weight: 2,
    opacity: 0.8,
    dashArray: '10 7',
    lineJoin: 'round' as const,
    fillColor: '#8b6f9e',
    fillOpacity: 0.13,
    interactive: !inEditMode.value,
    className: 'wm-territory',
  }
}

// ===== 疆域 morph（顶点数不同时按弧长重采样到相同 N 再插值）=====

interface TerritoryEntry {
  poly: L.Polygon
  pts: [number, number][]
  raf?: number
}
const territoryPolys = new Map<string, TerritoryEntry>()
let lastStateTime = 0

function morphPolygon(entry: TerritoryEntry, targetPts: [number, number][]) {
  if (shouldReduceMotion()) {
    if (entry.raf) cancelAnimationFrame(entry.raf)
    entry.raf = undefined
    entry.pts = targetPts
    entry.poly.setLatLngs(targetPts.map(([x, y]) => [y, x] as [number, number]))
    return
  }
  const n = Math.max(16, Math.max(entry.pts.length, targetPts.length))
  const from = resampleRing(entry.pts, n)
  const to = resampleRing(targetPts, n)
  if (from.length !== n || to.length !== n) {
    entry.pts = targetPts
    entry.poly.setLatLngs(targetPts.map(([x, y]) => [y, x] as [number, number]))
    return
  }
  if (entry.raf) cancelAnimationFrame(entry.raf)
  const t0 = performance.now()
  const dur = 380
  const step = (now: number) => {
    const p = Math.min(1, (now - t0) / dur)
    const e = 1 - Math.pow(1 - p, 3) // easeOutCubic
    const cur = from.map(
      (f, i) =>
        [f[0] + (to[i][0] - f[0]) * e, f[1] + (to[i][1] - f[1]) * e] as [number, number],
    )
    entry.poly.setLatLngs(cur.map(([x, y]) => [y, x] as [number, number]))
    if (p < 1) entry.raf = requestAnimationFrame(step)
    else {
      entry.raf = undefined
      entry.pts = targetPts
    }
  }
  entry.raf = requestAnimationFrame(step)
}

// ===== 事件涟漪：游标前扫过的事件在其地点绽放类型色涟漪（静止时无动画）=====

let ripplePrevT: number | null = null

function spawnRipples(t: number) {
  if (!map || !rippleLayer) return
  if (shouldReduceMotion()) {
    rippleLayer.clearLayers()
    ripplePrevT = t
    return
  }
  if (ripplePrevT == null || t < ripplePrevT) {
    ripplePrevT = t // 回拖不重放涟漪
    return
  }
  const crossed = events.value.filter((e) => e.time_start > ripplePrevT! && e.time_start <= t)
  ripplePrevT = t
  for (const e of crossed) {
    const pt = eventPoint(e, locationsById.value)
    if (!pt) continue
    const color = EVENT_TYPE_COLOR[e.event_type] || 'var(--muted)'
    const big =
      e.event_type === 'battle' || e.event_type === 'territory_change' || e.event_type === 'war_declare'
    const icon = L.divIcon({
      className: 'wm-ripple-icon',
      html: `<span class="wm-ripple${big ? ' wm-ripple--big' : ''}" style="--c:${color}"></span>`,
      iconSize: [0, 0],
    })
    const m = L.marker([pt[1], pt[0]], { icon, interactive: false, zIndexOffset: 900 })
    rippleLayer.addLayer(m)
    setTimeout(() => rippleLayer?.removeLayer(m), 1500)
  }
}

/**
 * 事件标记层（本页核心红利）：time_start ≤ 当前时刻、可定位的历史事件
 * 以类型色小菱形标注在地图上——拖时间轴，历史逐帧浮现。
 * P0 性能治理（2026-09-14）：marker 实例按事件 id 复用——帧频路径
 * syncEventMarkersOnFrame 按「可见集」增删差分（前扫浮现/回拖消失），
 * 不再每帧销毁重建全部 divIcon+popup。
 */
const eventMarkers = new Map<string, L.Marker>()

function createEventMarker(e: WorldEvent): L.Marker | null {
  const pt = eventPoint(e, locationsById.value)
  if (!pt) return null
  const color = EVENT_TYPE_COLOR[e.event_type] || 'var(--muted)'
  const label = eventDisplayName(e)
  const icon = L.divIcon({
    className: 'wm-evt-icon',
    html: `<span class="wm-evt" style="--c:${color}" title="${esc(label)}"></span>`,
    iconSize: [0, 0],
  })
  const m = L.marker([pt[1], pt[0]], { icon, zIndexOffset: 200, interactive: !inEditMode.value })
  m.on('click', () => {
    if (!inEditMode.value) emit('event-click', e.id)
  })
  const note = stripPointFromNote(e.note)
  m.bindPopup(
    `<b>${esc(label)}</b> <span class="wm-pop-sub">${esc(formatTime(e.time_start))}</span>${
      note ? `<br/>${esc(note)}` : ''
    }`,
  )
  return m
}

function renderEventMarkers() {
  if (!map || !eventLayer) return
  for (const id of eventMarkers.keys()) frameExits.cancel(`event:${id}`)
  eventLayer.clearLayers()
  eventMarkers.clear()
  if (!layerVisible.value.events) return
  const t = currentTime.value
  for (const e of events.value) {
    if (e.time_start > t) continue
    const m = createEventMarker(e)
    if (!m) continue
    eventMarkers.set(e.id, m)
    eventLayer.addLayer(m)
  }
}

/** 帧频差分（游标拖动/播放）：按可见集增删单枚——严禁 clearLayers */
function syncEventMarkersOnFrame() {
  if (!map || !eventLayer || !layerVisible.value.events) return
  const t = currentTime.value
  const visible = new Set<string>()
  for (const e of events.value) {
    if (e.time_start > t) continue
    visible.add(e.id)
    const existing = eventMarkers.get(e.id)
    if (existing) {
      cancelFrameExit(`event:${e.id}`, existing)
      continue
    }
    const m = createEventMarker(e)
    if (!m) continue
    eventMarkers.set(e.id, m)
    addFrameMarker(`event:${e.id}`, eventLayer, m)
  }
  for (const [id, m] of [...eventMarkers]) {
    if (!visible.has(id)) {
      removeFrameMarker(`event:${id}`, eventLayer, m, () => {
        if (eventMarkers.get(id) === m) eventMarkers.delete(id)
      })
    }
  }
}

// ===== ChangeSet 空间预演：正式世界上方的一层“未入账虚影” =====
// 几何解释的唯一来源是 engine/changeSet 的 changeSetMapProjection（由 WorldView 传入）。
// 这里只把投影摆进 Leaflet：不自行推导路径、落点或状态，也不触碰 currentTime、事件数组或 timeline_view。
function previewMarker(position: Point, html: string, zIndex: number) {
  const icon = L.divIcon({ className: 'wm-preview-icon', html, iconSize: [0, 0] })
  previewLayer!.addLayer(L.marker([position[1], position[0]], { icon, interactive: false, zIndexOffset: zIndex }))
}

function samePosition(a: Point, b: Point): boolean {
  return Math.abs(a[0] - b[0]) < 1e-6 && Math.abs(a[1] - b[1]) < 1e-6
}

/** 虚影标签里的名字（「林尘 · 移动」→「林尘」），供路径终点标记复用 */
function previewActorName(label: string): string {
  return label.split(' · ')[0] || '相关人物'
}

function renderChangeSetPreview() {
  if (!map || !previewLayer) return
  previewLayer.clearLayers()
  previewBoundsPoints = []
  const projection = props.previewProjection
  if (!projection || props.previewCompare === 'before') return

  for (const loc of projection.ghostLocations) {
    previewBoundsPoints.push(loc.position)
    previewMarker(loc.position, `<span class="wm-preview-pin"><i></i><b>${esc(loc.label)}</b><small>未入账</small></span>`, 1100)
  }
  for (const ent of projection.ghostEntities) {
    previewBoundsPoints.push(ent.position)
    previewMarker(ent.position, `<span class="wm-preview-entity"><i></i><b>${esc(ent.label)}</b><small>未入账</small></span>`, 1120)
  }
  for (const path of projection.paths) {
    if (path.points.length < 2) continue
    previewBoundsPoints.push(...path.points)
    previewLayer.addLayer(L.polyline(path.points.map(([x, y]) => [y, x] as [number, number]), {
      color: '#2563eb', weight: 3, opacity: 0.88, dashArray: '10 7', lineCap: 'round',
      className: shouldReduceMotion() ? 'wm-preview-path' : 'wm-preview-path wm-preview-path--flow',
      interactive: false,
    }))
    const [sx, sy] = path.points[0]
    previewLayer.addLayer(L.circleMarker([sy, sx], {
      radius: 6, color: '#2563eb', weight: 2, fillColor: '#ffffff', fillOpacity: 0.85, interactive: false,
    }))
    // 终点：作者最关心的「他将到哪里」。人物名取自同一条移动事件的虚影，不另从草稿推导。
    const destination = path.points[path.points.length - 1]
    const actors = projection.ghostEntities
      .filter((ent) => ent.eventId === path.eventId)
      .map((ent) => previewActorName(ent.label))
      .join('、')
    previewMarker(
      destination,
      `<span class="wm-preview-destination"><i></i><b>${esc(actors || path.label)}</b><small>将到达这里 · 未入账</small></span>`,
      1200,
    )
  }
  for (const territory of projection.territories) {
    if (territory.polygon.length < 3) continue
    previewBoundsPoints.push(...territory.polygon)
    previewLayer.addLayer(L.polygon(territory.polygon.map(([x, y]) => [y, x] as [number, number]), {
      color: '#6d5a86', weight: 3, opacity: 0.9, dashArray: '8 5', fillColor: '#8b6f9e', fillOpacity: 0.2,
      className: 'wm-preview-territory', interactive: false,
    }))
  }
  // 事件点由引擎按 eventPoint 协议解析（移动=起点、疆域=质心、其余=落点/地点坐标）。
  // 与人物/地点虚影同坐标的事件点不再重复画标签——两张虚线卡叠在一起只会互相遮字。
  const ghostPositions = [...projection.ghostEntities, ...projection.ghostLocations].map((item) => item.position)
  for (const point of projection.eventPoints) {
    if (ghostPositions.some((position) => samePosition(position, point.position))) continue
    previewBoundsPoints.push(point.position)
    const color = EVENT_TYPE_COLOR[point.eventType] || '#2563eb'
    previewMarker(
      point.position,
      `<span class="wm-preview-event" style="--c:${color}"><i></i><b>${esc(point.label)}</b><small>未入账</small></span>`,
      1150,
    )
  }
}

/** 有任何可落图或已登记的预演内容即视为预演在场（含引擎明确报出的不可落图项）。 */
const hasChangePreview = computed(() => {
  const projection = props.previewProjection
  if (!projection) return false
  return (
    projection.paths.length > 0 ||
    projection.ghostEntities.length > 0 ||
    projection.ghostLocations.length > 0 ||
    projection.eventPoints.length > 0 ||
    projection.territories.length > 0
  )
})

function focusChangeSetPreview() {
  if (!map || !previewBoundsPoints.length) return
  const bounds = L.latLngBounds(previewBoundsPoints.map(([x, y]) => [y, x] as [number, number]))
  // 预演托盘压在画布下方居中：取景时把托盘的实际高度让出来；上方留白越过命令栏与「此刻」片，
  // 终点标签（朝上展开）才不会被顶部仪器片盖住。起点与终点都落在托盘之上。
  const panelHeight = containerRef.value?.closest('.world-canvas')?.querySelector('.wcp')?.clientHeight ?? 0
  map.fitBounds(bounds, {
    paddingTopLeft: [80, 200], paddingBottomRight: [80, Math.max(180, panelHeight + 40)], maxZoom: 2.2,
    animate: !shouldReduceMotion(),
  })
}

/**
 * 绘制草稿层（最顶层）：顶点圆点 + 虚线预览 + territory ≥3 点时半透明填充。
 * 手画即所得——预览色与最终落图色一致（疆域紫 / 路径蓝）。
 */
function renderDraw() {
  if (!map || !drawLayer) return
  drawLayer.clearLayers()
  rubberLine = null
  const pts = draftPoints.value
  if (!props.drawMode || pts.length === 0) return
  const color = drawColor.value
  const latlngs = pts.map(({ p: [x, y] }) => [y, x] as [number, number])
  // 填充垫最底（territory 闭合预览）
  if (props.drawMode === 'territory' && pts.length >= 3) {
    drawLayer.addLayer(
      L.polygon(latlngs, { stroke: false, fillColor: color, fillOpacity: 0.13, interactive: false }),
    )
  }
  // 虚线预览
  if (pts.length >= 2) {
    drawLayer.addLayer(
      L.polyline(latlngs, { color, weight: 2, dashArray: '6 6', opacity: 0.9, interactive: false }),
    )
  }
  // 顶点圆点（首点略大，提示闭合起点）
  pts.forEach(({ p }, i) => {
    drawLayer!.addLayer(
      L.circleMarker([p[1], p[0]], {
        radius: i === 0 ? 5.5 : 4,
        color: '#fff',
        weight: 2,
        fillColor: color,
        fillOpacity: 1,
        interactive: false,
      }),
    )
  })
}

/** 闭合绘制：territory 需 ≥3 顶点，move-path ≥0；不达标静默忽略（继续画）。point 单击即完成，不经此路 */
function finishDraw() {
  if (!props.drawMode || props.drawMode === 'point') return
  const need = props.drawMode === 'territory' ? 3 : 0
  if (draftPoints.value.length < need) return
  const pts = draftPoints.value.map(({ p }) => [p[0], p[1]] as [number, number])
  clearDraft()
  emit('draw-complete', pts)
}

/** 删上一个顶点（Backspace） */
function undoVertex() {
  if (!props.drawMode || draftPoints.value.length === 0) return
  draftPoints.value.pop()
  renderDraw()
}

function clearDraft() {
  draftPoints.value = []
  renderDraw()
}

function zoomIn() {
  map?.zoomIn()
}
function zoomOut() {
  map?.zoomOut()
}

// ---- 透视镜头手势：Alt/Option + 拖动调整俯仰/旋转，普通拖动与右键语义不变 ----
let cameraGesture: {
  pointerId: number
  startX: number
  startY: number
  pitch: number
  bearing: number
  draggingEnabled: boolean
} | null = null

function onCameraPointerDown(e: PointerEvent) {
  if (!terrainReady.value || !showDepthAtlas.value || !e.altKey || e.button !== 0 || !e.isPrimary) return
  e.preventDefault()
  e.stopPropagation()
  map?.stop()
  const draggingEnabled = map?.dragging.enabled() ?? false
  if (draggingEnabled) map?.dragging.disable()
  cameraGesture = {
    pointerId: e.pointerId,
    startX: e.clientX,
    startY: e.clientY,
    pitch: terrainPitch.value,
    bearing: terrainBearing.value,
    draggingEnabled,
  }
  cameraOrbiting.value = true
  containerRef.value?.setPointerCapture?.(e.pointerId)
}

function onCameraPointerMove(e: PointerEvent) {
  const gesture = cameraGesture
  if (!gesture || e.pointerId !== gesture.pointerId) return
  e.preventDefault()
  e.stopPropagation()
  terrainBearing.value = normalizeTerrainBearing(gesture.bearing - (e.clientX - gesture.startX) * 0.25)
  terrainPitch.value = clampTerrainPitch(gesture.pitch + (gesture.startY - e.clientY) * 0.16)
  syncRealTerrain()
}

function endCameraOrbit(e?: PointerEvent) {
  const gesture = cameraGesture
  if (!gesture || (e && e.pointerId !== gesture.pointerId)) return
  e?.preventDefault()
  e?.stopPropagation()
  if (gesture.draggingEnabled) map?.dragging.enable()
  if (containerRef.value?.hasPointerCapture?.(gesture.pointerId)) {
    containerRef.value.releasePointerCapture(gesture.pointerId)
  }
  cameraGesture = null
  cameraOrbiting.value = false
}

function resetTerrainCamera() {
  terrainPitch.value = DEFAULT_TERRAIN_PITCH
  terrainBearing.value = 0
  syncRealTerrain({ animateMs: 220 })
}

function northTerrainCamera() {
  terrainBearing.value = 0
  syncRealTerrain({ animateMs: 220 })
}

onMounted(() => {
  if (!containerRef.value) return
  map = L.map(containerRef.value, {
    crs: L.CRS.Simple,
    // 世界左右循环（ATLAS_WRAP_OFFSETS），缩得太小会连成一条重复的细带。−1 级下一个世界至少占
    // 1568 宽舞台的三成（约 450px）；曾为 −2（世界只有 225px 宽，一屏并排十来个）。
    minZoom: -1,
    maxZoom: 3,
    zoomSnap: 0.25,
    zoomControl: false, // 自绘缩放按钮（右上工具条）
    attributionControl: false,
    doubleClickZoom: false, // 双击留给「绘制闭合」；缩放已有自绘 +/- 按钮
  })
  baseImageLayer = L.layerGroup().addTo(map) // 底图图片（最底）
  trackLayer = L.layerGroup().addTo(map)
  territoryLayer = L.layerGroup().addTo(map)
  rippleLayer = L.layerGroup().addTo(map)
  eventLayer = L.layerGroup().addTo(map)
  markerLayer = L.layerGroup().addTo(map)
  entityLayer = L.layerGroup().addTo(map)
  relationLayer = L.layerGroup().addTo(map)
  drawLayer = L.layerGroup().addTo(map)
  editHitLayer = L.layerGroup().addTo(map)
  editSelLayer = L.layerGroup().addTo(map) // 底图编辑框最顶
  previewLayer = L.layerGroup().addTo(map) // 未入账变更集虚影（不截获地图输入）
  map.fitBounds(BOUNDS)
  syncDepthCamera(true)
  void nextTick(() => mountRealTerrain())
  if (typeof MutationObserver !== 'undefined') {
    terrainThemeObserver = new MutationObserver(() => syncRealTerrain())
    terrainThemeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
  }
  // 用户一旦手动拖/缩，初始取景（空白舆图框世界平面）就不再插手
  map.on('dragstart zoomstart', () => {
    if (!framing) viewTouched = true
  })
  // 右键空白：在此建实体（单一画布入口）；地图点击关闭悬浮菜单/表单
  map.on('contextmenu', onMapContextMenu)
  // 页面壳高度变化（Mac Workbar / Source List 折叠 / Inspector 固定）会改变容器尺寸；
  // Leaflet 不会自动感知，必须 invalidateSize，否则地图中心与命中区漂移。
  if (typeof ResizeObserver !== 'undefined') {
    mapResizeObserver = new ResizeObserver(() => {
      if (mapResizeRaf !== null) return
      mapResizeRaf = requestAnimationFrame(() => {
        mapResizeRaf = null
        map?.invalidateSize({ pan: false })
      })
    })
    mapResizeObserver.observe(containerRef.value)
  }
  map.on('click', () => {
    ctxMenu.value = null
    if (!linking) createForm.value = null
  })
  // ⇧拖线建关系：window 级指针跟踪（松手命中最近实体节点）
  window.addEventListener('pointermove', onLinkPointerMove)
  window.addEventListener('pointerup', onLinkPointerUp)
  // 透视镜头只截获 Alt+左拖；capture 确保 Leaflet 不会先把它当成普通平移。
  window.addEventListener('pointermove', onCameraPointerMove, true)
  window.addEventListener('pointerup', endCameraOrbit, true)
  window.addEventListener('pointercancel', endCameraOrbit, true)
  map.on('click', (e: L.LeafletMouseEvent) => {
    // D4 比例尺标定：收两点（内部 [x,y]）→ 派发给 WorldView 选档落库
    if (calibrating.value) {
      calibPoints.value.push([e.latlng.lng, e.latlng.lat])
      renderCalibLine()
      if (calibPoints.value.length >= 2) {
        const pts = calibPoints.value.slice(0, 2)
        // §2.2 空白舆图预填：无底图层且未标定时，画线按地球隐含尺度（图宽=赤道一圈）
        // 折算步行日随事件带出——选档卡预填默认值，作者可改可推翻
        let suggestedDays: number | undefined
        if (blankAtlas.value && !(props.mapScale?.refs?.length)) {
          const len = Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
          const atlasWidth = BLANK_ATLAS_BOUNDS.getEast() - BLANK_ATLAS_BOUNDS.getWest()
          suggestedDays = blankAtlasSuggestedDays(len, atlasWidth)
        }
        window.dispatchEvent(new CustomEvent('velluma:map-calibrate-line', {
          detail: { points: pts, ...(suggestedDays ? { suggested_days: suggestedDays } : {}) },
        }))
        stopCalibrating()
      }
      return
    }
    if (props.drawMode) {
      // point 模式一击即完成（单击即所取，无顶点可攒，无需闭合动作）
      if (props.drawMode === 'point') {
        emit('draw-complete', [[e.latlng.lng, e.latlng.lat]])
        return
      }
      // 绘制优先：点击收集顶点（[lng,lat] → 内部 [x,y]，带时间戳供双击识别）
      draftPoints.value.push({ p: [e.latlng.lng, e.latlng.lat], t: Date.now() })
      renderDraw()
      return
    }
    if (mapEditMode.value === 'images') {
      selectedLayerId.value = null // 点空白取消选中（图上的点击已被 stopPropagation）
      return
    }
    if (props.pickingMode) {
      emit('pick', [e.latlng.lng, e.latlng.lat])
    }
  })
  map.on('dblclick', (e: L.LeafletMouseEvent) => {
    if (!props.drawMode) return
    // 双击闭合。双击会伴随 1~2 次 click（数量随事件源不定，真实浏览器为 2）——
    // 把「与双击同位置且 600ms 内」的尾部合成顶点剥掉再闭合；
    // 用户真实顶点时间更早或位置不同，不会被误删。
    const removed = countSyntheticTail(draftPoints.value, e.latlng.lng, e.latlng.lat, Date.now())
    for (let i = 0; i < removed; i++) draftPoints.value.pop()
    finishDraw()
  })
  map.on('mousemove', (e: L.LeafletMouseEvent) => {
    if (!props.drawMode || draftPoints.value.length === 0 || !drawLayer) return
    const last = draftPoints.value[draftPoints.value.length - 1]
    const ll: [number, number][] = [
      [last.p[1], last.p[0]],
      [e.latlng.lat, e.latlng.lng],
    ]
    if (!rubberLine) {
      rubberLine = L.polyline(ll, {
        color: drawColor.value,
        weight: 1.5,
        dashArray: '4 6',
        opacity: 0.55,
        interactive: false,
      })
      drawLayer.addLayer(rubberLine)
    } else {
      rubberLine.setLatLngs(ll)
    }
  })
  // 缩放结束：地形平面落回布局尺寸（清晰栅格）；按 zoom 阈值重渲带名字标签的层（缩小藏名字，放大显示）
  map.on('zoomend', () => {
    syncDepthCamera(true)
    renderMarkers()
    renderEntities()
  renderRelations()
    scheduleStrokeRedraw()
    updateScaleBar()
  })
  // 平移结束 / 尺寸变化：地形平面同样落回终态（flyTo 逐帧只做等比缩放，收尾必须重新布局）
  map.on('moveend resize', () => {
    syncDepthCamera(true)
    scheduleStrokeRedraw()
  })
  // CSS 缩放动画起步：地形平面与 Leaflet 面板同曲线过渡到终态矩形；
  // 同一事件里标记已被摆到终点位置，下一帧顺手做一次名签避让，动画期间名签也不叠
  map.on('zoomanim', (e: L.ZoomAnimEvent) => {
    onDepthZoomAnim(e)
    scheduleLabelDeclutter()
  })
  // 拖动帧 / flyTo 中间帧：地形平面只写位移或等比缩放（零重排）
  map.on('move zoom viewreset', () => {
    syncDepthCamera()
    scheduleStrokeRedraw()
  })
  // 地点 popup 的就地改名/删除/详情（popup DOM 随开随建，委托绑定无泄漏）
  map.on('popupopen', (e: L.PopupEvent) => {
    const root = e.popup.getElement()
    const box = root?.querySelector('.wm-pop-edit') as HTMLElement | null
    if (!box) return
    const locId = box.dataset.locId || ''
    const input = box.querySelector('[data-loc-name]') as HTMLInputElement | null
    const doSave = () => {
      const n = (input?.value || '').trim()
      if (n) {
        renameLocation(props.bookId, locId, n)
        showToast('地点已改名', 'success')
      }
      map?.closePopup()
    }
    box.querySelector('[data-act="save"]')?.addEventListener('click', doSave)
    input?.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        ev.stopPropagation()
        doSave()
      }
    })
    box.querySelector('[data-act="detail"]')?.addEventListener('click', () => {
      map?.closePopup()
      emit('location-detail', locId)
    })
    box.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
      const loc = locations.value.find((l) => l.id === locId)
      const innerCount = (locChildren.value.get(locId) || []).length
      map?.closePopup()
      const ok = await showConfirm({
        title: '删除地点',
        message: `确定删除地点「${loc?.name || ''}」吗？`,
        warning:
          (innerCount ? `含 ${innerCount} 个内部构造，将一并删除。` : '') +
          '关联事件的地点引用会被清空（可用 Ctrl+Z 撤销）。',
        confirmText: '删除',
      })
      if (ok) {
        await deleteLocation(props.bookId, locId)
        showToast('地点已删除', 'success')
      }
    })
  })
  renderBaseImages()
  renderEditImages()
  renderMarkers()
  renderTracks()
  renderEntities()
  renderRelations()
  renderTerritory()
  renderEventMarkers()
  renderChangeSetPreview()
})

watch(locations, renderMarkers, { deep: true })
// 面板 📍 回指脉冲：prop 变化重渲 marker 层挂/摘 wm-loc--hl（null→id→null 两次触发，
// WorldView 侧 nextTick 分离保证连点同目标也能重播）
watch(() => props.highlightLocationId, () => renderMarkers())
// ===== 渲染管线（P0 性能治理 2026-09-14：高频/低频分离）=====
// 低频：宏观数据真正增删改（事件/地点——地点变更经 locationsById 波及事件点/
// 实体回退位）→ 全量重建全部数据层。保留 deep：增删改可能就地变更数组元素，
// 低频路径的深比较开销可忽略（此前每帧版 deep 才是杀手）。
// （mapLayers/mapStrokes 有意不入此监听：底图/笔迹不进这五层、各有专属 watch，
//   blanket 监听会让笔迹逐笔触发全层重建。）
watch([events, locations], () => {
  spawnRipples(currentTime.value)
  renderTracks()
  renderEntities()
  renderRelations()
  renderTerritory()
  renderEventMarkers()
}, { deep: true })
// 高频：游标拖动/播放（上游 rAF 节流至每帧一次）→ 只做差分，严禁 clearLayers
// 全量重建——实体 marker 复用 setLatLng 挪位（move 沿路径插值移动效果不变）、
// 关系线 setLatLngs 随端点伸缩、事件 marker 按可见集增删、轨迹签名门控
// （仅跨事件边界才重建）、疆域层本就是形变差分（territoryPolys Map）。
watch(currentTime, () => {
  spawnRipples(currentTime.value)
  syncTracksOnFrame()
  syncEntitiesOnFrame()
  syncRelationsOnFrame()
  renderTerritory()
  syncEventMarkersOnFrame()
})
watch(layerVisible, () => {
  renderMarkers()
  renderTracks()
  renderEntities()
  renderRelations()
  renderTerritory()
  renderEventMarkers()
}, { deep: true })
// 进入/退出沉浸编辑（疆域绘制 / 底图编辑）：清草稿 + 重渲各层（数据层禁交互）
watch([entities, relations], () => {
  renderEntities()
  renderRelations()
}, { deep: true })
watch(highlightEntityId, () => {
  renderEntities()
  renderRelations()
})
watch(inEditMode, () => {
  clearDraft()
  renderMarkers()
  renderTracks()
  renderEntities()
  renderRelations()
  renderTerritory()
  renderEventMarkers()
})
// 底图数据变化：重渲图片层 + 编辑框（拖动落库后触发，位置已就位仅刷新引用）
watch(mapLayers, () => {
  renderBaseImages()
  renderEditImages()
}, { deep: true })
watch(mapEditMode, () => renderEditImages())
watch(selectedLayerId, () => renderSelection())
watch(mapStrokes, () => {
  scheduleStrokeRedraw()
  renderBlankAtlas() // 笔迹是底图的一种：第一笔落下即撤下空白舆图
}, { deep: true })
watch([depthMode, terrainReady], renderBlankAtlas)
watch(terrainContainerRef, (el) => {
  if (el) void nextTick(() => mountRealTerrain())
})
watch(showDepthAtlas, (visible) => {
  if (visible) void nextTick(() => mountRealTerrain())
  else disposeRealTerrain()
})
watch(
  [() => props.previewProjection, () => props.previewCompare],
  renderChangeSetPreview,
  { deep: true },
)
watch(draftStroke, scheduleStrokeRedraw, { deep: true })
// 进入/退出画笔：清草稿重绘
watch(drawingMap, () => {
  painting = false
  draftStroke.value = []
  scheduleStrokeRedraw()
})

/** 聚焦到内部坐标 (x, y)——外部（事件/地点列表点击）调用 */
let lastFocus: { x: number; y: number; t: number } | null = null
function focusAt(x: number, y: number, title?: string) {
  if (!map) return
  // 连点抑制：setView 动画在飞时中心尚未到位，连点同一目标会从半路重新起飞（地图上看起来就是"不停地移动"）；
  // 目标已在屏中心附近且缩放够时同样不再动相机，只换气泡。
  const now = Date.now()
  const sameAsLast = lastFocus != null && lastFocus.x === x && lastFocus.y === y && now - lastFocus.t < 1200
  const targetPoint = map.latLngToContainerPoint([y, x])
  const distancePx = targetPoint.distanceTo(map.getSize().divideBy(2))
  const nearCenter = map.getZoom() >= 1 && distancePx < 40
  if (!sameAsLast && !nearCenter) {
    const durationMs = focusDurationMs(distancePx, shouldReduceMotion())
    const zoom = Math.max(map.getZoom(), 1.25)
    if (durationMs === 0) map.setView([y, x], zoom, { animate: false })
    else map.flyTo([y, x], zoom, { animate: true, duration: durationMs / 1000, easeLinearity: 0.25 })
  }
  lastFocus = { x, y, t: now }
  if (title) {
    // autoPan 关闭：相机已对准目标，气泡偏移若再触发自动平移会与下一次点击的 setView 互相拉锯
    L.popup({ closeButton: true, autoPan: false })
      .setLatLng([y, x])
      .setContent(`<b>${esc(title)}</b>`)
      .openOn(map)
  }
}
/**
 * 回到全图：视野收拢到全部内容（底图 + 地点 + 实体），空图回初始全幅。
 * 罗盘饰件的实功能——平移迷路后一键回家（maxZoom 防单点冲到最大倍率）。
 */
function fitAll() {
  if (!map) return
  const pts: L.LatLngExpression[] = []
  for (const l of mapLayers.value) {
    const lb = layerBounds(l)
    pts.push(lb.getSouthWest(), lb.getNorthEast())
  }
  for (const loc of locations.value) {
    if (loc.coord_x != null && loc.coord_y != null) pts.push([loc.coord_y, loc.coord_x])
  }
  for (const mk of entityMarkers.values()) pts.push(mk.getLatLng())
  if (!pts.length) {
    map.fitBounds(blankAtlas.value ? BLANK_ATLAS_BOUNDS : BOUNDS) // 空图回世界平面（立体/平面共用坐标）
    return
  }
  // 2026-11-23 重设计：舞台只放故事——取景贴着对象走（原 maxZoom 1.35 让首屏摊开整个地球），
  // 留白避开顶部命令栏/索引片与底部时间坞，而不是四边等距。
  map.fitBounds(L.latLngBounds(pts), {
    paddingTopLeft: [72, 104],
    paddingBottomRight: [72, 176],
    maxZoom: 2.4,
    animate: !shouldReduceMotion(),
  })
}

  /** 外部（搜索 / 索引）聚焦某个实体：按推演位置或画布锚位飞过去；没有可落位时返回 false */
  function focusEntity(id: string): boolean {
    const p = entityDisplayPosition(id)
    if (!p) return false
    focusAt(p.x, p.y, entitiesById.value[id]?.name)
    return true
  }
  defineExpose({ focusAt, fitAll, finishDraw, undoVertex, importImageAtView, focusEntity, focusChangeSetPreview })

onBeforeUnmount(() => {
  endCameraOrbit()
  disposeRealTerrain()
  terrainThemeObserver?.disconnect()
  terrainThemeObserver = null
  frameExits.clear()
  if (strokeRafId !== null) cancelAnimationFrame(strokeRafId)
  if (mapResizeRaf !== null) cancelAnimationFrame(mapResizeRaf)
  if (declutterRaf) cancelAnimationFrame(declutterRaf)
  declutterRaf = 0
  if (depthZoomTimer) clearTimeout(depthZoomTimer)
  depthZoomTimer = null
  mapResizeObserver?.disconnect()
  mapResizeObserver = null
  mapResizeRaf = null
  window.removeEventListener('pointermove', onLinkPointerMove)
  window.removeEventListener('pointerup', onLinkPointerUp)
  window.removeEventListener('pointermove', onCameraPointerMove, true)
  window.removeEventListener('pointerup', endCameraOrbit, true)
  window.removeEventListener('pointercancel', endCameraOrbit, true)
  map?.remove()
  map = null
  baseImageLayer = null
  trackLayer = null
  territoryLayer = null
  rippleLayer = null
  eventLayer = null
  markerLayer = null
  entityLayer = null
  relationLayer = null
  drawLayer = null
  editHitLayer = null
  editSelLayer = null
  previewLayer = null
  previewBoundsPoints = []
  blankOverlays = []
  rubberLine = null
})
</script>

<template>
  <div class="world-map-wrap" :class="{ 'depth-3d': showDepthAtlas, 'camera-orbiting': cameraOrbiting, 'no-relief': !baseLayers.relief, 'show-real-geo': baseLayers.realGeo, 'has-change-preview': hasChangePreview, 'preview-after': previewCompare === 'after' }">
    <div ref="containerRef" class="world-map" :class="{ drawing: drawMode }" @pointerdown.capture="onCameraPointerDown"></div>

    <!-- 透视真实地形：Three 渲染并给 Leaflet 提供统一正逆投影。 -->
    <div v-if="showDepthAtlas" ref="terrainContainerRef" class="world-terrain-scene" aria-hidden="true"></div>
    <!-- 三维模块加载中或 WebGL 不可用时的静态单层地形兜底。 -->
    <div v-if="showDepthAtlas && !terrainReady" class="world-depth-scene" aria-hidden="true">
      <div ref="depthPlaneRef" class="world-depth-plane">
        <svg
          v-for="layer in DEPTH_LAYERS"
          :key="layer.z"
          class="world-depth-layer"
          :style="depthLayerStyle(layer.z, layer.opacity, layer.blur)"
          :viewBox="BLANK_ATLAS_VIEWBOX"
          shape-rendering="geometricPrecision"
          v-html="blankDepthSvg"
        ></svg>
      </div>
      <div class="world-depth-light"></div>
    </div>
    <!-- 此刻（2026-11-23 整页方案落地）：时间 + 在场合成一枚——原右上角图注取消（地形档位工具条里已有），
         原「此刻在场」条并入。人名可点飞过去；多于 3 人时折成「+N」，点开展开。没人有位置时只剩时间。 -->
    <div v-if="hasVisibleNodes" class="wm-sync-chip wm-onstage" role="group" aria-label="此刻">
      <span class="wm-onstage-label"><i></i><b class="num">{{ formatTime(currentTime) }}</b></span>
      <template v-if="onstage.length">
        <span class="wm-onstage-sep" aria-hidden="true"></span>
        <span class="wm-onstage-word">在场</span>
        <button
          v-for="p in onstageShown"
          :key="p.id"
          type="button"
          class="wm-onstage-chip"
          :title="p.hint"
          @click="focusAt(p.x, p.y, p.name)"
        >{{ p.name }}<small v-if="p.place">{{ p.place }}</small></button>
        <button v-if="!onstageExpanded && onstage.length > ONSTAGE_INLINE" type="button" class="wm-onstage-chip wm-onstage-more" title="展开在场清单" @click="onstageExpanded = true">+{{ onstage.length - ONSTAGE_INLINE }}</button>
      </template>
    </div>

    <!-- D4 比例尺角标（左下；随缩放重算长度——像真地图的图例，玩具感来源） -->
    <div v-if="scaleBarText" class="wm-scalebar" title="比例尺标定（⋯ 菜单可重标）">
      <span class="wm-scalebar-line"></span>{{ scaleBarText }}
    </div>
    <!-- D4 标定拉线提示 -->
    <div v-if="calibrating" class="wm-calib-hint">在地图上点两个点——这段路你走多久？</div>

    <!-- 空白态行动卡（2026-11-23 重设计）：「空态体验就是产品的第一小时」——给两个能点的第一步，
         不再只是一段教你去别处操作的文字。地理线稿保留，纸纹/烛光/古典装饰全部退役。 -->
    <div v-if="showBlankCard" class="wm-blankcard">
      <div class="wm-blankcard-over">世界舆图</div>
      <div class="wm-blankcard-title">从第一个地点开始</div>
      <div class="wm-blankcard-sub">这是你的世界还没落笔的样子。在地图上点一个地方，或者和 AI 一起想。</div>
      <div class="wm-blankcard-actions">
        <button type="button" class="wm-blankcard-btn wm-blankcard-btn--primary" @click="emit('create-location')">
          <Icon name="map-pin" :size="14" />在地图上点一个地点
        </button>
        <button
          type="button"
          class="wm-blankcard-btn"
          title="比如对 AI 说：「给主角配一个出身的边陲小镇，要有集市和一条往南的商路」"
          @click="emit('open-ai')"
        >
          <Icon name="sparkles" :size="14" />和 AI 一起想
        </button>
      </div>
    </div>

    <!-- 图例已并入底部工具条（2026-11-23 工具条合一）：见 .wm-toolbar 尾部。 -->

    <!-- ⇧拖线建关系的橡皮筋线 -->
    <svg v-if="linkRubber" class="wm-link-rubber">
      <line
        :x1="linkRubber.x1"
        :y1="linkRubber.y1"
        :x2="linkRubber.x2"
        :y2="linkRubber.y2"
        stroke="#667e92"
        stroke-width="2"
        stroke-dasharray="6 4"
      />
    </svg>

    <!-- 右键菜单：在此建实体 -->
    <div v-if="ctxMenu" class="wm-ctx" :style="{ left: ctxMenu.x + 'px', top: ctxMenu.y + 'px' }" @mousedown.stop @contextmenu.prevent>
      <div class="wm-ctx-title">在此位置</div>
      <button class="wm-ctx-item" @click="ctxCreateEntity">
        <Icon name="plus" :size="13" />
        建实体…
      </button>
    </div>

    <!-- 就地建实体（名字 + 类型，落锚位） -->
    <div v-if="createForm" class="wm-cform" :style="{ left: createForm.x + 'px', top: createForm.y + 'px' }" @mousedown.stop @contextmenu.prevent @keydown.esc="createForm = null">
      <div class="wm-cform-title">新实体 · 落在锚位</div>
      <div class="wm-cform-row">
        <div class="wm-cform-seg">
          <button
            v-for="t in [
              { v: 'character', label: '角色' },
              { v: 'faction', label: '势力' },
              { v: 'asset', label: '资产' },
            ]"
            :key="t.v"
            class="wm-cform-seg-btn"
            :class="{ active: createForm.type === t.v }"
            @click="createForm.type = t.v as typeof createForm.type"
          >
            {{ t.label }}
          </button>
        </div>
      </div>
      <input
        v-model="createForm.name"
        class="wm-cform-input"
        placeholder="名字（Enter 建立）"
        @keydown.enter.prevent="submitCreateEntity"
      />
      <div class="wm-cform-hint">无事件历史的实体自由摆放；拖动即可调整位置</div>
    </div>

    <!-- 建关系 / 编辑关系（点关系线或 ⇧拖线落点） -->
    <div v-if="draftForm" class="wm-rform" :style="{ left: draftForm.x + 'px', top: draftForm.y + 'px' }" @mousedown.stop @contextmenu.prevent>
      <RelationInlineForm
        :book-id="bookId"
        :source-id="draftForm.sourceId"
        :target-id="draftForm.targetId"
        :existing="draftForm.existing"
        @saved="draftForm = null"
        @cancel="draftForm = null"
      />
    </div>

    <!-- 手绘笔迹层（pointer-events 仅画笔态开启，其余穿透到地图） -->
    <canvas
      ref="strokeCanvasRef"
      class="wm-stroke-canvas"
      :class="{ drawing: mapEditMode === 'draw' }"
      @pointerdown="onStrokeDown"
      @pointermove="onStrokeMove"
      @pointerup="onStrokeUp"
      @pointercancel="onStrokeUp"
    ></canvas>

    <!-- 底部精简工具条：低频图层与底图编辑收进同一弹出层。 -->
    <div v-if="layerMenuOpen" class="wm-layer-backdrop" @click="layerMenuOpen = false"></div>
    <div v-if="layerMenuOpen" class="wm-layer-menu" @keydown.esc="layerMenuOpen = false">
      <div class="wm-layer-title">图层与底图</div>
      <div class="wm-layer-grid">
        <button
          class="wm-layer-item"
          :class="{ on: mapEditMode === 'images' }"
          title="底图 · 导入图片拼贴"
          @click="toggleEdit('images'); layerMenuOpen = false"
        >
          <Icon name="map" :size="14" /><span>图片底图</span>
        </button>
        <button
          class="wm-layer-item"
          :class="{ on: mapEditMode === 'draw' }"
          title="底图 · 手绘"
          @click="toggleEdit('draw'); layerMenuOpen = false"
        >
          <Icon name="paint-brush" :size="14" /><span>手绘底图</span>
        </button>
        <button
          v-for="tg in LAYER_TOGGLES"
          :key="tg.key"
          class="wm-layer-item"
          :class="{ on: layerVisible[tg.key] }"
          :title="`${tg.label}图层`"
          :aria-pressed="layerVisible[tg.key]"
          @click="layerVisible[tg.key] = !layerVisible[tg.key]"
        >
          <Icon :name="tg.icon" :size="14" /><span>{{ tg.label }}</span>
        </button>
      </div>
      <!-- 底图图层（2026-11-23 重设计）：雕塑地形默认开；现实国界/山地符号默认退场，可在此找回 -->
      <div class="wm-layer-title wm-layer-title--sub">底图</div>
      <div class="wm-layer-grid">
        <button
          class="wm-layer-item"
          :class="{ on: baseLayers.relief }"
          title="陆地填充为瓷白雕塑地形（真实海拔晕渲）"
          :aria-pressed="baseLayers.relief"
          @click="baseLayers.relief = !baseLayers.relief"
        >
          <Icon name="layers" :size="14" /><span>雕塑地形</span>
        </button>
        <button
          class="wm-layer-item"
          :class="{ on: baseLayers.realGeo }"
          title="显示现实世界的国界、山地符号等装饰"
          :aria-pressed="baseLayers.realGeo"
          @click="baseLayers.realGeo = !baseLayers.realGeo"
        >
          <Icon name="globe" :size="14" /><span>现实国界</span>
        </button>
      </div>
    </div>
    <div v-if="cameraMenuOpen" class="wm-layer-backdrop" @click="cameraMenuOpen = false"></div>
    <div v-if="cameraMenuOpen" class="wm-camera-menu" @keydown.esc="cameraMenuOpen = false">
      <div class="wm-camera-title">观察视角 <button type="button" class="wm-camera-reset" @click="resetTerrainCamera">复位</button></div>
      <label class="wm-camera-row">
        <span>倾斜</span><output>{{ Math.round(terrainPitch) }}°</output>
      </label>
      <input
        v-model.number="terrainPitch"
        aria-label="倾斜角度"
        type="range"
        min="0"
        :max="MAX_TERRAIN_PITCH"
        step="1"
        @input="syncRealTerrain()"
      />
      <label class="wm-camera-row">
        <span>旋转</span><output>{{ Math.round(terrainBearing) }}°</output>
      </label>
      <input
        v-model.number="terrainBearing"
        aria-label="旋转角度"
        type="range"
        min="-180"
        max="180"
        step="1"
        @input="syncRealTerrain()"
      />
      <div class="wm-camera-actions">
        <button type="button" @click="northTerrainCamera">归北</button>
        <span>Alt / Option + 拖动可调视角</span>
      </div>
    </div>
    <div class="wm-toolbar">
      <button
        class="wm-tool wm-tool--text"
        :class="{ on: layerMenuOpen || mapEditMode }"
        title="图层与底图编辑"
        :aria-expanded="layerMenuOpen"
        @click="layerMenuOpen = !layerMenuOpen; cameraMenuOpen = false"
      >
        <Icon name="map" :size="14" /><span>图层</span>
      </button>
      <span class="wm-tool-sep"></span>
      <!-- 地形分段：3D（默认）与 2D 并列可见（当前档位一眼可读） -->
      <button
        v-if="blankAtlas"
        class="wm-tool wm-tool--text wm-tool--seg"
        :class="{ on: depthMode }"
        title="3D 立体地形：冰晶陆地与清晰山脊"
        :aria-pressed="depthMode"
        @click="depthMode = true"
      >
        <Icon name="layers" :size="14" /><span>3D</span>
      </button>
      <button
        v-if="blankAtlas"
        class="wm-tool wm-tool--text wm-tool--seg"
        :class="{ on: !depthMode }"
        title="2D 全息地图：清晰色块与锐利线稿，无地形起伏"
        :aria-pressed="!depthMode"
        @click="depthMode = false"
      >
        <Icon name="map" :size="14" /><span>2D</span>
      </button>
      <button
        v-if="blankAtlas && depthMode && terrainReady"
        class="wm-tool wm-tool--text"
        :class="{ on: cameraMenuOpen }"
        title="倾斜与旋转（Alt / Option + 拖动）"
        :aria-expanded="cameraMenuOpen"
        @click="cameraMenuOpen = !cameraMenuOpen; layerMenuOpen = false"
      >
        <Icon name="globe" :size="14" /><span>视角</span>
      </button>
      <span class="wm-tool-sep"></span>
      <button class="wm-tool" title="放大" @click="zoomIn">
        <Icon name="plus" :size="14" />
      </button>
      <button class="wm-tool" title="缩小" @click="zoomOut">
        <Icon name="minus" :size="14" />
      </button>
      <template v-if="!inEditMode && hasVisibleNodes">
        <span class="wm-tool-sep"></span>
        <!-- 图例（单一画布的编辑入口可发现性；并入工具条尾部，hover / 聚焦展开手势明细）。
             02 期 §5.2：tabindex + focus-within 补键盘对等（pop 是纯信息面板，display 模式保留） -->
        <div class="wm-legend wm-tool wm-tool--text">
          <span class="wm-legend-tag" tabindex="0" title="手势图例">
            <Icon name="question-mark-circle" :size="14" /><span>图例</span>
          </span>
          <div class="wm-legend-pop">
            <div class="wm-legend-row"><kbd>⇧ 拖</kbd><span>甲节点 → 乙节点：结缘</span></div>
            <div class="wm-legend-row"><kbd>右键</kbd><span>空白处：落一个新名字</span></div>
            <div class="wm-legend-row"><kbd>拖</kbd><span>有故事的角色：记一次远行</span></div>
          </div>
        </div>
      </template>
    </div>

    <!-- 底图编辑面板（编辑态，左上浮动） -->
    <div v-if="mapEditMode" class="wm-editbar">
      <template v-if="mapEditMode === 'images'">
        <button class="wm-ebtn wm-ebtn--primary" @click="fileInputRef?.click()">
          <Icon name="arrow-up-tray" :size="13" />
          导入图片
        </button>
        <template v-if="selectedLayer">
          <span class="wm-esep"></span>
          <button
            class="wm-ebtn"
            title="置于顶层"
            @click="reorderLayer(bookId, selectedLayer.id, 'front')"
          >
            <Icon name="chevron-up" :size="13" />
            置顶
          </button>
          <button
            class="wm-ebtn"
            title="置于底层"
            @click="reorderLayer(bookId, selectedLayer.id, 'back')"
          >
            <Icon name="chevron-down" :size="13" />
            置底
          </button>
          <button class="wm-ebtn wm-ebtn--danger" title="删除图片（Del）" @click="removeSelected">
            <Icon name="trash" :size="13" />
          </button>
        </template>
        <span class="wm-ehint">点击图片选中 · 拖中心移动 · 拖角缩放 · 也可直接拖文件进地图</span>
      </template>
      <template v-else-if="mapEditMode === 'draw'">
        <div class="wm-palette">
          <button
            v-for="c in PEN_COLORS"
            :key="c"
            class="wm-swatch"
            :class="{ active: penColor === c && !eraserMode }"
            :style="{ background: c }"
            :title="`画笔 ${c}`"
            @click="penColor = c; eraserMode = false"
          ></button>
        </div>
        <span class="wm-esep"></span>
        <div class="wm-sizes">
          <button
            v-for="s in PEN_SIZES"
            :key="s"
            class="wm-size"
            :class="{ active: penWidth === s && !eraserMode }"
            :title="`粗细 ${s}`"
            @click="penWidth = s; eraserMode = false"
          >
            <span :style="{ width: s + 4 + 'px', height: s + 4 + 'px' }"></span>
          </button>
        </div>
        <span class="wm-esep"></span>
        <button
          class="wm-ebtn"
          :class="{ 'wm-ebtn--active': eraserMode }"
          title="橡皮（划过删除命中的笔迹）"
          @click="eraserMode = !eraserMode"
        >
          <Icon name="no-symbol" :size="13" />
          橡皮
        </button>
        <button
          class="wm-ebtn"
          :disabled="!canEditUndo"
          title="撤销（Ctrl+Z）"
          @click="editUndo()"
        >
          <Icon name="arrow-uturn-left" :size="13" />
        </button>
        <button
          class="wm-ebtn"
          :disabled="!canEditRedo"
          title="重做（Ctrl+Y）"
          @click="editRedo()"
        >
          <Icon name="arrow-uturn-right" :size="13" />
        </button>
        <button class="wm-ebtn wm-ebtn--danger" title="清空全部笔迹" @click="clearAllStrokes(bookId)">
          <Icon name="trash" :size="13" />
        </button>
        <span class="wm-ehint">拖动即绘制 · Esc 完成</span>
      </template>
      <button class="wm-ebtn wm-ebtn--done" title="退出编辑（Esc）" @click="exitMapEdit">
        完成
      </button>
      <input
        ref="fileInputRef"
        type="file"
        accept=".png,.jpg,.jpeg,.webp,.gif"
        hidden
        @change="onFile"
      />
    </div>
  </div>
</template>

<style scoped>
.world-map-wrap {
  position: relative;
  width: 100%;
  height: 100%;
  /* 独立层叠上下文（2026-08-25 �?.world-map 上移到此）：wrap 内全部覆盖层
     ——暗�?645 / 空白舆图�?660 / 图例 700 / 右键菜单 850 / 创建表单 860—�?     此前与页�?z-110 的模态在根层叠上下文混排，空白舆图卡曾压盖住通读向导
     模态（实测：「建好勾选的」按钮区被拦）。关�?wrap 内后模态恒在其上�?*/
  isolation: isolate;
}
/* 羊皮古卷画布：做旧纸�?+ 纤维�?+ 淡墨绘制网格（零图片，纯 CSS gradient 不触 CSP�?*/
.world-map {
  width: 100%;
  height: 100%;
  min-height: 400px;
  background-color: #e7d7b6;
  background-image:
    /* 淡墨经纬细线（古地图绘制网格�?*/
    linear-gradient(rgba(107, 90, 68, 0.07) 1px, transparent 1px),
    linear-gradient(90deg, rgba(107, 90, 68, 0.07) 1px, transparent 1px),
    /* 纸面纤维（两组低角度细纹交错�?*/
    repeating-linear-gradient(93deg, rgba(122, 92, 50, 0.03) 0 2px, transparent 2px 5px),
    repeating-linear-gradient(3deg, rgba(122, 92, 50, 0.022) 0 2px, transparent 2px 6px),
    /* 中心受光、边缘沉色的做旧渐层 */
    radial-gradient(ellipse at 46% 42%, rgba(255, 249, 231, 0.5), rgba(216, 195, 156, 0.35) 62%, rgba(196, 172, 130, 0.42) 100%),
    linear-gradient(160deg, #ecdfc3 0%, #e5d4b0 55%, #dcc8a0 100%);
  background-size:
    96px 96px,
    96px 96px,
    auto,
    auto,
    auto,
    auto;
  /* Leaflet 内部 pane z-index 高达 700——本层隔离只�?pane�?     外层 .world-map-wrap �?isolation 才挡页面模态（2026-08-25 上移�?*/
  isolation: isolate;
}
:deep(.leaflet-container) {
  /* world-map �?leaflet-container 是同一元素：不能用 background:transparent
     清空自定义古卷底�?纤维纹，否则 Dark 下直接透出近黑页面底（M4 实测）�?*/
  font: inherit;
}
.wm-svg-defs {
  position: absolute;
  width: 0;
  height: 0;
  pointer-events: none;
}
/* 绘制期十字光标（压过 Leaflet �?grab 手型�?*/
.world-map.drawing :deep(.leaflet-container) {
  cursor: crosshair !important;
}
.wm-toolbar {
  position: absolute;
  left: 12px;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  flex-direction: column;
  gap: 4px;
  z-index: 500;
  padding: 4px;
  background: rgba(236, 228, 211, 0.88); /* 与古地图同族：暖纸底 + 暖墨�?*/
  backdrop-filter: blur(6px);
  border: 1px solid rgba(107, 90, 68, 0.22);
  border-radius: 14px;
  box-shadow: 0 8px 24px rgba(96, 72, 36, 0.13);
}
.wm-tool {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: rgba(109, 90, 60, 0.75);
  cursor: pointer;
  transition: background-color 0.12s var(--ease-out, ease-out), color 0.12s var(--ease-out, ease-out);
}
.wm-tool:hover {
  background: rgba(120, 95, 50, 0.1);
  color: rgba(74, 68, 56, 0.95);
}
.wm-tool:active:not(:disabled) {
  background: rgba(120, 95, 50, 0.18);
  transform: scale(0.96);
}
.wm-tool:disabled {
  opacity: 0.4;
  cursor: default;
}
.wm-tool.on {
  background: rgba(124, 106, 173, 0.14);
  color: var(--accent-500);
}
.wm-tool:focus-visible {
  outline: 2px solid rgba(124, 106, 173, 0.55);
  outline-offset: 1px;
}
.wm-tool-sep {
  height: 1px;
  margin: 1px 3px;
  background: rgba(107, 90, 68, 0.22);
}
/* ===== 底图编辑面板（左上浮动） ===== */
.wm-editbar {
  position: absolute;
  top: 12px;
  left: 12px;
  z-index: 500;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  background: rgba(236, 228, 211, 0.88);
  backdrop-filter: blur(6px);
  border: 1px solid rgba(107, 90, 68, 0.22);
  border-radius: 14px;
  box-shadow: 0 8px 24px rgba(96, 72, 36, 0.13);
  max-width: calc(100% - 90px);
  flex-wrap: wrap;
}
.wm-ebtn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border: 1px solid var(--border-color);
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.13s var(--ease-out, ease-out), background-color 0.13s var(--ease-out, ease-out), color 0.13s var(--ease-out, ease-out), box-shadow 0.13s var(--ease-out, ease-out);
  white-space: nowrap;
}
.wm-ebtn:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.wm-ebtn:active:not(:disabled) {
  background: rgba(124, 106, 173, 0.1);
  transform: scale(0.98);
}
.wm-ebtn:focus-visible {
  outline: 2px solid var(--accent-400, rgba(124, 106, 173, 0.55));
  outline-offset: 1px;
}
.wm-ebtn:disabled {
  opacity: 0.4;
  cursor: default;
}
.wm-ebtn--primary {
  background: var(--accent-500);
  border-color: var(--accent-500);
  color: #fff;
}
.wm-ebtn--primary:hover {
  background: var(--accent-600);
  color: #fff;
}
.wm-ebtn--danger:hover {
  border-color: var(--danger);
  color: var(--danger);
}
.wm-ebtn--done {
  font-weight: 600;
}
.wm-esep {
  width: 1px;
  height: 16px;
  background: var(--border-color);
  margin: 0 2px;
}
.wm-ehint {
  font-size: var(--text-xs);
  color: var(--text-muted);
  white-space: nowrap;
}
/* 画笔态笔�?canvas */
.wm-stroke-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 460;
}
.wm-stroke-canvas.drawing {
  pointer-events: auto;
  cursor: crosshair;
}
/* 画笔工具 */
.wm-palette {
  display: flex;
  gap: 4px;
}
.wm-swatch {
  width: 18px;
  height: 18px;
  border-radius: 9999px;
  border: 2px solid #fff;
  box-shadow: 0 0 0 1px var(--border-color);
  cursor: pointer;
  transition: box-shadow 0.12s;
}
.wm-swatch.active {
  box-shadow: 0 0 0 2px var(--accent-500);
}
.wm-sizes {
  display: flex;
  gap: 4px;
}
.wm-size {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: 1px solid var(--border-color);
  border-radius: 7px;
  background: transparent;
  cursor: pointer;
}
.wm-size span {
  border-radius: 9999px;
  background: var(--text-secondary);
}
.wm-size.active {
  border-color: var(--accent-500);
  background: rgba(124, 106, 173, 0.1);
}
.wm-ebtn--active {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: rgba(124, 106, 173, 0.1);
  font-weight: 600;
}

/* D4 比例尺角�?+ 标定提示�?026-09-04 审计修复：此前模板有元素无样式—�?   未定位块排在地图容器之后的文档流里，实际不可见） */
.wm-scalebar {
  position: absolute;
  left: 14px;
  bottom: 14px;
  z-index: 650;
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  padding: 0.25rem 0.6rem;
  border-radius: 999px;
  background: rgba(250, 247, 240, 0.92);
  border: 1px solid rgba(120, 100, 80, 0.25);
  color: #6b5c4c;
  font-size: var(--text-xs);
  letter-spacing: 0.05em;
  pointer-events: none;
}

.wm-scalebar-line {
  display: inline-block;
  width: 56px;
  height: 0;
  border-top: 2px solid #6b5c4c;
  border-left: 2px solid #6b5c4c;
  border-right: 2px solid #6b5c4c;
}

.wm-calib-hint {
  position: absolute;
  top: 14px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 650;
  padding: 0.35rem 0.9rem;
  border-radius: 999px;
  background: rgba(250, 247, 240, 0.95);
  border: 1px solid rgba(194, 114, 90, 0.45);
  color: #8c4a38;
  font-size: 12px;
  pointer-events: none;
}
/* scoped 末态：这些选择器必须在本作用域覆盖，避免全局规则�?data-v 加权压回�?*/
.world-map {
  background-color: #eef2f6;
  background-image:
    linear-gradient(rgba(71, 85, 105, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(71, 85, 105, 0.055) 1px, transparent 1px),
    radial-gradient(ellipse at 48% 36%, rgba(255, 255, 255, 0.76), rgba(238, 242, 246, 0.2) 72%);
  background-size: 72px 72px, 72px 72px, auto;
}
.world-map :deep(.leaflet-container) { background: #eef2f6; font: inherit; }
.wm-toolbar {
  top: auto;
  bottom: 18px;
  left: 14px;
  transform: none;
  flex-direction: row;
  gap: 3px;
  padding: 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  backdrop-filter: none;
}
.wm-tool { width: 30px; height: 30px; border-radius: var(--radius-sm); color: var(--text-muted); }
.wm-tool:hover { background: var(--state-hover); color: var(--text-primary); }
.wm-tool.on { background: var(--state-selected); color: var(--accent-500); }
.wm-tool-sep { width: 1px; height: 18px; margin: 6px 3px; background: var(--line-faint); }
.wm-editbar {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  backdrop-filter: none;
}
.wm-scalebar {
  left: 360px;
  bottom: 22px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-muted);
  box-shadow: var(--shadow-sm);
}
.wm-scalebar-line { border-color: var(--text-muted); }
.wm-calib-hint {
  border: 1px solid color-mix(in srgb, var(--accent-500) 30%, transparent);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--accent-600);
  box-shadow: var(--shadow-sm);
}
</style>

<style>
/* ===== 全局（Leaflet divIcon �?DOM �?Vue scoped 之外�?==== */

/* 地点 marker：空心环�?+ 名字标签 */
.wm-loc-icon {
  background: transparent;
  border: none;
}
.wm-loc {
  display: flex;
  align-items: center;
  gap: 5px;
  transform: translate(-8px, -8px);
}
.wm-loc-ring {
  /* divIcon iconSize [0,0] �?容器�?0；行 flex 负空间全压到无内容的环上
     �?3px 被压�?4.8px 宽竖条），禁止收缩保圆环 */
  flex-shrink: 0;
  width: 13px;
  height: 13px;
  border-radius: 9999px;
  background: rgba(249, 242, 226, 0.92);
  border: 3px solid var(--c, #4f46e5);
  box-shadow: 0 1px 5px rgba(60, 44, 22, 0.3);
  transition: transform 0.15s ease-out;
}
/* 有内部构造的地点：环心加一点（提示「里面还有东西，点开详情」） */
.wm-loc-dot {
  position: absolute;
  left: 0;
  top: 0;
  width: 13px;
  height: 13px;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}
.wm-loc-dot::after {
  content: '';
  width: 4px;
  height: 4px;
  border-radius: 9999px;
  background: var(--c, #4f46e5);
}
.wm-loc--inner {
  position: relative;
}
.wm-loc:hover .wm-loc-ring {
  transform: scale(1.25);
}
/* 面板 📍 定位/联动回指：地标声呐脉冲（3 拍自止；class �?WorldView 定时摘除�?   常驻会在 zoomend 等重渲时机随机重播） */
.wm-loc--hl .wm-loc-ring {
  animation: wm-loc-pulse 0.8s ease-out 3;
}
@keyframes wm-loc-pulse {
  0% {
    box-shadow: 0 1px 5px rgba(60, 44, 22, 0.3), 0 0 0 0 color-mix(in srgb, var(--c, #4f46e5) 55%, transparent);
  }
  100% {
    box-shadow: 0 1px 5px rgba(60, 44, 22, 0.3), 0 0 0 16px transparent;
  }
}
@media (prefers-reduced-motion: reduce) {
  .wm-loc--hl .wm-loc-ring {
    animation: none;
    transform: scale(1.35); /* 降级为静态放大提�?*/
  }
}
.wm-loc-name {
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--text-primary);
  background: var(--bg-canvas);
  border: 1px solid var(--border-color);
  padding: 1px 6px;
  border-radius: 6px;
  white-space: nowrap;
  box-shadow: 0 1px 4px rgba(60, 48, 30, 0.14);
}

/* 人物 marker：实心圆�?+ 名字；存活呼吸烛光、在途青墨脉冲、核心角色星�?*/
.wm-char-icon {
  background: transparent;
  border: none;
}
.wm-char {
  display: flex;
  flex-direction: column;
  align-items: center;
  transform: translate(-8px, -8px);
}
.wm-char-head {
  width: 15px;
  height: 15px;
  border-radius: 9999px;
  background: var(--c, var(--warn));
  border: 2.5px solid #f4ead4;
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.4);
  /* M4 §2.2：常驻呼吸烛光动画已移除——节点恒静态标�?*/
}
.wm-char-name {
  margin-top: 3px;
  font-family: inherit; /* 古地图字体恒定衬线（主题系统 01 §7 豁免�?*/
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.03em;
  color: var(--text-primary);
  background: rgba(249, 242, 226, 0.85);
  border: none;
  border-bottom: 1px solid rgba(107, 90, 68, 0.4);
  padding: 1px 7px;
  border-radius: 4px;
  white-space: nowrap;
}
/* 在途实体（真实 move 事件进行中，叙事状态而非装饰）：青墨脉冲标识「行军在途�?*/
.wm-char--moving .wm-char-head,
.wm-char--moving .wm-node-head {
  background: #3f6f8f;
  animation: wm-pulse 1.2s ease-in-out infinite;
}
/* 核心角色（importance�?）：静态金环标识（M4 §2.2：星芒旋转已移除，不再用运动吸引注意�?*/
.wm-char--star .wm-char-head,
.wm-char--star .wm-node-head {
  border-color: #c9a227;
}
.wm-char--star .wm-char-head::after,
.wm-char--star .wm-node-head::after {
  content: '';
  position: absolute;
  width: 15px;
  height: 15px;
  border-radius: 9999px;
  border: 1.5px dashed rgba(201, 162, 39, 0.85);
}
.wm-char-head,
.wm-node-head {
  position: relative;
}
@keyframes wm-pulse {
  50% {
    box-shadow: 0 0 0 7px rgba(63, 111, 143, 0.28);
  }
}

/* 实体节点（单一画布）：角色�?/ 势力�?/ 资产菱，锚位与推演位同体�?*/
.wm-node {
  display: flex;
  flex-direction: column;
  align-items: center;
  transform: translate(-8px, -8px);
}
.wm-node-head {
  position: relative;
  width: 15px;
  height: 15px;
  background: var(--c, var(--warn));
  border: 2.5px solid #f4ead4;
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.4);
  /* M4 §2.2：常驻呼吸动画已移除——节点静态呈�?*/
}
.wm-node--character .wm-node-head {
  border-radius: 9999px;
}
.wm-node--faction .wm-node-head {
  border-radius: 3px;
  width: 17px;
  height: 17px;
}
.wm-node--asset .wm-node-head {
  width: 14px;
  height: 14px;
  transform: rotate(45deg);
  border-radius: 2px;
}
.wm-node--dim {
  opacity: 0.35;
}

/* 关系连线：激活瞬间生长（淡入 + 辉光渐隐�?*/
path.wm-rel {
  cursor: pointer;
}
path.wm-rel-born {
  animation: wm-rel-born 0.8s ease-out;
}
@keyframes wm-rel-born {
  0% {
    opacity: 0;
    filter: drop-shadow(0 0 0 rgba(0, 0, 0, 0));
  }
  35% {
    opacity: 1;
    filter: drop-shadow(0 0 6px rgba(124, 106, 173, 0.8));
  }
  100% {
    opacity: 0.72;
    filter: drop-shadow(0 0 0 rgba(0, 0, 0, 0));
  }
}

/* 图例卡：默认收起「图例」小签，hover 展开手势明细（kbd 键帽替代等号链） */
.wm-legend {
  position: absolute;
  left: 12px;
  bottom: 10px;
  z-index: 700;
}
.wm-legend-tag {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 9999px;
  background: rgba(249, 242, 226, 0.85);
  border: 1px solid rgba(107, 90, 68, 0.3);
  color: rgba(109, 90, 60, 0.85);
  font-size: var(--text-xs);
  letter-spacing: 0.28em;
  text-indent: 0.28em;
  cursor: default;
}
.wm-legend-pop {
  display: none;
  position: absolute;
  left: 0;
  bottom: 30px;
  width: 216px;
  background: rgba(249, 242, 226, 0.96);
  border: 1px solid rgba(107, 90, 68, 0.3);
  border-radius: 8px;
  padding: 10px 12px;
  box-shadow: 0 8px 24px rgba(96, 72, 36, 0.18);
}
.wm-legend:hover .wm-legend-pop,
.wm-legend:focus-within .wm-legend-pop {
  display: block;
}
.wm-legend-row {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 4px 0;
  font-size: var(--text-xs);
  color: rgba(74, 68, 56, 0.85);
}
.wm-legend-row kbd {
  font-family: inherit;
  font-size: var(--text-xs);
  color: rgba(74, 68, 56, 0.9);
  border: 1px solid rgba(107, 90, 68, 0.35);
  border-bottom-width: 2px;
  border-radius: 4px;
  padding: 0 5px;
  background: rgba(244, 238, 225, 0.9);
  white-space: nowrap;
}

/* ⇧拖线橡皮筋 */
.wm-link-rubber {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 800;
}

/* 右键菜单 / 建实体表�?/ 关系表单容器 */
.wm-ctx {
  position: absolute;
  z-index: 850;
  min-width: 150px;
  background: var(--bg-canvas);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 6px;
  transform: translate(-8px, -8px);
}
.wm-ctx-title {
  padding: 3px 8px 6px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  border-bottom: 1px solid var(--border-color);
  margin-bottom: 4px;
}
.wm-ctx-item {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  padding: 6px 8px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}
.wm-ctx-item:hover {
  background: var(--hover-bg);
  color: var(--accent-500);
}
.wm-cform,
.wm-rform {
  position: absolute;
  z-index: 860;
  background: var(--bg-canvas);
  border: 1px solid var(--border-color);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
  padding: 12px;
}
.wm-cform {
  width: 240px;
}
.wm-cform-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--accent-500);
  margin-bottom: 8px;
}
.wm-cform-row {
  margin-bottom: 8px;
}
.wm-cform-seg {
  display: flex;
  gap: 5px;
}
.wm-cform-seg-btn {
  flex: 1;
  padding: 5px 0;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: border-color 0.12s var(--ease-out, ease-out), color 0.12s var(--ease-out, ease-out), background-color 0.12s var(--ease-out, ease-out);
}
.wm-cform-seg-btn.active {
  border-color: var(--accent-500);
  color: var(--accent-500);
  background: rgba(124, 106, 173, 0.08);
  font-weight: 600;
}
.wm-cform-input {
  width: 100%;
  box-sizing: border-box;
  padding: 7px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 13px;
  font-family: inherit;
  outline: none;
}
.wm-cform-input:focus {
  border-color: var(--accent-500);
}
.wm-cform-hint {
  margin-top: 7px;
  font-size: var(--text-xs);
  color: var(--text-muted);
  line-height: 1.5;
}

/* 疆域：墨迹晕染（SVG 位移滤镜给边界毛边，纸面水彩感） */
path.wm-territory {
  filter: url(#wm-ink);
}

/* 轨迹：在途虚线流动——仅真实 move 事件进行中（行军在途，叙事状态非装饰�?   完成轨迹为静态点画墨�?wm-track-ink，无动画�?*/
path.wm-track-flow {
  animation: wm-dash-flow 1.15s linear infinite;
}
@keyframes wm-dash-flow {
  to {
    stroke-dashoffset: -64;
  }
}

/* 事件涟漪：游标扫过时刻绽放（一次性动画，1.5s 后由 JS 移除�?*/
.wm-ripple-icon {
  background: transparent;
  border: none;
}
.wm-ripple {
  position: absolute;
  width: 8px;
  height: 8px;
  margin: -4px 0 0 -4px;
  border-radius: 9999px;
  border: 2px solid var(--c, var(--text-muted));
  animation: wm-ripple 1.4s ease-out forwards;
}
.wm-ripple::after {
  content: '';
  position: absolute;
  inset: -2px;
  border-radius: 9999px;
  border: 1.5px solid var(--c, var(--text-muted));
  animation: wm-ripple 1.4s 0.22s ease-out forwards;
}
.wm-ripple--big,
.wm-ripple--big::after {
  border-width: 3px;
}
@keyframes wm-ripple {
  from {
    transform: scale(0.4);
    opacity: 0.95;
  }
  to {
    transform: scale(7);
    opacity: 0;
  }
}

/* 事件 marker：圆形印章（印泥做旧 + 手按不规则边�?*/
.wm-evt-icon {
  background: transparent;
  border: none;
}
.wm-evt {
  display: block;
  width: 11px;
  height: 11px;
  transform: translate(-5.5px, -5.5px) rotate(8deg);
  background: transparent;
  border: 2.5px solid var(--c, var(--text-muted));
  border-radius: 46% 54% 52% 48% / 52% 46% 54% 48%;
  box-shadow:
    inset 0 0 0 1.5px rgba(244, 234, 212, 0.55),
    0 1px 3px rgba(60, 44, 22, 0.35);
  cursor: pointer;
  transition: transform 0.15s ease-out;
}
.wm-evt:hover {
  transform: translate(-5.5px, -5.5px) rotate(8deg) scale(1.35);
}

/* 底图编辑手柄（中心十�?/ 角方块） */
.wm-handle-icon {
  background: transparent;
  border: none;
}
.wm-handle {
  width: 12px;
  height: 12px;
  transform: translate(-6px, -6px);
  background: #fff;
  border: 2px solid #4f46e5;
  border-radius: 3px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.3);
  cursor: move;
}
.wm-handle--center {
  border-radius: 9999px;
  background: #4f46e5;
}

/* Leaflet 弹窗纸面化：默认白泡+灰箭头在羊皮纸上出戏——换纸面�?暖墨�?暖色关闭�?*/
.world-map .leaflet-popup-content-wrapper {
  background: rgba(250, 245, 232, 0.97);
  border: 1px solid rgba(107, 90, 68, 0.32);
  border-radius: 10px;
  box-shadow: 0 10px 26px rgba(60, 48, 30, 0.2);
  color: var(--text-primary);
  font-family: inherit;
}
.world-map .leaflet-popup-content {
  margin: 10px 14px;
  line-height: 1.55;
  font-size: 12px;
}
.world-map .leaflet-popup-tip {
  background: rgba(250, 245, 232, 0.97);
  border: 1px solid rgba(107, 90, 68, 0.32);
  box-shadow: none;
}
.world-map .leaflet-popup-close-button {
  color: rgba(109, 90, 60, 0.6);
  font-size: 15px;
  padding: 5px 7px 0 0;
}
.world-map .leaflet-popup-close-button:hover {
  color: rgba(74, 68, 56, 0.95);
  background: transparent;
}

/* popup 次要文字 */
.wm-pop-sub {
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.wm-pop-title {
  font-weight: 700;
  font-size: 13px;
  margin-bottom: 2px;
  color: var(--text-primary);
}
.wm-pop-intro {
  margin-top: 4px;
  font-size: var(--text-xs);
  line-height: 1.5;
  color: var(--text-secondary, var(--text-secondary));
  max-width: 200px;
}
.wm-pop-inner {
  margin-top: 4px;
  font-size: var(--text-xs);
  color: var(--accent-400);
}
/* 地点 popup 就地改名/删除 */
.wm-pop-edit {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 8px;
}
.wm-pop-input {
  flex: 1;
  min-width: 140px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-size: 12px;
  font-family: inherit;
  outline: none;
}
.wm-pop-input:focus {
  border-color: var(--accent-500);
}
.wm-pop-btn {
  padding: 3px 8px;
  border: 1px solid var(--border-color);
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary, var(--text-secondary));
  font-size: var(--text-xs);
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
}
.wm-pop-btn:hover {
  border-color: var(--accent-500);
  color: var(--accent-500);
}
.wm-pop-btn--danger:hover {
  border-color: var(--danger);
  color: var(--danger);
}

/* 空白舆图浮动提示卡：纸面卡片浮在手绘世界平面上（插画本体�?svgOverlay，随图缩放平移） */
.wm-blankcard {
  position: absolute;
  left: 50%;
  top: 40%;
  transform: translate(-50%, -50%);
  z-index: 660; /* 越过烛光暗角�?45），浮卡不能被压�?*/
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 20px 28px 18px;
  border: 1px solid rgba(110, 85, 45, 0.28);
  border-radius: 14px;
  background: rgba(250, 245, 232, 0.94);
  box-shadow: 0 12px 32px rgba(60, 48, 30, 0.16);
  color: rgba(109, 90, 60, 0.85);
  text-align: center;
  pointer-events: none;
  /* M4 §2.2：常驻上下漂浮已移除——只保留一次�?fade/scale 入场（终态与静态位一致） */
  animation: wm-blankcard-in 0.4s var(--ease-out, ease-out) 1;
}
@keyframes wm-blankcard-in {
  from {
    opacity: 0;
    transform: translate(-50%, -48%) scale(0.96);
  }
  to {
    opacity: 1;
    transform: translate(-50%, -50%) scale(1);
  }
}
@media (prefers-reduced-motion: reduce) {
  .wm-blankcard { animation: none; }
  /* 在途脉冲属真实行军语义，但减少动效时降级为静态色�?*/
  .wm-char--moving .wm-char-head,
  .wm-char--moving .wm-node-head { animation: none; }
  path.wm-track-flow { animation: none; }
}
.wm-blankcard-over {
  font-size: var(--text-xs);
  letter-spacing: 0.42em;
  text-indent: 0.42em;
  color: #b08d3e;
}
.wm-blankcard-title {
  font-family: inherit; /* 古地图字体恒定衬线（主题系统 01 §7 豁免�?*/
  font-size: var(--text-2xl);
  font-weight: 700;
  letter-spacing: 0.14em;
  color: rgba(74, 68, 56, 0.78);
}
.wm-blankcard-orn {
  color: rgba(110, 85, 45, 0.45);
  line-height: 1;
}
/* ============================================================
   2026-11-22 现代地图工作台（末态覆盖）
   冷灰蓝线�?+ 轻网�?+ 白底控件；Leaflet 逻辑与图层契约不变�?   ============================================================ */
.world-map {
  background-color: #eef2f6;
  background-image:
    linear-gradient(rgba(71, 85, 105, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(71, 85, 105, 0.055) 1px, transparent 1px),
    radial-gradient(ellipse at 48% 36%, rgba(255, 255, 255, 0.76), rgba(238, 242, 246, 0.2) 72%);
  background-size: 72px 72px, 72px 72px, auto;
}
.world-map .leaflet-container { background: #eef2f6; font: inherit; }
.world-map .leaflet-popup-content-wrapper {
  padding: 0;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  color: var(--text-primary);
  font-family: inherit;
}
.world-map .leaflet-popup-tip { background: var(--surface-card); border: 1px solid var(--line-faint); box-shadow: none; }
.world-map .leaflet-popup-close-button { color: var(--text-muted); }
.world-map .leaflet-popup-close-button:hover { color: var(--text-primary); background: var(--state-hover); }
.world-map .leaflet-tooltip {
  padding: 5px 9px;
  border: 0;
  border-radius: var(--radius-sm);
  background: #1e293b;
  color: #f8fafc;
  box-shadow: var(--shadow-md);
  font-family: inherit;
  font-size: var(--text-xs);
}
.world-map .leaflet-tooltip-top::before { border-top-color: #1e293b; }
.world-map .leaflet-tooltip-bottom::before { border-bottom-color: #1e293b; }
.world-map .leaflet-tooltip-left::before { border-left-color: #1e293b; }
.world-map .leaflet-tooltip-right::before { border-right-color: #1e293b; }

/* 地图控件：底部横向工具条，取代左侧古典仪器列�?*/
.wm-toolbar {
  top: auto;
  bottom: 18px;
  left: 14px;
  transform: none;
  flex-direction: row;
  gap: 3px;
  padding: 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  backdrop-filter: none;
}
.wm-tool { width: 30px; height: 30px; border-radius: var(--radius-sm); color: var(--text-muted); }
.wm-tool:hover { background: var(--state-hover); color: var(--text-primary); }
.wm-tool.on { background: var(--state-selected); color: var(--accent-500); }
.wm-tool-sep { width: 1px; height: 18px; margin: 6px 3px; background: var(--line-faint); }
.wm-editbar {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  backdrop-filter: none;
}
.wm-scalebar {
  left: 360px;
  bottom: 22px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-muted);
  box-shadow: var(--shadow-sm);
}
.wm-scalebar-line { border-color: var(--text-muted); }
.wm-calib-hint {
  border: 1px solid color-mix(in srgb, var(--accent-500) 30%, transparent);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--accent-600);
  box-shadow: var(--shadow-sm);
}
.wm-legend { bottom: 66px; }
.wm-legend-tag,
.wm-legend-pop {
  border: 1px solid var(--line-faint);
  background: var(--surface-card);
  color: var(--text-secondary);
  box-shadow: var(--shadow-sm);
}
.wm-legend-tag { border-radius: var(--radius-sm); }

/* 标记与名称：白底现代 pill + 细阴影，取消纸底印章与衬线�?*/
.wm-loc-ring {
  width: 10px;
  height: 10px;
  border: 2px solid #fff;
  background: var(--c, #4f46e5);
  box-shadow: 0 1px 5px rgba(15, 23, 42, 0.28);
}
.wm-loc-dot::after { background: var(--c, #4f46e5); }
.wm-char-head,
.wm-node-head { border-color: #fff; box-shadow: 0 1px 5px rgba(15, 23, 42, 0.26); }
.wm-char--moving .wm-char-head,
.wm-char--moving .wm-node-head { background: #4f46e5; }
.wm-char--star .wm-char-head,
.wm-char--star .wm-node-head { border-color: #d97706; }
.wm-char-name,
.wm-loc-name {
  padding: 2px 7px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  background: var(--surface-card);
  color: var(--text-primary);
  box-shadow: var(--shadow-sm);
  font-family: inherit;
  font-size: var(--text-xs);
  font-weight: 550;
  letter-spacing: 0;
}
.wm-evt {
  border: 2px solid #fff;
  border-radius: 50%;
  box-shadow: 0 1px 5px rgba(15, 23, 42, 0.25);
}
path.wm-territory { filter: none; }
path.wm-track-ink { stroke: #64748b; }
path.wm-track-flow { stroke: #4f46e5; }
.wm-ctx,
.wm-cform,
.wm-rform {
  border: 1px solid var(--line-faint);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  color: var(--text-primary);
}

/* 空白态：现代行动卡，不再出现 BLANK ATLAS 花饰与古卷纸卡�?*/
.wm-blankcard {
  gap: 8px;
  max-width: min(420px, calc(100% - 48px));
  padding: 24px 28px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  background: var(--surface-card);
  box-shadow: var(--shadow-md);
  color: var(--text-secondary);
}
.wm-blankcard-over { color: var(--accent-500); font-size: var(--text-xs); font-weight: 650; letter-spacing: 0.12em; }
.wm-blankcard-title { color: var(--text-primary); font-family: inherit; font-size: var(--text-xl); font-weight: 650; letter-spacing: 0; }
.wm-blankcard-orn { display: none; }
.wm-blankcard-sub { color: var(--text-muted); font-size: var(--text-sm); line-height: 1.7; }

/* Depth/Motion：真�?Z 轴地形。交互层与背景分层，不做悬停倾斜�?*/
.depth-3d .world-map,
.depth-3d .leaflet-container { position: relative; z-index: 1; background: transparent; }
.world-terrain-scene {
  position: absolute;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
  /* 画布出画前的底色 = 远景海色（worldTerrainScene 的 THEME.seaEdge）：图集之外就是海；文件末尾按浅/深主题再覆盖。 */
  background: #d6e7ef;
}
.dark .world-terrain-scene { background: #020810; }
.world-terrain-canvas { position: absolute; inset: 0; }
.world-depth-scene {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  overflow: hidden;
  perspective: 1100px;
  background: radial-gradient(ellipse at 48% 38%, #fbfdff 0%, #edf2f7 58%, #e4ebf2 100%);
}
.world-depth-plane {
  position: absolute;
  left: 0;
  top: 0;
  /* 盒 = 图集边界的容器矩形：尺寸由 syncDepthCamera 按缩放级改写（900 / 450 单位 × 2^zoom），
     位移走 transform。警示：不要再按视口定尺寸（inset 负值）——那样地形不随缩放，标记会漂离地形。 */
  width: 900px;
  height: 450px;
  transform-style: preserve-3d;
  transform-origin: 0 0;
  transition: none;
  will-change: transform;
}
.world-depth-layer {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  transform-origin: 50% 50%;
}
.world-depth-layer path { vector-effect: non-scaling-stroke; }
.world-depth-light {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    linear-gradient(112deg, rgba(255,255,255,.52) 0%, transparent 42%, rgba(71,85,105,.07) 100%),
    linear-gradient(to bottom, transparent 60%, rgba(71,85,105,.1) 100%);
}
/* 画布只在做入场时透视，交互坐标始终回到标准平面�?*/
.world-map-wrap { transform-style: preserve-3d; animation: world-canvas-in 0.56s var(--ease-out); }
.world-map-wrap::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 480;
  pointer-events: none;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.7), inset 0 0 0 1px rgba(71,85,105,.055);
}
@keyframes world-canvas-in {
  from { opacity: 0; transform: translateY(10px); }
  to { opacity: 1; transform: translateY(0); }
}
.wm-toolbar { animation: map-controls-in 0.42s var(--ease-out) 0.12s both; }
@keyframes map-controls-in {
  from { opacity: 0; transform: translateZ(24px); }
  to { opacity: 1; transform: translateZ(0); }
}
.wm-blankcard { animation: blankcard-depth-in 0.46s var(--ease-out); }
@keyframes blankcard-depth-in {
  from { opacity: 0; transform: translate(-50%,-50%) perspective(900px) rotateX(8deg) translateZ(24px); }
  to { opacity: 1; transform: translate(-50%,-50%) perspective(900px) rotateX(0) translateZ(0); }
}
.wm-loc-ring,
.wm-node-head,
.wm-evt { transition: transform var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out); }
.wm-loc:hover .wm-loc-ring,
.wm-node:hover .wm-node-head,
.wm-evt:hover { box-shadow: var(--depth-2); }
@media (prefers-reduced-motion: reduce) {
  .world-map-wrap,
  .wm-toolbar,
  .wm-blankcard { animation: none; }
  .world-depth-plane { transition: none; }
}
.motion-low .world-map-wrap,
.motion-low .wm-toolbar,
.motion-low .wm-blankcard { animation: none; }
.motion-low .world-depth-plane { transition: none; }

/* ===== 2026-11-23 轻 2.5D 舆图与双主题材质 ===== */
.world-map {
  background-color: #e8eef1;
  background-image:
    linear-gradient(rgba(71, 96, 108, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(71, 96, 108, 0.045) 1px, transparent 1px),
    radial-gradient(ellipse at 46% 34%, rgba(255, 255, 255, 0.82), rgba(226, 235, 238, 0.24) 74%);
  background-size: 80px 80px, 80px 80px, auto;
}
.world-map .leaflet-container { background: #e8eef1; }
.world-depth-scene { background: radial-gradient(ellipse at 46% 34%, #fbfdfd 0%, #e8eff1 56%, #d7e2e7 100%); }
/* 地形平面不再外溢视口：尺寸随缩放级（见 .world-depth-plane 基规则），环境影由 drop-shadow 向外溢出。 */
.world-depth-light {
  background:
    linear-gradient(112deg, rgba(255,255,255,.58) 0%, transparent 44%, rgba(71,96,108,.06) 100%),
    linear-gradient(to bottom, transparent 62%, rgba(71,96,108,.08) 100%);
}
.wm-toolbar {
  left: 18px;
  bottom: 18px;
  z-index: 660;
  gap: 3px;
  padding: 5px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-veil);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  box-shadow: var(--hl-top), var(--shadow-md);
}
.wm-tool--text { width: auto; min-width: 34px; padding-inline: 9px; gap: 5px; }
.wm-tool--text span { font-size: var(--text-xs); white-space: nowrap; }
.wm-layer-backdrop { position: absolute; inset: 0; z-index: 630; }
.wm-layer-menu {
  position: absolute;
  left: 18px;
  bottom: 70px;
  z-index: 660;
  width: 292px;
  padding: 12px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-veil);
  backdrop-filter: blur(20px) saturate(120%);
  -webkit-backdrop-filter: blur(20px) saturate(120%);
  box-shadow: var(--hl-top), var(--shadow-lg);
  animation: wm-layer-menu-in var(--dur-2) var(--ease-out);
}
.wm-layer-title { margin-bottom: 9px; color: var(--text-secondary); font-size: var(--text-xs); font-weight: 650; }
.wm-layer-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 5px; }
.wm-layer-item {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  height: 34px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: var(--text-xs);
  cursor: pointer;
}
.wm-layer-item:hover { background: var(--state-hover); color: var(--text-primary); }
.wm-layer-item.on { border-color: color-mix(in srgb, var(--accent-500) 18%, transparent); background: var(--state-selected); color: var(--accent-600); }
.wm-layer-item:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.wm-camera-menu {
  position: absolute;
  left: 18px;
  bottom: 70px;
  z-index: 660;
  width: 252px;
  padding: 13px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-veil);
  box-shadow: var(--hl-top), var(--shadow-lg);
  animation: wm-layer-menu-in var(--dur-2) var(--ease-out);
}
.wm-camera-title,
.wm-camera-row,
.wm-camera-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.wm-camera-title { margin-bottom: 12px; color: var(--text-primary); font-size: var(--text-xs); font-weight: 650; }
.wm-camera-reset,
.wm-camera-actions button { padding: 3px 7px; border: 1px solid var(--line-faint); border-radius: 6px; background: transparent; color: var(--accent-600); font: inherit; cursor: pointer; }
.wm-camera-row { margin: 7px 0 3px; color: var(--text-secondary); font-size: var(--text-xs); }
.wm-camera-row output { min-width: 38px; text-align: right; font-variant-numeric: tabular-nums; }
.wm-camera-menu input[type='range'] { width: 100%; accent-color: var(--accent-500); }
.wm-camera-actions { margin-top: 12px; color: var(--text-muted); font-size: 10px; }
.camera-orbiting .world-map { cursor: grabbing; }
@keyframes wm-layer-menu-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
.wm-char-name,
.wm-loc-name { background: var(--surface-veil); box-shadow: var(--hl-top), var(--shadow-sm); }
.wm-blankcard { background: var(--surface-veil); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); box-shadow: var(--hl-top), var(--shadow-lg); }
@keyframes world-canvas-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }

/* P1 游标帧差分：只给新增/消失标记做过渡，Leaflet 定位 transform 不参与动画。 */
.wm-frame-enter { animation: wm-frame-enter 0.18s var(--ease-out) both; }
.wm-frame-exit {
  opacity: 0 !important;
  pointer-events: none !important;
  transition: opacity 0.18s ease-in !important;
}
@keyframes wm-frame-enter { from { opacity: 0; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  .wm-frame-enter { animation: none; }
  .wm-frame-exit { transition: none; }
}
.motion-low .wm-frame-enter { animation: none; }
.motion-low .wm-frame-exit { transition: none; }

/* 深色不是反色：抬高黑位，线稿与浮层各自保留材质层级。 */
.dark .world-map {
  background-color: #18232c;
  background-image:
    linear-gradient(rgba(147, 174, 190, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(147, 174, 190, 0.045) 1px, transparent 1px),
    radial-gradient(ellipse at 46% 34%, #263641, #151f28 76%);
  background-size: 80px 80px, 80px 80px, auto;
}
.dark .world-map .leaflet-container { background: #18232c; }
.dark .world-depth-scene { background: radial-gradient(ellipse at 46% 34%, #2a3b47 0%, #1b2934 58%, #121d26 100%); }
.dark .world-depth-layer path { stroke: #91a9b7 !important; }
.dark .world-map .leaflet-overlay-pane svg path { stroke: #91a9b7; }
.dark .world-depth-light { background: linear-gradient(112deg, rgba(255,255,255,.07), transparent 44%, rgba(0,0,0,.12)), linear-gradient(to bottom, transparent 62%, rgba(0,0,0,.16)); }
.dark .world-map-wrap::after { box-shadow: inset 0 1px 0 rgba(255,255,255,.06), inset 0 0 0 1px rgba(147,174,190,.06); }
@media (prefers-reduced-motion: reduce) {
  .wm-layer-menu { animation: none; }
}
.motion-low .wm-layer-menu { animation: none; }
.world-depth-layer path { stroke: #5f7886 !important; }
.world-depth-layer:last-child { filter: drop-shadow(0 12px 12px rgba(54, 77, 87, .14)); }
.dark .world-depth-layer path { stroke: #b0c2cc !important; }
.dark .world-depth-layer:last-child { filter: drop-shadow(0 14px 14px rgba(0, 0, 0, .32)); }
/* 深色背景不得覆盖背景地形：Leaflet 交互层在 2.5D 下必须始终透明。 */
.depth-3d .world-map,
.depth-3d .leaflet-container,
.dark .depth-3d .world-map,
.dark .depth-3d .leaflet-container { background: transparent; }

/* ===== 2026-11-23 P2 地形材质：恢复陆地/海域层级，而不是继续加白雾 ===== */
.world-depth-scene {
  background: radial-gradient(ellipse at 44% 32%, #f2f6f5 0%, #dfe8ea 52%, #c7d5da 100%);
}
.world-depth-light {
  background:
    linear-gradient(112deg, rgba(255,255,255,.36) 0%, transparent 42%, rgba(71,96,108,.055) 100%),
    linear-gradient(to bottom, transparent 64%, rgba(71,96,108,.1) 100%);
}
/* 第一层为经纬网，第二层为赤道；赤道实线在三层叠加后会变成突兀分割线。 */
.world-depth-layer > path:first-of-type { opacity: .38; }
.world-depth-layer > path:nth-of-type(2) { display: none; }
/* 单层主地形保留陆地填充，纵深由接触影而非重复线稿承担。 */
.world-depth-layer > g:first-of-type { fill: transparent !important; }
.world-depth-layer { color: #8299a4; }
.world-depth-layer:last-of-type > g:first-of-type { fill: url(#atlas-land-relief) !important; }
.world-depth-layer:last-of-type { filter: drop-shadow(0 13px 11px rgba(49, 74, 84, .22)); }
.world-depth-scene::after {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: .026;
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 180 180' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.82' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='.72'/%3E%3C/svg%3E");
}
.dark .world-depth-scene { background: radial-gradient(ellipse at 46% 34%, #2a3b47 0%, #1b2934 58%, #121d26 100%); }
.dark .world-depth-layer { color: #b0c2cc; }
.dark .world-depth-layer:last-of-type > g:first-of-type { fill: url(#atlas-land-relief) !important; }
.dark .world-depth-layer:last-of-type { filter: drop-shadow(0 14px 14px rgba(0, 0, 0, .34)); }

.wm-sync-chip {
  position: absolute;
  top: 74px;
  left: 50%;
  z-index: 640;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 11px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: color-mix(in srgb, var(--surface-veil) 88%, transparent);
  color: var(--text-muted);
  box-shadow: var(--hl-top), var(--shadow-sm);
  font-size: var(--text-xs);
  pointer-events: none;
  transform: translateX(-50%);
  white-space: nowrap;
}
.wm-sync-chip > span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--info);
  box-shadow: 0 0 8px color-mix(in srgb, var(--info) 55%, transparent);
}
@media (max-width: 900px) {
  .wm-sync-chip { display: none; }
}
/* （右上角图注 .wm-map-caption 已于 2026-11-23 退役：时间并入「此刻」片，地形档位工具条里已有） */

/* 标记不再漂在地图上：统一近实色小底板、弱边与接触影。 */
.wm-loc-name,
.wm-char-name {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 6px 9px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: color-mix(in srgb, var(--surface-card) 94%, transparent);
  color: var(--text-primary);
  box-shadow: var(--hl-top), 0 5px 16px rgba(42, 62, 72, .15);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  letter-spacing: 0;
}
.wm-loc-name strong,
.wm-char-name strong { font-size: var(--text-xs); font-weight: 650; line-height: 1.25; }
.wm-loc-name small,
.wm-char-name small { color: var(--text-muted); font-size: 9px; line-height: 1.25; letter-spacing: .04em; }
.wm-node { position: relative; }
.wm-node--character .wm-char-name { position: absolute; right: 16px; top: 0; margin-top: 0; }
.wm-loc-ring,
.wm-node-head {
  border-color: var(--surface-card);
  box-shadow: 0 2px 7px rgba(36, 54, 63, .3);
}
.wm-loc-ring { background: var(--surface-card); }
/* 事件点：抬到落点上方并以细针指向落点——人物/地点占「这里」，事件是「这里发生的事」；
 * 原 11px 实心大环与人物点同点叠放，谁也认不出谁。人物（zOffset 500）仍压在事件（200）之上。 */
.wm-evt {
  top: 0;
  width: 9px;
  height: 9px;
  transform: translate(-4.5px, -22px);
  border: 2px solid var(--surface-card);
  border-radius: 50%;
  background: var(--c, var(--text-muted));
  box-shadow: 0 1px 4px rgba(42, 62, 72, .28);
}
.wm-evt::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 100%;
  width: 1.5px;
  height: 9px;
  margin-left: -0.75px;
  border-radius: 1px;
  background: color-mix(in srgb, var(--c, var(--text-muted)) 70%, transparent);
}
.wm-evt::before { content: ''; position: absolute; inset: -6px -7px 4px; } /* 加大命中区（含针脚） */
/* 核心角色（重要度 ≥ 7）：外环用角色自己的颜色——原金色环 + 金描边把主角画成一个橙团，
 * 和事件撞色（视觉复核放大后才认出来：套在林尘外面的不是事件点，是星环）。 */
.wm-char--star .wm-char-head,
.wm-char--star .wm-node-head {
  border-color: var(--surface-card);
  box-shadow: 0 0 0 2px var(--c), 0 2px 7px rgba(36, 54, 63, .3);
}
.wm-char--star .wm-char-head::after,
.wm-char--star .wm-node-head::after {
  content: '';
  position: absolute;
  inset: -7px;
  width: auto;
  height: auto;
  border-radius: 9999px;
  border: 1.5px solid color-mix(in srgb, var(--c) 60%, transparent);
}

/* ===== 2026-11-23 标记不吃全局 transform 过渡（滚轮缩放「浮标漂移」的另一半） =====
 * Leaflet 标记图标带 role="button"，会命中全局微交互 `:where(button, [role='button'])` 的
 * 0.12s transform 过渡：凡在 Leaflet 缩放动画之外重定位标记（flyTo 逐帧、动画收尾的 update()），
 * 标记都会被拖出一段滑行，与瞬时到位的地形错开。这里摘掉 transform 过渡。
 * ⚠ 特异性必须低于 Leaflet 的 `.leaflet-zoom-anim .leaflet-zoom-animated`（0,2,0）：
 *   用 :where(.world-map) 压到 (0,1,1)，缩放动画期间仍由 Leaflet 的 0.25s 同曲线接管，
 *   标记与地形平面同曲线同时长插值。写成 `.world-map .leaflet-marker-icon` 会反超 Leaflet，标记在动画起步就跳到终点。 */
:where(.world-map) .leaflet-marker-icon {
  transition-property: color, background-color, border-color, box-shadow, opacity;
}

/* ===== 2026-11-23 主舞台聚焦环内嵌 =====
 * 画布通铺整列且带 tabindex（Leaflet 键盘平移）：全局 :focus-visible 的外扩 2px 轮廓
 * 三边被工作壳盖住，只在底缘露出一条来历不明的蓝线。警示：改回外扩轮廓即复发；
 * 键盘可达性不牺牲——内嵌细环仍清楚标出「此刻键盘平移的是地图」。 */
.world-map.leaflet-container:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: -2px;
}

/* ===== 2026-11-23 工具条合一：图例并入尾部 + 地形分段 =====
 * 地图左下原本是两枚漂浮件（「图例」签 + 工具条），合成一条；
 * 2.5D / 平面并列可见，当前档位一眼可读。图例弹层仍走 hover / focus-within。 */
.wm-tool--seg + .wm-tool--seg { margin-left: -2px; }
.wm-toolbar .wm-legend {
  position: relative;
  left: auto;
  bottom: auto;
  z-index: auto;
  width: auto;
  min-width: 34px;
  padding-inline: 9px;
  gap: 5px;
}
.wm-toolbar .wm-legend-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 0;
  border: 0;
  border-radius: inherit;
  background: transparent;
  box-shadow: none;
  color: inherit;
  font-size: var(--text-xs);
  letter-spacing: 0;
  text-indent: 0;
  cursor: pointer;
}
.wm-toolbar .wm-legend-tag:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.wm-toolbar .wm-legend-pop {
  left: 0;
  bottom: calc(100% + 4px);
  width: 236px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-float);
  box-shadow: var(--shadow-lg);
}
/* 悬停桥：弹层与触发签之间留一段透明过渡，指针上移不丢 hover */
.wm-toolbar .wm-legend-pop::before {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -6px;
  height: 6px;
}
.wm-toolbar .wm-legend-row { color: var(--text-secondary); }
.wm-toolbar .wm-legend-row kbd {
  color: var(--text-primary);
  border: 1px solid var(--line-strong);
  border-bottom-width: 2px;
  border-radius: var(--radius-xs);
  background: var(--state-hover);
}

/* ===== 2026-11-23 重设计：雕塑地形填充 + 现实地理装饰默认退场 =====
 * 陆地填 scripts/make_terrain_relief.py 生成的晕渲（SVG pattern，与舆图同投影）；
 * 深色用石墨冷光那张，关掉浮雕退回平涂渐变。后写者胜：顺序即优先级。
 * 海岸线描边与陆地接触影照旧压在浮雕上。 */
.dark .world-depth-layer:last-of-type > g:first-of-type { fill: url(#atlas-land-relief-dark) !important; }
.no-relief .world-depth-layer:last-of-type > g:first-of-type { fill: url(#atlas-land-flat) !important; }
/* 现实国界 / 山地符号 / 南方大陆虚影 / 浪花：tagRealGeo 打的类，默认退场，图层菜单可找回 */
.world-depth-layer .wm-real-geo,
.world-map-wrap .leaflet-overlay-pane .wm-real-geo { display: none; }
.show-real-geo .world-depth-layer .wm-real-geo,
.show-real-geo .leaflet-overlay-pane .wm-real-geo { display: inline; }
.wm-layer-title--sub { margin-top: 10px; }

/* ===== 2026-11-23 重设计：此刻在场条 / 空态行动卡 ===== */
/* 在场条复用原状态片的位置与材质，但可点：一枚人物一枚片，点一下飞过去 */
.wm-sync-chip.wm-onstage { pointer-events: auto; gap: 6px; padding: 5px 6px 5px 11px; }
.wm-sync-chip.wm-onstage > .wm-onstage-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: auto;
  height: auto;
  margin-right: 2px;
  border-radius: 0;
  background: none;
  box-shadow: none;
}
.wm-onstage-label > i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--info);
  box-shadow: 0 0 8px color-mix(in srgb, var(--info) 55%, transparent);
}
.wm-onstage-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  max-width: 15em;
  padding: 3px 9px;
  overflow: hidden;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-primary);
  font-family: inherit;
  font-size: var(--text-xs);
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.wm-onstage-chip small {
  overflow: hidden;
  color: var(--text-muted);
  font-weight: 400;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.wm-onstage-chip:hover { border-color: var(--accent-500); background: var(--state-hover); }
.wm-onstage-chip:focus-visible { outline: none; box-shadow: var(--ring-soft); }

/* 空态行动卡：两个能点的第一步（卡面本身才拦指针，卡外照常是地图） */
.wm-blankcard { pointer-events: auto; }
.wm-blankcard-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
.wm-blankcard-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: var(--text-sm);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.wm-blankcard-btn:hover { border-color: var(--accent-500); background: var(--state-hover); color: var(--accent-600); }
.wm-blankcard-btn:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.wm-blankcard-btn--primary { border-color: var(--accent-600); background: var(--accent-500); color: var(--accent-contrast); }
.wm-blankcard-btn--primary:hover { border-color: var(--accent-600); background: var(--accent-600); color: var(--accent-contrast); }

/* 名签碰撞避让：放不下的名签降为点；悬停该点时临时显出（规则见 engine/labelDeclutter.ts） */
.wm-label-hidden .wm-loc-name,
.wm-label-hidden .wm-char-name { display: none; }
/* ===== 2026-11-23 视觉复核（用户：先看视觉）=====
 * 地形重调后底衬已是柔和瓷白；线稿与名签要相应减重，否则像铁丝网压在石膏上、贴纸贴在地图上。 */
/* 海岸线/河流：提亮降硬（原 #5f7886 偏重），仍读得出岸线 */
.world-depth-layer path { stroke: #8ea2ad !important; }
.world-depth-layer > path:first-of-type { opacity: .3; } /* 经纬网再淡一档 */
.dark .world-depth-layer path { stroke: #9fb3bf !important; }
/* 名签：近实色但略透、浅边、接触影替投影——留白呼吸感 */
.wm-loc-name,
.wm-char-name {
  padding: 5px 10px;
  border: 1px solid color-mix(in srgb, var(--line-faint) 70%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--surface-card) 90%, transparent);
  box-shadow: 0 1px 2px rgba(42, 62, 72, .08), 0 4px 12px rgba(42, 62, 72, .07);
}
.wm-loc-name strong,
.wm-char-name strong { font-size: var(--text-xs); font-weight: 600; letter-spacing: .01em; }
.wm-loc-name small,
.wm-char-name small { color: color-mix(in srgb, var(--text-muted) 88%, transparent); font-size: 10px; letter-spacing: .02em; }
/* 在场条：去掉「胶囊套胶囊」——人物名只留文字与悬停底，分隔靠间距 */
.wm-sync-chip.wm-onstage { padding: 5px 8px 5px 11px; gap: 2px; }
.wm-onstage-chip { border-color: transparent; background: transparent; padding: 3px 8px; }
.wm-onstage-chip + .wm-onstage-chip { border-left: 1px solid var(--line-faint); border-radius: 0 var(--radius-pill) var(--radius-pill) 0; }
.wm-onstage-chip:hover { border-color: var(--line-faint); background: var(--state-hover); }
/* 名签碰撞避让的另一半：被避让的名签悬停时临时显出（排在避让规则之后，后者写在前） */
.leaflet-marker-icon:hover .wm-loc-name,
.leaflet-marker-icon:hover .wm-char-name { display: flex; }

/* ===== 2026-11-23 整页方案落地：「此刻」片（时间 + 在场）=====
 * 顶部只剩索引片与此刻片两枚，同一种仪器片材质：高 32、圆角 999、瓷白 92%、浅边、接触影。 */
.wm-sync-chip.wm-onstage { height: 32px; gap: 6px; padding: 0 8px 0 12px; font-size: 13px; }
.wm-sync-chip.wm-onstage > .wm-onstage-label { gap: 7px; margin-right: 0; }
.wm-onstage-label > b {
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 600;
  letter-spacing: .01em;
  font-variant-numeric: tabular-nums;
}
.wm-onstage-sep { width: 1px; height: 14px; background: var(--line-faint); }
.wm-onstage-word { color: var(--text-muted); font-size: 12px; }
/* 旧规则「.wm-sync-chip > span」会把片内每个 span 画成 5px 蓝点——分隔线与「在场」二字必须显式摘掉 */
.wm-sync-chip.wm-onstage > .wm-onstage-sep {
  width: 1px;
  height: 14px;
  flex: none;
  border-radius: 0;
  background: var(--line-faint);
  box-shadow: none;
}
.wm-sync-chip.wm-onstage > .wm-onstage-word {
  width: auto;
  height: auto;
  border-radius: 0;
  background: none;
  box-shadow: none;
  white-space: nowrap;
}
.wm-onstage-chip {
  font-size: 12px;
  background: color-mix(in srgb, var(--accent-500) 9%, transparent);
  color: var(--accent-600);
}
.wm-onstage-chip small { color: var(--text-muted); }
.wm-onstage-chip + .wm-onstage-chip { border-left: 0; border-radius: var(--radius-pill); }
.wm-onstage-more { color: var(--text-muted); }

/* ===== 2026-11-23 用户截图：「这里挤在一起了」——地形分段钮 2.5D / 平面 =====
 * 原规则给第二枚 -2px 负边距（想让两枚连体），加上工具条 3px 间距只剩 1px，
 * 选中底色直接顶到邻钮的地球图标上。改为正间距：两枚之间留出呼吸，选中底色不再碰邻钮。 */
.wm-tool--seg + .wm-tool--seg { margin-left: 2px; }
.wm-toolbar .wm-tool--seg { padding-inline: 8px; gap: 5px; }
/* 根因（量测所得）：作用域规则 `.wm-tool[data-v] { width: 30px }` 优先级高于 `.wm-tool--text { width: auto }`，
 * 带文字的按钮宽度被卡在 30px（再被 min-width 抬到 34px），图标 + 文字溢出盒子压到邻钮上。
 * 用同等优先级、写在后面的规则盖掉：文字钮按内容定宽、不许收缩；容器按内容定宽。 */
.wm-toolbar { width: max-content; max-width: calc(100% - 28px); }
.wm-toolbar .wm-tool--text { width: auto; flex: none; }

/* ===== ChangeSet 未入账空间虚影：蓝色=预演，暖金仍只属于正式事件语义 ===== */
.wm-preview-icon { overflow: visible !important; }
.wm-preview-pin,
.wm-preview-entity,
.wm-preview-destination,
.wm-preview-event {
  position: absolute;
  left: 0;
  top: 0;
  display: grid;
  grid-template-columns: 12px auto;
  column-gap: 6px;
  min-width: max-content;
  padding: 6px 9px;
  border: 1px dashed color-mix(in srgb, var(--accent-500) 68%, transparent);
  border-radius: 10px;
  color: var(--accent-600);
  background: color-mix(in srgb, var(--surface-card) 91%, transparent);
  box-shadow: 0 3px 14px rgba(37, 99, 235, .14);
  transform: translate(8px, -50%);
  pointer-events: none;
}
.wm-preview-pin > i,
.wm-preview-entity > i,
.wm-preview-destination > i,
.wm-preview-event > i {
  grid-row: 1 / 3;
  align-self: center;
  width: 10px;
  height: 10px;
  border: 2px solid currentColor;
  border-radius: 50%;
  background: color-mix(in srgb, var(--accent-500) 18%, transparent);
}
.wm-preview-pin b,
.wm-preview-entity b,
.wm-preview-destination b,
.wm-preview-event b { font-size: 12px; line-height: 1.3; font-weight: 650; }
.wm-preview-pin small,
.wm-preview-entity small,
.wm-preview-destination small,
.wm-preview-event small { font-size: 10px; line-height: 1.35; color: var(--text-muted); }
.wm-preview-event { color: var(--c, var(--accent-600)); }
.wm-preview-event > i { border-color: var(--c, var(--accent-500)); background: var(--c, var(--accent-500)); }
/* 让位给真实名签（人物置左、地点置右，均垂直居中）：人物虚影左上、终点右上、地点虚影与事件右下 */
.wm-preview-entity { transform: translate(calc(-100% - 10px), calc(-100% - 10px)); }
.wm-preview-destination { transform: translate(10px, calc(-100% - 12px)); }
.wm-preview-pin,
.wm-preview-event { transform: translate(10px, 14px); }
.wm-preview-path--flow { animation: wm-preview-flow 900ms linear infinite; }
@keyframes wm-preview-flow { to { stroke-dashoffset: -17; } }
.preview-after .wm-preview-pin,
.preview-after .wm-preview-entity,
.preview-after .wm-preview-destination,
.preview-after .wm-preview-event { border-style: solid; background: var(--surface-card); }
.preview-after .wm-preview-path { stroke-dasharray: none; animation: none; }
.motion-low .wm-preview-path--flow { animation: none; }
@media (prefers-reduced-motion: reduce) {
  .wm-preview-path--flow { animation: none; }
}

/* ===== 2026-11-24 手绘世界地图（用户拍板：放弃复刻设计稿，重做一版）=====
 * 方向：像奇幻小说扉页——陆地是干净的浅色色块，一道柔和描边，海岸外一圈淡晕；
 * 海面平静；经纬线若有若无。没有地形皱褶、没有真实海岸细节：故事在哪里，重点就在哪里。
 * 只命中 .wm-hand-atlas（makeBlankAtlasEl 打的类），不碰其它线稿。
 * ⚠ 生成物里 4 组 <g> 依次为：海岸线（= 陆地多边形）/ 湖泊 / 河流 / 国界。 */
/* ===== 2026-11-24 柔（第三版，调研驱动）=====
 * 依据 docs/design/world-redesign/research-softness-2026-11-24.md 三条结构性规则：
 *   ① 几何已简化（make_blank_atlas.py：碎屑过滤 + Chaikin 切角，中位转角 79.5°→12.5°）
 *   ② 去描边：海陆交界只靠面色明度差，不再「描」一条线（Mapbox Basic 无 stroke）
 *   ③ 同色系低饱和：陆地与海面都走灰调只差明度，不要「暖白撞冷蓝」的色相对撞 */
.world-map-wrap:not(.depth-3d) .world-map {
  background: radial-gradient(ellipse 120% 90% at 46% 38%, #e4ecee 0%, #dde5e8 50%, #d3dde2 100%);
}
.world-map-wrap:not(.depth-3d) .world-map .leaflet-container { background: transparent; }
.dark .world-map-wrap:not(.depth-3d) .world-map {
  background: radial-gradient(ellipse 120% 90% at 46% 38%, #1f2d37 0%, #192530 52%, #131d26 100%);
}
.dark .world-map-wrap:not(.depth-3d) .world-map .leaflet-container { background: transparent; }

/* 陆地 = 海岸线那组 <g>：极低饱和暖灰白，比海面亮约 8 L*，无描边。
 * 内阴影只留一点暗示（flood-opacity .42→.18，σ 更大更散），几何已柔，不再靠它遮锯齿。 */
.wm-hand-atlas > g:first-of-type {
  fill: #eeedea !important;
  stroke: none !important;
  stroke-width: 0 !important;
  filter: url(#wm-hand-relief) !important;
}
.wm-hand-atlas > g:first-of-type > path { stroke: none !important; }
.dark .wm-hand-atlas > g:first-of-type {
  fill: #2c3b46 !important;
  stroke: none !important;
  filter: url(#wm-hand-relief-dark) !important;
}
.dark .wm-hand-atlas > g:first-of-type > path { stroke: none !important; stroke-width: 0 !important; }

/* 经纬网：几乎看不见——只暗示「这是一张图」。首版方格比国界还显眼，像方格纸。 */
.wm-hand-atlas > path:first-of-type {
  stroke: rgba(71, 96, 108, 0.06) !important;
  stroke-width: 0.6 !important;
  stroke-dasharray: 1 16 !important;
  opacity: 1 !important;
}
.dark .wm-hand-atlas > path:first-of-type { stroke: rgba(159, 183, 191, 0.05) !important; }

/* 湖泊 / 河流（第 2、3 组）：Mapbox 河流 0.5px 极淡——读得出但不抢戏 */
.wm-hand-atlas > g:nth-of-type(2),
.wm-hand-atlas > g:nth-of-type(3) {
  stroke: rgba(125, 156, 172, 0.3) !important;
  stroke-width: 0.6 !important;
  filter: none !important;
}
.dark .wm-hand-atlas > g:nth-of-type(2),
.dark .wm-hand-atlas > g:nth-of-type(3) { stroke: rgba(125, 156, 172, 0.28) !important; }
/* ⚠ 深色下旧规则 `.dark .world-map .leaflet-overlay-pane svg path` 特异性更高，会把湖泊/河流/国界
 * 的子 path 压成亮白铁丝网（去掉陆地描边后它又冒出来了）。必须直接命中子 path 压回。 */
.dark .wm-hand-atlas > g:nth-of-type(2) > path,
.dark .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(125, 156, 172, 0.28) !important; }
.dark .wm-hand-atlas > g:nth-of-type(4) > path { stroke: rgba(125, 156, 172, 0.22) !important; }
/* 探针实测（probe-strokes.cjs）：赤道已被正则删除，手绘 svg 的顶层 path 实际序号是
 *   1 = 经纬网   2 = 南方大陆虚影   3 = 浪花。
 * 南方大陆虚影与浪花被旧规则压成不透明亮线 rgb(145,169,183)，本属现实地理装饰——手绘档直接退场。
 * 经纬网 alpha .05 的长连续线在深底上仍会读成一道横贯全图的亮线——深色下隐藏（浅色下保留，几乎看不见）。 */
.wm-hand-atlas > path:nth-of-type(2),
.wm-hand-atlas > path:nth-of-type(3) { display: none !important; }
.dark .wm-hand-atlas > path:nth-of-type(1) { display: none !important; }

/* ===== 2026-11-24 立体档 = 线稿 + 3D 起伏叠加（用户拍板）=====
 * 矢量层在深度模式下也保留，但换成「透明线稿」：陆地不填色（3D 起伏透出来），
 * 海岸线/河流/国界是清晰的线。此前深度模式删掉矢量层，3D 版从来没有线条——所以「糊成一团」。 */
.depth-3d .wm-hand-atlas > g:first-of-type {
  fill: none !important;
  stroke: rgba(72, 104, 124, 0.72) !important;
  stroke-width: 0.7 !important;
  stroke-linejoin: round !important;
  filter: none !important;
  pointer-events: none !important;
}
.depth-3d .wm-hand-atlas > g:first-of-type > path { stroke: rgba(72, 104, 124, 0.72) !important; }
.depth-3d .wm-hand-atlas > g:nth-of-type(2) > path,
.depth-3d .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(74, 118, 142, 0.6) !important; stroke-width: 0.6 !important; }
.depth-3d .wm-hand-atlas > g:nth-of-type(4) > path { stroke: rgba(95, 125, 144, 0.35) !important; stroke-width: 0.5 !important; }
.dark .depth-3d .wm-hand-atlas > g:first-of-type { fill: none !important; stroke: rgba(143, 176, 196, 0.6) !important; filter: none !important; }
.dark .depth-3d .wm-hand-atlas > g:first-of-type > path { stroke: rgba(143, 176, 196, 0.6) !important; }
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(2) > path,
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(143, 176, 196, 0.5) !important; }
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(4) > path { stroke: rgba(143, 176, 196, 0.3) !important; }
/* 立体档的经纬网：3D 海面已有自己的极淡网格，矢量经纬网退场避免叠成方格纸 */
.depth-3d .wm-hand-atlas > path:nth-of-type(1) { display: none !important; }
/* 线稿层不得抢交互：点击/拖拽全部落到 Leaflet 交互层 */
.depth-3d .leaflet-overlay-pane { pointer-events: none; }

/* ===== 2026-11-24 清透全息地图 =====
 * 只改材质与呈现：投影、坐标、循环副本、缩放同步与 Leaflet 事件全部保持原样。
 * 清晰来自单层锐线，光色只做语义强调；地图控件不启用 backdrop-filter，保拖动帧率。 */
.world-terrain-scene { background: #d6e7ef; }
.dark .world-terrain-scene { background: #020810; }
.world-map-wrap::after {
  box-shadow: inset 0 0 0 1px var(--holo-line), inset 0 1px 0 var(--holo-topline);
}
.depth-3d .wm-hand-atlas > g:first-of-type {
  fill: none !important;
  stroke: rgba(154, 241, 255, .82) !important;
  stroke-width: .75px !important;
  filter: none !important;
}
.depth-3d .wm-hand-atlas > g:first-of-type > path { stroke: rgba(154, 241, 255, .82) !important; }
.depth-3d .wm-hand-atlas > g:nth-of-type(2) > path,
.depth-3d .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(31, 145, 181, .62) !important; stroke-width: .65px !important; }
.depth-3d .wm-hand-atlas > g:nth-of-type(4) > path { stroke: rgba(50, 135, 166, .36) !important; }
.dark .depth-3d .wm-hand-atlas > g:first-of-type { fill: none !important; stroke: rgba(107, 224, 243, .74) !important; filter: none !important; }
.dark .depth-3d .wm-hand-atlas > g:first-of-type > path { stroke: rgba(107, 224, 243, .74) !important; }
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(2) > path,
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(96, 201, 226, .6) !important; }
.dark .depth-3d .wm-hand-atlas > g:nth-of-type(4) > path { stroke: rgba(103, 182, 210, .36) !important; }

/* 2D 也是数字全息地图，不回退旧纸面手绘；底色随主题——浅色是冰蓝，深色才是深海。 */
.world-map-wrap:not(.depth-3d) .world-map {
  background-color: #d3e6ee;
  background-image:
    radial-gradient(ellipse at 44% 34%, rgba(255, 255, 255, .75), transparent 62%),
    linear-gradient(135deg, #e2eff5 0%, #c5dbe6 100%);
}
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:first-of-type {
  fill: url(#atlas-holo-grid) !important;
  stroke: rgba(47, 128, 152, .8) !important;
  stroke-width: .8px !important;
  filter: none !important;
}
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:first-of-type > path { stroke: rgba(47, 128, 152, .8) !important; }
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > path:first-of-type { stroke: rgba(79, 130, 153, .12) !important; }
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(2),
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(3),
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(2) > path,
.world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(64, 142, 168, .55) !important; }
.dark .world-map-wrap:not(.depth-3d) .world-map {
  background-color: #04111f;
  background-image:
    radial-gradient(ellipse at 44% 34%, rgba(29, 81, 110, .3), transparent 62%),
    linear-gradient(135deg, #04111f 0%, #020810 100%);
}
.dark .world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:first-of-type {
  fill: url(#atlas-holo-grid-dark) !important;
  stroke: rgba(107, 224, 243, .78) !important;
  filter: none !important;
}
.dark .world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:first-of-type > path { stroke: rgba(107, 224, 243, .78) !important; }
.dark .world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(2) > path,
.dark .world-map-wrap:not(.depth-3d) .wm-hand-atlas > g:nth-of-type(3) > path { stroke: rgba(96, 201, 226, .55) !important; }

/* 「此刻」是一枚带时间光标的玻璃读数器。 */
.wm-sync-chip.wm-onstage {
  top: 80px;
  height: 44px;
  gap: 7px;
  padding: 0 9px 0 12px;
  border: 1px solid var(--holo-line);
  border-radius: 13px;
  background: var(--holo-panel-strong);
  color: var(--holo-text);
  box-shadow: var(--holo-shadow-soft);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.wm-onstage-label > i {
  width: 7px;
  height: 7px;
  border: 1px solid color-mix(in srgb, var(--holo-accent-bright) 72%, white);
  border-radius: 2px;
  background: var(--holo-accent-bright);
  box-shadow: 0 0 12px color-mix(in srgb, var(--holo-accent) 60%, transparent);
  transform: rotate(45deg);
}
.wm-onstage-label > b { color: var(--holo-text); font-size: 14px; font-weight: 650; }
.wm-onstage-word { color: var(--holo-muted); font-size: var(--text-xs); }
.wm-sync-chip.wm-onstage > .wm-onstage-sep { height: 18px; background: var(--holo-line); }
.wm-onstage-chip {
  min-height: 28px;
  padding: 3px 8px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: color-mix(in srgb, var(--holo-accent) 9%, transparent);
  color: var(--holo-accent-strong);
  font-size: var(--text-xs);
}
.wm-onstage-chip:hover { border-color: var(--holo-line-strong); background: color-mix(in srgb, var(--holo-accent) 14%, transparent); }

/* 故事名签随地图舞台走（2026-11-25 用户：「Light 主题下颜色太深」）：
   浅色主题是瓷白磨砂片压在冰蓝海上，深色主题才回到紧凑深底高对比。两套都不再压一张大白卡。 */
.wm-loc-name,
.wm-char-name {
  gap: 1px;
  padding: 5px 9px 5px 10px;
  border: 1px solid rgba(71, 125, 160, .26);
  border-left: 2px solid var(--holo-accent-bright);
  border-radius: 7px;
  background: rgba(252, 253, 254, .9);
  color: #1f3a4a;
  box-shadow: 0 7px 20px rgba(30, 60, 80, .14), inset 0 1px 0 rgba(255, 255, 255, .9);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.wm-loc-name { border-left-color: #7fa6b8; }
.wm-loc-name strong,
.wm-char-name strong { color: #1f3a4a; font-size: var(--text-xs); font-weight: 650; letter-spacing: 0; }
.wm-loc-name small,
.wm-char-name small { color: #56758a; font-size: var(--text-xs); line-height: 1.35; letter-spacing: 0; }
/* 深色主题：地图是深海舞台，名签回到深底高对比。 */
.dark .wm-loc-name,
.dark .wm-char-name {
  border-color: rgba(155, 203, 220, .24);
  background: rgba(8, 24, 36, .9);
  color: #eff9fc;
  box-shadow: 0 7px 20px rgba(0, 7, 15, .34), inset 0 1px 0 rgba(224, 247, 255, .08);
}
.dark .wm-loc-name { border-left-color: #c5d4dc; }
.dark .wm-loc-name strong,
.dark .wm-char-name strong { color: #eff9fc; }
.dark .wm-loc-name small,
.dark .wm-char-name small { color: #a7c3d0; }
.wm-loc-ring { background: #ffffff; border-color: #3f7f99; box-shadow: 0 0 0 1px rgba(255, 255, 255, .92), 0 0 12px rgba(7, 157, 202, .35); }
.wm-node-head { border-color: #ffffff; box-shadow: 0 0 0 2px rgba(252, 253, 254, .95), 0 0 16px color-mix(in srgb, var(--c) 58%, transparent); }
.dark .wm-loc-ring { background: #d7e7ed; border-color: #071b2d; box-shadow: 0 0 0 1px rgba(213, 238, 247, .7), 0 0 12px rgba(112, 213, 236, .35); }
.dark .wm-node-head { border-color: #e7fbff; box-shadow: 0 0 0 2px rgba(7, 27, 45, .85), 0 0 16px color-mix(in srgb, var(--c) 58%, transparent); }
.wm-node--character .wm-node-head::before {
  content: '';
  position: absolute;
  inset: -6px;
  border: 1px solid color-mix(in srgb, var(--c) 36%, transparent);
  border-radius: 50%;
  pointer-events: none;
}
.wm-char--star .wm-char-head,
.wm-char--star .wm-node-head {
  border-color: #f3fdff;
  box-shadow: 0 0 0 2px var(--c), 0 0 18px color-mix(in srgb, var(--c) 62%, transparent);
}
.wm-evt {
  border-color: #fff4dc;
  box-shadow: 0 0 0 2px rgba(252, 253, 254, .95), 0 0 14px color-mix(in srgb, var(--c, var(--text-muted)) 68%, transparent);
}
.wm-evt::after { background: color-mix(in srgb, var(--c, var(--text-muted)) 82%, transparent); }
.dark .wm-evt { box-shadow: 0 0 0 2px rgba(7, 27, 45, .82), 0 0 14px color-mix(in srgb, var(--c, var(--text-muted)) 68%, transparent); }
path.wm-track-flow { stroke: var(--holo-accent); }

/* 左下控制轨与弹层共用玻璃语言，但不引入额外滤镜开销。 */
.wm-toolbar {
  left: 16px;
  bottom: 16px;
  gap: 4px;
  width: max-content;
  max-width: calc(100% - 32px);
  padding: 6px;
  border: 1px solid var(--holo-line);
  border-radius: 14px;
  background: var(--holo-panel-strong);
  box-shadow: var(--holo-shadow-soft);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.wm-tool {
  width: 32px;
  height: 32px;
  border: 1px solid transparent;
  border-radius: 9px;
  color: var(--holo-muted);
}
.wm-toolbar .wm-tool--text { width: auto; min-width: 34px; flex: none; padding-inline: 9px; }
.wm-tool--seg + .wm-tool--seg { margin-left: 0; }
.wm-toolbar .wm-tool--seg { min-width: 44px; padding-inline: 9px; }
.wm-tool:hover { border-color: var(--holo-line); background: var(--holo-panel-soft); color: var(--holo-text); }
.wm-tool.on {
  border-color: var(--holo-line-strong);
  background: color-mix(in srgb, var(--holo-accent) 13%, var(--holo-panel-strong));
  color: var(--holo-accent-strong);
  box-shadow: inset 0 0 12px color-mix(in srgb, var(--holo-accent) 8%, transparent);
}
.wm-tool:focus-visible { outline: 2px solid var(--holo-accent-bright); outline-offset: 1px; }
.wm-tool-sep { width: 1px; height: 20px; margin: 6px 2px; background: var(--holo-line); }
.wm-toolbar .wm-legend { min-width: 0; padding-inline: 8px; }
.wm-toolbar .wm-legend-tag { color: inherit; }
.wm-toolbar .wm-legend-pop,
.wm-layer-menu,
.wm-camera-menu,
.wm-editbar,
.wm-ctx,
.wm-cform,
.wm-rform {
  border: 1px solid var(--holo-line-strong);
  border-radius: 13px;
  background: var(--holo-panel-strong);
  color: var(--holo-text);
  box-shadow: var(--holo-shadow);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}
.wm-layer-menu { left: 16px; bottom: 72px; padding: 13px; }
.wm-layer-title { color: var(--holo-accent-strong); font-size: var(--text-xs); }
.wm-layer-item { border-radius: 8px; color: var(--holo-muted); }
.wm-layer-item:hover { background: var(--holo-panel-soft); color: var(--holo-text); }
.wm-layer-item.on { border-color: var(--holo-line); background: color-mix(in srgb, var(--holo-accent) 12%, transparent); color: var(--holo-accent-strong); }
.wm-toolbar .wm-legend-row { color: var(--holo-text-secondary); }
.wm-toolbar .wm-legend-row kbd { border-color: var(--holo-line); background: var(--holo-panel-soft); color: var(--holo-text); }
.wm-scalebar,
.wm-calib-hint {
  border: 1px solid var(--holo-line);
  border-radius: 9px;
  background: var(--holo-panel-strong);
  color: var(--holo-muted);
  box-shadow: var(--holo-shadow-soft);
}

/* 空态与预演入口仍由原组件驱动，只换成同一全息表面。 */
.wm-blankcard {
  border: 1px solid var(--holo-line-strong);
  border-radius: 18px;
  background: var(--holo-panel-strong);
  color: var(--holo-text-secondary);
  box-shadow: var(--holo-shadow);
}
.wm-blankcard-over { color: var(--holo-accent-strong); letter-spacing: .08em; }
.wm-blankcard-title { color: var(--holo-text); font-size: 22px; }
.wm-blankcard-sub { color: var(--holo-muted); font-size: var(--text-base); }
.wm-blankcard-btn { height: 36px; border-color: var(--holo-line); border-radius: 10px; background: var(--holo-panel-soft); color: var(--holo-text-secondary); }
.wm-blankcard-btn:hover { border-color: var(--holo-line-strong); background: var(--holo-panel-strong); color: var(--holo-accent-strong); }
.wm-blankcard-btn--primary { border-color: var(--holo-accent); background: linear-gradient(135deg, var(--holo-accent-bright), var(--holo-accent)); color: var(--accent-contrast); box-shadow: var(--holo-glow); }

/* WebGL / 纹理加载兜底的底色随主题，并与该主题的远海色一致：不能在初始化时闪成另一套地图。 */
.world-depth-scene { background: radial-gradient(ellipse at 44% 34%, #f4fafc 0%, #e6f1f6 58%, #d6e7ef 100%); }
.dark .world-depth-scene { background: radial-gradient(ellipse at 44% 34%, #0a2b42 0%, #04111f 58%, #020810 100%); }
.world-depth-light { background: linear-gradient(125deg, rgba(103, 226, 245, .07), transparent 46%, rgba(0, 0, 0, .1)); }
.world-depth-layer { color: #2f8fa9; }
.world-depth-layer path { stroke: rgba(64, 128, 150, .72) !important; }
.world-depth-layer:last-of-type > g:first-of-type { fill: rgba(150, 198, 214, .42) !important; }
.dark .world-depth-layer:last-of-type > g:first-of-type { fill: rgba(19, 72, 96, .4) !important; }

/* AI 副驾在场时按整窗宽度为地图列让位：中央读数与索引不再互压，时间仍由时间坞与副驾上下文呈现。 */
@media (max-width: 1600px) {
  .world-body.has-ai-dock .wm-sync-chip.wm-onstage { display: none; }
}

/* 避让隐藏仍只藏名签；悬停显出规则必须继续位于隐藏规则之后。 */
.leaflet-marker-icon:hover .wm-loc-name,
.leaflet-marker-icon:hover .wm-char-name { display: flex; }
</style>
