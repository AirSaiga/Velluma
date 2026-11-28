/**
 * 设定工作区模式纯函数（AI 共创默认第一入口）。
 *
 * 供世界/大纲/文风三页共用：默认入口模式、辅助视图标签（回到各域页面的
 * 按钮文案）、空会话分域起步提示 chips、随域变化的 composer placeholder、
 * 模式切换纯函数。全部无副作用，不触 UI、不调 API——chips 点击只填输入
 * 框（由容器 emit fill），绝不代替作者发送、不触发任何 LLM 调用。
 */

import type { SettingChatDomain, SettingChatProposal } from '../../../services/api/domain/settingChat.api'

// ============================================================
// 工作区模式：AI 共创（chat）= 默认第一入口；manual = 各域手编页面
// ============================================================

export type SettingsWorkspaceMode = 'chat' | 'manual'

/** 三页共用默认值：打开设定页先进 AI 共创（用户拍板，勿改回 manual） */
export const DEFAULT_SETTINGS_WORKSPACE_MODE: SettingsWorkspaceMode = 'chat'

export function isSettingsWorkspaceMode(value: unknown): value is SettingsWorkspaceMode {
  return value === 'chat' || value === 'manual'
}

/**
 * 解析初始模式：外部传入（如各页持久化的偏好）合法即用，否则回落默认
 * 'chat'。三页打开设定页时经此函数决定第一入口。
 */
export function resolveInitialWorkspaceMode(stored: unknown): SettingsWorkspaceMode {
  return isSettingsWorkspaceMode(stored) ? stored : DEFAULT_SETTINGS_WORKSPACE_MODE
}

/** 模式切换（纯函数）：chat ↔ manual 往返切换 */
export function switchWorkspaceMode(current: SettingsWorkspaceMode): SettingsWorkspaceMode {
  return current === 'chat' ? 'manual' : 'chat'
}

// ============================================================
// 渲染面（modal | page）兼容纯逻辑
// ============================================================

/** SettingChatContainer 的渲染面：modal=弹窗，page=全页工作台，dock=宿主内常驻副驾 */
export type ChatSurface = 'modal' | 'page' | 'dock'

export function isChatSurface(value: unknown): value is ChatSurface {
  return value === 'modal' || value === 'page' || value === 'dock'
}

/** 渲染面归一：非法值回落 'modal'（向后兼容默认） */
export function resolveChatSurface(value: unknown): ChatSurface {
  return isChatSurface(value) ? value : 'modal'
}

/** 工作区布局类名（SettingChatWorkspace 根元素挂载，CSS 据此分栏） */
export function workspaceLayoutClass(surface: ChatSurface): string {
  if (surface === 'page') return 'scw-page'
  if (surface === 'dock') return 'scw-dock'
  return 'scw-modal'
}

// ============================================================
// 宿主实时预览输出：深 watch 的内容签名（仅去重，不改提案/选择集）
// ============================================================

/**
 * 同一内容即使因响应式替换产生新引用也保持同签名；任意嵌套预览变化或
 * 勾选变化都会得到新签名。提案来自 JSON API，可直接稳定序列化。
 */
export function previewOutputSignature(
  proposal: SettingChatProposal | null,
  selectedIds: string[],
): string {
  return JSON.stringify({ proposal, selectedIds })
}

// ============================================================
// 域标题 / 辅助视图标签（回到各域页面的按钮文案）
// ============================================================

export const DOMAIN_TITLES: Record<SettingChatDomain, string> = {
  world: '世界设定',
  outline: '章节大纲',
  style: '文风',
}

/** page 模式页面级标题：「AI 共创 · 域标题」 */
export function pageTitle(domain: SettingChatDomain): string {
  return `AI 共创 · ${DOMAIN_TITLES[domain]}`
}

/** 辅助视图标签：page 右上「回到 …」按钮文案（如世界页=活舆图） */
export const AUXILIARY_VIEW_LABELS: Record<SettingChatDomain, string> = {
  world: '活舆图',
  outline: '大纲板',
  style: '文风档案',
}

export function auxiliaryViewLabel(domain: SettingChatDomain): string {
  return AUXILIARY_VIEW_LABELS[domain] ?? DOMAIN_TITLES[domain]
}

// ============================================================
// 空会话起步提示 chips（每域 3 条，作者语言，点击只填输入不发送）
// ============================================================

export const STARTER_HINTS: Record<SettingChatDomain, string[]> = {
  world: [
    '给主角配一个出身的边陲小镇，要有集市和一条往南的商路',
    '两位长老之间埋一段旧怨，现在还没到揭开的时候',
    '北境的冬天为什么一年比一年来得早？帮我把这条暗线理顺',
  ],
  outline: [
    '第一章先让主角在日常里露出脾气，再出事',
    '第三章的冲突改成主角主动找上门，别等人来惹他',
    '第五章前后埋一个读者会记住的期待，后面再收',
  ],
  style: [
    '对话多一点，旁白少一点，句子写短',
    '四字成语不要连着堆，偶尔用一次就好',
    '写打斗时节奏要快，段落要短，一句一段',
  ],
}

export function starterHints(domain: SettingChatDomain): string[] {
  return STARTER_HINTS[domain] ?? []
}

// ============================================================
// 空会话标题与起步卡小标（2026-11-23 世界页整页方案，用户拍板）
// 旧名「商定处」对作者不直观：改成一句问话；起步提示在副驾里做成卡片——小标 + 示例句，整卡可点
// ============================================================

const EMPTY_QUESTIONS: Record<SettingChatDomain, string> = {
  world: '想在世界里改点什么？',
  outline: '想给大纲改点什么？',
  style: '想给文风改点什么？',
}

/** 空会话标题：一句问话，一看就知道这里能做什么 */
export function emptyQuestion(domain: SettingChatDomain): string {
  return EMPTY_QUESTIONS[domain] ?? '想改点什么？'
}

/** 起步卡小标（与 STARTER_HINTS 同序同长） */
export const STARTER_LABELS: Record<SettingChatDomain, string[]> = {
  world: ['添一个地方', '补一段旧事', '问一个为什么'],
  outline: ['定一章的走向', '换一种动机', '埋一个期待'],
  style: ['调语气', '立一条规矩', '定节奏'],
}

export function starterLabels(domain: SettingChatDomain): string[] {
  return STARTER_LABELS[domain] ?? []
}

// ============================================================
// composer placeholder（随域更具体）
// ============================================================

const COMPOSER_PLACEHOLDERS: Record<SettingChatDomain, string> = {
  world: '说说想在世界里添什么、改什么——人物、地点、旧事都行…（Enter 发送，Shift+Enter 换行）',
  outline: '说说某一章要怎么走，或整体的起承转合…（Enter 发送，Shift+Enter 换行）',
  style: '描述你想让文字变成什么味道，也可以直接贴一段你写的原文…（Enter 发送，Shift+Enter 换行）',
}

export function composerPlaceholder(domain: SettingChatDomain): string {
  return COMPOSER_PLACEHOLDERS[domain]
}

// ============================================================
// dock 头部会话菜单（2026-11-23 世界页重塑）：触发钮短标题 / 列表显示名 / 输入区提示
// 纯函数，无副作用；序号口径与列表顺序一致（首条=会话 1）。
// ============================================================

interface SessionLike {
  id: string
  title?: string | null
}

/** 归一化层（settingChatEngine）给无标题会话填的占位标题——在菜单里视同无标题 */
const UNTITLED_TITLE = '未命名会话'

function realTitle(c: SessionLike): string {
  const title = (c.title || '').trim()
  return title === UNTITLED_TITLE ? '' : title
}

/** 未命名会话的显示名：有标题给标题，否则「会话 N」（N = 在列表中的序号，从 1 起） */
export function conversationDisplayName(c: SessionLike, index: number): string {
  return realTitle(c) || `会话 ${index + 1}`
}

/**
 * 会话菜单触发钮文案：当前会话有标题给标题（超过 8 字截断）；
 * 未命名（含占位标题「未命名会话」）给「会话 N」；尚无当前会话（加载中 / 全删）给「会话」。
 */
export function sessionMenuLabel(conversations: SessionLike[], activeId: string): string {
  const index = conversations.findIndex((c) => c.id === activeId)
  if (index < 0) return '会话'
  const title = realTitle(conversations[index])
  if (!title) return `会话 ${index + 1}`
  return title.length > 8 ? title.slice(0, 7) + '…' : title
}

/** dock 输入区 placeholder：去掉「（Enter 发送…）」括注——按键提示改由输入区脚注承载 */
export function dockComposerPlaceholder(domain: SettingChatDomain): string {
  return composerPlaceholder(domain).replace(/（Enter 发送[^）]*）/, '')
}
