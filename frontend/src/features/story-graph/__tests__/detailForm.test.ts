/**
 * 当前场工作区「方向」表单纯函数对拍（22 文档 P0-1 / P1-6）。
 */
import { describe, expect, it } from 'vitest'
import type { StoryNode } from '../../../services/api/domain/storyGraph.api'
import { detailDirty, formToFields, nodeToForm, targetLabel, textToParticipants } from '../engine/detailForm'

const node = (over: Partial<StoryNode> = {}): StoryNode => ({
  id: 'n1', graph_id: 'g', chapter_id: 'c', kind: 'scene', title: '站台', summary: '司机回到站台', change: '',
  direction_state: 'approved', content_state: 'empty', origin: 'author', position: 0, revision: 1,
  participants: [], preserve: [], withhold: [], created_at: '', updated_at: '',
  ...over,
}) as unknown as StoryNode

describe('detailDirty：任一可保存字段变化都算修改', () => {
  it('出厂：无修改', () => {
    const n = node({ participants: [{ name: '林尘', action: '撑伞' }], preserve: ['伞'], withhold: ['真相'], target_chars: 0, goal: '', reason: '' })
    const d = detailDirty(nodeToForm(n), n)
    expect(d).toEqual({ plot: false, visual: false, changed: [] })
  })

  it.each([
    ['title', '新标题'], ['summary', '新事件'], ['change', '新变化'], ['goal', '目标'], ['reason', '原因'],
    ['entry_state', '入场'], ['participants', '林尘：撑伞\n旧友'], ['preserve', '伞\n雨'], ['withhold', '真相'], ['target_chars', 1200],
  ] as const)('只改 %s 也能保存（P0-1：此前 participants/preserve/withhold/target_chars 被漏掉）', (key, value) => {
    const n = node({ target_chars: 0 })
    const form = { ...nodeToForm(n), [key]: value }
    const d = detailDirty(form, n)
    expect(d.plot).toBe(true)
    expect(d.changed).toEqual([key])
  })

  it('多行字段按解析后比较：多一个空行不算修改', () => {
    const n = node({ preserve: ['伞', '雨'] })
    const form = { ...nodeToForm(n), preserve: '伞\n\n雨\n' }
    expect(detailDirty(form, n).plot).toBe(false)
  })

  it('篇幅从指定改回自动（0）算修改；自动与空等价', () => {
    const n = node({ target_chars: 1200 })
    expect(detailDirty({ ...nodeToForm(n), target_chars: 0 }, n).changed).toEqual(['target_chars'])
    expect(detailDirty(nodeToForm(node({ target_chars: null })), node({ target_chars: null })).plot).toBe(false)
  })

  it('画面字段单独算画面修改，不混进方向修改', () => {
    const n = node()
    const d = detailDirty({ ...nodeToForm(n), focus: '手指' }, n)
    expect(d.plot).toBe(false)
    expect(d.visual).toBe(true)
  })
})

describe('formToFields / participants / targetLabel', () => {
  it('出场人物「姓名：动作」与数组双向转换；篇幅自动时不传字段', () => {
    const form = { ...nodeToForm(node()), participants: '林尘：撑伞\n旧友\n\n', preserve: '', withhold: '真相', target_chars: 0 }
    const fields = formToFields(form)
    expect(fields.participants).toEqual([{ name: '林尘', action: '撑伞' }, { name: '旧友' }])
    expect(fields.preserve).toEqual([])
    expect(fields.withhold).toEqual(['真相'])
    expect(fields.target_chars).toBeNull() // 自动：显式清成自动，而不是沿用上次的指定值
    expect(textToParticipants('a:b:c')).toEqual([{ name: 'a', action: 'b:c' }])
    expect(formToFields({ ...form, target_chars: 800 }).target_chars).toBe(800)
  })

  it('篇幅上屏不用 0 冒充空白：自动时说真实默认', () => {
    expect(targetLabel(0)).toBe('自动：约 900 字（允许 ±20%，按场与篇幅调整）')
    expect(targetLabel(null)).toContain('自动')
    expect(targetLabel(1200)).toBe('约 1200 字（允许 ±20%）')
  })

  it('标题留空时服务端会取事件短句——前端文案据此说明（nodeToForm 回填后与节点一致）', () => {
    const n = node({ title: '司机回到站台' })
    expect(nodeToForm(n).title).toBe('司机回到站台')
  })
})
