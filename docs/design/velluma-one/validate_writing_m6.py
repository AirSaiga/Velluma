# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
r"""M6B isolated real-Electron writing, keyboard and scrolling acceptance.

Creates one temporary book with two chapters through the real API, exercises only
that book, mocks every adaptive request inside this renderer, then deletes the book.
No real LLM request is allowed to leave the test page.

Run: .venv\Scripts\python.exe docs\design\velluma-one\validate_writing_m6.py
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import statistics
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from render_macos_previews import ROOT, free_port
from validate_electron_m6 import (
    EventedCDP,
    capture_native_window,
    close_devtools_targets,
    native_main_window,
    resize_native_window,
)


OUT = ROOT / "data" / "acceptance" / "writing-m6"
FRONTEND = ROOT / "frontend"
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})
    print(f"{name}: {'PASS' if passed else 'FAIL'}", flush=True)


def api(port: str, method: str, path: str, payload=None):
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api{path}", data=body, method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


class WritingCDP(EventedCDP):
    """Pump Fetch events while normal CDP calls wait; mock only this test renderer."""

    def __init__(self, ws_url: str, chapter_ids: set[str]) -> None:
        super().__init__(ws_url)
        self.chapter_ids = chapter_ids
        self.fail_next_save = False
        self.save_attempts = 0
        self.injected_save_failures = 0
        self.adaptive_requests: list[dict] = []

    def _capture(self, message: dict) -> None:
        if message.get("method") == "Fetch.requestPaused":
            params = message["params"]
            request_id = params["requestId"]
            request = params["request"]
            url = request["url"]
            method = request["method"]
            if "/adaptive/" in url:
                # CORS 预检不含 LLM 工作，放行给真实后端；真正的 heartbeat POST 才 mock。
                if method == "OPTIONS":
                    self.ws.send(json.dumps({
                        "id": next(self.ids), "method": "Fetch.continueRequest",
                        "params": {"requestId": request_id},
                    }))
                    return
                if url.endswith("/adaptive/heartbeat") and method == "POST":
                    payload = {
                        "dock_parts": [], "dock_muted": False, "onstage_guests": [],
                        "direction_cards": [], "intent_source": "none", "intent_arc": "",
                        "intent_confidence": 0.0, "fact_count": 0, "total_words": 0,
                        "activated": [], "signals": [], "canon_hints": [],
                        "last_component_errors": {},
                    }
                    self.adaptive_requests.append({"url": url, "action": "fulfilled-heartbeat"})
                    self.ws.send(json.dumps({
                        "id": next(self.ids), "method": "Fetch.fulfillRequest",
                        "params": {
                            "requestId": request_id, "responseCode": 200,
                            "responseHeaders": [
                                {"name": "Content-Type", "value": "application/json"},
                                {"name": "Access-Control-Allow-Origin", "value": "*"},
                            ],
                            "body": base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii"),
                        },
                    }))
                else:
                    self.adaptive_requests.append({"url": url, "action": "blocked"})
                    self.ws.send(json.dumps({
                        "id": next(self.ids), "method": "Fetch.failRequest",
                        "params": {"requestId": request_id, "errorReason": "Aborted"},
                    }))
                return
            is_chapter_save = method == "PUT" and any(url.endswith(f"/api/chapters/{cid}") for cid in self.chapter_ids)
            if is_chapter_save:
                self.save_attempts += 1
                if self.fail_next_save:
                    self.fail_next_save = False
                    self.injected_save_failures += 1
                    self.ws.send(json.dumps({
                        "id": next(self.ids), "method": "Fetch.failRequest",
                        "params": {"requestId": request_id, "errorReason": "Failed"},
                    }))
                    return
            self.ws.send(json.dumps({
                "id": next(self.ids), "method": "Fetch.continueRequest",
                "params": {"requestId": request_id},
            }))
            return
        super()._capture(message)


def main() -> list[dict]:
    RESULTS.clear()
    OUT.mkdir(parents=True, exist_ok=True)
    backend_port = (ROOT / "data" / "port.txt").read_text(encoding="utf-8").strip()
    frontend_port = (ROOT / "data" / "frontend_port.txt").read_text(encoding="utf-8").strip()
    book_id = None
    chapter_ids: set[str] = set()
    process = None
    cdp = None
    profile = Path(tempfile.mkdtemp(prefix="velluma-writing-m6-", dir=OUT.parent)).resolve()
    debug_port = free_port()
    try:
        book = api(backend_port, "POST", "/books", {"title": f"M6B-隔离验收-{time.time_ns()}", "genre": "临时验收"})
        book_id = book["id"]
        long_html = "".join(f"<p>第{i:02d}段，雨落在旧城的石阶上，远处灯火未熄。</p>" for i in range(1, 46))
        first = api(backend_port, "POST", f"/books/{book_id}/chapters", {
            "book_id": book_id, "chapter_number": 1, "chapter_name": "甲章·隔离", "title": "甲章·隔离",
            "content_text": "", "draft_text": "", "status": "draft",
        })
        second = api(backend_port, "POST", f"/books/{book_id}/chapters", {
            "book_id": book_id, "chapter_number": 2, "chapter_name": "乙章·隔离", "title": "乙章·隔离",
            "content_text": "", "draft_text": "", "status": "draft",
        })
        first_id, second_id = first["id"], second["id"]
        chapter_ids = {first_id, second_id}

        env = os.environ.copy()
        env.pop("ELECTRON_RUN_AS_NODE", None)
        env.update({
            "VELLUMA_SERVICES_READY": "1", "VELLUMA_BACKEND_PORT": backend_port,
            "VELLUMA_FRONTEND_PORT": frontend_port, "NODE_ENV": "development",
        })
        electron = FRONTEND / "node_modules" / "electron" / "dist" / "electron.exe"
        with (OUT / "electron.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([
                str(electron), ".", f"--remote-debugging-port={debug_port}", f"--user-data-dir={profile}",
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling",
            ], cwd=FRONTEND, env=env, stdout=log, stderr=log)
            page = None
            deadline = time.time() + 60
            while time.time() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Electron exited: {process.returncode}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json/list", timeout=1) as response:
                        targets = json.load(response)
                    page = next((p for p in targets if p.get("type") == "page" and f":{frontend_port}" in p.get("url", "")), None)
                    if page:
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(0.2)
            if not page:
                raise RuntimeError("Timed out waiting for Electron renderer")
            close_devtools_targets(debug_port)
            cdp = WritingCDP(page["webSocketDebuggerUrl"], chapter_ids)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Log.enable")
            cdp.call("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": """
                window.__acceptanceErrors=[];
                addEventListener('error',e=>window.__acceptanceErrors.push(String(e.message||e.error||'error')));
                addEventListener('unhandledrejection',e=>window.__acceptanceErrors.push(String(e.reason||'unhandled rejection')));
                window.__failDraftWrites=false;
                const originalSetItem=Storage.prototype.setItem;
                Storage.prototype.setItem=function(k,v){
                  if(window.__failDraftWrites&&String(k).startsWith('velluma:draft:')) {
                    throw new DOMException('M6B injected quota failure','QuotaExceededError');
                  }
                  return originalSetItem.call(this,k,v);
                };
            """})

            def evaluate(expression: str):
                return cdp.evaluate(expression)

            def wait_until(expression: str, timeout: float = 15) -> None:
                end = time.time() + timeout
                while time.time() < end:
                    if evaluate(expression):
                        return
                    time.sleep(0.1)
                raise AssertionError(f"Timed out: {expression}; url={evaluate('location.href')}; body={evaluate('document.body.innerText.slice(0,500)')}")

            def key(key_name: str, code: str, key_code: int, modifiers: int = 0) -> None:
                params = {"key": key_name, "code": code, "windowsVirtualKeyCode": key_code, "nativeVirtualKeyCode": key_code, "modifiers": modifiers}
                cdp.call("Input.dispatchKeyEvent", {"type": "rawKeyDown", **params})
                cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", **params})

            def insert(text: str) -> None:
                cdp.call("Input.insertText", {"text": text})

            def focus_editor() -> None:
                evaluate("document.querySelector('.ProseMirror').focus()")

            def editor_text() -> str:
                return evaluate("document.querySelector('.ProseMirror').innerText")

            def screenshot(name: str) -> None:
                hwnd = native_main_window(process.pid)
                capture_native_window(hwnd).save(OUT / f"{name}.png")

            def open_chapter(chapter_id: str) -> None:
                evaluate(f"location.hash='#/workspace/{book_id}/{chapter_id}'")
                wait_until(f"location.hash.includes('{chapter_id}')&&!!document.querySelector('.ProseMirror')")
                time.sleep(0.4)

            # 先等初始路由与 store 就绪，再切 hash；过早 Page.navigate 会被初始 /library 覆盖。
            wait_until("document.readyState==='complete'&&!!document.querySelector('.app-topbar')&&location.hash==='#/library'&&document.querySelectorAll('.index-row').length>0")
            # main.cjs 在 loadURL resolve 后才 openDevTools；此时再关才真正关闭。
            close_devtools_targets(debug_port)
            time.sleep(0.3)
            evaluate("localStorage.setItem('velluma:assist:enabled','1');localStorage.setItem('velluma:appearance:v2',JSON.stringify({mode:'light',motionLow:false}))")
            evaluate(f"location.hash='#/workspace/{book_id}/{first_id}'")
            wait_until("document.readyState==='complete'&&!!document.querySelector('.ProseMirror')")
            hwnd = native_main_window(process.pid)
            resize_native_window(hwnd, 1280, 800)
            cdp.call("Page.bringToFront")

            # ≥4 字激活：3 字未激活，第 4 字才出现辅助轨；心跳由本类 mock。
            focus_editor()
            insert("雨夜来")
            time.sleep(0.3)
            record("three_chars_do_not_activate", not evaluate("!!document.querySelector('.hint-rail-host')"))
            insert("客")
            wait_until("!!document.querySelector('.hint-rail-host')")
            record("four_chars_activate", True)
            heartbeat_deadline = time.time() + 6
            while time.time() < heartbeat_deadline and not any(x["action"] == "fulfilled-heartbeat" for x in cdp.adaptive_requests):
                evaluate("true")
                time.sleep(0.1)
            record("heartbeat_mocked_without_llm", any(x["action"] == "fulfilled-heartbeat" for x in cdp.adaptive_requests), cdp.adaptive_requests[:5])

            # 激活门槛必须空章验证；随后才注入长文夹具并重载，避免预置正文提前激活。
            api(backend_port, "PUT", f"/chapters/{first_id}", {"content_text": long_html, "draft_text": long_html})
            cdp.call("Page.reload", {"ignoreCache": True})
            wait_until("document.readyState==='complete'&&!!document.querySelector('.ProseMirror')&&document.querySelector('.ProseMirror').innerText.includes('第45段')")
            close_devtools_targets(debug_port)
            time.sleep(0.3)
            resize_native_window(hwnd, 1280, 800)

            # 网络保存失败一次：草稿真实存在，页头持续失败，重试同通道成功并清草稿。
            focus_editor()
            cdp.fail_next_save = True
            insert("，甲章水印")
            wait_until("document.querySelector('.page-head__save--error')?.textContent.includes('已存本地草稿')")
            draft_expr = f"JSON.parse(localStorage.getItem('velluma:draft:{first_id}')||'null')?.content||''"
            record("network_failure_keeps_real_draft", "甲章水印" in evaluate(draft_expr))
            record("network_failure_persistent_retry", evaluate("!!document.querySelector('.page-head__retry-btn')"))
            screenshot("network-save-failure")
            evaluate("document.querySelector('.page-head__retry-btn').click()")
            wait_until("document.querySelector('.page-head__save')?.textContent.includes('已保存')&&!document.querySelector('.page-head__retry-btn')")
            record("retry_success_clears_matching_draft", evaluate(f"localStorage.getItem('velluma:draft:{first_id}')===null"))
            saved = api(backend_port, "GET", f"/chapters/{first_id}")
            record("retry_persists_original_payload", "甲章水印" in (saved.get("content_text") or ""))

            # localStorage 写失败 + 网络失败：只能承诺本页内存，重试后画布文字仍在。
            evaluate("window.__failDraftWrites=true")
            cdp.fail_next_save = True
            insert("，内存兜底")
            wait_until("document.querySelector('.page-head__save--error')?.textContent.includes('仅保留在本页内存')")
            record("storage_failure_never_claims_draft", evaluate(f"localStorage.getItem('velluma:draft:{first_id}')===null"))
            record("storage_failure_memory_text_retained", "内存兜底" in editor_text())
            screenshot("memory-only-save-failure")
            evaluate("window.__failDraftWrites=false;document.querySelector('.page-head__retry-btn').click()")
            wait_until("document.querySelector('.page-head__save')?.textContent.includes('已保存')&&!document.querySelector('.page-head__retry-btn')")
            record("memory_retry_keeps_editor_text", "内存兜底" in editor_text())

            # 两章切换：乙章独立写入，回甲章无交叉文本。
            first_text = editor_text()
            open_chapter(second_id)
            record("second_chapter_has_no_first_text", "甲章水印" not in editor_text() and "内存兜底" not in editor_text())
            focus_editor()
            insert("乙章独立正文")
            wait_until("document.querySelector('.page-head__save')?.textContent.includes('已保存')")
            second_saved = api(backend_port, "GET", f"/chapters/{second_id}")
            record("second_chapter_saved_independently", "乙章独立正文" in (second_saved.get("content_text") or ""))
            open_chapter(first_id)
            record("first_chapter_no_cross_chapter_pollution", "乙章独立正文" not in editor_text() and "甲章水印" in editor_text() and "内存兜底" in editor_text())
            record("first_chapter_text_not_degraded", editor_text() == first_text)

            # 真实选区工具条滚动跟随 + Alt+F10 双向焦点 + Esc 单层关闭。
            evaluate("document.querySelectorAll('.toast-close').forEach(e=>e.click())")
            selection_setup = """
            (()=>{
              const pm=document.querySelector('.ProseMirror');pm.focus();
              let sc=pm.parentElement;
              while(sc&&!(sc.scrollHeight>sc.clientHeight+50&&/auto|scroll/.test(getComputedStyle(sc).overflowY)))sc=sc.parentElement;
              if(!sc)return null;
              sc.scrollTop=120;sc.dispatchEvent(new Event('scroll',{bubbles:true}));
              const p=pm.querySelectorAll('p')[10];if(!p)return null;
              const r=p.getBoundingClientRect();window.__m6ScrollContainer=sc;
              return {x:r.left+3,y:r.top+r.height/2,endX:Math.min(r.left+90,r.right-3),scrollTop:sc.scrollTop};
            })()
            """
            selection_point = evaluate(selection_setup)
            record("selection_fixture_ready", bool(selection_point), selection_point)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": selection_point["x"], "y": selection_point["y"], "buttons": 0})
            cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": selection_point["x"], "y": selection_point["y"], "button": "left", "buttons": 1, "clickCount": 1})
            time.sleep(0.1)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": selection_point["endX"], "y": selection_point["y"], "button": "left", "buttons": 1})
            time.sleep(0.1)
            cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": selection_point["endX"], "y": selection_point["y"], "button": "left", "buttons": 0, "clickCount": 1})
            # 部分 Electron/CDP 路径只更新 DOM Selection，补发同源通知让 PM selectionReader 同步。
            evaluate("document.dispatchEvent(new Event('selectionchange'))")
            time.sleep(0.8)
            selection_debug = evaluate("({selected:getSelection().toString(),active:document.activeElement.className,toolbar:!!document.querySelector('.selection-toolbar'),errors:window.__acceptanceErrors})")
            selection_debug["cdpExceptions"] = [m for m in cdp.console if m.get("method") == "Runtime.exceptionThrown"][-3:]
            record("real_mouse_selection_created", bool(selection_debug["selected"]), selection_debug)
            screenshot("selection-attempt")
            wait_until("!!document.querySelector('.selection-toolbar')")
            before = evaluate("({top:document.querySelector('.selection-toolbar').getBoundingClientRect().top,scroll:window.__m6ScrollContainer.scrollTop})")
            evaluate("window.__m6ScrollContainer.scrollTop+=70;window.__m6ScrollContainer.dispatchEvent(new Event('scroll',{bubbles:true}))")
            time.sleep(0.35)
            after = evaluate("({top:document.querySelector('.selection-toolbar').getBoundingClientRect().top,scroll:window.__m6ScrollContainer.scrollTop})")
            record("selection_toolbar_follows_scroll", abs(after["top"] - before["top"]) > 20, {"before": before, "after": after})
            key("F10", "F10", 121, 1)
            record("alt_f10_enters_toolbar", evaluate("document.querySelector('.selection-toolbar').contains(document.activeElement)"))
            key("F10", "F10", 121, 1)
            record("alt_f10_returns_editor", evaluate("document.activeElement===document.querySelector('.ProseMirror')"))
            key("Escape", "Escape", 27)
            wait_until("!document.querySelector('.selection-toolbar')")
            record("escape_closes_only_selection_toolbar", True)

            # Shift+Tab 真实焦点导航与可见焦点环。
            focus_editor()
            key("Tab", "Tab", 9, 8)
            focus_detail = evaluate("(()=>{const e=document.activeElement,s=getComputedStyle(e);return {outside:e!==document.querySelector('.ProseMirror'),tag:e.tagName,name:e.getAttribute('aria-label')||e.title||e.textContent.trim().slice(0,40),outline:s.outlineStyle+' '+s.outlineWidth,shadow:s.boxShadow}})()")
            focus_visible = focus_detail["outline"] != "none 0px" or focus_detail["shadow"] != "none"
            record("shift_tab_exits_editor", focus_detail["outside"], focus_detail)
            record("keyboard_focus_visible", focus_visible, focus_detail)

            # Esc 栈：查找条与 Inspector 同时在屏时，一次只关一层。
            evaluate("[...document.querySelectorAll('.assist-rail__btn')].find(e=>e.title.startsWith('打算'))?.click()")
            wait_until("!!document.querySelector('.inspector-drawer')")
            focus_editor()
            key("f", "KeyF", 70, 2)
            wait_until("!!document.querySelector('.find-bar')")
            key("Escape", "Escape", 27)
            wait_until("!document.querySelector('.find-bar')")
            record("first_escape_closes_find_only", evaluate("!!document.querySelector('.inspector-drawer')"))
            key("Escape", "Escape", 27)
            wait_until("!document.querySelector('.inspector-drawer')")
            record("second_escape_closes_inspector", True)

            # 真实 IME composition 期间的 Tab/Space 不触发 dock/stitch。
            focus_editor()
            cdp.call("Input.imeSetComposition", {"text": "候选", "selectionStart": 2, "selectionEnd": 2})
            key("Tab", "Tab", 9)
            key(" ", "Space", 32)
            record("ime_composition_does_not_open_ai_layers", not evaluate("!!document.querySelector('.spark-dock,.beat-dock,[data-ghost-draft]')"))
            cdp.call("Input.imeSetComposition", {"text": "", "selectionStart": 0, "selectionEnd": 0})
            insert("输入法提交")

            # 长正文真实输入采样：记录 p50/p95/LongTask，不宣称固定帧率。
            sampler = """
            new Promise(resolve=>{const deltas=[],longTasks=[];let start=performance.now(),prev=start,observer;
              try{observer=new PerformanceObserver(list=>{for(const e of list.getEntries())longTasks.push(e.duration)});observer.observe({entryTypes:['longtask']})}catch{}
              function tick(now){deltas.push(now-prev);prev=now;if(now-start<2200)requestAnimationFrame(tick);else{if(observer)observer.disconnect();resolve({deltas,longTasks,elapsed:now-start})}}requestAnimationFrame(tick)})
            """
            request_id = cdp.call_async("Runtime.evaluate", {"expression": sampler, "awaitPromise": True, "returnByValue": True})
            focus_editor()
            for _ in range(24):
                insert("长文输入。")
                time.sleep(0.04)
            sample = cdp.wait_for(request_id)["result"]["value"]
            deltas = sample["deltas"][1:]
            p50 = round(statistics.median(deltas), 2) if deltas else None
            p95 = round(statistics.quantiles(deltas, n=20)[-1], 2) if len(deltas) > 1 else None
            perf = {"p50_ms": p50, "p95_ms": p95, "longTasks_ms": sample["longTasks"], "frames": len(deltas), "sample_ms": round(sample["elapsed"], 2), "window": {"width": 1280, "height": 800}, "dpr": evaluate("devicePixelRatio"), "disable_gpu": False}
            record("long_text_input_cadence", p50 is not None and p50 <= 34 and (p95 or 0) <= 100 and not [x for x in sample["longTasks"] if x > 150], perf)

            unnamed = evaluate("[...document.querySelectorAll('button')].filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0}).filter(e=>!(e.getAttribute('aria-label')||e.title||e.textContent.trim())).map(e=>e.outerHTML.slice(0,160))")
            record("visible_buttons_have_accessible_names", not unnamed, unnamed)
            record("save_failure_injections_exactly_two", cdp.injected_save_failures == 2, {"failures": cdp.injected_save_failures, "saveAttempts": cdp.save_attempts})
            record("no_uncaught_renderer_errors", not evaluate("(window.__acceptanceErrors||[]).length"), evaluate("window.__acceptanceErrors"))
            screenshot("writing-final")
    finally:
        if cdp:
            cdp.close()
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if book_id:
            try:
                api(backend_port, "DELETE", f"/books/{book_id}")
                record("temporary_book_deleted", True, book_id)
            except Exception as exc:
                record("temporary_book_deleted", False, f"{book_id}: {exc}")
        (OUT / "validation.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
        if profile.exists() and profile.parent == OUT.parent.resolve():
            shutil.rmtree(profile)
    return RESULTS


if __name__ == "__main__":
    results = main()
    failed = [result["name"] for result in results if not result["passed"]]
    print(f"Evidence: {OUT}")
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
    print(f"PASS: {len(results)} isolated real-Electron writing checks")
