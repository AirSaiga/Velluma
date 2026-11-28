import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/**
 * 世界页「超级升级」第一批的源码静态契约（2026-11-23，全量问题分析见
 * docs/design/world-redesign/audit-2026-11-23.md）：
 * 此刻在场条 / 空态行动卡 / 顶栏搜索（Ctrl K）/ 地点配色去紫 / 包裹层改名 / 全图钮避让。
 * 纯函数（搜索排序）另有 worldSearch.test.ts；这里只锁跨组件接线，不冒充真实交互验收。
 */
const SRC = join(__dirname, '..', '..')
const map = readFileSync(join(SRC, 'world', 'containers', 'WorldMap.vue'), 'utf-8')
const view = readFileSync(join(SRC, 'world', 'containers', 'WorldView.vue'), 'utf-8')
const search = readFileSync(join(SRC, 'world', 'presentation', 'WorldSearch.vue'), 'utf-8')

describe('世界页超级升级：此刻在场条与空态行动卡', () => {
  it('顶部状态条换成「此刻在场」：活着且此刻有推演位置的人物，点一下飞过去', () => {
    expect(map).toContain('const onstage = computed(')
    expect(map).toContain('class="wm-sync-chip wm-onstage"')
    expect(map).toContain('@click="focusAt(p.x, p.y, p.name)"')
    // 「在场」口径与地点标签的「X在此」一致：3 个内部坐标单位
    expect(map).toMatch(/const onstage = computed\([\s\S]{0,900}let best = 3/)
    // 零信息量的旧状态片标记不得回流（注释里提到旧文案不算）
    expect(map).not.toMatch(/<span><\/span>此刻此地 · 世界状态已同步/)
  })

  it('空态是可点的第一步：两个按钮只上抛，建地点/开副驾由容器决定', () => {
    expect(map).toContain(`@click="emit('create-location')"`)
    expect(map).toContain(`@click="emit('open-ai')"`)
    expect(map).toContain("'create-location': []")
    expect(map).toContain("'open-ai': []")
    expect(map).not.toContain('在账本上新建人物或地点') // 旧词「账本」与纯文字引导退场
    expect(view).toContain('@create-location="startPickLocation()"')
    expect(view).toContain('@open-ai="settingChatOpen = true"')
  })
})

describe('世界页超级升级：顶栏搜索直达', () => {
  it('接线：检索表由容器重建，选中按类型分流（地点开详情 / 事件飞落点 / 实体开档案并飞过去）', () => {
    expect(view).toContain('<WorldSearch class="sb-search" :index="searchIndex" @select="onSearchSelect" />')
    expect(view).toContain('buildWorldSearchIndex(')
    expect(view).toContain('function onSearchSelect(item: WorldSearchItem)')
    expect(view).toContain('mapRef.value?.focusEntity(item.id)')
    expect(map).toContain('function focusEntity(id: string): boolean')
    expect(map).toMatch(/defineExpose\(\{[^}]*focusEntity/)
  })

  it('键盘与全局快捷键：Ctrl/⌘+K 唤起，↑↓ 选、Enter 直达、Esc 收起、点外收起；结果钮不抢焦点', () => {
    expect(search).toContain("e.key.toLowerCase() === 'k'")
    expect(search).toContain("e.key === 'ArrowDown'")
    expect(search).toContain("e.key === 'ArrowUp'")
    expect(search).toContain("e.key === 'Enter'")
    expect(search).toContain("e.key === 'Escape'")
    expect(search).toContain("window.addEventListener('pointerdown', onDocPointerDown)")
    expect(search).toContain("window.removeEventListener('pointerdown', onDocPointerDown)")
    expect(search).toContain('@mousedown.prevent')
    // 拼音引擎懒加载：首次唤起才拉取
    expect(search).toContain('void ensurePinyin()')
    // 上屏作者语言
    expect(search).toContain('placeholder="搜索人物、地点或事件"')
    expect(search).not.toMatch(/placeholder="[^"]*(entity|location|event)/)
  })
})

describe('世界页超级升级：一致性与避让', () => {
  it('地点配色去紫：冷青留系统/人物，暖金留事件，地点走中性色（疆域紫按语义保留）', () => {
    expect(map).toMatch(/const LOC_KIND_COLOR[\s\S]{0,160}point: '#667e92'/)
    expect(map).not.toMatch(/const LOC_KIND_COLOR[\s\S]{0,160}#7c6aad/)
    expect(map).not.toContain('stroke="#7c6aad"') // 建关系橡皮筋
  })

  it('WorldView 的拖放包裹层不再与 WorldMap 根元素同名（嵌套出两个 .world-map-wrap）', () => {
    expect(view).toContain('class="world-map-drop"')
    expect(view).toContain('.world-map-drop.is-picking :deep(.leaflet-container)')
    expect(view).not.toContain('class="world-map-wrap"')
  })

  it('「全图」钮避让按抽屉实占宽（约 380）而非声明宽 340：414px（窄窗 ≤800px 的 18px 浮层规则另算）', () => {
    expect(view).toMatch(/实占约 380[\s\S]{0,120}\.atlas-compass\.is-avoid \{ right: 414px; \}/)
    expect(view).not.toContain('.atlas-compass.is-avoid { right: 374px; }')
  })
})

describe('世界页超级升级：名签碰撞避让', () => {
  it('量测走纯函数：渲染 / 逐帧同步 / 动画起步后各调度一次，同一帧内先全显再隐藏', () => {
    expect(map).toContain("import { declutterLabels, labelPriority, type LabelBox } from '../engine/labelDeclutter'")
    expect(map).toContain('function scheduleLabelDeclutter()')
    expect(map).toContain('function declutterLabelsNow()')
    // 先显出才量得到（隐藏的名签尺寸为 0，必须先摘类再量）
    expect(map).toMatch(/declutterLabelsNow\(\) \{[\s\S]{0,900}icon\.classList\.remove\('wm-label-hidden'\)[\s\S]{0,500}getBoundingClientRect\(\)[\s\S]{0,300}declutterLabels\(boxes\)[\s\S]{0,200}classList\.add\('wm-label-hidden'\)/)
    // 四个调度点：新标记入层、逐帧同步收尾、地点全量渲染、实体全量渲染、缩放动画起步
    const calls = map.split('scheduleLabelDeclutter()').length - 1
    expect(calls).toBeGreaterThanOrEqual(5)
    expect(map).toMatch(/map\.on\('zoomanim', \(e: L\.ZoomAnimEvent\) => \{\s*onDepthZoomAnim\(e\)\s*scheduleLabelDeclutter\(\)/)
    // 卸载清 rAF
    expect(map).toContain('if (declutterRaf) cancelAnimationFrame(declutterRaf)')
  })

  it('隐藏只藏名签不藏点；悬停该点时名签临时显出', () => {
    expect(map).toContain('.wm-label-hidden .wm-loc-name,')
    expect(map).toContain('.wm-label-hidden .wm-char-name { display: none; }')
    expect(map).toMatch(/\.leaflet-marker-icon:hover \.wm-loc-name,\s*\.leaflet-marker-icon:hover \.wm-char-name \{ display: flex; \}/)
  })
})

describe('世界页超级升级：首屏包体（重抽屉 / 模态按需加载）', () => {
  const ASYNC = [
    'QuickCapturePanel',
    'EntityDetailDrawer',
    'LocationDetailDrawer',
    'ForeshadowDetailDrawer',
    'CanonTruthDetailDrawer',
    'BulkImportDialog',
    'ReaderMirrorModal',
    'WorldviewModal',
    'BatchAcceptModal',
    'ReadBookModal',
  ]

  it('十个 v-if 才需要的重组件走 defineAsyncComponent，不再同步进首屏分片', () => {
    for (const name of ASYNC) {
      expect(view).toContain(`const ${name} = defineAsyncComponent(() => import('../presentation/${name}.vue'))`)
      expect(view).not.toMatch(new RegExp(`^import ${name} from '../presentation/${name}\\.vue'$`, 'm'))
    }
  })

  it('带模板 ref 的 QuickEventNote 与一开索引就要在场的三节必须保持同步导入', () => {
    expect(view).toMatch(/^import QuickEventNote from '\.\.\/presentation\/QuickEventNote\.vue'$/m)
    expect(view).toContain('ref="quickNoteRef"')
    for (const name of ['ForeshadowSection', 'CanonSection', 'EventSpineList', 'WorldSearch']) {
      expect(view).toMatch(new RegExp(`^import ${name} from '[^']*${name}\\.vue'$`, 'm'))
    }
    expect(view).not.toContain(`const QuickEventNote = defineAsyncComponent`)
  })
})

describe('世界页视觉复核（2026-11-23，用户：先看视觉）', () => {
  const timeline = readFileSync(join(SRC, 'world', 'containers', 'WorldTimeline.vue'), 'utf-8')

  it('色序：人物冷青蓝（蓝区色相）、势力纯蓝、资产石板；暖金只留给事件；核心角色外环用角色自己的颜色', () => {
    expect(map).toMatch(/const NODE_COLOR[\s\S]{0,220}character: '#0891b2'/)
    // 原人物色 var(--warn) 与事件同族：主角和落在同处的事件叠成一个橙团
    expect(map).not.toMatch(/const NODE_COLOR[\s\S]{0,220}var\(--warn\)/)
    expect(map).toMatch(/\.wm-char--star \.wm-node-head \{[\s\S]{0,120}box-shadow: 0 0 0 2px var\(--c\)/)
  })

  it('事件点抬到落点上方并以针脚指回落点；人物压在事件之上（「这里」归人物/地点，「这里发生的事」是事件）', () => {
    expect(map).toMatch(/\.wm-evt \{[\s\S]{0,180}transform: translate\(-4\.5px, -22px\)/)
    expect(map).toContain('.wm-evt::after {')
    expect(map).toContain('zIndexOffset: 500, draggable')
    expect(map).toContain('zIndexOffset: 200, interactive')
  })

  it('时间文字用正文字体 + 等宽数字；搜索靠右与主命令成组；名签悬停显出规则排在避让规则之后', () => {
    expect(timeline).not.toContain('font-family: var(--font-mono);')
    expect(timeline).toMatch(/\.wt-now \{[\s\S]{0,140}font-family: inherit;/)
    expect(view).toMatch(/\.sb-search \{[^}]*margin-left: auto/)
    expect(view).toMatch(/\.sb-group--main \{ flex: 0 1 auto; margin-left: 0; \}/)
    expect(map.indexOf('.wm-label-hidden .wm-char-name { display: none; }')).toBeLessThan(
      map.lastIndexOf('.leaflet-marker-icon:hover .wm-char-name { display: flex; }'),
    )
  })
})

describe('世界页整页方案落地（2026-11-23，用户逐项拍板）', () => {
  const timeline = readFileSync(join(SRC, 'world', 'containers', 'WorldTimeline.vue'), 'utf-8')

  it('顶部三件并两件：图注退役，时间并入「此刻」片；没人有位置时只剩时间；多于 3 人折成 +N', () => {
    expect(map).not.toMatch(/class="wm-map-caption"/)
    expect(map).toMatch(/<div v-if="hasVisibleNodes" class="wm-sync-chip wm-onstage"[\s\S]{0,200}formatTime\(currentTime\)/)
    expect(map).toContain('<template v-if="onstage.length">')
    expect(map).toContain('const ONSTAGE_INLINE = 3')
    expect(map).toContain('const onstageShown = computed(')
  })

  it('顶栏统计移入索引片；索引片与「此刻」片共享清透全息材质', () => {
    expect(view).not.toContain('class="aw-sub"')
    expect(view).toContain('<small>{{ topLocationCount }} 地点 · {{ events.length }} 事件 · {{ totalEntityCount }} 实体</small>')
    const holoView = view.slice(view.indexOf('/* ===== 2026-11-24 清透全息'))
    const holoMap = map.slice(map.indexOf('/* ===== 2026-11-24 清透全息地图'))
    expect(holoView).toMatch(/\.atlas-index-trigger \{[\s\S]{0,360}border: 1px solid var\(--holo-line\);[\s\S]{0,160}border-radius: 13px;/)
    expect(holoMap).toMatch(/\.wm-sync-chip\.wm-onstage \{[\s\S]{0,220}background: var\(--holo-panel-strong\);/)
  })

  it('同侧规则：副驾在场时新开的抽屉盖在副驾上面（770 > 760），关掉后副驾原样回来', () => {
    expect(view).toMatch(/\.atlas-drawer \{[\s\S]{0,180}right: 16px;/)
    expect(view).toContain('z-index: 770; /* 副驾 760 之上 */')
    expect(view).toContain('right: calc(16px - var(--ai-dock-width));')
    expect(view).not.toContain('right: calc(16px + var(--ai-dock-width))')
  })

  it('Ctrl J 开关副驾（与 Ctrl K 搜索配对；输入框内同样生效）', () => {
    expect(view).toMatch(/function onKeydown\(e: KeyboardEvent\) \{[\s\S]{0,260}e\.key\.toLowerCase\(\) === 'j'[\s\S]{0,120}settingChatOpen\.value = !settingChatOpen\.value/)
  })

  it('时间坞：「紧凑｜编年」并排切换、提示与避让不变，控制钮统一为全息方圆形', () => {
    expect(timeline).toContain('<div class="wt-seg" role="group" aria-label="时间坞视图">')
    expect(timeline).toMatch(/const showHint = ref\(false\)[\s\S]{0,300}setTimeout\(\(\) => \(showHint\.value = false\), 3200\)/)
    expect(timeline).toMatch(/function onDown\(e: PointerEvent\) \{\s*if \(e\.button !== 0\) return\s*dismissHint\(\)/)
    expect(timeline).toMatch(/function onWheel\(e: WheelEvent\) \{\s*dismissHint\(\)/)
    expect(timeline).toContain('const CURSOR_GAP = 6')
    const holoTimeline = timeline.slice(timeline.indexOf('/* ===== 2026-11-24 全息时间控制台'))
    expect(holoTimeline).toMatch(/\.wt-step \{\s*width: 28px;\s*height: 28px;\s*border: 1px solid transparent;\s*border-radius: 8px;/)
    expect(holoTimeline).toMatch(/\.wt-play \{\s*width: 34px;\s*height: 34px;[\s\S]{0,100}border-radius: 10px;/)
  })

  it('左下工具条：带文字的钮按内容定宽，分段之间保留呼吸', () => {
    const holoMap = map.slice(map.indexOf('/* ===== 2026-11-24 清透全息地图'))
    expect(holoMap).toMatch(/\.wm-toolbar \{[\s\S]{0,180}width: max-content;\s*max-width: calc\(100% - 32px\);/)
    expect(holoMap).toContain('.wm-toolbar .wm-tool--text { width: auto; min-width: 34px; flex: none; padding-inline: 9px; }')
    expect(holoMap).toContain('.wm-tool--seg + .wm-tool--seg { margin-left: 0; }')
    expect(holoMap).toContain('.wm-toolbar .wm-tool--seg { min-width: 44px; padding-inline: 9px; }')
  })
})
