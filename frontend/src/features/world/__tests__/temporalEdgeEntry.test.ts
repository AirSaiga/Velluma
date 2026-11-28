/**
 * 对拍口径：「排先后」的世界页入口、分层接线与 API 路径（docs/next-phase/18-temporal-constraints-input.md M1 §6 / §7）。
 * vitest 为 node 环境无 jsdom，按 factCheckEntry 先例锁源码静态契约 + API 路径对拍，
 * 不用静态测试冒充真实浏览器交互验收。
 * - API：GET / POST / DELETE /books/{id}/world/event-edges(/{edgeId})；
 * - 入口：事件列表操作区的「排先后」，弹窗 v-if 按需挂载（defineAsyncComponent），不新增常驻面板；
 * - 分层：presentation 只吃 props / 抛 emits，不碰 transport / stream / worldApi；
 * - 闭环：检查事实复用 FactCheckModal（仍只有一个挂载点），移除要二次确认，409 显示中文原因不自动修复；
 * - 切书 / 事件修订：关弹窗并作废在飞请求，不往别的事件或别的书上写。
 */
import { describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

vi.mock('../../../services/api/transport', () => ({
  requestJson: vi.fn().mockResolvedValue(null),
  requestRaw: vi.fn(),
}))

import { requestJson } from '../../../services/api/transport'
import { worldApi } from '../../../services/api/domain/world.api'

const read = (relative: string) => readFileSync(join(__dirname, '..', relative), 'utf-8')
const view = read('containers/WorldView.vue')
const list = read('presentation/EventSpineList.vue')
const modal = read('presentation/TemporalEdgeModal.vue')
const modalTemplate = modal.slice(modal.indexOf('<template>'))
const modalScript = modal.slice(0, modal.indexOf('<template>'))

function importsOf(source: string): string[] {
  return [...source.matchAll(/from\s+'([^']+)'/g)].map((match) => match[1])
}

describe('worldApi 先后约束端点对拍', () => {
  it('GET /books/{id}/world/event-edges：只读，不带 method 与请求体', async () => {
    vi.mocked(requestJson).mockClear()
    await worldApi.listEventEdges('b1')
    expect(requestJson).toHaveBeenCalledTimes(1)
    expect(requestJson).toHaveBeenCalledWith('/books/b1/world/event-edges')
  })

  it('POST /books/{id}/world/event-edges：JSON 请求体原样', async () => {
    vi.mocked(requestJson).mockClear()
    await worldApi.createEventEdge('b1', { subject_event_id: 'a', object_event_id: 'b', kind: 'after' })
    expect(requestJson).toHaveBeenCalledWith('/books/b1/world/event-edges', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject_event_id: 'a', object_event_id: 'b', kind: 'after' }),
    })
  })

  it('DELETE /books/{id}/world/event-edges/{edgeId}', async () => {
    vi.mocked(requestJson).mockClear()
    await worldApi.deleteEventEdge('b1', 'e1')
    expect(requestJson).toHaveBeenCalledWith('/books/b1/world/event-edges/e1', { method: 'DELETE' })
  })
})

describe('事件列表「排先后」入口', () => {
  it('操作区有带文字的低频入口，点击只上抛 order', () => {
    const actions = list.slice(list.indexOf('class="esp-actions"'), list.indexOf('</li>'))
    expect(actions).toContain('排先后')
    expect(actions).toContain(`@click.stop="emit('order', ev)"`)
    expect(list).toContain('order: [ev: WorldEvent]')
    expect(view).toContain('@order="openOrdering"')
  })

  it('弹窗按需挂载（v-if + defineAsyncComponent），不新增常驻面板', () => {
    expect(view).toContain("const TemporalEdgeModal = defineAsyncComponent(() => import('../presentation/TemporalEdgeModal.vue'))")
    const mounts = view.match(/<TemporalEdgeModal[\s\S]*?\/>/g) || []
    expect(mounts).toHaveLength(1)
    expect(mounts[0]).toContain('v-if="orderingEvent"')
    expect(view).not.toContain('import TemporalEdgeModal from')
  })

  it('弹窗接线：状态与数据全部来自容器，动作只上抛', () => {
    const mount = (view.match(/<TemporalEdgeModal[\s\S]*?\/>/) || [''])[0]
    for (const binding of [
      ':event-title="eventLabel(orderingEvent)"',
      ':targets="orderingTargets"',
      ':constraints="orderingConstraints"',
      ':load-status="temporalEdges.status.value"',
      ':load-error-message="temporalEdges.loadErrorMessage.value"',
      ':saving="temporalEdges.saving.value"',
      ':save-error-message="temporalEdges.saveErrorMessage.value"',
      ':save-conflict="temporalEdges.saveConflict.value"',
      ':removing-id="temporalEdges.removingId.value"',
      ':remove-error-message="temporalEdges.removeErrorMessage.value"',
      '@close="closeOrdering"',
      '@submit="submitOrdering"',
      '@remove="removeOrdering"',
      '@retry-load="temporalEdges.load()"',
      '@fact-check="openFactCheck"',
    ]) {
      expect(mount).toContain(binding)
    }
  })

  it('检查事实复用 FactCheckModal：仍只有一个挂载点，弹窗模板里不复制结果界面', () => {
    expect((view.match(/<FactCheckModal[\s\S]*?\/>/g) || []).length).toBe(1)
    expect(modalTemplate).not.toContain('FactCheckModal')
    expect(modalTemplate).toContain(`emit('fact-check')`)
  })

  it('切书清现场：关弹窗并作废在飞请求；事件被修订 / 删除时关弹窗', () => {
    const reset = view.slice(view.indexOf('function resetBookScopedUi()'), view.indexOf('watch(bookId'))
    expect(reset).toContain('orderingEventId.value = null')
    expect(reset).toContain('temporalEdges.reset()')
    expect(view).toMatch(/watch\(orderingEvent, \(ev\) => \{\s*if \(!ev && orderingEventId\.value\) closeOrdering\(\)\s*\}\)/)
  })

  it('创建与移除都经 useTemporalEdges（容器 → services），晚到响应不落地', () => {
    expect(view).toContain('const temporalEdges = useTemporalEdges(() => bookId.value)')
    expect(view).toMatch(/const result = await temporalEdges\.create\(\{ subject_event_id: ev\.id, object_event_id: targetId, kind \}\)\s*if \(!result\) return/)
    expect(view).toContain('if (await temporalEdges.remove(edgeId))')
  })
})

describe('展示组件分层与文案', () => {
  it('presentation → props/emits：不碰 transport / stream / worldApi', () => {
    const targets = importsOf(modalScript)
    expect(targets.some((p) => p.includes('services/api/transport') || p.includes('services/api/stream'))).toBe(false)
    expect(modal).not.toContain('worldApi')
    expect(modal).not.toContain('requestJson')
    expect(modalScript).toContain("from '../engine/temporalEdges'")
    for (const target of targets.filter((p) => p.includes('services/api/domain'))) {
      expect(modalScript).toMatch(new RegExp(`import type \\{[^}]*\\} from '${target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}'`))
    }
  })

  it('局面齐全：加载 / 失败重试 / 空约束 / 列表；保存进行中与失败原因', () => {
    expect(modalTemplate).toContain("loadStatus === 'loading' || loadStatus === 'idle'")
    expect(modalTemplate).toContain("loadStatus === 'error'")
    expect(modalTemplate).toContain(`emit('retry-load')`)
    expect(modalTemplate).toContain('!constraints.length')
    expect(modalTemplate).toContain('saving_ ? \'正在记下…\' : \'记下先后\'')
    expect(modalTemplate).toContain('saveErrorMessage')
    expect(modalTemplate).toContain('saveConflict')
  })

  it('成环提示是中文原因且不自动修复：只指路移除旧记录，没有任何修复动作', () => {
    expect(modalTemplate).toContain('可以取消，或到下方移除相冲的旧记录后再试。')
    expect(modalTemplate).not.toMatch(/修复|修正|一键|自动/)
    expect(modalScript).not.toMatch(/worldApi\.|delete\(/)
  })

  it('移除要二次确认：第一次点只展开确认，确认后才上抛 remove', () => {
    expect(modalScript).toMatch(/if \(confirmingId\.value === edgeId\) \{\s*emit\('remove', edgeId\)/)
    expect(modalScript).toMatch(/\}\s*confirmingId\.value = edgeId\s*\}\s*<\/script>/)
    expect(modalTemplate).toContain('移除这条先后要求？')
    expect(modalTemplate).toContain('@click="confirmingId = null"')
  })

  it('上屏文案无工程术语，入口用作者语言', () => {
    const text = modalTemplate.replace(/<[^>]+>/g, ' ')
    expect(text).not.toMatch(/时序边|有向图|拓扑|payload|superseded|edge|graph|uuid|entity_id|event_id|JSON|API/)
    expect(list).toContain('title="排先后：记下这件事在另一事件之前还是之后"')
  })
})
