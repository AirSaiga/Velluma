# 对话式设定工坊（Setting Chat）施工与审查记录

> 领域契约档案：`docs/agent/setting-chat.md`；设计稿：`docs/next-phase/15-conversational-settings-studio.md`。本文件记录施工事故与独立审查修复，供后续避免重蹈。

## 施工概要（2026-11-21）

M1–M6 全批落地：协议/校验/引用/differ 纯函数 → `setting_conversations` 表（SQLite 表数 36→37，进备份注册）→ apply 单事务 → LLM 接线（JSON Schema 进 prompt+一次纠正重试+reasoning 槽 REASONING_DISABLED）→ 前端 Dock 与世界/大纲/文风三页入口。后端新增 `backend/services/setting_chat/test_*.py`（106 项：protocol 14/validator 68/applier 13/service 11，LLM 全 mock）+ 路由/服务测试；前端新增 `features/setting-chat/__tests__/` 三件与 transport 测试（合计 +64）。状态：施工与独立审查完成，最终全量验收通过（主代理实测全绿：后端 1858、前端 637/67、typecheck、build、compileall、启动器契约、git diff --check）。

## ⚠ 事故 1：测试曾触发一次真实 LLM 调用（如实记载，不得写成零事故）

调试 `test_routes_contract`（test_service 路由契约段）时，因测试**未注入 mock LLM**，走 `/messages` 端点的请求落到 `protocol._default_llm_caller` 真实调用路径，触发了一次真实 LLM 调用。该次调用只产出提案并落临时测试库，**未写任何真实业务表**（提案未采纳；apply 从未执行）。随后修复：默认调用器在测试中显式 monkeypatch（`proto._default_llm_caller = fake_llm`，finally 恢复），最终测试套件**零真实付费调用**（断言 mock.calls 计数锁定）。

教训：
- `/messages` 的真实调用路径是唯一漏点——凡经路由（而非直接调 service 带 `llm_call=` 参数）的测试，必须替换 `_default_llm_caller`，否则静默烧钱。
- 「零真实调用」只能靠 mock 计数断言证明，不能靠「没报错」推断。

## 独立审查修复（初审发现，均已修）

1. **关系预览误报（两阶段根因）**：阶段一——世界状态 before 快照未携带 relations，diff 把存量关系全部误报为「新增」；修复补传 relations 后又引入阶段二——before 侧误加了删除边过滤，导致真删除的关系在 diff 中漏报（该删的没报）。修复=before/after 同构装配（都不做删除边过滤、before 必须含 relations），预览判据统一按模拟执行后的状态计算（与 apply 同源快照）。教训：before/after 必须走同一装配路径，任何单侧过滤都会制造「多报」或「漏报」两种镜像事故。
2. **audit 双事务**：apply 的审计 system 消息与会话状态更新曾分两次 commit——中途失败会留「操作已回滚但审计说成功」的半账。修复=操作+剩余提案重建+审计消息收进**同一事务一次 commit**；applier 明文纪律「只用 flush 型仓储路径，禁止内部 commit」。
3. **reject 状态闸**：reject 曾对任意状态放行，可在 `applied`（已生效）上「拒绝」=撒谎。修复=仅 proposed/partially_applied/failed 可 reject，applied/rejected 一律 422。
4. **coronation 语义**：加冕是**角色事件**（加冕者=角色），曾被当势力事件落 faction 参与者。修复=coronation 与 battle 同走 participant_ids/character 通道，仅 war_declare 等势力类事件落 faction 参与者（对拍 `test_validator.py` / `test_applier.py` 终审用例）。
5. **前端重试/预览恢复**：发送失败后 onRetry 会清掉 lastAuthorText 且错误提示被抑制——作者看到的是一条不可重发的死路（重试时没有原文可发），而非提案被清空。修复=重试保留作者原文、失败态正常显示错误、预览随重试恢复（`useSettingChat.test.ts` 锁定）。

## 验收口径

全部 LLM mock；mock 测试只验证协议/流程/校验正确性，**不作为真实模型提案质量验收**（同 14 号稿纪律）。真实模型效果与 Electron 体验另走人工试用，未宣称。
