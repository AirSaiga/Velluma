<script setup lang="ts">
/**
 * 审读页（V3.1 F5 实现，规格 §3 + §8；M5 改版为「导航＋中央详情」）。
 *
 * 三个面板：
 * - 成本（按章/按阶段 token，costReportApi）
 * - 质量（最近章节的质量报告，qualityReportApi）
 * - 用量（generation_runs 聚合观测面，usageApi）
 *
 * 时间范围筛选：F5 简化为"最近 N 章"。
 */
import { ref, computed, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../../../components/Icon.vue'
import { useAppStore } from '../../app/useAppStore'
import { costReportApi, qualityReportApi, styleApi } from '../../../services/api/domain'
import { reviewApi } from '../../../services/api/domain/review.api'
import { usageApi } from '../../../services/api/domain/usage.api'
import type { BookUsage, ChapterUsage } from '../../../services/api/domain/usage.api'
import { buildTrendChart, formatCost, groupStagesByLane, stageBarPercent } from '../usageChart'
import PriceSettingsModal from '../presentation/PriceSettingsModal.vue'
import { useToast } from '../../../composables/useToast'
import { useConfirmDialog } from '../../../composables/useConfirmDialog'
import type { CostReport, QualityReport, FindingItem } from '../../../types'

const route = useRoute()
const router = useRouter()
const store = useAppStore()
const sortedChapters = store.sortedChapters

const bookIdFromRoute = computed(() => (route.params.bookId as string) || null)
watch(
  bookIdFromRoute,
  (newBookId) => {
    if (newBookId && newBookId !== store.currentBookId.value) {
      store.selectBook(newBookId)
    }
  },
  { immediate: true }
)

const loading = ref(false)
const error = ref<string | null>(null)
// 05 埋点瘦身（2026-09-18）：协作镜像面板（四采纳率卡/逐章分布/COLLAB_KIND_LABELS）
// 已拆；本面板只剩「用量」——generation_runs 聚合的观测面（不属于埋点，保留）。
type PanelKey = 'cost' | 'quality' | 'usage'
const activePanel = ref<PanelKey>('cost')

const costReports = ref<{ chapterId: string; chapterNumber: number; report: CostReport | null }[]>([])
const qualityReports = ref<{ chapterId: string; chapterNumber: number; report: QualityReport | null }[]>([])

// ===== B3 · 用量可见（generation_runs 聚合，独立于协作埋点数据源）=====
const chapterUsage = ref<ChapterUsage | null>(null)
const bookUsage = ref<BookUsage | null>(null)
/** 「最近一章」消耗对应的章节号（标签展示用） */
const usageChapterNumber = ref<number | null>(null)
/** 「最近一章」消耗对应的章节 id（清空台账按钮的作用对象） */
const usageChapterId = ref<string | null>(null)

async function loadAll() {
  const bid = bookIdFromRoute.value
  if (!bid) return
  loading.value = true
  error.value = null
  try {
    // 同步当前书的章节。切书竞态修复（2026-09-04 审计）：selectBook 同步改
    // currentBookId、章节列表异步加载——旧判据「currentBookId 不一致」在
    // loadAll 执行时恒 false，读到的是上一本书的章节（成本/质量/协作三面板
    // 按错误章号集合拉报告）。改为无条件补拉并 await（与 StyleView 按书取数
    // 同哲学；store.load 自身幂等）。
    if (bookIdFromRoute.value) {
      await store.loadCurrentBookData()
    }
    const chaps = sortedChapters.value.slice(-10) // 最近 10 章
    const latestChap = chaps.length ? chaps[chaps.length - 1] : null
    const [costs, qualities, chapUsage, bkUsage] = await Promise.all([
      Promise.all(
        chaps.map(async (c) => {
          try {
            const r = await costReportApi.get(c.id)
            return { chapterId: c.id, chapterNumber: c.chapter_number, report: r }
          } catch {
            return { chapterId: c.id, chapterNumber: c.chapter_number, report: null }
          }
        })
      ),
      Promise.all(
        chaps.map(async (c) => {
          try {
            const r = await qualityReportApi.get(c.id)
            return { chapterId: c.id, chapterNumber: c.chapter_number, report: r }
          } catch {
            return { chapterId: c.id, chapterNumber: c.chapter_number, report: null }
          }
        })
      ),
      // B3：最近一章 + 本书消耗（零值结构也是有效响应；失败降级 null 由模板空态兜底）
      latestChap
        ? usageApi.getChapterUsage(latestChap.id).catch(() => null)
        : Promise.resolve(null),
      usageApi.getBookUsage(bookIdFromRoute.value).catch(() => null),
    ])
    // 过期守卫（2026-09-04 切书竞态修复）：await 期间已切书 → 本轮结果整体丢弃
    if (bookIdFromRoute.value !== bid) return
    costReports.value = costs
    qualityReports.value = qualities
    chapterUsage.value = chapUsage
    bookUsage.value = bkUsage
    usageChapterNumber.value = latestChap?.chapter_number ?? null
    usageChapterId.value = latestChap?.id ?? null
  } catch (e: any) {
    error.value = e.message
  } finally {
    if (bookIdFromRoute.value === bid) loading.value = false
  }
}

onMounted(loadAll)
watch(bookIdFromRoute, loadAll)

const totalTokens = computed(() =>
  costReports.value.reduce((sum, r) => sum + (r.report?.totals?.total_tokens || 0), 0)
)

const totalCost = computed(() =>
  costReports.value.reduce((sum, r) => sum + (r.report?.totals?.calls || 0), 0)
)


function backToLibrary() {
  router.push({ name: 'library' })
}

// ===== B3 · 用量可见 computed（本书汇总 + 按日趋势几何）=====
const usageHasData = computed(() => (bookUsage.value?.totals?.calls || 0) > 0)
/** AI 消耗卡分组（真实调用流程：感知→续写→沉淀完稿→自动阅读；组内条形归一） */
const usageLaneGroups = computed(() =>
  groupStagesByLane(
    bookUsage.value?.by_stage || [],
    bookUsage.value?.by_lane || [],
    bookUsage.value?.totals?.total_tokens || 0,
  ),
)
const usageTrend = computed(() => buildTrendChart(bookUsage.value?.by_date || []))

/** 价目弹窗（成本核算 2026-09-11）：保存后刷新用量，金额立即上屏 */
const showPriceModal = ref(false)
const usageUnpriced = computed(() => bookUsage.value?.totals?.unpriced_tokens || 0)
function onPricesSaved() {
  loadAll()
}

// ===== 清空本章用量台账（测试用，2026-09-11；走全局 ConfirmDialog 确认）=====
const { show: showConfirm } = useConfirmDialog()
const clearingUsage = ref(false)
const chapterUsageEmpty = computed(() => (chapterUsage.value?.totals?.calls || 0) === 0)

async function resetLatestChapterUsage() {
  const chId = usageChapterId.value
  if (!chId || clearingUsage.value || chapterUsageEmpty.value) return
  const ok = await showConfirm({
    title: '清空本章用量',
    message: `确定要清空第 ${usageChapterNumber.value ?? '?'} 章的 AI 用量台账吗？本章的 token、调用与成本记录将归零，方便重新测试。`,
    warning: '正文与世界数据不受影响；记录删除后不可恢复',
    confirmText: '清空',
  })
  if (!ok) return
  clearingUsage.value = true
  try {
    const r = await usageApi.resetChapterUsage(chId)
    showToast(`已清空第 ${usageChapterNumber.value ?? '?'} 章 ${r.deleted} 条用量记录`, 'success')
    await loadAll()
  } catch (e: any) {
    showToast('清空失败：' + (e?.message || '未知错误'), 'error')
  } finally {
    clearingUsage.value = false
  }
}

function formatTokens(n: number): string {
  if (n > 1000) return (n / 1000).toFixed(1) + 'k'
  return String(n)
}

// 质量报告重跑（POST /quality-report/rerun，后端双层审计）
const { showToast } = useToast()

/** 抓虫回流（补全批，设计稿 §6.4）：从审计报告的陈词命中提取高频短语 → 文风收件箱候选。
 *  解析 ClichéAuditor 的「高频项：词×N、词×N」格式；候选过目才生效（红线）。 */
async function collectClicheCandidates(qr: { chapterId: string; chapterNumber: number; report: QualityReport | null }) {
  const bookId = bookIdFromRoute.value
  if (!bookId || !qr.report?.findings?.length) return
  const styleFindings = qr.report.findings.filter(
    (f: FindingItem) => f.category === 'style' && f.detail?.includes('高频项：'),
  )
  const phrases: string[] = []
  for (const f of styleFindings) {
    const m = f.detail.match(/高频项：(.+)$/)
    if (!m) continue
    for (const part of m[1].split('、')) {
      const word = part.replace(/×\d+$/, '').trim()
      if (word && word.length >= 2 && !phrases.includes(word)) phrases.push(word)
    }
  }
  if (phrases.length === 0) {
    showToast('这章的检查报告里没有可提取的陈词命中', 'info')
    return
  }
  try {
    for (const word of phrases.slice(0, 5)) {
      await styleApi.addInboxItem(
        bookId, 'negative_candidate',
        { word, source_text: `第${qr.chapterNumber}章检查命中` },
        'audit',
      )
    }
    styleApi.logStyleEvent(bookId, 'audit_collect')
    showToast(`已把 ${Math.min(phrases.length, 5)} 个陈词投进文风收件箱——去文风页过目`, 'success')
  } catch (e: any) {
    showToast('投递失败: ' + (e?.message || ''), 'error')
  }
}
const rerunningIds = ref<Set<string>>(new Set())

async function rerunQuality(chapterId: string) {
  if (rerunningIds.value.has(chapterId)) return
  rerunningIds.value.add(chapterId)
  try {
    const report = await reviewApi.rerunQualityReport(chapterId)
    const item = qualityReports.value.find((r) => r.chapterId === chapterId)
    if (item) {
      item.report = report
    } else {
      const chap = sortedChapters.value.find((c) => c.id === chapterId)
      qualityReports.value.push({ chapterId, chapterNumber: chap?.chapter_number ?? 0, report })
    }
    showToast('质量检查已完成', 'success')
  } catch (e: any) {
    showToast(`质量检查失败：${e?.message || '未知错误'}`, 'error')
  } finally {
    rerunningIds.value.delete(chapterId)
  }
}
</script>

<template>
  <div class="insights-view">
    <header class="insights-header">
      <div class="header-left">
        <button class="icon-btn icon-btn-instrument" @click="backToLibrary" title="返回案头" aria-label="返回案头">
          <Icon name="arrow-left" :size="16" />
        </button>
        <div>
          <h1 class="page-title">审读</h1>
          <p class="page-subtitle">{{ store.currentBook.value?.title || '' }} · 最近 {{ costReports.length }} 章</p>
        </div>
      </div>
      <button class="btn-secondary btn-ghost" @click="loadAll" :disabled="loading">
        <Icon name="arrow-path" :size="14" :class="{ spin: loading }" />
        <span>刷新</span>
      </button>
    </header>

    <!-- Studio 报告工作区：摘要条 + 顶部面板切换（全宽，无侧栏） -->
    <div class="report-shell">
      <div class="report-top">
        <p class="summary-line">
          近 {{ costReports.length }} 章 · <span class="tnum">{{ formatTokens(totalTokens) }}</span> token · <span class="tnum">{{ totalCost }}</span> 次调用
        </p>
        <nav class="panel-tabs" aria-label="审读面板">
          <button
            v-for="p in [
              { k: 'cost', l: '成本' },
              { k: 'quality', l: '质量' },
              { k: 'usage', l: '用量' },
            ]"
            :key="p.k"
            class="panel-tab"
            :class="{ selected: activePanel === p.k }"
            :aria-current="activePanel === p.k ? 'true' : undefined"
            @click="activePanel = p.k as PanelKey"
          >{{ p.l }}</button>
        </nav>
      </div>

      <div class="report-workspace">
        <div v-if="loading" class="loading">加载中…</div>
        <div v-else-if="error" class="error">{{ error }}</div>

    <!-- 成本面板：全宽报告表（表头 + 逐章行） -->
    <section v-else-if="activePanel === 'cost'" :key="'cost'" class="data-panel panel-fade" aria-label="成本报告">
      <div v-if="costReports.every((r) => !r.report)" class="empty">
        <p>暂无用量数据。生成章节后，AI 的消耗会在此汇总。</p>
      </div>
      <div v-else class="report-table">
        <div class="report-thead report-thead--cost" aria-hidden="true">
          <span class="col-chapter">章</span>
          <span class="col-tokens">token</span>
          <span class="col-stages">阶段构成</span>
        </div>
        <div v-for="cr in costReports.filter((r) => r.report)" :key="cr.chapterId" class="report-row cost-item">
          <span class="col-chapter cost-chapter">第 {{ cr.chapterNumber }} 章</span>
          <span class="col-tokens cost-total tnum">{{ formatTokens(cr.report?.totals?.total_tokens || 0) }}</span>
          <div class="col-stages stage-bars">
            <div
              v-for="stage in cr.report?.stages || []"
              :key="stage.stage"
              class="stage-bar"
              :title="`${stage.stage}: ${stage.calls} 次, ${formatTokens((stage.prompt_tokens || 0) + (stage.completion_tokens || 0))} token`"
            >
              <span class="stage-name">{{ stage.stage.split('.').pop() }}</span>
              <span class="stage-calls">{{ stage.calls }}×</span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 质量面板：全宽报告表（章 / 结论 / 指标 / 发现与操作） -->
    <section v-else-if="activePanel === 'quality'" :key="'quality'" class="data-panel panel-fade" aria-label="质量报告">
      <div v-if="qualityReports.length === 0" class="empty">
        <p>暂无章节数据。</p>
      </div>
      <div v-else class="report-table">
        <div class="report-thead report-thead--quality" aria-hidden="true">
          <span class="col-chapter">章</span>
          <span class="col-verdict">结论</span>
          <span class="col-q-body">指标与发现</span>
          <span class="col-q-actions">操作</span>
        </div>
        <article v-for="qr in qualityReports" :key="qr.chapterId" class="report-row quality-item">
          <span class="col-chapter quality-chapter">第 {{ qr.chapterNumber }} 章</span>
          <span class="col-verdict">
            <span v-if="qr.report?.verdict" class="quality-verdict" :class="qr.report?.verdict">{{ qr.report?.verdict }}</span>
            <span v-else class="quality-verdict unaudited">未检</span>
          </span>
          <div class="col-q-body">
            <template v-if="qr.report">
              <div v-if="qr.report?.metrics" class="quality-metrics">
                <div v-for="(v, k) in (qr.report.metrics as Record<string, any>)" :key="k" class="metric-pair">
                  <span class="metric-key">{{ k }}</span>
                  <span class="metric-val">{{ typeof v === 'number' ? v.toFixed(2) : v }}</span>
                </div>
              </div>
              <p v-if="qr.report?.findings?.length" class="findings-count">
                {{ qr.report.findings.length }} 条审校发现
              </p>
              <p v-else class="no-report">无发现</p>
              <!-- 抓虫回流（补全批）：陈词命中 → 文风收件箱候选（过目才生效） -->
              <button
                v-if="qr.report?.findings?.some((f: FindingItem) => f.category === 'style' && f.detail?.includes('禁词/AI 腔命中'))"
                class="collect-btn"
                @click="collectClicheCandidates(qr)"
              >＋ 收入负面清单（候选）</button>
            </template>
            <p v-else class="no-report">尚无质量报告。</p>
          </div>
          <div class="col-q-actions">
            <button
              class="rerun-btn btn-ghost btn-ghost--xs"
              :disabled="rerunningIds.has(qr.chapterId)"
              :title="qr.report ? '基于当前正文重新做一遍质量检查' : '本章尚无质量报告，点击做首次检查'"
              @click="rerunQuality(qr.chapterId)"
            >
              <Icon name="arrow-path" :size="12" :class="{ spin: rerunningIds.has(qr.chapterId) }" />
              <span>{{ rerunningIds.has(qr.chapterId) ? '检查中…' : qr.report ? '重新检查' : '立即检查' }}</span>
            </button>
          </div>
        </article>
      </div>
    </section>

    <!-- 用量面板（B3 · generation_runs 聚合观测面；全宽工作区：汇总头 + 台账表 + 趋势） -->
    <section v-else-if="activePanel === 'usage'" :key="'usage'" class="data-panel panel-fade" aria-label="用量报告">
      <div v-if="usageHasData" class="usage-workspace">
        <div class="usage-block">
          <header class="usage-block-head">
            <h2 class="usage-block-title">AI 消耗 · 本书</h2>
            <span class="usage-block-total tnum">
              {{ formatTokens(bookUsage?.totals?.total_tokens || 0) }} token · {{ bookUsage?.totals?.calls || 0 }} 次调用<template v-if="(bookUsage?.totals?.cost || 0) > 0"> · {{ formatCost(bookUsage?.totals?.cost || 0) }}</template>
            </span>
            <button class="price-btn" title="按各厂商公布页填写模型价格（元/百万 token），金额立即生效" @click="showPriceModal = true">价格</button>
          </header>
          <div class="usage-cells">
            <div class="usage-cell">
              <span class="usage-num">{{ formatTokens(bookUsage?.totals?.total_tokens || 0) }}</span>
              <span class="usage-cap">本书 token</span>
            </div>
            <div class="usage-cell">
              <span class="usage-num">{{ chapterUsage?.totals?.calls ?? 0 }}</span>
              <span class="usage-cap">{{ usageChapterNumber ? `第 ${usageChapterNumber} 章调用` : '最近一章调用' }}</span>
            </div>
            <div class="usage-cell">
              <span class="usage-num">{{ formatTokens(chapterUsage?.totals?.total_tokens || 0) }}</span>
              <span class="usage-cap">最近一章 token</span>
            </div>
          </div>
          <!-- 台账表：环节 / 占比条 / 调用与 token（表头 + 分组行） -->
          <div class="report-table usage-table">
            <div class="report-thead report-thead--usage" aria-hidden="true">
              <span class="col-stage">环节</span>
              <span class="col-bar">占比</span>
              <span class="col-val">调用 · token</span>
            </div>
            <template v-for="g in usageLaneGroups" :key="g.lane">
              <div class="usage-lane-head">
                <span class="usage-lane-name">{{ g.label }}</span>
                <span class="usage-lane-total">
                  {{ formatTokens(g.totalTokens) }} token · {{ g.share }}%<template v-if="g.cost > 0"> · {{ formatCost(g.cost) }}</template>
                </span>
              </div>
              <div
                v-for="s in g.rows"
                :key="s.stage"
                class="report-row usage-stage-row"
                :title="`${s.label}（${s.stage}）：${s.calls} 次 · ${formatTokens(s.total_tokens)} token`"
              >
                <span class="col-stage usage-stage-label">{{ s.label }}</span>
                <span class="col-bar usage-bar-track"><span class="usage-bar" :style="{ width: stageBarPercent(s.total_tokens, g.rowMax) }" /></span>
                <span class="col-val usage-stage-val">{{ s.calls }}× · {{ formatTokens(s.total_tokens) }}</span>
              </div>
            </template>
          </div>
          <!-- 未计价提示（不冒充零成本）：模型清单与块头「价格」入口 -->
          <p v-if="usageUnpriced > 0" class="usage-unpriced">
            另有 {{ formatTokens(usageUnpriced) }} token 未计价（
            {{ (bookUsage?.by_model || []).filter((m) => !m.priced && m.total_tokens > 0).map((m) => m.model).join('、') || '部分模型' }}
            未配价格），可点上方「价格」补齐。
          </p>
          <div class="usage-card-footer">
            <span class="usage-test-label">测试操作</span>
            <button
              class="usage-clear-btn btn-ghost btn-ghost--xs"
              :disabled="clearingUsage || chapterUsageEmpty"
              :title="chapterUsageEmpty
                ? '最近一章没有用量记录'
                : `清空第 ${usageChapterNumber ?? '?'} 章的用量台账（token/调用/成本归零，方便测试）——正文与世界数据不受影响`"
              @click="resetLatestChapterUsage"
            >
              <Icon name="arrow-path" :size="12" :class="{ spin: clearingUsage }" />
              <span>{{ clearingUsage ? '清空中…' : `清空第 ${usageChapterNumber ?? '?'} 章用量` }}</span>
            </button>
          </div>
        </div>
        <div class="usage-block">
          <header class="usage-block-head">
            <h2 class="usage-block-title">按日趋势</h2>
            <span class="usage-block-total tnum">近 {{ usageTrend.bars.length }} 天 · 峰值 {{ formatTokens(usageTrend.maxTotal) }} token/日</span>
          </header>
          <svg
            :viewBox="`0 0 ${usageTrend.width} ${usageTrend.height}`"
            class="usage-trend-svg"
            role="img"
            aria-label="AI 消耗按日趋势"
          >
            <line
              :x1="0" :y1="usageTrend.height - 14"
              :x2="usageTrend.width" :y2="usageTrend.height - 14"
              class="usage-trend-axis"
            />
            <rect
              v-for="b in usageTrend.bars"
              :key="b.date"
              :x="b.x" :y="b.y" :width="b.w" :height="b.h" rx="1"
              class="usage-trend-bar"
            >
              <title>{{ b.date }}：{{ b.calls }} 次 · {{ b.totalTokens }} token</title>
            </rect>
          </svg>
          <div class="usage-trend-labels">
            <span>{{ usageTrend.firstLabel }}</span>
            <span>{{ usageTrend.lastLabel }}</span>
          </div>
        </div>
      </div>
      <div v-else class="empty usage-empty">
        <p>AI 消耗：暂无记录。用 AI 辅助写作（写作中感知、Space 续写、沉淀与完稿体检、系统自己去读）后，这里会照出每章与每日的用量。</p>
      </div>
    </section>
      </div>
    </div>

    <!-- 模型价目表编辑（成本核算 2026-09-11） -->
    <PriceSettingsModal
      v-if="showPriceModal"
      :models="bookUsage?.by_model || []"
      @close="showPriceModal = false"
      @saved="onPricesSaved"
    />
  </div>
</template>

<style scoped>
/* ============================================================
 * Studio 审读报告壳：环境光桌面 + 分段切换 + 近实色报告工作区。
 * 保留表格扫描效率，以弱边、圆角和柔影建立层级；颜色全走 token。
 * ============================================================ */
.insights-view {
  height: 100%;
  overflow-y: auto;
  background: var(--surface-desk);
  padding: var(--space-6) var(--space-8);
}

.insights-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  max-width: 88rem;
  margin: 0 auto var(--space-4);
  padding-bottom: var(--space-2);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.page-title {
  font-family: var(--font-heading);
  font-size: var(--text-xl);
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
  line-height: 1.2;
}

.page-subtitle {
  font-size: 0.75rem;
  color: var(--text-muted);
  margin: 0.375rem 0 0;
  letter-spacing: 0.02em;
  font-variant-numeric: tabular-nums;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.75rem;
  height: 1.75rem;
  border-radius: var(--radius-xs);
  color: var(--text-secondary);
  cursor: pointer;
}
.icon-btn:hover {
  background: var(--state-hover);
}

.spin {
  animation: spin 1.2s linear infinite;
}
@keyframes spin {
  to { transform: rotate(360deg); }
}

/* ---- 顶部：摘要条 + 面板切换（全宽，同一行/可换行） ---- */
.report-shell {
  max-width: 88rem;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.report-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  flex-wrap: wrap;
}
.summary-line {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
  letter-spacing: 0.02em;
  font-variant-numeric: tabular-nums;
}
.summary-line .tnum {
  color: var(--text-secondary);
}

/* 分段式面板切换：凹槽轨道 + 近实色选中 thumb */
.panel-tabs {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
  box-shadow: var(--well-inset);
}
.panel-tab {
  min-height: var(--control-h-sm);
  padding: 0 var(--space-4);
  font-size: var(--text-sm);
  letter-spacing: 0.04em;
  background: transparent;
  border: none;
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  cursor: pointer;
  transition: background-color var(--dur-1) var(--ease-out), color var(--dur-1) var(--ease-out), box-shadow var(--dur-1) var(--ease-out);
}
.panel-tab:hover {
  color: var(--text-primary);
  background: var(--state-hover);
}
.panel-tab:focus-visible {
  outline: none;
  box-shadow: var(--ring-soft);
}
.panel-tab.selected {
  color: var(--accent-600, var(--accent-500));
  font-weight: 600;
  background: var(--surface-card);
  box-shadow: var(--shadow-sm);
}

/* ---- 全宽报告工作区：近实色阅读面 + 弱边柔影 ---- */
.report-workspace {
  min-height: 20rem;
  padding: var(--space-4);
  background: var(--surface-card);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}

/* 面板切换 120–180ms 淡入（只动 opacity，减少动效） */
.panel-fade {
  animation: panelFade 150ms ease-out;
}
@keyframes panelFade {
  from { opacity: 0; }
  to { opacity: 1; }
}
@media (prefers-reduced-motion: reduce) {
  .panel-fade { animation: none; }
  .spin { animation: none; }
}

.loading,
.error,
.empty {
  padding: 3rem 2rem;
  text-align: center;
  color: var(--text-muted);
  font-size: 0.875rem;
  letter-spacing: 0.02em;
}

/* 空态统一：轻量凹槽，不再用虚线框制造噪音 */
.empty {
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
  background: var(--surface-well);
}
.empty p { margin: 0; }

/* ---- 报告表：表头行 + 数据行同构网格（细线分行，无斑马底） ---- */
.report-table {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.report-thead {
  display: grid;
  gap: var(--space-3);
  padding: 0 var(--space-2) var(--space-2);
  border-bottom: 1px solid var(--line-faint);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-eyebrow);
  color: var(--text-muted);
}
.report-row {
  display: grid;
  gap: var(--space-3);
  align-items: start;
  padding: var(--space-3) var(--space-2);
  border-bottom: 1px solid var(--line-faint);
  border-radius: var(--radius-sm);
  min-width: 0;
  transition: background-color var(--dur-1) var(--ease-out);
}
.report-row:hover {
  background: color-mix(in srgb, var(--accent-400) 4%, transparent);
}
.report-row:last-child {
  border-bottom: none;
}

/* 成本表列（表头与数据行同构） */
.report-thead--cost,
.report-table:not(.usage-table) .cost-item {
  grid-template-columns: 6rem 6rem minmax(0, 1fr);
}
.col-stages { min-width: 0; }

/* 质量表列 */
.report-thead--quality,
.report-table .quality-item {
  grid-template-columns: 6rem 7rem minmax(0, 1fr) auto;
}
.col-q-body { min-width: 0; }
.col-q-actions { justify-self: end; }

/* 用量表列 */
.report-thead--usage,
.usage-table .report-row {
  grid-template-columns: minmax(6rem, 9rem) minmax(2rem, 1fr) auto;
}

.cost-chapter,
.quality-chapter {
  font-family: var(--font-heading);
  font-size: 0.875rem;
  font-weight: 600;
  letter-spacing: 0.03em;
  color: var(--text-primary);
  white-space: nowrap;
}

.cost-total {
  font-size: 0.75rem;
  color: var(--accent-600, var(--accent-500));
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}

.price-btn {
  padding: 0.125rem 0.5rem;
  font-size: var(--text-xs);
  background: transparent;
  color: var(--text-muted);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-xs);
  cursor: pointer;
}

.price-btn:hover {
  color: var(--text-primary);
  background: var(--state-hover);
}

.usage-unpriced {
  margin: 0.75rem 0 0;
  font-size: var(--text-xs);
  line-height: 1.5;
  color: var(--text-muted);
  overflow-wrap: anywhere; /* 长模型名列表不撑破容器 */
}

.usage-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 0.875rem;
  padding-top: 0.625rem;
  border-top: 1px solid var(--line-faint);
}
.usage-test-label { color: var(--text-muted); font-size: var(--text-xs); }

.usage-clear-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.1875rem 0.5rem;
  font-size: var(--text-xs);
  color: var(--text-muted);
  border-radius: var(--radius-xs);
  cursor: pointer;
}

.usage-clear-btn:hover:not(:disabled) {
  color: var(--danger);
  border-color: var(--danger);
  background: transparent;
}

.usage-clear-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.stage-bars {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  min-width: 0;
}

.stage-bar {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.1875rem 0.4375rem;
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-pill);
  font-size: var(--text-xs);
}

.stage-name {
  color: var(--text-secondary);
}

.stage-calls {
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

/* ===== B3 · 用量可见：全宽工作区（汇总块 + 台账表 + 趋势块） ===== */
.usage-workspace {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}
.usage-block {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  padding: var(--space-3);
  background: var(--surface-panel);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-lg);
}
.usage-block-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-bottom: var(--space-2);
  border-bottom: 1px solid var(--line-faint);
}
.usage-block-title {
  margin: 0;
  font-family: var(--font-heading);
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--text-primary);
}
.usage-block-total {
  margin-left: auto;
  font-size: var(--text-xs);
  color: var(--accent-600, var(--accent-500));
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}
.usage-block-head .price-btn { margin-left: 0; }

.usage-cells {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.5rem;
}

.usage-cell {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  padding: 0.625rem 0.75rem;
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  border-radius: var(--radius-md);
}

.usage-num {
  font-family: var(--font-heading);
  font-size: 1.25rem;
  font-weight: 600;
  color: var(--text-primary); /* 墨色大数——accent 只留给合计与图表（克制用色） */
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.usage-cap {
  font-size: var(--text-xs);
  color: var(--text-muted);
  letter-spacing: 0.02em;
}

/* 台账表里的分组头（lane） */
.usage-lane-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.5rem;
  padding: var(--space-2) var(--space-2) 0.25rem;
}

.usage-lane-name {
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--text-secondary);
}

.usage-lane-total {
  font-size: var(--text-xs);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.usage-stage-label {
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-xs);
}

.usage-bar-track {
  display: block;
  height: 0.375rem;
  background: var(--surface-well);
  border-radius: var(--radius-xs);
  overflow: hidden;
}

.usage-bar {
  display: block;
  height: 100%;
  background: var(--accent-500);
  border-radius: inherit;
  opacity: 0.75;
}

.usage-stage-val {
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  font-size: var(--text-xs);
}

.usage-trend-svg {
  display: block;
  width: 100%;
  height: 6rem;
}

.usage-trend-axis {
  stroke: var(--line);
  stroke-width: 1;
}

.usage-trend-bar {
  fill: var(--accent-500);
  opacity: 0.8;
}

.usage-trend-labels {
  display: flex;
  justify-content: space-between;
  font-size: var(--text-xs);
  color: var(--text-muted);
  margin-top: 0.25rem;
}

.usage-empty {
  max-width: 40rem;
  margin: 0 auto;
  padding: 1.5rem 0.75rem;
  font-size: 0.75rem;
  line-height: 1.7;
  color: var(--text-muted);
  text-align: center;
}

.quality-verdict {
  font-size: var(--text-xs);
  font-weight: 600;
  padding: 0.125rem 0.5rem;
  border-radius: var(--radius-pill);
  background: var(--surface-well);
  border: 1px solid var(--line-faint);
  color: var(--text-secondary);
}
.quality-verdict.pass { background: color-mix(in srgb, var(--ok) 12%, transparent); color: var(--ok); border-color: color-mix(in srgb, var(--ok) 30%, transparent); }
.quality-verdict.pass_with_fixes { background: color-mix(in srgb, var(--warn) 12%, transparent); color: var(--warn); border-color: color-mix(in srgb, var(--warn) 30%, transparent); }
.quality-verdict.fail { background: color-mix(in srgb, var(--danger) 12%, transparent); color: var(--danger); border-color: color-mix(in srgb, var(--danger) 30%, transparent); }
.quality-verdict.unaudited { background: var(--surface-well); color: var(--text-muted); }

.quality-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 0.375rem;
}

.metric-pair {
  display: flex;
  justify-content: space-between;
  font-size: var(--text-xs);
  padding: 0.1875rem 0;
  border-bottom: 1px solid var(--line-faint);
}

.metric-key {
  color: var(--text-muted);
}

.metric-val {
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}

.findings-count {
  margin: 0.5rem 0 0;
  font-size: var(--text-xs);
  color: var(--warn);
}

.collect-btn {
  margin-top: 0.375rem;
  padding: 0.25rem 0.625rem;
  font-size: var(--text-xs);
  color: var(--warn);
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--warn) 30%, transparent);
  border-radius: var(--radius-pill);
  cursor: pointer;
}

.collect-btn:hover {
  background: var(--warn-bg);
}

.rerun-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.125rem 0.5rem;
  font-size: var(--text-xs);
  color: var(--text-secondary);
  border-radius: var(--radius-xs);
  cursor: pointer;
}
.rerun-btn:hover:not(:disabled) {
  background: var(--state-hover);
  color: var(--text-primary);
}
.rerun-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.no-report {
  margin: 0;
  font-size: var(--text-xs);
  color: var(--text-muted);
}

/* 窄屏（<720px）：报告表列降级——正文列换行、操作列落底 */
@media (max-width: 720px) {
  .report-table .quality-item {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .report-table .quality-item .col-chapter,
  .report-table .quality-item .col-verdict {
    grid-column: 1;
  }
  .report-table .quality-item .col-q-body {
    grid-column: 1 / -1;
    grid-row: 2;
  }
  .report-table .quality-item .col-q-actions {
    grid-column: 2;
    grid-row: 1;
    align-self: center;
  }
  .report-table:not(.usage-table) .cost-item {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .report-table:not(.usage-table) .cost-item .col-stages {
    grid-column: 1 / -1;
    grid-row: 2;
  }
  .usage-cells {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
