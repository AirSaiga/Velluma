/** 引擎纯函数测试：标签/格式化/选择集（error 禁选·默认干净项·ref_key 依赖联动）/normalize/409 分类。 */
import { describe, expect, it } from 'vitest'
import {
  actionLabel,
  classifyApplyError,
  defaultSelectedIds,
  dependentOpIds,
  formatFieldValue,
  groupIssues,
  hasActiveProposal,
  isItemSelectable,
  normalizeConversation,
  normalizeMessage,
  normalizeMessages,
  operationLabel,
  refKeyOf,
  selectAll,
  statusLabel,
  summarizeApplied,
  targetLabel,
  toggleAllSelection,
  toggleOperation,
  unwrapConversation,
  collectRefKeys,
  opReferencesKey,
} from '../engine/settingChatEngine'
import type {
  SettingChatOperation,
  SettingChatPreviewItem,
  SettingConversation,
} from '../../../services/api/domain/settingChat.api'

// ---- 工厂小件 ----

function item(opId: string, valid: boolean): SettingChatPreviewItem {
  return {
    op_id: opId,
    target: 'world_entity',
    action: 'create',
    summary: `操作${opId}`,
    before: null,
    after: { name: '小满' },
    fields: [
      { path: 'name', label: '名字', before: null, after: '小满', kind: 'added' },
      { path: 'age', label: '年龄', before: 13, after: 14, kind: 'changed' },
    ],
    valid,
  }
}

function op(id: string, extra: Partial<SettingChatOperation> = {}): SettingChatOperation {
  return { id, action: 'create', target: 'world_entity', data: {}, summary: id, ...extra }
}

// ============================================================
// 标签映射
// ============================================================

describe('target/action 中文标签', () => {
  it('actionLabel/targetLabel 覆盖全部枚举且为中文', () => {
    expect(actionLabel('create')).toBe('新建')
    expect(actionLabel('supersede')).toBe('修订')
    expect(actionLabel('intake')).toBe('收编')
    expect(targetLabel('world_entity')).toBe('角色/实体')
    expect(targetLabel('canon_node')).toBe('真相条目')
    expect(targetLabel('style_sample')).toBe('亲笔样本')
    // 范围复核新增三 target
    expect(targetLabel('book_meta')).toBe('书籍信息')
    expect(targetLabel('map_scale')).toBe('地图尺度')
    expect(targetLabel('cliche_exemptions')).toBe('禁词豁免')
  })

  it('map_scale 的 merge 与 update 两种动作均可拼出通用标签（无需专门 UI）', () => {
    expect(operationLabel({ action: 'merge', target: 'map_scale' })).toBe('合并 · 地图尺度')
    expect(operationLabel({ action: 'update', target: 'map_scale' })).toBe('修改 · 地图尺度')
    expect(operationLabel({ action: 'update', target: 'cliche_exemptions' })).toBe('修改 · 禁词豁免')
    expect(operationLabel({ action: 'update', target: 'book_meta' })).toBe('修改 · 书籍信息')
  })

  it('未知值原样返回不抛错', () => {
    expect(actionLabel('foo' as never)).toBe('foo')
    expect(targetLabel('bar' as never)).toBe('bar')
  })

  it('operationLabel 拼为「动作 · 对象」', () => {
    expect(operationLabel({ action: 'update', target: 'style_card' })).toBe('修改 · 文风卡')
  })

  it('statusLabel 会话状态上屏', () => {
    expect(statusLabel('partially_applied')).toBe('部分采纳')
    expect(statusLabel('failed')).toContain('回滚')
    expect(statusLabel('weird')).toBe('weird')
  })
})

// ============================================================
// 字段值格式化
// ============================================================

describe('formatFieldValue', () => {
  it('null/undefined/空白 → （空）', () => {
    expect(formatFieldValue(null)).toBe('（空）')
    expect(formatFieldValue(undefined)).toBe('（空）')
    expect(formatFieldValue('   ')).toBe('（空）')
  })
  it('boolean → 是/否', () => {
    expect(formatFieldValue(true)).toBe('是')
    expect(formatFieldValue(false)).toBe('否')
  })
  it('object → 紧凑 JSON；长文本截断带省略号', () => {
    expect(formatFieldValue({ a: 1 })).toBe('{"a":1}')
    const long = 'x'.repeat(200)
    expect(formatFieldValue(long)).toBe('x'.repeat(120) + '…')
  })
  it('数字原样字符串化', () => {
    expect(formatFieldValue(14)).toBe('14')
  })
})

// ============================================================
// 选择集
// ============================================================

describe('选择集：error 禁选 / 默认干净项 / 全选 / ref_key 依赖', () => {
  const items = [item('a', true), item('b', false), item('c', true)]

  it('isItemSelectable：error 项禁选', () => {
    expect(isItemSelectable(items[0])).toBe(true)
    expect(isItemSelectable(items[1])).toBe(false)
  })

  it('默认选干净项（error 项绝不进默认集）', () => {
    expect(defaultSelectedIds(items)).toEqual(['a', 'c'])
  })

  it('selectAll 与默认集一致，不含禁选项', () => {
    expect(selectAll(items)).toEqual(['a', 'c'])
  })

  it('toggleOperation：error 项切换无效', () => {
    const next = toggleOperation(items, [op('a'), op('b'), op('c')], ['a'], 'b')
    expect(next).toEqual(['a'])
  })

  it('toggleOperation：普通项可勾可取消', () => {
    expect(toggleOperation(items, [op('a'), op('c')], ['a'], 'c')).toEqual(['a', 'c'])
    expect(toggleOperation(items, [op('a'), op('c')], ['a', 'c'], 'a')).toEqual(['c'])
  })

  it('ref_key 依赖：选中创建项连带选中引用者；取消创建项连带取消', () => {
    const ops = [
      op('create', { key: 'xm' }),
      op('event', { ref: { ref_key: 'xm' }, action: 'append', target: 'world_event' }),
    ]
    const depItems = [item('create', true), item('event', true)]
    // 选中 create → event 联动入选
    expect(toggleOperation(depItems, ops, [], 'create')).toEqual(['create', 'event'])
    // 取消 create → event 连带取消
    expect(toggleOperation(depItems, ops, ['create', 'event'], 'create')).toEqual([])
  })

  it('refKeyOf/dependentOpIds：字符串 ref 不算依赖', () => {
    const ops = [
      op('a', { key: 'k1' }),
      op('b', { ref: '老陈' }),
      op('c', { ref: { ref_key: 'k1' } }),
    ]
    expect(refKeyOf(ops[0])).toBeNull()
    expect(refKeyOf(ops[1])).toBeNull()
    expect(refKeyOf(ops[2])).toBe('k1')
    expect(dependentOpIds(ops, 'a')).toEqual(['c'])
    expect(dependentOpIds(ops, 'b')).toEqual([])
  })

  it('ref_key 嵌在 data 任意深度也参与依赖联动（world_event participants/to_location_ref）', () => {
    const ops = [
      op('e-create', { key: 'xm' }),
      op('l-create', { key: 'loc', target: 'world_location' }),
      op('ev', {
        action: 'append',
        target: 'world_event',
        data: {
          event_type: 'move',
          participants: [{ ref_key: 'xm' }, { ref_key: 'loc' }],
          to_location_ref: { ref_key: 'loc' },
          nested: { deep: [{ holder: { ref_key: 'xm' } }] },
        },
      }),
    ]
    expect(collectRefKeys(ops[2])).toEqual(['xm', 'loc', 'loc', 'xm'])
    expect(opReferencesKey(ops[2], 'xm')).toBe(true)
    expect(opReferencesKey(ops[2], 'nope')).toBe(false)
    // 事件依赖两个创建项（多 provider），缺任一都不可能被联动选中保护
    expect(dependentOpIds(ops, 'e-create')).toEqual(['ev'])
    expect(dependentOpIds(ops, 'l-create')).toEqual(['ev'])
    // 反向：依赖事件自身无 key，不是任何人的 provider
    expect(dependentOpIds(ops, 'ev')).toEqual([])
    // create key=xm 自身无 ref_key，也能找到引用 xm 的依赖者（嵌套 data 命中）
    // 选中 ev：其嵌套引用的 xm/loc 创建项都未选 → 拒绝（返回原选中集）
    const items3 = [item('e-create', true), item('l-create', true), item('ev', true)]
    expect(toggleOperation(items3, ops, [], 'ev')).toEqual([])
    // 两个创建项都选中后，ev 可入选
    expect(toggleOperation(items3, ops, ['e-create', 'l-create'], 'ev')).toEqual(['e-create', 'l-create', 'ev'])
    // 取消 loc 创建 → ev 连带取消（悬空保护）
    expect(toggleOperation(items3, ops, ['e-create', 'l-create', 'ev'], 'l-create')).toEqual(['e-create'])
  })

  it('toggleAllSelection：全干净项已选 → 清空；否则选全干净项（回归：再点不再保持全选）', () => {
    const items = [item('a', true), item('b', false), item('c', true)]
    expect(toggleAllSelection(items, [])).toEqual(['a', 'c'])
    expect(toggleAllSelection(items, ['a', 'c'])).toEqual([])
    // 部分选中 → 补全为干净项全集
    expect(toggleAllSelection(items, ['a'])).toEqual(['a', 'c'])
    // 无可选干净项 → 空
    expect(toggleAllSelection([item('x', false)], ['a'])).toEqual([])
    expect(toggleAllSelection([], [])).toEqual([])
  })
})

// ============================================================
// normalize
// ============================================================

describe('消息与会话 normalize', () => {
  it('normalizeMessage：role 非法回落 assistant，questions 过滤非字符串', () => {
    const m = normalizeMessage({ id: 3 as never, role: 'robot' as never, content: 'hi', questions: ['a', 1 as never] })
    expect(m.role).toBe('assistant')
    expect(m.questions).toEqual(['a'])
  })

  it('normalizeMessages：非数组返回空数组', () => {
    expect(normalizeMessages(undefined)).toEqual([])
    expect(normalizeMessages('nope' as never)).toEqual([])
  })

  it('normalizeConversation：缺省字段兜底（title/base_revision/proposal 数组）', () => {
    const c = normalizeConversation({ id: 'c1', domain: 'outline' })
    expect(c.title).toBe('未命名会话')
    expect(c.status).toBe('draft')
    expect(c.messages).toEqual([])
    expect(c.proposal).toBeNull()
    expect(normalizeConversation(null).domain).toBe('world')
  })

  it('unwrapConversation：{conversation} 包装与裸 conversation 均兼容', () => {
    const bare = unwrapConversation({ id: 'c2', domain: 'style' } as never)
    expect(bare.id).toBe('c2')
    const wrapped = unwrapConversation({ conversation: { id: 'c3', domain: 'world' } as never })
    expect(wrapped.id).toBe('c3')
  })
})

// ============================================================
// 409 分类 / 采纳摘要
// ============================================================

describe('classifyApplyError 409 状态分类', () => {
  it('status=409 且 message 含 stale/stale_proposal/基线过期 → stale（提示基线过期）', () => {
    const err = Object.assign(new Error('stale_proposal: base_revision mismatch'), { status: 409 })
    const r = classifyApplyError(err)
    expect(r.kind).toBe('stale')
    expect(r.message).toContain('基线过期')
    const zh = classifyApplyError(Object.assign(new Error('提案基线过期'), { status: 409 }))
    expect(zh.kind).toBe('stale')
  })

  it('err.code=stale_proposal 优先判 stale（中文 message 不含基线过期字样也命中）', () => {
    const err = Object.assign(new Error('设定数据已变化，请刷新提案'), { status: 409, code: 'stale_proposal' })
    const r = classifyApplyError(err)
    expect(r.kind).toBe('stale')
    expect(r.message).toContain('基线过期')
  })

  it('其他 code 的 409（业务冲突）→ failed，不误导成刷新可解', () => {
    const err = Object.assign(new Error('该伏笔已被其他会话采纳'), { status: 409, code: 'conflict' })
    expect(classifyApplyError(err).kind).toBe('failed')
  })

  it('其他 409（业务冲突）→ failed，不误导成刷新可解', () => {
    const err = Object.assign(new Error('该伏笔已被其他会话采纳'), { status: 409 })
    const r = classifyApplyError(err)
    expect(r.kind).toBe('failed')
    expect(r.message).toContain('伏笔')
  })

  it('无 status 的 stale 字样消息不判 stale', () => {
    expect(classifyApplyError(new Error('stale_proposal')).kind).toBe('failed')
  })

  it('网络类消息 → network', () => {
    expect(classifyApplyError(new Error('请求超时（300秒）')).kind).toBe('network')
  })

  it('其余 → failed 且保留原始 message', () => {
    const r = classifyApplyError(Object.assign(new Error('事务回滚'), { status: 500 }))
    expect(r.kind).toBe('failed')
    expect(r.message).toBe('事务回滚')
  })

  it('非 Error 输入不抛', () => {
    expect(classifyApplyError('boom').kind).toBe('failed')
  })
})

describe('采纳摘要与会话可操作性', () => {
  it('summarizeApplied 计数 + 目标标签', () => {
    const s = summarizeApplied([
      { op_id: 'o1', target: 'world_entity' },
      { op_id: 'o2', target: 'canon_node', id: 'uuid-1234' },
    ])
    expect(s).toContain('已采纳 2 项')
    expect(s).toContain('角色/实体')
    expect(s).toContain('真相条目')
    expect(summarizeApplied([])).toBe('没有采纳任何操作。')
  })

  it('hasActiveProposal：proposed/partially_applied/failed 可操作', () => {
    const conv = (status: string) =>
      ({ proposal: { id: 'p' }, status }) as unknown as SettingConversation
    expect(hasActiveProposal(conv('proposed'))).toBe(true)
    expect(hasActiveProposal(conv('failed'))).toBe(true)
    expect(hasActiveProposal(conv('applied'))).toBe(false)
    expect(hasActiveProposal(null)).toBe(false)
  })
})
