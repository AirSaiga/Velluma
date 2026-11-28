/**
 * 正文版本哈希对拍：与后端 content_hash（sha256(content_text or "")）同口径；
 * 本地草稿过期判定（Chapter 级写入 Epoch）。
 */
import { describe, expect, it } from 'vitest'
import { sha256Hex } from '../contentHash'
import { isStaleLocalDraft, staleDraftDialog } from '../saveFailureText'

describe('sha256Hex', () => {
  it('与后端 sha256(content_text or "") 同值（空稿 NULL 按空串）', async () => {
    expect(await sha256Hex('')).toBe('e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')
    expect(await sha256Hex(null)).toBe(await sha256Hex(''))
    // 期望值由后端 hashlib.sha256("<p>原稿</p>".encode("utf-8")).hexdigest() 生成
    expect(await sha256Hex('<p>原稿</p>')).toBe('9d633f9712543904414202e6a2bca2cee2e3891bd072fb73719e1918eed9dfd5')
  })
})

describe('isStaleLocalDraft', () => {
  it('画布没写过这一章 → 不算过期；写过且草稿与之不同 → 过期', () => {
    expect(isStaleLocalDraft('<p>草稿</p>', null)).toBe(false)
    expect(isStaleLocalDraft('<p>画布版本</p>', '<p>画布版本</p>')).toBe(false)
    expect(isStaleLocalDraft('<p>旧草稿</p>', '<p>画布版本</p>')).toBe(true)
  })
  it('过期草稿对话框默认保留画布版本', () => {
    const d = staleDraftDialog('11月27日 23:00')
    expect(d.cancelText).toBe('保留画布版本')
    expect(d.confirmText).toContain('覆盖')
    expect(d.warning).toContain('画布刚写好的正文')
  })
})
