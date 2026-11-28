/**
 * 本章检查摘要对拍：真实结果 / 真实降级（正文不足、AI 审阅缺席、后处理没跑起来）。
 */
import { describe, expect, it } from 'vitest'
import type { FinishReport } from '../../../services/api/domain/adaptive.api'
import { describeCheckError, summarizeFinishReport } from '../engine/check'

describe('summarizeFinishReport', () => {
  it('未运行', () => {
    expect(summarizeFinishReport(null)).toMatchObject({ status: 'not_run', sections: [], notes: [] })
  })
  it('后处理没跑起来：如实说原因', () => {
    const s = summarizeFinishReport({ finished: false, reason: '后处理已在进行中' } as FinishReport)
    expect(s.status).toBe('failed')
    expect(s.notes[0]).toContain('上一次检查还在进行中')
    expect(summarizeFinishReport({ finished: false, reason: 'post_process 未注册' } as FinishReport).notes).toEqual(['post_process 未注册'])
  })
  it('正文不足：未运行（不伪报通过）', () => {
    const s = summarizeFinishReport({ finished: true, report: { skipped: true, reason: '正文不足', word_count: 80 } } as FinishReport)
    expect(s.status).toBe('skipped')
    expect(s.headline).toContain('未运行')
    expect(s.notes[0]).toContain('200 字')
  })
  it('确定性检查完成但 AI 审阅缺席：degraded 并说明', () => {
    const s = summarizeFinishReport({ finished: true, report: { word_count: 500, sentence_defects: [], canon_check: { private_breaches: [], public_fact_count: 3 } } } as FinishReport)
    expect(s.status).toBe('degraded')
    expect(s.headline).toContain('确定性检查完成')
    expect(s.notes.some((n) => n.includes('AI 审阅没有完成'))).toBe(true)
    expect(s.sections.find((x) => x.key === 'canon')?.tone).toBe('ok')
  })
  it('完整结果：问题计数与作者语言', () => {
    const s = summarizeFinishReport({
      finished: true,
      report: {
        word_count: 900,
        sentence_defects: [{ description: '缺谓语', sentence: '他在门口。' }],
        coverage: { checked: true, hit_count: 1, miss_count: 2, misses: ['密信', '旧友'] },
        canon_check: { private_breaches: ['灯下埋着信'], public_fact_count: 2 },
        spine_note: '这几条情节打算里列了还没写到：质问',
        critique: { verdict: 'needs_revision', issues: [{ severity: 'warning', category: 'consistency', detail: '旧友动机矛盾' }] },
      },
      semantic_hits: [{ segment: '他的眼眸深邃', pattern: '深邃的眼眸', similarity: 0.93, severity: 'warning', source: 's' }],
    } as unknown as FinishReport)
    expect(s.status).toBe('done')
    expect(s.headline).toBe('检查完成：有 5 处需要你看一看（900 字）') // 残句1 + 漏达2 + 穿帮1 + 审阅1
    expect(s.sections.map((x) => x.key)).toEqual(['sentences', 'coverage', 'canon', 'spine', 'critique', 'semantic'])
    expect(s.sections.find((x) => x.key === 'coverage')?.lines[0]).toBe('还没写到：密信、旧友')
    expect(s.sections.find((x) => x.key === 'canon')?.lines[0]).toContain('秘密穿帮')
    expect(s.sections.find((x) => x.key === 'critique')?.lines).toEqual(['设定一致：旧友动机矛盾'])
    expect(s.notes).toEqual(['AI 味提示只供你裁决，不会改正文。'])
  })
  it('章节卡缺席的覆盖检查是提示不是问题', () => {
    const s = summarizeFinishReport({ finished: true, report: { word_count: 300, coverage: { checked: false, reason: '无章节卡' }, critique: { verdict: 'pass', issues: [] } } } as FinishReport)
    expect(s.status).toBe('done')
    expect(s.headline).toContain('没有发现')
    expect(s.sections.find((x) => x.key === 'coverage')?.tone).toBe('info')
  })
  it('describeCheckError', () => {
    expect(describeCheckError({ status: 404 })).toContain('章节不存在')
    expect(describeCheckError({ message: '请求超时' })).toBe('请求超时——可以稍后重试；正文不受影响')
    expect(describeCheckError(null)).toContain('没有跑起来')
  })
})
