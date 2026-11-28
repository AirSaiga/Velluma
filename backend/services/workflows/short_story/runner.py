# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""短篇一次性交付——后台无人值守 runner。

asyncio task + AsyncSessionLocal（每场独立事务与检查点，绝不依赖 request
session）。语义：
- plan.scenes 顺序执行；已 done 的场景（story_state.scenes）跳过——恢复
  不重复追加；
- 写前文带 story_contract、当前 scene、story_state 摘要、正文尾部；未来
  场景只给标题+一句话目标（细节裁剪）；
- 每场生成后更新摘要与剩余预算，保存 scene.status/sample_ids/attempts；
- Chapter.content_text 是唯一正文，追加 HTML 逐段转义；
- 追加前重验检查点 hash：作者改过正文 → 立即 failed（不覆盖作者稿）；
- 取消/异常：保留已写正文与检查点，状态 cancelled/failed；
- 全部场完成 → 整篇审计（reasoning JSON + 确定性禁词扫描）→
  completed / completed_with_warnings；正文永不自动 published。

正文生成不调用 deai（≤100 字契约窗的短稿挂点，长场景不用）。
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from backend.database import AsyncSessionLocal  # 测试可 monkeypatch 本模块属性
from backend.models import Chapter, ShortStoryRun
from backend.services.llm.client import call_llm_with_usage
from backend.services.observability.run_recorder import RunRecorder
from backend.services.observability.run_trace import create_trace, clear_trace, trace_event
from backend.services.utils.json_safe import parse_json_safe
from backend.services.utils.html_text import html_to_plain

from . import state as S
from . import prompts as P
from .service import (
    flush_recorder,
    result_ok,
    trace_run_id,
)

logger = logging.getLogger("backend.services.workflows.short_story")

MAX_SCENE_ATTEMPTS = 3
# 逐场正文的已写正文纯文本尾窗（喂 prompt 的裁剪窗）
SCENE_TAIL_PROMPT_CHARS = 1200

# 进程内运行任务登记（lifespan 关闭时取消）
_TASKS: Dict[str, asyncio.Task] = {}


def is_running(run_id: str) -> bool:
    task = _TASKS.get(run_id)
    return task is not None and not task.done()


def start_background_run(run_id: str) -> asyncio.Task:
    """启动（或复用）后台写作任务。"""
    existing = _TASKS.get(run_id)
    if existing is not None and not existing.done():
        return existing

    task = asyncio.get_running_loop().create_task(_run_wrapper(run_id))
    _TASKS[run_id] = task
    return task


def _run_wrapper(run_id: str):
    async def _inner():
        try:
            await run_short_story(run_id)
        except Exception as e:  # pragma: no cover - 顶层兜底
            logger.error(f"[ShortStory] run {run_id} 顶层异常: {e}")
        finally:
            _TASKS.pop(run_id, None)
    return _inner()


async def cancel_all_tasks() -> int:
    """进程关闭时取消全部在飞短篇任务（保留检查点，重启后标 interrupted）。"""
    n = 0
    for run_id, task in list(_TASKS.items()):
        if not task.done():
            task.cancel()
            n += 1
        _TASKS.pop(run_id, None)
    return n


async def mark_interrupted_runs() -> int:
    """lifespan 启动钩子：writing/auditing 标 interrupted，不自动续跑。"""
    from backend.models import ShortStoryRun as _Run
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(_Run).where(_Run.status.in_(list(S.ACTIVE_STATUSES)))
        )
        runs = result.scalars().all()
        for run in runs:
            run.status = S.STATUS_INTERRUPTED
            run.error = run.error or "进程重启，运行中断（可恢复）"
        if runs:
            await db.commit()
        return len(runs)


# ============================================================
# 主循环
# ============================================================

async def run_short_story(run_id: str) -> None:
    """无人值守逐场写完 + 整篇审计。每场独立 session/事务。"""
    # trace 在拿到真实 chapter_id 后绑定（run 不存在则不落 trace 文件）
    try:
        async with AsyncSessionLocal() as db:
            run = await db.get(ShortStoryRun, run_id)
            if run is None:
                logger.warning(f"[ShortStory] run 不存在: {run_id}")
                return
            chapter_id = str(run.chapter_id)
        create_trace(f"short_{run_id}", "short_story", chapter_id)
        trace_event("run_start", run_id=run_id)
        # ---- 冻结装配（一次性读出，后续每场不再回查文风面）----
        async with AsyncSessionLocal() as db:
            run = await db.get(ShortStoryRun, run_id)
            if run is None:
                logger.warning(f"[ShortStory] run 不存在: {run_id}")
                return
            snapshot = run.style_snapshot or {}
            contract = run.story_contract or {}
            plan = run.plan or {}
            scenes = plan.get("scenes") or []
            target = run.target_chars
        if not scenes:
            await _finalize_failed(run_id, "分场计划为空")
            return

        for index, scene in enumerate(scenes):
            scene_id = scene.get("id") or f"scene_{index + 1}"
            async with AsyncSessionLocal() as db:
                run = await db.get(ShortStoryRun, run_id)
                if run is None:
                    return
                if run.cancel_requested:
                    await _set_status(db, run, S.STATUS_CANCELLED, "作者取消")
                    return
                if run.status not in (S.STATUS_WRITING,):
                    # 被外部改态（如 cancel 直接落终态）——让位
                    return
                story_state = S.ensure_story_state(run.story_state)
                if story_state["scenes"].get(scene_id, {}).get("status") == "done":
                    run.current_scene = index + 1
                    await db.commit()
                    continue  # 恢复路径：跳过已完成场，不重复追加

                await _write_scene(
                    db, run, scene=scene, index=index, total=len(scenes),
                    snapshot=snapshot, contract=contract, story_state=story_state,
                )

        # ---- 全部场完成 → 审计 ----
        async with AsyncSessionLocal() as db:
            run = await db.get(ShortStoryRun, run_id)
            if run is None:
                return
            if run.cancel_requested:
                await _set_status(db, run, S.STATUS_CANCELLED, "作者取消")
                return
            if run.status != S.STATUS_WRITING:
                return
            run.status = S.STATUS_AUDITING
            await db.commit()
        await _audit_run(run_id)
    except asyncio.CancelledError:
        # 关闭/取消：保留检查点，标 interrupted（可恢复）
        try:
            await _set_status_by_id(run_id, S.STATUS_INTERRUPTED, "任务被取消（可恢复）")
        except Exception:  # pragma: no cover
            pass
        raise
    except Exception as e:
        logger.error(f"[ShortStory] run {run_id} 异常: {e}")
        await _finalize_failed(run_id, f"{type(e).__name__}: {e}")
    finally:
        clear_trace()


# ============================================================
# 单场写作（每场独立事务；LLM 调用在事务外）
# ============================================================

async def _write_scene(
    db, run: ShortStoryRun, *, scene: dict, index: int, total: int,
    snapshot: dict, contract: dict, story_state: dict,
) -> None:
    scene_id = scene.get("id") or f"scene_{index + 1}"
    chapter = await db.get(Chapter, run.chapter_id)
    if chapter is None:
        await _set_status(db, run, S.STATUS_FAILED, "章节不存在")
        return

    recorder = RunRecorder(chapter_id=str(run.chapter_id), run_id=trace_run_id(run))
    trace_event("scene_start", scene_id=scene_id, index=index)
    attempts = 0
    last_err = ""
    while attempts < MAX_SCENE_ATTEMPTS:
        attempts += 1
        # 追加前重验检查点（作者中途改稿=拒绝覆盖）
        chapter = await db.get(Chapter, run.chapter_id)
        story_state = S.ensure_story_state(run.story_state)
        if not S.checkpoint_matches(story_state, chapter.content_text):
            await _set_status(
                db, run, S.STATUS_FAILED,
                f"第 {index + 1} 场写入前检查点不一致（作者修改过正文），已停止",
            )
            return
        try:
            system_prompt, user_prompt = await _build_scene_system_user(
                db=db, run=run, snapshot=snapshot, contract=contract,
                scene=scene, index=index, total=total,
                story_state=story_state, chapter=chapter,
            )
        except Exception as e:
            # 装配失败（assemble 降级路径之外的真实异常）——按失败处理
            await _set_status(db, run, S.STATUS_FAILED, f"上下文装配失败: {e}")
            return

        try:
            async with recorder.record_call(
                stage="short_story.scene", model_slot="creative",
            ) as ctx:
                result = await call_llm_with_usage(
                    system_prompt, user_prompt,
                    model_type="creative", temperature=0.75,
                    max_tokens=_scene_max_tokens(scene),
                )
                ctx.set_result(result)
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            logger.warning(f"[ShortStory] 场 {scene_id} 第 {attempts} 次调用失败: {e}")
            continue

        text = (result.content or "").strip()
        if not result_ok(result):
            last_err = "空正文或被截断（finish_reason=length）"
            logger.warning(f"[ShortStory] 场 {scene_id} 第 {attempts} 次产出不合格: {last_err}")
            continue

        # ---- 产出合格：摘要 + 追加 + 检查点（同一事务）----
        scene_plain = _clean_scene_text(text)
        summary = await _summarize_scene(db, run, scene, scene_plain, recorder)
        # 追加 = 原子 compare-and-swap：独立新 session 重读正文（本场事务的
        # 读快照看不到外部提交），验检查点后用 UPDATE ... WHERE content_text
        # = <读到的原文> 原子落盘——fresh read 与 commit 之间的窗口也封死，
        # 作者改稿绝不吞。CAS 未命中 = failed，保留作者稿。
        async with AsyncSessionLocal() as fresh_db:
            fresh_chapter = await fresh_db.get(Chapter, run.chapter_id)
            if fresh_chapter is None:
                await _set_status(db, run, S.STATUS_FAILED, "章节不存在")
                return
            expected_content = fresh_chapter.content_text
        story_state = S.ensure_story_state(run.story_state)
        if not S.checkpoint_matches(story_state, expected_content):
            await _set_status(
                db, run, S.STATUS_FAILED,
                f"第 {index + 1} 场写入时检测到正文被作者修改（检查点不一致），已停止且未覆盖",
            )
            return
        scene_html = S.scene_text_to_html(scene_plain)
        new_content = S.append_scene_html(expected_content, scene_html)
        # 该场在 Chapter HTML 里的码点偏移（剧情地图按场定位原文；旧 run 无此键）
        html_start, html_end = S.scene_html_range(expected_content, scene_html)
        new_hash = S.content_hash(new_content)
        chars = S.count_chars(new_content) - S.count_chars(expected_content or "")
        story_state = S.record_scene_done(
            story_state,
            scene_id,
            sample_ids=list(snapshot.get("sample_ids") or []),
            attempts=attempts,
            chars=max(0, chars),
            summary=summary,
            new_hash=new_hash,
            scene_index=index + 1,
            html_start=html_start,
            html_end=html_end,
        )
        run.story_state = story_state
        run.current_scene = index + 1
        # CAS：仅当正文仍是 fresh read 到的原值时才落盘（同事务提交检查点）
        from sqlalchemy import update as _sa_update

        cas = await db.execute(
            _sa_update(Chapter)
            .where(Chapter.id == run.chapter_id)
            .where(Chapter.content_text == expected_content)
            .values(content_text=new_content)
        )
        if (getattr(cas, "rowcount", 1) or 0) != 1:
            await db.rollback()
            await _set_status(
                db, run, S.STATUS_FAILED,
                f"第 {index + 1} 场写入时正文被并发修改（原子落盘未命中），已停止且未覆盖",
            )
            return
        await db.commit()
        # 场级 flush（独立小事务，不绑架正文事务）
        await flush_recorder(recorder, db=None)
        trace_event(
            "scene_done", scene_id=scene_id, chars=max(0, chars), attempts=attempts,
        )
        return

    # 重试耗尽：记录 attempts 后落 failed（有限重试，不无限自动修复）
    story_state = S.ensure_story_state(run.story_state)
    story_state["scenes"][scene_id] = {
        "status": "failed", "attempts": attempts, "sample_ids": [],
        "chars": 0, "summary": "", "error": last_err,
    }
    run.story_state = story_state
    await _set_status(
        db, run, S.STATUS_FAILED,
        f"第 {index + 1} 场（{scene.get('title', scene_id)}）连续 {attempts} 次生成失败：{last_err}",
    )


def _scene_max_tokens(scene: dict) -> int:
    try:
        budget = int(scene.get("target_chars", scene.get("budget_chars")) or 1500)
    except (TypeError, ValueError):
        budget = 1500
    # 中文≈1字1~2 token，留足余量防 finish_reason=length 误杀
    return min(8192, max(3000, budget * 3))


def _clean_scene_text(text: str) -> str:
    """剥可能混入的 markdown 围栏/前缀标题行（防御，不动正文本体）。"""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text


async def _build_scene_system_user(
    *, db, run: ShortStoryRun, snapshot: dict, contract: dict, scene: dict,
    index: int, total: int, story_state: dict, chapter: Chapter,
) -> tuple:
    """每场装配：设定面复用 assemble_stitch_context（禁止平行实现），
    文风面全部来自冻结快照；db 是本场写事务的 session（装配只读，不写）。"""
    from backend.services.context.stitch_context import assemble_stitch_context

    scene_tail = html_to_plain(chapter.content_text or "")
    tail_plain = scene_tail[-SCENE_TAIL_PROMPT_CHARS:]
    ctx = await assemble_stitch_context(
        str(run.chapter_id), mode="stitch", fragment="", rolling_prefix=tail_plain,
        db=db,
    )
    system_prompt = P._blocks_to_system(
        style_positive=str(snapshot.get("style_positive") or ""),
        author_samples=[s.get("content", "") for s in snapshot.get("samples", []) if s],
        negative_patterns=snapshot.get("negative_patterns") or [],
        texture_contract_body=str(snapshot.get("texture_contract_body") or ""),
        kg=ctx.kg,
        proper_nouns=ctx.proper_nouns,
        canon_context=ctx.bundle.canon_context,
        character_secrets=ctx.bundle.character_secrets,
        spatial_brief=ctx.bundle.spatial_brief,
        scene_identity=f"短篇《{contract.get('title', '')}》第 {index + 1} 场",
    )
    scenes = (run.plan or {}).get("scenes") or []
    sys_task, user_prompt = P.build_scene_prompt(
        story_contract=contract,
        scene=scene,
        scene_index=index,
        total_scenes=total,
        summaries=list(story_state.get("scene_summaries") or []),
        tail_plain=scene_tail,
        future_scenes=scenes[index + 1:],
        target_chars=int(scene.get("target_chars", scene.get("budget_chars")) or 1500),
        remaining_chars=S.remaining_budget(
            run.target_chars, int(story_state.get("generated_chars") or 0)
        ),
        is_final=(index == total - 1),
    )
    return system_prompt + "\n\n" + sys_task, user_prompt


async def _summarize_scene(
    db, run: ShortStoryRun, scene: dict, scene_plain: str, recorder: RunRecorder,
) -> str:
    """场后摘要（reasoning 槽，1 次；失败降级为确定性尾部截断）。"""
    try:
        system_prompt, user_prompt = P.build_state_summary_prompt(
            scene.get("title", ""), scene_plain
        )
        async with recorder.record_call(
            stage="short_story.state", model_slot="reasoning",
        ) as ctx:
            result = await call_llm_with_usage(
                system_prompt, user_prompt,
                model_type="reasoning", temperature=0.3, max_tokens=1500,
            )
            ctx.set_result(result)
        data = parse_json_safe(result.content or "")
        if isinstance(data, dict) and str(data.get("summary") or "").strip():
            summary = str(data["summary"]).strip()[:P.SCENE_SUMMARY_MAX_CHARS]
            facts = [
                str(f) for f in (data.get("facts") or [])
                if str(f).strip()
            ][:5]
            if facts:
                summary += "｜要记：" + "；".join(facts)
            return summary
    except Exception as e:
        logger.info(f"[ShortStory] 场摘要失败（降级截断）: {e}")
    # 确定性降级：场正文前 180 字
    tail = re.sub(r"\s+", " ", scene_plain)[:180]
    return tail


# ============================================================
# 整篇审计
# ============================================================

async def _audit_run(run_id: str) -> None:
    """reasoning JSON 审计 + 确定性禁词/字数扫描 → report + 终态。"""
    async with AsyncSessionLocal() as db:
        run = await db.get(ShortStoryRun, run_id)
        if run is None:
            return
        chapter = await db.get(Chapter, run.chapter_id)
        full_plain = html_to_plain(chapter.content_text or "") if chapter else ""
        snapshot = run.style_snapshot or {}
        contract = run.story_contract or {}
        plan = run.plan or {}
        scenes = plan.get("scenes") or []

        warnings: List[Dict[str, Any]] = []
        # ---- 确定性扫描：冻结负面清单（severity 分档）+ 执法词表 + 字数 ----
        blocker_hits: List[str] = []
        warning_hits: List[str] = []
        for severity, pattern, regex in _banned_patterns(snapshot):
            for m in regex.finditer(full_plain):
                (blocker_hits if severity == "blocker" else warning_hits).append(m.group(0))
        if blocker_hits:
            warnings.append({
                "severity": "error", "category": "prohibited",
                "detail": f"硬禁词命中 {len(blocker_hits)} 处：{'、'.join(sorted(set(blocker_hits))[:10])}",
            })
        if warning_hits:
            warnings.append({
                "severity": "warning", "category": "prohibited",
                "detail": f"禁词（提醒档）命中 {len(warning_hits)} 处：{'、'.join(sorted(set(warning_hits))[:10])}",
            })
        chars = S.count_chars(chapter.content_text if chapter else "")
        ratio = chars / max(1, run.target_chars)
        if chars < run.target_chars * 0.8 or chars > run.target_chars * 1.4:
            warnings.append({
                "severity": "warning", "category": "length",
                "detail": f"全篇 {chars} 字，目标 {run.target_chars} 字（达成率 {ratio:.0%}，超出 ±20%/+40% 带宽）",
            })
        # 结构：场完成度
        story_state = S.ensure_story_state(run.story_state)
        undone = [
            s.get("id") for s in scenes
            if story_state["scenes"].get(s.get("id") or "", {}).get("status") != "done"
        ]
        if undone:
            warnings.append({
                "severity": "warning", "category": "structure",
                "detail": f"未完成场次：{'、'.join(undone)}",
            })

        # ---- LLM 审计（失败/不可解析不阻塞终态，但必须标 degraded 且
        # 终态落 completed_with_warnings——审计缺席不许伪装无警告完成）----
        llm_verdict = None
        llm_findings: List[dict] = []
        degraded = None
        recorder = RunRecorder(chapter_id=str(run.chapter_id), run_id=trace_run_id(run))
        try:
            system_prompt, user_prompt = P.build_audit_prompt(
                story_contract=contract, plan_scenes=scenes,
                full_plain=full_plain, target_chars=run.target_chars,
            )
            async with recorder.record_call(
                stage="short_story.audit", model_slot="reasoning",
            ) as ctx:
                result = await call_llm_with_usage(
                    system_prompt, user_prompt,
                    model_type="reasoning", temperature=0.3, max_tokens=8192,
                )
                ctx.set_result(result)
            data = parse_json_safe(result.content or "") if result_ok(result) else None
            if isinstance(data, dict):
                llm_verdict = str(data.get("verdict") or "") or None
                if isinstance(data.get("findings"), list):
                    for f in data["findings"]:
                        if isinstance(f, dict) and f.get("detail"):
                            llm_findings.append({
                                "severity": str(f.get("severity") or "warning"),
                                "category": str(f.get("category") or "other"),
                                "detail": str(f["detail"])[:500],
                            })
            if not result_ok(result):
                degraded = {"reason": "audit_output_empty_or_truncated",
                            "action": "deterministic_only"}
            elif not isinstance(data, dict):
                degraded = {"reason": "audit_output_unparsable",
                            "action": "deterministic_only"}
            elif not llm_verdict:
                degraded = {"reason": "audit_verdict_missing",
                            "action": "deterministic_only"}
        except Exception as e:
            degraded = {"reason": f"audit_llm_failed: {type(e).__name__}",
                        "action": "deterministic_only"}
        await flush_recorder(recorder, db=None)

        if llm_findings:
            warnings.extend(llm_findings)
        report = {
            "metrics": {
                "chars": chars,
                "target_chars": run.target_chars,
                "scenes_total": len(scenes),
                "scenes_done": sum(
                    1 for s in scenes
                    if story_state["scenes"].get(s.get("id") or "", {}).get("status") == "done"
                ),
                "prohibited_hits": len(blocker_hits) + len(warning_hits),
                "prohibited_blocker_hits": len(blocker_hits),
                "prohibited_warning_hits": len(warning_hits),
            },
            "warnings": warnings,
            "llm_verdict": llm_verdict,
        }
        if degraded:
            report["degraded"] = degraded
            warnings.append({
                "severity": "warning", "category": "audit",
                "detail": f"整篇审阅降级（{degraded.get('reason')}），报告仅含确定性检查",
            })
        run.report = report
        has_error = any(w.get("severity") == "error" for w in warnings)
        run.status = (
            S.STATUS_COMPLETED_WARNINGS
            if (warnings or has_error)
            else S.STATUS_COMPLETED
        )
        await db.commit()
        trace_event("run_complete", status=run.status, warnings=len(warnings))


def _banned_patterns(snapshot: dict) -> List[tuple]:
    """冻结负面清单 + 质感执法词表 → (severity, pattern, compiled) 三元组。

    severity 分档：快照负面清单按自身 severity（blocker/error→blocker，
    warning→warning）；质感执法词表恒 blocker。字面项转义（is_regex=False），
    正则项原样编译（编译失败跳过不炸审计）。
    """
    out: List[tuple] = []
    for p in snapshot.get("negative_patterns") or []:
        if not isinstance(p, dict) or not p.get("pattern"):
            continue
        sev = str(p.get("severity") or "warning")
        sev = "blocker" if sev in ("blocker", "error", "hard") else "warning"
        try:
            compiled = re.compile(
                p["pattern"] if p.get("is_regex") else re.escape(p["pattern"])
            )
        except re.error:
            continue
        out.append((sev, p["pattern"], compiled))
    from .style_snapshot import enforcement_patterns
    for pattern, is_regex in enforcement_patterns():
        try:
            compiled = re.compile(pattern if is_regex else re.escape(pattern))
        except re.error:
            continue
        out.append(("blocker", pattern, compiled))
    return out


# ============================================================
# 状态落库小助手
# ============================================================

async def _set_status(db, run: ShortStoryRun, status: str, message: str) -> None:
    run.status = status
    if status in (S.STATUS_FAILED, S.STATUS_CANCELLED, S.STATUS_INTERRUPTED):
        run.error = message
    await db.commit()
    trace_event("status", status=status, message=message)


async def _set_status_by_id(run_id: str, status: str, message: str) -> None:
    async with AsyncSessionLocal() as db:
        run = await db.get(ShortStoryRun, run_id)
        if run is not None:
            await _set_status(db, run, status, message)


async def _finalize_failed(run_id: str, message: str) -> None:
    await _set_status_by_id(run_id, S.STATUS_FAILED, message)
