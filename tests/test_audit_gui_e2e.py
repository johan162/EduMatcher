"""End to end: the audit GUI in a real browser against the real API (AG6,
design §11 AU-0).

The chain as deployed, minus the matching engine: a real ``pm-api-gwy`` app
(``create_app``, served by uvicorn) reads the recorded audit world
(``tests/audit_gui_world.py``: the layering-like sequence, the halt, a
planted gap and a ``pm-sim-forensics`` report); the production build of
``web-apps/audit-gui`` is served by its own ``serve.ts``, which proxies
``/api`` to that gateway; headless Chrome (``tests/test_monitor_e2e.py``'s
``Page``) logs in, pins the collection and walks the AU-0 acceptance list:

- heatmap masks: the gap and the halt are listed (and hatched) with their
  reasons, and the depth canvas is drawn;
- each lifeline's end reason is the order's recorded one;
- clicking a lifeline opens the right story and raw lines;
- forensics SKIPPED and ERROR never render as PASS.

Needs ``web-apps/audit-gui``'s ``npm install`` and a Chrome; skips without
either (``-m e2e``, ``make test-e2e``).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from edumatcher.audit.rawlines import iso_ns
from edumatcher.audit.service.session import AuditService, WorkerLauncher
from edumatcher.audit.service.snapshot import AuditCollection
from tests import audit_gui_world as aw
from tests.audit_gui_world import World, build, make_audit_app
from tests.conftest import free_ports
from tests.test_monitor_e2e import CHROME, Page, until

pytestmark = pytest.mark.e2e

REPO = Path(__file__).resolve().parents[1]
GUI = REPO / "web-apps" / "audit-gui"
BODY = "document.body ? document.body.innerText : ''"


def _e2e_requested(request: pytest.FixtureRequest) -> bool:
    markexpr = str(request.config.getoption("markexpr"))
    return "e2e" in markexpr.replace("not e2e", "")


@pytest.fixture(scope="module")
def world(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> World:
    if not _e2e_requested(request):
        pytest.skip("end-to-end: run with -m e2e (make test-e2e)")
    return build(
        tmp_path_factory.mktemp("audit-world"), gap=True, forensics_report=True
    )


@pytest.fixture(scope="module")
def clean(world: World, tmp_path_factory: pytest.TempPathFactory) -> World:
    """A second collection without the gap: a trail the re-run reproduces."""
    return build(tmp_path_factory.mktemp("clean-world"))


@pytest.fixture(scope="module")
def scenario_sessions(world: World, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:  # fmt: skip
    """Two labelled scenario sessions (AG33, journeys 10.2 and 10.3): a
    planted layering episode and a planted circular ring."""
    from edumatcher.sim_scenarios import corpus

    root = tmp_path_factory.mktemp("scenarios")
    return {name: corpus.record(name, root / name, minutes=10, seed=0) for name in ("layering", "circular_ring")}  # fmt: skip


#: The gateway's derivative store, for reading a finished export's archive.
STORE: list[Path] = []


@pytest.fixture(scope="module")
def gateway(world: World, clean: World, scenario_sessions: dict[str, Path]) -> Iterator[str]:  # fmt: skip
    """The real API app over the recorded worlds (`world`, with its gap, and
    `clean`) and two scenario sessions, on a free port, with the real worker
    process (AG9, AG20)."""
    app = make_audit_app(world)
    service = app.state.audit
    launcher = WorkerLauncher(service.store)
    app.state.audit = AuditService(
        [*service.collections.values(), AuditCollection("clean", clean.data), *(AuditCollection(name, path) for name, path in scenario_sessions.items())],  # fmt: skip
        service.store,
        launcher,
    )
    STORE[:] = [service.store]
    (port,) = free_ports(1)
    # lifespan off: the app's state is the fixture's; its lifespan would
    # replace it with a real engine client.
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=port, lifespan="off", log_level="warning"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until(lambda: server.started, "the API gateway to listen", 20)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        launcher.stop()


@pytest.fixture(scope="module")
def gui(gateway: str) -> Iterator[str]:
    """The production build, served by serve.ts with /api proxied to `gateway`."""
    tsx = GUI / "node_modules" / ".bin" / "tsx"
    if not tsx.exists():
        pytest.skip("web-apps/audit-gui has no node_modules (npm install)")
    built = subprocess.run(
        ["npm", "run", "build", "--workspace", "@edumatcher/audit-web"],
        cwd=GUI,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert built.returncode == 0, f"web build failed: {built.stdout}{built.stderr}"
    (port,) = free_ports(1)
    env = {
        **os.environ,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "API_PROXY_TARGET": gateway,
        "STATIC_DIR": str(GUI / "apps" / "web" / "dist"),
    }
    proc = subprocess.Popen(
        [str(tsx), "apps/serve/serve.ts"],
        cwd=GUI,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"

    def up() -> bool:
        try:
            with urllib.request.urlopen(url + "/", timeout=2) as r:
                return bool(r.status == 200)
        except OSError:
            return False

    try:
        until(up, "the audit GUI server to listen", 30)
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture(scope="module")
def page(gui: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Page]:
    if CHROME is None:
        pytest.skip("no Chrome to drive")
    p = Page(CHROME, tmp_path_factory.mktemp("chrome"))
    try:
        yield p
    finally:
        p.close()


def _contains(page: Page, text: str, what: str, timeout: float = 30.0) -> None:
    page.wait(f"({BODY}).includes({json.dumps(text)})", what, timeout)


def _login_and_pin(page: Page, gui: str) -> None:
    page.goto(gui + "/login")
    page.wait(
        f"""(() => {{
          const el = document.getElementById('api-key');
          if (!el) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
          set.call(el, {json.dumps(aw.ADMIN_KEY)});
          el.dispatchEvent(new Event('input', {{ bubbles: true }}));
          return true;
        }})()""",
        "the API key field",
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === 'Connect');
          if (!b || b.disabled) return false; b.click(); return true; })()""",
        "the Connect button",
    )
    page.wait("location.pathname === '/overview'", "the Overview")
    page.wait(
        """(() => { const s = document.getElementById('collection');
          if (!s || ![...s.options].some((o) => o.value === 'world')) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
          set.call(s, 'world'); s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()""",
        "the collection picker",
    )
    _contains(page, "Historical snapshot", "the pinned snapshot")


#: The main grid of web-apps/audit-gui/.../chartOption.ts (left, right, top
#: margins and plot height in px) inside its 420 px canvas.
GRID_LEFT, GRID_RIGHT, GRID_TOP, GRID_HEIGHT = 70, 16, 28, 420 - 28 - 92


def _click_canvas(
    page: Page, gui: str, symbol: str, price_ticks: int, at: float
) -> None:
    """A real mouse click on the canvas, at `price_ticks` and fraction `at`
    of the window. The y axis spans the window's prices -2/+2 ticks, as the
    option builder sets it; the prices come from the same API reads."""
    key = json.dumps("Bearer " + aw.ADMIN_KEY)
    geo = page.js(f"""(async () => {{
          const sid = document.querySelector('[data-testid=snapshot-label] .font-mono').textContent;
          const get = async (u) => (await fetch(u, {{headers: {{Authorization: {key}}}}})).json();
          const h = await get(`/api/v1/audit/market/{symbol}/heatmap?snapshot_id=${{sid}}&bins=300`);
          const l = await get(`/api/v1/audit/market/{symbol}/lifelines?snapshot_id=${{sid}}`);
          const e = await get(`/api/v1/audit/events?snapshot_id=${{sid}}&topic=trade.executed&symbol={symbol}&limit=1000`);
          const prices = [...h.levels.map((v) => v.price_ticks),
            ...l.lifelines.flatMap((x) => x.segments.map((s) => s.price_ticks)).filter((p) => p !== null),
            ...e.events.map((x) => x.fields.price_ticks)];
          const host = document.querySelector('[role=img][aria-label^="{symbol}"]');
          const r = host.getBoundingClientRect();
          // The font-size setting zooms #root (CSS zoom): rects are zoomed px.
          return {{low: Math.min(...prices) - 2, high: Math.max(...prices) + 2, left: r.left, top: r.top,
                   width: r.width, zoom: r.width / host.clientWidth}};
        }})()""")
    zoom = geo["zoom"]
    plot = geo["width"] / zoom - GRID_LEFT - GRID_RIGHT
    x = geo["left"] + (GRID_LEFT + at * plot) * zoom
    price_y = (geo["high"] - price_ticks) / (geo["high"] - geo["low"]) * GRID_HEIGHT
    y = geo["top"] + (GRID_TOP + price_y) * zoom
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        page._call(
            "Input.dispatchMouseEvent",
            {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
            page.session,
        )


def _brush_canvas(page: Page, start: float, end: float) -> None:
    """Drag across the main grid from fraction `start` to `end` of the window."""
    geo = page.js(
        """(() => { const host = document.querySelector('[role=img]');
          const r = host.getBoundingClientRect();
          return {left: r.left, top: r.top, width: r.width, zoom: r.width / host.clientWidth}; })()"""
    )
    zoom = geo["zoom"]
    plot = geo["width"] / zoom - GRID_LEFT - GRID_RIGHT
    y = geo["top"] + (GRID_TOP + GRID_HEIGHT / 2) * zoom

    def x(f: float) -> float:
        return float(geo["left"] + (GRID_LEFT + f * plot) * zoom)

    def mouse(kind: str, at: float) -> None:
        page._call(
            "Input.dispatchMouseEvent",
            {"type": kind, "x": at, "y": y, "button": "left", "clickCount": 1},
            page.session,
        )

    mouse("mousePressed", x(start))
    for i in range(1, 11):
        mouse("mouseMoved", x(start + (end - start) * i / 10))
    mouse("mouseReleased", x(end))


#: The Overview strip's grid (stripOption.ts): left, right, top margins and
#: plot height in px inside its 180 px chart.
STRIP_GRID = (40, 12, 28, 180 - 28 - 28)


def _drag(page: Page, host: str, grid: tuple[int, int, int, int], start: float, end: float) -> None:  # fmt: skip
    """Drag across the plot of the chart *host* from fraction *start* to *end*."""
    left, right, top, height = grid
    geo = page.js(
        f"""(() => {{ const h = document.querySelector({json.dumps(host)});
          h.scrollIntoView({{block: 'center'}});
          const r = h.getBoundingClientRect();
          return {{left: r.left, top: r.top, width: r.width, zoom: r.width / h.clientWidth}}; }})()"""
    )
    zoom = geo["zoom"]
    plot = geo["width"] / zoom - left - right
    y = geo["top"] + (top + height / 2) * zoom
    points = [geo["left"] + (left + (start + (end - start) * i / 10) * plot) * zoom for i in range(11)]  # fmt: skip
    for kind, x in [("mousePressed", points[0]), *(("mouseMoved", x) for x in points[1:]), ("mouseReleased", points[-1])]:  # fmt: skip
        page._call(
            "Input.dispatchMouseEvent",
            {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
            page.session,
        )


def iso_ms(world: World) -> tuple[float, float]:
    """The whole window the Market opens on: first record to just after the
    last, in ms (receipt clock), read naively from the trail."""
    lines = [
        ln for ln in world.audit_log.read_text().splitlines() if ln.startswith("[")
    ]
    first, last = (iso_ns(ln[1 : ln.index("]")]) for ln in (lines[0], lines[-1]))
    return first / 1e6, (last + 1) / 1e6


def _lifeline_rows(page: Page) -> list[str]:
    rows: list[str] = page.wait(
        """(() => { const l = document.querySelector('[role=listbox][aria-label="Order lifelines"]');
          const o = l ? [...l.querySelectorAll('[role=option]')].map((x) => x.textContent) : [];
          return o.length ? o : null; })()""",
        "the lifeline list",
    )
    return rows


def test_au0_market_journey(page: Page, gui: str, gateway: str, world: World) -> None:
    _login_and_pin(page, gui)
    # The banner: forensics SKIPPED and ERROR are their own states.
    _contains(page, "1 SKIPPED", "the forensics SKIPPED count")
    _contains(page, "1 ERROR", "the forensics ERROR count")
    _contains(page, "A check failed", "the unfoldable banner")
    _contains(page, "1 recorder gap", "the planted gap")

    # In-app navigation: a page load would be a fresh tab without the key.
    page.js(
        "history.pushState({}, '', '/market?symbol=AAA');"
        "dispatchEvent(new PopStateEvent('popstate'))"
    )
    page.wait("!!document.querySelector('canvas')", "the ECharts canvas", 30)
    _contains(page, "Records lost (gap)", "the gap mask")
    _contains(page, "Halt (ADMIN_SYMBOL)", "the halt mask")
    _contains(page, "book observations, median every 1.000 s", "the cadence")

    rows = _lifeline_rows(page)
    by_order = {
        name: next(r for r in rows if world.orders[name][:8] in r)
        for name in ("layer_1", "stop_bid", "gtc_bid", "smp_sell")
    }
    assert "owner cancel" in by_order["layer_1"]
    assert "expired" in by_order["stop_bid"]
    assert "still resting" in by_order["gtc_bid"]
    assert "system cancel: SELF_MATCH_PREVENTED" in by_order["smp_sell"]

    layer_1 = world.orders["layer_1"]
    page.wait(
        f"""(() => {{ const o = [...document.querySelectorAll('[role=option]')]
          .find((x) => x.textContent.includes({json.dumps(layer_1[:8])}));
          if (!o) return false; o.click(); return true; }})()""",
        "the layer_1 lifeline",
    )
    page.wait(
        f"new URLSearchParams(location.search).get('order') === {json.dumps(layer_1)}",
        "the drawer in the URL",
    )
    _contains(page, "TRADER02", "the order's story")
    page.wait(
        """(() => { const t = [...document.querySelectorAll('[role=tab]')].find((x) => x.textContent === 'Raw evidence');
          if (!t) return false; t.click(); return true; })()""",
        "the Raw evidence tab",
    )
    _contains(page, "order.cancelled.TRADER02", "the raw cancel line")
    _contains(page, "audit.log:", "the raw lines' source")

    # Back closes the drawer, Forward restores it.
    page.js("history.back()")
    page.wait("new URLSearchParams(location.search).get('tab') === 'story'", "Back")
    page.js("history.back()")
    page.wait("!document.querySelector('[role=dialog]')", "the drawer closed")
    page.js("history.forward()")
    page.wait("!!document.querySelector('[role=dialog]')", "the drawer restored")

    # The canvas itself: a real click on the GTC bid's bar (99.00, resting to
    # the end) opens its drawer.
    page.js(
        "history.pushState({}, '', '/market?symbol=AAA'); dispatchEvent(new PopStateEvent('popstate'))"
    )
    page.wait("!document.querySelector('[role=dialog]')", "the drawer closed")
    _click_canvas(page, gui, "AAA", 9900, 0.85)
    gtc = world.orders["gtc_bid"]
    page.wait(
        f"new URLSearchParams(location.search).get('order') === {json.dumps(gtc)}",
        "the GTC bid's drawer from a canvas click",
    )
    page.js("history.back()")
    page.wait("!document.querySelector('[role=dialog]')", "Back from the canvas click")

    # A brush lands where it was dragged: from 30% to 50% of the window.
    _brush_canvas(page, 0.3, 0.5)
    page.wait(
        "new URLSearchParams(location.search).has('from')", "the brushed interval"
    )
    got = page.js(
        "[...new URLSearchParams(location.search)].filter(([k]) => k === 'from' || k === 'to').map(([, v]) => Number(v) / 1e6)"
    )
    lo, hi = iso_ms(world)
    assert abs((got[0] - lo) / (hi - lo) - 0.3) < 0.01, (got, lo, hi)
    assert abs((got[1] - lo) / (hi - lo) - 0.5) < 0.01, (got, lo, hi)

    # The filter bar, parsed by the real server (AG10): a misspelled field is
    # refused with a suggestion; taking it filters to TRADER02's owner cancels.
    page.js(
        "history.pushState({}, '', '/market?symbol=AAA'); dispatchEvent(new PopStateEvent('popstate'))"
    )
    page.wait("!new URLSearchParams(location.search).has('from')", "the whole session")
    page.wait(
        """(() => { const el = document.getElementById('filter-bar');
          if (!el) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
          set.call(el, 'gatway:TRADER02 end:cancel.owner');
          el.dispatchEvent(new Event('input', { bubbles: true }));
          el.form.requestSubmit(); return true; })()""",
        "the filter bar",
    )
    _contains(page, "No field `gatway` here", "the refused filter")
    page.wait(
        """(() => { const a = document.querySelector('[role=alert]');
          const b = a && [...a.querySelectorAll('button')].find((x) => x.textContent === 'gateway');
          if (!b) return false; b.click(); return true; })()""",
        "the suggestion",
    )
    page.wait(
        "new URLSearchParams(location.search).get('q') === 'gateway:TRADER02 end:cancel.owner'",
        "the corrected filter in the URL",
    )
    _contains(page, "3 orders match", "the filter's total")
    layers = {world.orders[f"layer_{i}"][:8] for i in (1, 2, 3)}
    page.wait(
        f"""(() => {{ const l = document.querySelector('[role=listbox][aria-label="Order lifelines"]');
          const o = l ? [...l.querySelectorAll('[role=option]')].map((x) => x.textContent) : [];
          const want = {json.dumps(sorted(layers))};
          return o.length === 3 && want.every((id) => o.some((t) => t.includes(id)))
            && o.every((t) => t.includes('owner cancel') && t.includes('TRADER02'));
        }})()""",
        "exactly TRADER02's three layering offers",
    )

    # Integrity & Coverage (AG11), journey 10.4 up to "request re-run": the
    # gap and its scope, sources verified by the real worker, and the re-run
    # held back by its earliest missing prerequisite.
    page.js(
        "history.pushState({}, '', '/integrity'); dispatchEvent(new PopStateEvent('popstate'))"
    )
    page.wait("new URLSearchParams(location.search).get('generation') === '1'", "the opened generation")  # fmt: skip
    _contains(page, "order.cancelled.TRADER03 1", "the gap's known scope")
    _contains(
        page,
        "Earliest missing: The engine-wide sequence never jumps within a run",
        "the re-run's earliest missing prerequisite",
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent === 'Verify now');
          if (!b) return false; b.click(); return true; })()""",
        "Verify now",
    )
    _contains(
        page, "every pinned file matches its pinned hash", "the verify job's result", 60
    )
    held = page.js(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent === 'Request re-run');
          return b ? [b.disabled, b.title] : null; })()"""
    )
    assert (
        held is not None and held[0] is True and "engine-wide sequence" in held[1]
    ), held
    assert not page.js(f"({BODY}).toLowerCase().includes('verified')")

    # Explorer (AG12), design §11.2 scenario 3 in the UI: a window cutting
    # layer_1 at both ends shows it as cut, with its recorded outcome, and no
    # violation. The window is read from the gateway itself.
    def api(path: str, body: dict[str, str] | None = None) -> Any:
        request = urllib.request.Request(
            gateway + "/api/v1/audit" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {aw.ADMIN_KEY}", "Content-Type": "application/json"},  # fmt: skip
        )
        with urllib.request.urlopen(request, timeout=30) as reply:
            return json.loads(reply.read())

    sid = api("/snapshots", {"collection_id": "world"})["snapshot_id"]
    layer_1 = world.orders["layer_1"]
    (row,) = api(f"/episodes?snapshot_id={sid}&q=id:{layer_1}")["episodes"]
    lo, hi = int(row["opened_ns"]) + 1, int(row["closed_ns"])
    page.js(
        f"history.pushState({{}}, '', '/explorer?q=kind:order&from={lo}&to={hi}');"
        "dispatchEvent(new PopStateEvent('popstate'))"
    )
    cut = page.wait(
        f"""(() => {{ const t = document.querySelector('table[aria-label="Episodes"]');
          const r = t && [...t.querySelectorAll('tbody tr')].find((x) => x.textContent.includes({json.dumps(row["summary"])}));
          return r ? r.textContent : null; }})()""",
        "layer_1 in the narrow window",
    )
    assert "began before the window" in cut and "continues after the window" in cut, cut
    assert row["outcome"] in cut and "worst" not in cut, cut

    # The Pivot's default (owner-cancel rate by gateway x phase): a cell
    # drills to exactly its rows.
    page.js("history.pushState({}, '', '/explorer?tab=pivot'); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip
    n = page.wait(
        """(() => { const b = [...document.querySelectorAll('table[aria-label="Pivot"] button')]
          .find((x) => (x.title || '').includes('gateway:TRADER02') && x.title.includes('phase:CONTINUOUS'));
          if (!b) return null; const n = Number(b.getAttribute('aria-label').match(/[0-9]+/)[0]); b.click(); return n; })()""",
        "TRADER02's continuous cell",
    )
    page.wait(
        f"""(() => {{ const t = document.querySelector('table[aria-label="Episodes"]');
          return !!t && t.querySelectorAll('tbody tr').length === {n}
            && new URLSearchParams(location.search).get('q').includes('gateway:TRADER02'); }})()""",
        "the cell's rows",
    )
    # Causality of the first row: recorded links stated as such.
    page.wait(
        """(() => { const b = document.querySelector('table[aria-label="Episodes"] tbody tr button');
          if (!b) return false; b.click(); return true; })()""",
        "an episode row",
    )
    page.wait(
        """(() => { const t = [...document.querySelectorAll('[role=dialog] [role=tab]')].find((x) => x.textContent === 'Causality');
          if (!t) return false; t.click(); return true; })()""",
        "the Causality tab",
    )
    _contains(page, "recorded", "a recorded link")

    # Findings and the basket (AG13): a consistency finding's evidence card,
    # pinned; its deep link opened in a fresh session (a full load drops the
    # in-memory key) restores the card, the snapshot and the basket.
    page.js("history.pushState({}, '', '/findings?lane=consistency'); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip
    page.wait(
        """(() => { const b = document.querySelector('table[aria-label="Findings"] tbody tr button');
          if (!b) return false; b.click(); return true; })()""",
        "a consistency finding",
    )
    _contains(page, "Does not establish", "the evidence card")
    _contains(
        page, "engine-wide sequence gap", "the gap named as a counter-explanation"
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('[role=dialog] button')].find((x) => x.textContent === 'Pin to basket');
          if (!b) return false; b.click(); return true; })()""",
        "Pin to basket",
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent === 'Basket (1)');
          if (!b) return false; b.click(); return true; })()""",
        "the basket toggle",
    )
    link = page.wait("document.querySelector('input[aria-label=\"Deep link\"]')?.value || null", "the deep link")  # fmt: skip
    assert "snapshot=" in link and "basket=" in link and aw.ADMIN_KEY not in link, link
    page.goto(link)
    page.wait(
        f"""(() => {{
          const el = document.getElementById('api-key');
          if (!el) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
          set.call(el, {json.dumps(aw.ADMIN_KEY)});
          el.dispatchEvent(new Event('input', {{ bubbles: true }}));
          const b = [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === 'Connect');
          if (!b || b.disabled) return false; b.click(); return true;
        }})()""",
        "the login of a fresh session",
    )
    page.wait("location.pathname === '/findings' && !new URLSearchParams(location.search).has('snapshot')", "the deep-linked view")  # fmt: skip
    _contains(page, "Does not establish", "the restored evidence card")
    _contains(page, "Basket (1)", "the restored basket")
    _contains(page, "Historical snapshot", "the restored snapshot")

    # Overview (AG18): tiles with their counting basis, and a real brush on
    # the activity strip opens the same interval in Market.
    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    go("/overview")
    tile = page.wait(
        """(() => { const t = document.querySelector('section[aria-label="Executions"]');
          return t ? t.textContent : null; })()""",
        "the executions tile",
    )
    assert str(len(aw.EXECUTIONS)) in tile and "Scope: whole snapshot" in tile, tile
    page.wait("!!document.querySelector('[role=img][aria-label^=\"Activity per time bin\"] canvas')", "the strip's canvas")  # fmt: skip
    _drag(page, '[role=img][aria-label^="Activity per time bin"]', STRIP_GRID, 0.2, 0.6)
    page.wait(
        """(() => { const q = new URLSearchParams(location.search);
          return location.pathname === '/market' && q.get('symbol') === 'AAA' && !!q.get('from') && !!q.get('to'); })()""",
        "Market at the brushed interval",
    )

    # Journey 10.2 without Replay: the symbol's gateway contributions, its
    # levels, and its findings and episodes, under the canvas.
    go("/market?symbol=AAA&analyse=participants")
    roles = {r["gateway"]: r for r in api(f"/flows?snapshot_id={sid}&symbol=AAA")["gateways"]}  # fmt: skip
    t2 = roles[aw.T2]
    want = [f"{t2[k]:,}" for k in ("bought", "sold", "maker", "taker", "auction")]
    # The window settles after a debounce: wait for the whole session's row.
    page.wait(
        f"""(() => {{ const t = document.querySelector('table[aria-label="Contributions, AAA"]');
          const r = t && [...t.querySelectorAll('tbody tr')].find((x) => x.querySelector('th').textContent === 'TRADER02');
          return !!r && JSON.stringify([...r.querySelectorAll('td')].slice(0, 5).map((c) => c.textContent)) === {json.dumps(json.dumps(want, separators=(",", ":")))}; }})()""",
        "TRADER02's contribution to AAA over the whole session",
    )
    go("/market?symbol=AAA&analyse=levels")
    _contains(page, "Median time at level", "the price levels")
    go("/market?symbol=AAA&analyse=checks")
    page.wait(
        """(() => { const a = [...document.querySelectorAll('a')].find((x) => x.textContent.startsWith('Episodes of AAA'));
          if (!a) return false; a.click(); return true; })()""",
        "the symbol's episodes",
    )
    page.wait("location.pathname === '/explorer' && new URLSearchParams(location.search).get('q') === 'symbol:AAA'", "the Explorer scoped to AAA")  # fmt: skip

    # Journey 10.3 without R2: the directed matrix, each pair's share of
    # both sides, the inventory path, then the two gateways compared.
    go("/participants/TRADER01?tab=counterparties&symbol=BBB")
    cells = page.wait(
        """(() => { const t = document.querySelector('table[aria-label="Seller × buyer, BBB"]');
          if (!t) return null; const head = [...t.querySelectorAll('thead th')].map((x) => x.textContent);
          const r = [...t.querySelectorAll('tbody tr')].find((x) => x.querySelector('th').textContent === 'TRADER01');
          return r ? Object.fromEntries([...r.querySelectorAll('td')].map((c, i) => [head[i + 1], c.textContent])) : null; })()""",
        "TRADER01's row of the BBB matrix",
    )
    for buyer in (aw.T2, aw.T3):
        volume = sum(e.qty for e in aw.EXECUTIONS if (e.symbol, e.seller, e.buyer) == ("BBB", aw.T1, buyer))  # fmt: skip
        assert cells[buyer] == f"{volume:,}", cells
    _contains(page, "Seller's share", "the pair shares")
    go("/participants/TRADER01?tab=inventory&symbol=BBB")
    net = sum(e.qty if e.buyer == aw.T1 else -e.qty for e in aw.EXECUTIONS if e.symbol == "BBB" and aw.T1 in (e.buyer, e.seller))  # fmt: skip
    last = page.wait(
        """(() => { const t = document.querySelector('table[aria-label="Net traded in window, BBB"]');
          const rows = t ? [...t.querySelectorAll('tbody tr')] : [];
          return rows.length ? rows.at(-1).lastElementChild.textContent : null; })()""",
        "TRADER01's net traded in BBB",
    )
    assert last == str(net), (last, net)
    funnel = page.wait(
        """(() => { const s = document.querySelector('section[aria-label="Order outcomes"]');
          return s ? s.textContent : null; })()""",
        "TRADER01's outcome funnel",
    )
    assert "Still open" in funnel and "Expired" in funnel, funnel
    go("/participants?compare=TRADER01,TRADER03")
    order = page.wait(
        """(() => { const c = document.querySelector('section[aria-label="Coverage differences"]');
          const m = document.querySelector('section[aria-label="Metrics side by side"]');
          return c && m ? !!(c.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING) : null; })()""",
        "compare mode",
    )
    assert order is True
    page.wait("!!document.querySelector('[role=img][aria-label^=\"TRADER01 and TRADER03 net traded\"] canvas')", "both paths on one chart")  # fmt: skip

    # The illustration player (AG19): the flow ring and the Sankey draw in a
    # real ECharts (the lines and sankey series), the ring's frame table has
    # one row per BBB execution, and Play moves the shared cursor.
    page.js(
        "window.__errors = []; addEventListener('error', (e) => __errors.push(String(e.message)));"
        "addEventListener('unhandledrejection', (e) => __errors.push(String(e.reason)))"
    )
    go("/participants/TRADER01?tab=counterparties&symbol=BBB")
    page.wait("!!document.querySelector('[role=img][aria-label^=\"Flow ring, BBB\"] canvas')", "the flow ring")  # fmt: skip
    rows = page.wait(
        """(() => { const t = document.querySelector('table[aria-label="Flow ring, BBB: frames"]');
          return t ? [...t.querySelectorAll('tbody tr')].map((r) => r.lastElementChild.textContent) : null; })()""",
        "the ring's frames",
    )
    # One frame per execution, and the recorder gap (market-wide) as a freeze.
    assert sum(" sold " in r for r in rows) == sum(e.symbol == "BBB" for e in aw.EXECUTIONS), rows  # fmt: skip
    assert sum(r.startswith("No data (gap)") for r in rows) == (1 if world.gap_eseq else 0), rows  # fmt: skip
    for name in ("Animated", "First frame", "Play"):
        page.wait(
            f"""(() => {{ const b = [...document.querySelectorAll('button')].find((x) => x.textContent === {json.dumps(name)} || x.getAttribute('aria-label') === {json.dumps(name)});
              if (!b) return false; b.click(); return true; }})()""",
            name,
        )
    page.wait("Number(new URLSearchParams(location.search).get('frame')) >= 2", "the cursor playing forward")  # fmt: skip
    page.wait(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent === 'Sankey');
          if (!b) return false; b.click(); return true; })()""",
        "the Sankey",
    )
    page.wait("!!document.querySelector('[role=img][aria-label^=\"Flow Sankey, BBB\"] canvas')", "the Sankey's chart")  # fmt: skip
    assert page.js("window.__errors") == []

    urls = page.js(
        "performance.getEntriesByType('resource').map((e) => e.name)"
        ".concat([location.href])"
    )
    assert urls and all(u.startswith(gui + "/") for u in urls), urls


def _pick(page: Page, collection: str) -> None:
    """Pin *collection* with the top bar's picker; wait for its snapshot."""
    label = "document.querySelector('[data-testid=snapshot-label] .font-mono')?.textContent || ''"
    before = page.js(label)
    page.wait(
        f"""(() => {{ const s = document.getElementById('collection');
          if (!s || ![...s.options].some((o) => o.value === {json.dumps(collection)})) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
          set.call(s, {json.dumps(collection)}); s.dispatchEvent(new Event('change', {{ bubbles: true }})); return true; }})()""",
        f"the collection picker ({collection})",
    )
    page.wait(f"({label}) !== {json.dumps(before)} && ({label}) !== ''", f"the {collection} snapshot", 60)  # fmt: skip


def _click(page: Page, text: str, scope: str = "document") -> None:
    page.wait(
        f"""(() => {{ const b = [...{scope}.querySelectorAll('button, [role=tab]')].find((x) => x.textContent.trim().startsWith({json.dumps(text)}));
          if (!b || b.disabled) return false; b.click(); return true; }})()""",
        text,
    )


def test_journey_10_1_my_order_should_have_filled(
    page: Page, gui: str, clean: World, world: World
) -> None:
    """Design journey 10.1 in Replay mode: seek the order by id, read its
    story and the book at that moment, then the queue explanation from the
    real worker's re-run. In a trail with a hole the queue is not
    determinable, and says why, with the recorded answer still shown."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    _pick(page, "clean")
    _contains(page, "Historical snapshot", "the pinned clean snapshot")
    go("/market?symbol=AAA&mode=replay")
    page.wait("!!document.querySelector('[role=toolbar][aria-label=\"Replay transport\"]')", "the transport bar")  # fmt: skip
    order = clean.orders["gtc_bid"]
    page.wait(
        f"""(() => {{ const i = document.getElementById('replay-seek'); if (!i) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
          set.call(i, {json.dumps(order)}); i.dispatchEvent(new Event('input', {{ bubbles: true }}));
          i.form.requestSubmit(); return true; }})()""",
        "seek by order id",
    )
    page.wait(f"new URLSearchParams(location.search).get('order') === {json.dumps(order)}", "the order under the cursor")  # fmt: skip
    _contains(page, "before the cursor", "the book at the cursor with its age")
    _click(page, "Queue explanation")
    _click(page, f"Explain the queue of {order[:8]}")
    verdict = page.wait(
        """(() => { const p = [...document.querySelectorAll('p')].find((x) => x.textContent.startsWith('verdict:'));
          return p ? p.textContent : null; })()""",
        "the queue verdict from the worker",
        90,
    )
    assert "still resting at the end of the trail" in verdict, verdict
    reading = page.wait("document.querySelector('[data-testid=queue-at-cursor]')?.textContent || null", "the reading at the cursor")  # fmt: skip
    assert "in its level" in reading, reading

    # The trail with a hole: the same question is not determinable.
    _pick(page, "world")
    go(f"/market?symbol=AAA&mode=replay&rmode=queue&order={world.orders['gtc_bid']}")
    _contains(page, "Queue not determinable: RERUN_UNAVAILABLE", "the hole named")
    _contains(page, "the engine-wide sequence jumps", "the hole's place")
    held = page.js(
        """(() => { const b = [...document.querySelectorAll('button')].find((x) => x.textContent.startsWith('Explain the queue'));
          return b ? b.disabled : null; })()"""
    )
    assert held is True
    _contains(page, "Book at the cursor", "the recorded answer kept")


def test_replay_illustrations_draw_in_the_browser(page: Page, gui: str, world: World) -> None:  # fmt: skip
    """AG22: each replay illustration draws in a real ECharts (bar stacks,
    lines, mark lines) from the gateway's frames, with no page error; and
    the swimlane opens in the Explorer drawer."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    page.js(
        "window.__errors = []; addEventListener('error', (e) => __errors.push(String(e.message)));"
        "addEventListener('unhandledrejection', (e) => __errors.push(String(e.reason)))"
    )
    names = {
        "queue_ladder": "Queue ladder",
        "layering": "Layering",
        "domino": "Domino chain",
        "momentum": "Momentum path",
        "corridor": "Price corridor",
        "auction": "Auction curves",
        "smp": "SMP collision",
    }
    for kind, name in names.items():
        go(f"/market?symbol=AAA&mode=replay&ill={kind}&igw={aw.T2}")
        page.wait(
            f"""(() => {{ const r = document.querySelector('section[aria-label="{name}, AAA"]');
              return !!r && !!r.querySelector('canvas') && !!r.querySelector('table[aria-label$=": frames"] tbody tr'); }})()""",  # noqa: E501
            f"the {name} drawn",
            30,
        )
        if kind == "queue_ladder":
            _contains(page, "Queue order not determinable", "the ladder's level bars")
    layer = world.orders["layer_1"]
    status, body = page.js(
        f"""(async () => {{ const sid = document.querySelector('[data-testid=snapshot-label] .font-mono').textContent;
          const r = await fetch(`/api/v1/audit/episodes?snapshot_id=${{sid}}&q=id:{layer}`, {{headers: {{Authorization: {json.dumps("Bearer " + aw.ADMIN_KEY)}}}}});
          return [r.status, await r.json()]; }})()"""  # noqa: E501
    )
    assert status == 200, body
    episode = body["episodes"][0]["id"]
    go(f"/explorer?episode={episode}&dtab=messages")
    page.wait(
        f"""(() => {{ const r = document.querySelector('section[aria-label="Messages of {layer[:8]}"]');
          return !!r && !!r.querySelector('canvas'); }})()""",
        "the swimlane in the drawer",
        30,
    )
    assert page.js("window.__errors") == []


def test_the_basket_exports_an_evidence_bundle(page: Page, gui: str) -> None:
    """AG23 with the real worker: the basket's finding (pinned in the first
    journey) becomes an evidence bundle, and its archive downloads."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    go("/overview")
    page.wait(
        """(() => { if (document.querySelector('section[aria-label="Export"]')) return true;
          const b = [...document.querySelectorAll('button')].find((x) => x.textContent.startsWith('Basket ('));
          if (!b) return false; b.click(); return false; })()""",
        "the basket's export panel",
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('section[aria-label="Export"] button')].find((x) => x.textContent === 'Evidence bundle');
          if (!b || b.disabled) return false; b.click(); return true; })()""",
        "Evidence bundle",
    )
    done = page.wait("document.querySelector('[data-testid=export-done]')?.textContent || null", "the exported bundle", 90)  # fmt: skip
    assert "bundle of generation" in done and "Redacted:" in done, done
    page.js(
        """(() => { HTMLAnchorElement.prototype.click = function () { window.__saved = this.download; };
          [...document.querySelectorAll('[data-testid=export-done] button')].find((x) => x.textContent === 'Download').click(); })()"""
    )
    saved = page.wait("window.__saved || null", "the archive saved")
    assert saved.endswith("-bundle.zip"), saved
    urls = page.js("performance.getEntriesByType('resource').map((e) => e.name)")
    assert all(aw.ADMIN_KEY not in u for u in urls)


def _fill(page: Page, selector: str, value: str) -> None:
    """Set a React-controlled input or textarea, as typing would."""
    page.wait(
        f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
          if (!el) return false;
          const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
          Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, {json.dumps(value)});
          el.dispatchEvent(new Event('input', {{ bubbles: true }})); return true; }})()""",
        selector,
    )


def _press(page: Page, scope: str, text: str) -> None:
    page.wait(
        f"""(() => {{ const b = [...document.querySelectorAll({json.dumps(scope + ' button')})].find((x) => x.textContent.trim().startsWith({json.dumps(text)}));
          if (!b || b.disabled) return false; b.click(); return true; }})()""",
        text,
    )


def test_a_review_case_holds_the_basket_and_logs_every_change(
    page: Page, gui: str
) -> None:
    """AG31 through the real gateway: open a case, add the basket (its
    finding by its stable reference), remove the item (DELETE: kept,
    marked), close the case (PATCH), and read the change log."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    go("/investigations")
    _fill(page, 'form[aria-label="New case"] input', "Gap review")
    _fill(
        page,
        'form[aria-label="New case"] textarea',
        "Does the gap explain the finding?",
    )
    _press(page, 'form[aria-label="New case"]', "Open case")
    page.wait(
        "new URLSearchParams(location.search).get('case')?.startsWith('c-') || null",
        "the new case",
    )
    _contains(page, "None yet: add the evidence basket", "the empty case")
    page.wait(
        """(() => { if (document.querySelector('section[aria-label="Add to case"]')) return true;
          const b = [...document.querySelectorAll('button')].find((x) => x.textContent.startsWith('Basket ('));
          if (!b) return false; b.click(); return false; })()""",
        "the basket's Add to case",
    )
    _press(page, 'section[aria-label="Add to case"]', "Add the basket")
    _contains(page, "item(s) added to the case.", "the basket added")
    page.wait("document.querySelector('table[aria-label=\"Case items\"]')?.textContent.includes('finding') || null", "the finding in the case")  # fmt: skip
    ref = page.js(
        "document.querySelector('table[aria-label=\"Case items\"] td.font-mono').textContent"
    )
    assert ref.startswith(("replay:", "forensics:")), ref
    _press(page, 'table[aria-label="Case items"]', "Remove")
    _contains(page, "removed by", "the item marked removed")
    _press(page, 'section[aria-label^="Case "] header', "Close the case")
    _contains(page, "Reopen the case", "the closed case")
    log = page.wait(
        """(() => { const t = document.querySelector('section[aria-label="Change log"]')?.textContent || '';
          return t.includes('changed the case') && t.includes('removed an item') ? t : null; })()""",
        "the change log",
    )
    assert "opened the case" in log and "added an item" in log, log


def test_the_behaviour_lane_scans_and_sweeps_with_the_real_worker(page: Page, gui: str) -> None:  # fmt: skip
    """AG32 through the real gateway and worker: the lane without a scan
    says so; a scan with the example profile shows each rule's state and
    version; a threshold sweep shows its versions side by side."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    go("/findings?lane=behaviour")
    _contains(page, 'which is not "none found"', "the lane before a scan")
    profile = (REPO / "docs/examples/detector-profiles/classroom-r2.json").read_text(encoding="utf-8")  # fmt: skip
    _fill(page, 'section[aria-label="Behaviour lane"] textarea', profile)
    _press(page, 'section[aria-label="Behaviour lane"]', "Scan")
    page.wait("document.querySelector('table[aria-label=\"Detectors\"]')?.textContent.includes('layering v1') || null", "the scan's detectors", 120)  # fmt: skip
    _contains(page, "Profile classroom-r2 1", "the profile's version")
    rows = page.js(
        "document.querySelector('table[aria-label=\"Detectors\"]').textContent"
    )
    assert "circular_ring v1" in rows and "pre_publication v1" in rows, rows
    # The workbench: the first rule, its first parameter, two values.
    _fill(page, 'section[aria-label="Threshold workbench"] input', "30000000000, 60000000000")  # fmt: skip
    _press(page, 'section[aria-label="Threshold workbench"]', "Sweep")
    table = page.wait("document.querySelector('table[aria-label=\"Sweep\"]')?.textContent || null", "the sweep's table", 120)  # fmt: skip
    assert (
        "1+window_ns=30000000000" in table and "1+window_ns=60000000000" in table
    ), table
    urls = page.js("performance.getEntriesByType('resource').map((e) => e.name)")
    assert all(aw.ADMIN_KEY not in u for u in urls)


def test_journey_10_5_debrief_the_class_session(page: Page, gui: str) -> None:
    """Design journey 10.5 with the real worker: the Overview's phases, the
    debrief of one student's page with clips, compare mode, and that page
    saved."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    go("/overview")
    page.wait("!!document.querySelector('table[aria-label=\"Activity per bin\"]')", "the Overview's strip")  # fmt: skip
    page.wait(
        f"""(() => {{ const s = document.getElementById('debrief-for');
          if (!s || ![...s.options].some((o) => o.value === {json.dumps(aw.T2)})) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
          set.call(s, {json.dumps(aw.T2)}); s.dispatchEvent(new Event('change', {{ bubbles: true }}));
          const clips = [...document.querySelectorAll('section[aria-label="Debrief"] label')].find((l) => l.textContent.includes('Teaching clips')).querySelector('input');
          if (!clips.checked) clips.click(); return true; }})()""",
        "the student's page with clips",
    )
    page.wait(
        """(() => { const b = [...document.querySelectorAll('section[aria-label="Debrief"] button')].find((x) => x.textContent === 'Run the debrief');
          if (!b || b.disabled) return false; b.click(); return true; })()""",
        "Run the debrief",
    )
    done = page.wait(
        """(() => { const d = document.querySelector('section[aria-label="Debrief"] [data-testid=export-done]');
          return d ? d.textContent : null; })()""",
        "the debrief archive",
        90,
    )
    assert "debrief of generation" in done, done
    page.js(
        """(() => { window.__saved = null; HTMLAnchorElement.prototype.click = function () { window.__saved = this.download; };
          [...document.querySelectorAll('section[aria-label="Debrief"] [data-testid=export-done] button')].find((x) => x.textContent === 'Download').click(); })()"""
    )
    saved = page.wait("window.__saved || null", "the student's page saved")
    assert saved.endswith("-debrief.zip"), saved
    go(f"/participants?compare={aw.T1},{aw.T2}")
    _contains(page, "Coverage differences", "compare mode for two students")


#: DevTools key codes for the keys a keyboard-only walk presses.
_KEYS = {"Tab": 9, "Enter": 13, "Escape": 27, "ArrowLeft": 37, "ArrowRight": 39, "ArrowDown": 40, "b": 66}  # fmt: skip


def _key(page: Page, key: str, shift: bool = False) -> None:
    """A real key press, as the keyboard sends it (not a scripted click)."""
    code = {"Enter": "Enter", "b": "KeyB"}.get(key, key)
    text = {"Enter": "\r", "b": "b"}.get(key)
    down: dict[str, Any] = {"type": "keyDown" if text else "rawKeyDown", "key": key, "code": code, "windowsVirtualKeyCode": _KEYS[key], "modifiers": 8 if shift else 0}  # fmt: skip
    if text:
        down["text"] = text
    page._call("Input.dispatchKeyEvent", down, page.session)
    page._call("Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code, "windowsVirtualKeyCode": _KEYS[key]}, page.session)  # fmt: skip


def _tab_to(page: Page, el: str, what: str, limit: int = 400) -> None:
    """Press Tab until the focused element satisfies the JS predicate *el*
    (over ``el``): the control is reachable from the keyboard."""
    test = f"(() => {{ const el = document.activeElement; return !!el && el !== document.body && ({el}); }})()"  # fmt: skip
    for _ in range(limit):
        _key(page, "Tab")
        if page.js(test):
            return
    raise AssertionError(f"{what}: not reachable with Tab in {limit} presses")


def _named(tag: str, text: str) -> str:
    return f"el.tagName === {json.dumps(tag)} && el.textContent.trim().startsWith({json.dumps(text)})"  # fmt: skip


def test_the_r1_journeys_work_from_the_keyboard_alone(page: Page, gui: str, world: World) -> None:  # fmt: skip
    """R1 checklist: every journey's controls are reached with Tab and work
    with Enter, the arrows and `b`: login, the picker, the workspaces, the
    Analyse tabs, Replay's transport and seek (10.1, 10.2), a finding's card
    pinned to the basket (10.4), a profile's tabs (10.3, 10.5), the Pivot
    (10.6) and the debrief (10.5). No scripted click anywhere."""
    page.goto(gui + "/login")
    page.wait("!!document.getElementById('api-key')", "the login form")
    _tab_to(page, "el.id === 'api-key'", "the key field")
    page._call("Input.insertText", {"text": aw.ADMIN_KEY}, page.session)
    _key(page, "Enter")
    page.wait("location.pathname === '/overview'", "the Overview")
    _tab_to(page, "el.id === 'collection'", "the collection picker")
    for _ in range(10):
        if page.js("document.getElementById('collection').value === 'world'"):
            break
        _key(page, "ArrowDown")
    _contains(page, "Historical snapshot", "the pinned snapshot", 60)
    page.wait("!!document.querySelector('section[aria-label=\"Debrief\"] button')", "the debrief panel")  # fmt: skip
    _tab_to(page, "!!el.closest('section[aria-label=\"Debrief\"]') && el.tagName === 'BUTTON'", "the debrief's button")  # fmt: skip

    # 10.2: Market, its Analyse tabs, then Replay.
    _tab_to(page, "!!el.closest('nav[aria-label=Workspaces]') && " + _named("A", "Market"), "Market")  # fmt: skip
    _key(page, "Enter")
    page.wait("location.pathname === '/market'", "Market")
    page.wait("!!document.querySelector('[role=tablist][aria-label=Analyse]')", "the Analyse tabs")  # fmt: skip
    _tab_to(page, "el.getAttribute('role') === 'tab' && !!el.closest('[aria-label=Analyse]')", "the Analyse tabs")  # fmt: skip
    first = page.js("document.activeElement.textContent")
    _key(page, "ArrowRight")
    page.wait(f"document.activeElement.getAttribute('aria-selected') === 'true' && document.activeElement.textContent !== {json.dumps(first)}", "the next Analyse tab")  # fmt: skip
    _key(page, "Tab", shift=True)
    for _ in range(40):  # back up to the mode buttons
        if page.js(f"(() => {{ const el = document.activeElement; return {_named('BUTTON', 'Replay')}; }})()"):  # fmt: skip
            break
        _key(page, "Tab", shift=True)
    _key(page, "Enter")
    page.wait("new URLSearchParams(location.search).get('mode') === 'replay'", "Replay mode")  # fmt: skip
    page.wait("!!document.querySelector('[role=toolbar][aria-label=\"Replay transport\"]')", "the transport bar")  # fmt: skip
    page.wait("!!document.querySelector('table[aria-label=Records] tbody tr')", "the records")  # fmt: skip
    _tab_to(page, "el.getAttribute('role') === 'toolbar'", "the transport bar")
    before = page.js("location.search")
    _key(page, "ArrowRight")
    page.wait(f"location.search !== {json.dumps(before)}", "the cursor stepped by the arrow")  # fmt: skip

    # 10.1: seek an order by id.
    order = world.orders["gtc_bid"]
    _tab_to(page, "el.id === 'replay-seek'", "the seek field")
    page._call("Input.insertText", {"text": order}, page.session)
    _key(page, "Enter")
    page.wait(f"new URLSearchParams(location.search).get('order') === {json.dumps(order)}", "the order under the cursor")  # fmt: skip

    # 10.4: a finding's card, pinned with `b`.
    _tab_to(page, "!!el.closest('nav[aria-label=Workspaces]') && " + _named("A", "Findings"), "Findings")  # fmt: skip
    _key(page, "Enter")
    page.wait("!!document.querySelector('table[aria-label=Findings] tbody button')", "the findings")  # fmt: skip
    _tab_to(page, "el.tagName === 'BUTTON' && !!el.closest('table[aria-label=Findings] tbody')", "a finding")  # fmt: skip
    _key(page, "Enter")
    page.wait("!!document.querySelector('[role=dialog][aria-label=\"Evidence card\"]')", "the evidence card")  # fmt: skip
    count = page.js("document.body.innerText.match(/Basket \\((\\d+)\\)/)[1]")
    page.wait("document.querySelector('[role=dialog][aria-label=\"Evidence card\"]').innerText.length > 50", "the card's content")  # fmt: skip
    _key(page, "b")
    page.wait(f"document.body.innerText.match(/Basket \\((\\d+)\\)/)[1] !== {json.dumps(count)}", "the card pinned by `b`")  # fmt: skip

    # 10.3 and 10.5: a gateway's profile and its tabs.
    _tab_to(page, "!!el.closest('nav[aria-label=Workspaces]') && " + _named("A", "Participants"), "Participants")  # fmt: skip
    _key(page, "Enter")
    page.wait("!!document.querySelector('table[aria-label=Participants] a')", "the participants")  # fmt: skip
    _tab_to(page, "el.tagName === 'A' && !!el.closest('table[aria-label=Participants]')", "a gateway")  # fmt: skip
    _key(page, "Enter")
    page.wait("location.pathname.startsWith('/participants/')", "the profile")
    page.wait("!!document.querySelector('[role=tablist][aria-label=Profile]')", "the profile tabs")  # fmt: skip
    _tab_to(page, "el.getAttribute('role') === 'tab' && !!el.closest('[aria-label=Profile]')", "the profile tabs")  # fmt: skip
    tab = page.js("location.search")
    _key(page, "ArrowRight")
    page.wait(f"location.search !== {json.dumps(tab)}", "the next profile tab")

    # 10.6: the Explorer's Pivot.
    _tab_to(page, "!!el.closest('nav[aria-label=Workspaces]') && " + _named("A", "Explorer"), "Explorer")  # fmt: skip
    _key(page, "Enter")
    page.wait("location.pathname === '/explorer'", "the Explorer")
    _tab_to(page, "el.getAttribute('role') === 'tab' && el.textContent.trim() === 'Pivot'", "the Pivot tab")  # fmt: skip
    _key(page, "Enter")
    page.wait("!!document.querySelector('table[aria-label^=Pivot], [aria-label^=Pivot]')", "the Pivot")  # fmt: skip


def _switch(page: Page, collection: str) -> None:
    """Pin another collection from the top bar and wait for its snapshot."""
    before = page.js("document.body.innerText.match(/s-[0-9a-f]{20}/)?.[0] || ''")
    page.wait(
        f"""(() => {{ const s = document.getElementById('collection');
          if (!s || ![...s.options].some((o) => o.value === {json.dumps(collection)})) return false;
          const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
          set.call(s, {json.dumps(collection)}); s.dispatchEvent(new Event('change', {{ bubbles: true }})); return true; }})()""",
        f"the collection {collection}",
    )
    page.wait(f"(() => {{ const m = document.body.innerText.match(/s-[0-9a-f]{{20}}/); return m && m[0] !== {json.dumps(before)} ? m[0] : null; }})()", f"the snapshot of {collection}")  # fmt: skip


def _choose(page: Page, selector: str, value: str) -> None:
    page.wait(
        f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
          if (!el || ![...el.options].some((o) => o.value === {json.dumps(value)})) return false;
          Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, {json.dumps(value)});
          el.dispatchEvent(new Event('change', {{ bubbles: true }})); return true; }})()""",
        f"{selector} = {value}",
    )


def _scan_from_the_lane(page: Page, go: Any) -> None:
    go("/findings?lane=behaviour")
    _contains(page, 'which is not "none found"', "the lane before a scan")
    profile = (REPO / "docs/examples/detector-profiles/classroom-r2.json").read_text(encoding="utf-8")  # fmt: skip
    _fill(page, 'section[aria-label="Behaviour lane"] textarea', profile)
    _press(page, 'section[aria-label="Behaviour lane"]', "Scan")
    page.wait("document.querySelector('table[aria-label=\"Detectors\"]')?.textContent.includes('layering v1') || null", "the scan's detectors", 120)  # fmt: skip


def test_journey_10_2_a_strange_price_spike_with_its_r2_steps(page: Page, gui: str) -> None:  # fmt: skip
    """Design §10.2 on a planted layering session: Market's Patterns shows
    the rule's candidate; its card weighs the halt explanation; the reviewer
    marks it explained (the same shape is not the same cause); Replay opens
    with context before and after."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    _switch(page, "layering")
    _scan_from_the_lane(page, go)
    go("/market?symbol=AAA&analyse=patterns")
    page.wait(
        """(() => { const a = document.querySelector('ul[aria-label="layering timeline"] a');
          if (!a) return false; a.click(); return true; })()""",
        "a layering candidate on Patterns",
        60,
    )
    page.wait("document.querySelector('[role=dialog][aria-label=\"Candidate card\"]') ? true : null", "the candidate's card", 60)  # fmt: skip
    card = page.js(
        "document.querySelector('[role=dialog][aria-label=\"Candidate card\"]').innerText"
    )
    assert "S01|AAA" in card and "A halt cancels resting interest" in card, card
    assert "not a probability" in card
    _choose(page, '[aria-label="Candidate card"] select', "explained")
    _fill(page, '[aria-label="Candidate card"] textarea', "Halt-driven cancellation: the same shape is not the same cause.")  # fmt: skip
    _press(page, '[aria-label="Candidate card"]', "Set disposition")
    page.wait("document.querySelector('ol[aria-label=\"Disposition history\"]')?.textContent.includes('Explained') || null", "the disposition")  # fmt: skip
    page.wait(
        """(() => { const a = [...document.querySelectorAll('[aria-label="Candidate card"] a')].find((x) => x.textContent.startsWith('Open in Market Replay'));
          if (!a) return false; a.click(); return true; })()""",
        "Open in Market Replay",
    )
    page.wait("document.querySelector('[role=toolbar][aria-label=\"Replay transport\"]') ? true : null", "Market Replay", 60)  # fmt: skip
    assert "mode=replay" in page.js("location.search")
    _switch(page, "world")


def test_journey_10_3_two_gateways_keep_trading_with_its_r2_steps(page: Page, gui: str) -> None:  # fmt: skip
    """Design §10.3 on a planted ring: the counterparty matrix and the flow
    ring, which lights the detector's cycle; the candidate is pinned and
    exported as a circular-ring candidate, never as proof."""

    def go(path: str) -> None:
        page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate'))")  # fmt: skip

    _switch(page, "circular_ring")
    _scan_from_the_lane(page, go)
    go("/participants/S01?tab=counterparties&symbol=BBB")
    page.wait("[...document.querySelectorAll('table')].some((t) => (t.getAttribute('aria-label') || '').startsWith('Seller')) || null", "the counterparty matrix", 60)  # fmt: skip
    note = page.wait("(() => { const t = document.querySelector('[data-testid=ring-cycles]')?.textContent || ''; return t.startsWith('Dashed red') ? t : null; })()", "the ring's cycles", 60)  # fmt: skip
    assert "circular_ring found" in note and "within 60 s" in note, note
    go("/findings?lane=behaviour")
    page.wait(
        """(() => { const b = [...document.querySelectorAll('table[aria-label="Detectors"] button')].find((x) => (x.getAttribute('aria-label') || '').startsWith('Candidate S01,S02,S03|BBB'));
          if (!b) return false; b.click(); return true; })()""",
        "the ring's candidate",
    )
    _press(page, '[aria-label="Candidate card"]', "Pin to basket")
    go("/overview")
    page.wait(
        """(() => { if (document.querySelector('section[aria-label="Export"]')) return true;
          const b = [...document.querySelectorAll('button')].find((x) => x.textContent.startsWith('Basket ('));
          if (!b) return false; b.click(); return false; })()""",
        "the basket's export panel",
    )
    exports = STORE[0] / "exports"
    before = set(exports.glob("*/*.zip")) if exports.is_dir() else set()
    _press(page, 'section[aria-label="Export"]', "Evidence bundle")
    # The panel may still show an earlier export's result: wait for this archive.
    until(
        lambda: bool(set(exports.glob("*/*.zip")) - before), "the exported bundle", 90
    )
    (archive,) = set(exports.glob("*/*.zip")) - before
    import zipfile

    with zipfile.ZipFile(archive) as z:
        summary = z.read("summary.md").decode()
    assert "circular_ring candidate" in summary and "Not a finding of misconduct" in summary, summary  # fmt: skip
    assert "wash" not in summary.lower() and "proved" not in summary
    _switch(page, "world")
