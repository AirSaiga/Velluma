# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——完稿后单场局部修订（剧情地图工作台 MVP）。

流程：revise（LLM 产候选，存 story_state.revisions 为 pending，**不写 Chapter**）
→ 作者在原文/候选对照里比较 → apply（原子 CAS 替换该场 HTML，平移后续场偏移、
按新全文重算 generated_chars、同步 checkpoint hash 与场摘要，报告标「局部修订
未重检」）或 discard（放弃候选，不改正文）。纯状态变换见 state.py。

红线：
- 只在 completed / completed_with_warnings 可用；run → chapter → book 归属与
  scene 归属全部校验；
- 候选带 base_content_hash：生成时正文必须与检查点一致；采纳时再验一次——
  候选生成后作者改稿（或别场先被采纳）一律 409，绝不覆盖手编；
- pending 才可采纳/放弃；applied 只留审计，不可重复应用；
- 复用冻结文风快照（style_snapshot）与 GenerationRun 记录（stage=
  short_story.revise，creative 槽），不新增模型槽位；采纳本身不调模型；
- 同一 run 的修订动作进程内串行（story_state 整列回写，防并发互相覆盖）。
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import update as _sa_update

from backend.models import Chapter, ShortStoryRun

from . import state as S
from . import prompts as P
from . import service as svc
from .runner import _clean_scene_text
from .service import ShortStoryError

# 候选产出的 token 预算（中文≈1~2 token/字；放慢至多两倍）
REVISION_MIN_TOKENS = 2000
REVISION_MAX_TOKENS = 8192
REVISION_TEMPERATURE = 0.6
# 作者补充要求上限（超出截断，不拒绝）
REVISION_INSTRUCTION_MAX = 500

# 进程内「同 run 修订串行」锁（story_state 整列回写；桌面单进程足够）
_RUN_LOCKS: Dict[str, asyncio.Lock] = {}


def _lock(run_id: str) -> asyncio.Lock:
    lock = _RUN_LOCKS.get(run_id)
    if lock is None:
        lock = asyncio.Lock()
        _RUN_LOCKS[run_id] = lock
    return lock


def _visible_chars(text: Optional[str]) -> int:
    """长度闸门口径：去空白后的字符数（收紧「不许变长」不受换行/空格干扰）。"""
    return len(re.sub(r"\s+", "", text or ""))


def _max_tokens(original_plain: str, mode: str) -> int:
    mult = 2.5 if mode == "expand" else 1.5
    want = int(len(original_plain) * mult * 1.6) + 600
    return min(REVISION_MAX_TOKENS, max(REVISION_MIN_TOKENS, want))


# ============================================================
# 归属 / 状态校验（三条端点共用）
# ============================================================

async def _load_scene_for_revision(
    db, run: ShortStoryRun, scene_id: str
) -> Tuple[Chapter, List[dict], int, Dict[str, Any]]:
    """状态闸 + 章节/书归属 + 场景归属。返回 (chapter, plan.scenes, 场下标, story_state)。"""
    if run.status not in S.REVISE_STATUSES:
        raise ShortStoryError(
            f"当前状态 {run.status} 不能做局部修订（只在完稿后可用）", 409,
        )
    chapter = await db.get(Chapter, run.chapter_id)
    if chapter is None or str(chapter.book_id) != str(run.book_id):
        raise ShortStoryError("章节不存在或不属于这本书", 404)
    plan = run.plan if isinstance(run.plan, dict) else {}
    scenes = [s if isinstance(s, dict) else {} for s in (plan.get("scenes") or [])]
    idx = next((i for i, s in enumerate(scenes) if s.get("id") == scene_id), None)
    if idx is None:
        raise ShortStoryError(f"scene_id 不存在: {scene_id}", 404)
    state = S.ensure_story_state(run.story_state)
    return chapter, scenes, idx, state


def _require_done_scene(state: Dict[str, Any], scene_id: str, idx: int) -> Dict[str, Any]:
    rec = state["scenes"].get(scene_id)
    if not isinstance(rec, dict) or rec.get("status") != "done":
        raise ShortStoryError(f"{S.scene_label(idx + 1)}没有生成稿，不能局部修订", 409)
    return rec


# ============================================================
# revise：LLM 产候选（不写 Chapter）
# ============================================================

async def revise_scene(
    db,
    run: ShortStoryRun,
    *,
    scene_id: str,
    mode: str,
    instruction: Optional[str] = None,
) -> ShortStoryRun:
    """生成一场的收紧/放慢候选并保存为 pending。失败抛 ShortStoryError（可见）。"""
    if mode not in S.REVISION_MODES:
        raise ShortStoryError("mode 只能是 tighten（收紧）或 expand（放慢）", 422)
    instruction = (instruction or "").strip()[:REVISION_INSTRUCTION_MAX]
    async with _lock(str(run.id)):
        # 等锁期间别的修订动作可能改了 story_state/状态：重读再判
        await db.refresh(run)
        chapter, scenes, idx, state = await _load_scene_for_revision(
            db, run, scene_id,
        )
        label = S.scene_label(idx + 1)
        rec = _require_done_scene(state, scene_id, idx)
        content = chapter.content_text or ""
        # 闸 1：生成候选时正文须与检查点一致（完稿后手改过=没有可信的场次范围）
        if not S.checkpoint_matches(state, content):
            raise ShortStoryError(
                "正文与运行检查点不一致（完稿后被手工修改过），局部修订只在生成稿"
                "原样保留时可用；请到写作台手动修改", 409,
            )
        original_html = S.read_scene_html(content, rec)
        if original_html is None or not original_html.strip():
            raise ShortStoryError(
                f"{label}没有原文定位（较早的生成记录不保存场次范围），无法做局部修订；"
                "可到写作台手动修改", 409,
            )
        original_plain = S.scene_html_to_plain(original_html)
        snapshot = run.style_snapshot or {}
        contract = run.story_contract or {}

        # 装配：设定面复用 assemble_stitch_context（红线：禁止平行实现），文风面
        # 全部来自冻结快照——与试写/正文同一份（局部修订不绕开冻结文风）。
        from backend.services.context.stitch_context import assemble_stitch_context

        svc.bind_trace(run)
        try:
            ctx = await assemble_stitch_context(
                str(run.chapter_id), mode="stitch", fragment="", rolling_prefix="", db=db,
            )
            style_system = P._blocks_to_system(
                style_positive=str(snapshot.get("style_positive") or ""),
                author_samples=[
                    s.get("content", "") for s in snapshot.get("samples", []) if s
                ],
                negative_patterns=snapshot.get("negative_patterns") or [],
                texture_contract_body=str(snapshot.get("texture_contract_body") or ""),
                kg=ctx.kg,
                proper_nouns=ctx.proper_nouns,
                canon_context=ctx.bundle.canon_context,
                character_secrets=ctx.bundle.character_secrets,
                spatial_brief=ctx.bundle.spatial_brief,
                scene_identity=f"短篇《{contract.get('title', '')}》{label}·局部修订",
            )
            task_system, user_prompt = P.build_revision_prompt(
                mode=mode,
                scene=scenes[idx],
                scene_plain=original_plain,
                instruction=instruction,
                preserve_items=P.card_preserve_items(scenes[idx]),
            )
            result = await svc.call_llm_recorded(
                db, run, stage="revise", slot="creative",
                system_prompt=style_system + "\n\n" + task_system,
                user_prompt=user_prompt,
                max_tokens=_max_tokens(original_plain, mode),
                temperature=REVISION_TEMPERATURE,
            )
        except ShortStoryError:
            raise
        except Exception as e:  # LLM / 装配异常：可见失败，不写假候选
            raise ShortStoryError(
                f"修订候选生成异常：{type(e).__name__}: {e}", 502,
            ) from e
        finally:
            svc.unbind_trace()

        candidate_plain = _clean_scene_text(result.content or "") if result is not None else ""
        if not svc.result_ok(result) or not candidate_plain:
            raise ShortStoryError(
                "候选生成失败：模型输出为空或被截断（可重试）", 502,
            )
        if candidate_plain == original_plain:
            raise ShortStoryError(
                "候选与原文相同，模型没有做修改（可补充一句要求后重试）", 502,
            )
        if mode == "tighten" and _visible_chars(candidate_plain) > _visible_chars(original_plain):
            raise ShortStoryError(
                "收紧后的候选反而变长了，已丢弃（可重试或补充要求）", 502,
            )

        record = S.new_revision(
            scene_id=scene_id,
            scene_index=idx + 1,
            mode=mode,
            instruction=instruction,
            original_html=original_html,
            html_start=rec["html_start"],
            html_end=rec["html_end"],
            base_content_hash=S.content_hash(content),
            candidate_plain=candidate_plain,
        )
        state = S.upsert_pending_revision(state, record)
        run.story_state = state
        await db.commit()
        await db.refresh(run)
        return run


# ============================================================
# apply：原子 CAS 替换该场（作者采纳才写 Chapter）
# ============================================================

async def apply_revision(db, run: ShortStoryRun, *, scene_id: str) -> ShortStoryRun:
    """采纳 pending 候选：CAS 替换该场 HTML 并同步偏移/字数/hash/摘要/报告。"""
    async with _lock(str(run.id)):
        await db.refresh(run)
        chapter, scenes, idx, state = await _load_scene_for_revision(
            db, run, scene_id,
        )
        label = S.scene_label(idx + 1)
        has_any = any(
            isinstance(r, dict) and r.get("scene_id") == scene_id
            for r in state["revisions"]
        )
        if not has_any:
            raise ShortStoryError(f"{label}没有修订候选", 404)
        record = S.pending_revision(state, scene_id)
        if record is None:
            raise ShortStoryError(f"{label}的候选已采纳过，不能重复采纳", 409)
        content = chapter.content_text or ""
        # 闸 2：候选生成后正文变过（作者手改 / 别场先采纳）→ 拒绝覆盖
        if S.content_hash(content) != record.get("base_content_hash"):
            raise ShortStoryError(
                "候选生成后正文已被修改，拒绝覆盖你的稿子；请重新生成候选", 409,
            )
        start, end = int(record["html_start"]), int(record["html_end"])
        if not (0 <= start <= end <= len(content)) or content[start:end] != record["original_html"]:
            raise ShortStoryError(
                "候选对应的原文范围与当前正文不一致，拒绝采纳；请重新生成候选", 409,
            )
        candidate_html = record["candidate_html"]
        new_content = content[:start] + candidate_html + content[end:]
        summary = S.revision_summary(
            record.get("candidate_text") or S.scene_html_to_plain(candidate_html),
            str(record.get("mode") or ""),
        )
        state = S.apply_revision_to_state(state, record, new_content_html=new_content, summary=summary)
        note = state["local_revision"]["note"]
        run.story_state = state
        run.report = S.mark_report_recheck(run.report, note)
        run.report["metrics"]["chars"] = state["generated_chars"]
        # 完稿「通过」不得在局部修订后继续冒充最新结论 → 带提醒完成
        if run.status == S.STATUS_COMPLETED:
            run.status = S.STATUS_COMPLETED_WARNINGS
        # CAS：仅当正文仍是刚才读到的原值时才落盘（同事务提交状态/报告/检查点）
        cas = await db.execute(
            _sa_update(Chapter)
            .where(Chapter.id == run.chapter_id)
            .where(Chapter.content_text == content)
            .values(content_text=new_content)
        )
        if (getattr(cas, "rowcount", 1) or 0) != 1:
            await db.rollback()
            raise ShortStoryError(
                "采纳时正文被并发修改（原子落盘未命中），未覆盖", 409,
            )
        await db.commit()
        await db.refresh(run)
        await db.refresh(chapter)
        return run


# ============================================================
# discard：放弃 pending 候选（不改正文）
# ============================================================

async def discard_revision(db, run: ShortStoryRun, *, scene_id: str) -> ShortStoryRun:
    """放弃该场 pending 候选：只摘 story_state 里的记录，Chapter 一字不动。"""
    async with _lock(str(run.id)):
        await db.refresh(run)
        _chapter, _scenes, idx, state = await _load_scene_for_revision(
            db, run, scene_id,
        )
        state, removed = S.remove_pending_revision(state, scene_id)
        if removed is None:
            raise ShortStoryError(
                f"{S.scene_label(idx + 1)}没有可放弃的候选", 404,
            )
        run.story_state = state
        await db.commit()
        await db.refresh(run)
        return run
