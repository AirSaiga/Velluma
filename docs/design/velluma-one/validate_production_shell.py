# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Validate the production macOS shell through Vite and real Edge/CDP.

Requires the existing frontend on 127.0.0.1:5175. Business APIs are read-only;
all preferences live in a disposable Edge profile. Screenshots and JSON evidence
are written under data/acceptance/macos-shell (local-only, not release assets).
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import websocket  # noqa: F401  # dependency declaration used by the prototype scripts

from render_macos_previews import CDP, ROOT, find_edge, free_port, wait_for_page


OUT = ROOT / "data" / "acceptance" / "macos-shell"
BASE_URL = "http://127.0.0.1:5175/#/library"
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-production-shell-", dir=ROOT / "data")).resolve()
    assert profile.parent == (ROOT / "data").resolve()
    port = free_port()
    with (OUT / "edge.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                str(find_edge()), "--headless=new", "--disable-gpu", "--disable-extensions",
                "--no-first-run", "--no-default-browser-check", "--remote-allow-origins=*",
                f"--remote-debugging-port={port}", f"--user-data-dir={profile}", "about:blank",
            ],
            stdout=log,
            stderr=log,
        )
        cdp = None
        try:
            cdp = CDP(wait_for_page(port))
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": """
                    window.__acceptanceErrors=[];
                    addEventListener('error',e=>window.__acceptanceErrors.push(String(e.message||e.error||'error')));
                    addEventListener('unhandledrejection',e=>window.__acceptanceErrors.push(String(e.reason||'unhandled rejection')));
                    """
                },
            )

            def evaluate(expression: str):
                return cdp.evaluate(expression)

            def screenshot(name: str) -> None:
                shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
                (OUT / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            def wait_app(seconds=0.8) -> None:
                deadline = time.time() + 8
                while time.time() < deadline:
                    if evaluate("document.readyState==='complete'&&!!document.querySelector('.app-topbar')"):
                        break
                    time.sleep(0.1)
                time.sleep(seconds)

            def navigate(mode="light", width=1440, height=900, reduce=False, seconds=0.8) -> None:
                cdp.call(
                    "Emulation.setDeviceMetricsOverride",
                    {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
                )
                cdp.call(
                    "Emulation.setEmulatedMedia",
                    {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if reduce else "no-preference"}]},
                )
                if evaluate("location.hostname") != "127.0.0.1":
                    cdp.call("Page.navigate", {"url": BASE_URL})
                    wait_app(0.3)
                evaluate(
                    "localStorage.setItem('velluma:appearance:v2',"
                    + json.dumps(json.dumps({"mode": mode, "motionLow": reduce}))
                    + ");localStorage.setItem('velluma:source-list-collapsed','0')"
                )
                cdp.call("Page.navigate", {"url": BASE_URL})
                wait_app(seconds)

            def click(selector: str, delay=0.24) -> None:
                ok = evaluate(
                    f"(()=>{{const e=document.querySelector({json.dumps(selector)});"
                    "if(!e)return false;e.click();return true})()"
                )
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(delay)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            def no_overflow(name: str) -> None:
                check(
                    name,
                    "document.documentElement.scrollWidth<=innerWidth+1&&"
                    "document.querySelector('.app-topbar').getBoundingClientRect().width<=innerWidth+1&&"
                    "document.querySelector('.app-main').getBoundingClientRect().width>0",
                )

            navigate("light")
            check("shell_light_geometry", "(()=>{const t=document.querySelector('.app-topbar').getBoundingClientRect();const r=document.querySelector('.app-rail').getBoundingClientRect();return t.height===52&&r.width===196&&r.top===52})()")
            check("six_real_destinations", "document.querySelectorAll('.rail-scroll .rail-item').length===6&&document.querySelector('.rail-item[aria-current=\"page\"]').getAttribute('aria-label')==='案头'")
            check("topbar_has_only_real_actions", "document.querySelectorAll('.topbar-btn').length===4&&!document.querySelector('.mac-window-controls')")
            no_overflow("library_no_horizontal_overflow")
            screenshot("library-light")

            click(".rail-collapse")
            check("manual_collapse_68", "document.querySelector('.app-rail').classList.contains('source-list-collapsed')&&Math.round(document.querySelector('.app-rail').getBoundingClientRect().width)===68")
            check("collapsed_accessible_names", "[...document.querySelectorAll('.rail-scroll .rail-item')].every(e=>e.getAttribute('aria-label')&&e.title)")
            screenshot("library-collapsed-light")
            click(".rail-collapse")
            check("manual_expand_196", "Math.round(document.querySelector('.app-rail').getBoundingClientRect().width)===196")

            click('.topbar-btn[aria-label^="外观（"]')
            check("appearance_panel_geometry", "(()=>{const r=document.querySelector('.appearance-panel').getBoundingClientRect();return r.left===204&&r.top===64&&r.right<=innerWidth&&r.bottom<=innerHeight})()")
            check("appearance_v2_controls", "document.querySelectorAll('.appearance-panel .seg-pill').length===2&&document.querySelectorAll('.appearance-panel .seg-pill__btn').length===4&&!!document.querySelector('.mac-switch')&&!document.querySelector('.theme-list')&&!document.querySelector('.bg-grid')")
            check("panel_motion_present", "getComputedStyle(document.querySelector('.mac-switch')).transitionDuration!=='0s'&&getComputedStyle(document.querySelector('.seg-pill__thumb')).transitionProperty.includes('transform')")
            screenshot("appearance-light")

            evaluate("(()=>{const b=[...document.querySelectorAll('.appearance-panel .seg-pill__btn')].find(e=>e.textContent.trim()==='深色');if(!b)throw new Error('missing 深色');b.click()})()")
            time.sleep(0.2)
            check("appearance_to_dark", "document.documentElement.classList.contains('dark')&&JSON.parse(localStorage.getItem('velluma:appearance:v2')).mode==='dark'")
            screenshot("appearance-dark")
            click(".ap-close")
            screenshot("library-dark")

            click('.topbar-btn[aria-label^="外观（"]')
            click(".mac-switch")
            check("motion_low_enabled", "document.documentElement.classList.contains('motion-low')&&JSON.parse(localStorage.getItem('velluma:appearance:v2')).motionLow===true")
            check("motion_low_disables_css_motion", "parseFloat(getComputedStyle(document.querySelector('.app-rail')).transitionDuration)<=0.001&&parseFloat(getComputedStyle(document.querySelector('.mac-switch')).transitionDuration)<=0.001")

            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1093, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.35)
            check("narrow_auto_collapses", "document.querySelector('.app-rail').classList.contains('source-list-collapsed')&&Math.round(document.querySelector('.app-rail').getBoundingClientRect().width)===68&&document.querySelector('.rail-collapse').disabled")
            panel_narrow = evaluate("(()=>{const e=document.querySelector('.appearance-panel');return {left:e.getBoundingClientRect().left,cssLeft:getComputedStyle(e).left,railCollapsed:!!document.querySelector('.app-rail.source-list-collapsed'),bodyHas:document.body.matches(':has(.source-list-collapsed)')}})()")
            record("narrow_panel_follows_rail", round(panel_narrow["left"]) == 76, panel_narrow)
            no_overflow("narrow_no_horizontal_overflow")
            screenshot("appearance-narrow-dark-reduced")
            click(".ap-close")
            screenshot("library-narrow-dark-reduced")

            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.25)
            check("wide_restores_user_expanded_preference", "Math.round(document.querySelector('.app-rail').getBoundingClientRect().width)===196&&!document.querySelector('.rail-collapse').disabled")

            # Reset to standard motion, then visit the real routes through Source List.
            evaluate("(()=>{const v=JSON.parse(localStorage.getItem('velluma:appearance:v2'));v.motionLow=false;v.mode='light';localStorage.setItem('velluma:appearance:v2',JSON.stringify(v));location.reload()})()")
            wait_app(1.0)
            route_targets = [("写作", "workspace"), ("大纲", "outline"), ("世界", "world"), ("文风", "style"), ("审读", "insights")]
            available = evaluate("document.querySelectorAll('.rail-scroll .rail-item:not(:disabled)').length")
            record("book_context_available", available == 6, available)
            if available == 6:
                for label, key in route_targets:
                    evaluate(f"(()=>{{const b=[...document.querySelectorAll('.rail-scroll .rail-item')].find(e=>e.getAttribute('aria-label')==={json.dumps(label)});if(b)b.click()}})()")
                    time.sleep(0.85)
                    check(f"route_{key}_reachable", f"location.hash.includes('/{key}')&&document.querySelector('.rail-item[aria-current=\"page\"]').getAttribute('aria-label')==={json.dumps(label)}")
                    no_overflow(f"route_{key}_shell_no_overflow")
                    if key in {"workspace", "world"}:
                        screenshot(f"route-{key}-light")
                evaluate("(()=>{const b=[...document.querySelectorAll('.rail-scroll .rail-item')].find(e=>e.getAttribute('aria-label')==='案头');if(b)b.click()})()")
                time.sleep(0.3)

            click('.topbar-btn[aria-label^="设置（"]')
            check("settings_modal_reachable", "!!document.querySelector('.ms-card[role=\"dialog\"]')")
            check("settings_modal_inside_viewport", "(()=>{const r=document.querySelector('.ms-card').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()")
            screenshot("settings-light")
            click(".ms-close")

            click('.topbar-btn[aria-label^="模型与 API"]', delay=0.4)
            check("api_modal_reachable", "!!document.querySelector('.ms-card[role=\"dialog\"]')")
            click(".ms-close")

            check("no_uncaught_browser_errors", "(window.__acceptanceErrors||[]).length===0")
            check("no_failed_book_load_toast", "!document.body.innerText.includes('加载书籍失败')")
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
    print(f"PASS: {len(results)} production shell checks")
