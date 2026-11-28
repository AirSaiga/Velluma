/**
 * 动效偏好查询（UX 重构地基 00 期 §5.2；M1 升级：09-macos §4.3）。
 * CSS 毯式 reduced-motion 管不到 JS 侧行为（如 scrollIntoView smooth），
 * 调用点用这些函数三元切换 behavior。
 *
 * prefersReducedMotion：只看系统 `prefers-reduced-motion`（保留既有 API）。
 * shouldReduceMotion：系统偏好 ∪ 应用 motion-low（documentElement class，
 * 由 useAppearance.applyAppearance 写入）——两者任一生效即减少动效。
 */

/** 系统级减少动效偏好。无 window/matchMedia 环境（SSR、node 测试）安全返回 false。 */
export function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

/** 系统偏好与应用 motion-low 合并查询——JS 侧行为开关统一走这里。 */
export function shouldReduceMotion(): boolean {
  if (prefersReducedMotion()) return true
  return (
    typeof document !== 'undefined' &&
    document.documentElement !== null &&
    document.documentElement.classList.contains('motion-low')
  )
}
