/**
 * 对拍口径：事件表单的时间精度录入与撤销栈（docs/next-phase/18-temporal-constraints-input.md M2 §4.4 / §6.3）。
 * - QuickCapturePanel：「明确一天 / 一段时期」分段只有两项（无「日期不详」入口）；一段时期才显示结束年月日；
 *   结束倒挂禁提交；从区间收成一天有提示；创建与更新都带 time_precision；开始日变化不改作者填过的结束日；
 * - useWorld：创建 / 编辑的撤销重做快照保留 time_precision（存量 unknown 不带键，不被 422 打断）；
 *   删事件前取相关先后约束，撤销恢复事件（原 id）后恢复约束，重做再级联删除。
 * vitest 为 node 环境无 jsdom：表单侧锁静态契约，撤销栈走行为级对拍（worldApi mock）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const panel = readFileSync(join(__dirname, '..', 'presentation', 'QuickCapturePanel.vue'), 'utf-8')
const panelTemplate = panel.slice(panel.indexOf('<template>'))
const worldSource = readFileSync(join(__dirname, '..', 'composables', 'useWorld.ts'), 'utf-8')

describe('QuickCapturePanel 时间精度录入（静态契约）', () => {
  it('分段选项只有「明确一天 / 一段时期」，上屏文案里没有日期不详入口', () => {
    expect(panel).toMatch(/import \{\s+TIME_MODE_OPTIONS,/)
    expect(panelTemplate).toContain(':options="TIME_MODE_OPTIONS"')
    const shownText = panelTemplate.replace(/<!--[\s\S]*?-->/g, '')   // HTML 注释不上屏
    expect(shownText).not.toMatch(/日期不详|unknown/)
  })

  it('一段时期才显示结束年月日；开始 / 结束各有标签', () => {
    const timeRow = panelTemplate.slice(panelTemplate.indexOf('<label class="qc-label">时间</label>'), panelTemplate.indexOf('v-if="futureWarn"'))
    expect(timeRow).toContain(`v-if="timeMode === 'interval'" class="qc-time-tag"`)
    expect(timeRow.match(/v-if="timeMode === 'interval'"/g)).toHaveLength(2)
    expect(timeRow).toContain('v-model.number="endYear"')
    expect(timeRow).toContain('v-model.number="endMonth"')
    expect(timeRow).toContain('v-model.number="endDay"')
    expect(timeRow).toContain('@input="endTouched = true"')
  })

  it('结束倒挂禁提交并给中文原因；从区间收成一天有收拢提示', () => {
    expect(panelTemplate).toContain(':disabled="territoryInvalid || !!timeInvalid"')
    expect(panelTemplate).toContain(':title="submitBlockedTitle"')
    expect(panelTemplate).toContain('<div v-if="timeInvalid" class="qc-hint qc-hint--warn">{{ timeInvalid }}</div>')
    expect(panelTemplate).toContain('<div v-else-if="timeCollapseNotice" class="qc-hint qc-hint--warn">{{ timeCollapseNotice }}</div>')
    expect(panel).toContain('const timeInvalid = computed(() => timeRangeProblem(timeMode.value, startTime.value, endTime.value))')
    expect(panel).toContain('{ time_start: startTime.value, time_end: ex.time_end }')
  })

  it('默认：移动一段时期（30 天）、其余明确一天；编辑保留原精度；作者填过的结束日不随开始日变', () => {
    expect(panel).toContain("const timeMode = ref<TimeMode>(ex ? timeModeOf(ex) : defaultTimeMode(selectedType.value))")
    expect(panel).toContain('const endTouched = ref(isEdit.value)')
    expect(panel).toMatch(/if \(timeMode\.value !== 'interval' \|\| endTouched\.value\) return/)
    expect(panel).toMatch(/watch\(selectedType, \(type\) => \{\s*if \(isEdit\.value \|\| modeTouched\.value\) return/)
  })

  it('创建与更新都带 time_precision；move 不再用「开始 + 固定时长」推结束日', () => {
    expect(panel.match(/time_precision: times\.time_precision/g)).toHaveLength(1)
    expect(panel).toContain('time_precision: isWritablePrecision(ex.time_precision) ? times.time_precision : undefined')
    expect(panel).toContain('const times = submitTimes(timeMode.value, startTime.value, endTime.value)')
    expect(panel).not.toContain('timeEnd = t + duration')
  })
})

// ===== useWorld 撤销栈（行为级）=====

const state = vi.hoisted(() => ({
  creates: [] as Array<Record<string, unknown>>,
  updates: [] as Array<{ id: string; body: Record<string, unknown> }>,
  deletes: [] as string[],
  edgeCreates: [] as Array<Record<string, unknown>>,
  edges: [] as Array<{ id: string; subject_event_id: string; object_event_id: string; kind: string }>,
  /** updateEvent 桩的「库里现值」 */
  loaded: undefined as Record<string, unknown> | undefined,
}))

vi.hoisted(() => {
  ;(globalThis as Record<string, unknown>).window = {
    addEventListener: () => {},
    dispatchEvent: () => {},
  }
  ;(globalThis as Record<string, unknown>).localStorage = {
    getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {},
  }
})

vi.mock('../../../services/api', () => ({
  worldApi: {
    listLocations: () => Promise.resolve([]),
    listEvents: () => Promise.resolve([]),
    listEntities: () => Promise.resolve([]),
    listRelations: () => Promise.resolve([]),
    listChapterAnchors: () => Promise.resolve([]),
    listMapLayers: () => Promise.resolve([]),
    listMapStrokes: () => Promise.resolve([]),
    getTimelineView: () => Promise.resolve({}),
    patchTimelineView: () => Promise.resolve({}),
    createEvent: (_bookId: string, body: Record<string, unknown>) => {
      state.creates.push(body)
      return Promise.resolve({
        id: (body.id as string) || `ev-${state.creates.length}`,
        book_id: 'bookT', sequence_num: state.creates.length, event_type: body.event_type,
        time_start: body.time_start, time_end: body.time_end, time_precision: body.time_precision ?? null,
        location_id: null, participant_ids: [], faction_ids: [], payload: {}, causes: [], chapter_ref: null,
        tags: [], title: '', note: '',
      })
    },
    updateEvent: (_bookId: string, id: string, body: Record<string, unknown>) => {
      state.updates.push({ id, body })
      return Promise.resolve({ ...(state.loaded ?? {}), ...body, id })
    },
    deleteEvent: (_bookId: string, id: string) => {
      state.deletes.push(id)
      return Promise.resolve({ deleted: true })
    },
    listEventEdges: () => Promise.resolve(state.edges),
    createEventEdge: (_bookId: string, body: Record<string, unknown>) => {
      state.edgeCreates.push(body)
      return Promise.resolve({ id: `edge-${state.edgeCreates.length}`, book_id: 'bookT', ...body, created_at: '' })
    },
  },
  plotLedgerApi: { listByBook: () => Promise.resolve([]) },
}))

import { useWorld } from '../composables/useWorld'
import { useWorldHistory } from '../composables/useWorldHistory'

function event(id: string, precision: string | null, start = 100, end = 100) {
  return {
    id, book_id: 'bookT', sequence_num: 1, event_type: 'custom', time_start: start, time_end: end,
    time_precision: precision, location_id: null, participant_ids: [], faction_ids: [], payload: {}, causes: [],
    chapter_ref: null, tags: [], title: '', note: '',
  }
}

/** 写动作要求书已载入（assertLoadedBook）：先走一遍 load('bookT') */
async function ready() {
  const w = useWorld()
  await w.load('bookT')
  return w
}

describe('useWorld：时间精度随撤销栈走；删事件不丢先后约束', () => {
  beforeEach(() => {
    state.creates.length = 0
    state.updates.length = 0
    state.deletes.length = 0
    state.edgeCreates.length = 0
    state.edges = []
    state.loaded = undefined
  })

  it('创建事件的重做带原精度；撤销删除再重做不改精度', async () => {
    const w = await ready()
    const history = useWorldHistory()
    const created = await w.createEvent('bookT', { event_type: 'move', time_start: 100, time_end: 130, time_precision: 'interval' })
    expect(created.time_precision).toBe('interval')
    expect(await history.undo()).toBe(true)
    expect(await history.redo()).toBe(true)
    expect(state.creates[1]).toMatchObject({ id: created.id, time_precision: 'interval', time_end: 130 })
  })

  it('编辑事件：撤销把精度和起止一并还原', async () => {
    const w = await ready()
    const history = useWorldHistory()
    const ev = event('e1', 'interval', 100, 130)
    state.loaded = ev
    w.events.value = [ev as never]
    await w.updateEvent('bookT', 'e1', { time_precision: 'exact', time_end: 100 })
    expect(state.updates[0].body.time_precision).toBe('exact')
    expect(await history.undo()).toBe(true)
    expect(state.updates[1].body).toMatchObject({ time_precision: 'interval', time_start: 100, time_end: 130 })
    expect(await history.redo()).toBe(true)
    expect(state.updates[2].body).toMatchObject({ time_precision: 'exact', time_end: 100 })
  })

  it('存量精度的快照：null 显式清回；unknown 不带键（本版不接受 unknown 写入，撤销不得被 422 打断）', async () => {
    const w = await ready()
    const history = useWorldHistory()
    const legacy = event('legacy', null)
    const unknown = event('unknown', 'unknown')
    state.loaded = legacy
    w.events.value = [legacy as never]
    await w.updateEvent('bookT', 'legacy', { time_precision: 'exact' })
    await history.undo()
    expect(state.updates[state.updates.length - 1].body).toHaveProperty('time_precision', null)

    state.loaded = unknown
    w.events.value = [unknown as never]
    await w.updateEvent('bookT', 'unknown', { title: '改名' })
    await history.undo()
    expect(state.updates[state.updates.length - 1].body).not.toHaveProperty('time_precision')
    await w.deleteEvent('bookT', 'unknown')
    await history.undo()
    expect(state.creates[state.creates.length - 1]).not.toHaveProperty('time_precision')
  })

  it('删事件前先取相关约束；撤销按原 id 恢复事件再逐条恢复约束；重做再次删事件', async () => {
    const w = await ready()
    const history = useWorldHistory()
    const ev = event('e1', 'exact')
    w.events.value = [ev as never]
    state.edges = [
      { id: 'edge-a', subject_event_id: 'e1', object_event_id: 'e2', kind: 'before' },
      { id: 'edge-b', subject_event_id: 'e3', object_event_id: 'e1', kind: 'after' },
      { id: 'edge-other', subject_event_id: 'e9', object_event_id: 'e8', kind: 'before' },
    ]

    await w.deleteEvent('bookT', 'e1')
    expect(state.deletes).toEqual(['e1'])
    expect(w.events.value).toEqual([])

    expect(await history.undo()).toBe(true)
    expect(state.creates[state.creates.length - 1]).toMatchObject({ id: 'e1', time_precision: 'exact' })
    expect(w.events.value.map((e) => e.id)).toEqual(['e1'])
    expect(state.edgeCreates).toEqual([
      { subject_event_id: 'e1', object_event_id: 'e2', kind: 'before' },
      { subject_event_id: 'e3', object_event_id: 'e1', kind: 'after' },
    ])

    expect(await history.redo()).toBe(true)
    expect(state.deletes).toEqual(['e1', 'e1'])
    expect(state.edgeCreates).toHaveLength(2)
    expect(w.events.value).toEqual([])
  })

  it('没有相关约束时只恢复事件，不多发约束请求', async () => {
    const w = await ready()
    const history = useWorldHistory()
    const ev = event('solo', null)
    w.events.value = [ev as never]
    await w.deleteEvent('bookT', 'solo')
    await history.undo()
    expect(state.creates[state.creates.length - 1]).toMatchObject({ id: 'solo', time_precision: null })
    expect(state.edgeCreates).toEqual([])
  })

  it('源码契约：删事件前先 listEventEdges，撤销经 createEventEdge 恢复', () => {
    expect(worldSource).toContain('const related = _edge_snapshot(await worldApi.listEventEdges(bookId), eventId)')
    const deleteFn = worldSource.slice(worldSource.indexOf('async function deleteEvent('), worldSource.indexOf('/** 编辑事件'))
    expect(deleteFn.indexOf('await worldApi.listEventEdges(bookId)')).toBeLessThan(deleteFn.indexOf('await worldApi.deleteEvent(bookId, eventId)'))
    expect(deleteFn).toContain('await worldApi.createEventEdge(bookId, {')
  })
})
