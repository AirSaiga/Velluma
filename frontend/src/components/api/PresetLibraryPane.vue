<script setup lang="ts">
/** 连接预设：搜索、按槽应用和删除均为纯展示事件，API 与确认流程由父级统一处理。 */
import { computed, ref } from 'vue'
import Icon from '../Icon.vue'
import type { ModelPresetItem } from '../../services/api'
import type { ProfileRole } from './ModelSlotPane.vue'

const props = defineProps<{
  presets: ModelPresetItem[]
  applying: ProfileRole | null
  applyingId?: string | null
  deletingId?: string | null
}>()

const emit = defineEmits<{
  apply: [id: string, role: ProfileRole]
  remove: [id: string]
  create: [role: ProfileRole]
}>()

const keyword = ref('')
const filteredPresets = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  if (!query) return props.presets
  return props.presets.filter((preset) =>
    `${preset.name} ${preset.model} ${preset.base_url}`.toLowerCase().includes(query)
  )
})
const busy = computed(() => props.applying !== null || Boolean(props.deletingId))
</script>

<template>
  <section class="preset-pane" aria-label="连接预设">
    <header class="preset-heading">
      <div>
        <h3 class="preset-title">连接预设</h3>
        <p class="preset-hint">把整套模型、地址与 Key 收进预设，写作和分析模型可共用。应用后立即生效。</p>
      </div>
      <span class="preset-count">{{ presets.length }} 套</span>
    </header>

    <div v-if="presets.length" class="preset-toolbar">
      <label class="search-box">
        <Icon name="magnifying-glass" :size="15" />
        <input v-model="keyword" placeholder="搜索名称、模型或服务地址" aria-label="搜索连接预设" @keydown.enter.prevent />
        <button v-if="keyword" type="button" aria-label="清空搜索" @click="keyword = ''"><Icon name="x-mark" :size="13" /></button>
      </label>
      <span v-if="keyword" class="filter-count">{{ filteredPresets.length }} 个结果</span>
    </div>

    <div v-if="filteredPresets.length" class="preset-list">
      <article v-for="preset in filteredPresets" :key="preset.id" class="preset-card">
        <div class="preset-card-main">
          <div class="preset-name-row">
            <h4 class="preset-name">{{ preset.name }}</h4>
            <span v-if="preset.source === 'auto'" class="preset-badge">自动存档</span>
          </div>
          <div class="preset-model">{{ preset.model || '未指定模型' }}</div>
          <div class="preset-url" :title="preset.base_url || '使用厂商默认端点'">{{ preset.base_url || '使用厂商默认端点' }}</div>
          <div class="preset-meta">
            <span :class="{ ready: preset.has_api_key }"><Icon :name="preset.has_api_key ? 'check-circle' : 'x-circle'" :size="12" />{{ preset.has_api_key ? '包含 API Key' : '未保存 API Key' }}</span>
            <span>{{ preset.enabled ? `深度思考 · ${preset.effort}` : '深度思考关闭' }}</span>
          </div>
        </div>
        <div class="preset-actions">
          <div class="apply-group">
            <span>应用到</span>
            <button type="button" class="btn-ghost btn-ghost--sm" :disabled="busy" @click="emit('apply', preset.id, 'creative')">
              <Icon v-if="applying === 'creative' && applyingId === preset.id" name="loader" :size="13" class="spin spin-reduced" />
              写作模型
            </button>
            <button type="button" class="btn-ghost btn-ghost--sm" :disabled="busy" @click="emit('apply', preset.id, 'reasoning')">
              <Icon v-if="applying === 'reasoning' && applyingId === preset.id" name="loader" :size="13" class="spin spin-reduced" />
              分析模型
            </button>
          </div>
          <button type="button" class="delete-action" :disabled="busy" :aria-label="`删除预设 ${preset.name}`" @click="emit('remove', preset.id)">
            <Icon v-if="deletingId === preset.id" name="loader" :size="13" class="spin spin-reduced" />
            <Icon v-else name="trash" :size="13" />
            {{ deletingId === preset.id ? '删除中' : '删除' }}
          </button>
        </div>
      </article>
    </div>

    <div v-else-if="keyword" class="preset-empty">
      <Icon name="magnifying-glass" :size="24" />
      <strong>没有匹配的预设</strong>
      <span>换一个关键词，或清空搜索查看全部。</span>
      <button type="button" class="text-action" @click="keyword = ''">清空搜索</button>
    </div>
    <div v-else class="preset-empty">
      <Icon name="inbox" :size="26" />
      <strong>还没有连接预设</strong>
      <span>在模型服务页调试好一套连接后，点「将当前配置存为预设」即可收进这里。</span>
      <button type="button" class="btn-ghost btn-ghost--sm" @click="emit('create', 'creative')">去配置写作模型</button>
    </div>
  </section>
</template>

<style scoped>
.preset-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
.preset-title { margin: 0 0 5px; font-size: var(--text-md); font-weight: 650; }
.preset-hint { max-width: 560px; margin: 0; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.65; }
.preset-count { flex: none; padding: 4px 9px; border-radius: var(--radius-pill); background: var(--surface-panel); color: var(--text-muted); font-size: var(--text-xs); }
.preset-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.search-box { display: flex; align-items: center; gap: 7px; flex: 1; min-height: var(--control-h-md); padding: 0 10px; border: 1px solid var(--line-faint); border-radius: var(--radius-sm); background: var(--field-bg); color: var(--text-muted); box-shadow: var(--well-inset); }
.search-box:focus-within { border-color: var(--accent-500); box-shadow: var(--well-inset), var(--ring-soft); }
.search-box input { flex: 1; min-width: 0; height: 30px; padding: 0; border: 0; outline: 0; background: transparent; color: var(--text-primary); font-family: inherit; font-size: var(--text-sm); }
.search-box button { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; padding: 0; border: 0; border-radius: var(--radius-xs); background: transparent; color: var(--text-muted); cursor: pointer; }
.search-box button:hover { background: var(--state-hover); color: var(--text-primary); }
.filter-count { flex: none; color: var(--text-muted); font-size: var(--text-xs); }
.preset-list { display: grid; gap: 10px; }
.preset-card { overflow: hidden; border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--surface-card); transition: border-color var(--dur-2) var(--ease-out), box-shadow var(--dur-2) var(--ease-out); }
.preset-card:hover { border-color: color-mix(in srgb, var(--accent-500) 25%, var(--line)); box-shadow: var(--control-shadow-hover); }
.preset-card-main { padding: 14px 16px 12px; }
.preset-name-row { display: flex; align-items: center; gap: 7px; margin-bottom: 5px; }
.preset-name { overflow: hidden; margin: 0; color: var(--text-primary); font-size: var(--text-sm); font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.preset-badge { flex: none; padding: 1px 6px; border: 1px solid var(--line-faint); border-radius: var(--radius-pill); color: var(--text-muted); font-size: var(--text-xs); }
.preset-model { overflow: hidden; margin-bottom: 3px; color: var(--text-secondary); font-size: var(--text-sm); text-overflow: ellipsis; white-space: nowrap; }
.preset-url { overflow: hidden; color: var(--text-muted); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.preset-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 9px; color: var(--text-muted); font-size: var(--text-xs); }
.preset-meta span { display: inline-flex; align-items: center; gap: 4px; }
.preset-meta .ready { color: var(--ok); }
.preset-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; border-top: 1px solid var(--line-faint); background: var(--surface-panel); }
.apply-group { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.apply-group > span { margin-right: 2px; color: var(--text-muted); font-size: var(--text-xs); }
.delete-action { display: inline-flex; align-items: center; gap: 4px; flex: none; min-height: 28px; padding: 0 7px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text-muted); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.delete-action:hover:not(:disabled) { background: color-mix(in srgb, var(--danger) 7%, transparent); color: var(--danger); }
.delete-action:focus-visible, .text-action:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.delete-action:disabled { opacity: .5; cursor: default; }
.preset-empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 44px 24px; border: 1px dashed var(--line); border-radius: var(--radius-md); color: var(--text-muted); text-align: center; font-size: var(--text-xs); line-height: 1.65; }
.preset-empty strong { color: var(--text-secondary); font-size: var(--text-sm); font-weight: 600; }
.preset-empty > svg { margin-bottom: 3px; opacity: .65; }
.preset-empty .btn-ghost { margin-top: 5px; }
.text-action { padding: 3px 6px; border: 0; background: transparent; color: var(--accent-500); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@container (max-width: 48rem) {
  .preset-actions { align-items: flex-start; flex-direction: column; }
  .delete-action { align-self: flex-end; }
}
</style>
