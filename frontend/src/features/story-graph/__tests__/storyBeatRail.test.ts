/**
 * 当前场内部步骤导轨的静态接线契约：
 * 默认单排 chips、双来源不重复平铺、一次一个详情、可 Teleport 到固定提纲，
 * 同时锁定原编辑字段、AI 操作与全部结构事件，避免视觉收敛时删掉写作能力。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const panel = readFileSync(resolve(root, 'features/story-graph/presentation/StoryBeatsPanel.vue'), 'utf-8')

describe('当前场紧凑步骤导轨', () => {
  it('有进度时步骤是纵向列表（序号 + 标题 + 状态）；AI 临时展开仍用单行导轨且双来源不并排', () => {
    expect(panel).toContain('const railItems = computed<RailItem[]>')
    expect(panel).toContain('const hasBothSources = computed(')
    expect(panel).toContain("source === 'expansion' ? expansionList.value : props.beats")
    expect(panel).toContain('v-if="hasBothSources"')
    expect(panel).toContain('aria-label="切换内部步骤来源"')
    expect(panel).toContain("@click=\"selectSource('expansion')\"")
    expect(panel).toContain("@click=\"selectSource('beats')\"")
    // 有步骤进度 → 纵向列表；AI 临时展开 → 原单行导轨；二者互斥渲染
    expect((panel.match(/<ol v-if="showProgressionList" class="sg-beat-list"/g) ?? []).length).toBe(1)
    expect((panel.match(/<ol v-else class="sg-beat-rail"/g) ?? []).length).toBe(1)
    expect((panel.match(/v-for="item in railItems"/g) ?? []).length).toBe(1)
    expect((panel.match(/v-for="s in progressRows"/g) ?? []).length).toBe(1)
    expect(panel).toContain('class="sg-beat-row__no"')
    expect(panel).toContain('class="sg-beat-row__title"')
    expect(panel).toContain('class="sg-beat-row__status"')
    expect(panel).toContain("String(s.index + 1).padStart(2, '0')")
    expect(panel).toMatch(/\.sg-beat-list \{[^}]*flex-direction: column;/s)
    expect(panel).toMatch(/\.sg-beat-row \{[^}]*grid-template-columns: 24px minmax\(0, 1fr\) auto;/s)
    expect(panel).toContain('class="sg-beat-chip__no"')
    expect(panel).toContain('class="sg-beat-chip__title"')
    expect(panel).toMatch(/\.sg-beat-rail \{[^}]*flex-wrap: nowrap;[^}]*overflow-x: auto;/s)
    expect(panel).toMatch(/\.sg-beat-chip \{[^}]*max-width: 200px;[^}]*white-space: nowrap;/s)
  })

  it('一次只展开一个选中详情，保留 kind / summary / 动作画面折叠及原有步骤操作', () => {
    expect(panel).toContain('const selectedKey = ref<string | null>(null)')
    expect(panel).toContain('const selectedItem = computed(')
    expect(panel).toContain('function toggleBeat(item: RailItem)')
    expect((panel.match(/<article v-if="selectedItem"/g) ?? []).length).toBe(1)
    expect(panel).toContain('{{ selectedItem.beat.title }}')
    expect(panel).toContain("selectedItem.beat.summary || '没有补充说明。'")
    expect(panel).toContain('kindLabel(selectedItem.beat)')
    // 两个来源分支互斥；详情里仍各自保留原有折叠，而非把动作画面铺进 chips。
    expect((panel.match(/<details v-if=/g) ?? []).length).toBe(2)
    expect((panel.match(/<summary>动作 \/ 画面<\/summary>/g) ?? []).length).toBe(2)
    expect(panel).toContain('hasVisual(selectedItem.beat)')
    expect(panel).toContain("selectedItem.source === 'expansion'")
    expect(panel).toContain("selectedItem.source === 'beats'")
    expect(panel).toContain("emit('move-beat', selectedItem.key, -1)")
    expect(panel).toContain("emit('move-beat', selectedItem.key, 1)")
    expect(panel).toContain('removeBeat(selectedItem.key)')
    expect(panel).toContain('removeExpansion(selectedItem.index)')
    expect(panel).toContain('closeDetail')
  })

  it('detailTarget 用 Teleport 接管唯一详情 / 编辑表；selectBeat 同时支持正式 id 与临时 x${i}', () => {
    expect(panel).toContain('detailTarget?: string')
    expect(panel).toContain('showPrimary?: boolean')
    expect(panel).toContain('v-if="showPrimary !== false"')
    expect(panel).toContain('<Teleport v-if="selectedItem || editingKey === \'new\'" :to="detailTarget" :disabled="!detailTarget">')
    expect(panel).toContain('v-if="selectedItem || editingKey === \'new\'"')
    expect(panel).toContain('function selectBeat(id: string)')
    expect(panel).toContain('props.beats.some((beat) => beat.id === id)')
    expect(panel).toContain('const match = /^x(\\d+)$/.exec(id)')
    expect(panel).toContain('selectedKey.value = `x${index}`')
    expect(panel).toContain('defineExpose({ selectBeat })')
    expect(panel).toContain('<form v-if="editingKey"')
  })

  it('详情头部不再让操作与标题抢宽，同一句生成阻断原因只在推进区出现一次', () => {
    // 340px 左栏里标题 / 说明必须先吃满整行：头部可换行，标题列有 220px 下限
    expect(panel).toMatch(/\.sg-beat-detail__top \{[^}]*flex-wrap: wrap;/s)
    expect(panel).toMatch(/\.sg-beat-detail__copy \{[^}]*flex: 1 1 220px;[^}]*min-width: 0;/s)
    expect(panel).not.toContain('.sg-beat-detail__copy { flex-basis: calc(100% - 32px);')
    // 类型与状态成组换行，不再各占一行
    expect(panel).toContain('class="sg-beat-detail__tags"')
    expect(panel).toMatch(/\.sg-beat-detail__tags \{[^}]*display: inline-flex;/s)
    // 说明是头部之外的整行阅读块，不与操作同处一个 flex 子项
    expect(panel).toContain('<p class="sg-beat-detail__summary"')
    expect(panel).not.toContain('.sg-beat-detail__copy p {')
    // 同一句阻断原因只在推进区出现一次：面板底部只补推进区没说过的原因
    expect(panel).toContain('const repeatsProgressHint = computed(')
    expect(panel).toContain('props.writeHint === props.progression?.stepHint')
    expect(panel).toContain('v-if="writeHint && !canWrite && !repeatsProgressHint"')
  })

  it('单步不显示排序；多步使用可辨识的箭头图标，收起固定在标题行', () => {
    expect(panel).toContain('v-if="beats.length > 1" class="sg-beat-detail__reorder"')
    expect(panel).toContain('role="group" aria-label="调整步骤顺序"')
    expect(panel).toContain('class="sg-beat-detail__icon sg-beat-detail__close"')
    expect(panel).toContain('aria-label="收起这一步"')
    expect(panel).toContain('aria-label="往前移"')
    expect(panel).toContain('aria-label="往后移"')
    expect(panel).not.toContain('>‹</button>')
    expect(panel).not.toContain('>›</button>')
    expect((panel.match(/<svg viewBox="0 0 16 16" aria-hidden="true">/g) ?? []).length).toBe(3)
    expect(panel).toMatch(/\.sg-beat-detail__tools \{[^}]*flex: 0 0 100%;[^}]*justify-content: flex-start;/s)
    expect(panel).toMatch(/\.sg-beat-detail__icon svg \{[^}]*stroke: currentColor;/s)
  })

  it('AI 展开 / 保留 / 不要 / 重大转折 / 写这一场 / 加一步及原编辑 emits 全部保留', () => {
    for (const event of [
      'write', 'write-step', 'accept-beat', 'reset-progress',
      'expand-ai', 'keep-expansion', 'dismiss-expansion', 'save-beat', 'add-beat',
      'remove-beat', 'move-beat', 'update-expansion-beat', 'remove-expansion-beat',
    ]) {
      expect(panel).toContain(`(e: '${event}'`)
    }
    expect(panel).toContain("emit('expand-ai')")
    expect(panel).toContain("emit('keep-expansion')")
    expect(panel).toContain("emit('dismiss-expansion')")
    expect(panel).toContain("emit('write-step')")
    expect(panel).toContain("emit('accept-beat')")
    expect(panel).toContain("emit('reset-progress')")
    expect(panel).toContain('progression.canWriteStep')
    expect(panel).toContain('progression.canAcceptBeat')
    expect(panel).toContain('progression.trusted')
    expect(panel).toContain("props.progression?.hasProgress) return '让 AI 重新规划剩余步骤'")
    expect(panel).toContain('{{ expansionActionLabel }}')
    expect(panel).toContain('busyExpand || busy || progression?.allDone')
    expect(panel).toContain('stepProgressNote()')
    expect(panel).toContain('expansionMajorTurn?.found')
    expect(panel).toContain('expansionMajorTurn.description')
    expect(panel).toContain("emit('write', showExpansion && !expansionStale ? expansionList : undefined)")
    expect(panel).toContain("startEdit('new', null)")
    expect(panel).toContain("emit('add-beat', fields)")
    expect(panel).toContain("emit('save-beat', key, fields)")
    expect(panel).toContain("emit('remove-beat', id)")
    expect(panel).toContain("emit('remove-expansion-beat', i)")
    expect(panel).toContain("emit('update-expansion-beat', i,")
    for (const field of ['draft.kind', 'draft.title', 'draft.summary', 'draft.visible_action', 'draft.focus']) {
      expect(panel).toContain(field)
    }
    expect(panel).toContain('function confirmEdit()')
    expect(panel).toContain('const fields = draftFields()')
    // accepted 步骤的普通编辑 / 删除 / 重排由前端禁用 + 服务端拒绝（不只是隐藏按钮）
    expect(panel).toContain('isLockedItem(selectedItem)')
    expect(panel).toContain('LOCK_HINT')
  })
})
