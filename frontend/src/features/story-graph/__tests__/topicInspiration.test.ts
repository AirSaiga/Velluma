/** 创建前题材灵感：草稿映射、唯一入口与来源安全契约。 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { premiseFromTopicIdea, titleFromTopicIdea } from '../engine/topicIdea'
import type { TopicIdea } from '../../../services/api/domain/topicResearch.api'

const root = resolve(__dirname, '../../..')
const src = (path: string) => readFileSync(resolve(root, path), 'utf-8')
const idea = (patch: Partial<TopicIdea> = {}): TopicIdea => ({
  title: '夜班公交',
  genre: '悬疑脑洞',
  premise: '退休司机发现末班车上的乘客都活在不同的昨天。',
  protagonist: '一个怕麻烦却记得每条线路的退休司机',
  core_conflict: '送走乘客会抹去相遇，留下则无法回到今天',
  opening_hook: '第一天，他在旧票根上看见明天的日期',
  why_now: '规则悬念与职业细节可以互相支撑',
  feasibility: '单线场景可控，也能扩展为多个乘客单元',
  work_kind: 'short_story',
  source_ids: ['S1'],
  ...patch,
})

describe('题材灵感草稿映射', () => {
  it('采纳只形成可编辑草稿，保留主角、冲突与开篇', () => {
    const draft = premiseFromTopicIdea(idea())
    expect(draft).toContain('退休司机发现')
    expect(draft).toContain('主角：一个怕麻烦')
    expect(draft).toContain('核心冲突：送走乘客')
    expect(draft).toContain('开篇：第一天')
    expect(titleFromTopicIdea(idea())).toBe('夜班公交')
  })

  it('书名与念头遵守创建页上限，过长内容明确省略', () => {
    const long = idea({ title: '书'.repeat(150), premise: '念'.repeat(600) })
    expect(titleFromTopicIdea(long)).toHaveLength(120)
    expect(titleFromTopicIdea(long).endsWith('…')).toBe(true)
    expect(premiseFromTopicIdea(long).length).toBeLessThanOrEqual(500)
  })
})

describe('题材灵感接线与来源边界', () => {
  it('创建页有明确入口；采纳只回填，不自动提交建书', () => {
    const view = src('features/story-graph/containers/StoryCreateView.vue')
    expect(view).toContain('data-testid="story-find-topic"')
    expect(view).toContain('<TopicInspirationModal')
    expect(view).toContain('premiseFromTopicIdea(idea)')
    expect(view).toContain('workKind.value = idea.work_kind')
    const applyBody = view.match(/function applyTopicIdea[\s\S]*?\n}/)?.[0] || ''
    expect(applyBody).not.toContain('submit(')
    expect(applyBody).not.toContain('createBook(')
  })

  it('调研经后端执行，来源链接可打开且阻断反向控制', () => {
    const api = src('services/api/domain/topicResearch.api.ts')
    expect(api).toContain("requestJson('/inspiration/research'")
    const modal = src('features/story-graph/containers/TopicInspirationModal.vue')
    expect(modal).toContain('target="_blank" rel="noopener noreferrer"')
    expect(modal).toContain('sourceById')
    expect(modal).toContain('不会创建作品')
    expect(modal).toContain('热度只是参考，不是成绩承诺')
    expect(modal).toContain('集中复用单一来源的专有细节')
    expect(modal).toContain('检查只覆盖本次来源，不等于全网查重')
    expect(modal).toContain('本次来源查重通过 · 已比对')
    expect(modal).not.toContain('保证绝不重复')
    expect(modal).toContain('data-testid="topic-research-run"')
  })
})
