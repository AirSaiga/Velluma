<script setup lang="ts">
/**
 * Mac Source List（M2，09-macos-production-motion-plan §3.2 / §6 M2）。
 *
 * 旧 56px 窄 Rail 升级为 196px Source List，可折叠 68px 仅图标：
 * - 六个真实现有能力（案头/写作/大纲/世界/文风/审读），注册表唯一事实源
 *   features/app/navigation.ts（路由 name/requiresBook 逻辑不丢，旧深链不受影响）；
 * - 当前项浅蓝 selected（主文字 + accent 图标）；禁用原因经 title 可见；
 * - 折叠后 68px 仅图标，aria-label/title 保留；根元素挂 source-list-collapsed
 *   class 供主代理调整 AppearancePanel 偏移；
 * - 底部只留真实折叠控制（M2 契约：外观/API/设置已迁 AppTopbar，不留假状态）；
 * - 折叠动效=宽度过渡 + label 淡变；reduce motion 由全局 motion-low /
 *   prefers-reduced-motion 毯式规则兜底归零。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useAppStore } from '../useAppStore'
import {
  NAV_DESTINATIONS,
  activeNavKey,
  buildNavTarget,
  navDisabledReason,
  readCollapsedPref,
  writeCollapsedPref,
  safeLocalStorage,
  type NavDestination,
} from '../navigation'

const route = useRoute()
const router = useRouter()
const store = useAppStore()

const userCollapsed = ref(false)
const narrowViewport = ref(false)
const collapsed = computed(() => userCollapsed.value || narrowViewport.value)
let widthQuery: MediaQueryList | null = null

function syncViewport() {
  narrowViewport.value = widthQuery?.matches === true
}

onMounted(() => {
  // 用户偏好与窄窗自动降档分离：扩窗后恢复用户原有选择，不把媒体状态写回存储。
  userCollapsed.value = readCollapsedPref(safeLocalStorage())
  widthQuery = window.matchMedia('(max-width: 1199px)')
  syncViewport()
  widthQuery.addEventListener('change', syncViewport)
})

onBeforeUnmount(() => widthQuery?.removeEventListener('change', syncViewport))

function toggleCollapsed() {
  if (narrowViewport.value) return
  userCollapsed.value = !userCollapsed.value
  writeCollapsedPref(safeLocalStorage(), userCollapsed.value)
}

const activeKey = computed(() => activeNavKey(route.meta.railKey))
const hasBook = computed(() => !!store.currentBookId.value)

function disabledReason(item: NavDestination): string | null {
  return navDisabledReason(item, hasBook.value)
}

function navigate(item: NavDestination) {
  const target = buildNavTarget(item, store.currentBookId.value, store.selectedChapterId.value)
  if (target) router.push(target)
}
</script>

<template>
  <nav
    class="app-rail"
    :class="{ 'source-list-collapsed': collapsed }"
    :aria-label="collapsed ? '主导航（已折叠）' : '主导航'"
  >
    <div class="rail-section-label" aria-hidden="true">创作空间</div>
    <div class="rail-scroll">
      <button
        v-for="item in NAV_DESTINATIONS"
        :key="item.key"
        class="rail-item"
        :class="{
          active: activeKey === item.key,
          disabled: !!disabledReason(item),
        }"
        :title="disabledReason(item) || item.label"
        :aria-label="item.label"
        :aria-current="activeKey === item.key ? 'page' : undefined"
        :disabled="!!disabledReason(item)"
        @click="navigate(item)"
      >
        <Icon :name="item.icon" :size="17" class="rail-icon" />
        <span class="rail-label">{{ item.label }}</span>
      </button>
    </div>

    <div class="rail-spacer"></div>

    <!-- 底部唯一控制：真实折叠开关（外观/API/设置已迁 AppTopbar） -->
    <button
      type="button"
      class="rail-item rail-collapse"
      :class="{ disabled: narrowViewport }"
      :disabled="narrowViewport"
      :aria-expanded="collapsed ? 'false' : 'true'"
      :aria-label="narrowViewport ? '窗口较窄，侧栏已自动折叠' : collapsed ? '展开侧栏' : '折叠侧栏'"
      :title="narrowViewport ? '窗口较窄，侧栏已自动折叠' : collapsed ? '展开侧栏' : '折叠侧栏'"
      @click="toggleCollapsed"
    >
      <Icon name="panel-left" :size="17" class="rail-icon" />
      <span class="rail-label">{{ narrowViewport ? '已自动折叠' : collapsed ? '展开侧栏' : '折叠侧栏' }}</span>
    </button>
  </nav>
</template>

<style scoped>
.app-rail {
  order: 2;
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  width: 100%;
  min-height: 0;
  flex-shrink: 0;
  padding: var(--space-2) var(--space-3);
  background: transparent;
  overflow: hidden;
}

.app-rail.source-list-collapsed {
  width: 100%;
}

.rail-section-label {
  padding: 0 var(--space-2) var(--space-2);
  color: var(--shell-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.1em;
  line-height: var(--lh-compact);
  white-space: nowrap;
}

.rail-scroll {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

/* Source List 项：32px 高点击目标、图标+文字单行、当前项浅蓝 selected */
.rail-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 36px;
  padding: 0 var(--space-2);
  border: 1px solid transparent;
  background: transparent;
  color: var(--shell-muted);
  cursor: pointer;
  border-radius: var(--radius-sm);
  white-space: nowrap;
  transition:
    background-color var(--dur-2) var(--ease-out),
    border-color var(--dur-2) var(--ease-out),
    box-shadow var(--dur-2) var(--ease-out),
    color var(--dur-2) var(--ease-out),
    transform var(--dur-1) var(--ease-out);
}

.rail-item:hover:not(:disabled) {
  background: var(--shell-surface-hover);
  color: var(--shell-text);
}

.rail-item:active:not(:disabled) {
  background: var(--shell-active);
}

.rail-item.active {
  color: var(--shell-text);
  background: var(--shell-active);
  border-color: var(--shell-line);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.07), 0 4px 14px rgba(3, 10, 22, 0.1);
  font-weight: 560;
}

.rail-item.active::before {
  content: '';
  position: absolute;
  left: -3px;
  top: 10px;
  bottom: 10px;
  width: 2px;
  border-radius: var(--radius-pill);
  background: var(--shell-accent);
}

.rail-item.active .rail-icon {
  color: var(--shell-accent);
}

.rail-item:focus-visible {
  outline: 2px solid var(--shell-accent);
  outline-offset: 2px;
}

.rail-item.disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.rail-icon {
  flex-shrink: 0;
}

.rail-spacer {
  flex: 1;
  min-height: 0.5rem;
}

.rail-label {
  font-size: var(--text-base);
  line-height: 1;
  letter-spacing: var(--tracking-label, 0.01em);
  overflow: hidden;
  text-overflow: clip;
  /* 折叠时 label 淡变（配合宽度过渡；motion-low 全局兜底） */
  transition: opacity var(--dur-2) var(--ease-out);
}

.app-rail.source-list-collapsed .rail-label {
  opacity: 0;
  /* 折叠后不再参与命中，保留 DOM 供淡变回切 */
  pointer-events: none;
}

.app-rail.source-list-collapsed .rail-section-label {
  height: 0;
  padding: 0;
  overflow: hidden;
  opacity: 0;
}

.rail-collapse {
  margin-top: var(--space-2);
  padding-top: var(--space-2);
  border-top-color: var(--shell-line);
}

/* 折叠态：项居中，仅图标（aria-label/title 仍在按钮上） */
.app-rail.source-list-collapsed .rail-item {
  justify-content: center;
  padding: 0;
}
</style>
