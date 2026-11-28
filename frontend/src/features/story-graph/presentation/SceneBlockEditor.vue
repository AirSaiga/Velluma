<script setup lang="ts">
/**
 * 单场景正文编辑器（故事画布·正文层）。
 *
 * 与稿纸的关系（设计 03 §9.2）：复用 TipTap 底层编辑能力，但不注册全局
 * chapterEditorHandle、不挂幽灵/卡舱/心跳/选段旧辅助——画布不伪造打字唤醒旧链路；
 * 排版/标点归一/粘贴净化沿用同一扩展。编辑的是「这一场的内文」（不带场景容器，
 * 容器由服务端写入归属）。IME 组合态不误触发外部快捷键。
 */
import { ref, watch, onBeforeUnmount } from 'vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import Placeholder from '@tiptap/extension-placeholder'
import ChineseTypography from '../../../extensions/chineseTypography'
import { stripForeignInlineStyles } from '../../../extensions/foreignStyles'
import { stripSceneMarkersForPasteHtml } from '../../../extensions/SceneBlock'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    editable?: boolean
    autofocus?: boolean
    ariaLabel?: string
  }>(),
  { placeholder: '写下这一场……', editable: true, autofocus: false, ariaLabel: '这一场的正文' },
)
const emit = defineEmits<{ (e: 'update:modelValue', html: string): void }>()

function normalize(value: string): string {
  if (!value) return '<p></p>'
  if (/<\s*(p|h[1-6]|ul|ol|blockquote|div|hr)\b/i.test(value)) return value
  return value
    .split(/\n\n+/)
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => `<p>${p.replace(/\n/g, '<br>')}</p>`)
    .join('')
}

const editor = useEditor({
  content: normalize(props.modelValue),
  editable: props.editable,
  extensions: [
    StarterKit.configure({ history: { depth: 100, newGroupDelay: 500 } }),
    Placeholder.configure({ placeholder: props.placeholder }),
    ChineseTypography,
  ],
  editorProps: {
    attributes: {
      class: 'scene-editor prose-sm',
      role: 'textbox',
      'aria-multiline': 'true',
      'aria-label': props.ariaLabel,
    },
    transformPastedHTML: (html) => stripForeignInlineStyles(stripSceneMarkersForPasteHtml(html)),
  },
  onUpdate: ({ editor: ed }) => {
    emit('update:modelValue', ed.getHTML())
  },
})

// 外部新稿（重新读取/采纳后同步）：编辑器未聚焦时才替换，聚焦时留到 blur 再换
watch(
  () => props.modelValue,
  (next) => {
    const ed = editor.value
    if (!ed) return
    const normalized = normalize(next || '')
    if (ed.getHTML() === normalized) return
    if (!ed.isFocused) {
      const { from, to } = ed.state.selection
      ed.commands.setContent(normalized, false)
      ed.commands.setTextSelection(Math.min(from, ed.state.doc.content.size))
      void to
    } else {
      pendingExternal.value = normalized
    }
  },
)
const pendingExternal = ref<string | null>(null)
function onBlur() {
  const ed = editor.value
  if (ed && pendingExternal.value) {
    ed.commands.setContent(pendingExternal.value, false)
    pendingExternal.value = null
  }
}
watch(editor, (ed) => {
  if (ed) ed.on('blur', onBlur)
})

watch(
  () => props.editable,
  (v) => editor.value?.setEditable(v),
)

onBeforeUnmount(() => editor.value?.destroy())

defineExpose({
  focus: (end = true) => {
    const ed = editor.value
    if (!ed) return
    ed.commands.focus(end ? 'end' : undefined)
  },
  isEmpty: () => {
    const ed = editor.value
    return !ed || ed.state.doc.textContent.trim().length === 0
  },
  /** 只读批注快照：取编辑器实时稿，避免防抖回执前的旧 props。 */
  getHTML: () => editor.value?.getHTML() ?? '',
  /** 返回编辑时保留当前选区，不强制跳到末尾、不重写文档。 */
  focusCurrent: () => editor.value?.commands.focus(),
})
</script>

<template>
  <div class="scene-editor-wrap" :class="{ 'scene-editor-wrap--readonly': !editable }">
    <EditorContent :editor="editor" />
  </div>
</template>

<style scoped>
.scene-editor-wrap {
  min-height: 160px;
  color: var(--text-primary);
  font-family: var(--editor-font-family, inherit);
  font-size: var(--text-md);
  line-height: 1.9;
}
.scene-editor-wrap--readonly {
  pointer-events: none;
}
.scene-editor-wrap :deep(.ProseMirror) {
  min-height: 160px;
  outline: none;
  padding: var(--space-2) var(--space-1);
}
.scene-editor-wrap :deep(.ProseMirror p) {
  margin: 0 0 0.9em;
}
.scene-editor-wrap :deep(.ProseMirror p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  float: left;
  color: var(--text-faint);
  pointer-events: none;
  height: 0;
}
.scene-editor-wrap :deep(.ProseMirror:focus-visible) {
  outline: 2px solid var(--accent-400);
  outline-offset: 2px;
  border-radius: var(--radius-sm);
}
.scene-editor-wrap :deep(.ProseMirror ul),
.scene-editor-wrap :deep(.ProseMirror ol) {
  padding-left: 1.4em;
  margin: 0 0 0.9em;
}
.scene-editor-wrap :deep(.ProseMirror blockquote) {
  border-left: 3px solid var(--line-strong);
  padding-left: var(--space-3);
  color: var(--text-secondary);
  margin: 0 0 0.9em;
}
</style>
