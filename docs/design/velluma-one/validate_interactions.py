# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Exercise Velluma One prototype interactions through Edge CDP."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

from render_previews import CDP, OUT, PROTOTYPE, ROOT, find_edge, free_port, wait_for_page


results: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    results.append({"name": name, "passed": bool(passed), "detail": detail})


def main() -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-one-interactions-", dir=ROOT / "data")).resolve()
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

            def click(selector: str) -> None:
                ok = evaluate(f"(()=>{{const e=document.querySelector({json.dumps(selector)});if(!e)return false;if(e.focus)e.focus();e.dispatchEvent(new MouseEvent('click',{{bubbles:true,cancelable:true,view:window}}));return true}})()")
                if not ok:
                    raise AssertionError(f"Missing click target: {selector}")
                time.sleep(0.08)

            def key(key_name: str, ctrl=False, selector: str | None = None) -> None:
                target = f"document.querySelector({json.dumps(selector)})" if selector else "document.body"
                evaluate(f"(()=>{{const t={target};t.dispatchEvent(new KeyboardEvent('keydown',{{key:{json.dumps(key_name)},ctrlKey:{str(ctrl).lower()},bubbles:true,cancelable:true}}));return true}})()")
                time.sleep(0.08)

            def check(name: str, expression: str) -> None:
                value = evaluate(expression)
                record(name, bool(value), value)

            def screenshot(name: str) -> None:
                # 预览图展示稳定工作态，不保留测试过程中连续触发的临时 Toast。
                evaluate("document.querySelector('#toastRegion').replaceChildren()")
                shot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
                (OUT / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))

            navigate()
            check("initial_writing_light", "document.body.dataset.activeView==='writing'&&document.documentElement.dataset.theme==='light'")
            click("#themeToggle")
            check("theme_to_dark", "document.documentElement.dataset.theme==='dark'&&document.querySelector('#themeLabel').textContent==='Dark'")
            click("#themeToggle")
            check("theme_to_light", "document.documentElement.dataset.theme==='light'")

            click("#outlineButton")
            check("outline_opens", "!document.querySelector('#outlinePanel').hidden")
            click('.chapter-link[data-chapter="第十三章|白塔背面"]')
            check("chapter_select_closes_and_updates", "document.querySelector('#outlinePanel').hidden&&document.querySelector('#chapterTitle').textContent==='白塔背面'")
            check("toast_stack_capped", "document.querySelector('#toastRegion').children.length<=2")

            click("#assistantButton")
            check("assistant_opens_without_layout_shift", "!document.querySelector('#assistantDock').hidden&&getComputedStyle(document.querySelector('#assistantDock')).position==='fixed'")
            click('.dock-tab[data-dock="memory"]')
            check("assistant_memory_tab", "!document.querySelector('[data-dock-panel=\"memory\"]').hidden")
            screenshot("writing-assistant-light")
            key("Escape")
            check("escape_closes_assistant", "document.querySelector('#assistantDock').hidden")

            click("#holdGhost")
            check("ghost_hold", "document.querySelector('#ghostBlock').classList.contains('held')&&document.querySelector('#ghostHints').textContent.includes('已暂留')")
            click("#acceptHeld")
            check("ghost_accept", "document.querySelector('#ghostBlock').hidden&&document.querySelector('#manuscript').textContent.includes('守住可以回头的地方')")
            click("#ghostRestore")
            evaluate("document.querySelector('#ghostBlock').scrollIntoView({block:'center'})")
            time.sleep(0.1)
            screenshot("writing-ghost-light")
            click("#discardGhost")
            check("ghost_discard_restore_visible", "document.querySelector('#ghostBlock').hidden&&!document.querySelector('#ghostRestore').hidden")
            click("#ghostRestore")
            key("Tab")
            check("ghost_tab_keyboard_accept", "document.querySelector('#ghostBlock').hidden&&!document.querySelector('#ghostRestore').hidden")

            click("#focusButton")
            check("focus_enters", "document.body.classList.contains('focus-mode')&&!document.querySelector('#focusExit').hidden")
            key("Escape")
            check("focus_escape_exits", "!document.body.classList.contains('focus-mode')")

            click("#commandEntry")
            check("command_opens_and_focuses", "!document.querySelector('#commandModal').hidden&&document.activeElement.id==='commandInput'")
            evaluate("document.querySelector('#commandInput').value='世界';document.querySelector('#commandInput').dispatchEvent(new Event('input',{bubbles:true}))")
            key("Enter", selector="#commandInput")
            check("command_executes_world", "document.querySelector('#commandModal').hidden&&document.body.dataset.activeView==='world'")
            click('.map-node[data-location="tower"]')
            check("world_location_detail", "!document.querySelector('#worldDetail').hidden&&document.querySelector('#locationName').textContent==='白塔'")
            key("Escape")
            check("world_detail_escape", "document.querySelector('#worldDetail').hidden")

            navigate("style", "dark")
            click('.sample-item[data-sample="letter"]')
            check("style_sample_switch", "document.querySelector('#sampleTitle').textContent==='没有寄出的信'")
            click('[data-style-mode="fitting"]')
            click("#tryStyle")
            check("style_fitting_output", "document.querySelector('#tryOutput').textContent.length>20&&!document.querySelector('#tryOutput').textContent.includes('试写会保留事实')")

            navigate("review", "dark")
            click("#createVersion")
            check("version_modal", "!document.querySelector('#versionModal').hidden")
            evaluate("document.querySelector('#versionName').value='港口定稿前'")
            click("#confirmVersion")
            check("version_created", "document.querySelector('#versionModal').hidden&&document.querySelector('#versionList').textContent.includes('港口定稿前')")
            click("#restoreVersion")
            check("restore_confirmation", "!document.querySelector('#restoreModal').hidden")
            click("#confirmRestore")
            check("restore_safe_copy", "document.querySelector('#restoreModal').hidden&&document.querySelector('#toastRegion').textContent.includes('当前正文没有被替换')")

            navigate("export", "light")
            for _ in range(4):
                click("#bindingNext")
            check("binding_export_complete", "document.querySelector('#bindingBadge').textContent==='导出完成'&&document.querySelector('#doneHeading').textContent==='导出完成'")
            screenshot("export-complete-light")

            click("#settingsButton")
            click("#motionToggle")
            check("reduced_motion_toggle", "document.documentElement.classList.contains('reduce-motion')&&document.querySelector('#motionToggle').getAttribute('aria-checked')==='true'")
            key("Escape")
            check("settings_escape", "document.querySelector('#settingsModal').hidden")

            key("k", ctrl=True)
            check("ctrl_k_opens_command", "!document.querySelector('#commandModal').hidden")
            key("Escape")
            check("modal_focus_restored", "document.querySelector('#commandModal').hidden&&document.activeElement.id==='settingsButton'")

            check("no_horizontal_overflow_after_flow", "document.documentElement.scrollWidth<=innerWidth+1")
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
