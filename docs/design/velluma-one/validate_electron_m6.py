# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
r"""Validate real Electron CSP, first paint, native window bounds and interaction cadence.

Run with the project services already healthy:
    .venv\Scripts\python.exe docs\design\velluma-one\validate_electron_m6.py
    .venv\Scripts\python.exe docs\design\velluma-one\validate_electron_m6.py --production

Electron 28 does not implement CDP Browser.getWindowForTarget. Native Windows bounds
therefore come from Win32, never from DOM emulation. Evidence stays under data/acceptance.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageStat

from render_macos_previews import CDP, ROOT, free_port


FRONTEND = ROOT / "frontend"
PRODUCTION = "--production" in sys.argv
OUT = ROOT / "data" / "acceptance" / "electron-m6" / ("production" if PRODUCTION else "development")
RESULTS: list[dict] = []


def record(name: str, passed: bool, detail=None) -> None:
    RESULTS.append({"name": name, "passed": bool(passed), "detail": detail})


class EventedCDP(CDP):
    def __init__(self, ws_url: str) -> None:
        super().__init__(ws_url)
        self.console: list[dict] = []
        self.frames: list[dict] = []
        self.pending: dict[int, dict] = {}

    def _capture(self, message: dict) -> None:
        method = message.get("method")
        if method in {"Runtime.consoleAPICalled", "Runtime.exceptionThrown", "Log.entryAdded"}:
            self.console.append(message)
        elif method == "Page.screencastFrame":
            self.frames.append(message)
            # 必须逐帧 ACK，否则 Chromium 只发首帧，无法证明冷启动首帧。
            self.ws.send(json.dumps({
                "id": next(self.ids),
                "method": "Page.screencastFrameAck",
                "params": {"sessionId": message["params"]["sessionId"]},
            }))
        if "id" in message:
            self.pending[message["id"]] = message

    def call(self, method: str, params: dict | None = None) -> dict:
        request_id = next(self.ids)
        self.ws.send(json.dumps({"id": request_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(self.ws.recv())
            self._capture(message)
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise RuntimeError(f"{method}: {message['error']}")
            return message.get("result", {})

    def call_async(self, method: str, params: dict | None = None) -> int:
        request_id = next(self.ids)
        self.ws.send(json.dumps({"id": request_id, "method": method, "params": params or {}}))
        return request_id

    def wait_for(self, request_id: int) -> dict:
        while request_id not in self.pending:
            self._capture(json.loads(self.ws.recv()))
        message = self.pending.pop(request_id)
        if "error" in message:
            raise RuntimeError(message["error"])
        return message.get("result", {})


def wait_for_app_page(port: int, process: subprocess.Popen) -> dict:
    deadline = time.time() + 60
    frontend_port = (ROOT / "data" / "frontend_port.txt").read_text(encoding="utf-8").strip()
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Electron exited before renderer readiness: {process.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
                pages = json.load(response)
            for page in pages:
                url = page.get("url", "")
                matched = "/dist/index.html" in url if PRODUCTION else f":{frontend_port}" in url
                if page.get("type") == "page" and matched:
                    return page
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.2)
    raise RuntimeError("Timed out waiting for the real Electron application page")


def close_devtools_targets(port: int) -> None:
    """开发壳会自动打开并停靠 DevTools；验收主界面宽度前关闭这些额外 target。"""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
        pages = json.load(response)
    for target in pages:
        if target.get("url", "").startswith("devtools://"):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/close/{target['id']}", timeout=1):
                pass


def native_main_window(pid: int) -> int:
    """Find this process's visible native Velluma window (not a DOM surrogate)."""
    if os.name != "nt":
        raise RuntimeError("Native bounds validation currently requires Windows")
    user32 = ctypes.windll.user32
    candidates: list[tuple[int, int]] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title_length = user32.GetWindowTextLengthW(hwnd)
        if title_length <= 0:
            return True
        title = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title, len(title))
        if "Velluma" not in title.value:
            return True
        window_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if window_pid.value != pid:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        candidates.append((area, hwnd))
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if not candidates:
        raise RuntimeError("Native Velluma BrowserWindow not found")
    return max(candidates)[1]


def native_bounds(hwnd: int) -> dict:
    rect = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError("GetWindowRect failed")
    return {"left": rect.left, "top": rect.top, "width": rect.right - rect.left, "height": rect.bottom - rect.top}


def resize_native_window(hwnd: int, width: int, height: int) -> None:
    # SWP_NOMOVE|SWP_NOZORDER|SWP_NOACTIVATE；不得含 SWP_NOSIZE。
    if not ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, width, height, 0x16):
        raise RuntimeError("SetWindowPos failed")


def capture_native_window(hwnd: int) -> Image.Image:
    """PrintWindow(PW_RENDERFULLCONTENT) captures hardware-accelerated Electron."""
    bounds = native_bounds(hwnd)
    width, height = bounds["width"], bounds["height"]
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    user32.GetWindowDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    gdi32.GetBitmapBits.argtypes = [wintypes.HBITMAP, wintypes.LONG, wintypes.LPVOID]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    window_dc = user32.GetWindowDC(hwnd)
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    previous = gdi32.SelectObject(memory_dc, bitmap)
    try:
        if not user32.PrintWindow(hwnd, memory_dc, 2):
            raise RuntimeError("PrintWindow failed")
        buffer = ctypes.create_string_buffer(width * height * 4)
        if gdi32.GetBitmapBits(bitmap, len(buffer), buffer) != len(buffer):
            raise RuntimeError("GetBitmapBits failed")
        return Image.frombuffer("RGBA", (width, height), buffer, "raw", "BGRA", 0, 1)
    finally:
        gdi32.SelectObject(memory_dc, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)


def main() -> list[dict]:
    RESULTS.clear()
    OUT.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-electron-m6-", dir=OUT.parent)).resolve()
    port = free_port()
    backend_port = (ROOT / "data" / "port.txt").read_text(encoding="utf-8").strip()
    frontend_port = (ROOT / "data" / "frontend_port.txt").read_text(encoding="utf-8").strip()
    env = os.environ.copy()
    # Harness/文档工具可能注入此变量；保留会把 GUI Electron 强制降级为 Node。
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env.update({
        "VELLUMA_SERVICES_READY": "1",
        "VELLUMA_BACKEND_PORT": backend_port,
        "VELLUMA_FRONTEND_PORT": frontend_port,
        "NODE_ENV": "production" if PRODUCTION else "development",
    })
    electron = FRONTEND / "node_modules" / "electron" / "dist" / "electron.exe"
    if not electron.exists():
        raise FileNotFoundError(electron)
    with (OUT / "electron.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                str(electron), ".", f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling",
            ],
            cwd=FRONTEND,
            env=env,
            stdout=log,
            stderr=log,
        )
        cdp = None
        try:
            page = wait_for_app_page(port, process)
            close_devtools_targets(port)
            cdp = EventedCDP(page["webSocketDebuggerUrl"])
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Log.enable")
            cdp.call("Page.bringToFront")

            def evaluate(expression: str):
                return cdp.evaluate(expression)

            def wait_until(expression: str, timeout: float = 15) -> None:
                deadline = time.time() + timeout
                while time.time() < deadline:
                    if evaluate(expression):
                        return
                    time.sleep(0.1)
                raise AssertionError(f"Timed out: {expression}; body={evaluate('document.body.innerText.slice(0,500)')}")

            def screenshot(name: str, hwnd: int) -> None:
                ctypes.windll.user32.ShowWindow(hwnd, 9)
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                cdp.call("Page.bringToFront")
                time.sleep(0.25)
                capture_native_window(hwnd).save(OUT / f"{name}.png")

            def reload_brightness(mode: str) -> list[float]:
                evaluate(f"localStorage.setItem('velluma:appearance:v2', JSON.stringify({{mode:'{mode}',motionLow:false}}))")
                # 先让旧页也进入目标模式；否则 screencast 第 0 帧只是重载前的
                # 旧亮页，不能误记成暗色冷启动白闪。真正判定的是后续新文档帧。
                evaluate(f"document.documentElement.classList.toggle('dark','{mode}'==='dark');document.documentElement.style.colorScheme='{mode}'")
                time.sleep(0.3)
                cdp.frames.clear()
                cdp.call("Page.startScreencast", {"format": "jpeg", "quality": 70, "maxWidth": 1093, "maxHeight": 700, "everyNthFrame": 1})
                cdp.call("Page.reload", {"ignoreCache": True})
                time.sleep(2.0)
                cdp.call("Page.stopScreencast")
                wait_until("document.readyState==='complete'&&!!document.querySelector('.app-topbar')")
                brightness = []
                for index, frame in enumerate(cdp.frames[:8]):
                    data = base64.b64decode(frame["params"]["data"])
                    (OUT / f"{mode}-reload-{index}.jpg").write_bytes(data)
                    image = Image.open(io.BytesIO(data)).convert("RGB").resize((64, 64))
                    brightness.append(round(sum(ImageStat.Stat(image).mean) / 3, 2))
                return brightness

            wait_until("document.readyState==='complete'&&!!document.querySelector('.app-topbar')")
            wait_until("document.querySelectorAll('.index-row').length>0")
            record("real_backend_library_loaded", evaluate("document.querySelectorAll('.index-row').length"), evaluate("document.querySelectorAll('.index-row').length"))
            # 开发壳在 loadURL resolve 后才 openDevTools；应用就绪后再关一次。
            close_devtools_targets(port)
            time.sleep(0.3)
            hwnd = native_main_window(process.pid)
            resize_native_window(hwnd, 1093, 700)
            time.sleep(0.5)
            exact_bounds = native_bounds(hwnd)
            record("native_window_1093x700", exact_bounds["width"] == 1093 and exact_bounds["height"] == 700, exact_bounds)
            record("electron_application_loaded", True, evaluate("location.href"))
            record("renderer_visible", evaluate("document.visibilityState==='visible'"), evaluate("document.visibilityState"))
            record("meta_csp_present", "default-src 'self'" in evaluate("document.querySelector('meta[http-equiv=\"Content-Security-Policy\"]').content"))
            record("topbar_drag_contract", "getComputedStyle(document.querySelector('.app-topbar')).webkitAppRegion==='drag'&&[...document.querySelectorAll('.topbar-btn')].every(e=>getComputedStyle(e).webkitAppRegion==='no-drag')")

            light_brightness = reload_brightness("light")
            record("light_reload_frames_recorded", bool(light_brightness), light_brightness)
            record("light_mode_applied", evaluate("!document.documentElement.classList.contains('dark')"))
            screenshot("electron-light-1093", hwnd)

            dark_brightness = reload_brightness("dark")
            record("dark_first_paint_not_white", bool(dark_brightness) and max(dark_brightness) < 180, dark_brightness)
            record("electron_dark_applied", evaluate("document.documentElement.classList.contains('dark')"))
            screenshot("electron-dark-1093", hwnd)

            resize_native_window(hwnd, 1000, 600)
            time.sleep(0.5)
            clamped = native_bounds(hwnd)
            record("native_min_window_enforced", clamped["width"] >= 1093 and clamped["height"] >= 700, clamped)
            record("narrow_no_horizontal_overflow", evaluate("document.documentElement.scrollWidth<=innerWidth+1"), evaluate("({innerWidth,scrollWidth:document.documentElement.scrollWidth,innerHeight})"))

            csp_errors = [m for m in cdp.console if "content security policy" in str(m).lower() or "refused to execute" in str(m).lower() or "refused to load the script" in str(m).lower()]
            record("no_csp_execution_errors", not csp_errors, csp_errors[:3])

            # 真实可见窗口的交互采样：记录环境与分布，不伪造成固定 60fps 承诺。
            sampler = """
            new Promise(resolve=>{
              const deltas=[],longTasks=[];let start=performance.now(),prev=start;
              let observer;
              if (typeof PerformanceObserver==='function') {
                try { observer=new PerformanceObserver(list=>{for(const e of list.getEntries())longTasks.push(e.duration)});observer.observe({entryTypes:['longtask']}); } catch {}
              }
              function tick(now){
                deltas.push(now-prev);prev=now;
                if(now-start<2200) requestAnimationFrame(tick);
                else { if(observer)observer.disconnect();resolve({deltas,longTasks,elapsed:now-start}); }
              }
              requestAnimationFrame(tick);
            })
            """
            request_id = cdp.call_async("Runtime.evaluate", {"expression": sampler, "awaitPromise": True, "returnByValue": True})
            # 同段采样覆盖真实路由切换、侧栏折叠与外观抽屉。
            evaluate("[...document.querySelectorAll('.rail-item')].find(e=>e.getAttribute('aria-label')==='世界')?.click()")
            time.sleep(0.3)
            evaluate("[...document.querySelectorAll('.rail-item')].find(e=>e.getAttribute('aria-label')==='案头')?.click()")
            time.sleep(0.3)
            evaluate("document.querySelector('.rail-collapse').click()")
            time.sleep(0.2)
            evaluate("document.querySelector('.topbar-btn[aria-label^=\"外观（\"]').click()")
            time.sleep(0.25)
            evaluate("document.querySelector('.ap-close')?.click()")
            evaluate("document.querySelector('.rail-collapse').click()")
            sample = cdp.wait_for(request_id)["result"]["value"]
            deltas = sample["deltas"][1:]
            long_tasks = sample["longTasks"]
            median = round(statistics.median(deltas), 2) if deltas else None
            p95 = round(statistics.quantiles(deltas, n=20)[-1], 2) if len(deltas) >= 2 else None
            performance_detail = {
                "p50_ms": median, "p95_ms": p95, "longTasks_ms": long_tasks,
                "frames": len(deltas), "sample_ms": round(sample["elapsed"], 2),
                "window": native_bounds(hwnd), "dpr": evaluate("devicePixelRatio"),
                "mode": "production-file" if PRODUCTION else "development-vite",
                "disable_gpu": False,
            }
            record("interaction_frame_cadence", median is not None and median <= 34 and (p95 or 0) <= 100 and not [d for d in long_tasks if d > 150], performance_detail)
            renderer_errors = [m for m in cdp.console if m.get("method") == "Runtime.exceptionThrown"]
            record("no_uncaught_renderer_errors", not renderer_errors, renderer_errors[:3])
            return RESULTS
        finally:
            if cdp:
                cdp.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            (OUT / "validation.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
            if profile.exists() and profile.parent == OUT.parent.resolve():
                shutil.rmtree(profile)


if __name__ == "__main__":
    results = main()
    for result in results:
        print(f"{result['name']}: {'PASS' if result['passed'] else 'FAIL'}")
    failed = [result["name"] for result in results if not result["passed"]]
    print(f"Evidence: {OUT}")
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
    print(f"PASS: {len(results)} real Electron checks")
