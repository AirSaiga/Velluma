/**
 * 正文批注定位契约：块级段落不错拆、证据就近、无证据/找不到原文时如实归入未定位。
 */
import { describe, expect, it } from 'vitest'
import { annotationParagraphTexts, buildAnnotatedParagraphs, type AnnotationItem } from '../engine/annotations'

const item = (id: string, evidence?: string): AnnotationItem => ({ id, kindLabel: '信息变化', label: id, evidence })

describe('正文就近批注', () => {
  it('按块级标签切段，软换行不误拆', () => {
    expect(annotationParagraphTexts('<p>第一段<br>同一段的下一行</p><p>第二段</p><blockquote>引用</blockquote>')).toEqual([
      '第一段\n同一段的下一行',
      '第二段',
      '引用',
    ])
  })

  it('证据落在对应段落后，顺序与正文一致', () => {
    const out = buildAnnotatedParagraphs('<p>开头</p><p>陈迟把椅子挪过来。</p><p>结尾</p>', [item('新人物', '陈迟把椅子'), item('新事件', '结尾')])
    expect(out.paragraphs.map((p) => p.annotations.map((a) => a.id))).toEqual([[], ['新人物'], ['新事件']])
    expect(out.unmatched).toEqual([])
  })

  it('找不到原文或无证据不猜位置，归入未定位', () => {
    const out = buildAnnotatedParagraphs('<p>正文</p>', [item('没有证据'), item('已经删除', '不存在的话')])
    expect(out.paragraphs[0].annotations).toEqual([])
    expect(out.unmatched.map((a) => a.id)).toEqual(['没有证据', '已经删除'])
  })

  it('同一证据出现在多段时不猜位置', () => {
    const out = buildAnnotatedParagraphs('<p>重复的句子</p><p>重复的句子</p>', [item('重复证据', '重复的句子')])
    expect(out.paragraphs.every((p) => p.annotations.length === 0)).toBe(true)
    expect(out.unmatched.map((a) => a.id)).toEqual(['重复证据'])
  })

  it('空正文与空提示安全返回', () => {
    expect(buildAnnotatedParagraphs('', []).paragraphs).toEqual([])
    expect(buildAnnotatedParagraphs('<p>正文</p>', []).unmatched).toEqual([])
  })
})
