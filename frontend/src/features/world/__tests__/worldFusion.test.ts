import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const SRC = join(__dirname, '..', '..')
const worldView = readFileSync(join(SRC, 'world', 'containers', 'WorldView.vue'), 'utf-8')
const chatContainer = readFileSync(join(SRC, 'setting-chat', 'containers', 'SettingChatContainer.vue'), 'utf-8')
const chatWorkspace = readFileSync(join(SRC, 'setting-chat', 'presentation', 'SettingChatWorkspace.vue'), 'utf-8')
const recentConversations = readFileSync(join(SRC, 'setting-chat', 'presentation', 'RecentConversations.vue'), 'utf-8')
const authorComposer = readFileSync(join(SRC, 'setting-chat', 'presentation', 'AuthorComposer.vue'), 'utf-8')

describe('世界页 AI 与活舆图融合契约', () => {
  it('地图与时间轴不再随 AI 副驾隐藏，副驾只负责自身收起', () => {
    expect(worldView).toContain('<div class="world-body" :class="{ \'has-ai-dock\': settingChatOpen }">')
    expect(worldView).toContain('class="world-ai-dock"')
    expect(worldView).toContain('mode="dock"')
    expect(worldView).not.toContain('v-show="!settingChatOpen"')
    expect(worldView).toContain('settingChatOpen = !settingChatOpen')
  })

  it('当前世界对象可一键填入对话，但不会自动发送', () => {
    expect(worldView).toContain(':context-label="worldChatContext.label"')
    expect(worldView).toContain(':context-prompt="worldChatContext.prompt"')
    expect(chatContainer).toContain('function onContextFill()')
    expect(chatContainer).toContain('if (props.contextPrompt) onFill(props.contextPrompt)')
    expect(chatContainer).not.toContain('onContextFill(); chat.send')
  })

  it('dock 复用同一 Workspace 和状态机，窄栏布局独立而不复制交互', () => {
    expect(chatContainer).toContain('v-else-if="surface === \'dock\'"')
    expect(chatContainer).toContain('surface="dock"')
    expect(chatContainer).toContain(':conversations="chat.conversations.value"')
    expect(chatWorkspace).toContain('.scw-dock .scw-bench')
    expect(chatWorkspace).toContain('.scw-dock .scw-stage')
    expect(chatWorkspace).toContain('.scw-dock .scw-side')
  })

  it('dock 对稿 v2「AI 抽屉」（2026-11-23）：会话菜单上移头部、上下文成芯片、输入区紧凑', () => {
    // 会话切换仍是同一个 RecentConversations：dock 走 menu 壳，Workspace 里不再渲染索引带
    expect(recentConversations).toContain('variant?: \'band\' | \'menu\'')
    expect(recentConversations).toContain('v-if="variant === \'menu\'')

    expect(recentConversations).toContain("emit('select', id)")
    expect(recentConversations).toContain("emit('new')")
    expect(chatContainer).toContain('variant="menu"')
    expect(chatContainer).toContain('class="scd-sessions"')
    expect(chatContainer).toContain('@new="chat.newConversation()"')
    expect(chatContainer).toContain('@select="chat.switchConversation($event)"')
    expect(chatWorkspace).toContain(`v-if="surface !== 'dock'"`)
    // 上下文：标签 + 芯片（按对象类型选图标）+ 一键带入（只填不发）
    expect(chatContainer).toContain('class="scd-context-chip"')
    expect(chatContainer).toContain(`:name="contextIcon || 'map-pin'"`)
    expect(chatContainer).toContain('class="scd-context-fill"')
    expect(chatContainer).toContain(':disabled="!contextPrompt"')
    expect(worldView).toContain("prompt: `请结合 ${timeLabel} 附近的世界状态：`, icon: 'clock'")
    // 输入区：dock 走紧凑壳，按键提示由脚注承载（placeholder 去括注）；发送判定同一段代码
    expect(chatWorkspace).toContain(`:variant="surface === 'dock' ? 'dock' : 'full'"`)
    expect(chatWorkspace).toContain('dockComposerPlaceholder(props.domain)')
    expect(authorComposer).toContain(`if (e.key === 'Enter' && !e.shiftKey && !e.isComposing)`)
    expect(authorComposer).toContain(`emit('send', text)`)
    expect(authorComposer).not.toContain('@click="emit(')
  })

  it('清透全息只重绘世界 dock：静态光环空态、玻璃提案与输入舱，page/modal 不共享这些覆盖', () => {
    expect(chatContainer).toContain('世界页清透全息副驾（仅 dock）')
    expect(chatContainer).toMatch(/\.scd-header \{[\s\S]{0,260}background: linear-gradient/)
    expect(chatWorkspace).toContain('清透全息副驾内容面（仅 .scw-dock，page/modal 零变化）')
    expect(chatWorkspace).toContain(".scw-dock :deep(.sc-empty)::before")
    expect(chatWorkspace).toContain(".scw-dock :deep(.op-card.is-selected)")
    expect(chatWorkspace).not.toContain('.scw-page :deep(.sc-empty)::before')
    expect(authorComposer).toContain('清透全息输入舱（仅 dock）')
    expect(authorComposer).toMatch(/\.composer--dock:focus-within \{[\s\S]{0,120}border-color: var\(--holo-accent-bright/)
  })
})
