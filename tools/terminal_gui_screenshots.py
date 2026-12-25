"""Capture the pm-terminal-ui screens for the Participant Guide.

    poetry run python tools/terminal_gui_screenshots.py [--out docs/assets/terminal-gui] [--warmup 90]

Deploys the bundled s300-sim example in a scratch data directory, starts its
ai-sim profile, and captures each major terminal view from the live exchange
in headless Chrome. Exchange processes and the terminal bridge are stopped
when the capture finishes.
"""

from __future__ import annotations

import argparse
import atexit
import base64
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# The e2e helper imports application modules before its direct conftest import;
# load conftest first so it can isolate EDUMATCHER_DATA_DIR before those imports.
import tests.conftest as test_conftest  # noqa: E402  # pyright: ignore[reportMissingImports]

atexit.register(shutil.rmtree, Path(test_conftest._DATA_DIR))

from tests.e2e_exchange import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    BIN,
    PORTS,
    port_taken,
)
from tests.test_monitor_e2e import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    CHROME,
    Page,
    until,
)

GUI = REPO / "web-apps" / "terminal-gui"
BRIDGE = GUI / "apps" / "bridge"
WIDTH = 1440
DPI = 300
EXAMPLE = "s300-sim"
PROFILE = "ai-sim"
TERMINAL_PORT = 8090


class Exchange:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True)
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith("EDUMATCHER_")
        }
        self.env["EDUMATCHER_DATA_DIR"] = str(self.data_dir)
        self.api_keys: dict[str, str] = {}
        self.admin_api_url = "http://127.0.0.1:8080"
        self.started = False

    def cli(self, *args: str, timeout: float = 180) -> str:
        result = subprocess.run(
            [str(BIN / args[0]), *args[1:]],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"{' '.join(args)} failed:\n{result.stdout}{result.stderr}"
            )
        return result.stdout

    def start(self) -> None:
        self.cli("pm-config-deploy", "--example", EXAMPLE)
        config_path = self.data_dir / "ref_data" / "engine_config.json"
        config = json.loads(config_path.read_text())
        gateways = config["api_gateways"]
        desk = gateways["desk"]
        self.admin_api_url = f"http://127.0.0.1:{desk['port']}"
        ops = next(c for c in desk["credentials"] if c["gateway_id"] == "OPS01")
        self.api_keys["OPS01"] = ops["api_key"]
        self.cli("pm-opctl-cli", "init")
        self.cli("pm-opctl-cli", "start", PROFILE)
        self.started = True
        self.cli("pm-compdb-cli", "init")

        def api_ready() -> bool:
            try:
                self.api("/status", "OPS01")
            except urllib.error.HTTPError as exc:
                if exc.code >= 500:
                    return False
                raise RuntimeError(
                    f"pm-api-gwy rejected its local OPS01 key: {exc.code}"
                ) from exc
            except urllib.error.URLError:
                return False
            return True

        until(api_ready, "pm-api-gwy desk gateway", 60)

    def api(self, path: str, who: str, body: dict[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.admin_api_url + "/api/v1" + path,
            data=data,
            method="GET" if body is None else "POST",
        )
        request.add_header("Authorization", f"Bearer {self.api_keys[who]}")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}")

    def transition(self, state: str) -> None:
        reply = self.api(
            "/admin/session/transition",
            "OPS01",
            {"to_state": state},
        )
        if reply.get("status") != "APPLIED":
            raise RuntimeError(f"session transition to {state} failed: {reply}")

    def inject_news(self) -> None:
        def inject(*args: str) -> str:
            return (
                self.cli("pm-news", "--id", "OPS01", "inject", *args)
                .strip()
                .splitlines()[-1]
            )

        inject("--market", "--kind", "MACRO", "--sentiment", "0.4", "--impact", "0.01")
        rumour = inject(
            "--symbol",
            "AAPL",
            "--kind",
            "EARNINGS",
            "--sentiment",
            "0.7",
            "--impact",
            "0.03",
            "--rumour",
            "--credibility",
            "0.6",
        )
        self.cli("pm-news", "--id", "OPS01", "confirm", rumour)
        retracted = inject(
            "--symbol",
            "MSFT",
            "--kind",
            "LEGAL",
            "--sentiment",
            "-0.6",
            "--impact",
            "-0.04",
            "--rumour",
            "--credibility",
            "0.3",
        )
        self.cli("pm-news", "--id", "OPS01", "retract", retracted)

    def halt(self, symbol: str) -> None:
        self.api(
            f"/admin/symbols/{symbol}/halt",
            "OPS01",
            {"reason": "Participant guide screenshot"},
        )

    def stop(self) -> None:
        if self.started:
            subprocess.run(
                [str(BIN / "pm-opctl-cli"), "stop"],
                env=self.env,
                capture_output=True,
                timeout=180,
                check=False,
            )
            self.started = False


class Screenshots:
    def __init__(self, page: Page, out: Path) -> None:
        self.page = page
        self.out = out
        self.loaded = False
        page._call(
            "Emulation.setEmulatedMedia",
            {
                "features": [
                    {"name": "prefers-reduced-motion", "value": "reduce"},
                    {"name": "prefers-color-scheme", "value": "dark"},
                ]
            },
            page.session,
        )

    def viewport(self, height: int) -> None:
        self.page._call(
            "Emulation.setDeviceMetricsOverride",
            {"width": WIDTH, "height": height, "deviceScaleFactor": 1, "mobile": False},
            self.page.session,
        )

    def open(self, path: str, heading: str, height: int = 1000) -> None:
        self.viewport(height)
        if self.loaded:
            self.page.js(
                f"history.pushState({{}}, '', {json.dumps(path)}); "
                "dispatchEvent(new PopStateEvent('popstate')); window.scrollTo(0, 0)"
            )
        else:
            self.page.goto(f"http://127.0.0.1:{TERMINAL_PORT}{path}")
            self.loaded = True
        self.page.wait(
            f"document.body?.innerText.toLowerCase().includes({json.dumps(heading.lower())}) ? true : null",
            heading,
        )
        time.sleep(1)

    def wait(self, expression: str, what: str, timeout: float = 30) -> Any:
        return self.page.wait(expression, what, timeout)

    def fill(self, selector: str, value: str) -> None:
        self.wait(
            f"""(() => {{
              const el = document.querySelector({json.dumps(selector)});
              if (!el) return false;
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')
                .set.call(el, {json.dumps(value)});
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              return true;
            }})()""",
            selector,
        )

    def click(self, expression: str, what: str) -> None:
        self.wait(expression, what)

    def pin(self, symbol: str) -> None:
        self.fill('[aria-label="Find symbol"]', symbol)
        self.click(
            f"""(() => {{
              const row = [...document.querySelectorAll('tbody tr')]
                .find((r) => r.innerText.includes({json.dumps(symbol)}));
              const button = [...(row?.querySelectorAll('button') ?? [])]
                .find((b) => b.getAttribute('aria-label') === {json.dumps(f"Pin {symbol}")});
              if (!button) return false;
              button.click();
              return true;
            }})()""",
            f"pin {symbol}",
        )

    def shot(self, name: str) -> None:
        time.sleep(1)
        raw = self.page._call(
            "Page.captureScreenshot", {"format": "png"}, self.page.session
        )["data"]
        with Image.open(io.BytesIO(base64.b64decode(raw))) as image:
            image.save(self.out / f"{name}.png", dpi=(DPI, DPI), optimize=True)
        print(f"  {name}.png", flush=True)


def _read_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=2) as response:
        return json.load(response)


def _start_bridge(exchange: Exchange) -> subprocess.Popen[bytes]:
    subprocess.run(
        ["npm", "run", "build", "--workspace", "@edumatcher/terminal-web"],
        cwd=GUI,
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )
    env = {
        **os.environ,
        "HOST": "127.0.0.1",
        "PORT": str(TERMINAL_PORT),
        "STATIC_DIR": str(GUI / "apps" / "web" / "dist"),
        "CALF_HOST": "127.0.0.1",
        "CALF_PORT": "5570",
        "INDEX_IDS": "EDU50",
        # This profile starts the desk gateway only. The bridge only exposes
        # GET endpoints, and the admin key remains server-side in this process.
        "API_GATEWAY_URL": exchange.admin_api_url,
        "PM_TERMINAL_API_KEY": exchange.api_keys["OPS01"],
        "LOG_SRV_ENABLED": "false",
        "LOG_FAILOVER_DIR": str(exchange.data_dir / "logs"),
    }
    proc = subprocess.Popen(
        [str(GUI / "node_modules" / ".bin" / "tsx"), "src/server.ts"],
        cwd=BRIDGE,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    def ready() -> bool:
        try:
            state = _read_json(f"http://127.0.0.1:{TERMINAL_PORT}/api/bridge/status")
            symbols = state.get("symbols")
            return (
                state.get("calf") == "ACTIVE"
                and isinstance(symbols, int)
                and symbols >= 300
            )
        except OSError:
            return False

    try:
        until(ready, "pm-terminal-bridge to receive the 300-symbol CALF feed", 60)
    except AssertionError, OSError, json.JSONDecodeError:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
        raise
    return proc


def _capture(shots: Screenshots) -> None:
    for symbol in ("AAPL", "MSFT", "NVDA", "ADBE", "AMZN"):
        shots.pin(symbol)
    shots.fill('[aria-label="Find symbol"]', "")
    shots.click(
        """(() => {
          const button = document.querySelector('[aria-label="Pause paging"]');
          if (!button) return false;
          button.click();
          return true;
        })()""",
        "pause overview paging",
    )
    shots.wait("document.body.innerText.includes('Page 1/')", "first overview page")
    shots.shot("terminal-overview")

    shots.fill('[aria-label="Find symbol"]', "AAPL")
    shots.click(
        """(() => {
          const row = [...document.querySelectorAll('tbody tr')]
            .find((r) => r.innerText.includes('AAPL'));
          if (!row) return false;
          row.click();
          return true;
        })()""",
        "AAPL order-book drawer",
    )
    shots.wait(
        """Boolean(document.querySelector('dl[aria-label="Book figures"]'))""",
        "book drawer figures",
    )
    shots.shot("terminal-overview-drawer")
    shots.click(
        """(() => {
          const button = document.querySelector(
            '[aria-label="Order book views"] [role="tab"]:nth-child(2)'
          );
          if (!button) return false;
          button.click();
          return true;
        })()""",
        "company profile tab",
    )
    shots.wait(
        """document.querySelector('[aria-label="Order book views"] [role="tab"][aria-selected="true"]')
          ?.textContent.trim() === 'COMPANY'""",
        "company tab selected",
    )
    shots.wait(
        "document.body.innerText.toLowerCase().includes('financials')",
        "company profile",
    )
    shots.viewport(1200)
    shots.shot("terminal-company-profile")

    shots.open("/symbol/MSFT", "MSFT")
    shots.click(
        """(() => {
          const label = [...document.querySelectorAll('label')]
            .find((el) => el.innerText.trim() === 'Depth');
          const input = label?.querySelector('input');
          if (!input) return false;
          input.click();
          return true;
        })()""",
        "symbol depth toggle",
    )
    shots.wait(
        "document.body.innerText.toLowerCase().includes('depth — msft')",
        "MSFT depth ladder",
    )
    time.sleep(4)  # the chart can be blank for a moment after the window is resized
    shots.shot("terminal-symbol-detail")

    shots.open("/index", "EDU50 index")
    shots.wait("document.body.innerText.includes('Aggregate cap')", "index values")
    shots.shot("terminal-index-view")

    shots.open("/tape", "Trade tape")
    shots.wait("document.querySelectorAll('tbody tr').length > 1", "trade tape rows")
    shots.shot("terminal-trade-tape")

    shots.open("/movers", "Movers")
    shots.wait("document.querySelectorAll('tbody tr').length > 1", "market movers")
    shots.shot("terminal-movers")

    shots.open("/session", "Recent auction results", 1200)
    shots.wait(
        "document.body.innerText.toLowerCase().includes('active halts')", "halt board"
    )
    shots.shot("terminal-session-board")

    shots.open("/news", "News")
    shots.wait("document.body.innerText.includes('RUMOUR')", "news headlines")
    shots.shot("terminal-news")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=REPO / "docs" / "assets" / "terminal-gui"
    )
    parser.add_argument(
        "--warmup", type=float, default=90, help="Seconds to let the market trade"
    )
    args = parser.parse_args(argv)
    if CHROME is None:
        raise SystemExit("no Chrome or Chromium found")
    taken = [port for port in (*PORTS, TERMINAL_PORT) if port_taken(port)]
    if taken:
        raise SystemExit(f"exchange or terminal ports in use: {taken}")

    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exchange = Exchange(root / "data")
        bridge: subprocess.Popen[bytes] | None = None
        page: Page | None = None
        try:
            print(f"starting {EXAMPLE} with the {PROFILE} profile", flush=True)
            exchange.start()
            bridge = _start_bridge(exchange)
            page = Page(CHROME, root / "chrome")
            shots = Screenshots(page, args.out)
            shots.open("/", "MARKET OVERVIEW")
            exchange.transition("PRE_OPEN")
            exchange.transition("OPENING_AUCTION")
            time.sleep(15)
            exchange.transition("CONTINUOUS")
            exchange.halt("ADBE")
            exchange.inject_news()
            print(f"warming up market data for {args.warmup:.0f} seconds", flush=True)
            time.sleep(args.warmup)
            _capture(shots)
        finally:
            if page is not None:
                page.close()
            if bridge is not None:
                os.killpg(bridge.pid, signal.SIGTERM)
                bridge.wait(timeout=10)
            exchange.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
