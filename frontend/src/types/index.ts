export type WorkKind = 'novel' | 'short_story'

export interface Book {
  id: string
  title: string
  /** novel=长篇分章；short_story=短篇单篇正文。缺省按长篇兼容旧数据。 */
  work_kind?: WorkKind
  genre: string
  core_motifs_taboos?: string
}

export interface ApiConfig {
  api_key: string
  base_url: string
  model: string
  reasoning_model?: string  // 高逻辑模型（用于 Scene Intent / Subconscious / Review）
  creative_model?: string   // 高创意模型（用于 Prose Draft），如未设置则使用 model
  proxy_enabled?: boolean
  proxy_url?: string
  // 默认模型的推理模式配置
  reasoning_enabled?: boolean
  reasoning_effort?: ReasoningEffortLevel
  reasoning_exclude?: boolean
  // 逻辑推理模型的推理模式配置
  reasoning_model_reasoning_enabled?: boolean
  reasoning_model_reasoning_effort?: ReasoningEffortLevel
  reasoning_model_reasoning_exclude?: boolean
  // 创意生成模型的推理模式配置
  creative_model_reasoning_enabled?: boolean
  creative_model_reasoning_effort?: ReasoningEffortLevel
  creative_model_reasoning_exclude?: boolean
}

export type PacingStyle = 'slow_burn' | 'balanced' | 'fast_paced'

// 推理模式努力程度类型
export type ReasoningEffortLevel = 'xhigh' | 'high' | 'medium' | 'low' | 'minimal' | 'none'

export interface Character {
  id: string
  name: string
  static_prompt: string
  dynamic_state: string
  dynamic_state_history?: Array<{ state: string; updated_at: string }>
  importance_level: number
}

export interface Chapter {
  id: string
  chapter_number: number
  chapter_name?: string
  title: string
  outline_text: string
  content_text: string
  draft_text?: string
  summary?: string
  tension_level: number
  pacing_style: PacingStyle
  status: string
  character_ids?: string[]
  chapter_assets_schema?: string
  creative_intents?: string[]
  chapter_goals?: string[]
  selected_plan_type?: string
  user_overrides?: Record<string, any>
  word_count?: number
  author_intent?: string
}

export interface Relationship {
  id?: string
  source_char_id: string
  target_char_id: string
  relation_type: string
  affinity_score: number
  interaction_prompt: string
}

export type InspirationIdeaType = 'plot_twist' | 'key_conflict' | 'new_hook' | 'smooth_narrative'

export interface InspirationIdea {
  idea_type: InspirationIdeaType
  title: string
  description: string
  impact: string
}

// ============================================================
// CP2.5 新增类型 - 文风体系
// ============================================================

// ---- 文风卡（StyleCard）----

export interface NegativeItem {
  word: string
  alternative?: string | null
  /** 禁令档位：warning=提醒（默认，仅提示与统计） / blocker=硬禁（检查命中即判不通过）；缺省按 warning 兜底 */
  severity?: 'warning' | 'blocker'
}

export interface StyleCard {
  id?: string
  book_id?: string
  chapter_id?: string | null
  positive_profile: Record<string, string>
  negative_list: NegativeItem[]
  dialogue_ratio_target?: number | null
  paragraph_rhythm?: string | null
  notes?: string | null
  /** 意图旋钮档位（S4）：{rhythm|register|density|warmth: 1-5}，缺键=自动档 */
  style_knobs?: Record<string, number> | null
  /** 画像字段锁：被锁字段不被「从样本提炼」覆盖 */
  locked_keys?: string[] | null
  created_at?: string
  updated_at?: string
}

export interface StyleExtractResponse {
  positive_profile: Record<string, string>
  negative_list: NegativeItem[]
  dialogue_ratio_target?: number | null
  paragraph_rhythm?: string | null
  degraded?: { reason: string; action: string; detail?: string } | null
}

// ---- 作者样本（AuthorSample）----

export type AuthorSampleSceneType = 'dialogue' | 'action' | 'lyrical' | 'suspense' | 'general'

export interface AuthorSample {
  id: string
  book_id: string
  chapter_id?: string | null
  scene_type: AuthorSampleSceneType
  content: string
  word_count: number
  source: string
  /** 时期标记：recent=近期（进语料聚合）/early=早期（仅存档） */
  era?: 'recent' | 'early' | string
  /** 收藏（检索兜底流优先——本书内优先） */
  favorite?: boolean
  /** 归属：book=仅本书（默认）/ global=我的笔迹库（全库可用；采纳幽灵样本禁入） */
  scope?: 'book' | 'global'
  created_at: string
}


// ---- 文风指纹（S1 测量层，docs/style-module-redesign.md §7.2）----

/** 单文本指纹（结构与 backend/services/style/fingerprint.py 对齐） */
export interface TextFingerprint {
  char_count: number
  word_count: number
  sentence_count: number
  sentence_len_mean: number
  sentence_len_median: number
  /** 句长起伏（变异系数 CV，与审计 RhythmAuditor 同口径；< 0.35 偏单调） */
  sentence_len_cv: number
  /** ≤5 字碎句占比（句数 <10 时为 0） */
  short_sentence_ratio: number
  sentence_len_histogram: {
    lte5: number
    '6_10': number
    '11_20': number
    '21_30': number
    gt30: number
  }
  /** 对话占比（与审计 DialogueAuditor 同口径） */
  dialogue_ratio: number
  paragraph_count: number
  paragraph_len_mean: number
  short_paragraph_ratio: number
  punctuation: {
    dash_per_1k: number
    ellipsis_per_1k: number
    exclaim_per_1k: number
    question_per_1k: number
  }
  /** 修辞密度（light 模式 / 章指纹为 null） */
  rhetoric: {
    metaphor_per_500: number
    micro_action_per_500: number
    transition_per_500: number
    ai_taste_score: number
  } | null
  /** 词汇丰富度（<30 词时 ttr/mattr 为 null；旧指纹无此键） */
  lexical?: {
    token_count: number
    ttr: number | null
    mattr: number | null
  } | null
  /** 词级重复密度（<50 词时 ratio 为 null；参考性指标不进门禁；旧指纹无此键） */
  repetition?: {
    bigram_repeat_ratio: number | null
    repeated_bigrams_top: [string, number][]
  } | null
}

export interface SampleFingerprint {
  sample_id: string
  fingerprint: TextFingerprint
}

export interface ChapterFingerprint {
  chapter_id: string
  chapter_number: number
  title: string | null
  fingerprint: TextFingerprint
}

export interface StyleFingerprint {
  corpus: TextFingerprint
  samples: SampleFingerprint[]
  sample_count: number
  /** 样本 <3 条，指纹仅供参考（诚实红线） */
  low_confidence: boolean
  chapters?: ChapterFingerprint[] | null
  reference: {
    cv_healthy: [number, number]
    dialogue_target: number | null
  }
  /** 台账化：各负面清单词在近 10 章正文的命中次数（含 0） */
  negative_hit_counts?: Record<string, number>
}

// ---- 文风收件箱 / 禁词扫描（S3 交互环）----

export type StyleInboxKind = 'negative_candidate' | 'sample_candidate'

export interface StyleInboxItem {
  id: string
  book_id: string
  kind: StyleInboxKind
  payload: {
    word?: string
    alternative?: string | null
    source_text?: string
    content?: string
    scene_type?: string
    [key: string]: unknown
  }
  status: 'pending' | 'confirmed' | 'dismissed'
  source: string
  created_at: string
}

export interface StyleScanOccurrence {
  offset: number
  context: string
}

export interface StyleScanHit {
  word: string
  alternative: string
  severity: string
  count: number
  occurrences: StyleScanOccurrence[]
}

export interface StyleScanResult {
  word_count: number
  hit_words: number
  total_hits: number
  hits: StyleScanHit[]
}

// ---- 写作规矩（质感契约按书覆盖，2026-09 白描封杀令收编批）----

export interface TextureRuleItem {
  key: string
  title: string
  enabled: boolean
}

export interface TextureContractItem {
  key: string
  title: string
  modes: string[]
  body: string
  is_default: boolean
  default_body: string
  /** 定制方式：''=默认 / rules=规矩开关 / body=整文编辑 */
  customized_via: string
  rules: TextureRuleItem[]
}

export interface TextureContractsResponse {
  contracts: TextureContractItem[]
}

// ---- 成本报告（CostReport，Phase 0 观测层）----

export interface CostReportStage {
  stage: string
  calls: number
  prompt_tokens: number
  completion_tokens: number
  thinking_tokens: number
  latency_ms_avg: number
  degraded_count: number
  model_slots: string[]
}

export interface CostReportTotals {
  calls: number
  prompt_tokens: number
  completion_tokens: number
  thinking_tokens: number
  total_tokens: number
  degraded_count: number
}

export interface CostReport {
  chapter_id: string
  run_id: string
  stages: CostReportStage[]
  totals: CostReportTotals
}

// ---- 质量报告（QualityReport，Phase 2 CP3.1a 双层审计）----

export interface FindingItem {
  severity: 'blocker' | 'warning' | 'info'
  category: 'timeline' | 'characterization' | 'worldview' | 'fact' | 'style'
  quote?: string | null
  offset?: [number, number] | null
  beat_id?: number | null
  detail: string
  suggestion?: string | null
}

export interface MetricsBlock {
  cliche_hits_per_1k?: number
  sentence_len_cv?: number
  dialogue_ratio?: number
  word_achieve_rate?: number
  red_line_violations?: number
  [key: string]: number | undefined
}

export interface DegradedInfo {
  reason: string
  action: string
  detail?: string
}

export interface QualityReport {
  id: string
  chapter_id: string
  run_id?: string | null
  metrics: MetricsBlock
  findings: FindingItem[]
  degraded?: DegradedInfo | null
  verdict?: 'pass' | 'pass_with_fixes' | 'fail' | 'unaudited' | null
  created_at: string
}


