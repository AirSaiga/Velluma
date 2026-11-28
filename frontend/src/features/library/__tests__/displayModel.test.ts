/**
 * 案头展示模型单测：真实数据口径与降级文案。
 */
import { describe, it, expect } from 'vitest'
import {
  formatWords,
  bookSummary,
  bookGenreLabel,
  buildChapterRows,
  chapterListStats,
  bookSpineColor,
  bookKindLabel,
  isShortStoryBook,
} from '../displayModel'
import type { Chapter } from '../../../types'

function mkChapter(p: Partial<Chapter>): Chapter {
  return {
    id: 'c1',
    chapter_number: 1,
    title: '',
    outline_text: '',
    content_text: '',
    tension_level: 3,
    pacing_style: 'balanced',
    status: 'draft',
    ...p,
  } as Chapter
}

describe('formatWords', () => {
  it('万字以下直接展示字数', () => {
    expect(formatWords(0)).toBe('0 字')
    expect(formatWords(9999)).toBe('9999 字')
  })
  it('≥1 万收敛为 X.X 万字', () => {
    expect(formatWords(10000)).toBe('1.0 万字')
    expect(formatWords(123456)).toBe('12.3 万字')
  })
})

describe('bookSummary', () => {
  it('真实 core_motifs_taboos 压成单行展示', () => {
    expect(bookSummary({ core_motifs_taboos: '  修真世界\n灵气复苏  ' })).toBe('修真世界 灵气复苏')
  })
  it('超长摘要在 maxLen 处截断加省略号', () => {
    const s = bookSummary({ core_motifs_taboos: '长'.repeat(80) }, 10)
    expect(s.length).toBe(10)
    expect(s.endsWith('…')).toBe(true)
  })
  it('缺失时用短句降级，不伪装成设定', () => {
    expect(bookSummary({ core_motifs_taboos: '' })).toBe('核心设定尚未填写')
    expect(bookSummary({ core_motifs_taboos: undefined })).toBe('核心设定尚未填写')
    expect(bookSummary({})).toBe('核心设定尚未填写')
  })
})

describe('bookGenreLabel', () => {
  it('空题材降级为未定题材', () => {
    expect(bookGenreLabel('')).toBe('未定题材')
    expect(bookGenreLabel('   ')).toBe('未定题材')
    expect(bookGenreLabel(undefined)).toBe('未定题材')
  })
  it('有题材原样（trim）返回', () => {
    expect(bookGenreLabel(' 悬疑 ')).toBe('悬疑')
  })
})

describe('buildChapterRows', () => {
  it('按章号升序排列并统计真实字数（剥 HTML 标签与空白）', () => {
    const rows = buildChapterRows([
      mkChapter({ id: 'b', chapter_number: 2, title: '夜行', content_text: '<p>一二三</p>' }),
      mkChapter({ id: 'a', chapter_number: 1, title: '启程', content_text: '甲乙' }),
    ])
    expect(rows.map((r) => r.id)).toEqual(['a', 'b'])
    expect(rows[0].words).toBe(2)
    expect(rows[1].words).toBe(3)
  })
  it('标题降级链：title > chapter_name > 第 N 章', () => {
    expect(
      buildChapterRows([mkChapter({ id: 'x', chapter_number: 7, title: '', chapter_name: '夜半' })])[0].displayTitle,
    ).toBe('夜半')
    expect(buildChapterRows([mkChapter({ id: 'x', chapter_number: 3, title: '', chapter_name: '' })])[0].displayTitle).toBe('第 3 章')
    expect(buildChapterRows([mkChapter({ id: 'x', chapter_number: 3, title: '风暴' })])[0].displayTitle).toBe('风暴')
  })
  it('不修改入参数组', () => {
    const input = [mkChapter({ chapter_number: 2 }), mkChapter({ chapter_number: 1 })]
    buildChapterRows(input)
    expect(input[0].chapter_number).toBe(2)
  })
})

describe('chapterListStats', () => {
  it('章数与总字数来自行模型求和', () => {
    const rows = buildChapterRows([
      mkChapter({ chapter_number: 1, content_text: '<p>六个字才对呀</p>' }),
      mkChapter({ chapter_number: 2, content_text: '两字' }),
    ])
    expect(chapterListStats(rows)).toEqual({ chapterCount: 2, totalWords: 8 })
  })
  it('空列表如实为 0 章 0 字', () => {
    expect(chapterListStats([])).toEqual({ chapterCount: 0, totalWords: 0 })
  })
})

describe('作品类型展示', () => {
  it('短篇与长篇明确区分，缺省兼容长篇', () => {
    expect(isShortStoryBook({ work_kind: 'short_story' })).toBe(true)
    expect(isShortStoryBook({ work_kind: 'novel' })).toBe(false)
    expect(isShortStoryBook({})).toBe(false)
    expect(bookKindLabel({ work_kind: 'short_story' })).toBe('短篇')
    expect(bookKindLabel({ work_kind: 'novel' })).toBe('长篇')
    expect(bookKindLabel({})).toBe('长篇')
  })
})

describe('bookSpineColor', () => {
  it('同一本书稳定同色', () => {
    expect(bookSpineColor({ id: 'b1', title: '长夜' })).toBe(bookSpineColor({ id: 'b1', title: '长夜' }))
  })
  it('不同书名分布到色板', () => {
    const a = bookSpineColor({ id: 'a', title: '甲书' })
    const b = bookSpineColor({ id: 'b', title: '乙书' })
    expect(typeof a).toBe('string')
    expect(a.startsWith('#')).toBe(true)
    expect(b.startsWith('#')).toBe(true)
  })
})
