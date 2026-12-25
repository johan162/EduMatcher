"""Screenshots of the Audit GUI's major workflows, for the operator guide.

    poetry run python tools/audit_gui_screenshots.py [--out docs/assets/audit-gui] [--no-build]

It records three collections: the test world (a recorder gap and a
`pm-sim-forensics` report, for the banner and Integrity), and two labelled
scenario sessions of `pm-sim-scenarios` (a planted layering episode and a
planted circular ring). It starts the real API gateway and audit worker over
them, serves the production build of the GUI, and sets up the review state
through the API: a scan with the example profile, a disposition, a case. It
then opens each workflow in headless Chrome (1440 x 900, reduced motion, so
charts and the flow ring show their static final state) and saves a PNG.

Every picture is of recorded evidence: nothing is staged in the browser.
It needs Chrome (or Chromium) and web-apps/audit-gui/node_modules.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
# First: the test suite's conftest points EDUMATCHER_DATA_DIR at a scratch
# directory before anything imports edumatcher, so nothing here writes to
# the repository's or the installation's data directory.
from tests.conftest import free_ports  # noqa: E402  isort: skip
from tests import audit_gui_world as aw  # noqa: E402
from tests.test_monitor_e2e import CHROME, Page, until  # noqa: E402

GUI = REPO / "web-apps" / "audit-gui"
PROFILE = REPO / "docs" / "examples" / "detector-profiles" / "classroom-r2.json"
WIDTH, HEIGHT = 1440, 900


class Api:
    """The gateway's audit routes, with the ADMIN key."""

    def __init__(self, base: str) -> None:
        self.base = base + "/api/v1/audit"

    def call(self, method: str, path: str, body: Any = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {aw.ADMIN_KEY}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            return {"_status": exc.code, **json.loads(exc.read() or b"{}")}

    def job(self, kind: str, sid: str, options: dict[str, Any]) -> dict[str, Any]:
        job = self.call("POST", "/jobs", {"kind": kind, "snapshot_id": sid, "options": options})  # fmt: skip
        until(lambda: self.call("GET", f"/jobs/{job['job_id']}")["state"] not in ("queued", "running"), f"the {kind} job", 600)  # fmt: skip
        done = self.call("GET", f"/jobs/{job['job_id']}")
        assert done["state"] == "succeeded", done
        return dict(done)

    def pin(self, collection: str) -> str:
        sid = str(self.call("POST", "/snapshots", {"collection_id": collection})["snapshot_id"])  # fmt: skip
        until(lambda: "_status" not in self.call("GET", f"/summary?snapshot_id={sid}"), f"{collection} prepared", 600)  # fmt: skip
        return sid


def _serve(gateway: str, build: bool) -> tuple[subprocess.Popen[bytes], str]:
    if build:
        subprocess.run(["npm", "run", "build", "--workspace", "@edumatcher/audit-web"], cwd=GUI, check=True, capture_output=True)  # fmt: skip
    (port,) = free_ports(1)
    env = {**os.environ, "HOST": "127.0.0.1", "PORT": str(port), "API_PROXY_TARGET": gateway, "STATIC_DIR": str(GUI / "apps" / "web" / "dist")}  # fmt: skip
    proc = subprocess.Popen([str(GUI / "node_modules" / ".bin" / "tsx"), "apps/serve/serve.ts"], cwd=GUI, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    url = f"http://127.0.0.1:{port}"

    def up() -> bool:
        try:
            with urllib.request.urlopen(url + "/", timeout=2) as r:
                return bool(r.status == 200)
        except OSError:
            return False

    until(up, "the GUI server", 30)
    return proc, url


#: The books' LaTeX build sizes a PNG by its DPI: at 300 DPI a 1440-pixel
#: screenshot is 4.8 in wide, inside the A4 and B5 text widths. Without it
#: LaTeX assumes 72 DPI and the picture runs off the page.
DPI = 300


def _save(png: bytes, path: Path) -> None:
    import io

    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        image.save(path, dpi=(DPI, DPI), optimize=True)


class Shots:
    """The browser, and where its pictures go."""

    def __init__(self, page: Page, out: Path) -> None:
        self.page = page
        self.out = out
        page._call("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": 1, "mobile": False}, page.session)  # fmt: skip
        page._call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}, {"name": "prefers-color-scheme", "value": "dark"}]}, page.session)  # fmt: skip

    def go(self, path: str) -> None:
        """Navigate inside the app (a reload would forget the key)."""
        self.page.js(f"history.pushState({{}}, '', {json.dumps(path)}); dispatchEvent(new PopStateEvent('popstate')); window.scrollTo(0, 0)")  # fmt: skip

    def wait(self, expression: str, what: str, timeout: float = 60) -> Any:
        return self.page.wait(expression, what, timeout)

    def present(self, selector: str, timeout: float = 60) -> None:
        self.wait(f"document.querySelector({json.dumps(selector)}) ? true : null", selector, timeout)  # fmt: skip

    def settle(self) -> None:
        self.wait("document.querySelector('[aria-busy=true]') ? null : true", "the page to finish loading")  # fmt: skip
        time.sleep(1.5)  # charts draw after their data

    def shot(self, name: str, selector: str | None = None, pad: int = 8) -> None:
        """The window, or the element *selector* (scrolled into view)."""
        self.settle()
        params: dict[str, Any] = {"format": "png"}
        if selector is not None:
            rect = self.page.js(
                f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
                  el.scrollIntoView({{ block: 'start' }}); const r = el.getBoundingClientRect();
                  return {{ x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height }}; }})()"""
            )
            time.sleep(0.5)
            params.update(captureBeyondViewport=True, clip={"x": max(rect["x"] - pad, 0), "y": max(rect["y"] - pad, 0), "width": rect["w"] + 2 * pad, "height": rect["h"] + 2 * pad, "scale": 1})  # fmt: skip
        data = self.page._call("Page.captureScreenshot", params, self.page.session)["data"]  # fmt: skip
        _save(base64.b64decode(data), self.out / f"{name}.png")
        print(f"  {name}.png", flush=True)

    def fill(self, selector: str, value: str) -> None:
        self.wait(
            f"""(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false;
              const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : el instanceof HTMLSelectElement ? HTMLSelectElement : HTMLInputElement;
              Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, {json.dumps(value)});
              el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? 'change' : 'input', {{ bubbles: true }})); return true; }})()""",
            selector,
        )

    def press(self, scope: str, text: str) -> None:
        self.wait(
            f"""(() => {{ const b = [...document.querySelectorAll({json.dumps(scope + ' button')})].find((x) => x.textContent.trim().startsWith({json.dumps(text)}));
              if (!b || b.disabled) return false; b.click(); return true; }})()""",
            text,
        )

    def height(self, px: int) -> None:
        self.page._call("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": px, "deviceScaleFactor": 1, "mobile": False}, self.page.session)  # fmt: skip

    def fold_banner(self) -> None:
        """Fold the evidence banner to its one line (it stays open while a check has failed)."""
        self.page.js("[...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Hide details')?.click()")  # fmt: skip
        time.sleep(0.3)

    def switch(self, collection: str) -> None:
        self.present(f"#collection option[value='{collection}']")
        self.fill("#collection", collection)
        self.wait(f"(() => {{ const s = document.getElementById('collection'); return s && s.value === {json.dumps(collection)} && document.body.innerText.includes('Historical snapshot') ? true : null; }})()", f"the snapshot of {collection}")  # fmt: skip
        time.sleep(1.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=REPO / "docs" / "assets" / "audit-gui"
    )
    parser.add_argument(
        "--no-build", action="store_true", help="Serve the existing build"
    )
    args = parser.parse_args(argv)
    if CHROME is None:
        raise SystemExit("no Chrome or Chromium found")
    args.out.mkdir(parents=True, exist_ok=True)

    import uvicorn

    from edumatcher.audit.service.session import AuditService, WorkerLauncher
    from edumatcher.audit.service.snapshot import AuditCollection
    from edumatcher.sim_scenarios import corpus
    from edumatcher.sim_scenarios import labels as scenario_labels

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        print("recording the collections", flush=True)
        world = aw.build(root / "world", gap=True, forensics_report=True)
        sessions = {name: corpus.record(name, root / name, minutes=10, seed=0) for name in ("layering", "circular_ring")}  # fmt: skip
        app = aw.make_audit_app(world)
        service = app.state.audit
        launcher = WorkerLauncher(service.store)
        app.state.audit = AuditService([*service.collections.values(), *(AuditCollection(n, p) for n, p in sessions.items())], service.store, launcher)  # fmt: skip
        (port,) = free_ports(1)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", log_level="warning"))  # fmt: skip
        threading.Thread(target=server.run, daemon=True).start()
        until(lambda: server.started, "the API gateway", 20)
        gateway = f"http://127.0.0.1:{port}"
        proc, gui = _serve(gateway, not args.no_build)
        page = Page(CHROME, root / "chrome")
        try:
            api = Api(gateway)
            print("setting up the review state", flush=True)
            sids = {c: api.pin(c) for c in ("world", "layering", "circular_ring")}
            profile = json.loads(PROFILE.read_text(encoding="utf-8"))
            for c in ("layering", "circular_ring"):
                api.job("scan", sids[c], {"profile": profile})
            sid = sids["layering"]
            label = scenario_labels.read(sessions["layering"] / scenario_labels.FILE).labels[0]  # fmt: skip
            lane = api.call("GET", f"/behaviour?snapshot_id={sid}")
            layering = next(d for d in lane["detectors"] if d["detector"]["id"] == "layering")["candidates"][0]  # fmt: skip
            api.call("POST", "/dispositions", {"snapshot_id": sid, "subject": {"kind": "candidate", "ref": layering["ref"]}, "state": "in_review", "reason": "Four levels cancelled within seconds of the opposite-side fills; checking for a halt first."})  # fmt: skip
            case = api.call("POST", "/cases", {"title": "Layering on AAA", "question": "Did S01 layer the bid to sell into it?"})  # fmt: skip
            cid = case["case_id"]
            api.call("POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "candidate", "ref": layering["ref"]})  # fmt: skip
            api.call("POST", f"/cases/{cid}/items", {"snapshot_id": sid, "kind": "gateway", "ref": "S01"})  # fmt: skip
            api.call("POST", f"/cases/{cid}/notes", {"body": "No halt in the window; the cancellations are S01's own."})  # fmt: skip
            pad = 60_000_000_000
            frm, to = label.from_ns - pad, label.to_ns + pad
            lifelines = api.call("GET", f"/market/AAA/lifelines?snapshot_id={sid}&from={frm}&to={to}")["lifelines"]  # fmt: skip
            order = next(x for x in lifelines if x["gateway"] == "S01")
            episode = api.call("GET", f"/episodes?snapshot_id={sid}&q=kind:order%20gateway:S01&from={frm}&to={to}&limit=5")["episodes"][0]["id"]  # fmt: skip

            s = Shots(page, args.out)
            print("taking the screenshots", flush=True)
            page.goto(gui + "/login")
            s.present("#api-key")
            s.shot("login", "form", pad=24)
            s.fill("#api-key", aw.ADMIN_KEY)
            s.press("", "Connect")
            s.wait("location.pathname === '/overview' || null", "the Overview")
            s.switch("layering")

            s.go("/overview")
            s.present("section[aria-label='Debrief']")
            s.shot("overview")
            s.fold_banner()

            s.go(f"/market?symbol=AAA&from={frm}&to={to}")
            s.present("[role=img] canvas")
            s.shot("market-canvas")
            s.go(f"/market?symbol=AAA&from={frm}&to={to}&order={order['order_id']}&run={order['run']}")  # fmt: skip
            s.present("[role=dialog][aria-label^='Order ']")
            s.shot("order-drawer")
            s.go("/market?symbol=AAA&analyse=patterns")
            s.present("section[aria-label='Patterns']")
            s.shot("market-patterns", "section[aria-label='Analyse']")

            mid = (label.from_ns + label.to_ns) // 2
            s.height(1700)
            s.go(f"/market?symbol=AAA&mode=replay&from={frm}&to={to}&at={mid}")
            s.present("[role=toolbar][aria-label='Replay transport']")
            s.present("table[aria-label='Records']")
            s.shot("market-replay")
            frames = api.call("GET", f"/frames?snapshot_id={sid}&kind=layering&symbol=AAA&gateway=S01&from={frm}&to={to}")["frames"]  # fmt: skip
            # The frame where S01 rests the most orders: the layer, before it is pulled.
            peak = max(range(len(frames)), key=lambda i: len((frames[i].get("state") or {}).get("mine") or []))  # fmt: skip
            # In Replay the illustration follows the Replay cursor: put it on that frame.
            s.go(f"/market?symbol=AAA&mode=replay&from={frm}&to={to}&at={frames[peak]['t_ns']}&ill=layering&igw=S01")  # fmt: skip
            s.present("[role=toolbar][aria-label='Replay transport']")
            # Static is the final state; Animated follows the Replay cursor.
            s.present("section[aria-label='Layering, AAA']")
            s.press("section[aria-label='Layering, AAA']", "Animated")
            s.shot("replay-layering", "section[aria-label='Layering, AAA']")
            s.height(HEIGHT)

            s.go("/findings?lane=behaviour")
            s.present("table[aria-label='Detectors']")
            s.shot("behaviour-lane")
            s.go(f"/findings?lane=behaviour&candidate={layering['ref']}")
            s.present("[role=dialog][aria-label='Candidate card']")
            s.shot("candidate-card")
            s.press("[aria-label='Candidate card']", "Pin to basket")
            s.go("/findings?lane=behaviour")
            s.present("section[aria-label='Threshold workbench']")

            s.fill("section[aria-label='Threshold workbench'] select", "layering")
            s.page.js(
                """(() => { const sel = document.querySelectorAll("section[aria-label='Threshold workbench'] select")[1];
              Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(sel, 'min_levels');
              sel.dispatchEvent(new Event('change', { bubbles: true })); })()"""
            )
            s.fill("section[aria-label='Threshold workbench'] input", "2, 3, 4, 5")
            s.page.js(
                f"""(() => {{ const el = document.querySelectorAll("section[aria-label='Threshold workbench'] input")[1];
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, {json.dumps(sids['circular_ring'])});
              el.dispatchEvent(new Event('input', {{ bubbles: true }})); }})()"""
            )
            s.press("section[aria-label='Threshold workbench']", "Sweep")
            s.present("table[aria-label='Sweep']", 300)
            s.shot("threshold-workbench", "section[aria-label='Threshold workbench']")

            s.go(
                f"/explorer?q=kind:order%20gateway:S01&from={frm}&to={to}&episode={episode}&dtab=causality"
            )
            s.present("table[aria-label='Episodes']")
            s.shot("explorer")

            s.go(f"/investigations?case={cid}")
            s.present("table[aria-label='Case items']")
            s.shot("investigations")

            s.go("/overview")
            s.wait(
                """(() => { if (document.querySelector('aside[aria-label="Evidence basket"]')) return true;
                  const b = [...document.querySelectorAll('button')].find((x) => x.textContent.startsWith('Basket ('));
                  if (b) b.click(); return null; })()""",
                "the evidence basket",
            )
            s.shot("evidence-basket")
            s.page.js("""[...document.querySelectorAll('button')].find((x) => x.getAttribute('aria-label') === 'Close the basket')?.click()""")  # fmt: skip

            s.switch("circular_ring")
            s.go("/participants/S01?tab=counterparties&symbol=BBB")
            s.wait("(document.querySelector('[data-testid=ring-cycles]')?.textContent || '').startsWith('Dashed red') || null", "the ring's cycles")  # fmt: skip
            s.shot("flow-ring", "section[aria-label='Flow ring, BBB']")

            s.switch("world")
            s.go("/findings?finding=0")
            s.present("[role=dialog][aria-label='Evidence card']")
            s.shot("findings-card")
            s.go("/integrity")
            s.present("section[aria-label='Integrity']")
            s.shot("integrity")
        finally:
            page.close()
            proc.terminate()
            proc.wait(timeout=10)
            server.should_exit = True
            launcher.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
