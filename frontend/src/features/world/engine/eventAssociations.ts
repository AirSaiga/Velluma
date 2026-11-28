import type { WorldEvent } from './types'

/**
 * 事件与实体的显示侧关联判据。
 * 实体详情编年史与时间轴高亮共用；只读事件字段，不参与世界状态推演。
 */
export function eventInvolvesEntity(
  ev: Pick<WorldEvent, 'participant_ids' | 'faction_ids' | 'payload'>,
  entityId: string,
): boolean {
  if (!entityId) return false
  const payload = ev.payload || {}
  return Boolean(
    ev.participant_ids?.includes(entityId) ||
    ev.faction_ids?.includes(entityId) ||
    payload.character_id === entityId ||
    (Array.isArray(payload.character_ids) && payload.character_ids.includes(entityId)) ||
    payload.faction_id === entityId ||
    payload.target_id === entityId
  )
}
