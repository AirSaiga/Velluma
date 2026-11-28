# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Exercise Velluma macOS prototype interactions through Edge CDP."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

from render_macos_previews import CDP, OUT, PROTOTYPE, ROOT, find_edge, free_port, wait_for_page


results: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    results.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-macos-interactions-", dir=ROOT / "data")).resolve()
    assert profile.parent == (ROOT / "data").resolve()
    port = free_port()
    log_path = OUT / "interactions-edge.log"
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                str(find_edge()), "--headless=new", "--disable-gpu", "--disable-extensions",
                "--no-first-run", "--no-default-browser-check", "--remote-allow-origins=*",
                f"--remote-debugging-port={port}", f"--user-data-dir={profile}", "about:blank",
            ], stdout=log, stderr=log,
        )
        cdp = None
        try:
            cdp = CDP(wait_for_page(port))
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})

            def evaluate(expression: str):
                return cdp.evaluate(expression)

            def navigate(view="writing", mode="light"):
                url = f"{PROTOTYPE.as_uri()}?{urlencode({'view': view, 'mode': mode})}"
                cdp.call("Page.navigate", {"url": url})
                for _ in range(40):
                    time.sleep(0.08)
                    if evaluate("document.readyState") == "complete":
                        break
                time.sleep(0.2)
                evaluate("window.__prototypeErrors=[];window.addEventListener('error',e=>window.__prototypeErrors.push(e.message))")

            def click(selector: str) -> None:
                ok = evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(!e)return false;if(e.focus)e.focus();e.dispatchEvent(new MouseEvent('click',{{bubbles:true,cancelable:true,view:window}}));return true}})()")
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(0.16)

            def key(key_name: str, ctrl=False, selector: str | None = None, code: str | None = None, alt=False, composing=False) -> None:
                target = f"document.querySelector({json.dumps(selector)})" if selector else "document.body"
                evaluate(f"(()=>{{const t={target};t.dispatchEvent(new KeyboardEvent('keydown',{{key:{json.dumps(key_name)},code:{json.dumps(code or key_name)},ctrlKey:{str(ctrl).lower()},altKey:{str(alt).lower()},isComposing:{str(composing).lower()},bubbles:true,cancelable:true}}));return true}})()")
                time.sleep(0.16)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            def screenshot(name: str, clear_toasts=True) -> None:
                if clear_toasts:
                    evaluate("document.querySelector('#toastRegion').replaceChildren()")
                shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
                (OUT / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            contrast_expression = """(()=>{
              const rgb=s=>{s=s.trim();if(s.startsWith('#'))return [1,3,5].map(i=>parseInt(s.slice(i,i+2),16));const m=s.match(/[0-9.]+/g)||[];return m.slice(0,3).map(Number)};
              const lum=s=>{const c=rgb(s).map(v=>{v/=255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)});return .2126*c[0]+.7152*c[1]+.0722*c[2]};
              const ratio=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
              const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
              const pairs=[['--indigo','--indigo-wash'],['--mint','--mint-wash'],['--vermilion','--vermilion-wash']];
              const primary=getComputedStyle(document.querySelector('.primary-button'));
              return pairs.every(([f,b])=>ratio(css(f),css(b))>=4.5)&&ratio('#ffffff',primary.backgroundColor)>=4.5;
            })()"""

            navigate()
            check("initial_writing_light", "document.body.dataset.activeView==='writing'&&document.documentElement.dataset.theme==='light'")
            click("#themeToggle")
            check("theme_to_dark", "document.documentElement.dataset.theme==='dark'&&document.querySelector('#themeLabel').textContent==='Dark'")
            check("macos_dark_semantic_contrast", contrast_expression)
            click("#themeToggle")
            check("theme_to_light", "document.documentElement.dataset.theme==='light'")
            check("paper_information_roles", "!!document.querySelector('.scene-summary .role-tag--readonly')&&!!document.querySelector('.ghost-label .role-tag--ai')")
            check("macos_shell_and_accent", "document.querySelectorAll('.mac-window-controls i').length===3&&getComputedStyle(document.documentElement).getPropertyValue('--indigo').trim()==='#0066d6'&&getComputedStyle(document.body).getPropertyValue('--rail-w').trim()==='196px'")
            check("macos_control_surfaces", "getComputedStyle(document.querySelector('#themeToggle')).borderRadius==='8px'&&getComputedStyle(document.querySelector('.switch')).boxShadow!=='none'")
            check("macos_light_semantic_contrast", contrast_expression)
            click("#railCollapse")
            check("macos_rail_collapses", "document.body.classList.contains('rail-collapsed')&&getComputedStyle(document.body).getPropertyValue('--rail-w').trim()==='68px'")
            click("#railCollapse")
            check("macos_rail_expands", "!document.body.classList.contains('rail-collapsed')&&getComputedStyle(document.body).getPropertyValue('--rail-w').trim()==='196px'")
            click("#focusButton")
            check("focus_enters", "document.body.classList.contains('focus-mode')&&!document.querySelector('#focusExit').hidden")
            key("Escape")
            check("focus_escape_exits", "!document.body.classList.contains('focus-mode')")

            navigate("library", "light")
            check("desk_has_function_regions", "!!document.querySelector('.desk-books .region-heading')&&!!document.querySelector('.desk-resume .region-heading')")
            click('.book-row[data-book="1"]')
            check("desk_resume_updates_context", "document.querySelector('#resumeScene').textContent.includes('借灯巷')&&document.querySelector('#resumeIntent').textContent.includes('影子')")
            click('.resume-panel .primary-button')
            check("desk_continue_returns_writing", "document.body.dataset.activeView==='writing'")
            time.sleep(0.25)
            check("desk_continue_restores_cursor", "document.activeElement.id==='manuscript'&&window.getSelection().isCollapsed")

            click("#assistantButton")
            check("assistant_overlay", "!document.querySelector('#assistantDock').hidden&&getComputedStyle(document.querySelector('#assistantDock')).position==='fixed'")
            check("macos_inspector_enter_animation", "getComputedStyle(document.querySelector('#assistantDock')).animationName==='mac-inspector-in'")
            click('.dock-tab[data-dock="memory"]')
            check("assistant_memory_tab", "!document.querySelector('[data-dock-panel=\"memory\"]').hidden")
            check("assistant_memory_is_readonly", "!!document.querySelector('[data-dock-panel=\"memory\"] .role-tag--readonly')")
            click('.dock-tab[data-dock="check"]')
            check("assistant_attention_hierarchy", "!!document.querySelector('.attention-summary .role-tag--attention')&&document.querySelector('.attention-summary').textContent.includes('需要注意 1 项')&&!document.querySelector('.passed-details').open&&document.querySelectorAll('.attention-summary').length===1")
            check("macos_segment_indicator_moves", "document.querySelector('.dock-tabs').style.getPropertyValue('--tab-index')==='3'&&getComputedStyle(document.querySelector('.dock-tabs'),'::before').transitionProperty.includes('left')")
            screenshot("writing-check-light")
            click('.dock-tab[data-dock="memory"]')
            click("#assistantPin")
            check("assistant_pin_requires_1500", "!document.body.classList.contains('assistant-pinned')&&state.assistantPinned===true")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1500, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.2)
            check("assistant_pin_wide", "document.body.classList.contains('assistant-pinned')")
            screenshot("writing-assistant-light")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.2)
            check("assistant_pin_degrades_1280", "!document.body.classList.contains('assistant-pinned')&&getComputedStyle(document.querySelector('#assistantDock')).position==='fixed'")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            key("Escape")
            check("escape_closes_assistant_and_restores_focus", "document.querySelector('#assistantDock').hidden&&document.activeElement.id==='assistantButton'")

            check("ghost_actions_visual_priority", "getComputedStyle(document.querySelector('#acceptGhost')).backgroundColor!==getComputedStyle(document.querySelector('#holdGhost')).backgroundColor&&getComputedStyle(document.querySelector('#discardGhost')).color!==getComputedStyle(document.querySelector('#acceptGhost')).color")
            click("#holdGhost")
            check("ghost_hold", "document.querySelector('#ghostBlock').classList.contains('held')&&document.querySelector('#ghostHints').textContent.includes('已暂留')")
            click("#acceptHeld")
            check("ghost_accept", "document.querySelector('#ghostBlock').hidden&&document.querySelector('#manuscript').textContent.includes('守住可以回头的地方')")
            click("#ghostRestore")
            click("#discardGhost")
            check("discard_offers_chapter_revive", "document.querySelector('#ghostBlock').hidden&&!document.querySelector('#ghostRevive').hidden")
            key(" ", selector="#manuscript", code="Space")
            check("space_revives_same_chapter", "!document.querySelector('#ghostBlock').hidden&&document.querySelector('#ghostText').textContent.includes('守住可以回头的地方')")
            evaluate("document.querySelector('#ghostBlock').scrollIntoView({block:'center'})")
            time.sleep(0.2)
            screenshot("writing-ghost-light")
            click("#discardGhost")
            click("#outlineButton")
            click('.chapter-link[data-chapter="第十三章|白塔背面"]')
            check("chapter_change_invalidates_revive", "revivePayload===null&&document.querySelector('#ghostRevive').hidden&&document.querySelector('#chapterTitle').textContent==='白塔背面'")
            evaluate("window.__acceptedTextCount=(document.querySelector('#manuscript').textContent.match(/守住可以回头的地方/g)||[]).length")
            key(" ", selector="#manuscript", code="Space")
            check("cross_chapter_text_not_inserted", "(document.querySelector('#manuscript').textContent.match(/守住可以回头的地方/g)||[]).length===window.__acceptedTextCount")

            key("Tab", selector="#manuscript")
            check("tab_opens_spark_after_no_ghost", "!document.querySelector('#sparkNext').hidden")
            check("spark_cards_are_actions", "getComputedStyle(document.querySelector('[data-spark-text]')).borderTopStyle==='solid'&&!!document.querySelector('.spark-next__head .role-tag--ai')")
            time.sleep(0.6)
            screenshot("writing-spark-light")
            click('[data-spark-text]')
            check("spark_creates_ghost", "!document.querySelector('#sparkNext').hidden===false&&!document.querySelector('#ghostBlock').hidden&&document.querySelector('#ghostText').textContent.includes('藏进掌心')")
            key("Tab", selector="#manuscript", composing=True)
            check("ime_tab_does_not_accept", "!document.querySelector('#ghostBlock').hidden")
            key("Enter", selector="#manuscript", composing=True)
            check("ime_enter_does_not_hold", "!document.querySelector('#ghostBlock').classList.contains('held')")
            key("Tab", selector="#manuscript")
            check("real_tab_accepts_after_ime", "document.querySelector('#ghostBlock').hidden")

            key(" ", ctrl=True, selector="#manuscript", code="Space")
            check("ctrl_space_opens_beat", "!document.querySelector('#beatNext').hidden")
            check("macos_popover_enter_animation", "getComputedStyle(document.querySelector('#beatNext')).animationName==='mac-popover-in'")
            click('[data-beat-text]')
            check("beat_creates_ghost", "document.querySelector('#beatNext').hidden&&!document.querySelector('#ghostBlock').hidden&&document.querySelector('#ghostText').textContent.includes('河岸往白塔')")
            click("#discardGhost")

            navigate()
            evaluate("document.querySelector('#manuscript').focus()")
            key("?", selector="#manuscript")
            key("?", selector="#manuscript")
            check("double_question_opens_ask", "!document.querySelector('#askNext').hidden&&document.activeElement.id==='askInput'")
            click("#askSubmit")
            check("ask_returns_evidence", "!document.querySelector('#askAnswer').hidden&&document.querySelector('#askAnswer').textContent.includes('第八章')")
            screenshot("writing-ask-light")
            click("#askEvidence")
            check("evidence_opens_matching_review", "document.body.dataset.activeView==='review'&&document.querySelector('#diffFrom').textContent.includes('初稿封存')")

            navigate()
            evaluate("(()=>{const p=document.querySelector('#manuscript p:nth-child(2)');const r=document.createRange();r.setStart(p.firstChild,0);r.setEnd(p.firstChild,4);const s=getSelection();s.removeAllRanges();s.addRange(r);p.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));return true})()")
            time.sleep(0.25)
            check("selection_tool_visible", "!document.querySelector('#selectionTools').hidden")
            check("selection_tool_inside_viewport", "(()=>{const r=document.querySelector('#selectionTools').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()")
            evaluate("window.__floatTopBefore=parseFloat(document.querySelector('#selectionTools').style.top);document.querySelector('#stage').scrollTop=180")
            time.sleep(0.2)
            check("selection_tool_follows_scroll", "parseFloat(document.querySelector('#selectionTools').style.top)!==window.__floatTopBefore")
            key("F10", alt=True, selector="#manuscript")
            check("alt_f10_keyboard_toolbar", "document.activeElement.id==='selectionAdvice'")
            click("#selectionContext")
            check("selection_context_mutually_exclusive", "document.querySelector('#selectionTools').hidden&&!document.querySelector('#contextNext').hidden")
            key("Escape")
            check("context_escape_closes_only_top", "document.querySelector('#contextNext').hidden&&!document.querySelector('#ghostBlock').hidden")

            click("#settingsButton")
            click("#failNextSave")
            evaluate("document.querySelector('#manuscript').dispatchEvent(new Event('input',{bubbles:true}))")
            time.sleep(0.85)
            check("save_failure_visible_with_retry", "document.querySelector('#chapterSave').textContent.includes('保存失败')&&!document.querySelector('#saveRetry').hidden")
            click("#saveRetry")
            time.sleep(0.85)
            check("save_retry_recovers", "document.querySelector('#chapterSave').textContent.includes('最后保存')&&document.querySelector('#saveRetry').hidden")

            navigate("export", "light")
            check("binding_has_function_regions", "!!document.querySelector('.binding-config > .region-heading')&&!!document.querySelector('.binding-preview-region > .region-heading')")
            for _ in range(3):
                click("#bindingNext")
            click("#bindingNext")
            check("export_task_running", "state.exportRunning===true&&!document.querySelector('#taskRunning').hidden")
            check("macos_task_has_semantic_motion", "getComputedStyle(document.querySelector('#taskCenterButton .dot')).animationName==='mac-task-pulse'")
            click("#taskCancel")
            check("export_cancel_safe", "state.exportRunning===false&&document.querySelector('#bindingBadge').textContent==='已取消'")
            click("#bindingNext")
            time.sleep(1.25)
            check("export_task_complete", "state.exported===true&&!document.querySelector('#taskDone').hidden&&document.querySelector('#bindingBadge').textContent==='导出完成'")
            screenshot("export-complete-light")

            navigate("style", "dark")
            check("style_has_function_regions", "!!document.querySelector('.sample-list .region-heading')&&!!document.querySelector('.style-main > .region-heading')&&!!document.querySelector('.negative-panel .region-heading')")
            click('.sample-item[data-sample="letter"]')
            check("style_sample_switch", "document.querySelector('#sampleTitle').textContent==='没有寄出的信'")
            check("style_readonly_and_rule_roles", "!!document.querySelector('.sample-sheet__meta .role-tag--readonly')&&!!document.querySelector('.negative-panel .role-tag--rule')")
            click('[data-style-mode="fitting"]')
            click("#tryStyle")
            check("style_fitting_output", "document.querySelector('#tryOutput').textContent.length>20&&!document.querySelector('#tryOutput').textContent.includes('试写会保留事实')")

            navigate("review", "dark")
            check("review_has_function_regions", "!!document.querySelector('.version-list .region-heading')&&!!document.querySelector('.review-main > .region-heading')")
            check("review_readonly_diff_role", "!!document.querySelector('.diff-caption .role-tag--readonly')")
            click("#createVersion")
            evaluate("document.querySelector('#versionName').value='港口定稿前'")
            click("#confirmVersion")
            check("version_created", "document.querySelector('#versionModal').hidden&&document.querySelector('#versionList').textContent.includes('港口定稿前')")
            click("#restoreVersion")
            check("restore_confirmation", "!document.querySelector('#restoreModal').hidden")
            click("#confirmRestore")
            check("restore_safe_copy", "document.querySelector('#restoreModal').hidden&&document.querySelector('#toastRegion').textContent.includes('当前正文没有被替换')")

            navigate("world", "light")
            check("world_has_function_regions", "!!document.querySelector('.atlas-region > .region-heading')&&!!document.querySelector('.world-timeline .region-heading')")
            click('.map-node[data-location="tower"]')
            check("world_location_detail", "!document.querySelector('#worldDetail').hidden&&document.querySelector('#locationName').textContent==='白塔'")
            key("Escape")
            check("world_detail_escape", "document.querySelector('#worldDetail').hidden")

            click("#settingsButton")
            check("macos_modal_enter_animation", "getComputedStyle(document.querySelector('#settingsModal .dialog')).animationName==='mac-modal-in'")
            screenshot("macos-settings-light")
            click("#motionToggle")
            check("reduced_motion_toggle", "document.documentElement.classList.contains('reduce-motion')&&document.querySelector('#motionToggle').getAttribute('aria-checked')==='true'")
            check("reduced_motion_disables_animation", "getComputedStyle(document.querySelector('#settingsModal .dialog')).animationName==='none'")
            key("Escape")
            check("settings_escape", "document.querySelector('#settingsModal').hidden")
            key("k", ctrl=True)
            check("ctrl_k_opens_command", "!document.querySelector('#commandModal').hidden&&document.activeElement.id==='commandInput'")
            check("macos_spotlight_surface", "getComputedStyle(document.querySelector('.command-dialog')).borderRadius==='16px'&&getComputedStyle(document.querySelector('#commandInput')).fontSize==='17px'")
            screenshot("macos-spotlight-light")
            evaluate("document.querySelector('#commandInput').value='没有这种命令xyz';document.querySelector('#commandInput').dispatchEvent(new Event('input',{bubbles:true}))")
            key("ArrowDown", selector="#commandInput")
            key("Enter", selector="#commandInput")
            check("macos_spotlight_empty_keyboard_safe", "!document.querySelector('#commandEmpty').hidden&&!document.querySelector('#commandModal').hidden&&window.__prototypeErrors.length===0")
            evaluate("document.querySelector('#commandInput').value='世界';document.querySelector('#commandInput').dispatchEvent(new Event('input',{bubbles:true}))")
            key("Enter", selector="#commandInput")
            check("command_executes_world", "document.querySelector('#commandModal').hidden&&document.body.dataset.activeView==='world'")
            key("k", ctrl=True)
            key("Escape")
            check("modal_focus_restored", "document.querySelector('#commandModal').hidden&&document.activeElement.id==='settingsButton'")
            evaluate("toast('动效验收提示')")
            check("macos_notification_banner_style", "getComputedStyle(document.querySelector('.toast')).backdropFilter.includes('blur')&&getComputedStyle(document.querySelector('#toastRegion')).right==='16px'")
            screenshot("macos-notification-light", clear_toasts=False)
            time.sleep(3.25)
            check("macos_toast_has_exit_state", "!!document.querySelector('.toast.toast-leaving')")
            time.sleep(0.25)
            check("macos_toast_exit_completes", "!document.body.textContent.includes('动效验收提示')")

            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1093, "height": 700, "deviceScaleFactor": 1.25, "mobile": False})
            navigate("writing", "dark")
            check("narrow_dark_no_horizontal_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            check("no_runtime_errors", "window.__prototypeErrors.length===0")
            (OUT / "interactions.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            return results
        finally:
            if cdp:
                cdp.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if profile.exists() and profile.parent == (ROOT / "data").resolve():
                shutil.rmtree(profile)


if __name__ == "__main__":
    checks = main()
    for check in checks:
        print(f"{check['name']}: {'PASS' if check['passed'] else 'FAIL'}")
    failed = [check["name"] for check in checks if not check["passed"]]
    print(f"Interaction checks: {len(checks) - len(failed)}/{len(checks)} passed")
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
