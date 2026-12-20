# EduMatcher v1.0.0 release notes (draft, 2026-12-19)

WP-REL10 of the v1.0 release workplan. Everything below the line is the
proposed `## [v1.0.0]` section of `CHANGELOG.md`, in its format, so it can
be pasted as it stands; `mkghrelease.sh` then turns it into the GitHub
release text. The 0.x entries stay below it (Clean-History plan D7).

Notes for editing (remove before pasting):

- **Feature content.** Everything 1.0.0 contains was released in 0.90–0.93.
  Unless an rc needs fixes, 1.0.0 adds no feature over 0.93.0; the section
  therefore describes the system, not a diff. If rc fixes land, add them
  under "🐛 Bug Fixes".
- **Stability promise.** The draft says nothing about what 1.x keeps
  compatible (wire protocols, `engine_config.yaml`, REST API v1, data
  directory). That is a decision, not a fact: add a paragraph if you want
  one.
- **rc entries.** The `## [v1.0.0rc1]` section is already in `CHANGELOG.md`
  (WP-REL10b). The reset's first release needs a `## [v1.0.0rc2]` section
  (Clean-History §4 step 2); a short one is proposed at the end.
- **Seven or eight GUIs.** The curl install ships eight web applications
  (audit-gui included), but about ten book chapters still say "seven"
  (installation, Quick Start, container walkthrough, training guide and
  others). The draft says eight.
- Fill in the date and the rc2 soak line when WP-REL12 is done.

---

## [v1.0.0] - YYYY-MM-DD

Release Type: major

### 📋 Summary
EduMatcher 1.0.0 is the first stable release of the educational exchange:
a matching engine, session scheduler, order-entry and market-data
gateways, clearing, end-of-day settlement, audit, statistics, indices,
monitoring and logging, each running as its own process, with eight
browser applications and a market simulation of AI traders. It contains
no new features over 0.93.0. What changed is how it was checked: every
runtime component was reviewed before this release, and the release
candidate ran a seven-hour soak with an engine kill.

The repository history starts again at this release. See "Repository
history" below if you have a clone.

### 📦 What 1.0 contains
- **Exchange core**: `pm-engine` (order books, matching, auctions, price
  collars, circuit breakers, kill switch, mass cancel) and `pm-scheduler`
  (session phases at configured wall-clock times)
- **Order types**: MARKET, LIMIT, STOP, STOP_LIMIT, IOC, FOK, ICEBERG,
  combo and OCO orders
- **Gateways**: ALF (text) and BALF (binary) order entry, CALF market data
  (`pm-md-gwy`), RALF post-trade dissemination, DC drop copy, and the REST
  and WebSocket API v1 (`pm-api-gwy`)
- **Post-trade**: `pm-clearing`, `pm-eod` (daily mark-to-market settlement
  in a fictional currency, a statement per trader, audit archive and
  housekeeping), `pm-audit` with compressed day parts and verified day
  archives, `pm-audit-replay`, `pm-stats` and `pm-index`
- **Operations**: `pm-monitor` health judgement, `pm-log-srv` central log,
  `pm-admin`/`pm-opctl-cli` operator commands, intraday new symbols and
  IPOs (`pm-new-symbol`, `pm-ipo`)
- **Configuration**: one `engine_config.yaml` as reference data, with
  `include:` files, `pm-config-gen`, `pm-cverifier`, `pm-config-deploy` and
  the config builder web application
- **Simulation**: `pm-market-sim` (seeded true values), `pm-ai-swarm` (up to
  300 AI traders), `pm-mm-bot`, `pm-news` headlines and scenarios, and
  `pm-sim-forensics` to check a finished run
- **Web applications**: Trader, Trading terminal, Order book, Operator
  dashboard, Log viewer, Config builder, Clearing and Audit
- **Documentation**: Quick Start, Participant guide, the three Operator
  guides (setup, market, gateways and recovery), IPO Valuation guide,
  Protocols and Clients, Reference Manual, Training guide, AI Traders and
  Market Simulation, Architecture and Development, and the Exchange
  Introduction book

### 🖥 Supported deployment
- **Containers, one command** (recommended): the curl installer with
  Podman or Docker and the published images on GHCR. `--sim` starts the
  AI-trader simulation (100 traders by default, up to 300 in steps of 50)
- **Containers from the source checkout**: `make up-all`
- **Multipass VM**: the runtime in a VM, no containers on the host
- **pipx**: the `pm-*` commands with Python 3.14, optionally with the web
  applications as containers next to them
- **Poetry checkout**: for development and the test suite

The installation listens on `127.0.0.1` only unless you open it. Only the
REST API gateway checks a secret. The engine's ports are internal and must
never be reachable from outside the host: the engine trusts every message
on its inbound socket (operator guide, "Network exposure and trust"). Python
3.14 is required for the Python package.

### ✅ How 1.0 was checked
- Component reviews of the engine, messaging, audit and audit replay,
  stats, end of day, clearing, index, scheduler, monitor, log server,
  market-maker bot, configuration tools and loading, every gateway, the
  ALF console, shared models, operator commands, new symbols, the AI
  simulation, and the dashboard and config-builder web applications. Their
  findings were fixed test-first, or are listed under "Planned for 1.x"
- Inbound messages refuse fractional quantities, off-grid price filters and
  fractional tick counts instead of rounding them (fixed in 0.92.0)
- Overnight soaks of the whole exchange with the AI-trader swarm across
  midnight, engine and market-sim restarts: 53 of 53 checks from wp24 to
  wp27
- The 1.0.0rc2 image: a seven-hour soak with an engine kill, the full
  documentation and PDF build, and the Quick Start on the TestPyPI package
  (RESULT)

### 🔀 Repository history
- The git history was reset to a single root commit after 1.0.0rc1, and
  1.0.0rc2 was the first release of the new history. All earlier tags and
  GitHub releases were removed. A clone made before the
  reset must be deleted and cloned again: pulling into it merges the old
  history back
- Releases now merge `develop` into `main` with a merge commit, and
  `develop` is fast-forwarded to it, so both branches are the same commit
  after every release. `git log --first-parent main` lists the releases
- The 0.x packages on PyPI and TestPyPI and the 0.x images on GHCR remain
  available. The 0.x entries in this changelog are kept as history

### ⚠️ Known limitations
The Reference Manual's "Known Limitations" chapter lists the design
boundaries, among them: combo orders carry leg risk (no atomic combo book),
no implied orders, one single-threaded engine per data directory with no
failover, a bus that drops messages for a slow subscriber (sequence
numbers show the gap), no authentication or encryption on the internal
bus, gross P&L without fees, and the BALF 1.0.0 feature limits.

### 🔭 Planned for 1.x
- The engine's position and orders queries carry no requester, so any
  client that can reach the engine's inbound socket can read any participant's
  orders and positions (L039; documented for 1.0, fixed in 1.x)
- Splits and dividends adjust the index only, not the traded price
  (L020, corporate actions)
- A symbol that starts without a reference price has no static collar
  until the next engine start (L041)
- The compiled configuration artifact holds the REST API keys in
  plaintext; it is written with the sources' file mode (L046)
- A refused `gateway_connect` for an unknown id leaves a small session
  record behind (L031)
- Three API gateway instances starting at once can fail on the shared
  audit job store with `database is locked` (L048)
- Reviews of the remaining web applications (book, log, clearing, trader,
  terminal) and of the tools (sim forensics, valuation, msgen and help,
  client tools, log CLI)
- AI-trader tuning: informed trader presets do not yet earn their edge in
  the simulation

---

Proposed rc2 section for Clean-History §4 step 2:

```markdown
## [v1.0.0rc2] - YYYY-MM-DD

Release Type: major

### 📋 Summary
Second release candidate for 1.0.0 and the first release of the new
repository history: the code of 1.0.0rc1 on a single root commit. It is
published to TestPyPI and as images without the `latest` tag, for the
1.0.0 release gate.
```
