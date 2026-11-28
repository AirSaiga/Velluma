/** 智能入册 API：整段原文进 /samples/intake，默认近期且仅本书。 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../../services/api/transport', () => ({
  requestJson: vi.fn().mockResolvedValue([]),
  requestRaw: vi.fn(),
}))

import { requestJson } from '../../../services/api/transport'
import { styleApi } from '../../../services/api/domain'

const mockedJson = vi.mocked(requestJson)

describe('styleApi.intakeSamples 智能入册', () => {
  beforeEach(() => mockedJson.mockClear())

  it('默认提交 recent/book，不要求作者选择场景或时期', async () => {
    await styleApi.intakeSamples('b1', { content: '一整章作者原文' })
    expect(mockedJson).toHaveBeenCalledWith('/books/b1/samples/intake', {
      method: 'POST',
      body: JSON.stringify({ era: 'recent', scope: 'book', content: '一整章作者原文' }),
    })
  })

  it('显式 scope/era/favorite 可覆盖默认值', async () => {
    await styleApi.intakeSamples('b1', {
      content: '跨书参考文字', scope: 'global', era: 'early', favorite: true,
    })
    const [, init] = mockedJson.mock.calls[0] as [string, RequestInit]
    expect(JSON.parse(String(init.body))).toEqual({
      content: '跨书参考文字', scope: 'global', era: 'early', favorite: true,
    })
  })
})
