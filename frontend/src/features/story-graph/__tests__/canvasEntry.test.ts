/**
 * 故事画布入口静态契约（接线对拍，不渲染组件）：
 * - 路由 /canvas 挂在写作 railKey（不新增第七个工作区），/workspace 深链不动；
 * - 案头只有一个「新建作品」入口，统一经创建页选择类型并进真实画布；
 * - 稿纸有「故事画布」入口，离开前冲刷稿纸保存；旧失败保存重试受过期守卫；
 * - 稿纸注册 SceneBlock 扩展且粘贴剥场景标识；新建故事失败可见。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = resolve(__dirname, '../../..')
const src = (p: string) => readFileSync(resolve(root, p), 'utf-8')

describe('故事画布入口契约', () => {
  it('路由：canvas 挂写作 railKey；workspace 深链不动；统一创建页保留', () => {
    const router = src('router/index.ts')
    expect(router).toContain("path: '/canvas/:bookId/:chapterId?'")
    expect(router).toMatch(/name: 'canvas'[\s\S]*?meta: \{ title: '故事画布', rail: true, railKey: 'workspace' \}/)
    expect(router).toContain("path: '/workspace/:bookId/:chapterId?'")
    expect(router).toContain("name: 'story-create'")
    expect(router).not.toContain("name: 'short-story-create'")
    expect(router).not.toContain("name: 'short-story-workbench'")
    const nav = src('features/app/navigation.ts')
    expect((nav.match(/key: '/g) ?? []).length).toBe(6) // 不新增第七个工作区
  })

  it('案头：唯一新建入口进入统一创建页；画布入口进书，「继续写」按书记忆工作形态', () => {
    const lib = src('features/library/containers/LibraryView.vue')
    expect(lib).toContain("router.push({ name: 'story-create' })")
    expect(lib.match(/data-testid="library-new-story"/g)).toHaveLength(1)
    expect(lib).not.toContain('showQuickCreate')
    expect(lib).not.toContain('newStoryOnCanvas')
    expect(lib).not.toContain('short-story-create')
    expect(lib).not.toContain('短篇工作台（旧版）')
    expect(lib).toContain('function openCanvas(')
    expect(lib).toContain("velluma:work_form:")
    expect(lib).toContain('@canvas="openCanvas(')
    const bench = src('features/library/presentation/CurrentBookBench.vue')
    expect(bench).toContain("emit('canvas')")
    expect(bench).toContain('故事画布')
    expect(bench).not.toContain('shortStory')
  })

  it('新建故事：建书→建章→建图→进画布；失败可见', () => {
    const v = src('features/story-graph/containers/StoryCreateView.vue')
    expect(v).toContain('store.createBook(')
    expect(v).toContain('store.createChapter(')
    expect(v).toContain('storyGraphApi.createGraph(')
    expect(v).toContain("router.push({ name: 'canvas'")
    expect(v).toContain('role="alert"')
    expect(v).not.toContain('敬请期待')
  })

  it('稿纸：故事画布入口先冲刷保存；旧失败重试受过期守卫；SceneBlock 注册 + 粘贴剥标识', () => {
    const ws = src('features/workspace/containers/WorkspaceView.vue')
    expect(ws).toContain('function openStoryCanvas()')
    expect(ws).toContain('flushPendingChapterSave()')
    expect(ws).toContain('awaitPendingSaveSettled()')
    expect(ws).toContain('isStaleRetryPayload(')
    expect(ws).toContain("router.push({ name: 'canvas'")
    const ed = src('components/RichTextEditor.vue')
    expect(ed).toContain("import SceneBlock, { stripSceneMarkersForPasteHtml } from '../extensions/SceneBlock'")
    expect(ed).toContain('stripSceneMarkersForPasteHtml(html)')
    expect(ed).toMatch(/\n\s+SceneBlock,\s*\n/)
  })

  it('一书一权威：启用画布的书，大纲板只读（可导入/在画布继续），服务端同闸', () => {
    const outline = src('features/outline/containers/OutlineView.vue')
    expect(outline).toContain('legacyReadonly')
    expect(outline).toContain('v-if="!legacyReadonly"') // AI 共创大纲域不挂载
    expect(outline).toContain('importOutlineToCanvas')
    expect(outline).toContain('if (legacyReadonly.value) return')
    expect(src('features/outline/presentation/ChapterCard.vue')).toContain('v-if="!readonly"')
    // 稿纸失败保存重试带服务端 CAS；本地草稿按画布写入判定过期
    const ws = src('features/workspace/containers/WorkspaceView.vue')
    expect(ws).toContain('base_content_hash')
    expect(ws).toContain("e?.code === 'content_changed'")
    expect(ws).toContain('isStaleLocalDraft(')
  })

  it('本章检查：从画布真实运行完稿体检，结果或降级上屏；旗标只在真实运行后清除；有模型设置入口', () => {
    const v = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(v).toContain('adaptiveApi.finish(chapterId)')
    expect(v).toContain('<StoryChapterCheck')
    expect(v).toContain('if (rep.finished)')
    expect(v).not.toContain("router.push({ name: 'workspace', params: { bookId: state.bookId.value, chapterId } })\n}") // 不再用导航冒充检查
    expect(v).toContain("openModelSettings(); usageOpen = false")
    expect(src('features/story-graph/presentation/StoryChapterDrawer.vue')).toContain('运行本章检查')
    expect(src('features/story-graph/presentation/StoryChapterDrawer.vue')).not.toContain('已重新检查')
  })

  it('当前场聚焦工作区（22 文档 §10）：方向摘要、步骤导轨与正文在中央同屏，地图保留现场', () => {
    const v = src('features/story-graph/containers/StoryCanvasView.vue')
    const d = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(v).not.toContain('<StorySceneBoard')
    expect(v).not.toContain("state.layer.value === 'scene'")
    expect(v).not.toContain('class="sg-beat-editor"')
    expect(v).toContain('v-show="!detailOpen"')
    expect(v).toContain("nodeText.value = id ? await hand.loadText(id) : null")
    expect(d).toContain('class="sg-direction-summary"')
    expect(d).toContain('class="sg-focus-manuscript"')
    expect(d).toContain('<StoryBeatsPanel')
    expect(d).toContain('<StoryTextPanel')
    expect(d).toContain('data-testid="sg-rail-toggle"')
    expect(d).toContain('aria-controls="sg-rail"')
    expect(d).toContain(':progression="progression"')
    expect(d).not.toContain('sg-detail__tabs')
    expect(d).not.toContain('role="tablist" aria-label="当前场工作区步骤"')
    // 卡片「展开」定位到中央步骤导轨；分镜深链仍打开画面参考
    // 行尾无关：CI checkout 为 LF、Windows 工作区为 CRLF
    expect(v).toMatch(/function expandScene\(n: StoryNode\) \{\s+openDetail\(n\.id, 'beats'\)\s+\}/)
    expect(v).toContain("@write-with-beats=\"writeWithBeats\"")
    expect(v).toContain("@save-beat=\"saveBeat\"")
    expect(v).toContain("@update-expansion-beat=\"updateExpansionBeat\"")
    expect(v).toContain("detailTab.value = tab === 'visual' ? 'beats' : tab")
  })

  it('可编辑性（P0-1/P0-2/P0-3）：全部字段进脏检测、建议改一句含变化、内部步骤就地可改', () => {
    const d = src('features/story-graph/presentation/StoryNodeDetail.vue')
    expect(d).toContain('detailDirty(form, props.node)')
    expect(d).toContain('formToFields(form)')
    // 精细控制默认折叠、留空后果上屏、篇幅不用 0 冒充
    expect(d).toContain('const fineOpen = ref(false)')
    expect(d).toContain(':aria-expanded="fineOpen"')
    expect(d).toContain("targetMode = 'auto'; form.target_chars = 0")
    expect(d).toContain('targetLabel(0)')
    for (const t of ['留空：自动取「发生什么」的第一句作标题', '留空：不限定出场人物', '留空：不额外增加限制', '留空：不额外设禁区', '留空：不特别说明', '留空：不指定目标', '留空：不解释原因', '留空不影响正文', '留空：不标注重点']) {
      expect(d).toContain(t)
    }
    const list = src('features/story-graph/presentation/StoryProposalList.vue')
    expect(list).toContain('造成什么变化')
    expect(list).toContain('data-testid="sg-proposal-notes-stale"')
    expect(list).toContain('<details v-if="c.why || c.difference"')
    const beats = src('features/story-graph/presentation/StoryBeatsPanel.vue')
    expect(beats).toContain("emit('update-expansion-beat', i,")
    expect(beats).toContain("emit('save-beat', key, fields)")
    expect(beats).toContain('+ 加一步必须出现的动作或反应')
  })

  it('顶栏收敛（P1-8）与生成阶段可见（P2-9）', () => {
    const v = src('features/story-graph/containers/StoryCanvasView.vue')
    expect(v).toContain('data-testid="sg-more-open"')
    expect(v).toContain('data-testid="sg-recheck-pill"')
    expect(v).toContain(' 本章检查</button>')
    expect(v).toContain('>分镜参考</button>')
    expect(v).toContain('>操作快照</button>')
    expect(v).toContain('>操作快照</button>')
    expect(v).toContain('>AI 用量</button>')
    expect(v).toContain('class="sg-topbar__pill"')
    // 视图常驻只有画布与阅读
    expect(v).not.toContain('aria-selected="state.layer.value === \'storyboard\'"')
    const panel = src('features/story-graph/presentation/StoryTextPanel.vue')
    const progression = src('features/story-graph/engine/progression.ts')
    expect(progression).toContain('草稿超过预期篇幅，AI 正在删减到合适长度')
    expect(progression).toContain('AI 正在检查草稿有没有偏离你的设定')
    expect(panel).toContain('已调用模型 {{ progress.calls }} 次')
    expect(panel).toContain('取消这次生成')
    const cand = src('features/story-graph/composables/useStoryTextCandidate.ts')
    expect(cand).toContain('api.candidateProgress(node.id, requestId)')
  })

  it('画布容器：阅读 + 分镜 + 章节 + 快照 + 导出 + 用量都在；无死按钮占位', () => {
    const v = src('features/story-graph/containers/StoryCanvasView.vue')
    for (const s of ['StoryReadingView', 'StoryboardReference', 'StoryChapterDrawer', 'StorySnapshotsPanel', 'StoryProposalList', 'StoryAiBar', 'StoryNodeDetail']) {
      expect(v).toContain(`<${s}`)
    }
    expect(v).toContain("doExport('manuscript')")
    expect(v).toContain("doExport('storyboard')")
    expect(v).not.toContain("importShortStory")
    expect(v).toContain("importOutline")
    expect(v).toContain('bookUsage')
    expect(v).not.toContain('敬请期待')
    expect(v).not.toContain('TODO')
  })
})
