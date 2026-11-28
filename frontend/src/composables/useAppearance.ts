/**
 * Velluma macOS 外观（velluma:appearance:v2）。
 *
 * 只保留明暗与减少动效；旧性格主题、桌面背景和纸纹仅作为迁移输入，
 * 不再进入渲染。首帧脚本 frontend/index.html 与本文件迁移规则同源，
 * 任一侧修改都必须同步另一侧及 Electron CSP 脚本哈希。
 */
import { computed, ref } from 'vue'

export type AppearanceMode = 'light' | 'dark'

export interface Appearance {
  mode: AppearanceMode
  motionLow: boolean
}

export const APPEARANCE_STORAGE_KEY = 'velluma:appearance:v2'
export const LEGACY_APPEARANCE_STORAGE_KEY = 'velluma:appearance:v1'
export const LEGACY_THEME_STORAGE_KEY = 'velluma_theme'

export const DEFAULT_APPEARANCE: Readonly<Appearance> = {
  mode: 'light',
  motionLow: false,
}

function isMode(value: unknown): value is AppearanceMode {
  return value === 'light' || value === 'dark'
}

/** 解析 v2。损坏 JSON／非法字段安全回退，不让外观问题阻断应用启动。 */
export function parseAppearance(raw: string | null): Appearance {
  if (!raw) return { ...DEFAULT_APPEARANCE }
  try {
    const value = JSON.parse(raw) as Record<string, unknown>
    return {
      mode: isMode(value?.mode) ? value.mode : 'light',
      motionLow: value?.motionLow === true,
    }
  } catch {
    return { ...DEFAULT_APPEARANCE }
  }
}

/**
 * 把 v1／更旧键解析为一次性 v2 快照。
 * v1 system 不再持续跟随系统，只在迁移当下解析，之后由作者显式控制。
 */
export function migrateAppearance(
  v1Raw: string | null,
  legacyMode: string | null,
  systemDark: boolean,
): Appearance {
  let migrated: Appearance = {
    mode: isMode(legacyMode) ? legacyMode : 'light',
    motionLow: false,
  }
  if (!v1Raw) return migrated
  try {
    const value = JSON.parse(v1Raw) as Record<string, unknown>
    const oldMode = value?.mode
    migrated = {
      mode: isMode(oldMode) ? oldMode : oldMode === 'system' ? (systemDark ? 'dark' : 'light') : migrated.mode,
      motionLow: value?.motionLow === true,
    }
  } catch {
    // 损坏 v1 不覆盖仍可用的更旧明暗键。
  }
  return migrated
}

function prefersDark(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: dark)').matches
  )
}

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function removeStorage(key: string): void {
  try {
    localStorage.removeItem(key)
  } catch {
    // 存储被禁用时仅影响偏好持久化，不影响本次会话。
  }
}

function persist(value: Appearance): void {
  try {
    localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(value))
  } catch {
    // 本次会话仍由模块状态生效；下次启动安全回退。
  }
}

/** 同步应用 DOM；旧主题和自定义背景的内联值必须一并清除。 */
export function applyAppearance(value: Appearance): void {
  const root = document.documentElement
  root.removeAttribute('data-theme')
  root.classList.toggle('dark', value.mode === 'dark')
  root.classList.toggle('motion-low', value.motionLow)
  root.style.colorScheme = value.mode
  for (const property of ['--user-bg-color', '--user-bg-image', '--user-bg-veil', '--paper-texture']) {
    root.style.removeProperty(property)
  }
}

const appearanceRef = ref<Appearance>({ ...DEFAULT_APPEARANCE })

export function useAppearance() {
  const appearance = appearanceRef
  const resolvedDark = computed(() => appearanceRef.value.mode === 'dark')

  /** 首帧已应用一次；这里用同一规则对齐、写回 v2，并清理旧键。 */
  const initAppearance = () => {
    const v2Raw = readStorage(APPEARANCE_STORAGE_KEY)
    const next = v2Raw
      ? parseAppearance(v2Raw)
      : migrateAppearance(
          readStorage(LEGACY_APPEARANCE_STORAGE_KEY),
          readStorage(LEGACY_THEME_STORAGE_KEY),
          prefersDark(),
        )
    appearanceRef.value = next
    applyAppearance(next)
    persist(next)
    removeStorage(LEGACY_APPEARANCE_STORAGE_KEY)
    removeStorage(LEGACY_THEME_STORAGE_KEY)
  }

  const update = (patch: Partial<Appearance>) => {
    appearanceRef.value = { ...appearanceRef.value, ...patch }
    applyAppearance(appearanceRef.value)
    persist(appearanceRef.value)
  }

  const setMode = (mode: AppearanceMode) => update({ mode })
  const setMotionLow = (motionLow: boolean) => update({ motionLow })

  return { appearance, resolvedDark, initAppearance, setMode, setMotionLow }
}
