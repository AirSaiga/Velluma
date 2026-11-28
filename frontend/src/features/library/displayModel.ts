/**
 * 案头展示模型：作品卡片与当前章节的纯展示函数集。
 *
 * 全部为无副作用纯函数：输入 store 已加载的真实 Book/Chapter，输出可直接
 * 上屏的展示模型——不编造数据（无核心设定时返回人话降级文案，无章节时
 * 由调用方走空态分支），字数口径统一走 countChapterWords（剥标签去空白）。
 */
import { countChapterWords } from '../../shared/utils/htmlText'
import type { Book, Chapter } from '../../types'

/** 作品形态：缺省按长篇兼容旧数据；短篇是单篇正文，不暴露章节。 */
export function isShortStoryBook(book: Pick<Book, 'work_kind'>): boolean {
  return book.work_kind === 'short_story'
}

export function bookKindLabel(book: Pick<Book, 'work_kind'>): string {
  return isShortStoryBook(book) ? '短篇' : '长篇'
}

/** 字数人话化：≥1 万收敛为「X.X 万字」。 */
export function formatWords(words: number): string {
  if (words >= 10000) return `${(words / 10000).toFixed(1)} 万字`
  return `${words} 字`
}

/** 卡片摘要：真实 core_motifs_taboos 压成单行；缺失时短句降级，避免重复占位噪声。 */
export function bookSummary(book: Pick<Book, 'core_motifs_taboos'>, maxLen = 56): string {
  const raw = (book.core_motifs_taboos || '').trim()
  if (!raw) return '核心设定尚未填写'
  const oneLine = raw.replace(/\s+/g, ' ')
  return oneLine.length > maxLen ? `${oneLine.slice(0, maxLen - 1)}…` : oneLine
}

/** 题材展示：空题材降级为「未定题材」。 */
export function bookGenreLabel(genre?: string): string {
  const g = (genre || '').trim()
  return g || '未定题材'
}

export interface ChapterRow {
  id: string
  /** 章号（真实 chapter_number） */
  number: number
  /** 上屏标题：title > chapter_name > 「第 N 章」兜底 */
  displayTitle: string
  /** 正文真实字数（countChapterWords 口径） */
  words: number
}

/** 章节展示行：按章号升序，字数用统一口径统计。 */
export function buildChapterRows(chapters: Chapter[]): ChapterRow[] {
  return [...chapters]
    .sort((a, b) => a.chapter_number - b.chapter_number)
    .map((c) => ({
      id: c.id,
      number: c.chapter_number,
      displayTitle: c.title?.trim() || c.chapter_name?.trim() || `第 ${c.chapter_number} 章`,
      words: countChapterWords(c.content_text || ''),
    }))
}

export interface ChapterListStats {
  chapterCount: number
  totalWords: number
}

/** 当前书真实统计：只对已加载章节求和，缺数据即如实反映。 */
export function chapterListStats(rows: ChapterRow[]): ChapterListStats {
  return {
    chapterCount: rows.length,
    totalWords: rows.reduce((sum, r) => sum + r.words, 0),
  }
}

/**
 * 书脊底色：低饱和深色板（封面是「内容」而非 UI 表皮，双主题同一副面孔）。
 * 按书名 hash 稳定取色：同一本书永远同一件书衣。
 */
const SPINE_PALETTE = ['#34506b', '#7a3e3e', '#52466b', '#3f4f67', '#75563a', '#514c46']

function nameHash(name: string): number {
  let hash = 0
  for (let i = 0; i < name.length; i++) {
    hash = (hash * 31 + name.charCodeAt(i)) | 0
  }
  return Math.abs(hash)
}

export function bookSpineColor(book: Pick<Book, 'id' | 'title'>): string {
  return SPINE_PALETTE[nameHash(book.title || book.id || '') % SPINE_PALETTE.length]
}
