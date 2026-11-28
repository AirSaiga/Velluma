/**
 * 宿主实时预览输出契约：
 * - 内容签名覆盖提案任意嵌套变化与勾选集，同内容新引用可去重；
 * - Container 以 immediate + deep watch 统一覆盖 init/切换/重试/revalidate/
 *   勾选/apply/reject，不针对 modal/page/dock 分叉；
 * - 关闭与卸载都显式输出空预览，防宿主幽灵残留。
 * node 环境纯函数 + 源码静态契约，不引入 jsdom。
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { SettingChatProposal } from '../../../services/api/domain/settingChat.api'
import { previewOutputSignature } from '../engine/workspaceMode'

const baseProposal: SettingChatProposal = {
  id: 'p1',
  reply: '已梳理',
  operations: [
    { id: 'op1', action: 'create', target: 'world_entity', data: { name: '小满' }, summary: '新建小满' },
  ],
  issues: [],
  items: [
    {
      op_id: 'op1',
      target: 'world_entity',
      action: 'create',
      summary: '新建小满',
      before: null,
      after: { name: '小满' },
      fields: [{ path: 'name', label: '名字', before: null, after: '小满', kind: 'added' }],
      valid: true,
    },
  ],
  world_diff: [
    { time: 12, kind: 'entity', summary: '小满登场', before: null, after: { name: '小满' } },
  ],
  base_revision: 'rev1',
  valid: true,
  questions: [],
}

function cloneProposal(): SettingChatProposal {
  return JSON.parse(JSON.stringify(baseProposal)) as SettingChatProposal
}

describe('previewOutputSignature', () => {
  it('同一内容的新对象引用保持同签名，可供深 watch 去重', () => {
    expect(previewOutputSignature(baseProposal, ['op1'])).toBe(
      previewOutputSignature(cloneProposal(), ['op1']),
    )
    expect(previewOutputSignature(null, [])).toBe(previewOutputSignature(null, []))
  })

  it('预览字段的深层变化会改变签名', () => {
    const changed = cloneProposal()
    changed.items[0].fields[0].after = '阿满'
    expect(previewOutputSignature(changed, ['op1'])).not.toBe(
      previewOutputSignature(baseProposal, ['op1']),
    )
  })

  it('世界推演结果的深层变化会改变签名', () => {
    const changed = cloneProposal()
    changed.world_diff[0].after = { name: '阿满' }
    expect(previewOutputSignature(changed, ['op1'])).not.toBe(
      previewOutputSignature(baseProposal, ['op1']),
    )
  })

  it('勾选集内容与顺序都进入签名', () => {
    expect(previewOutputSignature(baseProposal, [])).not.toBe(
      previewOutputSignature(baseProposal, ['op1']),
    )
    expect(previewOutputSignature(baseProposal, ['op1', 'op2'])).not.toBe(
      previewOutputSignature(baseProposal, ['op2', 'op1']),
    )
  })
})

describe('SettingChatContainer preview-change 源码契约', () => {
  const source = readFileSync(
    join(__dirname, '..', 'containers', 'SettingChatContainer.vue'),
    'utf-8',
  )

  it('声明完整载荷，并以 immediate + deep watch 直接跟踪 proposal/selectedIds', () => {
    expect(source).toContain(
      "'preview-change': [payload: { proposal: SettingChatProposal | null; selectedIds: string[] }]",
    )
    expect(source).toMatch(
      /watch\(\s*\[previewProposal, chat\.selectedIds\],\s*\(\) => publishPreview\(\),\s*\{ deep: true, immediate: true \},?\s*\)/,
    )
    expect(source).toContain('if (!force && signature === lastPreviewSignature) return')
    expect(source).toContain('hasActiveProposal(chat.active.value)')
    // 所有状态机路径只有这一处正常发布入口，world + dock 不做可见性/模式截断。
    expect(source.match(/emit\('preview-change'/g)).toHaveLength(2)
    const publishBody = source.match(/function publishPreview\(force = false\) \{[\s\S]*?\n\}/)?.[0]
    expect(publishBody).toBeTruthy()
    expect(publishBody).not.toContain('surface')
  })

  it('关闭与卸载都强制清空宿主预览', () => {
    expect(source).toMatch(
      /function clearPreview\(\) \{[\s\S]*?emit\('preview-change', \{ proposal: null, selectedIds: \[\] \}\)[\s\S]*?\n\}/,
    )
    expect(source).toMatch(
      /function onClose\(\) \{\s*chat\.resetUiState\(\)\s*clearPreview\(\)\s*emit\('close'\)\s*\}/,
    )
    expect(source).toContain('onBeforeUnmount(clearPreview)')
  })

  it('副驾重开可主动重发当前有效提案（v-show 重显不会触发深 watch）', () => {
    expect(source).toContain('function republishPreview() {')
    expect(source).toContain('publishPreview(true)')
    expect(source).toContain('defineExpose({ republishPreview })')
  })

  it('只输出仍可处理的提案：已采纳/已拒绝/已被取代的提案不再投影到宿主舞台', () => {
    expect(source).toMatch(
      /const previewProposal = computed\(\(\) =>\s*chat\.active\.value && hasActiveProposal\(chat\.active\.value\) \? chat\.proposal\.value : null,?\s*\)/,
    )
  })
})
