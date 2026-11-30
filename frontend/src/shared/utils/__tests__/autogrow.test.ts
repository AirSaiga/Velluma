/** v-autogrow 量高契约：内容多高就多高，超 max-height 才恢复内部滚动。 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { fit, vAutogrow } from '../autogrow'

function fakeTextarea(scrollHeight: number, { borders = 4, maxHeight = 'none' }: { borders?: number; maxHeight?: string } = {}) {
  vi.stubGlobal('getComputedStyle', () => ({ maxHeight }))
  const el = {
    style: { height: '', overflowY: '' },
    scrollHeight,
    offsetHeight: scrollHeight + borders,
    clientHeight: scrollHeight,
  }
  return el as unknown as HTMLTextAreaElement
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('v-autogrow 量高', () => {
  it('未触上限时按内容高度，且不出内部滚动条', () => {
    const el = fakeTextarea(120, { maxHeight: '420px' })
    fit(el)
    expect(el.style.height).toBe('124px')
    expect(el.style.overflowY).toBe('hidden')
  })

  it('超上限时停在上限并恢复内部滚动（长念头不把按钮挤出视野）', () => {
    const el = fakeTextarea(600, { maxHeight: '420px' })
    fit(el)
    expect(el.style.height).toBe('604px')
    expect(el.style.overflowY).toBe('auto')
  })

  it('没有 max-height 约束时永远跟着内容长', () => {
    const el = fakeTextarea(300, { maxHeight: 'none' })
    fit(el)
    expect(el.style.height).toBe('304px')
    expect(el.style.overflowY).toBe('hidden')
  })

  it('挂载后下一拍重量：v-model 晚于自定义指令写入初值也不停留在 rows 高度', async () => {
    const el = fakeTextarea(99, { maxHeight: '420px' })
    const mounted = (vAutogrow as { mounted: (target: HTMLTextAreaElement) => void }).mounted
    mounted(el)
    expect(el.style.height).toBe('103px')
    // 模拟 v-model 在自定义指令 mounted 之后才把异步回填的长念头写进 textarea
    Object.assign(el, { scrollHeight: 228, clientHeight: 228, offsetHeight: 232 })
    await nextTick()
    expect(el.style.height).toBe('232px')
    expect(el.style.overflowY).toBe('hidden')
  })
})
