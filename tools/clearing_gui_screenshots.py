"""Capture participant and ADMIN screenshots for pm-clearing-gui.

    poetry run python tools/clearing_gui_screenshots.py

The script uses the clearing API fixture and the production web build, then
drives participant and ADMIN workflows in headless Chrome. It writes deterministic
screenshots to ``docs/assets/clearing-gui``.
"""

from __future__ import annotations

import argparse
import atexit
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import uvicorn
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
GUI = REPO / "web-apps" / "clearing-gui"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# Load the isolated test data path before importing application modules.
import tests.conftest as test_conftest  # noqa: E402  # pyright: ignore[reportMissingImports]
from tests.clearing_api_fixture import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    ADMIN_KEY,
    MM_KEY,
    TRADER_KEY,
    FakeEngine,
    build_venue,
    make_clearing_app,
)
from tests.test_monitor_e2e import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    CHROME,
    Page,
    until,
)  # noqa: E402  # pyright: ignore[reportMissingImports]
from tests.conftest import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    free_ports,
)  # noqa: E402  # pyright: ignore[reportMissingImports]

atexit.register(shutil.rmtree, Path(test_conftest._DATA_DIR), ignore_errors=True)

WIDTH = 1800
HEIGHT = 1100
DPI = 300


class ScreenshotEngine(FakeEngine):
    """Adds the static replies needed by the participant screens to the E2E fake."""

    def request_session(self, gateway_id: str) -> None:
        pass

    def request_reference(self, gateway_id: str) -> None:
        pass

    async def await_topic(self, topic: str, timeout: float) -> dict[str, Any]:
        if topic.startswith("system.session_status."):
            return {
                "state": "CLOSED",
                "state_since": "2026-11-03T17:00:00Z",
                "sessions_enabled": True,
                "last_trade_id": None,
            }
        if topic.startswith("system.reference."):
            return {
                "symbols": [
                    {"symbol": "AAPL", "tick_decimals": 2},
                    {"symbol": "EURUSD", "tick_decimals": 4},
                ],
                "risk": {"levels": []},
                "indexes": [],
                "schedule": {"sessions_enabled": True, "schedule": None},
                "config_version": "screenshot-fixture",
            }
        return await super().await_topic(topic, timeout)


class Screenshots:
    def __init__(self, page: Page, out: Path) -> None:
        self.page = page
        self.out = out
        page._call(
            "Emulation.setEmulatedMedia",
            {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
            page.session,
        )
        page._call(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": WIDTH,
                "height": HEIGHT,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
            page.session,
        )

    def wait_text(self, text: str, what: str) -> None:
        self.page.wait(
            f"Boolean(document.body?.innerText.includes({json.dumps(text)}))",
            what,
            timeout=30,
        )

    def click_text(self, text: str, what: str | None = None) -> None:
        self.page.wait(
            f"""(() => {{
              const el = [...document.querySelectorAll('button, a')]
                .find((x) => x.textContent.trim() === {json.dumps(text)});
              if (!el || el.disabled) return false;
              el.click();
              return true;
            }})()""",
            what or text,
        )

    def click_selector(self, selector: str, what: str) -> None:
        self.page.wait(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              if (!el || el.disabled) return false;
              el.click();
              return true;
            }})()""",
            what,
        )

    def fill(self, label: str, value: str) -> None:
        self.page.wait(
            f"""(() => {{
              const l = [...document.querySelectorAll('label')]
                .find((x) => x.textContent.trim() === {json.dumps(label)});
              const el = l && document.getElementById(l.htmlFor);
              if (!el) return false;
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')
                .set.call(el, {json.dumps(value)});
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              return true;
            }})()""",
            f"the {label} field",
        )

    def shot(self, name: str, max_height: int | None = None) -> None:
        self.page.wait("document.fonts.status === 'loaded'", "web fonts")
        time.sleep(0.5)
        metrics = self.page._call("Page.getLayoutMetrics", {}, self.page.session)
        size = metrics["cssContentSize"]
        raw = self.page._call(
            "Page.captureScreenshot",
            {
                "format": "png",
                "captureBeyondViewport": True,
                "clip": {
                    "x": 0,
                    "y": 0,
                    "width": size["width"],
                    "height": (
                        min(size["height"], max_height)
                        if max_height
                        else size["height"]
                    ),
                    "scale": 1,
                },
            },
            self.page.session,
        )["data"]
        with Image.open(io.BytesIO(base64.b64decode(raw))) as image:
            image.save(self.out / f"{name}.png", dpi=(DPI, DPI), optimize=True)
        print(f"  {name}.png", flush=True)


def _serve_gui(api_url: str, port: int) -> subprocess.Popen[bytes]:
    subprocess.run(
        ["npm", "run", "build", "--workspace", "@edumatcher/clearing-web"],
        cwd=GUI,
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )
    env = {
        **os.environ,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "API_PROXY_TARGET": api_url,
        "STATIC_DIR": str(GUI / "apps" / "web" / "dist"),
    }
    return subprocess.Popen(
        [str(GUI / "node_modules" / ".bin" / "tsx"), "apps/serve/serve.ts"],
        cwd=GUI,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _login(shots: Screenshots, gui: str, key: str, route: str) -> None:
    shots.page.goto(gui + "/login")
    shots.fill("API key", key)
    shots.click_text("Connect")
    shots.page.wait(
        f"location.pathname === {json.dumps(route)}",
        f"the {route} landing page",
    )


def _capture(shots: Screenshots, gui: str) -> None:
    page = shots.page
    page.goto(gui + "/login")
    shots.wait_text("Read-only positions, P&L and settlement", "the login page")
    shots.shot("login")

    _login(shots, gui, TRADER_KEY, "/me/positions")
    shots.wait_text("My Positions", "the participant positions")
    shots.click_selector('button[aria-label="Explain AAPL"]', "the AAPL Explain card")
    shots.wait_text("Long 110 at average 187.3333", "the AAPL position explanation")
    shots.shot("my-positions")

    shots.click_text("Show how this position was built")
    shots.wait_text("Fills of AAPL on 2026-11-03", "the AAPL position replay")
    shots.click_selector('tr[data-row-key="1"]', "the AAPL replay fill")
    shots.wait_text("Sold 40 of a 150 long at 188.00", "the selected fill explanation")
    shots.shot("position-replay")

    shots.click_text("My Trades")
    shots.wait_text("My retained trades", "the participant trade table")
    page.wait(
        """(() => {
          const table = [...document.querySelectorAll('table')]
            .find((t) => t.caption?.textContent === 'My retained trades');
          const row = [...(table?.querySelectorAll('tbody tr') ?? [])]
            .find((r) => r.innerText.includes('CLOSING_AUCTION'));
          const button = row?.querySelector('button[aria-label^="Follow trade"]');
          if (!button) return false;
          button.click();
          return true;
        })()""",
        "the closing-auction trade timeline",
    )
    shots.wait_text("pm-eod settled 2026-11-02", "the trade settlement stage")
    shots.shot("trade-timeline")

    shots.click_text("Daily & Close History")
    shots.wait_text("Close-to-close cumulative P&L", "the close history")
    shots.wait_text("Money in and out by day", "the daily cash summary")
    shots.shot("daily-close-history")

    shots.click_text("EOD Settlement")
    shots.wait_text("Derived balance", "the participant balance")
    shots.wait_text("Netting", "the participant cash netting")
    shots.shot("eod-settlement")

    shots.click_selector('button[aria-label="Log out"]', "Log out")
    _login(shots, gui, MM_KEY, "/me/positions")
    shots.click_text("Gateway Sessions")
    shots.wait_text("My gateway sessions", "the participant gateway sessions")
    shots.shot("gateway-sessions")

    shots.click_text("My Quote Obligations")
    shots.wait_text("5 ticks (0.0005)", "the market-maker obligation settings")
    shots.shot("quote-obligations")
    shots.click_selector('button[aria-label="Log out"]', "Log out")


def _capture_admin(shots: Screenshots, gui: str) -> None:
    _login(shots, gui, ADMIN_KEY, "/overview")
    shots.wait_text("Feed gap on 2026-11-03", "the feed gap alert")
    shots.wait_text("pm-clearing process:", "clearing health")
    shots.shot("admin-overview", max_height=980)

    shots.click_text("Participants")
    shots.wait_text("TRADER01", "the participant list")
    shots.page.wait(
        """(() => {
          const row = [...document.querySelectorAll('tr[data-row-key]')]
            .find((r) => r.dataset.rowKey === 'TRADER01');
          if (!row) return false;
          row.click();
          return true;
        })()""",
        "the TRADER01 participant drawer",
    )
    shots.wait_text("TRADER01 positions", "the participant drawer positions")
    shots.shot("admin-participant", max_height=740)

    shots.click_text("Reconciliation")
    shots.fill("From", "2026-11-02")
    shots.fill("To", "2026-11-03")
    shots.click_text("Run")
    shots.wait_text("No discrepancy in the queried retained data", "reconciliation")
    shots.shot("admin-reconciliation", max_height=320)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO / "docs" / "assets" / "clearing-gui",
        help="directory for PNG screenshots",
    )
    parser.add_argument(
        "--admin-only", action="store_true", help="capture only the ADMIN screens"
    )
    args = parser.parse_args()
    if CHROME is None:
        raise RuntimeError("Chrome is required to capture the GUI screenshots")
    if not (GUI / "node_modules" / ".bin" / "tsx").exists():
        raise RuntimeError("Install web-apps/clearing-gui dependencies with npm first")

    args.out.mkdir(parents=True, exist_ok=True)
    api_port, gui_port = free_ports(2)
    with tempfile.TemporaryDirectory(prefix="edumatcher-clearing-screenshots-") as tmp:
        venue = build_venue(Path(tmp))
        app = make_clearing_app(venue)
        app.state.engine = ScreenshotEngine()
        api_server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=api_port,
                lifespan="off",
                log_level="warning",
                access_log=False,
            )
        )
        api_thread = threading.Thread(target=api_server.run, daemon=True)
        api_thread.start()
        gui_proc: subprocess.Popen[bytes] | None = None
        page: Page | None = None
        try:

            def api_ready() -> bool:
                return api_server.started is True

            until(api_ready, "the clearing API to listen", 20)
            gui_url = f"http://127.0.0.1:{gui_port}"
            gui_proc = _serve_gui(f"http://127.0.0.1:{api_port}", gui_port)

            def gui_ready() -> bool:
                try:
                    with urllib.request.urlopen(gui_url + "/", timeout=2) as response:
                        status = response.getcode()
                        return isinstance(status, int) and status == 200
                except OSError:
                    return False

            until(gui_ready, "the clearing GUI to listen", 30)
            page = Page(CHROME, Path(tmp) / "chrome-profile")
            shots = Screenshots(page, args.out)
            if not args.admin_only:
                _capture(shots, gui_url)
            _capture_admin(shots, gui_url)
        finally:
            if page is not None:
                page.close()
            if gui_proc is not None:
                gui_proc.terminate()
                gui_proc.wait(timeout=10)
            api_server.should_exit = True
            api_thread.join(timeout=10)


if __name__ == "__main__":
    main()
