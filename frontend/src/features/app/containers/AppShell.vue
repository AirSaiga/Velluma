<script setup lang="ts">
/**
 * 应用外壳（V3.1 F1 新建，规格 §3 + §11.1；M2 升级为 Mac 工作壳）。
 *
 * 职责：
 * - 顶层 provide 全局 store（useAppStore）
 * - M2 布局：52px 标题栏（AppTopbar）+ 剩余高度 body（AppRail Source List + 路由出口）
 * - 全局 Toast / ConfirmDialog 挂载点
 * - 启动时加载书籍列表
 *
 * AppShell 只管外壳与全局状态，各视图内容由 router-view 渲染对应路由页面。
 */
import { onMounted } from 'vue'
import Toast from '../../../components/Toast.vue'
import ConfirmDialog from '../../../components/ConfirmDialog.vue'
import AppSettingsModal from '../../../components/AppSettingsModal.vue'
import ApiSettingsModal from '../../../components/ApiSettingsModal.vue'
import AppearancePanel from '../../../components/AppearancePanel.vue'
import AppTopbar from './AppTopbar.vue'
import AppRail from './AppRail.vue'
import { useAppearance } from '../../../composables/useAppearance'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import { provideAppStore } from '../useAppStore'

const { initAppearance } = useAppearance()
const { toasts, showToast, removeToast } = useToast()
const {
  visible: confirmDialogVisible,
  options: confirmDialogOptions,
  show: showConfirm,
  handleConfirm: handleConfirmDialog,
  handleCancel: handleCancelDialog,
} = useConfirmDialog()

// 顶层 provide store + 全局工具
const store = provideAppStore()
// 给 store 注入 toast/confirm（通过共享 composable 实例，store 自身不依赖它们）

onMounted(async () => {
  initAppearance()
  try {
    await store.loadBooks()
  } catch (e: any) {
    // 首屏加载失败必须可见：此前静默吞掉，用户把「后端没起」误判为「数据丢失（空书架）」
    showToast('加载书籍失败：' + (e?.message || '未知错误') + '（请确认后端服务已启动）', 'error')
  }
})

// 暴露给需要 toast/confirm 的深层组件（通过 provide/inject 或 app.config.globalProperties）
// 这里用 defineExpose 让根组件实例可被访问（用于兼容期过渡）
defineExpose({
  showToast,
  showConfirm,
  store,
})
</script>

<template>
  <!-- 全局 Toast / ConfirmDialog / 设置弹窗（2026-09-15 拆分：通用设置 + 模型与 API + 外观抽屉） -->
  <Toast :toasts="toasts" @remove="removeToast" />
  <ConfirmDialog
    :visible="confirmDialogVisible"
    :options="confirmDialogOptions"
    @confirm="handleConfirmDialog"
    @cancel="handleCancelDialog"
  />
  <AppSettingsModal />
  <ApiSettingsModal />
  <AppearancePanel />

  <!-- Studio：深色工作侧栏 + 独立内容舞台。折叠由 Rail 内部状态驱动，:has 同步壳宽。 -->
  <div class="app-shell">
    <aside class="app-sidebar" aria-label="应用工作导航">
      <AppTopbar />
      <AppRail />
    </aside>
    <main class="app-main">
      <router-view v-slot="{ Component }">
        <!-- 并行过渡（不用 mode="out-in"）：out-in 的进入端依赖离开端 after-leave
             回调，回调被挂起时进入端永不触发 → 整页 opacity:0 隐形（00 期 §5.4）。
             离开视图绝对定位退出布局流，无等待链，不存在卡死路径。 -->
        <transition name="route-stage">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: var(--surface-desk);
  transition: grid-template-columns var(--dur-2) var(--ease-out);
}

.app-shell:has(.source-list-collapsed) {
  grid-template-columns: 76px minmax(0, 1fr);
}

.app-sidebar {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
  color: var(--shell-text);
  background: var(--shell-bg);
  border-right: 1px solid var(--shell-line);
}

.app-main {
  min-width: 0;
  min-height: 0;
  height: 100%;
  overflow: hidden;
  position: relative;
}

/* 路由：180ms ease-out 进（透明度＋4px 位移）/ 120ms ease-in 出（仅透明度）。
   reduce motion 由全局 motion-low / prefers-reduced-motion 毯式规则兜底。 */
.route-stage-enter-active {
  transition:
    opacity var(--dur-2) var(--ease-out),
    transform var(--dur-2) var(--ease-out);
}
.route-stage-leave-active {
  /* 并行过渡：离开视图绝对定位退出布局流（00 期 §5.4，防 out-in 卡死隐形） */
  position: absolute;
  inset: 0;
  width: 100%;
  transition: opacity var(--dur-1) var(--ease-in);
}
.route-stage-enter-from {
  opacity: 0;
  transform: translateY(4px);
}
.route-stage-leave-to {
  opacity: 0;
}
</style>
