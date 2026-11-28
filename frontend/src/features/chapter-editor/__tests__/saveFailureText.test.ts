/**
 * M6A 保存失败文案与重试载荷纯函数单测
 * （docs/next-phase/13-macos-final-hardening.md §1「保存回执与重试」）。
 *
 * 锁定两态承诺口径：草稿存在才可说「已存本地草稿」；否则只承诺本页内存。
 */
import { describe, expect, it } from 'vitest'
import { saveFailureLabel, saveFailureToast, retrySavePayload, shouldClearDraftAfterSave } from '../saveFailureText'

describe('saveFailureLabel（页头短句两态）', () => {
  it('草稿存在 → 已存本地草稿', () => {
    expect(saveFailureLabel(true)).toBe('保存失败（已存本地草稿）')
  })

  it('草稿不可用 → 仅本页内存（不再无条件承诺草稿）', () => {
    expect(saveFailureLabel(false)).toBe('保存失败（仅保留在本页内存）')
  })

  it('两态都含「保存失败」前缀且互不相等', () => {
    expect(saveFailureLabel(true)).toContain('保存失败')
    expect(saveFailureLabel(false)).toContain('保存失败')
    expect(saveFailureLabel(true)).not.toBe(saveFailureLabel(false))
  })
})

describe('saveFailureToast（失败 toast 口径）', () => {
  it('草稿存在：带原因 + 不会丢失承诺 + 重试入口', () => {
    const msg = saveFailureToast(true, '网络中断')
    expect(msg).toContain('保存失败：网络中断')
    expect(msg).toContain('已存本地草稿')
    expect(msg).toContain('不会丢失')
    expect(msg).toContain('重试保存')
  })

  it('草稿不可用：带原因 + 明示仅本页内存/勿关页面，绝不出现「不会丢失」', () => {
    const msg = saveFailureToast(false, '网络中断')
    expect(msg).toContain('保存失败：网络中断')
    expect(msg).toContain('本页内存')
    expect(msg).toContain('请勿关闭页面')
    expect(msg).not.toContain('不会丢失')
  })

  it('原因为空回退「未知错误」', () => {
    expect(saveFailureToast(true, '')).toContain('保存失败：未知错误')
  })
})

describe('retrySavePayload（载荷重试语义）', () => {
  it('保留原章节 id 与原 updates 字段', () => {
    const p = retrySavePayload({ id: 'ch-9', updates: { content_text: '<p>a</p>', draft_text: '<p>a</p>' } })
    expect(p.id).toBe('ch-9')
    expect(p.updates).toEqual({ content_text: '<p>a</p>', draft_text: '<p>a</p>' })
  })

  it('updates 为浅拷贝——重试载荷不被后续对原对象的修改污染', () => {
    const failed = { id: 'ch-9', updates: { content_text: '<p>旧</p>' } }
    const retry = retrySavePayload(failed)
    failed.updates.content_text = '<p>新</p>'
    expect(retry.updates.content_text).toBe('<p>旧</p>')
  })

  it('顶层对象也是新引用（改 id/换对象不影响已取出的重试载荷）', () => {
    const failed = { id: 'a', updates: { title: 't' } }
    const retry = retrySavePayload(failed)
    expect(retry).not.toBe(failed)
    expect(retry.updates).not.toBe(failed.updates)
  })
})

describe('shouldClearDraftAfterSave（重试成功不误删新草稿）', () => {
  it('草稿与本次落库正文一致 → 清理', () => {
    expect(shouldClearDraftAfterSave({ content_text: '<p>旧</p>' }, '<p>旧</p>')).toBe(true)
  })

  it('失败后又输入的新草稿 ≠ 重试旧载荷 → 必须保留', () => {
    expect(shouldClearDraftAfterSave({ content_text: '<p>旧</p>' }, '<p>旧</p><p>新输入</p>')).toBe(false)
  })

  it('已无草稿 → 清理安全幂等', () => {
    expect(shouldClearDraftAfterSave({ content_text: '<p>a</p>' }, null)).toBe(true)
  })

  it('非正文保存不清正文草稿', () => {
    expect(shouldClearDraftAfterSave({ title: '新标题' }, '<p>正文</p>')).toBe(false)
  })
})
