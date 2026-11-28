/**
 * 故事画布 engine：当前场工作区「方向」表单的纯函数（无 IO；测试对拍面）。
 *
 * 契约（22 文档 P0-1 / P1-5 / P1-6）：
 * - 所有可保存字段统一参与修改检测：标题、事件、变化、目标、为什么此时发生、入场状态、
 *   出场人物、保留点、暂不写出、篇幅——任一变化都能保存，不靠改标题激活；
 * - 篇幅 0 / 空 = 自动（约 900 字，允许 ±20%），上屏不能显示 0；
 * - 多行字段（出场人物 / 保留点 / 暂不写出）与节点数组双向转换，比较按「解析后」的值，
 *   不会因为多一个空行就算修改。
 */
import type { StoryNode } from '../../../services/api/domain/storyGraph.api'

export const DEFAULT_TARGET_CHARS = 900

export interface DetailForm {
  title: string
  summary: string
  change: string
  goal: string
  reason: string
  entry_state: string
  participants: string
  preserve: string
  withhold: string
  /** 0 = 自动（后端按默认篇幅） */
  target_chars: number
  location: string
  visible_action: string
  focus: string
  emotion: string
}

export function emptyDetailForm(): DetailForm {
  return {
    title: '', summary: '', change: '', goal: '', reason: '', entry_state: '',
    participants: '', preserve: '', withhold: '', target_chars: 0,
    location: '', visible_action: '', focus: '', emotion: '',
  }
}

export function linesToList(text: string): string[] {
  return text.split('\n').map((s) => s.trim()).filter(Boolean)
}

export function listToLines(items: string[] | null | undefined): string {
  return (items ?? []).join('\n')
}

export function participantsToText(items: StoryNode['participants'] | null | undefined): string {
  return (items ?? []).map((p) => (p.action ? `${p.name}：${p.action}` : p.name)).join('\n')
}

/** 「姓名：动作」解析（与后端 clean_participants 同口径：最多一个冒号分隔） */
export function textToParticipants(text: string): Array<{ name: string; action?: string }> {
  return linesToList(text).map((line) => {
    const m = line.match(/^([^：:]+)[：:]\s*(.+)$/)
    return m ? { name: m[1].trim(), action: m[2].trim() } : { name: line }
  })
}

export function nodeToForm(n: StoryNode): DetailForm {
  return {
    ...emptyDetailForm(),
    title: n.title || '',
    summary: n.summary || '',
    change: n.change || '',
    goal: n.goal || '',
    reason: n.reason || '',
    entry_state: n.entry_state || '',
    participants: participantsToText(n.participants),
    preserve: listToLines(n.preserve),
    withhold: listToLines(n.withhold),
    target_chars: n.target_chars ?? 0,
    location: n.visual?.location ?? '',
    visible_action: n.visual?.visible_action ?? '',
    focus: n.visual?.focus ?? '',
    emotion: n.visual?.emotion ?? '',
  }
}

export interface DetailDirtyInput {
  plot: boolean
  visual: boolean
  /** 具体哪些字段变了（作者语言键名，供测试与提示） */
  changed: string[]
}

const PLOT_KEYS: Array<keyof DetailForm> = [
  'title', 'summary', 'change', 'goal', 'reason', 'entry_state', 'participants', 'preserve', 'withhold', 'target_chars',
]
const VISUAL_KEYS: Array<keyof DetailForm> = ['location', 'visible_action', 'focus', 'emotion']

/** 多行字段按「解析后」比较（多一个空行、行尾空格不算修改） */
function sameValue(key: keyof DetailForm, a: DetailForm, b: DetailForm): boolean {
  if (key === 'participants') return JSON.stringify(textToParticipants(a.participants)) === JSON.stringify(textToParticipants(b.participants))
  if (key === 'preserve' || key === 'withhold') return JSON.stringify(linesToList(a[key])) === JSON.stringify(linesToList(b[key]))
  return a[key] === b[key]
}

export function detailDirty(form: DetailForm, n: StoryNode): DetailDirtyInput {
  const base = nodeToForm(n)
  const changed: string[] = []
  for (const key of PLOT_KEYS) if (!sameValue(key, form, base)) changed.push(key)
  const visual = VISUAL_KEYS.some((key) => form[key] !== base[key])
  return { plot: changed.length > 0, visual, changed }
}

/** 方向表单 → update_node 字段（篇幅自动时不传，服务端沿用默认） */
export function formToFields(form: DetailForm): Record<string, unknown> {
  return {
    title: form.title.trim(),
    summary: form.summary.trim(),
    change: form.change.trim(),
    goal: form.goal.trim(),
    reason: form.reason.trim(),
    entry_state: form.entry_state.trim(),
    participants: textToParticipants(form.participants),
    preserve: linesToList(form.preserve),
    withhold: linesToList(form.withhold),
    // 自动时显式传 null：服务端清成「自动」（不传则沿用上次的指定值，作者回不到自动）
    target_chars: form.target_chars > 0 ? form.target_chars : null,
  }
}

export function formToVisual(form: DetailForm): { visual: Record<string, string | undefined> } {
  return {
    visual: {
      location: form.location.trim() || undefined,
      visible_action: form.visible_action.trim() || undefined,
      focus: form.focus.trim() || undefined,
      emotion: form.emotion.trim() || undefined,
    },
  }
}

/** 篇幅上屏：自动时说真实默认，不用 0 冒充空白 */
export function targetLabel(targetChars: number | null | undefined): string {
  return targetChars && targetChars > 0 ? `约 ${targetChars} 字（允许 ±20%）` : `自动：约 ${DEFAULT_TARGET_CHARS} 字（允许 ±20%，按场与篇幅调整）`
}
