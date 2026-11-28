<script setup lang="ts">
/**
 * 目录页（Studio 靛蓝工作壳）：环境光桌面上的章节索引。
 *
 * 页头 = 书名 + 真实章数 + 任务流动作（新起一章 / 导入）；
 * 章节以独立轻卡呈现，长章列表在透明工作面内滚动；空书仍有明确第一 CTA。
 * emit 契约不变：select / create / import。
 */
import Icon from '../../../components/Icon.vue'
import ChapterTocList from './ChapterTocList.vue'
import type { Chapter } from '../../../types'

defineProps<{
  bookTitle: string
  chapters: Chapter[]
  loading: boolean
}>()

const emit = defineEmits<{
  (e: 'select', ch: Chapter): void
  (e: 'create'): void
  (e: 'import'): void
}>()
</script>

<template>
  <div class="toc-host">
    <!-- 页头：书名 + 真实章数 + 任务流动作（新建/导入随任务流放右上） -->
    <header class="toc-head">
      <div class="toc-head__info">
        <p class="toc-head__eyebrow">章节索引</p>
        <h1 class="toc-head__title">{{ bookTitle || '未选择书籍' }}</h1>
        <p class="toc-head__meta">
          <span class="toc-count">共 {{ chapters.length }} 章</span>
          <span class="toc-head__meta-hint">选择一章，回到故事里</span>
        </p>
      </div>
      <div v-if="!loading && chapters.length > 0" class="toc-head__actions">
        <button class="btn-ghost" @click="emit('import')">
          <Icon name="document" :size="14" />
          <span>从 .md 导入</span>
        </button>
        <button class="btn-primary btn-primary-instrument" @click="emit('create')">
          <Icon name="plus" :size="14" />
          <span>新起一章</span>
        </button>
      </div>
    </header>

    <div v-if="loading" class="toc-loading">加载中…</div>

    <template v-else>
      <!-- 零章节书：明确第一 CTA（新起第一章），导入作次级动作并列给出 -->
      <div v-if="chapters.length === 0" class="toc-empty">
        <span class="toc-empty__mark" aria-hidden="true"><Icon name="document" :size="24" /></span>
        <p class="toc-empty__title">这本书还没有章节</p>
        <p class="toc-empty__hint">从第一章开始写，或者把已有的手稿一次导进来。</p>
        <div class="toc-empty__actions">
          <button class="btn-primary btn-primary-instrument toc-action-primary--lg" @click="emit('create')">
            <Icon name="plus" :size="15" />
            <span>新起第一章</span>
          </button>
          <button class="btn-ghost" @click="emit('import')">
            <Icon name="document" :size="14" />
            <span>从 .md 文件批量导入</span>
          </button>
        </div>
      </div>

      <!-- 章节索引工作面：列头 + 索引行；长列表在面内滚动 -->
      <main v-else class="toc-board">
        <div class="toc-board__colhead" aria-hidden="true">
          <span class="colhead-num">序号</span>
          <span class="colhead-title">章节标题</span>
          <span class="colhead-open"></span>
        </div>
        <div class="toc-board__list">
          <ChapterTocList
            variant="page"
            :chapters="chapters"
            @select="(ch) => emit('select', ch)"
          />
        </div>
      </main>
    </template>
  </div>
</template>

<style scoped>
/* ==== Studio 章节索引：页头直接落在环境光桌面，章节使用独立轻卡 ==== */
.toc-host {
  --toc-content-width: 64rem;

  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: clamp(1.5rem, 3vw, 2.75rem) clamp(1rem, 3vw, 2.5rem);
  gap: var(--space-4);
  flex: 1;
  min-height: 0;
  background: var(--surface-desk);
}

/* ---- 页头：不再额外套一张白色卡片 ---- */
.toc-head {
  flex-shrink: 0;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-5);
  width: min(100%, var(--toc-content-width));
  margin: 0 auto;
  padding: 0 0 var(--space-3);
}
.toc-head__eyebrow {
  margin: 0 0 var(--space-1);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.14em;
  color: var(--accent-500);
}
.toc-head__title {
  margin: 0;
  overflow: hidden;
  color: var(--text-primary);
  font-family: var(--font-heading);
  font-size: var(--text-2xl);
  font-weight: 650;
  line-height: 1.25;
  letter-spacing: -0.015em;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.toc-head__meta {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin: var(--space-2) 0 0;
}
.toc-count {
  padding: 0.125rem 0.5rem;
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-500) 9%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-500) 22%, transparent);
  border-radius: var(--radius-pill);
  font-variant-numeric: tabular-nums;
}
.toc-head__meta-hint {
  font-size: var(--text-sm);
  color: var(--text-muted);
}
.toc-head__actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}

/* 按钮复用全局材质，只保留空态主行动的尺寸增量 */
.toc-action-primary--lg {
  min-height: var(--control-h-lg);
  padding: 0 var(--space-5);
  font-size: var(--text-base);
}

.toc-loading {
  padding: var(--space-8) 0;
  text-align: center;
  font-size: var(--text-sm);
  color: var(--text-muted);
}

/* ---- 空书：一张有明确第一行动的欢迎卡，而非空白表格 ---- */
.toc-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  width: min(100%, 42rem);
  margin: 0 auto;
  padding: var(--space-10) var(--space-6);
  background:
    radial-gradient(ellipse at 50% 0%, color-mix(in srgb, var(--accent-400) 11%, transparent) 0%, transparent 58%),
    var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  box-shadow: var(--elev-1-shadow);
  text-align: center;
}
.toc-empty__mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 3.5rem;
  height: 3.5rem;
  margin-bottom: var(--space-3);
  color: var(--accent-500);
  background: color-mix(in srgb, var(--accent-400) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-400) 22%, transparent);
  border-radius: var(--radius-lg);
  box-shadow: inset 0 1px 0 color-mix(in srgb, #fff 55%, transparent);
}
.toc-empty__title {
  margin: 0;
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  font-weight: 600;
  color: var(--text-primary);
}
.toc-empty__hint {
  margin: 0 0 var(--space-4);
  font-size: var(--text-sm);
  color: var(--text-muted);
}
.toc-empty__actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  justify-content: center;
}

/* ---- 章节索引工作面：透明滚动容器，不为少量章节铺整高白板 ---- */
.toc-board {
  width: min(100%, var(--toc-content-width));
  min-height: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  margin: 0 auto;
  overflow: hidden;
}
.toc-board__colhead {
  flex-shrink: 0;
  display: grid;
  grid-template-columns: 2rem minmax(0, 1fr) 2.5rem;
  gap: var(--space-3);
  padding: 0.5rem 1.25rem 0.625rem;
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--text-muted);
}
.toc-board__list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}

@media (max-width: 40rem) {
  .toc-head {
    flex-direction: column;
    align-items: flex-start;
  }
  .toc-head__actions {
    width: 100%;
  }
  .toc-head__actions .btn-primary,
  .toc-head__actions .btn-ghost {
    flex: 1;
    justify-content: center;
  }
}
</style>
