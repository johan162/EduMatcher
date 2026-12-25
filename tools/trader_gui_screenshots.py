"""Screenshots of the Trading GUI's (pm-trading-ui) workflows, for the participant guide.

    poetry run python tools/trader_gui_screenshots.py [--out docs/assets/trader-gui] [--no-build] [--warmup 90]

It deploys the bundled ``s150-complex`` example into a scratch data
directory and starts the ``ai-swarm`` profile there (the engine, the API
gateway, a market maker quoting as MM01, twenty AI traders and the market
simulator's news), drives the session to continuous trading as OPS01, lets
the market run, and places TRADER01's orders (resting limits, a fill, an OCO
and a combo) and one manual halt through the REST API. It serves the
production build of the GUI against that exchange and opens each workflow of
each role (TRADER01, MM01, OPS01) in headless Chrome, 1440 x 900, saving a
300-DPI PNG per workflow. The exchange is stopped at the end.

The exchange binds its fixed ports (5555-5611, 8080, 8081), so nothing else
may be running; the GUI is served on a free port. Every picture is of a
live exchange: nothing is staged in the browser. It needs Chrome (or
Chromium) and web-apps/trader-gui/node_modules.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

# First: the test suite's conftest points EDUMATCHER_DATA_DIR at a scratch
# directory before anything imports edumatcher.
from tests.conftest import free_ports  # noqa: E402  isort: skip
from tests.e2e_exchange import BIN, PORTS, port_taken  # noqa: E402
from tests.test_monitor_e2e import CHROME, Page, until  # noqa: E402

GUI = REPO / "web-apps" / "trader-gui"
WIDTH, HEIGHT = 1440, 900
#: The books' LaTeX build sizes a PNG by its DPI (see tools/audit_gui_screenshots.py).
DPI = 300
#: The long-running simulation's example: 300 symbols, an index (EDU50),
#: news, and the ai-sim profile's hundred AI traders.
EXAMPLE = "s300-sim"
PROFILE = "ai-sim"


class Exchange:
    """The scratch exchange: its data directory, its keys, its API."""

    def __init__(self, root: Path) -> None:
        self.data = root / "data"
        self.data.mkdir(parents=True)
        self.env = {
            k: v for k, v in os.environ.items() if not k.startswith("EDUMATCHER_")
        }
        self.env["EDUMATCHER_DATA_DIR"] = str(self.data)
        self.keys: dict[str, str] = {}

    def cli(self, *args: str, timeout: float = 180) -> str:
        out = subprocess.run([str(BIN / args[0]), *args[1:]], env=self.env, capture_output=True, text=True, timeout=timeout, check=False)  # fmt: skip
        if out.returncode != 0:
            raise SystemExit(f"{' '.join(args)} failed:\n{out.stdout}{out.stderr}")
        return out.stdout

    def start(self) -> None:
        self.cli("pm-config-deploy", "--example", EXAMPLE)
        compiled = json.loads((self.data / "ref_data" / "engine_config.json").read_text())  # fmt: skip
        for cred in compiled["api_gateways"]["desk"]["credentials"]:
            self.keys[cred["gateway_id"]] = cred["api_key"]
        # Without the market-maker bot: it would hold MM01, the guide's market
        # maker, and the engine allows one session per gateway.
        self.cli("pm-opctl-cli", "init")
        import yaml

        conf = self.data / "emo-config.yaml"
        profiles = yaml.safe_load(conf.read_text())
        profiles[PROFILE]["processes"] = [x for x in profiles[PROFILE]["processes"] if x["name"] != "mm-bot"]  # fmt: skip
        conf.write_text(yaml.safe_dump(profiles, sort_keys=False))
        self.cli("pm-opctl-cli", "start", PROFILE)
        until(lambda: self.ok("GET", "/status", "OPS01"), "the API gateway", 60)

    def stop(self) -> None:
        subprocess.run([str(BIN / "pm-opctl-cli"), "stop"], env=self.env, capture_output=True, timeout=120, check=False)  # fmt: skip

    def call(self, method: str, path: str, who: str, body: Any = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request("http://127.0.0.1:8080/api/v1" + path, data=data, method=method)  # fmt: skip
        req.add_header("Authorization", f"Bearer {self.keys[who]}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return {"_status": exc.code, **json.loads(exc.read() or b"{}")}

    def ok(self, method: str, path: str, who: str) -> bool:
        try:
            return "_status" not in self.call(method, path, who)
        except OSError:
            return False

    def to(self, state: str) -> None:
        reply = self.call(
            "POST", "/admin/session/transition", "OPS01", {"to_state": state}
        )
        assert reply.get("status") == "APPLIED", reply


def _serve(build: bool) -> tuple[subprocess.Popen[bytes], str]:
    if build:
        subprocess.run(["npm", "run", "build", "--workspace", "@edumatcher/trader-web"], cwd=GUI, check=False, capture_output=True)  # fmt: skip
        if not (GUI / "apps" / "web" / "dist" / "index.html").is_file():
            subprocess.run(["make", "build"], cwd=GUI, check=True, capture_output=True)
    (port,) = free_ports(1)
    env = {**os.environ, "HOST": "127.0.0.1", "PORT": str(port), "API_PROXY_TARGET": "http://127.0.0.1:8080"}  # fmt: skip
    proc = subprocess.Popen(["npm", "run", "pm-trading-ui-serve"], cwd=GUI, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"

    def up() -> bool:
        try:
            with urllib.request.urlopen(url + "/", timeout=2) as r:
                return bool(r.status == 200)
        except OSError:
            return False

    until(up, "the GUI server", 60)
    return proc, url


def _save(png: bytes, path: Path) -> None:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        image.save(path, dpi=(DPI, DPI), optimize=True)


class Shots:
    def __init__(self, page: Page, out: Path) -> None:
        self.page = page
        self.out = out
        page._call("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False}, page.session)  # fmt: skip
        page._call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}, {"name": "prefers-color-scheme", "value": "dark"}]}, page.session)  # fmt: skip

    def js(self, expression: str) -> Any:
        return self.page.js(expression)

    def go(self, path: str) -> None:
        self.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate')); window.scrollTo(0, 0)")  # fmt: skip
        time.sleep(0.5)

    def wait(self, expression: str, what: str, timeout: float = 30) -> Any:
        return self.page.wait(expression, what, timeout)

    def present(self, selector: str, timeout: float = 30) -> None:
        self.wait(f"document.querySelector({json.dumps(selector)}) ? true : null", selector, timeout)  # fmt: skip

    def text(self, needle: str, timeout: float = 30) -> None:
        self.wait(f"document.body.innerText.includes({json.dumps(needle)}) || null", needle, timeout)  # fmt: skip

    def click(self, text: str, scope: str = "body", timeout: float = 30) -> None:
        """Click the first button, tab or link in *scope* whose text starts with *text*."""
        self.wait(
            f"""(() => {{ const el = [...document.querySelectorAll({json.dumps(scope)} + ' button, ' + {json.dumps(scope)} + ' [role=tab], ' + {json.dumps(scope)} + ' a')]
              .find((x) => x.textContent.trim().startsWith({json.dumps(text)}) && !x.disabled);
              if (!el) return false; el.click(); return true; }})()""",
            f"the {text!r} control",
            timeout,
        )

    def label(self, prefix: str, timeout: float = 30) -> None:
        """Click the first enabled element whose aria-label starts with *prefix*."""
        self.wait(
            f"""(() => {{ const el = [...document.querySelectorAll('[aria-label]')].find((x) => x.getAttribute('aria-label').startsWith({json.dumps(prefix)}) && !x.disabled);
              if (!el) return false; el.click(); return true; }})()""",
            f"the {prefix!r} control",
            timeout,
        )

    def fill(self, selector: str, value: str) -> None:
        self.wait(
            f"""(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false;
              const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : el instanceof HTMLSelectElement ? HTMLSelectElement : HTMLInputElement;
              Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, {json.dumps(value)});
              el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', {{ bubbles: true }})); return true; }})()""",
            selector,
        )

    def key(self, key: str, ctrl: bool = False) -> None:
        """A key press on the focused element (a dialog's own handler hears it), bubbling to the document."""
        self.js(f"(document.activeElement || document.body).dispatchEvent(new KeyboardEvent('keydown', {{ key: {json.dumps(key)}, ctrlKey: {str(ctrl).lower()}, bubbles: true }}))")  # fmt: skip
        time.sleep(0.4)

    def escape(self) -> None:
        self.key("Escape")

    def row(self, symbol: str) -> None:
        """Click the market table row of *symbol* (filtered to it: the table pages)."""
        self.fill("[aria-label='Filter symbols']", symbol)
        self.wait(
            f"""(() => {{ const tr = [...document.querySelectorAll('tr')].find((r) => r.querySelector('td') && [...r.querySelectorAll('td')].some((c) => c.textContent.trim() === {json.dumps(symbol)}));
              if (!tr) return false; tr.click(); return true; }})()""",
            f"the row of {symbol}",
        )

    def star(self, symbol: str) -> None:
        """Star *symbol* on the Market Overview (its row's first button)."""
        self.fill("[aria-label='Filter symbols']", symbol)
        self.wait(
            f"""(() => {{ const tr = [...document.querySelectorAll('tr')].find((r) => [...r.querySelectorAll('td')].some((c) => c.textContent.trim() === {json.dumps(symbol)}));
              const b = tr?.querySelector('button'); if (!b) return false; b.click(); return true; }})()""",
            f"the star of {symbol}",
        )
        self.fill("[aria-label='Filter symbols']", "")

    def shot(self, name: str, selector: str | None = None, pad: int = 8) -> None:
        self.wait("document.querySelector('[aria-busy=true]') ? null : true", "the page to settle")  # fmt: skip
        time.sleep(1.5)
        params: dict[str, Any] = {"format": "png"}
        if selector is not None:
            rect = self.js(
                f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
                  const r = el.getBoundingClientRect();
                  return {{ x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height }}; }})()"""
            )
            params.update(captureBeyondViewport=True, clip={"x": max(rect["x"] - pad, 0), "y": max(rect["y"] - pad, 0), "width": rect["w"] + 2 * pad, "height": rect["h"] + 2 * pad, "scale": 1})  # fmt: skip
        data = self.page._call("Page.captureScreenshot", params, self.page.session)["data"]  # fmt: skip
        _save(base64.b64decode(data), self.out / f"{name}.png")
        print(f"  {name}.png", flush=True)

    def login(self, gui: str, key: str, landing: str) -> None:
        self.page.goto(gui + "/login")
        self.present("#api-key")
        self.fill("#api-key", key)
        self.click("Connect")
        where = self.wait(f"location.pathname.startsWith({json.dumps(landing)}) ? 'ok' : (document.getElementById('login-error')?.textContent || null)", f"the landing page {landing}")  # fmt: skip
        if where != "ok":
            raise SystemExit(
                f"login to {landing} failed: {where} (at {self.js('location.pathname')})"
            )
        time.sleep(2.0)


def _two_sided(book: dict[str, Any]) -> bool:
    return bool(book.get("bids")) and bool(book.get("asks"))


def _setup(ex: Exchange) -> dict[str, Any]:
    """TRADER01's orders and an OPS01 halt, on the most active symbols."""
    daily = ex.call("GET", "/history/daily?limit=200", "TRADER01")["daily"]
    daily.sort(key=lambda r: -(r.get("volume") or 0))
    # The most active symbols whose book has both sides now (orders and
    # quotes are priced off it).
    syms = [r["symbol"] for r in daily if _two_sided(ex.call("GET", f"/book/{r['symbol']}", "TRADER01"))][:30]  # fmt: skip
    main, second = syms[0], syms[1]
    # Halted: an active symbol early in the alphabet, so the HALT badge is on
    # the Market Overview's first page.
    halted = sorted(syms[2:30])[0]
    book = ex.call("GET", f"/book/{main}", "TRADER01")
    bid, ask = book["bids"][0]["price"], book["asks"][0]["price"]
    step = 10 ** -int(book["tick_decimals"])
    r = lambda x: round(x, int(book["tick_decimals"]))  # noqa: E731
    orders = [
        {"symbol": main, "side": "BUY", "order_type": "LIMIT", "quantity": 100, "price": r(bid - 5 * step), "tif": "DAY", "client_tag": "dip-1"},  # fmt: skip
        {"symbol": main, "side": "BUY", "order_type": "LIMIT", "quantity": 200, "price": r(bid - 12 * step), "tif": "GTC", "client_tag": "dip-2"},  # fmt: skip
        {"symbol": main, "side": "SELL", "order_type": "LIMIT", "quantity": 150, "price": r(ask + 20 * step), "tif": "DAY", "client_tag": "take-profit"},  # fmt: skip
        {"symbol": main, "side": "BUY", "order_type": "IOC", "quantity": 100, "price": r(ask), "tif": "DAY", "client_tag": "lift"},  # fmt: skip
        {"symbol": main, "side": "BUY", "order_type": "MARKET", "quantity": 50, "tif": "DAY", "client_tag": "market"},  # fmt: skip
    ]
    for o in orders:
        reply = ex.call("POST", "/orders", "TRADER01", o)
        assert "_status" not in reply, reply
    oco = {"oco_id": "bracket-1", "symbol": main, "quantity": 100, "tif": "DAY", "leg1": {"side": "SELL", "order_type": "LIMIT", "price": r(ask + 40 * step)}, "leg2": {"side": "SELL", "order_type": "STOP", "stop_price": r(bid - 40 * step)}}  # fmt: skip
    assert "_status" not in ex.call("POST", "/oco", "TRADER01", oco)
    sbook = ex.call("GET", f"/book/{second}", "TRADER01")
    combo = {"combo_id": "pair-1", "combo_type": "AON", "tif": "DAY", "legs": [
        {"symbol": main, "side": "BUY", "order_type": "LIMIT", "quantity": 100, "price": r(bid - 30 * step)},  # fmt: skip
        {"symbol": second, "side": "SELL", "order_type": "LIMIT", "quantity": 100, "price": round(sbook["asks"][0]["price"] * 1.02, int(sbook["tick_decimals"]))},  # fmt: skip
    ]}  # fmt: skip
    assert "_status" not in ex.call("POST", "/combos", "TRADER01", combo)
    # The venue's company database (the Company tab), and news (the News screen).
    ex.cli("pm-compdb-cli", "init")
    news = (
        lambda *a: ex.cli("pm-news", "--id", "OPS01", "inject", *a)
        .strip()
        .splitlines()[-1]
    )  # noqa: E731
    news("--market", "--kind", "MACRO", "--sentiment", "0.4", "--impact", "0.01")
    news(
        "--symbol", main, "--kind", "EARNINGS", "--sentiment", "0.7", "--impact", "0.03"
    )
    rumour = news("--symbol", second, "--kind", "MNA", "--sentiment", "0.8", "--impact", "0.05", "--rumour", "--credibility", "0.6")  # fmt: skip
    ex.cli("pm-news", "--id", "OPS01", "confirm", rumour)
    false = news("--symbol", syms[2], "--kind", "LEGAL", "--sentiment", "-0.6", "--impact", "-0.04", "--rumour", "--credibility", "0.3")  # fmt: skip
    ex.cli("pm-news", "--id", "OPS01", "retract", false)
    news(
        "--symbol",
        syms[3],
        "--kind",
        "PRODUCT",
        "--sentiment",
        "-0.5",
        "--impact",
        "-0.02",
    )
    halt = ex.call("POST", f"/admin/symbols/{halted}/halt", "OPS01", {"reason": "Instructor demonstration"})  # fmt: skip
    assert "_status" not in halt, halt
    # Quotes go on the alphabetically first active symbols: Quote Management
    # lists every symbol's card in that order.
    # Quote candidates: the twelve symbols first in the alphabet, quietest first.
    by_name = sorted(r["symbol"] for r in daily)[:12]
    volume = {r["symbol"]: r.get("volume") or 0 for r in daily}
    return {
        "main": main,
        "second": second,
        "halted": halted,
        "watch": syms[:4],
        "quote": sorted((s for s in by_name if s != halted), key=lambda s: volume[s]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO / "docs" / "assets" / "trader-gui")  # fmt: skip
    parser.add_argument(
        "--no-build", action="store_true", help="Serve the existing build"
    )
    parser.add_argument("--warmup", type=float, default=300.0, help="Seconds of continuous trading before the pictures")  # fmt: skip
    args = parser.parse_args(argv)
    if CHROME is None:
        raise SystemExit("no Chrome or Chromium found")
    taken = [p for p in PORTS if port_taken(p)]
    if taken:
        raise SystemExit(
            f"exchange ports in use (stop the running exchange first): {taken}"
        )
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ex = Exchange(root)
        proc = None
        try:
            print(f"starting the {PROFILE} exchange on {EXAMPLE}", flush=True)
            ex.start()
            ex.to("PRE_OPEN")
            ex.to("OPENING_AUCTION")
            time.sleep(20)
            ex.to("CONTINUOUS")
            print(f"letting the market trade for {args.warmup:.0f} s", flush=True)
            time.sleep(args.warmup)
            ctx = _setup(ex)
            proc, gui = _serve(not args.no_build)
            page = Page(CHROME, root / "chrome")
            try:
                _take(Shots(page, args.out), gui, ex, ctx)
            finally:
                page.close()
        finally:
            if proc is not None:
                proc.terminate()
                proc.wait(timeout=10)
            ex.stop()
    return 0


def _take(s: Shots, gui: str, ex: Exchange, ctx: dict[str, Any]) -> None:
    main = ctx["main"]
    print("TRADER01", flush=True)
    s.page.goto(gui + "/login")
    s.present("#api-key")
    s.shot("trader-login", "form", pad=24)
    s.login(gui, ex.keys["TRADER01"], "/workspace")
    # Two orders while the GUI's session is open: its Event Center hears them.
    book = ex.call("GET", f"/book/{main}", "TRADER01")
    ask = (
        float(book["asks"][0]["price"])
        if book.get("asks")
        else float(book["last_price"])
    )
    ex.call("POST", "/orders", "TRADER01", {"symbol": main, "side": "BUY", "order_type": "IOC", "quantity": 50, "price": ask, "tif": "DAY"})  # fmt: skip
    ex.call("POST", "/orders", "TRADER01", {"symbol": main, "side": "SELL", "order_type": "LIMIT", "quantity": 100, "price": round(ask * 1.01, int(book["tick_decimals"])), "tif": "DAY"})  # fmt: skip

    s.go("/market")
    for sym in ctx["watch"]:
        s.star(sym)
    s.row(main)
    s.present("[aria-label='Symbol detail views']")
    s.click("1m", "[role=dialog], body")
    s.shot("trader-symbol-chart")
    for tab, name in (("Depth", "trader-symbol-depth"), ("Auction", "trader-symbol-auction"), ("Company", "trader-symbol-company")):  # fmt: skip
        s.click(tab, "[aria-label='Symbol detail views']")
        s.shot(name)
    s.label("Close symbol detail")
    s.fill("[aria-label='Filter symbols']", "")
    s.shot("trader-market-overview")

    s.go("/workspace")
    s.click("1m")
    s.shot("trader-workspace")
    s.go("/watchlist")
    s.shot("trader-watchlist")
    s.go("/news")
    s.shot("trader-news")

    s.go("/orders/entry")
    s.present("[aria-label='Order ticket']")
    s.fill("[aria-label='Order ticket'] [aria-label='Quantity']", "100")
    s.shot("trader-order-entry")
    s.click("OCO")
    s.present("[aria-label='OCO order entry']")
    s.shot("trader-order-entry-oco")
    s.click("Combo")
    s.present("[aria-label='Combo order entry']")
    s.shot("trader-order-entry-combo")

    s.go("/orders")
    s.label("Amend order ")
    s.present("[aria-label='Amend price']")
    s.shot("trader-amend")
    s.escape()
    s.label("Replace order ")
    s.present("[aria-label='Replace price']")
    s.shot("trader-replace")
    s.escape()
    s.label("Cancel order ")
    time.sleep(0.5)
    s.shot("trader-cancel-confirm")
    s.escape()
    s.shot("trader-active-orders")
    s.wait("(() => { const b = document.querySelector(\"button[title='Open order lifecycle']\"); if (!b) return false; b.click(); return true; })()", "an order's lifecycle button")  # fmt: skip
    s.present("[aria-label='Close order detail']")
    s.shot("trader-order-detail")
    s.label("Close order detail")

    s.go("/orders/history")
    s.shot("trader-trade-history")
    s.go("/positions")
    s.shot("trader-positions")

    s.key("k", ctrl=True)
    s.fill("input[placeholder]", main[:2])
    s.shot("trader-command-palette")
    s.escape()
    s.label("Notifications")
    s.shot("trader-event-center")
    s.escape()
    s.label("Help")
    s.shot("trader-help")
    s.escape()
    s.label("Log out")

    print("MM01", flush=True)
    # Quotes on quiet symbols early in the alphabet (Quote Management lists
    # every symbol's card in that order), 18 ticks wide: inside the
    # market-maker obligation's maximum spread (20 ticks here) and the price
    # collar. They go in just before MM01 logs in, so the page opens with
    # them; on an active symbol the AI traders fill a leg within seconds,
    # and a quote with a filled leg leaves the active list. The engine's
    # verdict comes with ?wait=ack; a halted symbol refuses quotes.
    quoted: list[str] = []
    for sym in ctx["quote"]:
        if len(quoted) == 3:
            break
        i = len(quoted)
        b = ex.call("GET", f"/book/{sym}", "MM01")
        if not _two_sided(b):
            continue
        d = int(b["tick_decimals"])
        mid = (b["bids"][0]["price"] + b["asks"][0]["price"]) / 2
        q = {"symbol": sym, "bid_price": round(mid - 9 * 10**-d, d), "bid_qty": 1000, "ask_price": round(mid + 9 * 10**-d, d), "ask_qty": 1000, "quote_id": f"q-{sym}-{i + 1:04d}"}  # fmt: skip
        reply = ex.call("POST", "/quotes?wait=ack", "MM01", q)
        if "_status" in reply or reply.get("accepted") is False:
            print(f"  quote on {sym} refused ({reply.get('reason') or reply}); next symbol", flush=True)  # fmt: skip
            continue
        quoted.append(sym)
    s.login(gui, ex.keys["MM01"], "/quotes")
    s.wait("document.body.innerText.includes('Quote ID: q-') || null", "MM01's quotes on their cards")  # fmt: skip
    s.shot("trader-quote-management")
    s.go("/quotes/bootstrap")
    s.shot("trader-quote-bootstrap")
    s.label("Log out")

    print("OPS01", flush=True)
    # The cross-gateway order drill-down reads the audit index, built by hand:
    # a snapshot of the trail so far, which holds TRADER01's orders.
    ex.cli("pm-audit-cli", "index")
    s.login(gui, ex.keys["OPS01"], "/admin")
    s.go("/admin/indexes")
    s.wait("(() => { const tr = [...document.querySelectorAll('tbody tr')].find((r) => r.textContent.includes('EDU50')); if (!tr) return false; tr.click(); return true; })()", "the EDU50 row")  # fmt: skip
    s.shot("trader-admin-indexes")
    for path, name in (
        ("/admin/dashboard", "trader-admin-dashboard"),
        ("/admin/session", "trader-admin-session"),
        ("/admin/risk", "trader-admin-risk"),
        ("/admin/circuit-breakers", "trader-circuit-breakers"),
        ("/admin/gateways", "trader-admin-participants"),
        ("/admin/monitor", "trader-admin-monitor"),
    ):
        s.go(path)
        s.shot(name)
    s.go("/admin/gateways")
    s.fill("[aria-label='Find ID']", "TRADER01")
    s.wait("(() => { const tr = [...document.querySelectorAll('tbody tr')].find((r) => r.textContent.includes('TRADER01')); if (!tr) return false; tr.click(); return true; })()", "the TRADER01 row")  # fmt: skip
    time.sleep(1.0)
    s.shot("trader-admin-participant-drawer")
    # The drill-down of TRADER01's first working order, placed before the
    # index was built.
    s.wait("(() => { const tr = document.querySelector(\"[aria-label='Participant TRADER01'] tbody tr\"); if (!tr) return false; tr.click(); return true; })()", "a working order in the drawer")  # fmt: skip
    s.wait("document.querySelectorAll('ol li').length > 1", "the audited lifecycle")  # fmt: skip
    time.sleep(1.5)
    s.shot("trader-admin-order-drilldown")


if __name__ == "__main__":
    sys.exit(main())
