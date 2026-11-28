# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——API 面服务层（请求路径编排 + run 生命周期）。

后台逐场写正文见 runner.py（asyncio task + AsyncSessionLocal，不依赖
request session）。本模块只做：建 run（装配文风快照）、prepare（LLM 规范）、
契约保存、audition（试写）、start/cancel/resume 与 detail 序列化。
每次 LLM 调用经 RunRecorder 记录并 flush，stage=short_story.*，trace
run_id=short_<id>。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from backend.database import AsyncSessionLocal  # 测试可 monkeypatch 本模块属性
from backend.models import Book, Chapter, ShortStoryRun
from backend.services.llm.client import call_llm_with_usage
from backend.services.observability.run_recorder import RunRecorder
from backend.services.observability.run_trace import create_trace, clear_trace
from backend.services.context.stitch_context import assemble_stitch_context

from . import state as S
from .style_snapshot import build_style_snapshot
from . import prompts as P

logger = logging.getLogger("backend.services.workflows.short_story")

# 场景生成重试（每场有限重试；attempts 上限）
MAX_SCENE_ATTEMPTS = 3
# 试写字数带
AUDITION_MIN_CHARS = 200   # 下限放宽到 200：模型浮动不误杀；名义 300-500
AUDITION_MAX_CHARS = 900


class ShortStoryError(Exception):
    """业务失败（路由层转 HTTPException，message 对作者可见）。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def trace_run_id(run: ShortStoryRun) -> str:
    return f"short_{run.id}"


# ============================================================
# 查询与序列化
# ============================================================

async def get_run(db, run_id: str) -> Optional[ShortStoryRun]:
    result = await db.execute(
        select(ShortStoryRun).where(ShortStoryRun.id == run_id)
    )
    return result.scalar_one_or_none()


async def get_latest_run(db, book_id: str) -> Optional[ShortStoryRun]:
    result = await db.execute(
        select(ShortStoryRun)
        .where(ShortStoryRun.book_id == book_id)
        .order_by(ShortStoryRun.created_at.desc(), ShortStoryRun.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def serialize_run_detail(db, run: ShortStoryRun) -> Dict[str, Any]:
    """统一 run detail（API 契约唯一出口；content_text 取 Chapter 原文 HTML）。"""
    chapter = await db.get(Chapter, run.chapter_id)
    plan = run.plan if isinstance(run.plan, dict) else {}
    scenes = plan.get("scenes") if isinstance(plan.get("scenes"), list) else []
    story_state = S.ensure_story_state(run.story_state)
    return {
        "id": str(run.id),
        "book_id": str(run.book_id),
        "chapter_id": str(run.chapter_id),
        "status": run.status,
        "mode": run.mode,
        "target_chars": run.target_chars,
        "brief": run.brief or {},
        "story_contract": run.story_contract or {},
        "plan": plan,
        "style_snapshot": run.style_snapshot or {},
        "audition": run.audition,
        "story_state": story_state,
        "current_scene": run.current_scene or 0,
        "total_scenes": len(scenes),
        "generated_chars": story_state.get("generated_chars", 0),
        "content_text": (chapter.content_text if chapter is not None else None) or "",
        "report": run.report,
        "error": run.error,
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
    }


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


# ============================================================
# LLM 调用（RunRecorder 记录 + flush）
# ============================================================

async def flush_recorder(recorder: RunRecorder, db=None) -> None:
    """把 recorder 缓冲落库 generation_runs（不丢账：失败塞回）。"""
    records = recorder.drain()
    if not records:
        return
    tmp = RunRecorder(chapter_id=recorder.chapter_id, run_id=recorder.run_id)
    tmp.restore(records)
    try:
        if db is not None:
            await tmp.flush_to_db(db)
            await db.commit()
        else:
            async with AsyncSessionLocal() as session:
                await tmp.flush_to_db(session)
                await session.commit()
    except Exception as e:  # pragma: no cover - 落库防御
        recorder.restore(records)
        logger.warning(f"[ShortStory] 用量落库失败（塞回缓冲）: {e}")


async def call_llm_recorded(
    db,
    run: ShortStoryRun,
    *,
    stage: str,
    slot: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 8192,
    temperature: float = 0.7,
) -> Any:
    """单次 LLM 调用 + 记录 + flush（stage=short_story.<stage>）。

    Raises: LLM 调用异常原样上抛（调用方决定状态转移）。
    """
    recorder = RunRecorder(chapter_id=str(run.chapter_id), run_id=trace_run_id(run))
    async with recorder.record_call(stage=f"short_story.{stage}", model_slot=slot) as ctx:
        result = await call_llm_with_usage(
            system_prompt, user_prompt,
            model_type=slot,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        ctx.set_result(result)
    await flush_recorder(recorder, db=db)
    return result


def result_ok(result: Any) -> bool:
    """成功判据：非空正文且 finish_reason 不是 length（空正文/截断不算成功）。"""
    content = getattr(result, "content", None)
    text = content if isinstance(content, str) else ""
    return bool(text.strip()) and getattr(result, "finish_reason", None) != "length"


def bind_trace(run: ShortStoryRun) -> None:
    """绑定 run 级 trace（logs/trace_short_<id>.jsonl）；测试可 monkeypatch。"""
    create_trace(trace_run_id(run), "short_story", str(run.chapter_id))


def unbind_trace() -> None:
    clear_trace()


# ============================================================
# 创建 run
# ============================================================

async def create_run(
    db, book_id: str, chapter_id: str, brief: dict
) -> ShortStoryRun:
    """POST /runs：校验归属 + brief，装配冻结文风快照，状态 created。"""
    book = await db.get(Book, book_id)
    if book is None:
        raise ShortStoryError("书籍不存在", 404)
    chapter = await db.get(Chapter, chapter_id)
    if chapter is None or str(chapter.book_id) != str(book_id):
        raise ShortStoryError("章节不存在或不属于这本书", 404)
    try:
        clean_brief = S.validate_brief(brief)
    except ValueError as e:
        raise ShortStoryError(str(e), 422)

    snapshot = await build_style_snapshot(db, book_id, chapter_id)
    run = ShortStoryRun(
        book_id=book.id,
        chapter_id=chapter.id,
        status=S.STATUS_CREATED,
        mode="short",
        target_chars=clean_brief["target_chars"],
        brief=clean_brief,
        style_snapshot=snapshot,
        story_state=S.new_story_state(),
        current_scene=0,
        cancel_requested=False,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


# ============================================================
# prepare：LLM 生成规范（story_contract + plan + questions）
# ============================================================

async def prepare_run(db, run: ShortStoryRun) -> ShortStoryRun:
    """失败返回可见错误（run.error + 异常），绝不写假方案。"""
    if run.status not in S.PREPARABLE_STATUSES:
        raise ShortStoryError(f"当前状态 {run.status} 不能 prepare", 409)
    bind_trace(run)
    try:
        system_prompt, user_prompt = P.build_prepare_prompt(
            run.brief or {}, run.target_chars
        )
        result = await call_llm_recorded(
            db, run, stage="prepare", slot="reasoning",
            system_prompt=system_prompt, user_prompt=user_prompt,
            max_tokens=8192, temperature=0.5,
        )
        parsed = S.parse_prepare_output(result.content or "")
        if parsed is None or not result_ok(result):
            raise ShortStoryError(
                "prepare 失败：模型输出无法解析为规范 JSON（可重试）", 502
            )
        try:
            contract = S.normalize_contract(parsed["story_contract"])
            contract["questions"] = [
                str(q) for q in parsed.get("questions", []) if str(q).strip()
            ][:5]
            plan = S.normalize_plan(parsed["plan"], run.target_chars)
        except ValueError as e:
            raise ShortStoryError(f"prepare 失败：方案结构不合法（{e}）", 502)

        run.story_contract = contract
        run.plan = plan
        run.status = S.STATUS_CONTRACT_REVIEW
        run.error = None
        run.current_scene = 0
        run.story_state = S.new_story_state()
        await db.commit()
        await db.refresh(run)
        return run
    except ShortStoryError as e:
        run.error = e.message
        await db.commit()
        raise
    except Exception as e:  # LLM 异常等
        run.error = f"prepare 异常：{type(e).__name__}: {e}"
        await db.commit()
        raise ShortStoryError(run.error, 502) from e
    finally:
        unbind_trace()


# ============================================================
# 契约保存（作者编辑）
# ============================================================

async def save_contract(
    db, run: ShortStoryRun, story_contract: dict, plan: dict
) -> ShortStoryRun:
    if run.status not in (S.STATUS_CONTRACT_REVIEW, S.STATUS_STYLE_REVIEW):
        raise ShortStoryError(f"当前状态 {run.status} 不能保存约定", 409)
    try:
        contract = S.normalize_contract(story_contract)
        # 保留已有 questions（作者编辑体不带时不清空）
        if "questions" not in contract and isinstance(run.story_contract, dict):
            contract["questions"] = run.story_contract.get("questions", [])
        norm_plan = S.normalize_plan(plan, run.target_chars)
    except ValueError as e:
        raise ShortStoryError(str(e), 422)
    run.story_contract = contract
    run.plan = norm_plan
    # 试写后改约定：旧试写确认作废，退回 contract_review 重新试写
    audition = run.audition if isinstance(run.audition, dict) else {}
    if audition.get("ok"):
        new_fp = S.contract_fingerprint(run.story_contract or {}, run.plan or {})
        if new_fp != audition.get("contract_fingerprint"):
            run.audition = None
            run.status = S.STATUS_CONTRACT_REVIEW
    await db.commit()
    await db.refresh(run)
    return run


# ============================================================
# audition：文风试写（不写 Chapter）
# ============================================================

async def audition_run(
    db,
    run: ShortStoryRun,
    *,
    scene_id: Optional[str],
    story_contract: Optional[dict] = None,
    plan: Optional[dict] = None,
) -> ShortStoryRun:
    if run.status not in S.AUDITIONABLE_STATUSES:
        raise ShortStoryError(f"当前状态 {run.status} 不能试写", 409)

    # 保存最新约定（作者可能在试写前改约定；计划预算确定性归一）+
    # 记录指纹——start 时归一化后比对，防「旧试写确认覆盖新方案」。
    if story_contract is not None or plan is not None:
        try:
            if story_contract is not None:
                run.story_contract = S.normalize_contract(story_contract)
            if plan is not None:
                run.plan = S.normalize_plan(plan, run.target_chars)
        except ValueError as e:
            raise ShortStoryError(str(e), 422)
    fingerprint = S.contract_fingerprint(run.story_contract or {}, run.plan or {})

    scenes = (run.plan or {}).get("scenes") or []
    scene = None
    if scene_id:
        scene = next((s for s in scenes if s.get("id") == scene_id), None)
        if scene is None:
            raise ShortStoryError(f"scene_id 不存在: {scene_id}", 404)
    elif scenes:
        scene = scenes[0]

    bind_trace(run)
    try:
        # 设定/文风装配复用 assemble_stitch_context（红线：禁止平行实现）；
        # 文风块以 run 冻结快照覆盖（试写与正式生成同一份快照=所见即所得）。
        ctx = await assemble_stitch_context(
            str(run.chapter_id), mode="stitch", fragment="", rolling_prefix="", db=db,
        )
        snapshot = run.style_snapshot or {}
        system_prompt = P._blocks_to_system(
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
            scene_identity=f"短篇试写：{(run.brief or {}).get('title', '')}".strip("："),
        )
        sys_p, user_p = P.build_audition_prompt(
            story_contract=run.story_contract or {},
            scene=scene,
            brief_premise=str((run.brief or {}).get("premise", "")),
        )
        result = await call_llm_recorded(
            db, run, stage="audition", slot="creative",
            system_prompt=system_prompt + "\n\n" + sys_p,
            user_prompt=user_p,
            max_tokens=3000, temperature=0.7,
        )
        text = (result.content or "").strip()
        if not result_ok(result):
            raise ShortStoryError("试写失败：模型输出为空或被截断（可重试）", 502)
        chars = len(text)
        if chars < AUDITION_MIN_CHARS or chars > AUDITION_MAX_CHARS:
            raise ShortStoryError(
                f"试写失败：产出 {chars} 字，超出 {AUDITION_MIN_CHARS}~{AUDITION_MAX_CHARS} 字带（可重试）",
                502,
            )
        run.audition = {
            "scene_id": scene.get("id") if scene else None,
            "text": text,
            "chars": chars,
            "sample_ids": list(snapshot.get("sample_ids") or []),
            "ok": True,
            "contract_fingerprint": fingerprint,
        }
        run.status = S.STATUS_STYLE_REVIEW
        run.error = None
        await db.commit()
        await db.refresh(run)
        return run
    except ShortStoryError as e:
        run.error = e.message
        await db.commit()
        raise
    except Exception as e:
        run.error = f"试写异常：{type(e).__name__}: {e}"
        await db.commit()
        raise ShortStoryError(run.error, 502) from e
    finally:
        unbind_trace()


# ============================================================
# start / cancel / resume
# ============================================================

def _checkpoint_guard(run: ShortStoryRun, chapter: Chapter) -> None:
    """启动/恢复闸：仅允许空稿或与检查点 hash 一致（作者改过正文=409）。"""
    story_state = S.ensure_story_state(run.story_state)
    if not S.checkpoint_matches(story_state, chapter.content_text):
        raise ShortStoryError(
            "章节正文与运行检查点不一致（作者已修改正文），拒绝覆盖；"
            "请新建 run 或把正文恢复原状", 409,
        )


async def start_run(
    db, run: ShortStoryRun, *, story_contract: Optional[dict],
    plan: Optional[dict], style_approved: bool,
):
    """启动后台逐场写作。返回 (run, task)。"""
    if run.status == S.STATUS_WRITING:
        return run, None  # 已在运行：幂等返回当前状态
    if run.status not in (S.STATUS_STYLE_REVIEW,):
        raise ShortStoryError(f"当前状态 {run.status} 不能开始写作", 409)
    if not style_approved:
        raise ShortStoryError("style_approved 必须为 true（文风试写确认后才能开始）", 422)
    audition = run.audition if isinstance(run.audition, dict) else None
    if not (audition and audition.get("ok")):
        raise ShortStoryError("没有成功的试写记录，不能开始写作", 409)
    # 先在局部归一化，指纹过闸后再落 run——409 不留下半改状态
    new_contract = run.story_contract or {}
    new_plan = run.plan or {}
    if story_contract is not None or plan is not None:
        try:
            if story_contract is not None:
                new_contract = S.normalize_contract(story_contract)
            if plan is not None:
                new_plan = S.normalize_plan(plan, run.target_chars)
        except ValueError as e:
            raise ShortStoryError(str(e), 422)
    # 一致性闸（无条件）：无论 start 是否提交 payload，都按归一化后的
    # 约定/计划计算指纹与 audition 比对——audition 保存过新方案但试写失败
    # 留下旧 audition 时，空 payload 也不能绕过。
    audition_fp = (audition or {}).get("contract_fingerprint")
    current_fp = S.contract_fingerprint(new_contract, new_plan)
    if not audition_fp or current_fp != audition_fp:
        raise ShortStoryError("方案已修改，请重新试写", 409)
    run.story_contract = new_contract
    run.plan = new_plan
    chapter = await db.get(Chapter, run.chapter_id)
    if chapter is None:
        raise ShortStoryError("章节不存在", 404)
    _checkpoint_guard(run, chapter)

    run.status = S.STATUS_WRITING
    run.cancel_requested = False
    run.error = None
    await db.commit()
    await db.refresh(run)

    from . import runner
    task = runner.start_background_run(str(run.id))
    return run, task


async def cancel_run(db, run: ShortStoryRun) -> ShortStoryRun:
    """取消：保留已有稿（checkpoint 不动）；运行中由 runner 落 cancelled。"""
    if run.status not in S.CANCELLABLE_STATUSES:
        # 终态（completed*/已 cancelled）幂等返回
        return run
    from . import runner
    run.cancel_requested = True
    if runner.is_running(str(run.id)):
        await db.commit()  # runner 在下一场边界读到并落 cancelled
        await db.refresh(run)
        return run
    if run.status in S.ACTIVE_STATUSES:
        # 无活任务但状态是活跃态（重启孤儿）——直接落 interrupted，
        # 保留可恢复语义
        run.status = S.STATUS_INTERRUPTED
        run.error = "取消请求时无运行中的任务（可能进程重启），已标记 interrupted"
    else:
        run.status = S.STATUS_CANCELLED
    await db.commit()
    await db.refresh(run)
    return run


async def resume_run(db, run: ShortStoryRun):
    """恢复 failed/interrupted/cancelled 的运行：从检查点续写，不重复追加。"""
    if run.status in S.RUNNING_STATUSES:
        return run, None  # 运行中：返回当前状态
    if run.status not in S.RESUMABLE_STATUSES:
        raise ShortStoryError(f"当前状态 {run.status} 不能恢复", 409)
    if not (run.plan and run.plan.get("scenes")):
        raise ShortStoryError("没有可执行的分场计划", 409)
    audition = run.audition if isinstance(run.audition, dict) else None
    if not (audition and audition.get("ok")):
        raise ShortStoryError("没有成功的试写记录，不能恢复写作", 409)
    chapter = await db.get(Chapter, run.chapter_id)
    if chapter is None:
        raise ShortStoryError("章节不存在", 404)
    _checkpoint_guard(run, chapter)

    run.status = S.STATUS_WRITING
    run.cancel_requested = False
    run.error = None
    await db.commit()
    await db.refresh(run)

    from . import runner
    task = runner.start_background_run(str(run.id))
    return run, task
