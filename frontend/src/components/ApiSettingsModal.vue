<script setup lang="ts">
/**
 * 模型与 API：按「模型服务 / 连接预设 / 高级选项」组织全局连接配置。
 * 写作与分析草稿常驻，跨分区切换不丢输入；保存、测试和关闭共用同一份脏状态。
 * 文本模型连接测试仍由后端测已保存配置，因此有修改时按钮明确变为「保存并测试」。
 *
 * 第二轮（2026-11-28，用户反馈「不好用」）：模型服务首屏是双卡总览（模型名 / 厂商 / 配置与 Key
 * 状态 / 未保存 / 最近测试结论），点卡切换编辑对象；编辑区默认只露厂商、模型、API Key，其余收进
 * 「更多连接设置」；测试结论落在对应卡上（失败原因指到角色），页脚只剩一行摘要与动作。
 */
import { computed, reactive, ref, watch } from 'vue'
import ModalShell from './ModalShell.vue'
import ModelSlotPane from './api/ModelSlotPane.vue'
import PresetLibraryPane from './api/PresetLibraryPane.vue'
import type { ProfileRole, ProfileForm } from './api/ModelSlotPane.vue'
import ModelOverviewCards from './api/ModelOverviewCards.vue'
import { connectionUrlError, isProfileDirty, matchVendorByBaseUrl, modelWarning as getModelWarning } from './api/modelSettingsUtils'
import { ROLE_LABELS, ROLE_ORDER, roleRevision, slotStatus, slotTestRecords, testSummaryLine, type SlotTestRecord } from './api/modelSlotStatus'
import { systemApi } from '../services/api'
import type { ModelConfig, ModelConfigUpdatePayload, VendorCatalogEntry, ModelPresetItem } from '../services/api'
import { useAppSettings } from '../composables/useAppSettings'
import { useConfirmDialog } from '../composables/useConfirmDialog'
import { useToast } from '../composables/useToast'
import { describeErrorText } from '../shared/utils/errorText'
import Icon from './Icon.vue'

const { apiVisible: visible, closeApi: close } = useAppSettings()
const { show: showConfirm } = useConfirmDialog()
const { showToast } = useToast()

type SectionId = 'models' | 'presets' | 'advanced'
type AdvancedSection = 'embedding' | 'deai' | 'proxy'

const activeSection = ref<SectionId>('models')
const activeProfile = ref<ProfileRole>('creative')
const activeAdvanced = ref<AdvancedSection>('embedding')
const profileRoles: ProfileRole[] = ['reasoning', 'creative']

const profileForms = reactive<Record<ProfileRole, ProfileForm>>({
  reasoning: { model: '', api_key: '', base_url: '', enabled: false, effort: 'medium' },
  creative: { model: '', api_key: '', base_url: '', enabled: false, effort: 'medium' },
})
const profileMeta = reactive<Record<ProfileRole, { has_api_key: boolean; api_key_masked: string; configured?: boolean }>>({
  reasoning: { has_api_key: false, api_key_masked: '' },
  creative: { has_api_key: false, api_key_masked: '' },
})
const ROLE_SHORT_LABELS: Record<ProfileRole, string> = { reasoning: '分析模型', creative: '写作模型' }

// 最近一次连接测试（会话内记忆，绑定被测时的草稿版本；重开弹窗仍可见，字段一变就只能显示「已变更待重测」）
const lastTests = ref<Record<ProfileRole, SlotTestRecord | null>>({ reasoning: null, creative: null })
const rawTestMessage = ref('')

// ---------------------------------------------------------------------------
// 已保存基线与脏状态：Key 留空是「保持」，只有非空输入才算修改。
// ---------------------------------------------------------------------------
const savedConfig = ref<ModelConfig | null>(null)
const roleDirty = (role: ProfileRole) => isProfileDirty(profileForms[role], savedConfig.value?.llm[role])
const embeddingDirty = computed(() => {
  const saved = savedConfig.value?.embedding
  if (!saved) return false
  return Boolean(embeddingForm.api_key) || embeddingForm.model !== saved.model ||
    embeddingForm.base_url !== saved.base_url || embeddingForm.dimensions !== saved.dimensions ||
    embeddingForm.follow_llm !== saved.follow_llm
})
const deaiDirty = computed(() => {
  const saved = savedConfig.value?.deai
  if (!saved) return false
  return Boolean(deaiForm.api_key) || deaiForm.enabled !== saved.enabled ||
    deaiForm.model !== saved.model || deaiForm.base_url !== saved.base_url
})
const proxyDirty = computed(() => {
  const saved = savedConfig.value?.proxy
  return Boolean(saved) && (proxyForm.enabled !== saved.enabled || proxyForm.url !== saved.url)
})
const dirtyCount = computed(() => [roleDirty('creative'), roleDirty('reasoning'), embeddingDirty.value, deaiDirty.value, proxyDirty.value].filter(Boolean).length)
const hasUnsavedChanges = computed(() => dirtyCount.value > 0)
const formRevision = computed(() => JSON.stringify({ profileForms, embeddingForm, deaiForm, proxyForm }))

// ---------------------------------------------------------------------------
// 连接预设：应用只刷新目标槽的已存基线，不吞掉另一槽或高级选项的草稿。
// ---------------------------------------------------------------------------
const presets = ref<ModelPresetItem[]>([])
const applyingPreset = ref<ProfileRole | null>(null)
const applyingPresetId = ref<string | null>(null)
const deletingPresetId = ref<string | null>(null)
const savingPreset = ref(false)
const presetSavedTick = reactive<Record<ProfileRole, number>>({ reasoning: 0, creative: 0 })

async function loadPresets() {
  try {
    presets.value = (await systemApi.getModelPresets()).presets
  } catch {
    // 预设服务失败不阻塞模型配置本身。
  }
}

function applyRoleConfig(role: ProfileRole, profile: ModelConfig['llm'][ProfileRole]) {
  Object.assign(profileForms[role], {
    model: profile.model,
    base_url: profile.base_url,
    enabled: profile.enabled,
    effort: profile.effort,
    api_key: '',
  })
  profileMeta[role].has_api_key = profile.has_api_key
  profileMeta[role].api_key_masked = profile.api_key_masked
  profileMeta[role].configured = profile.configured
  vendorSelection[role] = matchVendorByBaseUrl(profile.base_url)
}

async function onApplyPreset(id: string, role: ProfileRole) {
  if (applyingPreset.value || deletingPresetId.value) return
  if (roleDirty(role)) {
    const confirmed = await showConfirm({
      title: `替换${ROLE_SHORT_LABELS[role]}的未保存修改？`,
      message: '应用预设会覆盖这个槽位当前编辑的模型、地址、Key 与思考选项。其他分区的未保存修改不受影响。',
      confirmText: '应用预设',
      cancelText: '保留当前编辑',
    })
    if (!confirmed) return
  }
  applyingPreset.value = role
  applyingPresetId.value = id
  try {
    const res = await systemApi.applyModelPreset(id, role)
    applyRoleConfig(role, res.config.llm[role])
    if (savedConfig.value) savedConfig.value.llm[role] = res.config.llm[role]
    presets.value = res.presets
    showToast(
      `已将「${res.applied.name}」应用到${ROLE_SHORT_LABELS[role]}` +
        (res.auto_captured ? `，旧配置已自动存档为「${res.auto_captured}」` : ''),
      'success',
    )
  } catch (error: any) {
    showToast('切换失败：' + (error.message || '未知错误'), 'error')
  } finally {
    applyingPreset.value = null
    applyingPresetId.value = null
  }
}

async function savePresetFor(role: ProfileRole, name: string) {
  if (savingPreset.value) return
  if (!name) {
    showToast('请先给这套配置起个名字', 'error')
    return
  }
  savingPreset.value = true
  try {
    const res = await systemApi.saveModelPreset({
      name,
      copy_from_role: role,
      model: profileForms[role].model,
      base_url: profileForms[role].base_url,
      enabled: profileForms[role].enabled,
      effort: profileForms[role].effort,
      api_key: profileForms[role].api_key || undefined,
    })
    presets.value = res.presets
    presetSavedTick[role] += 1
    showToast(`预设「${name}」已保存${res.overwrote ? '（同名覆盖）' : ''}`, 'success')
  } catch (error: any) {
    showToast('保存预设失败：' + (error.message || '未知错误'), 'error')
  } finally {
    savingPreset.value = false
  }
}

async function onDeletePreset(id: string) {
  if (deletingPresetId.value || applyingPreset.value) return
  const preset = presets.value.find((item) => item.id === id)
  const confirmed = await showConfirm({
    title: '删除连接预设？',
    message: `将删除「${preset?.name || '这套预设'}」。当前正在使用的模型配置不受影响。`,
    confirmText: '删除预设',
    cancelText: '取消',
  })
  if (!confirmed) return
  deletingPresetId.value = id
  try {
    presets.value = (await systemApi.deleteModelPreset(id)).presets
    showToast('预设已删除', 'success')
  } catch (error: any) {
    showToast('删除失败：' + (error.message || '未知错误'), 'error')
  } finally {
    deletingPresetId.value = null
  }
}

function goToProfile(role: ProfileRole) {
  activeSection.value = 'models'
  activeProfile.value = role
}

// ---------------------------------------------------------------------------
// 厂商目录：只负责候选与地址预填，用户始终可以自由输入模型名。
// ---------------------------------------------------------------------------
const vendorCatalog = ref<VendorCatalogEntry[]>([])
const catalogLoading = ref(false)
const catalogError = ref('')
const vendorSelection = reactive<Record<ProfileRole, string>>({ reasoning: 'custom', creative: 'custom' })

function currentVendor(role: ProfileRole): VendorCatalogEntry | null {
  return vendorCatalog.value.find((vendor) => vendor.id === vendorSelection[role]) || null
}
function vendorNotes(role: ProfileRole): string[] { return currentVendor(role)?.notes || [] }
function profileUrlError(role: ProfileRole): string { return connectionUrlError(profileForms[role].base_url) }

function onVendorChange(role: ProfileRole) {
  const entry = currentVendor(role)
  if (!entry) return
  if (entry.base_url) profileForms[role].base_url = entry.base_url
  if (!profileForms[role].model.trim() && entry.models.length) profileForms[role].model = entry.models[0].id
}

async function loadCatalog() {
  if (vendorCatalog.value.length || catalogLoading.value) return
  catalogLoading.value = true
  catalogError.value = ''
  try {
    const vendors = (await systemApi.getModelCatalog()).vendors
    if (!vendors.length) throw new Error('服务返回了空目录')
    vendorCatalog.value = vendors
  } catch (error: any) {
    // 自定义连接仍可使用，但目录失败必须可见、可重试，不能只剩空白下拉框。
    catalogError.value = '厂商目录加载失败：' + (error.message || '未知错误')
  } finally {
    catalogLoading.value = false
  }
}

// ---------------------------------------------------------------------------
// 高级选项表单
// ---------------------------------------------------------------------------
const embeddingForm = reactive({ model: '', api_key: '', base_url: '', dimensions: 1536, follow_llm: false })
const embeddingMeta = reactive({ has_api_key: false, api_key_masked: '' })
const embeddingInherited = reactive<{ source: 'creative' | 'reasoning' | null; base_url: string; has_api_key: boolean }>({
  source: null, base_url: '', has_api_key: false,
})
const deaiForm = reactive({ enabled: false, model: '', api_key: '', base_url: '' })
const deaiMeta = reactive({ has_api_key: false, api_key_masked: '', effective_model: '', effective_base_url: '' })
const proxyForm = reactive({ enabled: true, url: '' })

const embeddingDimensionsChanged = computed(() => {
  const saved = savedConfig.value?.embedding
  return Boolean(saved) && embeddingForm.dimensions !== saved.dimensions
})

// ---------------------------------------------------------------------------
// 加载、校验、保存与重置
// ---------------------------------------------------------------------------
const loading = ref(false)
const loadError = ref<string | null>(null)
const saving = ref(false)
const saveError = ref('')

function applyConfig(config: ModelConfig) {
  for (const role of profileRoles) applyRoleConfig(role, config.llm[role])
  Object.assign(embeddingForm, {
    model: config.embedding.model,
    dimensions: config.embedding.dimensions,
    base_url: config.embedding.base_url,
    follow_llm: config.embedding.follow_llm,
    api_key: '',
  })
  embeddingMeta.has_api_key = config.embedding.has_api_key
  embeddingMeta.api_key_masked = config.embedding.api_key_masked
  embeddingInherited.source = config.embedding.inherited?.source ?? null
  embeddingInherited.base_url = config.embedding.inherited?.base_url ?? ''
  embeddingInherited.has_api_key = config.embedding.inherited?.has_api_key ?? false
  const deai = config.deai
  Object.assign(deaiForm, {
    enabled: deai?.enabled ?? false,
    model: deai?.model ?? '',
    base_url: deai?.base_url ?? '',
    api_key: '',
  })
  deaiMeta.has_api_key = deai?.has_api_key ?? false
  deaiMeta.api_key_masked = deai?.api_key_masked ?? ''
  deaiMeta.effective_model = deai?.effective_model ?? ''
  deaiMeta.effective_base_url = deai?.effective_base_url ?? ''
  proxyForm.enabled = config.proxy.enabled
  proxyForm.url = config.proxy.url
  savedConfig.value = config
}

async function loadConfig() {
  loading.value = true
  loadError.value = null
  saveError.value = ''
  try {
    applyConfig(await systemApi.getModelConfig())
  } catch (error: any) {
    loadError.value = '无法读取模型配置：' + (error.message || '未知错误')
  } finally {
    loading.value = false
  }
}

function validateForm(): boolean {
  for (const role of ['creative', 'reasoning'] as ProfileRole[]) {
    const error = profileUrlError(role)
    if (error) {
      goToProfile(role)
      saveError.value = `${ROLE_SHORT_LABELS[role]}：${error}`
      return false
    }
  }
  if (!Number.isInteger(embeddingForm.dimensions) || embeddingForm.dimensions < 1) {
    activeSection.value = 'advanced'
    activeAdvanced.value = 'embedding'
    saveError.value = '向量维度必须是大于 0 的整数。'
    return false
  }
  const embeddingUrlError = embeddingForm.follow_llm ? '' : connectionUrlError(embeddingForm.base_url)
  if (embeddingUrlError) {
    activeSection.value = 'advanced'
    activeAdvanced.value = 'embedding'
    saveError.value = `向量记忆：${embeddingUrlError}`
    return false
  }
  const deaiUrlError = connectionUrlError(deaiForm.base_url)
  if (deaiUrlError) {
    activeSection.value = 'advanced'
    activeAdvanced.value = 'deai'
    saveError.value = `去 AI 味：${deaiUrlError}`
    return false
  }
  if (deaiForm.enabled && !deaiForm.api_key && !deaiMeta.has_api_key) {
    activeSection.value = 'advanced'
    activeAdvanced.value = 'deai'
    saveError.value = '启用去 AI 味前，请先填写阿里云百炼 API Key。'
    return false
  }
  const proxyUrlError = connectionUrlError(proxyForm.url)
  if (proxyForm.enabled && (!proxyForm.url.trim() || proxyUrlError)) {
    activeSection.value = 'advanced'
    activeAdvanced.value = 'proxy'
    saveError.value = proxyForm.url.trim() ? `网络代理：${proxyUrlError}` : '启用网络代理时，请填写代理地址。'
    return false
  }
  saveError.value = ''
  return true
}

async function save(options: { silent?: boolean; duringTest?: boolean } = {}): Promise<boolean> {
  // 保存钮虽在测试时禁用，输入框 Enter 仍会 submit；仅「保存并测试」内部允许穿过此闸。
  if (saving.value || (testing.value && !options.duringTest)) return false
  if (!hasUnsavedChanges.value) return true
  if (!validateForm()) {
    showToast(saveError.value, 'error')
    return false
  }
  if (embeddingDimensionsChanged.value) {
    const confirmed = await showConfirm({
      title: '保存新的向量维度？',
      message: `维度将从 ${savedConfig.value?.embedding.dimensions} 改为 ${embeddingForm.dimensions}。后端重启迁移时会删列重建，已有向量记忆数据会被清空。`,
      warning: '模型与代理设置会立即生效；向量维度需要重启后端后生效。',
      confirmText: '确认保存',
      cancelText: '返回修改',
    })
    if (!confirmed) return false
  }
  saving.value = true
  saveError.value = ''
  try {
    const payload: ModelConfigUpdatePayload = {
      reasoning: { ...profileForms.reasoning, api_key: profileForms.reasoning.api_key || undefined },
      creative: { ...profileForms.creative, api_key: profileForms.creative.api_key || undefined },
      embedding: {
        model: embeddingForm.model,
        dimensions: embeddingForm.dimensions,
        follow_llm: embeddingForm.follow_llm,
        base_url: embeddingForm.base_url,
        api_key: embeddingForm.api_key || undefined,
      },
      deai: {
        enabled: deaiForm.enabled,
        model: deaiForm.model,
        base_url: deaiForm.base_url,
        api_key: deaiForm.api_key || undefined,
      },
      proxy: { enabled: proxyForm.enabled, url: proxyForm.url },
    }
    applyConfig(await systemApi.updateModelConfig(payload))
    if (!options.silent) showToast('设置已保存，模型与代理立即生效', 'success')
    return true
  } catch (error: any) {
    saveError.value = '保存失败：' + (error.message || '未知错误')
    showToast(saveError.value, 'error')
    return false
  } finally {
    saving.value = false
  }
}

async function resetChanges() {
  if (!hasUnsavedChanges.value || !savedConfig.value) return
  const confirmed = await showConfirm({
    title: '撤销所有未保存修改？',
    message: '模型、向量记忆、去 AI 味和代理将恢复到最近一次保存的状态。已应用的预设和已保存的预设不受影响。',
    confirmText: '撤销修改',
    cancelText: '继续编辑',
  })
  if (confirmed) applyConfig(savedConfig.value)
}

async function requestClose() {
  if (saving.value) return
  if (hasUnsavedChanges.value) {
    const confirmed = await showConfirm({
      title: '放弃未保存的修改？',
      message: `还有 ${dirtyCount.value} 处修改没有保存。关闭后这些输入会被丢弃。`,
      confirmText: '放弃并关闭',
      cancelText: '继续编辑',
    })
    if (!confirmed) return
  }
  close()
}

// ---------------------------------------------------------------------------
// 连接测试：先保存当前草稿，再让后端测试同一套已生效配置。
// ---------------------------------------------------------------------------
interface ModelTestResult {
  success: boolean
  message: string
  model_info?: {
    reasoning_model?: string
    creative_model?: string
    reasoning_success?: boolean
    creative_success?: boolean
    embedding_configured?: boolean
    embedding_model?: string
    embedding_success?: boolean
    embedding_dimensions_returned?: number | null
    embedding_dimensions_expected?: number | null
  }
  reasoning_supported?: boolean
  response_time_ms?: number
}
const testing = ref(false)
const lastTestResult = ref<ModelTestResult | null>(null)
/** 向量模型的结论不在双卡里（高级选项），只决定整体是否「部分未通过」 */
const embeddingTestFailed = computed(() => {
  const info = lastTestResult.value?.model_info
  return Boolean(info && info.embedding_configured && info.embedding_success === false)
})
/** 双卡总览：配置 / Key / 测试 / 未保存四件事分别说，不用模型名存在冒充可用 */
const slotStatuses = computed(() => ROLE_ORDER.map((role) => {
  const siblingConfigured = role === 'reasoning'
    ? Boolean(profileForms.creative.model.trim() || profileForms.creative.api_key || profileMeta.creative.has_api_key)
    : Boolean(profileForms.reasoning.model.trim() || profileForms.reasoning.api_key || profileMeta.reasoning.has_api_key)
  return slotStatus({
    role,
    form: profileForms[role],
    meta: profileMeta[role],
    dirty: roleDirty(role),
    siblingConfigured,
    vendorLabel: currentVendor(role)?.label || '自定义 / 其他',
    test: lastTests.value[role],
  })
}))

async function runTest() {
  if (testing.value) return
  testing.value = true
  if (hasUnsavedChanges.value && !(await save({ silent: true, duringTest: true }))) {
    testing.value = false
    return
  }
  const testedRevision = formRevision.value
  try {
    const result = await systemApi.testModel({
      model: embeddingForm.model,
      base_url: embeddingForm.base_url,
      dimensions: embeddingForm.dimensions,
      follow_llm: embeddingForm.follow_llm,
      api_key: embeddingForm.api_key || undefined,
    })
    // 测试期间仍允许查看/编辑其他分区；若表单已变，旧响应只丢弃，不冒充新配置结论。
    if (formRevision.value !== testedRevision) {
      showToast('配置已在测试期间变化，请重新测试当前配置', 'info')
      return
    }
    lastTestResult.value = result
    rawTestMessage.value = result.message || ''
    // 结论按槽位落到卡上：绑定被测时的草稿版本，之后任何改动都只能显示「已变更待重测」
    lastTests.value = slotTestRecords(result, { reasoning: roleRevision(profileForms.reasoning), creative: roleRevision(profileForms.creative) })
    const failedRoles = slotStatuses.value.filter((s) => s.testState === 'failed')
    if (result.success && !embeddingTestFailed.value && !failedRoles.length) showToast('全部连接测试通过', 'success')
    else if (failedRoles.length) showToast(`${failedRoles.map((s) => s.label).join('、')}测试失败：` + failedRoles[0].testDetail, 'error')
    else showToast('连接测试完成，向量记忆需要检查', 'warning')
  } catch (error: any) {
    const message = describeErrorText(error.message, '测试请求异常')
    // 请求本身失败（网络/后端）：两卡都按失败记，原因指到「连接测试」本身
    const revision = { reasoning: roleRevision(profileForms.reasoning), creative: roleRevision(profileForms.creative) }
    for (const role of profileRoles) {
      lastTests.value[role] = { success: false, error: message, revision: revision[role], testedAt: Date.now() }
    }
    rawTestMessage.value = message
    showToast('测试请求异常：' + message, 'error')
  } finally {
    testing.value = false
  }
}

// ---------------------------------------------------------------------------
// 去 AI 味试一试（独立测试，不触发整表保存）
// ---------------------------------------------------------------------------
const deaiTesting = ref(false)
const deaiTestResult = ref<{
  success: boolean
  message: string
  input_text: string
  output_text: string
  applied: boolean
  elapsed_ms: number
} | null>(null)

async function runDeaiTest() {
  if (deaiTesting.value) return
  deaiTesting.value = true
  deaiTestResult.value = null
  const testedRevision = JSON.stringify([deaiForm.enabled, deaiForm.model, deaiForm.base_url, deaiForm.api_key])
  try {
    const result = await systemApi.testDeai({
      model: deaiForm.model || undefined,
      base_url: deaiForm.base_url || undefined,
      api_key: deaiForm.api_key || undefined,
    })
    if (JSON.stringify([deaiForm.enabled, deaiForm.model, deaiForm.base_url, deaiForm.api_key]) !== testedRevision) {
      showToast('小模型配置已变化，请重新测试', 'info')
      return
    }
    deaiTestResult.value = result
    if (result.success) showToast('小模型调用走通', 'success')
    else if (result.skipped) showToast('未发起调用：' + result.message, 'warning')
    else showToast('小模型调用失败', 'error')
  } catch (error: any) {
    showToast('试一试请求异常：' + (error.message || '未知错误'), 'error')
  } finally {
    deaiTesting.value = false
  }
}
watch(() => [deaiForm.enabled, deaiForm.model, deaiForm.base_url, deaiForm.api_key], () => { deaiTestResult.value = null })

// ---------------------------------------------------------------------------
// 导航与页脚状态
// ---------------------------------------------------------------------------
const advancedEnabledCount = computed(() => [embeddingForm.follow_llm || Boolean(embeddingForm.model), deaiForm.enabled, proxyForm.enabled].filter(Boolean).length)
const navItems = computed(() => [
  { id: 'models' as SectionId, icon: 'bolt', title: '模型服务', status: '写作与分析' },
  { id: 'presets' as SectionId, icon: 'inbox', title: '连接预设', status: presets.value.length ? `${presets.value.length} 套已保存` : '暂无预设' },
  { id: 'advanced' as SectionId, icon: 'settings', title: '高级选项', status: advancedEnabledCount.value ? `${advancedEnabledCount.value} 项已配置` : '通常无需修改' },
])
const advancedItems = computed(() => [
  { id: 'embedding' as AdvancedSection, icon: 'link', title: '向量记忆', status: embeddingForm.follow_llm ? '跟随文本模型' : (embeddingForm.model ? '独立连接' : '未配置') },
  { id: 'deai' as AdvancedSection, icon: 'wand', title: '去 AI 味', status: deaiForm.enabled ? '已启用' : '未启用' },
  { id: 'proxy' as AdvancedSection, icon: 'globe', title: '网络代理', status: proxyForm.enabled ? '已启用' : '已关闭' },
])
const footerStatus = computed(() => hasUnsavedChanges.value ? `${dirtyCount.value} 处修改待保存` : '所有更改已保存')
const testButtonText = computed(() => testing.value ? (saving.value ? '保存配置中…' : '测试连接中…') : (hasUnsavedChanges.value ? '保存并测试连接' : '测试全部连接'))
/** 页脚只留一行摘要；逐槽位的原因在双卡上 */
const testSummary = computed(() => testSummaryLine(slotStatuses.value))
const testSummaryTone = computed(() => {
  const states = slotStatuses.value.map((s) => s.testState)
  return states.includes('failed') || embeddingTestFailed.value ? 'error' : states.includes('stale') || states.includes('untested') ? 'warning' : 'ok'
})

watch(visible, (isVisible) => {
  if (!isVisible) return
  activeSection.value = 'models'
  activeProfile.value = 'creative'
  activeAdvanced.value = 'embedding'
  lastTestResult.value = null
  deaiTestResult.value = null
  loadConfig()
  loadCatalog()
  loadPresets()
}, { immediate: true })
</script>

<template>
  <ModalShell
    v-if="visible"
    title="模型与 API"
    subtitle="配置全局 AI 服务。修改仅在保存后生效，与具体书籍无关。"
    width="960px"
    @close="requestClose"
  >
    <div v-if="loadError" class="load-state load-state--error">
      <Icon name="exclamation-circle" :size="22" />
      <strong>配置加载失败</strong>
      <span>{{ loadError }}</span>
      <button type="button" class="btn-ghost btn-ghost--sm" @click="loadConfig"><Icon name="arrow-path" :size="13" />重新加载</button>
    </div>
    <div v-else-if="loading" class="load-state" role="status">
      <Icon name="loader" :size="20" class="spin spin-reduced" />
      <strong>正在读取模型配置</strong>
      <span>已保存的 API Key 只会以掩码形式载入。</span>
    </div>

    <form v-else id="model-api-form" class="api-layout" @submit.prevent="save()">
      <nav class="api-nav" aria-label="模型设置分区">
        <div class="nav-eyebrow">设置分组</div>
        <button
          v-for="item in navItems"
          :key="item.id"
          type="button"
          class="api-nav-item"
          :class="{ active: activeSection === item.id }"
          :aria-current="activeSection === item.id ? 'true' : undefined"
          @click="activeSection = item.id"
        >
          <span class="nav-icon"><Icon :name="item.icon" :size="17" /></span>
          <span class="api-nav-text">
            <span class="api-nav-title">{{ item.title }}</span>
            <span class="api-nav-status">{{ item.status }}</span>
          </span>
          <Icon v-if="activeSection === item.id" name="chevron-right" :size="13" class="nav-chevron" />
        </button>
        <div class="nav-note">
          <Icon name="lock-closed" :size="14" />
          <span>配置与 Key 仅保存在本机，不会随书籍备份外发。</span>
        </div>
      </nav>

      <main class="api-content">
        <section v-show="activeSection === 'models'" class="models-pane">
          <header class="content-heading">
            <div>
              <h2>模型服务</h2>
              <p>上面两张卡随时说明写作与分析模型的配置、Key 与测试状态；点卡片切换要编辑的那一张。</p>
            </div>
          </header>

          <ModelOverviewCards
            :slots="slotStatuses"
            :active-role="activeProfile"
            :testing="testing"
            :raw-message="rawTestMessage"
            @select="goToProfile"
          />

          <div v-if="catalogLoading" class="catalog-status" role="status">
            <Icon name="loader" :size="14" class="spin spin-reduced" /> 正在加载厂商目录…
          </div>
          <div v-else-if="catalogError" class="catalog-status catalog-status--error" role="alert">
            <Icon name="exclamation-circle" :size="14" />
            <span>{{ catalogError }}。仍可选择「自定义 / 其他」手动配置。</span>
            <button type="button" @click="loadCatalog"><Icon name="arrow-path" :size="12" />重试</button>
          </div>

          <ModelSlotPane
            v-show="activeProfile === 'creative'"
            v-model:vendor-selection="vendorSelection.creative"
            :form="profileForms.creative"
            :meta="profileMeta.creative"
            role="creative"
            :vendor-catalog="vendorCatalog"
            :notes="vendorNotes('creative')"
            :warning="getModelWarning(profileForms.creative)"
            :error="profileUrlError('creative')"
            :saving-preset="savingPreset"
            :preset-saved-tick="presetSavedTick.creative"
            @vendor-change="onVendorChange('creative')"
            @save-preset="(name: string) => savePresetFor('creative', name)"
          />
          <ModelSlotPane
            v-show="activeProfile === 'reasoning'"
            v-model:vendor-selection="vendorSelection.reasoning"
            :form="profileForms.reasoning"
            :meta="profileMeta.reasoning"
            role="reasoning"
            :vendor-catalog="vendorCatalog"
            :notes="vendorNotes('reasoning')"
            :warning="getModelWarning(profileForms.reasoning)"
            :error="profileUrlError('reasoning')"
            :saving-preset="savingPreset"
            :preset-saved-tick="presetSavedTick.reasoning"
            @vendor-change="onVendorChange('reasoning')"
            @save-preset="(name: string) => savePresetFor('reasoning', name)"
          />
        </section>

        <PresetLibraryPane
          v-show="activeSection === 'presets'"
          :presets="presets"
          :applying="applyingPreset"
          :applying-id="applyingPresetId"
          :deleting-id="deletingPresetId"
          @apply="onApplyPreset"
          @remove="onDeletePreset"
          @create="goToProfile"
        />

        <section v-show="activeSection === 'advanced'" class="advanced-pane">
          <header class="content-heading advanced-heading">
            <div>
              <h2>高级选项</h2>
              <p>增强记忆、文字抛光与网络连接。日常写作通常只需配置模型服务。</p>
            </div>
          </header>
          <div class="advanced-tabs" role="group" aria-label="高级选项类型">
            <button
              v-for="item in advancedItems"
              :key="item.id"
              type="button"
              :class="{ active: activeAdvanced === item.id }"
              :aria-pressed="activeAdvanced === item.id"
              @click="activeAdvanced = item.id"
            >
              <Icon :name="item.icon" :size="16" />
              <span><strong>{{ item.title }}</strong><small>{{ item.status }}</small></span>
            </button>
          </div>

          <section v-show="activeAdvanced === 'embedding'" class="advanced-card">
            <header class="advanced-card-heading">
              <div><h3>向量记忆</h3><p>不配置也能使用结构化与词法记忆；配置后叠加向量召回增强。</p></div>
              <span class="optional-badge">可选</span>
            </header>
            <div class="setting-toggle-row">
              <div><strong>连接跟随文本模型</strong><span>与写作模型共用 Key 和服务地址，切换文本模型时无需重复配置。</span></div>
              <button type="button" class="switch" role="switch" :aria-checked="embeddingForm.follow_llm" aria-label="向量连接跟随文本模型" @click="embeddingForm.follow_llm = !embeddingForm.follow_llm"><span class="switch-thumb" /></button>
            </div>
            <div class="advanced-field-grid">
              <label class="advanced-field"><span>Embedding 模型</span><input v-model="embeddingForm.model" class="field" placeholder="text-embedding-v2" spellcheck="false" /></label>
              <label class="advanced-field dimension-field"><span>向量维度</span><input v-model.number="embeddingForm.dimensions" type="number" min="1" step="1" class="field" /></label>
            </div>
            <template v-if="!embeddingForm.follow_llm">
              <label class="advanced-field"><span>API Key <small v-if="embeddingMeta.has_api_key">已保存 {{ embeddingMeta.api_key_masked }}</small></span><input v-model="embeddingForm.api_key" type="password" class="field" :placeholder="embeddingMeta.has_api_key ? '留空继续使用已保存 Key' : '输入 Embedding 服务 API Key'" autocomplete="new-password" /></label>
              <label class="advanced-field"><span>服务地址</span><input v-model="embeddingForm.base_url" class="field" placeholder="留空默认阿里云 DashScope 兼容模式" spellcheck="false" /></label>
            </template>
            <div v-else class="inline-note" :class="{ warning: !embeddingInherited.has_api_key }">
              <Icon :name="embeddingInherited.has_api_key ? 'check-circle' : 'exclamation-circle'" :size="15" />
              <span v-if="embeddingInherited.has_api_key">将使用{{ embeddingInherited.source === 'reasoning' ? '分析' : '写作' }}模型连接：{{ embeddingInherited.base_url || '厂商默认端点' }}</span>
              <span v-else>写作与分析模型均未保存 API Key，跟随模式下向量记忆暂不可用。</span>
            </div>
            <div v-if="embeddingDimensionsChanged" class="inline-note warning"><Icon name="exclamation-circle" :size="15" /><span>维度变化需要重启后端；迁移会删列重建并清空已有向量记忆，保存时会再次确认。</span></div>
          </section>

          <section v-show="activeAdvanced === 'deai'" class="advanced-card">
            <header class="advanced-card-heading">
              <div><h3>去 AI 味小模型</h3><p>仅抛光 100 字以内的续写短稿；事实、数字或专名被改坏时自动回退原文。</p></div>
              <span class="optional-badge">实验</span>
            </header>
            <div class="setting-toggle-row">
              <div><strong>启用短稿抛光</strong><span>未启用或缺少 Key 时，写作流程保持零变化。</span></div>
              <button type="button" class="switch" role="switch" :aria-checked="deaiForm.enabled" aria-label="启用去 AI 味" @click="deaiForm.enabled = !deaiForm.enabled"><span class="switch-thumb" /></button>
            </div>
            <div class="advanced-field-grid advanced-field-grid--equal">
              <label class="advanced-field"><span>模型部署名</span><input v-model="deaiForm.model" class="field" :placeholder="deaiMeta.effective_model || '百炼部署管理中的部署名'" spellcheck="false" /></label>
              <label class="advanced-field"><span>API Key <small v-if="deaiMeta.has_api_key">已保存 {{ deaiMeta.api_key_masked }}</small></span><input v-model="deaiForm.api_key" type="password" class="field" :placeholder="deaiMeta.has_api_key ? '留空继续使用已保存 Key' : '阿里云百炼 DashScope API Key'" autocomplete="new-password" /></label>
            </div>
            <label class="advanced-field"><span>服务地址 <small>通常无需修改</small></span><input v-model="deaiForm.base_url" class="field" :placeholder="deaiMeta.effective_base_url || '留空使用百炼原生生成端点'" spellcheck="false" /></label>
            <div class="advanced-actions"><button type="button" class="btn-ghost btn-ghost--sm" :disabled="deaiTesting" @click="runDeaiTest"><Icon :name="deaiTesting ? 'loader' : 'play'" :size="13" :class="{ 'spin spin-reduced': deaiTesting }" />{{ deaiTesting ? '正在调用…' : '用示例片段试一试' }}</button><span>使用当前输入测试，不会自动保存。</span></div>
            <div v-if="deaiTestResult" class="deai-result" :class="deaiTestResult.success ? 'success' : 'error'" role="status">
              <div class="result-line"><strong>{{ deaiTestResult.message }}</strong><span>{{ deaiTestResult.elapsed_ms }}ms</span></div>
              <div v-if="deaiTestResult.input_text" class="deai-diff"><div><span>原文</span>{{ deaiTestResult.input_text }}</div><div><span>结果</span>{{ deaiTestResult.output_text }}<small v-if="!deaiTestResult.applied">（未采纳，见上方说明）</small></div></div>
            </div>
          </section>

          <section v-show="activeAdvanced === 'proxy'" class="advanced-card">
            <header class="advanced-card-heading"><div><h3>网络代理</h3><p>只影响模型与向量服务的出站请求，不影响应用内其他功能。</p></div></header>
            <div class="setting-toggle-row">
              <div><strong>通过代理连接模型服务</strong><span>保存后立即生效；关闭后直连服务商。</span></div>
              <button type="button" class="switch" role="switch" :aria-checked="proxyForm.enabled" aria-label="启用网络代理" @click="proxyForm.enabled = !proxyForm.enabled"><span class="switch-thumb" /></button>
            </div>
            <label v-if="proxyForm.enabled" class="advanced-field"><span>代理地址</span><input v-model="proxyForm.url" class="field" placeholder="http://127.0.0.1:4780" spellcheck="false" /><small>支持 http:// 或 https:// 代理地址，例如本机代理端口。</small></label>
            <div v-else class="inline-note"><Icon name="information-circle" :size="15" /><span>代理已关闭，模型请求将直接连接服务商。</span></div>
          </section>
        </section>
      </main>
    </form>

    <template #footer>
      <div class="footer-stack">
        <div v-if="saveError" class="save-error" role="alert"><Icon name="exclamation-circle" :size="14" />{{ saveError }}</div>
        <div v-if="lastTestResult" class="test-summary" :class="`test-summary--${testSummaryTone}`" role="status" data-testid="api-test-summary">
          <Icon :name="testSummaryTone === 'ok' ? 'check-circle' : 'exclamation-circle'" :size="13" />
          <span>{{ testSummary }}{{ embeddingTestFailed ? ' · 向量记忆失败（见高级选项）' : '' }}<template v-if="lastTestResult.response_time_ms"> · {{ Math.round(lastTestResult.response_time_ms) }}ms</template></span>
          <small>原因见上方对应模型卡</small>
        </div>

        <div class="footer-row">
          <button type="button" class="btn-ghost footer-test" :disabled="testing || saving || loading || Boolean(loadError)" @click="runTest">
            <Icon :name="testing ? 'loader' : 'play'" :size="14" :class="{ 'spin spin-reduced': testing }" />
            {{ testButtonText }}
          </button>
          <div class="footer-actions">
            <span class="footer-status" :class="{ dirty: hasUnsavedChanges }"><span class="status-dot" />{{ footerStatus }}</span>
            <button type="button" class="btn-ghost btn-ghost--sm reset-button" :disabled="!hasUnsavedChanges || saving || testing" title="撤销所有未保存修改" @click="resetChanges"><Icon name="arrow-uturn-left" :size="13" />重置</button>
            <button type="button" class="btn-ghost" :disabled="saving" @click="requestClose">取消</button>
            <button type="submit" form="model-api-form" class="btn-primary btn-primary-instrument" :disabled="!hasUnsavedChanges || saving || testing || loading">
              <Icon :name="saving ? 'loader' : 'check'" :size="14" :class="{ 'spin spin-reduced': saving }" />
              {{ saving ? '保存中…' : '保存更改' }}
            </button>
          </div>
        </div>
      </div>
    </template>
  </ModalShell>
</template>

<style scoped>
.load-state { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; min-height: min(500px, 58vh); color: var(--text-muted); font-size: var(--text-sm); text-align: center; }
.load-state strong { color: var(--text-secondary); font-size: var(--text-md); font-weight: 600; }
.load-state--error > svg { color: var(--danger); }
.load-state .btn-ghost { margin-top: 8px; }
.api-layout { display: flex; align-items: stretch; min-height: min(580px, 64vh); margin: -20px -24px; }
.api-nav { display: flex; flex-direction: column; width: 184px; flex-shrink: 0; padding: 18px 10px 14px; border-right: 1px solid var(--line-faint); background: var(--surface-panel); }
.nav-eyebrow { padding: 0 10px 9px; color: var(--text-muted); font-size: var(--text-xs); font-weight: 600; letter-spacing: .08em; }
.api-nav-item { position: relative; display: flex; align-items: center; gap: 9px; width: 100%; min-height: 52px; padding: 7px 9px; margin-bottom: 4px; border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; cursor: pointer; text-align: left; transition: background var(--dur-2) var(--ease-out), border-color var(--dur-2) var(--ease-out); }
.api-nav-item:hover { background: var(--state-hover); }
.api-nav-item:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.api-nav-item:active { background: var(--state-active); }
.api-nav-item.active { border-color: color-mix(in srgb, var(--accent-500) 16%, transparent); background: color-mix(in srgb, var(--accent-500) 10%, transparent); box-shadow: inset 0 1px 0 color-mix(in srgb, #fff 40%, transparent); }
.nav-icon { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; flex: none; border-radius: var(--radius-sm); color: var(--text-muted); }
.api-nav-item.active .nav-icon { background: color-mix(in srgb, var(--accent-500) 11%, transparent); color: var(--accent-500); }
.api-nav-text { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.api-nav-title { color: var(--text-primary); font-size: var(--text-sm); }
.api-nav-item.active .api-nav-title { font-weight: 600; }
.api-nav-status { overflow: hidden; color: var(--text-muted); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.nav-chevron { color: var(--accent-500); }
.nav-note { display: flex; align-items: flex-start; gap: 7px; margin: auto 7px 0; padding-top: 18px; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.55; }
.nav-note svg { margin-top: 2px; }
.api-content { flex: 1; min-width: 0; height: min(640px, 70vh); overflow-y: auto; overscroll-behavior: contain; padding: 22px 26px 28px; scrollbar-gutter: stable; background: color-mix(in srgb, var(--surface-panel) 58%, var(--surface-float)); }
.content-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; margin-bottom: 20px; }
.content-heading h2 { margin: 0 0 5px; color: var(--text-primary); font-size: var(--text-lg); font-weight: 650; }
.content-heading p { max-width: 510px; margin: 0; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.6; }
.catalog-status { display: flex; align-items: center; gap: 7px; margin: -6px 0 14px; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-panel); color: var(--text-muted); font-size: var(--text-xs); }
.catalog-status--error { border: 1px solid color-mix(in srgb, var(--warn) 25%, transparent); background: color-mix(in srgb, var(--warn) 6%, transparent); color: var(--warn); }
.catalog-status > span { flex: 1; }
.catalog-status > button { display: inline-flex; align-items: center; gap: 4px; flex: none; padding: 3px 7px; border: 0; border-radius: var(--radius-xs); background: var(--state-hover); color: var(--text-primary); font-family: inherit; font-size: var(--text-xs); cursor: pointer; }
.catalog-status > button:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.test-summary { display: flex; align-items: center; gap: 7px; padding: 7px 10px; border: 1px solid var(--line-faint); border-radius: var(--radius-sm); background: var(--surface-card); color: var(--text-secondary); font-size: var(--text-xs); }
.test-summary small { margin-left: auto; color: var(--text-muted); white-space: nowrap; }
.test-summary--ok { border-color: color-mix(in srgb, var(--ok) 35%, transparent); background: color-mix(in srgb, var(--ok) 5%, var(--surface-card)); }
.test-summary--ok > svg { color: var(--ok); }
.test-summary--warning { border-color: color-mix(in srgb, var(--warn) 35%, transparent); background: color-mix(in srgb, var(--warn) 5%, var(--surface-card)); }
.test-summary--warning > svg { color: var(--warn); }
.test-summary--error { border-color: color-mix(in srgb, var(--danger) 35%, transparent); background: color-mix(in srgb, var(--danger) 5%, var(--surface-card)); }
.test-summary--error > svg { color: var(--danger); }
.advanced-heading { margin-bottom: 16px; }
.advanced-tabs { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 14px; }
.advanced-tabs button { display: flex; align-items: center; gap: 9px; min-width: 0; min-height: 54px; padding: 8px 10px; border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--surface-panel); color: var(--text-muted); font-family: inherit; text-align: left; cursor: pointer; transition: border-color var(--dur-1) var(--ease-out), background var(--dur-1) var(--ease-out); }
.advanced-tabs button:hover { border-color: var(--hover-line); }
.advanced-tabs button.active { border-color: color-mix(in srgb, var(--accent-500) 35%, transparent); background: var(--state-selected); color: var(--accent-500); }
.advanced-tabs button:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.advanced-tabs button > span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.advanced-tabs strong { overflow: hidden; color: var(--text-primary); font-size: var(--text-xs); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.advanced-tabs small { overflow: hidden; color: var(--text-muted); font-size: var(--text-xs); text-overflow: ellipsis; white-space: nowrap; }
.advanced-card { padding: 18px; border: 1px solid var(--line-faint); border-radius: var(--radius-md); background: var(--surface-card); }
.advanced-card-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.advanced-card-heading h3 { margin: 0 0 5px; font-size: var(--text-md); font-weight: 650; }
.advanced-card-heading p { margin: 0; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.6; }
.optional-badge { flex: none; padding: 2px 7px; border: 1px solid var(--line-faint); border-radius: var(--radius-pill); color: var(--text-muted); font-size: var(--text-xs); }
.setting-toggle-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; padding: 12px 14px; border-radius: var(--radius-sm); background: var(--surface-panel); }
.setting-toggle-row > div { display: flex; flex-direction: column; gap: 4px; }
.setting-toggle-row strong { font-size: var(--text-sm); font-weight: 600; }
.setting-toggle-row span { color: var(--text-muted); font-size: var(--text-xs); line-height: 1.5; }
.switch { position: relative; flex: none; width: 38px; height: 22px; padding: 2px; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--state-active); cursor: pointer; transition: background var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out); }
.switch[aria-checked='true'] { border-color: var(--accent-500); background: var(--accent-500); }
.switch-thumb { display: block; width: 16px; height: 16px; border-radius: 50%; background: var(--accent-contrast); box-shadow: 0 1px 3px color-mix(in srgb, #000 18%, transparent); transition: transform var(--dur-1) var(--ease-out); }
.switch[aria-checked='true'] .switch-thumb { transform: translateX(16px); }
.switch:focus-visible { outline: none; box-shadow: var(--ring-strong); }
.advanced-field-grid { display: grid; grid-template-columns: minmax(0, 1fr) 120px; gap: 12px; }
.advanced-field-grid--equal { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.advanced-field { display: block; margin-bottom: 13px; }
.advanced-field > span { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin-bottom: 6px; color: var(--text-secondary); font-size: var(--text-xs); font-weight: 550; }
.advanced-field small { color: var(--text-muted); font-size: var(--text-xs); font-weight: 400; }
.advanced-field > small { display: block; margin-top: 6px; line-height: 1.5; }
.inline-note { display: flex; align-items: flex-start; gap: 7px; margin-top: 10px; padding: 9px 11px; border: 1px solid var(--line-faint); border-radius: var(--radius-sm); background: var(--surface-panel); color: var(--text-muted); font-size: var(--text-xs); line-height: 1.55; }
.inline-note svg { margin-top: 2px; }
.inline-note.warning { border-color: color-mix(in srgb, var(--warn) 25%, transparent); background: color-mix(in srgb, var(--warn) 7%, transparent); color: var(--warn); }
.advanced-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-top: 3px; }
.advanced-actions > span { color: var(--text-muted); font-size: var(--text-xs); }
.deai-result { margin-top: 12px; padding: 11px 12px; border: 1px solid var(--line-faint); border-radius: var(--radius-sm); font-size: var(--text-xs); }
.deai-result.success { border-color: color-mix(in srgb, var(--ok) 35%, transparent); background: color-mix(in srgb, var(--ok) 5%, transparent); }
.deai-result.error { border-color: color-mix(in srgb, var(--danger) 35%, transparent); background: color-mix(in srgb, var(--danger) 5%, transparent); }
.result-line { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; line-height: 1.55; }
.result-line strong { color: var(--text-primary); font-weight: 600; }
.result-line > span { flex: none; color: var(--text-muted); }
.deai-diff { display: grid; gap: 7px; margin-top: 9px; color: var(--text-secondary); line-height: 1.6; word-break: break-word; }
.deai-diff > div > span { display: inline-block; min-width: 34px; margin-right: 7px; color: var(--text-muted); }
.deai-diff small { margin-left: 5px; color: var(--text-muted); }
.footer-stack { display: flex; flex-direction: column; gap: 10px; width: 100%; }
.save-error { display: flex; align-items: center; gap: 6px; color: var(--danger); font-size: var(--text-xs); }
.footer-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.footer-test { flex: none; }
.footer-actions { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 8px; }
.footer-status { display: inline-flex; align-items: center; gap: 6px; margin-right: 3px; color: var(--text-muted); font-size: var(--text-xs); white-space: nowrap; }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--ok); }
.footer-status.dirty { color: var(--warn); }
.footer-status.dirty .status-dot { background: var(--warn); }
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@container (max-width: 52rem) {
  .api-layout { flex-direction: column; }
  .api-nav { flex-direction: row; width: 100%; padding: 8px; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--line-faint); }
  .nav-eyebrow, .nav-note, .nav-chevron { display: none; }
  .api-nav-item { flex: 1; min-width: 140px; margin: 0 3px 0 0; }
  .api-content { height: min(540px, 58vh); padding: 18px; }
  .content-heading { flex-direction: column; }
  .footer-row { align-items: flex-start; flex-direction: column; }
  .footer-actions { justify-content: flex-end; width: 100%; }
  .test-summary small { display: none; }
}
@container (max-width: 40rem) {
  .advanced-tabs { grid-template-columns: 1fr; }
  .advanced-field-grid, .advanced-field-grid--equal { grid-template-columns: 1fr; }
  .footer-status { flex-basis: 100%; }
  .reset-button { display: none; }
}
</style>
