/**
 * 对拍口径：事实检查的世界页入口与分层接线（可校验叙事事实层 MVP §7）。
 * vitest 为 node 环境无 jsdom，按 worldViewReliability 先例锁源码静态契约 + API 路径对拍，
 * 不用静态测试冒充真实浏览器交互验收。
 * - API：GET /books/{id}/world/fact-check（只读，不带 method / body）；
 * - 入口：「更多」菜单里的低频项「事实检查」，弹窗 v-if 按需挂载（不是常驻仪表盘）；
 * - 分层：presentation 只吃 props / 抛 emits，不碰 transport / stream / worldApi；
 * - 定位：关联事件经 WorldView.focusEvent（WorldFocus）定位，未载入的只显示标题；
 * - 不提供自动修复；切书清现场。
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
const modal = read('presentation/FactCheckModal.vue')
const modalTemplate = modal.slice(modal.indexOf('<template>'))
const modalScript = modal.slice(0, modal.indexOf('<template>'))

/** 源码块的 import 路径里出现的分层去向（presentation 只允许类型与 engine / 组件） */
function importsOf(source: string): string[] {
  return [...source.matchAll(/from\s+'([^']+)'/g)].map((match) => match[1])
}

describe('worldApi.factCheck 端点对拍', () => {
  it('GET /books/{id}/world/fact-check：只读，不带 method 与请求体', async () => {
    vi.mocked(requestJson).mockClear()
    await worldApi.factCheck('b1')
    expect(requestJson).toHaveBeenCalledTimes(1)
    expect(requestJson).toHaveBeenCalledWith('/books/b1/world/fact-check')
  })
})

describe('世界页「事实检查」入口', () => {
  it('入口在「更多」低频菜单里，点开即检查', () => {
    const menuStart = view.indexOf('id="world-more-menu"')
    const menu = view.slice(menuStart, view.indexOf('</div>', menuStart))
    expect(menu).toContain('@click="openFactCheck"')
    expect(menu).toContain('事实检查')
    expect(view).toMatch(/function openFactCheck\(\) \{\s*moreOpen\.value = false\s*showFactCheck\.value = true\s*void factCheck\.run\(\)/)
  })

  it('结果弹窗按需挂载（v-if + defineAsyncComponent），不是常驻仪表盘', () => {
    expect(view).toContain("const FactCheckModal = defineAsyncComponent(() => import('../presentation/FactCheckModal.vue'))")
    const mounts = view.match(/<FactCheckModal[\s\S]*?\/>/g) || []
    expect(mounts).toHaveLength(1)
    expect(mounts[0]).toContain('v-if="showFactCheck"')
  })

  it('弹窗接线：状态 / 报告 / 错误 / 可定位事件 id 全部来自容器，事件只上抛', () => {
    const mount = (view.match(/<FactCheckModal[\s\S]*?\/>/) || [''])[0]
    for (const binding of [
      ':status="factCheck.status.value"',
      ':result="factCheck.result.value"',
      ':error-message="factCheck.errorMessage.value"',
      ':loaded-event-ids="loadedEventIds"',
      '@close="showFactCheck = false"',
      '@retry="factCheck.run()"',
      '@locate-event="locateFactEvent"',
    ]) {
      expect(mount).toContain(binding)
    }
    expect(view).toContain('const loadedEventIds = computed(() => events.value.map((e) => e.id))')
  })

  it('关联事件复用 WorldFocus 定位：找不到已载入事件就不动作', () => {
    expect(view).toMatch(/function locateFactEvent\(eventId: string\) \{[\s\S]*?if \(!ev\) return\s*showFactCheck\.value = false\s*focusEvent\(ev\)/)
  })

  it('切书清现场：关弹窗并作废在飞请求', () => {
    const reset = view.slice(view.indexOf('function resetBookScopedUi()'), view.indexOf('watch(bookId'))
    expect(reset).toContain('showFactCheck.value = false')
    expect(reset).toContain('factCheck.reset()')
  })
})

describe('展示组件分层与文案', () => {
  it('presentation → props/emits：不碰 transport / stream / worldApi', () => {
    const targets = importsOf(modalScript)
    expect(targets.some((p) => p.includes('services/api/transport') || p.includes('services/api/stream'))).toBe(false)
    expect(modal).not.toContain('worldApi')
    expect(modal).not.toContain('requestJson')
    expect(modalScript).toContain("from '../engine/factCheck'")
    // services 侧只取类型
    for (const target of targets.filter((p) => p.includes('services/api/domain'))) {
      expect(modalScript).toMatch(new RegExp(`import type \\{[^}]*\\} from '${target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}'`))
    }
  })

  it('五种局面都在：加载 / 失败 / 空态 / 无冲突 / 冲突列表', () => {
    expect(modalTemplate).toContain("status === 'loading'")
    expect(modalTemplate).toContain("status === 'error'")
    expect(modalTemplate).toContain(`outcome === 'nothing'`)
    expect(modalTemplate).toContain(`outcome === 'conflicts'`)
    expect(modalTemplate).toContain('factFindingKindLabel(finding.kind)')
    expect(modalTemplate).toContain('{{ headline }}')
  })

  it('未接深链的事件不假装可点击：只有 locatable 才渲染成按钮', () => {
    expect(modalTemplate).toMatch(/<button\s+v-if="link\.locatable"[\s\S]*?@click="emit\('locate-event', link\.event\.id\)"/)
    expect(modalTemplate).toContain('<span v-else class="fc-event is-static"')
    const staticSpan = modalTemplate.slice(modalTemplate.indexOf('class="fc-event is-static"'))
    expect(staticSpan.slice(0, staticSpan.indexOf('</span>'))).not.toContain('@click')
  })

  it('不提供自动修复：模板里没有任何修复 / 修正动作，只有关闭与重试', () => {
    expect(modalTemplate).not.toMatch(/修复|修正|一键|自动/)
    const footer = modalTemplate.slice(modalTemplate.indexOf('<template #footer>'))
    expect(footer).toContain("emit('retry')")
    expect(footer).toContain("emit('close')")
    expect(footer.match(/<button/g)).toHaveLength(2)
  })

  it('上屏文案无工程术语', () => {
    const text = modalTemplate.replace(/<[^>]+>/g, ' ')
    expect(text).not.toMatch(/payload|superseded|edge|graph|uuid|entity_id|event_id|JSON|API/)
  })
})
