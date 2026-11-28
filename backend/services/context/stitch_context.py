# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
# Velluma - stitch-ghost 上下文装配共享器（P5 B2 · AI 所见预览）
"""
stitch-ghost 的上下文装配段（单一装配源，docs/reports/foundation-hardening.md §2.1）。

设计意图（防漂移红线）：此前装配逻辑内联在 stitch-ghost 路由里，预览只能
平行实现一份——「看到的是一套、注入的是另一套」。抽出为独立函数后，
stitch 路由与 GET /adaptive/context-preview 共用同一函数，预览与真实注入
保证同源；块渲染再下沉一层到 adaptive_prompts.render_system_blocks（四
builder 与预览共用），注入序只有一处定义。

内容（自 stitch 路由逐字迁移，行为逐字节不变）：
- load_chapter_settings_bundle（章级绑定 + Canon + 世界观 + world 桥接）
- proper_nouns / chapter_intent（请求值 or 大纲就近节拍兜底——只给接下来
  一两拍，防整章地图诱导冲章；2026-08-25 实测修复，原为前 200 字截断）
- 前情召回 recall_memories（query：open=大纲，其余=正文尾部150字+碎片）
- 文风执行层 render_style_positive + retrieve_author_samples（few-shot）

副作用：无写入（纯查询 + 只读检索）。任何子步骤失败均由下游各自降级为空，
不阻塞生成（见各模块降级契约）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.context.budget import (
    AUTHOR_SAMPLES_K_BURST,
    AUTHOR_SAMPLES_MAX_K,
    ECHOES_K_STITCH,
    STITCH_INTENT_OUTLINE_MAX_CHARS,
    STITCH_RECALL_QUERY_TAIL_CHARS,
)
from backend.services.context.settings_bundle import (
    SettingsBundle,
    load_chapter_settings_bundle,
    render_style_positive,
)
from backend.services.context.knowledge_plane import KnowledgeView, build_knowledge_view, kg_block_kwargs
# 场景可见性共享判据（2026-09-02 约束治理一期迁入 scene_visibility：ghost_guard
# 第五检与称呼表共用同一白名单函数；此处 re-export 保住既有引用面）
from backend.services.context.scene_visibility import scene_visible_proper_nouns
# 大纲就近节拍共享判据（2026-08-25 实测修复：意图块只给接下来一两拍，防冲章）
from backend.services.adaptive.outline_nearby import outline_nearby
from backend.services.adaptive.paragraph_source import written_text
from backend.services.prompts.adaptive_prompts import (
    render_system_blocks,
    render_system_blocks_with_usage,
)
from backend.services.rag.recall import bundle_mask_names, recall_memories
from backend.services.style.retrieval import retrieve_author_samples, retrieve_author_samples_with_meta
from backend.services.style.scene_hint import SCENE_HINT_TAIL_CHARS, resolve_scene_type


# ============================================================
# 装配结果容器
# ============================================================

@dataclass
class StitchContext:
    """stitch-ghost 一次装配的上下文快照（路由与预览共用）。

    bundle 携带章级/书级全套设定（canon_context / spatial_brief /
    world_time 等直接从 bundle 取），其余字段是装配段产出的检索结果。
    mode（A3b）：装配时的 stitch 档名——system_blocks 据此过模式总预算，
    与四 builder 的真实注入同档同源；空串=不过预算（恒等）。
    """

    bundle: SettingsBundle = field(default_factory=SettingsBundle)
    proper_nouns: List[str] = field(default_factory=list)
    chapter_intent: str = ""
    # 大纲就近节拍原文表（2026-09-03 抢拍闸素材）：仅意图走大纲兜底时非空
    # （请求自带意图=节拍未进 prompt，闸关闭零变化）；与 chapter_intent 同源
    outline_beats: List[str] = field(default_factory=list)
    # 意图来源（2026-09-03 线 A）：request=请求自带 / outline=大纲就近节拍 /
    # inferred=层 2 AI 反推方向 / baton=章首接力棒 / 空=无意图块。
    # prompt 措辞按来源分档（AI 猜的必须亮身份，不冒充作者材料）
    intent_source: str = ""
    recall_query: str = ""
    memory_echoes: List[str] = field(default_factory=list)
    style_positive: str = ""
    author_samples: List[str] = field(default_factory=list)
    # P5 回流埋点（2026-08-29）：本发注入的样本 id——GHOST_DONE 帧带回前端，
    # ghost_adopt/ghost_discard 事件据此回传，sample_prior 派生采纳先验
    sample_ids: List[str] = field(default_factory=list)
    mode: str = ""
    # C2 场景判定结果（"dialogue"/"general"；默认空串=未装配）——样本检索
    # 加成的输入，预览徽标据此展示（见 _block_source）
    scene_hint: str = ""
    # 知识检索平面 v3.1（docs/knowledge-retrieval-plane.md）：条目化+选择+
    # 完整渲染的知识视图——五模式/dock/预览共同消费，任务平权
    kg: KnowledgeView = field(default_factory=KnowledgeView)
    # 第三弹（2026-09-14 光标派生取景框）：active_loc_id=取景地点（派生命中
    # 优先/空=回退本章钉——location_jump 穿越闭包消费）；active_scene=完整
    # 派生信息（{loc_id, loc_name, derived, via}，None=未派生）
    active_loc_id: str = ""
    active_scene: Optional[dict] = None

    def _kg_kwargs(self) -> Dict[str, str]:
        """知识视图块参数（system_blocks 与 builder 调用同源同参）。"""
        return kg_block_kwargs(self.kg)

    def system_blocks(self) -> List[tuple]:
        """system 知识块渲染（key, block_text）——与真实 system prompt 逐字节同源。

        块内容 = 五 builder 实际拼进 system prompt 的知识块
        （adaptive_prompts.render_system_blocks 唯一权威，注入序=返回序：
        场景身份→在场实体→canon→私有→世界观→关系→禁词→回响→空间→画像→样本）。
        ⚠ A1 接线契约：stitch 路由侧 builder 调用需同传
        character_secrets=bundle.character_secrets 与 kg 块参数才与预览完全同源。
        """
        return render_system_blocks(
            style_positive=self.style_positive,
            author_samples=self.author_samples,
            proper_nouns=self.proper_nouns,
            canon_context=self.bundle.canon_context,
            character_secrets=self.bundle.character_secrets,
            memory_echoes=self.memory_echoes,
            spatial_brief=self.bundle.spatial_brief,
            mode=self.mode,
            texture_contract_overrides=getattr(self.bundle, "texture_contracts", None),
            **self._kg_kwargs(),
        )

    def system_blocks_with_usage(self) -> tuple:
        """知识块渲染 + A3b 配额使用明细（build_context_preview 预算条数据源）。

        与 system_blocks 同一渲染函数（同源红线），只是带回 allocate 的
        usages；mode 无预算档时 usages=None（预览侧降级为不显示预算条）。
        """
        return render_system_blocks_with_usage(
            style_positive=self.style_positive,
            author_samples=self.author_samples,
            proper_nouns=self.proper_nouns,
            canon_context=self.bundle.canon_context,
            character_secrets=self.bundle.character_secrets,
            memory_echoes=self.memory_echoes,
            spatial_brief=self.bundle.spatial_brief,
            mode=self.mode,
            texture_contract_overrides=getattr(self.bundle, "texture_contracts", None),
            **self._kg_kwargs(),
        )


# ============================================================
# 装配主入口（stitch 路由与 context-preview 共用）
# ============================================================

def _nearby_beats_from_outline(bundle: SettingsBundle) -> List[str]:
    """大纲就近节拍原文表（接下来一两拍；无大纲/全已写 → 空表）。

    2026-09-03 从意图兜底拆出列表形态：抢拍代码闸（ghost-guard-beat-rush）
    需要节拍原文列表做字面比对，意图块消费 join 后的文本形态——两者同源，
    同一份计算（防两处各自判定漂移出两个「就近」）。
    """
    outline = getattr(bundle, "outline_text", "") or ""
    if not outline.strip():
        return []
    return outline_nearby(outline, written_text(bundle.content_text or ""))


def _nearby_intent_from_outline(bundle: SettingsBundle) -> str:
    """章节意图兜底：大纲就近节拍（接下来一两拍原文，换行连接）。

    2026-08-25 实测修复：旧兜底是「大纲前 200 字粗暴截断」——整章剧情地图
    喂给轻量续写，模型直奔终点（冲章），且截断落在半截词（真实 trace 实证）。
    现在只给未写的就近一两拍（dock 挂件就近铁律的同源推广）；无大纲 /
    全部已写（章近尾声）→ 空串，意图块整块缺席（零变化契约）。
    """
    return "\n".join(_nearby_beats_from_outline(bundle))


async def _layer2_intent_fallback(chapter_id: str, db: AsyncSession) -> tuple:
    """层 2 意图兜底（2026-09-03 线 A）：无请求意图且大纲兜不到节拍时，
    消费世界模型层 2 的推断方向——inferred（证据回查过闸、信度达标）或
    baton（章首接力棒，线 C 的确定性接管）。

    消费阈与 dock 同口径（DOCK_INTENT_MIN_CONFIDENCE）——舱不吃存疑方向，
    stitch 也不吃（宁缺毋滥）。作者亲笔材料（spine intent）不走这里：它已经
    由知识平面温卡（warm_card）注入 system 侧，user 侧不重复注入。
    ⚠ 只读纯 SELECT——不走 get_or_create（读路径不得 INSERT/rollback）。
    查询失败/无意图/不达标 → ("", "")（零变化契约）。

    Returns:
        (意图文本, 来源) —— 来源 ∈ ("inferred", "baton") 或空串。
    """
    try:
        from sqlalchemy import select as _select

        from backend.models import WorldModelORM
        from backend.services.adaptive.components.intent_inference import (
            DOCK_INTENT_MIN_CONFIDENCE,
        )
        from backend.services.adaptive.world_model import ChapterIntent

        row = (await db.execute(
            _select(WorldModelORM.layer2_intent)
            .where(WorldModelORM.chapter_id == chapter_id)
        )).scalar_one_or_none()
        if not isinstance(row, dict) or not row:
            return "", ""
        intent = ChapterIntent.from_dict(row)
        if intent.source not in ("inferred", "baton"):
            return "", ""
        if (intent.confidence or 0.0) < DOCK_INTENT_MIN_CONFIDENCE:
            return "", ""
        text = (intent.next_direction or intent.arc or "").strip()[:120]
        return (text, intent.source) if text else ("", "")
    except Exception:
        return "", ""


# scene_visible_proper_nouns 已迁 backend/services/context/scene_visibility.py
# （2026-09-02 约束治理一期；模块头 import + re-export，引用面零破坏）。
# after_text 泄漏手术与越界检测判据同住新模块。


async def assemble_stitch_context(
    chapter_id: str,
    mode: str,
    fragment: str,
    rolling_prefix: str,
    db: AsyncSession,
    chapter_intent: str = "",
    drift_anchor: bool = False,
    after_text: str = "",
    scene_type: Optional[str] = None,
) -> StitchContext:
    """装配 stitch-ghost 的全套上下文（五模式共用，行为与旧路由内联段一致）。

    Args:
        chapter_id: 章节 ID
        mode: stitch|continue|burst|outline|open（open 的召回 query 走大纲）
        fragment: 作者原句碎片（outline 模式=细纲速记原文；预览传空串）
        rolling_prefix: 已写正文尾部（前端纯文本；预览由路由剥 HTML 后给）
        db: 异步 DB session
        chapter_intent: 请求携带的章节意图（空=大纲就近节拍兜底，见
            _nearby_intent_from_outline）
        scene_type: 显式场景类型（请求体携带；合法值=样本侧词表，空/非法
            → 回落两段式自动判定（fragment 强信号 > 尾窗+fragment 拼接），
            见 resolve_scene_type）

    Returns:
        StitchContext：装配快照。任何子查询失败由 bundle/检索层各自降级为空。
    """
    bundle = await load_chapter_settings_bundle(chapter_id, db)
    # 意图解析 + 抢拍闸素材（2026-09-03）：请求自带意图时节拍未进 prompt，
    # outline_beats 留空（闸关闭零变化）；兜底路径节拍列表与意图文本同源。
    if chapter_intent:
        resolved_intent = chapter_intent
        intent_source = "request"
        outline_beats: List[str] = []
    else:
        outline_beats = _nearby_beats_from_outline(bundle)
        resolved_intent = "\n".join(outline_beats)
        intent_source = "outline" if resolved_intent else ""
        if not resolved_intent and mode in ("stitch", "continue"):
            # 线 A 兜底（仅 stitch/continue——短续写是「无方向可去」的实证现场；
            # burst/outline/open 自带方向载体（走向卡/胶囊/开篇任务），不喂猜测）
            resolved_intent, intent_source = await _layer2_intent_fallback(chapter_id, db)

    # 前情召回（记忆倒灌·检索侧）：query = 当前写作上下文；open 模式无正文用大纲。
    # 降级为空列表时 prompt 零变化（不阻塞生成）
    # B3 分流去敏（2026-09-13）：V/B 流抹在场实体名防高频主角霸屏；A 流在
    # recall_memories 内部吃原文（实体名命中=召回机制，红线）。
    if mode == "open":
        recall_query = bundle.outline_text[:STITCH_INTENT_OUTLINE_MAX_CHARS]
    else:
        recall_query = ((rolling_prefix or "")[-STITCH_RECALL_QUERY_TAIL_CHARS:] + " " + fragment.strip()).strip()
    memory_echoes = await recall_memories(
        db,
        book_id=bundle.book_id or "",
        chapter_id=chapter_id,
        chapter_number=bundle.chapter_number,
        query_text=recall_query,
        k=ECHOES_K_STITCH,
        mask_names=bundle_mask_names(bundle),
    )

    # 文风执行层（S2 E1/E2）：正面画像 + few-shot 笔迹示范注入全部四模式。
    # 检索锚 = 记忆召回同一 query（当前写作上下文）；无样本/无文风卡 → 空，
    # prompt 零变化（不阻塞生成）
    # C2 场景匹配（v2 扩档；v3 fragment 优先两段式）：rolling_prefix 尾
    # 300 字 + fragment 两段式判四档（dialogue/action/lyrical/general，见
    # scene_hint.detect_scene_hint）——同型样本检索加成；general/空 → 检索
    # 行为与无 hint 逐一致（零变化契约）。显式 scene_type 请求字段优先
    # （resolve_scene_type）
    # C3 burst 样本加量（docs/reports/foundation-hardening.md §5.3）：走向卡连写是
    # 段落级生成，范例权重最高 → burst 档 k=3；其余四模式维持 k=2（零变化）。
    # 预算连锁在 budget.MODE_CONTEXT_BUDGETS["burst"]（已同步上调，满配不裁剪）
    style_positive = render_style_positive(bundle.style_card)
    # v2 双通路：显式 scene_type 优先（合法性校验，非法/空回落自动判定）；
    # 自动判定已扩四档（dialogue/action/lyrical/general，见 scene_hint 模块头）。
    # v3（2026-10-05 fragment 优先两段式）：fragment 非空时先单独判强信号
    # （dialogue=对白占比线 / action=动词风暴豁免线 25/千字），无强信号回落
    # 「尾窗+fragment」拼接判定——断点处正在写的动作碎片不再被描写性尾巴
    # 稀释（实测见 logs/style_ab/repro_scene_hint.py）；fragment 为空时与旧
    # 通路逐字节一致（preview 经同一函数共用装配源，禁止平行实现红线不破）
    scene_hint = resolve_scene_type(
        scene_type,
        (rolling_prefix or "")[-SCENE_HINT_TAIL_CHARS:],
        (fragment or "").strip(),
    )
    samples_k = AUTHOR_SAMPLES_K_BURST if mode == "burst" else AUTHOR_SAMPLES_MAX_K
    author_samples: List[str] = []
    sample_ids: List[str] = []
    if bundle.book_id:
        # P5/P6 选择平面（2026-08-29）：meta 变体带回样本 id（回流埋点），
        # 并把文风卡传入——旋钮/对话目标编译为样本排序条件；drift_anchor
        # 时收藏样本获加成（漂移检出 → 作者认证示范优先）
        pairs = await retrieve_author_samples_with_meta(
            db, bundle.book_id, recall_query, k=samples_k,
            scene_hint=scene_hint,
            style_card=bundle.style_card,
            drift_anchor=drift_anchor,
        )
        sample_ids = [sid for sid, _t in pairs]
        author_samples = [t for _sid, t in pairs]

    # 光标派生取景框（第三弹 · 2026-09-14）：rolling_prefix+fragment 即光标前
    # 连续正文（桥接态 fragment 分支前端已改取光标前文，同口径适用）——最近
    # 转场命中随笔尖流转，无命中回退本章钉。失败静默 None（prompt 零变化）。
    active_scene: Optional[dict] = None
    try:
        from backend.services.world.active_scene import resolve_active_scene

        _pre = ((rolling_prefix or "") + (fragment or "")).strip()
        if _pre:
            active_scene = resolve_active_scene(
                _pre,
                getattr(bundle, "locations", None) or [],
                str(getattr(getattr(bundle, "chapter", None), "scene_location_id", None) or ""),
            ).as_dict()
    except Exception:
        active_scene = None
    # 取景地点：派生命中优先，回退本章钉（location_jump 闭包/ctx 暴露共用）
    active_loc_id = ""
    if active_scene and active_scene.get("loc_id"):
        active_loc_id = str(active_scene["loc_id"])

    # 知识检索平面 v3.1：条目化→选择→完整渲染（纯 CPU 零新增查询；失败
    # 降级空视图=块缺席=零变化，不阻塞装配）
    # active_scene 仅在真派生时传参（单参调用=逐字节旧路径，兼容既有测试桩
    # 与无光标语境调用方——build_knowledge_view 的桩多为单参签名）
    try:
        kg = build_knowledge_view(bundle, active_scene=active_scene) if active_scene else build_knowledge_view(bundle)
    except Exception:
        kg = KnowledgeView()

    # 称呼表按可见文本过滤（2026-09-01 穿帮修复，见函数 docstring）：
    # 必须在 kg 构建之后——过滤口径复用知识平面的在场/死亡/提及选择集。
    # after_text：outline 路由透传的胶囊后文（2026-09-02 泄漏手术——仅出现于
    # after 区的名字不进称呼表）；其余模式空串=逐字节零变化。
    proper_nouns = scene_visible_proper_nouns(
        bundle, kg,
        intent_text=resolved_intent,
        rolling_prefix=rolling_prefix,
        fragment=fragment,
        after_text=after_text,
    )

    return StitchContext(
        bundle=bundle,
        proper_nouns=proper_nouns,
        chapter_intent=resolved_intent,
        outline_beats=outline_beats,
        intent_source=intent_source,
        recall_query=recall_query,
        memory_echoes=memory_echoes,
        style_positive=style_positive,
        author_samples=author_samples,
        sample_ids=sample_ids,
        mode=mode,
        scene_hint=scene_hint,
        kg=kg,
        active_loc_id=active_loc_id,
        active_scene=active_scene,
    )


# ============================================================
# 预览载荷（B2 §2.1 JSON 契约）
# ============================================================

# 块 key → 展示标题（与 builder 块标题同词根；key 与 render_system_blocks 一一对应）
_BLOCK_TITLES = {
    "scene": "场景身份",
    "warm": "本章打算",
    "entities": "在场与相关",
    "proper_nouns": "实体称呼",
    "canon": "Canon 图谱",
    "secrets": "私有设定",
    "worldview": "世界观",
    "relations": "人物关系",
    "negative": "禁词约束",
    "echoes": "前情回响",
    "spatial": "空间常识",
    "style_positive": "文风画像",
    "author_samples": "笔迹示范",
    # 白描契约与假感官封杀令（2026-09-09）：stitch/continue 专属 mode 门控
    # 分节（其余模式空串）——预览「AI 此刻所见」同源收录
    "anti_pseudo_sensory": "白描封杀令",
}


def _block_source(key: str, bundle: SettingsBundle, scene_hint: str = "") -> str:
    """块来源徽标文案（人话，前端原样展示）。

    走 world 桥接（世界页有实体）与旧章级绑定的来源要能区分——这是
    「设定体检」入口流量：作者据此知道某块的数据录在哪一页。
    """
    if key == "proper_nouns":
        return "世界实体" if bundle.world_sourced else "章级绑定"
    if key == "entities":
        return "知识平面 · " + ("世界实体" if bundle.world_sourced else "章级绑定")
    if key == "scene":
        return "场景钉 + 叙事时刻"
    if key == "warm":
        return "打算 tab · spine（章内冻结）"
    if key == "worldview":
        return "世界页 · 世界观"
    if key == "relations":
        return "世界页 · 关系（t 时刻活跃）"
    if key == "negative":
        return "文风页负面清单 + 系统陈词"
    if key == "anti_pseudo_sensory":
        # 质感契约收编批：唯一权威在 services/style/texture_contracts.py
        # （文风模块管辖；支持按书覆盖，books.texture_contracts 列）
        return "文风模块 · 写作规矩"
    if key == "canon":
        return "真相层（含私有）" if "[private]" in (bundle.canon_context or "") else "真相层"
    if key == "secrets":
        # A1 私有通道：只可能来自世界实体（旧表 Character 无 visibility 列）
        return "世界实体 · 私有设定"
    if key == "author_samples" and scene_hint == "dialogue":
        # C2 场景判定可见性（B2 §5.2 验收「直读换上了哪条样本」）：对话场景
        # 加成激活时徽标注明；general/空时徽标与旧版逐一致（零变化）
        return "文风样本库 · 对话场景优先"
    return {
        "style_positive": "文风卡",
        "author_samples": "文风样本库",
        "echoes": "记忆召回",
        "spatial": "世界比例尺",
    }.get(key, "")


def _trim_note(entries_total: int, entries_kept: int) -> str:
    """被裁信息人话文案（A3b 预算条旁的「哪块从几条减到几条」）。"""
    if entries_kept <= 0:
        return f"预算超支，整块缺席（原 {entries_total} 条）"
    return f"预算超支，{entries_total} 条 → {entries_kept} 条"


# ============================================================
# 战局态势简报（2026-09-15 轻量化 · docs/reports/ai-view-briefing-feasibility.md）
# 从装配快照提炼结构化五行（零 LLM、零新增查询——全部是装配顺产副产品）。
# 行级静音契约：数据缺失的行不进 briefing dict（exclude_none 省略键）。
# ============================================================

def _brief_clip(s: str, n: int) -> str:
    """简报条目截断（保一个省略号位）。"""
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _briefing_scene(ctx: StitchContext, bridge: bool) -> Optional[dict]:
    """场景行：光标派生取景（含钉回退，derived 标志区分）> 本章钉名册直查。"""
    sc = ctx.active_scene or {}
    name = str(sc.get("loc_name") or "").strip()
    if name:
        return {
            "name": name,
            "derived": bool(sc.get("derived")),
            "via": str(sc.get("via") or ""),
            "bridge": bridge,
        }
    # active_scene=None（空章装配跳过派生）或派生回退未带名：名册直查章钉
    pin = str(getattr(getattr(ctx.bundle, "chapter", None), "scene_location_id", None) or "")
    if pin:
        for loc in (getattr(ctx.bundle, "locations", None) or []):
            if str(getattr(loc, "id", "") or "") == pin:
                nm = str(getattr(loc, "name", "") or "").strip()
                if nm:
                    return {"name": nm, "derived": False, "via": "", "bridge": bridge}
    return None


def _briefing_onstage(ctx: StitchContext, recent_text: str) -> tuple:
    """在场人物/焦点物件：复用 dock 在场投影纯函数（同一名册同一推演，零新查询）。

    退化梯子同 dock：legacy 书（world_sourced=False）恒 (None, None)——
    简报两行不渲染，不回退旧表（旧表无在场语义）。
    """
    bundle = ctx.bundle
    if not getattr(bundle, "world_sourced", False):
        return None, None
    loc_id = ctx.active_loc_id or str(
        getattr(getattr(bundle, "chapter", None), "scene_location_id", None) or ""
    )
    try:
        # 惰性 import 防反向依赖成环（services/adaptive → context 已有正向边）
        from backend.services.adaptive.components.dock_generator import onstage_projection

        proj = onstage_projection(bundle, loc_id, recent_text)
    except Exception:
        proj = None
    if not proj:
        return None, None
    onstage: List[str] = []
    for ent in (proj.get("entities") or []):
        nm = str(ent.get("name") or "").strip()
        if not nm:
            continue
        state = str(ent.get("state") or "").strip()
        onstage.append(f"{nm}（{state}）" if state else nm)
    props: List[str] = []
    for p in (proj.get("props") or []):
        nm = str(p.get("name") or "").strip()
        if not nm:
            continue
        desc = str(p.get("desc") or "").strip()
        props.append(f"{nm}——{desc[:18]}" if desc else nm)
    return (onstage or None), (props or None)


def _briefing_secrets(ctx: StitchContext) -> Optional[List[str]]:
    """守死秘密摘要：整人私有通道 + 字段级 secret（半露 partial 不算守死，不入行）。"""
    out: List[str] = []
    for s in (getattr(ctx.bundle, "character_secrets", None) or []):
        if not isinstance(s, dict):
            continue
        nm = str(s.get("name") or "").strip()
        text = str(s.get("text") or "").strip()
        if not nm and not text:
            continue
        out.append(_brief_clip(f"{nm}：{text}" if nm else text, 36))
    for fl in (getattr(ctx.bundle, "field_layer_secrets", None) or []):
        if not isinstance(fl, dict) or str(fl.get("level") or "") != "secret":
            continue
        head = "·".join(x for x in (
            str(fl.get("name") or "").strip(), str(fl.get("label") or "").strip(),
        ) if x)
        text = str(fl.get("text") or "").strip()
        if not head and not text:
            continue
        out.append(_brief_clip(f"{head}：{text}" if head else text, 36))
    return out[:6] or None


def _briefing_intent(ctx: StitchContext) -> tuple:
    """引力行：装配意图（request/outline/inferred/baton）> 章级 spine 打算（作者亲笔）。

    spine 意图不走 chapter_intent（它经知识平面温卡注入 system 侧），简报侧
    直接读 chapters.spine 补位——装配时零成本，且与温卡同一事实源。
    """
    if (ctx.chapter_intent or "").strip():
        return _brief_clip(ctx.chapter_intent, 80), (ctx.intent_source or "")
    spine = getattr(getattr(ctx.bundle, "chapter", None), "spine", None)
    if isinstance(spine, dict):
        text = str(spine.get("intent") or "").strip()
        if text:
            return _brief_clip(text, 80), "spine"
    return None, None


def _build_briefing(ctx: StitchContext, bridge: bool = False, recent_text: str = "") -> Dict[str, Any]:
    """简报组装（纯函数，装配快照 → 结构化五行；行空不入 dict）。"""
    briefing: Dict[str, Any] = {}
    scene = _briefing_scene(ctx, bridge)
    if scene:
        briefing["scene"] = scene
    onstage, props = _briefing_onstage(ctx, recent_text)
    if onstage:
        briefing["onstage"] = onstage
    if props:
        briefing["props"] = props
    secrets = _briefing_secrets(ctx)
    if secrets:
        briefing["secrets"] = secrets
    intent, source = _briefing_intent(ctx)
    if intent:
        briefing["intent"] = intent
        if source:
            briefing["intent_source"] = source
    return briefing


def build_context_preview(
    ctx: StitchContext,
    mode: str,
    bridge: bool = False,
    recent_text: str = "",
) -> Dict[str, Any]:
    """把装配快照转成预览 JSON（块序=注入序；空块原样返回，前端静音不渲染）。

    A3b：每块带 budget_chars（该块配额=budget.BLOCK_CHAR_BUDGETS 常量上限）与
    trimmed（被裁信息；无裁剪省略该键）——预览即调参界面，占用条与被裁事件
    与真实注入同源（system_blocks_with_usage 同一渲染函数）。

    briefing（2026-09-15 轻量化）：同一装配快照的结构化提炼（零 LLM 零新
    查询）。bridge=光标中插态标记（preview 路由按 after_cursor 传入）；
    recent_text=光标前窗口（在场投影的提及判定源，与 dock 心跳同角色）。
    两参缺省=纯函数旧路径（既有单测直调两参签名零破坏）。
    """
    rendered, usages = ctx.system_blocks_with_usage()
    usage_by_key = {u.key: u for u in usages} if usages is not None else {}
    blocks: List[Dict[str, Any]] = []
    for key, content in rendered:
        block: Dict[str, Any] = {
            "key": key,
            "title": _BLOCK_TITLES.get(key, key),
            "content": content,
            "chars": len(content),
            "source": _block_source(key, ctx.bundle, ctx.scene_hint),
            "budget_chars": usage_by_key[key].budget_chars if key in usage_by_key else 0,
        }
        usage = usage_by_key.get(key)
        if usage is not None and usage.trimmed:
            block["trimmed"] = _trim_note(usage.entries_total, usage.entries_kept)
        blocks.append(block)
    return {
        "mode": mode,
        "blocks": blocks,
        "total_chars": sum(b["chars"] for b in blocks),
        "world_time": ctx.bundle.world_time,
        "world_time_source": ctx.bundle.world_time_source,
        "world_sourced": ctx.bundle.world_sourced,
        # 战局态势简报（结构化提炼层；行空不入 dict，exclude_none 省略）
        "briefing": _build_briefing(ctx, bridge=bridge, recent_text=recent_text),
        # 知识平面审计面（v3.1 §5 纠正回路②）：未选清单含原因——完备性
        # 从暗箱变成可审计、可申诉；前端未消费前为向后兼容增量字段
        "unselected": ctx.kg.unselected[:60],
        "selected_keys": ctx.kg.selected_keys[:60],
    }
