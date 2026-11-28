<script setup lang="ts">
/**
 * 对话式设定工坊容器（设计稿 15 §8；AI 共创默认第一入口升级为双模式）。
 *
 * 编排：useSettingChat 状态机 + SettingChatWorkspace 共享工作区（modal/page
 * 复用同一交互逻辑，禁止两套）。
 * props：bookId + domain（world|outline|style）+ mode?: 'modal'|'page'（默认
 * modal 向后兼容）+ closeLabel?: string（page 右上「回到辅助视图」按钮文案，
 * 如世界页「活舆图」）。
 * emits：close（modal 关弹窗 / page 切回辅助视图——都只藏 UI，持久会话与
 * 未采纳提案按表保留，绝不调 delete）、applied（采纳成功后父页刷新）、
 * preview-change（向宿主输出提案+勾选集；关闭/卸载输出空预览）。
 * page：全页主工作台（无遮罩/无焦点陷阱，普通 section/h1，无 Esc 关闭）；
 * 不自动发送任何消息。modal：保持 ModalShell 原行为（focus trap/Esc 栈）。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ModalShell from '../../../components/ModalShell.vue'
import Icon from '../../../components/Icon.vue'
import { hasActiveProposal, statusLabel, summarizeApplied } from '../engine/settingChatEngine'
import {
  auxiliaryViewLabel,
  pageTitle,
  previewOutputSignature,
  resolveChatSurface,
  type ChatSurface,
} from '../engine/workspaceMode'
import { useSettingChat } from '../composables/useSettingChat'
import type {
  SettingChatDomain,
  SettingChatProposal,
} from '../../../services/api/domain/settingChat.api'
import RecentConversations from '../presentation/RecentConversations.vue'
import SettingChatWorkspace from '../presentation/SettingChatWorkspace.vue'

const props = defineProps<{
  bookId: string
  domain: SettingChatDomain
  /** 渲染面：modal=弹窗（默认）；page=全页工作台；dock=宿主内常驻副驾 */
  mode?: string
  /** page 右上「回到辅助视图」按钮文案（如世界页=活舆图） */
  closeLabel?: string
  /** dock 当前宿主对象提示与一键带入文本（只填输入，不自动发送） */
  contextLabel?: string
  contextPrompt?: string
  /** dock 上下文芯片图标名（宿主按对象类型给：clock / map-pin / user / link / book-open） */
  contextIcon?: string
}>()

const emit = defineEmits<{
  close: []
  applied: []
  /** 宿主实时预览：提案与当前勾选集同源快照；空载荷用于清除宿主预览 */
  'preview-change': [payload: { proposal: SettingChatProposal | null; selectedIds: string[] }]
}>()

const surface = computed<ChatSurface>(() => resolveChatSurface(props.mode))

const chat = useSettingChat(props.bookId, props.domain)
const previewProposal = computed(() =>
  chat.active.value && hasActiveProposal(chat.active.value) ? chat.proposal.value : null,
)

let lastPreviewSignature: string | null = null

/** 三种渲染面共用同一输出；world + dock 不按可见性截断状态机更新。 */
function publishPreview(force = false) {
  const proposal = previewProposal.value
  // 快照选择集，避免宿主收到后受后续数组替换/深层联动影响。
  const selectedIds = [...chat.selectedIds.value]
  const signature = previewOutputSignature(proposal, selectedIds)
  if (!force && signature === lastPreviewSignature) return
  lastPreviewSignature = signature
  emit('preview-change', { proposal, selectedIds })
}

/** 副驾重开 / 宿主手编预演结束后主动恢复当前有效提案，不重建会话。 */
function republishPreview() {
  publishPreview(true)
}
defineExpose({ republishPreview })

/** 关闭/卸载必须明确清宿主预览，即使上次已是空也发一次作为清理边界。 */
function clearPreview() {
  lastPreviewSignature = previewOutputSignature(null, [])
  emit('preview-change', { proposal: null, selectedIds: [] })
}

// proposal 派生自 active，覆盖 init/切换/send+retry/revalidate/apply/reject；
// selectedIds 独立监听，覆盖逐项/全选与上述流程后的默认选择集重建。
watch(
  [previewProposal, chat.selectedIds],
  () => publishPreview(),
  { deep: true, immediate: true },
)

/** 最近一条作者消息文本：发送失败时供时间线「重试」 */
const lastAuthorText = ref('')
/** 快捷填充（起步 chip / 问题 chip → 输入框；只填不发） */
const fillText = ref('')

/** 发送失败时重试文案：优先最近一条作者消息，chip 填充未发送时兜底 */
const failedText = computed(() => (chat.sendFailed.value ? lastAuthorText.value || fillText.value : ''))

const subtitle = computed(() => {
  const status = chat.active.value ? statusLabel(chat.active.value.status) : '加载中'
  return `先商量，逐项确认后才写入 · ${status}`
})

/** aria-live 播报文本：busy / 冲突 / 采纳结果 */
const liveMessage = computed(() => {
  if (chat.phase.value === 'sending') return 'AI 正在生成提案'
  if (chat.phase.value === 'applying') return '正在采纳所选操作'
  if (chat.phase.value === 'revalidating') return '正在重新校验提案'
  if (chat.conflictKind.value === 'stale') return '提案基线过期，请重新校验后再采纳'
  if (chat.lastApplied.value) return summarizeApplied(chat.lastApplied.value.applied)
  if (chat.error.value) return chat.error.value
  return ''
})

const title = computed(() => pageTitle(props.domain))
/** page 关闭按钮文案：优先 closeLabel（如「活舆图」），缺省回域标签 */
const pageCloseLabel = computed(() => props.closeLabel || auxiliaryViewLabel(props.domain))

function onSend(text: string) {
  lastAuthorText.value = text
  fillText.value = ''
  void chat.send(text)
}

function onFill(text: string) {
  // 同一条 chip 第二次点击时 fillText 值不变、AuthorComposer 的 watch 不触发；
  // 先置空再 nextTick 回填，保证手动删光后重复点击仍能回灌输入框。只填不发。
  fillText.value = ''
  void nextTick(() => {
    fillText.value = text
  })
}

function onRetry(text: string) {
  // 保留 lastAuthorText：重试再失败时时间线上的「重试」入口与错误提示仍在
  void chat.retrySend(text)
}

function onContextFill() {
  if (props.contextPrompt) onFill(props.contextPrompt)
}

async function onApply() {
  await chat.applySelected()
  if (chat.lastApplied.value) emit('applied')
}

/**
 * 关闭只藏 UI：会话与未采纳提案持久保留（服务端），不调 delete。
 * modal/page 一致；page 由父级 v-show 切回辅助视图，这里不做任何输入
 * 草稿清理或重载（重开续聊，draft 在 composer 内部自持有）。
 */
function onClose() {
  chat.resetUiState()
  clearPreview()
  emit('close')
}

onMounted(() => {
  void chat.init()
})

onBeforeUnmount(clearPreview)
</script>

<template>
  <!-- ==================== modal：保持原 ModalShell 行为 ==================== -->
  <ModalShell
    v-if="surface === 'modal'"
    :title="title"
    :subtitle="subtitle"
    width="1180px"
    @close="onClose"
  >
    <SettingChatWorkspace
      surface="modal"
      :domain="domain"
      :conversations="chat.conversations.value"
      :active="chat.active.value"
      :proposal="chat.proposal.value"
      :selected-ids="chat.selectedIds.value"
      :busy="chat.busy.value"
      :phase="chat.phase.value"
      :error="chat.error.value"
      :failed-text="failedText"
      :conflict="chat.conflictKind.value === 'stale'"
      :conflict-message="chat.conflictMessage.value"
      :applied-result="chat.lastApplied.value"
      :live-message="liveMessage"
      :fill-text="fillText"
      @new="chat.newConversation()"
      @select="chat.switchConversation($event)"
      @send="onSend"
      @retry="onRetry"
      @fill="onFill"
      @toggle="chat.toggleOp"
      @toggle-all="chat.toggleAll"
      @apply="onApply"
      @reject="chat.rejectAll()"
      @revalidate="chat.revalidate()"
      @reload="chat.init()"
    />
  </ModalShell>

  <!-- ==================== dock：宿主内副驾（不遮画布、不接管 Esc） ====================
       2026-11-23 对稿 v2「AI 抽屉」：头部 = 灵珠 + 标题 + 会话菜单 + 收起；
       其下「当前上下文」芯片行（一键带入只填输入）；对话与输入区由同一 Workspace 承载。 -->
  <section v-else-if="surface === 'dock'" class="scd" :aria-label="title">
    <header class="scd-header">
      <span class="scd-orb" aria-hidden="true"><Icon name="sparkles" :size="16" /></span>
      <div class="scd-headings">
        <h2 class="scd-title">{{ title }}</h2>
        <p class="scd-subtitle">{{ subtitle }}</p>
      </div>
      <RecentConversations
        class="scd-sessions"
        variant="menu"
        :conversations="chat.conversations.value"
        :active-id="chat.active.value?.id ?? ''"
        :domain="domain"
        :busy="chat.busy.value"
        @new="chat.newConversation()"
        @select="chat.switchConversation($event)"
      />
      <button type="button" class="scd-close icon-btn-instrument" title="收起 AI 副驾（会话与草稿保留）" aria-label="收起 AI 副驾" @click="onClose">
        <Icon name="x-mark" :size="14" />
      </button>
    </header>
    <div v-if="contextLabel" class="scd-context">
      <span class="scd-context-label">当前上下文</span>
      <span class="scd-context-chip" :title="contextLabel">
        <Icon :name="contextIcon || 'map-pin'" :size="12" />{{ contextLabel }}
      </span>
      <button
        type="button"
        class="scd-context-fill"
        :disabled="!contextPrompt"
        title="把这个上下文填进输入框（不会自动发送）"
        @click="onContextFill"
      >
        <Icon name="plus" :size="11" />带入对话
      </button>
    </div>
    <div class="scd-body">
      <SettingChatWorkspace
        surface="dock"
        :domain="domain"
        :conversations="chat.conversations.value"
        :active="chat.active.value"
        :proposal="chat.proposal.value"
        :selected-ids="chat.selectedIds.value"
        :busy="chat.busy.value"
        :phase="chat.phase.value"
        :error="chat.error.value"
        :failed-text="failedText"
        :conflict="chat.conflictKind.value === 'stale'"
        :conflict-message="chat.conflictMessage.value"
        :applied-result="chat.lastApplied.value"
        :live-message="liveMessage"
        :fill-text="fillText"
        @new="chat.newConversation()"
        @select="chat.switchConversation($event)"
        @send="onSend"
        @retry="onRetry"
        @fill="onFill"
        @toggle="chat.toggleOp"
        @toggle-all="chat.toggleAll"
        @apply="onApply"
        @reject="chat.rejectAll()"
        @revalidate="chat.revalidate()"
        @reload="chat.init()"
      />
    </div>
  </section>

  <!-- ==================== page：全页主工作台（无遮罩/无焦点陷阱） ==================== -->
  <section v-else class="scp" :aria-label="title">
    <header class="scp-header">
      <div class="scp-headings">
        <h1 class="scp-title">{{ title }}</h1>
        <p class="scp-subtitle">{{ subtitle }}</p>
      </div>
      <button type="button" class="scp-close btn-ghost" @click="onClose">
        返回{{ pageCloseLabel }}
      </button>
    </header>
    <div class="scp-body">
      <SettingChatWorkspace
        surface="page"
        :domain="domain"
        :conversations="chat.conversations.value"
        :active="chat.active.value"
        :proposal="chat.proposal.value"
        :selected-ids="chat.selectedIds.value"
        :busy="chat.busy.value"
        :phase="chat.phase.value"
        :error="chat.error.value"
        :failed-text="failedText"
        :conflict="chat.conflictKind.value === 'stale'"
        :conflict-message="chat.conflictMessage.value"
        :applied-result="chat.lastApplied.value"
        :live-message="liveMessage"
        :fill-text="fillText"
        @new="chat.newConversation()"
        @select="chat.switchConversation($event)"
        @send="onSend"
        @retry="onRetry"
        @fill="onFill"
        @toggle="chat.toggleOp"
        @toggle-all="chat.toggleAll"
        @apply="onApply"
        @reject="chat.rejectAll()"
        @revalidate="chat.revalidate()"
        @reload="chat.init()"
      />
    </div>
  </section>
</template>

<style scoped>
/* dock 壳：高度完全交给宿主，画布与 AI 共用同一工作现场。
 * 2026-11-23 对稿：头部一行（灵珠 + 标题 + 会话菜单 + 收起），上下文改「标签 + 芯片 + 带入」。 */
.scd { display: flex; flex-direction: column; height: 100%; min-height: 0; background: var(--surface-card); color: var(--text-primary); }
.scd-header { display: flex; align-items: center; gap: 10px; flex: none; padding: 14px 14px 12px 18px; border-bottom: 1px solid var(--line-faint); background: var(--surface-card); }
.scd-orb {
  flex: none;
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 11px;
  color: var(--accent-600, var(--accent-500));
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--accent-500) 16%, transparent);
}
.scd-headings { flex: 1; min-width: 0; }
.scd-title { display: flex; align-items: center; gap: 6px; margin: 0; overflow: hidden; color: var(--text-primary); font-size: var(--text-md); font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.scd-title svg { color: var(--accent-500); }
.scd-subtitle { margin: 2px 0 0; overflow: hidden; color: var(--text-muted); font-size: var(--text-xs); line-height: 1.45; text-overflow: ellipsis; white-space: nowrap; }
.scd-sessions { flex: none; }
.scd-close { flex: none; }
.scd-context { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; flex: none; padding: 10px 14px 2px 18px; font-size: var(--text-xs); }
.scd-context-label { color: var(--text-muted); }
.scd-context-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  max-width: 62%;
  padding: 4px 8px;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--accent-500) 12%, transparent);
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--accent-500) 6%, transparent);
  color: var(--accent-600, var(--accent-500));
  text-overflow: ellipsis;
  white-space: nowrap;
}
.scd-context-chip svg { flex: none; }
.scd-context-fill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: none;
  margin-left: auto;
  padding: 3px 8px;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  font-size: var(--text-xs);
  cursor: pointer;
  transition: border-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), background-color var(--dur-1) var(--ease-out);
}
.scd-context-fill:hover:not(:disabled) { border-color: var(--accent-500); background: var(--state-hover); color: var(--accent-600, var(--accent-500)); }
.scd-context-fill:disabled { opacity: 0.45; cursor: default; }
.scd-context-fill:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.scd-body { flex: 1; min-height: 0; padding: 8px 14px 14px; overflow: hidden; background: var(--surface-card); }
/* page 壳：普通文档流、height:100%，无遮罩/无焦点陷阱；v-show=false 时
 * display:none 整树隐藏，无高度/滚动残留。 */
.scp {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  /* Studio 环境光工作面：由三栏内容面承载层级 */
  background: var(--surface-desk);
  color: var(--text-primary);
}
.scp-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-6) var(--space-2);
  background: transparent;
}
.scp-headings {
  min-width: 0;
}
.scp-title {
  margin: 0;
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  line-height: var(--lh-tight);
  font-weight: 600;
  color: var(--text-primary);
}
.scp-subtitle {
  margin: 3px 0 0;
  font-size: var(--text-xs);
  line-height: 1.5;
  color: var(--text-muted);
}
.scp-close {
  flex-shrink: 0;
}
.scp-body {
  flex: 1;
  min-height: 0;
  display: flex;
  width: 100%;
  max-width: 110rem;
  margin: 0 auto;
  padding: var(--space-4) var(--space-6) var(--space-5);
  /* 窄屏单列时整列在 body 内滚动（外层 .scp height:100% 不滚），内容不被裁死 */
  overflow-y: auto;
}
.scp-body > :deep(*) {
  flex: 1;
  min-width: 0;
}

/* ===== 2026-11-24 世界页清透全息副驾（仅 dock）===== */
.scd { background: transparent; color: var(--holo-text, var(--text-primary)); }
.scd-header {
  position: relative;
  gap: 11px;
  padding: 17px 15px 14px 17px;
  border-bottom: 1px solid var(--holo-line, var(--line-faint));
  background: linear-gradient(180deg, var(--holo-panel-strong, var(--surface-card)), color-mix(in srgb, var(--holo-panel, var(--surface-card)) 74%, transparent));
}
.scd-header::after {
  content: '';
  position: absolute;
  right: 18px;
  bottom: -1px;
  left: 18px;
  height: 1px;
  pointer-events: none;
  background: linear-gradient(90deg, transparent, var(--holo-accent-bright, var(--accent-400)), transparent);
  opacity: .6;
}
.scd-orb {
  width: 38px;
  height: 38px;
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 12px;
  background:
    radial-gradient(circle at 32% 26%, rgba(255, 255, 255, .74), transparent 34%),
    linear-gradient(145deg, color-mix(in srgb, var(--holo-accent-bright, var(--accent-400)) 24%, transparent), color-mix(in srgb, var(--holo-accent, var(--accent-500)) 9%, transparent));
  color: var(--holo-accent-strong, var(--accent-600));
  box-shadow: var(--holo-glow, var(--shadow-sm));
}
.scd-title { color: var(--holo-text, var(--text-primary)); font-size: var(--text-lg); font-weight: 650; }
.scd-subtitle { color: var(--holo-muted, var(--text-muted)); font-size: var(--text-xs); }
.scd-close {
  width: 30px;
  height: 30px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 9px;
  background: var(--holo-panel-soft, var(--surface-well));
  color: var(--holo-muted, var(--text-muted));
}
.scd-close:hover { border-color: var(--holo-line-strong, var(--accent-400)); color: var(--holo-accent-strong, var(--accent-600)); }
.scd :deep(.smenu-trigger) {
  height: 30px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 9px;
  background: var(--holo-panel-soft, var(--surface-well));
  color: var(--holo-text-secondary, var(--text-secondary));
}
.scd :deep(.smenu-trigger:hover),
.scd :deep(.smenu.is-open .smenu-trigger) { border-color: var(--holo-line-strong, var(--accent-400)); background: var(--holo-panel-strong, var(--surface-card)); color: var(--holo-accent-strong, var(--accent-600)); }
.scd :deep(.smenu-pop) {
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 12px;
  background: var(--holo-panel-strong, var(--surface-float));
  box-shadow: var(--holo-shadow, var(--shadow-lg));
  backdrop-filter: blur(20px) saturate(140%);
  -webkit-backdrop-filter: blur(20px) saturate(140%);
}
.scd :deep(.smenu-head),
.scd :deep(.smenu-note) { border-color: var(--holo-line, var(--line-faint)); }
.scd :deep(.smenu-new) { border-color: var(--holo-line, var(--line-faint)); border-radius: 7px; background: var(--holo-panel-soft, var(--surface-card)); }
.scd :deep(.smenu-item) { border-radius: 8px; }
.scd :deep(.smenu-item:hover:not(:disabled)) { background: var(--holo-panel-soft, var(--state-hover)); }
.scd :deep(.smenu-item.is-active) { border-color: var(--holo-line-strong, var(--accent-400)); background: color-mix(in srgb, var(--holo-accent, var(--accent-500)) 11%, transparent); }
.scd-context {
  gap: 7px;
  margin: 12px 14px 0;
  padding: 8px 9px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 11px;
  background: var(--holo-panel-soft, var(--surface-well));
  font-size: var(--text-xs);
}
.scd-context-label { color: var(--holo-muted, var(--text-muted)); }
.scd-context-chip {
  max-width: 58%;
  padding: 4px 7px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 7px;
  background: var(--holo-panel-strong, var(--surface-card));
  color: var(--holo-accent-strong, var(--accent-600));
}
.scd-context-fill {
  padding: 4px 7px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 7px;
  color: var(--holo-text-secondary, var(--text-secondary));
}
.scd-context-fill:hover:not(:disabled) { border-color: var(--holo-line-strong, var(--accent-500)); background: var(--holo-panel-strong, var(--state-hover)); color: var(--holo-accent-strong, var(--accent-600)); }
.scd-body { padding: 12px 14px 14px; background: transparent; }
</style>
