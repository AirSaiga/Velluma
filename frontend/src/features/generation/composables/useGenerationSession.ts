/**
 * 统一生成会话（NLE-ADF 3.0 adaptive 写作路径的会话状态 + 键位编排）。
 *
 * 职责：
 * - 双轴会话状态（authorLane / aiLane / adaptiveMode）与 adaptive 产物持有；
 * - 幽灵草稿 / 走向卡舱 / 沉淀 / 清脂的键位状态机（捕获阶段）；
 * - 章节绑定（loadForChapter）与 adaptive 注入器接线。
 *
 * 引擎现状：BS-ADF 已归档、V4.1 Refinery 已拔除；V3.2 ADF 引擎在后端保留，
 * 但三者均无前端入口（见 backend/_deprecated 与 frontend/_deprecated/README.md）。
 * 旧单轴状态机（stage / generating / stepProgress / engine）的写入点早已全部消失，
 * 只剩字段与 localStorage 快照在自转；2026-11-30 批次 2A 把字段、快照与不可达分支一并删除。
 *
 * 现行写作路径只有一条：作者进章节打字 → enterAdaptive → authorLane=composing，
 * 辅助层 useAdaptiveAssist 负责感知/续写/沉淀/完稿；session 不做整章管线、
 * 不持久化会话快照。
 */
import { ref, watch, onMounted, onUnmounted, type Ref } from 'vue'
import { chapterApi } from '../../../services/api/domain'
import { useToast } from '../../../composables/useToast'
import { chapterEditorHandle } from '../../chapter-editor/editorHandle'
import {
  ghostActive, commitGhost, evaporateGhost,
  parkGhost, discardParkedGhost, parkedContainsCursor, adoptParkedGhost,
  tryReviveGhost, ghostActionReady, ghostParked, ghostStreaming,
} from './useGhostDraft'
import {
  sparkDockVisible, attachedParts,
  setSparkDockGate, sparkParts, sparkSelectedIndex,
  hideSparkDock, stashSparkDock, clearAttachedParts, attachSparkPart, setSparkSticky, moveSparkSelection,
} from './useSparkDock'
import { beatDockVisible, beatCards, showBeatDock, hideBeatDock } from './useBeatDock'
import { assistEnabled } from './useAssistEnabled'
import { defatParagraphAtCursor } from '../../../shared/utils/defat'

export interface GenerationSession {
  // 状态
  /** 最近一次键位工具失败的原因（深度清脂等）；各入口负责清空 */
  error: Ref<string | null>
  /** 绑定当前章节（进入章节时调；currentChapterId 供 defatSelection 的 chapter 上下文） */
  loadForChapter: (chapterId: string) => void
  // ===== NLE-ADF 3.0 双轴状态机（自适应融合写作台） =====
  /** 作者轴（前台主线）：idle/composing/ghostStitching/settling */
  authorLane: Ref<'idle' | 'composing' | 'ghostStitching' | 'settling'>
  /** AI 轴（后台）：dormant/perceiving/suggesting/assisting/digesting/analyzing */
  aiLane: Ref<'dormant' | 'perceiving' | 'suggesting' | 'assisting' | 'digesting' | 'analyzing'>
  /** 自适应模式开关：true=作者主导 + 辅助层（现行唯一写作路径），false=未激活 */
  adaptiveMode: Ref<boolean>
  /** 章节级字数目标（沉淀基准） */
  chapterTargetWords: Ref<number>
  /** adaptive 感知建议（淡提示数据源） */
  adaptiveSuggestions: Ref<any[]>
  /** adaptive 规划建议（plan-suggest 产出） */
  planSuggestions: Ref<any | null>
  /** 沉淀的动态拍记录（后验生成，DYN_ 前缀） */
  dynamicBeats: Ref<Array<{ beat_id: string; text: string; word_count: number; settled_at: number }>>
  /** 完稿审计报告（InspectorPanel 渲染） */
  finishReport: Ref<import('../../../services/api/domain/adaptive.api').FinishReport | null>
  /** 沉淀抽取结果（涌现实体 + 冲突，InspectorPanel 渲染） */
  settleResult: Ref<import('../../../services/api/domain/adaptive.api').SettleResult | null>
  /** 激活自适应写作（作者进章节打字时调；不跑整章管线，只激活辅助层） */
  enterAdaptive: (chapterId: string) => void
  /** 退出自适应模式（作者轴/AI 轴回到未激活的 idle） */
  exitAdaptive: () => void
  /** 注入 adaptive 续写函数（由 useAdaptiveAssist 注入，键位状态机调用） */
  setAdaptiveContinue: (fn: ((mode: 'stitch' | 'continue', parts: Array<{ text: string; direction?: string; slot?: string }>) => void) | null) => void
  /** 注入 adaptive 沉淀函数（由 useAdaptiveAssist 注入，Ctrl+Enter composing 态触发） */
  setAdaptiveSettle: (fn: (() => void) | null) => void
  /** 注入 adaptive 完稿函数（由 useAdaptiveAssist 注入，InspectorPanel 完稿按钮触发） */
  setAdaptiveFinish: (fn: (() => void) | null) => void
  /** 触发 adaptive 完稿审计 */
  triggerAdaptiveFinish: () => void
  /** 注入 adaptive 段落级连写函数（由 useAdaptiveAssist 注入，走向卡舱选定后触发） */
  setAdaptiveBurst: (fn: ((card: { event: string; anchors?: string[] } | null) => void) | null) => void
  /** 注入 adaptive 零件即点取件函数（Tab 唤起卡片舱但无缓存零件时触发） */
  setAdaptiveSummon: (fn: ((forceRefresh?: boolean) => void) | null) => void
  /** 03 三键「未灌完不上膛」：中止在飞 SSE（流式期间按键只打断不采纳） */
  setAdaptiveAbort: (fn: (() => void) | null) => void
}

export function useGenerationSession(): GenerationSession {
  const error = ref<string | null>(null)

  // ===== NLE-ADF 3.0 双轴状态机 =====
  // 作者轴（前台主线）：idle（空章/未激活）→ composing（自由写作，辅助激活）
  //   → ghostStitching（幽灵草稿流入中）→ settling（沉淀锁定，短暂忙态）
  const authorLane = ref<'idle' | 'composing' | 'ghostStitching' | 'settling'>('idle')
  // AI 轴（后台）：dormant → perceiving/suggesting/assisting/digesting/analyzing
  const aiLane = ref<'dormant' | 'perceiving' | 'suggesting' | 'assisting' | 'digesting' | 'analyzing'>('dormant')
  // 自适应模式开关：true = 作者主导 + 辅助层（现行唯一写作路径），false = 未激活
  const adaptiveMode = ref(false)
  // 章节级字数目标（沉淀基准，作者可设定；默认 2000）
  const chapterTargetWords = ref(2000)
  // adaptive 感知产出的建议（淡提示数据源，供 UI 订阅）
  const adaptiveSuggestions = ref<any[]>([])
  // adaptive 规划建议（plan-suggest 产出，侧栏淡建议层）
  const planSuggestions = ref<any | null>(null)
  // 沉淀的动态拍记录（后验生成，beat_id 用 DYN_ 前缀）
  const dynamicBeats = ref<Array<{ beat_id: string; text: string; word_count: number; settled_at: number }>>([])
  // 完稿审计报告（finishChapter 写入，InspectorPanel 渲染）
  const finishReport = ref<import('../../../services/api/domain/adaptive.api').FinishReport | null>(null)
  // 沉淀抽取结果（涌现实体 + 冲突，settleCurrent 写入，InspectorPanel 渲染）
  const settleResult = ref<import('../../../services/api/domain/adaptive.api').SettleResult | null>(null)

  // Spark Dock 接线：可展示门。
  // NLE-ADF 3.0：gate 从旧 stage 解耦——自适应 composing 态（authorLane）即激活，
  // 让作者自由写作时就能吸附零件（零件源从 perceive 端点供给）。
  setSparkDockGate(() => {
    if (ghostActive.value) return false
    return adaptiveMode.value && authorLane.value === 'composing'
  })

  /** 03 三键：Tab 转正——幽灵落成正文（章节内瞬态复位见 _resetGhostTransient）。 */
  function commitGhostFragment(): boolean {
    if (!ghostActive.value) return false
    commitGhost()
    return true
  }

  /** 03 三键「上膛」判定：流式中（中止流）或灌完缓冲窗内 → 按键只打断不采纳。
   *  返回 true=事件已被吃掉（未上膛，调用方直接 return）。判据是 useGhostDraft 的
   *  ghostStreaming（begin→GHOST_DONE）；旧会话的 stitching 标记已随批次 2A 删除。 */
  function ghostArmedGuard(): boolean {
    if (ghostActionReady()) return false
    if (ghostStreaming.value) _adaptiveAbortFn?.()  // 只打断：中止流式，已灌部分留待裁决
    return true
  }

  /** 章节内 AI 瞬态复位（进入/切换章节共用）：幽灵草稿与暂留段都不跨章。 */
  function _resetGhostTransient() {
    if (ghostActive.value) evaporateGhost()
    if (ghostParked.value) discardParkedGhost()
  }

  let currentChapterId: string | null = null  // 当前绑定的章节（defatSelection 的 chapter 上下文）

  /** 绑定当前章节（进入章节时调用）。
   *
   * 只做三件事：绑定 chapterId、清残留 error、复位章节内幽灵/暂留瞬态。
   * 不再读写 velluma:gensess 快照——旧引擎的 stage/engine/stepProgress 已整体退役
   * （2026-11-30 批次 2A），没有可恢复的会话产物；adaptive 产物由辅助层自持。
   */
  function loadForChapter(chapterId: string) {
    currentChapterId = chapterId
    error.value = null
    _resetGhostTransient()
  }

  // ============================================================
  // NLE-ADF 3.0 自适应融合模式（作者主导写作 + AI 柔性共生）
  // ============================================================
  // 不跑整章管线、不预设拍划分：作者进章节打字即激活 composing，
  // 辅助层（useAdaptiveAssist）据此挂载感知/续写/沉淀。

  /** 激活自适应写作模式。
   *  作者进章节开始打字时调。
   *  不跑定档/锚点/分镜管线——作者轴置 composing，辅助层据此挂载。 */
  function enterAdaptive(chapterId: string) {
    if (adaptiveMode.value && authorLane.value === 'composing') return  // 已激活
    currentChapterId = chapterId
    adaptiveMode.value = true
    authorLane.value = 'composing'
    aiLane.value = 'dormant'
    error.value = null
    adaptiveSuggestions.value = []
    planSuggestions.value = null
  }

  /** 退出自适应模式（作者轴/AI 轴回到未激活）。
   *  清空 adaptive 瞬态，保留已沉淀的动态拍记录与 emergentFacts。 */
  function exitAdaptive() {
    adaptiveMode.value = false
    authorLane.value = 'idle'
    aiLane.value = 'dormant'
    adaptiveSuggestions.value = []
    // 动态拍记录与 planSuggestions 保留（切回后仍可查看）
  }

  // P0-4 接线：幽灵生命周期 ↔ authorLane.ghostStitching（枚举此前从未赋值）。
  // 单点 watch 覆盖全部进出路径（SSE onStart / Tab 落地 / Enter 暂留 / Esc 蒸发 / 出错回滚）；
  // 只在 composing↔ghostStitching 之间往返，不触碰 idle（会话未激活不介入）。
  watch(ghostActive, (active) => {
    if (!adaptiveMode.value) return
    if (active && authorLane.value === 'composing') authorLane.value = 'ghostStitching'
    else if (!active && authorLane.value === 'ghostStitching') authorLane.value = 'composing'
  })

  // adaptive 续写注入器：由 useAdaptiveAssist 注入（解耦 session 与 API 层）。
  // session 的键位状态机在 adaptive composing 态调它触发续写，不直接 import adaptiveApi。
  let _adaptiveContinueFn: ((mode: 'stitch' | 'continue', parts: Array<{ text: string; direction?: string; slot?: string }>) => void) | null = null
  function setAdaptiveContinue(fn: ((mode: 'stitch' | 'continue', parts: Array<{ text: string; direction?: string; slot?: string }>) => void) | null) {
    _adaptiveContinueFn = fn
  }

  // adaptive 沉淀注入器：由 useAdaptiveAssist 注入（Ctrl+Enter 在 composing 态触发）
  let _adaptiveSettleFn: (() => void) | null = null
  function setAdaptiveSettle(fn: (() => void) | null) {
    _adaptiveSettleFn = fn
  }

  // adaptive 完稿注入器：由 useAdaptiveAssist 注入（InspectorPanel 完稿按钮触发）
  let _adaptiveFinishFn: (() => void) | null = null
  function setAdaptiveFinish(fn: (() => void) | null) {
    _adaptiveFinishFn = fn
  }
  /** 触发完稿审计（InspectorPanel 按钮调） */
  function triggerAdaptiveFinish() {
    _adaptiveFinishFn?.()
  }

  // adaptive 段落级连写（burst）注入器：由 useAdaptiveAssist 注入（走向卡舱选定后触发）
  let _adaptiveBurstFn: ((card: { event: string; anchors?: string[] } | null) => void) | null = null
  function setAdaptiveBurst(fn: ((card: { event: string; anchors?: string[] } | null) => void) | null) {
    _adaptiveBurstFn = fn
  }

  // adaptive 零件即点取件注入器：Tab 唤起卡片舱但无缓存零件时，由 WorkspaceView
  // 注入（未激活章节先激活——Tab 是显式召唤，等同打字意图——再走停顿级心跳取件）
  let _adaptiveSummonFn: ((forceRefresh?: boolean) => void) | null = null
  function setAdaptiveSummon(fn: ((forceRefresh?: boolean) => void) | null) {
    _adaptiveSummonFn = fn
  }

  // adaptive 在飞流中止注入器（03 三键「未灌完不上膛」：流式期间按键只打断
  // 不采纳——中止 SSE，已灌部分保持幽灵态待后续裁决）
  let _adaptiveAbortFn: (() => void) | null = null
  function setAdaptiveAbort(fn: (() => void) | null) {
    _adaptiveAbortFn = fn
  }

  // ===== 写作键位（捕获阶段：幽灵/卡舱/沉淀/清脂） =====
  // 深度清脂防重入标记（LLM 洗涤期间重复按 Alt+Shift+↓ 不叠加调用）
  let _deepDefatting = false

  /** Alt+Shift+↓ 深度清脂：LLM 重洗光标所在段落（密度超阈值后端才真调 LLM）。 */
  async function _deepDefatParagraph() {
    const editor = chapterEditorHandle.value
    if (!editor) return
    const $from = editor.state.selection.$from
    if ($from.depth < 1) return
    const original = $from.parent.textContent
    if (!original.trim()) return
    _deepDefatting = true
    try {
      // S3 E3：带章节上下文，洗涤顺带处理本书负面清单禁词
      const result: any = await chapterApi.defatSelection({ text: original, chapter_id: currentChapterId || undefined })
      const washed = (result?.text || '').trim()
      if (washed && washed !== original) {
        // 整段替换（与本地清脂同款副作用：段内行内格式丢失，正文场景可接受）
        const $f = editor.state.selection.$from
        if ($f.depth >= 1 && $f.parent.textContent === original) {
          editor
            .chain()
            .command(({ tr }) => {
              tr.insertText(washed, $f.start(), $f.end())
              return true
            })
            .run()
        }
      }
    } catch (e: any) {
      error.value = `深度清脂失败：${e?.message || e}`
      setTimeout(() => { if (error.value?.startsWith('深度清脂失败')) error.value = null }, 3000)
    } finally {
      _deepDefatting = false
    }
  }

  // 静默失败提示的每会话一次闸（B4/B5，引导体系重构 2026-09-20）——
  // 不满足条件的吞键只解释一次，重按不刷屏
  let _ctrlEnterHintShown = false
  let _beatDockDeadKeyHintShown = false

  // 幽灵/缝合/锁拍快捷键在编辑器内生效——必须捕获阶段拦截（bubble 阶段
  // ProMirror 已先消费按键把 Space/Enter 插进文档，拦截失效）。
  function _authoringKeyHandler(e: KeyboardEvent) {
    // 中文输入法组合态全放行：IME 候选期的 Space/Enter/数字是选词键，拦截=灾难
    if (e.isComposing) return
    // 自定义镜头输入框（卡片舱第 5 槽位，第二冲程）聚焦时全放行：作者在舱内
    // 输入框码字，数字/空格/回车是输入本身——作者键位让位（Enter 提交与 Esc
    // 退焦由输入框自身的 keydown 处理，不进本处理器）
    const _kt = e.target as HTMLElement | null
    if (_kt && (_kt.tagName === 'INPUT' || _kt.tagName === 'TEXTAREA')) return
    // Alt+Shift+↓ 深度清脂：LLM 重洗当前段落（本地词级规则之外的深度档）
    if (e.altKey && e.shiftKey && e.code === 'ArrowDown') {
      const editor = chapterEditorHandle.value
      if (editor && !ghostActive.value && !_deepDefatting) {
        e.preventDefault()
        e.stopPropagation()
        void _deepDefatParagraph()
      }
      return
    }
    // Alt+↓ 清脂拨盘：任何阶段可用（无幽灵时），刮掉光标段落的套路修饰词。
    // 词级本地规则（宁漏勿误），Ctrl+Z 可整体撤销；深度 LLM 重洗属 v2。
    if (e.altKey && e.code === 'ArrowDown') {
      const editor = chapterEditorHandle.value
      if (editor && !ghostActive.value) {
        const removed = defatParagraphAtCursor(editor)
        if (removed > 0) {
          e.preventDefault()
          e.stopPropagation()
        }
      }
      return
    }
    // Alt+O：插入/转换细纲胶囊。有选区 → 选中文本转为速记（先打字后转换）；
    // 无选区 → 空胶囊并自动打开浮层。assistEnabled 即可用（不要求 composing 态，
    // 也不依赖步进流设施）；仅编辑器聚焦时拦截。
    if (e.altKey && !e.shiftKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyO') {
      const editor = chapterEditorHandle.value
      const t = e.target as HTMLElement | null
      if (editor && t?.isContentEditable && !ghostActive.value && assistEnabled.value) {
        e.preventDefault()
        e.stopPropagation()
        editor.commands.insertOutlineNote()
      }
      return
    }
    // Tab 结构闸（先于一切状态机门禁）：AI 辅助开启且焦点在正文编辑器内时，
    // Tab 永远被消费，不走浏览器默认焦点导航——否则焦点顺序滑进副驾抽屉 tab 栏，
    // 写作流被打断（2026-08-24 实测复现：未激活/沉淀中/幽灵在屏时按 Tab，
    // 焦点跳到抽屉「打算」按钮）。焦点在编辑器外不碰（抽屉等控件键盘可达性不变）；
    // Shift+Tab 放行，给键盘党留主动退出编辑器的出口。
    if (e.key === 'Tab' && !e.shiftKey && assistEnabled.value) {
      const tabTarget = e.target as HTMLElement | null
      if (tabTarget?.isContentEditable) {
        e.preventDefault()
        e.stopPropagation()
        // 03 三键：Tab=正承诺（采纳）——幽灵在屏时转正为正文（书签开始跟踪，
        // 03 M1）；暂留段上有光标时回场转正。未上膛（流式/缓冲窗）只打断不采纳。
        if (ghostActive.value) {
          if (!ghostArmedGuard()) commitGhostFragment()
          return
        }
        if (ghostParked.value && parkedContainsCursor()) {
          adoptParkedGhost()
          return
        }
        if (!ghostActive.value) {
          // 卡片舱唯一入口（2026-09-09 用户拍板）：自动弹出全线退役
          // （SPARK_DOCK_AUTO_POPUP=false），Tab 恒**强制重算**唤醒——
          // force_refresh 跳过后端缓存命中，每次都是新鲜批次；注入的 summon
          // fn 内部先激活章节再取件（未激活章节按 Tab 也能唤醒，勿加
          // authoringCtx 门——2026-09-09 回归教训）；生成期间连按由
          // _summonInFlight 静默合并，等待期思考点亮；Esc 关舱退出
          _adaptiveSummonFn?.(true)
        }
        return
      }
    }
    // AI 辅助关闭（纯手写模式）：adaptive 分支全部不介入（Space 恢复普通空格、
    // Tab/Ctrl+Space/数字键/Ctrl+Enter 不拦截）。
    const adaptiveComposing = assistEnabled.value && adaptiveMode.value && authorLane.value === 'composing'
    const inAuthoringContext = ghostActive.value
      // NLE-ADF 3.0：adaptive composing 态——作者在正文编辑器里写，
      // Space（缝合/续写）/ Enter（Ctrl+沉淀）/ 数字（吸附）必须在捕获阶段拦截，
      // 否则 ProMirror 在 bubble 阶段先把 Space/Enter 插进文档，拦截失效。
      || adaptiveComposing
      // B5 静默修复（引导体系重构 2026-09-20）：走向舱开着=写作上下文——
      // 非 composing 态（如沉淀中）Esc/数字键也必须可达，否则按键死在舱上
      || beatDockVisible.value
    if (!inAuthoringContext) return
    const target = e.target as HTMLElement | null
    // 编辑器外的表单控件不拦（岔路面板自定义走向文本框等）
    if (target && !target.isContentEditable && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return

    // Esc：蒸发幽灵 > 丢弃暂留段（光标在内时） > 关走向卡舱 > 关 Dock > 清空吸附
    //（逐层退出 AI 临时元素）
    if (e.key === 'Escape') {
      if (ghostActive.value) {
        e.preventDefault()
        e.stopPropagation()
        evaporateGhost()
        return
      }
      if (ghostParked.value && parkedContainsCursor()) {
        e.preventDefault()
        e.stopPropagation()
        discardParkedGhost()  // 暂留最终丢弃=「看过了但没要」强信号，喂学着闭嘴
        return
      }
      if (beatDockVisible.value) {
        e.preventDefault()
        e.stopPropagation()
        hideBeatDock()
        return
      }
      if (sparkDockVisible.value) {
        e.preventDefault()
        e.stopPropagation()
        hideSparkDock()
        return
      }
      if (attachedParts.value.length) {
        e.preventDefault()
        e.stopPropagation()
        clearAttachedParts()
        return
      }
      return
    }
    // 数字键 1~4：走向卡舱打开时选定走向卡 → 触发 burst 连写
    // （超出卡数 = 末项「自由发挥」，card=null）
    if (beatDockVisible.value && /^Digit[1-4]$/.test(e.code)) {
      e.preventDefault()
      e.stopPropagation()
      const idx = Number(e.code.slice(5)) - 1
      const card = idx < beatCards.value.length ? beatCards.value[idx] : null
      hideBeatDock()
      if (adaptiveComposing) {
        _adaptiveBurstFn?.(card)
      } else if (!_beatDockDeadKeyHintShown) {
        // B5 静默修复：非写作态数字键此前关舱无稿零反馈——明说一次
        _beatDockDeadKeyHintShown = true
        useToast().showToast('走向卡先收起了——AI 此刻不在写作态，写几个字后再试', 'info')
      }
      return
    }
    // 数字键 1~4：Dock 打开时直开单镜头（第二冲程 2026-09-09：极速单镜头
    // 展开——选中即 50 字微缝合，同款 sticky+stash 收舱让位幽灵）；非创作态
    // （含幽灵在屏）退回吸附语义（多枚同缝 + Space 的既有流由鼠标点击可达）
    if (sparkDockVisible.value && /^Digit[1-4]$/.test(e.code)) {
      e.preventDefault()
      e.stopPropagation()
      const idx = Number(e.code.slice(5)) - 1
      const part = sparkParts.value[idx]
      if (part && adaptiveComposing && !ghostActive.value) {
        _adaptiveContinueFn?.('stitch', [
          { text: part.text, direction: part.direction, slot: part.source },
        ])
        setSparkSticky()
        stashSparkDock()
      } else {
        attachSparkPart(idx)
      }
      return
    }
    // ↑↓：Dock 打开时浏览高亮碎片（纯视觉；吸附仍数字键/鼠标）。
    // sticky 态 moveSparkSelection 返回 false → 不拦默认，让 ↑↓ 移光标。
    // ↓ 到末位再按 → 焦点切入自定义镜头输入框（第 5 槽位）——零自动焦点
    // 纪律下唯一的键盘入口（另一入口是直接点击）
    if (sparkDockVisible.value && (e.code === 'ArrowUp' || e.code === 'ArrowDown')) {
      if (e.code === 'ArrowDown' && sparkSelectedIndex.value >= sparkParts.value.length - 1) {
        e.preventDefault()
        e.stopPropagation()
        window.dispatchEvent(new CustomEvent('velluma:dock-focus-custom'))
        return
      }
      if (moveSparkSelection(e.code === 'ArrowUp' ? -1 : 1)) {
        e.preventDefault()
        e.stopPropagation()
      }
      return
    }
    // Enter：幽灵在屏 = 暂留（03 三键：零承诺——最易手滑的键映射到无害动作，
    // 幽灵停在原地光标下移新行；随时回来 Tab 转正 / Esc 丢弃）
    if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey && ghostActive.value) {
      e.preventDefault()
      e.stopPropagation()
      if (!ghostArmedGuard()) parkGhost()
      return
    }
    // Ctrl+Enter：锁死本拍（创作态/代笔裁决态）或沉淀当前段（adaptive composing 态）
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      // adaptive composing 态：触发沉淀（走 useAdaptiveAssist.settleCurrent）。
      // ghostStitching 态也走沉淀（行为保持：此前幽灵在屏时 Ctrl+Enter 同样可沉淀）
      const adaptiveSettleable = adaptiveComposing
        || (adaptiveMode.value && assistEnabled.value && authorLane.value === 'ghostStitching')
      if (adaptiveSettleable) {
        e.preventDefault()
        e.stopPropagation()
        _adaptiveSettleFn?.()
        return
      }
      e.preventDefault()
      e.stopPropagation()
      // B4 吞键修复（引导体系重构 2026-09-20）：不满足沉淀条件时此前静默吞键——
      // 作者按了没反应以为坏了；明说一次（仍吞键：作者意图是沉淀，不插换行）
      if (!_ctrlEnterHintShown) {
        _ctrlEnterHintShown = true
        useToast().showToast('沉淀要 AI 辅助开着、且本章写满 4 个字后才可用', 'info')
      }
      return
    }
    // Ctrl+Space：走向卡舱（adaptive composing 态的段落级连写入口）。
    // 注意：旧版中文输入法可能占用 Ctrl+Space 切换——若用户反馈冲突，备选改 Alt+J。
    if (e.code === 'Space' && (e.ctrlKey || e.metaKey)
      && adaptiveComposing
      && !ghostActive.value) {
      e.preventDefault()
      e.stopPropagation()
      showBeatDock()
      return
    }
    // Space（adaptive composing 态才介入；普通编辑永不拦截）：
    //   吸附栏有零件 = 缝合续写；否则顺句续写。
    // 旧步进/作者模式的 Space 分支（吸附缝合/空行代笔/裸补全）已随 BS-ADF / ADF
    // 归档移除（2026-08-29）；adaptive 是唯一写作路径。
    const spaceActive = !ghostActive.value && adaptiveComposing
    if (e.code === 'Space' && spaceActive) {
      const editor = chapterEditorHandle.value
      if (!editor) return
      if (attachedParts.value.length) {
        e.preventDefault()
        e.stopPropagation()
        _adaptiveContinueFn?.('stitch', attachedParts.value.map((p) => ({ text: p.text, direction: p.direction, slot: p.source })))
        // 缝合触发：清吸附意图 + 藏舱让位幽灵（2026-08-28 修复：此前 hideSparkDock
        // 直接退出舱、且 setSparkSticky 全工程零调用——「连续吸附多件缝合」从未生效，
        // 打一个字舱就永久消失，每件都要重新停顿 4s/Tab 唤醒。现改为 sticky+stash：
        // 视觉上藏（避免与幽灵草稿重叠），幽灵落定（Tab/Esc）后自动弹回，
        // 打字不再收舱——Esc 关舱仍是唯一退出 sticky 的手动出口）
        clearAttachedParts()
        setSparkSticky()
        stashSparkDock()
        return
      }
      const $fromAd = editor.state.selection.$from
      if ($fromAd.parent.textContent.trim() !== '') {
        e.preventDefault()
        e.stopPropagation()
        // 03 找回窗：Esc 蒸发后短窗内重按 Space 原样重现上一枚幽灵（不重新生成）
        if (tryReviveGhost()) return
        _adaptiveContinueFn?.('continue', [])
        // 顺句续写同样藏舱让位幽灵（2026-08-29 实测事故：此分支漏了
        // sticky+stash——幽灵流式插入触发编辑器活动，非 sticky 态走
        // hideSparkDock 连 sticky 一并清掉，Space 后侧栏零件直接蒸发，
        // 幽灵落定后的回弹钩子查 sticky=false 永不弹回；缝合分支 08-28
        // 修过，顺句分支漏网，同款语义补齐）
        setSparkSticky()
        stashSparkDock()
        return
      }
      return  // 空行 + 无零件：不拦截（adaptive 模式不召唤代笔，由作者主动）
    }
  }
  onMounted(() => window.addEventListener('keydown', _authoringKeyHandler, true))
  onUnmounted(() => {
    // 只摘键位监听：adaptive 在飞 SSE 的中止由 useAdaptiveAssist.detach 负责
    // （旧生成管线的 abortController 已随批次 2A 删除）。
    window.removeEventListener('keydown', _authoringKeyHandler, true)
  })

  return {
    error,
    // 章节绑定：进入章节时调（不再恢复旧会话快照）
    loadForChapter,
    // NLE-ADF 3.0 双轴状态机（自适应融合）
    authorLane,
    aiLane,
    adaptiveMode,
    chapterTargetWords,
    adaptiveSuggestions,
    planSuggestions,
    dynamicBeats,
    finishReport,
    settleResult,
    enterAdaptive,
    exitAdaptive,
    setAdaptiveContinue,
    setAdaptiveSettle,
    setAdaptiveFinish,
    triggerAdaptiveFinish,
    setAdaptiveBurst,
    setAdaptiveSummon,
    setAdaptiveAbort,
  }
}

