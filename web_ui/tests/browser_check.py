"""End-to-end browser verification using headless Chrome + CDP (websockets).

Usage:
    /home/agent1/miniconda3/envs/oasis/bin/python web_ui/tests/browser_check.py
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
sys.path.insert(0, str(WEB_UI_DIR))

from server.app import create_server  # noqa: E402

SCREENSHOT_DIR = Path(__file__).resolve().parent / "screenshots"
REAL_DB = OASIS_ROOT / "data" / "group_polarization_196_mimo_gemma.db"


class CdpClient:
    def __init__(self, ws_url: str):
        self.ws = connect(ws_url, max_size=None)
        self._id = 0
        self._lock = threading.Lock()
        self._results = {}
        self.exceptions = []
        self.console_errors = []
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        try:
            for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if "id" in msg:
                    with self._lock:
                        self._results[msg["id"]] = msg
                elif msg.get("method") == "Runtime.exceptionThrown":
                    detail = msg.get("params", {}).get("exceptionDetails", {})
                    text = detail.get("exception", {}).get("description") or detail.get("text")
                    self.exceptions.append(str(text))
                elif msg.get("method") == "Runtime.consoleAPICalled":
                    params = msg.get("params", {})
                    if params.get("type") == "error":
                        args = [a.get("value", a.get("description", "")) for a in params.get("args", [])]
                        self.console_errors.append(" ".join(str(a) for a in args))
        except Exception:
            return

    def call(self, method: str, params: dict | None = None, timeout: int = 40):
        with self._lock:
            self._id += 1
            mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if mid in self._results:
                    return self._results.pop(mid)
            time.sleep(0.02)
        raise TimeoutError(f"CDP call timed out: {method}")

    def eval_js(self, expr: str):
        res = self.call("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": True,
        })
        result = res.get("result", {})
        if "exceptionDetails" in result or "exceptionDetails" in res:
            raise RuntimeError(f"JS exception evaluating {expr}: {res}")
        return result.get("result", {}).get("value")

    def wait_for(self, expr: str, timeout: float = 20, desc: str = ""):
        deadline = time.time() + timeout
        last_val = None
        while time.time() < deadline:
            try:
                last_val = self.eval_js(expr)
                if last_val:
                    return last_val
            except Exception as e:
                last_val = str(e)
            time.sleep(0.3)
        raise AssertionError(f"Timed out waiting for: {desc or expr} (last={last_val})")

    def screenshot(self, name: str):
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        res = self.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        path = SCREENSHOT_DIR / name
        path.write_bytes(base64.b64decode(res["result"]["data"]))
        print(f"  [screenshot] {path.name}")


def main():
    with tempfile.TemporaryDirectory(prefix="oasis_ui_test_", ignore_cleanup_errors=True) as tmp:
        httpd = create_server(
            host="127.0.0.1", port=0,
            db_roots=[OASIS_ROOT / "data", Path(tmp) / "runs"],
            runs_dir=Path(tmp) / "runs", quiet=True,
        )
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base_url = f"http://127.0.0.1:{httpd.server_address[1]}"
        print(f"HTTP server: {base_url}")

        profile = Path(tmp) / "chrome_profile"
        chrome = subprocess.Popen([
            "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "--remote-debugging-port=0",
            f"--user-data-dir={profile}", "--window-size=1440,960",
            "--lang=zh-CN", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        ws_url = None
        try:
            port_file = profile / "DevToolsActivePort"
            deadline = time.time() + 20
            while time.time() < deadline:
                if port_file.is_file():
                    lines = port_file.read_text().splitlines()
                    if lines and lines[0].strip().isdigit():
                        port = int(lines[0].strip())
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                                targets = json.loads(r.read().decode())
                            pages = [x for x in targets if x.get("type") == "page"]
                            if pages:
                                ws_url = pages[0]["webSocketDebuggerUrl"]
                                break
                        except Exception:
                            pass
                time.sleep(0.3)
            assert ws_url, "Chrome DevTools endpoint not ready"
            print(f"Chrome DevTools: {ws_url}")

            cdp = CdpClient(ws_url)
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 960, "deviceScaleFactor": 1, "mobile": False,
            })
            # Preselect the rich real simulation DB for deterministic rendering
            cdp.call("Page.addScriptToEvaluateOnNewDocument", {
                "source": f"try {{ localStorage.setItem('oasis_web_db', {json.dumps(str(REAL_DB))}); }} catch(e) {{}}",
            })

            # 1. Dashboard
            print("[1/6] Checking dashboard...")
            cdp.call("Page.navigate", {"url": f"{base_url}/#dashboard"})
            cdp.wait_for("document.querySelectorAll('.kpi-card').length === 6", desc="6 KPI cards")
            cdp.wait_for("document.querySelectorAll('#top-posts .rank-row').length > 0", desc="top posts")
            cdp.wait_for("!!document.querySelector('#chart-ts svg polyline')", desc="timeseries svg line")
            kpi_text = cdp.eval_js("document.querySelector('.kpi-card .kpi-value').textContent")
            assert kpi_text.strip() in ("196", "196".replace(",", "")), f"unexpected users KPI: {kpi_text}"
            time.sleep(0.5)
            cdp.screenshot("01_dashboard.png")

            # 2. Feed + filter + drawer
            print("[2/6] Checking feed, search filter and post drawer...")
            cdp.eval_js("document.querySelector('[data-route=\"feed\"]').click()")
            cdp.wait_for("location.hash === '#feed' && document.querySelectorAll('#feed-results .post-card').length === 20", desc="feed 20 cards")
            cdp.eval_js("""
                const inp = document.getElementById('feed-q');
                inp.value = 'Helen';
                inp.dispatchEvent(new Event('input'));
            """)
            time.sleep(0.8)
            cdp.wait_for("document.querySelector('#feed-results').textContent.includes('共 ') && !document.querySelector('#feed-results').textContent.includes('共 140 条')", desc="search filtered")
            cdp.eval_js("document.getElementById('feed-reset').click()")
            cdp.wait_for("document.querySelectorAll('#feed-results .post-card').length === 20", desc="feed reset")
            cdp.eval_js("document.querySelector('#feed-cards .post-card').click()")
            cdp.wait_for("!document.getElementById('drawer').classList.contains('hidden') && document.getElementById('drawer').textContent.includes('评论 (')", desc="drawer opened")
            cdp.wait_for("(() => { const el = document.querySelector('#drawer .root-quote') || document.querySelector('#drawer .post-body'); return el && el.textContent.trim().length > 20; })()", desc="drawer body/root quote content non-empty")
            cdp.screenshot("02_feed_drawer.png")
            cdp.eval_js("document.querySelector('[data-close-drawer]').click()")
            # Also verify a high-comment post via direct card open
            cdp.eval_js("""
                const cards = [...document.querySelectorAll('#feed-cards .post-card')];
                const rich = cards.find(c => c.textContent.includes('评论 0') === false) || cards[0];
                rich.click();
            """)
            cdp.wait_for("!document.getElementById('drawer').classList.contains('hidden') && document.getElementById('drawer').textContent.includes('点赞用户 (')", desc="drawer sections rendered")
            cdp.eval_js("document.querySelector('[data-close-drawer]').click()")

            # 3. Graph
            print("[3/6] Checking network graph (follow + interaction)...")
            cdp.eval_js("location.hash = '#graph'")
            cdp.wait_for("!!document.getElementById('net-stats') && document.getElementById('net-stats').textContent.includes('显示节点') && !document.getElementById('net-stats').textContent.includes('显示节点 0')", desc="graph loaded")
            time.sleep(2.5)  # let force layout settle
            cdp.screenshot("03_graph.png")
            cdp.eval_js("""
                document.getElementById('net-type').value = 'interaction';
                document.getElementById('net-load').click();
            """)
            cdp.wait_for("document.getElementById('net-stats').textContent.includes('显示边')", desc="interaction graph loaded")
            time.sleep(1.2)
            cdp.screenshot("03b_graph_interaction.png")

            # 4. Propagation
            print("[4/6] Checking propagation cascade & hashtags...")
            cdp.eval_js("location.hash = '#propagation'")
            cdp.wait_for("document.querySelectorAll('.tree-node').length > 2", desc="cascade tree nodes")
            cdp.wait_for("document.querySelectorAll('#prop-tag-cloud .tag-item').length > 0", desc="hashtag chips")
            cdp.wait_for("!!document.querySelector('#cascade-chart svg polyline')", desc="cascade chart")
            time.sleep(0.4)
            cdp.screenshot("04_propagation.png")

            # 5. Agents (via jump-user from another context + tabs)
            print("[5/6] Checking agent profile, trace timeline and tabs...")
            cdp.eval_js("location.hash = '#agents'")
            cdp.wait_for("document.querySelectorAll('#agent-list .agent-item').length > 0 && document.querySelectorAll('#agent-detail .trace-item').length > 0", desc="agent trace items")
            cdp.wait_for("!document.getElementById('agent-detail').textContent.includes(\"b'\") && !document.getElementById('agent-list').textContent.includes(\"b'\")", desc="no raw BLOB bytes in user counts")
            cdp.eval_js("const d = document.querySelector('#trace-list details'); if (d) { d.open = true; }")
            cdp.eval_js("document.querySelector('[data-ag-tab=\"comments\"]').click()")
            cdp.wait_for("document.querySelector('[data-ag-tab=\"comments\"]').classList.contains('active')", desc="comments tab active")
            cdp.eval_js("document.querySelector('[data-ag-tab=\"trace\"]').click()")
            cdp.wait_for("document.querySelector('[data-ag-tab=\"trace\"]').classList.contains('active') && document.querySelectorAll('#agent-detail .trace-item').length > 0", desc="back to trace")
            time.sleep(0.3)
            cdp.screenshot("05_agents.png")

            # 5.5 Red-Blue crisis game panel
            print("[crisis] Checking red-blue crisis game panel...")
            cdp.eval_js("location.hash = '#crisis'")
            cdp.wait_for("document.querySelectorAll('#cr-group-table-body tr').length >= 1 && !!document.querySelector('#cr-prop-chart svg')", timeout=25, desc="crisis panel rendered")
            cdp.screenshot("10_crisis_panel.png")

            # 6. Runner: start demo from UI -> auto switch to dashboard -> live updates -> stop
            print("[6/6] Checking runner: live demo launch from UI, live dashboard, stop...")
            cdp.eval_js("location.hash = '#runner'")
            cdp.wait_for("document.querySelectorAll('#sc-select option').length > 5", desc="scripts dropdown loaded")
            time.sleep(0.3)
            cdp.screenshot("06_runner.png")

            cdp.eval_js("""
                document.getElementById('dm-agents').value = '26';
                document.getElementById('dm-steps').value = '20';
                document.getElementById('dm-interval').value = '0.5';
                document.getElementById('btn-start-demo').click();
            """)
            cdp.wait_for("location.hash === '#dashboard' && document.getElementById('auto-refresh-toggle').checked === true", desc="redirected to dashboard with auto-refresh")
            cdp.wait_for("(() => { const el = document.querySelector('.kpi-card .kpi-value'); return el && el.textContent.trim() === '26'; })()", timeout=25, desc="live users KPI becomes 26")
            time.sleep(1.5)
            cdp.screenshot("07_live_dashboard.png")

            cdp.eval_js("location.hash = '#runner'")
            cdp.wait_for("document.querySelectorAll('#runs-list .run-card').length > 0 && document.getElementById('runs-list').textContent.includes('[demo]')", desc="run card with demo logs")
            cdp.screenshot("08_runner_running.png")

            # Stop if still running; otherwise verify it finished cleanly
            if cdp.eval_js("!!document.querySelector('[data-stop-run]')"):
                cdp.eval_js("document.querySelector('[data-stop-run]').click()")
            cdp.wait_for("!document.getElementById('runs-list').textContent.includes('运行中')", timeout=15, desc="task no longer running")
            cdp.screenshot("09_runner_finished.png")

            # Report browser errors
            print("Browser JS exceptions:", cdp.exceptions)
            print("Browser console.error calls:", cdp.console_errors)
            assert not cdp.exceptions, f"Uncaught JS exceptions: {cdp.exceptions}"

            # Allow minor browser-internal console messages, but print for review
            print("\nALL BROWSER CHECKS PASSED")

            httpd.runner.shutdown()
            httpd.shutdown()
            httpd.server_close()
        finally:
            chrome.terminate()
            try:
                chrome.wait(timeout=8)
            except subprocess.TimeoutExpired:
                chrome.kill()
            if chrome.stderr:
                chrome.stderr.close()


if __name__ == "__main__":
    main()
