"""Capture the order book viewer, the operator dashboard and the log console.

    poetry run python tools/operator_gui_screenshots.py [--out docs/assets] [--warmup 420]

Starts the bundled s300-sim example with its ai-sim profile in a scratch data
directory, as ``terminal_gui_screenshots.py`` does, and serves the production
builds of the three GUIs over it. The order book and the dashboard are captured
while the market trades. The log console then gets something to show: a lock on
``stats.db`` makes pm-stats drop records, a web request to pm-balf-gwy is
acknowledged and happens again, and pm-market-sim and pm-engine are restarted. Every picture is of
what these processes really logged. Needs Chrome and the GUIs' node_modules.
"""

from __future__ import annotations

import argparse
import base64
import http.client
import io
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# First: it isolates EDUMATCHER_DATA_DIR before anything imports edumatcher.
from tools.terminal_gui_screenshots import (  # noqa: E402
    DPI,
    EXAMPLE,
    PROFILE,
    Exchange,
)
from tests.e2e_exchange import PORTS, port_taken  # noqa: E402
from tests.test_monitor_e2e import CHROME, Page, until  # noqa: E402

BOOK, LOG, DASH = 8094, 8091, 8095
SYMBOL = "MSFT"


def _serve(name: str, port: int, entry: str, extra: dict[str, str]) -> subprocess.Popen[bytes]:  # fmt: skip
    """Build one GUI and serve it from its own bridge."""
    gui = REPO / "web-apps" / f"{name}-gui"
    subprocess.run(["npm", "run", "build", "--workspace", f"@edumatcher/{name}-web"], cwd=gui, capture_output=True, timeout=180, check=True)  # fmt: skip
    env = {
        **os.environ,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "STATIC_DIR": str(gui / "apps" / "web" / "dist"),
        "LOG_SRV_ENABLED": "false",
        **extra,
    }
    proc = subprocess.Popen(
        [str(gui / "node_modules" / ".bin" / "tsx"), entry],
        cwd=gui / "apps" / "bridge",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    def up() -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                return bool(r.status == 200)
        except OSError:
            return False

    until(up, f"the {name} GUI", 60)
    return proc


class Shots:
    def __init__(self, page: Page, out: Path) -> None:
        self.page = page
        self.out = out
        page._call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}, {"name": "prefers-color-scheme", "value": "dark"}]}, page.session)  # fmt: skip

    def view(self, width: int, height: int, scale: int = 1) -> None:
        self.page._call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False}, self.page.session)  # fmt: skip

    def open(self, port: int, path: str, text: str) -> None:
        self.page.goto(f"http://127.0.0.1:{port}{path}")
        self.text(text)

    def go(self, path: str, text: str) -> None:
        """Navigate inside the application: a reload empties the live tail."""
        self.page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip
        self.text(text)

    def text(self, text: str, timeout: float = 60) -> None:
        self.page.wait(f"document.body?.innerText.toLowerCase().includes({json.dumps(text.lower())}) || null", text, timeout)  # fmt: skip

    def click(self, expression: str, what: str) -> None:
        self.page.wait(f"(() => {{ const el = {expression}; if (!el) return null; el.click(); return true; }})()", what, 60)  # fmt: skip

    def fill(self, expression: str, value: str) -> None:
        self.page.wait(
            f"""(() => {{ const el = {expression}; if (!el) return null;
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, {json.dumps(value)});
              el.dispatchEvent(new Event('input', {{ bubbles: true }})); return true; }})()""",
            expression,
        )

    def shot(self, name: str, selector: str | None = None) -> None:
        time.sleep(2)  # charts and images settle
        params: dict[str, Any] = {"format": "png"}
        if selector:
            box = self.page.js(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }})()")  # fmt: skip
            params["clip"] = dict(zip(("x", "y", "width", "height"), box), scale=1)
        raw = self.page._call("Page.captureScreenshot", params, self.page.session)
        path = self.out / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(base64.b64decode(raw["data"]))) as image:
            image.convert("RGB").save(path, dpi=(DPI, DPI), optimize=True)
        print(f"  {name}.png", flush=True)


def _pid(exchange: Exchange, name: str) -> int:
    return int((exchange.data_dir / "emo" / f"{name}.pid").read_text().split()[0])


def _restart(exchange: Exchange, name: str) -> None:
    pid = _pid(exchange, name)
    os.kill(pid, signal.SIGTERM)
    until(lambda: not Path(f"/proc/{pid}/cmdline").exists() or not Path(f"/proc/{pid}/cmdline").read_bytes(), f"{name} to stop", 60)  # fmt: skip
    exchange.cli("pm-opctl-cli", "list", "--restart")


def _lock_stats(exchange: Exchange, seconds: float) -> None:
    """Hold stats.db's write lock, as a backup job copying it would."""
    db = sqlite3.connect(exchange.data_dir / "stats.db", isolation_level=None)
    try:
        db.execute("PRAGMA busy_timeout = 60000")
        db.execute("BEGIN IMMEDIATE")
        time.sleep(seconds)
        db.execute("ROLLBACK")
    finally:
        db.close()


def _http_to_balf() -> None:
    """A web request to the binary order-entry port: logged as a bad magic byte."""
    try:
        urllib.request.urlopen("http://127.0.0.1:5560/", timeout=5)
    except OSError, http.client.HTTPException:
        pass


def _market(s: Shots) -> None:
    s.view(1280, 600)
    s.open(BOOK, f"/book/{SYMBOL}", "bids")
    s.page.wait("document.querySelectorAll('tbody tr, [role=row]').length > 10 || document.body.innerText.includes('upstream ACTIVE') || null", "the book", 60)  # fmt: skip
    time.sleep(5)
    s.shot("book-gui/book-viewer")
    s.view(1280, 600, 2)
    s.shot("book-gui/book-header", "section[aria-label='Statistics']")

    s.view(1440, 900)
    s.open(DASH, "/", "processes")
    time.sleep(15)  # the charts' first refresh
    s.shot("dash-gui/dashboard-overview")
    s.page.js(
        "document.querySelector('section[aria-label=\"Trading activity row\"]')?.scrollIntoView({block: 'start'})"
    )
    time.sleep(3)
    s.shot("dash-gui/dashboard-trading")
    s.page.js("document.querySelector('main').scrollTop = 0; document.querySelector('main > *').scrollTop = 0")  # fmt: skip
    s.click("[...document.querySelectorAll('section[aria-label=\"Processes row\"] tbody tr')].find((r) => r.innerText.includes('pm-engine'))", "pm-engine's row")  # fmt: skip
    time.sleep(8)
    s.shot("dash-gui/dashboard-process-drawer")


def _log(s: Shots, exchange: Exchange) -> None:
    card = "[...document.querySelectorAll('main .border-l-4')].find((c) => c.innerText.includes('pm-balf-gwy'))"  # fmt: skip
    print("locking stats.db", flush=True)
    _lock_stats(exchange, 40)
    _http_to_balf()
    s.view(1440, 900)
    s.open(LOG, "/alerts", "acknowledge all")
    s.fill("document.querySelector('input[placeholder^=\"your name\"]')", "instructor")
    s.page.wait(f"{card} ? true : null", "pm-balf-gwy's warning", 60)
    note = "A web health check pointed at the BALF port. Corrected."
    s.fill(f"{card}?.querySelector('input')", note)
    s.click(f"[...({card}?.querySelectorAll('button') ?? [])].find((b) => b.textContent.includes('Acknowledge'))", "Acknowledge")  # fmt: skip
    time.sleep(5)
    _restart(exchange, "market-sim")
    _restart(exchange, "engine")
    time.sleep(20)
    phases = ["CLOSED", "PRE_OPEN", "OPENING_AUCTION", "CONTINUOUS"]
    for state in phases[phases.index(exchange.api("/session", "OPS01")["state"]) + 1 :]:
        exchange.transition(state)
    time.sleep(10)
    _lock_stats(exchange, 40)
    _http_to_balf()
    time.sleep(35)  # the issues are fetched every 10 s, silence counts from 30 s

    s.go("/alerts", "acknowledge all")
    s.click("[...document.querySelectorAll('main button')].find((b) => b.textContent === 'all')", "the all tab")  # fmt: skip
    s.text("recurred since ack")
    s.shot("log-gui/log-alerts")
    s.view(1440, 770)
    s.go("/", "recent errors")
    time.sleep(5)
    s.shot("log-gui/log-dashboard")
    s.view(1440, 900)
    s.go("/logs?minLevel=INFO", "in buffer")
    s.click("[...document.querySelectorAll('main .cursor-pointer, main [class*=absolute]')].find((r) => r.innerText.includes('ERR'))", "an error row")  # fmt: skip
    s.text("Filter to this process")
    s.shot("log-gui/log-explorer")
    for name, height, text in (
        ("connections", 700, "hide probes"),
        ("diagnostics", 640, "last run"),
        ("health", 560, "log.db"),
    ):
        s.view(1440, height)
        s.go(f"/{name}", text)
        time.sleep(5)
        s.shot(f"log-gui/log-{name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "assets")
    parser.add_argument("--warmup", type=float, default=420, help="Seconds to let the market trade")  # fmt: skip
    args = parser.parse_args()
    if CHROME is None:
        raise SystemExit("no Chrome or Chromium found")
    taken = [port for port in (*PORTS, BOOK, LOG, DASH) if port_taken(port)]
    if taken:
        raise SystemExit(f"exchange or GUI ports in use: {taken}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exchange = Exchange(root / "data")
        servers: list[subprocess.Popen[bytes]] = []
        page: Page | None = None
        try:
            print(f"starting {EXAMPLE} with the {PROFILE} profile", flush=True)
            exchange.start()
            data = {"EDUMATCHER_DATA_DIR": str(exchange.data_dir)}
            api = {"API_GATEWAY_URL": exchange.admin_api_url}
            key = exchange.api_keys["OPS01"]
            servers.append(_serve("book", BOOK, "src/main.ts", {**data, **api, "PM_BOOK_API_KEY": key}))  # fmt: skip
            servers.append(_serve("dash", DASH, "src/main.ts", {**data, **api, "PM_DASH_API_KEY": key}))  # fmt: skip
            servers.append(_serve("log", LOG, "src/server.ts", data))
            for state in ("PRE_OPEN", "OPENING_AUCTION"):
                exchange.transition(state)
            time.sleep(15)
            exchange.transition("CONTINUOUS")
            print(f"letting the market trade for {args.warmup:.0f} s", flush=True)
            time.sleep(args.warmup)
            page = Page(CHROME, root / "chrome")
            shots = Shots(page, args.out)
            _market(shots)
            _log(shots, exchange)
        finally:
            if page is not None:
                page.close()
            for proc in servers:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=10)
            exchange.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
