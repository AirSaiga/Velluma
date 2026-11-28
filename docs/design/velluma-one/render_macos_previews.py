# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""Render Velluma macOS prototype previews with headless Edge and CDP.

Run from the repository root with the project venv:
    .venv\\Scripts\\python.exe docs\\design\\velluma-one\\render_macos_previews.py

No npm packages, local server, or network access are required.
"""
from __future__ import annotations

import base64
import itertools
import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import websocket


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROTOTYPE = HERE / "prototype-macos.html"
OUT = HERE / "previews-macos"
EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)
SCENARIOS = (
    ("writing-light", "writing", "light", 1440, 900, ""),
    ("writing-dark", "writing", "dark", 1440, 900, ""),
    ("writing-1280-light", "writing", "light", 1280, 800, ""),
    ("library-light", "library", "light", 1440, 900, ""),
    ("world-light", "world", "light", 1440, 900, ""),
    ("style-dark", "style", "dark", 1440, 900, ""),
    ("review-dark", "review", "dark", 1440, 900, ""),
    ("export-light", "export", "light", 1440, 900, ""),
    ("writing-narrow-dark", "writing", "dark", 1093, 700, "reduce"),
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def find_edge() -> Path:
    for path in EDGE_CANDIDATES:
        if path.exists():
            return path
    raise RuntimeError("Microsoft Edge was not found in the standard locations")


class CDP:
    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url, timeout=15, suppress_origin=True)
        self.ids = itertools.count(1)

    def call(self, method: str, params: dict | None = None) -> dict:
        request_id = next(self.ids)
        self.ws.send(json.dumps({"id": request_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise RuntimeError(f"{method}: {message['error']}")
            return message.get("result", {})

    def evaluate(self, expression: str):
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        remote = result.get("result", {})
        if remote.get("subtype") == "error":
            raise RuntimeError(remote.get("description", "JavaScript evaluation failed"))
        return remote.get("value")

    def close(self) -> None:
        self.ws.close()


def wait_for_page(port: int) -> str:
    for _ in range(80):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
                pages = json.load(response)
            for page in pages:
                if page.get("type") == "page":
                    return page["webSocketDebuggerUrl"]
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.1)
    raise RuntimeError("Timed out waiting for the Edge DevTools page")


def render() -> list[dict]:
    if not PROTOTYPE.exists():
        raise FileNotFoundError(PROTOTYPE)
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / "data").mkdir(exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="velluma-macos-preview-", dir=ROOT / "data")).resolve()
    assert profile.parent == (ROOT / "data").resolve()
    port = free_port()
    log_path = OUT / "edge.log"
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                str(find_edge()),
                "--headless=new",
                "--disable-gpu",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                "--remote-allow-origins=*",
                f"--remote-debugging-port={port}",
                f"--user-data-dir={profile}",
                "about:blank",
            ],
            stdout=log,
            stderr=log,
        )
        cdp = None
        try:
            cdp = CDP(wait_for_page(port))
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            results = []
            for name, view, mode, width, height, motion in SCENARIOS:
                cdp.call(
                    "Emulation.setDeviceMetricsOverride",
                    {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
                )
                if motion == "reduce":
                    cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
                else:
                    cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]})
                query = {"view": view, "mode": mode}
                if motion:
                    query["motion"] = motion
                url = f"{PROTOTYPE.as_uri()}?{urlencode(query)}"
                cdp.call("Page.navigate", {"url": url})
                for _ in range(40):
                    time.sleep(0.1)
                    if cdp.evaluate("document.readyState") == "complete":
                        break
                time.sleep(0.4)
                metrics = cdp.evaluate(
                    "({title:document.title,text:document.body.innerText.slice(0,500),"
                    "width:innerWidth,scrollWidth:document.documentElement.scrollWidth,"
                    "height:innerHeight,scrollHeight:document.documentElement.scrollHeight,"
                    "mode:document.documentElement.dataset.theme||document.documentElement.dataset.mode||null})"
                )
                screenshot = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
                (OUT / f"{name}.png").write_bytes(base64.b64decode(screenshot["data"]))
                passed = (
                    metrics
                    and "Velluma" in metrics["text"]
                    and metrics["scrollWidth"] <= width + 1
                    and metrics["mode"] == mode
                )
                results.append({"name": name, "view": view, "requested_mode": mode, "width": width, "height": height, "motion": motion or "default", "passed": bool(passed), "metrics": metrics})
            (OUT / "validation.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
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
    results = render()
    for result in results:
        print(f"{result['name']}: {'PASS' if result['passed'] else 'FAIL'}")
    failed = [result["name"] for result in results if not result["passed"]]
    if failed:
        raise SystemExit(f"Preview validation failed: {', '.join(failed)}")
    print(f"Rendered {len(results)} previews to {OUT}")
