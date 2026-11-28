import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const SRC = join(__dirname, '..', '..')
const map = readFileSync(join(SRC, 'world', 'containers', 'WorldMap.vue'), 'utf-8')
const view = readFileSync(join(SRC, 'world', 'containers', 'WorldView.vue'), 'utf-8')
const timeline = readFileSync(join(SRC, 'world', 'containers', 'WorldTimeline.vue'), 'utf-8')
const globalCss = readFileSync(join(SRC, '..', 'style.css'), 'utf-8')

describe('深海全息地图与中性世界工作台视觉契约', () => {
  it('旧羊皮纸 token、字体豁免、烛光与古典动画全部退役', () => {
    for (const source of [map, view, timeline, globalCss]) {
      expect(source).not.toContain('--atlas-paper')
      expect(source).not.toContain('--font-atlas')
      expect(source).not.toContain('wm-vignette')
      expect(source).not.toContain('compassHome')
      expect(source).not.toContain('wt-flash')
    }
  })

  it('Natural Earth 路径保留，2D / 3D 统一为清晰青蓝线稿并去毛边', () => {
    expect(map).toContain('BLANK_ATLAS_INNER')
    expect(map).toContain(".replace(/rgba\\(110,85,45,/g, 'rgba(71,85,105,')")
    expect(map).toContain('.replace(/filter="url\\(#wm-ink-soft\\)"/g,')
    // 2D 底色随主题（2026-11-25 用户：「Light 主题下颜色太深」）：浅色冰蓝、深色深海；浅色线稿用较深的青蓝才看得见。
    expect(map).toContain('background-color: #d3e6ee')
    expect(map).toContain('background-color: #04111f')
    expect(map).toContain('stroke: rgba(47, 128, 152, .8) !important;')
    expect(map).toContain('.dark .world-map-wrap:not(.depth-3d) .world-map')
    expect(map).toContain('path.wm-territory { filter: none; }')
  })

  it('浅色主题整体变浅：瓷白名牌、浅色兜底；深海色与深底名牌只属于深色主题', () => {
    // 2026-11-25 用户：「Light 主题下颜色太深」——不能只把海面变浅，名牌/点位描边/兜底也要跟着主题走。
    expect(map).toContain('background: rgba(252, 253, 254, .9);')
    expect(map).toContain('.dark .wm-loc-name,')
    expect(map).toContain('.dark .wm-loc-ring {')
    expect(map).toContain('.dark .wm-node-head {')
    expect(map).toContain('.dark .wm-evt {')
    expect(map).toContain('.world-depth-scene { background: radial-gradient(ellipse at 44% 34%, #f4fafc 0%, #e6f1f6 58%, #d6e7ef 100%); }')
    expect(map).toContain('.dark .world-depth-scene')
    expect(map).not.toContain('地图恒为深海舞台')
    // 全息投影的线必须是锐的：此前「透明质感」一轮给地形画布加过柔化，用户要的是虚拟投影而不是磨砂，已撤（2026-11-25）。
    expect(map).not.toContain('.world-terrain-canvas { filter:')
  })

  it('外围使用瓷白/石墨中性面，只有状态与焦点保留冷青', () => {
    expect(view).toContain('<Icon name="maximize" :size="15" />')
    expect(view).toContain('--holo-panel-strong: rgba(252, 253, 254, .95);')
    expect(view).toContain('--holo-panel: rgba(246, 248, 250, .86);')
    expect(view).toContain('background: linear-gradient(135deg, #43505e, #273542);')
    expect(view).toContain('.studio-bar::after')
    expect(timeline).toContain('background: linear-gradient(145deg, var(--holo-panel-strong), var(--holo-panel));')
    expect(timeline).toContain('clip-path: none;')
    expect(timeline).not.toContain('const flash = ref')
  })

  it('双主题同源材质，低频入口与 AI 默认按需展开', () => {
    expect(map).toContain('.dark .world-depth-scene')
    expect(map).toContain('layerMenuOpen')
    expect(view).toContain('atlas-index-trigger')
    expect(view).toContain('const settingChatOpen = ref(false)')
    expect(view).toContain('class="world-main"')
  })

  it('世界索引直接展示分组名称、用途、数量与待确认提醒', () => {
    expect(view).toContain('const worldIndexGroups = computed')
    expect(view).toContain('{{ item.label }}')
    expect(view).toContain('{{ item.hint }}')
    expect(view).toContain('{{ item.count }}')
    expect(view).toContain('class="atlas-index-alert"')
    expect(view).toContain('{{ pendingCandidates.length }} 待确认')
    expect(view).not.toContain('class="atlas-rail atlas-rail--popover"')
  })

  it('记录、更多与索引浮层互斥，Esc 关闭后焦点返回触发钮', () => {
    expect(view).toContain('function closePopovers(restoreFocus = false)')
    expect(view).toContain('function toggleRecordMenu()')
    expect(view).toContain('function toggleMoreMenu()')
    expect(view).toContain('function toggleIndex()')
    expect(view).toContain('closePopovers(true)')
    expect(view).toContain('aria-controls="world-index"')
    expect(view).toContain('aria-controls="world-record-menu"')
    expect(view).toContain('aria-controls="world-more-menu"')
  })

  it('主舞台聚焦环内嵌（2026-11-23）：画布通铺全宽，外扩轮廓曾只在底缘露出一条蓝线', () => {
    expect(map).toContain('.world-map.leaflet-container:focus-visible')
    expect(map).toContain('outline-offset: -2px;')
    // 不得把地图容器的聚焦环改回外扩（全局 :focus-visible 默认 +2px）
    expect(map).not.toMatch(/\.world-map\.leaflet-container:focus-visible\s*\{[^}]*outline-offset:\s*2px/)
  })

  it('地图工具条合一（2026-11-23）：图例并入工具条尾部，与图层/地形分段/缩放同条', () => {
    expect(map).toContain('class="wm-legend wm-tool wm-tool--text"')
    expect(map).toContain('.wm-toolbar .wm-legend-pop')
    // 清透全息：3D（默认）/ 2D 并列，两个档位共用数字地图语言
    expect(map).toContain('<span>3D</span>')
    expect(map).toContain('<span>2D</span>')
    expect(map).not.toContain('<span>2.5D</span>')
    expect(map).toContain('<span>视角</span>')
    expect(map).toContain('aria-label="倾斜角度"')
    expect(map).toContain('aria-label="旋转角度"')
    expect(map).toContain('Alt / Option + 拖动可调视角')
    expect(map).toContain('<Icon name="question-mark-circle" :size="14" /><span>图例</span>')
  })

  it('窄窗副驾不叠片：中央读数退场、搜索折成可展开图标，地图 SVG 不撑出页面横向滚动', () => {
    expect(map).toContain('@media (max-width: 1600px)')
    expect(map).toContain('.world-body.has-ai-dock .wm-sync-chip.wm-onstage { display: none; }')
    expect(view).toContain('@media (max-width: 1500px)')
    expect(view).toContain('.world-body.has-ai-dock .sb-search.is-open')
    expect(view).toContain('overflow: clip;')
  })
})
