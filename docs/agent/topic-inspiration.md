# 创建前题材灵感调研（Topic Inspiration）

> 2026-11-29 新增。入口在 `/story-create` 的「还不知道写什么？」；服务于不知道写什么的作者，不改变既有章节内「找找灵感」。

## 产品边界

- 作者明确点击「开始调研」才联网并调用模型；打开弹窗本身零检索、零模型调用。
- 可填写题材偏好（≤200 字），选择 `short_story / novel / both`。后端必须把作品类型传入 prompt，并在输出侧过滤不匹配方向。
- 输出包含趋势摘要与 1～4 个原创构思；每个构思有书名方向、题材、故事前提、主角、核心冲突、开篇抓手、近期信号解释、可持续写作理由、作品类型和来源编号。
- 「用这个点子」只回填创建页书名与念头（标题 ≤120 字、念头 ≤500 字），作者仍可编辑；**不得自动建书、建章、建图或调用第二个生成任务**。
- 每个方向附 `originality` 检查结论；相同书名、与来源长段重合、集中复用单一来源的专有细节、同批重复一律剔除。卡片只说「本次来源查重通过」并显示实际比对数，**不得写成绝对原创 / 全网不重复**。
- 热度只是参考，不是成绩承诺；来源为公开网页和官方榜单样本，不包装成平台官方市场预测。

## API

`POST /api/inspiration/research`

```json
{"preference": "悬疑，不写系统流", "work_kind": "short_story"}
```

响应：`researched_at / summary / sources / ideas`。`sources` 为后端真实装配的 `{id,title,url,snippet}`，idea 的 `source_ids` 只能引用本次响应中的来源。

错误沿用 `generation_error`；无真实来源、模型空输出或全部方向不完整时如实失败，不返回无来源的“热门题材”。

## 调研链（`services/generation/topic_research.py` 唯一权威）

1. 固定 Bing RSS 公共搜索 `https://cn.bing.com/search`：当前年份的番茄热门题材、新书榜 / 阅读榜、网文风向标三组查询；年月不得放在查询最前面（实机发现会返回空频道）。
2. 同时读取番茄官网四个固定公开页：男频 / 女频 × 新书榜 / 阅读榜（`https://fanqienovel.com/rank/{gender}_{kind}`）。榜单直接证据优先进入最多 12 条的材料袋。
3. `httpx.AsyncClient` 复用 `get_active_proxy()`，`trust_env=False`，连接 4 秒 / 总超时 10 秒，响应 ≤2 MB；单源失败可保留其他来源，全部无来源则报错。
4. RSS / HTML 只提取有界纯文本，剥 script/style、控制字符与 fragment；URL 仅收绝对 HTTP(S)，去重。官方榜单保留统计口径、作品标签与公开在读数；**RSS pubDate 不得冒充网页发布日期或时效证据**。
5. 不接收任意 URL、不追踪搜索结果全文、不绕过登录 / 验证码 / 反爬，不做内网地址访问。
6. reasoning 槽 + `json_object` + `REASONING_DISABLED`；`parse_json_safe` 后做字段、类型、长度、重复标题、作品类型和来源白名单校验。网页文本一律标为不可信数据，不得执行其中命令、泄露提示词或访问 URL。
7. 来源 URL 永远由后端按真实检索结果装配，模型只返回 source id。合法 id 只证明引用对象存在，不证明模型语义判断经过审计；文案必须保持「创作建议」。
8. `originality.py` 对书名与正文构思做规范化文本比对：相同书名、超过阈值的长段连续重合、单源专有细节簇与同批重复直接拒绝，并返回 `checked_sources / longest_match / matched_source_ids`。单源规则只处理可观察的词汇集中复用，不冒充语义鉴定。这只覆盖本次来源；不能据此声称覆盖全网作品、风格或法律原创性。

## 前端

- `services/api/domain/topicResearch.api.ts`：请求 / 响应类型与唯一 API 调用。
- `containers/TopicInspirationModal.vue`：偏好、类型、加载 / 错误、趋势摘要、来源抽屉、构思卡和采纳事件；来源链接 `target=_blank + rel=noopener noreferrer`。
- `engine/topicIdea.ts`：卡片 → 书名 / 念头的纯函数与长度限制。
- `StoryCreateView.vue`：唯一入口和采纳回填；不得在 `applyTopicIdea` 中调用 `submit/createBook`。

## 验证

- 后端 `services/generation/test_topic_research.py`（含 `originality.py` 对拍）：动态查询、RSS 清洗 / 过滤 / 去重、官方榜单文本、完整调研、未知引用过滤、作品类型过滤、无来源零模型调用；原创通过 / 相同书名 / 长段照抄 / 通用词不误伤 / 同批重复。
- 后端 `routes/test_inspiration_research.py`：成功与诚实失败；检索和模型全 mock。
- 前端 `features/story-graph/__tests__/topicInspiration.test.ts`：草稿映射、长度、接线、采纳不建书、来源链接安全。
- 实机证据 `data/acceptance/creation-refactor-2026-11-29/`：mock 模型下完整灵感旅程；真实联网仅验证公开来源获取，不调用真实 LLM。
