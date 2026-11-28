/**
 * M6A 保存失败文案与重试载荷纯函数（docs/next-phase/13-macos-final-hardening.md §1）。
 *
 * 保存失败时的承诺必须基于真实草稿状态（loadChapterDraft 实测），两态：
 *   - 草稿存在：可以承诺「已存本地草稿」；
 *   - 草稿写入失败/不存在：只能承诺「本页内存」，明示勿关页面。
 * 纯函数无副作用，供 WorkspaceView（toast）与 ChapterEditorView（页头标签）共用，
 * 文案锁定在 __tests__/saveFailureText.test.ts。
 */

/** 最近一次保存失败的载荷快照（重试用原章节原 updates，不走第二保存通道） */
export interface FailedSavePayload {
  id: string
  updates: Record<string, unknown>
  /**
   * 失败当时库内正文（store 章节缓存）——Chapter 级写入 Epoch 的稿纸侧守卫：
   * 重试前若库内正文已被别处写入（故事画布采纳/亲笔落稿/另一窗口保存），
   * 旧载荷不得覆盖新稿（设计稿 21 §6）。缺省=旧记录形态，保持放行。
   */
  baseContent?: string | null
}

/**
 * 旧失败保存的重试是否已被更新的正文取代（Chapter 级写入 Epoch）。
 * - 载荷不含 content_text（标题等元信息）→ 不受影响，放行；
 * - 没记 baseContent（旧形态）→ 放行（保持旧行为）；
 * - 当前库内正文 ≠ 失败当时的库内正文 → 说明有别的写入成功过 → 拒绝重试。
 */
export function isStaleRetryPayload(failed: FailedSavePayload | null, currentContent: string | null): boolean {
  if (!failed) return false
  if (!('content_text' in failed.updates)) return false
  if (failed.baseContent === undefined) return false
  return (failed.baseContent ?? '') !== (currentContent ?? '')
}

/**
 * 本地草稿是否早于故事画布写入的新版本（Chapter 级写入 Epoch）。
 * lastExternalWrite = 该章最近一次被画布采纳/亲笔落稿写入后的正文（null = 本会话内画布
 * 没写过这一章）；草稿内容 ≠ 那次写入的正文 → 草稿是旧的，恢复会覆盖画布刚写好的正文。
 */
export function isStaleLocalDraft(draftContent: string | null, lastExternalWrite: string | null): boolean {
  if (lastExternalWrite === null) return false
  return (draftContent ?? '') !== lastExternalWrite
}

/** 过期本地草稿的恢复确认文案（默认动作 = 保留画布新版本） */
export function staleDraftDialog(time: string): { title: string; message: string; warning: string; confirmText: string; cancelText: string } {
  return {
    title: '发现一份旧版本的本地草稿',
    message: `本章有一份 ${time} 的本地草稿（上次保存失败时留下的）。之后正文在故事画布里保存过新版本。`,
    warning: '选择「仍用旧草稿覆盖」会用旧草稿盖掉画布刚写好的正文；选择「保留画布版本」会丢弃旧草稿。',
    confirmText: '仍用旧草稿覆盖',
    cancelText: '保留画布版本',
  }
}

/** 页头保存状态短句（saveStatus==='error' 时按真实草稿状态二选一） */
export function saveFailureLabel(draftAvailable: boolean): string {
  return draftAvailable
    ? '保存失败（已存本地草稿）'
    : '保存失败（仅保留在本页内存）'
}

/** 保存失败 toast 文案：带上原因 + 与草稿状态一致的承诺（绝不无条件说不会丢） */
export function saveFailureToast(draftAvailable: boolean, reason: string): string {
  const base = '保存失败：' + (reason || '未知错误')
  return draftAvailable
    ? base + '（正文已存本地草稿，不会丢失，可点页头「重试保存」）'
    : base + '（未写入本地草稿，内容仅在本页内存——请勿关闭页面，可点页头「重试保存」）'
}

/**
 * 重试载荷：浅拷贝失败快照（id 不变、updates 字段级拷贝）——
 * 后续编辑不会污染待重试的原 updates；重试仍走同一 handleUpdateChapter 通道。
 */
export function retrySavePayload(failed: FailedSavePayload): FailedSavePayload {
  return { id: failed.id, updates: { ...failed.updates }, baseContent: failed.baseContent }
}

/**
 * 成功保存后能否清草稿：仅当草稿仍等于本次落库正文。
 * 失败后继续打字会刷新草稿；若随后重试的是旧 updates，清掉新草稿会让
 * 防抖保存尚未发出的最后几字失去故障兜底。无草稿时清理是安全幂等操作。
 */
export function shouldClearDraftAfterSave(
  updates: Record<string, unknown>,
  draftContent: string | null,
): boolean {
  if (!('content_text' in updates)) return false
  return draftContent === null || draftContent === updates.content_text
}
