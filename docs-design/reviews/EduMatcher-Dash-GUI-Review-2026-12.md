# dash-gui Review — 2026-12 (pre-1.0.0)

**Scope:** `web-apps/dash-gui/` at `eec888bcc` (v0.92.0): the bridge
`apps/bridge/src/` (1 900 lines: `server.ts`, `monitor-uplink.ts`,
`ws-fanout.ts`, `metrics-db.ts`, `history-routes.ts`, `calf-session.ts`,
`schedule-proxy.ts`, `thresholds.ts`, `config.ts`, `session-time.ts`,
`logging/`), the web app `apps/web/src/` (store, hooks, `lib/`, the rows,
drawers and widgets), and `packages/dash-types`. `packages/lalf-client` is a
byte-identical copy of book-gui's and terminal-gui's: read where it decides
the bridge's behaviour, not reviewed as code of its own. Read for what the
dashboard is fed: `src/edumatcher/monitor/store.py` (the `metrics.db`
schema and retention) and the container files (`Dockerfile`,
`deployment/docker/compose.guis.yaml`).

**Focus:** correctness, edge-case handling, performance, and whether the
comments, help texts and the operator chapter
(`docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/070-operator-dashboard.md`)
say what the code does.

**Previous work:** the Operator Dashboard design and workplan
(`EduMatcher-Operator-Dashboard*.md`, WPs A1–E3, insights I1–I123), the
REST-load dashboard rows, the GUI-improvements WP-UI01 (session phase over
CALF) and the MarketSim wordmark. Their fixes are in place and are not
repeated here: one subscription and one read-only `metrics.db` handle for
all tabs, reopening a replaced `metrics.db` and reading it `immutable` when
pm-monitor is stopped (I105), reaping silent and slow tabs, the minute
table's fallback when retention has thinned the raw rows (I110), live
points appended per bucket so a chart is not redrawn every second (I118,
I123), event dedupe by `seq`.

**Method:** every line of the bridge, the store, hooks and `lib/`, and of
the rows and drawers was read; the widgets were read where they decide a
figure (`RateBars`, `TimeSeries`' data contract). Findings marked *(repro)*
were reproduced with scratch scripts that drive the real `MetricsDb`,
`buildBridge` (through the tests' `startRig`), `connectionLanes` and
`disconnectedMs`. *(measured)* means timed on this host against a copy of
the wp24 soak's `metrics.db` (7 h, 300 participants, 88 MB) and a 7-day
version of it: the 7 h of minute rows of every series the dashboard asks
for, and the CONNECT/DISCONNECT events, repeated back over seven days
(5.0 M minute rows, 21 671 connection events, 416 MB), as pm-monitor's
default retention (`minute_days: 7`) keeps them. Baseline: `npm test` 513
passed, `npm run typecheck` clean. The other findings are by inspection,
with line numbers given.

Status: **Done, uncommitted (2026-12-16).** Q1 taken as recommended (Johan,
2026-12-16). All four WPs done in one go; `npm test` 523 passed (513
before), `npm run typecheck` clean, the Python `dash` mirror tests (217) and
`mkdocs build` clean. For-Later L047 filed for the shared LALF client.

---

## Delivery rule: test first

Every WP follows true TDD:

1. Add one or more tests that express the externally observable behaviour
   the WP must deliver (a bridge response, a lane, a chart title, the number
   of database queries).
2. Run the focused test command (`npx vitest run <file>`) and record the
   expected failure. The test must fail because the behaviour is absent,
   not because of an import, fixture or assertion mistake.
3. Implement the smallest production change that makes those tests pass.
4. Add the boundary and regression cases discovered on the way.
5. Run `npm test` and `npm run typecheck` in `web-apps/dash-gui`. Do not
   start the next WP with a known failing test.

Bridge tests use `apps/bridge/test/harness.ts` (`startRig`, a real
`MetricsDb` on a test database built as `history.test.ts` builds it); web
tests render rows with the existing fake bridge (`apps/web/test/fake-bridge.ts`).

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

| # | WP | Content | Findings | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 1 | WP-DSH01 | Connection lanes cover the whole range, however many events it holds | C1 | Q1 | 1 d | ☑ | 2026-12-16 |
| 2 | WP-DSH02 | A rate chart says "per hour" when its bars are hourly | C2 | — | 0.25 d | ☑ | 2026-12-16 |
| 3 | WP-DSH03 | Tabs share the bridge's history work | P1 | — | 0.5 d | ☑ | 2026-12-16 |
| 4 | WP-DSH04 | Comments say what the code does | D1, D2 | — | 0.1 d | ☑ | 2026-12-16 |

Suggested order: **WP-DSH01 → 02 → 03 → 04**: the two wrong figures
first, then the cost, then the texts.

Estimated sequential effort: about 2 days.

---

## 1. Overall assessment

The bridge is careful where it matters most for an operator's screen: DOWN
is decided by silence, a stale snapshot is never handed to a new tab, a
failing message cannot end the subscription, `metrics.db` is read without
holding a transaction and follows a replaced file, and every history
parameter is validated and bound. The web app keeps the last snapshot
frozen and says so, takes every threshold level from pm-monitor's own
breaches rather than judging values itself, and merges live and fetched
events by sequence number.

The defects are in three places:

- **The Participants row past 1 000 connection events (C1).** Its lanes,
  its "Participants connected" chart and its "not connected" times come
  from the newest 1 000 CONNECT/DISCONNECT events in the range. An engine
  restart alone adds 301 with the soak's swarm, so on "Last 24 hours" or
  "Last 7 days" the row shows participants disconnected for days when they
  were not.
- **Hourly bars titled per minute (C2).** On the 24-hour and 7-day ranges
  every rate chart is bucketed by the hour, but eight titles still say
  "per minute": the bars are 60 times the unit they claim.
- **History cost (P1).** One tab on "Last 7 days" costs the bridge 2.5 s of
  its only thread every refresh interval (10 s by default); each tab pays
  again for the same answer.

Severity key: **High**: a figure an operator acts on is wrong without any
sign. **Med**: a wrong or misleading figure, or a failure that hides a
problem. **Low**: cost, hardening, clarity.

---

## 2. Summary of findings

| ID | Sev | Area | Finding | WP |
|----|-----|------|---------|----|
| C1 | Med | Participants row | Lanes from the newest 1 000 events: on 7 days of soak-like history all 301 lanes are wrong, "not connected" up to 156 h against at most 0.1 h *(repro)* | DSH01 |
| C2 | Med | Rate charts | On 24 h and 7 d the bars are per hour, the titles say per minute (8 charts) | DSH02 |
| P1 | Low | Bridge | 2.5 s of the bridge's thread per tab per refresh on 7 d; live snapshots reach a tab up to 1.7 s apart *(measured)* | DSH03 |
| D1–D2 | — | Comments | See §5 | DSH04 |

---

## 3. Correctness findings

### C1. The Participants row reads only the newest 1 000 connection events *(repro)* — Med

`apps/web/src/views/rows/ParticipantsRow.tsx:92-94`,
`views/rows/common.ts:292-324`, `apps/bridge/src/metrics-db.ts:281-312`.

The row asks `/api/events?range=<picked>&kind=CONNECT,DISCONNECT&limit=1000`.
With no `after_seq`, `MetricsDb.events` returns the *newest* `limit` events
in the range (`ORDER BY seq DESC LIMIT ?`, `metrics-db.ts:300-311`).
`connectionLanes` then reads each participant's history from what came
back: a participant whose first returned event is a CONNECT is drawn
disconnected from the range's start up to it (`common.ts:309-315`),
whatever the events that were cut said. The same lanes feed the
"Participants connected" chart (`connectedCount`) and the "Connected in
range" column, which the help text tells the operator to sort "to put the
most disconnected first" (`ParticipantsRow.tsx:190-191`).

How fast the limit is reached: in wp24 (7 h, 300 AI traders) pm-monitor
recorded 903 connection events, 301 of them from the engine restart alone
(`events` table: 301 CONNECT at the start, 301 at the restart, 301
DISCONNECT at the stop). A day with one restart passes 1 000.

Repro on the 7-day copy (the wp24 connection events repeated back over
seven days, 21 371 in the range), comparing the lanes from what the bridge
serves with the lanes from every event in the range, at 04:50:40 before the
final stop:

| | Served (newest 1 000) | Every event |
|---|---|---|
| Lanes | 301 | 301 |
| Lanes that differ | 301 | — |
| "Not connected" in the 7-day range | 0.0–156.1 h | 0.0–0.1 h |

An operator investigating which participants dropped out this week sees
every participant disconnected for most of it. Nothing on the page says the
history was cut. The participant drawer's event list
(`views/drawers/common.tsx:77`, `limit: 500`, one subject) is a list, not a
lane, and says what it shows.

**Fix.** See Q1.

### C2. Hourly bars are titled "per minute" — Med

`apps/web/src/lib/api.ts:45-47` picks the rate bucket: minutes while the
range has at most 1 000 of them, hours otherwise, so "Last 24 hours"
(1 440 minutes) and "Last 7 days" are bucketed by the hour, and each bar is
an hour's total. The titles do not follow:

| Where | Title |
|---|---|
| `views/rows/TradingRow.tsx:40` | Orders per minute by participant |
| `views/rows/TradingRow.tsx:83-84` | Trades per minute; Traded value per minute |
| `views/drawers/ParticipantDrawer.tsx:50-52` | Orders / Rejects / Fills per minute |
| `views/drawers/BookDrawer.tsx:54-55` | Trades per minute; Traded value per minute |

The tooltip formats the bar's value with the same `format` and no unit, so
it says "3 071" under a "per minute" title for an hour's 3 071 orders. The
code already knows the distinction elsewhere: the reject-ratio chart in the
same row switches its title ("Reject ratio per hour",
`TradingRow.tsx:64`), and the REST API row divides its bars into a rate per
second (`ApiRow.tsx:76-79`). The operator chapter repeats the "per minute"
titles (`070-operator-dashboard.md:192`, `:335-336`).

**Fix.** The title says "per hour" when `rateBucket(range).bucket` is
`1h` (one helper used by the eight charts). The bars stay counts per
bucket, which is what the stacked bars add up.

---

## 4. Performance findings

### P1. Every tab pays for the same 7-day history, on the bridge's only thread *(measured)* — Low

`apps/bridge/src/metrics-db.ts` runs every query synchronously
(`node:sqlite`), so a query blocks the event loop that also fans out the
snapshots. Each tab fetches each panel independently every refresh interval
(`hooks/history.ts:81-114`), and every tab's requests are identical (`range=`
resolves to the bridge's own now).

Measured with `MetricsDb` on the 7-day copy (minute rows of 2 259 series
over seven days):

| Request (one panel) | 7 h of data | 7 days of data |
|---|---|---|
| `/api/rate?names=` the four request counters, 7 d, 1 h buckets | 34 ms | 911 ms |
| `/api/rate/by-label` `engine.orders_in`, 7 d | 19 ms | 528 ms |
| `/api/series/multi` `proc.cpu_pct`, 19 sources, 7 d | 15 ms | 99 ms |

Through the real bridge (`startRig`), one tab's eleven 7-day requests take
2 548 ms of wall time, three tabs 7 563 ms; meanwhile the 1 Hz snapshots
reach a connected tab up to 1 735 ms apart (1 001 ms with no history
load). With the default 10 s refresh, four tabs on "Last 7 days" would need
the whole thread. pm-monitor's DOWN is not misjudged (the timers run
between requests: 0 false DOWN in the three runs).

**Fix.** A response cache in the bridge shared by all tabs, keyed by the
request with `range=` resolved, kept for the time the answer cannot change:
the raw table's 10 s for `/api/series*`, a minute for the minute table and
`/api/rate*`, and capped in size. N tabs then cost what one does. The cost
of one tab is not reduced; P1 stays Low because it is a single bridge per
exchange and the range is the longest offered.

---

## 5. Comments and docstrings

| ID | Where | Problem |
|----|-------|---------|
| D1 | `apps/web/src/lib/format.ts:290` | "A duration as HH:MM, with whole days in front past 24 h" is the docstring of `formatDuration` but sits above `formatRatio`, which has none. |
| D2 | `apps/bridge/src/thresholds.ts:217-220` | "is what pm-monitor read when it started": only until the artifact is redeployed. pm-monitor reads its thresholds at start, the bridge whenever the file changes, so between a redeploy and pm-monitor's restart the bands show rules pm-monitor is not applying. The operator chapter says so (`070:407`); the module comment says the opposite. |

---

## 6. Verified as correct

- **Subscription.** One `health.` prefix on the SUB, so the subscription
  resend limit of the ZeroMQ lessons' X85 does not apply; messages that are
  not topic + JSON object are counted (`invalidIn`), not fatal.
- **DOWN.** Decided by 3 s of snapshot silence, checked every 100 ms; a new
  tab never receives a stale snapshot (`latest` is null while DOWN). The
  P1 measurement shows the check survives history load.
- **Fan-out.** A frame is encoded once; a tab whose buffer passes 5 MB is
  terminated, not closed behind its own backlog; silent tabs are reaped by
  ping.
- **metrics.db access.** No transaction is held between requests; a
  replaced file (new inode) is reopened; with pm-monitor stopped and no
  `-wal` the file is read `immutable`; any SQLite failure is a 503.
  Parameters are bound; ranges are capped at 7 days and 1 000 points.
- **Events in the store.** A duplicate `seq` is dropped, an older unknown
  `seq` (a new `metrics.db`) starts the log again, a reconnect catches up
  `after_seq` and merges by `seq`.
- **Secrets.** The read-only API key for the timetable stays in the bridge
  (`schedule-proxy.ts`); the browser never sees it.
- **Config Loading review's H1.** The dash container runs as root (no
  `USER` in `Dockerfile`) and mounts the data directory read-only, so a
  `0600` `engine_config.json` (WP-CFL01) is still readable for
  `/api/thresholds`.

---

## 7. Decisions

Answered 2026-12-16 by Johan: Q1 (a), as recommended.

| # | Question | Recommendation |
|---|---|---|
| Q1 | How does the Participants row get every participant's connection history for the range (C1)? (a) A bridge endpoint `/api/connections?range=` answers it in SQL: each subject's last CONNECT/DISCONNECT before the range (its state at the start) and its events in the range, with no event limit; the web builds the lanes from that. (b) Keep `/api/events?limit=1000`, and draw the part of the range before the oldest event returned as "unknown" (grey), with a note "connection history from HH:MM". | **(a).** The row exists to show who was disconnected and for how long, over the range the operator picked; (b) is honest but answers that question only for the last few restarts. On the 7-day copy the query returns 21 371 events plus 301 start states, about 2 MB of JSON once a refresh interval; the lanes can then also start from the true state at the range's start instead of guessing it from the first event. |

---

## 8. Work packages

### WP-DSH01 — Connection lanes cover the whole range, however many events it holds (C1; after Q1)

**Tests first** (`apps/bridge/test/history.test.ts`,
`apps/web/test/rows-logic.test.ts`):

1. Bridge: with 1 500 CONNECT/DISCONNECT events in the range,
   `/api/connections?range=…` returns all 1 500, and each subject's state
   at the range's start from its last event before it. (Fails today: no
   route.)
2. Web: a participant whose CONNECT before the range is followed by no
   event is connected over the whole range; one whose last event before the
   range is a DISCONNECT is disconnected until its first CONNECT in range.
   (Fails today: `connectionLanes` has no start state.)
3. The lanes from the new answer equal the lanes from every event, for the
   repro's 1 000-event cut. (Fails today.)

**Change.** As in Q1 (a): `MetricsDb.connections(range)`, the route, and
`connectionLanes` taking the start states; `ParticipantsRow` fetches the
new route.

**Exit criteria.** Tests pass; `npm test` and `npm run typecheck` green; the
repro script shows 0 lanes that differ.

**Outcome (2026-12-16).** `MetricsDb.connections(range)` returns every
CONNECT/DISCONNECT in the range (ascending, no limit) and each subject's last
one before it; `GET /api/connections` serves it (`ConnectionsResponse` in
dash-types); `connectionLanes` takes the start states (`start`) and falls
back to the old reading only for a participant with no event before the
range; `ParticipantsRow` fetches the new route. Tests: the route test and
"a reconnect in range does not make the time before it a disconnection"
failed first (404; the lane started at the reconnect). The two other lane
cases passed before and after (the old guess was right for them). A first
version of the route test expected only its own subjects at the start and
failed on the fixture's GW01/GW02 events: a test mistake, fixed. Re-run of
the repro on the 7-day copy: 0 of 301 lanes differ (was 301), "not
connected" at most 0.1 h; the query takes 95 ms and the answer is 2.7 MB of
JSON (the Q1 estimate said about 2 MB). The operator chapter says the lanes
come from every connect and disconnect and the state at the start.

### WP-DSH02 — A rate chart says "per hour" when its bars are hourly (C2)

**Tests first** (`apps/web/test/dashboard.test.tsx` or `charts.test.tsx`):

1. With range `24h`, the Trading row's three rate charts and the drawers'
   five are titled "… per hour". (Fails today.)
2. With range `1h`, the same titles say "per minute", unchanged.

**Change.** One helper for the title's unit from `rateBucket(range)`; the
eight charts use it; the operator chapter's row table and drawer list say
"per minute (per hour on the 24-hour and 7-day ranges)".

**Exit criteria.** Tests pass; `npm test` green.

**Outcome (2026-12-16).** `rateTitle(what, range, after)` in `lib/api.ts`
words the unit from `rateBucket(range)`; `CounterBars` takes `what` instead
of `label` and titles itself, and the Trading row's orders chart uses the
helper. Tests (range from the URL's `?from=`, which AppShell keeps the store
in step with; a first version set the store directly and AppShell reset it,
a test mistake): "on 24 hours …" and "the drawers follow too" failed first
with the per-minute titles, and fail again with `apps/web/src` stashed;
"on 1 hour they stay per minute" passed before and after. The operator
chapter's Trading row and drawer list say "per hour on the 24-hour and
7-day ranges".

### WP-DSH03 — Tabs share the bridge's history work (P1)

**Tests first** (`apps/bridge/test/history.test.ts`):

1. Two identical `/api/rate` requests within a minute run one database
   query (count `MetricsDb` calls). (Fails today: two.)
2. A request after the cache period runs a new query; a request for another
   range does too.
3. The cache stays below its size cap.

**Change.** As in P1, in `history-routes.ts`.

**Exit criteria.** Tests pass; re-measured with the repro script: three
tabs' 7-day load costs about one tab's (target, a guess: under 3 s against
7.6 s).

**Outcome (2026-12-16).** `history-routes.ts` keeps the last answer per
request URL for `RESPONSE_TTL_MS` (10 s, the default refresh and the raw
sample spacing) and at most `RESPONSE_CACHE_MAX` (200) answers, dropping the
oldest; errors are never kept; `/api/events` is not cached (its `after_seq`
catch-up must be current). Both tests failed first (two `rate` calls; the
constants absent). Re-measured with the repro: three tabs' 7-day load
2 714 ms (was 7 563 ms; target under 3 s met); one tab still costs 2.7 s
and the snapshot gap during it stays 1.8 s, as P1 said the cache would not
change. The README's endpoint table lists `/api/connections` and the
cache; the design's table lists the route.

### WP-DSH04 — Comments say what the code does (D1, D2)

Text only.

**Exit criteria.** `npm run typecheck` clean.

**Outcome (2026-12-16).** D1: `formatRatio` has its own docstring and
`formatDuration` its HH:MM one. D2: the thresholds module says pm-monitor
reads the rules at start and the bridge whenever the file changes, and what
that means between a redeploy and a restart.

---

## 9. Out of scope, noted

- **`packages/lalf-client` (shared with book-gui and terminal-gui).**
  `LalfClient.log` promises "never throws" (`client.ts:113`), but after
  failover its first record calls `mkdirSync` on the failover directory
  (`client.ts:337`), which throws when the directory cannot be created; the
  exception reaches whatever logged. The bridge's own probe falls back to
  stdout and never re-probes when pm-log-srv starts later than the bridge,
  as the design (§17.5) intends. A fix belongs in all three copies: filed as
  For-Later L047.
