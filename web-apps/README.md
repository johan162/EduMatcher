# EduMatcher web apps

Eight independent browser applications for the EduMatcher exchange. Each is
its own npm workspace with its own `package.json`, `Dockerfile`,
`docker-compose.yml`, and `Makefile`. They share one top bar, login page and
settings menu (see [The shared frame](#the-shared-frame)), and none of the Python `pm-*` processes depend on this directory existing.
It exists purely to keep eight self-contained frontend projects out of the
repository root.

| App | System name | Role | Dev port(s) | Container port |
| --- | --- | --- | --- | --- |
| [`log-gui/`](log-gui/) | `pm-log-ui` | Operator console over `pm-log-srv`'s logs — live tail, search, alerts, acks | bridge `5191`, web `8191` | `8091` |
| [`trader-gui/`](trader-gui/) | `pm-trading-ui` | Trading terminal (TRADER / MARKET_MAKER / ADMIN personas) against `pm-api-gwy` | web `8193` | `8093` |
| [`terminal-gui/`](terminal-gui/) | `pm-terminal-ui` | Read-only, credential-free market display ("TapeDeck") | bridge `5190`, web `8190` | `8090` |
| [`config-gui/`](config-gui/) | `pm-config-ui` | Browser builder for authored `engine_config.yaml`, companion to `pm-config-gen` | server `5192`, web `8192` | `8092` |
| [`book-gui/`](book-gui/) | `pm-book-ui` | One symbol's full order book, statistics and trade tape — the web companion to `pm-viewer` | bridge `5194`, web `8194` | `8094` |
| [`dash-gui/`](dash-gui/) | `pm-dash-ui` | Operator dashboard over `pm-monitor`: process health, trading activity, participants, books, gateways and events, live and over time | bridge `5195`, web `8195` | `8095` |
| [`clearing-gui/`](clearing-gui/) | `pm-clearing-ui` | Read-only clearing client: positions, P&L, trades, close history and EOD settlement (participant self-service and ADMIN operations) against `pm-api-gwy` | web `8196` | `8096` |
| [`audit-gui/`](audit-gui/) | `pm-audit-ui` | Read-only audit workspace over recorded evidence (ADMIN keys only) against `pm-api-gwy` | web `8197` | `8097` |

"Dev port(s)" is what `make dev` binds to (backend + Vite dev server,
started together). "Container port" is what `make up` publishes on
`localhost`. The two port ranges are deliberately disjoint and follow a
shared numbering scheme: each app's container port is `809N`, its dev web
port is `819N`, and its dev backend port (where it has one) is `519N`, all
sharing the same `N`. `trader-gui`, `clearing-gui` and `audit-gui` have no
dev-mode backend process — their `apps/serve/` server only runs in production — so
they have no `519N` port.

Node.js 22.13 or newer is required for local work (`make install`, `make dev`,
`make test`); the images build on Node 22.

Each app's own `README.md` is the full developer reference: project layout,
getting started, every environment variable, startup order, and Makefile
targets.

For the inner loop against a containerised exchange — running one app here with
hot reload while the backend runs in `deployment/docker/` — see
[The Development Loop](../docs/books/architecture-and-development/part-4-developing/020-development-workflow.md). In short:
`make up-all` there, `eval "$(make -s dev-env GUI=<app>)"`, then `make dev`
here.

## Starting all GUIs together

A `Makefile` in this directory (`config-gui` is not part of the group; it needs no backend) orchestrates `log-gui`, `terminal-gui`,
`trader-gui`, `book-gui`, `dash-gui`, `clearing-gui` and `audit-gui` as a group. The key variable is `VM_BACKEND_IP`:
set it to the IP address of the VM (or host) running the EduMatcher backend
processes, and all seven containers are pointed at that address automatically.

`book-gui` cannot start without the read-only API key, since it reads all of
its data through `pm-api-gwy`. Its `make up` finds the key in the deployed
configuration through `EDUMATCHER_DATA_DIR`, which only works when the backend
runs on this machine; with a backend in a VM, pass it along:
`make up VM_BACKEND_IP=192.168.64.10 PM_BOOK_API_KEY=key-readonly-...`.

`dash-gui` reads `pm-monitor`'s snapshot feed (`5611`) at that address, and
its history from `metrics.db` in `EDUMATCHER_DATA_DIR`, mounted read-only.
With a backend in a VM that directory is not on this machine: the dashboard is
live, but its charts have no history unless the VM's data directory is mounted
here and `EDUMATCHER_DATA_DIR` points at it.

```bash
# All seven GUIs, backend on Docker Desktop host (no VM — uses host.docker.internal):
make up

# All seven GUIs, backend running in a Multipass or other VM:
make up VM_BACKEND_IP=192.168.64.10

# Stop all seven:
make down VM_BACKEND_IP=192.168.64.10   # or just: make down

# Export once for the session and omit from every command:
export VM_BACKEND_IP=192.168.64.10
make up
make ps
make down
```

`VM_BACKEND_IP` is translated into the right per-app environment variable
before each app's compose stack starts:

| App | Env var set | Port assumed |
| --- | --- | --- |
| `log-gui` | `LOG_SRV_HOST`, `CALF_HOST` | `5601`/`5602` (LALF-PS), `5570` (CALF) |
| `terminal-gui` | `CALF_HOST`, `API_GATEWAY_URL`, `LOG_SRV_HOST` | `5570` (CALF), `8080` (REST), `5600` (LALF) |
| `trader-gui` | `API_PROXY_TARGET` | `8080` (REST/WS) |
| `clearing-gui` | `API_PROXY_TARGET` | `8080` (REST) |
| `audit-gui` | `API_PROXY_TARGET` | `8080` (REST) |
| `book-gui` | `API_GATEWAY_URL`, `CALF_HOST`, `LOG_SRV_HOST` | `8081` (REST + market-data WebSocket), `5570` (CALF), `5600` (LALF) |
| `dash-gui` | `MONITOR_HOST`, `CALF_HOST`, `LOG_SRV_HOST` | `5611` (`pm-monitor` PUB), `5570` (CALF), `5600` (LALF) |

When `VM_BACKEND_IP` is not set, each app's compose file falls back to
`host.docker.internal`, which is correct for Docker Desktop on macOS/Windows.

For day-to-day development use `deployment/docker` (`make up-all`) and the hybrid
loop instead; this Makefile suits a backend that runs elsewhere. Each app can still be driven individually from its own directory (`make up`,
`make down`, etc.). The orchestration Makefile is purely additive — it
delegates to each app's own Makefile via `$(MAKE) -C`.

Available top-level targets:

| Target | Description |
| --- | --- |
| `up` | Start all seven GUI containers |
| `down` | Stop and remove all seven |
| `restart` | `down` then `up` |
| `ps` | Show container status for all seven |
| `up-log` / `up-terminal` / `up-trader` / `up-book` / `up-dash` / `up-clearing` / `up-audit` | Start a single app |
| `down-log` / `down-terminal` / `down-trader` / `down-book` / `down-dash` / `down-clearing` / `down-audit` | Stop a single app |
| `logs-log` / `logs-terminal` / `logs-trader` / `logs-book` / `logs-dash` / `logs-clearing` / `logs-audit` | Follow a single app's container logs |

## Backend dependencies

None of these apps depend on each other, but each depends on one or more
`pm-*` processes to show live data:

| App | Requires | Optional |
| --- | --- | --- |
| `log-gui` | `pm-log-srv` (LALF-PS, `5601`/`5602`; reads its `log.db`) | `pm-log-cli` on `PATH`, for the Diagnostics view; `pm-md-gwy` (CALF, `5570`) for the top bar's session phase |
| `trader-gui` | `pm-api-gwy` (REST + WebSocket, `8080`) | — |
| `clearing-gui` | `pm-api-gwy` (REST, `8080`) with `clearing_db` set; `pm-clearing` writing that file | `eod_db` and `pm-eod`, for the settlement screens |
| `audit-gui` | `pm-api-gwy` (REST, `8080`) with an ADMIN key | — |
| `terminal-gui` | `pm-md-gwy` (CALF TCP, `5570`), `pm-api-gwy` (REST, `8080`) | `pm-log-srv` (`5600`) — falls back to stdout/file logging if unreachable |
| `book-gui` | `pm-api-gwy` (market-data WebSocket + REST, `8081`, read-only key) | `pm-stats` (for full-day statistics), `pm-md-gwy` (CALF, `5570`) for the top bar's session phase, `pm-log-srv` (`5600`) |
| `dash-gui` | `pm-monitor` (PUB, `5611`; reads its `metrics.db` read-only, and the deployed configuration for the threshold bands) | `pm-md-gwy` (CALF, `5570`) for the top bar's session phase; `pm-log-srv` (`5600`); log-gui and book-gui for the drawers' links (`LOG_GUI_URL`, `BOOK_GUI_URL`) |
| `config-gui` | — | `pm-cverifier` on `PATH`, for the "Verify" button |

## The shared frame

The top bar, the settings menu, the help panel, the login page, the theme and
size settings, the browser-tab icon and the licence-notices script have one
master in [`shared/`](shared/). Each app has an unchanged copy, because each
image is built from its app's own directory. Edit the master, never a copy:

```bash
make shell-sync       # copy the master into every app
make shell-check      # fail if a copy differs (CI runs this)
make shell-geometry   # build all eight and compare their bars in headless Chrome
```

An app fills the slots of `AppBar` it has a function for: context, session,
tools, its own settings, help, connection and identity. Anything that should
look the same everywhere belongs in `shared/shell/`.

`npm run build` also writes `dist/third-party-notices.txt`, the licences of the
app's production dependencies, which the About popup links to.

## Common shape

Every app follows the same layout:

```
<app>/
  apps/                 One or more npm workspace packages: always a `web/`
                         frontend, plus a backend package whose name varies
                         (`server/`, `bridge/`, or `serve/` — see each app's
                         own README for its actual layout)
  packages/              Shared TypeScript (types, protocol codecs, query builders)
  Dockerfile              Single-container production image
  docker-compose.yml       Compose wrapper around Dockerfile
  Makefile                 install / dev / test / build / up / down — the
                            same target names across all eight apps
```

`log-gui` and `terminal-gui` each ship a small first-party Fastify backend
(`apps/bridge/`) that talks to the Python side directly (LALF-PS or CALF
TCP) and serves the built frontend in production. `book-gui` has the same
kind of bridge, talking to `pm-api-gwy`'s market-data WebSocket and REST
history instead, and `dash-gui`'s subscribes to `pm-monitor`'s ZeroMQ PUB
socket and reads its `metrics.db` read-only. `trader-gui` has no
bridge process — its backend (`apps/serve/`) is a zero-dependency static
file server that only proxies REST/WebSocket calls through to `pm-api-gwy`;
`clearing-gui` and `audit-gui` have the same, REST only.
`config-gui` is the odd one out entirely: it has no required runtime
dependency on any `pm-*` process — its backend (`apps/server/`) only
imports, validates, and generates YAML, and its optional `verify:python`
check is the only place it shells out to the Python engine.

## Running one

From the app's own directory:

```bash
cd web-apps/<app>
make up        # container stack, or:
make dev       # local Node processes
```

See the app's own `README.md` for prerequisites, environment variables, and
the exact startup order for that app's backend dependencies.
