/** 当前场视觉降噪契约：少重复元信息、少胶囊噪声、正文有独立纸面，交互能力不变。 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('当前场视觉降噪', () => {
  it('方向摘要与画面参考不重复解释，正文有独立纸面边界', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(detail).toContain('class="sg-direction-summary__flow"')
    expect(detail).toContain('class="sg-direction-summary__item sg-direction-summary__item--change"')
    expect(detail).toContain('<span class="sg-direction-summary__label">发生什么</span>')
    expect(detail).toContain('<span class="sg-direction-summary__label">造成什么变化</span>')
    expect(detail).toContain('grid-template-columns: 40px minmax(0, 1fr);')
    expect(detail).toContain('<summary>画面参考（分镜用，可留空）</summary>')
    expect(detail).not.toContain('只用于分镜参考；留空不影响正文，系统不会为了凑分镜编造镜头</span>')
    expect(detail).toContain('background: var(--surface-card);')
    expect(detail).toContain('border-radius: var(--radius-lg);')
    expect(detail).toContain('box-shadow: 0 5px 18px rgba(3, 10, 22, .045);')
  })

  it('提纲只留名称与 AI 动作，步骤是文字导轨而非一排胶囊卡', () => {
    const beats = src('features/story-graph/presentation/StoryBeatsPanel.vue')
    expect(beats).toContain("<strong>{{ progression ? '推进' : '提纲' }}</strong>")
    expect(beats).not.toContain('默认只看顺序；点一步才展开，动作与画面仍可按需查看。')
    expect(beats).toContain('v-if="hasBothSources && railItems.length"')
    expect(beats).toContain('.sg-beat-rail__item + .sg-beat-rail__item::before')
    expect(beats).toContain('border: 0; border-radius: var(--radius-sm); background: transparent;')
  })

  it('候选元信息压缩，正文前不再有第三行重复标签', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const progression = src('features/story-graph/engine/progression.ts')
    expect(panel).toContain('{{ candidateName }} · 还没有收进正文')
    expect(progression).toContain("return 'AI 写的整场草稿'")
    expect(panel).toContain('<strong>AI 提示</strong>')
    expect(panel).toContain('${recIssueCount.value} 条')
    expect(panel).not.toContain('候选正文（可直接改；收下前不会进正文）')
    expect(panel).toContain('.sg-rec--inline { padding: 3px 0; background: transparent; border: 0; }')
    expect(panel).toContain('{{ applyText }}')
    expect(panel).toContain('按原设定重写')
  })
})
