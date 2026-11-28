<script setup lang="ts">
/**
 * Studio 工作侧栏顶部与全局工具。
 *
 * 品牌、当前作品与页面语境位于导航上方；外观/API/设置经 display:contents
 * 参与到 AppShell 侧栏 flex 排序，沉到侧栏底部。折叠时仅保留品牌与工具图标。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useAppStore } from '../useAppStore'
import { useAppSettings } from '../../../composables/useAppSettings'
import { useAppearance } from '../../../composables/useAppearance'

const route = useRoute()
const store = useAppStore()
const { openApi, toggleAppearance, appearanceVisible, open: openSettings } = useAppSettings()
const { appearance, setMode } = useAppearance()

const pageTitle = computed(() => (route.meta.title as string) || 'Velluma')
const bookTitle = computed(() => store.currentBook.value?.title?.trim() || '')
const isDark = computed(() => appearance.value.mode === 'dark')
const isMac = computed(
  () => typeof navigator !== 'undefined' && /Mac/i.test(navigator.platform || navigator.userAgent),
)

function toggleMode() {
  setMode(isDark.value ? 'light' : 'dark')
}
</script>

<template>
  <header class="app-topbar" :class="{ 'app-topbar-mac': isMac }">
    <div class="topbar-left">
      <span class="brand-mark" aria-hidden="true"><Icon name="book-open" :size="17" /></span>
      <span class="brand">Velluma</span>
    </div>

    <div class="topbar-book">
      <span class="topbar-book-kicker">当前作品</span>
      <span v-if="bookTitle" class="book-name" :title="bookTitle">{{ bookTitle }}</span>
      <span v-else class="book-name book-name-empty">未选择作品</span>
      <span class="page-title">{{ pageTitle }}</span>
    </div>

    <div class="topbar-right">
      <button
        type="button"
        class="topbar-btn"
        :aria-pressed="isDark ? 'true' : 'false'"
        :aria-label="isDark ? '切换到浅色外观' : '切换到深色外观'"
        :title="isDark ? '切换到浅色外观' : '切换到深色外观'"
        @click="toggleMode"
      >
        <Icon :name="isDark ? 'sun' : 'moon'" :size="16" />
      </button>
      <button
        type="button"
        class="topbar-btn"
        :class="{ active: appearanceVisible }"
        :aria-pressed="appearanceVisible ? 'true' : 'false'"
        aria-label="外观（明暗/排版，即时生效）"
        title="外观（明暗/排版，即时生效）"
        @click="toggleAppearance"
      >
        <Icon name="wand" :size="16" />
      </button>
      <button
        type="button"
        class="topbar-btn"
        aria-label="模型与 API（Key/厂商/预设/向量/代理）"
        title="模型与 API（Key/厂商/预设/向量/代理）"
        @click="openApi"
      >
        <Icon name="bolt" :size="16" />
      </button>
      <button
        type="button"
        class="topbar-btn"
        aria-label="设置（通知偏好）"
        title="设置（通知偏好）"
        @click="openSettings"
      >
        <Icon name="settings" :size="16" />
      </button>
    </div>
  </header>
</template>

<style scoped>
/* display:contents 让三组元素直接参与侧栏排序：品牌/作品 → 导航 → 全局工具。 */
.app-topbar {
  display: contents;
  user-select: none;
}

.topbar-left {
  order: 0;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin: 1.25rem 1rem 0.875rem;
  -webkit-app-region: drag;
}

.app-topbar-mac .topbar-left {
  margin-left: 5rem;
}

.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2rem;
  height: 2rem;
  flex: none;
  border: 1px solid var(--shell-line);
  border-radius: var(--radius-md);
  color: var(--shell-accent);
  background: color-mix(in srgb, #fff 6%, var(--shell-surface));
  box-shadow: var(--shell-highlight);
}

.brand {
  color: var(--shell-text);
  font-size: var(--text-lg);
  font-weight: 650;
  letter-spacing: 0.025em;
  white-space: nowrap;
}

.topbar-book {
  order: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
  margin: 0 0.875rem var(--space-4);
  padding: var(--space-3);
  background: var(--shell-surface);
  border: 1px solid var(--shell-line);
  border-radius: var(--radius-md);
  box-shadow: var(--shell-highlight);
}

.topbar-book-kicker {
  color: var(--shell-muted);
  font-size: var(--text-xs);
  letter-spacing: 0.08em;
}

.book-name {
  min-width: 0;
  overflow: hidden;
  color: var(--shell-text);
  font-family: var(--font-heading);
  font-size: var(--text-md);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.book-name-empty {
  color: var(--shell-muted);
  font-family: var(--font-body);
  font-weight: 400;
}

.page-title {
  color: var(--shell-muted);
  font-size: var(--text-xs);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar-right {
  order: 3;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  margin-top: auto;
  padding: var(--space-3) var(--space-2);
  border-top: 1px solid var(--shell-line);
}

.topbar-btn {
  -webkit-app-region: no-drag;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2.125rem;
  height: 2.125rem;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--shell-muted);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}

.topbar-btn:hover {
  color: var(--shell-text);
  background: var(--shell-surface-hover);
  border-color: var(--shell-line);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.07);
}

.topbar-btn:active {
  background: var(--shell-active);
}

.topbar-btn.active {
  color: var(--shell-accent);
  background: var(--shell-active);
  border-color: var(--shell-line);
}

.topbar-btn:focus-visible {
  outline: 2px solid var(--shell-accent);
  outline-offset: 2px;
}

</style>
