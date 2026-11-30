/**
 * v-autogrow：textarea 随内容自动长高，替代固定 rows + 内部滚动条。
 * rows 属性仍作下限；超 CSS max-height 上限后才恢复滚动。
 * blur 存盘后外部值回流（updated 钩子）也会重新量高；容器宽度变化（窗口缩放/抽屉展开）按新宽度重排。
 *
 * 副作用：直接写 el.style.height / overflowY（量高期间临时置 auto）。
 * 警示：别再给同一控件配 `resize: vertical`——手动拖拽与自动量高会互相覆盖。
 * 存放位置：world 详情抽屉、画布空作品首屏与新建页共用，故置于 shared/utils（跨 feature 复用件）。
 */
import { nextTick, type Directive } from 'vue'

export function fit(el: HTMLTextAreaElement) {
  el.style.height = 'auto'
  // border-box 下 scrollHeight 不含边框，补上防末行被裁
  const borders = el.offsetHeight - el.clientHeight
  const h = el.scrollHeight + borders
  const max = parseFloat(getComputedStyle(el).maxHeight)
  const clamped = Number.isFinite(max) && h > max
  el.style.height = `${h}px`
  el.style.overflowY = clamped ? 'auto' : 'hidden'
}

const observers = new WeakMap<HTMLTextAreaElement, ResizeObserver>()

export const vAutogrow: Directive<HTMLTextAreaElement> = {
  mounted(el) {
    fit(el)
    // 自定义指令的 mounted 可能先于 v-model 写入初始 value（画布异步回填念头）。
    // 首量只能拿到 rows 高度；等整个挂载补丁完成后再量一次，不能靠重启或二次输入纠正。
    nextTick(() => fit(el))
    if (typeof ResizeObserver === 'undefined') return
    // 只对「宽度变了」重排：量高本身会改高度，不设这道闸会自激
    let lastWidth = el.clientWidth
    const ro = new ResizeObserver(() => {
      if (el.clientWidth === lastWidth) return
      lastWidth = el.clientWidth
      fit(el)
    })
    ro.observe(el)
    observers.set(el, ro)
  },
  updated: fit,
  unmounted(el) {
    observers.get(el)?.disconnect()
    observers.delete(el)
  },
}
