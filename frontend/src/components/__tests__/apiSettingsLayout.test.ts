/**
 * 「模型与 API」弹窗任务结构静态契约（模型与 API 第二轮，用户反馈「不好用」后重做）。
 *
 * 静态对拍的原因：弹窗依赖全局 singletons 与 Teleport，挂载测试成本高；这里锁住结构不变量——
 * 双卡总览先于编辑区、默认精简 + 明确展开、测试结论在卡上不在页脚结果墙、页脚只留动作与真实脏状态、
 * 既有契约（ModalShell / 未保存确认 / 预设安全网 / 保存并测试同源 / Key 留空保持）一项不丢。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const src = (rel: string) => readFileSync(join(__dirname, '..', rel), 'utf-8')
const modal = src('ApiSettingsModal.vue')
const slot = src('api/ModelSlotPane.vue')
const cards = src('api/ModelOverviewCards.vue')

describe('模型与 API：双卡总览先于编辑区', () => {
  it('总览挂在模型服务首屏、先于编辑卡；点卡切换编辑对象；不再用角色小 tab 冒充总览', () => {
    const overviewAt = modal.indexOf('<ModelOverviewCards')
    const slotAt = modal.indexOf('<ModelSlotPane')
    expect(overviewAt).toBeGreaterThan(0)
    expect(overviewAt).toBeLessThan(slotAt)
    expect(modal).toContain('@select="goToProfile"')
    expect(modal).not.toContain('class="role-tabs"')
    expect(modal).toContain(':slots="slotStatuses"')
  })

  it('每张卡都说模型名、厂商、配置、Key、测试结论、未保存修改（作者语言，无工程词）', () => {
    for (const token of ['s.modelName', 's.vendorLabel', 's.configLabel', 's.keyLabel', 's.testLabel', 's.dirty', '有未保存修改', '正在编辑']) {
      expect(cards).toContain(token)
    }
    expect(cards).not.toMatch(/slotState|testState ===|TODO/)
    expect(cards).toContain('role="tablist"')
    expect(cards).toContain(':aria-selected="s.role === activeRole"')
  })
})

describe('模型与 API：默认精简，其余按需展开', () => {
  it('编辑卡默认只露厂商、模型、API Key；服务地址/深度思考/厂商说明在「更多连接设置」里', () => {
    const keyAt = slot.indexOf(':id="`credential-title-${role}`"')
    const moreAt = slot.indexOf('class="more-toggle"')
    const baseUrlAt = slot.indexOf('服务地址 <span class="label-optional">Base URL')
    const thinkingAt = slot.indexOf('<strong>深度思考</strong>')
    const notesAt = slot.indexOf('厂商使用说明')
    expect(keyAt).toBeGreaterThan(0)
    expect(moreAt).toBeGreaterThan(keyAt)
    expect(baseUrlAt).toBeGreaterThan(moreAt)
    expect(thinkingAt).toBeGreaterThan(moreAt)
    expect(notesAt).toBeGreaterThan(moreAt)
    expect(slot).toContain('const moreOpen = ref(false)')
    expect(slot).toContain(':aria-expanded="moreOpen"')
    expect(slot).toContain(':aria-controls="moreId"')
  })

  it('地址校验出错时自动展开，错误不藏在折叠里', () => {
    expect(slot).toContain("watch(() => props.error, (error) => { if (error) moreOpen.value = true }")
    expect(slot).toContain('class="more-toggle__alert" role="alert"')
  })

  it('保留：自由输入模型名、推荐模型、Key 留空保持、存为连接预设、模型警示', () => {
    for (const token of ['v-model="form.model"', '推荐模型', '留空继续使用已保存 Key', '存为连接预设', 'inline-warning', 'form.effort = effort.value', 'v-model="form.base_url"', 'form.enabled = !form.enabled']) {
      expect(slot).toContain(token)
    }
  })
})

describe('模型与 API：测试结论在卡上，页脚聚焦动作', () => {
  it('页脚没有结果墙：一行摘要 + 测试/重置/取消/保存 + 真实脏状态', () => {
    expect(modal).not.toContain('class="test-result"')
    expect(modal).toContain('class="test-summary"')
    expect(modal).toContain('data-testid="api-test-summary"')
    expect(modal).toContain('{{ testSummary }}')
    expect(modal).toContain('原因见上方对应模型卡')
    expect(modal).toContain("footerStatus = computed(() => hasUnsavedChanges.value ? `${dirtyCount.value} 处修改待保存` : '所有更改已保存')")
    expect(modal).toContain('保存并测试连接')
  })

  it('测试结论按槽位落到卡上并绑定被测时的草稿版本（不是有模型名就算可用）', () => {
    expect(modal).toContain('lastTests.value = slotTestRecords(result,')
    expect(modal).toContain('roleRevision(profileForms.reasoning)')
    expect(modal).toContain(':raw-message="rawTestMessage"')
    expect(modal).toContain("test: lastTests.value[role]")
  })

  it('保存错误指到角色；测试请求异常走作者语言归类', () => {
    expect(modal).toContain('saveError.value = `${ROLE_SHORT_LABELS[role]}：${error}`')
    expect(modal).toContain("describeErrorText(error.message, '测试请求异常')")
  })
})

describe('模型与 API：既有契约一项不丢', () => {
  it('ModalShell / Esc 关闭走未保存确认 / 预设应用安全网 / 保存并测试同源', () => {
    expect(modal).toContain('<ModalShell')
    expect(modal).toContain('@close="requestClose"')
    expect(modal).toContain('title: \'放弃未保存的修改？\'')
    expect(modal).toContain('res.auto_captured')
    expect(modal).toContain("title: `替换${ROLE_SHORT_LABELS[role]}的未保存修改？`")
    expect(modal).toContain("if (hasUnsavedChanges.value && !(await save({ silent: true, duringTest: true })))")
    expect(modal).toContain('title: \'保存新的向量维度？\'')
    expect(modal).toContain('runDeaiTest')
    expect(modal).toContain('PresetLibraryPane')
  })
})
