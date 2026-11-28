import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/** P1 联动的源码静态契约；纯关联判据/镜头时长/退场队列另有行为单测。 */
const SRC = join(__dirname, '..')
const view = readFileSync(join(SRC, 'containers', 'WorldView.vue'), 'utf-8')
const map = readFileSync(join(SRC, 'containers', 'WorldMap.vue'), 'utf-8')
const timeline = readFileSync(join(SRC, 'containers', 'WorldTimeline.vue'), 'utf-8')
const drawer = readFileSync(join(SRC, 'presentation', 'EntityDetailDrawer.vue'), 'utf-8')

describe('世界页 P1 对象—时间—地点联动', () => {
  it('地图实体触发独立短时高亮，时间轴与详情共用关联判据', () => {
    expect(view).toContain('function onMapEntityClick(id: string)')
    expect(view).toContain(':highlight-entity-id="timelineHighlightEntityId"')
    expect(view).toContain('timelineHighlightEntityId.value = null')
    expect(view).toContain('window.clearTimeout(timelineEntityTimer)')
    expect(timeline).toContain('eventInvolvesEntity(ev, id)')
    expect(drawer).toContain('eventInvolvesEntity(ev, id)')
    expect(timeline).toContain("'is-related': d.related")
    expect(timeline).toContain('Number(b.related) - Number(a.related)')
  })

  it('事件聚焦按屏幕距离 flyTo，减少动效直接到位', () => {
    expect(map).toContain('focusDurationMs(distancePx, shouldReduceMotion())')
    expect(map).toContain('map.flyTo([y, x], zoom')
    expect(map).toContain('map.setView([y, x], zoom, { animate: false })')
    expect(map).toContain('animate: !shouldReduceMotion()')
  })

  it('帧差分只过渡增删项，回拖取消旧删除且语义翻转转立即重建', () => {
    expect(map).toContain('const frameExits = new FrameExitQueue(180)')
    expect(map).toContain('removeEntityMarker(entId, true)')
    expect(map).toContain('cancelFrameExit(`event:${e.id}`, existing)')
    expect(map).toContain('if (entityMarkers.get(entId) !== m) return')
    expect(map).toMatch(/removeEntityMarker\(ent\.id\)\s+addFrameMarker/)
    expect(map).toContain('frameExits.clear()')
    expect(map).toContain('.motion-low .wm-frame-enter')
  })
})
