/**
 * 念头输入框契约：只写一句话时是三行高，写满 500 字也要整段看得见。
 * 固定 rows + 内部滚动条会把长念头裁成半句，所以两处念头输入都必须走 v-autogrow。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('念头输入框自适应高度', () => {
  it('画布空作品首屏：念头随内容长高，到上限才内部滚动', () => {
    const view = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(view).toContain('<textarea v-autogrow v-model="premiseDraft"')
    expect(view).toContain('sg-start__input--premise')
    expect(view).toContain('resize: none')
    expect(view).toContain('max-height: min(52vh, 420px)')
    // 首屏是 flex 列：不加 flex: none，量好的高度会被挤回三行，长念头又被裁掉
    expect(view).toContain('flex: none')
    // 手动拖拽会覆盖自动量高，必须关掉
    expect(view).not.toContain('resize: vertical')
  })

  it('首屏放不下时可滚动，居中不会把顶部裁掉', () => {
    const view = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(view).toContain('justify-content: safe center')
    expect(view).toContain('overflow-y: auto')
    expect(view).toContain('min-height: 0')
  })

  it('建议出现后，念头、建议与输入条进入同一滚动流，绝不互相覆盖', () => {
    const view = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(view).toContain("'sg-view--start': showStartScreen")
    expect(view).toContain('.sg-view--start { overflow-y: auto; }')
    expect(view).toContain('.sg-view--start .sg-start { flex: 1 0 auto; overflow: visible;')
    const proposals = view.match(/\.sg-view--start \.sg-proposals-host\s*\{([\s\S]*?)\}/)?.[1] ?? ''
    const aiBar = view.match(/\.sg-view--start > :deep\(\.sg-aibar\)\s*\{([\s\S]*?)\}/)?.[1] ?? ''
    expect(proposals).toContain('position: relative')
    expect(proposals).toContain('max-height: none')
    expect(proposals).toContain('overflow: visible')
    expect(proposals).toContain('width: min(960px, calc(100% - 32px))')
    expect(proposals).toContain('scroll-margin-top: 72px')
    expect(view).toContain('ref="proposalsHostEl"')
    expect(view).toContain("proposalsHostEl.value?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })")
    expect(aiBar).toContain('position: relative')
    expect(aiBar).toContain('bottom: auto')
    expect(aiBar).toContain('margin: auto auto var(--space-3)')
    // 只改念头首屏；故事地图原有的底部浮层与视口交互不变
    expect(view).toContain('.sg-proposals-host { position: absolute;')
  })

  it('新建页的同一个念头输入框口径一致', () => {
    const create = src('features/story-graph/containers/StoryCreateView.vue')
    expect(create).toContain('<textarea v-autogrow v-model="premise"')
    expect(create).toContain('resize: none')
    expect(create).toContain('max-height: min(52vh, 420px)')
    expect(create).not.toContain('resize: vertical')
  })

  it('量高指令是共享件，不在各 feature 里各留一份', () => {
    expect(src('shared/utils/autogrow.ts')).toContain('export const vAutogrow')
    const view = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(view).toContain("from '../../../shared/utils/autogrow'")
    const drawer = src('features/world/presentation/EntityDetailDrawer.vue')
    expect(drawer).toContain("from '../../../shared/utils/autogrow'")
    expect(drawer).not.toContain("from './autogrow'")
  })
})
