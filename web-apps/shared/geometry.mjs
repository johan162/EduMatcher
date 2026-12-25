// Checks in headless Chrome that the top bar is the same in every built application.
//
//   node web-apps/shared/geometry.mjs [--shots DIR]
//
// Needs `npm run build` in each application and Chrome (CHROME, default
// google-chrome). The API answers come from the stub below, so no exchange is
// needed. The session and connection texts are replaced by the longest ones,
// because the bar has to hold those too.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { dirname, extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const APPS = {
  trader: { title: "MarketSim Trader", login: true },
  terminal: { title: "MarketSim Terminal" },
  book: { title: "MarketSim Order Book" },
  dash: { title: "MarketSim Dashboard" },
  log: { title: "MarketSim Logs" },
  config: { title: "MarketSim Config Builder" },
  clearing: { title: "MarketSim Clearing", login: true },
  audit: { title: "MarketSim Audit", login: true },
};
const WIDTHS = [1024, 1280, 1440, 1920];
const shots = process.argv.includes("--shots") ? process.argv[process.argv.indexOf("--shots") + 1] : null;
if (shots) mkdirSync(shots, { recursive: true });

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml" };
const SESSION = {
  state: "CLOSING_AUCTION",
  state_since: new Date().toISOString(),
  sessions_enabled: true,
  next: { state: "OPENING_AUCTION", at: new Date(Date.now() + 36_000_000).toISOString() },
  last_trade_id: null,
  time_scale: 1,
  session_timezone: "Europe/Stockholm",
  session_date: "2026-01-02",
};
const API = {
  "/api/v1/status": { gateway_id: "OPERATIONS01", gateway_role: "ADMIN", gateway_count: 1 },
  "/api/v1/session": SESSION,
  "/api/v1/bootstrap/admin": {
    ts: SESSION.state_since,
    incomplete: [],
    gateway_id: "OPERATIONS01",
    gateway_role: "ADMIN",
    session_timezone: "Europe/Stockholm",
    reference: { symbols: [], levels: [], schedule: null, indexes: [], risk_controls: null },
    session: SESSION,
    gateways: [],
    halts: [],
    active_order_counts: {},
    monitor_last_seq: {},
    capabilities: { sessions_enabled: true, stats_db_available: false, audit_db_available: false, index_available: false },
  },
};

function serve(app) {
  const dist = join(here, "..", `${app}-gui`, "apps/web/dist");
  if (!existsSync(join(dist, "index.html"))) throw new Error(`${app}-gui is not built`);
  const server = createServer((req, res) => {
    const path = new URL(req.url, "http://x").pathname;
    if (path.startsWith("/api/")) {
      const body = API[path];
      res.writeHead(body ? 200 : 503, { "content-type": "application/json" });
      res.end(JSON.stringify(body ?? { detail: { code: "UNAVAILABLE", message: "stub" } }));
      return;
    }
    const file = extname(path) ? join(dist, path) : join(dist, "index.html");
    if (!existsSync(file)) return void res.writeHead(404).end();
    res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" });
    res.end(readFileSync(file));
  });
  return new Promise((done) => server.listen(0, "127.0.0.1", () => done(server)));
}

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

/** A tab, driven over the DevTools protocol. */
async function openTab(debug) {
  const target = await (await fetch(`${debug}/json/new?about:blank`, { method: "PUT" })).json();
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((done) => (socket.onopen = done));
  const waiting = new Map();
  let id = 0;
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    waiting.get(message.id)?.(message.result ?? {});
    waiting.delete(message.id);
  };
  const send = (method, params = {}) =>
    new Promise((done) => {
      waiting.set(++id, done);
      socket.send(JSON.stringify({ id, method, params }));
    });
  const run = async (expression) =>
    (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
  const until = async (expression, what) => {
    for (let i = 0; i < 100; i++) {
      if (await run(`!!(${expression})`)) return;
      await sleep(100);
    }
    throw new Error(`timed out waiting for ${what}: ${await run("document.body.innerText.slice(0, 200)")}`);
  };
  await send("Page.enable");
  return { send, run, until, close: () => fetch(`${debug}/json/close/${target.id}`).then(() => socket.close()) };
}

const LOGIN = `(() => {
  const input = document.querySelector("#api-key");
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "key");
  input.dispatchEvent(new Event("input", { bubbles: true }));
  setTimeout(() => document.querySelector("form button[type=submit]").click(), 50);
})()`;

const LONGEST = `(() => {
  const text = (el, value) => el && (el.textContent = value);
  const session = document.querySelector(".ms-session");
  if (session) {
    text(session.querySelector(".ms-phase"), "Opening Auction");
    session.querySelectorAll(".ms-drop-2").forEach((el) => el.remove());
    const next = document.createElement("span");
    next.className = "ms-next ms-drop-2";
    next.textContent = "→ Opening Auction in 10:00:00";
    session.insertBefore(next, session.lastElementChild);
  }
  text(document.querySelector(".ms-conn-word"), "RECONNECTING");
  text(document.querySelector(".ms-conn .ms-dim"), "edumatcher:8081");
})()`;

const MEASURE = `(() => {
  const bar = document.querySelector("header.ms-bar");
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, width: r.width, height: r.height };
  };
  const shown = (el) => el.getClientRects().length > 0;
  return {
    title: document.title,
    window: innerWidth,
    pageWidth: document.documentElement.scrollWidth,
    pageHeight: document.documentElement.scrollHeight - innerHeight,
    bar: box(bar),
    colour: getComputedStyle(bar).backgroundColor,
    font: getComputedStyle(bar).fontFamily,
    brand: [...bar.querySelector(".ms-brand").children].filter((el) => el.tagName !== "STYLE").map((el) => ({ text: el.textContent, ...box(el) })),
    groups: [...bar.children].map((el) => ({ name: el.className, ...box(el) })),
    slot: ((el) => el && { needs: el.scrollWidth, has: el.clientWidth })(bar.querySelector(".ms-session-slot")),
    icons: [...bar.querySelectorAll(".ms-icon")].map((el) => ({ name: el.getAttribute("aria-label"), ...box(el) })),
    parts: [...bar.querySelectorAll(".ms-right > *, .ms-context > *")].filter(shown).map((el) => ({ name: el.getAttribute("aria-label") ?? el.className, ...box(el) })),
  };
})()`;

const problems = [];
const near = (a, b) => Math.abs(a - b) < 0.6;

function check(where, m, app, reference, factor) {
  const expect = (ok, text) => ok || problems.push(`${where}: ${text}`);
  expect(m.title === APPS[app].title, `title is "${m.title}"`);
  expect(near(m.bar.height, 48 * factor), `the bar is ${m.bar.height} px high`);
  expect(m.pageWidth <= m.window, `the page is ${m.pageWidth} px wide`);
  expect(m.pageHeight <= 1, `the page is ${m.pageHeight} px higher than the window`);
  expect(m.colour === reference.colour, `the bar is ${m.colour}, not ${reference.colour}`);
  expect(m.font === reference.font, "another font");
  const logout = m.icons.find((icon) => icon.name === "Log out");
  expect(!APPS[app].login || (logout && logout.right <= m.window), "no log-out button in the window");
  if (factor !== 1) return;
  for (const i of [0, 1, 2]) expect(near(m.brand[i].left, reference.brand[i].left), `${m.brand[i].text} is at ${m.brand[i].left}`);
  for (const icon of m.icons) {
    expect(near(icon.width, 28) && near(icon.height, 28), `${icon.name} is ${icon.width} x ${icon.height}`);
    expect(near(icon.top, 9.5) || near(icon.top, 10), `${icon.name} is at height ${icon.top}`);
  }
  for (const part of m.parts) expect(part.height <= 34, `${part.name} is ${part.height} px high: it wraps`);
  m.groups.forEach((group, i) => {
    expect(group.right <= m.window + 0.5, `${group.name} ends at ${group.right}`);
    expect(i === 0 || group.left >= m.groups[i - 1].right, `${group.name} overlaps ${m.groups[i - 1]?.name}`);
  });
  expect(!m.slot || m.slot.needs <= m.slot.has + 1, `the session needs ${m.slot?.needs} px and has ${m.slot?.has}`);
}

const profile = mkdtempSync(join(tmpdir(), "shell-geometry-"));
const chrome = spawn(
  process.env.CHROME ?? "google-chrome",
  ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "--no-sandbox", "--hide-scrollbars", "about:blank"],
  { stdio: ["ignore", "ignore", "pipe"] },
);
try {
  const debug = await new Promise((done, fail) => {
    chrome.on("error", fail);
    chrome.stderr.on("data", (data) => {
      const match = /ws:\/\/([^/]+)\//.exec(String(data));
      if (match) done(`http://${match[1]}`);
    });
  });
  const references = {};
  for (const app of Object.keys(APPS)) {
    const server = await serve(app);
    for (const theme of ["dark", "light"]) {
      const tab = await openTab(debug);
      const size = (width) =>
        tab.send("Emulation.setDeviceMetricsOverride", { width, height: 700, deviceScaleFactor: 1, mobile: false });
      await size(1440);
      await tab.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: theme }] });
      await tab.send("Page.navigate", { url: `http://127.0.0.1:${server.address().port}/` });
      if (APPS[app].login) {
        await tab.until(`document.querySelector("#api-key")`, `${app}'s login page`);
        if (shots) await picture(tab, `${app}-login-${theme}`, 1440, 700);
        await tab.run(LOGIN);
      }
      await tab.until(`document.querySelector("header.ms-bar")`, `${app}'s top bar`);
      await sleep(400);
      for (const width of WIDTHS) {
        await size(width);
        await sleep(150);
        await tab.run(LONGEST);
        const m = await tab.run(MEASURE);
        references[theme] ??= m;
        check(`${app} ${theme} ${width}`, m, app, references[theme], 1);
        if (shots) await picture(tab, `${app}-${theme}-${width}`, width, width === 1440 ? 700 : 48);
      }
      // The largest size setting: the bar and the page still fit the window.
      await tab.run(`localStorage.setItem("marketsim-size", "XL")`);
      if (!APPS[app].login) {
        await tab.send("Page.reload");
        await sleep(300);
        await tab.until(`document.querySelector("header.ms-bar")`, `${app}'s top bar`);
        await sleep(300);
        check(`${app} ${theme} 1920 XL`, await tab.run(MEASURE), app, references[theme], 1.55);
      }
      await tab.run(`localStorage.clear()`);
      await tab.close();
    }
    server.close();
  }
} finally {
  chrome.kill();
  await new Promise((done) => chrome.on("exit", done));
  // Chrome's child processes can still write here for a moment after it exits.
  // A directory left behind in the temp folder is not a reason to fail.
  for (let attempt = 0; attempt < 10 && existsSync(profile); attempt++) {
    try {
      rmSync(profile, { recursive: true, force: true });
    } catch {
      await sleep(200);
    }
  }
}

async function picture(tab, name, width, height) {
  const { data } = await tab.send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width, height, scale: 1 } });
  writeFileSync(join(shots, `${name}.png`), Buffer.from(data, "base64"));
}

if (problems.length > 0) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`top bar: the same in all ${Object.keys(APPS).length} applications`);
