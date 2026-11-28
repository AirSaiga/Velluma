import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/**
 * 对拍口径：WorldView 路由内切书与候选失败反馈的源码静态契约。
 * vitest 为 node 环境无 jsdom，按 worldModernTheme 先例锁关键调用顺序与守卫，
 * 不用静态测试冒充真实浏览器交互验收。
 */
const view = readFileSync(join(__dirname, '..', 'containers', 'WorldView.vue'), 'utf-8')

describe('世界页书籍现场与候选可靠性', () => {
  it('切书先清旧抽屉与编辑现场，再消费新书深链', () => {
    expect(view).toContain('function resetBookScopedUi()')
    expect(view).toMatch(/resetBookScopedUi\(\)\s+load\(id\)\s+consumeRouteQuery\(\)/)
    expect(view).toContain('closeDetailDrawers()')
    expect(view).toContain('pendingCandidates.value = []')
    expect(view).toContain('closeEventForm(false, false)')
    expect(view).toContain('closeEntityForm()')
    expect(view).toMatch(/<QuickEventNote[\s\S]*?:key="bookId"\s+:book-id="bookId"/)
  })

  it('候选与期待的晚到响应不得越过当前书边界', () => {
    expect(view).toContain('const requestBookId = bookId.value')
    expect(view).toContain('if (bookId.value === requestBookId) pendingCandidates.value = list')
    expect(view).toContain('if (bookId.value !== requestBookId) return')
    expect(view).toContain('if (bookId.value === requestBookId) mirrorSummary.value = null')
  })

  it('候选丢弃失败显式报错，位置脉冲定时器随页面卸载', () => {
    expect(view).toContain("showToast('丢弃失败：' + (e?.message || '未知错误'), 'error')")
    expect(view).toContain('window.clearTimeout(locPulseTimer)')
    expect(view).toContain('window.clearTimeout(rowHlTimer)')
    expect(view).toContain('aria-label="丢弃候选"')
  })
})
