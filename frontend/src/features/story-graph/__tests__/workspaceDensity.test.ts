/**
 * 当前场聚焦工作区契约（22 文档 §10）：
 * - 地图 / 当前场共用中央区域，默认方向摘要 + 步骤导轨 + 正文，不再三页签；
 * - 方向与步骤一次只展开一个编辑对象，宽屏提纲可选、窄窗回收；
 * - AI 批注是只读投影，实时草稿、原编辑器、未定位提示与全部动作不丢。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('当前场聚焦工作区', () => {
  it('中央固定边界，地图 DOM 保留；正文进入当前场即加载，不等页签', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    const container = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(detail).toContain('width: min(1180px, calc(100% - 40px))')
    expect(detail).toContain('class="sg-direction-summary"')
    expect(detail).toContain('class="sg-focus-manuscript"')
    expect(detail).toContain('class="sg-focus-body"')
    expect(detail).toContain(':show-primary="false"')
    expect(detail).toContain('@write="writeWithCurrentSteps"')
    expect(detail).toContain("props.expansion && !props.expansionStale ? props.expansion : undefined")
    expect(detail).not.toContain('sg-detail__tabs')
    expect(container).toContain('v-show="!detailOpen"')
    expect(container).toContain('nodeText.value = id ? await hand.loadText(id) : null')
    expect(container).toContain('!detailOpen && !loading && !state.loadError.value')
  })

  it('方向中央原位展开，固定提纲可选且窄窗回收，精细控制与保存字段完整', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(detail).toContain('data-testid="sg-direction-toggle"')
    expect(detail).toContain('v-if="directionOpen"')
    expect(detail).toContain('data-testid="sg-pin-outline"')
    expect(detail).toContain("window.matchMedia('(max-width: 1093px)')")
    expect(detail).toContain("outlineVisible.value ? '#sg-outline-beat-detail' : '#sg-top-beat-detail'")
    expect(detail).toContain('const fineOpen = ref(false)')
    expect(detail).toContain('detailDirty(form, props.node)')
    expect(detail).toContain('data-testid="sg-save-plot"')
    expect(detail).toContain('if (!event.defaultPrevented) emit(\'close\')')
  })

  it('批注取实时编辑器快照，原编辑器保持挂载；返回编辑不改文档，空草稿不回退原稿', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const editor = src('features/story-graph/presentation/SceneBlockEditor.vue')
    expect(panel).toContain('const recOpen = ref(false)')
    expect(panel).toContain('candidateEditor.value?.getHTML() ?? effectiveHtml.value')
    expect(panel).toContain('<SceneBlockEditor ref="candidateEditor" v-show="!recOpen"')
    expect(panel).toContain('buildAnnotatedParagraphs(annotationHtml.value, annotationItems.value)')
    expect(panel).toContain('annotated.unmatched')
    expect(panel).toContain('当前草稿没有正文')
    expect(panel).toContain('candidateEditor.value?.focusCurrent()')
    expect(panel).toContain('author_edited_html ?? props.candidate?.candidate_html')
    expect(panel).toContain('data-testid="sg-rec-toggle"')
    expect(panel).toContain('把草稿收进正文')
    expect(panel).toContain('按原设定重写')
    expect(editor).toContain('getHTML: () => editor.value?.getHTML()')
    expect(editor).toContain('focusCurrent: () => editor.value?.commands.focus()')
  })

  it('忽略键含候选、来源与序号；共用证据的提示不会互相误忽略', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    expect(panel).toContain('${props.candidate?.id ?? \'candidate\'}:change:${changes.value.indexOf(c)}')
    expect(panel).toContain('${props.candidate?.id ?? \'candidate\'}:hint:${allHints.value.indexOf(h)}')
    expect(panel).toContain('decision.value[changeKey(c)]')
    expect(panel).toContain('decision.value[hintKey(h)]')
    expect(panel).toContain('recOpen.value = false')
  })
})
