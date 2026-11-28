/**
 * 场景块客户端解析对拍（与后端 scene_blocks.py 同契约）：场景段 / 未归属亲笔段 /
 * 嵌套容器 / 粘贴净化 / 阅读模式一段不少。
 */
import { describe, expect, it } from 'vitest'
import type { GraphPayload, StoryNode } from '../../../services/api/domain/storyGraph.api'
import { buildReading, charCount, containsSceneMarkers, parseSceneSegments, plainText, stripSceneMarkers, stripSceneMarkersForPaste, stripTags } from '../engine/sceneBlocks'
import { stripSceneMarkersForPasteHtml } from '../../../extensions/SceneBlock'

const A = '11111111-1111-4111-8111-111111111111'
const B = '22222222-2222-4222-8222-222222222222'
const sec = (id: string, inner: string) => `<section data-story-node-id="${id}">${inner}</section>`

describe('parseSceneSegments', () => {
  it('空与无容器', () => {
    expect(parseSceneSegments('')).toEqual([])
    expect(parseSceneSegments('<p>亲笔</p>')).toEqual([{ type: 'unowned', html: '<p>亲笔</p>', start: 0, end: 9, index: 0 }])
  })

  it('场景段与未归属段按正文顺序切分，一段不少', () => {
    const html = '<p>开头亲笔</p>\n' + sec(A, '<p>一场</p>') + '\n<p>中间</p>' + sec(B, '<p>二场</p><p>尾</p>') + '<p>结尾</p>'
    const segs = parseSceneSegments(html)
    expect(segs.map((s) => s.type)).toEqual(['unowned', 'scene', 'unowned', 'scene', 'unowned'])
    expect(segs[1]).toMatchObject({ nodeId: A, inner: '<p>一场</p>' })
    expect(segs[3]).toMatchObject({ nodeId: B, inner: '<p>二场</p><p>尾</p>' })
    expect((segs[4] as { html: string }).html).toBe('<p>结尾</p>')
    // 段的 inner 拼回去等于净化后的正文
    const rebuilt = segs.map((s) => (s.type === 'scene' ? s.inner : s.html)).join('')
    expect(stripTags(rebuilt)).toContain('开头亲笔')
    expect(rebuilt).toContain('一场')
    expect(rebuilt).toContain('二场')
    expect(rebuilt).toContain('结尾')
  })

  it('无 id 的 section 当透明包装；未闭合吞到末尾', () => {
    const segs = parseSceneSegments('<section><p>透明</p></section>' + `<section data-story-node-id="${A}"><p>没闭合</p>`)
    expect(segs[0].type).toBe('unowned')
    expect(segs[1]).toMatchObject({ type: 'scene', nodeId: A })
  })
})

describe('净化与粘贴', () => {
  it('stripSceneMarkers 去容器留内文；containsSceneMarkers 识别标识', () => {
    const html = sec(A, sec(B, '<p>x</p>'))
    expect(stripSceneMarkers(html)).toBe('<p>x</p>')
    expect(containsSceneMarkers(html)).toBe(true)
    expect(containsSceneMarkers('<section><p>x</p></section>')).toBe(false)
  })
  it('粘贴净化：容器变 div、剥标识（engine 与 TipTap 扩展同契约）', () => {
    const html = `<section class="x" data-story-node-id="${A}"><p>一</p></section>`
    expect(stripSceneMarkersForPaste(html)).toBe('<div><p>一</p></div>')
    expect(stripSceneMarkersForPasteHtml(html)).toBe('<div><p>一</p></div>')
    expect(stripSceneMarkersForPasteHtml(sec(A, 'a') + sec(B, 'b'))).not.toContain('data-story-node-id')
  })
  it('plainText / charCount（node 环境走实体还原兜底）', () => {
    const html = sec(A, '<p>雨夜。<strong>林尘</strong>把伞偏过去 &amp; 没说话。</p><p>旧友没有说话。</p>')
    const t = plainText(html)
    expect(t).toContain('雨夜。林尘把伞偏过去 & 没说话。')
    expect(t).not.toContain('<')
    expect(charCount(html)).toBe(22) // 去空白不去标点（与稿纸字数口径一致）
  })
})

describe('buildReading', () => {
  it('按章切分，未写场景只做占位，未归属段可定位', () => {
    const a = { id: A, kind: 'scene', chapter_id: 'c1', parent_id: null, title: '雨夜', direction_state: 'approved', content_state: 'accepted', revision: 1, participants: [] } as StoryNode
    const unwritten = { ...a, id: B, title: '重逢', content_state: 'empty' } as StoryNode
    const p = { nodes: [a, unwritten] } as unknown as GraphPayload
    const out = buildReading([{ id: 'c1', number: 1, title: '第一章', content_text: '<p>手写开头</p>' + sec(A, '<p>一场</p>') }], p, { showUnwritten: true })
    expect(out).toHaveLength(1)
    expect(out[0].chapterId).toBe('c1')
    expect(out[0].blocks.map((b) => b.kind)).toEqual(['unowned', 'scene'])
    expect(out[0].blocks[1]).toMatchObject({ nodeId: A, title: '雨夜', written: true })
    expect(out[0].unwrittenScenes).toEqual([{ nodeId: B, title: '重逢' }])
    const hidden = buildReading([{ id: 'c1', number: 1, title: '第一章', content_text: '' }], p, { showUnwritten: false })
    expect(hidden[0].unwrittenScenes).toEqual([])
  })
})
