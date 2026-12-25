## [v1.0.1] - unreleased

Release Type: patch

### 📋 Summary
One top bar for all eight web applications, a tested upgrade from 1.0.0, the
attribution the chart library's licence asks for, and fixes in the trading terminal. 
3:rd party library dependencies for web-apps upgraded to the latest-within-major-versions.

### 🚀 Improvements
- The eight web applications share one top bar, settings menu, help panel and login page (L058). The bar has the same height, order and colours everywhere and fits a window of 1024 pixels, where the log-out button used to disappear in the Trader, Clearing and Audit applications
- Clearing and Audit have a light theme, Clearing shows the session phase, and the Config builder has a Settings menu
- Until you choose a theme, every application follows the operating system. The theme and font size chosen in 1.0.0 are not carried over. Trader, Clearing and Audit start at the same text size as the others, slightly smaller than before
- The Log viewer and the Config builder use the orange accent colour of the others, and every application shows one name of the form `pm-…-ui`, on screen and in the books, such as `pm-clearing-ui`, so none is mistaken for a backend process such as `pm-clearing`. Image, container and directory names have not changed
- `pm-setup` recompiles the deployed configuration from its YAML when the new release cannot read what another release compiled, so an upgrade needs no manual step (L057)
- `clearing.db`, `eod.db` and `metrics.db` carry a format version, and a file of a later format is refused instead of being misread (L057)
- `edumatcher.sh upgrade` says how to copy the data before it asks

### 🐛 Bug Fixes
- Scrollbars, date fields and other native controls follow the dark theme in all web applications, not only the Dashboard; the legends of two Audit charts are readable in the dark theme
- Updated the web applications' npm packages within their major versions, which removes every advisory rated critical. In four servers a client could use up the memory through the WebSocket library `ws` (L056)
- A refused cancel or amend of another participant's order no longer shows the owner's private order tag (L059)
- `pm-opctl-cli` no longer takes the processes of an exchange in a rootless container for its own: `stop` and `kill` on the host stopped them, and `start` reported them as already running (L063)
- Added the TradingView notice and link under every chart, and the licences of all third-party packages to every web image, linked from About (L054)
- Trading terminal: a lost auction result is marked in the Session view; the Index view reports a history outage and shows open, high and low on intraday ranges; Symbol Detail shows how old its statistics are; charts move to the new day at midnight UTC; the "fade off" setting survives a reload (L060)

### 🛠 Internal
- CI type-checks, tests and builds all web applications, compares their top bars in Chrome, runs pyright, and also runs on pushes to `develop`. No image is published before the web tests pass (L055)
- A test opens a data directory recorded with 1.0.0 in every later build (L057)
- The container end-to-end test recognises process events with a reason again; two new tools retake the pictures of the Order Book, Dashboard, Log and Configuration applications

## [v1.0.0] - 2026-12-24

Release Type: major

### 📋 Summary
MarketSim/EduMatcher v1.0.0 is the first stable release of the Market Simulation
and Educational exchange: a matching engine, session scheduler,
order-entry and market-data gateways, clearing, end-of-day settlement,
audit, statistics, indices, monitoring and logging, each running as
its own process, with eight browser applications and a market simulation
with Robotic traders.

As this platform is designed solely as a training and educational platform, there are
several features to support classroom use:

- Extensive documentation in 12 books
- Specific training material that walks through the system with exercises
- Knowledge checks in the form of an online market quiz generator (`miquiz`)
- Accredited lecturers can access the answers and set up automatic exams for classes

### 📦 What v1.0.0 contains
- **Market Simulation and Exchange Core**:
  `pm-engine` (order books, matching, auctions, price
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
  `pm-admin`/`pm-opctl-cli` operator commands, new symbols and
  IPOs (`pm-new-symbol`, `pm-ipo`)
- **Configuration**: one `engine_config.yaml` as reference data, with
  `include:` files, `pm-config-gen`, `pm-cverifier`, `pm-config-deploy` and
  the config builder web application
- **Simulation**: `pm-market-sim` (seeded true values), `pm-ai-swarm` (up to
  300 AI traders), `pm-mm-bot`, `pm-news` headlines and scenarios, and
  `pm-sim-forensics` to check a finished run
- **Web applications**: Trader, Trading terminal, Order book, Operator
  dashboard, Log viewer, Config builder, Clearing and Audit
- **Stable REST API**: The REST API offers complete control of the exchange and
  simulation and is used internally by the web applications
- **Documentation in 12 books**: Quick Start, Participant guide, the three Operator
  guides (setup, market, gateways and recovery), IPO Valuation guide,
  Protocols and Clients, Reference Manual, Training guide, AI Traders and
  Market Simulation, Architecture and Development, and the Exchange
  Introduction book

### 🖥 Supported deployment
- **Containers, one command** (recommended): the curl installer with
  Podman or Docker and the published images on GHCR. `--sim` starts the
  Robotic trader simulation (100 traders by default, up to 300 in steps of 50)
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

### ⚠️ Breaking Changes
- Removed the `split` and `dividend` subcommands from `pm-index-admin-cli`: an index-only split or dividend was undone by the symbol's next trade. Exchange-wide corporate actions, which adjust prices, orders and positions as well as the index, are planned for a later release.

### ✨ Additions
- Added forward-compatibility rules for 1.x to the ALF, CALF, RALF and drop-copy specifications: a later 1.x gateway may add fields and message types, and a client ignores what it does not know while still counting an ignored message's `SEQ`. BALF adds server message types only with a new `proto_version`
- Added tests that pin every client in the package, `docs/examples` and the web bridges to these rules

### 🚀 Improvements
- `calf_client`'s market state no longer applies an unknown message type on a known channel, and the drop-copy examples count `SEQ` on every line

### 🐛 Bug Fixes
- Fixed an explicitly set `EDUMATCHER_DATA_DIR` that did not exist yet being replaced by `./data` in the current directory: it now stays the data directory, with a warning to run `pm-setup`, and `pm-config-deploy` writes there
- Fixed three API gateways starting at once failing with `database is locked` while creating the audit-GUI job store (L048)
- Fixed `pm-mm-bot` quoting a symbol that an operator halt kept halted across an engine restart: it now asks which symbols are halted at start and after a restart (L051)
- Fixed the web applications' LALF client throwing from `log()` after failover when the failover directory cannot be created (L047)

### 📚 Documentation
- Documented the 1.x forward-compatibility rules in the protocol specifications, and that positions may change without a fill in future versions
- Updated the index chapters, the training guide's index exercises, `pm-help` and shell completion for the removed index split and dividend
- Updated the data-directory FAQ, command reference and known limitations

### 🔀 Change in branch strategy
- The branch strategy was reset to a single root commit after 1.0.0rc1, and
  1.0.0rc2 was the first release of the new history. All earlier tags and
  GitHub releases were removed. **A clone made before the v1.0.0 release must be deleted and cloned again.**
- Releases now merge `develop` into `main` with a merge commit, and
  `develop` is fast-forwarded to it, so both branches are the same commit
  after every release. `git log --first-parent main` lists the releases

### ⚠️ Known limitations
The Reference Manual's "Known Limitations" chapter lists the design
boundaries, among them: combo orders carry leg risk (no atomic combo book),
no implied orders, one single-threaded engine per data directory with no
failover, a bus that drops messages for a slow subscriber (sequence
numbers show the gap), no authentication or encryption on the internal
bus, gross P&L without fees, and the BALF 1.0.0 feature limits.

### 🔭 Planned for 1.x
- Exchange-wide corporate actions: splits and dividends that adjust prices,
  orders, positions and the index (1.1.0, L020)
- The engine's position and orders queries carry no requester, so any
  client that can reach the engine's inbound socket can read any participant's
  orders and positions (L039; documented for 1.0, fixed in 1.x)
- A symbol that starts without a reference price has no static collar
  until the next engine start (L041)
- The compiled configuration artifact holds the REST API keys in
  plaintext; it is written with the sources' file mode (L046)
- A refused `gateway_connect` for an unknown id leaves one message counter
  (136 bytes) behind until the engine restarts (L031)
- Robotic trader tuning: informed trader presets do not yet earn their edge in
  the simulation
- AI-driven traders through the existing MarketSim MCP


## [v1.0.0rc3] - 2026-12-22

Release Type: major

### 📋 Summary
This release candidate hardens the 1.0.0 release around market-data and MCP access,
shutdown and closing-auction behavior, recorder durability, and release soak verification.

### ✨ Additions
- Added MCP access for read-only API keys and for page index history and news
- Added `pm-setup` company-database creation when the configured database is missing
- Added WAL frame gauges and the configurable `journal_size_limit` to recorder monitoring
- Added recurring release-soak checks for collar, close, and recovery verdicts

### 🚀 Improvements
- Improved MCP tools to expose catalogue fields, restrict typed calls to catalogued endpoints and keep market-data feeds open until an API key is refused
- Improved the symbols reply and market participants to include and use the exchange collar band
- Improved recorder and WAL handling to synchronously checkpoint, move disk work off receive threads and monitor idle WALs more frequently
- Improved soak verdicts and forensics around halted closes, H6 recovery time and uncrossed close fills

### 🐛 Bug Fixes
- Fixed AI traders to use engine collar bands when available and recover safely when shrunk bands miss the engine band
- Fixed OCO legs cancelled during an uncross to end their pair correctly
- Fixed halted closes and closing print handling so backstop references and protective stops follow the correct exchange state
- Fixed `get_events` to report lost events instead of hiding them
- Fixed the Clearing GUI to declare collar fields returned in symbols replies

### 📚 Documentation
- Added MCP server guidance, API examples and client documentation
- Updated monitor, persistence, recorder and market-risk documentation for the release-candidate measurements and operational guidance
- Added the HMC case study and refreshed the Exchange Intro back cover and ISBN details
- Documented the 1.0.0 release known limitations and release-soak findings

### 🛠 Internal
- Added MCP and CI coverage for typed tools, lost events, read-only market data and catalogued endpoints
- Added WAL, close, collar, forensics and soak regression tests
- Pinned Black to avoid a release-breaking formatter bug


## [v1.0.0rc2] - 2026-12-20

Release Type: major

### 📋 Summary
Second release candidate for 1.0.0 and the first release of the new
repository and branch structure: the code of 1.0.0rc1 on a single root commit. It is
published to TestPyPI and as images without the `latest` tag, for the 1.0.0 release gate.


## [v1.0.0rc1] - 2026-12-19

Release Type: major

### 📋 Summary
First release candidate for 1.0.0 rc1, For 1.0.0 the release scripts and branch strategy have been updated and it is expected
to take 2-3 rc's to get all details fine-tuned.

### 🚀 Improvements
- Changed the release merge: `mkrelease.sh` now merges `develop` into `main` with a merge commit and fast-forwards `develop` to it, so both branches are the same commit after a release and GitHub shows 0 ahead / 0 behind
- Made `mkrelease.sh` stop with "Nothing to release" when `develop` has no commits that `main` lacks, instead of tagging the previous release commit
- Made the release tag message the version's `CHANGELOG.md` section, headings included
- Made the tag-exists check exact, so a `miquiz-vX.Y.Z` tag no longer blocks EduMatcher `vX.Y.Z`, and made `mkghrelease.sh` pick only `v`-tags as the release to publish

### 🛠 Internal
- Set the coverage threshold to 85 % in CI, the `Makefile`, `mkbld.sh` and `mkrelease.sh`
- Added full release-cycle tests for `mkrelease.sh` against a temporary remote
- Updated the release-process chapter, the v1.0 release workplan and the clean-history plan (rollback, rehearsal of 2026-12-19), and added the 1.0.0 release notes draft


## [v0.93.0] - 2026-12-19

Release Type: major

### 📋 Summary
This release compresses the audit trail during the day: `pm-audit` now
compresses each day part to its own `.zst` as soon as it closes, instead of
waiting for the day to close. In a two-hour real-speed run with 100 traders,
the audit stayed under 0.9 GB on disk against 7.9 GB written.

### ⚠️ Breaking Changes
- Closed audit day parts no longer stay as plain `audit-YYYY-MM-DD.N.log` until midnight: a few seconds after a part closes it is replaced by a verified `audit-YYYY-MM-DD.N.log.zst`. Every EduMatcher reader handles both forms, but external scripts that read the plain part files during the day must also accept the `.zst` form. The part closed at midnight stays plain and goes straight into the day archive

### ✨ Additions
- Added part compression to `pm-audit`: when a part closes at `--max-file-mb`, its low-priority archiver child compresses it to `audit-D.N.log.zst`, checks the result by decompressing it, and only then deletes the plain part. A new metric, `audit.parts_compressed`, counts the parts it has compressed
- Added part compression to `pm-audit-cli archive --pending`: it first compresses the closed parts of days it does not archive in that run, printing one line per part. A part that fails is reported as an ERROR and the others still run

### 🚀 Improvements
- Audit queries, day files, raw lines, snapshots and the trail verifier read a part in either plain or compressed form, and a part compressed after it was listed is read from its `.zst`
- Day archives can be built from plain parts, compressed parts or a mix of both, and a source that cannot be decompressed now raises an `ArchiveError` that names the file instead of a bare decoding error
- Rerun snapshots whose pinned plain part has since been compressed now read the `.zst` and check it against the pinned size and SHA-256
- Reduced the order-event retention the `ai-sim` command passes to `pm-stats` from 2 days to 1, to reduce the disk space needed

### 🐛 Bug Fixes
- Fixed a race where pinning an audit snapshot failed if the archiver compressed a part between listing the trail and opening the part
- Fixed a race in the Exchange Intro `cover-parts` build: each part cover is now its own Make target, and the front cover is rendered with Ghostscript

### 📚 Documentation
- Updated the audit-trail, persistence, closing-the-day, file-format and long-running chapters, and the `--max-file-mb` help text and `pm-help` entries, to describe part compression and its measured disk-space and CPU figures
- Updated the stats-retention figures in the setup and long-running chapters

### 🛠 Internal
- Added the audit part-compression design (WP-PC1–PC6) with its measurements, and updated the zstd audit design
- Made the soak forensics tool, `tools/verify_audit_trail.sh`, and the soak data-source notes handle compressed parts
- Recorded the wp27 regression soak, which confirms part compression, and added audit criteria for the rc1 soak


## [v0.92.1] - 2026-12-18

Release Type: patch

### 📋 Summary
This patch fixes an AI-trader swarm that sent no orders into empty books
and corrects the curl install templates. It also brings the documentation
up to date with 0.92: a refreshed Quick Start, a re-measured AI Traders
book, a text and grammar review across all books, and a security policy.

### 🐛 Bug Fixes
- Fixed AI traders sending no orders at all when every book was empty and no previous close existed (a fresh data directory with a `-nomm` configuration, or a market maker that cancelled its seed quotes); they now fall back to the midpoint of the configured last buy and sell prices
- Fixed the curl install's `.env` templates missing `AUDIT_GUI_PORT`; added a test that every GUI port a compose file publishes appears in its `.env` template
- Fixed the curl install README: eight web applications with the Clearing and Audit GUI URLs, and the current `s<N>-<variant>` configuration names
- Moved the Operator guides from the documentation site's top bar into a sub-menu

### 📚 Documentation
- Added `SECURITY.md`: supported versions, how to report a vulnerability, and what is not one (the documented known limitations)
- Refreshed the Quick Start guide for the current release, with a new chapter "A market that trades itself", an expanded FAQ and troubleshooting, and disk and memory figures for the simulation
- Reviewed the AI Traders book against a real `--sim` install and re-measured every figure on 0.92.0 with the shipped defaults: commands use `./edumatcher.sh shell` and `~/.edumatcher-sim/data`, with new requirements, folder tour and first-steps FAQ sections, and corrected trading hours, news rates and retention
- Reviewed text and grammar across the Exchange Intro book and the AI Traders, Operator, Participant, Quick Start, Reference Manual, Training and Valuation books
- Updated the defect-reporting guidance in the Architecture and Development book and the Quick Start troubleshooting chapter

### 🛠 Internal
- Validated each miquiz EPUB separately in the miquiz docs workflow, fixing the failing EPUB check
- Recorded the wp25 regression soak (all checks pass)
- Reviewed the v1.0 clean-history reset and release-script plan and rehearsed it again in a throwaway copy of the repository
- Make the forensic analysis tool script `tools/soal/halts.py` also read `*.zst` compressed files. 


## [v0.92.0] - 2026-12-16

Release Type: major

### 📋 Summary
This release improves restart recovery, shutdown handling, protective stops and simulation forensics. It also hardens configuration and quiz validation, improves operator GUIs and setup reliability, and clarifies deployment security.

### ⚠️ Breaking Changes
- Changed `system.book_checkpoint.reason` from `EOD` to `SHUTDOWN` for checkpoints emitted when the engine stops. Update consumers that validate or match the old value; existing audit logs retain `EOD`.

### ✨ Additions
- Added publish of new metric `swarm.feed_lag_ms`, how stale each worker's market view is
- Added publish of the gwy order round trip, `gwy.order_ack_ms_p99` 

### 🚀 Improvements
- Improved so we log what each start restored, as a WARNING after a stop inside the day
- Added `miquiz` start command to the `miquiz` section on the Web-site
- Improved restart diagnostics: AI-trader ALF errors name the gateway, and `pm-index` no longer warns on the first failed status request while the engine is stopping
- Improved configuration loading performance: engine startup reads dropped from 1.34 s to 51 ms, and compilation from 2.68 s to 0.35 s in the s300 measurement
- Added deployment-state reporting across services and clearer verifier findings in the configuration GUI

### 🐛 Bug Fixes
- Fixed fractional amend quantities, off-grid LEVEL filters and fractional ticks being rounded or accepted instead of refused
- Fixed configuration deployment to preserve restrictive source-file permissions and report unreadable, invalid or incomplete configuration and deployment failures explicitly
- Fixed configuration GUI imports coercing quoted values and allowing settings that deployment refuses
- Fixed dashboard connection lanes, per-hour titles and shared-history answers
- Fixed quiz generation accepting dangling book references
- Fixed mid-session shutdowns incorrectly triggering end-of-day processing when trading sessions are configured
- Fixed protective stop-limit orders being refused when their stop price lies outside the trader's collar band by submitting them as plain stop orders
- Fixed ALF and BALF gateway logons remaining registered after engine restarts and temporarily blocking reconnecting traders
- Fixed final health beacons reporting stale counters at shutdown across the engine and other services
- Fixed false simulation-forensics failures around checkpoint-restored orders, breaker windows, daily quote re-seeding, and command-scoped book snapshots
- Fixed a race condition in test harness to make backlog scheduling deterministic (The 2,500-event burst exceeded the publisher’s default 1,000-message send limit as it depended on the relative timing between the publishing thread and ZeroMQ’s background I/O thread. Thsi masde it work on Intel Mac/Linux but fail on ARM Mac)
- Fixed a problem in the forensics analysis which occued at bursts at closing auctions
- Fixed ai-trader, cancel the orders an engine restart leaves behind
- Fixed test dependency on wall clock
- Fixed missed engine restart announcements by giving subscribers time to reconnect before broadcasting startup. The BALF gateway, API gateway, and scheduler now also detect a restart if they miss the broadcast.
- Fixed AI traders to cancel leftover orders on every reconnect, and stopped the ALF gateway from counting `ENGINE_UNAVAILABLE` against a client's error limit
- Fixed the market simulator applying a spurious overnight price move when it catches up after an engine restart
- Fixed simulation forensics to date book updates and other engine events by engine time rather than audit write time, avoiding false findings around midnight and auction boundaries
- Fixed forensics check C12 flagging cancel or amend requests refused before reaching the engine, and check H6 overstating recovery time after gateways have already reconnected

### 📚 Documentation
- Documented network exposure and trust considerations for 1.0, and updated configuration, port, schema-drift and message-generation guidance
- Updated shutdown, protective-stop, clearing, and market-index guidance, plus the midnight workplan and AI-simulation review
- Documented restart detection, shutdown checkpoints, and the planned WP23 soak with a longer engine outage
- Updated Training chapters to match engine updates

### 🛠 Internal
- Added regression coverage for dangling quiz book references and the configuration, dashboard and order-validation fixes
- Updated setup checks to detect macOS Google Chrome and offer GnuPG installation on macOS, Ubuntu, and Fedora
- Replaced timing-dependent drop-copy backlog test setup with a deterministic queue to prevent platform-dependent message loss
- Added regression coverage for shutdown counters, restart recovery, protective stops, simulation forensics, and GnuPG setup
- Added additional checks for a complete dev-environment in `verify_setup.sh` 
- Added parameterized soak test and instruction as a tool
- Added a `long` option to soak fault injection to hold a process down for about 60 seconds
- Fixed soak verdicts to read labelled lag metrics from the one-minute rollups and report feed lag per AI worker

## [v0.91.0] - 2026-12-13

Release Type: major
 
### 📋 Summary
This release hardens the matching engine and trading simulation around session boundaries and AI-trader recovery, while expanding miquiz with configurable question profiles and a refreshed interface.

### ✨ Additions
- Added configurable miquiz question profiles with three, four or five statements per question
- Added nixie-tube dashboard elements and refreshed miquiz screenshots and themes
- The Web-site now has a section on `miquiz` on the "Learn" tab
- Added downloadable Diploma after passed exam in `miquiz` 


### 🚀 Improvements
- Improved engine market-maker seeding so quotes start from today's prices whenever the pre-open phase begins
- Improved AI-trader swarm recovery by retrying gateway refusals and handling participant and protection behavior more safely
- Improved market-simulation pacing and session-date handling across restarts and midnight
- Improved miquiz installation guidance and moved installation toward pipx to avoid selecting releases incompatible with older Python environments
- `miquiz` Can now upload gpg encrypted answer files directly

### 🐛 Bug Fixes
- Fixed DAY orders, collars and breaker windows to remain scoped to their trading session across midnight
- Fixed AI-trader reject-breaker accounting, first-trade protection timing, collateral pricing and gateway refusal reporting
- Fixed AI-trader and swarm day summaries to use the session date of the close
- Fixed market-simulation pace after restarts and miquiz book-link resolution

### 📚 Documentation
- Updated the midnight verification workplan and AI-simulation review, implementation guidance and run documentation
- Refreshed miquiz installation, operations and interface documentation and screenshots
- Updated persistence, market-maker, accelerated-time and release guidance

### 🛠 Internal
- Added and expanded engine, AI-trader, swarm, market-simulation and miquiz regression coverage
- Added miquiz link checking and profile, attempt, grading and UI test coverage
- Updated release scripts and GitHub release retry behavior on container buil

## [v0.90.2] - 2026-12-12

Release Type: minor

### 📋 Summary
This release adds a command for preparing and filing evidence-backed defect reports. It also includes miquiz 0.3.0 updates for student registration and exam reporting.

### ✨ Additions
- Added `pm-submit-bug` to assemble a defect report from a focused log extract, diagnostics, simulation forensics and optional text attachments. Use `--dry-run` to review the issue and local archive before filing on GitHub.
- Added bulk claim-code generation in miquiz and a dashboard alert for unclaimed students without a code

### 🐛 Bug Fixes
- Fixed inconsistent exam results across the miquiz student list, CSV export and group progress views
- Fixed voided exam attempts to display as void and no longer offer feedback release
- Fixed failed registration-code attempts to count toward miquiz sign-in rate limits
- Fixed test port race condition

### 📚 Documentation
- Added a defect-reporting chapter that explains how to capture live evidence before shutdown, preserve the run for forensics and review evidence before making it public
- Documented `pm-submit-bug` in the CLI reference and refreshed the Exchange Intro back cover

### 🛠 Internal
- Added regression tests for defect-report validation and bundling, and for miquiz registration, attempts and reporting

## [v0.90.0] - 2026-12-12

Release Type: major

### 📋 Summary
This release adds alerts for orders waiting to reach the matching engine and for the stats feed falling behind. It also fixes daily clearing summaries when a batch spans midnight.

### ⚠️ Breaking Changes
- After upgrading, recompile and deploy your engine configuration with `pm-config-deploy` so the operator dashboard can load the two new monitor threshold rules
- Updated the `TradingStats` health payload to require `queue_p99_ms`. Upgrade producers and consumers together; clients that construct or validate this payload must include the new field.

### ✨ Additions
- Added configurable warning and critical thresholds for order wait p99 (`engine_queue_p99_ms`, 500 ms and 2 s) and stats feed lag (`stats_feed_lag_ms`, 10 s and 30 s)
- Added an **Order wait p99** tile to the operator dashboard, separate from the time the engine spends handling orders

### 🐛 Bug Fixes
- Fixed clearing summaries for batches that span midnight: each day's closing position and unrealized P&L now reflect that day's last trade, not the following day's activity
- Fixed false daily-counter mismatches in simulation forensics when a monitor beacon reports events from both sides of session midnight

### 📚 Documentation
- Updated the operator, configuration and message reference guides for the new thresholds and order-wait metric
- Documented the follow-up 300-trader soak, where opening p99 order wait fell from about 2.5 s to 0.66 s compared with the previous run

### 🛠 Internal
- Added regression coverage for the monitor thresholds, dashboard, and clearing and forensics behavior across midnight

## [v0.89.0] - 2026-12-11

Release Type: major

### 📋 Summary
This release introduces miquiz, a web app for practice quizzes and timed exams based on *How a Financial Exchange Works*. It also moves checkpoint writes off the matching loop and improves monitoring so operators can distinguish queueing delays from slow command handling.

### ⚠️ Breaking Changes
- Updated the quiz question-bank schema to 1.1. Custom banks used with `quizgen.py` must add a top-level `conventions` map defining any conventions boxes their questions reference; the answers schema stays at 1.0.

### ✨ Additions
- Added miquiz with student registration, practice quizzes and timed exams, plus tools for teachers to manage groups, question banks, exam profiles, assignments and attempts
- Added exam results, statistics, reports and certificates, and support for installing miquiz from a container image or the separate `edumatcher-miquiz` package on PyPI

### 🚀 Improvements
- Moved checkpoint encoding and disk writes to a background worker; full checkpoints run every 10 seconds, and changes to halt state between checkpoints write only book statistics
- Added `engine.queue_ms_p99` to distinguish time waiting for dispatch from time spent handling a command, suppressed p99 alarms with too few samples, and excluded echoed commands from the audit feed lag gauge
- Expanded the Exchange Intro question bank from 410 to 514 questions

### 🐛 Bug Fixes
- Fixed simulation forensics reporting false matching discrepancies when an auction fill cancels the other leg of a one-cancels-other order
- Fixed quiz answer keys rounding the pass mark down, which could let a score below 70% count as a pass

### 📚 Documentation
- Added the miquiz handbook and installation guides, with four PDF editions and an EPUB attached to the EduMatcher release
- Updated the operator and architecture guides for background checkpointing and the new latency metrics

### 🛠 Internal
- Added `--no-cov` to `scripts/mkbld.sh` for running pytest without coverage and refreshed end-to-end tests
- Added separate miquiz CI, versioning and publishing workflows with a verify-only mode

## [v0.88.0] - 2026-12-08

### 📋 Summary
This release makes the tading agents more robust by handling rate-limited rejects and not forget them after timeout. Also handle time scale for sim-speedup in breaks and halts as well. It is also the first release that runs a completely clean long term soak test without any remarks or issues. A little step for mankind, a large step for the simulator!

### 🐛 Bug Fixes
- Handle rate-limit rejects from ALF Gwy by trading agents

### 🚀 Improvements
- Scale halt and breaks with same speedup constant as the sim-speedup



## [v0.87.2] - 2026-12-07

Release Type: minor

### 📋 Summary
This release improves the accuracy and clarity of the exchange-introduction book and hardens simulation-forensics reruns against timezone, shared-configuration and data-directory issues.

### 🐛 Bug Fixes
- Fixed forensics reruns using the wrong business date after a restart across timezones, sharing mutable engine configuration, or writing replayed data into the directory under test

### 📚 Documentation
- Corrected and clarified chapters on listings, order handling, auctions, indexes, risk controls, drop copy, clearing, persistence and options
- Added a guided implied-orders exercise and explained the Black-Scholes-Merton model's connection to the heat equation
- Updated the glossary, references and exchange-introduction book version
- Added cautionary tell about interactions of simple rules 
- Added back-cover to Exchange Intro

### 🛠 Internal
- Added regression coverage for forensics rerun date recovery, configuration isolation and data-directory protection

## [v0.87.1] - 2026-12-06

Release Type: patch

### 📋 Summary
This release fixes matching-engine halt, reopen and OCO handling, improves stats feed throughput and monitoring, and hardens bundled simulation and forensics behaviour

### 🚀 Improvements
- Improved stats feed group commits, subscriber buffering and lag gauges for steadier high-throughput collection

### 🐛 Bug Fixes
- Fixed order matching and publication around halt/reopen cycles, including OCO publication and close handling that could trigger a breaker
- Fixed combo cancellation to publish `COMBO_FAILED` as the cancel reason
- Fixed bundled simulations accepting unsupported trader counts above 300
- Fixed forensics comparisons to use the end-of-day archive with the date's last close


### 🛠 Internal
- Added engine regression coverage for administrative resume, halt/reopen publication, OCO publication, close breakers and combo acceptance
- Added stats write-load coverage and forensics matching, breaker and persistence checks
- Fixed direct LaTeX builds and VS Code LaTeX setup


## [v0.87.0] - 2026-12-04

Release Type: major

### 📋 Summary
This release makes the AI-trader count configurable for the bundled long-running simulation, while keeping 100 as the default. It also improves simulation deployment and documents capacity-test limitations. In addition refreshed the Multipass VM setup. Impoved internal capacity for handling data by stats process.

### ✨ Additions
- Added discrete simulation sizes from 100 to 300 AI traders in steps of 50, selectable during installation or later with `./edumatcher.sh traders N`
- Added matching engine configurations and swarm files for each supported size

### 🚀 Improvements
- Improved `./edumatcher.sh config <file>` to also copy the files a configuration includes; a configuration of your own runs the default 100-trader swarm
- Increased the publisher HWM send buffer to absorb short bursts and reduce subscriber message drops; this does not guarantee delivery
- Improved Multipass VM setup, including local-wheel selection and repository-free installation of the latest release

### 🐛 Bug Fixes
- Fixed the AI-trader count becoming inconsistent between startup, process listing and redeployment
- Fixed attempts to shrink an existing simulation by refusing the reduction rather than leaving the container restarting
- Fixed Multipass provisioning failures caused by staging files directly into root-owned locations

### 📚 Documentation
- Updated the installation guides, simulation books, example references and website for selecting the trader count
- Documented accelerated seven-day simulation soaks: higher trader counts showed substantial stats gaps and forensic failures, and retention expiry was not exercised
- Refreshed the website and book covers

### 🛠 Internal
- Added configuration and deployment coverage for trader-count selection, matching swarm sizes and shrink protection, and messaging buffer tests
- New stats.feed_lag_ms / audit.feed_lag_ms gauges (wall-clock from ULID)
- commit each received stats in batch in one transaction (savepoint per message),  wal_autocheckpoint=40000, mmap_size=4GiB; resulted in stats write performance increased 3x from 2.7k -> 6.4k msgs/s on a 3 GB stats.db


## [v0.86.2] - 2026-12-01

Release Type: minor

### 📋 Summary
This release reorganizes the documentation library into smaller, focused books and expands the illustrated guides for valuation, market observation and clearing.

### 📚 Documentation
- Split the Operator's Guide into Operator Setup, Operator Market, and Operator Gateways and Recovery, and added a separate Valuation Guide
- Consolidated the Clearing GUI reference in the Participant Guide, with participant and ADMIN walkthroughs, screenshots and explanations of settlement and reconciliation
- Expanded the Terminal GUI guide with updated explanations and screenshots of market data, news and trading activity
- Updated the valuation tool guide with terminal screenshots and guidance on the interview, live preview, reports, scenarios and exit status
- Replaced selected diagrams with hand-drawn illustrations and refreshed book covers, navigation and cross-references

### 🛠 Internal
- Added reproducible screenshot generators for the Clearing GUI, Terminal GUI and valuation tool
- Updated book-building, documentation path mapping and release packaging for the reorganized library

## [v0.86.1] - 2026-11-29

Release Type: major

### 📋 Summary
This release introduces the beta Audit GUI for investigating recorded exchange activity, replaying market events and reviewing behavioural candidates. Snapshot preparation is currently limited to approximately 380,000 records within the 4 GiB worker limit.

### ⚠️ Breaking Changes
- Changed the compiled configuration schema; after upgrading, run `pm-config-deploy` on the authored engine configuration before starting services
- Required input provenance for `pm-sim-forensics` reports imported into the Audit GUI; regenerate older reports that lack the `inputs` list

### ✨ Additions
- Added the ADMIN-only Audit GUI (`pm-audit-ui`, port 8097) with Overview, Market, Participants, Explorer, Findings, Integrity & Coverage and Investigations workspaces
- Added pinned evidence snapshots, source and manifest checks, typed filters, causal graphs, order stories, evidence cards, baskets and shareable investigation links
- Added market depth heatmaps, order lifelines, market-quality metrics, participant comparisons, counterparty flows and replay with queue explanations and divergence warnings
- Added animated market illustrations, including flow rings, Sankey diagrams, queue ladders, layering, stop cascades, auction views and message swimlanes
- Added 17 behavioural detectors, a threshold workbench, reviewer dispositions and cases; candidates are prompts for investigation, not findings of misconduct
- Added `pm-sim-scenarios` for labelled simulation scenarios and benign look-alikes, guarded by the `simulation: true` configuration setting
- Added evidence bundles, CSV and optional Parquet notebook exports, debrief reports, teaching clips and saved views
- Added ADMIN-only `/api/v1/audit` routes and a separate worker for preparation, verification, replay, scans and exports

### 🚀 Improvements
- Added input hashes and per-check data scope to `pm-sim-forensics` reports so the Audit GUI can verify that a report matches its snapshot
- Recorded simulator and engine co-observations to measure clock offset and uncertainty for eligible cross-clock analyses
- Added Audit GUI container deployment, published image and build integration

### 🐛 Bug Fixes
- Fixed Trading GUI trade history to show recorded trade IDs and the count of additional trades for multi-trade fills
- Fixed Trading GUI administrative halts being displayed as circuit-breaker levels
- Fixed audit expports test failure and skip the Parquet round-trip without pyarrow

### 📚 Documentation
- Added Audit GUI and behavioural detector operator guides, illustrated workflows, API reference and detector precision/recall results
- Expanded the Trading GUI participant guide with updated explanations and screenshots
- Added the IPO allocation and capital-constrained simulation economy design proposal
- Added a severity-ordered Audit GUI findings remediation workplan

### 🛠 Internal
- Added labelled scenario fixtures and API, worker, accessibility and browser regression coverage for Audit GUI workflows
- Added benchmark tooling and recorded the beta's preparation limit: approximately 380,000 audit records within the 4 GiB worker limit; larger snapshots can fail with `MemoryError`
- Added the optional `audit` extra for Parquet export and updated development dependencies

## [v0.85.2] - 2026-11-27

Release Type: minor

### 📋 Summary
This release adds an About dialog to every web app and makes the log console and Trading GUI easier to read. It also cuts drop-copy publishing cost on the engine's order path and adds the design and workplan for a new Audit GUI.

### ✨ Additions
- Added an About dialog to the Book, Clearing, Config, Dashboard, Log, Terminal and Trading GUIs, showing the app version, licence, copyright and project site
- Added a help popup beside the log console Explorer's LIVE/history switch explaining what each mode shows
- Added a table pager to the Trading GUI Market Overview, with a remembered page size

### 🚀 Improvements
- Improved drop-copy fill publishing on the engine's order path by using the unchecked message builder, about a third of the previous cost per message
- Improved the log console's "top processes by error count" chart to say so when there were no errors in the last hour instead of staying blank
- Improved the log console Connections view to show idle time as `HH:MM:SS ago`, with total hours even after a day

### 🐛 Bug Fixes
- Fixed log console time windows dropping events that arrived in the same second as the window's start

### 📚 Documentation
- Added an operator-guide section on engine latency and the host's CPU, covering why p99 is about ten times p50 and how power-saving CPU settings slow every message
- Added the Audit GUI design proposal and its implementation workplan
- Updated the log-console guide for the error chart, idle time and the popup button
- Corrected the Trading GUI help for `Chg %`, which compares against the day's opening price

### 🛠 Internal
- Moved the Trading GUI Admin Gateways page to a shared table pager component
- Added regression tests for drop-copy publishing, the log console dashboard, connections, time windows and LIVE help, and Market Overview paging

## [v0.85.1] - 2026-11-26

Release Type: major

### 📋 Summary
This release fixes clearing views and API responses for a new exchange where end-of-day settlement has not yet run.

### ⚠️ Breaking Changes
- Changed the clearing summary response from `eod_db_available` to `eod_db_status`; API clients must handle `ok`, `not_run`, and `unreadable`

### 🐛 Bug Fixes
- Fixed the Clearing GUI treating a missing end-of-day ledger on a new exchange as a fault while still reporting an unreadable ledger
- Fixed settlement and balance requests returning an error before the first end-of-day run; responses now include `eod_db_available` and return empty settlements or opening balances

### 📚 Documentation
- Updated clearing, API, and configuration documentation for missing and unreadable end-of-day ledgers

### 🛠 Internal
- Added regression coverage for missing and unreadable end-of-day ledgers in the API and Clearing GUI

## [v0.85.0] - 2026-11-26

Release Type: major

### 📋 Summary
This release expands the Clearing GUI with teaching tools for explaining positions, following trades, and visualizing venue-wide activity. It also adds supporting clearing API endpoints and improves log-console alert configuration.

### ✨ Additions
- Added Explain mode and position breakdowns showing how clearing figures are calculated
- Added position build-up replay and a timeline for following an individual trade
- Added visualizations for long and short positions, netting, participant trading flows, P&L, and daily money movements
- Added clearing API endpoints for netting, position replay, and trading flows, plus long/short totals per symbol
- Added log-console issue and alert level settings to container deployment examples

### 🚀 Improvements
- Improved netting trade counts by using gateway indexes

### 🐛 Bug Fixes
- Fixed the log-console unacknowledged-alert badge labeling so it reflects the configured alert level

### 📚 Documentation
- Updated the Clearing GUI guides, in-app help, and API reference for the teaching features
- Updated log-console documentation for issue and alert level settings

### 🛠 Internal
- Added API and GUI regression coverage for clearing teaching features and log-alert badge labels

## [v0.84.3] - 2026-11-26

Release Type: minor

### 📋 Summary
This release improves Clearing GUI navigation, tables, and operational overview. It also makes log alerts easier to distinguish across dates.

### ⚠️ Breaking Changes
- Changed log-alert issue keys to include the session date; existing acknowledgements no longer match the new keys, and integrations using stored keys must use the new format

### ✨ Additions
- Added a Clearing Overview section highlighting conditions that need attention
- Added searchable Gateway, Symbol, and Account filters and a participant-details drawer

### 🚀 Improvements
- Improved Clearing GUI tables with paging, page-size choices, sorting indicators, and explanatory tooltips
- Consolidated the Positions view and improved Trades paging
- Displayed Clearing GUI times on the venue's session clock
- Added dates to log-alert cards and grouped recurring issues by session-calendar day

### 🐛 Bug Fixes
- Fixed Clearing Overview stale-write warnings being affected by browser clock differences or failing to update when data remains unchanged

### 📚 Documentation
- Updated the Clearing GUI operator and front-end guides and in-app help for the new workflows
- Updated the log-console guide for daily alert grouping and acknowledgements

### 🛠 Internal
- Added regression coverage for Clearing GUI tables, filters, time zones, participant details, and overview checks, and for daily log-alert grouping
- Updated website deployment tooling to upload to the external site before GitHub Pages

## [v0.84.2] - 2026-11-25

Release Type: patch

### 📋 Summary
This patch refreshes the Exchange Introduction and presentation materials, fixes documentation-build compatibility, and improves the clean-history guidance.

### 🐛 Bug Fixes
- Fixed Exchange Introduction builds on macOS and Linux by restoring the missing phony target and platform-compatible copy handling

### 📚 Documentation
- Updated the Exchange Introduction to 2.0.4 with corrected facts, references, glossary entries, prose, and implied-liquidity examples
- Updated the lattice-based option-pricing presentation

## [v0.84.1] - 2026-11-24

Release Type: minor

### 📋 Summary
This release adds an acknowledged ADMIN gateway-kick operation and binds participant-scoped engine commands to the gateway they act on. It also improves Docker shutdown handling and expands the Exchange Introduction's implied-liquidity examples.

### ✨ Additions
- Added an acknowledged `risk.gateway_kick` operation with caller and target validation and admin-action recording

### 🚀 Improvements
- Improved container shutdown by sharing the stop timeout across shutdown waves and extending Docker's grace period

### 🐛 Bug Fixes
- Fixed participant-scoped kill-switch, quote-cancel, and disconnect commands so actions and replies are bound to the intended gateway

### 📚 Documentation
- Expanded the Exchange Introduction's implied-liquidity examples and explanations of recalculations after order-book changes

### 🛠 Internal
- Stabilized process-control tests against startup timing variations and updated regression coverage for server restarts and new-symbol behavior

## [v0.84.0] - 2026-11-23

Release Type: major

### 📋 Summary
This release hardens order, command, process-control, and audit-replay behavior, and improves new-symbol listing and operator workflows. It also substantially updates the operator, reference, training, and Exchange Introduction documentation.

### ⚠️ Breaking Changes
- Updated `pm-audit-replay` to require a subcommand and removed `--no-index`; use report subcommands to read the audit log directly, and `story` or `index` for indexed workflows
- Tightened inbound model validation to reject non-integer tick and quantity fields; integrations must send integer ticks and quantities
- Changed `pm-opctl-cli clear` to refuse while `pm-*` processes are running unless `--force` is supplied

### ✨ Additions
- Added `--discard-saved-state` to `pm-new-symbol` and `pm-valuation --list` to remove only the selected symbol's saved state when relisting
- Added reference-manual coverage of machine-readable reject and cancel codes
- Added bounded audit replay reports, safe index rebuilding, and improved queue and rerun diagnostics

### 🚀 Improvements
- Improved process control with PID identity checks, safer process discovery and termination, truthful start/stop results, and clearer reporting
- Improved admin command reliability for idle consoles, gateway validation, request-specific replies, and piped output
- Improved tick conversion and price formatting for exact values, and made the engine reset client-supplied order state
- Improved IPO listing checks for exactly representable prices and warnings about processes using an older configuration

### 🐛 Bug Fixes
- Fixed audit replay treating partial or malformed audit lines as valid data and comparing a live, uncheckpointed book as final
- Fixed admin requests that could lose replies, lock a gateway ID, or accept misspelled gateway targets
- Fixed process-control commands risking signals to unrelated processes or reporting success when processes had failed to start or stop

### 📚 Documentation
- Updated operator, reference, training, architecture, and Exchange Introduction content, including cancel/reject codes, audit replay, admin commands, and new-symbol workflows
- Updated Exchange Introduction examples, glossary, quizzes, and answer keys

### 🛠 Internal
- Added component reviews and regression coverage for audit replay, models, admin commands, process control, and new-symbol listing

## [v0.83.4] - 2026-11-22

Release Type: minor

### 📋 Summary
This release adds a page-size selector to the terminal News view and removes a misleading warning on newly started exchanges.

### ✨ Additions
- Added a remembered rows-per-page selector to the terminal News view, with 5, 15, 25, or 50 headlines per page and a default of 15

### 🐛 Bug Fixes
- Fixed the clearing summary logging a warning when the end-of-day database does not yet exist; unreadable databases still produce a warning
- Fixed a race condition in all three API-gateway listener threads (engine_client.py, index_client.py, sim_client.py)

### 📚 Documentation
- Updated terminal News help and the participant guide for the page-size selector

### 🛠 Internal
- Added regression coverage for News pagination and missing or unreadable end-of-day databases

## [v0.83.2] - 2026-11-22

Release Type: minor

### 📋 Summary
This release adds retained, searchable news history to the API and terminal, with configurable retention and paging.

### ⚠️ Breaking Changes
- Changed `GET /api/v1/news` to return headlines newest first instead of oldest first; update clients that rely on the previous order

### ✨ Additions
- Added `news.retention_days` to configure news history retention, defaulting to 90 days
- Added time, symbol or sector, status, and sentiment filters and offset-based paging to `GET /api/v1/news`

### 🚀 Improvements
- Improved the terminal News view with time windows, filters, paging, remembered preferences, and a count of new headlines while viewing older pages
- Improved news availability after gateway and terminal restarts by reading from retained history
- Pruned expired news history on session phase changes

### 📚 Documentation
- Updated the terminal, market model, and REST API guides for news history and filtering

### 🛠 Internal
- Added an Exchange Introduction artifact-copying script
- Added regression tests for news retention, the API, and terminal news paging and filters

## [v0.83.1] - 2026-11-21

Release Type: major

### 📋 Summary
This release enables AI traders to participate in circuit-breaker reopening auctions and improves the terminal's auction and index views. It also updates documentation and streamlines documentation builds.

### ✨ Additions
- Added AI trader participation in circuit-breaker reopening auctions; operator-halted symbols remain excluded
- Added optional `interval` sampling to the index-snapshots REST endpoint and `--interval` to `pm-stats-cli index-snapshots`
- Added pagination to the terminal's session auctions table

### 🚀 Improvements
- Improved terminal handling of `BACKSTOP` and `ADMIN_MANUAL` auction reasons
- Improved documentation `make help` startup time by skipping book rule loading for help-only requests

### 🐛 Bug Fixes
- Fixed terminal 1D and 5D index charts dropping snapshots or stopping before the full session was shown
- Fixed Linux documentation builds failing when rewriting Exchange Introduction asset links
- Fixed a race condition on slow CI/CD server. The tests use _server is not None to mean "ready to connect", so a slow CI runner could pause the server thread between those lines and the test's connect() was refused.

### 📚 Documentation
- Updated AI trader, statistics, REST API, protocol, and website documentation
- Regenerated the single-page Exchange Introduction and expanded its implied-order examples

### 🛠 Internal
- Made documentation site builds and previews regenerate the single-page Exchange Introduction when needed
- Added `--no-npm` to the build script to skip web-application npm verification and tests
- Updated third-party dependencies and added regression tests for AI halt participation, index sampling, and terminal views

## [v0.82.3] - 2026-11-21

Release Type: patch

### 📋 Summary
This patch completes the Exchange Introduction as a single HTML page usede in the documentation and
web-site which was outdated.

### 🐛 Bug Fixes
- Fixed a flaky EOD tests that would get the date wrong around midnight due to difference in date 
between UTC and local time

### 📚 Documentation
- Updated the single-file Exchange Introduction with the forgotten content refresh and revised illustrations

### 🛠 Internal
- Added a new `web-exchange-intro` target to the main Makefile

## [v0.82.1] - 2026-11-20

Release Type: minor

### 📋 Summary
This release refreshes the website around the simulated stock market and updates the Exchange Introduction to its second edition. It makes the simulation’s capabilities and quick-start path easier to discover.

### ✨ Additions
- Added website facts for the 13 simulation presets and the `EDU50` index

### 🚀 Improvements
- Reworked the website landing page to highlight the 300-symbol simulation, AI traders, market maker, auctions, news, and rumours
- Updated the main call to action to the ten-minute simulation guide and changed the install command to use `--sim`

### 📚 Documentation
- Rewrote the Exchange Introduction second-edition preface
- Released the Exchange Introduction as version 2.0.0 and removed the pre-release watermark from its cover

### 🛠 Internal
- Added `web-site`, `web-site-serve`, and `web-site-upload` Makefile commands to help

## [v0.82.0] - 2026-11-20

Release Type: major

### 📋 Summary
This release tightens configuration and deployment contracts, improves startup recovery, and expands simulation and operator capabilities. Made multiple major updates to all guide-books to match the latest updates in code and behavior.

### ⚠️ Breaking Changes
- Moved order limits to per-symbol configuration; remove risk-level order limits and update existing configurations
- Updated engine deployment to use the compiled artifact at `<EDUMATCHER_DATA_DIR>/ref_data/engine_config.json` instead of per-process YAML configuration paths
- Changed startup recovery to discard persisted orders whose symbols or participants are no longer configured, and seed quotes that are no longer declared

### ✨ Additions
- Added a 300-symbol simulation with generated company share counts and an `EDU50` index
- Added `state_since` to session-status messages and REST responses so clients can detect stale session state

### 🚀 Improvements
- Improved engine startup reliability by waiting for log-server availability and successful audit health checks
- Updated ALF console and market-maker bot help to list FOK/IOC combo leg types, and logged sent quotes at tick precision

### 🐛 Bug Fixes
- Fixed console hangup/logout handling and duplicate-session messaging
- Fixed noisy CALF index levels, end-of-day monetary formatting, and auction display formatting

### 📚 Documentation
- Added a message-architecture chapter and figures
- Updated architecture, operator, participant, protocol, quick-start, training, and exchange-introduction documentation to match current behavior

### 🛠 Internal
- Added regression coverage for recovery, setup, console signals, configuration, and protocol normalization

## [v0.81.3] - 2026-11-18

Release Type: minor

### 📋 Summary
This release closes a broad set of smaller findings: configuration loaders now refuse invalid values instead of silently accepting them, auction fills are reported correctly, and several gateways, consoles and command-line tools behave more reliably. It makes the session scheduler follow engine restarts safely, adds a generator for knowledge-check quizzes, and corrects user documentation in several places.

### ✨ Additions
- Added a quiz generator for the exchange introduction that builds random quizzes and answer keys from a question bank, filtered by topic area, difficulty and calculation questions
- Added further knowledge-check quizzes and expanded the question bank

### 🚀 Improvements
- Improved `pm-mm-bot --anchor-sim` to start from the market model's value when the book offers no reference price
- Improved console and `pm-mm-bot` price output to print readable prices instead of raw floats such as `149.93333333333334`
- Improved `pm-orders` to show rejected orders with their status, and ALF `QBOOT` lines to carry the quote status
- Improved `pm-admin` `BOOK` output after an engine restart, using the instrument's tick scale and omitting an unknown last-trade quantity
- Improved message sending performance in the messaging layer

### 🐛 Bug Fixes
- Fixed configuration loaders accepting invalid values, such as `tick_decimals: true`, `max_order_qty: 1.5` (silently truncated) or a non-mapping `schedule`; they are now refused at load
- Fixed auction fills being reported as `MAKER` on both sides; `order.fill` and drop-copy events now carry the new `AUCTION` liquidity flag, which consumers must accept
- Fixed misleading rejection texts for combo and OCO leg types and for trailing stops with a non-positive `trail_offset`, which is now refused as `INVALID_VALUE`
- Fixed pm-alf-gwy dropping replies to clients that half-close their connection, and pm-md-gwy losing clients past 1,024 descriptors and closing sessions without `EXIT` on shutdown
- Fixed pm-api-gwy continuing silently after its index or simulation listener died; it now exits with an error
- Fixed the log GUI missing rows after a log-server restart without marking the gap
- Fixed pm-clearing keeping every daily close snapshot indefinitely; old snapshots are now pruned, keeping the newest
- Fixed `BrokenPipeError` tracebacks when piping CLI output, `health -q` exiting with status 255, and `-q` not reducing output
- Fixed the Trader GUI showing `-0.00%` for changes that round to zero, and the order-audit view hiding how far the audit index reaches
- Fixed `pm-scheduler` replaying a full trading day after the close when the engine state was unknown, and losing its plan after an engine restart
- Fixed `pm-scheduler` taking operator-issued session broadcasts as confirmation of its own transitions
- Fixed `pm-scheduler` accepting invalid `--speed`, `--on-close` and `--on-close-delay` values, and `--now` combined with `--daily`; these are now refused at start-up
- Fixed `pm-scheduler --now` not closing the engine first, and `--on-close` running twice for a trigger that arrived while its command was running
- Fixed a race-condition in pm-monitor-cli events --follow, If an event was committed after the CLI read its follow cursor but before it fetched history, the CLI could print that event as both history and live output. 

### 📚 Documentation
- Corrected the web-application count and ports, DAY combo persistence, combo all-or-none guarantees, collar timing, and halt behaviour across restarts
- Documented clearing ledger repair, snapshot retention, `health -q`, `-q`, and ALF half-close behaviour
- Updated the scheduler documentation in `pm-help`, the reference manual, and the operator, training and AI-trader guides
- Updated the exchange introduction's quizzes and self-study questions to match the current book, added implied-order self-study questions, and published the quiz PDFs with encrypted answer keys
- Added the scheduler component review

### 🛠 Internal
- Added a check that `pm-sim-forensics` uses only declared message topics
- Added regression coverage for strict loaders, rejection texts, auction liquidity flags, gateway I/O and CLI behaviour
- Added a closed-loop scheduler test harness covering engine restarts, request-tied confirmations and the closed-day rule

## [v0.81.1] - 2026-11-17

Release Type: minor

### 📋 Summary
This release makes halts survive an engine restart, lets subscribers detect trades lost at the end of a run, and adds a way to rebuild the clearing ledger from the audit trail. It also lets BALF participants recover their resting orders after a gateway restart, and improves the reliability of the ALF console, log server and monitor.

### ✨ Additions
- Added `pm-clearing-cli rebuild --from-audit` to rebuild the clearing ledger from the audit trail once a feed gap is known
- Added `last_trade_id` to `system.eod` and `system.session_status`, so pm-stats and pm-clearing record trades lost just before an engine stop as a feed gap
- Added BALF `ORDER_STATUS` order adoption, so a participant can reach its resting orders again after a pm-balf-gwy restart
- Added participant connection time to the API and paging to the Trader GUI participant list

### 🚀 Improvements
- Improved ALF console event filtering, tick-size handling, and resilience to malformed commands
- Improved log-server delivery so records are not silently lost, sessions are closed reliably, and slow subscribers are bounded
- Improved monitor explanations and calibration for the `DEGRADED` health state
- Made Trader GUI mass cancellation more visible
- Improved admin position and order queries to answer for any configured participant, with its connection status, instead of showing a disconnected trader as flat with no orders

### 🐛 Bug Fixes
- Fixed engine restarts silently clearing operator and circuit-breaker halts; operator halts are now restored, and breaker halts end with a published resume
- Fixed sessions that never send a heartbeat holding their gateway id indefinitely; they now time out at the default 60-second interval, so clients must send heartbeats
- Fixed quotes submitted with a mismatched `tick_decimals` resting at 1/100 or 100× the intended price; the engine now rejects them
- Fixed refused connections from unknown gateway ids leaving engine session state behind
- Fixed `pm-admin` reporting `TIMEOUT` for an illegal session transition instead of the engine's reason
- Fixed REST admin queries for an unknown gateway; they now answer `404 UNKNOWN_GATEWAY`
- Fixed cleanup on log-srv ven if it has been running for less than 1 h (fést failure on a fresh VM)

### 📚 Documentation
- Updated the ALF, BALF, REST, message-reference, clearing, statistics and session documentation for the new fields, commands and behaviour
- Added ALF console, log-server, and monitor health-diagnosis review documentation
- Corrected a typo in the exchange introduction

### 🛠 Internal
- Added regression coverage for tick scale, gateway sessions, restart contracts, run-end gaps, clearing rebuild, admin queries and BALF order adoption
- Fixed macOS test failures caused by open-file limits

## [v0.80.0] - 2026-11-15

Release Type: major

### 📋 Summary
This release expands EduMatcher's participant-facing and operator APIs, strengthens audit and monitoring workflows, and substantially broadens configuration and GUI capabilities. It also introduces breaking changes to configuration and gateway protocols.

### ⚠️ Breaking Changes
- Aligned the CALF `ERR`, `HELLO` and `PONG` wire format with RALF and DC1; update CALF clients
- Froze the REST API v1 resource layout and revised WebSocket subscription semantics; update clients to the documented v1 contract
- Renamed example configurations to the shorter `s<N>` naming scheme

### ✨ Additions
- Added REST API v1 and WebSocket event subscriptions, sequencing, and administration endpoints
- Added read-only clearing and end-of-day REST APIs and the Clearing GUI for positions, trades, reconciliation, and settlement
- Added configuration include files, credential-file support, and participant and symbol import/export tools
- Added `pm-log-cli explain` and `ledger`, with actionable log explanations in the log GUI
- Added audit evidence manifests, replay and rerun workflows, and a project-version-matched `pm-sim-forensics` command

### 🚀 Improvements
- Improved gateway event delivery with batching, sequence-gap reporting, reconnect recovery, and per-symbol subscriptions
- Improved engine, monitoring, and index reliability, including more efficient maintenance, bounded monitoring backlogs, and robust end-of-day reruns
- Improved configuration validation and deployment consistency, and expanded simulator support for multi-leg combo strategies
- Improved dashboard and clearing interfaces with searchable, paginated views and more consistent layouts

### 🐛 Bug Fixes
- Fixed gateway reconnects and shutdown paths that could lose queued events or leave stale participant state
- Fixed end-of-day settlement calculations and reruns to use the recorded baseline consistently
- Fixed configuration generation and verification disagreements that could silently omit or misrepresent settings
- Fixed engine recovery and order lifecycle edge cases involving cancellations, halts, persistence, and invalid input

### 📚 Documentation
- Expanded the exchange introduction with new illustrations and chapters on risk, clearing, and settlement
- Updated API, gateway, configuration, audit, operator, and training documentation for the new contracts and workflows

### 🛠 Internal
- Added extensive contract, integration, recovery, and component-review regression coverage across the engine, gateways, APIs, and GUIs

## [v0.78.4] - 2026-11-13

Release Type: patch

### 📋 Summary
This release fixes engine cancellation, recovery, halt and shutdown edge cases. It also makes market-maker startup failures visible and corrects clearing console output.

### ⚠️ Breaking Changes
- Removed the unused `verbose` argument from `Engine`; Python callers passing it must remove that argument

### 🐛 Bug Fixes
- Fixed exchange-initiated cancellations and expiries leaving OCO pairs or combos partially live
- Fixed malformed or failed OCO, combo and quote requests going unanswered or leaving accepted structures without proper cleanup
- Fixed corrupt book statistics and invalid persisted order fields preventing startup, and restored partially filled orders with PARTIAL status
- Fixed business-date inconsistencies across recovery, archives and schedules, and reference schedules remaining stale after midnight
- Fixed halts leaving orphaned quote legs resting, incorrect halt rejection reasons, and the closing backstop lifting indefinite operator halts
- Fixed duplicate OCO callbacks during auction self-match prevention and missing market-maker terms for mixed-case symbol-query callers
- Fixed shutdown save failures skipping subsequent cleanup and end-of-day notifications
- Fixed invalid order fields, including unknown self-match prevention actions, being reported as internal errors rather than malformed input
- Made market-maker startup failures visible without verbose logging and flushed clearing trades before printing their positions and P&L

### 📚 Documentation
- Corrected container-based training exercises for setup, market makers, order handling, auctions and cancellations
- Clarified cancellation cascades, session-timezone persistence dates, startup recovery and operator halt behavior

### 🛠 Internal
- Added engine regression coverage for cancellation links, structure error replies, corrupt startup state, business dates, halts and shutdown
- Fixed a self-matching test search and hardened C-example signal handling against timing races

## [v0.78.3] - 2026-11-13

Release Type: patch

### 📋 Summary
This release improves API gateway capacity and event delivery for busy sessions, and updates the simulation stack to distribute administrative traffic across a second gateway. It also polishes the Book and Clearing GUIs and expands the exchange introduction.

### ✨ Additions
- Added a separate API gateway instance for administrative monitoring in the simulation stack

### 🚀 Improvements
- Batched WebSocket monitor events and increased buffering to better handle bursts during market openings
- Updated simulation setup instructions to start and configure the additional API gateway automatically

### 🐛 Bug Fixes
- Fixed the Book GUI company-information button becoming hidden in constrained layouts
- Fixed the Clearing GUI application name wrapping across multiple lines

### 📚 Documentation
- Added illustrations and revised explanations throughout the exchange introduction

### 🛠 Internal
- Added regression coverage for WebSocket batching and GUI layout fixes

## [v0.78.2] - 2026-11-12

Release Type: patch

### 📋 Summary
This release improves the Book and Clearing GUIs with company information and more consistent navigation and display controls. It also expands the exchange introduction's coverage of implied orders and multi-layer matching.

### ✨ Additions
- Added a company information drawer for the watched symbol in the Book GUI
- Added help content and font-size settings to the Clearing GUI

### 🚀 Improvements
- Aligned the Clearing GUI layout with the Trader GUI

### 📚 Documentation
- Expanded the implied-orders chapters with worked examples, multi-layer matching analysis and supporting diagrams

### 🛠 Internal
- Added regression and end-to-end coverage for the Book GUI company drawer and Clearing GUI controls

## [v0.78.1] - 2026-11-11

Release Type: patch

### 📋 Summary
This release improves Clearing GUI and API accuracy, strengthens handling of incompatible deployed configuration, and adds a more precise process filter to the log GUI.

### ✨ Additions
- Added substring filtering by process name in the log GUI Explorer

### 🚀 Improvements
- Applied venue-session timezone boundaries consistently when filtering clearing gateway sessions
- Cleared cached trader data on logout so a later login cannot see the previous user's results

### 🐛 Bug Fixes
- Fixed false clearing reconciliation discrepancies when a symbol's tick precision changes during a trading day
- Replaced tracebacks with a critical diagnostic when a deployed configuration artifact is incompatible with the running version

### 📚 Documentation
- Clarified clearing session-date filtering and log-console process filtering

### 🛠 Internal
- Added regression coverage for clearing precision changes, configuration compatibility errors, and log filtering

## [v0.78.0] - 2026-11-11

Release Type: major

### 📋 Summary
This release adds a read-only Clearing GUI for operators and participants, backed by new clearing and end-of-day REST APIs. It also makes simulation forensics a version-matched project command.

### ✨ Additions
- Added read-only REST endpoints for clearing positions, trades, events, sessions, reconciliation and end-of-day settlement data
- Added the Clearing GUI with role-scoped participant and operator views, including positions, trades, reconciliation and settlement
- Added the `pm-sim-forensics` command to run forensic checks using the installed project version

### 🚀 Improvements
- Improved trader-GUI handling of malformed URL escapes by returning HTTP 400 instead of crashing

### 📚 Documentation
- Added Clearing GUI setup and usage guidance and documented its API gateway and database configuration
- Updated deployment and API documentation for the Clearing GUI and read-only clearing endpoints

### 🛠 Internal
- Added REST contract, integration and GUI tests for clearing and end-of-day queries

## [v0.77.4] - 2026-11-10

Release Type: minor

### 📋 Summary
This release adds a log ledger that explains warnings and errors and suggests operator actions across the system. It also adds a clearing trade-gap query and improves startup safety and routine log handling.

### ✨ Additions
- Added `pm-log-cli explain` and `ledger` commands, with a catalog of warning and error explanations and suggested actions
- Added log-ledger explanations and suggested actions to the log GUI Explorer
- Added `pm-clearing-cli gaps` to list missing trade-feed intervals

### 🚀 Improvements
- Reduced routine log noise by avoiding TCP/IP health probes and excluding post-close order rejections from trading warning counts
- Let the scheduler idle when trading sessions are disabled
- Raised process-ending fatal messages to CRITICAL severity

### 🐛 Bug Fixes
- Fixed unreadable configuration files being treated as if symbol restrictions were disabled
- Preserved unreadable GTC state files for recovery instead of silently proceeding without them

### 📚 Documentation
- Added operator guidance for the log ledger, log explanations and clearing trade-feed gaps

### 🛠 Internal
- Added log database schema versioning and regression and end-to-end coverage for the log ledger, GUI, clearing gaps and startup recovery

## [v0.77.3] - 2026-11-09

Release Type: patch

### 📋 Summary
This release makes order-expiry behavior deterministic across live runs and audit replays. It also improves simulator-forensics reports and updates ReportLab.

### ✨ Additions
- Added optional progress output to simulator-forensics checks

### 🚀 Improvements
- Improved simulator-forensics reports with an overview of the checks and explanations for their results
- Updated audit-replay version reporting to use the current source checkout version

### 🐛 Bug Fixes
- Fixed order-expiry events varying with gateway IDs or order IDs instead of following book priority

### 🛠 Internal
- Updated ReportLab to 5.1.0
- Added regression coverage for deterministic order-expiry ordering

## [v0.77.2] - 2026-11-08

Release Type: minor

### 📋 Summary
This release adds simulated combo traders and makes dashboard participant and symbol lists easier to navigate. It also reduces noisy operational warnings and adds REST API statistics to the Dashboard GUI.

### ✨ Additions
- Added combo traders to the simulation
- Added REST API Metrics to the pm-dash GUI

### 🚀 Improvements
- Added pagination and filtering to the dashboard participant list and pagination to the symbol list
- Reduced noisy warnings by adjusting log levels for routine gateway, health and statistics messages

### 📚 Documentation
- Updated AI-trader and training guides to cover combo traders

### 🛠 Internal
- Added dashboard pagination regression tests and health-reporter logging coverage

## [v0.77.1] - 2026-11-08

Release Type: minor

### 📋 Summary
This release expands AI trading with combo-order tools and improves matching-engine garbage-collection scheduling during continuous trading. It also fixes audit replay and memory-monitor behavior.

### ✨ Additions
- Added a combo-trader preset for placing more advanced combo orders with additional legs
- Added combo cancellation support to the AI-sim ALF client
- Added engine garbage-collection scheduling that defers collection during active trading and runs it during idle or near-idle periods, with a memory backstop

### 🐛 Bug Fixes
- Fixed audit replay restart handling while the exchange is closed
- Fixed the health monitor warning about expected memory growth when continuous trading starts

### 📚 Documentation
- Added a performance-engineering guide covering optimizations made to EduMatcher
- Documented combo cancellation support and updated AI-trader guidance

### 🛠 Internal
- Added regression tests for garbage-collection scheduling, audit replay, monitor behavior and combo-trader workflows

## [v0.77.0] - 2026-11-08

Release Type: major

### 📋 Summary
This release changes drop-copy sequencing to support independent per-gateway gap detection and replay. It also improves event delivery and auction-expiry reporting, adds bulk alert acknowledgement, and refines training and index workflows.

### ⚠️ Breaking Changes
- Changed drop-copy sequence numbers from a process-wide counter to per-gateway counters and made `gateway_id` required for replay; consumers must track sequence state per gateway and provide the gateway ID when requesting replay

### ✨ Additions
- Added bulk acknowledgement for log GUI alerts
- Added an optional reason to `order.expired` events to identify opening- and closing-auction expiries

### 🚀 Improvements
- Increased API gateway WebSocket event buffering and filtered delivery to subscribed event types, avoiding queued events clients would discard
- Improved index history, listing and restored-session phase handling

### 🐛 Bug Fixes
- Returned HTTP 409 for illegal session transitions in the REST API

### 📚 Documentation
- Updated drop-copy protocol documentation and examples for per-gateway sequence tracking
- Clarified training guidance for API-key creation and C examples, and updated the index and risk-control exercises

### 🛠 Internal
- Added regression coverage for drop-copy sequencing, auction-expiry reasons, WebSocket delivery and index restoration

## [v0.76.5] - 2026-11-07

Release Type: minor

### 📋 Summary
This release expands simulator forensics with engine decision traces and checks for order lifecycle, refusal and circuit-breaker behavior. It also fixes several order-cancellation and recovery edge cases.

### ✨ Additions
- Added forensic checks for refusal decisions, circuit-breaker transitions, order expiry and exact-scope cancellation
- Added engine decision traces for uncross pricing, all-or-none preflight and self-match prevention decisions

### 🚀 Improvements
- Improved replay timing by anchoring reruns to each input's first engine timestamp
- Preserved circuit-breaker reference windows in checkpoints and excluded tainted combo commands from reruns

### 🐛 Bug Fixes
- Fixed DAY quotes not being cancelled when their legs expire at the close
- Fixed the global kill switch leaving a hit quote's remainder in the book
- Fixed combo handling on re-seeded books and ensured matched combo legs are unlinked

### 📚 Documentation
- Expanded the simulator forensics workplan and updated order-lifecycle and engine-trace documentation

### 🛠 Internal
- Added forensic regression coverage for matching, refusals, circuit breakers, order expiry and rerun behavior
- Replaced the clearing integration test's timing-based startup assumption with subscriber-readiness synchronization

## [v0.76.4] - 2026-11-07

Release Type: patch

### 📋 Summary
This release improves API gateway throughput and reduces load from admin monitoring. It also makes the trader GUI recover its monitor state after dropped WebSocket events.

### 🚀 Improvements
- Batched API gateway engine-event processing to improve receive throughput
- Reduced event load on the admin-monitor feed and added trader-GUI monitor resynchronization after event drops

### 📚 Documentation
- Clarified API gateway monitoring and WebSocket sequencing behavior

### 🛠 Internal
- Added regression tests for API gateway batching, WebSocket sequence recovery and trader monitor resynchronization

## [v0.76.3] - 2026-11-07

Release Type: minor

### 📋 Summary
This release expands the configuration GUI with faster participant and symbol workflows and better support for modular configuration files and credentials.

### ✨ Additions
- Added CSV and JSON import/export for participant and symbol lists
- Added configuration GUI support for included YAML files and importing external credential files
- Added automatic API-key generation for selected participants

### 🚀 Improvements
- Renamed the participant creation button to “Add participant”

### 📚 Documentation
- Updated the configuration GUI guide with import/export, include-file and API-key workflows

### 🛠 Internal
- Added tests for participant and symbol file handling, included YAML files and API-key generation

## [v0.76.2] - 2026-11-07

Release Type: patch

### 📋 Summary
This release improves console recovery, simulator throughput and operator guidance. It also clarifies clearing-volume semantics and fixes quote-leg counts for ordinary order fills.

### 🚀 Improvements
- Increased simulator order throughput to support approximately 3 million orders per day
- Reduced deployment-screen flicker while parallel Podman image downloads are in progress

### 🐛 Bug Fixes
- Fixed admin and ALF consoles remaining open after losing their engine connection
- Fixed ordinary order fills appearing as quote legs in ALF console status counts

### 📚 Documentation
- Clarified combo self-match prevention behavior, admin identity requirements and safe reset scopes
- Explained that clearing symbol totals count activity for both trade counterparties, unlike market volume

### 🛠 Internal
- Added regression coverage for console disconnect handling, quote-leg tracking and gross clearing totals

## [v0.76.1] - 2026-11-06

Release Type: minor

### 📋 Summary
This release expands the sample company database and improves engine recovery and risk-control behavior. It also updates the getting-started and training guides.

### ✨ Additions
- Added 100 fictional Nordic companies to the company database and S300 simulation reference data

### 🚀 Improvements
- Updated `pm-opctl-cli` to wait for `pm-audit` readiness before starting the engine

### 🐛 Bug Fixes
- Fixed combo child orders not being persisted and restored correctly across engine restarts
- Fixed disconnect and participant kill-switch paths leaving partially filled quote remainders resting in the book

### 📚 Documentation
- Updated the quick-start, installation and training guides with corrected setup steps, examples and troubleshooting guidance

### 🛠 Internal
- Added regression and integration coverage for audit startup readiness, combo persistence and quote-remainder cancellation

## [v0.76.0] - 2026-11-05

Release Type: major

### 📋 Summary
This release makes large configurations easier to maintain with modular YAML files and external API gateway credentials. It also adds REST order-book snapshots and improves configuration generation, verification and deployment tracking.

### ✨ Additions
- Added top-level `include:` support across authored-configuration readers, with validated merging and source-file tracking
- Added `credentials_file` support for API gateway credentials and `pm-config-gen --api-keys-for` to write seeded keys to those files
- Added `GET /book` and `GET /book/{symbol}` REST endpoints for order-book snapshots

### 🚀 Improvements
- Updated `pm-config-gen --split` and `pm-new-symbol` to create and update symbol and participant include files
- Extended configuration verification, display, digest, deployment and staleness checks to account for included files and attribute findings to their source
- Hardened include-file handling for protected filenames and preserved file permissions

### 📚 Documentation
- Documented modular configuration, split workflows, external API credentials and REST order-book snapshots
- Added a Python order-book snapshot example and updated the REST API specification

### 🛠 Internal
- Added automated and end-to-end coverage for configuration includes, external credentials and REST order-book snapshots

## [v0.75.0] - 2026-11-05

Release Type: major

### 📋 Summary
This release hardens the ALF gateway and log server against malformed input, slow clients and shutdown data loss. It also improves scheduler recovery and market-maker quote cleanup, adds drop-copy client examples, and makes skipped startup seed quotes visible in the audit trail.

### ⚠️ Breaking Changes
- Enforced ALF gateway IDs consisting of a letter followed by up to 31 letters, digits or underscores for logon and position queries; update integrations using other ID formats
- Added configuration-verifier error `M033` when market-data, post-trade or drop-copy idle timeouts do not exceed twice their heartbeat intervals; correct these settings before deploying configurations

### ✨ Additions
- Added Python and C DC1 subscriber examples with parsers, sequence checks and per-symbol fill, quantity and VWAP summaries
- Added `system.quote_seed_skipped` events when `seed_once` prevents a startup seed from replacing a restored active quote
- Added `make sim-forensics` to run the slow forensic checks against the default simulation data directory

### 🚀 Improvements
- Hardened ALF handling of malformed engine messages, out-of-range values and prices, and avoided decoding order events for participants not logged on to the gateway
- Increased ALF receive buffering and improved sequence-gap detection, bounded closing-session lifetimes, and preserved complete lines and participant-specific events under output backpressure
- Improved log-server write backpressure, bounded historical backfill work and aligned filtering between historical and live log delivery
- Aligned line-gateway heartbeat and idle-timeout defaults to 2 and 20 seconds respectively

### 🐛 Bug Fixes
- Fixed ALF shutdown dropping queued replies and order events instead of attempting to drain them
- Fixed log-server shutdown leaving acknowledged log messages unwritten
- Fixed the scheduler repeatedly requesting illegal transitions when the engine starts in an unexpected phase; it now reconciles through the shortest legal path while preserving early auction phases
- Fixed quote cancellation refusing to remove a partially filled quote's resting remainder after its active quote entry was removed
- Fixed startup seed quotes leaving restored, inactive quote remainders alongside the new seed
- Fixed REST examples that no longer matched the current API behavior and closed leaked SQLite connections in parametrized log-filter tests

### 📚 Documentation
- Updated ALF protocol and operator guidance, gateway timeout configuration, log-server behavior and SQLite schema documentation
- Added DC1 client usage instructions, refreshed REST examples and clarified startup seed replacement of quote remainders

### 🛠 Internal
- Added regression coverage for ALF input bounds, event routing, overflow and shutdown, log-server durability, scheduler reconciliation and quote recovery
- Updated simulation forensics to account for skipped seeds and quote-remainder cancellation, and added a Copilot instruction requiring deterministic database connection cleanup

## [v0.74.0] - 2026-11-05

Release Type: major

### 📋 Summary
This release aligns the CALF, RALF and drop-copy line gateways around consistent connection and session behavior. It also improves replay correctness, adds configurable connection limits and brings client examples and protocol documentation in line with the implementation.

### ⚠️ Breaking Changes
- Changed CALF error text from `MSG` to `DETAIL`, changed invalid `HELLO` replies to `AUTH_REQUIRED`, and added `TS` to `PONG`; update clients that depend on the previous wire format
- Added `max_connections` settings to RALF and drop-copy gateway configuration, with config-generator overrides for market-data, post-trade and drop-copy gateways

### 🚀 Improvements
- Standardized line-gateway connection deadlines, close responses and grace periods, and made slow-client and connection-limit behavior consistent
- Added a 4096-byte inbound line limit and explicit `peer_reset` handling across line gateways
- Improved CALF and RALF replay responses to report unavailable sequence ranges instead of silently returning an empty replay

### 🐛 Bug Fixes
- Fixed duplicate CALF trades consuming sequence numbers and creating false replay gaps
- Fixed replay requests beyond the available stream being treated as successful

### 📚 Documentation
- Updated CALF and RALF specifications, gateway and configuration guides, and client examples to match the aligned behavior
- Added the line-gateway alignment workplan and formal-specification checks against gateway behavior

### 🛠 Internal
- Added regression coverage for gateway connection lifecycle, replay, configuration, client examples and specification conformance

## [v0.73.0] - 2026-11-05

Release Type: major

### 📋 Summary
This release strengthens audit evidence and replay so operators can verify the integrity of recorded sessions, investigate queue position, and reproduce engine behavior. It also closes audit-trail completeness gaps and documents an evidence-focused testing methodology.

### ⚠️ Breaking Changes
- Added `ts_ns` to `order.ack` and `order.fill`, and `tick_decimals` to messages carrying tick prices; update strict message schemas and consumers
- Rejected reference reloads when the active startup config is not recorded in the audit trail; deploy a compiled config and restart to apply changes

### ✨ Additions
- Added `pm-audit-cli verify` to check daily audit data against an append-only, hash-chained evidence manifest
- Added `pm-audit-replay rerun` for replaying recorded engine inputs and `queue` views for order- and level-level queue analysis
- Added `system.gateway_reject` audit events for gateway-local authentication, role and rate-limit refusals

### 🚀 Improvements
- Improved recorder durability with periodic fsync, recorder-start markers and missed-message tracking
- Improved replay handling of engine restarts, silent-gateway timeouts, sequence gaps and missing startup configuration
- Improved queue reconstruction to account for stop orders and strengthened audit-manifest recovery after torn writes

### 🐛 Bug Fixes
- Fixed gateway refusals being combined across peer hosts and audit tails not being synchronized when the recorder was otherwise quiet
- Fixed replay accepting runs with a proven sequence hole and corrected reruns across engine restarts

### 📚 Documentation
- Added audit-trail completeness and test-methodology workplans, an “Answering a Dispute” guide and an Audit-Replay acceptance checklist
- Updated audit-trail, replay and message-reference documentation for the new evidence and analysis capabilities

### 🛠 Internal
- Added regression tests for evidence manifests, recorder durability, gateway refusals, reruns, queue views and sequence-gap handling

## [v0.72.0] - 2026-11-04

Release Type: major

### 📋 Summary
This release completes fixes K11–K18 from the key-component review for the gateways and hot paths. The BALF and API gateways now handle engine restarts and request correlation correctly. Gateway configuration parsing is stricter, and the engine, clearing, index, statistics and API gateway avoid several quadratic or full-scan costs. Auction uncrosses now apply self-match prevention when choosing the price, so the book never opens crossed.

### ⚠️ Breaking Changes
- Made the ALF, BALF, API, drop-copy, market-data, RALF gateway and log-server configurations reject fractional values for integer settings (for example `port: 5565.9`), as well as `NaN`, infinite and boolean numeric values, instead of silently truncating or accepting them; fix any such values in `engine_config.yaml` before upgrading
- Changed the BALF gateway to send `LOGON_ACK` only after the engine returns symbol metadata; a logon can now be rejected with `SYMBOLS_UNAVAILABLE`, so BALF clients must handle that rejection and retry
- Changed the BALF and API gateways to log out or de-authenticate sessions when `pm-engine` restarts, so clients must log on again instead of continuing on a session the engine no longer holds

### 🚀 Improvements
- Made auction price selection and the uncross apply self-match prevention in one shared walk, so the published indicative matches the uncross, and cancelled a gateway's still-crossed pairs after the uncross so no auction leaves a crossed book
- Made the ALF gateway wait for socket write readiness under backpressure instead of busy-spinning, and drop sessions on permanent socket errors
- Limited how many engine events the BALF gateway drains per loop iteration, so heartbeats and idle timeouts still run during a flood, and removed unused subscriptions
- Moved API gateway history SQLite queries off the event loop, so a slow query no longer stalls other requests
- Reduced hot-path cost with a single-pass auction equilibrium scan, a symbol-indexed clearing re-mark, a deque-based stop-order cascade, a cached index aggregate capitalisation, a shared API gateway last price and a covering `trade_log(symbol, quantity DESC, ts)` index for `pm-stats` rehydration

### 🐛 Bug Fixes
- Fixed BALF orders received before symbol metadata arrived being priced with the default two-decimal tick scale
- Fixed pipelined BALF cancels and amends overwriting each other's pending request, so only one received a correlated reply; requests now carry a per-request tag
- Fixed BALF `EVICT_OLD` not evicting a session that was still waiting for engine authentication
- Fixed the API gateway sending a read-only session's raw API key on the engine bus as a correlation ID; it now uses a hashed `RO<16 hex>` ID
- Fixed an API gateway `replace` whose replacement failed after a successful cancel; a retry with the same idempotency key now resumes at the replacement instead of cancelling again and leaving no order
- Fixed concurrent index rebalances receiving each other's acknowledgements, and false `ReplayMiss` errors when replaying one symbol's trades interleaved with other symbols
- Fixed the ALF gateway keeping symbols from before an engine restart after a new symbol snapshot arrived
- Fixed idempotency entries released by a failed attempt blocking expiry of all later entries, and a full engine queue during BALF logon leaving the session waiting until timeout
- Fixed integer configuration strings longer than 2^53 being rounded to a different number

### 📚 Documentation
- Added a detailed explanation of self-match prevention in an auction uncross to the order book deep dive, and updated the risk-controls and architecture overview pages
- Updated the BALF gateway guide with the delayed `LOGON_ACK`, `SYMBOLS_UNAVAILABLE` and engine-restart logout behaviour
- Updated the API gateway and REST documentation on API-key handling and resumable `replace` operations
- Documented the new `trade_log` covering index in the SQLite schema reference

### 🛠 Internal
- Added regression tests for K11–K18 and the post-review fixes, a cross-gateway engine-restart contract test, a guard that fails if `session.api_key` is used outside its allowed places, and cost assertions for the hot paths
- Added a shared strict numeric coercion module for configuration parsing
- Extended the reference matcher and simulation forensics matching checks to model self-match prevention in auctions

## [v0.71.0] - 2026-11-04

Release Type: major

### 📋 Summary
This release fixes the high- and medium-severity findings K1–K10 from the key-component review across the auction, engine, clearing, index and statistics services. It also prevents auction prints from tripping circuit breakers and makes index state survive restarts. The statistics database moves to schema version 11, so `pm-stats` needs a new database file.

### ⚠️ Breaking Changes
- Raised the `pm-stats` database schema to version 11, keying `index_level_snapshots` on an arrival sequence; `pm-stats` refuses an existing version 10 `stats.db`, so move or delete it and let `pm-stats` create a new one
- Made `pm-clearing` exit with an error at startup when it cannot restore stored positions instead of continuing with an empty ledger that would overwrite them on the next flush

### 🚀 Improvements
- Made the `pm-index` state file the authority for the live index: runtime `add`, `delist`, split, issuance and rebalance changes now survive a restart without `--reset` or a configuration change, and a differing configured constituent list only logs a warning
- Persisted index state on every phase change, on shutdown and at most every 30 seconds while prices move, using an atomic staged write so a crash cannot leave an unreadable state file
- Made `pm-clearing` duplicate-trade protection durable and keyed on the trade ID, so a replayed trade is not applied twice after a restart, cache eviction or a changed timestamp
- Converted stored positions, average costs, marks and pending daily totals when a symbol's tick precision changes, so one position or daily row never mixes two price scales
- Ranked and summed clearing exposure and symbol queries in currency rather than raw ticks, without requiring SQLite math functions
- Added the `--jobs N` option to simulation forensics to run checks in parallel processes, defaulting to one per CPU
- Reduced auction self-match and OCO simulation cost from about 439 ms to about 15 ms per indicative calculation for 3,000 resting orders

### 🐛 Bug Fixes
- Fixed auction uncrosses filling both legs of an OCO order and matching orders from the same gateway despite self-match prevention; the published indicative quantity now matches the uncross
- Fixed the closing auction leaving crossed interest when self-match prevention or OCO cancellation consumed the whole overlap
- Fixed OCO siblings cancelled in an auction being reported as `SELF_MATCH_PREVENTED` when self-match prevention was off
- Fixed all-or-none combo orders being partially executed when part of the available liquidity was blocked by self-match prevention, and resting crossed against their own gateway's orders
- Fixed iceberg orders sent without `displayed_qty` resting with no visible quantity; the engine now derives the displayed slice and ignores any client-supplied value
- Fixed auction prints tripping a circuit breaker, which could halt a symbol again immediately after the reopening that ended a halt; auction prints now only join the reference window
- Fixed the halt resume message being sent in an order that could tell clients a symbol had resumed while it was still halted
- Fixed a failed clearing database flush applying trades to the in-memory ledger twice on retry, and a failed timer flush stopping all later retries
- Fixed malformed gateway authentication or disconnect messages stopping the clearing receive loop
- Fixed a runtime `add` or `delist` making `pm-index` unable to start, and fixed restarts losing constituent share counts and last prices
- Fixed delisting the last index constituent emptying the calculator, `NaN` or infinite prices reaching the published index level, and malformed admin commands stopping the index command handler
- Fixed rebalance commands silently truncating fractional or boolean share counts, and partly applied rebalances not being persisted
- Fixed duplicate trades being counted in `pm-stats` daily volume, turnover and VWAP before the duplicate was discarded
- Fixed index updates in the same millisecond being lost from statistics snapshots and from the rollup rebuilt after a restart
- Fixed book snapshots near a trading-day boundary being filed under the receipt day instead of the event day, and the first price change after a `pm-stats` restart being empty

### 📚 Documentation
- Updated the operator guide on market-index state files, index administration and circuit-breaker behaviour for auction prints
- Updated the statistics and SQLite schema documentation for schema version 11
- Added the key-component review findings and the K0–K19 fix workplan with a post-commit review of K1–K10

### 🛠 Internal
- Added a shared test harness for restarts, failure injection, multiple actors and malformed values, with new engine invariants for OCO, self-match prevention and visible iceberg quantities
- Added regression tests for every K1–K10 finding and for the post-commit review fixes
- Fixed SQLite connection leaks in the support-harness and clearing tick-precision tests

## [v0.70.0] - 2026-11-02

Release Type: major

### 📋 Summary
This release makes participant configuration generation stricter and improves simulation forensic scan performance. It also updates configuration examples and documentation.

### ⚠️ Breaking Changes
- Removed the description field from `pm-config-gen --participants` specifications; move descriptions to repeatable `--participant-desc "ID:TEXT"` arguments
- Required participant IDs passed to `pm-config-gen` to start with an uppercase letter and contain only uppercase letters, digits and underscores, with a maximum of 32 characters; update IDs previously accepted or automatically uppercased

### 🚀 Improvements
- Improved simulation forensics performance when scanning order events

### 🐛 Bug Fixes
- Fixed generated configuration command comments losing quotes around arguments containing spaces
- Fixed unquoted participant descriptions being silently interpreted as additional participant IDs

### 📚 Documentation
- Updated configuration-generation guidance and examples, clarified participant terminology and added a clearing GUI design proposal

### 🛠 Internal
- Updated generated reference configurations and added regression tests for participant parsing and command rendering

## [v0.69.3] - 2026-11-02

Release Type: patch

### 📋 Summary
This patch improves recovery after intraday restarts and reduces false positives in simulation forensics.

### 🐛 Bug Fixes
- Fixed startup book snapshots missing restored last prices after order recovery
- Fixed restarted AI traders reusing order tags and OCO or combo identifiers from earlier runs
- Fixed simulation forensics reporting false mismatches after restarts or when completed OCO group identifiers are reused

### 🛠 Internal
- Added regression coverage for startup snapshots, AI trader tags and restart-aware forensic checks

## [v0.69.2] - 2026-11-02

Release Type: patch

### 📋 Summary
This patch reduces false memory-growth alerts and fixes the trader GUI administrator drawer.

### 🚀 Improvements
- Updated trader GUI administrator labels and help text to use participant terminology

### 🐛 Bug Fixes
- Fixed the administrator participant drawer being partially hidden, making its close button inaccessible
- Reduced false degraded-status alerts from small memory increases and growth that has levelled off
- Fix a OHLC graph error that on busy days could limit the graph to only the start of the day

### 🛠 Internal
- Added regression coverage for memory-growth detection and updated administrator GUI tests

## [v0.69.1] - 2026-11-02

Release Type: major

### 📋 Summary
This release aligns compiled engine configuration and Python names with the existing participant terminology. It also adds valuation examples and updates development tooling.

### ⚠️ Breaking Changes
- Renamed the compiled engine configuration field `fix_gateways` to `participants`; recompile and deploy existing configurations with `pm-config-deploy` before restarting upgraded processes. Authored YAML continues to use `participants`
- Renamed the Python configuration class `FixGatewayConfig` to `ParticipantConfig`, `EngineConfig.fix_gateways` to `participants`, and `allowed_fix_gateways` to `allowed_participants`; update Python integrations using these names

### 📚 Documentation
- Added Nimbus valuation examples and reorganized the existing Verisure examples into their own directory
- Updated engine architecture documentation and refreshed generated configuration examples

### 🛠 Internal
- Updated pytest to 9.2, flake8 to 7.5 and mypy to 2.4, and registered the probabilistic test markers required by strict marker selection
- Fixed unclosed SQLite and CSV resources in end-of-day tests
- Fixed a test that depended on host date but calculated deadline using exchage timezone

## [v0.68.0] - 2026-11-01

Release Type: major

### 📋 Summary
This release adds end-of-day settlement, statements and housekeeping, with automatic catch-up through the scheduler. It also adds clearing close snapshots and an administrator gateway detail view.

### ⚠️ Breaking Changes
- Expanded `pm-opctl-cli clear --all` to remove the settlement ledger, statements and backups; update reset scripts or preserve those files before using it. `clear --state` retains them
- Enabled `pm-eod run --pending` in the built-in default and AI simulation scheduler profiles; review custom profiles and existing close automation to avoid unintended settlement or duplicate housekeeping

### ✨ Additions
- Added `pm-eod` to settle daily changes in trader equity into a zero-sum ledger, produce individual statements, an exchange summary and payment instructions, and inspect run status and balances
- Added end-of-day audit archiving, log compression and database backups with configurable retention, plus dry-run, pending-day catch-up and recovery commands
- Added clearing position snapshots at session close and `pm-clearing-cli snapshots` for querying them
- Added `pm-scheduler --on-close` and `--on-close-delay` for running a command after the market closes
- Added a trader GUI administrator gateway drawer showing live gateway figures, working orders and recent events

### 🚀 Improvements
- Improved settlement catch-up to process closed dates in order and take one backup per multi-day run; simulation profiles keep fewer backups and omit `stats.db` from them
- Added atomic settlement recomputation with `--redo`, which replaces the selected date and removes later settlements for subsequent catch-up
- Improved settlement performance by reading the relevant day's trades and snapshot dates through indexes

### 🐛 Bug Fixes
- Fixed engine startup before market open being mistaken for a trading-day close
- Fixed later restarts overwriting a finalized clearing close snapshot
- Fixed statements including symbols that had long since stopped contributing to a participant's position

### 📚 Documentation
- Added operator and participant guides to settlement, statements, housekeeping and recovery, including a worked example
- Added a hands-on closing-the-day training chapter and updated scheduler and simulation guidance

### 🛠 Internal
- Added settlement, clearing snapshot, scheduler-hook and administrator gateway drawer tests

## [v0.67.0] - 2026-11-01

Release Type: major

### 📋 Summary
This release replaces the misleading book-heap garbage percentage with a compaction-relative health metric and improves shutdown ordering to protect final engine events. It also refreshes container deployment guidance and reduces false positives in simulation forensics.

### ⚠️ Breaking Changes
- Replaced the `monitor.thresholds.heap_garbage_pct` configuration rule with `heap_bloat_ratio`; update existing configurations and `pm-config-gen --monitor-threshold` arguments to use ratio thresholds rather than percentages. The new defaults are 1.5 for warning and 3.0 for critical
- Renamed the engine metric `engine.book_heap_garbage_pct` to `engine.book_heap_bloat_ratio` and the book health snapshot field `heap_garbage_pct` to `heap_bloat_ratio`; update external monitoring and health API consumers to use the new names and dimensionless ratio

### 🚀 Improvements
- Improved book-heap health monitoring to measure heap size against the compaction bound instead of warning during normal accumulation of stale entries
- Improved `pm-opctl-cli stop` to wait for gateways and other processes, then the engine, recorders and finally the log server in order

### 🐛 Bug Fixes
- Fixed book heaps growing without compaction after priority-losing amendments and iceberg replenishments
- Fixed clearing potentially losing engine messages during shutdown by draining its feed before exiting
- Fixed simulation forensics reporting false mismatches for fills ahead of clearing and crossed books while a symbol is halted

### 📚 Documentation
- Updated container and Compose deployment guidance, including the AI simulation image and networking layouts
- Documented coordinated process shutdown and the new heap-health metric

### 🛠 Internal
- Added regression coverage for heap compaction and health metrics, ordered shutdown and clearing feed draining

## [v0.66.3] - 2026-11-01

Release Type: minor

### 📋 Summary
This release strengthens configuration validation and adds missing API gateway timeout controls to the configuration GUI. It also refreshes operator guidance and speeds up the build workflow.

### ✨ Additions
- Added detection of unknown configuration keys in engine settings, helping catch misspelled options before they are silently ignored
- Added API gateway engine-authentication, engine-reply and acknowledgement timeout fields to the configuration GUI

### 🐛 Bug Fixes
- Fixed configuration verification reporting false positives and missing configuration errors, including market-maker spread checks that now use the effective gateway- and symbol-specific limits

### 📚 Documentation
- Updated operator and reference documentation for configuration, verification and exchange operations

### 🛠 Internal
- Improved build-script parallelism and added coverage for the updated build workflow and configuration-verifier behavior
- Use top-level `data/` for configuration used by `gen_verification_set.py` to generate the empty config used by `verify_matching.sh` to do a comparison with a "paper" matching and  what the engine actually
produces.

## [v0.66.2] - 2026-10-31

Release Type: patch

### 📋 Summary
This patch improves log-server startup reliability so client processes are less likely to miss a server that is still starting.

### 🐛 Bug Fixes
- Fixed client processes permanently falling back to stdout when the log server was still starting by retrying discovery and starting the server before other profile processes

### 🛠 Internal
- Added regression tests for delayed log-server startup and process start ordering

## [v0.66.1] - 2026-10-31

Release Type: minor

### 📋 Summary
This release expands practical order-type and exchange training and aligns the exercises with current engine behavior. It also improves console handling of combo and OCO children and fixes administrator command acknowledgements and configuration-verifier defaults.

### ✨ Additions
- Added `LEGn.STOP` parsing to the ALF console for conditional combo legs, with exact symbol tick conversion and positive-quantity validation
- Added a BALF exercise for amending an order and receiving fills

### 🚀 Improvements
- Improved the ALF console's order cache to display acknowledged combo and OCO children and reflect OCO sibling cancellations

### 🐛 Bug Fixes
- Fixed gateway and global kill switches, quote cancellation and reference reload reporting command timeouts despite successful execution because their acknowledgement topics were not subscribed
- Fixed index commands failing immediately while their connection to `pm-index` was still establishing by retrying sends within the command timeout
- Fixed refused amendments and cancellations incorrectly marking resting orders as rejected in the ALF console
- Fixed administrator volume output expecting a symbol mapping instead of the current list-shaped response
- Fixed the configuration verifier treating an omitted `sessions_enabled` as false and rejecting enabled sessions without an explicit schedule; the default now matches the engine and M004 explains the scheduler's built-in timetable as an informational finding

### 📚 Documentation
- Expanded the order-type reference with selection guidance, required and forbidden fields, session-phase behavior, worked examples and trading-strategy trade-offs
- Updated training chapters for current startup, market-making, amendment, cancellation, risk-control, index, valuation and API behavior
- Made auction exercises explicitly operator-driven, with unmatched orders submitted before uncrossing, exact expected fills and expiry outcomes, and a worked GTC participation exercise
- Clarified combo and OCO behavior and updated ALF, BALF and REST training commands and checkpoints
- Brought reference- and order book deep dive books up to date to match latest code base 

### 🛠 Internal
- Added regression coverage for awaited acknowledgement subscriptions, index connection retries, conditional combo parsing, console order-state updates, volume rendering and configuration-verifier session defaults

## [v0.66.0] - 2026-10-31

Release Type: major

### 📋 Summary
This release establishes a typed REST/WebSocket v1 contract with consistent errors, safe asynchronous writes and expanded administrator controls. It also corrects audit shutdown and replay behavior and extends hands-on OCO and combo strategy training.

### ⚠️ Breaking Changes
- Moved WebSockets to `/ws/private`, `/ws/market-data`, `/ws/admin/monitor` and `/ws/admin/sim` under the API prefix; update clients using the previous socket URLs
- Reorganized administrator routes around `/admin/market`, `/admin/symbols/{symbol}` and `/admin/gateways/{gateway_id}`; removed redundant aliases, renamed `/quotes/bootstrap` to `/quotes` and `/history/index-ids` to `/history/indexes`, and moved order audit queries to `/admin/orders/{order_id}/audit`. Update clients using the [REST API Reference](docs/books/protocols-and-clients/part-2-specifications/060-rest-and-websocket.md)
- Standardized REST failures on the shared error envelope without its former `reason` field; validation and history-filter errors return `400`, missing or invalid bearer keys return `401`, and administrator action refusals return `409` with action-specific codes
- Standardized response models, collection counts, pagination cursors, structure identifiers and bootstrap fields; bootstrap collections are flattened, `/status` no longer exposes cache counters, and generated SDK operation IDs use stable handler names
- Changed acknowledgement timeouts for sent writes to `202` with `ack_timeout: true` and the tracking identifier rather than `503`; update retry handling and reconcile pending outcomes instead of blindly resubmitting. Replace retains `503 ENGINE_TIMEOUT` when its cancellation outcome is unknown
- Enforced one per-order-type field rule across REST, ALF, BALF and the engine; remove fields a type does not use and supply required prices and triggers. ICEBERG legs and TRAILING_STOP combo legs are refused, and index rebalance requests no longer accept `reason`
- Changed history index-event `from` and `to` filters from Unix seconds to ISO-8601 timestamps or dates
- Replaced engine OCO, combo and quote submit acknowledgements used for cancellation with dedicated `oco.cancel_ack`, `combo.cancel_ack` and `quote.cancel_ack` events; update direct bus and private-WebSocket consumers. Existing ALF cancellation frames remain unchanged
- Changed audit replay's canonical ordering and packed `sort_key` to use publisher runs and `eseq`; update consumers decoding the key and rebuild older replay indexes

### ✨ Additions
- Added optional `Idempotency-Key` support for order, OCO, combo and quote submissions and order replacement, including concurrent duplicate suppression, replayed responses and conflicting-key rejection
- Added `wait=ack` for structure submissions and cancellations, with request-tagged cancel outcomes, rejection codes and cancelled child-order IDs
- Added REST administrator market halt/resume, symbol reopening with dry-run support, symbol-scoped gateway kill switches, quote-only cancellation, authoritative per-gateway order queries, price-level drill-down and daily volume
- Added publisher-wide `ESEQ_GAP` and `ESEQ_DISCONTINUITY` audit-replay findings and exposed `eseq` and `publisher_run` in machine-readable beats

### 🚀 Improvements
- Added runtime response validation and generated REST payload models from the message specification, preserving omitted engine fields rather than replacing them with nulls
- Opened session and halt reads to read-only keys and included those views in read-only bootstrap responses
- Improved administrator scoped cancellation to retain the operator's identity in the audit trail and work when the target gateway is disconnected
- Improved order replacement by checking symbol readiness before cancellation, preventing symbol changes and correlating cancellation refusals before submitting a replacement

### 🐛 Bug Fixes
- Fixed audit shutdown losing in-flight end-of-day checkpoints by draining until `system.eod`, and corrected G3 forensics checkpoint-round selection
- Fixed audit replay placing republished gateway-originated messages ahead of earlier engine publications by ordering on `eseq` within startup runs instead of ULID timestamps
- Fixed REST order reads returning stale cached success on engine timeouts and bootstrap positions appearing flat after gateway restart
- Fixed trader GUI actions reporting unsent requests as awaiting confirmation instead of reporting the failure
- Fixed quote cancellation acknowledgements confusing market-maker bot state and statistics with quote submissions, and corrected cancellation notifications in the trading GUI
- Fixed ALF combo legs reporting a hard-coded tick scale instead of their symbol's actual precision
- Fixed `/healthz` returning success when the gateway reports unhealthy status

### 📚 Documentation
- Added a normative WebSocket reference covering authentication, event catalogues, sequencing, slow-consumer drops, subscriptions and recovery
- Updated the REST specification and client migration guidance, and consolidated the operator API guide around concepts with links to the normative contracts
- Added runnable Python examples for order lifecycle and safe retries, history pagination, private-stream recovery, market-data replay and administrator halt/reopen workflows
- Expanded combo training from six to fifteen exercises covering hedge ratios, pair exits, baskets, OCO partial fills and stop variants, execution depth, conditional legs, SMP, amendments, auctions and recovery
- Updated audit-replay guidance for publisher ordering, output interpretation and current anomaly coverage

### 🛠 Internal
- Added a committed OpenAPI contract, `make openapi` and `make openapi-check`, with CI drift checks and tests holding REST and WebSocket documentation to the implementation
- Added shared per-type order-field validation and cross-transport rejection-code parity coverage
- Added real-exchange end-to-end checks for REST examples and improved teardown to wait for service ports before starting the next scenario
- Expanded audit shutdown, replay ordering, structure-cancel acknowledgement, administrator control and GUI regression coverage
- Fixed the audit metrics test's infinitely readable socket mock with a finite stream covering normal and shutdown-drained EOD receipt

## [v0.65.6] - 2026-10-30

Release Type: minor

### 📋 Summary
This release reduces rendering and live-event processing overhead in the trading GUI's administrator views and makes large risk tables easier to navigate. It also increases the default 300-symbol simulation's order budget.

### 🚀 Improvements
- Reduced Monitor Log and System Dashboard update overhead by batching live events, bounding retained order state, virtualizing monitor rows, and isolating the dashboard's recent-events feed
- Added a shared symbol filter and pagination with 15, 30, or 50 symbols per page to the per-symbol collar and circuit-breaker tables
- Consolidated administrator symbol information into Risk Controls and removed the redundant Symbol Management page and navigation entries
- Increased the 300-symbol simulation's swarm budget from 80 to 120 order actions per second, targeting about 1.5 million orders per trading day

### 📚 Documentation
- Updated trading GUI guidance and help text for the consolidated Risk Controls view
- Updated the simulation setup documentation to reflect the higher order-action budget

### 🛠 Internal
- Added regression coverage for monitor event batching, terminal-order eviction, virtualized rendering, and dashboard updates
- Expanded risk-table tests for filtering, pagination, and consolidated symbol information

## [v0.65.5] - 2026-10-30

Release Type: minor

### 📋 Summary
This release adds containerized web applications for pipx-installed exchanges and a guided container upgrade command. It also expands the REST API's Swagger documentation with realistic examples and clearer endpoint descriptions.

### ✨ Additions
- Added `install.sh --guis` to deploy all six prebuilt web applications from GHCR alongside a pipx-installed exchange, without containerizing the exchange itself
- Added `edumatcher.sh upgrade` and `--upgrade` to discover the newest release, confirm interruptions to running containers, and upgrade images while preserving data and whether the installation was running

### 🚀 Improvements
- Improved container upgrades by downloading replacement images before stopping services, leaving a running installation untouched if the download fails, and removing unused images from the previous release
- Added automatic read-only API key discovery, read-only host data mounts, and host exchange process status for GUI-only installations

### 📚 Documentation
- Expanded Swagger documentation with realistic response and request examples, endpoint summaries, shared error envelopes, and authentication and asynchronous order-entry guidance
- Documented pipx exchanges with containerized web applications, host connectivity and troubleshooting, and container upgrade behavior across installation and operator guides

### 🛠 Internal
- Added OpenAPI coverage for endpoint examples, error documentation, request bodies, and generated message validation
- Fixed the topic-literal migration checks by using generated topic helpers in lifecycle examples, with regression coverage preserving the rendered topics
- Updated deployment tests for GUI-only installation support

## [v0.65.4] - 2026-10-29

Release Type: patch

### 📋 Summary
This release fixes race condition in tests that could sometimes fail depending on in which order
ndist would run the tests.

### 🐛 Bug Fixes
-  Monkeypatch saves and restores the clock's high-water mark before `test_old_gtc_orders_come_back_and_still_trade`


## [v0.65.3] - 2026-10-29

Release Type: patch

### 📋 Summary
This release fixes reopening after an administrator resumes halted symbols, closes collar and all-or-none combo edge cases, and corrects simulation-forensics replay and validation.

### 🐛 Bug Fixes
- Fixed administrator resume commands leaving crossed books after a halt by running a reopening auction before returning to continuous trading; outside a matching phase, the session's own auction performs the uncrossing
- Fixed live OCO and combo legs bypassing price collars; a collar breach now rejects the whole submission before any leg enters a book, while market-maker quotes and configuration-seeded combos remain exempt
- Fixed held-back all-or-none combos leaving a marketable leg crossed with the book during continuous trading by rejecting the combo without posting its legs
- Fixed simulation-forensics reruns using replay-time rather than recorded trade times for circuit-breaker reference windows, and processing unrelated breaker timers together
- Fixed false forensics findings caused by engine-wide auction IDs, rejected commands against existing orders, collar checks on market-maker quotes, and startup states mistaken for end-of-day closes

### 📚 Documentation
- Documented administrator reopening auctions, collar enforcement for OCO and combo legs, and rejection of held-back marketable all-or-none combos
- Updated combo-order training and simulation-forensics decisions to match the corrected engine behavior

### 🛠 Internal
- Added regression coverage for administrator resume, OCO and combo collar enforcement, all-or-none combo acceptance, and recorded-clock replay
- Updated gateway, archive, and simulation-forensics tests for the corrected edge-case behavior

## [v0.65.2] - 2026-10-29

Release Type: patch

### 📋 Summary
This release corrects session-time displays and trader tooltips, brings the standalone ALF clients examples into line with the current gateway and engine, and expands matching and end-to-end verification.

### 🚀 Improvements
- Added `session_timezone` to API bootstrap responses and used the exchange session timezone for trader and terminal clocks, dates, trade timestamps, and auction and halt times
- Improved ALF example event displays with drop-copy acknowledgements and fills, fill liquidity, and trade IDs, without double-counting drop-copy executions in local positions

### 🐛 Bug Fixes
- Fixed MARKET OVERVIEW header tooltips overlapping their icons and inheriting inappropriate table-header formatting
- Fixed Python and C ALF examples retaining the wrong average cost when a fill reverses a position
- Fixed ALF example handshake validation and timeouts, keepalive scheduling, fragmented TCP handling, and command writes
- Fixed C ALF parsing of whitespace and duplicate fields, stale cached order statuses, and mismatched multiline response terminators; reported over-capacity input instead of silently truncating it

### 📚 Documentation
- Updated ALF example, operator, training, and support-library guides with checked snippets and guidance for building applications on the Python and C examples, including keepalives, event handling, error checks, and reconnect reconciliation
- Added an order-book learning section and diagram to the website

### 🛠 Internal
- Added matching specification scenarios covering both sides of the book
- Expanded randomized invariant checks for stops, iceberg auctions, and crossing amendments
- Added real-engine lifecycle tests for both ALF example clients and compiled C behavioral regression checks
- Added in-process end-to-end trading coverage through the ALF gateway, matching engine, CALF feed, and clearing

## [v0.65.1] - 2026-10-29

Release Type: patch

### 📋 Summary
This release fixes a broken `pm-trader` login.

### 🐛 Bug Fixes
- In v0.65.0 it was not possible to login to `pm-trader` GUI due to a stricter type check on CB values. 

## [v0.65.0] - 2026-10-29

Release Type: major

### 📋 Summary
This release adds company information to the PM terminal and expands simulation-forensics coverage. It also strengthens restart/replay behavior and extends engine, audit, clearing, and gateway event contracts.

### ⚠️ Breaking Changes
- Added a required header to audit files and emit `system.startup` first on every engine start; update audit readers that expect event lines at the start of a file or assume a different startup event order
- Added an `eseq` frame to the engine message envelope; update consumers that rely on a fixed frame count or payload position
- Added `match_type` and `msg_id` columns to clearing `trade_events`; existing clearing databases without these columns are rejected at startup and must be migrated or recreated

### ✨ Additions
- Added company information and figure tooltips to the PM terminal drawer, with improved `pm-compdb-cli` table and Markdown output formats
- Added simulation-forensics coverage for audit completeness, feature coverage, immediate orders, quote replacement, indicative states, market depth, symbol isolation, crash recovery, and metamorphic reruns
- Added engine `order.triggered`, `engine.trace`, and `risk.band` messages, plus execution sequence numbers and trade match, auction, and trigger-order metadata
- Added book checkpoints for rebuilding books and replay across engine restarts
- Added audit-link and match-type data to statistics and clearing records, and end-of-day archives
- Added ALF, BALF, and API private-stream forwarding for triggered-order events
- Added simulator agent amendments, combo orders, explicit SMP, collars, breakers, stop-limit protection, and operator scheduling for risk commands
- Added forensics replay checks for amendments, combos, halts, breaker reopenings, and collars

### 🚀 Improvements
- Improved engine restart restoration of OCO links, last price, order priority, and combo data, while avoiding premature uncrossing during closed or call phases
- Improved replay correctness and performance by restoring from book checkpoints across restarts
- Improved simulator stale-order handling by amending orders and avoiding stale-order sweeps during pre-open and auction calls
- Improved company figures with explanatory tooltips and documentation

### 🐛 Bug Fixes
- Fixed engine restart handling for OCO links, restored last price and priority, and premature uncrossing
- Fixed stale-order sweeps running during pre-open and auction calls
- Fixed RALF examples to follow current per-channel sequence and EOD trade-count semantics
- Removed duplicate session-state information from the PM terminal value panel

### 📚 Documentation
- Documented company figures and their meaning
- Documented simulation-forensics pre-1.0 decisions, frozen fields, restart contracts, and test runs

### 🛠 Internal
- Added tests for company information, audit completeness, feature coverage, immediate orders, quote replacement, indicative states, market depth, symbol isolation, crash recovery, and metamorphic reruns
- Added coverage for restart restoration, checkpoints and replay, execution metadata, triggered-order gateway forwarding, and RALF example reconciliation

## [v0.64.0] - 2026-10-27

Release Type: major

### 📋 Summary
This release adds company profiles for the 300-symbol simulation, classroom network sharing, and greater visibility into good-till-cancelled orders. It also corrects auction-triggered stop processing and strengthens matching verification against an independent reference matcher.

### ⚠️ Breaking Changes
- Added the required `gtc_orders` field to the `BookStats` health-message schema; upgrade health producers and consumers together, and include the field in custom payloads and readers
- The monitor.db has schema extension to store GTC orders for statistics

### ✨ Additions
- Added `pm-compdb-cli` to initialize, query, filter, import, add, update, and delete company profiles, with table, JSON, and CSV output
- Added profiles for all 300 simulated companies, including financials, valuation ratios, management, competitive position, and company history
- Added `GET /api/v1/companies/{symbol}` and a company-information panel in the Trading Workstation's symbol drawer
- Added `edumatcher.sh share on [host-ip]` and `share off` to switch between classroom network access and private loopback bindings, with dashboard links adjusted to the host address; restart the stack after changing the setting
- Added per-symbol GTC-order counts to engine health, the `engine.book_gtc_orders` metric, and dashboard book views

### 🚀 Improvements
- Increased persistent liquidity in the simulation with a fraction of GTC orders in the contrarian, value-investor, and patient-liquidity presets
- Kept GTC orders out of normal age-based expiry and per-symbol live-order limits, while limiting each agent to one live GTC order per symbol
- Initialized the simulation's company database automatically on first startup without overwriting existing profiles
- Added configuration warning `M032` when no read-only API credential is available for dashboard schedules, terminal history, and order-book data

### 🐛 Bug Fixes
- Fixed auction-triggered stops bypassing the FIFO stop cascade used during continuous trading

### 📚 Documentation
- Documented classroom sharing, restart and firewall requirements, and the risks of exposing unauthenticated protocol gateways
- Documented company profiles, the company API, database schema, and Trading Workstation panel
- Updated GTC simulation tuning, health-message references, and matching-verification guidance

### 🛠 Internal
- Added differential fuzzing of the order book and engine against the independent reference matcher
- Generated verification-dataset expectations through the reference matcher
- Added regression coverage for post-auction stops, GTC lifetimes and metrics, company data and API access, and dashboard and trading views
- Regenerated health models and shell completions

## [v0.63.0] - 2026-10-27

Release Type: major

### 📋 Summary
This release replaces the rotating audit-trail files with one file set per trading day that `pm-audit` compresses into a verified Zstandard archive once the day is closed. Audit tools can now read any trading day with `--date`. The simulated news feed gains one-directional event stories such as fires, breakthroughs, contracts, protests and recalls, and the Order Book deep-dive chapter has been rewritten to match the current matching engine.

### ⚠️ Breaking Changes
- Removed `pm-audit --backup-count`; audit files are no longer rotated and deleted. Use `--keep-days N` to set how many days of archives are kept, and update any launch scripts or emo profiles that pass the old flag
- Changed `--date` in `pm-audit-cli` and `pm-audit-replay` to select a trading day's files in the session timezone instead of filtering the live trail by a UTC time window. `--date` can no longer be combined with an archive given as `--log-file`, or with `--follow` in `pm-audit-cli`

### ✨ Additions
- Added day-based audit files: `pm-audit` closes each trading day into numbered day parts, including at midnight when no orders arrive and at start-up after downtime
- Added `pm-audit-cli archive`, which compresses a closed day into one verified Zstandard archive (default `--level 9`, about 13:1). It accepts `--date` or `--pending` and `--keep-days` retention, and recovers safely if a run crashes at any step
- Added automatic archiving: `pm-audit` starts a low-priority archiver whenever a day closes and catches up on unarchived days at start-up
- Added the `audit.archive_errors` health metric with a matching `audit_archive_errors` monitor and dashboard rule
- Added reading of `.zst` archives and individual day parts, either by `--date` or by passing the archive or part as `--log-file`
- Added one-directional news events in the market simulation with the new kinds `OPERATIONS`, `RESEARCH`, `CONTRACT` and `ESG` (fires, outages, breakthroughs, trial results, major contracts, environmental protests, product recalls). Events are matched to fitting industries and sectors, and the size of a figure in the headline grows with the impact
- Added the `chip-race` instructor news scenario

### 🚀 Improvements
- Reworked simulated news so every headline comes from a catalogue of stories with their own impact size, and everyday headlines follow the sign of their impact
- Added day-part and archive counts, sizes and compression ratio to `pm-audit-cli health --extended --verbose`
- Changed the `ai-swarm` and `ai-sim` emo profiles to keep a week of daily audit archives (about 7 GB instead of about 25 GB of rotated files); `emo clean --all` now also removes the audit directory

### 🐛 Bug Fixes
- Fixed upcoming bank holiday names appearing in the host's locale language instead of the market country's language

### 📚 Documentation
- Rewrote the "Order Book: Deep Dive" chapter to match the current engine. It now covers the five side indexes, lazy deletion and compaction, every matcher, icebergs, stops and the stop cascade, with diagrams, worked examples and a hands-on "Learning by Debugging" section
- Corrected two inaccurate index-maintenance comments in `order_book.py`
- Documented day parts, archives, retention, manual recovery and the new `--date` behaviour in the operator guide, file-format reference and Zstandard audit design document
- Documented event news kinds, story catalogues and sentiment in the AI-traders book, operator guide and training guide

### 🛠 Internal
- Added test coverage for audit day closing, archiving and crash recovery, day-scoped reads, and an end-to-end audit trail across midnight
- Added test coverage for event news stories and their sector fit
- Made the setup-verification, health-reporter timing and holiday-name tests pass on macOS as well as Linux
- Updated `tools/verify_audit_trail.sh` for the dated audit file layout

## [v0.62.0] - 2026-10-26

Release Type: minor

### 📋 Summary
Focus for this release is the market simulation and how the automated traders iteracts with the book. The model extends to deepens simulated order books with patient liquidity and improves visibility into trading sessions and participant connections. It also records simulated value jumps and uses them to distinguish expected price responses from unexplained movements in simulation forensics.

### ✨ Additions
- Added the `patient-liquidity` AI-trader preset and `execution.offset_max` for randomized passive-order placement across multiple price levels
- Added a dashboard session-detail row with weekly trading days, phase timings, current-time indication, and upcoming bank holidays
- Added a dashboard participant-detail row with connected counts, connection-history lanes, order rates, rejects, resting orders, and connection-event totals
- Added persistent value-model jump history and forensic measurements of price responses after 60 and 300 seconds

### 🚀 Improvements
- Distributed symbols within each AI-trader preset group so each group covers distinct symbols before reusing them
- Improved price-jump forensics to count sustained moves rather than brief excursions and account for news and same-direction value-model jumps
- Added the read-only dashboard API key to the curl installer's displayed credentials

### 🐛 Bug Fixes
- Fixed forensic matching replay processing triggered stops out of the engine's FIFO order

### 📚 Documentation
- Expanded matching-engine explanations covering price-time priority, auctions, icebergs, stops, and event handling
- Corrected stale fill-or-kill and queue-priority descriptions in the books
- Documented dashboard session and participant views, patient-liquidity simulation settings, and value-jump forensics
- Added website information about IPO valuation and deployment guidance for the read-only dashboard key

### 🛠 Internal
- Added regression coverage for deeper simulation books, value-jump recording, forensic checks, and dashboard views
- Fixed a duplicate trader identifier in test coverage
- Added an automatically created `value_jumps` table to the market-simulation news database without requiring manual migration

## [v0.61.0] - 2026-10-26

Release Type: major

### 📋 Summary
This release corrects combo-order failure handling during entry and makes website uploads reliable for large download directories. It also checks release-tool prerequisites before development-environment setup continues.

### ⚠️ Breaking Changes
- The ACK from any combo order submisson will always be sent first if the combo order reaches the matching 
engine. Any FAILED/PARTIAL et,c will come next. 

### 🚀 Improvements
- Added setup checks for Python 3.14 or newer, Expect, and Zstandard, with installation guidance and optional installation of missing Expect and Zstandard tools

### 🐛 Bug Fixes
- Fixed combo orders remaining active when a child leg is rejected, cancelled, or expires during entry; already-posted siblings are now cancelled and later legs are not posted
- Fixed combo acknowledgements and registration occurring after child-leg processing instead of before it
- Fixed website cleanup failing on non-empty download directories when long SFTP listings exceeded Expect's output buffer

### 📚 Documentation
- Updated architecture, participant, and training guides to explain combo failure propagation and child-leg posting order
- Updated the simulation-forensics workplan with investigation findings

### 🛠 Internal
- Added regression coverage for combo entry failures, oversized SFTP listings, and setup prerequisite detection

## [v0.60.2] - 2026-10-25

Release Type: major

### 📋 Summary
This release adds a detailed session timetable to the Terminal GUI and improves engine-latency reporting by separating garbage-collection time. It also raises the minimum supported Python version to 3.14.

### ⚠️ Breaking Changes
- Dropped Python 3.13 support; Python 3.14 is now the minimum supported version
- Raised the minimum FastAPI dependency version from 0.157.0 to 0.162.0

### ✨ Additions
- Added a Terminal GUI session timetable showing weekly trading days, session phases, current time, next transitions, and bank holidays
- Added countdowns for the next session opening or transition while the market is closed
- Added separate order-entry and other-message latency metrics, with garbage-collection time measured independently
- Added an engine-latency dashboard view and expanded engine health metrics

### 🚀 Improvements
- Added contextual help and tooltips across Terminal GUI tables and fields
- Improved session-status and schedule handling across generated message models, gateways, and the scheduler

### 🐛 Bug Fixes
- Fixed Terminal GUI auction and session times displaying in UTC instead of the configured session timezone

### 📚 Documentation
- Expanded Terminal GUI, operator-dashboard, message-protocol, and health-metric documentation
- Added a Zstandard audit design document

### 🛠 Internal
- Added regression coverage for session scheduling, timetable behavior, latency metrics, and dashboard reporting
- Updated Poetry dependencies and regenerated lock data, message models, and documentation
- Refactor pull-loop into a shared structure for 8 instances

## [v0.53.0] - 2026-10-25

Release Type: major

### 📋 Summary
This release expands simulation forensics with matching checks, engine re-runs, and persistence and operational analysis, and fixes matching and recording defects found during investigation. It also makes scheduling independent of the host timezone, corrects DST handling, and introduces a new project website.

### ⚠️ Breaking Changes
- Updated the statistics database to schema version 9, adding `order_events.reject_code`; existing databases are not migrated, so archive the old database and let `pm-stats` create a new one
- Changed the scheduler to interpret schedule times, trading dates, and compressed-mode start times in `locale.session_timezone` rather than the host timezone; check the deployed setting before restarting if the two timezones differ

### ✨ Additions
- Added simulation-forensics checks for matching legality, quote behavior, fill prices, derived market data, persistence, and operational signals
- Added audit-command re-runs through a fresh engine to compare published events and final resting books with the recorded simulation
- Added a project website with book information, documentation access, and exchange-introduction downloads

### 🚀 Improvements
- Made batch cancellation follow order arrival order for deterministic event sequences and reproducible engine re-runs
- Preserved rejection codes, quote rejection events, and OCO sibling cancellations in statistics, and drained queued messages during shutdown

### 🐛 Bug Fixes
- Fixed OCO legs ignoring their gateway's default self-match prevention policy
- Fixed unfillable fill-or-kill orders receiving an accepted acknowledgement before their rejection instead of a single rejecting acknowledgement
- Fixed quotes that trade immediately on entry not following their configured refresh policy
- Fixed auction uncrosses omitting fill follow-up handling applied during continuous trading
- Fixed scheduler waits, countdowns, and startup catch-up disagreeing during the repeated DST hour; transitions now use the second occurrence only
- Fixed the trading GUI's schedule calculations around DST changes
- Fixed audit replay failing on large episode queries that exceed SQLite's variable limit
- Fixed audit replay treating refused cancel or amend requests as rejected orders

### 📚 Documentation
- Documented session-timezone scheduling, DST policies, and the change from host-local scheduling
- Updated statistics schema, order-flow, quote, and risk-control documentation
- Expanded the simulation-forensics workplan with check coverage and findings triage

### 🛠 Internal
- Added regression coverage for matching-engine fixes, statistics recording, audit replay, simulation forensics, and DST scheduling on hosts with different timezones
- Added website build, upload, and release-deployment tooling
- Regenerated shell completions

## [v0.52.0] - 2026-10-23

Release Type: major (due to breaking change in DB schema)

### 📋 Summary
This release adds post-run simulation forensics and longer audit and statistics retention for investigating trading sessions. It also improves the Trading Workstation and fixes fill reporting and quote handling during cascaded matching.

### ⚠️ Breaking Changes
- Updated the statistics database to schema version 8, replacing `order_events.trade_id` with the JSON-array field `trade_ids`; existing databases are not migrated, so archive the old database and let `pm-stats` create a new one

### ✨ Additions
- Added simulation-forensics tooling with cross-store trade reconciliation, double-entry bookkeeping, and order-lifecycle checks, plus Markdown and JSON reports
- Added `pm-audit --max-file-mb` and `--backup-count` options for configurable audit-log retention
- Added a Trading Workstation symbol drawer with market details and per-minute trade-count and traded-value charts

### 🚀 Improvements
- Expanded AI-simulation audit retention to approximately 25 GB and automated order-event retention to two days for post-run analysis
- Enabled the same 09:00–16:05 session schedule on weekdays and weekends in both 300-symbol example setups
- Moved Trading Workstation navigation to its own row and placed session information in the top bar

### 🐛 Bug Fixes
- Fixed missing fill events for cascaded and triggered-stop orders that execute before being cancelled
- Fixed triggered stops matching against a quote's stale sibling leg after the other leg fills
- Fixed statistics fill records missing their associated trade IDs
- Fixed OHLC chart times not using the configured session time zone
- Fixed GUI tooltips appearing off-screen in zoomed layouts

### 📚 Documentation
- Documented audit-retention options, the statistics schema change, and quote-leg fill behavior
- Added simulation-forensics workflow and check documentation, and updated the example schedule descriptions
- Added test API-key login guidance to the curl installer

### 🛠 Internal
- Added regression coverage for cascaded fills, quote-sibling cancellation, audit and statistics retention, simulation-forensics checks, and Trading Workstation behavior
- Added `forensic` target to top level `Makefile` , use as `make forensics DATA=<new data dir> OUT=<dir>` 

## [v0.51.5] - 2026-10-22

Release Type: patch

### 📋 Summary
This patch release reduces noise in operator monitoring and dashboard charts. It also smooths process-health transitions and reduces terminal news polling.

### 🚀 Improvements
- Removed event annotation bars from dashboard time-series charts to reduce visual noise
- Added hysteresis to warning and recovery evaluations to prevent process-health states from rapidly oscillating
- Raised the default engine-handle p99 warning and critical thresholds from 2 ms/10 ms to 5 ms/20 ms
- Extended recovery from HUNG status and reduced terminal news polling from every second to every 20 seconds

### 🛠 Internal
- Updated monitoring and dashboard tests for the threshold and chart behavior changes

## [v0.51.4] - 2026-10-22

Release Type: minor

### 📋 Summary
This release improves consistency and discoverability across the web GUIs with contextual help, field tooltips, and unified connection-status styling. It also adds log-GUI display settings and corrects server-down status reporting.

### ✨ Additions
- Added per-application help panels accessible from the GUI top bars
- Added a log-GUI settings popover with font-size controls
- Added tooltips to table headers, fields, and trading controls

### 🚀 Improvements
- Standardized top-bar control ordering, active-navigation styling, and connection badges across the GUIs
- Expanded Trade Terminal help and field explanations

### 🐛 Bug Fixes
- Fixed the log GUI failing to show the server-DOWN state correctly

### 📚 Documentation
- Updated the GUI improvements design document

### 🛠 Internal
- Added GUI tests for help panels, tooltips, settings, connection badges, and shared status behavior
- Added VS Code settings and test setup for the log GUI

## [v0.51.3] - 2026-10-21

Release Type: minor

### 📋 Summary
This release adds live trading-session indicators across the web GUIs and improves matching-engine correctness for iceberg and fill-or-kill orders. It also strengthens matching-engine validation with new reference and mutation testing tools.

### ✨ Additions
- Added session phase, next-transition countdown where available, and current-time indicators across the web GUIs
- Added a matching-engine reference matcher and mutation-testing tool

### 🚀 Improvements
- Improved iceberg handling in auctions and priority handling when iceberg orders are amended

### 🐛 Bug Fixes
- Fixed fill-or-kill order behavior under self-match prevention
- Fixed the market-data gateway reporting an assumed continuous session instead of the engine's actual session state

### 📚 Documentation
- Updated GUI, gateway, order-type, auction, and risk-control documentation for the new session information and matching behavior

### 🛠 Internal
- Added regression and reference-matcher tests for matching-engine behavior
- Add `poetry.lock` to repo to avoid surprises with new release library versions
- Bumped all dependencies to latest versions


## [v0.51.1] - 2026-10-21

Release Type: major

### 📋 Summary
This release adds integrated exchange health monitoring and a new operator dashboard. It also brings both features into the standard deployment stacks and expands the operational documentation.

### ✨ Additions
- Added `pm-monitor` and `pm-monitor-cli` for process health, host metrics, threshold evaluation, event reporting, and persistent monitoring history
- Added non-blocking health beacons from long-running exchange processes
- Added `pm-dash`, a live operator dashboard for exchange health, activity, and process details
- Integrated the monitor and dashboard into the Docker, Podman, and curl-based deployment stacks

### 📚 Documentation
- Added health-monitoring and operator-dashboard guides, and screenshots across the web-application documentation
- Added a presentation on discrete option pricing

### 🐛 Bug Fixes
- A number of minor edge-case bugs that was found during stress- and pm-monitor testing have been fixed

### 🛠 Internal
- Added health-monitoring unit, integration, end-to-end, and deployment test coverage
- Added `psutil` as a runtime dependency for host metrics
- Make sure non of the e2e container tests are run in GítHub CI/CD pipeline


## [v0.50.7] - 2026-10-18

Release Type: patch

### 📋 Summary
This patch release makes port reporting and port-collision checks cover every listener, including the health-check ports. It also fixes the log GUI's container mount on SELinux hosts and removes port race conditions from the test suites.

### 🚀 Improvements
- Added the health-check ports 5561–5564 (pm-stats, pm-audit, pm-clearing, pm-index) to the port map shown by `pm-config-show`
- Extended the `pm-cverifier` port-collision check (`M018`) to report configured ports that clash with the engine, market-simulator, market-index, and health-check listeners, honouring any `EDUMATCHER_*_PORT` overrides

### 🐛 Bug Fixes
- Fixed `pm-config-show` reporting the market simulator's ports 5553/5554 with the engine's bind host instead of `EDUMATCHER_SIM_BIND_HOST`
- Fixed the log GUI container failing to read the shared data mount on SELinux-enabled Linux hosts
- Fixed a false positive warning when building completions that the `data/ref_data/` could not be found

### 📚 Documentation
- Updated the configuration workflow and config-verifier guides to cover the health-check ports and the wider `M018` check
- Revised the operator-dashboard design plan

### 🛠 Internal
- Fixed intermittent port reuse failures in the log-server Python tests and the `lalf-client` npm tests
- Increased build parallelism: npm app tests now run two at a time and `make check` runs six jobs in parallel

## [v0.50.6] - 2026-10-18

Release Type: minor

### 📋 Summary
This release adds service health checks for audit, clearing, and market index processes, and improves deployment consistency and configuration validation.

### ✨ Additions
- Added health checks for audit, clearing, and market index processes
- Added graceful SIGTERM handling to the market index process

### 🚀 Improvements
- Standardized container deployments on the `Europe/Stockholm` time zone and the locally built wheel
- Hardened configuration indexing and made internal configuration-generator validation warnings fatal

### 📚 Documentation
- Added a detailed container deployment walkthrough and expanded health-check and market-index operating guidance

### 🛠 Internal
- Extracted shared health-check functionality for audit, clearing, and statistics services
- Increased the release script's wait time for the matching CI pipeline

## [v0.50.5] - 2026-10-17

Release Type: patch

### 📋 Summary
This release fixes container setup permission errors on SELinux-enabled Linux
hosts for both the plain exchange and AI-trader simulation. It also updates
release tooling checks and clarifies installation examples.

### 🐛 Bug Fixes
- Fixed container setup failing to create `/data/ref_data` on SELinux-enabled hosts by requesting shared SELinux labels (`:z`) for the curl deployment's data and configuration bind mounts, including the log viewer's read-only data mount

### 📚 Documentation
- Corrected installation command formatting and trading instructions in the README
- Documented the valuation scenario's parameters and loading command
- Corrected the release script filename in the release checklist

### 🛠 Internal
- Added release preflight checks for GitHub CLI installation and authentication
- Extended the release script's wait for the matching CI run to appear from 150 to 450 seconds

## [v0.50.4] - 2026-10-16

Release Type: minor

### 📋 Summary
This release polishes the Trade Terminal and Information Terminal with a searchable symbol
picker, clickable position symbols, order IDs and cancellation reasons. It also adds
a real liveness check for `pm-stats` and makes the documentation toolchain's Node
dependencies reproducible.

### ✨ Additions
- Added a `pm-stats` health endpoint (REP socket, default port 5561, configurable via `EDUMATCHER_STATS_HEALTH_PORT`) so `pm-stats-cli health` confirms the recorder's receive loop is responding, not just that the process exists
- Added `--extended` and `--verbose` options to `pm-stats-cli health` for a `stats.db` integrity and read/write check, plus database size and row counts
- Added a searchable symbol picker to the Information Terminal's Symbol Detail view, matching the Trade Terminal's picker
- Added a selectable rows-per-page setting to the Information Terminal's Overview, remembered between sessions
- Added an Order ID column to the Trade Terminal's Active Orders page
- Added the cancellation reason to the Trade Terminal's order detail view, both for live cancels and in order history
- Made symbols in the Trade Terminal's Positions panel clickable to open that symbol

### 🚀 Improvements
- Improved column headers on the Trade Terminal's Positions panel and added header titles to the Information Terminal's News table

### 📚 Documentation
- Commit mermaid cache to repo to speed up a build from a freshly checked out repo

### 🐛 Bug Fixes
- Fixed Information Terminal news timestamps and the Overview clock showing UTC instead of the configured `engine.locale.session_timezone`
- Fixed `pm-stats` recording an empty cancel reason for orders whose cancel event carried `cancel_reason`

### 🛠 Internal
- Fixed intermittent ALF gateway integration test timeouts caused by sending HELLO before the gateway's engine connection had finished its ZMQ handshake; the tests now retry on `ENGINE_UNAVAILABLE`
- Committed `package-lock.json` files for the build tools and all web apps so Node dependencies are reproducible, and improved the Makefile's initial Node setup
- Improved `mkghrelease.sh` to surface failed container builds more clearly
- Exposed port 5561 in the Docker image and updated shell completions for the new `pm-stats-cli health` options

## [v0.50.3] - 2026-10-15

Release Type: minor

### 📋 Summary
This release makes profit and loss figures correct and visible: `pm-clearing` now
reports real intraday P&L instead of zeros, and the Trade Terminal shows position
VWAP together with realized and unrealized P&L. It also removes three sources of
false log-server diagnostics that were burying genuine findings, and gives human
traders a longer order-history retention than bot swarms.

### ✨ Additions
- Added `Price` (VWAP), `Unrealized P&L` and `Realized P&L` columns to the Trade Terminal's Positions panel, colour-coded for profit and loss with explanatory tooltips
- Added a `clearing_db` setting to the API gateway so realized P&L is read from `pm-clearing`'s ledger and survives a gateway restart
- Added `retained_from` to `GET /history/orders`, and surfaced it in the Order History view so a short retention window is visible rather than looking like missing trades
- Added `--human-gateways`, `--keep-human-order-events-days` and `--keep-order-events-days` to `pm-stats` for a second, longer retention tier for human traders
- Added `last_heartbeat_at` and `disconnect_reason` columns to `pm-log-cli processes`

### 🚀 Improvements
- Improved `pm-log-cli diagnose` to report a connected but quiet process as a single `[INFO]` observation instead of one warning per process; informational findings alone no longer set exit code 3
- Improved the `fallback_to_file` heuristic to report once per process rather than once per historical session, cutting 1330 findings to 19 on a half-day database

### 🐛 Bug Fixes
- Fixed `pm-clearing-cli gateway` reporting zero realized and unrealized P&L for gateways holding open positions
- Fixed Trade History omitting fills that had already been pruned, by retaining human traders' order events for longer than bot swarms'
- Fixed `process_silence` warnings for healthy processes: the server received LALF `HB` frames but never recorded them, so an idle process was indistinguishable from a wedged one
- Fixed `fallback_to_file` warnings for processes that had reconnected, and for processes that log nothing at all and so could never clear the check
- Fixed the client's startup reachability probe registering as a permanently connected process; a session now enters the registry only once it sends its first `LOG` or `HB` frame

### 📚 Documentation
- Documented `disconnect_reason`, `last_heartbeat_at` and the deferred process registration in the log-server operator guide
- Documented in the LALF specification that a handshake-only session is a valid probe and is not registered as a process
- Documented the two-tier order-event retention in the operator guide and process reference

### 🛠 Internal
- Added an additive schema migration for the `processes` table so existing log databases gain the new columns without a rebuild
- Stopped the test suite auto-detecting a live `pm-log-srv` on the developer's machine, which had been writing connection rows into a running system's database; discovery tests opt back in with the new `real_log_discovery` marker

## [v0.50.2] - 2026-10-14

Release Type: minor

### 📋 Summary
This release makes dashboard times follow the exchange's configured session timezone and ensures Trade History can show all fills for the selected date. It also improves log-server diagnostics and simulation documentation. Added auto-generated
documentation in the dev-gudies for all SQLite based file formats.

### 🚀 Improvements
- Updated the Log GUI and Trade Terminal clocks to use `engine.locale.session_timezone` instead of UTC
- Improved Trade History to fetch every page of fills, so busy sessions are not limited to the first 200 results

### 🐛 Bug Fixes
- Fixed Trade History omitting older fills when the backend returned multiple pages

### 📚 Documentation
- Clarified how to run simulation commands both from the host and from inside the container
- Added `make dbdocs` and `make dbdocs-check` to auto generated file-formats that are based on SQLite

### 🛠 Internal
- Included the project wheel in the Log GUI container so `pm-log-cli` is available for diagnostics

## [v0.50.1] - 2026-10-13

Release Type: minor

### 📋 Summary
This release makes the AI-trader simulation as straightforward to install and operate as a standard EduMatcher exchange, using the published container images.

### ✨ Additions
- Added `install.sh --sim` to install the simulation stack into `~/.edumatcher-sim`, with optional accelerated-time settings via `--speed` and `--start`
- Extended `edumatcher.sh` to manage simulation installs, including status, logs, shell access, URLs, speed changes, updates and uninstall

### 📚 Documentation
- Updated the AI Traders and Market Simulation guide with the installer-based workflow and simulation management commands

## [v0.50.0] - 2026-10-11

Release Type: major

### 📋 Summary
This release expands AI trading and market simulation, reorganises the documentation into dedicated books, and unifies exchange locale settings. It also improves participant recovery and parallel documentation builds. The documentation have also been completely overhauled and split in 9 different book instead of a single 1000+ pages book. 

### ⚠️ Breaking Changes
- Moved exchange country and session timezone settings into `locale.country` and `locale.session_timezone`; update existing configurations to use the new block
- Changed the default session timezone to `Europe/Stockholm`, matching the default country of Sweden; set `locale.session_timezone` explicitly for exchanges in other timezones

### ✨ Additions
- Added preset-based AI traders with ALF routing and sharded swarms for larger simulated markets
- Added `pm-market-sim` for hidden true values, market news and rumours
- Added the `edumatcher-ai-sim` container image for running a complete market simulation
- Added the exchange country to the API gateway's `GET /history/session` response
- Added a new pre-built docker image that sets up a complete automated exchange with market simulation and ai-traders

### 🚀 Improvements
- The markets simulation that goes together with the AI traders models have been completely rewritten and now models a live market much more realistic
- Added participant heartbeats so the engine can release a participant ID after its process dies
- Unified trading-day timezone settings across exchange services through the shared locale configuration
- Refactor all existing ref-data generating scripts under `docs/examples/ref_data/*` to use a central data driven script instead of individual scripts. 
-  pm-alf-console now surfaces cancel_reason on CANCELLED, matching every other ALF client.

### 🐛 Bug Fixes
- Fixed ALF order IDs losing their original case and missing responses to `QLEGS` requests
- Fixed parallel Exchange Intro builds intermittently failing because the EPUB stylesheet or other shared intermediates disappeared
- Fixed linked example sources being unavailable on the documentation website
- Fixed a memory leak in orderbook handling where cancelled orders were only made "dead" but never removed
- Remove references to non-existing clearing_report.csv since we switched to a clearing.db instead

### 📚 Documentation
- Reorganised the user documentation into dedicated Quick Start, Participant, Operator, Reference, Protocols and Clients, Architecture and Development, and Training guides
- Added the AI Traders and Market Simulation book with a ten-minute start and worked simulation workflows
- Expanded the Quick Start Guide and refreshed ALF, BALF and CALF examples
- Updated configuration documentation and bundled examples for the new locale block

### 🛠 Internal
- Updated release tooling to upload the versioned book bundles and independently versioned Exchange Intro artifacts
- Updated documentation build targets and example downloads for the new book layout
- Fixed concurrent documentation cover generation sharing a Chrome profile
- Fixed two bash 3.2 (in MacOS) vs. bash 4+ (everywhere else) incompatibilities in the ref_data generation scripts

## [v0.45.0] - 2026-10-05

Release Type: major

### 📋 Summary
This release renames the participant list in `engine_config.yaml`, adds shared defaults for participant settings, and completes configuration support for the ALF gateway across the generator, verifier and Config GUI.

### ⚠️ Breaking Changes
- Renamed `gateways.alf` to the top-level `participants` list; existing `engine_config.yaml` files must be updated and example configurations were regenerated
- Removed the top-level `snapshot_interval_sec` key; set `engine_tuning.snapshot_interval_sec` instead
- Removed the bare top-level `enforce_mm_obligation` and the single-instance `api_gateway` forms from `pm-config-show`; use `mm_obligation_defaults` and `api_gateways`
- Changed `pm-cverifier` to report an unrecognised key inside a gateway or service block as an error (`S121`), where it was previously ignored

### ✨ Additions
- Added a `gateway_defaults` block with `smp_action` and `disconnect_behaviour` that participants inherit unless they set their own
- Added `--gateway-default-smp` and `--gateway-default-disconnect` to `pm-config-gen`, and a matching editor in the Config GUI
- Added `--alf-*` options to `pm-config-gen` to generate the `alf_gateway` block for `pm-alf-gwy`, with the matching flag hints in the Config GUI
- Added `pm-cverifier` checks `S118`–`S120` for `gateway_defaults` and `S121` for unknown keys, including a "did you mean" suggestion

### 🚀 Improvements
- Improved the commented default-fields block from `pm-config-gen` so it now covers `alf_gateway`, `balf_gateway` and the previously missing market-data, log-server and API gateway fields
- Improved `pm-config-show` so participants show the disconnect behaviour they inherit from `gateway_defaults`

### 🐛 Bug Fixes
- Fixed `pm-alf-gwy` ignoring `alf_gateway.handshake_timeout_sec` and always using 10 seconds
- Fixed a second connection under an already-connected gateway ID sharing one session, so that either disconnect could cancel the other's orders; the engine now refuses it

### 📚 Documentation
- Added a "Configuring `pm-alf-gwy`" section to the configuration chapter explaining each setting and how the connection limits, timeouts and rate limits interact
- Defined the process spec types for every gateway block in the configuration specification and corrected port ranges and stale notes
- Documented `gateway_defaults`, the new `--alf-*` options and the new verifier codes

### 🛠 Internal
- Added tests that keep the commented defaults block, the verifier's accepted keys and the runtime loaders in step
- Added a regression test checking that `pm-alf-gwy` keeps every configured field
- Regenerated the example reference configurations and shell completions

## [v0.44.0] - 2026-10-01

Release Type: major

### 📋 Summary
This major release adds an IPO valuation workflow and safer symbol listing, alongside expanded market-maker tooling and an improved quick-start deployment.

### ⚠️ Breaking Changes
- Changed the default setup and deployment configuration to `s10-basic`, and made curl deployments start the `mm-demo` profile by default

### 🚀 Improvements
- Add new process-profile to `pm-opctl-cli` that also starts the mm-bot
- The default deployment now starts the mm-bot by defalt and uses the s10-basic profile

### ✨ Additions
- Added `pm-valuation` for guided company forecasting, IPO valuation, offering scenarios and report generation, with sector presets and beginner personas
- Added `pm-new-symbol` and its `pm-ipo` alias to validate and add symbols to the deployed configuration
- Added `--all-symbols` and explicit `--gateway-id` options to `pm-mm-bot`
- Added Bash and Zsh tab completion for all `pm-*` commands

### 📚 Documentation
- Added user and training guides for IPO valuation and the new-symbol listing workflow
- Updated deployment and getting-started guides for the new defaults


## [v0.43.1] - 2026-09-29

Release Type: minor

### 📋 Summary
This release focus on documentation update for the Exchange Introduction and also aligns market-maker obligation defaults across the engine, 
verifier and configuration generator, and refreshes the bundled example profiles so their generated warnings match their intended behavior. 

### 🚀 Improvements
- Improved the built-in market-maker maximum spread default from 10 to 20 ticks
- Improved verifier diagnostics so absent, non-enforced market-maker obligations do not produce unnecessary completeness warnings
- Improved `pm-config-gen` validation to reject seed quotes whose total spread exceeds the effective market-maker obligation

### 🐛 Bug Fixes
- Fixed generated market-maker seed quotes exceeding the configured `mm_max_spread_ticks`
- Fixed no-MM example profiles lacking reference prices needed by verifier checks
- Fixed no-MM example profiles emitting disabled market-maker obligation definitions

### 📚 Documentation
- Updated generated example configurations and their generator scripts for the corrected market-maker spread, reference-price, collar and obligation settings
- Major update of the Exchange Introdction book across all chapters 

### 🛠 Internal
- Added regression coverage for seed-spread validation, per-symbol market-maker spread limits and verifier warning behavior


## [v0.43.0] - 2026-09-28

Release Type: major

### 📋 Summary
This release adds `pm-book`, a browser-based order book viewer that mirrors `pm-viewer` for classroom projectors and shared displays, and a `passive` market-maker strategy that yields the top of the book to student traders instead of competing with them. The terminal viewer's session statistics and trade tape are now built from individual trades rather than book snapshots.

### ✨ Additions
- Added `pm-book`, a read-only web order book viewer showing one symbol's full depth, session statistics and trade tape in a browser — the web companion to `pm-viewer`, served on port 8094
- Added `pm-book` to the whole-stack start paths: `make up-all`, the one-line curl installer and `edumatcher.sh`, with images published to GHCR
- Added a `passive` strategy to `pm-mm-bot` that quotes behind other traders when they already show size, quotes its own price when nobody else does, and fades further out for a while after a fill
- Added `--retreat-ticks`, `--behind-ticks`, `--min-cover-qty`, `--fade-ticks` and `--fade-sec` to `pm-mm-bot` for tuning the passive strategy
- Added `--mm-seed-spread-ticks` to `pm-config-gen` for setting the spread of seeded market-maker quotes

### 🚀 Improvements
- Seeded market-maker quotes now open with a 20-tick half-spread instead of a single tick, so a generated configuration starts with a realistic market rather than a near-crossed one; every bundled reference configuration has been regenerated to match
- Improved `pm-viewer` to show prices at each symbol's own number of decimals instead of a fixed four

### 🐛 Bug Fixes
- Fixed `pm-viewer` deriving its session statistics and trade tape from book snapshots, which under-counted volume and missed prints; both are now built from individual trades, seeded from the statistics database and de-duplicated across delivery paths
- Fixed `pm-viewer` showing the date and times in the local machine's timezone rather than the exchange session timezone
- Fixed the web applications' `make help` listing stale and missing targets, and `make cdist` / `make cpush` failing on a fresh checkout

### 📚 Documentation
- Added a user-guide chapter for the order book viewer covering deployment, the interface, connection states and the full configuration reference
- Added an explanation of where the read-only API key comes from, for both the order book viewer and TapeDeck
- Improved the container getting-started section
- Fixed errors in the TapeDeck, Trading GUI and log console chapters, and documented the `make dev-env` pitfall where exported variables break a container started from the same shell

### 🛠 Internal
- Added the order book viewer design document and work-package plan
- Removed the unused `bump-version` target from the web applications Makefile
- Derived the config generator's seed-spread test expectation from `DEFAULT_MM_SEED_SPREAD_TICKS` rather than a hard-coded value


## [v0.42.1] - 2026-09-27

### 📋 Summary
This patch release primarily enhances the multi-symbol functionality of the `pm-mm-bot` by improving option handline and making it easier to specify a complex mm bot setting by introducing a new config file for settings.

### ✨ Additions
- Added per-symbol settings to `pm-mm-bot`: `--symbol` can now be repeated, and every spread, size, strategy and timing flag after it applies to that symbol alone
- Added a structured `pm-mm-bot` config-file format with gateway-wide settings, shared defaults, and per-symbol overrides, so a whole market-making desk fits in one reviewable file
- Added worked `pm-mm-bot` config examples under `docs/examples/mm-bot/`
- Added interactive symbol switching to the order book viewer `pm-viewer`: press `s` or `F1` to pick another symbol from a popup list

### 🚀 Improvements
- Improved `pm-mm-bot` startup logging to report each symbol's resolved settings on its own line
- Improved `pm-mm-bot` config-file errors with "did you mean" suggestions and hints when a setting is in the wrong block
- The layout for `pm-opctl-cli list` is improved
- The layout of columns in the order book viewer `pm-viewer` is mirrored to give a better visually view

### 📚 Documentation
- Updated the market-maker bot guide with the per-symbol command-line grammar, the new config-file format, and a full settings reference
- Added new section in examples of configs for mm-bot
- Documented the `pm-viewer` symbol picker and its keys in the processes guide
- Updated `pm-mm-bot` training material to match the new functions in mm bot

### 🛠 Internal
- Fixed typos in main README


## [v0.42.0] - 2026-09-26

Release Type: major

### 📋 Summary
This major release adds a large 150-symbol reference configurations and text scaling for the Terminal GUI. It also standardizes bundled example names around concise symbol-count prefixes.

### ⚠️ Breaking Changes
- Renamed bundled example directories and CLI shorthands to the `s<count>-<profile>` scheme; for example, `three-nominal` is now `s3-nominal` and `ten-basic` is now `s10-basic`
- Removed support for the previous word-based example shorthands in `pm-setup` and `pm-config-deploy`

### ✨ Additions
- Added basic, nominal, and complex 150-symbol configurations as `s150-*` variants, with and without seeded market-maker quotes
- Added configurable text scaling to the Terminal GUI

### 🚀 Improvements
- Improved bundled example naming with consistent `s1`, `s3`, `s10`, `s30`, and `s150` prefixes across configs, deployment tools, and shell completion

### 🐛 Bug Fixes
- Fixed `pm-setup` and `pm-config-deploy` using different default data directories in source checkouts

### 📚 Documentation
- Updated configuration, installation, training, deployment, and example guides for the new bundled-example names

### 🛠 Internal
- Added resolver, deployment, package-content, and GUI fixture coverage for the renamed and 150-symbol examples


## [v0.41.2] - 2026-09-26

Release Type: patch

### 📋 Summary
This patch release improves Trader GUI navigation and display settings while aligning GUI branding and version reporting across web applications. It also simplifies default API key generation and strengthens build consistency.

### ✨ Additions
- Added interactive symbol filtering for Trader GUI workspaces with many symbols
- Added configurable font-size settings to the Trader GUI

### 🚀 Improvements
- Improved GUI branding text and colors across the web applications
- Improved GUI version reporting to use the main project version consistently

### 🐛 Bug Fixes
- Fixed default API keys generating unnecessarily long random values

### 🛠 Internal
- Updated the web build to generate GUI `version.json` files from the Poetry version
- Added Trader GUI tests for symbol filtering and font-size settings


## [v0.41.1] - 2026-09-25

Release Type: patch

### 📋 Summary
This patch release improves the config and trader GUIs with clearer feature visibility, theme switching, and more reliable WebSocket serving. It also fixes configuration display and self-match cancellation details.

### ✨ Additions
- Added dark and light theme switching to the Trader GUI

### 🚀 Improvements
- Improved the Config GUI by showing the Market Maker tab as unavailable instead of hiding it
- Improved `pm-trading-ui-serve` to proxy WebSocket upgrades reliably
- Improved `pm-config-show` to display `require_mm_seed_quotes`

### 🐛 Bug Fixes
- Fixed the cancel reason for iceberg aggressors cancelled by self-match prevention

### 📚 Documentation
- Updated the risk-controls guide and added training material for the revised session scheduling


## [v0.41.0] - 2026-09-23

Release Type: major

### 📋 Summary
This major release adds explicit per-weekday session schedules and holiday overrides and tightens config defaults and validation across the engine and gateways.

### ⚠️ Breaking Changes
- Session schedules now use explicit `weekdays`/`weekend` shortcuts and per-day or holiday overrides, and config generation/spec output reflects the canonical schedule form; configs that relied on the older schedule layout need to be updated

### ✨ Additions
- Added per-weekday session scheduling with `weekdays`/`weekend` shortcuts and holiday overrides
- Added config-generation and schema support for the updated schedule and gateway defaults

### 🚀 Improvements
- Improved config validation and diagnostics so runtime defaults, generated config, and schema output stay aligned
- Improved gateway config consistency across raw-reading, dataclass defaults, and generated output

### 🐛 Bug Fixes
- Fixed mismatched gateway default values between dataclasses and raw config loading
- Fixed config generation and GUI output to honor symbol-local tick defaults instead of global defaults
- Fixed BALF gateway reject classification to match the real engine collar-breach reason

### 📚 Documentation
- Reviewed and updated the configuration specification and user-guide chapters for session scheduling, gateway config, and current runtime behavior

### 🛠 Internal
- Expanded config semantic validation and generator coverage for schedule and gateway settings

## [v0.40.5] - 2026-09-21

Release Type: patch

### 📋 Summary
This patch release updates the user and architecture documentation to match the current implementation, adds EPUB training-material output, and corrects stale client help text.

### 🚀 Improvements
- Improved documentation coverage for sequence handling, causal-envelope frames, and current source behavior
- Improved training-material publishing by rendering and including the EPUB artifact

### 🐛 Bug Fixes
- Fixed stale `DC|ON` help text and the `book_depth()` client docstring

### 📚 Documentation
- Reviewed and corrected user-guide chapters across the current source and protocol behavior
- Added documentation for sequence and causal-envelope frames

### 🛠 Internal
- Added EPUB admonition rendering for both EPUB and PDF documentation builds

## [v0.40.4] - 2026-09-20

Release Type: patch

### 📋 Summary
This patch release fixes OCO leg price and trigger serialization, improves browser-to-bridge WebSocket recovery, and corrects documentation and build-pipeline issues. It also brings the config GUI up to date with the latest config specification.

### 🐛 Bug Fixes
- Fixed ALF gateway and console handling so OCO leg prices, stop prices, and trailing offsets are sent as tick values
- Fixed terminal GUI detection of half-open browser-to-bridge WebSocket connections
- Fixed a Makefile race condition in the introduction book build
- Fixed a number of issues in `config-gui` to bring it up on par with latest config specification
- Fixed config-gen always used global default tick configuration and not the symbols own tick size (if set)

### 📚 Documentation
- Corrected factual errors in user-guide chapters covering commands, output, schemas, and source behavior
- Corrected duplicate entry in config specification


## [v0.40.3] - 2026-09-20

Release Type: patch

### 📋 Summary
This patch release fixes Trader GUI edge cases around quote prefill, order replacement, stale state, and timing while bringing the training guide back in line with the current CLI output and protocol details.

### 🚀 Improvements
- Improved Trader GUI behavior for quote form refreshes, shortcut context, and order-detail timeline deduplication
- Improved training documentation for current CLI output, session sequencing, and protocol details

### 🐛 Bug Fixes
- Fixed Trader GUI issues with stale order snapshots, cancel/replace over-trades, rejected cancel/amend handling, and incorrect auto-logout on auth failure
- Fixed order-detail and symbol seeding problems, including missing `client_tag` propagation and quote prefill on reopen
- Fixed combo order defaults, flatten gating, and bulk action outcome reporting in the Trader GUI
- Fixed API gateway combo leg tick-decimal resolution and inconsistent order-type gating in the web app flow

### 📚 Documentation
- Updated the training landing page and fixed outdated logs, session-sequence details, and CLI output examples

### 🛠 Internal
- Tightened validation for private-stream gap detection, hydration authority, `ts_ns` handling, trade deduplication, and venue-wide trade resume logic

## [v0.40.2] - 2026-09-19

Release Type: patch

### 📋 Summary
This patch release fixes Trader GUI state handling around private-stream gaps, hydration, and cancel/replace edge cases. It also strengthens venue resync and trade deduplication across the web app stack.

### 🐛 Bug Fixes
- Fixed private-stream gaps and stale hydration in the Trader GUI by making hydration authoritative and reading `ts_ns` from the stream
- Fixed cancel/replace over-trades, stale order snapshots, and rejected cancel/amend handling in the Trader GUI
- Fixed halt and session resync issues, together with order-type gating in the web apps
- Fixed trade deduplication and venue-wide trade resume issues in the bus and web app layers

### 🛠 Internal
- Tightened validation around gap detection and trade-resume behavior in the GUI and web layers

## [v0.40.1] - 2026-09-18

Release Type: patch

### 📋 Summary
Fixes a path issue with the new shell completion which made `make competion` work on either MacOS or Linux, but not
both with re-making the completion.

### 🐛 Bug Fixes
- The completion generator now scrubs the HOME path out of each parser's help text


## [v0.40.0] - 2026-09-17

Release Type: minor

### 📋 Summary
This minor release adds CLI shell command completion for all options and subcommands for all `pm-` CLI

### ✨ Additions
- Added tab completion in bash and zsh for every `pm-*` command -- subcommands, options, and `choices=` values -- generated from the real `argparse` parsers via `shtab` and served with `pm-help --completion bash|zsh`. The container image builds it in at image-build time; a Poetry checkout, pipx, or `pip` install add one line to their shell profile 

### 📚 Documentation
- Added installation description for command completion (see [Installation → Shell completion](docs/user-guide/005-installation.md#shell-completion)
- Updated performace figues in main README.md
- Updated TODO, design, and audit-replay documentation to reflect the completed work

### 🛠 Internal
- Every `[tool.poetry.scripts]` entry point now exposes a module-level `build_parser() -> argparse.ArgumentParser` (32 modules renamed from `_build_parser`
- Added `tools/gen_completion.py` and `make completion` to regenerate the committed `src/edumatcher/completion/pm-completion.{bash,zsh}`
- Added parser builders and drift tests to keep committed shell completion synchronized with the real `argparse` parsers


## [v0.39.0] - 2026-09-16

Release Type: major

### 📋 Summary
This release completes the main phases of `pm-audit-replay`, adding deterministic audit analysis, anomaly detection, and machine-readable reporting. It also adds audit verification tooling and tightens matching-engine correctness around fills and malformed orders.

### ⚠️ Breaking Changes
- Order fill status values are now represented by a defined enum instead of free-form strings; clients consuming fill messages must use the supported enum values

### ✨ Additions
- Added audit replay 
- Added verification tools (under `tools/`) and datasets for recording runs and validating that audit trails read cleanly

### 🚀 Improvements
- Improved web build integration and local-storage handling for web-apps

### 🐛 Bug Fixes
- Fixed fill events to publish the incremental fill quantity instead of the running total
- Fixed malformed iceberg orders hanging the matching engine

### 📚 Documentation
- Added the `pm-audit-replay` user guide chapter

### 🛠 Internal
- Fixed replay tests so fixtures are anchored to the repository instead of the current working directory
- Fixed slow-machine test races and stale matching verification coverage
- Included web applications unit tests in the standard build script and enabled required npm install scripts
- Updated introduction build script to handle different `bc` versions on Linux and macOS

## [v0.38.1] - 2026-09-13

Release Type: major

### 📋 Summary
This release introduces Phase 1 of `pm-audit-replay` for deterministic session replay and anomaly detection, establishes consistent display money formatting across `engine_config.yaml` combo definitions, and ensures tick prices carry explicit unit and scale information across messages.
Some of the additional work to handle additional messages in the hot-path has reduced engine TPS but proof of correctness will always 
be more important than speed.

### ⚠️ Breaking Changes
- Combo leg prices in `engine_config.yaml` are now specified in display money (e.g. `10.50`) instead of raw integer ticks, unifying price representations across all configuration sections. Existing combo configs specifying raw integer ticks must be updated to display prices

### ✨ Additions
- Added `pm-audit-replay` (Phase 1) CLI and engine to verify audit stream ordering, reconstruct session facts, and detect sequencing anomalies
- Added `--follow` (`-f`) flag to `pm-audit-cli` to stream and tail live audit log entries in real-time
- Added `--debug` flag to `pm-opctl-cli start` for configurable debug-level subsystem logging
- Added public cross-family topic registry generator in `msgen` for topic discovery and validation
- Added comprehensive DEBUG-level logging across matching engine, auction processing, and ALF console

### 🚀 Improvements
- Standardized tick price representation in message specifications so prices carry explicit unit and scale context
- Unified `order.ack` and `order.fill` message prices to consistently use display money
- Enhanced audit trail capture to record inbound commands and maintain causal chain links across edge boundaries

### 🐛 Bug Fixes
- Fixed loss of causality headers and edge messages in the audit trail
- Fixed transport declaration for inbound commands in message specifications
- Fixed performance benchmark harness to measure the publisher directly this gave tooptimistic figures.

### 📚 Documentation
- Updated message reference documentation to reflect tick scale and price unit definitions
- Documented logging levels and opctl debug options
- Preserved `--mathml` Pandoc compatibility for macOS environments

### 🛠 Internal
- Added test coverage for `pm-opctl-cli` and `pm-audit-replay` ordering and golden scenarios

## [v0.38.0] - 2026-09-13

(Broken release — retracted.)


## [v0.37.0] - 2026-09-11

Release Type: major

### 📋 Summary
First part of using the audit log to be able to replay the order flow. 
As a side effects this has fixed some bugs and made the order handling 
more roobust and surfaced some corner cases that needed fixing. 
As a result the order log is now much more complete 

### 💥 Breaking Changes
- Changed `timestamp`to `ts_ns` in many places for consistency

### 🐛 Bug Fixes
- Order ID comparison was case sensitive which made a user entered order ID never match
- Hardcode string literals as topic id's changed to proper canonical constants

### ✨ Additions
- Multiple changes to message structure and handling

### 📚 Documentation
- Multiple changes across both user and developer documentation to match code updates.


## [v0.36.0] - 2026-09-11

Release Type: major

### 📋 Summary
Every message now carries a causal envelope, so the audit trail records *why*
each event happened instead of leaving it to be inferred from timing and shared
ids. Brought forward from a later phase of the audit-replay design so no
migration is needed once that tool is built.

### 💥 Breaking Changes
- `system.quote_legs.{GW_ID}`'s `QuoteLegSnapshot` gains an optional `price`
  (display money, omitted when unset), and the ALF `LEG`,
  `RECENT_BID_LEG` and `RECENT_ASK_LEG` lines gain a `PRICE` field.
  Positional readers of those lines shift; keyed readers are unaffected.
  `RECENT_LEG` is deliberately unchanged — a quote has two prices, so there is
  no single one to put on the quote-level summary.
- `make_quote_ack_msg` gains a keyword-only `symbol` argument (defaulting to
  `""`), and `quote_ack` gains an optional `symbol` field in
  `spec/messages/quote.yaml`. Callers that build the message by hand must pass
  it; consumers that parse `quote.ack` positionally or with a strict schema
  need to accept the new key.
- Audit log lines gain an optional `[key=value ...]` metadata section between
  the topic and the payload. Lines without it still parse, so a mixed archive
  needs no flag.
- `audit.query._parse_line` returns a 4-tuple; `AuditEntry` gains `seq`,
  `msg_id`, `causation_id` and `correlation_id`.
- `messaging.bus.make_pusher` returns a `PushSocket` (a protocol, satisfied by
  `CausalPusher`) rather than a `zmq.Socket[bytes]`, and PUSH messages carry a
  third frame. Call sites that annotated the concrete socket type — in
  `alf_console`, `alf_gwy`, `balf_gwy`, `mm_bot` and `scheduler` — now annotate
  the protocol. `SequencedPublisher` now *inserts* its sequence at frame 2
  rather than appending it, so `decode_sequence` keeps reading `frames[2]`
  whatever rides behind it.

### ✨ Additions
- **Causal envelope on every message.** `models/envelope.py` adds `msg_id`
  (ULID), `causation_id` and `correlation_id`, carried in a dedicated ZMQ frame
  beside the existing per-topic sequence. `CausalPusher` stamps a root envelope
  on every client request; `CausalPublisher` attributes everything the engine
  publishes while handling a request to that request, clearing the attribution
  in a `finally` so it cannot leak onto the next message. "Which submission
  caused this fill?" and "everything that flowed from that submission" become
  recorded facts.
- Wrapping the sockets rather than editing publish sites is deliberate: the
  engine publishes from roughly a hundred places, and an envelope attached only
  where someone remembered would be worse than none, since an absent
  `causation_id` is defined to mean "nothing caused this".
- `pm-audit` records the envelope **and** the per-topic sequence in each log
  line. The sequence was previously discarded — the counter that exists to
  reveal PUB/SUB drops was being thrown away by the one process whose job is to
  miss nothing.
- `pm-audit-cli`'s SQLite index gains `seq`, `msg_id`, `causation_id` and
  `correlation_id` columns, each indexed, so causal joins are keyed lookups.
- **Quote legs now report their price over ALF.** `QLEGS`'s `LEG` lines gain
  `PRICE`, and `QuoteLegSnapshot` gains a `price` the engine records at
  removal so `RECENT_BID_LEG`/`RECENT_ASK_LEG` carry one too. `QuoteLeg.price`
  was already on the bus for live legs and `pm-alf-gwy` simply dropped it when
  flattening to ALF; recent legs had no price anywhere. The visible effect was
  that `pm-alf-console` showed a Price column and no external ALF client
  could, because the console renders from its own cache of observed events —
  a side channel nothing on the wire had. Both example clients display it now.
  Empty means no price was recorded, not an unpriced leg.

- **`quote.ack` now carries `symbol`**, surfaced on the ALF wire as
  `QUOTE_ACK|...|SYM=AAPL`. `order.ack` has always named its instrument;
  `quote.ack` did not, which is the reason both `pm-mm-bot` and
  `pm-alf-console` grew a send-order queue to recover it — no client *could*
  have solved that locally. It is empty only when the quote was rejected
  before its symbol was known. `QUOTE_ID` remains the correlation key for a
  specific quote; `SYM` answers the cheaper question of which instrument the
  reply is about.

### 🐛 Bug Fixes
- `pm-mm-bot` now supplies its own `quote_id` on every `quote.new` and matches
  `quote.ack` by that id. It previously omitted the field and demultiplexed
  acks by **send order**, which assumed one ack per quote, in order — a single
  ack lost to a PUB/SUB drop left the queue permanently off by one, silently
  attributing every subsequent ack to the wrong symbol. This also brings the
  bot in line with `docs-design/mm-quote-identification.md`, which already said
  the MM should correlate by `quote_id`. The send-order queue remains only as a
  fallback for an ack carrying no id, and the id→symbol index is bounded so
  indexing at send time cannot grow without limit.

- `pm-alf-console` had the same defect, in the code that says so: its
  `_pending_quote_requests` comment read "mirroring
  `mm_bot.bot._pending_ack_symbols`". It now always sends a `quote_id` —
  minting one when the operator does not supply `QUOTE_ID=` — and matches
  `quote.ack` by it. The console *prints* the cached symbol and prices and
  seeds `quote_leg_cache` from them, so a desynchronised queue showed an
  operator confident, wrong detail and cached the wrong symbol against real
  order ids. Same fallback and same bound as the bot. An unmatched ack id is
  counted via `_dbg_count`, which is a no-op unless DEBUG logging is on —
  consistent with every other counter in that file.

### 📚 Documentation
- `docs-design/EduMatcher-Audit-Replay.md` v1.3.0: the replay design is now
  written against the envelope rather than around its absence. Causality is
  read from `causation_id` with the inference ladder kept only as a fallback
  for archived logs; ordering becomes `msg_id` (mint-ordered, so total across
  topics); `story --chain` replaces depth-limited traversal; and the proposed
  engine publish sequence is **dropped** — ordering is `msg_id` and
  completeness is the existing per-topic `seq`, so it would have added a field
  that earns nothing.
- `docs/architecture/01-architecture.md`: frame layout table and a new
  "Causal envelope" section.
- `docs/architecture/02-architecture-guide.md`: the bus wrappers and the
  receive-loop plumbing that applies them.
- `docs/user-guide/190-audit.md`: the log-line metadata section and how to
  follow a causal chain with it.
- `docs/user-guide/220-alf-gateway.md`: `PRICE` added to the `QLEGS` response
  example and prose, with a note on what an empty value means and why the
  recent-leg price is a removal-time value. The claim that its `QLEGS` columns
  were "shared with `pm-alf-console`'s" was false until this release and is
  now true.
- `docs/user-guide/055-alf-console.md`: the `QLEGS` output-column list was
  missing the `Price` column the console has been printing, and now explains
  that `Filled?` is derived from `Filled` rather than a separate fact.
- `docs/user-guide/220-alf-gateway.md`: `SYM` added to the `QUOTE_ACK`
  examples and the unsolicited-event field table, with a note on why it exists
  and how it differs from `QUOTE_ID`. Both example TCP clients
  (`docs/examples/alf/python/alf_client.py`, `docs/examples/alf/c/alf_client.c`)
  display it.
- `docs/developer/09-order-flow-engine.md`: the frame layout, where a chain
  starts (the gateway PUSH), the three lines in the receive loop that are the
  whole engine-side mechanism, why the `finally` is load-bearing, and a
  cheat-sheet section on following a chain with two greps.
- **Developer guide reviewed end to end** (all nine chapters, script-checked
  against the codebase):
    - `01-dev-practice.md`: the `src/edumatcher/gateway/` package in the layout
      table has not existed for some time — replaced with the real gateway
      packages; Python floor corrected from `^3.11` to `^3.13`; added a section
      on the read-only query CLIs (`pm-audit-cli`, `pm-stats-cli`,
      `pm-clearing-cli`, `pm-log-cli`, `pm-index-admin-cli`) and on how
      `pm-config-gen` / `-deploy` / `-show` divide up.
    - `02-ai-bot.md`: corrected advice to align a profile `tick_size` that does
      not exist (`PersonalityProfile` has `passive_offset_ticks`, in ticks);
      added the log-server flags and a pointer to `pm-mm-bot`.
    - `03-experiments.md`: statuses re-verified against the code. Experiments 4,
      10, 11, 14 and 17 had shipped since they were written and were still
      listed as open; 18, 19 and 20 had no status at all. Each now says where
      the implementation lives and how it differs from the proposal.
    - `06-msgen.md`: frame-count claims updated for the envelope, the
      `_publish_trade` snippet replaced with the `Trade.to_wire()` form, and
      `index.index_history` corrected to `index.history`.
    - `09-order-flow-engine.md`: `system.orders_request` corrected to
      `order.orders_request`.


## [v0.35.0] - 2026-09-10

Release Type: major

### 📋 Summary
Added additional information to internal messages to make sure audit can re-create 
all state changing events. In addition align all timestamp handling so unit of the 
timestamp is encoded in he naming of variables to avoid any mistakes.
`trade.executed` now carries the engine's match time as integer nanoseconds in
a field named `ts_ns`, replacing the float `timestamp` in epoch seconds. This
is a breaking wire change with no compatibility shim.

### 💥 Breaking Changes
- `trade.executed.timestamp` (float, epoch seconds) is replaced by
  `trade.executed.ts_ns` (int, epoch nanoseconds). The engine publishes its
  clock reading unscaled instead of dividing by 1e9.
- The book snapshot's `recent_trades[].timestamp` is replaced by `ts_ns` the
  same way, since those rows mirror the same print.
- `models.trade.Trade.timestamp` is renamed to `ts_ns`, so the internal model
  no longer holds nanoseconds under a bare name either. This changes the keys
  of `Trade.to_dict()` / `Trade.from_dict()`, which are the internal
  persistence and round-trip shape.

### 🐛 Bug Fixes
- Removed clearing's `_to_timestamp_ns` magnitude guard (finding CL-M6). It
  existed only because a float named `timestamp` could not be distinguished
  from millis or nanos by type; an integer field whose name states its unit
  cannot be misread, so there is nothing left to guess.
- Publishing no longer discards precision: float64 epoch seconds resolves to
  ~238 ns at current magnitudes (~477 ns after 2038), so the engine's
  nanosecond clock was being rounded on every print.

### ✨ Additions
- Added `Trade.to_wire()`, the single conversion from the internal model to a
  `trade.executed` payload — ticks to display money via the tick registry, and
  `ts_ns` — so no caller hand-rolls it. `Trade.to_dict()` is now explicitly the
  internal shape, for persistence and round-trips only.
- Make `pm-audit` have enough information to be able to re-create order flow.
  pm-audit is a bare, empty-prefix subscriber on the engine's PUB socket, so audit 
  completeness is exactly "what gets published on :5556." Several engine-initiated 
  decisions produced an outcome with no reason, one produced no outcome at all, 
  and a few reached only the process log.

### 📚 Documentation
- Corrected the hand-written `order.new` and `quote.new` field tables in
  `270-preamble.md`: `price`, `stop_price`, `trail_offset`, `bid_price` and
  `ask_price` are integer **ticks**, not display floats, and `order.new.timestamp`
  is integer epoch **nanoseconds**, not float seconds. Added `arrival_seq` (the
  real time-priority key) and a note on the ticks-in / display-out convention.
- Regenerated the message reference from the spec.
- Fixed pagenumber being reset at every part in the Exchange Introduction PDF

## [v0.34.0] - 2026-09-09

Release Type: minor

### 📋 Summary
This release adds a command-line help system for discovering and reading
EduMatcher command documentation from the terminal.

### ✨ Additions
- Added `pm-help` with the `pm-man` alias for browsing command help

### 📚 Documentation
- Updated README wording for the new help command


## [v0.33.1] - 2026-09-09

Release Type: patch

### 📋 Summary
This patch release improves local gateway quote-leg reporting and tightens
test and documentation reliability.

### 🐛 Bug Fixes
- Fixed `QLEGS` output missing the symbol, quantity, and price for cached quote legs
- Fixed test failures caused by ambiguous dictionary keys and timing races on slower CI environments

### 📚 Documentation
- Fixed broken links across the user guide and training documentation

### 🛠 Internal
- Added `QLEGS` support to the example ALF clients


## [v0.33.0] - 2026-09-09

Release Type: minor

### 📋 Summary
This release adds operational position queries and a command to reopen a closed
order book. It also improves cancellation and market-maker quote replacement
performance while expanding order, auction, and risk-control support.

### ✨ Additions
- Added `position` queries to the command-line, ALF, and REST interfaces
- Added an admin `reopen` command to force-uncross a single symbol
- Added risk-control message definitions and support for market-order handling during pre-opening

### 🚀 Improvements
- Improved gateway-disconnect order cancellation by indexing orders instead of using a linear sweep
- Improved market-maker quote-leg replacement by indexing resting quote legs
- Improved ALF console command handling, completion, and position display

### 📚 Documentation
- Added documentation for reopening closed books, position queries, market orders during pre-opening, and expanded risk controls
- Updated market-maker, gateway, protocol, architecture, installation, and exchange-command documentation

### 🛠 Internal
- Added regression coverage for position queries, book reopening, gateway behavior, market-maker quote replacement, and order-book coverage
- Updated generated message models, release metadata, and documentation build tooling

## [v0.32.0] - 2026-09-05

Release Type: major

### 📋 Summary
This release fixes broken market-maker quote replacement after partial fills
and expands configuration options for the market-making bot. It also enhances the mm-bot so it may support being
a MM in multiple order books (symbols).

### ✨ Additions
- Make one instance of mm-bot able to support multiple symbols
- Added YAML configuration file support to `pm-mm-bot` with command-line overrides
- Added pluggable pricing strategy selection to `pm-mm-bot`, including the default `symmetric` strategy

### 🚀 Improvements
- Improved ticker startup recovery by requesting drop-copy state immediately
- Improved matching-engine performance and Multipass VM recovery tooling

### 🐛 Bug Fixes
- Fixed partially filled market-maker quote legs remaining on the order book after replacement
- Fixed tick-decimal registration in `pm-mm-bot`

### 📚 Documentation
- Updated market-maker bot and quote-handling documentation for configuration, pricing strategies, and partial-fill behavior
- Updated training material to make container installation the primary setup path and use consistent chapter numbering

### 🛠 Internal
- Added regression coverage for market-maker partial fills, quote replacement, configuration, and pricing behavior
- Updated performance test handling so per-test benchmarks are skipped by default in regular and CI test runs

## [v0.31.0] - 2026-09-04

Release Type: minor

### 📋 Summary
This release adds maker/taker fill attribution and configurable per-symbol
pre-trade order quantity and notional limits. It also expands configuration,
operator, and GUI visibility for the new risk controls.

### ✨ Additions
- Added `liquidity_flag` (`MAKER` or `TAKER`) to private fill notifications across engine, ALF, REST/WebSocket, and drop-copy flows
- Added per-symbol `max_order_qty` and `max_order_value` pre-trade risk limits updated generators (CLIO+GUI) to support this
- Added day-aware timestamps to the Log GUI

### 🚀 Improvements
- Improved `pm-opctl-cli show` with more detailed runtime information

### 📚 Documentation
- Updated configuration, risk-control, protocol, API, training, and first-trade documentation for liquidity attribution and order limits
- Updated the system trading verification design documentation for the current implementation
- Significant rewrite of the "Your-first-trade" in the concept section of the documentation

### 🛠 Internal
- Added regression coverage for liquidity flags, order-limit validation, configuration artifacts, and generated order-message events
- Regenerated bundled example configurations with the latest configuration generator


## [v0.29.2] - 2026-09-04

Release Type: patch

### 📋 Summary
This patch release fixes the GitHub Actions frontend container builds by
pinning a compatible npm version and updates the system trading verification
documentation to reflect the latest implementation.

### 🐛 Bug Fixes
- Fixed GHCR frontend image builds failing during npm workspace dependency resolution with an Arborist `edgesOut` error

### 📚 Documentation
- Updated the system trading verification design document with the implemented tick-validation and cancel-reason behavior

## [v0.29.1] - 2026-09-04

Release Type: minor

### 📋 Summary
This release improves matching-engine hot-path performance while strengthening
order validation, rejection reporting, and client-order correlation across the
gateway protocols. It also improves VM update workflows and fixes frontend
container builds in GitHub Actions.

### ✨ Additions
- Added explicit cancel reasons for rejected cancellations and circuit-breaker cancellations
- Added missing client-tag propagation to exchange events

### 🚀 Improvements
- Improved order-entry performance by avoiding redundant validation in the hot path and using lower-overhead order-ID generation
- Improved validation and rejection handling for order prices, tick sizes, and protocol wire values
- Improved VM upgrade and installation workflows, including automatic restart and snapshot handling
- Improved npm install compatibility for lockfile-free frontend container builds

### 🐛 Bug Fixes
- Fixed missing client tags on exchange events
- Fixed frontend GHCR builds failing with npm's Arborist deduplication error
- Fixed VM upgrade and development-node setup issues

### 📚 Documentation
- Updated user-guide, training, protocol, and design documentation for client tags, reject codes, tick validation, and same-day DAY-order persistence
- Added performance analysis and expanded matching-engine verification strategy documentation

### 🛠 Internal
- Added regression coverage for ALF wire bounds, cancel reasons, client-tag propagation, tick validation, and engine behavior
- Added hot-path performance benchmarks and related implementation cleanup

## [v0.29.0] - 2026-09-03

Release Type: major

### 📋 Summary
This release makes live order-book state persistent across same-day engine
restarts, including market-maker quote legs and DAY orders. It also adds a
macOS Multipass recovery utility and expands the persistence documentation.

### ✨ Additions
- Added persistence and restart recovery for market-maker quote legs
- Added `scripts/multipass-fix.sh` for restarting Multipass environments on macOS

### 🚀 Improvements
- Improved same-day restart handling so DAY orders survive an engine restart
- Improved engine recovery and persistence handling for restored orders and quote state

### 📚 Documentation
- Added a revised quote-persistence design document
- Expanded market-maker, persistence, installation, VM, and container documentation for the new restart behavior

### 🛠 Internal
- Added comprehensive regression coverage for quote persistence, order durability, restart recovery, and engine edge cases
- Updated project version metadata and documentation build references

## [v0.28.1] - 2026-09-02

Release Type: patch

### 📋 Summary
This patch release adds EPUB3 editions of the user guide and exchange
introduction while tightening documentation builds and process-control output.

### ✨ Additions
- Added EPUB3 generation for the user guide and exchange introduction
- Added EPUB artifacts to the main build workflow

### 🚀 Improvements
- Improved documentation builds to avoid unnecessary PDF regeneration
- Updated project dependencies and bundled example version references

### 🐛 Bug Fixes
- Fixed duplicated process entries in `pm-opctl-cli`
- Fixed a duplicated documentation Makefile target
- Fixed a missing user-guide chapter link in the navigation

### 📚 Documentation
- Updated the exchange introduction getting-started chapter
- Documented and integrated the new EPUB outputs

### 🛠 Internal
- Extended `scripts/mkbld.sh` to build and validate EPUB artifacts


## [v0.28.0] - 2026-09-01

Release Type: major

### 📋 Summary
This release establishes strict, durable identity and correlation contracts
across order entry, execution, clearing, statistics, drop copy, and CALF.
It removes pre-release compatibility paths in favor of explicit identifiers,
machine-readable rejections, and restart-safe persistence.

### ⚠️ Breaking Changes
- Replaced numeric trade IDs with durable `run_seq-counter` IDs such as `000042-000000001`; `trade.executed.run_seq` is required
- Made `trade_events.id` and `trade_log.trade_id` the sole database keys; existing clearing and statistics databases must be recreated
- Replaced the REST `client_order_id` request field with `client_tag`; the former is rejected
- Required `TRADE_ID` and `RUN_SEQ` on CALF `TRADE` messages, and added required `trade_ids` to drop-copy events

### ✨ Additions
- Added `client_tag` order correlation and `request_tag` amend/cancel correlation across REST, WebSocket, engine, and ALF `TAG`/`RTAG` fields
- Added canonical `reject_code` values to order acknowledgements, REST errors, and ALF `ACK`/`ERR` messages
- Added `trade_ids` to private fills, ALF `FILL`, and drop-copy events for direct trade-to-fill reconciliation
- Added `TRADE_ID` and `RUN_SEQ` to the CALF public trade tape

### 🚀 Improvements
- Improved restart safety by persisting the engine run sequence before recovery and using it to create globally unique, sortable trade IDs
- Improved CALF replay handling by suppressing repeated trade IDs before client callbacks and state updates
- Improved reconciliation by using durable trade IDs as the sole clearing and statistics execution identity

### 🐛 Bug Fixes
- Fixed executions disappearing from clearing after an engine restart due to reused trade IDs
- Fixed ALF `FILL` messages dropping the trade IDs already present on private fills
- Fixed trade-gap detection to track the dense counter within each durable engine run

### 📚 Documentation
- Updated ALF, REST, CALF, drop-copy, clearing, statistics, persistence, and generated message-reference documentation for the new contracts
- Updated Python and C protocol examples and training exercises to use durable trade IDs and replay-safe correlation

### 🛠 Internal
- Added cross-transport rejection-code coverage and all-flow causal-identity tests spanning orders, quotes, OCOs, combos, stops, and auctions
- Added strict generated-message, persistence-schema, restart, replay, and TCP gateway regression coverage

## [v0.27.3] - 2026-08-31

Release Type: minor

### 📋 Summary
This release adds supported configurations for starting order books without
market-maker seed quotes while preserving the existing seeded-book default.

### ✨ Additions
- Added the `require_mm_seed_quotes` configuration setting to allow market-maker gateways with genuinely empty books at startup
- Added `--no-mm-seed-quotes` to `pm-config-gen` for generating configurations without market-maker quote seeds
- Added twelve bundled `-nomm` example configurations covering every existing book-count and complexity profile

### 🐛 Bug Fixes
- Test of invalid sessions was dependent on the current engine config

### 🚀 Improvements
- Extended `pm-setup`, `pm-config-deploy`, and the container helper to select bundled `-nomm` configurations
- Updated `pm-cverifier` and engine configuration loading to validate and honour the new setting while retaining the previous default

### 📚 Documentation
- Documented empty-book startup, market-maker seed roles, the new configuration options, and data-directory resolution

### 🛠 Internal
- Added test coverage for no-seed configuration generation, validation, deployment, loading, and scheduler configuration selection

## [v0.27.2] - 2026-08-30

Release Type: patch

### 📋 Summary
This patch release fixes and streamlines the release workflow, reduces redundant
CI runs, and refreshes release references across the documentation.

### 🐛 Bug Fixes
- Restored direct execution of `scripts/mkrelease.sh`
- Fixed release monitoring to follow the CI run for the exact commit pushed to `main`

### 📚 Documentation
- Updated README wording, badges, citation metadata, and pinned deployment examples for version 0.27.2

### 🛠 Internal
- Reduced full CI push checks to `main` while retaining pull-request checks for `develop` and `main`
- Removed redundant package validation from the release script after artifacts have already passed the build checks
- Tightened coverage badge updates and aligned the badge colour with Shields.io conventions

## [v0.27.1] - 2026-08-29

Release Type: minor

### 📋 Summary
A major overhaul of the documentation to make sure it aligns with the updated 
deployment methods. Alongside it the User Guide gets a staged learning path.
The accompanying training material was also significantly revised, updated and
corrected.

### 📚 Documentation
- Added `docs/developer/08-dev-workflow.md` — the development inner loop:
rebuilding a web-app image, running an application on the host against the
containerised exchange, and which loop suits which change.
- Reworked `000-getting-started.md` and `040-running-the-exchange.md` around the
container install: both previously assumed a bare-metal, one-terminal-per-process
setup. Adds the three ways to run the exchange, documents `pm-opctl-cli` and its
three profiles in the User Guide for the first time, and gives container
equivalents for preflight, verification, monitoring, troubleshooting and shutdown.
- The training material have been split in several logical sections
- Reworked the Training Guide. The plan is now grouped into five parts, links to
the lessons (it previously linked every chapter title to the user guide instead),
and every chapter gained a "Pre-reading in the User Guide" block. Chapter 01 now
introduces `pm-admin` and the trader/operator console split explicitly.
- Restructured training chapter 12 (P&L & Clearing) around the three states the
subsystem actually has. End-of-day marks only exist after the engine broadcasts
`system.eod` on graceful shutdown, which the chapter never said — so a new
Interlude closes the trading day between Part A and Part B, each part is labelled
with the engine state it requires, and a new final exercise restarts the exchange
to show which numbers are settled and which are live. The verb reference now
classifies every command as live, historical or settled.
- Normalised all 165 console prompts in the training and user guides to the real
strings (`[TRADER01]>` and `[GW_ADMIN|ADMIN]>`), so a reader can no longer
mistake a documentation shorthand for a version difference.
- Replaced the invented `QLEGS` and `QBOOT` output in training chapter 09 with
the columns those commands actually render, and added an exercise that compares
the three `quote_refresh_policy` values by observing a partial fill under each.
- Corrected training chapter 10's claim that a combo means "either all legs fill
or none do". The all-or-none check runs at submission only: if any leg is short,
every leg rests as an ordinary order and can then be hit individually, moving the
combo to `PARTIALLY_MATCHED`. A new exercise demonstrates that leg risk returns
once a combo rests.
- Fixed the capstone (chapter 17), which regenerated the configuration with
`--force` and silently dropped `MM_MANUAL_01` (chapter 09) and `AI01`–`AI03`
(chapter 14); it also omitted the market-maker seeds, so the configuration it
produced would have been refused by `pm-config-deploy` with error M001 — and it
never deployed the configuration at all before starting the engine. All three are
fixed, the AI traders are now used in the trade-generation exercise, and a backup
step warns before the overwrite.

### 🐛 Bug Fixes
- Corrected the documented bind-host precedence: the four protocol gateways take
`--bind`, not `--host` (only `pm-log-srv` and `pm-api-gwy` use `--host`).
- Fixed 11 broken cross-references in the User Guide whose target headings had
been renamed.
- Corrected the trader GUI chapter, which documented ports `4173` and `5173`
throughout; both are `8093` (container) and `8193` (dev server).
- Corrected the TapeDeck chapter's dev-server ports (`5179` → `8190`/`5190`) and
its `API_GATEWAY_URL` examples, which pointed at `8080` — the read-only history
key is only valid on the `dashboards` instance at `8081`, so every one of those
examples produced a live book with empty history panels.
- Corrected the log console chapter's dev-server ports (`5178` → `8191`/`5191`)
and the `make dist` target name (`cdist`).
- Fixed a `pm-ticker --interval` example in the training guide; that flag does
not exist.
- All three web-application chapters now lead with the container stack rather
than the retired per-app `host.docker.internal` workflow.
- Fixed stale `pm-emo` command names and an outdated profile description in
`src/edumatcher/emo/README.md`, and two `lisgt` typos in `170-processes.md`.
- Fixed 28 documented commands that placed a global option (`--format`,
`--yes`, `--data-dir`) after the subcommand, where argparse rejects it with
"unrecognized arguments". Affected `pm-audit-cli`, `pm-log-cli`, `pm-stats-cli`,
`pm-index-cli` and `pm-index-admin-cli` across the user guide and training.
- Corrected every `pm-index-admin-cli` example: the flags were documented as
`--symbol`, `--ratio-numerator`, `--dividend-per-share`, `--shares-outstanding`
and `--initial-price`; the real ones are `--sym`, `--ratio N:M`, `--amount`,
`--shares` and `--price`.
- Corrected the BALF `ORDER_ACK` reject-code table, which was wrong in both the
training chapter and the protocol appendix (e.g. symbol-not-configured is
`0x03`, not `0x01`; invalid quantity is `0x0C`, not `0x02`).
- Fixed ~25 training exercises that showed operator commands (`BOOK`,
`SESSION|STATE=`, `CANCEL_SYM`, `KILL|GW=`) under a trader-console prompt. Those
commands do not exist in `pm-alf-console` and the exercises could not work.
- Added the missing `pm-config-deploy` step to training chapters 02, 09, 11 and
14, which told the reader to edit YAML and restart the engine — a no-op, since
processes read the compiled artifact.
- Fixed `pm-ticker --interval` (the flag is `--db-interval`), `pm-audit
--log-file` for the audit trail (it is `--audit-log-file`), and
`pm-scheduler --immediate` (it is `--now`).
- Corrected training chapter 01's symbol configuration, which used
`tick_size`/`last_price`/`description` — keys the engine silently ignores —
instead of `tick_decimals`/`last_buy_price`/`last_sell_price`.

### 🛠 Internal
- `scripts/checkdocs.py` verifies the documentation against the code: every
relative link and anchor, every `pm-*` command and `--flag` shown in a code
block (checked against the real argparse output, including subcommand flags and
global-option ordering), and every embedded engine configuration (run through
`pm-cverifier`). Runs in CI; `poetry run python scripts/checkdocs.py` for all
three. A block that deliberately shows wrong usage opts out with
`# checkdocs: ignore`.
- `make build-guis [GUI=<app>]` and `make up-all BUILD=1` in `deployment/docker`
— until now no target rebuilt a web-app image, so a change in `web-apps/` was
silently invisible after `make up-all`.
- `make dev-env GUI=<app>` prints the environment needed to run one web
application on the host against the running backend container.


## [v0.27.0] - 2026-08-29

Release Type: major

### 📋 Summary
This release makes the network model uniform. Every service-layer listener —
the four protocol gateways, `pm-log-srv` and `pm-api-gwy` — now binds `0.0.0.0`
by default and is controlled by one variable, replacing the mix of
loopback-bound example configurations and a container entrypoint that rewrote
them. `pm-engine` and `pm-index` keep their loopback default, so the two planes
are now separated by intent rather than by accident. Bare-metal installs that
relied on the old defaults should read the behaviour note below. The release
also adds the missing development targets for rebuilding a web-app image and
for running a web application on the host against a containerised exchange.

### ⚠️ Behaviour Changes
- Service-layer listeners now bind `0.0.0.0` by default. The four protocol
gateways, `pm-log-srv` and `pm-api-gwy` previously took `127.0.0.1` from the
bundled example configurations. **On a bare-metal (pipx/Poetry) install these
sockets are now reachable from your network**; set
`EDUMATCHER_GATEWAY_BIND_HOST=127.0.0.1` to restore the previous behaviour for
a whole install. Container installs are unaffected — the namespace, and
`BIND_ADDR`, still decide host exposure.
- `pm-engine` and `pm-index` are unchanged and still default to `127.0.0.1`
(`EDUMATCHER_ENGINE_BIND_HOST` / `EDUMATCHER_INDEX_BIND_HOST`, opened by
`ZMQ=1` / `EM_ZMQ=1`).

### ✨ Additions
- New User Guide chapter `001-learning-path.md` — a staged route through the
documentation, from a running exchange in fifteen minutes to a venue of your own,
with exact commands and a checkpoint at every step.

### 🚀 Improvements
- Added `EDUMATCHER_GATEWAY_BIND_HOST`, a single deployment-wide override for
every service-layer bind host. Precedence is `--host` flag, then this variable,
then `bind_address:`/`host:` in the engine configuration, then `0.0.0.0`.
- The twelve bundled example configurations now specify `0.0.0.0`, and the
container entrypoint no longer rewrites loopback binds — the deployed
configuration is byte-for-byte the one supplied.
- `pm-config-show` reports the bind host each process will actually use rather
than the literal in the YAML.

### 📚 Documentation
- Rewrote the networking sections of the installation guide and the container
and networks developer chapter around the two-plane model.

### 🐛 Bug Fixes
- Fixed `web-apps/trader-gui/Makefile`: `build-debug` was indented with spaces,
which made the whole Makefile unparseable, and the `install` target was
misspelled `iinstall`.

## [v0.26.3] - 2026-08-29

Release Type: patch

### 📋 Summary
This patch release makes full container deployments more robust when multiple
EduMatcher installs share fixed container names and host ports. It also improves
the guidance for installing, inspecting, and operating the container stack.

### 🚀 Improvements
- Added `mounts` commands to show each container's host mounts, runtime state, and image source

### 🐛 Bug Fixes
- Fixed container startup attaching to a same-named container from a different EduMatcher install

### 📚 Documentation
- Expanded container, installation, and training documentation with deployment diagnostics and clearer installation workflows

## [v0.26.2] - 2026-08-28

Release Type: patch

### 📋 Summary
This patch release fixes the container image publishing workflow.

### 🐛 Bug Fixes
- Fixed name-prefix collision, `edumatcher` is a prefix of all four
`edumatcher-*-gui` names, so that glob over-matches.

### 📚 Documentation
- Added note on the alternative handling of matching image names.


## [v0.26.1] - 2026-08-28

Release Type: patch

### 📋 Summary
This patch release fixes the container image publishing workflow and clarifies
the one-time GitHub Container Registry permissions needed for releases.

### 🐛 Bug Fixes
- Fixed backend image publishing on Ubuntu 24.04 by selecting the Python version required by the project

### 📚 Documentation
- Added guidance for granting repository write access to pre-existing GHCR packages


## [v0.26.0] - 2026-08-28

Release Type: major

### 📋 Summary
This release introduces a beta version of a complete container distribution and installation workflow, consolidates deployment assets under a single directory, and standardizes proxy, port, and container handling across the web applications. EduMatcher can now be installed and operated as a published container stack using a curl-based bootstrap flow.

### ⚠️ Breaking Changes
- Moved the top-level `container/` and `vm/` deployment assets to `deployment/docker/` and `deployment/vm/`; scripts, automation, and documentation that reference the previous paths must be updated
- Reworked container Makefiles, Compose files, environment settings, and image handling around the unified deployment workflow; existing local overrides should be reviewed against the new examples

### ✨ Additions
- Added a curl-based installer and management script for installing and operating the complete EduMatcher container stack
- Added published container-image workflows for building and releasing the exchange services and web applications
- Added Compose profiles for launching the full GUI suite or Config GUI alongside the exchange container stack

### 🚀 Improvements
- Improved proxy handling across container and web-application builds, including translation of localhost proxies for container access
- Improved port handling and Compose configuration for Config GUI, Log GUI, Terminal GUI, and Trader GUI deployments
- Unified container build, startup, distribution, and cleanup targets across the web applications
- Improved deployment and VM scripts to use the consolidated directory structure and current release artifacts

### 📚 Documentation
- Added a comprehensive installation chapter (`005-installation.md`) covering container, VM, and development installation paths
- Expanded developer documentation for container networking, bind/connect behavior, release management, and VM runtime images
- Updated getting-started, training, deployment-design, and README guidance for the new deployment layout and container release flow

### 🛠 Internal
- Updated the GitHub release tooling to publish container images and assemble the complete container distribution
- Reorganized deployment sources under `deployment/` and aligned top-level Makefile targets with the new layout
- Added optional `PIP_INDEX_URL` support for container builds that use a local or private Python package index
- Fixed container proxy propagation when host proxy variables use localhost addresses
- Fixed web-application container port mappings and runtime configuration inconsistencies

## [v0.20.4] - 2026-08-24

Release Type: minor

### 📋 Summary
This release introduces stronger operator controls and visibility for order-book diagnostics, expands container/network deployment support, and improves operational tooling across engine-adjacent processes. It also brings broad documentation and test coverage updates for the new workflows.

### ✨ Additions
- Added price-level order composition support, including new ADMIN-facing command flows for inspecting per-order makeup at a symbol or specific price level
- Added command-client and CLI support for the new order-inspection flows used by operator tooling
- Added container network guidance and bind/connect deployment documentation for containerized exchange operation
- Added generated and spec-level order message definitions needed for the new command and engine paths

### 🚀 Improvements
- Improved board, viewer, ticker, and orders process behavior around startup/runtime handling for more reliable operator visibility
- Improved operational script behavior and CLI ergonomics in pm-emo and related utilities
- Improved gateway port and configuration handling used by containerized and local workflows
- Improved log CLI and command console behavior for day-to-day exchange operations

### 🐛 Bug Fixes
- Fixed command and engine handling gaps around order-level inspection and acknowledgement flow
- Fixed runtime edge cases in board/order processing paths that could degrade live monitoring output
- Fixed container setup and entrypoint handling issues affecting repeatable local startup

### 📚 Documentation
- Added and updated User Guide sections for exchange commands, process topology, and message-reference coverage of the new order-inspection behavior
- Updated all process arguments to cover all available options in current release
- Added developer container/network documentation and expanded VM/runtime guidance
- Updated training and getting-started content to reflect the current container and operator workflows

### 🛠 Internal
- Added extensive tests for engine handlers, commands, orders runtime, log CLI, and UI/engine gap scenarios
- Added dedicated tests for price-level order inspection and related command interfaces
- Updated project metadata and dependency/config wiring needed by the new message and command surface


## [v0.20.3] - 2026-08-22

Release Type: minor

### 📋 Summary
This release adds container deployment support and small operational improvements for running and inspecting EduMatcher systems. It also makes index startup more convenient and expands the history-handling documentation.

### ✨ Additions
- Added container deployment support for easily running an EduMatcher system
- Added `up` and `down` aliases for the operational script's `start` and `stop` commands

### 🚀 Improvements
- Improved `pm-index-cli` startup to use the canonical engine configuration when no configuration is specified

### 📚 Documentation
- Added guidance on history handling to the index documentation

### 🛠 Internal
- Preserved the container `.wheel/` directory in Git for local deployment artifacts

## [v0.20.2] - 2026-08-21

Release Type: minor

### 📋 Summary
This release adds clearer configuration inspection through a new tool and setup controls, improves VM and exchange startup behavior, and extends the operational documentation and development tooling.

### ✨ Additions
- Added `pm-config-show` for displaying the deployed configuration in a readable terminal format
- Added a `--config` option to `pm-setup` for selecting the configuration used during setup
- Added VM update support and top-level Makefile targets for creating and provisioning development nodes

### 🚀 Improvements
- Improved VM startup to launch all configured processes by default
- Improved board startup so it obtains an initial drop-copy snapshot before displaying market data
- Improved basic reference-data setups by handling configurations without enabled sessions
- Improved the documentation build pipeline with quieter output and expanded setup guidance

### 🐛 Bug Fixes
- Fixed `pm-opctl-cli` version reporting and corrected formatting issues in the operational scripts
- Fixed Pyright-reported type issues and related lint failures

### 📚 Documentation
- Added a complete table of ports used by exchange processes to the process guide
- Added documentation and design notes for `pm-config-show`, VM update workflows, and setup configuration selection
- Added a curl API example to the VM completion message

### 🛠 Internal
- Updated development and VM automation for repeatable node creation, provisioning, and startup
- Added test and cleanup updates for the new configuration, board, and VM behavior

## [v0.20.1] - 2026-08-19

Release Type: minor

### 📋 Summary
This release improves the local GUI and web-app development workflow, makes deployment and VM setup more reliable, and expands the documentation around Trader GUI and containerized development operations.

### ✨ Additions
- Added a unified development orchestration workflow for launching the GUI apps from a single Makefile during local development
- Added clearer deployment design guidance covering the web-apps and their local container setup

### 🚀 Improvements
- Improved the web-app build and runtime setup to handle npm/CLI compatibility issues and keep development ports aligned across the web stack
- Improved VM bootstrap and local virtual-environment setup to handle initial environment creation and cleanup more reliably
- Improved the Trader GUI and web-app documentation flow for easier onboarding and maintenance

### 🐛 Bug Fixes
- Fixed web-app startup and build issues caused by port conflicts, cleanup gaps, and compatibility problems in the local development flow

### 📚 Documentation
- Updated deployment, VM, and Trader GUI documentation, including README guidance for the newer containerized workflows
- Added and refreshed documentation covering the user-guide entry points and local orchestration steps for GUI development

### 🛠 Internal
- Hardened the Multipass and local-venv setup scripts with cleaner progress messages, validation, and bootstrap fixes
- Tightened web-app cleanup, test fixes, and automation around the developer workflow and environment bootstrapping

## [v0.20.0] - 2026-08-16

Release Type: major

### 📋 Summary
This release introduces schema-driven message generation, richer API-gateway recovery and bootstrap capabilities, and a new Trader GUI. It also adds operational health tooling, improves startup resilience, and substantially expands the protocol and developer documentation.

### ⚠️ Breaking Changes
- Replaced hand-maintained message models and serializers with generated artifacts produced from the `spec/messages` YAML definitions; downstream integrations that import or depend on the previous message implementations must regenerate or update their usage
- Changed API-gateway WebSocket and market-data recovery contracts to use sequenced private events, snapshots, stream groups, and resume boundaries
- Moved the web applications into `web-apps/`, requiring deployment and development workflows that referenced their previous locations to be updated

### ✨ Additions
- Added `pm-msgen`, a schema-driven message generator that produces message models, serializers, C headers, C sources, and documentation from the protocol specifications
- Added API-gateway bootstrap endpoints and market-data snapshot/resume support for recovering clients and newly connected consumers
- Added a new Trader GUI with the APIs and recovery behavior needed for efficient trading workflows
- Added the EduMatcher Operational Scripts (`pm-emo`) with mode subcommands and cheap TCP health checks
- Added uptime, memory, restart, and process rediscovery information to `pm-opctl`
- Added health checks to `pm-stats-cli` and startup support for stats, audit, and clearing processes before the engine is ready

### 🚀 Improvements
- Improved API-gateway administration with compiled reference-data access, replay boundaries, correlated mass-cancel and session-transition commands, risk state, circuit-breaker controls, and index rebalance operations
- Improved gateway and client recovery with event sequencing, per-symbol subscriptions, group identifiers, snapshots, and stream sequence markers
- Improved configuration generation with readable command-string comments and regenerated examples that match the current compiler and schema
- Improved engine resilience when receiving malformed or faulty messages
- Improved VM, virtual-environment, npm, and installation workflows for more reliable development setup

### 🐛 Bug Fixes
- Fixed configuration examples and generator/compiler mismatches that could produce stale or invalid reference-data files
- Fixed CI test failures caused by timing and leaked log-level state
- Fixed formatting, lint, and build issues across generated administration messages and gateway code

### 📚 Documentation
- Added the message-generator developer guide, protocol specifications, generated examples, and a developer presentation
- Added and updated Trader GUI, API-gateway recovery, bootstrap API, authentication, and market-data snapshot/resume design documentation
- Updated the User Guide message reference, REST API reference, configuration, operations, trading GUI, and protocol chapters to match the current implementation
- Added training presentation PDFs and expanded finance material covering combo and implied orders

### 🛠 Internal
- Reworked message producers, consumers, and documentation generation around a single YAML specification source
- Added generated C and Python protocol artifacts and expanded integration coverage for API-gateway recovery and new operational tooling
- Added web-application repository guidance and build workflow updates

## [v0.19.1] - 2026-08-07

Release Type: minor

### 📋 Summary
This release improves documentation quality and PDF usability across the User Guide and Exchange Intro outputs. It also expands training and finance learning material with new reference content and packaged presentation assets.

### ✨ Additions
- Added new finance introduction material for combo and implied orders
- Added packaged training presentation PDFs for easier offline distribution

### 🚀 Improvements
- Improved internal markdown link rewriting in Pandoc PDF builds for User Guide chapters
- Improved exchange-intro PDF link resolution to match user-guide behavior
- Improved dark-theme PDF link color contrast for better readability
- Improved training documentation coverage for configuration and API sections

### 🐛 Bug Fixes
- Fixed PDF chapter links that were emitted as literal markdown file links instead of internal document anchors

### 📚 Documentation
- Updated terminal GUI and TapeDeck related documentation and training content
- Updated exchange-intro and user-guide narrative content for clearer onboarding

## [v0.19.0] - 2026-08-07

### 📋 Summary
This release focus on extending the REST API with several areas and also improve the API documentation
and add a new normative reference appendix of all endpoints. 
Internally a rework of the mermaid filter, used in building the documentation via Pandoc, have been forked
and updated to cache generated PDF images which results in a dramatically reduced build time for the documentation.

### ⚠️ Breaking Changes
- Changed cumulative market-data subscription behavior to track symbol/channel pairs directly (instead of widening to a cross-product), which may reduce previously over-broad streams in existing clients

### ✨ Added
- Added API-gateway order visibility improvements: new admin endpoints for active orders and per-order lifecycle, plus richer monitor snapshots for operators
- Added stronger WebSocket state and recovery support: post-auth snapshots, sequence markers, and clearer event metadata for reconnecting clients
- Added market-data subscription enhancements with per-symbol/per-channel rules and explicit acknowledgement feedback for rejected or always-on channels
- Added config/runtime support for API-gateway order retention (`order_retention_sec`) and optional audit index integration for deep order-history lookups
- Added command correlation and acknowledgements for session transitions and kill-switch flows, plus richer order lifecycle events (including combo/OCO/quote relationships)
- Added APIs for getting reference data as a single source of truth

### 🚀 Improvements
- Improved the REST API documentation with a new separate normative API reference

### 🐛 Fixed
- Fixed API-gateway order-cache growth by expiring terminal orders after a configurable retention window while keeping active orders and positions intact
- Fixed silent session-transition failures by returning explicit acceptance/rejection outcomes to callers
- Fixed kill-switch concurrency limits by introducing command-level correlation instead of per-gateway serialization
- Fixed previously hard-to-detect WebSocket event drops by surfacing counters in health checks and logs

### 📚 Documentation 
- Updated devel documentatoin with information about the new mermaid-filter and configuration

### 🛠 Internal
- Added our own version of mermaid-filter that caches the generated PDF images. This cuts down the documentation build process by >5x !

## [v0.18.0] - 2026-08-04

Release Type: major

### 📋 Summary
This is again a substantial release which has improvement in almost all areas and several new features.

This release introduces TapeDeck, the new read-only `pm-terminal` trader information terminal, and follows it with hardening in CALF recovery, statistics correctness and developer setup automation.

The engine configuration now has exactly one location, and it is compiled. Every `pm-*` process reads `<EDUMATCHER_DATA_DIR>/ref_data/engine_config.json`, an artifact with every default already resolved and every value already validated. None of them accepts a path to it: the `--config`/`-c` flags and the `EDUMATCHER_CONFIG` variable are gone. 

 A new `pm-config-deploy` validates, compiles and installs an authored configuration, separating the file you edit and version from the artifact the exchange runs.

### ⚠️ Breaking Changes

- Removed `--config`/`-c` from `pm-engine`, `pm-scheduler`, `pm-api-gwy`, `pm-index`, `pm-md-gwy`, `pm-ralf-gwy`, `pm-balf-gwy`, `pm-alf-gwy`, `pm-dc-gwy`, `pm-log-srv` and `pm-ai-swarm`. `pm-cverifier`, `pm-config-gen` and `pm-index-cli` keep their explicit paths: they operate on arbitrary files by design and cannot desynchronise a running exchange
- Removed the `EDUMATCHER_CONFIG` environment variable. `EDUMATCHER_DATA_DIR` is now the only location knob, and it relocates the configuration together with `stats.db`, `log.db` and `audit.log` — so a wrong value fails loudly instead of degrading quietly
- Removed `pm-setup --config-dest`. The bundled sample is always compiled into `<DATA_DIR>/ref_data/`, so a fresh install can start the exchange immediately
- Changed `pm-scheduler` to exit with a fatal error when no configuration is deployed, rather than falling back to its built-in timetable. Against a fixed path a missing file means nothing was deployed, and running a schedule the engine has never seen is worse than not starting
- `pm-config-deploy` now **compiles** rather than copies. It validates the authored YAML with all four `pm-cverifier` layers, resolves every default once, and writes `<DATA_DIR>/ref_data/engine_config.json`. Every `pm-*` process reads that artifact; the YAML is installed beside it for provenance only
- Deploying is stricter than starting used to be. A configuration with a `MARKET_MAKER` gateway and no `market_maker_quotes` (`M001`), or an API credential naming a `gateway_id` absent from `gateways.alf` (`M022`), now refuses to deploy where it previously ran. Warnings do not block — a command that refused on advice would push people back towards editing the deployed copy by hand
- `pm-setup` compiles the bundled sample rather than copying it, so a fresh install starts on a real configuration instead of built-in defaults
- The Config GUI's download is the *authored* file; run `pm-config-deploy` on it before starting the exchange
- Existing stats databases can not be used

### ✨ Additions

- Compiled configuration
    - The seven subsystem loaders no longer parse YAML at runtime; each returns its section of the artifact. Defaults are decided once at compile time rather than in eight places that nothing kept in step
    - Absence and corruption are now distinguished. No artifact yields dataclass defaults, exactly as a missing YAML did, so read-only tools like `pm-calf-spy` and `pm-viewer` still run on a machine that has never had a configuration installed. An artifact that cannot be parsed, or whose schema version is unknown, raises instead
    - Added `edumatcher.config_artifact`: the artifact schema, a generic dataclass↔JSON codec, and the single reader every subsystem now uses. Around twenty config dataclasses across eight sections are (de)serialised by one codec rather than by hand-written per-class methods that would be one more thing to drift
    - Added a `meta` block recording schema version, compiler version, compile time, source path and two digests. `source_sha256` answers "has the authored file changed since this was built?" — checked at startup and warned about per process. `content_sha256` answers "has this file changed since it was built?" — recomputed on every load, and a hand-edited artifact is refused. It detects modification rather than malice: the digest travels inside the file it protects, so anyone who edits the payload can recompute it
    - Added a startup line to every process that reads the configuration, naming the artifact, when it was compiled and from which source
    - Added `pm-config-deploy`, which validates an authored `engine_config.yaml` with the same loader every process runs at startup and installs it as the deployed copy — so a successful deploy cannot be followed by a process failing to parse the file. The write is staged and renamed, so a process starting mid-deploy sees either the old configuration or the new one, never half of either. `--show` prints the deployed path
    - Added a startup `using engine config <path>` line to the eight processes that read it
- Reopening auctions (ACE)
    - Removed the per-level `resumption_mode` config field. It was settable, validated by the loader, checked twice by `pm-cverifier` (`S034`, `S069`), generated by `pm-config-gen` via three `--cb-resumption-l*` flags and documented in the config spec — and branched on nowhere. `AUCTION` and `CONTINUOUS` behaved identically. It could not have been implemented as specified either: LIMIT orders rest freely during a halt, so `CONTINUOUS` would restart matching on a crossed book, which is exactly what the unconditional uncross exists to prevent
    - Replaced the engine's `resumption_mode`/`mode` payload fields with `halt_source` (`CB` or `ADMIN`), which says what caused the halt. Whether a halt ends by itself is already expressed by the presence of `resume_at_ns`
    - Renamed CALF's `CB|MODE=` to `CB|SRC=` to match, and ALF's `RESUME|MODE=` to `RESUME|SRC=` — the ALF field read `resumption_mode` from a payload that only ever carried `mode`, so it had always been empty
    - Removed `pm-cverifier` codes `S034` and `S069`
    - Added **Automated Corridor Expansion** to circuit-breaker reopenings, modelled on Deutsche Börse's ACE and Nasdaq Rule 4120(c)(7). A halt now reopens only if the indicative uncross price falls inside a price corridor centred on the breaker's reference price. If it does not, the corridor widens one rung and another call phase begins instead of printing an outlying price. Configured under `circuit_breaker.reopening`, exchange-wide via `circuit_breaker_defaults` with per-symbol overrides that merge field-by-field
    - Added a **random end** to every reopening call phase, initial and extended. `halt_duration_ns` and each rung's `min_duration_ns` are now minimums, with a delay drawn uniformly from `[0, random_end_max_ns]` on top. A reopen instant that everyone can predict is one the last order in can target with full sight of the book and no time for anyone to respond. Set `random_seed` under `circuit_breaker_defaults` for reproducible demos; leave it unset for OS entropy
    - Added the **closing auction as ACE's backstop**, following Nasdaq's Hybrid Closing Cross. Because the ladder's last rung repeats indefinitely the corridor never stops widening, so ACE has no terminating condition of its own — the end of the trading day supplies one. A symbol still halted at `CLOSED` prints at the corridor boundary for a buy/sell imbalance, or at the equilibrium if that now sits inside. This is the only place the engine imposes a price rather than discovering one, and it can deliberately leave the book crossed: interest beyond the boundary survives to the next session rather than executing at a price the corridor exists to reject
    - Added `circuit_breaker.extend.{SYMBOL}`, published on every corridor adjustment with the indicative price and quantity, the imbalance side, the widened corridor, the expansion index and the new `resume_at_ns`. `circuit_breaker.halt.{SYMBOL}` gained `corridor_low`, `corridor_high` and `expansion`; a backstop resume carries `reason: "CLOSING_BACKSTOP"`, `clamped` and `print_price`
    - Added `pm-config-gen` flags `--no-ace`, `--ace-initial-band`, `--ace-expansions`, `--ace-random-end-ns` and `--ace-random-seed`, plus `--symbol-opts` keys `ace_enabled`, `ace_initial_band` and `ace_random_end_ns`
    - Made the ACE expansion ladder exchange-wide and *enforced* it: the loader rejects `circuit_breaker.reopening.expansions` on a symbol and `pm-cverifier` reports `S112`. It had been accepted by the loader but modelled by neither the Config GUI nor `pm-config-gen`, so a hand-authored per-symbol ladder was silently discarded the first time the file passed through the GUI. A capability one tool honours and another drops is worse than either consistent answer. A symbol may still override `initial_band_pct`, `enabled` and `random_end_max_ns` — the corridor's starting width describes the instrument, the escalation schedule describes the venue. See the README for what lifting the restriction would cost
    - Added `pm-cverifier` codes `S104`–`S111` for the `reopening` block. `S110` rejects a per-symbol `random_seed` as an error rather than a warning: the generator is engine-wide, so such a seed would be stored and then silently ignored, leaving the symbol looking configured while behaving as though it were not
- CALF carries display precision
    - Added `REF=` to `WELCOME` and the `SYMBOLS` reply: per-symbol `SYM:DEC` tuples carrying each instrument's `tick_decimals`. CALF clients previously had no way to learn an instrument's display precision at all — the only source was `GET /api/symbols`, which requires a *trading* credential that a market data consumer has no business holding — so every client assumed the default of `2` and was quietly wrong about any symbol configured otherwise, on every price it rendered
    - Kept it off the market data channels deliberately. `tick_decimals` never changes for a symbol, so repeating it on `TOP` or `TRADE` would put a constant on the hottest path in a protocol whose `MD` messages are explicitly deltas. It is reference data and rides the handshake
    - Made its *presence* the capability signal, as `CH_SUPPORTED` already does, so `PROTO` stays `CALF1` and no client breaks. A client seeing no `REF` falls back to `2` knowingly rather than by accident. `REF` covers exactly the symbols in `SYMBOLS=` and is omitted alongside it, so there is no partially-populated state to reason about
    - Chose the `SYM:DEC` tuple over parallel positional lists so it can grow to `SYM:DEC:MULT:CCY` when contract multiplier and currency are defined, with no further protocol change. Clients ignore trailing components they do not recognise
- CALF carries ACE
    - Extended CALF's `CB` channel with the reopening corridor: `CORRLO`, `CORRHI` and `EXP` on a halt, and a further `CB` event with `STATUS=HALTED` and updated values on every corridor expansion. `pm-md-gwy` now subscribes to `circuit_breaker.extend.` — without it ACE was invisible to every external client, which is worse than not having the feature: a terminal would show a `RESUMEAT` that had already passed and report the symbol as overdue to reopen, indefinitely. No `STATE` event accompanies an extension, since the symbol was halted before and after
    - Added `INDICPX`, `INDICQTY` and `IMB` to expansion events — the indicative uncross price, the quantity that would have executed, and which side the imbalance ran. Deliberately event-only and absent from the `SNAP` baseline, because they are computed once at the end of a call phase and replaying them later would assert a stale price for a book that has kept moving. `CORRLO`/`CORRHI`/`EXP` *are* in `SNAP`: they describe the halt still in force
    - Added `REASON=CLOSING_BACKSTOP`, `CLAMPED` and `PRINTPX` to a resume forced by the end of the trading day, so a client can tell a price the exchange imposed at the corridor boundary from one the book discovered
- Circuit Breakers
    - Added `reason` to `auction.result.{SYMBOL}`, surfaced as CALF `AUCTION|REASON=`: `SCHEDULED` (leaving a non-matching session phase), `REOPEN` (a halted symbol reopening) or `RECOVERY` (restored GTC orders at startup). The three were previously indistinguishable, so no client could tell a circuit-breaker reopening from the closing auction
    - Added per-symbol fan-out of exchange session transitions on CALF `STATE`. A subscription matches `SYM=*` or an exact symbol, and transitions were published only as `SYM=*`, so a client watching one instrument saw its halts and resumes but never learned the exchange had opened or closed. Halted symbols are deliberately skipped — a halt outlives the phase it began in
    - The terminal now labels the auction banner by reason rather than always saying "Auction uncrossed", and shows the halt source and reopening time as the independent facts they are
- TapeDeck trader information terminal
    - Added TapeDeck, the new read-only `pm-terminal` trader information terminal, with Overview, Symbol Detail, Trade Tape, Movers, Index and Session/Halt views behind a shared Fastify bridge that fans one CALF uplink and one history proxy out to multiple browser tabs
    - Added the remaining trader-facing screens around the original market overview: an Index board, a cross-symbol time-and-sales tape, movers rankings, per-symbol depth and halt detail, previous-close-aware symbol detail, and wallboard-style paging and density controls
    - Added a reusable Python `edumatcher.calf_client` together with C and Python CALF recovery examples, so external consumers can follow the standalone `RESUME` flow, decode handshake reference data and build gap-aware subscribers against the same protocol TapeDeck uses

### 🐛 Fixes
- Fixed `country` never reaching `EngineConfig`. It is emitted by `pm-config-gen` and validated by `pm-cverifier`, but no loader field captured it, so the compiled artifact dropped it and `pm-scheduler` was the only process that had ever read it — through its own private YAML parse
- Fixed schedule times being stored raw. `str(schedule_raw.get("pre_open"))` turned an unquoted `9:30`, which PyYAML reads as the sexagesimal integer `570`, into the string `"570"`, while `pm-scheduler` normalised the same file to `"09:30"`. `normalize_hhmm` now lives with the loader, so the artifact only ever holds canonical `HH:MM`
- Fixed `pm-index` re-parsing the YAML for constituent reference data. `outstanding_shares` and `reference_prices` are gathered from the constituent symbols rather than being fields of their own, so the artifact always carried enough; `index_runtime_configs()` now takes an `EngineConfig`
- Fixed `pm-md-gwy` reading its settings and its symbol universe through separate calls, so the two could describe different exchanges — the original failure this work began from
- Fixed the ALF gateway's `RESUME|MODE=` field, which read `resumption_mode` from a payload that only ever carried `mode`, and had therefore always been empty
- Fixed the scheduled `CLOSING_AUCTION → CLOSED` uncross sweeping symbols that were still halted. `_run_uncross()` iterated every book unconditionally, so a halted symbol was uncrossed by the session transition at the true equilibrium — which with ACE in place would have bypassed the corridor and the extension ladder entirely. Halted symbols are now skipped by the sweep and resolved by the backstop instead
- Fixed `pm-config-gen --cb-levels` advertising a `RESUMPTION_MODE` fourth field in its help text, and `010-configuration.md` documenting `cb_resumption_l1`/`l2`/`l3` `--symbol-opts` keys. Both described the knob removed earlier in this release
- Fixed CALF reporting a resumed symbol as `SESSION=CONTINUOUS` regardless of what the exchange was actually doing. `CircuitBreakerState.should_resume` consults no session state, so a timed halt can outlive its phase: an L2 halt (15 minutes by default) triggered shortly before the close resumes into `CLOSING_AUCTION` or `CLOSED`, and CALF was telling every client the symbol was trading on a closed exchange. A resume now rejoins the current session
- Fixed a symbol's cached session state being pinned by its first halt. `state_snapshot_fields` falls back to the exchange state only for symbols absent from `symbol_state`, and nothing updated that map afterwards — so any symbol that had ever halted reported a stale session in every later `SNAP`, for the rest of the day
- Multiple calculations and conceptual fixes in stats module including better discovery of lost information


### 🚀 Improvements
- Improved `pm-stats` after review hardening: trading-day classification, API/history semantics, gap visibility, query results and derived calculations now follow the corrected post-review rules rather than quietly mixing incompatible assumptions
- Improved stats ingestion safety with explicit feed-gap detection, a single-writer lock and tick-size-aware schema/calculation updates, and now refuse older stats databases rather than interpreting them under the wrong schema semantics


### 📚 Documentation 
- Added a full TapeDeck user-guide chapter covering container, Compose, separate-server and local-development operation, plus a user-facing screen tour and configuration reference
- Expanded the CALF gateway, protocol and training chapters to cover standalone `RESUME` recovery, gap-aware subscribers, handshake reference data and the market-data semantics TapeDeck depends on
- Added and refreshed design and presentation material for stats follow-up work, reference-data configuration, ALF/CALF/RALF/API gateway intros, drop-copy and the message-generator proposal
- Rewrote the configuration, getting-started, processes, FAQ and training-installation chapters around the authored-versus-deployed split, and added a `pm-config-deploy` section to the process reference
- Removed the config-path resolution order from the ALF, BALF, DC1 and CALF gateway chapters — there is nothing left to resolve
- Noted in the CALF gateway chapter why the single location matters most there: `pm-md-gwy`'s symbol universe is what `WELCOME|SYMBOLS=` and the `SYMBOLS` reply are built from
- Documented that a halt *is* a reopening auction's call phase: LIMIT orders rest, MARKET/FOK/IOC are rejected, no matching runs, and the halt always ends in an uncross. This was already the behaviour; nothing in the docs said so plainly, and the removed `resumption_mode` implied a choice that did not exist
- Rewrote the resumption section of the risk-controls chapter, and updated §920, §240, §241, §270, §990, the configuration chapter and the MM-quotes concept page
- Tweak blue header color for better visibility in the dark-theme
- Several introduction presentations has been added under `docs/presentation` 
- Rewrote intro and run-playbook in the user-guide
- Added several presentations for gettting started with EduMatcher


### 🛠 Internal
- Added `tests/test_config_single_source.py`, parametrised over every runtime entry point, asserting each rejects a config path and runs with no arguments at all
- Added `tests/test_config_deploy.py` covering validation, atomic replacement, and leaving a previous deployment intact when the new file is bad
- Fixed `test_api_gateway_history.py` and `test_api_gateway_pagination.py` helpers to forward `from_date`/`to_date`; calling the handlers directly leaves FastAPI's `Query` sentinels bound to those parameters
- Added extensive TapeDeck bridge, browser and engine test coverage for reconnect replay, data age, sorting, auction indication, previous-close handling, session countdowns and CALF replay repair
- Added stats follow-up tests around trading-day handling and feed-gap detection, and aligned build/setup tooling around local Poetry virtualenvs, initial-venv bootstrap and Multipass development snapshots
- Added stronger `scripts/verify_setup.sh` environment checks for Node/npm, Chrome, XeLaTeX, `readline-devel`, Pandoc >= 3.10, `DejaVu Sans`, required TeX style packages, `make` and `gcc`, with Fedora-aware package handling and guidance for unsupported Linux distributions
- Added `vm/mkdevnode.sh` plus root Makefile support to create, provision, restart and snapshot a Multipass Ubuntu development node from the repository workflow instead of a manual host-side checklist
- Improved `tools/verify_matching.sh` to deploy its verification configuration rather than passing it as a flag
- Added `tests/test_config_generated_fields_reach_artifact.py`, asserting that every top-level key `pm-config-gen` can emit has a declared landing in the artifact and is reachable from it. This is the invariant the three dropped-field bugs above violated; both guards are verified to fail when broken
- Added a declared-type conformance check over every config dataclass, catching values whose runtime type contradicts their annotation — `arg-type` is disabled for `tests.*`, so a fixture can otherwise build a config the codec will silently reshape
- Removed the redundant inner quotes in `list["MMQuoteSeed"]`-style annotations: `get_type_hints` resolves the outer string but leaves the argument a plain `str`, which made the codec hand back raw dicts. It now raises on an unresolved annotation rather than degrading quietly


## [v0.17.0] - 2026-07-29

Release Type: major

### 📋 Summary
This release introduces centralized logging for the whole exchange. `pm-log-srv` collects LALF log records from every `pm-*` process into a single SQLite-backed store, now with a LALF-PS ZeroMQ interface for live streaming, filtering, and backfill. A new web-based Log GUI (dashboard, live log explorer, alerts, process and health views) gives operators a real-time view of the whole system, backed by a Fastify bridge that talks LALF-PS on one side and serves the browser on the other. A new `pm-log-cli` complements it for terminal-based querying, tailing, and diagnostics. Every `pm-*` process now automatically logs to `pm-log-srv` when one is running, with automatic fallback to a local log file if the server is unreachable or goes down, so no logging is ever lost.

### ✨ Additions
- Added **LALF-PS**, the ZeroMQ log-distribution interface of `pm-log-srv`: a `PUB` socket (`:5601`) carrying live rows, notification ticks, backfill chunks and control acks, plus a `PULL` socket (`:5602`) receiving subscriber control requests — mirroring `pm-index`'s existing socket topology
- Added two subscription modes: `STREAM` pushes full log rows as they are committed, `NOTIFY` publishes coalesced "n new rows up to seq X" ticks carrying no row bodies
- Added chunked "last n minutes" backfill (`log.backfill_request`), delivered one bounded chunk per main-loop iteration so an arbitrarily large window never stalls LALF collection
- Added lease-based subscriber liveness: a `PUB` socket cannot observe a dead peer, so every subscription carries a TTL that the subscriber must refresh with `log.renew`; a subscriber that goes silent is reaped, its buffers discarded and its backfill cancelled
- Added server-side row filtering (`min_level`, `processes`, `loggers`, `sessions`, `contains`, `exceptions_only`), applied identically to live and backfill rows so a viewer sees no gap at the seam
- Added `log.server_state` liveness broadcast and `log.status_request` diagnostics
- Added `log_server:` config keys `pubsub_enabled`, `pub_port`, `pull_port`, `lease_sec`, `max_lease_sec`, `max_subscribers`, `notify_interval_ms`, `backfill_chunk_rows`, `max_backfill_minutes`, `max_backfill_rows`, `max_pending_rows`, `pub_sndhwm`, and `pm-log-srv` flags `--pub-port`, `--pull-port`, `--lease-sec`, `--no-pubsub`
- Added `pm-config-gen` support for every new `log_server` field via thirteen `--log-server-*` flags, including the `--log-server-pubsub-enabled`/`--log-server-pubsub-disabled` pair; passing any one of them implies the `log_server` block
- Added `pm-cverifier` codes `S102` (pm-log-srv's `port`, `pub_port` and `pull_port` must resolve to three different ports) and `S103` (`max_lease_sec` must not sit below `lease_sec`)
- Added a "LALF-PS — log distribution" section to the Config GUI's Gateways → Log Server sub-tab, covering all twelve fields with inline help; the ZeroMQ fields collapse away when the interface is switched off
- Added Config GUI diagnostics `log-server-port-overlap` and `log-server-lease-bounds` (errors, mirroring `S102`/`S103`) and `log-server-notify-exceeds-lease` (warning: a NOTIFY subscriber can be reaped between ticks)

### 🚀 Improvements
- Improved `pm-log-srv`'s writer thread to report the `seq` assigned to each committed row, so subscribers are notified only after the transaction commits — the live stream and `log.db` can never disagree
- Improved per-subscription memory safety: a subscriber that is alive but too slow sheds its oldest buffered rows and is told how many via a `dropped` counter, rather than growing the server without bound
- Improved `pm-cverifier`'s `M018` port-collision check to cover pm-log-srv's two LALF-PS ZeroMQ ports alongside every other configured listener, skipping them when `pubsub_enabled: false`; findings now name the offending field rather than always saying `.port`
- Improved `pm-cverifier`'s `S101` loader safety net to stay quiet once a more specific `log_server` finding has already been reported, instead of restating it
- Improved the Config GUI's port-collision rule to cover the LALF-PS ZeroMQ ports, deferring to the dedicated error rule for pm-log-srv's own three-port case so a collision is reported once rather than twice

### 📚 Documentation
- Added a full LALF-PS message catalogue to the Message Reference, with field tables, error codes and the log row schema
- Added a LALF-PS chapter to the Centralized Log Server guide covering socket topology, both modes, filtering, backfill, the lease rationale, slow-vs-dead subscribers, tuning, troubleshooting, and a complete worked subscriber
- Updated the engine configuration specification and sample config with the new `log_server:` keys
- Added a "LALF-PS fields" section to the configuration guide and documented the new `pm-config-gen` flags and `pm-cverifier` codes

### 🛠 Internal
- Added `tests/test_log_srv_pubsub.py` covering filters, both modes, chunked backfill, lease renewal and expiry, subscriber limits and error paths
- Added `tests/test_log_server_pubsub_config.py` pinning the generator, the verifier and the runtime loader to one another, including a generate→load round-trip
- Added Config GUI tests for LALF-PS emission, import round-trip, zod cross-field refinements and the new diagnostics rules
- Updated the `pm-log-srv` test fixture to bind ephemeral ZeroMQ ports so concurrent test workers cannot collide

## [v0.16.2] - 2026-07-27

Release Type: minor

### 📋 Summary
This release adds country-aware schedule and holiday handling across configuration and tooling, while improving consistency in process logging and reducing churn from generated documentation artifacts. It also refreshes user-guide and Exchange Intro build workflows with dynamic cover generation and cleaner chapter organization. Finally the look & feel of the orderbook viewer and ticker is greatly improved.

### ✨ Additions
- Added top-level `country` field support in engine configuration, config generator, and config validator
- Added country specification support in Config GUI
- Added country-aware holiday handling in scheduler startup to avoid opening on bank holidays for the configured country
- Added support for dc-gateway configuration in config-gen and config GUI

### 🚀 Improvements
- Improved engine and scheduler logging conventions to align with other processes
- Improved look & feel of orderbook viewer pm-viewer
- Improved look & feel of ticker pm-ticker

### 📚 Documentation
- Added information om country specification to schedule chapter
- Improved user-guide chapter ordering and naming for clearer navigation
- Improved process description

### 🛠 Internal
- Updated docs build workflows to stop committing generated intermediate files
- Updated Makefile and docs build targets to support the revised template and cover generation process
- Added dynamic cover page generation for Exchange Intro split outputs with new `cover-parts` target
- Updated Exchange Intro docs pipeline with auto-generated cover assets and intermediate template handling
- Refactored CLI startup options handling in API-gateway

## [v0.16.1] - 2026-07-19

Release Type: major

### 📋 Summary
This release introduces the new Config GUI, the new `pm-audit-cli` audit-trail inspection tool, expanded API Gateway operator controls, and broader CALF market-data capabilities. For Index handling a new admin client was added `pm-index-admin-cli` that handles corporate actions. 
The CALF protocol gets two new channels AUCTION and CB and in addition both DC, CALF and RALF gateways get a "spy" clients :

- `pm-calf-spy` , spy on the CALF protocol
- `pm-ralf_spy` , spy on the RALF protocol
- `pm-dc-spy` , spy on the engine drop-copy PUB channel

which are used to take a peek under the protocol hood what information the protocols are sending. These are purely read-only tools.
This release also hardens the matching engine, scheduler, gateways, and clearing pipeline, adds consistent logging controls across processes, and refreshes the user-guide, Exchange Intro, and protocol documentation at much larger scale than a typical minor release. It expands historical index and pricing visibility across the API and stats stack, improves engine handling of quote-leg requests, and tightens gateway/runtime behavior. 
Finally a new gateway was added, `pm-dc-gwy` to make the Drop-Copy available to external clients


### ⚠️ Breaking Changes
- Removed the legacy `clearing_v1` implementation in favor of the current SQLite-backed clearing flow and shared feed-schema contract

### ✨ Additions
- Added `config-gui`, a web application for creating and editing exchange reference data with Docker, Makefile, and workspace support
- Added `pm-audit-cli` together with audit indexing, querying, formatting, and a dedicated user-guide chapter
- Added `pm-index-admin-cli` index administration to handle index adjustment after corporate actions
- Added `pm-calf-spy` to print events sent on the CALF protocol
- Added `pm-ralf-spy` to print events sent on the RALF protocol
- Added `pm-dc-spy` to print all DC events
- Added `pm-dc-gwy` to make DC available for external clients
- Added two new channels to CALF protocol, `AUCTION` and `CB` to provide detailed auction and cb information
- Added ADMIN-only API Gateway operator commands and supporting session/schema updates
- Added CALF protocol extensions including deeper market-data coverage, configurable depth levels, and index-channel support
- Added consistent CLI-controlled logging options across gateway and operator processes, including AI trader, swarm, console, market-data, board, ticker, and viewer entrypoints
- Added Config GUI features for circuit-breaker settings, expert tuning, market-maker configuration, symbol overview, and proxy/frontend support
- Added an explicit shared clearing/engine feed contract in `models/feed_schema.py`
- Added statistics DB update interval control
- Added API support for index history and new history endpoints for index events and historical price snapshots
- Added keyset pagination for index-event history queries
- Added daily and historical index statistics persistence to the stats database
- Added engine handling for system.quote_legs_request with explicit completeness signaling for unavailable historical legs
- Added proxy-oriented container build support for Config GUI
- Added a new concepts chapter on implied orders
- Added QLEGS/RECENT-ALL history support for alf-gwy
- Added gateway-level SMP default for ALF NEW/combo/quote orders

### 🚀 Improvements
- Improved `pm-config-gen` with port-collision detection, chronological schedule validation, and tick-aware combo-leg pricing
- Improved `pm-cverifier` with stricter numeric validation, malformed-time/session checks, and stronger cross-value verification
- Improved logging consistency across engine, scheduler, gateways, audit tooling, and supporting CLI processes with startup flags and structured flow summaries
- Improved Config GUI validation around IPO/reference-price requirements and market-maker quote consistency
- Improved RALF sequence handling, replay filtering, and entitlement-aware delivery behavior
- Improved clearing robustness around reconciliation, warm-start behavior, aggregation, archive deduplication, and CLI display normalization
- Improved API gateway history path behavior and pagination flow under concurrent request load
- Improved index and stats outputs to make final end-of-day index levels clearer to operators
- Improved engine PULL-socket dispatch structure and unknown-topic observability through warning logs and counters
- Improved CALF and RALF example clients with broader protocol-coverage updates

### 🐛 Bug Fixes
- Fixed a large set of reviewed matching-engine defects covering persistence, auctioning, SMP, fills, OCO, order handling, snapshots, validation, exceptions, and related runtime edge cases
- Fixed scheduler state-sync, config-ingestion, and schedule-interpretation defects that could desynchronize runtime session behavior
- Fixed gateway connection-sequence hangs and failure handling across ALF, BALF, CALF, MD, and RALF paths, including blocking-send and malformed-config edge cases
- Fixed circuit-breaker and collar reference seeding so day-one IPO opening prices and persisted book stats are used correctly
- Fixed ALF C example and CI behavior to skip cleanly with diagnostics when GNU readline is unavailable
- Fixed logging initialization paths that could leave process output formatting inconsistent
- Fixed CALF RESUME validation to reject unsupported SYM=* subscriptions
- Fixed API gateway concurrency and pagination defects affecting history retrieval behavior
- Fixed REST API example clients for correctness and static-analysis compliance
- Fixed ALF example value-case handling and related example-code static-analysis issues
- Fixed user-guide broken links

### 📚 Documentation
- Added a full Config GUI chapter plus setup and usage documentation
- Added a full audit CLI chapter and updated release/PDF workflow support for its design materials
- Reorganized the user-guide into a cleaner numbered chapter order with updated navigation, cross-references, and process startup option tables
- Expanded Exchange Intro toward the second edition with new historical notes, revised structure, and a larger quiz/self-study set with answer keys and bundled PDFs
- Added a normative configuration-file specification and updated all protocol specifications to match the latest ALF, BALF, CALF, and RALF behavior
- Updated clearing, risk-control, market-data, README, architecture, and training materials to reflect the current product surface
- Added more self-study exercises and answer keys to the Exchange Intro, including a new quiz on the clearing process and its reconciliation behavior
- Updated user-guide chapters for index, API gateway, processes, statistics, persistence, and related messaging/examples to reflect the latest behavior
- Updated CALF/Index design documentation to align with the latest protocol depth and index-subscription semantics
- Refreshed training and examples documentation for CALF usage and API history workflows
- Added first draft of presentation for use in training
- Added SMP holistic overview in Risk Controls (mechanics, precedence rules, per-path support matrix, worked examples)

### 🛠 Internal
- Refactored the large admin command dispatch chain into handler-based dispatch
- Hardened RALF and other timing-sensitive tests to reduce CI flakiness and improve deterministic readiness checks
- Added richer CI diagnostics for skipped tests and C-example build failures
- Updated dependencies, formatting, and type-check fixes across Python and Node-based tooling
- Added pyright to the Makefile check target to strengthen CI/local static-type validation
- Updated and stabilized tests to align with new API/index return values and buffer-handling behavior
- Added top-level Makefile target to build multipass VM from dev snapshot
- Regenerated all example enging-configuration

## [v0.16.0] - (Not released)

Internal Beta testing version


## [v0.15.3] - 2026-07-07

Release Type: patch

### 📋 Summary
This patch release refreshes the Exchange Intro release bundle and knowledge-check materials, while tightening the supporting build and scripting flow.

### 📚 Documentation
- Updated Exchange Intro to v1.1.1 with refreshed quiz structure and Latex templates
- Added PDF versions of the knowledge quizzes
- Moved the quiz material into the Exchange Intro directory to match the book structure
- Updated README and Makefile support for knowledge checks

### 🛠 Internal
- Fixed the release and build shell script handling for the updated docs workflow

## [v0.15.2] - 2026-07-07

Release Type: patch

### 📋 Summary
This patch release improves persistence robustness against corrupt GTC data on
startup, expands negative and faulty-input test coverage for the engine and
gateways, and adds build and Exchange Intro tooling improvements.

### 🚀 Improvements
- Improved persistence robustness to handle corrupt GTC data on startup without crashing

### 📚 Documentation
- Updated Exchange Intro cover
- Updated book references in Exchange Intro
- Added Exchange Intro Makefile target to produce a bundle with each part as its own PDF

### 🛠 Internal
- Added negative tests covering invalid order and quote inputs to harden the engine
- Added `--no-docs` option to `mkbld.sh` to skip documentation generation during builds

## [v0.15.1] - 2026-07-07

Release Type: patch

### 📋 Summary
This patch release refreshes the Exchange Intro materials with a major structural and content revision, improves release documentation artifacts, and fixes a resource leak in clearing tests. It also polishes supporting references, protocol example descriptions, and build comments.

### ✨ Additions
- Added chapter-level user-guide PDF bundles as release artifacts
- Added generated PDF reports to the release asset set

### 🚀 Improvements
- Improved the Exchange Intro structure and content in the 1.1.0 revision
- Improved protocol example descriptions and supporting reference coverage in the Exchange Intro materials

### 🐛 Bug Fixes
- Fixed a resource leak caused by non-closed DB connections in clearing handler tests

### 📚 Documentation
- Updated Exchange Intro Booklet to v1.1.0 with new chapters and general updates. 
- Updated example configuration content to reflect the latest `pm-config-gen` options

### 🛠 Internal
- Updated Makefile comments and minor changelog wording


## [v0.15.0] - 2026-07-06

Release Type: minor

### 📋 Summary
This release focus on stability improvements for the new clearing process as well as adding the last missing configuration options to `pm-config-gen`for it to be able to generate all supported configurations. In addition, the clearing chapter of the user-guide has been updated to reflect the latest clearing design and implementation details as well as improved P&L calculation description. The user-guide cover image has also been updated to better reflect the actual content.

### ✨ Additions
- Added missing market-maker gateway configuration to `pm-config-gen`

### 🚀 Improvements
- Updated all example configurations in the user-guide to cover the latest `pm-config-gen` options

### 🐛 Bug Fixes
- Fixed a possible deadlock in a rare concurrent execution path in clearing process
- Fixed a unit misidentification bug (ns vs. ms) that could produce incorrect timing calculations in the clearing process

### 📚 Documentation
- Corrected a misleading warning in the configuration chapter that described BALF and CALF as future/unimplemented protocols — both are fully supported via top-level `balf_gateway` and `market_data_gateway` config keys
- Improved cross-references between user-guide chapters
- Updated user-guide cover image
- Improved P&L calculation description in the clearing chapter of the user-guide

### 🛠 Internal
- Updated Copilot assistant instructions for tool usage conventions
- Added per-chapter PDF generation capability to the user-guide docs build system

## [v0.14.1] - 2026-07-05

Release Type: patch

### 📋 Summary
This patch release hardens the new clearing workflow with normalization and reconciliation fixes and adds support for lifecycle messages around gateway connectivity and end-of-day processing. It also includes documentation polish and Makefile/test cleanup.

### ✨ Additions
- Added handling for `system.eod`, `gateway_connect`, and `gateway_disconnect` message-driven behavior in the clearing flow

### 🚀 Improvements
- Improved reconciliation logic to validate both buy-side and sell-side aggregates
- Improved clearing design documentation with secondary-message flow details

### 🐛 Bug Fixes
- Fixed double normalization in clearing output calculations
- Fixed duplicate target declarations in the docs-design Makefile that emitted override warnings

### 📚 Documentation
- Updated clearing design and user-guide content to align with the latest message flow and reporting behavior
- Updated docs PDF layout defaults for improved A4 readability

### 🛠 Internal
- Fixed lint and formatting issues across the updated clearing-related changes
- Reformatted and updated tests to keep static checks and style validation clean


## [v0.14.0] - 2026-07-05

Release Type: minor

### 📋 Summary
This release introduces a redesigned clearing process which now moves from a persisting in a *.cvs filr to a SQLite DB. In addition a new tool `pm-clearing-cli` 
is introduced whcih allow a clearing house to examine the trades in a srtuctured way.

### ✨ Additions
- Added a new clearing process `pm-clearing` based on the redesigned clearing process
- Added `tick_decimals` to `trade.executed` messages so clients can normalize display prices without reading symbol configuration
- Added `pm-clearing-cli` tool
- Added `--version` support across `pm-*` entrypoint modules


### 🚀 Improvements
- Improved clearing documentation with expanded process design details and updated implementation guidance
- Improved README structure and tightened project overview wording

### 📚 Documentation
- Updated message and clearing documentation for `tick_decimals` propagation and clearing CLI output behavior
- Updated the clearing redesign documentation with additional process and implementation details


### 🛠 Internal
- Expanded and reformatted clearing tests while resolving lint and mypy issues
- Cleaned up clearing code comments and related test formatting
- Added an initial contract-multiplier design document for future symbol-level economic exposure support


## [v0.13.5] - 2026-07-04

Release Type: patch

### 📋 Summary
This patch release tightens API gateway configuration handling and strengthens `pm-cverifier` checks for gateway-related sections. 
It also standardizes the API gateway process command name to match the gateway naming convention used across the project.

### ⚠️ Breaking Changes
- Renamed the API gateway process command from `pm-api-gateway` to `pm-api-gwy`; update scripts, automation, and operational runbooks that invoke the old command name
- Removed legacy singular `api_gateway` config compatibility and now require top-level `api_gateways` in `engine_config.yaml`

### 🚀 Improvements
- Improved `pm-cverifier` schema coverage for API gateway sections by validating `api_gateways` with runtime-loader semantics
- Improved config verification parity for post-trade and market-data gateway sections and tightened market-maker schema checks

### 📚 Documentation
- Updated user-guide, training, architecture, and design documents to consistently use `pm-api-gwy`
- Updated configuration and verifier documentation to reflect `api_gateways`-only support

### 🛠 Internal
- Expanded regression tests for API gateway config loading and verifier behavior around gateway section validation and legacy-key rejection


## [v0.13.4] - 2026-07-04

Release Type: patch

### 📋 Summary
This patch release hardens configuration verification and improves documentation for configuration workflows. It also fixes a flaky RALF example test timeout caused by PUB/SUB timing.

### 🚀 Improvements
- Improved `pm-cverifier` semantic and schema validation around market-maker settings and BALF gateway checks
- Improved verifier robustness for malformed config shapes to avoid crashes and return actionable findings

### 🐛 Bug Fixes
- Fixed intermittent timeout in `test_python_example_subscribes_and_parses_gateway_exec` by making the RALF PUB/SUB test resilient to subscription propagation timing

### 📚 Documentation
- Updated config verifier user-guide content with current checks and BALF gateway validation guidance
- Added startup training exercises for validating configs with `pm-cverifier`, including strict and JSON workflows
- Updated README structure and overview details for performance, protocols, and documentation navigation

### 🛠 Internal
- Added broad `pm-cverifier` regression coverage for BALF, market-maker, and malformed-input edge cases


## [v0.13.3] - 2026-07-04

Release Type: patch

### 📋 Summary
Fix a few broken links in the User Guide

### 📚 Documentation
- Fix broken links in BALF User Guide to normative protocol sections


## [v0.13.2] - 2026-07-04

Release Type: patch

### 📋 Summary
This patch release stabilizes documentation publishing by fixing the GitHub Pages deployment workflow due to deprecated deployment verbs.

### 🐛 Bug Fixes
- Fixed GitHub Pages documentation deployment by switching to the supported artifact-based actions flow

### 🛠 Internal
- Updated `.github/workflows/docs.yml` to remove legacy deployment steps and use the current GitHub Pages action pattern


## [v0.13.1] - 2026-07-03

Release Type: patch

### 📋 Summary
This patch release focuses on documentation quality and cross-platform doc build reliability after the 0.13.0 gateway release. The build system is now full compatible for Linux.

### 🚀 Improvements
- Improved documentation build portability by making the docs Makefile work on Linux environments

### 🐛 Bug Fixes
- Fixed decimal-mark interpretation so dot-based numeric parsing is handled correctly

### 📚 Documentation
- Added BALF training chapter content to expand external gateway training coverage
- Updated README with performance metrics captured from a Linux server


## [v0.13.0] - 2026-07-02

Release Type: minor

### 📋 Summary
This release introduces two new external-facing TCP gateways 
1) `pm-alf-gwy` (text ALF1 protocol) and 
2) `pm-balf-gwy` (binary BALF protocol). 
These new Gateways enable third-party trading systems to connect from external hosts over defined protocols without using the internal ZMQ bus. 
The internal trading console is renamed from `pm-gateway` to `pm-alf-console` to claify its role.

### ⚠️ Breaking Changes
- Renamed `pm-gateway` to `pm-alf-console`; any scripts, aliases, or systemd units invoking `pm-gateway` must be updated

### ✨ Additions
- Added `pm-alf-gwy`: new external-facing TCP gateway implementing the text-based ALF1 session protocol, with configurable gateway roles, rate limiting, heartbeat/idle timeouts, and `disconnect_behaviour` support
- Added `pm-balf-gwy`: new external-facing TCP gateway implementing the BALF binary protocol using fixed-size little-endian frames, full order lifecycle (new/cancel/amend), engine event delivery (ack/fill/cancelled/amended/expired), and deterministic reject-code classification
- Added reference C client (`alf_client.c`, `alf_parser.c`) and Python client (`alf_client.py`, `alf_parser.py`) for external ALF1 connections
- Added `docs/user-guide/24-alf-gateway.md`: full ALF gateway user-guide chapter with protocol reference and operator runbook
- Added `BALF` support to `pm-config-gen` and `pm-cverifier` 

### 📚 Documentation
- Updated user guide to cover the new BALF and ALF gateways


## [v0.12.5] - 2026-07-02

Release Type: patch

### 📋 Summary
This patch delivers an updated trainging section matching the latest code changes.

### 📚 Documentation
- Updated training section

## [v0.12.4] - 2026-07-01

Release Type: patch

### 📋 Summary
Documentation update with refreshed architecture overview and shortened `README.md`

### 📚 Documentation
- Converted ZMQ topology diagram, session state machine, and combo lifecycle state machine to Mermaid in the architecture overview
- Expanded the architecture message-topics reference to include all current messages: amend, OCO, quotes, risk controls, circuit-breaker events, drop-copy, and the index bus
- Updated Getting Started installation guide with current environment and setup steps
- Focused README scope and updated feature descriptions

## [v0.12.3] - 2026-07-01

Release Type: patch

### 📋 Summary
This patch hardens resource lifecycle and shutdown behavior across the stats,
clearing, CALF, RALF, and ticker paths, eliminating leaked SQLite, file, TCP,
and ZMQ handles found under strict warning checks. It also expands gateway and
post-trade documentation and adds broader regression coverage for index,
scheduler, and stats workflows.

### 🚀 Improvements
- Improved RALF gateway subscription handling by enforcing role-to-channel entitlement checks for non-AUDIT clients
- Improved RALF end-of-day reporting by tracking and emitting per-symbol trade counts in EOD events
- Improved build portability by adapting Puppeteer path handling for different operating systems

### 🐛 Bug Fixes
- Fixed leaked SQLite connections in `pm-stats` teardown paths that surfaced as `ResourceWarning` during full test runs
- Fixed leaked file, TCP, and ZMQ handles across clearing, index history, CALF, RALF, ticker, and related test fixtures by adding explicit cleanup paths and closing replaced sockets
- Fixed gateway receive-loop cleanup paths to guard double-close behavior and continue safely on malformed frames while still honoring `errno.EINTR`

### 📚 Documentation
- Expanded gateway and post-trade user-guide chapters with harmonized structure and richer protocol and operational guidance
- Updated README, Getting Started, VM runtime, and training material to reflect current feature scope and environment details

### 🛠 Internal
- Added broad regression coverage for `pm-index-cli`, scheduler helpers, stats order flows, and stats CLI output handling
- Fixed type and lint issues across test and support code
- Bumped project dependencies and refreshed build-script and Makefile support files


## [v0.12.2] - 2026-06-30

Release Type: patch

### 📋 Summary
This patch hardens ZMQ receive loops and socket lifecycle across all gateway and
process modules, eliminating socket leaks, over-broad exception catches, and
signal-handler safety violations. The CALF documentation is significantly
expanded with a full channel reference, protocol comparison table, and annotated
Python subscriber examples.

### 🐛 Bug Fixes
- Fixed `bids[0]["price"]` / `asks[0]["price"]` dict access in `board`, `ticker`, `stats`, and MM bot — raises `KeyError` on malformed book levels; changed to `.get("price")`
- Fixed `except zmq.ZMQError: break` in receive loops across `board`, `ticker`, `api_gateway`, `audit`, `clearing`, `index`, `stats`, and `md_gateway` — was catching all errors including real failures; now checks `errno.EINTR` and re-raises others
- Fixed `viewer` push socket not closed on exception path in `_request_snapshot`
- Fixed `ticker` accessing `self.sub` from main thread while daemon receive thread owns it — ZMQ thread-safety violation
- Fixed `clearing` signal handler calling `_stop()` which performed I/O and lock acquisition from a signal context — refactored to flag-only
- Fixed `clearing` and `audit` ZMQ sockets not closed when `run()` exits via exception
- Fixed `ralf_gateway` and `md_gateway` `--engine-pub` CLI default baking in a hardcoded address, silencing any config-file override; changed to `None`
- Fixed `md_gateway` ZMQ sockets created in `__init__` leaking when `run()` raises before reaching its own cleanup; wrapped main loop in `try/finally`
- Fixed `md_gateway` bare `decode(recv_multipart())` calls in `_poll_engine_events` — unguarded decode of a malformed engine frame would crash the gateway; wrapped in `try/except Exception: continue`
- Fixed `stats` `self.push` socket accessed from both main thread and receive thread without a lock; added `self._push_lock`
- Fixed `stats` subscription filter `"trade."` matching unintended topics; narrowed to `"trade.executed"`
- Fixed `scheduler` push socket not closed in `finally` on the `sys.exit(1)` path

### 📚 Documentation
- Added full CALF TCP protocol section to `09-messages.md` covering all 13 message types, error codes, and `pm-md-gwy` subscription filter row
- Added `INDEX` channel and `IDX` message definition to `92-app-calf-protocol.md`; synchronized ERR code descriptions between `92-app-calf-protocol.md` and `09-messages.md`
- Expanded `20-market-data-feed.md` with per-channel deep-dives (`TOP`, `TRADE`, `STATE`, `INDEX`), protocol comparison table, step-by-step connection guide, gap-detection and replay-recovery section, annotated Python subscriber using `examples/calf/calf_parser.py`, and targeted-subset subscription table

### 🛠 Internal
- Added code review skill to `.github/skills/code-review/SKILL.md`
- Updated `test_md_gateway_main.py` and `test_md_gateway_runtime_paths.py` to add `close()` method and `closed` property to test stubs
- Updated `test_ralf_main.py` for new `--engine-pub` default of `None`

## [v0.12.1] - 2026-06-29

Release Type: patch

### 📋 Summary
This patch release fixes eight bugs across the matching engine and MM bot, and refactors the ALF Gateway into separate submodules for better maintainability. Documentation is updated with improved API Gateway guidance, an expanded AI Trader design, and an index-controlled circuit-breaker design refresh.

### 🐛 Bug Fixes
- Fixed `_run_uncross()` not triggering stop orders whose stop price was reached by the equilibrium price
- Fixed `_run_uncross()` not updating the position ledger for auction fills, leaving position snapshots stale
- Fixed race condition in engine signal handler calling `_shutdown()` mid-handler instead of setting a flag
- Fixed passive orders resting in the book at shutdown silently matching on next startup with no trade emitted
- Fixed MM bot `_handle_order_fill` overwriting the cancel-confirmation timeout when a fill arrives while a cancel is already in flight
- Fixed MM bot `_handle_book` raising `KeyError` when a book message contains a malformed bid or ask level
- Fixed MM bot `_run_loop` crashing with an unhandled `ValueError` from `QuotePricer` when symbol metadata produces an invalid gap
- Fixed MM bot `_handle_quote_status` scheduling a duplicate reissue for orphaned `CANCELLED` events that follow an already-processed `INACTIVE`
- Fixed broken documentation links in the user-guide landing page

### 📚 Documentation
- Improved API Gateway training material and user-guide coverage
- Added expanded AI Trader v2 design with message structure, position snapshot protocol, and per-gateway fill history
- Refreshed index-controlled circuit-breaker design documentation

### 🛠 Internal
- Refactored ALF Gateway `main.py` into `completer.py` (tab-completion) and `display.py` (console helpers), with backward-compatible re-exports
- Reduced default VM disk allocation to 8 GB in bootstrap configuration


## [v0.12.0] - 2026-06-27

Release Type: minor

### 📋 Summary
This release introduces the new `pm-cverifier` command-line tool for validating exchange configuration files through layered checks and actionable output. It also refreshes VM bootstrap versioning and extends design documentation for configuration verification and index-controlled circuit-breaker behavior.

### ✨ Additions
- Added `pm-cverifier` CLI tooling with layered YAML, schema, semantic, and completeness validation

### 📚 Documentation
- Added user-guide and process documentation for running configuration verification workflows
- Added index-controlled circuit-breaker design documentation in the design docs set

### 🛠 Internal
- Improved build and release workflow by adding `mp-bump` execution to `mkbld.sh` to keep Multipass bootstrap version in sync with latest release.

## [v0.11.0] - 2026-06-26

Release Type: minor

### 📋 Summary
This release introduces index process tooling and improves operational robustness for the API Gateway and MM bot workflows. It also expands training and user-guide content for index and process usage.

### ✨ Additions
- Added `pm-index` process and `pm-index-cli` tool with supporting documentation

### 🚀 Improvements
- Improved API Gateway reliability and behavior across hardened runtime and route paths
- Improved MM bot resilience to dropped `quote.ack` and missed status flows with self-healing reissue behavior

### 🐛 Bug Fixes
- Fixed MM bot reissue liveness gaps that could leave quoting stalled after dropped acknowledgement paths

### 📚 Documentation
- Added exchange index usage and configuration training material
- Updated Getting Started and landing-page process guidance for clearer operator onboarding
- Updated MM bot user-guide coverage for reconciliation and recovery behavior

### 🛠 Internal
- Added a script to clean up old GitHub Actions workflows


## [v0.10.1] - 2026-06-25

Release Type: patch

### 📋 Summary
This patch release improves PDF documentation rendering stability and layout consistency for Mermaid-heavy content. It also includes minor documentation text refinements.

### 🚀 Improvements
- Improved Mermaid figure sizing in the PDF pipeline for more consistent diagram rendering
- Improved pagebreak handling in the Lua filter by emitting clearpage to better handle floating images

### 📚 Documentation
- Updated documentation text with minor wording and clarity refinements


## [v0.10.0] - 2026-06-24

Release Type: minor

### 📋 Summary
This release introduces the new API Gateway REST/WebSocket flow and strengthens matching-engine correctness in critical execution paths. It also expands Exchange Intro and User Guide coverage with new operational and known-limitations material, while improving PDF build reliability across documentation workspaces.

### ✨ Additions
- Added `pm-api-gateway` with REST and WebSocket support for authenticated order and event workflows
- Added API Gateway training material with end-to-end exercises for REST, WebSocket, and multi-instance gateway separation
- Added index calculation data support in statistics with `order_events` table and query coverage

### 🚀 Improvements
- Improved PDF build robustness with fail-fast LaTeX toolchain checks across documentation Makefiles

### 🐛 Bug Fixes
- Fixed three critical matcher defects affecting auction uncross handling after circuit-breaker resume, iceberg peek-quantity accounting, and aggressive sweep event duplication
- Fixed `OrderBook.cancel_order` corruption of quantity indexes when canceling untriggered STOP_LIMIT orders
- Fixed missing ALF gateway tab-completion behavior
- Fixed theoretical inconsistencies in `pm-stats` processing paths

### 📚 Documentation
- Added a detailed Known Limitations and Bugs chapter documenting the multi-level sweep aggressor VWAP/P&L limitation and proposed remediation paths
- Updated Exchange Intro preface and supporting text for improved readability and consistency


## [v0.9.2] - 2026-06-22

Release Type: patch

### 📋 Summary
This patch release refines `pm-config-gen` output with clearer, better-placed setting comments and more complete risk-level coverage, and hardens Mermaid diagram rendering against theme-related race conditions in the documentation builds. It also adds a complete set of example configurations (ref-data). 

### 🚀 Improvements
- Improved `pm-config-gen` generated configs by placing each setting's comment on the line above the setting for better readability
- Improved generated config comments with fuller per-setting explanations and previously missing `risk_level` settings
- Improved per-symbol risk-level configuration support in `pm-config-gen`

### 🐛 Bug Fixes
- Fixed a Mermaid rendering race condition with color themes that could produce inconsistent diagrams

### 📚 Documentation
- Clarified the distinction between circuit breakers and price collars in the configuration and risk-control documentation
- Minor text updates to the Exchange Intro

### 🛠 Internal
- Added a script to count glossary entries in the Exchange Intro book
- Removed an obsolete top-level config file
- Updated bootstrap and Multipass setup scripts to the latest versions
- Bumped Exchange Intro to 1.0.3


## [v0.9.1] - 2026-06-21

Release Type: patch

### 📋 Summary
This patch release improves configuration-generation workflows and refreshes the ref-data example set so generated files better expose available defaults to end users. It also includes targeted documentation and training refinements for CALF, RALF, and VM onboarding.

### ✨ Additions
- Added `pm-config-gen` support for emitting comment blocks that list defaultable `engine_config.yaml` fields when values are omitted
- Added expanded ref-data example profiles covering one, three, ten, and thirty-book setups across basic, nominal, and complex variants

### 🚀 Improvements
- Improved market-maker seed generation so configs can emit deterministic midpoint-based startup quotes instead of manual post-processing
- Improved `pm-config-gen` coverage for CALF-oriented configuration generation paths used by example datasets
- Improved generated example configs by regenerating all ref-data outputs with default-field comment visibility enabled

### 📚 Documentation
- Updated User Guide and training material for CALF and RALF workflows with additional operational guidance
- Updated VM installation guidance for a clearer setup path in training flows

### 🛠 Internal
- Updated release assets and example snapshots to align with regenerated config outputs


## [v0.9.0] - 2026-06-21

Release Type: minor

### 📋 Summary
This release fully implements the CALF protocol for market-data dissemination and extends the user-guide with practical examples and operator guidance. It also improves training coverage for CALF and RALF workflows.

### ✨ Additions
- Added CALF protocol implementation with companion documentation and third-party connection examples

### 🚀 Improvements
- Improved gateway operator readiness with a dedicated CALF and RALF runbook

### 📚 Documentation
- Added a new examples section in the User Guide for protocol-oriented workflows
- Updated training and User Guide content with expanded CALF and RALF coverage

### 🛠 Internal
- Improved user-guide structure by renaming appendixes to make room for additional chapters


## [v0.8.0] - 2026-06-20

Release Type: minor

### 📋 Summary
This release adds a turnkey Multipass VM runtime flow so users can bootstrap EduMatcher with a single curl command and run the EuMatcher platform directly in a fresh VM. It also improves onboarding documentation with VM-specific setup and launch guidance.

### ✨ Additions
- Added a Multipass VM provisioning pipeline in `vm/` with automated runtime installation and setup
- Added a curl bootstrap script to download and run the VM build and provisioning scripts without cloning the full repository

### 📚 Documentation
- Updated the docs landing page quick-start section with curl-based VM setup and links to detailed setup guides
- Illustration of Exchange and Order books created and added



## [v0.7.1] - 2026-06-20

Release Type: patch

### 📋 Summary
This patch release hardens cross-platform reliability for the RALF example integration tests, especially on Linux CI runners. It also improves protocol discoverability in the User Guide by adding a dedicated overview page that maps ALF, BALF, CALF, and RALF usage and references.


### 🐛 Bug Fixes
- Fixed Linux PTY read handling in RALF C example tests where EOF can surface as `EIO`
- Fixed Linux portability issues in RALF C example sources and build flags to avoid platform-specific crashes

### 📚 Documentation
- Added an External Protocols Overview chapter describing ALF, BALF, CALF, and RALF purpose, status, and where to find detailed protocol references
- Updated User Guide cross-links so protocol selection and process-level protocol context are easier to discover

### 🛠 Internal
- Cleaned up and refactored RALF example test code to reduce duplication while preserving behavior


## [v0.7.0] - 2026-06-20

Release Type: minor

### 📋 Summary
This release introduces the new RALF post-trade dissemination flow with the `pm-ralf-gwy` gateway, protocol appendix, and external client examples for clearing, drop-copy, and audit consumers. It also extends configuration generation and training content so operators and students can provision and run RALF workflows end to end.

### ✨ Additions
- Added `pm-ralf-gwy` post-trade dissemination gateway with RALF1 session handling, subscriptions, heartbeats, and replay support
- Added RALF protocol and user-guide material including the dedicated post-trade chapter and protocol appendix
- Added Python and C RALF parser and subscriber example libraries in `docs-design/examples/ralf`
- Added a dedicated training chapter for RALF protocol operations covering handshake, subscriptions, replay, and error-handling drills

### 🚀 Improvements
- Improved `pm-config-gen` to optionally emit a top-level `post_trade_gateway` section with configurable RALF listener options
- Improved release packaging to include training bundle artifacts


### 📚 Documentation
- Updated the RALF protocol appendix to explicitly state protocol support is provided through TCP connection to `pm-ralf-gwy`
- Expanded training and user-guide cross-references for new RALF and post-trade workflows


## [v0.6.1] - 2026-06-19

Release Type: patch

### 📋 Summary
This patch release adds a dedicated PDF pipeline for the Training Guide and aligns the training LaTeX templates with a single chapter-level TOC and training-specific cover output. It also updates release packaging to include training PDF artifacts.

### ✨ Additions
- Added a dedicated `training-pdf` Make target that builds all four Training Guide PDF variants into `docs/dist`
- Added release packaging updates so the Training Guide PDF bundle is included in GitHub release artifacts

### 📚 Documentation
- Updated and refined training chapters with improved user-guide cross-links and consistency updates

### 🛠 Internal
- Added a dedicated performance test Make target for easier benchmarking workflows
- Updated CI workflows to remain Node 24 compatible for artifact handling


## [v0.6.0] - 2026-06-19

Release Type: minor

### 📋 Summary
This release adds the new `pm-mm-bot` autonomous market-maker process and expands gateway support for market-maker startup and quote-leg inspection workflows (exposed through the new QBOOT and QLEGS commands). It also adds a self-paced training section which teaches the running and operation of the exchange. The user-guide material was significantly updated and expanded to match the latest release.

### ✨ Additions
- Added `pm-mm-bot` autonomous market-maker process for maintaining two-sided liquidity with session-aware startup, quote refresh, and repricing logic
- Added `QBOOT` command and wire message support for discovering existing active quote bootstrap state during market-maker startup and reconnect flows
- Added `QLEGS` operator command in `pm-gateway` for inspecting active and recently completed quote legs with fill-state visibility
- Added symbol metadata to `system.symbols.{GW}` replies and extended the gateway `SYMBOLS` command to display tick size and MM obligation metadata
- Added new training chapters covering advanced admin operations, drop-copy replay/recovery, and automation with `ExchangeCommandClient` and `pm-mm-bot`

### 🐛 Bug Fixes
- Fixed Mermaid rendering failures in MM design documentation caused by unescaped pipe characters in graph labels

### 📚 Documentation
- Added a full user-guide page for `pm-mm-bot` including CLI usage, bootstrap behavior, session handling, and troubleshooting guidance
- Updated gateway and message documentation to describe `QBOOT`, `QLEGS`, enriched `SYMBOLS` metadata, and MM-oriented operator workflows
- Added self-paced training material across installation, startup, market making, trade lifecycle, observer processes, and advanced operational topics

### 🛠 Internal
- Added latency performance test coverage 


## [v0.5.0] - 2026-06-17

Release Type: minor

### 📋 Summary
This release adds a new `pm-stats-cli` command for querying simulation statistics, refactors the exchange introduction documentation for easier maintenance, and optimizes the PDF build pipeline. It also improves process documentation and updates dependencies.

### ✨ Additions
- Added `pm-stats-cli` command for querying and reporting on simulation statistics stored in `stats.db`, replacing the need for direct SQL access

### 🚀 Improvements
- Improved documentation of all `pm-` CLI commands and processes
- Improved PDF build pipeline to run all builds in full parallel mode for faster build time
- Refactored Exchange Intro documentation into separate chapter files with a Manifest configuration for easier maintenance

### 📚 Documentation
- Added comprehensive statistics and reporting chapter to the User Guide documenting `pm-stats-cli` usage and capabilities
- Fixed broken documentation links in user-guide and related docs

### 🛠 Internal
- Bumped project dependencies to latest versions
- Bumped build-tools to latest version
- Updated default Make target


## [v0.4.0] - 2026-06-16

Release Type: minor

### 📋 Summary
This release focus on improving config documentation and generation. It adds a new `pm-config-gen` CLI for generating 
egine config `engine_config.yaml` file from concise command-line inputs. It also expands the
configuration documentation and design material so users can bootstrap configs
faster with fewer manual YAML errors.

### ✨ Additions
- Added `pm-config-gen` CLI tool for generating `engine_config.yaml` from high-level flags to make it less error prone to correctly write the engine configuration.

### 📚 Documentation
- Expanded the configuration guide with a full `pm-config-gen` reference, option tables, formats, and practical recipes
- Updated Getting Started, Running the Engine, docs landing page, and README quick-start paths to include `pm-config-gen`
- Refreshed configuration examples and design references to match current parser behaviour and defaults
- Improved FAQ
- Updated admonition rendering in Exchange Intro
- Updated various Mermaid graphs in docs

### 🛠 Internal
- Added design proposal for config-generator behaviour, option surface, and implementation plan


## [v0.3.3] - 2026-06-15

Release Type: patch

### 📋 Summary
This patch release hardens the documentation PDF toolchain and refreshes user-guide and architecture documentation. It focuses on reliable Mermaid and admonition rendering in generated PDFs while cleaning up docs build flow and fixing documentation issues.

### ✨ Additions
- Added Mermaid rendering support for User Guide and Design Docs PDF generation

### 🚀 Improvements
- Improved docs build flow by moving PDF bundle orchestration into Makefiles instead of `mkbld.sh`
- Improved docs Makefile consistency by reusing the same `node_modules` build-tools directory across docs pipelines

### 🐛 Bug Fixes
- Fixed PDF rendering of `note` admonitions and Lua-filtered admonition boxes which was missing

### 📚 Documentation
- Updated User Guide content and corrected broken-link references
- Updated architecture descriptions to match the current implementation
- Fixed multiple broken documentation links in the User Guide and related docs


## [v0.3.2] - 2026-06-14

Release Type: patch

### 📋 Summary
This patch release refreshes the documentation with an updated landing page and updated developer guidance and new design proposals for cross-host process distribution and statistics CLI reporting. No code changes.

### ✨ Additions
- Added cross-host load-balancing design proposal for running EduMatcher processes across multiple machines
- Added statistics CLI command design proposal to replace error-prone direct SQL querying of `stats.db`

### 📚 Documentation
- Improved documentation landing page structure and navigation for faster onboarding
- Updated developer practice and release workflow guidance to match current checklist and script behaviour
- Refreshed experiments proposal


## [v0.3.1] - 2026-06-14

Release Type: patch

### 📋 Summary
This patch release refreshes the FAQ with practical setup and runtime troubleshooting for the new pipx-based installation flow.

### 📚 Documentation
- Expanded FAQ with a new Installation & Setup section covering pipx vs Poetry usage, PATH issues after pipx install, `pm-setup` usage, config/data file lookup rules, and upgrade guidance
- Added FAQ entries for beginner runtime gotchas: pre-seeded MM liquidity matching the first aggressive order, `seed_once` behaviour across days, CLOSED startup state with sessions enabled, and practical state reset instructions
- Updated FAQ launcher references to `./tools/launch_all.sh` and added `tmux`/`screen` alternatives for server environments

### 🛠 Internal
- Updated GitHub Actions artifact upload steps to `actions/upload-artifact@v5` in CI and docs workflows to eliminate Node 20 deprecation warnings


## [v0.3.0] - 2026-06-14

Release Type: minor

### 📋 Summary
This release makes EduMatcher fully installable as a standalone runtime via `pipx install edumatcher`, with no source checkout or Poetry required for end users. A new `pm-setup` bootstrap command, two runtime environment variables (`EDUMATCHER_DATA_DIR`, `EDUMATCHER_CONFIG`), and an updated launch script give instructors and students a clean, repeatable installation path independent of the development environment.

### ✨ Additions
- Added `pm-setup` entry point to bootstrap a session directory: creates the data directory, copies the bundled sample `engine_config.yaml` to the working directory, and prints a shell profile snippet
- Added `EDUMATCHER_DATA_DIR` environment variable to override the data directory at runtime (default: `~/.local/share/edumatcher` when installed, `src/data/` in a source checkout)
- Added `EDUMATCHER_CONFIG` environment variable to override the engine config path at runtime (default: `./engine_config.yaml` in CWD when installed, repo-root file in a source checkout)
- Added `scripts/install-runtime.sh` one-shot installer: checks Python 3.13+, installs pipx if absent, installs `edumatcher` from PyPI, and runs `pm-setup`
- Bundled `engine_config.sample.yaml` as a package resource (extracted by `pm-setup` via `importlib.resources`)

### 🚀 Improvements
- Updated `tools/launch_all.sh` to detect installed vs source mode automatically: runs bare `pm-*` commands when on PATH, falls back to `poetry run` in a source checkout; exports `EDUMATCHER_DATA_DIR`/`EDUMATCHER_CONFIG` to each spawned Terminal window
- Improved `config.py` resolution: source-tree detection (`_IN_SOURCE_TREE`) keeps the existing developer defaults unchanged while enabling XDG-standard paths for installed users

### 📚 Documentation
- Rewrote Getting Started installation section with separate end-user (pipx) and developer (Poetry) tracks, env var reference table, and `pm-setup` walkthrough
- Added developer vs installed mode comparison table to Running the Exchange page
- Stripped `poetry run` prefix from all command examples in Running the Exchange and Processes pages; added installation-mode admonition and env var reference table to Processes page
- Added admonition in Getting Started five-minute walkthrough explaining that an existing MM seed quote may fill the first aggressive order before the second participant types anything

### 🛠 Internal
- Excluded `setup_cmd.py` from coverage reporting (bootstrap CLI not suitable for unit tests)
- Added `tests/test_config_runtime.py` with 5 tests covering `EDUMATCHER_DATA_DIR` and `EDUMATCHER_CONFIG` env var resolution
- Fixed pyright `reportConstantRedefinition` errors in `config.py` by replacing `if/elif/else` assignments with resolver functions
- Fixed mypy `attr-defined` errors in `test_config_runtime.py` by typing the helper return as `types.ModuleType`

## [v0.2.1] - 2026-06-14

Release Type: patch

### 📋 Summary
This patch release fixes a bug where MM seed quotes were re-injected on every engine restart, introduces the `seed_once` configuration field to control that behaviour, and substantially expands the User Guide with three new sections and comprehensive inline documentation for `engine_config.yaml`.

### ✨ Additions
- Added `seed_once` field to `market_maker_quotes` entries in `engine_config.yaml`: `true` (default) injects quotes only on the first startup for a symbol; `false` re-injects on every restart for repeatable demo setups
- Added Getting Started user guide section with architecture overview, minimum session walkthrough, and role-based reading path
- Added Market Making user guide section covering QUOTE command, quote lifecycle, quote refresh policies, MM obligations, MMP sequence, disconnect behaviour, and startup seeding
- Added AI Traders user guide section covering `pm-ai-trader` and `pm-ai-swarm`, personality profiles, decision loop, risk mechanisms, and classroom demo setup
- Added CLI Statistics commands design proposal identifying server-side commands for querying `stats.db` without raw SQL

### 🐛 Bug Fixes
- Fixed GTC quote legs being written to `gtc_orders.json` at shutdown, causing duplicate resting orders in the book on subsequent engine restarts

### 📚 Documentation
- Rewrote `engine_config.yaml` as a fully annotated reference covering all supported fields, precedence rules, and enum values; added examples of all three gateway roles (TRADER, MARKET_MAKER, ADMIN), per-symbol `mm_obligations` overrides, circuit-breaker level merging, and `seed_once` behaviour
- Expanded persistence user guide section with complete schema reference for `audit.log`, `clearing_report.csv`, and `stats.db` (DDL, column descriptions, example SQL queries)
- Added See Also footers to all user guide sections that lacked them
- Converted remaining ASCII diagrams to Mermaid in combo, auction/scheduling, drop-copy, and persistence sections
- Expanded PnL/clearing, gateway, and configuration sections with additional detail and worked examples

### 🛠 Internal
- Fixed black formatting violation in `config_loader.py`
- Made Exchange Intro PDF build optional in `mkbld.sh` behind a new `--intro` flag

## [v0.2.0] - 2026-06-14

Release Type: minor

### 📋 Summary
This release completes the protocol design documentation suite by publishing the BALF design proposal at v1.0.0 and integrating both BALF and CALF protocol appendixes into the User Guide. It marks the first minor version increment, establishing a stable baseline for the full protocol documentation set.

### 📚 Documentation
- Update glossary and sync global and Exchange Intro glossary

### ✨ Additions
- Added BALF protocol design proposal v1.0.0 covering allocation, liquidity, and feed mechanics
- Added BALF protocol description appendix to the User Guide
- Added CALF protocol appendix to the User Guide with harmonized terminology across all protocol appendixes

## [v0.1.9] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release expands the concept documentation with a new CALF market-data feed page, improves clarity across existing order-book pages, and reorganises the Glossary. GitHub Actions are also updated to be Node 24 compatible.
## [v0.3.0] - 2026-06-14

Release Type: minor

### 📋 Summary
This release makes EduMatcher fully installable as a standalone runtime via `pipx install edumatcher`, with no source checkout or Poetry required for end users. A new `pm-setup` bootstrap command, two runtime environment variables (`EDUMATCHER_DATA_DIR`, `EDUMATCHER_CONFIG`), and an updated launch script give instructors and students a clean, repeatable installation path independent of the development environment.

### ✨ Additions
- Added `pm-setup` entry point to bootstrap a session directory: creates the data directory, copies the bundled sample `engine_config.yaml` to the working directory, and prints a shell profile snippet
- Added `EDUMATCHER_DATA_DIR` environment variable to override the data directory at runtime (default: `~/.local/share/edumatcher` when installed, `src/data/` in a source checkout)
- Added `EDUMATCHER_CONFIG` environment variable to override the engine config path at runtime (default: `./engine_config.yaml` in CWD when installed, repo-root file in a source checkout)
- Added `scripts/install-runtime.sh` one-shot installer: checks Python 3.13+, installs pipx if absent, installs `edumatcher` from PyPI, and runs `pm-setup`
- Bundled `engine_config.sample.yaml` as a package resource (extracted by `pm-setup` via `importlib.resources`)

### 🚀 Improvements
- Updated `tools/launch_all.sh` to detect installed vs source mode automatically: runs bare `pm-*` commands when on PATH, falls back to `poetry run` in a source checkout; exports `EDUMATCHER_DATA_DIR`/`EDUMATCHER_CONFIG` to each spawned Terminal window
- Improved `config.py` resolution: source-tree detection (`_IN_SOURCE_TREE`) keeps the existing developer defaults unchanged while enabling XDG-standard paths for installed users

### 📚 Documentation
- Rewrote Getting Started installation section with separate end-user (pipx) and developer (Poetry) tracks, env var reference table, and `pm-setup` walkthrough
- Added developer vs installed mode comparison table to Running the Exchange page
- Stripped `poetry run` prefix from all command examples in Running the Exchange and Processes pages; added installation-mode admonition and env var reference table to Processes page
- Added admonition in Getting Started five-minute walkthrough explaining that an existing MM seed quote may fill the first aggressive order before the second participant types anything

### 🛠 Internal
- Excluded `setup_cmd.py` from coverage reporting (bootstrap CLI not suitable for unit tests)
- Added `tests/test_config_runtime.py` with 5 tests covering `EDUMATCHER_DATA_DIR` and `EDUMATCHER_CONFIG` env var resolution
- Fixed pyright `reportConstantRedefinition` errors in `config.py` by replacing `if/elif/else` assignments with resolver functions
- Fixed mypy `attr-defined` errors in `test_config_runtime.py` by typing the helper return as `types.ModuleType`

## [v0.2.1] - 2026-06-14

Release Type: patch

### 📋 Summary
This patch release fixes a bug where MM seed quotes were re-injected on every engine restart, introduces the `seed_once` configuration field to control that behaviour, and substantially expands the User Guide with three new sections and comprehensive inline documentation for `engine_config.yaml`.

### ✨ Additions
- Added `seed_once` field to `market_maker_quotes` entries in `engine_config.yaml`: `true` (default) injects quotes only on the first startup for a symbol; `false` re-injects on every restart for repeatable demo setups
- Added Getting Started user guide section with architecture overview, minimum session walkthrough, and role-based reading path
- Added Market Making user guide section covering QUOTE command, quote lifecycle, quote refresh policies, MM obligations, MMP sequence, disconnect behaviour, and startup seeding
- Added AI Traders user guide section covering `pm-ai-trader` and `pm-ai-swarm`, personality profiles, decision loop, risk mechanisms, and classroom demo setup
- Added CLI Statistics commands design proposal identifying server-side commands for querying `stats.db` without raw SQL

### 🐛 Bug Fixes
- Fixed GTC quote legs being written to `gtc_orders.json` at shutdown, causing duplicate resting orders in the book on subsequent engine restarts

### 📚 Documentation
- Rewrote `engine_config.yaml` as a fully annotated reference covering all supported fields, precedence rules, and enum values; added examples of all three gateway roles (TRADER, MARKET_MAKER, ADMIN), per-symbol `mm_obligations` overrides, circuit-breaker level merging, and `seed_once` behaviour
- Expanded persistence user guide section with complete schema reference for `audit.log`, `clearing_report.csv`, and `stats.db` (DDL, column descriptions, example SQL queries)
- Added See Also footers to all user guide sections that lacked them
- Converted remaining ASCII diagrams to Mermaid in combo, auction/scheduling, drop-copy, and persistence sections
- Expanded PnL/clearing, gateway, and configuration sections with additional detail and worked examples

### 🛠 Internal
- Fixed black formatting violation in `config_loader.py`
- Made Exchange Intro PDF build optional in `mkbld.sh` behind a new `--intro` flag

## [v0.2.0] - 2026-06-14

Release Type: minor

### 📋 Summary
This release completes the protocol design documentation suite by publishing the BALF design proposal at v1.0.0 and integrating both BALF and CALF protocol appendixes into the User Guide. It marks the first minor version increment, establishing a stable baseline for the full protocol documentation set.

### 📚 Documentation
- Update glossary and sync global and Exchange Intro glossary

### ✨ Additions
- Added BALF protocol design proposal v1.0.0 covering allocation, liquidity, and feed mechanics
- Added BALF protocol description appendix to the User Guide
- Added CALF protocol appendix to the User Guide with harmonized terminology across all protocol appendixes

## [v0.1.9] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release expands the concept documentation with a new CALF market-data feed page, improves clarity across existing order-book pages, and reorganises the Glossary. GitHub Actions are also updated to be Node 24 compatible.

### 📚 Documentation
- Added new concept page explaining the CALF market-data protocol: channels, subscription flow, sequence-based gap detection, reconnect behaviour, and index dissemination
- Improved wording and corrected depth examples in the order book introduction
- Moved glossary terms from the order-book deep-dive page into the main Glossary section

### 🛠 Internal
- Updated GitHub Actions workflows and composite action to use Node 24 compatible action versions (`checkout@v5`, `setup-python@v6`, `cache@v5`)


## [v0.1.8] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release fixes chapter numbering in generated User Guide PDFs and cleans up related documentation build templates and Makefile flow.

### 🐛 Bug Fixes
- Fixed User Guide chapter numbering by switching LaTeX templates from front matter to main matter before chapter content
- Fixed incorrect imprint text in User Guide templates

### 🛠 Internal
- Cleaned up docs Makefile pipeline and template handling for PDF generation


## [v0.1.7] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release improves documentation usability by adding light and dark viewing modes for the doc-site

### 📚 Documentation
- Updated documentation theming to support both light and dark presentation modes
- Added repo link in doc eadings


## [v0.1.6] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release cleans up release artifact layout so Python distributions stay at the top level while documentation PDFs remain in their own build directories.

### 🛠 Internal
- Kept Python distribution artifacts in the top-level dist directory for publishing
- Kept documentation PDF builds in the docs dist directories to avoid mixing release assets
- Add PyPi publishing


## [v0.1.5] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release improves the release automation flow by fixing GitHub release script issues and tightening package validation behavior during publication.

### 🚀 Improvements
- Improved release packaging validation to only verify Python distribution artifacts with Twine

### 🐛 Bug Fixes
- Fixed GitHub release script behavior during release execution


## [v0.1.4] - 2026-06-13

Release Type: patch

### 📋 Summary
This patch release improves the documentation build and release workflow while expanding the market data and index design documentation set. It also streamlines artifact generation to reduce duplicate build work.

### 🚀 Improvements
- Improved build and release scripts to avoid duplicate artifact builds
- Improved documentation PDF pipeline by cleaning Markdown inputs before rendering
- Improved visual documentation by replacing an ASCII graph with a Mermaid diagram

### 📚 Documentation
- Added index calculation design documentation
- Updated CALF design proposal content
- Fixed README documentation site URL

### 🛠 Internal
- Updated User Guide LaTeX templates to include a cover page for book-style output


## [v0.1.3] - 2026-06-11

Release Type: patch

### 📋 Summary
This patch release fixes issues in the GitHub release automation flow and stabilizes post-release branch synchronization after v0.1.2.

### 🐛 Bug Fixes
- Fixed GitHub release script behavior for release creation flow

### 🛠 Internal
- Updated release branch synchronization after v0.1.2


## [v0.1.2] - 2026-06-11

Release Type: patch

### 📋 Summary
This patch release extends the release pipeline to build and bundle the Exchange Introduction document alongside the main package, producing a ZIP archive of all four PDF variants as a release asset.

### 🚀 Improvements
- Improved release build to include Exchange Intro PDF generation in parallel with the main docs build

### 🛠 Internal
- Added ZIP bundling of Exchange Intro PDFs into a single release asset archive
- Updated main build target to invoke the Exchange Intro build step


## [v0.1.1] - 2026-06-11

Release Type: patch

### 📋 Summary
This patch release hardens the first-time release workflow after the initial public launch. It focuses on branch initialization and merge-path clarity so releases from develop to main complete predictably.

### 🛠 Internal
- Improved release script messaging around preconditions for squash merges
- Updated release process checks to surface branch-state issues earlier


## [v0.1.0] - 2026-06-11

Release Type: minor

### 📋 Summary
This is the inaugural public release of EduMatcher, featuring a complete educational matching engine with all essential exchange functionality. Designed for educational purposes, the engine implements realistic order matching, market data, and session management while intentionally omitting authentication and authorization to focus on core exchange principles.

### ✨ Additions
- Added complete order matching engine supporting multiple order types and matching algorithms
- Added market data management and quote generation
- Added session and trading day management
- Added participant and instrument registry
- Added CLI for engine simulation and introspection
- Added MCP (Model Context Protocol) server for AI model integration
- Added comprehensive exchange architecture documentation
- Added Python API for programmatic access to matching engine

### 🚀 Improvements
- Optimized matching performance for high-volume order streams
- Implemented efficient message handling and session state tracking

### 📚 Documentation
- Added complete user guide and architecture documentation
- Added full introduction to principles of an Exchange
- Added glossary and exchange concepts reference
- Added quick-start examples and API reference
- Added integration guide for MCP server usage

### 🛠 Internal
- Established comprehensive test coverage for matching logic and order types
- Configured Poetry-based development environment with dev, docs, and MCP extras
- Set up CI/CD pipeline and automated testing
- Configured code quality checks (type checking, linting, formatting)
- Added build system for PDF documentation generation
