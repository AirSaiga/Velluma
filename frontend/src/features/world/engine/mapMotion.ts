/** 地图镜头按屏幕距离取 350–900ms；减少动效时返回 0，由调用方直接到位。 */
export function focusDurationMs(distancePx: number, reduceMotion = false): number {
  if (reduceMotion) return 0
  if (!Number.isFinite(distancePx)) return 450
  return Math.round(Math.min(900, Math.max(350, distancePx)))
}
