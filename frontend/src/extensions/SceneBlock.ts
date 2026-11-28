import { Node, mergeAttributes } from '@tiptap/core'
import { Fragment as PMFragment, Slice as PMSlice } from '@tiptap/pm/model'
import { Plugin, PluginKey } from '@tiptap/pm/state'

/**
 * 场景块（故事画布·稳定场景身份；设计 docs/next-phase/21-story-canvas/03 §2.2）。
 *
 * 形态：
 *   <section data-story-node-id="稳定 UUID"><p>这一场的作者正文……</p></section>
 *
 * 标识只是正文归属元数据：当前文字仍从 Chapter.content_text 读取，节点表不复制
 * 正文；作者改字不改变标识。生命周期契约：
 * - 输入/删除/撤销/重做/自动保存/备份还原：标识随容器存活；
 * - 普通粘贴（含同编辑器内复制）：粘贴内容里的场景容器一律解包成普通段落
 *   （剥过程性 story_node_id），所以不会出现重复/嵌套标识；复制场景必须走
 *   明确的「复制场景」命令（服务端分配新节点与新标识）；
 * - 无 data-story-node-id 的 <section> 不解析为场景块（透明包装）；
 * - 定义性块（defining）：段首 Backspace 不会把整场并进上一场。
 */
export const SCENE_BLOCK_NAME = 'sceneBlock'

export interface SceneBlockRef {
  nodeId: string
  pos: number
  nodeSize: number
}

/** 扫描文档里全部场景块（不缓存位置，免疫编辑漂移） */
export function findSceneBlocks(doc: { descendants: (fn: (node: any, pos: number) => boolean | void) => void }): SceneBlockRef[] {
  const out: SceneBlockRef[] = []
  if (!doc) return out
  doc.descendants((node: any, pos: number) => {
    if (node.type.name === SCENE_BLOCK_NAME) {
      out.push({ nodeId: String(node.attrs.storyNodeId || ''), pos, nodeSize: node.nodeSize })
      return false
    }
    return true
  })
  return out
}

/** 粘贴净化（纯函数）：section → div，剥 data-story-node-id（内容一字不少） */
export function stripSceneMarkersForPasteHtml(html: string): string {
  return (html || '')
    .replace(/<section\b[^>]*>/gi, '<div>')
    .replace(/<\/section\s*>/gi, '</div>')
    .replace(/\sdata-story-node-id\s*=\s*(["'][^"']*["']|[^\s>]+)/gi, '')
}

function unwrapSceneBlocks(slice: PMSlice): PMSlice {
  let changed = false
  const nodes: any[] = []
  slice.content.forEach((node: any) => {
    if (node.type.name === SCENE_BLOCK_NAME) {
      changed = true
      node.forEach((child: any) => nodes.push(child))
    } else {
      nodes.push(node)
    }
  })
  if (!changed) return slice
  const openStart = Math.max(0, slice.openStart - 1)
  const openEnd = Math.max(0, slice.openEnd - 1)
  return new PMSlice(PMFragment.fromArray(nodes), openStart, openEnd)
}

export const SceneBlock = Node.create({
  name: SCENE_BLOCK_NAME,
  group: 'block',
  content: 'block+',
  defining: true,
  isolating: true,

  addAttributes() {
    // TipTap 要求返回对象（键 = 属性名）；返回数组会把属性名变成 "0"（实机踩坑：稿纸丢标识）
    return {
      storyNodeId: {
        default: null,
        parseHTML: (el: any) => el.getAttribute('data-story-node-id') || null,
        renderHTML: (attrs: any) => (attrs.storyNodeId ? { 'data-story-node-id': attrs.storyNodeId } : {}),
      },
    }
  },

  parseHTML() {
    return [
      {
        tag: 'section[data-story-node-id]',
        // 规则级 getAttrs 显式带回标识：只有属性级 parseHTML 时，部分 TipTap 版本
        // 会用规则返回值覆盖属性解析结果（实机曾丢标识：稿纸显示 <section> 无 id）
        getAttrs: (el: any) => {
          const id = el.getAttribute('data-story-node-id')
          return id ? { storyNodeId: id } : false
        },
      },
    ]
  },

  renderHTML({ HTMLAttributes }) {
    return ['section', mergeAttributes(HTMLAttributes), 0]
  },

  addProseMirrorPlugins() {
    const name = this.name
    return [
      new Plugin({
        key: new PluginKey('sceneBlockPasteGuard'),
        props: {
          transformPasted(slice) {
            return unwrapSceneBlocks(slice)
          },
        },
        // 同编辑器内拖拽也走粘贴语义：场景容器不解包就会复制出重复标识
        appendTransaction: (trs, _old, newState) => {
          const dupes = new Map<string, number>()
          newState.doc.descendants((node: any) => {
            if (node.type.name === name && node.attrs.storyNodeId) {
              dupes.set(String(node.attrs.storyNodeId), (dupes.get(String(node.attrs.storyNodeId)) ?? 0) + 1)
            }
            return true
          })
          for (const count of dupes.values()) {
            if (count > 1) {
              // 防御兜底：正常路径（粘贴解包）不会走到这里；出现重复时剥掉全部标识
              // 的副本（第一个保留），由后端归属检查给出作者可处理的降级
              const seen = new Set<string>()
              const tr = newState.tr
              newState.doc.descendants((node: any, pos: number) => {
                if (node.type.name === name && node.attrs.storyNodeId) {
                  const id = String(node.attrs.storyNodeId)
                  if (seen.has(id)) tr.setNodeMarkup(pos, undefined, { ...node.attrs, storyNodeId: null })
                  else seen.add(id)
                }
                return true
              })
              return tr
            }
          }
          return null
        },
      }),
    ]
  },
})

export default SceneBlock
