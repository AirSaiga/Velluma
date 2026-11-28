/**
 * workspaceMode 纯函数测试：默认 chat 第一入口、模式切换往返、三域辅助
 * 视图标签/起步 chips、随域 composer placeholder、modal/page 渲染面归一
 * （非法值回落 modal 向后兼容）。
 */
import { describe, expect, it } from 'vitest'
import type { SettingChatDomain } from '../../../services/api/domain/settingChat.api'
import { emptyQuestion, starterLabels } from '../engine/workspaceMode'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  AUXILIARY_VIEW_LABELS,
  DEFAULT_SETTINGS_WORKSPACE_MODE,
  DOMAIN_TITLES,
  STARTER_HINTS,
  auxiliaryViewLabel,
  composerPlaceholder,
  conversationDisplayName,
  dockComposerPlaceholder,
  isSettingsWorkspaceMode,
  pageTitle,
  resolveChatSurface,
  resolveInitialWorkspaceMode,
  sessionMenuLabel,
  starterHints,
  switchWorkspaceMode,
  workspaceLayoutClass,
} from '../engine/workspaceMode'

const DOMAINS: SettingChatDomain[] = ['world', 'outline', 'style']

describe('workspaceMode 默认与解析', () => {
  it('默认工作区模式是 chat（AI 共创第一入口）', () => {
    expect(DEFAULT_SETTINGS_WORKSPACE_MODE).toBe('chat')
  })

  it('resolveInitialWorkspaceMode：合法值透传，非法/缺省回落 chat', () => {
    expect(resolveInitialWorkspaceMode(undefined)).toBe('chat')
    expect(resolveInitialWorkspaceMode('manual')).toBe('manual')
    expect(resolveInitialWorkspaceMode('chat')).toBe('chat')
    expect(resolveInitialWorkspaceMode('banana')).toBe('chat')
    expect(resolveInitialWorkspaceMode(null)).toBe('chat')
  })

  it('isSettingsWorkspaceMode 只认 chat/manual', () => {
    expect(isSettingsWorkspaceMode('chat')).toBe(true)
    expect(isSettingsWorkspaceMode('manual')).toBe(true)
    expect(isSettingsWorkspaceMode('page')).toBe(false)
  })
})

describe('workspaceMode 模式切换', () => {
  it('chat ↔ manual 往返切换', () => {
    expect(switchWorkspaceMode('chat')).toBe('manual')
    expect(switchWorkspaceMode('manual')).toBe('chat')
    expect(switchWorkspaceMode(switchWorkspaceMode('chat'))).toBe('chat')
  })
})

describe('workspaceMode 渲染面（modal/page 兼容）', () => {
  it('resolveChatSurface：非法值回落 modal（向后兼容默认）', () => {
    expect(resolveChatSurface(undefined)).toBe('modal')
    expect(resolveChatSurface('page')).toBe('page')
    expect(resolveChatSurface('dock')).toBe('dock')
    expect(resolveChatSurface('modal')).toBe('modal')
    expect(resolveChatSurface('fly')).toBe('modal')
  })

  it('workspaceLayoutClass：page/modal/dock 各挂对应布局类', () => {
    expect(workspaceLayoutClass('page')).toBe('scw-page')
    expect(workspaceLayoutClass('modal')).toBe('scw-modal')
    expect(workspaceLayoutClass('dock')).toBe('scw-dock')
  })
})

describe('workspaceMode 三域标签', () => {
  it('辅助视图标签：world=活舆图 / outline=大纲板 / style=文风档案', () => {
    expect(AUXILIARY_VIEW_LABELS).toEqual({
      world: '活舆图',
      outline: '大纲板',
      style: '文风档案',
    })
    for (const d of DOMAINS) expect(auxiliaryViewLabel(d)).toBe(AUXILIARY_VIEW_LABELS[d])
  })

  it('页面标题：「AI 共创 · 域标题」', () => {
    expect(pageTitle('world')).toBe('AI 共创 · 世界设定')
    expect(pageTitle('outline')).toBe('AI 共创 · 章节大纲')
    expect(pageTitle('style')).toBe('AI 共创 · 文风')
    expect(DOMAIN_TITLES.world).toBe('世界设定')
  })
})

describe('workspaceMode 起步提示 chips', () => {
  it('三域各 3 条、非空、互不串域', () => {
    for (const d of DOMAINS) {
      const hints = starterHints(d)
      expect(hints).toHaveLength(3)
      for (const h of hints) {
        expect(h.trim().length).toBeGreaterThan(6)
        // 作者语言：不含工程黑话
        expect(h).not.toMatch(/ref_key|JSON|schema|target|prompt|LLM|API/i)
      }
    }
    expect(starterHints('world')).toEqual(STARTER_HINTS.world)
    expect(starterHints('world')[0]).not.toBe(starterHints('style')[0])
  })
})

describe('workspaceMode 空会话标题与起步卡小标（2026-11-23 世界页整页方案，用户拍板）', () => {
  it('空会话标题是一句问话（取代旧名「商定处」），三域各自点名对象', () => {
    expect(emptyQuestion('world')).toBe('想在世界里改点什么？')
    for (const d of DOMAINS) {
      expect(emptyQuestion(d)).toMatch(/^想.+？$/)
      expect(emptyQuestion(d)).not.toContain('商定处')
    }
  })

  it('起步卡小标与示例句同序同长，短且是作者语言', () => {
    for (const d of DOMAINS) {
      const labels = starterLabels(d)
      expect(labels).toHaveLength(starterHints(d).length)
      for (const l of labels) {
        expect(l.length).toBeLessThanOrEqual(7)
        expect(l).not.toMatch(/ref_key|JSON|schema|target|prompt|LLM|API|chip/i)
      }
    }
  })

  it('接线：时间线标题由工作区传入，源码里不再有「商定处」；副驾里起步提示是卡片且点击只 emit fill', () => {
    const P = join(__dirname, '..', 'presentation')
    const timeline = readFileSync(join(P, 'ConversationTimeline.vue'), 'utf-8')
    const workspace = readFileSync(join(P, 'SettingChatWorkspace.vue'), 'utf-8')
    expect(timeline).toContain('<p class="sc-empty-kicker">{{ emptyTitle }}</p>')
    expect(timeline).not.toMatch(/>\s*商定处\s*</) // 模板里不再上屏（注释里提到旧名不算）
    expect(workspace).toContain(':empty-title="emptyTitle"')
    expect(workspace).toContain(`const emptyTitle = computed(() => emptyQuestion(props.domain))`)
    expect(workspace).toMatch(/class="scw-starter-chip"\s+:class="\{ 'scw-starter-card': surface === 'dock' \}"[\s\S]{0,260}@click="emit\('fill', hint\)"/)
  })
})

describe('workspaceMode composer placeholder', () => {
  it('随域更具体：三域各不同且都给出发送提示', () => {
    const seen = new Set<string>()
    for (const d of DOMAINS) {
      const p = composerPlaceholder(d)
      expect(p).toContain('Enter 发送')
      expect(p.length).toBeGreaterThan(10)
      seen.add(p)
    }
    expect(seen.size).toBe(DOMAINS.length)
  })
})

describe('workspaceMode dock 头部会话菜单（2026-11-23 世界页重塑）', () => {
  const list = [
    { id: 'a', title: '未命名会话' }, // 归一化层给无标题会话填的占位标题
    { id: 'b', title: '北境暗线' },
    { id: 'c', title: '  ' },
    { id: 'd', title: '这是一个非常非常长的会话标题' },
  ]

  it('触发钮文案：占位/空标题给「会话 N」（N=列表序号），有标题给标题（超 8 字截断）', () => {
    expect(sessionMenuLabel(list, 'a')).toBe('会话 1')
    expect(sessionMenuLabel(list, 'b')).toBe('北境暗线')
    expect(sessionMenuLabel(list, 'c')).toBe('会话 3')
    expect(sessionMenuLabel(list, 'd')).toBe('这是一个非常非…')
    expect(sessionMenuLabel(list, 'zzz')).toBe('会话')
    expect(sessionMenuLabel([], '')).toBe('会话')
  })

  it('列表显示名与触发钮同一序号口径：未命名一律「会话 N」，不改写真实标题', () => {
    expect(conversationDisplayName(list[0], 0)).toBe('会话 1')
    expect(conversationDisplayName(list[1], 1)).toBe('北境暗线')
    expect(conversationDisplayName({ id: 'x' }, 4)).toBe('会话 5')
  })

  it('dock 输入区 placeholder 只去掉按键括注，其余正文逐字保留', () => {
    for (const d of DOMAINS) {
      const dock = dockComposerPlaceholder(d)
      expect(dock).not.toContain('Enter')
      expect(composerPlaceholder(d).replace(/（Enter 发送[^）]*）/, '')).toBe(dock)
      expect(dock.length).toBeGreaterThan(10)
    }
  })
})
