<script setup lang="ts">
/**
 * 写作/分析模型共用编辑卡。表单对象由父级持有，切换槽位/分区不会丢草稿。
 *
 * 第二轮（2026-11-28，用户反馈「不好用」后的任务结构重做）：默认只露必要项——厂商、模型、
 * API Key；服务地址、深度思考/强度、厂商说明收进「更多连接设置」按需展开（地址有错时自动展开，
 * 不把校验错误藏在折叠里）。保留：自由输入模型名、推荐模型、Key 留空保持、存为连接预设、
 * 全部校验与草稿保护。
 */
export type ProfileRole = 'reasoning' | 'creative'

export interface ProfileForm {
  model: string
  api_key: string // 留空表示保持已存 Key；服务端不返回明文
  base_url: string
  enabled: boolean
  effort: string
}

export interface ProfileMeta {
  has_api_key: boolean
  api_key_masked: string
  configured?: boolean
}

import { computed, nextTick, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import { useToast } from '../../composables/useToast'
import type { VendorCatalogEntry } from '../../services/api'

const props = defineProps<{
  form: ProfileForm
  meta: ProfileMeta
  role: ProfileRole
  vendorCatalog: VendorCatalogEntry[]
  notes: string[]
  warning: string
  error?: string
  savingPreset: boolean
  presetSavedTick: number
}>()

const vendorSelection = defineModel<string>('vendorSelection', { required: true })
const emit = defineEmits<{
  vendorChange: []
  savePreset: [name: string]
}>()

const { showToast } = useToast()
const showApiKey = ref(false)
const showPresetSave = ref(false)
const presetNameDraft = ref('')
const presetNameInput = ref<HTMLInputElement | null>(null)
/** 「更多连接设置」：默认收起；地址校验出错时自动展开（校验不能藏在折叠里） */
const moreOpen = ref(false)
const moreId = `more-connection-${props.role}`

const ROLE_LABELS: Record<ProfileRole, string> = {
  reasoning: '分析模型',
  creative: '写作模型',
}
const ROLE_HINTS: Record<ProfileRole, string> = {
  reasoning: '用于章节审阅、意图判断和一致性检查。留空模型与 Key 时，自动跟随写作模型。',
  creative: '用于正文续写、走向卡和内容缝合，是日常写作的主要模型。',
}
const MODEL_PLACEHOLDERS: Record<ProfileRole, string> = {
  reasoning: '输入模型名，如 deepseek-flash',
  creative: '输入模型名，如 kimi-k3.1-pro',
}
const EFFORTS = [
  { value: 'low', label: '低' },
  { value: 'medium', label: '中' },
  { value: 'high', label: '高' },
  { value: 'max', label: '最高' },
]

const currentVendor = computed(() => props.vendorCatalog.find((vendor) => vendor.id === vendorSelection.value) || null)
const vendorModels = computed(() => currentVendor.value?.models || [])
const suggestedModels = computed(() => vendorModels.value.slice(0, 4))
const keyStatus = computed(() => {
  if (props.form.api_key) return props.meta.has_api_key ? '将替换已存 Key' : '使用新输入的 Key'
  if (props.meta.has_api_key) return `已保存 ${props.meta.api_key_masked}`
  return '尚未保存 Key'
})

watch(() => props.error, (error) => { if (error) moreOpen.value = true }, { immediate: true })

async function openPresetSave() {
  showPresetSave.value = true
  presetNameDraft.value = props.form.model.trim()
  await nextTick()
  presetNameInput.value?.focus()
  presetNameInput.value?.select()
}

function closePresetSave() {
  showPresetSave.value = false
  presetNameDraft.value = ''
}

watch(() => props.presetSavedTick, closePresetSave)

function onSavePreset() {
  const name = presetNameDraft.value.trim()
  if (!name) {
    showToast('请先给这套配置起个名字', 'error')
    presetNameInput.value?.focus()
    return
  }
  emit('savePreset', name)
}
</script>

<template>
  <section class="slot-pane" :aria-label="ROLE_LABELS[role]">
    <p class="slot-hint">{{ ROLE_HINTS[role] }}</p>

    <!-- 默认只露必要项：厂商、模型、API Key -->
    <section class="settings-card" :aria-labelledby="`service-model-title-${role}`">
      <div class="settings-card-heading">
        <span class="settings-card-icon"><Icon name="bolt" :size="16" /></span>
        <div class="settings-card-copy">
          <div :id="`service-model-title-${role}`" class="settings-card-title">服务与模型</div>
          <div class="settings-card-description">选择厂商和模型；服务地址等不常改的项在下方「更多连接设置」。</div>
        </div>
      </div>
      <div class="settings-card-body">
        <div class="field-grid field-grid--two">
          <label class="form-field">
            <span class="form-label">服务厂商</span>
            <select v-model="vendorSelection" class="field" @change="emit('vendorChange')">
              <option value="custom">自定义 / 其他</option>
              <option v-if="vendorSelection !== 'custom' && !currentVendor" :value="vendorSelection">{{ vendorSelection }}（当前服务）</option>
              <option v-for="vendor in vendorCatalog" :key="vendor.id" :value="vendor.id">{{ vendor.label }}</option>
            </select>
            <span class="form-help">选择厂商会自动填入推荐服务地址</span>
          </label>

          <label class="form-field">
            <span class="form-label">模型名称</span>
            <input
              v-model="form.model"
              class="field"
              :class="{ 'field-error': warning }"
              :list="`model-options-${role}`"
              :placeholder="MODEL_PLACEHOLDERS[role]"
              autocomplete="off"
              spellcheck="false"
            />
            <datalist :id="`model-options-${role}`">
              <option v-for="model in vendorModels" :key="model.id" :value="model.id">{{ model.label }}——{{ model.note }}</option>
            </datalist>
          </label>
        </div>

        <div v-if="suggestedModels.length" class="model-suggestions" role="group" aria-label="推荐模型">
          <span class="suggestion-label">推荐模型</span>
          <button
            v-for="model in suggestedModels"
            :key="model.id"
            type="button"
            class="model-chip"
            :class="{ selected: form.model === model.id }"
            :title="model.note"
            @click="form.model = model.id"
          >{{ model.id }}</button>
        </div>

        <div v-if="warning" class="inline-warning" role="alert">
          <Icon name="exclamation-circle" :size="15" />
          <span>{{ warning }}</span>
        </div>
      </div>
    </section>

    <!-- 访问凭证：默认可见的必要项之一 -->
    <section class="settings-card" :aria-labelledby="`credential-title-${role}`">
      <div class="settings-card-heading">
        <span class="settings-card-icon"><Icon name="lock-closed" :size="15" /></span>
        <div class="settings-card-copy">
          <div :id="`credential-title-${role}`" class="settings-card-title">访问凭证</div>
          <div class="settings-card-description">API Key 仅保存在本机，留空不会清除已保存的 Key。</div>
        </div>
        <span class="key-badge" :class="{ ready: meta.has_api_key || form.api_key }">
          <Icon :name="meta.has_api_key || form.api_key ? 'check-circle' : 'information-circle'" :size="13" />
          {{ keyStatus }}
        </span>
      </div>
      <div class="settings-card-body">
        <label class="form-field">
          <span class="form-label">API Key</span>
          <span class="secret-control">
            <input
              v-model="form.api_key"
              :type="showApiKey ? 'text' : 'password'"
              class="field secret-input"
              :placeholder="meta.has_api_key ? '输入新 Key 以替换；留空继续使用已保存 Key' : '粘贴服务商提供的 API Key'"
              autocomplete="new-password"
              spellcheck="false"
            />
            <button
              v-if="form.api_key"
              type="button"
              class="secret-toggle"
              :aria-label="showApiKey ? '隐藏 API Key' : '显示 API Key'"
              @click="showApiKey = !showApiKey"
            >{{ showApiKey ? '隐藏' : '显示' }}</button>
          </span>
        </label>
      </div>
    </section>

    <!-- 更多连接设置：服务地址 / 深度思考 / 厂商说明（按需展开） -->
    <section class="settings-card more-card" :class="{ open: moreOpen }">
      <button
        type="button"
        class="more-toggle"
        :aria-expanded="moreOpen"
        :aria-controls="moreId"
        @click="moreOpen = !moreOpen"
      >
        <Icon name="settings" :size="15" />
        <span class="more-toggle__text"><strong>更多连接设置</strong><small>服务地址、深度思考、厂商说明</small></span>
        <span v-if="error" class="more-toggle__alert" role="alert">{{ error }}</span>
        <Icon :name="moreOpen ? 'chevron-up' : 'chevron-down'" :size="14" class="more-toggle__chevron" />
      </button>
      <div v-show="moreOpen" :id="moreId" class="settings-card-body more-body">
        <label class="form-field">
          <span class="form-label">服务地址 <span class="label-optional">Base URL</span></span>
          <input
            v-model="form.base_url"
            class="field"
            :class="{ 'field-error': error }"
            placeholder="留空使用厂商默认地址，或输入 OpenAI 兼容端点"
            autocomplete="off"
            spellcheck="false"
          />
          <span v-if="error" class="form-error" role="alert">{{ error }}</span>
          <span v-else class="form-help">通常无需修改，自定义服务才需要填写。</span>
        </label>

        <div class="thinking-row" :class="{ enabled: form.enabled }">
          <div class="thinking-copy">
            <strong>深度思考</strong>
            <span>回答前进行推理；速度更慢，适合复杂任务。</span>
          </div>
          <button
            type="button"
            class="switch"
            role="switch"
            :aria-checked="form.enabled"
            :aria-label="`${ROLE_LABELS[role]}深度思考`"
            @click="form.enabled = !form.enabled"
          ><span class="switch-thumb" /></button>
        </div>
        <div v-if="form.enabled" class="effort-row">
          <span>思考强度</span>
          <div class="effort-options" role="group" aria-label="思考强度">
            <button
              v-for="effort in EFFORTS"
              :key="effort.value"
              type="button"
              class="effort-option"
              :class="{ selected: form.effort === effort.value }"
              :aria-pressed="form.effort === effort.value"
              @click="form.effort = effort.value"
            >{{ effort.label }}</button>
          </div>
        </div>

        <div v-if="notes.length" class="vendor-notes">
          <div class="vendor-notes__title">厂商使用说明 <span>{{ notes.length }} 条</span></div>
          <ul>
            <li v-for="note in notes" :key="note">{{ note }}</li>
          </ul>
        </div>
      </div>
    </section>

    <div class="secondary-tools">
      <div class="preset-save">
        <button v-if="!showPresetSave" type="button" class="text-action" @click="openPresetSave">
          <Icon name="plus" :size="14" /> 存为连接预设
        </button>
        <div v-else class="preset-save-row">
          <input
            ref="presetNameInput"
            v-model="presetNameDraft"
            class="field preset-name-input"
            placeholder="预设名称，如：DeepSeek 主力"
            maxlength="80"
            @keyup.enter.stop.prevent="onSavePreset"
            @keyup.esc.stop="closePresetSave"
          />
          <button type="button" class="btn-ghost btn-ghost--sm" :disabled="savingPreset" @click="onSavePreset">
            <Icon v-if="savingPreset" name="loader" :size="13" class="spin spin-reduced" />
            {{ savingPreset ? '保存中' : '保存预设' }}
          </button>
          <button type="button" class="btn-ghost btn-ghost--sm" :disabled="savingPreset" @click="closePresetSave">取消</button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.slot-pane { display: grid; gap: 12px; color: var(--text-primary); }
.slot-hint { max-width: 620px; margin: 0; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.65; }
.key-badge { display: inline-flex; align-items: center; gap: 5px; flex: none; max-width: 200px; padding: 4px 8px; border: 1px solid var(--line-faint); border-radius: var(--radius-pill); color: var(--text-muted); background: var(--surface-panel); font-size: var(--text-xs); white-space: nowrap; }
.key-badge.ready { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 28%, transparent); background: color-mix(in srgb, var(--ok) 6%, transparent); }
.field-grid { display: grid; gap: 14px; }
.field-grid--two { grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr); }
.form-field { display: block; min-width: 0; margin-bottom: 0; }
.form-label { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; color: var(--text-secondary); font-size: var(--text-xs); font-weight: 550; }
.label-optional { color: var(--text-muted); font-weight: 400; }
.form-help { display: block; margin-top: 6px; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.5; }
.form-error { display: block; margin-top: 6px; color: var(--danger); font-size: var(--text-xs); }
.field-error { border-color: var(--danger) !important; }
.model-suggestions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 10px; padding: 9px 10px; border-radius: var(--radius-sm); background: var(--surface-well); }
.suggestion-label { margin-right: 4px; color: var(--text-muted); font-size: var(--text-xs); font-weight: 550; }
.model-chip { min-height: 26px; padding: 3px 9px; border: 1px solid var(--line-faint); border-radius: var(--radius-pill); background: var(--surface-card); color: var(--text-secondary); font-family: inherit; font-size: var(--text-xs); cursor: pointer; transition: color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out), background var(--dur-1) var(--ease-out); }
.model-chip:hover { border-color: var(--hover-line); color: var(--text-primary); }
.model-chip.selected { border-color: color-mix(in srgb, var(--accent-500) 40%, transparent); background: var(--state-selected); color: var(--accent-500); }
.model-chip:focus-visible, .text-action:focus-visible, .effort-option:focus-visible, .more-toggle:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.secret-control { position: relative; display: block; }
.secret-input { padding-right: 52px; }
.secret-toggle { position: absolute; top: 50%; right: 6px; transform: translateY(-50%); min-width: 38px; min-height: 24px; border: 0; border-radius: var(--radius-xs); background: transparent; color: var(--accent-500); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.secret-toggle:hover { background: var(--state-hover); }
.secret-toggle:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.inline-warning { display: flex; align-items: flex-start; gap: 7px; margin-top: 12px; padding: 9px 11px; border: 1px solid color-mix(in srgb, var(--warn) 25%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--warn) 7%, transparent); color: var(--warn); font-size: var(--text-xs); line-height: 1.55; }
.inline-warning svg { margin-top: 2px; }
.more-card { padding: 0; overflow: hidden; }
.more-toggle { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 46px; padding: 9px 14px; border: 0; background: transparent; color: var(--text-secondary); font-family: inherit; text-align: left; cursor: pointer; }
.more-toggle:hover { background: var(--state-hover); }
.more-toggle > svg:first-child { flex: none; color: var(--text-muted); }
.more-toggle__text { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.more-toggle__text strong { font-size: var(--text-sm); font-weight: 600; color: var(--text-primary); }
.more-toggle__text small { color: var(--text-muted); font-size: var(--text-xs); }
.more-toggle__alert { flex: 1; overflow: hidden; color: var(--danger); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.more-toggle__chevron { flex: none; margin-left: auto; color: var(--text-muted); }
.more-body { display: grid; gap: 12px; padding: 4px 14px 14px; border-top: 1px solid var(--line-faint); }
.thinking-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 10px 12px; border: 1px solid var(--line-faint); border-radius: var(--radius-sm); background: var(--surface-panel); transition: border-color var(--dur-2) var(--ease-out), background var(--dur-2) var(--ease-out); }
.thinking-row.enabled { border-color: color-mix(in srgb, var(--accent-500) 28%, var(--line-faint)); background: color-mix(in srgb, var(--accent-500) 4%, var(--surface-card)); }
.thinking-copy { display: flex; flex-direction: column; gap: 3px; }
.thinking-copy strong { font-size: var(--text-sm); font-weight: 600; }
.thinking-copy span { color: var(--text-muted); font-size: var(--text-xs); line-height: 1.5; }
.switch { position: relative; flex: none; width: 38px; height: 22px; padding: 2px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--state-active); cursor: pointer; transition: background var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out); }
.switch[aria-checked='true'] { border-color: var(--accent-500); background: var(--accent-500); }
.switch-thumb { display: block; width: 16px; height: 16px; border-radius: 50%; background: var(--accent-contrast); box-shadow: 0 1px 3px color-mix(in srgb, #000 18%, transparent); transition: transform var(--dur-1) var(--ease-out); }
.switch[aria-checked='true'] .switch-thumb { transform: translateX(16px); }
.switch:focus-visible { outline: none; box-shadow: var(--ring-strong); }
.effort-row { display: flex; align-items: center; gap: 12px; color: var(--text-muted); font-size: var(--text-xs); }
.effort-options { display: flex; gap: 4px; }
.effort-option { min-width: 42px; min-height: 26px; padding: 2px 9px; border: 1px solid transparent; border-radius: var(--radius-sm); background: transparent; color: var(--text-secondary); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.effort-option:hover { background: var(--state-hover); }
.effort-option.selected { border-color: color-mix(in srgb, var(--accent-500) 30%, transparent); background: var(--state-selected); color: var(--accent-500); font-weight: 600; }
.vendor-notes { color: var(--text-muted); font-size: var(--text-xs); }
.vendor-notes__title { margin-bottom: 6px; color: var(--text-secondary); }
.vendor-notes__title span { margin-left: 5px; color: var(--text-muted); }
.vendor-notes ul { margin: 0; padding: 10px 10px 10px 26px; border-radius: var(--radius-sm); background: var(--surface-well); line-height: 1.65; }
.secondary-tools { display: flex; align-items: flex-start; justify-content: flex-end; gap: 16px; padding: 0 4px; }
.preset-save { display: flex; justify-content: flex-end; }
.text-action { display: inline-flex; align-items: center; gap: 5px; padding: 4px 0; border: 0; background: transparent; color: var(--accent-500); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.text-action:hover { color: var(--accent-600); }
.preset-save-row { display: flex; align-items: center; gap: 8px; width: 100%; }
.preset-name-input { flex: 1; min-width: 0; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@container (max-width: 48rem) {
  .key-badge { max-width: 100%; }
  .field-grid--two { grid-template-columns: 1fr; }
  .preset-save { width: 100%; justify-content: flex-start; }
  .preset-save-row { flex-wrap: wrap; }
  .preset-name-input { flex-basis: 100%; }
}
</style>
