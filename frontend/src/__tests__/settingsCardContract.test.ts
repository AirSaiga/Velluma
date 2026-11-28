import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const SRC = join(__dirname, '..')
const read = (path: string) => readFileSync(join(SRC, path), 'utf-8')

describe('设置页功能卡分区契约', () => {
  it('全局提供统一的卡片、标题、描述与正文层级', () => {
    const css = read('style.css')
    for (const selector of [
      '.settings-card {',
      '.settings-card-heading {',
      '.settings-card-icon {',
      '.settings-card-title {',
      '.settings-card-description {',
      '.settings-card-body {',
    ]) expect(css).toContain(selector)
  })

  it('模型、通用设置与外观抽屉复用同一容器，不退回纯分隔线分区', () => {
    const model = read('components/api/ModelSlotPane.vue')
    expect(model.match(/class="settings-card[ "]/g)?.length).toBeGreaterThanOrEqual(3)
    expect(model).not.toContain('class="form-section"')
    expect(read('components/AppSettingsModal.vue')).toContain('settings-card-heading')
    expect(read('components/AppearancePanel.vue').match(/class="settings-card"/g)?.length).toBe(4)
  })

  it('实验室数据分区保留统一表面，工作区不被机械套卡', () => {
    for (const name of ['StyleFingerprintSection', 'StyleReconciliationSection', 'StyleContractsSection', 'StyleNegativeSection']) {
      expect(read(`features/style/presentation/${name}.vue`)).toContain('style-section settings-card')
    }
    // 侧栏质检用轻量 report-group，而非挪用全宽设置卡。
    const inspector = read('features/workspace/containers/InspectorPanel.vue')
    expect(inspector).toContain('class="report-group-title"')
    expect(inspector).not.toContain('qa-card settings-card')
  })
})
