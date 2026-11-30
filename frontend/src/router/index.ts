/**
 * 应用路由。
 *
 * 八个页面入口：
 * - /library                          案头（书架 + 唯一建书入口）
 * - /workspace/:bookId/:chapterId?    稿纸写作台（NLE-ADF 作者主导协作，★ 主视图）
 * - /canvas/:bookId/:chapterId?       故事画布（railKey=workspace 的第二种写作形态）
 * - /story-create                     新建作品（短篇 / 长篇统一入口）
 * - /outline/:bookId                  大纲板（有画布的书只读）
 * - /style/:bookId                    文风页
 * - /world/:bookId                    世界设定 / 真相层
 * - /insights/:bookId                 审读（成本 / 质量 / 用量）
 *
 * 兼容 redirect（无独立页面，旧深链一律重定向）：
 * - /                 → /library
 * - /workspace        → /library（缺 bookId 的旧深链）
 * - /bible/:bookId    → 世界页（设定中心已整体退役）
 * - /canon/:bookId    → 世界页「真相」格（query panel=canon；独立脑图页已退役）
 *
 * 模式：createWebHashHistory —— Electron 打包后 file:// 加载 dist/index.html，
 * hash 路由刷新不 404，开发与生产行为一致。
 */
import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    redirect: '/library',
  },
  {
    path: '/library',
    name: 'library',
    component: () => import('../features/library/containers/LibraryView.vue'),
    meta: { title: '案头', rail: true, railKey: 'library' },
  },
  {
    path: '/workspace/:bookId/:chapterId?',
    name: 'workspace',
    component: () => import('../features/workspace/containers/WorkspaceView.vue'),
    meta: { title: '写作台', rail: true, railKey: 'workspace' },
  },
  {
    // 故事画布（设计稿 21）：写作工作区的第二种工作形态——同一 railKey（写作），
    // /workspace 深链与稿纸行为不变；画布走独立编辑器栈，不在同一组件挂两套全局状态。
    path: '/canvas/:bookId/:chapterId?',
    name: 'canvas',
    component: () => import('../features/story-graph/containers/StoryCanvasView.vue'),
    meta: { title: '故事画布', rail: true, railKey: 'workspace' },
  },
  {
    // 唯一新建入口：短篇 / 长篇 + 书名（可空）+ 一个念头 → 一书一章一图 → 故事画布
    path: '/story-create',
    name: 'story-create',
    component: () => import('../features/story-graph/containers/StoryCreateView.vue'),
    meta: { title: '新建作品' },
  },
  {
    path: '/outline/:bookId',
    name: 'outline',
    component: () => import('../features/outline/containers/OutlineView.vue'),
    meta: { title: '大纲板', rail: true, railKey: 'outline' },
  },
  {
    // 设定中心已整体退役（2026-09-05）：唯一真实编辑面「创作笔记」写入
    // books.global_sys_prompt，消费方全部不在活路（V3 链归档/精修改固定基线）；
    // 其余分区此前已是世界页跳转卡。旧深链一律重定向世界页（canon 先例）。
    path: '/bible/:bookId',
    name: 'bible',
    redirect: (to) => ({
      name: 'world',
      params: { bookId: to.params.bookId },
    }),
  },
  {
    // 文风模块重构 S1：独立文风页（docs/style-module-redesign.md §6.2）——
    // 旧入口 /bible 深链到文风分区的行为退役，此处为新家
    path: '/style/:bookId',
    name: 'style',
    component: () => import('../features/style/containers/StyleView.vue'),
    meta: { title: '文风', rail: true, railKey: 'style' },
  },
  {
    // C1 Canon 融合：独立脑图页退役，旧深链一律重定向到世界页「真相」账本格
    path: '/canon/:bookId',
    name: 'canon',
    redirect: (to) => ({
      name: 'world',
      params: { bookId: to.params.bookId },
      query: { panel: 'canon' },
    }),
  },
  {
    path: '/world/:bookId',
    name: 'world',
    component: () => import('../features/world/containers/WorldView.vue'),
    meta: { title: '世界设定', rail: true, railKey: 'world' },
  },
  {
    path: '/insights/:bookId',
    name: 'insights',
    component: () => import('../features/insights/containers/InsightsView.vue'),
    meta: { title: '审读', rail: true, railKey: 'insights' },
  },
  // 兼容旧入口：无 bookId 的 workspace 重定向到书架
  {
    path: '/workspace',
    redirect: '/library',
  },
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

export default router
