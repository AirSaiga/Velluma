import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const WORLD = join(__dirname, '..')
const SRC = join(WORLD, '..')
const view = readFileSync(join(WORLD, 'containers', 'WorldView.vue'), 'utf-8')
const map = readFileSync(join(WORLD, 'containers', 'WorldMap.vue'), 'utf-8')
const timeline = readFileSync(join(WORLD, 'containers', 'WorldTimeline.vue'), 'utf-8')
const world = readFileSync(join(WORLD, 'composables', 'useWorld.ts'), 'utf-8')
const locationDrawer = readFileSync(join(WORLD, 'presentation', 'LocationDetailDrawer.vue'), 'utf-8')
const workspace = readFileSync(join(SRC, 'workspace', 'containers', 'WorkspaceView.vue'), 'utf-8')
const panel = readFileSync(join(WORLD, 'presentation', 'WorldChangeSetPanel.vue'), 'utf-8')

describe('世界页垂直切片：统一焦点与变更预演', () => {
  it('事件焦点同时写对象、时刻与地点，搜索和地图事件不再只飞相机', () => {
    expect(view).toContain('worldFocus.value = buildEventFocus(ev, locationsById.value, worldFocus.value)')
    expect(view).toContain('if (currentTime.value !== ev.time_start) setCurrentTime(ev.time_start)')
    expect(map).toContain("'event-click': [eventId: string]")
    expect(map).toContain("emit('event-click', e.id)")
  })

  it('地点内部下钻同步统一焦点，且保留原时间与出处', () => {
    expect(locationDrawer).toContain("'context-location': [loc: WorldLocation]")
    expect(locationDrawer).toContain("emit('context-location', loc)")
    expect(view).toContain('@context-location=')
    expect(view).toContain('withFocusLocation(worldFocus, loc)')
  })

  it('手编移动和 AI 提案进入同一 ChangeSet，地图与时间轴只消费未入账快照', () => {
    expect(view).toContain('eventToChangeSet(manualChangeDraft.value)')
    expect(view).toContain('proposalToChangeSet(aiPreview.value.proposal, aiPreview.value.selectedIds)')
    expect(view).toContain(':preview-events="previewEvents"')
    expect(view).toContain('@preview-change="onAiPreviewChange"')
    expect(map).toContain('function renderChangeSetPreview()')
    expect(map).toContain('previewLayer.clearLayers()')
    expect(timeline).toContain('未入账事件投影')
    expect(timeline).toContain('不写 timeline_view')
  })

  it('移动草稿可点选终点，确认才走既有 createEvent；AI 只能回副驾采纳', () => {
    expect(view).toContain("pickingMode.value = 'change-set-to'")
    expect(view).toContain('const saved = await createEvent(requestBookId, {')
    expect(view).toContain('showToast(`已记录「${eventLabel(saved)}」· Ctrl+Z 可撤销`')
    expect(panel).toContain('去副驾审核与采纳')
    expect(panel).toContain('确认记入世界')
    expect(panel).not.toContain('settingChatApi.apply')
  })

  it('同书刷新保留撤销栈，切书仍隔离历史', () => {
    expect(world).toContain('if (bookChanged) clearHistory()')
    expect(world).not.toContain('  clearHistory() // 每次 load')
  })

  it('问书出处携带来源章，世界页可返回原章', () => {
    expect(workspace).toContain("const query: Record<string, string> = { from: 'chapter' }")
    expect(workspace).toContain('if (selectedChapterId.value) query.chapter = selectedChapterId.value')
  })
})

describe('世界页垂直切片：真三维与静态降级', () => {
  it('Three 按需加载并统一驱动 Leaflet 正逆投影，旧单层地形保留为失败兜底', () => {
    expect(map).toContain("await import('./worldTerrainScene')")
    expect(map).toContain('terrainHandle.syncView({')
    expect(map).toContain('installLeafletPerspectiveProjection(map, handle, perspectiveGroups)')
    expect(map).toContain('perspectiveProjection?.refresh()')
    expect(map).toContain('showDepthAtlas && !terrainReady')
    expect(map).toContain('disposeRealTerrain()')
  })

  it('疆域形变和事件涟漪在减少动效时直接落终态', () => {
    expect(map).toMatch(/function morphPolygon[\s\S]*?if \(shouldReduceMotion\(\)\)[\s\S]*?entry\.poly\.setLatLngs/)
    expect(map).toMatch(/function spawnRipples[\s\S]*?if \(shouldReduceMotion\(\)\)[\s\S]*?rippleLayer\.clearLayers\(\)/)
  })

  it('WebGL 上下文丢失后通知宿主，静态单层地形立即接管', () => {
    expect(map).toContain('onDispose: () => {')
    expect(map).toContain('terrainReady.value = false // 上下文丢失后由原单层 SVG 立即接管')
  })
})

describe('世界页垂直切片：独立复核后的边界收口', () => {
  const history = readFileSync(join(WORLD, 'composables', 'useWorldHistory.ts'), 'utf-8')
  const terrain = readFileSync(join(WORLD, 'containers', 'worldTerrainScene.ts'), 'utf-8')

  it('切书清掉预演草稿与统一焦点；入账响应晚到不污染新书', () => {
    expect(view).toContain('cancelChangeSet(false)')
    expect(view).toContain('worldFocus.value = createWorldFocus()')
    expect(view).toContain('const requestBookId = bookId.value')
    expect(view).toContain('if (bookId.value !== requestBookId || manualChangeDraft.value !== draft) return')
    expect(view).toContain('if (changeSetApplyEpoch === requestEpoch) applyingChangeSet.value = false')
  })

  it('移动换人同步参与者并按新人物此刻位置重建路径，不沿用旧人物起点', () => {
    expect(view).toContain(':character-starts="characterStartById"')
    expect(panel).toContain('characterStarts: Record<string, { point: Point | null; locationId: string | null }>')
    expect(panel).toMatch(/function setCharacter\(id: string\) \{[\s\S]*?participant_ids: \[id\][\s\S]*?character_ids: \[id\][\s\S]*?path: start\?\.point \? \[start\.point, start\.point\] : \[\]/)
  })

  it('地图只渲染统一投影器的结果，不另写一套几何推导', () => {
    expect(view).toContain('changeSetMapProjection(activeChangeSet.value')
    expect(view).toContain(':preview-projection="mapChangeProjection"')
    expect(map).toContain('previewProjection?: ChangeSetMapProjection | null')
    expect(map).toContain('const projection = props.previewProjection')
    // 死亡 / 建立 / 毁灭落点与地点形状只由 engine 解释；地图不得再吃原始草稿自行推导。
    expect(map).not.toContain('props.previewEvents')
    expect(map).not.toContain('function previewPath(')
    expect(map).not.toContain('previewParticipantNames')
  })

  it('时间轴防抖与播放随切书取消，旧书计时器不写新书视野', () => {
    expect(timeline).toContain('if (timerBookId !== loadedBookId.value) return')
    expect(timeline).toMatch(/watch\(loadedBookId, \(id, previous\) => \{[\s\S]*?pendingRange\.value = null[\s\S]*?stopPlayback\(\)/)
  })

  it('撤销失败不丢命令且显式反馈；重做提示取重做栈顶', () => {
    expect(history).toContain('if (busy.value) return false')
    expect(history).toContain('export async function undo(): Promise<boolean>')
    expect(history).toContain('export async function redo(): Promise<boolean>')
    expect(view).toContain('const d = nextRedoDesc.value')
    expect(view).toContain('if (await undoAction()) showToast(`已撤销：${d}`, \'info\')')
    expect(view).toContain('没有撤销成功')
    expect(view).toContain('没有重做成功')
  })

  it('地形挂载只在成功后才回调宿主，初始化失败不触发兜底切换', () => {
    expect(terrain).toContain('options?: WorldTerrainOptions')
    expect(terrain).toContain('onDispose?: () => void')
    expect(terrain).toContain('if (notify && mountSucceeded) options?.onDispose?.()')
    expect(terrain).toContain('mountSucceeded = true')
  })
})
