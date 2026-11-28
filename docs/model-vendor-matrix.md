# 模型厂商能力矩阵（2026-11-22 全量复核）

> 五家国内主流厂商 API 参数规范与当前推荐模型的调研记录，`backend/services/llm/vendor_profiles.py`（采样整形/模型规则/前端目录）与 `reasoning_adapter.py`（思考方言）的唯一事实源。初版调研日期 2026-08-28，2026-11-22 按厂商官方模型列表、定价页与更新日志全量复核；厂商协议随代际变化，**改这里必须同步改代码并跑 `test_vendor_profiles.py`**。
>
> **范围外补充**：本地端点（Ollama/vLLM/LM Studio，厂商目录 `local` 条目）不在五厂商矩阵内——思考关闭方言为 OpenAI 系顶层 `reasoning_effort:"none"`；api_key 须占位值否则判未配置回退。OpenAI/OpenRouter 在目录中只提供通用连接，不维护模型候选。
>
> 调研背景：kimi-k2.6 切换事故（采样参数 400 撞墙自适应）暴露「每换一次模型都可能踩一遍协议坑」。本矩阵把坑前置到一份档案里；K2 的历史事故记录保留，当前新配置推荐已迁到 K3.1 Pro。

## 零、跨厂商共性（先读这个）

1. **思考方言已收敛**：DeepSeek V4 / MiMo / Kimi K2.x / GLM 4.5+ 统一走 `thinking: {"type": "enabled"|"disabled"}`（OpenAI SDK 经 `extra_body` 传）；**Qwen 是独苗** `enable_thinking`（布尔）+ `thinking_budget`（整数）。Kimi K3/K3.1 恒思考，只认顶层 `reasoning_effort`；OpenAI/OpenRouter 各自是 `reasoning_effort` / 嵌套 `reasoning`。
2. **默认思考开的厂商占多数**：DeepSeek V4、MiMo V2.6、Kimi K 系、GLM 4.7/5.x、Qwen 3.5+ 与 Qwen4 商业版全部默认开——「不表态=开」是常态，**显式关闭纪律（REASONING_DISABLED）是生死线**。K3/K3.1、GLM-5.3 系则不能关闭，适配层收到关闭请求时不发非法参数。
3. **思考模式吃采样参数**：DeepSeek（文档明言不支持）、MiMo（静默锁 1.0/0.95）、Kimi K 系（schema 不含，传了 400）——思考开启时采样参数要么无效要么报错，一律不发。
4. **`max_tokens` 处于废弃进程中**（Kimi 已弃用→`max_completion_tokens`、Qwen 新型号与其等价并共享思考预算），但五家 OpenAI 兼容层目前均容忍 `max_tokens`；维持发 `max_tokens`，只做记录。
5. **上下文缓存全部隐式自动**（DeepSeek 硬盘缓存 / Kimi / Qwen / GLM 前缀复用 / MiMo KVCache）——稳定前缀纪律直接受益，无需客户端配置；Qwen4 另支持显式缓存。

## 一、DeepSeek（api.deepseek.com）（2026-11-22 复核）

| 项 | 值 |
|---|---|
| base_url | `https://api.deepseek.com`（现行文档不带 `/v1`；旧 `/v1` 写法容忍） |
| 模型 | **`deepseek-flash`（当前指向 DeepSeek-V4.1-Flash-1017，推荐）**：原生多模态视觉；1M ctx/384K out；并发 2500。**`deepseek-v4-pro`（DeepSeek-V4-Pro-0813，旗舰纯文本）仍在正式服务**：官方 2026-09-10 明确 9 月 14 日后继续提供，不能再标为下线倒计时。旧名 `deepseek-v4-flash`/`deepseek-v4-flash-vision-exp` 已退役但仍路由到 V4.1 Flash；`deepseek-chat`/`deepseek-reasoner` 已于 2026-07-24 停用 |
| 思考 | `thinking: {"type": enabled/disabled}`（同一模型双模，默认**开**）；`reasoning_effort`: low/high/**max**（默认 high；映射 minimal→low / medium→high / xhigh→high / ultra→max）。本应用走 OpenAI 兼容 `extra_body`，维持 thinking 格式 |
| 采样 | temperature [0,2]（创意写作官方推荐 1.5）；**思考模式：temperature 与双 penalty 静默无效，top_p 生效但下限 0.95**；**非思考模式：top_p 恒为 1.0、传入值被忽略** |
| penalty | frequency/presence_penalty **已 DEPRECATED**（传了不生效）——一律不发 |
| response_format | text / json_object（提示词须含 "json" 字样） |
| 定价（元/M，闲/峰=1:2；高峰=工作日 9-12、14-18 点） | flash：命中 0.02/0.04，未命中 1/2，输出 4/8；pro：命中 0.15/0.30，未命中 4.5/9.0，输出 13.5/27 |

## 二、智谱 GLM（open.bigmodel.cn）（2026-11-22 复核）

| 项 | 值 |
|---|---|
| base_url | `https://open.bigmodel.cn/api/paas/v4` |
| 模型 | 当前最新为 **`glm-5.3`（1M/128K，旗舰）**与 **`glm-5.3-flash` / `glm-5.3-flashx`（1M/128K，原生多模态）**。Flash 是官方普惠档，适合通用写作/分析；FlashX 最高 200 tokens/s。`glm-5.2`、`glm-5.1` 仍在定价页，可标为上一代；`glm-4.7`/`glm-4.7-flash` 只保留在历史价格区，不再进入新配置推荐 |
| 思考 | `thinking: {"type": enabled/disabled, "clear_thinking": bool}`；`reasoning_effort` **5.2+** 认 low/high/max。**`glm-5.3` 与 5.3-Flash/FlashX 全系强制思考，thinking.type 仅支持 enabled**；关闭会报错，正确姿势是不发 disabled，需要低耗时用 `reasoning_effort=low`；5.2 可显式关闭 |
| 采样 | temperature **[0, 1.0]** / top_p [0.01, 1.0]（默认 0.95）；`do_sample=false` 时两者被忽略 |
| penalty | 现行 API 参考未定义双 penalty——不发 |
| response_format | text / json_object |
| 定价（元/M，官方 API 定价页） | 5.3/5.2：输入 8、缓存命中 2、输出 28；5.3-flash：0.8/0.23/2.8；5.3-flashx：2/0.57/7；5.1 按输入长度分 6/24 与 8/28。4.x 历史价格保留不等于当前推荐 |

## 三、Kimi / 月之暗面（api.moonshot.cn）（2026-11-22 复核）

| 项 | 值 |
|---|---|
| base_url | `https://api.moonshot.cn/v1`（文档站 platform.kimi.com，**API 域名未变**；国际站 api.moonshot.ai） |
| 模型 | **`kimi-k3.1-pro`（1M，当前旗舰，原生视觉）**、**`kimi-k3.1-pro-highspeed`（约 2～3 倍速度）**；`kimi-k3` 为上一代旗舰，仍可调用。**K2 全系自 2026-10-31 起停止向新注册用户开放，并计划 12 月底全部下线**——`kimi-k2.6`/`kimi-k2.7-code` 不再进入新配置推荐；`kimi-k2.5` 与 moonshot-v1 系已于 2026-08-31 下线 |
| 思考 | **K3.1 Pro 与 K3 恒思考**，只有顶层 `reasoning_effort` low/high/**max**（默认 max，不可关）；k2.6/k2.5 老系为 `thinking.type` 开关；k2.7-code 只认 enabled |
| 采样 | **K 系 schema 不含 temperature/top_p/n/双 penalty——传任何值 400**。k2.6 思考态温度恒 1.0、非思考态恒 0.6；K3.1 通过 reasoning_effort 控制推理深度 |
| penalty | 同上，K 系不发 |
| response_format | text / json_object / json_schema（以具体模型文档为准） |
| 缓存 | 自动上下文缓存；K3 系列支持 5min/1h TTL 与缓存写入计费，批量推理为标准价 60%（K3.1 Pro/K3） |
| 定价与迁移 | K3.1 Pro 各档价格以官方「模型推理价格说明」实时表为准，不在目录硬编码；K2 老用户应在 12 月底前迁移 K3.1 Pro |

## 四、Qwen / 阿里百炼（dashscope.aliyuncs.com）（2026-11-22 复核）

| 项 | 值 |
|---|---|
| base_url | `https://dashscope.aliyuncs.com/compatible-mode/v1`；新版 `{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1`。**Key 按地域绑定，跨地域 401** |
| 模型 | 官方当前三档推荐：**效果优先 `qwen4-max`**（1M，新一代旗舰多模态）、**均衡 `qwen3.7-plus`**、**成本优先 `qwen3.8-flash`**。`qwen3.8-max` 仍可用但已归入旧版；`qwen3.7-flash`、经典 `qwen-flash` 同样不再作为首选。`qwen4-max-preview` 仅 Token Plan 且 11-25 后下线，**正式配置统一用 `qwen4-max`，不推荐 preview** |
| 思考 | `enable_thinking`（布尔，extra_body）+ `thinking_budget`。Qwen4-Max 默认开思考，另支持 `reasoning_effort` low/high/xhigh（minimal→low、medium→high、max→xhigh）；本应用沿用 enable_thinking + budget 中间适配，不同时发 effort |
| 采样 | temperature [0,2) / top_p (0,1]；Qwen4 默认思考态 1.0/0.95、非思考态 0.7/0.8。范围钳制继续保留 |
| 流式 | 商业版思考模型支持非流式；开源模型思考模式仅支持流式。非流式长请求注意超时 |
| response_format | Qwen4-Max 支持 JSON Object / JSON Schema；3.7-Plus/3.8-Flash 等按具体模型文档 |
| 缓存 | 隐式自动；Qwen4 另支持 5min/1h 显式缓存 |
| 定价（元/M，北京） | **qwen4-max：10/30**；3.7-plus：2/8（长上下文阶梯价另计）；3.8-flash：0.8/2.7；旧版 3.8-max：12/36。免费额度与活动价以官方页为准 |

## 五、小米 MiMo（api.xiaomimimo.com）（2026-11-22 复核）

| 项 | 值 |
|---|---|
| base_url | `https://api.xiaomimimo.com/v1`（文档站 mimo.mi.com，控制台 platform.xiaomimimo.com） |
| 模型 | 当前文本生成仅 V2.6 三款：**`mimo-v2.6-flash`（高频/规模化推荐）**、**`mimo-v2.6-pro`（复杂长程旗舰）**、**`mimo-v2.6-pro-ultraspeed`（实时极速，限流需定制）**；均为 1M ctx/128K out。**`mimo-v2.5`/`mimo-v2.5-pro` 已于 2026-10-21 10:00 正式下线，旧名调用报错，必须移除目录**。官方更新日志最新仍为 2026-09-22 V2.6，未发布 V3 |
| 思考 | `thinking: {"type": enabled/disabled}`；**默认开**；无 effort/budget 字段（思考长度靠 max_completion_tokens 总闸） |
| 采样 | temperature [0, 1.5] 默认 1.0 / top_p [0.01, 1.0] 默认 0.95 / 双 penalty [-2,2]；**思考模式下温度/top_p 静默锁 1.0/0.95** |
| token 参数 | 官方表用 `max_completion_tokens`（含思考 token）；`max_tokens` 被兼容层容忍 |
| response_format | text / json_object |
| 定价（元/M） | pro：命中 0.025/未命中 3.0/输出 6.0；flash：0.02/1.0/2.0；ultraspeed：0.25/30/60。pro/flash 支持批量 API 半价；KVCache 服务端自动 |

## 六、对代码的三条直接指令

1. **采样整形前置**（`vendor_profiles.shape_sampling_params`）：Kimi K 系全删采样参数；DeepSeek 删双 penalty（全模式）+ 思考态删 temperature + 非思考态删 top_p；MiMo 删思考态采样；GLM 温度钳 ≤1.0 + 不发双 penalty；Qwen 温度 <2 / top_p ≤1 钳制。`client.py` 的 400 自适应缓存降级为最后防线。
2. **思考方言补全**（`reasoning_adapter`）：强制思考模型（`glm-5.3*`、`kimi-k3*` 含 K3.1、`kimi-k2.7-code`）收到「关闭」请求时**不发参数**；effort 枚举归一（medium→high 映射到只认 low/high/max 的厂商）。
3. **前端厂商预设**（`/system/model-catalog`）：选厂商自动填 base_url + 当前推荐模型候选 + 能力提示。目录只放当前推荐或明确标注的旧版，已下线与进入迁移倒计时的型号不再推荐；模型名保持可自由输入。

## 来源（2026-11-22 抓取）

- DeepSeek：[模型与定价](https://api-docs.deepseek.com/quick_start/pricing)（flash=1017、v4-pro=0813）+ [更新日志](https://api-docs.deepseek.com/updates)（10-17 Flash 升级；09-10 明确 V4 Pro 继续服务）+ [11-13 应用 API 发布](https://api-docs.deepseek.com/news/news261113)。
- GLM：[模型概览](https://docs.bigmodel.cn/cn/guide/start/model-overview) + [API 定价](https://docs.bigmodel.cn/cn/guide/start/pricing) + [GLM-5.3-Flash/FlashX](https://docs.bigmodel.cn/cn/guide/models/vlm/glm-5.3-flash) + [核心参数](https://docs.bigmodel.cn/cn/guide/start/concept-param)。
- Kimi：[模型列表](https://platform.kimi.com/docs/models)（K3.1 Pro/Highspeed/K3）+ [模型推理价格与 K2 下线计划](https://platform.kimi.com/docs/pricing/chat) + [K3.1 Pro 指南](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart) + [推理强度](https://platform.kimi.com/docs/guide/use-reasoning-effort)。
- Qwen：[文本生成与视觉理解](https://help.aliyun.com/zh/model-studio/text-generation-model)（官方三档推荐与旧版分表）+ [Qwen4-Max 正式版](https://help.aliyun.com/zh/model-studio/qwen4-max) + [模型大全](https://help.aliyun.com/zh/model-studio/models)。
- MiMo：[官方模型列表](https://mimo.mi.com/docs/zh-CN/quick-start/summary/model) + [V2.5 下线公告](https://mimo.mi.com/docs/updates/deprecate) + [模型发布日志](https://mimo.mi.com/static/docs/updates/model.md) + [OpenAI 兼容 API](https://mimo.mi.com/docs/zh-CN/api/chat/openai-api)。
