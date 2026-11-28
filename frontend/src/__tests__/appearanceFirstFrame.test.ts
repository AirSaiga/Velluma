import { describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { createHash } from 'node:crypto'
import vm from 'node:vm'

/**
 * 首帧脚本对拍（M1 验收补充）：
 * 用 node:vm 直接执行 frontend/index.html 里的第一个 <script>，
 * 在新旧/非法/异常存储夹具下断言 dark、motion-low、colorScheme
 * 与 useAppearance.ts 的 parseAppearance/migrateAppearance 结果一致；
 * 并断言 electron/main.cjs 的 CSP sha256 与实际脚本文本（LF 归一化）匹配。
 * 任一侧（index.html / useAppearance / CSP 哈希）漂移本文件即红。
 */

const INDEX_HTML = join(__dirname, '..', '..', 'index.html')
const MAIN_CJS = join(__dirname, '..', '..', 'electron', 'main.cjs')
const PRELOAD_CJS = join(__dirname, '..', '..', 'electron', 'preload.cjs')
const APP_TOPBAR = join(__dirname, '..', 'features', 'app', 'containers', 'AppTopbar.vue')

/** 抽取 index.html 的 meta CSP 指令串（不含引号），缺失即抛错。 */
function extractMetaCsp(): string {
  const html = readFileSync(INDEX_HTML, 'utf8')
  const m = /<meta[^>]+http-equiv="Content-Security-Policy"[^>]+content="([^"]*)"/.exec(html)
  if (!m) throw new Error('index.html 未找到 meta CSP')
  return m[1]
}

/** 抽取 main.cjs dev 头里的 CSP 指令串。 */
function extractMainCsp(): string {
  const main = readFileSync(MAIN_CJS, 'utf8')
  const m = /'Content-Security-Policy':\s*\["([^"]+)"\]/.exec(main)
  if (!m) throw new Error('main.cjs 未找到 CSP 响应头')
  return m[1]
}

interface FirstFrameResult {
  dark: boolean
  motionLow: boolean
  colorScheme: string
}

function extractFirstScript(): string {
  const html = readFileSync(INDEX_HTML, 'utf8')
  const m = /<script>([\s\S]*?)<\/script>/.exec(html)
  if (!m) throw new Error('index.html 未找到内联首帧脚本')
  // HTML 解析器把 CRLF 归一为 LF——CSP 与执行都以归一化后的字节为准
  return m[1].replace(/\r\n/g, '\n')
}

/** 在给定夹具下执行首帧脚本，返回其写到的 DOM 状态。 */
function runFirstScript(fixture: {
  store?: Record<string, string>
  storageThrows?: boolean
  systemDark?: boolean
}): FirstFrameResult {
  const script = extractFirstScript()
  const store: Record<string, string> = { ...fixture.store }
  const classes = new Set<string>()
  let colorScheme = ''
  const localStorage = fixture.storageThrows
    ? {
        getItem: () => {
          throw new Error('denied')
        },
      }
    : {
        getItem: (k: string) => (k in store ? store[k] : null),
      }
  const sandbox = {
    window: {
      matchMedia: () => ({ matches: fixture.systemDark === true }),
      localStorage,
    },
    localStorage,
    document: {
      documentElement: {
        classList: {
          toggle: (name: string, on?: boolean) => {
            const next = on === undefined ? !classes.has(name) : on
            if (next) classes.add(name)
            else classes.delete(name)
          },
          add: (name: string) => classes.add(name),
        },
        style: {
          set colorScheme(v: string) {
            colorScheme = v
          },
          get colorScheme() {
            return colorScheme
          },
        },
      },
    },
  }
  vm.runInNewContext(script, sandbox, { timeout: 2000 })
  return { dark: classes.has('dark'), motionLow: classes.has('motion-low'), colorScheme }
}

async function loadUseAppearance() {
  return await import('../composables/useAppearance')
}

function expectConsistent(
  result: FirstFrameResult,
  expected: { mode: 'light' | 'dark'; motionLow: boolean },
) {
  expect(result.dark).toBe(expected.mode === 'dark')
  expect(result.motionLow).toBe(expected.motionLow)
  expect(result.colorScheme).toBe(expected.mode)
}

describe('首帧脚本 × useAppearance 对拍', () => {
  it('v2 存在：首帧与 parseAppearance 一致（dark + motionLow）', async () => {
    const { parseAppearance } = await loadUseAppearance()
    const raw = JSON.stringify({ mode: 'dark', motionLow: true })
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v2': raw } }),
      parseAppearance(raw),
    )
  })

  it('v2 存在：light 无 motionLow', async () => {
    const { parseAppearance } = await loadUseAppearance()
    const raw = JSON.stringify({ mode: 'light', motionLow: false })
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v2': raw } }),
      parseAppearance(raw),
    )
  })

  it('v1 system：首帧与 migrateAppearance(matchMedia 当下解析) 一致——dark', async () => {
    const { migrateAppearance } = await loadUseAppearance()
    const raw = JSON.stringify({ mode: 'system', motionLow: true })
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v1': raw }, systemDark: true }),
      migrateAppearance(raw, null, true),
    )
  })

  it('v1 system：light', async () => {
    const { migrateAppearance } = await loadUseAppearance()
    const raw = JSON.stringify({ mode: 'system' })
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v1': raw }, systemDark: false }),
      migrateAppearance(raw, null, false),
    )
  })

  it('v1 显式 mode 覆盖 legacy；motionLow 继承', async () => {
    const { migrateAppearance } = await loadUseAppearance()
    const raw = JSON.stringify({ mode: 'dark', motionLow: true })
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v1': raw, velluma_theme: 'light' }, systemDark: false }),
      migrateAppearance(raw, 'light', false),
    )
  })

  it('仅 legacy velluma_theme=dark：一致', async () => {
    const { migrateAppearance } = await loadUseAppearance()
    expectConsistent(
      runFirstScript({ store: { velluma_theme: 'dark' } }),
      migrateAppearance(null, 'dark', false),
    )
  })

  it('v2 非法 JSON：一致回退默认 light', async () => {
    const { parseAppearance } = await loadUseAppearance()
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v2': '{oops', velluma_theme: 'dark' } }),
      parseAppearance('{oops'),
    )
  })

  it('v1 非法 JSON 且 legacy=dark：legacy 结果保留', async () => {
    const { migrateAppearance } = await loadUseAppearance()
    expectConsistent(
      runFirstScript({ store: { 'velluma:appearance:v1': '{corrupt', velluma_theme: 'dark' } }),
      migrateAppearance('{corrupt', 'dark', true),
    )
  })

  it('空存储：一致回退默认 light', async () => {
    const { DEFAULT_APPEARANCE } = await loadUseAppearance()
    expectConsistent(runFirstScript({}), { ...DEFAULT_APPEARANCE })
  })

  it('localStorage 抛错：首帧静默回退 light，不抛出', () => {
    expect(() => runFirstScript({ storageThrows: true })).not.toThrow()
    const result = runFirstScript({ storageThrows: true })
    expect(result.dark).toBe(false)
    expect(result.motionLow).toBe(false)
    expect(result.colorScheme).toBe('light')
  })
})

describe('Electron CSP 哈希对拍', () => {
  it('main.cjs 的 script-src sha256 与实际首帧脚本文本（LF 归一化）匹配', () => {
    const script = extractFirstScript()
    const hash = 'sha256-' + createHash('sha256').update(script, 'utf8').digest('base64')
    const main = readFileSync(MAIN_CJS, 'utf8')
    expect(main).toContain(`'${hash}'`)
  })
})

describe('M6A · 生产 file:// meta CSP 与 Electron 基座', () => {
  it('index.html meta CSP 与 main.cjs dev 头逐字节一致', () => {
    expect(extractMetaCsp()).toBe(extractMainCsp())
  })

  it('meta CSP 的 script-src sha256 与实际首帧脚本文本匹配', () => {
    const script = extractFirstScript()
    const hash = 'sha256-' + createHash('sha256').update(script, 'utf8').digest('base64')
    const scriptSrc = /script-src ([^;]+)/.exec(extractMetaCsp())?.[1] ?? ''
    expect(scriptSrc).toContain(`'${hash}'`)
  })

  it('CSP 不放开不安全脚本源：script-src 无 unsafe-eval/unsafe-inline/通配 http(s)', () => {
    for (const csp of [extractMetaCsp(), extractMainCsp()]) {
      const scriptSrc = /script-src ([^;]+)/.exec(csp)?.[1] ?? ''
      expect(scriptSrc).not.toMatch(/unsafe-eval|unsafe-inline|https?:|data:|blob:|\*/)
      // script-src 只允许 'self' + 一个 sha256
      const sources = scriptSrc.trim().split(/\s+/)
      expect(sources).toEqual(["'self'", expect.stringMatching(/^'sha256-[A-Za-z0-9+/=]{40,}'$/)])
    }
  })

  it('CSP 兼容 Vite dev 与后端：connect-src 含 ws/localhost 段，img-src 含 blob/data', () => {
    const csp = extractMetaCsp()
    expect(csp).toContain("connect-src 'self' http://localhost:* ws://localhost:* http://127.0.0.1:* ws://127.0.0.1:*")
    expect(csp).toContain("img-src 'self' data: blob:")
  })

  it('主窗口尺寸对拍：minWidth=1093、minHeight=700', () => {
    const main = readFileSync(MAIN_CJS, 'utf8')
    expect(main).toMatch(/minWidth:\s*1093/)
    expect(main).toMatch(/minHeight:\s*700/)
  })

  it('标题栏策略：macOS 才 hiddenInset，且无任何假窗口控制', () => {
    const main = readFileSync(MAIN_CJS, 'utf8')
    expect(main).toContain("process.platform === 'darwin'")
    expect(main).toContain("titleBarStyle: 'hiddenInset'")
    // 主窗口（1400×900 带 preload 的那个）不允许 frame:false / transparent 装饰性去框
    const mainWindowOpts = /width: 1400[\s\S]*?preload/.exec(main)?.[0] ?? ''
    expect(mainWindowOpts).not.toMatch(/frame:\s*false|transparent:\s*true/)

    const topbar = readFileSync(APP_TOPBAR, 'utf8')
    // AppTopbar 不冒充窗口控制：无最小化/最大化/全屏假按钮语义
    for (const banned of ['minimize', 'fullscreen', 'window-controls', 'traffic-light']) {
      expect(topbar.toLowerCase()).not.toContain(banned)
    }
  })

  it('AppTopbar 拖动区契约：整栏 drag，可交互元素 no-drag', () => {
    const topbar = readFileSync(APP_TOPBAR, 'utf8')
    expect(topbar).toMatch(/-webkit-app-region:\s*drag/)
    expect(topbar).toMatch(/-webkit-app-region:\s*no-drag/)
    // 按钮规则必须覆盖 .topbar-btn
    expect(topbar).toMatch(/\.topbar-btn[\s\S]{0,120}-webkit-app-region:\s*no-drag/)
  })

  it('首帧背景兜底：首帧脚本之前有 Light/Dark html 底色，防 Dark 冷启动白闪', () => {
    const html = readFileSync(INDEX_HTML, 'utf8')
    const styleM = /<style>([\s\S]*?)<\/style>/.exec(html)
    const scriptM = /<script>/.exec(html)
    expect(styleM).toBeTruthy()
    expect(scriptM).toBeTruthy()
    // 兜底样式必须出现在防闪脚本之前（先铺底色再切类，无白闪窗口）
    expect(styleM!.index).toBeLessThan(scriptM!.index)
    expect(styleM![1]).toContain('html { background: #eef2f7; }')
    expect(styleM![1]).toContain('html.dark { background: #1e1e20; }')
  })

  it('生命周期/通知/Key 边界未被破坏：preload 仍只暴露完成通知单一能力', () => {
    const preload = readFileSync(PRELOAD_CJS, 'utf8')
    expect(preload).toContain('showCompletionNotification')
    expect(preload).not.toMatch(/api[_-]?key/i)
    const main = readFileSync(MAIN_CJS, 'utf8')
    expect(main).toContain("ipcMain.on('show-notification'")
    expect(main).toMatch(/setAppUserModelId\('com\.velluma\.app'\)/)
    expect(main).toMatch(/window-all-closed/)
    expect(main).toContain('startBackend')
  })
})
