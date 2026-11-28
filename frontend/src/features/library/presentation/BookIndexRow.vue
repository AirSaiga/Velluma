<script setup lang="ts">
/**
 * 其他作品索引行（Studio 工作壳）：编辑目录式紧凑行。
 *
 * - 小封面 + 书名 + 题材 + 摘要 + 打开入口 + ⋯ 管理，一行一部作品。
 * - 非当前书不展示伪造统计（索引行根本不设统计位）。
 * - 展示组件只消费 props 并抛出交互，不接触 store / API / router。
 */
import { computed } from 'vue'
import Icon from '../../../components/Icon.vue'
import { useBookMenu } from './useBookMenu'
import { bookGenreLabel, bookSpineColor, bookSummary, bookKindLabel, isShortStoryBook } from '../displayModel'
import type { Book } from '../../../types'

const props = defineProps<{
  book: Book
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
  <article class="index-row" :class="{ 'index-row--menu-open': menuOpen }">
    <button type="button" class="index-row__open" :aria-label="`打开《${book.title || '未命名'}》`" @click="emit('open')">
      <span class="index-row__cover" :style="{ backgroundColor: bookSpineColor(book) }" aria-hidden="true">
        {{ coverInitial }}
      </span>

      <span class="index-row__text">
        <span class="index-row__title-line">
          <span class="index-row__title">{{ book.title || '未命名' }}</span>
          <span class="index-row__genre">{{ bookKindLabel(book) }} · {{ bookGenreLabel(book.genre) }}</span>
        </span>
        <span class="index-row__summary">{{ bookSummary(book, 64) }}</span>
      </span>

      <span class="index-row__enter" aria-hidden="true">
        <span>打开</span>
        <Icon name="arrow-right" :size="15" />
      </span>
    </button>

    <div ref="menuRef" class="index-row__menu book-menu">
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
        <Icon name="ellipsis" :size="16" />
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
  </article>
</template>

<style scoped>
/* 其他作品：每部书都是独立轻卡，不再共享一张硬边表格 */
.index-row {
  position: relative;
  display: flex;
  align-items: stretch;
  background: color-mix(in srgb, var(--surface-card) 92%, transparent);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), box-shadow var(--dur-2) var(--ease-out);
}

.index-row:hover,
.index-row:focus-within,
.index-row--menu-open {
  background: var(--surface-card);
  border-color: color-mix(in srgb, var(--accent-400) 20%, var(--line-faint));
  box-shadow: var(--shadow-sm);
}

.index-row--menu-open {
  z-index: 5;
}

.index-row__open {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-4);
  color: inherit;
  font: inherit;
  text-align: left;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.index-row__open:focus-visible {
  outline: 2px solid var(--accent-400);
  outline-offset: -2px;
}

.index-row__cover {
  flex: none;
  width: 2.25rem;
  height: 3rem;
  display: flex;
  align-items: center;
  justify-content: center;
  color: rgba(255, 255, 255, 0.94);
  font-family: var(--font-heading);
  font-size: var(--text-md);
  font-weight: 600;
  border-radius: var(--radius-sm);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.16), inset 0 0 0 1px rgba(0, 0, 0, 0.1);
}

.index-row__text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
}

.index-row__title-line {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  min-width: 0;
}

.index-row__title {
  overflow: hidden;
  color: var(--text-primary);
  font-size: var(--text-md);
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.index-row__genre {
  flex: none;
  max-width: 9em;
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.index-row__summary {
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: 1.5;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.index-row__enter {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  align-self: center;
  color: var(--accent-600);
  font-size: var(--text-sm);
  font-weight: 600;
  opacity: 0;
  transition:
    opacity var(--dur-1) var(--ease-out),
    transform var(--dur-1) var(--ease-out);
}

.index-row:hover .index-row__enter,
.index-row__open:focus-visible .index-row__enter {
  opacity: 1;
}

.index-row:focus-within .index-row__enter {
  opacity: 1;
}

.index-row__enter :deep(svg) {
  transition: transform var(--dur-1) var(--ease-out);
}

.index-row:hover .index-row__enter :deep(svg),
.index-row__open:focus-visible .index-row__enter :deep(svg) {
  transform: translateX(2px);
}

/* 触屏/窄屏没有 hover：打开入口常显 */
@media (hover: none), (max-width: 760px) {
  .index-row__enter {
    opacity: 1;
  }
}

.index-row__menu {
  position: relative;
  flex: none;
  display: flex;
  align-items: center;
  padding-right: var(--space-2);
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
  background: transparent;
  border: 1px solid transparent;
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
  border-color: var(--line-faint);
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
  animation: index-row-spin 1s linear infinite;
}

@keyframes index-row-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
