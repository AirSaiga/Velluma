import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/**
 * 对拍口径（2026-11-23 事件节点式时间长河批）：
 * 锁 WorldTimeline.vue 的静态结构契约——
 * ① 柱状密度图（buckets / .wt-bars / .wt-bar）彻底退役，不再渲染；
 * ② 本地 expanded ref（默认 false）+ 根节点 is-expanded + 头部「编年展开/收起」按钮；
 * ③ 事件标签层存在且点击与事件点同走 onDotClick；
 * ④ ArcBand 与章节锚 chips 仅展开态显示；
 * ⑤ 末态样式保留现代 token（--surface-* / --accent-* / --text-*）；
 * ⑥ 持久化契约面不动：仍经 setTimelineRange 落盘、不引 localStorage。
 * vitest 为 node 环境无 jsdom，按 worldModernTheme 先例做源码静态断言（组件渲染测试本仓库不做）。
 */
const SRC = join(__dirname, '..', '..')
const timeline = readFileSync(join(SRC, 'world', 'containers', 'WorldTimeline.vue'), 'utf-8')

describe('编年长时间轴（事件节点式时间长河）静态契约', () => {
  it('柱状密度图退役：无 buckets 计算、无 .wt-bars/.wt-bar 渲染与样式', () => {
    expect(timeline).not.toContain('const buckets')
    expect(timeline).not.toContain('BUCKETS')
    expect(timeline).not.toContain('wt-bars')
    expect(timeline).not.toContain('wt-bar')
  })

  it('本地展开态：expanded ref 默认 false，根节点绑 is-expanded，头部有「紧凑｜编年」切换（2026-11-23 由单个展开钮改并排两枚）', () => {
    expect(timeline).toContain('const expanded = ref(false)')
    expect(timeline).toContain(`:class="{ 'is-expanded': expanded }"`)
    // 并排两枚各绑一个方向：紧凑=收起、编年=展开，带 aria-pressed
    expect(timeline).toMatch(/class="wt-seg-btn"\s+:class="\{ active: !expanded \}"\s+:aria-pressed="!expanded"[\s\S]{0,160}@click="expanded = false"\s*>紧凑</)
    expect(timeline).toMatch(/class="wt-seg-btn"\s+:class="\{ active: expanded \}"\s+:aria-pressed="expanded"[\s\S]{0,200}@click="expanded = true"\s*>编年</)
    // 行尾无关：CI checkout 为 LF、Windows 工作区为 CRLF，不能用硬编码 \n 的 toContain
    expect(timeline).toMatch(/\.wt-seg \{\s+grid-area: expand;/)
  })

  it('事件标签层存在：eventLabels 派生 + 点击与事件点同走 onDotClick', () => {
    expect(timeline).toContain('eventLabels')
    expect(timeline).toContain('wt-label')
    expect(timeline).toContain('@click.stop="onDotClick(l.ev)"')
    // 标签随 trackWidth / 视野 / expanded 响应（纯派生 computed，无本地坐标状态）
    expect(timeline).toContain('trackWidth.value')
    expect(timeline).toContain('expanded.value ? 8 : 3')
  })

  it('ArcBand 与章节锚 chips 仅展开态显示，展开态轨道更高', () => {
    expect(timeline).toContain('v-if="expanded && hasPlaced"')
    expect(timeline).toContain('v-if="expanded && chapterChips.length"')
    expect(timeline).toContain('.wt.is-expanded .wt-track')
  })

  it('末态样式保留现代 token（浅深主题通用）', () => {
    expect(timeline).toContain('var(--surface-card)')
    expect(timeline).toContain('var(--surface-well)')
    expect(timeline).toContain('var(--accent-500)')
    expect(timeline).toContain('var(--accent-600)')
    expect(timeline).toContain('var(--text-primary)')
    expect(timeline).toContain('var(--text-muted)')
  })

  it('持久化契约面不动：仍经 setTimelineRange 落盘，未引入 localStorage 访问', () => {
    expect(timeline).toContain('setTimelineRange(')
    // 源码注释里「localStorage 旧键仅作一次性迁移来源」属历史说明；禁止的是实际访问
    expect(timeline).not.toMatch(/localStorage\s*\[/)
    expect(timeline).not.toMatch(/localStorage\.(get|set|remove)Item/)
  })

  it('紧凑态是单行时间坞（2026-11-23）：此刻块 + 开放长河 + 视界菜单，展开态仍平铺', () => {
    // 一行五区；头部容器退成网格的透明壳
    expect(timeline).toContain('grid-template-areas: "nav now track zooms expand"')
    expect(timeline).toContain('.wt:not(.is-expanded) .wt-head { display: contents; }')
    // 轨道去凹槽：紧凑态无内嵌边框
    expect(timeline).toMatch(/\.wt:not\(\.is-expanded\) \.wt-track\s*\{[^}]*border: 0;/)
    // 视界预设收进「当前跨度 ▴」菜单；展开态平铺为分段组；落盘路径不变
    expect(timeline).toContain('class="wt-zoom-trigger"')
    expect(timeline).toContain('function closeZoomMenu(')
    expect(timeline).toMatch(/function applyPreset\(days: number \| null\) \{\s*closeZoomMenu\(true\)/)
    expect(timeline).toContain('.wt.is-expanded .wt-zoom-list { display: flex; flex-direction: row; gap: 2px; }')
    // 视野注脚并入此刻块（仍是框定视野入口）；悬空伏笔过滤只作用于展开态的弧线带
    expect(timeline).toMatch(/wt-now-wrap[\s\S]{0,400}class="wt-meta"/)
    expect(timeline).toContain('v-if="expanded && openCount"')
  })

  it('降行判据量的是坞本身（ResizeObserver 打 data-narrow），不用容器查询', () => {
    expect(timeline).toContain('const WT_NARROW_W = 820')
    expect(timeline).toContain(`:data-narrow="wtNarrow ? '' : null"`)
    expect(timeline).toContain('wtObs?.disconnect()')
    expect(timeline).not.toContain('@container')
  })
})
