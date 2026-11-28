/**
 * 对拍口径：先后约束的展示逻辑纯函数（docs/next-phase/18-temporal-constraints-input.md M1 §6 / §7「前端」）。
 * - 规范化显示：before / after 两种说法、大小写空白都归到同一方向；after 与反向 before 同义；
 * - 与当前事件有关的约束：只取牵涉当前事件的行，换算成作者语言，另一端不在账上时给回退标题；
 * - 失败分流：409 / code=temporal_cycle 识别为「会与已有记录形成矛盾」；技术原文经 formatGenerationError 中文化。
 */
import { describe, expect, it } from 'vitest'
import type { WorldEventEdge } from '../../../../services/api/domain/world.api'
import {
  candidateTargets,
  constraintsTouching,
  edgeCreateRequest,
  edgeSentence,
  emptyConstraintsText,
  isCycleConflict,
  normalizeEdge,
  sameConstraint,
  savedConstraintText,
  temporalErrorText,
} from '../temporalEdges'

function edge(subject: string, object: string, kind: string, id = `${subject}-${object}-${kind}`): WorldEventEdge {
  return { id, book_id: 'b1', subject_event_id: subject, object_event_id: object, kind, created_at: '' }
}

describe('方向规范化（与后端 temporal_edges.py 同构）', () => {
  it('before / after 两种说法归到同一方向，大小写与空白无关', () => {
    expect(normalizeEdge('a', 'b', 'before')).toEqual({ earlier: 'a', later: 'b' })
    expect(normalizeEdge('a', 'b', 'after')).toEqual({ earlier: 'b', later: 'a' })
    expect(normalizeEdge('a', 'b', ' After ')).toEqual({ earlier: 'b', later: 'a' })
    expect(normalizeEdge('a', 'b', 'BEFORE')).toEqual({ earlier: 'a', later: 'b' })
  })

  it('类型无法识别 = null（不猜方向）', () => {
    expect(normalizeEdge('a', 'b', 'during')).toBeNull()
    expect(normalizeEdge('a', 'b', '')).toBeNull()
    expect(normalizeEdge('a', 'b', null)).toBeNull()
  })

  it('after 与反向 before 是同一条事实', () => {
    expect(sameConstraint(normalizeEdge('a', 'b', 'after'), normalizeEdge('b', 'a', 'before'))).toBe(true)
    expect(sameConstraint(normalizeEdge('a', 'b', 'before'), normalizeEdge('a', 'b', 'after'))).toBe(false)
    expect(sameConstraint(null, normalizeEdge('a', 'b', 'before'))).toBe(false)
  })
})

describe('作者语言句子', () => {
  const titleOf = (id: string) => ({ a: '甲', b: '乙' }[id] ?? null)

  it('按库里的方向换算：之前 / 之后', () => {
    expect(edgeSentence(edge('a', 'b', 'before'), (id) => titleOf(id) ?? '?')).toBe('「甲」在「乙」之前')
    expect(edgeSentence(edge('a', 'b', 'after'), (id) => titleOf(id) ?? '?')).toBe('「甲」在「乙」之后')
    expect(edgeSentence(edge('a', 'b', 'during'), (id) => titleOf(id) ?? '?')).toBe('「甲」与「乙」之间有一条先后要求（类型无法识别）')
  })

  it('只取牵涉当前事件的约束，标出当前事件在前还是在后，另一端不在账上时给回退标题', () => {
    const rows = [
      edge('a', 'b', 'before', 'e1'),
      edge('c', 'b', 'before', 'e2'),   // 不牵涉 a
      edge('a', 'gone', 'before', 'e3'),
      edge('a', 'b', 'after', 'e4'),    // 类型 after：a 在 b 之后
    ]
    const views = constraintsTouching(rows, 'a', titleOf)
    expect(views.map((v) => v.id)).toEqual(['e1', 'e3', 'e4'])
    expect(views[0]).toEqual({ id: 'e1', otherEventId: 'b', text: '「甲」在「乙」之前', side: 'before', otherLoaded: true })
    expect(views[1]).toEqual({ id: 'e3', otherEventId: 'gone', text: '「甲」在「一条已修订的记录」之前', side: 'before', otherLoaded: false })
    expect(views[2]).toEqual({ id: 'e4', otherEventId: 'b', text: '「甲」在「乙」之后', side: 'after', otherLoaded: true })
    expect(constraintsTouching(rows, 'c', titleOf).map((v) => v.id)).toEqual(['e2'])
  })
})

describe('目标事件与创建请求', () => {
  it('候选目标排除当前事件，按时间正序、同刻按记录顺序', () => {
    const events = [
      { id: 'a', time_start: 20, sequence_num: 2 },
      { id: 'b', time_start: 10, sequence_num: 1 },
      { id: 'c', time_start: 20, sequence_num: 1 },
      { id: 'me', time_start: 0, sequence_num: 0 },
    ]
    expect(candidateTargets(events, 'me').map((e) => e.id)).toEqual(['b', 'c', 'a'])
    expect(candidateTargets(events, 'a').map((e) => e.id)).toEqual(['me', 'b', 'c'])
  })

  it('当前事件为主语，位置取作者选择；服务端负责规范化', () => {
    expect(edgeCreateRequest('a', 'b', 'before')).toEqual({ subject_event_id: 'a', object_event_id: 'b', kind: 'before' })
    expect(edgeCreateRequest('a', 'b', 'after')).toEqual({ subject_event_id: 'a', object_event_id: 'b', kind: 'after' })
  })
})

describe('失败分流与文案', () => {
  it('409 或 code=temporal_cycle = 会与已有记录形成矛盾', () => {
    expect(isCycleConflict({ status: 409 })).toBe(true)
    expect(isCycleConflict({ code: 'temporal_cycle' })).toBe(true)
    expect(isCycleConflict({ status: 400 })).toBe(false)
    expect(isCycleConflict(new Error('x'))).toBe(false)
    expect(isCycleConflict(null)).toBe(false)
  })

  it('后端中文说明原样；网络异常等技术原文中文化；非 Error 兜底', () => {
    expect(temporalErrorText(new Error('这条先后要求会与已有记录形成矛盾'))).toBe('这条先后要求会与已有记录形成矛盾')
    expect(temporalErrorText(new Error('Failed to fetch'))).toBe('无法连接后端服务，请确认后端已启动且网络正常')
    expect(temporalErrorText('boom')).toBe('未知错误')
    expect(temporalErrorText('boom', '没拿到结果')).toBe('没拿到结果')
  })

  it('空约束与保存成功的话都是作者语言', () => {
    expect(emptyConstraintsText('甲')).toBe('「甲」还没有和别的事件排过先后。')
    expect(savedConstraintText('「甲」在「乙」之前', false)).toBe('已记下：「甲」在「乙」之前')
    expect(savedConstraintText('「甲」在「乙」之前', true)).toBe('这条先后要求已有记录：「甲」在「乙」之前')
  })
})
