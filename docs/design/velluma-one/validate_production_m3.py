# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Exercise the production M3 desk and writing shell through real Edge/CDP.

Uses existing books read-only. Create/save/delete forms are opened and cancelled,
never submitted. The only downloaded artifact is the existing book backup.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from render_macos_previews import CDP, ROOT, find_edge, free_port, wait_for_page


OUT = ROOT / "data" / "acceptance" / "macos-m3"
BASE = "http://127.0.0.1:5175/"
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-m3-", dir=ROOT / "data")).resolve()
    assert profile.parent == (ROOT / "data").resolve()
    port = free_port()
    with (OUT / "edge.log").open("w", encoding="utf-8") as log:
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
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
                window.__acceptanceErrors=[];
                addEventListener('error',e=>window.__acceptanceErrors.push(String(e.message||e.error||'error')));
                addEventListener('unhandledrejection',e=>window.__acceptanceErrors.push(String(e.reason||'unhandled rejection')));
            """})

            def evaluate(expression: str):
                return cdp.evaluate(expression)

            def screenshot(name: str) -> None:
                shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
                (OUT / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            def wait_app(seconds=0.8) -> None:
                deadline = time.time() + 10
                while time.time() < deadline:
                    if evaluate("document.readyState==='complete'&&!!document.querySelector('.app-topbar')"):
                        break
                    time.sleep(0.1)
                time.sleep(seconds)

            def navigate(hash_path="library", mode="light", width=1440, height=900, reduce=False, seconds=0.8) -> None:
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
                cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if reduce else "no-preference"}]})
                if evaluate("location.hostname") != "127.0.0.1":
                    cdp.call("Page.navigate", {"url": BASE + "#/library"})
                    wait_app(0.3)
                evaluate("(()=>{localStorage.setItem('velluma:appearance:v2',"
                         + json.dumps(json.dumps({"mode": mode, "motionLow": reduce}))
                         + ");localStorage.setItem('velluma:source-list-collapsed','0');localStorage.removeItem('velluma_ui_prefs')})()")
                evaluate("location.hash=" + json.dumps("#/" + hash_path.lstrip("/")))
                # hash-only navigation 不会重挂 AppShell；外观夹具必须完整重载才会生效。
                cdp.call("Page.reload", {"ignoreCache": True})
                wait_app(seconds)

            def click(selector: str, delay=0.25) -> None:
                ok = evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(!e)return false;e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(delay)

            def click_text(selector: str, text: str, delay=0.25) -> None:
                ok = evaluate(f"(()=>{{const e=[...document.querySelectorAll({json.dumps(selector)})].find(e=>e.textContent.trim().includes({json.dumps(text)}));if(!e)return false;e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing text target: {selector} / {text}")
                time.sleep(delay)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            def no_overflow(name: str) -> None:
                check(name, "document.documentElement.scrollWidth<=innerWidth+1")

            navigate("library")
            check("m3_desk_two_real_regions", "document.querySelectorAll('.book-row').length>=1&&!!document.querySelector('.desk-list')&&!!document.querySelector('.desk-detail')&&!document.querySelector('.books-grid')")
            check("desk_has_no_fake_recovery", "!document.body.innerText.includes('上次光标')&&!document.body.innerText.includes('恢复现场')")
            first_title = evaluate("document.querySelector('.detail-title').textContent")
            record("real_book_detail_loaded", bool(first_title), first_title)
            baseline = evaluate("performance.getEntriesByType('resource').filter(e=>/chapter/i.test(e.name)).length")
            evaluate("document.querySelectorAll('.book-row').forEach(e=>e.dispatchEvent(new MouseEvent('mouseenter',{bubbles:true})))")
            time.sleep(0.5)
            after = evaluate("performance.getEntriesByType('resource').filter(e=>/chapter/i.test(e.name)).length")
            record("no_hover_chapter_n_plus_one", after == baseline, {"before": baseline, "after": after})

            if evaluate("document.querySelectorAll('.book-row').length>1"):
                evaluate("document.querySelectorAll('.book-row')[1].click()")
                time.sleep(0.9)
                check("book_selection_changes_real_detail", f"document.querySelector('.detail-title').textContent!=={json.dumps(first_title)}")
                evaluate("document.querySelectorAll('.book-row')[0].click()")
                time.sleep(0.9)
            check("selected_book_uses_selected_style", "document.querySelectorAll('.book-row--selected').length===1&&getComputedStyle(document.querySelector('.book-row--selected')).backgroundColor!=='rgba(0, 0, 0, 0)'")
            screenshot("desk-light")
            no_overflow("desk_light_no_overflow")

            check("chapter_rows_are_real", "document.querySelectorAll('.chapter-row').length>=1")
            click(".chapter-row", delay=1.0)
            check("chapter_opens_workspace", "location.hash.includes('/workspace/')&&!!document.querySelector('.paper')")
            check("editor_geometry_frozen", "getComputedStyle(document.documentElement).getPropertyValue('--editor-max-width').trim()==='880px'&&document.querySelector('.paper').getBoundingClientRect().width<=882")
            screenshot("writing-light")

            click(".desk-spine")
            check("toc_drawer_opens_below_titlebar", "(()=>{const r=document.querySelector('.toc-drawer').getBoundingClientRect();return r.width===320&&r.top===52})()")
            screenshot("writing-toc-light")
            click('.toc-drawer .icon-btn-instrument[title="收起目录"]')

            check("assist_teaching_matches_tab_contract", "document.querySelector('.assist-rail__btn').title.includes('Space 续写、Tab 唤起卡舱')&&!document.querySelector('.assist-rail__btn').title.includes('停顿会浮出卡舱')")
            click('.assist-rail__btn[title^="打算（Ctrl+1）"]', delay=0.35)
            check("inspector_overlay_1440", "(()=>{const a=document.querySelector('.inspector-drawer').getBoundingClientRect();const w=document.querySelector('.workspace-view');return a.top===52&&a.width===380&&!w.classList.contains('workspace-view--drawer-pinned')&&parseFloat(getComputedStyle(w).paddingRight)===0})()")
            click('.panel-head__btn[title^="固定面板"]')
            check("pin_intent_1440_does_not_push_paper", "!document.querySelector('.workspace-view').classList.contains('workspace-view--drawer-pinned')&&parseFloat(getComputedStyle(document.querySelector('.workspace-view')).paddingRight)===0&&!!document.querySelector('.inspector-drawer')")
            screenshot("writing-inspector-overlay-1440")

            # Preferred pin at 1440 remains an overlay for both Esc and outside press.
            evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
            time.sleep(0.3)
            check("escape_closes_overlay_with_pin_intent", "!document.querySelector('.inspector-drawer')")

            click('.assist-rail__btn[title^="打算（Ctrl+1）"]', delay=0.3)
            # pin 意图在窄窗关闭后仍保留；重开显示「取消固定」，无需再次点击。
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1500, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.35)
            check("pin_1500_pushes_paper", "document.querySelector('.workspace-view').classList.contains('workspace-view--drawer-pinned')&&parseFloat(getComputedStyle(document.querySelector('.workspace-view')).paddingRight)>0")
            screenshot("writing-inspector-pinned-1500")

            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.35)
            check("pin_1280_returns_overlay", "!document.querySelector('.workspace-view').classList.contains('workspace-view--drawer-pinned')&&parseFloat(getComputedStyle(document.querySelector('.workspace-view')).paddingRight)===0&&!!document.querySelector('.inspector-drawer')")
            evaluate("document.querySelector('.editor-area').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))")
            time.sleep(0.3)
            check("outside_press_closes_overlay_with_pin_intent", "!document.querySelector('.inspector-drawer')&&parseFloat(getComputedStyle(document.querySelector('.workspace-view')).paddingRight)===0")

            # Return to desk and exercise management paths without submitting changes.
            evaluate("(()=>{const b=[...document.querySelectorAll('.rail-scroll .rail-item')].find(e=>e.getAttribute('aria-label')==='案头');if(b)b.click()})()")
            time.sleep(0.6)
            click('.header-actions .btn-primary')
            check("quick_create_modal_reachable", "!!document.querySelector('.quick-create-modal')")
            click('.quick-create-modal .modal-actions .btn-ghost')
            click('.manage-btn[title^="编辑书名"]')
            check("edit_modal_reachable", "!!document.querySelector('.edit-modal')")
            click('.edit-modal .modal-actions .btn-ghost')
            click('.manage-btn[title^="从 .md"]', delay=0.35)
            check("markdown_import_reachable", "!!document.querySelector('.ms-card[role=\"dialog\"]')")
            click(".ms-close")
            click('.manage-btn--danger')
            check("delete_requires_confirmation", "document.body.innerText.includes('确认删除')&&!!document.querySelector('.cd-btn--confirm')")
            click('.cd-btn:not(.cd-btn--confirm)')
            click('.manage-btn[title^="备份（"]', delay=1.0)
            check("backup_download_feedback", "document.body.innerText.includes('备份已下载')&&!document.body.innerText.includes('备份失败')")

            navigate("library", mode="dark", width=1093, height=700, reduce=True, seconds=1.0)
            check("dark_mode_applied_after_full_reload", "document.documentElement.classList.contains('dark')&&JSON.parse(localStorage.getItem('velluma:appearance:v2')).mode==='dark'")
            evaluate("document.querySelectorAll('.toast-close').forEach(e=>e.click())")
            check("desk_narrow_single_column", "getComputedStyle(document.querySelector('.desk')).gridTemplateColumns.split(' ').length===1")
            no_overflow("desk_narrow_no_overflow")
            screenshot("desk-narrow-dark-reduced")
            check("narrow_reduced_motion_static", "parseFloat(getComputedStyle(document.querySelector('.book-row')).transitionDuration)<=0.001")

            # Re-enter writing in narrow dark mode and verify inspector remains below titlebar.
            if evaluate("document.querySelectorAll('.chapter-row').length>0"):
                click(".chapter-row", delay=0.9)
                click('.assist-rail__btn[title^="打算（Ctrl+1）"]', delay=0.3)
                check("narrow_dark_inspector_overlay", "(()=>{const a=document.querySelector('.inspector-drawer').getBoundingClientRect();return a.top===52&&a.right<=innerWidth&&parseFloat(getComputedStyle(document.querySelector('.workspace-view')).paddingRight)===0})()")
                check("inspector_reduced_motion_static", "parseFloat(getComputedStyle(document.querySelector('.inspector-drawer')).transitionDuration)<=0.001")
                screenshot("writing-narrow-dark-inspector")

            check("no_uncaught_browser_errors", "(window.__acceptanceErrors||[]).length===0")
            check("no_backend_failure_toast", "!document.body.innerText.includes('加载书籍失败')")
            return RESULTS
        finally:
            if cdp:
                cdp.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            (OUT / "validation.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
            if profile.exists() and profile.parent == (ROOT / "data").resolve():
                shutil.rmtree(profile)


if __name__ == "__main__":
    results = main()
    for result in results:
        print(f"{result['name']}: {'PASS' if result['passed'] else 'FAIL'}")
    failed = [result["name"] for result in results if not result["passed"]]
    print(f"Evidence: {OUT}")
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
    print(f"PASS: {len(results)} M3 production checks")
