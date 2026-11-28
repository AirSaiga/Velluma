/**
 * 故事画布 engine：本章检查（完稿体检 `/adaptive/finish`）结果的作者语言摘要。
 *
 * 契约（设计 01 §11.3）：作者从画布明确运行检查，看到**真实结果或真实降级**——
 * 「正文不足未运行」「AI 审阅未完成」都必须如实说出，不把导航或清旗标冒充检查完成。
 * 只做展示归一，不改任何判定。
 */
import type { FinishReport } from '../../../services/api/domain/adaptive.api'

export type CheckTone = 'ok' | 'warn' | 'info'

export interface CheckSection {
  key: 'sentences' | 'coverage' | 'canon' | 'spine' | 'critique' | 'semantic'
  title: string
  tone: CheckTone
  lines: string[]
  count: number
}

export interface CheckSummary {
  /** not_run：尚未运行；skipped：正文不足未运行；failed：后处理没跑起来；degraded：确定性检查完成但 AI 审阅缺席；done：完整 */
  status: 'not_run' | 'skipped' | 'failed' | 'degraded' | 'done'
  headline: string
  wordCount: number
  sections: CheckSection[]
  /** 真实降级说明（作者可执行的下一步） */
  notes: string[]
}

const CATEGORY_LABELS: Record<string, string> = {
  consistency: '设定一致',
  plot: '情节',
  foreshadowing: '伏笔',
  character: '人物',
}

export function summarizeFinishReport(report: FinishReport | null | undefined): CheckSummary {
  if (!report) {
    return { status: 'not_run', headline: '还没有运行本章检查', wordCount: 0, sections: [], notes: [] }
  }
  if (report.finished === false) {
    const reason = report.reason === '后处理已在进行中' ? '上一次检查还在进行中，等它结束再运行' : (report.reason || '检查没有跑起来')
    return { status: 'failed', headline: '本章检查没有完成', wordCount: 0, sections: [], notes: [reason] }
  }
  const r = report.report
  if (!r || r.skipped) {
    return {
      status: 'skipped',
      headline: '本章检查未运行：正文不足',
      wordCount: r?.word_count ?? 0,
      sections: [],
      notes: ['这一章的正文还不到 200 字，检查没有可审的对象——多写一点再运行。'],
    }
  }
  const sections: CheckSection[] = []
  const defects = r.sentence_defects ?? []
  sections.push({
    key: 'sentences',
    title: '残句',
    tone: defects.length ? 'warn' : 'ok',
    count: defects.length,
    lines: defects.map((d: any) => `${d?.description || '残句'}：「${d?.sentence || ''}」`),
  })
  const cov = r.coverage
  if (cov && cov.checked) {
    sections.push({
      key: 'coverage',
      title: '必达情节覆盖',
      tone: (cov.miss_count ?? 0) > 0 ? 'warn' : 'ok',
      count: cov.miss_count ?? 0,
      lines: (cov.miss_count ?? 0) > 0 ? [`还没写到：${(cov.misses ?? []).join('、')}`] : [`本章必达情节都写到了（${cov.hit_count ?? 0} 条）`],
    })
  } else if (cov && cov.reason) {
    sections.push({ key: 'coverage', title: '必达情节覆盖', tone: 'info', count: 0, lines: [cov.reason === '无章节卡' ? '这一章没有章节卡，未检查必达情节' : cov.reason] })
  }
  const canon = r.canon_check
  if (canon) {
    const breaches = canon.private_breaches ?? []
    sections.push({
      key: 'canon',
      title: '真相一致',
      tone: breaches.length ? 'warn' : 'ok',
      count: breaches.length,
      lines: breaches.length
        ? [`秘密穿帮（作者真相被正文直接写出）：${breaches.join('；')}`]
        : [`公开事实一致，未发现秘密泄露（对照 ${canon.public_fact_count ?? 0} 条真相）`],
    })
  }
  if (r.spine_note) {
    sections.push({ key: 'spine', title: '情节打算', tone: 'info', count: 0, lines: [r.spine_note] })
  }
  const critique = r.critique
  const notes: string[] = []
  if (critique && Array.isArray(critique.issues)) {
    const issues = critique.issues.filter((i) => i && i.detail)
    sections.push({
      key: 'critique',
      title: 'AI 审阅',
      tone: critique.verdict === 'needs_revision' ? 'warn' : 'ok',
      count: issues.length,
      lines: issues.map((i) => `${CATEGORY_LABELS[i.category] ?? '其他'}：${i.detail}`),
    })
  } else {
    notes.push('AI 审阅没有完成（模型未配置、调用失败或超时）——上面是确定性检查的结果，不等于审阅通过。')
  }
  const hits = report.semantic_hits ?? []
  if (hits.length) {
    sections.push({
      key: 'semantic',
      title: '疑似 AI 味',
      tone: 'info',
      count: hits.length,
      lines: hits.slice(0, 5).map((h) => `「${h.segment}」疑似「${h.pattern}」的换字变体${h.alternative ? `，可考虑：${h.alternative}` : ''}`),
    })
    notes.push('AI 味提示只供你裁决，不会改正文。')
  }
  const warnCount = sections.filter((s) => s.tone === 'warn').reduce((n, s) => n + Math.max(1, s.count), 0)
  const status: CheckSummary['status'] = critique ? 'done' : 'degraded'
  const headline = warnCount === 0
    ? (status === 'done' ? `检查完成：没有发现需要处理的问题（${r.word_count ?? 0} 字）` : `确定性检查完成：没有发现问题（${r.word_count ?? 0} 字）`)
    : `检查完成：有 ${warnCount} 处需要你看一看（${r.word_count ?? 0} 字）`
  return { status, headline, wordCount: r.word_count ?? 0, sections, notes }
}

/** 降级/失败的上屏标题（HTTP 错误 → 作者语言 + 可执行的下一步） */
export function describeCheckError(e: unknown): string {
  const err = e as { message?: string; status?: number } | null
  const base = err?.message || '本章检查没有跑起来'
  if (err?.status === 404) return '章节不存在，无法检查'
  return `${base}——可以稍后重试；正文不受影响`
}
