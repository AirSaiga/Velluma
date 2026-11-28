/** 共享？号帮助的可访问性静态契约：悬浮 / 聚焦 / 点击 / Esc / 点外，非模态且边缘对齐。 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const source = readFileSync(resolve(__dirname, '../HelpHint.vue'), 'utf-8')

describe('HelpHint 帮助交互', () => {
  it('鼠标、键盘与触屏都能开合，Esc 关闭并回焦触发钮', () => {
    expect(source).toContain('@mouseenter="showOnHover"')
    expect(source).toContain('@mouseleave="close"')
    expect(source).toContain("root.value?.addEventListener('focusin', onRootFocusIn)")
    expect(source).toContain("root.value?.removeEventListener('focusin', onRootFocusIn)")
    expect(source).toContain('@focusout="onFocusOut"')
    expect(source).toContain('@click="toggle"')
    expect(source).toContain('@keydown.esc.stop.prevent="onEscape"')
    expect(source).toContain('trigger.value?.focus()')
    expect(source).toContain("document.addEventListener('pointerdown', onDocumentPointerDown)")
    expect(source).toContain("document.removeEventListener('pointerdown', onDocumentPointerDown)")
    expect(source).toContain('useEscStack')
    expect(source).toContain("pushEsc(() => { setOpen(false); trigger.value?.focus() }, 'help-hint')")
    expect(source).toContain('removeEsc(escId)')
  })

  it('有完整名称、展开关系、tooltip 与边缘对齐；不使用焦点陷阱', () => {
    expect(source).toContain(':aria-label="label"')
    expect(source).toContain(':aria-expanded="open"')
    expect(source).toContain(':aria-controls="id"')
    expect(source).toContain(':aria-describedby="open ? id : undefined"')
    expect(source).toContain('role="tooltip"')
    expect(source).toContain('.help-hint--end .help-hint__bubble')
    expect(source).toContain('max-width: min(320px, calc(100vw - 24px))')
    expect(source).not.toContain('trapFocus')
  })
})
