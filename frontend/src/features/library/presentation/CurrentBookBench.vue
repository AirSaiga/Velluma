<script setup lang="ts">
/**
 * 当前作品工作台（Studio 工作壳）：当前书的大横向工作区。
 *
 * - 靛蓝环境光卡面 + 独立凹槽指标（只消费全局材质 token）。
 * - 真实进度：只展示 store 已加载的章数/字数/当前章节，明确 CTA 直达写作。
 * - 展示组件只消费 props 并抛出交互，不接触 store / API / router。
 */
import { computed } from 'vue'
import Icon from '../../../components/Icon.vue'
import { useBookMenu } from './useBookMenu'
import { bookGenreLabel, bookSpineColor, formatWords, isShortStoryBook, bookKindLabel } from '../displayModel'
import type { ChapterListStats, ChapterRow } from '../displayModel'
import type { Book } from '../../../types'

const props = defineProps<{
  book: Book
  loading: boolean
  stats: ChapterListStats | null
  activeChapter: ChapterRow | null
  backingUp: boolean
}>()

const emit = defineEmits<{
  open: []
  edit: []
  delete: []
  backup: []
  import: []
  canvas: []
}>()

const { menuOpen, menuRef, triggerRef, toggleMenu, closeMenu, onMenuKeydown } = useBookMenu()

const coverInitial = computed(() => props.book.title?.trim().slice(0, 1) || '书')
const isShort = computed(() => isShortStoryBook(props.book))
const ctaLabel = computed(() => (props.activeChapter ? '继续写作' : '打开作品'))
const ctaHint = computed(() =>
  isShort.value ? '单篇正文' : (props.activeChapter ? `第 ${props.activeChapter.number} 章 · ${props.activeChapter.displayTitle}` : '进入写作台'),
)

function run(action: 'edit' | 'delete' | 'backup' | 'import' | 'canvas') {
  closeMenu(true)
  switch (action) {
    case 'edit': emit('edit'); break
    case 'delete': emit('delete'); break
    case 'backup': emit('backup'); break
    case 'import': emit('import'); break
    case 'canvas': emit('canvas'); break
  }
}
</script>

<template>
  <section class="bench" aria-label="当前作品工作台">
    <div ref="menuRef" class="bench__menu book-menu">
      <button
        ref="triggerRef"
        type="button"
        class="book-menu__trigger"
        :aria-label="`管理《${book.title || '未命名'}》`"
        aria-haspopup="menu"
        :aria-expanded="menuOpen"
        title="作品管理"
        @click.stop="toggleMenu"
      >
        <Icon name="ellipsis" :size="18" />
      </button>

      <div
        v-if="menuOpen"
        class="book-menu__popover menu-shell"
        role="menu"
        :aria-label="`《${book.title || '未命名'}》管理菜单`"
        @keydown="onMenuKeydown"
      >
        <button type="button" class="menu-item" role="menuitem" @click="run('canvas')">
          <Icon name="pencil-square" :size="15" />
          <span>故事画布</span>
        </button>
        <button v-if="!isShort" type="button" class="menu-item" role="menuitem" @click="run('import')">
          <Icon name="arrow-up-tray" :size="15" />
          <span>导入章节</span>
        </button>
        <button type="button" class="menu-item" role="menuitem" @click="run('edit')">
          <Icon name="pencil" :size="15" />
          <span>编辑作品资料</span>
        </button>
        <button type="button" class="menu-item" role="menuitem" :disabled="backingUp" @click="run('backup')">
          <Icon :name="backingUp ? 'arrow-path' : 'arrow-down-tray'" :size="15" :class="{ spin: backingUp }" />
          <span>{{ backingUp ? '正在备份…' : '导出整书备份' }}</span>
        </button>
        <div class="menu-sep"></div>
        <button type="button" class="menu-item menu-item--danger" role="menuitem" @click="run('delete')">
          <Icon name="trash" :size="15" />
          <span>删除作品</span>
        </button>
      </div>
    </div>

    <!-- 书脊封面：小圆角矩形，作品身份标识 -->
    <div class="bench__cover" :style="{ backgroundColor: bookSpineColor(book) }" aria-hidden="true">
      <span class="bench__cover-initial">{{ coverInitial }}</span>
    </div>

    <div class="bench__body">
      <header class="bench__head">
        <p class="bench__eyebrow">
          <span class="bench__eyebrow-dot" aria-hidden="true"></span>
          当前作品
        </p>
        <h2 class="bench__title">{{ book.title || '未命名' }}</h2>
        <p class="bench__meta">
          <span class="bench__genre">{{ bookKindLabel(book) }} · {{ bookGenreLabel(book.genre) }}</span>
          <span class="bench__meta-dot" aria-hidden="true">·</span>
          <span class="bench__summary">{{ book.core_motifs_taboos?.trim() || '核心设定尚未填写' }}</span>
        </p>
      </header>

      <!-- 真实进度条：store 已加载数据，不伪造 -->
      <div class="bench__progress">
        <div v-if="loading" class="bench__progress-cell bench__progress-cell--loading">
          <Icon name="arrow-path" :size="14" class="spin" />
          <span>正在读取写作进度…</span>
        </div>
        <template v-else-if="stats">
          <div class="bench__progress-cell">
            <span class="bench__progress-label">{{ isShort ? '形式' : '章节' }}</span>
            <strong class="bench__progress-value tnum">{{ isShort ? '单篇' : stats.chapterCount }}</strong>
          </div>
          <div class="bench__progress-cell">
            <span class="bench__progress-label">累计字数</span>
            <strong class="bench__progress-value tnum">{{ formatWords(stats.totalWords) }}</strong>
          </div>
          <div class="bench__progress-cell bench__progress-cell--wide">
            <span class="bench__progress-label">{{ isShort ? '正文' : '当前章节' }}</span>
            <strong class="bench__progress-value">
              <template v-if="isShort">单篇正文</template>
              <template v-else-if="activeChapter">第 {{ activeChapter.number }} 章 · {{ activeChapter.displayTitle }}</template>
              <template v-else-if="stats.chapterCount === 0">还没动笔，从第一章开始</template>
              <template v-else>尚未选定章节</template>
            </strong>
          </div>
        </template>
        <div v-else class="bench__progress-cell bench__progress-cell--loading">
          <span>进度待进入写作台后加载</span>
        </div>
      </div>

      <!-- 明确 CTA -->
      <div class="bench__actions">
        <button type="button" class="btn-primary btn-primary-instrument bench__cta" @click="emit('open')">
          <Icon name="pencil-square" :size="16" />
          <span>{{ ctaLabel }}</span>
          <span class="bench__cta-hint">{{ ctaHint }}</span>
        </button>
        <button
          type="button"
          class="btn-secondary btn-ghost"
          title="在故事画布上逐场确认走向，AI 只写当前场"
          @click="emit('canvas')"
        >
          <Icon name="pencil-square" :size="16" />
          <span>故事画布</span>
        </button>
        <button v-if="!isShort" type="button" class="btn-secondary btn-ghost" title="从 Markdown 文件批量导入章节" @click="emit('import')">
          <Icon name="arrow-up-tray" :size="16" />
          <span>导入章节</span>
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
/* 当前作品：轻环境光卡面，左侧色条退役，用封面与标题承担作品身份 */
.bench {
  position: relative;
  display: flex;
  gap: var(--space-6);
  padding: var(--space-6);
  background:
    radial-gradient(ellipse at 0% 0%, color-mix(in srgb, var(--accent-400) 9%, transparent) 0%, transparent 46%),
    var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--elev-1-shadow);
}

.bench__cover {
  flex: none;
  width: 5.5rem;
  aspect-ratio: 3 / 4;
  display: flex;
  align-items: center;
  justify-content: center;
  color: rgba(255, 255, 255, 0.94);
  border-radius: var(--radius-md);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18), inset 0 0 0 1px rgba(0, 0, 0, 0.1), 0 8px 20px rgba(15, 23, 42, 0.12);
}

.bench__cover-initial {
  font-family: var(--font-heading);
  font-size: 2rem;
  font-weight: 600;
  line-height: 1;
  text-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
}

.bench__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.bench__eyebrow {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  margin: 0;
  color: var(--accent-600);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-label);
}

.bench__eyebrow-dot {
  width: 0.4375rem;
  height: 0.4375rem;
  border-radius: 999px;
  background: var(--accent-500);
}

.bench__title {
  margin: 0.25rem 0 0;
  color: var(--text-primary);
  font-family: var(--font-heading);
  font-size: var(--text-2xl);
  font-weight: 650;
  letter-spacing: -0.015em;
  line-height: 1.3;
}

.bench__meta {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
  margin: 0.375rem 0 0;
  font-size: var(--text-sm);
}

.bench__genre {
  flex: none;
  padding: 0.0625rem 0.4375rem;
  color: var(--accent-600);
  background: color-mix(in srgb, var(--accent-400) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-400) 26%, transparent);
  border-radius: var(--radius-xs);
  font-size: var(--text-xs);
  font-weight: 600;
}

.bench__meta-dot {
  flex: none;
  color: var(--text-faint);
}

.bench__summary {
  min-width: 0;
  overflow: hidden;
  color: var(--text-muted);
  white-space: nowrap;
  text-overflow: ellipsis;
}

/* 写作进度：三组独立凹槽指标，不再用硬线把整行切成表格 */
.bench__progress {
  display: grid;
  grid-template-columns: 5.5rem 8rem minmax(0, 1fr);
  gap: var(--space-2);
}

.bench__progress-cell {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  padding: var(--space-2) var(--space-3);
  background: color-mix(in srgb, var(--surface-well) 88%, transparent);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  min-width: 0;
}

.bench__progress-cell--loading {
  grid-column: 1 / -1;
  flex-direction: row;
  align-items: center;
  gap: var(--space-2);
  color: var(--text-muted);
  font-size: var(--text-sm);
}

.bench__progress-label {
  color: var(--text-faint);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-label);
}

.bench__progress-value {
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: 600;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.bench__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  margin-top: auto;
}

.bench__cta {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
}

.bench__cta-hint {
  padding-left: 0.5rem;
  border-left: 1px solid color-mix(in srgb, var(--accent-contrast) 35%, transparent);
  font-size: var(--text-xs);
  font-weight: 400;
  opacity: 0.85;
  max-width: 14em;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.bench__menu {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  z-index: 6;
}

/* ⋯ 触发钮与浮层（各组件自带 scoped 份，样式同源） */
.book-menu__trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2rem;
  height: 2rem;
  padding: 0;
  color: var(--text-muted);
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  cursor: pointer;
  transition:
    color var(--dur-1) var(--ease-out),
    background-color var(--dur-1) var(--ease-out),
    border-color var(--dur-1) var(--ease-out);
}

.book-menu__trigger:hover,
.book-menu__trigger[aria-expanded='true'] {
  color: var(--text-primary);
  background: var(--surface-well);
  border-color: var(--line);
}

.book-menu__trigger:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: 1px;
}

.book-menu__popover {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  width: 12rem;
}

.spin {
  animation: bench-spin 1s linear infinite;
}

@keyframes bench-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 900px) {
  .bench {
    flex-direction: column;
    padding: var(--space-4);
  }

  .bench__cover {
    width: 4.25rem;
  }

  .bench__progress {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
