/**
 * 故事画布 engine：场景块的客户端解析与粘贴净化（与后端 services/story_graph/
 * scene_blocks.py 同一契约；这里只服务阅读/降级显示与粘贴剥标识，不做写侧拼装——
 * 写侧一律走服务端 CAS）。
 *
 * 契约：
 * - 场景容器 `<section data-story-node-id="UUID">…</section>` 只是归属元数据；
 *   里面的段落是作者正文；
 * - 阅读模式按 Chapter 实际内容切分成「场景段 / 未归属亲笔段」，一段不少；
 * - 普通粘贴剥除过程性 story_node_id（容器变透明，内容保留）；复制场景必须走
 *   明确的「复制场景」命令（服务端分配新节点与新标识）。
 */
import type { GraphPayload, StoryNode } from '../../../services/api/domain/storyGraph.api'

export type SceneSegment =
  | { type: 'scene'; nodeId: string; inner: string; start: number; end: number }
  | { type: 'unowned'; html: string; start: number; end: number; index: number }

const SECTION_TAG_RE = /<(\/?)section\b([^>]*)>/gi
const ID_ATTR_RE = /data-story-node-id\s*=\s*["']([^"']+)["']/i

export function containsSceneMarkers(html: string | null | undefined): boolean {
  return ID_ATTR_RE.test(html || '')
}

/** 解析正文里的场景容器（栈式配对；无 id 的 section 只当透明包装） */
export function parseSceneSegments(html: string | null | undefined): SceneSegment[] {
  const text = html || ''
  const spans: Array<{ nodeId: string | null; start: number; innerStart: number; innerEnd: number; end: number }> = []
  const stack: Array<{ nodeId: string | null; start: number; innerStart: number }> = []
  SECTION_TAG_RE.lastIndex = 0
  let m: RegExpExecArray | null
  while ((m = SECTION_TAG_RE.exec(text)) !== null) {
    const closing = m[1] === '/'
    if (!closing) {
      const found = ID_ATTR_RE.exec(m[2] || '')
      stack.push({ nodeId: found ? found[1] : null, start: m.index, innerStart: m.index + m[0].length })
    } else {
      const frame = stack.pop()
      if (!frame) continue
      spans.push({ nodeId: frame.nodeId, start: frame.start, innerStart: frame.innerStart, innerEnd: m.index, end: m.index + m[0].length })
    }
  }
  for (const frame of stack) {
    spans.push({ nodeId: frame.nodeId, start: frame.start, innerStart: frame.innerStart, innerEnd: text.length, end: text.length })
  }
  spans.sort((a, b) => a.start - b.start)
  const out: SceneSegment[] = []
  let cursor = 0
  let unownedIndex = 0
  for (const s of spans) {
    if (s.start > cursor) {
      const seg = text.slice(cursor, s.start)
      if (stripTags(seg).trim()) out.push({ type: 'unowned', html: seg.trim(), start: cursor, end: s.start, index: unownedIndex++ })
    }
    if (s.nodeId) {
      out.push({ type: 'scene', nodeId: s.nodeId, inner: text.slice(s.innerStart, s.innerEnd), start: s.start, end: s.end })
    } else if (stripTags(text.slice(s.innerStart, s.innerEnd)).trim()) {
      out.push({ type: 'unowned', html: text.slice(s.innerStart, s.innerEnd).trim(), start: s.start, end: s.end, index: unownedIndex++ })
    }
    cursor = Math.max(cursor, s.end)
  }
  if (cursor < text.length) {
    const seg = text.slice(cursor)
    if (stripTags(seg).trim()) out.push({ type: 'unowned', html: seg.trim(), start: cursor, end: text.length, index: unownedIndex++ })
  }
  return out
}

/** 去掉全部 section 容器标签，内文一字不少 */
export function stripSceneMarkers(html: string | null | undefined): string {
  return (html || '').replace(/<\/?section\b[^>]*>/gi, '')
}

/** 粘贴净化：容器透明化 + 剥过程性标识（内容保留，不带别人的场景身份） */
export function stripSceneMarkersForPaste(html: string): string {
  return (html || '')
    .replace(/<section\b[^>]*>/gi, '<div>')
    .replace(/<\/section\s*>/gi, '</div>')
    .replace(/\sdata-story-node-id\s*=\s*(["'][^"']*["']|[^\s>]+)/gi, '')
}

export function stripTags(html: string | null | undefined): string {
  return (html || '').replace(/<[^>]+>/g, '')
}

export function plainText(html: string | null | undefined): string {
  const s = stripSceneMarkers(html || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|div|h[1-6]|li|blockquote)>/gi, '\n')
    .replace(/<[^>]+>/g, '')
  const div = typeof document !== 'undefined' ? document.createElement('div') : null
  const unescaped = div ? (div.innerHTML = s, div.textContent ?? s) : s.replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
  return unescaped.replace(/\n{3,}/g, '\n\n').trim()
}

export function charCount(html: string | null | undefined): number {
  return plainText(html).replace(/\s+/g, '').length
}

export interface ReadingBlock {
  key: string
  kind: 'scene' | 'unowned'
  nodeId?: string
  title?: string
  html: string
  chars: number
  written: boolean
  /** 未归属段在本章的序号（绑定归属用） */
  index?: number
}

export interface ReadingChapter {
  chapterId: string
  number: number
  title: string
  blocks: ReadingBlock[]
  chars: number
  unwrittenScenes: Array<{ nodeId: string; title: string }>
}

/** 阅读模式：按 Chapter 实际内容呈现（场景段 + 未归属亲笔段），未写节点只做占位 */
export function buildReading(
  chapters: Array<{ id: string; number: number; title: string; content_text?: string | null }>,
  payload: GraphPayload | null,
  opts: { showUnwritten: boolean },
): ReadingChapter[] {
  const byId = new Map<string, StoryNode>()
  for (const n of payload?.nodes ?? []) byId.set(n.id, n)
  return chapters.map((c) => {
    const segments = parseSceneSegments(c.content_text)
    const blocks: ReadingBlock[] = []
    const sceneNodes = segments.filter((s): s is Extract<SceneSegment, { type: 'scene' }> => s.type === 'scene')
    const sceneIndexById = new Map(sceneNodes.map((s, i) => [s.nodeId, i]))
    for (const seg of segments) {
      if (seg.type === 'scene') {
        const node = byId.get(seg.nodeId)
        const written = !!node && (node.content_state === 'accepted' || node.content_state === 'draft' || node.content_state === 'needs_review')
        blocks.push({
          key: `${c.id}:s:${seg.nodeId}:${seg.start}`,
          kind: 'scene',
          nodeId: seg.nodeId,
          title: node?.title || '（已移除的场景）',
          html: seg.inner,
          chars: charCount(seg.inner),
          written,
        })
      } else {
        blocks.push({ key: `${c.id}:u:${seg.index}:${seg.start}`, kind: 'unowned', html: seg.html, chars: charCount(seg.html), written: true, index: seg.index })
      }
    }
    const unwritten: Array<{ nodeId: string; title: string }> = []
    if (opts.showUnwritten) {
      for (const n of payload?.nodes ?? []) {
        if (n.kind === 'scene' && n.chapter_id === c.id && n.direction_state === 'approved' && n.content_state === 'empty' && !sceneIndexById.has(n.id)) {
          unwritten.push({ nodeId: n.id, title: n.title || '未写场景' })
        }
      }
    }
    return {
      chapterId: c.id,
      number: c.number,
      title: c.title,
      blocks,
      chars: charCount(c.content_text),
      unwrittenScenes: unwritten,
    }
  })
}
