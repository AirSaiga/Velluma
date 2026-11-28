<script setup lang="ts">
/**
 * macOS 外观抽屉：只保留明暗、正文排版与减少动效。
 * 无遮罩即时预览，Esc 分层收起；外观偏好保存在当前设备。
 */
import { onScopeDispose, ref, watch } from 'vue'
import Icon from './Icon.vue'
import SegmentedPill from './SegmentedPill.vue'
import { useAppSettings } from '../composables/useAppSettings'
import { useAppearance, type AppearanceMode } from '../composables/useAppearance'
import { useEscStack } from '../composables/useEscStack'

const { appearanceVisible, closeAppearance } = useAppSettings()
const { appearance, setMode, setMotionLow } = useAppearance()

const MODES: ReadonlyArray<{ value: AppearanceMode; label: string }> = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
]
const typographyOptions: ReadonlyArray<{ label: string; value: string }> = [
  { label: '标准', value: 'standard' },
  { label: '宽排', value: 'large' },
]

const EDITOR_TYPOGRAPHY_KEY = 'velluma:editor-typography'
const editorTypography = ref<'standard' | 'large'>('standard')
try {
  if (localStorage.getItem(EDITOR_TYPOGRAPHY_KEY) === 'large') editorTypography.value = 'large'
} catch {}
watch(editorTypography, (mode) => {
  document.documentElement.classList.toggle('editor-type-large', mode === 'large')
  try {
    if (mode === 'large') localStorage.setItem(EDITOR_TYPOGRAPHY_KEY, 'large')
    else localStorage.removeItem(EDITOR_TYPOGRAPHY_KEY)
  } catch {}
})

const escStack = useEscStack()
let escId: symbol | null = null
watch(appearanceVisible, (on) => {
  if (on) {
    if (!escId) escId = escStack.push(() => closeAppearance(), 'appearance-panel')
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
    <Transition name="ap-slide">
      <aside v-if="appearanceVisible" class="appearance-panel" aria-label="外观设置">
        <header class="ap-head">
          <div>
            <div class="ap-title">外观</div>
            <div class="ap-subtitle">Velluma Studio · 即时生效</div>
          </div>
          <button class="ap-close" type="button" title="收起（Esc）" aria-label="收起外观设置" @click="closeAppearance">
            <Icon name="x-mark" :size="15" />
          </button>
        </header>

        <div class="ap-body">
          <section class="settings-card" aria-labelledby="appearance-style-title">
            <div id="appearance-style-title" class="ap-section-title">界面风格</div>
            <div class="style-preview" aria-label="靛蓝导航、雾蓝灰工作区与蓝色控件">
              <div class="preview-window" aria-hidden="true">
                <div class="preview-titlebar">
                  <i></i><i></i><i></i>
                </div>
                <div class="preview-content">
                  <div class="preview-source"><i></i><i></i><i></i></div>
                  <div class="preview-paper"><i></i><i></i><i></i><i></i></div>
                </div>
              </div>
              <div class="style-copy">
                <strong>靛蓝工作壳，清楚的稿纸</strong>
                <span>深靛蓝导航 · 雾蓝灰舞台 · 蓝色控件</span>
              </div>
            </div>
          </section>

          <section class="settings-card" aria-labelledby="appearance-mode-title">
            <div id="appearance-mode-title" class="ap-section-title">明暗</div>
            <SegmentedPill
              :model-value="appearance.mode"
              :options="MODES"
              @update:model-value="(value) => setMode(value as AppearanceMode)"
            />
            <p class="ap-section-hint">只切换颜色，不改变稿纸宽度、滚动位置与写作焦点。</p>
          </section>

          <section class="settings-card" aria-labelledby="appearance-type-title">
            <div id="appearance-type-title" class="ap-section-title">稿纸排版</div>
            <SegmentedPill
              :model-value="editorTypography"
              :options="typographyOptions"
              @update:model-value="(value) => (editorTypography = value as 'standard' | 'large')"
            />
            <p class="ap-section-hint">标准适合长时间写作；宽排提供更大的正文字号。</p>
          </section>

          <section class="settings-card" aria-labelledby="appearance-motion-title">
            <div id="appearance-motion-title" class="ap-section-title">动效</div>
            <label class="switch-row">
              <input
                class="mac-switch"
                type="checkbox"
                role="switch"
                :checked="appearance.motionLow"
                :aria-checked="appearance.motionLow"
                @change="setMotionLow(($event.target as HTMLInputElement).checked)"
              />
              <span class="switch-copy">
                <strong>减少动效</strong>
                <span>关闭位移、缩放与平滑滚动，保留全部状态和操作反馈。</span>
              </span>
            </label>
          </section>

          <p class="ap-hint">外观与排版只保存在这台设备上，无需保存。蓝色表示 AI 提案，朱色表示待裁决；正文始终留在实色稿纸上。</p>
        </div>
      </aside>
    </Transition>
  </Teleport>
</template>

<style scoped>
.appearance-panel {
  position: fixed;
  left: 244px;
  top: 12px;
  bottom: 12px;
  width: 340px;
  max-width: calc(100vw - 256px);
  z-index: var(--z-drawer);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xl);
  background: var(--surface-veil);
  backdrop-filter: blur(16px) saturate(135%);
  -webkit-backdrop-filter: blur(16px) saturate(135%);
  box-shadow: var(--elev-3-shadow);
}
:global(body:has(.source-list-collapsed) .appearance-panel) {
  left: 88px;
  max-width: calc(100vw - 100px);
}
.ap-slide-enter-active {
  transition: transform 200ms var(--ease-out), opacity 180ms var(--ease-out);
}
.ap-slide-leave-active {
  transition: transform var(--dur-1) var(--ease-in), opacity var(--dur-1) var(--ease-in);
}
.ap-slide-enter-from,
.ap-slide-leave-to {
  transform: translateX(-14px) scale(0.99);
  opacity: 0;
}
.ap-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 14px 13px 18px;
  border-bottom: 1px solid var(--line-faint);
  flex-shrink: 0;
}
.ap-title {
  font-size: var(--text-lg);
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--text-primary);
}
.ap-subtitle {
  margin-top: 2px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
}
.ap-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), transform var(--dur-1) var(--ease-out);
}
.ap-close:hover {
  background: var(--state-hover);
  color: var(--text-primary);
}
.ap-close:active {
  transform: scale(0.94);
}
.ap-body {
  flex: 1;
  overflow-y: auto;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.ap-section-title {
  margin-bottom: 10px;
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: 650;
}
.ap-section-hint {
  margin-top: 8px;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
}
.style-preview {
  overflow: hidden;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-well);
  box-shadow: none;
}
.preview-window {
  margin: 14px 14px 0;
  overflow: hidden;
  border: 1px solid var(--line-faint);
  border-bottom: none;
  border-radius: 10px 10px 0 0;
  background: var(--surface-desk);
}
.preview-titlebar {
  height: 19px;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 7px;
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-panel);
}
.preview-titlebar i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--text-faint);
}
.preview-titlebar i:first-child { background: var(--cinnabar-bright); }
.preview-titlebar i:nth-child(2) { background: var(--warn); }
.preview-titlebar i:nth-child(3) { background: var(--mint); }
.preview-content {
  display: grid;
  grid-template-columns: 42px 1fr;
  height: 88px;
}
.preview-source {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 12px 7px;
  border-right: 1px solid var(--line-faint);
  background: var(--surface-panel);
}
.preview-source i {
  height: 6px;
  border-radius: 3px;
  background: var(--state-hover);
}
.preview-source i:first-child { background: var(--state-selected); }
.preview-paper {
  width: 76%;
  margin: 10px auto 0;
  padding: 12px;
  border-radius: 6px 6px 0 0;
  background: var(--paper-bg);
  box-shadow: var(--shadow-paper);
}
.preview-paper i {
  display: block;
  height: 3px;
  margin-bottom: 8px;
  border-radius: 2px;
  background: var(--line);
}
.preview-paper i:first-child { width: 45%; height: 5px; background: var(--text-secondary); }
.preview-paper i:last-child { width: 72%; }
.style-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 12px 14px 14px;
}
.style-copy strong {
  color: var(--text-primary);
  font-size: var(--text-sm);
  font-weight: 600;
}
.style-copy span {
  color: var(--text-muted);
  font-size: var(--text-xs);
}
.switch-row {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  cursor: pointer;
}
.mac-switch {
  appearance: none;
  -webkit-appearance: none;
  position: relative;
  width: 38px;
  height: 22px;
  flex: 0 0 38px;
  margin: 1px 0 0;
  border: none;
  border-radius: var(--radius-pill);
  background: var(--line-strong);
  cursor: pointer;
  transition: background-color 160ms var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.mac-switch::after {
  content: '';
  position: absolute;
  left: 2px;
  top: 2px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--switch-knob);
  box-shadow: var(--control-shadow-hover);
  transition: transform 180ms var(--ease-out);
}
.mac-switch:checked { background: var(--accent-500); }
.mac-switch:checked::after { transform: translateX(16px); }
.mac-switch:active::after { width: 20px; }
.mac-switch:checked:active::after { transform: translateX(14px); }
.switch-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.switch-copy strong {
  color: var(--text-primary);
  font-size: var(--text-base);
  font-weight: 550;
}
.switch-copy span {
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
}
.ap-hint {
  margin-top: auto;
  padding-top: 14px;
  border-top: 1px solid var(--line-faint);
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: var(--lh-normal);
}
</style>
