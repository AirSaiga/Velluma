import { describe, expect, it } from 'vitest'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

/**
 * M6A 旧主题清理对拍（docs/next-phase/13-macos-final-hardening.md §1）：
 * 外观 v2（useAppearance）只剩明暗两维，applyAppearance 主动移除 data-theme
 * 属性——旧五主题覆写块与零消费的预览色值文件不得回流。
 */
const SRC = join(__dirname, '..')

describe('M6A 旧主题清理', () => {
  it('style.css 不含任何 [data-theme=…] 覆写选择器（:root/.dark 为唯一真相源）', () => {
    const css = readFileSync(join(SRC, 'style.css'), 'utf-8')
    const selectors = css.match(/\[data-theme[^=\]]*=[^\]]*\]/g) || []
    expect(selectors).toEqual([])
  })

  it('零消费的 appearancePreviewPresets.ts 已删除', () => {
    expect(existsSync(join(SRC, 'components', 'appearancePreviewPresets.ts'))).toBe(false)
  })

  it('旧自定义背景变量与伪元素双 UI 已退役', () => {
    const css = readFileSync(join(SRC, 'style.css'), 'utf-8')
    expect(css).not.toContain('--user-bg-')
    expect(css).not.toMatch(/body::(?:before|after)/)
  })
})

/** 生产源码中的颜色字面量：黄绿—青绿区段一律视为绿色，允许低饱和灰绿也被检出。 */
function isGreen(r: number, g: number, b: number): boolean {
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const delta = max - min
  if (max === 0 || delta / max < 0.025) return false
  let hue = 0
  if (max === r) hue = 60 * (((g - b) / delta) % 6)
  else if (max === g) hue = 60 * ((b - r) / delta + 2)
  else hue = 60 * ((r - g) / delta + 4)
  if (hue < 0) hue += 360
  return hue >= 70 && hue < 185
}

function productionSourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) return entry.name === '__tests__' ? [] : productionSourceFiles(path)
    return /\.(?:vue|ts|css)$/.test(entry.name) ? [path] : []
  })
}

describe('Studio 靛蓝配色', () => {
  it('生产源码与 Electron 加载页不含绿色系颜色字面量', () => {
    const files = [...productionSourceFiles(SRC), join(SRC, '..', 'electron', 'main.cjs')]
    const offenders: string[] = []
    for (const file of files) {
      const source = readFileSync(file, 'utf-8')
      const colors: Array<[string, number, number, number]> = []
      for (const match of source.matchAll(/#([\da-f]{6})(?:[\da-f]{2})?\b/gi)) {
        const hex = match[1]
        colors.push([
          match[0],
          parseInt(hex.slice(0, 2), 16),
          parseInt(hex.slice(2, 4), 16),
          parseInt(hex.slice(4, 6), 16),
        ])
      }
      for (const match of source.matchAll(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/gi)) {
        colors.push([match[0], Number(match[1]), Number(match[2]), Number(match[3])])
      }
      for (const [literal, r, g, b] of colors) {
        if (isGreen(r, g, b)) offenders.push(`${file}: ${literal}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('全局材质 token 保留圆角层级、环境光与控件渐变', () => {
    const css = readFileSync(join(SRC, 'style.css'), 'utf-8')
    expect(css).toMatch(/--radius-sm:\s*0\.5rem/)
    expect(css).toMatch(/--radius-md:\s*0\.75rem/)
    expect(css).toMatch(/--radius-lg:\s*1rem/)
    expect(css).toMatch(/--radius-xl:\s*1\.25rem/)
    expect(css).toMatch(/--surface-desk:\s*radial-gradient/)
    expect(css).toMatch(/--control-surface:\s*linear-gradient/)
    expect(css).toMatch(/--shadow-lg:\s*0 28px 80px/)
  })
})
