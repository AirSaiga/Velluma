/**
 * 选区工具条 / 情境浮卡纯逻辑（M6A，docs/next-phase/13-macos-final-hardening.md §1）。
 *
 * 浮层互斥契约（单一权威在此，供测试对拍）：
 * - 短实体选区（1-12 字）自动层最多一个：编辑器只自动弹选区工具条；
 *   情境浮卡必须由工具条上明确的「情境」动作按当前选区坐标打开。
 * - 长选区（>12 字）不出浮卡（原规则不破坏）；mention 点击（带实体 id）
 *   仍是自动浮卡入口，与选区工具条不冲突（点击提及不产生选区）。
 * - Alt+F10：选区工具条在屏时把焦点移入工具条（不打开第二浮层），
 *   再按回正文；IME 组合态不触发；不占用正文 Tab。
 */
import type { EntityFocusPayload } from '../types/entityFocus'

/** 选区关键词可触发情境浮卡的最大长度（W2：1-12 字按名/别名解析） */
export const CONTEXT_SELECTION_MAX_CHARS = 12

/**
 * 选区文本是否可发起「情境」动作；可用时返回规范化关键词（首尾空白剥除），
 * 不可用（空/超长）返回 null。编辑器工具条与浮卡闸同口径。
 */
export function contextSelectionKeyword(text: string): string | null {
  const kw = (text || '').trim()
  if (!kw || kw.length > CONTEXT_SELECTION_MAX_CHARS) return null
  return kw
}

/** ContextCardState 的归一结果：keep=维持现状（cursor 载荷不动在屏卡） */
export type ContextCardResolution =
  | { keep: true }
  | { state: EntityFocusPayload | null }

/**
 * 实体焦点载荷 → 情境浮卡状态（WorkspaceView.handleEntityFocus 的纯函数化）。
 * cursor 只用于高亮类消费方，不触发也不关闭浮卡；selection 超长/空关键词
 * 关卡；mention 带实体 id 直取。
 */
export function resolveContextCardState(payload: EntityFocusPayload): ContextCardResolution {
  if (payload.source === 'cursor') return { keep: true }
  const kw = payload.keyword || ''
  if (payload.source === 'selection' && (!kw || kw.length > CONTEXT_SELECTION_MAX_CHARS)) {
    return { state: null }
  }
  if (!kw && !payload.entityId) return { state: null }
  return { state: payload }
}

/** Alt+F10 工具条焦点快捷键判据（IME 组合态不触发） */
export function isToolbarFocusShortcut(event: {
  altKey: boolean
  ctrlKey: boolean
  metaKey: boolean
  shiftKey: boolean
  key: string
  isComposing?: boolean
}): boolean {
  if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return false
  if (event.key !== 'F10') return false
  if (event.isComposing) return false
  return true
}
