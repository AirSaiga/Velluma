<script setup lang="ts">
/**
 * 全局共享模态骨架（原 world/presentation/ModalShell 晋升，00 期 §4.3）：
 * Teleport body + Transition modal + 半透明遮罩（blur 已撤，见 .ms-backdrop 注）
 * + z: var(--z-modal) + useFocusTrap + Esc 关闭栈（一次 Esc 只关栈顶；焦点陷阱
 * 作栈外兜底）。
 *
 * 消灭三套自绘 overlay（旧 draft-modal/qc-modal/bi-modal z-1000 违规、无焦点陷阱）。
 * 用法：
 *   <ModalShell title="新建实体" width="360px" @close="...">
 *     表单内容
 *     <template #footer>...</template>
 *   </ModalShell>
 */
import { computed, ref, useId, watch, onScopeDispose } from 'vue'
import Icon from './Icon.vue'
import { useFocusTrap } from '../composables/useFocusTrap'
import { useEscStack } from '../composables/useEscStack'

const props = withDefaults(
  defineProps<{
    title: string
    /** 副标题/说明（标题下方小字） */
    subtitle?: string
    width?: string
    /**
     * 收起模式：不渲染遮罩+大卡，改为顶部居中悬浮小条（标题 + bar-actions 插槽）。
     * 用于「模态临时收起去地图上绘制」场景——小条不挡地图、不抢焦点，
     * 此期间 Esc 交由外层键盘编排处理（焦点陷阱同步关闭）。
     */
    minimized?: boolean
  }>(),
  { subtitle: '', width: '440px', minimized: false },
)

const emit = defineEmits<{ close: [] }>()

// M5：useId 稳定唯一 id——标题/副标题与 role=dialog 做 aria 关联（SSR 安全、同页多弹窗不撞 id）
const titleId = useId()
const subtitleId = useId()

const cardRef = ref<HTMLElement | null>(null)
// 收起时不陷阱焦点、不接管 Esc（用户在地图上操作）
const active = computed(() => !props.minimized)
useFocusTrap(cardRef, active, { onEscape: () => emit('close') })

// Esc 分层关闭栈：打开即入栈（一次 Esc 只关栈顶一层），收起/关闭即出栈
const escStack = useEscStack()
let escId: symbol | null = null
watch(active, (on) => {
  if (on) {
    if (!escId) escId = escStack.push(() => emit('close'), 'modal-shell')
  } else if (escId) {
    escStack.remove(escId)
    escId = null
  }
}, { immediate: true })
onScopeDispose(() => {
  if (escId) {
    escStack.remove(escId)
    escId = null
  }
})
</script>

<template>
  <Teleport to="body">
    <!-- 收起态：顶部居中悬浮小条（无遮罩、不挡地图交互） -->
    <Transition name="modal">
      <div v-if="minimized" class="ms-bar elev-3" role="status">
        <Icon name="pencil-square" :size="14" class="ms-bar-icon" />
        <span class="ms-bar-title">{{ title }}</span>
        <span class="ms-bar-actions"><slot name="bar-actions" /></span>
      </div>
    </Transition>
    <Transition name="modal">
      <div v-if="!minimized" class="ms-overlay">
        <div class="ms-backdrop" @click="emit('close')"></div>
        <div
          ref="cardRef"
          class="modal-content ms-card elev-3"
          :style="{ width, maxWidth: '92vw' }"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          :aria-describedby="subtitle ? subtitleId : undefined"
        >
          <header class="ms-header">
            <div class="ms-headings">
              <div :id="titleId" class="ms-title">{{ title }}</div>
              <div v-if="subtitle" :id="subtitleId" class="ms-subtitle">{{ subtitle }}</div>
            </div>
            <button type="button" class="ms-close" title="关闭（Esc）" aria-label="关闭对话框" @click="emit('close')">
              <Icon name="x-mark" :size="16" />
            </button>
          </header>
          <div class="ms-body">
            <slot />
          </div>
          <footer v-if="$slots.footer" class="ms-footer">
            <slot name="footer" />
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.ms-overlay {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal); /* 全局分层表：模态层（00 期 §3.1） */
  display: flex;
  align-items: center;
  justify-content: center;
}
.ms-backdrop {
  position: fixed;
  inset: 0;
  background: var(--overlay-bg);
  /* 2026-09-17 撤全屏 backdrop-blur：视觉上与纯遮罩不可辨（实测），但每帧
     全屏高斯模糊是模态开合/背后页面重绘的掉帧大户（GPU 合成也贵，软件渲染
     下灾难）。纸面/滚动区永不上 blur 的纪律不变，遮罩层现在也不上了。 */
}
.ms-card {
  position: relative;
  display: flex;
  flex-direction: column;
  /* 弹窗卡自身作 container（00 期 §2.2-C）：内容分区按卡宽而非视口响应 */
  container-type: inline-size;
  max-height: 88vh;
  background: var(--surface-float); /* 高密度正文保持近实色，不做全屏高斯模糊 */
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  overflow: hidden;
}
.ms-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-5) var(--space-6) var(--space-4);
  border-bottom: 1px solid var(--line-faint);
  background: linear-gradient(180deg, var(--chrome-start) 0%, var(--surface-float) 100%);
  box-shadow: var(--chrome-highlight);
}
.ms-title {
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  line-height: var(--lh-tight);
  letter-spacing: -0.01em;
  font-weight: 600;
  color: var(--text-primary);
}
.ms-subtitle {
  margin-top: var(--space-1);
  font-size: var(--text-sm);
  line-height: var(--lh-compact);
  color: var(--text-muted);
}
.ms-close {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--control-h-sm);
  height: var(--control-h-sm);
  flex: none;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  /* M1：all→白名单（色/底，禁 transition:all） */
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out);
}
.ms-close:hover {
  background: var(--state-hover);
  color: var(--text-primary);
}
.ms-close:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
  color: var(--text-primary);
}
.ms-close:active {
  background: var(--state-active); /* M3B：pressed 档 */
  color: var(--text-primary);
}
.ms-body {
  flex: 1;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: var(--space-5) var(--space-6);
}
.ms-footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-6);
  border-top: 1px solid var(--line-faint);
  background: var(--surface-panel);
  box-shadow: var(--chrome-highlight);
}
/* ---- 收起态悬浮小条 ---- */
.ms-bar {
  position: fixed;
  top: 14px;
  left: 50%;
  transform: translateX(-50%);
  z-index: var(--z-modal); /* 与模态同层（绘制期间全页只有这一个浮层） */
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px 8px 14px;
  background: var(--surface-float); /* 06-modern §6.2：ms-bar 浮层同规格 */
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.ms-bar-icon {
  color: var(--accent-500);
  flex-shrink: 0;
}
.ms-bar-title {
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--text-primary);
}
.ms-bar-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
</style>
