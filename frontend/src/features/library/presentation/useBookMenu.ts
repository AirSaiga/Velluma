/**
 * SPDX-License-Identifier: PolyForm-Shield-1.0.0
 * Copyright (C) 2026 Velluma Contributors
 *
 * 作品管理菜单（⋯）交互骨架：工作台大区与索引行共用。
 *
 * - 外点关闭 / Esc 关闭并归还焦点 / 方向键在菜单项间循环移动。
 * - 纯 UI 交互，不接触 store / API / router——动作由调用方分派。
 */
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

export type BookMenuAction = 'edit' | 'delete' | 'backup' | 'import' | 'canvas'

export function useBookMenu() {
  const menuOpen = ref(false)
  const menuRef = ref<HTMLElement | null>(null)
  const triggerRef = ref<HTMLButtonElement | null>(null)

  async function toggleMenu() {
    menuOpen.value = !menuOpen.value
    if (menuOpen.value) {
      await nextTick()
      menuRef.value?.querySelector<HTMLButtonElement>('.book-menu__popover button')?.focus()
    }
  }

  function closeMenu(restoreFocus = false) {
    menuOpen.value = false
    if (restoreFocus) triggerRef.value?.focus()
  }

  function onOutsidePress(event: MouseEvent) {
    if (!menuOpen.value) return
    const el = menuRef.value
    if (el && event.target instanceof Node && el.contains(event.target)) return
    closeMenu()
  }

  function onDocumentKeydown(event: KeyboardEvent) {
    if (menuOpen.value && event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      closeMenu(true)
    }
  }

  function onMenuKeydown(event: KeyboardEvent) {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
    const items = Array.from(
      menuRef.value?.querySelectorAll<HTMLButtonElement>('.book-menu__popover button:not(:disabled)') || [],
    )
    if (items.length === 0) return
    event.preventDefault()
    const index = items.indexOf(document.activeElement as HTMLButtonElement)
    let next = index
    if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = items.length - 1
    else if (event.key === 'ArrowDown') next = (index + 1 + items.length) % items.length
    else next = (index - 1 + items.length) % items.length
    items[next]?.focus()
  }

  onMounted(() => {
    document.addEventListener('mousedown', onOutsidePress)
    document.addEventListener('keydown', onDocumentKeydown)
  })

  onBeforeUnmount(() => {
    document.removeEventListener('mousedown', onOutsidePress)
    document.removeEventListener('keydown', onDocumentKeydown)
  })

  return {
    menuOpen,
    menuRef,
    triggerRef,
    toggleMenu,
    closeMenu,
    onMenuKeydown,
  }
}
