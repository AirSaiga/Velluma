# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Validate M5 style, insights and shared modal accessibility in real Edge.

No LLM, sample edit, quality rerun, usage reset, model-key or price mutation is
performed. Modal paths are opened and closed without submitting their forms.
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


OUT = ROOT / "data" / "acceptance" / "macos-m5"
BASE = "http://127.0.0.1:5175/"
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-m5-", dir=ROOT / "data")).resolve()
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

            def wait_for(expression: str, timeout=12, settle=0.4) -> None:
                deadline = time.time() + timeout
                while time.time() < deadline:
                    if evaluate(expression):
                        time.sleep(settle)
                        return
                    time.sleep(0.1)
                raise AssertionError(f"Timed out: {expression}")

            def full_reload(mode="light", width=1440, height=900, reduce=False) -> None:
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
                cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if reduce else "no-preference"}]})
                if evaluate("location.hostname") != "127.0.0.1":
                    cdp.call("Page.navigate", {"url": BASE + "#/library"})
                    wait_for("!!document.querySelector('.app-topbar')", settle=0.2)
                evaluate("(()=>{localStorage.setItem('velluma:appearance:v2',"
                         + json.dumps(json.dumps({"mode": mode, "motionLow": reduce}))
                         + ");localStorage.setItem('velluma:source-list-collapsed','0');location.hash='#/library';location.reload()})()")
                wait_for("document.readyState==='complete'&&!!document.querySelector('.app-topbar')", settle=0.8)

            def click(selector: str, delay=0.3, focus=False) -> None:
                ok = evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(!e)return false;{'e.focus();' if focus else ''}e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(delay)

            def click_text(selector: str, text: str, delay=0.3, focus=False) -> None:
                ok = evaluate(f"(()=>{{const e=[...document.querySelectorAll({json.dumps(selector)})].find(e=>e.textContent.trim().includes({json.dumps(text)}));if(!e)return false;{'e.focus();' if focus else ''}e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing text target: {selector} / {text}")
                time.sleep(delay)

            def nav(label: str, delay=0.8) -> None:
                evaluate(f"(()=>{{const e=[...document.querySelectorAll('.rail-scroll .rail-item')].find(e=>e.getAttribute('aria-label')==={json.dumps(label)});if(e)e.click()}})()")
                time.sleep(delay)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            def escape(delay=0.3) -> None:
                evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
                time.sleep(delay)

            full_reload()
            nav("文风", delay=1.0)
            wait_for("!!document.querySelector('.workshop-row')", settle=0.5)
            check("style_workshop_three_columns", "getComputedStyle(document.querySelector('.workshop-row')).gridTemplateColumns.split(' ').length===3")
            check("style_opening_has_no_idle_breathe", "getComputedStyle(document.querySelector('.opening-dot')).animationName==='none'")
            check("style_intake_entry_preserved", "document.querySelector('.upload-textarea')!==null&&document.querySelector('.view-seg')!==null")
            screenshot("style-workshop-light")

            click('.btn-try', delay=0.4)
            check("sandbox_scroll_does_not_open_llm_modal", "!document.querySelector('.ms-card[role=\"dialog\"]')")
            click_text('.view-seg .seg-pill__btn', '实验室')
            check("lab_view_switch_preserves_real_metrics", "getComputedStyle(document.querySelector('.view-lab')).display!=='none'&&getComputedStyle(document.querySelector('.view-work')).display==='none'&&!!document.querySelector('.lab-top')")
            screenshot("style-lab-light")
            click('.btn-back')

            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1093, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.4)
            check("style_1093_two_columns_and_baseline_full_row", "getComputedStyle(document.querySelector('.workshop-row')).gridTemplateColumns.split(' ').length===2&&getComputedStyle(document.querySelector('.col-baseline')).gridColumnEnd==='-1'")
            check("style_1093_no_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 900, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.4)
            check("style_900_single_column", "getComputedStyle(document.querySelector('.workshop-row')).gridTemplateColumns.split(' ').length===1")
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.3)

            nav("审读", delay=1.0)
            wait_for("!!document.querySelector('.panel-layout')", settle=0.5)
            check("insights_navigation_and_real_summary", "document.querySelectorAll('.panel-nav-btn').length===3&&document.querySelector('.summary-line').textContent.includes('token')&&!document.querySelector('.summary-card')")
            click_text('.panel-nav-btn', '质量')
            check("quality_panel_reachable", "document.querySelectorAll('.quality-item').length>=1&&document.querySelector('.panel-nav-btn.selected').textContent==='质量'")
            click_text('.panel-nav-btn', '用量')
            check("usage_panel_reachable", "document.querySelector('.panel-nav-btn.selected').textContent==='用量'&&!!document.querySelector('.data-panel')")
            screenshot("insights-usage-light")
            click_text('.panel-nav-btn', '成本')
            check("cost_panel_reachable", "document.querySelector('.panel-nav-btn.selected').textContent==='成本'")

            # Price modal is opened and closed without editing any row.
            click_text('.panel-nav-btn', '用量')
            if evaluate("!!document.querySelector('.price-btn')"):
                click('.price-btn', delay=0.5, focus=True)
                wait_for("!!document.querySelector('.ms-card[role=\"dialog\"]')", settle=0.2)
                check("price_modal_aria_and_viewport", "(()=>{const e=document.querySelector('.ms-card');const id=e.getAttribute('aria-labelledby');const r=e.getBoundingClientRect();return id&&document.getElementById(id)&&r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()")
                escape()
                check("price_modal_escape_restores_trigger", "document.activeElement.classList.contains('price-btn')")

            # Settings: trigger focus return and visible-only focus trap.
            click('.topbar-btn[aria-label^="设置（"]', delay=0.5, focus=True)
            settings_aria = evaluate("(()=>{const e=document.querySelector('.ms-card');const title=e?.getAttribute('aria-labelledby');const desc=e?.getAttribute('aria-describedby');return {title,desc,titleFound:title?!!document.getElementById(title):false,descFound:desc?!!document.getElementById(desc):false,html:e?.outerHTML.slice(0,500)}})()")
            record("settings_modal_aria_links", settings_aria["titleFound"] and settings_aria["descFound"], settings_aria)
            evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true}))")
            tab_state = evaluate("(()=>{const e=document.querySelector('.ms-card');return {inside:e.contains(document.activeElement),active:document.activeElement.outerHTML.slice(0,300),rects:document.activeElement.getClientRects().length}})()")
            record("tab_stays_inside_visible_dialog", tab_state["inside"] and tab_state["rects"] > 0, tab_state)
            escape()
            check("settings_escape_restores_topbar_focus", "document.activeElement.getAttribute('aria-label')?.startsWith('设置（')")

            # Two modals may coexist: unique IDs, Esc only settles the topmost.
            click('.topbar-btn[aria-label^="模型与 API"]', focus=True)
            click('.topbar-btn[aria-label^="设置（"]', focus=True)
            check("coexisting_modal_ids_unique", "(()=>{const a=[...document.querySelectorAll('.ms-card')].map(e=>e.getAttribute('aria-labelledby'));return a.length===2&&a[0]!==a[1]&&a.every(id=>document.getElementById(id))})()")
            escape()
            check("escape_closes_only_top_modal", "document.querySelectorAll('.ms-card').length===1&&document.querySelector('.ms-title').textContent.includes('模型与 API')")
            click(".ms-close")
            api_focus = evaluate("({label:document.activeElement.getAttribute('aria-label'),html:document.activeElement.outerHTML.slice(0,300)})")
            record("api_close_restores_topbar_focus", (api_focus["label"] or "").startswith("模型与 API"), api_focus)

            # Confirmation dialog opens from a real management action and is cancelled.
            nav("案头", delay=0.7)
            click('.manage-btn--danger', delay=0.5, focus=True)
            confirm_state = evaluate("(()=>{const e=document.querySelector('.ms-card');return {active:document.activeElement.outerHTML.slice(0,300),inside:e.contains(document.activeElement),labelledby:e.getAttribute('aria-labelledby'),html:e.outerHTML.slice(0,300)}})()")
            record("confirm_dialog_cancel_focus_and_aria", not evaluate("document.activeElement.classList.contains('cd-btn--confirm')") and confirm_state["inside"] and bool(confirm_state["labelledby"]), confirm_state)
            escape()
            check("confirm_cancel_restores_management_focus", "document.activeElement.classList.contains('manage-btn--danger')")

            full_reload(mode="dark", width=1093, height=700, reduce=True)
            nav("文风", delay=0.9)
            wait_for("!!document.querySelector('.workshop-row')", settle=0.3)
            check("style_dark_narrow_no_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            screenshot("style-narrow-dark-reduced")
            nav("审读", delay=0.8)
            wait_for("!!document.querySelector('.panel-layout')", settle=0.3)
            check("insights_dark_narrow_no_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            check("insights_panel_fade_reduced", "getComputedStyle(document.querySelector('.data-panel')).animationName==='none'")
            screenshot("insights-narrow-dark-reduced")
            click('.topbar-btn[aria-label^="设置（"]', focus=True)
            check("settings_narrow_dialog_inside_viewport", "(()=>{const r=document.querySelector('.ms-card').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()")
            screenshot("settings-narrow-dark")
            escape()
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
    print(f"PASS: {len(results)} M5 production checks")
