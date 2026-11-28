<script setup lang="ts">
/**
 * 案头（Studio 工作壳）：当前作品工作台 + 其他作品索引。
 *
 * - 骨架换代：不再使用统一作品卡网格——当前书占大横向工作区（真实章数/
 *   字数/当前章节 + 明确 CTA），其余作品收进下方紧凑的编辑目录式索引行。
 * - 当前书从其他作品索引中排除，避免同一本书出现两次。
 * - 非当前书不伪造统计，也不发起逐书请求；当前书只消费 store 已加载数据。
 * - 全部能力保留：统一新建/编辑/删除/备份/还原/导入/故事画布。
 * - 环境光工作面 + 靛蓝 accent，独立圆角作品表面与柔和阴影。
 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import ModalShell from '../../../components/ModalShell.vue'
import { useAppStore } from '../../app/useAppStore'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import MarkdownImportModal from '../../import-markdown/containers/MarkdownImportModal.vue'
import BookRestoreModal from './BookRestoreModal.vue'
import CurrentBookBench from '../presentation/CurrentBookBench.vue'
import BookIndexRow from '../presentation/BookIndexRow.vue'
import { bookApi } from '../../../services/api'
import { backupFileName } from '../backupPreview'
import { buildChapterRows, chapterListStats } from '../displayModel'
import type { Book, WorkKind } from '../../../types'

const router = useRouter()
const store = useAppStore()
const { showToast } = useToast()
const { show: showConfirm } = useConfirmDialog()

// 解构出 ref 供模板自动解包使用（store.xxx 是 Ref，模板里 store.xxx 不会自动解包）
const books = store.books
const currentBookId = store.currentBookId
const chapters = store.chapters
const loading = store.loading

const showEditModal = ref(false)
const editingBook = ref<Book | null>(null)
const editForm = ref({ title: '', genre: '', core_motifs_taboos: '', work_kind: 'novel' as WorkKind })

onMounted(async () => {
  if (books.value.length === 0) {
    try {
      await store.loadBooks()
    } catch (e: any) {
      showToast('加载书籍失败：' + (e?.message || '未知错误'), 'error')
    }
  }
})

// ============================================================
// 骨架分野：当前书工作台 vs 其他作品索引（当前书从索引排除）
// ============================================================
const currentBook = computed(() => books.value.find((b) => b.id === currentBookId.value) || null)
const otherBooks = computed(() => books.value.filter((b) => b.id !== currentBookId.value))

// 当前书真实进度：只消费 store 已加载章节，不发起逐书统计请求
const selectedChapterId = store.selectedChapterId
const chapterRows = computed(() => buildChapterRows(chapters.value))
const stats = computed(() => chapterListStats(chapterRows.value))

const activeChapterId = computed(
  () =>
    (selectedChapterId.value &&
      chapters.value.some((c) => c.id === selectedChapterId.value) &&
      selectedChapterId.value) ||
    null,
)
const activeChapter = computed(() => chapterRows.value.find((row) => row.id === activeChapterId.value) || null)

function openWorkspace(bookId: string, chapterId?: string) {
  router.push({ name: 'workspace', params: { bookId, chapterId } })
}

/** 上次实际使用的工作形态（故事画布 / 稿纸）按书记忆；「继续写」恢复到同一形态 */
function prefersCanvas(bookId: string): boolean {
  try {
    return localStorage.getItem(`velluma:work_form:${bookId}`) === 'canvas'
  } catch {
    return false
  }
}

function openCanvas(bookId: string, chapterId?: string) {
  store.selectBook(bookId)
  router.push({ name: 'canvas', params: { bookId, chapterId } })
}

function openBook(book: Book) {
  // 短篇只有单篇正文：默认进画布，不暴露稿纸的章节结构
  if (book.work_kind === 'short_story') {
    openCanvas(book.id)
    return
  }
  // 故事画布形态的书：「继续写」回到画布（当前章或第一章）
  if (prefersCanvas(book.id)) {
    const chapterId = book.id === currentBookId.value ? activeChapterId.value : undefined
    openCanvas(book.id, chapterId ?? undefined)
    return
  }
  // 当前书已有明确选章时直达该章；其他情况进入作品纸面目录。
  if (book.id === currentBookId.value && activeChapterId.value) {
    openWorkspace(book.id, activeChapterId.value)
    return
  }
  store.selectBook(book.id)
  openWorkspace(book.id)
}

/** 所有新作都走同一个故事画布创建流程，在创建页选择短篇或长篇。 */
function startStoryCreate() {
  router.push({ name: 'story-create' })
}

// ============================================================
// 管理：编辑 / 删除 / 备份 / 还原 / 导入
// ============================================================
function openEditModal(book: Book) {
  editingBook.value = book
  editForm.value = {
    title: book.title || '',
    genre: book.genre || '',
    core_motifs_taboos: book.core_motifs_taboos || '',
    work_kind: book.work_kind || 'novel',
  }
  showEditModal.value = true
}

async function submitEdit() {
  if (!editingBook.value || !editForm.value.title.trim()) return
  try {
    // 显式传被编辑书的 id，避免误改全局当前书
    await store.updateBook(editingBook.value.id, {
      title: editForm.value.title,
      genre: editForm.value.genre,
      core_motifs_taboos: editForm.value.core_motifs_taboos,
      work_kind: editForm.value.work_kind,
    })
    showEditModal.value = false
    showToast('已保存', 'success')
  } catch (e: any) {
    showToast('保存失败：' + e.message, 'error')
  }
}

async function deleteBook(book: Book) {
  const ok = await showConfirm({
    title: '确认删除',
    message: `确定要删除《${book.title}》吗？此操作会删除其下所有章节与角色。`,
    warning: '此操作不可撤销。如需日后还原，请先用「备份」导出。',
  })
  if (!ok) return
  try {
    await store.deleteBook(book.id)
    showToast('已删除', 'success')
  } catch (e: any) {
    showToast('删除失败：' + e.message, 'error')
  }
}

// 书级备份：下载单个 .vellumabook 文件（删书后可从「还原备份」原样放回）
const backingUpId = ref<string | null>(null)

async function backupBook(book: Book) {
  backingUpId.value = book.id
  try {
    const blob = await bookApi.backup(book.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = backupFileName(book.title || '未命名')
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    showToast('备份已下载', 'success')
  } catch (e: any) {
    showToast('备份失败：' + (e?.message || '未知错误'), 'error')
  } finally {
    backingUpId.value = null
  }
}

// 还原备份：Modal 成功后刷新案头
const showRestoreModal = ref(false)

async function onBookRestored() {
  try {
    await store.loadBooks()
  } catch {
    /* 刷新失败静默——用户可手动刷新页面 */
  }
}

const isEmpty = computed(() => books.value.length === 0)

// Markdown 批量导入：从指定作品触发，显式绑定目标书
const showImportModal = ref(false)

function openImportModal(book: Book) {
  store.selectBook(book.id)
  showImportModal.value = true
}
</script>

<template>
  <div class="library-view">
    <header class="library-header">
      <div class="library-header__copy">
        <h1 class="page-title">案头</h1>
        <p class="page-subtitle">
          <template v-if="books.length > 0">
            <span class="tnum">{{ books.length }}</span> 部作品——接着写手头的，或从索引里翻开另一部。
          </template>
          <template v-else>每一个故事，都从一个名字开始。</template>
        </p>
      </div>
      <div class="header-actions">
        <button type="button" class="btn-secondary btn-ghost" title="从 .vellumabook 备份文件还原一本书" @click="showRestoreModal = true">
          <Icon name="arrow-uturn-left" :size="16" />
          <span>还原备份</span>
        </button>
        <button type="button" class="btn-primary btn-primary-instrument" title="选择短篇或长篇，从一个念头进入故事画布" data-testid="library-new-story" @click="startStoryCreate">
          <Icon name="plus" :size="16" />
          <span>新建作品</span>
        </button>
      </div>
    </header>

    <!-- 空状态：只保留一个开始动作；作品类型在统一创建页选择。 -->
    <div v-if="isEmpty && !loading" class="empty-state library-empty">
      <span class="empty-state__mark" aria-hidden="true"><Icon name="book-open" :size="28" /></span>
      <h2 class="empty-state__title">开始你的第一部作品</h2>
      <p>短篇或长篇，都从一个念头开始——角色、世界观随写作慢慢长出来。</p>
      <div class="empty-actions">
        <button type="button" class="btn-primary btn-primary-instrument" title="选择短篇或长篇，从一个念头进入故事画布" @click="startStoryCreate">
          <Icon name="plus" :size="16" />
          <span>新建作品</span>
        </button>
      </div>
    </div>

    <!-- 加载中（首屏书籍未到） -->
    <div v-else-if="isEmpty && loading" class="empty-state">
      <p class="muted">正在打开案头…</p>
    </div>

    <template v-else>
      <!-- 当前作品工作台：大横向工作区，真实进度 + 明确 CTA -->
      <CurrentBookBench
        v-if="currentBook"
        class="library-bench"
        :book="currentBook"
        :loading="loading"
        :stats="stats"
        :active-chapter="activeChapter"
        :backing-up="backingUpId === currentBook.id"
        @open="openBook(currentBook)"
        @edit="openEditModal(currentBook)"
        @delete="deleteBook(currentBook)"
        @backup="backupBook(currentBook)"
        @import="openImportModal(currentBook)"
        @canvas="openCanvas(currentBook.id, activeChapterId ?? undefined)"
      />

      <!-- 其他作品索引：编辑目录式紧凑行（当前书已排除） -->
      <section v-if="otherBooks.length" class="library-index" aria-label="其他作品">
        <header class="library-index__head">
          <h2 class="library-index__title">其他作品</h2>
          <span class="library-index__count tnum">{{ otherBooks.length }}</span>
        </header>
        <div class="library-index__list">
          <BookIndexRow
            v-for="book in otherBooks"
            :key="book.id"
            :book="book"
            :backing-up="backingUpId === book.id"
            @open="openBook(book)"
            @edit="openEditModal(book)"
            @delete="deleteBook(book)"
            @backup="backupBook(book)"
            @import="openImportModal(book)"
            @canvas="openCanvas(book.id)"
          />
        </div>
      </section>
    </template>

    <ModalShell v-if="showEditModal" title="编辑作品资料" width="30rem" @close="showEditModal = false">
      <form id="edit-book-form" class="book-form" @submit.prevent="submitEdit">
        <div class="form-field">
          <label for="edit-kind">作品类型</label>
          <select id="edit-kind" v-model="editForm.work_kind" class="field">
            <option value="novel">长篇（按章节组织）</option>
            <option value="short_story">短篇（单篇正文，不分章）</option>
          </select>
        </div>
        <div class="form-field">
          <label for="edit-title">书名</label>
          <input id="edit-title" v-model="editForm.title" class="field" autofocus />
        </div>
        <div class="form-field">
          <label for="edit-genre">题材</label>
          <input id="edit-genre" v-model="editForm.genre" class="field" />
        </div>
        <div class="form-field">
          <label for="edit-core">核心设定与禁忌</label>
          <textarea id="edit-core" v-model="editForm.core_motifs_taboos" class="field" rows="4" />
        </div>
      </form>
      <template #footer>
        <button type="button" class="btn-ghost" @click="showEditModal = false">取消</button>
        <button type="submit" form="edit-book-form" class="btn-primary-instrument">保存</button>
      </template>
    </ModalShell>

    <!-- Markdown 批量导入 Modal -->
    <MarkdownImportModal v-if="showImportModal" @close="showImportModal = false" />

    <!-- 还原备份 Modal（书级备份闭环的回流口） -->
    <BookRestoreModal v-if="showRestoreModal" @close="showRestoreModal = false" @restored="onBookRestored" />
  </div>
</template>

<style scoped>
/* Studio 案头：环境光桌面 + 独立作品表面，减少硬框与大面积白板 */
.library-view {
  height: 100%;
  overflow-y: auto;
  background: var(--surface-desk);
  padding: var(--space-10) var(--space-10) var(--space-12);
}

.library-header,
.library-bench,
.library-index,
.library-view > .empty-state {
  width: 100%;
  max-width: 72rem;
  margin-left: auto;
  margin-right: auto;
}

.library-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-6);
  margin-bottom: var(--space-6);
  padding-bottom: 0;
}

.library-header__copy {
  min-width: 0;
}

.page-title {
  margin: 0;
  color: var(--text-primary);
  font-family: var(--font-heading);
  font-size: var(--text-3xl);
  font-weight: 650;
  letter-spacing: -0.02em;
}

.page-subtitle {
  margin: 0.375rem 0 0;
  color: var(--text-muted);
  font-size: var(--text-sm);
}

.header-actions {
  display: flex;
  flex: none;
  gap: 0.5rem;
}

.muted {
  color: var(--text-muted);
  font-size: var(--text-sm);
}

/* 空状态 */
.library-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  max-width: 42rem;
  margin-top: var(--space-8);
  padding: var(--space-12) var(--space-8);
  background:
    radial-gradient(ellipse at 50% 0%, color-mix(in srgb, var(--accent-400) 10%, transparent) 0%, transparent 58%),
    var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  box-shadow: var(--elev-1-shadow);
  text-align: center;
}

.empty-state__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 3.5rem;
  height: 3.5rem;
  margin-bottom: var(--space-4);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-400) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-400) 22%, transparent);
  border-radius: var(--radius-lg);
  box-shadow: inset 0 1px 0 color-mix(in srgb, #fff 55%, transparent);
}

.empty-state__title {
  margin: 0;
  color: var(--text-primary);
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  font-weight: 500;
}

.empty-state p {
  margin: 0 0 var(--space-3);
  font-size: var(--text-sm);
  line-height: var(--lh-normal);
}

.empty-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 0.625rem;
  margin-top: var(--space-3);
}

/* 工作台与索引的纵向节奏 */
.library-bench {
  margin-bottom: var(--space-8);
}

.library-index__head {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.library-index__title {
  margin: 0;
  color: var(--text-secondary);
  font-family: var(--font-heading);
  font-size: var(--text-md);
  font-weight: 600;
  letter-spacing: var(--tracking-label);
}

.library-index__count {
  color: var(--text-faint);
  font-size: var(--text-xs);
}

.library-index__list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  overflow: visible; /* 不裁剪管理浮层 */
}

.book-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.form-field label {
  display: block;
  margin-bottom: var(--space-2);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: 550;
}

@media (max-width: 1093px) {
  .library-view {
    padding: 1.75rem 1.5rem 2.25rem;
  }
}

@media (max-width: 760px) {
  .library-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .header-actions {
    width: 100%;
    flex-wrap: wrap;
  }

  .header-actions .btn-primary {
    margin-left: auto;
  }
}

@media (max-width: 480px) {
  .library-view {
    padding: var(--space-6) var(--space-4) var(--space-8);
  }

  .header-actions .btn-primary {
    margin-left: 0;
  }
}
</style>
