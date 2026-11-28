# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Validate M4 world map, drawers, motion and outline through real Edge/CDP.

All world and outline operations are read-only: no event, entity, chapter or
 timeline-view mutations are submitted.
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


OUT = ROOT / "data" / "acceptance" / "macos-m4"
BASE = "http://127.0.0.1:5175/"
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-m4-", dir=ROOT / "data")).resolve()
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

            def full_reload(hash_path: str, mode="light", width=1440, height=900, reduce=False) -> None:
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
                cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if reduce else "no-preference"}]})
                if evaluate("location.hostname") != "127.0.0.1":
                    cdp.call("Page.navigate", {"url": BASE + "#/library"})
                    wait_for("!!document.querySelector('.app-topbar')", settle=0.2)
                evaluate("(()=>{localStorage.setItem('velluma:appearance:v2',"
                         + json.dumps(json.dumps({"mode": mode, "motionLow": reduce}))
                         + ");localStorage.setItem('velluma:source-list-collapsed','0');location.hash="
                         + json.dumps("#/" + hash_path.lstrip("/"))
                         + ";location.reload()})()")
                wait_for("document.readyState==='complete'&&!!document.querySelector('.app-topbar')", settle=0.8)

            def click(selector: str, delay=0.3) -> None:
                ok = evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(!e)return false;e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(delay)

            def click_text(selector: str, text: str, delay=0.3) -> None:
                ok = evaluate(f"(()=>{{const e=[...document.querySelectorAll({json.dumps(selector)})].find(e=>e.textContent.trim().includes({json.dumps(text)}));if(!e)return false;e.click();return true}})()")
                if not ok:
                    raise AssertionError(f"Missing text target: {selector} / {text}")
                time.sleep(delay)

            def nav(label: str, delay=0.8) -> None:
                evaluate(f"(()=>{{const e=[...document.querySelectorAll('.rail-scroll .rail-item')].find(e=>e.getAttribute('aria-label')==={json.dumps(label)});if(e)e.click()}})()")
                time.sleep(delay)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            full_reload("library")
            nav("世界", delay=1.2)
            wait_for("!!document.querySelector('.world-map.leaflet-container')", settle=0.8)
            check("world_map_loaded", "document.querySelectorAll('.world-map.leaflet-container').length===1&&document.querySelectorAll('.atlas-rail .ar-btn').length===9")
            check("world_no_horizontal_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            screenshot("world-light")

            before = evaluate("({w:document.querySelector('.world-map').clientWidth,scale:document.querySelector('.wm-scalebar')?.textContent||''})")
            click(".rail-collapse", delay=0.5)
            after = evaluate("({w:document.querySelector('.world-map').clientWidth,scale:document.querySelector('.wm-scalebar')?.textContent||''})")
            record("source_list_resize_invalidates_map", after["w"] == before["w"] + 128 and after["scale"] == before["scale"], {"before": before, "after": after})
            click(".rail-collapse", delay=0.4)
            expanded = evaluate("document.querySelector('.world-map').clientWidth")
            record("source_list_restore_map_width", expanded == before["w"], {"expected": before["w"], "actual": expanded})

            click(".atlas-compass", delay=0.2)
            compass = evaluate("(()=>{const e=document.querySelector('.ac-needle');const s=getComputedStyle(e);return {name:s.animationName,count:s.animationIterationCount,home:document.querySelector('.atlas-compass').className}})()")
            record("compass_home_is_one_shot", compass["name"].startswith("compass-home") and compass["count"] == "1", compass)
            time.sleep(1.4)
            check("compass_has_no_idle_loop", "!getComputedStyle(document.querySelector('.ac-needle')).animationName.startsWith('compass-sway')")

            check("character_nodes_have_no_breathe_loop", "[...document.querySelectorAll('.wm-char-head,.wm-node-head')].every(e=>!getComputedStyle(e).animationName.startsWith('wm-breathe'))")
            check("star_nodes_have_no_spin_loop", "[...document.querySelectorAll('.wm-char--star .wm-char-head,.wm-node--star .wm-node-head')].every(e=>!getComputedStyle(e,'::after').animationName.startsWith('wm-star-spin'))")
            check("blank_card_has_no_bob_loop", "[...document.querySelectorAll('.wm-blankcard')].every(e=>!getComputedStyle(e).animationName.startsWith('wm-blankcard-bob'))")
            check("moving_track_semantics_preserved", "[...document.querySelectorAll('path.wm-track-flow')].every(e=>getComputedStyle(e).animationName.startsWith('wm-dash-flow'))")

            click('.ar-btn[title="地点"]')
            check("location_drawer_opens_as_overlay", "(()=>{const r=document.querySelector('.atlas-drawer').getBoundingClientRect();return r.width===340&&r.top===100&&r.right<=innerWidth&&document.querySelectorAll('.world-map.leaflet-container').length===1})()")
            screenshot("world-location-drawer-light")
            click(".ds-close")
            check("location_drawer_closes", "!document.querySelector('.atlas-drawer')")

            click('.ar-btn[title="角色"]')
            check("character_panel_opens", "!!document.querySelector('.atlas-drawer')&&document.querySelectorAll('.entity-card').length>=1")
            click(".entity-card")
            check("entity_detail_content_utf8_intact", "(()=>{const e=document.querySelector('.edd');if(!e)return false;const t=e.innerText;return t.length>0&&!/[瀹鍒绉璇€�]/.test(t)&&e.getBoundingClientRect().width===340})()")
            screenshot("world-entity-detail-light")
            click(".edd-close")
            click('.ar-btn[title="角色"]')

            click('.ar-btn[title^="真相账本"]')
            check("canon_panel_opens", "!!document.querySelector('.atlas-drawer')")
            screenshot("world-canon-light")
            click('.ar-btn[title^="真相账本"]')

            nav("大纲", delay=0.9)
            wait_for("!!document.querySelector('.axis-wrap')", settle=0.4)
            check("outline_axis_and_cards_loaded", "document.querySelectorAll('.axis-col-hit').length>=1&&document.querySelectorAll('.oc-card').length>=1")
            click(".oc-edit-btn")
            check("outline_editor_expands_accessibly", "!!document.querySelector('.oc-textarea')&&document.querySelector('.oc-edit-btn').getAttribute('aria-expanded')==='true'")
            screenshot("outline-editor-light")
            click(".oc-edit-btn")
            check("outline_editor_collapses_without_input", "!document.querySelector('.oc-textarea')")
            evaluate("(()=>{const e=document.querySelector('.axis-col-hit');e.focus();e.dispatchEvent(new KeyboardEvent('keydown',{key:' ',bubbles:true,cancelable:true}));return true})()")
            check("outline_axis_space_keyboard_seek", "!document.querySelector('.oc-textarea')&&document.activeElement.classList.contains('axis-col-hit')")
            check("outline_no_horizontal_overflow", "document.documentElement.scrollWidth<=innerWidth+1")

            full_reload("library", mode="dark", width=1093, height=700, reduce=True)
            nav("世界", delay=1.1)
            wait_for("!!document.querySelector('.world-map.leaflet-container')", settle=0.5)
            check("world_dark_mode_applied", "document.documentElement.classList.contains('dark')")
            dark_surface = evaluate("(()=>{const m=document.querySelector('.world-map');const s=getComputedStyle(m);const v=getComputedStyle(document.querySelector('.wm-vignette'));return {background:s.backgroundColor,filter:s.filter,opacity:s.opacity,vignette:v.backgroundImage,colorScheme:s.colorScheme}})()")
            record("world_dark_surface_diagnostics", dark_surface["background"] == "rgb(231, 215, 182)", dark_surface)
            check("world_narrow_no_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            screenshot("world-narrow-dark-reduced")
            click('.ar-btn[title="地点"]')
            check("narrow_drawer_inside_viewport", "(()=>{const r=document.querySelector('.atlas-drawer').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=52&&r.bottom<=innerHeight})()")
            check("reduced_motion_drawer_static", "parseFloat(getComputedStyle(document.querySelector('.atlas-drawer')).transitionDuration)<=0.001")
            screenshot("world-narrow-dark-drawer")

            nav("大纲", delay=0.8)
            wait_for("!!document.querySelector('.axis-wrap')", settle=0.3)
            check("outline_dark_narrow_no_overflow", "document.documentElement.scrollWidth<=innerWidth+1")
            screenshot("outline-narrow-dark-reduced")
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
    print(f"PASS: {len(results)} M4 production checks")
