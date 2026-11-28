/**
 * useSettingChat 状态机测试（mock settingChatApi，零真网络）：
 * init 恢复活跃提案调只读 preview、init 失败可重试、空 bookId 劝阻、
 * send 二次失败保留可重试状态、409 stale 冲突、部分采纳后 selection 重置、
 * switch 活跃提案 preview+列表合并。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../../services/api/domain/settingChat.api', () => ({
  settingChatApi: {
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    getConversation: vi.fn(),
    deleteConversation: vi.fn(),
    sendMessage: vi.fn(),
    revalidate: vi.fn(),
    apply: vi.fn(),
    reject: vi.fn(),
    getPreview: vi.fn(),
  },
}))

import { settingChatApi } from '../../../services/api/domain/settingChat.api'
import type { SettingConversation } from '../../../services/api/domain/settingChat.api'
import { useSettingChat } from '../composables/useSettingChat'

const api = vi.mocked(settingChatApi, true)

function conv(partial: Partial<SettingConversation>): SettingConversation {
  return {
    id: 'c1',
    book_id: 'b1',
    domain: 'world',
    title: '会话',
    messages: [],
    proposal: null,
    base_revision: 'rev0',
    status: 'draft',
    created_at: '2026-11-21T10:00:00',
    updated_at: '2026-11-21T10:00:00',
    ...partial,
  }
}

function proposal(base: Partial<SettingConversation['proposal']> = {}) {
  return {
    id: 'p1',
    reply: '已梳理',
    operations: [
      { id: 'o1', action: 'create', target: 'world_entity', data: {}, summary: '新建·小满' },
      { id: 'o2', action: 'update', target: 'canon_node', data: {}, summary: '补真相' },
    ],
    issues: [],
    items: [
      { op_id: 'o1', target: 'world_entity', action: 'create', summary: '新建·小满', before: null, after: {}, fields: [], valid: true },
      { op_id: 'o2', target: 'canon_node', action: 'update', summary: '补真相', before: {}, after: {}, fields: [], valid: false },
    ],
    world_diff: [],
    base_revision: 'rev1',
    valid: false,
    questions: [],
    ...base,
  } as SettingConversation['proposal']
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('useSettingChat.init', () => {
  it('空 bookId：报「请先选择一本书」，不发任何请求', async () => {
    const chat = useSettingChat('', 'world')
    await chat.init()
    expect(chat.error.value).toBe('请先选择一本书')
    expect(api.listConversations).not.toHaveBeenCalled()
    expect(chat.active.value).toBeNull()
  })

  it('恢复活跃提案（proposed）：调只读 getPreview 刷新预览（裸 Conversation 回包兼容）', async () => {
    const persisted = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    const fresh = conv({
      id: 'c1',
      status: 'proposed',
      // 基线一致：可安全应用刷新后的预览
      proposal: proposal({ base_revision: 'rev1', reply: '刷新后的梳理' }),
    })
    api.listConversations.mockResolvedValue([persisted])
    api.getConversation.mockResolvedValue(persisted)
    // 后端 preview 实际返回裸 Conversation（非 {conversation} 包装）
    api.getPreview.mockResolvedValue(fresh as never)

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    expect(api.getPreview).toHaveBeenCalledWith('c1')
    expect(chat.active.value?.proposal?.reply).toBe('刷新后的梳理')
    // selection 重置为干净项默认集
    expect(chat.selectedIds.value).toEqual(['o1'])
  })

  it('preview 基线漂移：标记 stale 引导重新校验，不静默换基线', async () => {
    const persisted = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    const drifted = conv({ id: 'c1', status: 'proposed', proposal: proposal({ base_revision: 'rev2' }) })
    api.listConversations.mockResolvedValue([persisted])
    api.getConversation.mockResolvedValue(persisted)
    api.getPreview.mockResolvedValue({ conversation: drifted })

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    // 保留持久提案与基线，绝不误以为可直接采纳
    expect(chat.active.value?.proposal?.base_revision).toBe('rev1')
    expect(chat.active.value?.proposal?.reply).toBe('已梳理')
    expect(chat.conflictKind.value).toBe('stale')
    expect(chat.conflictMessage.value).toContain('基线过期')
    expect(chat.error.value).toBe('') // 不是错误，是引导态
    expect(chat.selectedIds.value).toEqual(['o1']) // 持久提案的选择集不变
  })

  it('preview 刷新失败：保留持久提案预览，不抛错（可手动 revalidate）', async () => {
    const persisted = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    api.listConversations.mockResolvedValue([persisted])
    api.getConversation.mockResolvedValue(persisted)
    api.getPreview.mockRejectedValue(new Error('boom'))

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    expect(chat.active.value?.proposal).not.toBeNull()
    expect(chat.active.value?.proposal?.base_revision).toBe('rev1')
    expect(chat.error.value).toBe('') // 预览失败静默，不是死路
  })

  it('无会话时新建；非活跃状态（applied）不调 preview', async () => {
    api.listConversations.mockResolvedValue([])
    api.createConversation.mockResolvedValue(conv({ id: 'c9', status: 'draft' }))
    let chat = useSettingChat('b1', 'world')
    await chat.init()
    expect(api.createConversation).toHaveBeenCalledWith('b1', 'world')
    expect(api.getPreview).not.toHaveBeenCalled()

    vi.clearAllMocks()
    const done = conv({ id: 'c2', status: 'applied', proposal: proposal() })
    api.listConversations.mockResolvedValue([done])
    api.getConversation.mockResolvedValue(done)
    chat = useSettingChat('b1', 'world')
    await chat.init()
    expect(api.getPreview).not.toHaveBeenCalled()
  })

  it('init 失败：error 上屏、无 active，可再次 init 重试成功', async () => {
    api.listConversations.mockRejectedValueOnce(new Error('网络断开'))
    const chat = useSettingChat('b1', 'world')
    await chat.init()
    expect(chat.error.value).toBe('网络断开')
    expect(chat.active.value).toBeNull()

    const ok = conv({ id: 'c1', status: 'draft' })
    api.listConversations.mockResolvedValue([ok])
    api.getConversation.mockResolvedValue(ok)
    await chat.init()
    expect(chat.error.value).toBe('')
    expect(chat.active.value?.id).toBe('c1')
  })

  it('在飞请求期间重复 init：busy 守卫直接返回，不再发请求（防 reload 竞态）', async () => {
    let release!: (v: SettingConversation[]) => void
    api.listConversations.mockImplementation(
      () => new Promise((resolve) => { release = resolve as (v: SettingConversation[]) => void }),
    )
    const chat = useSettingChat('b1', 'world')
    const first = chat.init()
    await Promise.resolve() // 让 phase 进入 loading
    expect(chat.busy.value).toBe(true)

    await chat.init() // 在飞时重入：应直接返回
    expect(api.listConversations).toHaveBeenCalledTimes(1)

    release([conv({ id: 'c1', status: 'draft' })])
    await first
    expect(chat.busy.value).toBe(false)
    expect(chat.active.value?.id).toBe('c1')
  })
})

describe('useSettingChat.send', () => {
  it('二次失败仍保留错误与可重试状态（sendFailed/active 不丢）', async () => {
    const chat0 = conv({ id: 'c1', status: 'draft' })
    api.listConversations.mockResolvedValue([chat0])
    api.getConversation.mockResolvedValue(chat0)
    api.sendMessage.mockRejectedValue(new Error('模型超时'))

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    await chat.send('加个学徒小满')
    expect(chat.sendFailed.value).toBe(true)
    expect(chat.error.value).toBe('模型超时')
    expect(chat.active.value?.id).toBe('c1')
    // 二次失败：状态仍可重试
    await chat.retrySend('加个学徒小满')
    expect(chat.sendFailed.value).toBe(true)
    expect(chat.error.value).toBe('模型超时')
    expect(api.sendMessage).toHaveBeenCalledTimes(2)
  })
})

describe('useSettingChat.applySelected', () => {
  it('409 stale（code=stale_proposal）→ conflictKind=stale，可 revalidate 复活', async () => {
    const active = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    api.listConversations.mockResolvedValue([active])
    api.getConversation.mockResolvedValue(active)
    api.getPreview.mockResolvedValue({ conversation: active })
    const staleErr = Object.assign(new Error('stale_proposal'), { status: 409, code: 'stale_proposal' })
    api.apply.mockRejectedValue(staleErr)

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    // 取消 o2 之外默认全选干净项
    await chat.applySelected()
    expect(api.apply).toHaveBeenCalledWith('c1', { operation_ids: ['o1'], base_revision: 'rev1' })
    expect(chat.conflictKind.value).toBe('stale')
    expect(chat.error.value).toBe('')

    // 一键 revalidate 复活
    const revived = conv({ id: 'c1', status: 'proposed', proposal: proposal({ base_revision: 'rev9' }) })
    api.revalidate.mockResolvedValue({ conversation: revived })
    await chat.revalidate()
    expect(chat.conflictKind.value).toBeNull()
    expect(chat.active.value?.proposal?.base_revision).toBe('rev9')
  })

  it('空选择直接返回：不发 apply 请求', async () => {
    const active = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    api.listConversations.mockResolvedValue([active])
    api.getConversation.mockResolvedValue(active)
    api.getPreview.mockResolvedValue({ conversation: active })
    const chat = useSettingChat('b1', 'world')
    await chat.init()
    chat.toggleOp('o1') // 取消唯一干净项 → 空选择
    expect(chat.selectedIds.value).toEqual([])
    await chat.applySelected()
    expect(api.apply).not.toHaveBeenCalled()
  })

  it('部分采纳成功：lastApplied 记录、新提案 selection 重置为干净项默认集', async () => {
    const active = conv({ id: 'c1', status: 'proposed', proposal: proposal() })
    api.listConversations.mockResolvedValue([active])
    api.getConversation.mockResolvedValue(active)
    api.getPreview.mockResolvedValue({ conversation: active })
    const after = conv({
      id: 'c1',
      status: 'partially_applied',
      proposal: proposal({
        base_revision: 'rev5',
        items: [
          { op_id: 'o1', target: 'world_entity', action: 'create', summary: '新建·小满', before: null, after: {}, fields: [], valid: true },
          { op_id: 'o3', target: 'relation', action: 'create', summary: '师徒关系', before: null, after: {}, fields: [], valid: true },
        ],
      }),
    })
    api.apply.mockResolvedValue({ conversation: after, applied: [{ op_id: 'o1', target: 'world_entity' }], revision: 'rev5' })

    const chat = useSettingChat('b1', 'world')
    await chat.init()
    await chat.applySelected()
    expect(chat.lastApplied.value?.applied).toHaveLength(1)
    expect(chat.active.value?.status).toBe('partially_applied')
    expect(chat.selectedIds.value).toEqual(['o1', 'o3']) // 重置为新提案干净项全集
  })
})

describe('useSettingChat.switchConversation', () => {
  it('切换到活跃提案会话：getConversation + getPreview + 列表合并最新数据', async () => {
    const a = conv({ id: 'c1', status: 'draft' })
    const b = conv({ id: 'c2', title: '文风讨论', status: 'proposed', proposal: proposal({ base_revision: 'rev3' }), updated_at: '2026-11-21T12:00:00' })
    api.listConversations.mockResolvedValue([a, b])
    api.getConversation.mockResolvedValue(a)
    api.getPreview.mockResolvedValue({ conversation: a })
    const chat = useSettingChat('b1', 'world')
    await chat.init()

    api.getConversation.mockResolvedValue(b)
    const freshB = conv({ id: 'c2', title: '文风讨论（新）', status: 'proposed', proposal: proposal({ base_revision: 'rev3' }) })
    api.getPreview.mockResolvedValue({ conversation: freshB })
    await chat.switchConversation('c2')

    expect(api.getConversation).toHaveBeenCalledWith('c2')
    expect(api.getPreview).toHaveBeenCalledWith('c2')
    expect(chat.active.value?.id).toBe('c2')
    expect(chat.active.value?.title).toBe('文风讨论（新）')
    // mergeConversationList：列表里的 c2 已替换为最新形态
    const listed = chat.conversations.value.find((c) => c.id === 'c2')
    expect(listed?.title).toBe('文风讨论（新）')
  })
})
