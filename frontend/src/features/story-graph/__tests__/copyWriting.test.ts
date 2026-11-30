/** 当前场文案契约：按钮直白、说明完整、状态真实，UI 与模型提示词同义。 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('当前场作者文案', () => {
  it('修改动作使用直白名称，？号包含完整规则且不承诺未验证的保存行为', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const progression = src('features/story-graph/engine/progression.ts')
    for (const text of ['把草稿收进正文', '重写这一场', '加快节奏', '放慢节奏', '把这一步收进正文', '把剩余草稿收进正文']) {
      expect(progression).toContain(text)
    }
    for (const text of ['补一句修改要求', '放弃这份 AI 草稿', '按原设定重写', '{{ applyText }}', '{{ rewriteText }}']) {
      expect(panel).toContain(text)
    }
    expect(panel).toContain('<HelpHint label="查看修改方式说明" align="end">')
    expect(panel).toContain('保留事件、人物反应、关键意象与结果，删减重复解释和冗余描写，不新增情节')
    expect(panel).toContain('保留已有事件顺序，补充必要的动作、感知和人物反应，不增加新的事件或转折')
    expect(panel).toContain('去掉草稿中偏离原设定的新事件、新人物和新信息，只处理')
    expect(panel).not.toContain('未保存的当前修改会先保存')
    expect(panel).not.toContain('>收紧</button>')
    expect(panel).not.toContain('>放慢</button>')
  })

  it('生成、保存与批注状态用完整作者语言（按写作范围区分）', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const progression = src('features/story-graph/engine/progression.ts')
    expect(progression).toContain('AI 正在写这一场，写完会停下')
    expect(progression).toContain('草稿超过预期篇幅，AI 正在删减到合适长度')
    expect(progression).toContain('AI 正在检查草稿有没有偏离你的设定')
    expect(progression).toContain('AI 正在写这一步，写完会停下')
    expect(progression).toContain('AI 正在写完剩余步骤，写完会停下')
    expect(panel).toContain('正在保存你的修改')
    expect(panel).toContain('修改已保存，刷新后也能恢复')
    expect(panel).toContain('其他地方也改过这份草稿；你的修改仍保留在本页，刷新前请先复制')
    expect(panel).toContain('回到正文修改')
    expect(panel).toContain('查看 AI 标出的变化和问题')
  })

  it('空场有步骤时默认写当前步，整场与部分完成后的单步只作明确次级选择', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const beats = src('features/story-graph/presentation/StoryBeatsPanel.vue')
    expect(panel).toContain('const hasPlannedSteps = computed(')
    expect(panel).toContain("v-if=\"!hasText && node.content_state === 'empty' && hasPlannedSteps\" type=\"button\" class=\"btn-primary btn-primary-instrument\"")
    expect(panel).toContain('让 AI 写第 {{ progression?.currentNumber }} 步')
    expect(panel).toContain("v-if=\"!hasText && node.content_state === 'empty' && !hasPlannedSteps\" type=\"button\" class=\"btn-primary btn-primary-instrument\"")
    expect(panel).toContain('不按步骤，直接写完整场')
    expect(panel).toContain('让 AI 只写第 {{ progression?.currentNumber }} 步')
    // 中央聚焦版不在左栏重复蓝色生成按钮；独立步骤面板仍保留原入口。
    expect(beats).toContain('<button v-if="showPrimary !== false" type="button" class="btn-primary btn-primary-instrument" :disabled="!progression.canWriteStep')
  })

  it('失败重试沿用原写作范围，部分场景改向后显示按新方向继续', () => {
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(panel).toContain('function retryFailed()')
    expect(panel).toContain("if (scope === 'beat') emit('write-step')")
    expect(panel).toContain("else if (scope === 'remaining') emit('write-remaining')")
    expect(panel).toContain("else emit('write')")
    expect(panel).toContain('data-testid="sg-retry-failed" @click="retryFailed"')
    expect(detail).toContain("@write-step=\"emit('write-step')\"")
    expect(detail).toContain("progression?.hasProgress && !progression.allDone ? '按新方向继续'")
  })

  it('方向、提纲和 AI 拆步骤不写抽象短词', () => {
    const detail = src('features/story-graph/presentation/StoryNodeDetail.vue')
    const beats = src('features/story-graph/presentation/StoryBeatsPanel.vue')
    expect(detail).toContain('修改总括')
    expect(detail).toContain('画面参考（分镜用，可留空）')
    expect(detail).toContain('总括与推进')
    expect(beats).toContain('让 AI 把这一场重新拆成几步')
    expect(beats).toContain('让 AI 把这一场拆成几步')
  })

  it('只有念头时整套动作是想开篇，已有已写场景才恢复想下一步', () => {
    const canvas = src('features/story-graph/containers/StoryCanvasView.vue')
    const list = src('features/story-graph/presentation/StoryProposalList.vue')
    const bar = src('features/story-graph/presentation/StoryAiBar.vue')
    const api = src('services/api/domain/storyGraph.api.ts')
    expect(canvas).toContain('const proposingOpening = computed')
    expect(canvas).toContain('return !(state.chapterSummary.value?.scenes_written ?? 0)')
    expect(canvas.match(/:opening="proposingOpening"/g)).toHaveLength(2)
    expect(canvas).toContain("starting ? '正在想开篇…' : '想几种开篇'")
    expect(list).toContain("opening ? '可以这样开篇' : '下一步可以往哪走'")
    expect(list).toContain("opening ? '选定这个开篇' : '选定这个方向'")
    expect(list).toContain("opening ? '正在想几种开篇方式…' : '正在想接下来的几种可能…'")
    expect(bar).toContain("opening ? '想开篇' : '想下一步'")
    expect(bar).toContain("opening ? '故事可以怎样开场？可以只写一句。' : '下一步想怎样走？可以只写一句。'")
    expect(api).toContain('opening: boolean')
  })

  it('模型提示词与界面同义且保留原有叙事边界', () => {
    const prompts = src('../../backend/services/story_graph/prompts.py')
    expect(prompts).toContain('正在加快这一场的节奏')
    expect(prompts).toContain('保留事件、人物反应、关键意象与结果')
    expect(prompts).toContain('正在放慢这一场的节奏')
    expect(prompts).toContain('保留已有事件顺序')
    expect(prompts).toContain('不增加新的事件、转折、人物、背景或冲突')
    expect(prompts).toContain('按作者当前确认的走向重新写这一场')
    expect(prompts).toContain('篇幅约为原文的六到八成')
    expect(prompts).toContain('篇幅约为原文的一到两倍')
    expect(prompts).not.toContain('正在收紧这一场：')
    expect(prompts).not.toContain('正在放慢这一场：')
  })
})
