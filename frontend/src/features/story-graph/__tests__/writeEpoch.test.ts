/**
 * 请求纪元与 Chapter 级写入 Epoch 对拍：晚到响应丢弃、章写入 Epoch 递增、
 * 稿纸旧失败保存重试的过期判定。
 */
import { beforeEach, describe, expect, it } from 'vitest'
import {
  bumpChapterWriteEpoch,
  canRetryChapterSave,
  chapterEpoch,
  createRequestEpoch,
  isChapterEpochCurrent,
  isStaleRetryPayload,
  lastExternalWriteOf,
  resetChapterWriteEpochs,
} from '../engine/writeEpoch'
import { isStaleRetryPayload as isStaleRetryPayloadText, retrySavePayload } from '../../chapter-editor/saveFailureText'

describe('request epoch', () => {
  it('begin/isCurrent/advance', () => {
    const e = createRequestEpoch()
    const t1 = e.begin()
    expect(e.isCurrent(t1)).toBe(true)
    expect(e.advance()).toBe(1)
    expect(e.isCurrent(t1)).toBe(false)
    expect(e.isCurrent(e.begin())).toBe(true)
  })
})

describe('chapter write epoch', () => {
  beforeEach(() => resetChapterWriteEpochs())

  it('图 apply 后递增；旧 Epoch 的结果不再有效', () => {
    expect(chapterEpoch('c1')).toBe(0)
    const before = chapterEpoch('c1')
    bumpChapterWriteEpoch('c1', '<p>新</p>')
    expect(isChapterEpochCurrent('c1', before)).toBe(false)
    expect(lastExternalWriteOf('c1')).toBe('<p>新</p>')
    expect(chapterEpoch('c2')).toBe(0)
  })

  it('稿纸旧失败保存：库内正文已被别处写过 → 拒绝重试；否则放行', () => {
    expect(canRetryChapterSave({ baseContent: '<p>旧</p>', currentContent: '<p>旧</p>' })).toBe(true)
    expect(canRetryChapterSave({ baseContent: '<p>旧</p>', currentContent: '<p>新</p>' })).toBe(false)
    expect(canRetryChapterSave({ baseContent: null, currentContent: '' })).toBe(true)
    const failed = { id: 'c1', updates: { content_text: '<p>我的</p>' }, baseContent: '<p>旧</p>' }
    expect(isStaleRetryPayload(failed, '<p>旧</p>')).toBe(false)
    expect(isStaleRetryPayload(failed, '<p>新</p>')).toBe(true)
    // 旧记录形态（无 baseContent）与元信息载荷保持放行
    expect(isStaleRetryPayload({ id: 'c1', updates: { content_text: 'x' } }, '<p>新</p>')).toBe(false)
    expect(isStaleRetryPayload({ id: 'c1', updates: { title: 't' }, baseContent: null }, '<p>新</p>')).toBe(false)
    expect(isStaleRetryPayload(null, null)).toBe(false)
  })

  it('saveFailureText 的守卫与 writeEpoch 同口径；重试载荷带上 baseContent', () => {
    const failed = { id: 'c1', updates: { content_text: '<p>我的</p>' }, baseContent: '<p>旧</p>' }
    expect(isStaleRetryPayloadText(failed, '<p>新</p>')).toBe(true)
    expect(retrySavePayload(failed).baseContent).toBe('<p>旧</p>')
  })
})
