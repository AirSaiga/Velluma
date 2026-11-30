/**
 * 当前场聚焦工作区契约（设计 docs/design/story-canvas-scene-progression.md §3/§4）：
 * - 宽屏「总括 / 推进」左栏 + 连续正文右栏，正文首屏为主区域；
 * - 方向全部字段与保存、步骤推进、结构操作都在左栏原位承载，不把正文推下首屏；
 * - 中窄屏左栏回收为「总括与推进」入口 + 一行摘要，点击开保活抽屉（同一 DOM/状态）；
 * - Esc 分层：？号 → 抽屉 → 返回地图；关闭后焦点回触发按钮；
 * - AI 批注仍是只读投影，原编辑器与全部动作不丢。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('当前场聚焦工作区', () => {
  it('宽屏左栏 340px + 正文右栏，正文纸面 760px；方向编辑不再位于正文上方', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    const container = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(detail).toContain('width: min(1440px, calc(100% - 40px))')
    expect(detail).toContain('flex: 0 0 340px')
    expect(detail).toContain('.sg-focus-manuscript > :deep(.sg-text) { width: min(760px, 100%)')
    expect(detail).toContain('class="sg-focus-body"')
    expect(detail).toContain('aria-label="总括"')
    expect(detail).toContain('aria-label="推进"')
    expect(detail).toContain('class="sg-focus-manuscript"')
    expect(detail).not.toContain('class="sg-focus-top"')
    expect(detail).not.toContain('sg-detail__tabs')
    expect(detail).not.toContain('data-testid="sg-pin-outline"')
    expect(container).toContain('v-show="!detailOpen"')
    expect(container).toContain('nodeText.value = id ? await hand.loadText(id) : null')
    expect(container).toContain('!detailOpen && !loading && !state.loadError.value')
  })

  it('中窄屏左栏变保活抽屉：同一份 DOM 与状态，入口带 aria-expanded / aria-controls', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(detail).toContain("window.matchMedia('(min-width: 1094px)')")
    expect(detail).toContain('const railCollapsed = ref(false)')
    expect(detail).toContain('const drawerOpen = ref(false)')
    expect(detail).toContain('v-show="railVisible"')
    expect(detail).toContain('data-testid="sg-rail-toggle"')
    expect(detail).toContain(':aria-expanded="drawerOpen"')
    expect(detail).toContain('aria-controls="sg-rail"')
    expect(detail).toContain('width: min(360px, 88vw)')
    expect(detail).toContain('class="sg-rail-backdrop"')
    expect(detail).toContain('function closeDrawer(focus = true)')
    expect(detail).toContain('railTrigger.value?.focus()')
    // Esc 先关抽屉（全局栈顶），再返回地图；？号自己 stop 后不会再触发这里
    expect(detail).toContain("pushEsc(() => closeDrawer(), 'scene-rail-drawer')")
    expect(detail).toContain('removeEsc(drawerEscId)')
    expect(detail).toContain('if (event.defaultPrevented) return')
    expect(detail).toContain('document.addEventListener(\'pointerdown\', onDocumentPointerDown)')
  })

  it('总括摘要 + 精细控制 + 保存字段完整，全部字段进脏检测', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(detail).toContain('class="sg-direction-summary"')
    expect(detail).toContain('data-testid="sg-direction-toggle"')
    expect(detail).toContain('v-if="directionOpen"')
    expect(detail).toContain('id="sg-direction-editor"')
    expect(detail).toContain('const fineOpen = ref(false)')
    expect(detail).toContain('detailDirty(form, props.node)')
    expect(detail).toContain('data-testid="sg-save-plot"')
    expect(detail).toContain('const visualOpen = ref(props.showVisual)')
    for (const field of ['form.title', 'form.summary', 'form.change', 'form.participants', 'form.preserve', 'form.withhold', 'form.entry_state', 'form.goal', 'form.reason', 'form.location', 'form.visible_action', 'form.focus', 'form.emotion']) {
      expect(detail).toContain(field)
    }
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
    expect(panel).toContain('{{ applyText }}')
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
