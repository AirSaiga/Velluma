<script setup lang="ts">
/**
 * 设定工坊共享工作区（modal/page 双模式共用，禁止两套交互逻辑）。
 *
 * Studio 工作壳布局：顶部「会话索引带」（横向可展开，见 RecentConversations）
 * + 主体两栏工作台——「对话主舞台」占明显主宽（约 2/3）、「提案侧栏」固定
 * 侧宽（索引/确认台）。窄屏降为单栏：舞台在上、提案在下。
 * 纯 props/emits：交互全部上抛（容器经 useSettingChat 编排）。
 * 空会话起步 chips 点击只 emit fill 填输入框，不发送、不调 LLM。
 */
import { computed } from 'vue'
import type {
  AppliedOperation,
  SettingChatDomain,
  SettingChatProposal,
  SettingConversation,
} from '../../../services/api/domain/settingChat.api'
import {
  composerPlaceholder,
  dockComposerPlaceholder,
  emptyQuestion,
  starterHints,
  starterLabels,
  workspaceLayoutClass,
  type ChatSurface,
} from '../engine/workspaceMode'
import Icon from '../../../components/Icon.vue'
import AuthorComposer from './AuthorComposer.vue'
import ConversationTimeline from './ConversationTimeline.vue'
import ProposalPanel from './ProposalPanel.vue'
import RecentConversations from './RecentConversations.vue'

const props = defineProps<{
  surface: ChatSurface
  domain: SettingChatDomain
  conversations: SettingConversation[]
  active: SettingConversation | null
  proposal: SettingChatProposal | null
  selectedIds: string[]
  busy: boolean
  phase: 'idle' | 'loading' | 'sending' | 'applying' | 'revalidating'
  error: string
  /** 发送失败时的消息文本（供时间线「重试」；空串=无失败） */
  failedText: string
  /** 409 冲突（stale）横幅数据 */
  conflict: boolean
  conflictMessage: string
  /** 最近一次采纳结果 */
  appliedResult: { applied: AppliedOperation[]; revision: string } | null
  /** aria-live 播报文本（容器组装） */
  liveMessage: string
  /** 快捷填充文本（chips/追问点击回灌 composer） */
  fillText: string
}>()

const emit = defineEmits<{
  new: []
  select: [id: string]
  send: [text: string]
  retry: [text: string]
  fill: [text: string]
  toggle: [opId: string]
  toggleAll: []
  apply: []
  reject: []
  revalidate: []
  reload: []
}>()

const layoutClass = computed(() => workspaceLayoutClass(props.surface))
/** dock 的按键提示由输入区脚注承载，placeholder 去掉括注；page/modal 文案逐字节不变 */
const placeholder = computed(() =>
  props.surface === 'dock' ? dockComposerPlaceholder(props.domain) : composerPlaceholder(props.domain),
)
/** 空会话（含恢复的全新 draft）才给起步 chips；有消息或正在收尾时不出 */
const showStarters = computed(
  () => (props.active?.messages.length ?? 0) === 0 && !props.busy && !props.error,
)
const starters = computed(() => starterHints(props.domain))
/** 空会话标题（一句问话）与起步卡小标 / 图标——副驾里做成卡片：小标 + 示例句，整卡可点 */
const emptyTitle = computed(() => emptyQuestion(props.domain))
const starterTitles = computed(() => starterLabels(props.domain))
const STARTER_ICONS: Record<SettingChatDomain, string[]> = {
  world: ['map-pin', 'clock', 'sparkles'],
  outline: ['sparkles', 'clock', 'link'],
  style: ['sparkles', 'clock', 'link'],
}
</script>

<template>
  <div :class="['scw', layoutClass]" aria-label="AI 共创工作区">
    <!-- 顶部：会话索引带（横向，可展开/收拢；新会话/切换全在这里）。
         dock 不渲染索引带：会话菜单已上移到宿主头部（同一 RecentConversations 的 menu 壳） -->
    <RecentConversations
      v-if="surface !== 'dock'"
      class="scw-band"
      :conversations="conversations"
      :active-id="active?.id ?? ''"
      :domain="domain"
      :busy="busy"
      @new="emit('new')"
      @select="emit('select', $event)"
    />
    <!-- 主体：两栏工作台——对话主舞台（主宽）+ 提案侧栏（固定侧宽） -->
    <div class="scw-bench">
      <section class="scw-stage" aria-label="对话">
        <div v-if="error" class="scw-error" role="alert">
          <span>{{ error }}</span>
          <button
            v-if="!active"
            type="button"
            class="scw-error-reload"
            :disabled="busy"
            @click="emit('reload')"
          >
            重新加载
          </button>
        </div>
        <div v-if="!active && !busy && !error" class="scw-error" role="status">
          <span>会话尚未就绪。</span>
          <button type="button" class="scw-error-reload" @click="emit('reload')">重新加载</button>
        </div>
        <ConversationTimeline
          :messages="active?.messages ?? []"
          :sending="phase === 'sending'"
          :failed-text="failedText"
          :empty-title="emptyTitle"
          @fill="emit('fill', $event)"
          @retry="emit('retry', $event)"
        />
        <!-- 空会话起步提示：点击只填输入框，不发送、不调 LLM（2026-11-23 拍板：副驾里做成卡片，小标 + 示例句） -->
        <div v-if="showStarters && starters.length" class="scw-starters" aria-label="从这里开始">
          <span v-if="surface !== 'dock'" class="scw-starters-title">从这里开始：</span>
          <div class="scw-starters-list" :class="{ 'is-cards': surface === 'dock' }">
            <button
              v-for="(hint, i) in starters"
              :key="i"
              type="button"
              class="scw-starter-chip"
              :class="{ 'scw-starter-card': surface === 'dock' }"
              :title="surface === 'dock' ? '点一下填进下面的输入框，改两个字再发' : undefined"
              @click="emit('fill', hint)"
            >
              <template v-if="surface === 'dock'">
                <span class="ssc-ic"><Icon :name="STARTER_ICONS[domain][i] ?? 'sparkles'" :size="14" /></span>
                <span class="ssc-tx">
                  <b>{{ starterTitles[i] || '从这里开始' }}</b>
                  <span>{{ hint }}</span>
                </span>
                <Icon name="chevron-right" :size="12" class="ssc-go" />
              </template>
              <template v-else>{{ hint }}</template>
            </button>
          </div>
        </div>
        <AuthorComposer
          :variant="surface === 'dock' ? 'dock' : 'full'"
          :disabled="busy || !active"
          :placeholder="placeholder"
          :fill-text="fillText"
          @send="emit('send', $event)"
        />
      </section>
      <aside v-if="surface !== 'dock' || proposal" class="scw-side" aria-label="提案预览">
        <div class="scw-side-head">
          <span class="scw-side-title">提案</span>
          <span v-if="proposal" class="scw-side-count tnum">{{ selectedIds.length }}/{{ proposal.items.length }}</span>
        </div>
        <ProposalPanel
          :proposal="proposal"
          :conversation-status="active?.status ?? 'draft'"
          :selected-ids="selectedIds"
          :busy="busy"
          :applying="phase === 'applying'"
          :revalidating="phase === 'revalidating'"
          :conflict="conflict"
          :conflict-message="conflictMessage"
          :applied-result="appliedResult"
          @toggle="emit('toggle', $event)"
          @toggle-all="emit('toggleAll')"
          @apply="emit('apply')"
          @reject="emit('reject')"
          @revalidate="emit('revalidate')"
        />
      </aside>
    </div>
    <!-- 状态/结果统一播报（含操作数与选中数变化，ProposalPanel 内另有计数播报） -->
    <div class="scw-live" aria-live="polite">{{ liveMessage }}</div>
  </div>
</template>

<style scoped>
/* ============================================================
 * Studio 工作壳：近实色阅读面 + 弱边框 + 圆角柔影。
 * 结构 = 顶部会话索引带（横向可展开）+ 两栏工作台
 * （对话主舞台 ~2fr / 提案侧栏固定 min 20rem）；窄屏单栏
 * 提案在下。颜色与材质全部走全局 token。
 * ============================================================ */
.scw {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  height: 100%;
  min-height: 0;
}
.scw-band {
  flex-shrink: 0;
}
.scw-bench {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(19rem, 24rem);
  gap: var(--space-3);
  flex: 1;
  min-height: 0;
}
/* 对话主舞台：近实色阅读面 + 柔和接触影 */
.scw-stage {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  min-width: 0;
  min-height: 0;
  padding: var(--space-4);
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}
/* 提案侧栏：退半档的台面底，保持独立审核区层级 */
.scw-side {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: var(--space-4);
  background: var(--surface-panel);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}
.scw-side-head {
  flex-shrink: 0;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-bottom: var(--space-2);
  margin-bottom: var(--space-2);
  border-bottom: 1px solid var(--line-faint);
}
.scw-side-title {
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-eyebrow);
  color: var(--text-secondary);
}
.scw-side-count {
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

/* ---- modal：补回原 .sc-shell 尺寸（默认 modal 向后兼容不缩水） ---- */
.scw-modal {
  height: auto;
  min-height: 60vh;
  max-height: calc(86vh - 120px);
}
/* modal 较窄时侧栏同样落底 */
@container (max-width: 900px) {
  .scw-modal .scw-bench {
    grid-template-columns: minmax(0, 1fr);
    overflow-y: visible;
  }
  .scw-modal {
    height: auto;
    min-height: 100%;
  }
}

/* page 较窄：单栏，提案在对话下方（整列可滚，内容不被裁死） */
@media (max-width: 1020px) {
  .scw-page .scw-bench {
    grid-template-columns: minmax(0, 1fr);
    overflow-y: visible;
  }
  .scw-page {
    height: auto;
    min-height: 100%;
  }
}

/* ---- dock：对话为主，只有真实提案出现时才展开审核卡，不再常驻空提案桌 ---- */
.scw-dock { gap: 10px; overflow: hidden; }
.scw-dock .scw-bench { display: flex; flex-direction: column; gap: 10px; overflow-y: auto; }
.scw-dock .scw-stage { flex: 1 1 auto; min-height: 250px; padding: 0; border: 0; background: transparent; box-shadow: none; }
.scw-dock .scw-side { flex: 0 1 auto; min-height: 0; max-height: 52%; padding: var(--space-3); overflow-y: auto; background: var(--surface-card); box-shadow: var(--shadow-md); }
.scw-dock .scw-side-head { padding-bottom: var(--space-1); margin-bottom: var(--space-1); }
.scw-dock :deep(.sc-empty),
.scw-dock :deep(.pp-empty) { padding: var(--space-4) var(--space-2); }
/* 起步提示不做盒子：一行小标 + 轻胶囊，落在空会话与输入区之间 */
.scw-dock .scw-starters { flex: none; gap: 8px; padding: 0 2px; border: 0; background: transparent; }
.scw-dock .scw-starter-chip {
  padding: 5px 10px;
  border-color: var(--line-faint); /* 2026-11-23 视觉复核：去掉边框后与坞底同色，读起来像三行死文字——恢复「可点」的样子 */
  background: color-mix(in srgb, var(--accent-500) 4%, var(--surface-card));
  line-height: var(--lh-compact);
  text-align: left;
}
.scw-dock .scw-starter-chip:hover { border-color: var(--line-strong); background: var(--state-hover); }
.scw-dock :deep(.pp-actions) { position: sticky; bottom: 0; padding-bottom: 3px; background: var(--surface-card); }
.scw-dock :deep(.pp-meta) { flex-wrap: wrap; }

/* ---- 错误条 / 重载 ---- */
.scw-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  background: var(--danger-bg);
  color: var(--danger);
  border-left: 2px solid var(--danger);
  border-radius: var(--radius-xs);
  padding: 6px 10px;
  font-size: var(--text-xs);
}
.scw-error-reload {
  flex-shrink: 0;
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  background: var(--surface-float);
  color: var(--text-primary);
  font-size: var(--text-xs);
  padding: 2px 10px;
  cursor: pointer;
}
.scw-error-reload:hover:not(:disabled) {
  background: var(--state-hover);
}
.scw-error-reload:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.scw-error-reload:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* ---- 起步提示（只填输入不发送）：轻量凹槽与胶囊建议 ---- */
.scw-starters {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  background: var(--surface-well);
}
.scw-starters-title {
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-eyebrow);
  color: var(--text-muted);
}
.scw-starters-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.scw-starter-chip {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  background: var(--surface-card);
  color: var(--text-secondary);
  font-size: var(--text-xs);
  padding: 3px 10px;
  cursor: pointer;
  text-align: left;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}
.scw-starter-chip:hover {
  background: var(--state-hover);
  color: var(--text-primary);
  border-color: var(--line-strong);
}
.scw-starter-chip:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}

/* ---- aria-live 播报（视觉隐藏） ---- */
.scw-live {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}

/* ---- 起步卡（副驾，2026-11-23 整页方案落地，用户拍板）：小标 + 示例句，整卡可点，悬停上浮 1px；
   点击只把示例句填进输入框（emit fill），不发送、不调 LLM。page/modal 仍是轻胶囊。 ---- */
.scw-dock .scw-starters-list.is-cards { flex-direction: column; gap: 8px; }
.scw-dock .scw-starter-chip.scw-starter-card {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) 12px;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--line-faint);
  border-radius: 12px;
  background: var(--surface-card);
  box-shadow: 0 1px 2px rgba(42, 62, 72, .04);
  transition: transform var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out), border-color var(--dur-1) var(--ease-out);
}
.scw-dock .scw-starter-card:hover {
  transform: translateY(-1px);
  border-color: color-mix(in srgb, var(--accent-500) 45%, transparent);
  background: var(--surface-card);
  box-shadow: 0 4px 14px rgba(42, 62, 72, .1);
}
.scw-dock .scw-starter-card:focus-visible { outline: none; box-shadow: var(--ring-soft); }
.ssc-ic {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--accent-500) 10%, transparent);
  color: var(--accent-600);
}
.ssc-tx { display: flex; min-width: 0; flex-direction: column; gap: 1px; }
.ssc-tx b { color: var(--text-primary); font-size: var(--text-sm); font-weight: 600; line-height: var(--lh-compact); }
.ssc-tx > span {
  overflow: hidden;
  color: var(--text-muted);
  font-size: var(--text-xs);
  line-height: var(--lh-compact);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ssc-go { color: var(--text-muted); }

/* ===== 2026-11-24 清透全息副驾内容面（仅 .scw-dock，page/modal 零变化）===== */
.scw-dock { gap: 12px; }
.scw-dock .scw-bench { gap: 12px; }
.scw-dock .scw-stage { gap: 12px; }
.scw-dock :deep(.sc-timeline) { padding: 4px 2px; }
.scw-dock :deep(.sc-empty) { max-width: 32em; padding: var(--space-5) var(--space-3); }
.scw-dock :deep(.sc-empty)::before {
  content: '';
  display: block;
  width: 74px;
  height: 74px;
  margin: 0 auto 18px;
  border: 1px solid var(--holo-line-strong, var(--accent-400));
  border-radius: 22px;
  background:
    radial-gradient(circle at center, var(--holo-accent-bright, var(--accent-400)) 0 3px, transparent 4px),
    radial-gradient(circle at center, transparent 0 15px, color-mix(in srgb, var(--holo-accent, var(--accent-500)) 34%, transparent) 16px 17px, transparent 18px),
    conic-gradient(from 45deg, transparent 0 12%, color-mix(in srgb, var(--holo-accent-bright, var(--accent-400)) 62%, transparent) 13% 15%, transparent 16% 37%, color-mix(in srgb, var(--holo-accent, var(--accent-500)) 48%, transparent) 38% 40%, transparent 41% 100%),
    linear-gradient(145deg, var(--holo-panel-strong, var(--surface-card)), var(--holo-panel-soft, var(--surface-well)));
  box-shadow: var(--holo-glow, var(--shadow-md)), inset 0 0 24px color-mix(in srgb, var(--holo-accent, var(--accent-500)) 8%, transparent);
  transform: rotate(45deg);
}
.scw-dock :deep(.sc-empty-kicker) {
  margin-bottom: 10px;
  color: var(--holo-text, var(--text-primary));
  font-family: inherit;
  font-size: 20px;
  font-weight: 650;
  letter-spacing: 0;
}
.scw-dock :deep(.sc-empty-kicker)::after {
  width: 44px;
  height: 1px;
  margin-top: 13px;
  border: 0;
  background: linear-gradient(90deg, transparent, var(--holo-accent-bright, var(--accent-400)), transparent);
}
.scw-dock :deep(.sc-empty-body) { color: var(--holo-muted, var(--text-muted)); font-size: var(--text-sm); line-height: 1.8; }
.scw-dock :deep(.sc-msg-body) {
  max-width: 84%;
  padding: 9px 12px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 12px;
  background: var(--holo-panel-strong, var(--surface-card));
  box-shadow: 0 5px 16px rgba(25, 96, 130, .08);
}
.scw-dock :deep(.is-author .sc-msg-body) {
  border-color: var(--holo-line-strong, var(--accent-400));
  background: linear-gradient(145deg, color-mix(in srgb, var(--holo-accent-bright, var(--accent-400)) 17%, var(--holo-panel-strong, var(--surface-card))), color-mix(in srgb, var(--holo-accent, var(--accent-500)) 10%, var(--holo-panel-strong, var(--surface-card))));
}
.scw-dock :deep(.is-system .sc-msg-body) { border-style: dashed; background: transparent; box-shadow: none; }
.scw-dock :deep(.sc-msg-role) { color: var(--holo-muted, var(--text-muted)); font-size: var(--text-xs); }
.scw-dock :deep(.sc-question-chip) { border-color: var(--holo-line, var(--line-faint)); border-radius: 8px; background: var(--holo-panel-soft, var(--surface-float)); color: var(--holo-accent-strong, var(--accent-600)); }

.scw-dock .scw-starters-list.is-cards { gap: 9px; }
.scw-dock .scw-starter-chip.scw-starter-card {
  grid-template-columns: 32px minmax(0, 1fr) 12px;
  gap: 11px;
  padding: 11px 12px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 12px;
  background: linear-gradient(145deg, var(--holo-panel-strong, var(--surface-card)), var(--holo-panel-soft, var(--surface-card)));
  box-shadow: inset 0 1px 0 var(--holo-topline, transparent), 0 5px 16px rgba(25, 96, 130, .07);
}
.scw-dock .scw-starter-card:hover {
  border-color: var(--holo-line-strong, var(--accent-400));
  background: var(--holo-panel-strong, var(--surface-card));
  box-shadow: var(--holo-glow, var(--shadow-md));
  transform: translateY(-1px);
}
.scw-dock .ssc-ic {
  width: 32px;
  height: 32px;
  border: 1px solid var(--holo-line, var(--line-faint));
  border-radius: 9px;
  background: color-mix(in srgb, var(--holo-accent, var(--accent-500)) 11%, transparent);
  color: var(--holo-accent-strong, var(--accent-600));
}
.scw-dock .ssc-tx { gap: 3px; }
.scw-dock .ssc-tx b { color: var(--holo-text, var(--text-primary)); font-size: var(--text-base); }
.scw-dock .ssc-tx > span {
  display: -webkit-box;
  overflow: hidden;
  color: var(--holo-muted, var(--text-muted));
  font-size: var(--text-xs);
  line-height: 1.55;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.scw-dock .ssc-go { color: var(--holo-accent-strong, var(--accent-600)); }

.scw-dock .scw-side {
  padding: 12px;
  border: 1px solid var(--holo-line-strong, var(--line-faint));
  border-radius: 14px;
  background: var(--holo-panel-strong, var(--surface-card));
  box-shadow: var(--holo-shadow-soft, var(--shadow-md));
}
.scw-dock .scw-side-head { border-bottom-color: var(--holo-line, var(--line-faint)); }
.scw-dock .scw-side-title { color: var(--holo-accent-strong, var(--accent-600)); }
.scw-dock :deep(.pp-head .pp-reply-text) { border-color: var(--holo-line, var(--line-faint)); background: var(--holo-panel-soft, var(--surface-card)); box-shadow: none; }
.scw-dock :deep(.pp-toolbar),
.scw-dock :deep(.pp-actions) { border-color: var(--holo-line, var(--line-faint)); }
.scw-dock :deep(.pp-actions) { background: var(--holo-panel-strong, var(--surface-card)); }
.scw-dock :deep(.op-card) { border-color: var(--holo-line, var(--line-faint)); border-radius: 10px; background: var(--holo-panel-soft, var(--surface-card)); }
.scw-dock :deep(.op-card.is-selected) { border-color: var(--holo-line-strong, var(--accent-400)); box-shadow: inset 2px 0 0 var(--holo-accent-bright, var(--accent-400)); }
.scw-dock :deep(.pp-btn),
.scw-dock :deep(.pp-revalidate) { border-color: var(--holo-line, var(--line-faint)); border-radius: 8px; }
.scw-dock :deep(.pp-btn.is-primary) { border-color: var(--holo-accent, var(--accent-500)); background: linear-gradient(135deg, var(--holo-accent-bright, var(--accent-400)), var(--holo-accent, var(--accent-500))); color: var(--accent-contrast, #fff); }
</style>
