<script setup lang="ts">
/**
 * 通用设置弹窗（2026-09-15 设置拆分后瘦身）。
 *
 * 旧「设置」大弹窗一分为三：外观 → 左缘抽屉（AppearancePanel）、模型与 API →
 * 独立弹窗（ApiSettingsModal）、这里只留应用级通用偏好（通知偏好——即时生效、
 * localStorage 设备本地）。入口已迁至 AppTopbar 右侧齿轮，任何页面（含无书案头）可达。
 */
import ModalShell from './ModalShell.vue'
import Icon from './Icon.vue'
import { useAppSettings } from '../composables/useAppSettings'
import { useNotifyPrefs } from '../composables/useNotifyPrefs'
import { setOpeningCardEnabled, openingCardEnabled } from '../composables/useUiPrefs'

const { visible, close } = useAppSettings()
const { prefs: notifyPrefs, setInApp, setSystem } = useNotifyPrefs()

// 开章卡开关（01 下一阶段）：响应式镜像+存储双写——关掉副驾里的卡即时消失
// （GUI 交叉验证缺陷 #1a 修复：localStorage 直读无响应性）
</script>

<template>
  <ModalShell
    v-if="visible"
    title="设置"
    subtitle="通用偏好 · 外观与模型设置已各有独立入口（顶部工具栏）"
    width="460px"
    @close="close"
  >
    <section class="notify-section settings-card" aria-labelledby="notify-prefs-title">
      <div class="settings-card-heading">
        <span class="settings-card-icon"><Icon name="chat" :size="16" /></span>
        <div class="settings-card-copy">
          <div id="notify-prefs-title" class="settings-card-title">通知偏好</div>
          <div class="settings-card-description">只保存在这台设备上，改完即生效。</div>
        </div>
      </div>
      <div class="settings-card-body">
        <label class="check-row">
          <input type="checkbox" :checked="notifyPrefs.inApp" @change="setInApp(($event.target as HTMLInputElement).checked)" />
          <span>生成完成时弹出提示框</span>
        </label>
        <label class="check-row">
          <input type="checkbox" :checked="notifyPrefs.system" @change="setSystem(($event.target as HTMLInputElement).checked)" />
          <span>切走时使用 Windows 系统通知</span>
        </label>
      </div>
    </section>

    <section class="notify-section settings-card" aria-labelledby="workspace-prefs-title">
      <div class="settings-card-heading">
        <span class="settings-card-icon"><Icon name="book-open" :size="16" /></span>
        <div class="settings-card-copy">
          <div id="workspace-prefs-title" class="settings-card-title">写作台</div>
          <div class="settings-card-description">开章卡只汇总你的揭示计划、真相与伏笔，不替你出主意。</div>
        </div>
      </div>
      <div class="settings-card-body">
        <label class="check-row">
          <input type="checkbox" :checked="openingCardEnabled" @change="setOpeningCardEnabled(($event.target as HTMLInputElement).checked)" />
          <span>开新章时，在「打算」页顶部显示开章卡（该揭的事 / 不能说破的 / 没收的线头）</span>
        </label>
      </div>
    </section>
  </ModalShell>
</template>

<style scoped>
.notify-section { margin-bottom: 12px; }
.notify-section:last-child { margin-bottom: 0; }
.check-row {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 10px 11px;
  border-radius: var(--radius-sm);
  background: var(--surface-well);
  font-size: var(--text-sm);
  line-height: var(--lh-compact);
  color: var(--text-primary);
  cursor: pointer;
}

/* M5：checkbox 收编系统 accent，Dark 下不再是一只白盒 */
.check-row input[type='checkbox'] {
  width: 14px;
  height: 14px;
  flex: none;
  margin-top: 2px;
  accent-color: var(--accent-500);
  cursor: pointer;
}
</style>
