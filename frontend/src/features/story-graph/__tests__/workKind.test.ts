/** 作品类型界面契约：短篇单篇正文，不出现章节概念；长篇保留章节。 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('短篇与长篇界面分野', () => {
  it('唯一创建页为短篇与长篇写入真实类型，案头不再维护第二套建书流程', () => {
    const library = src('features/library/containers/LibraryView.vue')
    const create = src('features/story-graph/containers/StoryCreateView.vue')
    expect(library).toContain("router.push({ name: 'story-create' })")
    expect(library).not.toContain('store.createBook(')
    expect(create).toContain("ref<'novel' | 'short_story'>('short_story')")
    expect(create).toContain("workKind = 'short_story'")
    expect(create).toContain("workKind = 'novel'")
    expect(create).toContain('work_kind: workKind.value')
    expect(create).toContain('storyGraphApi.createGraph(')
    expect(library).toContain('work_kind: book.work_kind || \'novel\'')
  })

  it('短篇默认进单篇画布，顶栏无第 N 章、章节目录、稿纸和新建章', () => {
    const library = src('features/library/containers/LibraryView.vue')
    const canvas = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(library).toContain("book.work_kind === 'short_story'")
    expect(library).toContain('openCanvas(book.id)')
    expect(canvas).toContain("const isShortStory = computed(() => store.currentBook.value?.work_kind === 'short_story')")
    expect(canvas).toContain("isShortStory.value ? '单篇正文'")
    expect(canvas).toContain('v-if="!isShortStory"')
    expect(canvas).toContain("showToast('短篇只有一篇正文，不能新增章节', 'warning')")
    expect(canvas).toContain("showToast('短篇只有单篇正文，在画布中编辑整篇即可', 'info')")
  })

  it('阅读、分镜与检查也使用单篇语言，不暴露章节号', () => {
    const reading = src('features/story-graph/presentation/StoryReadingView.vue')
    const board = src('features/story-graph/presentation/StoryboardReference.vue')
    const check = src('features/story-graph/presentation/StoryChapterCheck.vue')
    expect(reading).toContain("shortStory ? '单篇正文'")
    expect(reading).toContain('这篇短篇还没有正文')
    expect(board).toContain("shortStory ? '单篇正文'")
    expect(check).toContain("props.shortStory ? '短篇检查'")
    expect(check).toContain("props.shortStory ? '检查整篇'")
  })

  it('案头显示类型，短篇不显示章节统计与章节导入', () => {
    const bench = src('features/library/presentation/CurrentBookBench.vue')
    const row = src('features/library/presentation/BookIndexRow.vue')
    expect(bench).toContain('bookKindLabel(book)')
    expect(bench).toContain("isShort ? '形式' : '章节'")
    expect(bench).toContain("isShort ? '正文' : '当前章节'")
    expect(bench).toContain('v-if="!isShort"')
    expect(row).toContain('bookKindLabel(book)')
    expect(row).toContain('v-if="!isShort"')
  })
})
