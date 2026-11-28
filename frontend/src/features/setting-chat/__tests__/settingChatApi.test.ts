/** settingChatApi 路径/方法/请求体对拍（设计稿 15 §4.3 端点）。 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../../services/api/transport', () => ({
  requestJson: vi.fn().mockResolvedValue(null),
  requestRaw: vi.fn(),
}))

import { requestJson } from '../../../services/api/transport'
import { settingChatApi } from '../../../services/api/domain/settingChat.api'

const mockedJson = vi.mocked(requestJson)

describe('settingChatApi 端点对拍', () => {
  beforeEach(() => mockedJson.mockClear())

  it('列会话：GET /books/{id}/setting-chat/conversations（domain 过滤）', async () => {
    await settingChatApi.listConversations('b1', 'world')
    expect(mockedJson).toHaveBeenCalledWith('/books/b1/setting-chat/conversations?domain=world')
    await settingChatApi.listConversations('b1')
    expect(mockedJson).toHaveBeenLastCalledWith('/books/b1/setting-chat/conversations')
  })

  it('建会话：POST，body 只带 domain', async () => {
    await settingChatApi.createConversation('b1', 'style')
    const [path, init] = mockedJson.mock.calls[0] as [string, RequestInit]
    expect(path).toBe('/books/b1/setting-chat/conversations')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ domain: 'style' })
  })

  it('详情/删除：GET 与 DELETE /setting-chat/conversations/{id}', async () => {
    await settingChatApi.getConversation('c1')
    expect(mockedJson).toHaveBeenCalledWith('/setting-chat/conversations/c1')
    await settingChatApi.deleteConversation('c1')
    const [path, init] = mockedJson.mock.calls[1] as [string, RequestInit]
    expect(path).toBe('/setting-chat/conversations/c1')
    expect(init.method).toBe('DELETE')
  })

  it('发言：POST messages，body 为 {text}', async () => {
    await settingChatApi.sendMessage('c1', '给铁匠铺加个学徒')
    const [path, init] = mockedJson.mock.calls[0] as [string, RequestInit]
    expect(path).toBe('/setting-chat/conversations/c1/messages')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ text: '给铁匠铺加个学徒' })
  })

  it('采纳：POST apply，body 带 operation_ids + base_revision', async () => {
    await settingChatApi.apply('c1', { operation_ids: ['o1', 'o2'], base_revision: 'rev9' })
    const [path, init] = mockedJson.mock.calls[0] as [string, RequestInit]
    expect(path).toBe('/setting-chat/conversations/c1/apply')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ operation_ids: ['o1', 'o2'], base_revision: 'rev9' })
  })

  it('全选采纳可省 operation_ids（后端语义）', async () => {
    await settingChatApi.apply('c1', { base_revision: 'rev1' })
    const [, init] = mockedJson.mock.calls[0] as [string, RequestInit]
    expect(JSON.parse(String(init.body))).toEqual({ base_revision: 'rev1' })
  })

  it('revalidate/reject：POST 无 body；preview：GET', async () => {
    await settingChatApi.revalidate('c1')
    expect(mockedJson).toHaveBeenCalledWith('/setting-chat/conversations/c1/revalidate', { method: 'POST' })
    await settingChatApi.reject('c1')
    expect(mockedJson).toHaveBeenCalledWith('/setting-chat/conversations/c1/reject', { method: 'POST' })
    await settingChatApi.getPreview('c1')
    expect(mockedJson).toHaveBeenLastCalledWith('/setting-chat/conversations/c1/preview')
  })
})
