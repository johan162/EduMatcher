"""Capture the Configuration GUI's screens for the Operator Guide.

    poetry run python tools/config_gui_screenshots.py [--out docs/assets/config-gui]

Serves the production build, imports the bundled ``s10-complex`` example with
the few changes each picture needs (they are named in the captions), and drives
the tabs in headless Chrome. The pictures are light, as a contrast to the other
applications' dark ones. Needs Chrome and web-apps/config-gui/node_modules.
"""

from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.conftest import free_ports  # noqa: E402  isort: skip
from tests.test_monitor_e2e import CHROME, Page, until  # noqa: E402

GUI = REPO / "web-apps" / "config-gui"
EXAMPLES = REPO / "docs" / "examples" / "ref_data"
#: The books' LaTeX build sizes a PNG by its DPI (see tools/audit_gui_screenshots.py).
DPI = 300
WIDTH, HEIGHT = 1440, 900
DIALOG = "document.querySelector('[role=dialog]')"
PANEL = "document.querySelector('main > div')"


def _by_text(selector: str, text: str) -> str:
    return f"[...document.querySelectorAll({json.dumps(selector)})].find((e) => e.textContent.trim().startsWith({json.dumps(text)}))"  # fmt: skip


def _label(label: str) -> str:
    return f"document.querySelector({json.dumps(f'[aria-label={json.dumps(label)}]')})"


def _section(title: str) -> str:
    return f"[...document.querySelectorAll('main section')].find((s) => s.querySelector('h2')?.textContent === {json.dumps(title)})"  # fmt: skip


class Shots:
    def __init__(self, page: Page, url: str, out: Path) -> None:
        self.page, self.url, self.out = page, url, out
        self.light()

    def _send(self, method: str, **params: Any) -> dict[str, Any]:
        return self.page._call(method, params, self.page.session)

    def light(self) -> None:
        self._send("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}, {"name": "prefers-color-scheme", "value": "light"}])  # fmt: skip

    def view(self, height: int = HEIGHT) -> None:
        self._send("Emulation.setDeviceMetricsOverride", width=WIDTH, height=height, deviceScaleFactor=1, mobile=False)  # fmt: skip

    def box(self, element: str) -> list[float]:
        found: list[float] = self.page.wait(f"(() => {{ const e = {element}; if (!e) return null; e.scrollIntoView({{block: 'nearest'}}); const r = e.getBoundingClientRect(); return r.width ? [r.x, r.y, r.width, r.height] : null; }})()", element)  # fmt: skip
        return found

    def click(self, element: str) -> None:
        """A real click: the menus and tabs listen to the pointer."""
        x, y, w, h = self.box(element)
        for kind in ("mousePressed", "mouseReleased"):
            self._send("Input.dispatchMouseEvent", type=kind, x=x + w / 2, y=y + h / 2, button="left", clickCount=1)  # fmt: skip
        time.sleep(0.3)

    def fill(self, label: str, value: str) -> None:
        self.box(_label(label))
        self.page.js(f"(() => {{ const e = {_label(label)}; e.focus(); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, {json.dumps(value)}); e.dispatchEvent(new Event('input', {{bubbles: true}})); e.blur(); }})()")  # fmt: skip
        time.sleep(0.2)

    def choose(self, label: str, option: str) -> None:
        self.click(_label(label))
        self.click(_by_text("[role=option]", option))

    def tab(self, path: str) -> None:
        self.page.js(f"history.pushState({{}}, '', {json.dumps('/' + path)}); dispatchEvent(new PopStateEvent('popstate')); document.querySelector('main').scrollTop = 0")  # fmt: skip
        time.sleep(0.6)

    def load(self, config: dict[str, Any] | list[Path]) -> None:
        """Import *config* at the Expert persona, as the Import button does."""
        files = [(f.name, f.read_text()) for f in config] if isinstance(config, list) else [("engine_config.yaml", yaml.safe_dump(config, sort_keys=False))]  # fmt: skip
        self.page.goto(self.url + "/basics")
        self.page.wait("document.querySelector('input[type=file]') ? true : null", "the application")  # fmt: skip
        self.page.js("localStorage.clear(); localStorage.setItem('" + self.persona_key + "', 'EXPERT')")  # fmt: skip
        self.page.goto(self.url + "/basics?fresh")
        time.sleep(1)
        self.page.wait("document.querySelector('input[type=file]') ? true : null", "the application")  # fmt: skip
        self.page.js(f"(() => {{ const t = new DataTransfer(); for (const [name, text] of {json.dumps(files)}) t.items.add(new File([text], name)); const i = document.querySelector('header input[type=file]'); i.files = t.files; i.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")  # fmt: skip
        self.page.wait("location.pathname === '/review' || null", "the import")
        time.sleep(3)  # the "Imported" message goes away

    persona_key = "edumatcher.config-gui.persona.v1"

    def shot(self, name: str, element: str | None = None, *, last: str | None = None, max_height: float = 1600, max_width: float = WIDTH, pad: float = 0) -> None:  # fmt: skip
        """The window, or *element* (down to *last*'s bottom edge)."""
        time.sleep(0.6)
        params: dict[str, Any] = {"format": "png"}
        if element:
            x, y, w, h = self.box(element)
            if last:
                _, y2, _, h2 = self.box(last)
                h = y2 + h2 + 12 - y
            w, h = min(w, max_width), min(h, max_height)
            params["clip"] = {"x": x - pad, "y": y - pad, "width": w + 2 * pad, "height": h + 2 * pad, "scale": 1}  # fmt: skip
        raw = base64.b64decode(self._send("Page.captureScreenshot", **params)["data"])
        with Image.open(io.BytesIO(raw)) as image:
            image.convert("RGB").save(self.out / f"{name}.png", dpi=(DPI, DPI), optimize=True)  # fmt: skip
        print(f"  {name}.png", flush=True)


def _variants() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The example; with TSLA, MM01 and an index filled in; with quotes missing."""
    base = yaml.safe_load((EXAMPLES / "s10-complex-setup" / "engine_config.yaml").read_text())  # fmt: skip
    rich = copy.deepcopy(base)
    breaker = rich["symbols"]["TSLA"]["circuit_breaker"]
    breaker["reference_window_ns"] = 180_000_000_000
    breaker["levels"]["L1"]["price_shift_pct"] = 0.05
    mm01 = next(p for p in rich["participants"] if p["id"] == "MM01")
    mm01["mm_max_spread_ticks"] = 25
    mm01["mm_obligations"] = {"AAPL": {"max_spread_ticks": 10, "min_qty": 500}}
    faulty = copy.deepcopy(base)
    faulty["enforce_collars"] = False
    del faulty["symbols"]["AAPL"]["market_maker_quotes"]
    del faulty["symbols"]["MSFT"]["market_maker_quotes"][1]
    return base, rich, faulty


def _take(s: Shots) -> None:
    base, rich, faulty = _variants()

    s.view()
    s.load(base)
    s.tab("basics")
    s.shot("config-main-window")
    s.click(_label("Experience level"))
    s.shot("config-persona-menu", "document.body", max_width=840, max_height=190)
    s.click(_by_text("[role=option]", "Expert"))
    theme = "document.querySelector('header [aria-label^=\"Theme\"]')"
    s.click(theme)
    s.shot("config-dark-theme")
    s.click(theme)

    s.view(1700)
    s.shot("config-basics-participants", _section("Participants"))
    s.view()
    s.click(_by_text("main button", "+ Add symbol"))
    s.fill("Symbol name", "AMD")
    s.fill("IPO reference price", "42.50")
    s.click(_by_text("[role=dialog] button", "+ Add quote"))
    s.choose("Quote 1 gateway", "MM02")
    for field, value in (("bid price", "42.40"), ("ask price", "42.60"), ("bid quantity", "300"), ("ask quantity", "300")):  # fmt: skip
        s.fill(f"Quote 1 {field}", value)
    s.fill("Opening spread ticks", "4")
    s.fill("Quote size", "500")
    s.page.js("document.querySelectorAll('[role=dialog] .overflow-x-auto').forEach((e) => { e.scrollLeft = 0; })")  # fmt: skip
    s.shot("config-ipo-dialog", DIALOG)
    s.click(_by_text("[role=dialog] button", "Cancel"))

    s.view(2400)
    for path, name, height in (
        ("risk", "config-risk-collars", 1000),
        ("circuit-breakers", "config-circuit-breakers", 1600),
        ("sessions", "config-sessions-schedule", 1300),
        ("combos", "config-combos", 520),
    ):
        s.tab(path)
        s.shot(name, PANEL, max_height=height)

    s.load(rich)
    s.tab("symbols")
    for symbol in ("META", "NVDA", "NFLX"):
        s.click(_label(f"Select {symbol}"))
    s.shot("config-symbols-overrides", _section("Per-symbol overrides"))
    s.click(_by_text("main li button", "TSLA"))
    s.click(_by_text("main [role=tab]", "Collar & Limits"))
    s.shot("config-symbols-editor", "document.querySelector('main ul').parentElement", pad=6)  # fmt: skip
    s.view(1500)
    s.click(_label("Overview for TSLA"))
    s.shot("config-symbol-overview", DIALOG)
    s.click(_by_text("[role=dialog] button", "Close"))

    s.view(1200)
    s.tab("basics")
    s.click(_label("Advanced settings for MM01"))
    s.shot("config-mm-advanced", DIALOG)
    s.click(_by_text("[role=dialog] button", "Done"))

    s.view(2400)
    s.tab("indices")
    s.click(_by_text("main button", "+ Add index"))
    s.fill("Index description", "EduMatcher Tech 6, cap-weighted")
    for symbol in ("AAPL", "MSFT", "AMZN", "GOOGL", "META", "NVDA"):
        s.click(_by_text("main section button, main .rounded-full", symbol))
    s.shot("config-indices", PANEL, max_height=800)

    s.tab("gateways")
    s.click(_by_text("main [role=tab]", "API"))
    s.shot("config-aux-gateways-api", PANEL, max_height=1040)
    s.tab("monitor")
    if s.page.js(f"{_label('Write monitor section')}.getAttribute('aria-checked') === 'false'"):  # fmt: skip
        s.click(_label("Write monitor section"))
    s.shot("config-health-monitoring", PANEL, last=_section("History"))
    s.shot("config-health-thresholds", _section("Alert thresholds"))

    s.load(faulty)
    s.tab("market-maker")
    s.shot("config-market-maker", PANEL, last=_section("Quote seeding"))
    s.shot("config-quote-stub-review", _section("Quote stub review"), max_height=340)
    s.view()
    s.tab("basics")
    s.click(_by_text("aside button", "Jump"))
    time.sleep(1)
    s.shot("config-diagnostics-jump")

    warning = copy.deepcopy(base)
    warning["enforce_collars"] = False
    s.view(2400)
    s.load(warning)
    s.shot("config-review-export", PANEL, max_height=1100)
    s.shot("config-export-gate", _section("Export"))
    s.view()
    s.page.goto(s.url + "/basics?again")
    s.shot("config-restore-draft", DIALOG, pad=20)

    sim = EXAMPLES / "s300-sim-setup"
    s.load([sim / "engine_config.yaml", sim / "engine_base.yaml", *sorted((sim / "ai-traders").glob("AI0*.yaml"))[:2]])  # fmt: skip
    s.click(_by_text("[role=dialog] button", "OK"))  # the note on file layout
    s.shot("config-import-review")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "assets" / "config-gui")  # fmt: skip
    args = parser.parse_args()
    if CHROME is None:
        raise SystemExit("no Chrome or Chromium found")
    args.out.mkdir(parents=True, exist_ok=True)
    subprocess.run(["npm", "run", "build"], cwd=GUI, capture_output=True, check=True)
    (port,) = free_ports(1)
    url = f"http://127.0.0.1:{port}"
    env = {**os.environ, "HOST": "127.0.0.1", "PORT": str(port), "STATIC_DIR": str(GUI / "apps" / "web" / "dist")}  # fmt: skip
    server = subprocess.Popen([str(GUI / "node_modules" / ".bin" / "tsx"), "src/index.ts"], cwd=GUI / "apps" / "server", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)  # fmt: skip

    def up() -> bool:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                return bool(r.status == 200)
        except OSError:
            return False

    page: Page | None = None
    with tempfile.TemporaryDirectory() as tmp:
        try:
            until(up, "the configuration GUI", 60)
            page = Page(CHROME, Path(tmp) / "chrome")
            _take(Shots(page, url, args.out))
        finally:
            if page is not None:
                page.close()
            os.killpg(server.pid, signal.SIGTERM)
            server.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
