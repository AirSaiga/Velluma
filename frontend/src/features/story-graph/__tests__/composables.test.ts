/**
 * 故事画布 composables 对拍（注入 store / api / 冲刷桩；node 环境，无 DOM）：
 * 图状态（加载/空态/结构事务 409/晚到丢弃/视野与结构分离/切章）、候选（生成→刷新、
 * 采纳→递增章写入 Epoch + 同步 store、切现场后晚到采纳不写新现场、手编防抖 PATCH）、
 * 建议（结构版本变化即过期、选定=建节点+接线）、亲笔落稿（防抖 set_scene_text 带基准
 * 哈希、失败保留重试、冲突后以我的版本重试）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import type { GraphPayload, StoryCandidate, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { createStoryGraphState, type StoreLike } from '../composables/useStoryGraph'
import { useStoryProposals } from '../composables/useStoryProposals'
import { useStoryTextCandidate } from '../composables/useStoryTextCandidate'
import { useStoryHandwriting } from '../composables/useStoryHandwriting'
import { chapterEpoch, lastExternalWriteOf, resetChapterWriteEpochs } from '../engine/writeEpoch'

function node(id: string, p: Partial<StoryNode> = {}): StoryNode {
  return { id, kind: 'scene', chapter_id: 'c1', parent_id: null, title: id, direction_state: 'approved', content_state: 'empty', revision: 1, participants: [], position: 0, ...p } as StoryNode
}
function payload(p: Partial<GraphPayload> = {}): GraphPayload {
  const nodes = p.nodes ?? [node('a')]
  return {
    graph: { id: 'g1', book_id: 'b1', revision: 2, premise: '', current_node_id: null, view_state: {}, chapter_flags: {} },
    nodes, edges: [], path: nodes.map((n) => n.id),
    paths: { by_chapter: { c1: nodes.map((n) => n.id) }, ambiguous: false, ambiguities: [], cycle: [] },
    frontiers: { c1: nodes[0]?.id ?? null },
    chapters: [{ id: 'c1', number: 1, title: '第一章', chars: 0, scenes_total: nodes.length, scenes_written: 0, scenes_empty: nodes.length, needs_review: 0, frontier_node_id: nodes[0]?.id ?? null, path: nodes.map((n) => n.id), ambiguous: false, has_scene_markers: false, needs_recheck: false }],
    ownership: {}, unowned: {}, candidates: [], ...p,
  } as GraphPayload
}
function makeStore(): StoreLike & { chapters: ReturnType<typeof ref<Array<{ id: string; content_text?: string | null }>>> } {
  return { chapters: ref([{ id: 'c1', content_text: '' }]), currentBookId: ref('b1'), selectedChapterId: ref('c1') }
}
function graphError(status: number, code: string, message: string) {
  return Object.assign(new Error(message), { status, code })
}

beforeEach(() => resetChapterWriteEpochs())
afterEach(() => vi.useRealTimers())

describe('createStoryGraphState', () => {
  it('空态不伪造起点；加载载荷后章与当前节点恢复', async () => {
    const store = makeStore()
    const flush = vi.fn(async () => {})
    const api = { getGraph: vi.fn(async () => ({ graph: null })), saveView: vi.fn(async () => ({ revision: 2, view_state: {} })) }
    const st = createStoryGraphState({ store, api: api as never, flush })
    expect(await st.load('b1')).toBeNull()
    expect(st.payload.value).toBeNull()
    expect(flush).toHaveBeenCalledTimes(1)
    ;(api.getGraph as any).mockResolvedValueOnce(payload({ graph: { ...payload().graph, current_node_id: 'a' } }))
    const data = await st.load('b1', 'c1')
    expect(data?.graph.id).toBe('g1')
    expect(st.graphId.value).toBe('g1')
    expect(st.currentNodeId.value).toBe('a')
    expect(st.isEmpty.value).toBe(false)
  })

  it('结构事务：base_revision 取当前载荷；409 留作者语言；成功后推进纪元并同步章节', async () => {
    const store = makeStore()
    const sync = vi.fn(async () => {})
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(async () => { throw graphError(409, 'revision_conflict', '图结构已被别处修改：请刷新后再试') }),
      saveView: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    const tokenBefore = st.epoch.current()
    expect(await st.applyChanges([{ op: 'set_premise', premise: 'x' }])).toBeNull()
    expect(st.error.value).toBe('图结构已被别处修改：请刷新后再试')
    expect((api.applyChanges as any).mock.calls[0][1]).toMatchObject({ base_revision: 2 })
    st.overrideChapterSync(sync)
    ;(api.applyChanges as any).mockResolvedValueOnce(payload({ graph: { ...payload().graph, revision: 3 } }))
    const out = await st.applyChanges([{ op: 'set_premise', premise: 'x' }], { baseContentHash: 'h' })
    expect(out?.graph.revision).toBe(3)
    expect((api.applyChanges as any).mock.calls[1][1].base_content_hash).toBe('h')
    expect(st.epoch.current()).toBe(tokenBefore)
    expect(sync).toHaveBeenCalledWith('c1')
    expect(chapterEpoch('c1')).toBe(1)
  })

  it('切书后旧请求晚到 → 丢弃，不写入新现场', async () => {
    const store = makeStore()
    let resolveOld!: (v: GraphPayload) => void
    const api = {
      getGraph: vi.fn(() => new Promise<GraphPayload>((r) => { resolveOld = r })),
      saveView: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    const p1 = st.load('b1')
    await Promise.resolve(); await Promise.resolve()
    const resolveB1 = resolveOld
    const p2 = st.load('b2')
    await Promise.resolve(); await Promise.resolve()
    const resolveB2 = resolveOld
    resolveB1(payload({ graph: { ...payload().graph, book_id: 'b1' } }))
    expect(await p1).toBeNull() // 旧书的响应晚到：丢弃
    resolveB2(payload({ graph: { ...payload().graph, book_id: 'b2' } }))
    expect(st.bookId.value).toBe('b2')
    expect((await p2)?.graph.book_id).toBe('b2')
  })

  it('视野保存与结构分离：saveView 不改 revision、不调 changes；切章重置层', async () => {
    vi.useFakeTimers()
    const store = makeStore()
    const api = { getGraph: vi.fn(async () => payload()), saveView: vi.fn(async () => ({ revision: 2, view_state: {} })), applyChanges: vi.fn() }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    st.saveView({ current_node_id: 'a' })
    expect(st.currentNodeId.value).toBe('a')
    await vi.advanceTimersByTimeAsync(700)
    expect(api.saveView).toHaveBeenCalledTimes(1)
    expect(api.applyChanges).not.toHaveBeenCalled()
    expect(st.revision.value).toBe(2)
    st.setLayer('storyboard')
    expect(st.layer.value).toBe('storyboard')
    st.setChapter('c1')
    expect(st.layer.value).toBe('storyboard')
    st.setChapter('c2')
    expect(st.layer.value).toBe('work')
    st.backToWork()
    expect(st.layer.value).toBe('work')
  })
})

describe('useStoryTextCandidate.cancelCreating (在飞生成按幂等键取消)', () => {
  it('写这一场还在等模型时：取消走 cancelCandidateByRequest，键与创建一致；在飞请求以 cancelled 候选返回', async () => {
    const store = makeStore()
    const cancelled = { id: 'c9', node_id: 'a', chapter_id: 'c1', status: 'cancelled', revision: 1, candidate_html: null } as StoryCandidate
    let release!: (v: any) => void
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(),
      saveView: vi.fn(),
      createCandidate: vi.fn(() => new Promise((resolve) => { release = resolve })),
      applyCandidate: vi.fn(),
      cancelCandidate: vi.fn(),
      cancelCandidateByRequest: vi.fn(async () => cancelled),
      discardCandidate: vi.fn(),
      patchCandidate: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    const c = useStoryTextCandidate(st, api as never)
    const pending = c.create(node('a'), { mode: 'write' })
    for (let i = 0; i < 5; i++) await Promise.resolve()
    expect(c.busy.creating.a).toBe(true)
    await c.cancelCreating(node('a'))
    expect((api.cancelCandidateByRequest as any).mock.calls[0][0]).toBe('a')
    expect((api.cancelCandidateByRequest as any).mock.calls[0][1]).toBe((api.createCandidate as any).mock.calls[0][1].request_id)
    release(cancelled)
    const out = await pending
    expect(out?.status).toBe('cancelled')
    expect(c.busy.creating.a).toBe(false)
  })

  it('没有在飞请求时取消是空操作', async () => {
    const store = makeStore()
    const cancelCandidateByRequest = vi.fn()
    const st = createStoryGraphState({ store, api: { cancelCandidateByRequest } as never, flush: async () => {} })
    const c = useStoryTextCandidate(st, { cancelCandidateByRequest } as any)
    await c.cancelCreating(node('a'))
    expect(cancelCandidateByRequest).not.toHaveBeenCalled()
  })
})

describe('useStoryTextCandidate', () => {
  it('生成候选后刷新结构；采纳成功递增章写入 Epoch 并同步 store', async () => {
    const store = makeStore()
    const candRow = { id: 'k', node_id: 'a', chapter_id: 'c1', status: 'pending', revision: 1 } as StoryCandidate
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(),
      saveView: vi.fn(),
      createCandidate: vi.fn(async () => candRow),
      applyCandidate: vi.fn(async () => payload({ candidates: [{ ...candRow, status: 'applied' }] })),
      cancelCandidate: vi.fn(),
      discardCandidate: vi.fn(),
      patchCandidate: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    st.syncChapterToStore = vi.fn(async () => '<p>采纳后的正文</p>')
    await st.load('b1')
    const c = useStoryTextCandidate(st, api as never)
    const out = await c.create(node('a'), { mode: 'write' })
    expect(out?.status).toBe('pending')
    expect((api.createCandidate as any).mock.calls[0][1]).toMatchObject({ mode: 'write' })
    expect((api.createCandidate as any).mock.calls[0][1].request_id).toBeTruthy()
    expect(await c.apply(candRow)).toBe(true)
    // 同步到的正文被记为「上次外部写入」：稿纸据此判定本地草稿是否过期
    expect(lastExternalWriteOf('c1')).toBe('<p>采纳后的正文</p>')
    expect(chapterEpoch('c1')).toBe(1)
    expect(st.payload.value?.candidates[0].status).toBe('applied')
  })

  it('单步 / 剩余范围：创建前上报 scope、等待期间 creatingScope 可见；采纳通知说真实范围', async () => {
    const store = makeStore()
    let resolve!: (v: StoryCandidate) => void
    const stepRow = {
      id: 'step', node_id: 'a', chapter_id: 'c1', status: 'pending', revision: 1,
      structure_snapshot: { writing_scope: 'beat', target_beat_ids: ['b1'] },
    } as unknown as StoryCandidate
    const remRow = {
      id: 'rem', node_id: 'a', chapter_id: 'c1', status: 'pending', revision: 1,
      structure_snapshot: { writing_scope: 'remaining', target_beat_ids: ['b2'] },
    } as unknown as StoryCandidate
    const api = {
      getGraph: vi.fn(async () => payload()), applyChanges: vi.fn(), saveView: vi.fn(),
      createCandidate: vi.fn(() => new Promise<StoryCandidate>((r) => { resolve = r })),
      applyCandidate: vi.fn(async () => payload({ candidates: [] })),
      cancelCandidate: vi.fn(), discardCandidate: vi.fn(), patchCandidate: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    st.syncChapterToStore = vi.fn(async () => '<p>正文</p>')
    await st.load('b1')
    const c = useStoryTextCandidate(st, api as never)
    const creating = c.create(node('a'), { mode: 'write_step', scope: 'beat' })
    await Promise.resolve(); await Promise.resolve()
    expect((api.createCandidate as any).mock.calls[0][1]).toMatchObject({ mode: 'write_step' })
    expect(c.creatingScope.a).toBe('beat')
    resolve(stepRow)
    expect((await creating)?.id).toBe('step')
    expect(c.creatingScope.a).toBeUndefined()
    expect(await c.apply(stepRow)).toBe(true)
    expect(c.notice.value).toBe('这一步已收进正文；下一步由你决定')
    ;(api.createCandidate as any).mockImplementationOnce(async () => remRow)
    await c.create(node('a'), { mode: 'write_remaining', scope: 'remaining' })
    expect((api.createCandidate as any).mock.calls[1][1]).toMatchObject({ mode: 'write_remaining' })
    expect(await c.apply(remRow)).toBe(true)
    expect(c.notice.value).toBe('剩余草稿已收进正文；请通读后认可这一场')
  })

  it('切章后候选晚到：不写新现场，提示回到那一场；采纳时切现场 → 只同步 store', async () => {
    const store = makeStore()
    let resolve!: (v: StoryCandidate) => void
    const candRow = { id: 'k', node_id: 'a', chapter_id: 'c1', status: 'pending', revision: 1 } as StoryCandidate
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(), saveView: vi.fn(),
      createCandidate: vi.fn(() => new Promise<StoryCandidate>((r) => { resolve = r })),
      applyCandidate: vi.fn(async () => payload({ candidates: [{ ...candRow, status: 'applied' }] })),
      cancelCandidate: vi.fn(), discardCandidate: vi.fn(), patchCandidate: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    const sync = vi.fn(async () => {})
    st.overrideChapterSync(sync)
    await st.load('b1')
    const c = useStoryTextCandidate(st, api as never)
    const creating = c.create(node('a'), { mode: 'write' })
    await Promise.resolve(); await Promise.resolve()
    st.setChapter('c9')
    resolve(candRow)
    expect(await creating).toBeNull()
    expect(c.notice.value).toContain('回到那一场')
    expect(await c.apply(candRow)).toBe(true)
    expect(sync).toHaveBeenCalledWith('c1')
    expect(st.payload.value?.candidates.some((x) => x.status === 'applied')).toBe(false)
  })

  it('手编候选防抖 PATCH：只存 author_edited_html，带 revision；409 标 conflict 不覆盖', async () => {
    vi.useFakeTimers()
    const store = makeStore()
    const candRow = { id: 'k', node_id: 'a', chapter_id: 'c1', status: 'pending', revision: 1, candidate_html: '<p>原</p>' } as StoryCandidate
    const api = {
      getGraph: vi.fn(async () => payload({ candidates: [candRow] })), applyChanges: vi.fn(), saveView: vi.fn(),
      createCandidate: vi.fn(), applyCandidate: vi.fn(), cancelCandidate: vi.fn(), discardCandidate: vi.fn(),
      patchCandidate: vi.fn(async () => { throw graphError(409, 'revision_conflict', '候选在别处被修改过') }),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    const c = useStoryTextCandidate(st, api as never)
    c.editCandidate(candRow, '<p>改</p>')
    expect(c.patchStatus('k')).toBe('dirty')
    await vi.advanceTimersByTimeAsync(900)
    expect((api.patchCandidate as any).mock.calls[0][1]).toEqual({ author_edited_html: '<p>改</p>', revision: 1 })
    expect(c.patchStatus('k')).toBe('conflict')
    expect(c.pendingEdit('k')).toBe('<p>改</p>')
  })
})

describe('useStoryProposals', () => {
  it('建议带结构版本；版本变化即过期；选定 = 建节点 + approve_next', async () => {
    const store = makeStore()
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(async () => payload({ graph: { ...payload().graph, revision: 3 } })),
      saveView: vi.fn(),
      proposeNextScenes: vi.fn(async () => ({ scope: 'next_scenes', chapter_id: 'c1', anchor_node_id: null, opening: true, graph_revision: 2, candidates: [{ title: '甲', summary: 'a' }], saved: false })),
      proposeSceneExpansion: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    const p = useStoryProposals(st, api as never)
    const out = await p.proposeNext({ instruction: '更冷一点' })
    expect(out?.candidates[0].title).toBe('甲')
    expect(out?.opening).toBe(true)
    expect((api.proposeNextScenes as any).mock.calls[0][1].instruction).toBe('更冷一点')
    expect(p.nextStale.value).toBe(false)
    expect(await p.approveCandidate(out!.candidates[0], 'c1')).toBe(true)
    const ops = (api.applyChanges as any).mock.calls[0][1].operations
    expect(ops[0]).toMatchObject({ op: 'add_node', node: { client_id: 'pick', title: '甲', direction_state: 'proposed' } })
    expect(ops[1]).toMatchObject({ op: 'approve_next', node_id: 'pick' })
    expect(p.nextResult.value).toBeNull()
  })
  it('结构版本变化后旧建议标过期；切章晚到建议丢弃', async () => {
    const store = makeStore()
    let resolve!: (v: any) => void
    const api = {
      getGraph: vi.fn(async () => payload()), applyChanges: vi.fn(), saveView: vi.fn(),
      proposeNextScenes: vi.fn(() => new Promise((r) => { resolve = r })),
      proposeSceneExpansion: vi.fn(),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    await st.load('b1')
    const p = useStoryProposals(st, api as never)
    const req = p.proposeNext({})
    st.setChapter('c9')
    resolve({ scope: 'next_scenes', chapter_id: 'c1', anchor_node_id: null, opening: true, graph_revision: 2, candidates: [], saved: false })
    expect(await req).toBeNull()
    expect(p.stale.value).toBe(true)
    api.proposeNextScenes.mockResolvedValueOnce({ scope: 'next_scenes', chapter_id: 'c9', anchor_node_id: null, opening: false, graph_revision: 1, candidates: [{ title: 'x', summary: '' }], saved: false })
    await p.proposeNext({})
    expect(p.nextStale.value).toBe(true)
  })
})

describe('useStoryHandwriting', () => {
  it('亲笔落稿：防抖 set_scene_text 带基准哈希；成功回填新哈希并递增章 Epoch', async () => {
    vi.useFakeTimers()
    const store = makeStore()
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(async () => payload({ results: [{ op: 'set_scene_text', content_hash: 'h2' }] })),
      saveView: vi.fn(),
      getNodeText: vi.fn(async () => ({ node_id: 'a', status: 'missing', html: null, plain: '', chars: 0, content_hash: 'h1' })),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    st.overrideChapterSync(vi.fn(async () => {}))
    await st.load('b1')
    const h = useStoryHandwriting(st, api as never, 500)
    await h.loadText('a')
    expect(h.slot('a').baseHash).toBe('h1')
    h.edit('a', '<p>亲笔</p>')
    expect(h.statusOf('a')).toBe('dirty')
    await vi.advanceTimersByTimeAsync(600)
    expect((api.applyChanges as any).mock.calls[0][1]).toMatchObject({ base_revision: 2, base_content_hash: 'h1', operations: [{ op: 'set_scene_text', node_id: 'a', html: '<p>亲笔</p>' }] })
    expect(h.statusOf('a')).toBe('saved')
    expect(h.slot('a').baseHash).toBe('h2')
    expect(chapterEpoch('c1')).toBe(1)
  })
  it('保存失败保留文字与错误；冲突后以我的版本重新保存取最新哈希', async () => {
    vi.useFakeTimers()
    const store = makeStore()
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(async () => { throw graphError(409, 'content_hash_mismatch', '正文在别处被修改过：请先保存并刷新后再试') }),
      saveView: vi.fn(),
      getNodeText: vi.fn(async () => ({ node_id: 'a', status: 'ok', html: '<p>别处</p>', plain: '别处', chars: 2, content_hash: 'h9' })),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    st.overrideChapterSync(vi.fn(async () => {}))
    await st.load('b1')
    const h = useStoryHandwriting(st, api as never, 100)
    h.edit('a', '<p>我的</p>')
    await vi.advanceTimersByTimeAsync(200)
    expect(h.statusOf('a')).toBe('conflict')
    expect(h.slot('a').html).toBe('<p>我的</p>')
    expect(h.slot('a').baseHash).toBe('h9')
    ;(api.applyChanges as any).mockResolvedValueOnce(payload({ results: [{ op: 'set_scene_text', content_hash: 'h10' }] }))
    expect(await h.retryWithMine('a')).toBe(true)
    expect(h.statusOf('a')).toBe('saved')
  })
  it('认可前冲刷：从未改过 / 已保存都算成功；保存冲突不得静默通过', async () => {
    const store = makeStore()
    const api = {
      getGraph: vi.fn(async () => payload()),
      applyChanges: vi.fn(async () => { throw graphError(409, 'content_hash_mismatch', '正文在别处被修改过') }),
      saveView: vi.fn(),
      getNodeText: vi.fn(async () => ({ node_id: 'a', status: 'ok', html: '<p>别处</p>', plain: '别处', chars: 2, content_hash: 'h9' })),
    }
    const st = createStoryGraphState({ store, api: api as never, flush: async () => {} })
    st.overrideChapterSync(vi.fn(async () => {}))
    await st.load('b1')
    const h = useStoryHandwriting(st, api as never, 100)
    expect(await h.flush('a')).toBe(true)  // 从未改过：无未保存内容，认可不应被误挡
    expect((api.applyChanges as any).mock.calls.length).toBe(0)
    h.edit('a', '<p>我的</p>')
    expect(await h.flush('a')).toBe(false)  // 保存失败 / 冲突：须作者处理
    expect(['conflict', 'error']).toContain(h.statusOf('a'))
    expect(await h.flush('a')).toBe(false)  // 仍不得静默通过
  })
})
