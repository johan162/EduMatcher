# EduMatcher — Audit GUI Workplan (R0, R1, R2)

Companion design: [EduMatcher-Audit-GUI.md](EduMatcher-Audit-GUI.md) (1.1.0-design)

Status: **In progress** (R0 complete: AG0-AG7 done; R1: AG8-AG24 done). This plan orders the work needed to deliver the
whole design: the R0 thin slice, the R1 evidence workbench, and R2
behavioural surveillance. Section numbers such as "design §9.4" refer to the
companion design. Code takes precedence over both documents; a WP that finds
a contradiction records it in section 8 and corrects the design.

Started: 2026-11-27

## Delivery rule: test first

Every WP follows true TDD, as in the
[Clearing GUI workplan](EduMatcher-Clearing-GUI-Workplan.md):

1. Add one or more tests that express the WP's externally observable
   behaviour. Expectations come from message and exchange contracts and the
   metric definitions in design §3, not from today's output
   ([testing guidelines](EduMatcher-Testing-Guidelines.md)).
2. Run the focused tests and record the expected failure. The failure must
   be caused by the missing behaviour, not by an import, fixture or
   assertion mistake.
3. Implement the smallest production change that makes them pass.
4. Add boundary, authorization, unit/precision, unavailable-source and
   regression cases found during implementation.
5. Run the WP's focused tests and the affected package suites. Do not start
   the next WP with a known failing test.

A finding discovered while working a WP becomes a failing regression test
before its fix. Every SQLite connection opened by production code or tests is
closed in `finally`/`closing`/fixture teardown, including on failures.

Per-WP verification (in addition to the focused tests):

```bash
poetry run black --check src tests
poetry run flake8 src tests
poetry run mypy src tests
poetry run pyright src tests
poetry run pytest tests/ -n logical          # affected suites at minimum
make openapi && make openapi-check           # after any REST contract change
make completion                              # after any CLI argparse/help change
make -C web-apps/audit-gui typecheck test    # from AG5 on, for GUI changes
```

## Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit) · ⚠ blocked

### R0 — thin vertical slice (design AU-0)

| # | WP | Content | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|
| 0 | AG0 | Shared "audit world" fixtures and API test harness | — | 2 d | ☑ | 2026-11-27 |
| 1 | AG1 | Evidence collections, minimal snapshot descriptor and capability model | AG0, D1 | 1.5 d | ☑ | 2026-11-27 |
| 2 | AG2 | Audit router skeleton: ADMIN guard, errors, events, stories, findings | AG1 | 2 d | ☑ | 2026-11-27 |
| 3 | AG3 | Market read models: depth heatmap and order lifelines | AG2, D6 | 2.5 d | ☑ | 2026-11-27 |
| 4 | AG4 | `pm-sim-forensics` report adapter in the consistency lane | AG1, AG2 | 1 d | ☑ | 2026-11-27 |
| 5 | AG5 | `audit-gui` foundation: workspace, auth, shell, proxy, evidence banner | AG2 | 2 d | ☑ | 2026-11-27 |
| 6 | AG6 | Market canvas (Analyse, R0 layers), story drawer, raw evidence | AG3, AG4, AG5 | 3 d | ☑ | 2026-11-27 |
| 7 | AG7 | R0 acceptance, help text and holistic review | AG6 | 1 d | ☑ | 2026-11-27 |

### R1 — explain and verify (design AU-1 … AU-6)

| # | WP | Content | Design pkg | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|---|
| 8 | AG8 | Full source catalogue: legacy, rotation, zstd, retired, torn, run resets, mutation | AU-1 | AG7 | 2.5 d | ☑ | 2026-11-27 |
| 9 | AG9 | Worker process, job store and job API; `prepare`/`verify`/`forensics_import` | AU-2 | AG8 | 3 d | ☑ | 2026-11-27 |
| 10 | AG10 | Typed filter grammar, cursors, counts, bounds and `reproduce` blocks | AU-2 | AG8 | 2 d | ☑ | 2026-11-28 |
| 11 | AG11 | Integrity & Coverage workspace | AU-3 | AG9, AG10 | 2 d | ☑ | 2026-11-28 |
| 12 | AG12 | Explorer: episodes/raw events, causal graph, Pivot (`/analyze`) | AU-3 | AG10 | 3 d | ☑ | 2026-11-28 |
| 13 | AG13 | Evidence basket, deep links and Findings workspace (existing lanes) | AU-3 | AG12 | 1.5 d | ☑ | 2026-11-28 |
| 14 | AG14 | Descriptive aggregates: `/summary`, `/participants`, `/symbols` | AU-4 | AG10 | 3 d | ☑ | 2026-11-28 |
| 15 | AG15 | Market-quality read model: `/market/{symbol}/quality` | AU-4 | AG3, AG14 | 2 d | ☑ | 2026-11-28 |
| 16 | AG16 | Simulator context adapter: news, true value, presets, clock offset | AU-4 | AG8, D5 | 1.5 d | ☑ | 2026-11-28 |
| 17 | AG17 | Counterparty `/flows` and the `/frames` frame service | AU-4 | AG14 | 2 d | ☑ | 2026-11-28 |
| 18 | AG18 | Overview, Participants, Market Analyse tabs and compare mode | AU-4 | AG13–AG16 | 3 d | ☑ | 2026-11-28 |
| 19 | AG19 | Illustration player and first illustrations: flow ring, Sankey, news absorption | AU-4 | AG17, AG18 | 2 d | ☑ | 2026-11-28 |
| 20 | AG20 | Re-run and queue jobs in the worker, with divergence tracking | AU-5 | AG9 | 3 d | ☑ | 2026-11-28 |
| 21 | AG21 | Market Replay mode: transport, book at cursor, Recorded/Reproduced/Queue | AU-5 | AG6, AG13, AG20 | 3 d | ☑ | 2026-11-28 |
| 22 | AG22 | Replay illustrations: queue ladder, layering, domino, momentum, corridor, auction, SMP, swimlane | AU-5 | AG19, AG21 | 3 d | ☑ | 2026-11-28 |
| 23 | AG23 | Evidence bundle, CSV and Parquet notebook exports with redaction | AU-6 | AG9, AG13, D8 | 2.5 d | ☑ | 2026-11-28 |
| 24 | AG24 | Debrief reports, teaching clips, saved views | AU-6 | AG18, AG19, AG23, D4 | 2.5 d | ☑ | 2026-11-28 |
| 25 | AG25 | R1 hardening: benchmark, accessibility, deployment, docs, holistic review | AU-6 | AG11, AG22, AG24, D2 | 3 d | ☑ | 2026-11-28; worker memory not met (AGF126) |

### R2 — behavioural surveillance (design AU-7)

| # | WP | Content | Depends on | Est. | Status | Done on |
|---|---|---|---|---|---|---|
| 26 | AG26 | Detector framework: contract, profiles, result states, grouping, baselines, `scan` job | AG25 | 3 d | ☑ | 2026-11-29 |
| 27 | AG27 | Scenario bots, labelled corpus and benign look-alikes | AG26, D7 | 3 d | ☑ | 2026-11-29 |
| 28 | AG28 | Detectors A: layering, churn, paired round trips, circular ring, self-trade/SMP | AG26, AG27, D3 | 3 d | ☑ | 2026-11-29 |
| 29 | AG29 | Detectors B: price run, momentum ignition, stop hunting, iceberg pinging, breaker gaming, auction steering, close window | AG26, AG27, D3 | 3 d | ☑ | 2026-11-29 |
| 30 | AG30 | Detectors C: liquidity withdrawal, concentration, adverse selection, pre-publication, lead/lag | AG16, AG26, AG27, D3 | 3 d | ☑ | 2026-11-29 |
| 31 | AG31 | Review state: dispositions, notes, cases, change audit | AG25 | 2.5 d | ☑ | 2026-11-29 |
| 32 | AG32 | Behavioural lane UI, evidence cards, threshold workbench, cycle overlay | AG28, AG31 | 2.5 d | ☑ | 2026-11-29 |
| 33 | AG33 | R2 hardening, precision/recall report and holistic review | AG28–AG32 | 2 d | ☑ | 2026-11-29 |

Critical path: **AG0 → AG1 → AG2 → AG3 → AG6 → AG7 → AG8 → AG9 → AG20 →
AG21 → AG22 → AG25 → AG26 → AG27 → AG29 → AG32 → AG33.**

Parallel tracks once their dependencies are green:

- After AG8: AG10 → AG12 → AG13 and AG10 → AG14 → AG15/AG17, alongside the
  worker track AG9 → AG20.
- AG16 (simulator context) only needs AG8 and decision D5.
- AG23 can start as soon as AG9 and AG13 are done.
- In R2, AG31 can run alongside AG26–AG30; AG28–AG30 can run in parallel
  once AG27 delivers the corpus.

Estimated sequential effort: R0 15 d, R1 44.5 d, R2 22 d; about **82 days**,
excluding review time, findings and deployment-environment investigation.

## 1. Gate decisions

The design's open decisions (design §13.3) block specific WPs only. Until a
decision is made, the WP uses the stated default and records it in section 8.

| ID | Decision | Needed before | Default if undecided |
|---|---|---|---|
| D1 | Deployment ownership and paths of evidence collections and the derivative job/result store; storage and retention budgets; anchor handling | AG1 (minimal), AG9 (store) | One collection = the configured `data/` audit directory; derivative store under `data/audit-gui/`; no external anchor. |
| D2 | Reference capture and machine for the performance targets (design §11.1) | AG25 | Generated with `edumatcher-sim` to the design's minimum size; 8 cores, 16 GiB, SSD. |
| D3 | R2 detector profiles, numeric thresholds, baseline history and escalation policy | AG28–AG30 | No shipped default profile. Detectors run only with an explicit profile, and thresholds are calibrated on the AG27 corpus. |
| D4 | Future reviewer role or participant-safe extract workflow | AG24 | ADMIN-only. Per-gateway debrief pages are instructor-reviewed extracts (design §9.8). |
| D5 | Whether simulations record a gateway → ai_trader preset mapping; simulator/engine clock alignment | AG16 | No preset labels. Clock offset is measured from co-observed events and shown; analyses are disabled above the offset bound. |
| D6 | `book.*`/`depth.*` publication cadence in classroom configurations | AG3, AG15 | Measured per snapshot; heatmap bins never finer than the median observation interval. |
| D7 | Location and ownership of scenario bots and their labelled corpus | AG27 | A new `edumatcher.sim_scenarios` package with its own entry point, refusing to start without a simulation marker. |
| D8 | Accept `pyarrow` (not a dependency today) for Parquet notebook export | AG23 | Added to a new optional `audit` dependency group/extra only; without it the export offers NDJSON and CSV and reports Parquet as unavailable. |

## 2. Scope and source-of-truth constraints

- Evidence authority is the retained audit trail read through the existing
  parsers (`audit.query`, `audit.replay.reader`), plus the manifest. Indexes,
  read models, job results and the GUI are derivatives.
- Simulator context comes from `market_sim_news.db` (`news_events`,
  `value_jumps`). pm-api-gwy already serves news history (`GET /api/v1/news`,
  any key) and the live true values (`GET /api/v1/admin/sim`). There is no
  API for true-value history; AG16 adds a read-only adapter for it. None of
  this is audit evidence.
- The engine, gateways, recorders and stores are not changed by this plan,
  except where a WP explicitly adds a read-only query helper. No WP adds an
  order, control or configuration write path.
- New Python code lives in `src/edumatcher/audit/service/` (adapters, read
  models, jobs, worker) and `src/edumatcher/api_gateway/routers/audit.py`.
  New web code lives in `web-apps/audit-gui/`, following
  `web-apps/clearing-gui/`.
- New config keys follow the clearing precedent: added to the API-gateway
  config, the verifier, config-gen comments and config-gui (types, zod,
  defaults, codec, UI) in the same WP.
- Every REST change ends with `make openapi` and the updated "Audit" chapter
  of `docs/books/protocols-and-clients/part-2-specifications/060-rest-and-websocket.md`.

Excluded from all WPs: live alerting, near-live in-session review (needs an
incremental episode index), cross-venue data, beneficial ownership, LLM text
generation, ML scores, and any participant self-service access.

## 3. Shared test data and conventions

AG0 builds the fixtures; later WPs extend them rather than creating isolated
data. Audit data is **recorded**, not hand-written: drive the in-process
engine and the real audit writer the way `tests/test_sim_forensics_rerun.py`
(`record`) does, and reuse the `tests/fixtures/replay/` logs for narrow
replay cases.

The base "audit world" contains:

- two symbols with different `tick_decimals` (2 and 4) and four gateways:
  MM01 (quotes), TRADER01–03;
- a continuous phase with a layering-like sequence by TRADER02 (large
  displayed orders, opposite-side fill, cancellation), an MM quote
  replacement burst, and an owner cancel burst;
- a stop order cascade with recorded trigger links, an iceberg with refills,
  an IOC probe sequence, and a self-match-prevention cancel;
- a halt and resumption, an opening and a closing auction with indicative
  updates;
- an `ESEQ_GAP` planted by removing lines, a recorder restart, and a second
  run with reused counters (run reset);
- a three-gateway trade cycle TRADER01→TRADER02→TRADER03→TRADER01 and a
  paired round trip;
- a `market_sim_news.db` with a rumour, its confirmation, a retraction and
  value jumps, with a known clock offset; and
- a `pm-sim-forensics` report with PASS, FAIL, SKIPPED and ERROR checks.

Every fixture has a hand-computed **expectation table** (executions, owner
cancels, lifelines, spreads, flows) written from the contract, not from the
code under test. The API harness is `tests/api_gateway_harness.py`;
credentials cover ADMIN, TRADER, MARKET_MAKER and read-only keys. GUI tests
use Vitest and Testing Library as in `clearing-gui`; browser journeys use
the clearing GUI's end-to-end pattern.

## 4. Work packages — R0

### AG0 — Shared "audit world" fixtures and API test harness

**Purpose.** One recorded, realistic audit session and its expectation
tables, reused by every later WP.

**Covers:** design §3.2, §11.2 (scenarios 1–6), section 3 of this plan.
**Depends on:** —

**Test-first workstep.** Write fixture self-tests that assert the
expectation tables against the *raw* audit lines with a deliberately naive
reader (topic and payload only): N unique `trade.executed` identities, the
planted gap, the restart marker, two runs, both tick scales. They fail
because the fixture builder does not exist.

**Implementation worksteps.**

1. Add `tests/audit_gui_world.py` (not collected) with `build(tmp_path,
   **variants)`, reusing `record` from `tests/test_sim_forensics_rerun.py`
   and generated message models for every command.
2. Add variants: `gap`, `restart`, `run_reset`, `no_config`, `zstd_archive`,
   `torn_tail`, `sim_context`, `forensics_report`.
3. Write the expectation tables as module constants, with a comment per
   number saying how it follows from the contract.
4. Add `make_audit_app(world)` on top of `tests/api_gateway_harness.py`, with
   ADMIN, TRADER, MARKET_MAKER and read-only keys.

**Exit criteria.** Fixture self-tests pass; building the base world takes
< 3 s; no fixture writes outside `tmp_path`; all connections closed.

**Performance impact.** Test-only. Session-scoped caching of the built world
is allowed only for read-only use.

### AG1 — Evidence collections, minimal snapshot descriptor and capability model

**Purpose.** Pin what a report is about before anything reads it.

**Covers:** design §6, §7.2. **Depends on:** AG0, D1.

**Test-first workstep.** Tests that creating a snapshot of the base world
yields a descriptor with file inventory, sizes, hashes, a complete-line
cutoff for the active file, runs, receipt-time extent and per-capability
availability; that appending to the active log afterwards does not change
reads through that snapshot; that an unknown snapshot ID is a typed
"unavailable" result; and that a `no_config` world reports re-run as
unavailable with a reason.

**Implementation worksteps.**

1. Config key `api_gateways.<name>.audit_collections` (list of
   `{id, path}`), mirrored in verifier, config-gen and config-gui.
2. `audit/service/snapshot.py`: `SnapshotDescriptor` (frozen dataclass),
   `create_snapshot(collection)`, `open_snapshot(id)`; descriptors stored as
   JSON in the derivative store with a content-derived ID.
3. `audit/service/capabilities.py`: capability enum (`stories`,
   `causality`, `prices`, `book`, `rerun`, `queue`, `sim_context`,
   `forensics`) with stable unavailable-reason codes.
4. Read only through existing parsers. Never write to source files.

**Exit criteria.** Snapshot reads are stable under source append; a mutated
retained file is detected by hash; reason codes are documented.

**Performance impact.** Hashing is O(file size) once per snapshot and is
reported. R0 creates snapshots synchronously (bounded to one session); AG9
moves this into a `prepare` job.

### AG2 — Audit router skeleton: ADMIN guard, errors, events, stories, findings

**Purpose.** The first authenticated, typed, bounded read routes.

**Covers:** design §8 (`/collections`, `/snapshots/{id}`, `/events`,
`/stories`, `/findings` without behavioural rows), §8.1. **Depends on:** AG1.

**Test-first workstep.** Through the ASGI harness: every route is 403 for
TRADER, MARKET_MAKER and read-only keys; `/events` returns canonical keys,
nanosecond timestamps as strings, tick values with `tick_decimals`, and
source references; `/stories/order/{id}` returns the replay story with link
confidences; `/findings` returns existing replay anomaly codes in the right
lanes (design §4.1); missing source is 503, unknown entity 404, invalid
filter 400 `VALIDATION` (AGF4), unsupported capability a typed reason and not an empty list.

**Implementation worksteps.**

1. `api_gateway/routers/audit.py` under `/api/v1/audit`, registered in
   `api_gateway/main.py`, using existing auth and error envelopes; new error
   codes in the registry.
2. Adapters over `audit.replay.pipeline.reconstruct` and the render-JSON
   model. Do not re-derive business rules.
3. Lane mapping for every existing anomaly code in
   `audit/replay/anomalies.py`, with a test that fails if a new code is
   added without a lane.
4. Page size default 100, max 1,000; `has_more` and a cursor.
5. `make openapi`; REST chapter section "Audit (ADMIN)".

**Exit criteria.** Role matrix test covers every route; OpenAPI check is
green; no route accepts a filesystem path.

**Performance impact.** R0 reconstructs one session per snapshot and caches
it per snapshot ID in the API process, bounded by an LRU of one. AG9
replaces this with worker-built read models.

### AG3 — Market read models: depth heatmap and order lifelines

**Purpose.** The two visualisations that drive R0.

**Covers:** design §9.4, §8 (`heatmap`, `lifelines`), §8.1 caps.
**Depends on:** AG2, D6.

**Test-first workstep.** From the base world's expectation tables:

- heatmap cells equal recorded displayed quantity per level for each
  observation interval; gap and halt intervals are masked; cadence is
  reported; bins are never finer than the median observation interval;
- each lifeline's start, end, price, displayed quantity, segment breaks on
  amendment, and end reason (filled, owner cancel, system cancel by reason,
  expired, still open) match the order's recorded lifecycle;
- more than 5,000 segments returns per-level aggregates with
  `aggregated: true`;
- a window that cuts an order shows it as censored, not ended.

**Implementation worksteps.**

1. `audit/service/market.py`: observation timeline from `book.*`/`depth.*`
   with validity intervals; lifeline builder from order facts.
2. Routes `/market/{symbol}/heatmap` and `/market/{symbol}/lifelines`.
3. Integer tick arithmetic; display conversion only with recorded
   `tick_decimals`.

**Exit criteria.** All of the above pass for both tick scales; the halt and
the gap render as masks.

**Performance impact.** Linear in events in the window; binning on the
server. Measure the base world and a 1-million-event generated session; record
the numbers in the WP's done note.

### AG4 — `pm-sim-forensics` report adapter

**Purpose.** Show the strongest cross-store evidence in the consistency lane.

**Covers:** design §2, §4.1, §6. **Depends on:** AG1, AG2.

**Test-first workstep.** With the `forensics_report` variant: FAIL rows
appear in the consistency lane with check ID, sample rows and data scope;
SKIPPED and ERROR appear as their own states; PASS never appears as a
finding; a report whose inputs do not match the snapshot is flagged
"different inputs".

**Implementation worksteps.** Read the report written by
`pm-sim-forensics --out` (no re-implementation), pin its hash and its
covered inputs in the snapshot descriptor, and merge into `/findings`.

**Exit criteria.** Tests above pass; the snapshot reports `forensics`
capability as available or unavailable with a reason.

**Performance impact.** Negligible (one small report file).

### AG5 — `audit-gui` foundation

**Purpose.** A deployable, authenticated, read-only SPA shell.

**Covers:** design §7.1, §9.1 (shell, top bar), §9.2 item 1 (evidence
banner). **Depends on:** AG2.

**Test-first workstep.** Vitest tests: a non-ADMIN key is refused with a
clear message; the snapshot picker lists collections; the evidence banner
shows extent, gap count, manifest state as "checked, unanchored" /
"failed" / "no manifest" separately, and cannot be collapsed while a
check has failed; an API 503 renders an error state, not zeros.

**Implementation worksteps.**

1. Scaffold `web-apps/audit-gui` from `clearing-gui` (apps/web, apps/serve,
   Dockerfile, compose, Makefile, `.env.example`).
2. Typed API client with Zod schemas generated or hand-written from the
   OpenAPI contract; TanStack Query; Zustand for snapshot/scope.
3. Shell with the seven workspaces (unbuilt ones show "not in this release"),
   top bar, Explain switch, historical-snapshot label.

**Exit criteria.** `make -C web-apps/audit-gui build test typecheck` green;
container serves the app behind the same-origin proxy.

**Performance impact.** Bundle size recorded; ECharts loaded on demand.

### AG6 — Market canvas, story drawer, raw evidence

**Purpose.** The R0 user experience: one symbol, one session.

**Covers:** design §9.4 (canvas, Analyse without tabs beyond events &
checks), §9.3 drawer (story, checks, raw evidence), §9.9.
**Depends on:** AG3, AG4, AG5.

**Test-first workstep.** Component tests against recorded API fixtures:

- clicking a lifeline opens the order story and its raw lines;
- brushing sets the interval in the URL;
- masked heatmap areas are hatched and carry a tooltip with the reason;
- the end-reason markers have text equivalents;
- keyboard navigation moves between marks;
- Back/Forward restores drawer and interval.

**Implementation worksteps.** ECharts heatmap and custom-series lifelines;
trades layer; phase/halt/gap bands; flow strip; URL-addressable drawer with
Story, Checks and Raw evidence tabs; no red/green-only encoding.

**Exit criteria.** The AU-0 acceptance checks (design §11) pass end to end in
the browser on the base world.

**Performance impact.** Canvas rendering; at most one heatmap and one
lifeline request per interval change, debounced.

### AG7 — R0 acceptance, help text and holistic review

**Purpose.** Prove the slice and fix the contracts before generalising.

**Covers:** design §11 AU-0. **Depends on:** AG6.

**Worksteps.** Run the AU-0 acceptance list; write in-app help for the
canvas and drawer; review AG0–AG6 for contract drift against the design and
record findings in section 8; update the design where the code is right.

**Exit criteria.** AU-0 acceptance met; no open P1 findings.

## 5. Work packages — R1

### AG8 — Full source catalogue

**Covers:** design AU-1, §7.2, §9.7 inventory. **Depends on:** AG7.

**Test-first workstep.** Using the AG0 variants: legacy lines without
envelopes, rotated day parts, zstd archives, retired days (tombstones),
missing files, a torn trailing line, run resets with reused IDs, and a
retained file mutated after snapshot. Each yields its exact state and reason;
a run reset never joins stories across runs; reads never modify sources.

**Implementation worksteps.** Extend `snapshot.py` to the full inventory;
add the manifest verification result (chain/content and anchoring as
separate fields); per-run extents and ordering mode (`eseq` or legacy).

**Exit criteria.** Design §11.2 scenarios 4 and 5 pass.

**Performance impact.** Verification is O(retained bytes); it moves to the
`verify` job in AG9.

### AG9 — Worker process, job store and job API

**Covers:** design AU-2, §7.3, §8 `/jobs`, `/results`. **Depends on:** AG8, D1.

**Test-first workstep.**

- `POST /jobs` with each R1 kind returns 202. Identical requests are
  de-duplicated, and unknown kinds or options return 400 `VALIDATION` (AGF4).
- Cancelling and timing out both leave no partial generation.
- Killing the worker marks its job `failed`, with a reason, after restart.
- Scratch directories are removed on success, failure and cancel.
- A read during a rebuild stays on the old generation.
- Progress is `null` until the total is known.

**Implementation worksteps.**

1. `audit/service/jobs.py`: SQLite job store (application-owned) with
   states `queued/running/succeeded/failed/cancelled/unavailable`, stage,
   progress, heartbeat.
2. `audit/service/worker.py`: separate process, one expensive job at a
   time, resource/time/disk limits, atomic publication of read-model
   generations.
3. Job kinds `prepare` (builds the snapshot read models, replacing AG2's
   in-process cache), `verify`, `forensics_import`.
4. Routes `/jobs`, `/jobs/{id}`, `/jobs/{id}/cancel`, `/results/{id}`.

**Exit criteria.** Design §11.2 scenarios 8 and 10 pass; the API process
never runs reconstruction.

**Performance impact.** Job acknowledgement ≤ 1 s; heartbeat ≤ 2 s; measured.

### AG10 — Typed filter grammar, cursors, counts, bounds, `reproduce`

**Covers:** design §8.1. **Depends on:** AG8.

**Test-first workstep.**

- Grammar: valid filters parse to typed chips. Unknown fields return 400 `VALIDATION`
  with suggestions. Values reach SQL only as bound parameters, which a
  test proves with an injection attempt.
- Cursors: a cursor is stable across pages and rejected for a different
  snapshot or filter.
- Counts and IDs: counts are labelled `exact` or `lower_bound`, and an
  ambiguous ID prefix returns a selection list.
- `reproduce`: every route's `reproduce` block, re-issued, returns the
  same page. Where a CLI command line is given, running it yields the same
  IDs.

**Implementation worksteps.** `audit/service/filters.py` (grammar, field
registry shared with `/analyze`); cursor codec; `reproduce` builder.

**Exit criteria.** Grammar documented in the REST chapter and in-app help.

### AG11 — Integrity & Coverage workspace

**Covers:** design §9.7, §2.2. **Depends on:** AG9, AG10.

**Test-first workstep.** API and UI tests show the four kinds of confidence
separately. A failed check is never summarised as "verified". An
engine-wide gap with unknown topics marks all dependent capabilities as
affected. Re-run eligibility names the earliest missing prerequisite. A new
generation does not change an open view.

**Implementation worksteps.** `/snapshots/{id}` extensions; gap map; clock
warnings; config/engine-build coverage; stale-generation action.

**Exit criteria.** Design journey 10.4 up to "request re-run" works.

### AG12 — Explorer, causal graph and Pivot

**Covers:** design §9.3, §8 (`/episodes`, `/graph`, `/analyze`).
**Depends on:** AG10.

**Test-first workstep.**

- Episodes: the list uses the existing episode kinds, and the Raw toggle
  keeps the scope.
- Graph: the default depth is 1 and the maximum is 3 levels and 200 nodes,
  with omitted-node counts. Recorded and inferred links are labelled
  differently, and "recorded links only" hides heuristics.
- Pivot: "owner-cancel rate by gateway × phase" on the base world equals
  the expectation table, and every cell drills to its rows.
- Unknown topics and enums are highlighted, not dropped.

**Implementation worksteps.** Episode and graph adapters over the replay
index; `/analyze` with enumerated measures/dimensions using the AG14 metric
registry (stub measures added here, completed in AG14); Explorer UI with
Episodes/Raw/Pivot tabs and the full drawer (adds Causality and Market
context tabs).

**Exit criteria.** Design §11.2 scenario 3 passes in the UI.

### AG13 — Evidence basket, deep links and Findings workspace

**Covers:** design §9.1 (basket), §9.6, §9.8 (deep links). **Depends on:** AG12.

**Test-first workstep.** Pinning items from every workspace keeps their
snapshot and generation; items from another snapshot are flagged; a deep
link restores snapshot, scope, cursor, drawer and basket; Findings shows the
four lanes with the behavioural lane marked "not available in this release";
the evidence card shows claim, "does not establish", counter-explanations,
raw sources.

**Implementation worksteps.** Basket store (URL + browser storage);
Findings workspace for existing lanes; evidence card component (reused by
R2).

### AG14 — Descriptive aggregates

**Covers:** design §3.1–§3.2, §8 (`/summary`, `/participants`, `/symbols`).
**Depends on:** AG10.

**Test-first workstep.** On the base world, against the expectation tables:

- Execution counting: one venue execution per trade, regardless of fills
  and drop copies.
- Cancellations: owner, system (by reason) and quote-replacement
  cancellations are counted separately.
- Ratios:
  - The cancelled-order rate uses an entry cohort, with censored orders
    shown.
  - A message-to-trade ratio with zero executions is `null` with its
    numerator shown.
  - The fill ratio follows the declared amendment policy.
- Lifetime and units: lifetimes are right-censored, and there are no
  cross-symbol share sums.
- Every metric has a definition in its API metadata.

**Implementation worksteps.** `audit/service/metrics.py` with a versioned
metric registry (definition text, formula, unit, denominator), materialised
by the `prepare` job; routes.

**Exit criteria.** Design §11.2 scenarios 1, 2 and 6 pass.

**Performance impact.** Aggregates built once per generation; queries are
indexed lookups.

### AG15 — Market-quality read model

**Covers:** design §3.1 (market quality), §3.2 (time weighting), §3.3
(formulas). **Depends on:** AG3, AG14.

**Test-first workstep.**

- Spreads are time-weighted, not event-weighted. A test with one long and
  many short quote intervals fails if they are averaged per event.
- Effective spread, realized spread and price impact follow the design
  §3.3 formulas, using the taker's side and the last eligible `mid(t-)`.
- Trades with no eligible mid are excluded and counted.
- Gap, halt and one-sided intervals are excluded, and the excluded
  duration is reported.
- Auction prints are not benchmarked against the continuous market.

**Implementation worksteps.** `/market/{symbol}/quality`; horizons as
enumerated options.

**Exit criteria.** Design §11.2 scenario 11 passes.

### AG16 — Simulator context adapter

**Covers:** design §6 (simulator context), §8 `/context`. **Depends on:** AG8, D5.

**Test-first workstep.** With `sim_context`:

- News and value jumps are returned with provenance.
- The clock offset is measured and reported. Pre-publication analyses are
  disabled when the offset exceeds the window, which is design §11.2
  scenario 12.
- A world without the database returns "not available for this snapshot".
- Preset labels appear only when a mapping exists.
- Non-ADMIN keys are refused.

**Implementation worksteps.** Read-only helper for `value_jumps`, next to
`market_sim.news_history.read_news_events` (reuse it, do not copy SQL);
pinned into the descriptor; `/context`.

### AG17 — Counterparty `/flows` and the `/frames` frame service

**Covers:** design §8 (`/flows`, `/frames`), §9.11.1. **Depends on:** AG14.

**Test-first workstep.**

- Flows: `/flows` totals equal the expectation table. Each trade counts
  once, seller → buyer (design §11.2 scenario 14), and pair shares of both
  sides are included.
- Frames: `/frames` returns one frame per canonical event with source
  badge, gap/freeze markers and skipped spans. More than 2,000 frames are
  bucketed and flagged, and the frame list equals the static event table.

**Implementation worksteps.** Flow read model per bucket; frame service
with pluggable illustration kinds (`flow_ring`, `sankey`, `news_absorption`
here; AG22 adds the rest).

### AG18 — Overview, Participants, Market Analyse tabs, compare mode

**Covers:** design §9.2, §9.4.1, §9.5, §9.1 (compare). **Depends on:** AG13–AG16.

**Test-first workstep.** UI tests:

- Overview: tiles state their scope and counting basis. Behavioural tiles
  are absent before a completed scan. A brush on the activity strip opens
  Market. "What changed?" shows its unavailable state.
- Participants: the profile tabs show definitions and sample counts. The
  outcome funnel's numbers equal `/participants`. The inventory path is
  labelled "net traded in window".
- Market Analyse: the Quality, Participants, Levels and Events & checks
  tabs work. Patterns shows its R2 unavailable state.
- Compare mode: aligns two gateways on shared axes and shows coverage
  differences first.
- Clearing link: the link to clearing keeps gateway, symbol and date.

**Implementation worksteps.** Workspaces and charts per design §9.10 (no
gauges, radar or dual axes).

**Exit criteria.** Design journeys 10.2 (without Replay) and 10.3 (without
R2) work.

### AG19 — Illustration player and first illustrations

**Covers:** design §9.11 (rules, flow ring, Sankey, news absorption).
**Depends on:** AG17, AG18.

**Test-first workstep.**

- Player controls: play, pause, step and speed are tied to the shared
  cursor.
- Gaps and compression: a gap freezes the frame with a "no data" overlay,
  and the time-compression label lists skipped spans.
- Accessibility: `prefers-reduced-motion` and keyboard-only users get the
  static chart and table by default.
- Source badges are always visible.
- Flow ring: its per-pair totals equal the counterparty matrix, and the R1
  ring has no cycle highlighting.

**Implementation worksteps.** Shared `IllustrationPlayer` component;
ECharts `lines` effect for the ring; Sankey with a sliding window; news
absorption overlay.

### AG20 — Re-run and queue jobs

**Covers:** design §9.4.2 (Reproduced, Queue explanation), §7.3. **Depends on:** AG9.

**Test-first workstep.**

- Results: an eligible fixture re-runs with zero differences. A known
  queue question returns priority order and quantity ahead that match
  explicit price-time rules.
- Refusals: missing initial history, config or a gap makes the job
  `unavailable` with its reason.
- Divergence: a planted divergence invalidates all later queue results.
- Isolation: no production socket or state path is touched, which the
  test checks with a patched environment.
- Cleanup: scratch is removed in every outcome.

**Implementation worksteps.** Job kinds `rerun` and `queue` over
`audit.replay.rerun.rerun` and `audit.replay.queue` (`OrderQueue`,
`LevelQueue`) in the worker; structured result adapters with first
divergence and version info; anonymised queue labels for extracts.

**Exit criteria.** Design §11.2 scenario 9 passes.

### AG21 — Market Replay mode

**Covers:** design §9.4.2. **Depends on:** AG6, AG13, AG20.

**Test-first workstep.**

- Stepping and seeking: step by event, episode, trade, phase or finding.
  Seeking by ID works. Keyboard-only stepping works.
- Book at cursor: shows the last observation and its age.
- Mode labels: the Recorded, Reproduced and Queue modes stay labelled. A
  diverged re-run shows a banner, never a success-shaped pane.
- Seeking: reverse seek uses cached checkpoints or replays from a valid
  point, with progress and cancel.
- Idle skips: skipped idle periods are labelled.

**Implementation worksteps.** Transport bar; ladder pane; event timeline
pane; re-run/queue request flow through `/jobs`.

**Exit criteria.** Design journey 10.1 works end to end.

### AG22 — Replay illustrations

**Covers:** design §9.11.2 (queue ladder, layering, domino, momentum,
corridor, auction curves, SMP collision, swimlane), §9.11.3.
**Depends on:** AG19, AG21.

**Test-first workstep.** For each illustration:

- Its frame list equals its static table.
- A gap freezes the frame.
- Its source rules hold:
  - Queue ladder: per-order blocks only with an eligible re-run. Otherwise
    it shows level bars and "not determinable".
  - Domino chain: dashed heuristic links.
  - Auction curves: fall back to the indicative price when the inputs are
    missing.
  - Swimlane: never computes latency across clocks.
  - Corridor: shows thresholds from recorded configuration.

**Implementation worksteps.** Frame kinds in `/frames`; the Illustrate
layer toggle in Replay mode; the swimlane in the Explorer drawer.

### AG23 — Exports

**Covers:** design §9.8 (evidence bundle, CSV, notebook export), §8.1
redaction. **Depends on:** AG9, AG13.

**Test-first workstep.**

- Bundle reproducibility: an evidence bundle from the basket reproduces
  its results from the pinned descriptor. Its hash inventory verifies, and
  it lists redactions and truncations.
- Parquet export: reloads in pandas with the documented schema, units and
  tick scales.
- CSV safety: CSV escapes formula-leading cells.
- Credentials: none appear in exports or URLs.
- Authorization: non-ADMIN download is refused.
- Snapshot expiry: an expired snapshot gives an explicit unavailable
  result.

**Implementation worksteps.** `export` job (bundle, NDJSON, CSV; Parquet
via `pyarrow` per D8, with `poetry lock` and the dependency documented);
redaction rules shared with AG24. Without `pyarrow`, Parquet is reported as
an unavailable capability, not a failed job.

### AG24 — Debrief reports, teaching clips, saved views

**Covers:** design §9.8 (debrief), §9.11.3 (clips), §9.1 (saved views),
journey 10.5. **Depends on:** AG18, AG19, AG23, D4.

**Test-first workstep.**

- Session report: the `debrief` job produces the session report with
  notable episodes chosen by the documented rules.
- Per-gateway page redaction: the page pseudonymises other gateways with
  stable per-report aliases. It omits reserve data and other gateways' raw
  records, and includes the true value only when enabled for a finished
  session.
- Clips: clips carry the snapshot ID and badge and follow the same
  redaction.
- Saved views: saved views round-trip.

**Implementation worksteps.** Report templates (Markdown/HTML); clip
renderer (frame strip SVG; WebM optional); saved-view store in browser
storage.

### AG25 — R1 hardening

**Covers:** design §11.1, §11.2, AU-6 acceptance. **Depends on:** AG11,
AG22, AG24, D2.

**Worksteps.**

1. Generate the reference session (D2) and record cold and warm timings,
   preparation and job throughput, and worker memory against design §11.1.
   Fix the read model or narrow the documented scope if targets fail.
2. Accessibility pass (axe, keyboard, reduced motion, colour) on every
   workspace.
3. Deployment docs (`web-apps/audit-gui/README.md`, compose,
   `deployment/`), operator guide section, REST chapter, in-app help with
   Training Guide links, `make openapi`.
4. Run all R1 journeys (design §10.1–10.6, without R2 steps) and every
   design §11.2 scenario.
5. Holistic review of AG8–AG24; record findings in section 8; update the
   design where code is right.

**Exit criteria.** R1 release checklist (section 7) complete.

## 6. Work packages — R2

### AG26 — Detector framework

**Covers:** design §4.3, §8 `scan`. **Depends on:** AG25.

**Test-first workstep.** A trivial test detector proves the framework:

- Declaration: it declares ID/version, rule text, eligibility, formulas,
  thresholds, windows, minimum samples, clock basis and gap policy.
- Result states: results carry all six states. "No candidates" appears
  only for `completed` and eligible.
- Baselines: baselines use only earlier eligible windows, and a future
  baseline is rejected.
- Grouping: grouping is deterministic.
- Comparisons: the number of comparisons is reported.
- Scope: a scan over a scope with a gap excludes the gap and says so.

**Implementation worksteps.** `audit/service/detectors/` (base class,
profile loader, baseline store, grouping), `scan` job, results in the
derivative store.

### AG27 — Scenario bots and labelled corpus

**Covers:** design §4.4. **Depends on:** AG26, D7.

**Test-first workstep.**

- Guard: a bot refuses to start without the simulation marker.
- Scenario sessions: each scenario produces a recorded session and a
  label manifest whose episode windows contain the intended pattern.
- Look-alikes: each benign look-alike (MM repricing, halt cancels,
  thin-book news reaction, IOC sweep) is produced and labelled benign.

**Implementation worksteps.** Scenario bots per design §4.2 pattern in the
D7 location; corpus generator script producing pinned scenario snapshots;
labels stored with the snapshots only.

### AG28 — Detectors A

Layering/spoofing-like, high-rate churn, repeated paired round trips,
circular trading ring (bounded cycle search), same-gateway self-trade/SMP
cluster.

**Depends on:** AG26, AG27, D3.

**Test-first workstep per detector.** It fires on its labelled scenario and
not on the benign look-alikes. Its evidence card has the declared inputs and
counter-explanations. Precision and recall on the corpus are recorded. For
the circular ring, the labelled three-gateway ring is found, and an
MM-dominated benign session does not escalate.

### AG29 — Detectors B

Price run and reversal, momentum ignition, stop-trigger hunting, iceberg
pinging, breaker/collar gaming, auction indicative steering, close/open
window influence.

**Depends on:** AG26, AG27, D3. Same test-first structure as AG28; stop and
iceberg detectors additionally prove they use only recorded trigger/refill
links and mark privileged inputs.

### AG30 — Detectors C

Liquidity withdrawal before stress, preferential counterparty concentration,
repeated adverse-selection asymmetry, pre-publication positioning (news and
value need AG16; index/corporate-action events from the audit trail),
cross-symbol lead/lag (exploratory, multiple-comparison guarded).

**Depends on:** AG16, AG26, AG27, D3. Same test-first structure.

### AG31 — Review state

**Covers:** design §4.3 dispositions, §9.8 cases. **Depends on:** AG25.

**Test-first workstep.**

- Dispositions: the five states change with reviewer, time and reason.
  Superseded dispositions are kept. "Explained" changes no thresholds and
  deletes nothing.
- Cases: hold basket items and linked snapshots.
- Auditing and authorization: every change is audited, and non-ADMIN
  writes are refused.
- Storage: nothing is written to audit files or replay indexes.

**Implementation worksteps.** Review-state store in the application DB;
narrowly scoped mutation routes; Investigations workspace extensions.

### AG32 — Behavioural lane UI, threshold workbench, cycle overlay

**Covers:** design §9.6, §4.4 workbench, §9.11.2 ring (cycle highlighting).
**Depends on:** AG28, AG31.

**Test-first workstep.**

- Behavioural lane: shows scan state, rule and profile versions, and
  per-rule strength separately from severity.
- Threshold workbench: a sweep creates new profile versions and never
  rewrites old results. It shows candidate counts and labelled hit/miss
  counts side by side.
- Flow ring: highlights cycles only from completed detector results.
- Market canvas: the Patterns tab shows rule-by-rule candidates.

**Implementation worksteps.** `threshold_sweep` job; Findings behavioural
lane and workbench UI; ring overlay; disposition actions on evidence cards.

### AG33 — R2 hardening and holistic review

**Depends on:** AG28–AG32.

**Worksteps.** Precision/recall report per detector and look-alike at the
shipped profiles (published with the release); design §11.2 scenario 7;
journeys 10.2 and 10.3 including R2 steps; performance of a full scan on the
reference session; documentation; holistic review of AG26–AG32.

## 7. Release checklists

**R0 (after AG7):** AU-0 acceptance; role matrix green; OpenAPI committed;
no source writes; findings recorded.

**R1 (after AG25):**

- Every design §11.2 scenario has a passing test, and its name is listed
  here. ☑ (AG25)
  1. `test_api_gateway_audit_aggregates.py::test_one_venue_execution_per_trade`, `::test_a_replayed_trade_record_is_reported_not_counted_twice`
  2. `test_api_gateway_audit_aggregates.py::test_each_symbol_keeps_its_own_scale`, `::test_no_quantity_is_summed_across_symbols`; `test_api_gateway_audit_market.py::test_heatmap_levels_keep_integer_ticks_and_the_recorded_scale`
  3. `test_api_gateway_audit_explorer.py::test_a_narrow_window_shows_censoring_not_a_violation`; `explorer.test.tsx` (censoring shown as context)
  4. `test_audit_service_catalogue.py::test_a_run_reset_never_joins_stories`
  5. `test_audit_service_catalogue.py::test_a_healthy_manifest_is_checked_but_unanchored`, `::test_the_four_manifest_states_are_distinct`
  6. `test_api_gateway_audit_aggregates.py::test_owner_system_and_quote_replacement_cancels_are_separate`
  7. `test_api_gateway_audit_scenarios.py::test_scenario_7_the_behaviour_lane_is_never_an_empty_success`; `a11y.test.tsx` "the behaviour lane says it is unavailable, in words"
  8. `test_audit_service_worker.py::test_a_read_during_a_rebuild_stays_on_its_generation`; `test_api_gateway_audit_exports.py::test_an_expired_generation_is_unavailable`; `test_api_gateway_audit.py::test_a_cursor_belongs_to_its_snapshot_and_filters`
  9. `test_api_gateway_audit_rerun.py::test_a_divergence_invalidates_every_later_queue_result`; `replay.test.tsx` "a re-run that diverged shows a banner, never an agreement", "a failed queue job shows its reason and no reading"
  10. `test_audit_service_worker.py::test_cancelling_a_running_prepare_publishes_nothing`, `::test_a_failed_rebuild_keeps_the_last_generation_and_a_retry_is_clean`, `::test_killing_the_worker_fails_its_job_with_a_reason`
  11. `test_api_gateway_audit_market.py::test_the_halt_is_masked_and_keeps_its_observed_book`, `::test_a_gap_is_masked_and_never_interpolated`; `test_api_gateway_audit_quality.py::test_a_gap_and_a_halt_are_excluded_and_their_time_reported`
  12. `test_api_gateway_audit_context.py::test_pre_publication_analysis_is_disabled_without_a_measured_offset`, `::test_an_offset_wider_than_the_window_disables_the_analysis`
  13. `test_api_gateway_audit_scenarios.py::test_scenario_13_no_labelled_session_and_no_illustrative_frame` (R1 has no labelled sessions; the chip itself is R2's, AG27)
  14. `test_api_gateway_audit_flows.py::test_flows_are_the_executions_seller_to_buyer`, `::test_the_ring_and_the_flows_agree_on_every_pair`
- Performance measurements are recorded against design §11.1. ☑
  `EduMatcher-Audit-GUI-Benchmark.md`; worker memory is **not met**
  (AGF126) and the supported scope is narrowed in the operator guide.
- Accessibility pass complete. ☑ `a11y.test.tsx` (AGF130).
- Deployment, operator and REST docs updated; `make openapi-check` green. ☑
- Every journey in design §10.1–10.6, without R2 steps, works with keyboard
  only. ☑ `test_audit_gui_e2e.py::test_the_r1_journeys_work_from_the_keyboard_alone` (AGF131).
- No capability shows an empty success when it is unavailable. ☑ (scenario 7)

**R2 (after AG33):**

- A precision/recall report is published for every shipped detector and
  profile. ☑ Operator guide, "Behavioural detectors: what they find"
  (`095-behavioural-detectors.md`): every detector and every look-alike at
  `classroom-r2` 1, and the real slice (AG33).
- Scenario bots are proven refused outside simulations. ☑
  `test_sim_scenarios.py::test_a_run_refuses_a_configuration_without_the_marker`.
- Disposition history is audited. ☑ `test_api_gateway_audit_review.py::test_every_change_is_in_the_review_log`
  and `test_dispositions_change_with_reviewer_time_and_reason_and_are_kept`; a case's log holds its items'
  dispositions (`test_audit_behaviour_lane.py::test_a_cases_log_holds_the_dispositions_of_its_items`).
- "No suspicious activity" appears only after a completed, eligible scan. ☑
  The GUI never says it: a completed rule without a candidate says "none"
  and names its scope and exclusions; a scan with no completed rule has no
  count (`NO_COMPLETED_DETECTOR`). `test_audit_behaviour_lane.py::test_a_scan_whose_rules_all_failed_to_run_has_no_count_never_zero`,
  `behaviour.test.tsx` "scenario 7" (two tests).
- Journeys 10.2 and 10.3 with their R2 steps work in a real browser. ☑
  `test_audit_gui_e2e.py::test_journey_10_2_a_strange_price_spike_with_its_r2_steps`
  and `test_journey_10_3_two_gateways_keep_trading_with_its_r2_steps`.

## 8. Findings

Record findings here as WPs are worked: ID, WP, severity (P1–P3), summary,
resolution. Holistic reviews (AG7, AG25, AG33) add a subsection each.

| ID | WP | Sev. | Finding | Resolution |
|---|---|---|---|---|
| AGF1 | AG0 | P3 | The engine publishes no `session.state` at startup; the phase it starts in is only on its STARTUP `system.book_checkpoint.<symbol>` (`phase`). A phase band (AG3/AG6, design §9.4) built from `session.state` alone has no phase before the first transition. | Recorded, with a world test pinning the STARTUP checkpoint phase. AG3 takes the initial phase from the checkpoint, and shows "unknown" where neither exists. |
| AGF3 | AG1 | P3 | Creating a snapshot parses every record (through `iter_entries`) at about 91,000 records/s: a 52 MB, 92,000-record trail takes 1.0 s to pin and 0.85 s to read. The 10-million-event reference session (design §11.1) would take about 110 s per snapshot. | Acceptable for R0 (synchronous, one session). AG9 moves it into the `prepare` job; AG25 measures it against §11.1 and may switch the scan to `rawlines` (unparsed skipping). |
| AGF4 | AG2 | P3 | Design §8.1 and this plan say an invalid filter is `422`; the gateway answers every malformed parameter, body or cursor with `400 VALIDATION` (its error registry and the REST chapter's contract). | Code is right: the audit routes use `400 VALIDATION` with `field`. AG10's grammar errors follow it; design §8.1 corrected. |
| AGF5 | AG2 | P2 | The first read of a snapshot runs the replay pipeline and builds the episode index at about 6,400 records/s (2.9 s for 18,450 records; pages afterwards about 1 ms). The 10-million-event reference (§11.1) would take about 26 minutes in a request. | Resolved in AG9: the reconstruction runs only in the worker's `prepare` job; the API reads published generations (a test poisons the pipeline in the API process). AG25 measures it against §11.1. |
| AGF6 | AG2 | P3 | `Episode.run_seq` is read from payloads and is unset for most orders, so it cannot keep stories apart across a run reset. The replay's own run is each fact's `publisher_run` (0-based restart epoch). | `/stories` selects and filters by the episodes' `publisher_run`, exposed as `run` (and `run_id`), the same number `/events` reports. An id seen in two runs is `409 AMBIGUOUS_RUN` until `run_id` names one. |
| AGF7 | AG3 | P3 | `depth.<symbol>` carries only aggregate depth within a tolerance (`bid_depth`, `ask_depth`), no price levels. And the base world's opening uncross published no `book.<symbol>`: the last observation of each symbol before continuous trading is its crossed auction book (BBB's for 29 s). | The heatmap reads `book.*` only. An observation ends at the next one, a phase change, an uncross of its symbol (`auction.result`, so a reopen uncross without a phase change is covered too), an `ESEQ_GAP` or the end of its run; tests pin the opening and a reopen. Whether the engine should publish the book after an uncross is not decided here. |
| AGF8 | AG3 | P3 | The receipt clock (the only one on every record) has millisecond resolution, and one command's effects share a stamp: two fills in one command are one lifeline segment (base world `stop_bid`), and a mask can start where an observation does. | Recorded. Lifelines and heatmap say `clock: "receipt"`; changes at one instant collapse into one segment, which shows the state they reached. |
| AGF9 | AG3 | P3 | Three lifeline inputs are not on the order's own records: iceberg refills appear only on `engine.trace` (published before the fill they follow); a quote leg's price and size are only on the causing `quote.new` (`quote.ack` names the legs); an order restored by a restart has no admission in its new run. | Iceberg slices follow the engine's documented rule (a fill uses the slice; the next shows when it is gone), not the trace. Quote legs are joined by `causation_id`, so an unenveloped trail has no quote lifelines. Orders with events but no admission in their run are counted (`without_admission`), not drawn. |
| AGF10 | AG3 | P3 | Building the market model runs at about 123,000 records/s (8.1 s for a generated 1-million-record session, after the replay's own 36 s normalise and order pass); a whole-session heatmap or lifeline query on it takes about 1.5 s, a 60 s window about 0.3 s. | Acceptable for R0 (built once per cached session). AG9 builds it in the worker with the session (AGF5); AG25 measures against §11.1. |
| AGF11 | AG4 | P2 | `findings.json` recorded only `data_dir` (a host path) and the trade cut: nothing in it could show which trail, or which bytes of it, the checks read, so "a report whose inputs do not match the snapshot" could not be detected; nor did it name each check's data scope. | `pm-sim-forensics` now writes `inputs` (every audit file and store read: name, kind, size, SHA-256) and each check's `needs` (additive; its own test). The adapter compares the audit inputs with the snapshot's pinned files. A report without `inputs` is `REPORT_UNREADABLE` (no legacy path). |
| AGF12 | AG4 | P3 | The report has no configured location. `pm-sim-forensics --out` defaults to `forensics/` beside the install's data dir whatever `--data` is, so for any other collection the operator must pass `--out <collection>/../forensics`; two collections with one parent share that place. | R0 convention: a collection's report is `forensics/findings.json` beside it (no path in any request). A report of the neighbouring collection is caught as `DIFFERENT_INPUTS`. A per-collection key, if wanted, belongs to AG8's source catalogue. |
| AGF13 | AG5 | P3 | The evidence banner must show the manifest as "checked, unanchored", "failed" or "no manifest", but no route reported the manifest: AG1 left manifest verification to AG8. | The snapshot descriptor gained `manifest` (`absent`/`verified`/`failed`, entries, head hash, `anchored: false`, problems), verified with `audit.manifest.verify` when pinned; the head is part of the snapshot id. AG8 adds the full source catalogue (retired and missing states, anchoring). |
| AGF14 | AG5 | P3 | The banner's gap count reads `/findings?code=ESEQ_GAP`, so the first view of a snapshot builds its whole replay session (AGF5): seconds for a class session, minutes at the 10-million-event reference. | Acceptable for R0: the banner says "counting…" meanwhile and an error is never a zero. AG9's `prepare` job builds the session before the first view. |
| AGF15 | AG6 | P3 | Design §2 and §7.1 said the GUIs already chart with ECharts; they use Recharts (SVG), and no GUI had ECharts. | Kept ECharts by decision: it is the project's chart library going forward (pm-trader's OHLC chart is to be rewritten with it), and the canvas, custom series and brush fit dense heatmaps and up to 5,000 lifeline segments. Loaded on demand (one tree-shaken chunk). Design text corrected. |
| AGF16 | AG6 | P3 | The Market canvas needed two things no route gave: the snapshot's symbols, and trades in a window (`/events` has no time filter). | The descriptor gained `symbols` (`{symbol, tick_decimals}`, from the pass that already found the priced symbols). Trades come from `/events?topic=trade.executed&symbol=` (at most 5 pages of 1,000; the layer says when it is cut) and are clipped to the window in the browser. AG10's typed filters and AG17's `/flows` replace this. |
| AGF17 | AG7 | P2 | The Market page asks for the heatmap and the lifelines at once; on a cold session both requests built the `MarketModel` in parallel (8 s each on a 1-million-record session). | Fixed: the lazy build is locked, so the second request waits for the first; a test runs both in threads and counts one build. |
| AGF18 | AG7 | P2 | A click on a lifeline on the canvas did nothing in the browser: with the brush armed as the cursor, ECharts fires neither series nor canvas click events (the jsdom tests stub ECharts and could not see it). | Fixed: the chart listens for the container's DOM click, converts it to time and price, and `pickLifeline` takes the nearest segment or end glyph within 6 px (tested); the AU-0 browser journey now clicks the GTC bid's bar on the real canvas. |
| AGF19 | AG7 | P2 | The font-size setting zooms `#root` with CSS `zoom` (×1.25 by default); ECharts' pointer mapping does not undo it, so a brush landed about 9 s off on the base world, and click coordinates were wrong. | Fixed: the canvas wrapper is counter-zoomed to 1 (a fixed 420 px instrument at every font size); the browser journey checks a 30-50 % brush lands within 1 %. |
| AGF20 | AG7 | P3 | ECharts' aria component rewrote the canvas element's `aria-label` with a generated description. | Fixed: the label is on a wrapper, the canvas is `aria-hidden`, the aria component is not loaded; the legend, masks list and lifeline list are the accessible equivalent. |
| AGF21 | AG7 | P3 | Every zoom replaced the lifeline list with a loading skeleton, losing its keyboard position (design §9.9: lists keep their position); a shrinking list could also leave no row tabbable. | Fixed: a new interval keeps the previous picture of the same symbol (never another symbol's) with an "Updating…" status; the active row is clamped. Tests for both, and for a symbol switch. |
| AGF22 | AG7 | P3 | A hand-edited `run=abc` in the URL became `run_id=NaN`, which the API refuses. | Fixed: only a number is sent (tested). |
| AGF23 | AG7 | P3 | Design §9.1 asks the top bar for indexed-through *and snapshot time*; it showed only how far the records reach. | Fixed: "pinned <time>" beside it (tested). |
| AGF24 | AG7 | P3 | Seventeen documentation pages that list the web GUIs did not name the Audit GUI (8097); the reference manual's ports table also lacked the Clearing GUI. | Fixed: every list names both; `tests/test_docs_gui_lists.py` now fails a GUI list or port range that stops before 8097. New operator guide chapter `090-audit-gui.md`. |
| AGF25 | AG7 | P3 | Design §8.1's response metadata is not in R0: no `reproduce` block, no index generation or `as_of`, no exact/lower-bound count qualifier beyond `has_more`. | Mostly resolved: AG9 added `generation`, AG10 `reproduce`, `filter` and `total` (`exact`/`lower_bound`). Still open: `as_of` and the effective/context scope of design §8.1, for AG18 with the scope chips. |
| AGF26 | AG7 | P3 | Design §9.1's top bar also has a run selector, the venue timezone and filter chips; R0 shows every run (each lifeline names its run) and UTC. | Filter chips done in AG10 (Market lifelines). Time controls and the venue timezone are not in AG10's definition (this row said they were): open for AG18 with scope chips and run selection. |
| AGF27 | AG8 | P3 | `audit.manifest.verify` reported every problem as a message only; chain and content results could be told apart only by parsing its English. | `Problem` gained `kind` (`chain`, `content`), set where `verify` knows which check failed (additive; `pm-audit-cli verify` prints the message as before; tested). The descriptor reports `chain_ok` and `content_ok` from it. |
| AGF28 | AG8 | P3 | AG1's descriptor listed a run only at a `system.startup`, so a trail beginning mid-run had no run, while the replay (and `/events`) numbers that run 0. | Runs follow the replay's rule: a run begins at the first record and at each later startup with `seq` 1, with `started_ts` null when there is no startup; a test holds the catalogue's per-run record counts to `/events`' `run` values. |
| AGF29 | AG9 | P2 | Pinning stays synchronous: `POST /snapshots` hashes every file, copies the active file and verifies the manifest (archives decompressed) in the request, O(retained bytes): about 1 s per 50 MB. Design §7.3 says not to verify archives in a request handler. | Open for AG25: measured against §11.1 on the reference session; if over target, pinning becomes the first stage of `prepare` (the GUI already follows a job after pinning). |
| AGF30 | AG9 | P3 | `forensics_import` cannot attach a report to an existing snapshot without changing what the snapshot is: the report's hash is part of the snapshot id (AG4). | `forensics_import` checks a report now beside the collection against the snapshot (match, statuses, the snapshot's own pinned hash) as a typed result; a report is attached by pinning the collection again. Recorded in the REST chapter. |
| AGF31 | AG9 | P3 | Reads come from the generation, not the sources, so a retained file changed after the pin would no longer be noticed by a read. | Every read checks the retained files by `stat`; a file whose size or mtime changed since it was last hashed is hashed again (`SOURCE_MISSING`/`SOURCE_CHANGED` as before). The full re-hash of everything is the `verify` job. |
| AGF32 | AG9 | P3 | A generation takes about five times the trail on disk (replay index about 3.5x, events 1.3x after zlib), and two are kept per snapshot; snapshots themselves are never expired. | Event rows are zlib-compressed (halved them). Snapshot and generation retention (design §7.2: explicit expiry, unavailable afterwards) is open for AG25. |
| AGF33 | AG10 | P2 | `/events?gateway=` never matched a trade: a `trade.executed` names its gateways as `buy_gateway_id`/`sell_gateway_id`, with `actor` and `gateway_id` empty, and the filter read only those two. A gateway's trades were missing from every R0 events query. | Fixed: `events.db` gains `event_gateways` (actor, `gateway_id`, buyer, seller), and `gateway:` matches any of them. A test checks every trading gateway's trade count against the world's `EXECUTIONS`. |
| AGF34 | AG10 | P3 | An ambiguous story prefix was `404 UNKNOWN_ENTITY`: the replay reader returns nothing for an ambiguous prefix, so it looked like an unknown id. | `409 AMBIGUOUS_ID` with `matches` (sorted, at most 20) and `more`, through a new bounded `reader.anchors_with_prefix`. `entity_id` in a story is now the id in full. |
| AGF35 | AG10 | P3 | No command line selects `/events`' page: `pm-audit-cli events` matches gateways by gateway id (no actor), and lists records in receipt order, not canonical order. Heatmap and lifelines have no CLI at all. `anomalies` can express a severity floor and episode kinds, but not lanes or codes, and it never lists forensics rows. | `cli` is null with `cli_reason` wherever the command would select something else. Stories have one (without `run_id`); findings have one for a severity floor and kinds over replay findings only. Both are proven by running the command. |
| AGF36 | AG10 | P3 | Design §8.1 says every response carries `reproduce`; AG10 puts it on the five snapshot reads (events, story, findings, heatmap, lifelines), not on collections, the descriptor or jobs. | Accepted: the descriptor's own URL is its reproduction, and jobs are not reads. Revisit if AG23's exports need it. |
| AGF37 | AG10 | P3 | A `reproduce` command line reads the collection as it is now, not the pinned copy: it agrees with the snapshot only while nothing has been appended since the pin. No `pm-audit-replay` option reads a snapshot. | Said in every block (`note`) and in both guides. A `--snapshot` reader for the CLIs would close it; not planned. |
| AGF38 | AG10 | P3 | A lifelines filter could test either the window-clipped lifeline (`end: censored` at a zoom edge) or the order itself. | It tests the order as it really was: its true end, lifetime and phase at admission. A zoom never changes which orders `end:filled` selects. Documented in the REST chapter, help and operator guide. |
| AGF39 | AG10 | P3 | The filter bar exists on Market's lifelines only. The design's "Copy as API/CLI" (§8.1) has no button yet. | Filter bars: Explorer (AG12) and Findings (AG13). Copy as API/CLI: done in AG25 (AGF132). |
| AGF40 | AG11 | P2 | The `rerun` and `queue` capabilities said available for trails the re-run refuses. They checked only the engine start and the configuration. `pm-audit-replay rerun` also refuses an engine-wide sequence jump (the `gap` world), a recorder restart that lost messages, and a trail without sequence sections (`legacy`: "the audit is empty"). | Fixed: eligibility applies the re-run's own five prerequisites at pin time (`audit/service/coverage.py`), and the capabilities give the earliest missing one's reason (new `NO_SEQUENCE`, `SEQUENCE_GAP`, `RECORDER_RESTART`). A parity test runs the real re-run on eight world variants and checks both the verdict and the refusal's prerequisite. |
| AGF41 | AG11 | P3 | `rawlines.lines` (the re-run's reader) silently skips records without a sequence section when others have one, so a mixed trail could be re-run with records missing. | Eligibility counts any such record as `sequenced: missing`, which is stricter than the re-run. The re-run itself is unchanged (outside this plan); worth a pm-audit-replay finding. |
| AGF42 | AG11 | P3 | Design §9.7: an engine-wide gap's topics are often unknown. A topic whose lost message was its last never speaks again, so nothing shows what was lost. | A gap's scope is known only when every lost message is accounted for by a later message on its topic whose own `seq` jumped across that gap and no other. Otherwise `topics: null` and the gap affects every capability that needs a whole trail. A known scope spares only `book` (when no book topic was lost). |
| AGF43 | AG11 | P3 | A changed or missing retained file made every read `503`, including the view that has to show it. | `/snapshots/{id}/coverage` reads only the descriptor and the generation, and reports the sources' state in `integrity.sources`. It answers `failed`, not `503`. |
| AGF44 | AG11 | P3 | Exit criterion "journey 10.4 up to request re-run": the journey's first steps (Findings, the three-way print/fill comparison, drop copies) need the Findings workspace (AG13) and Explorer (AG12). Requesting a re-run is AG20. | AG11 delivers the integrity leg: gap map and scope, Verify now, eligibility with the earliest missing prerequisite, and the request held back with that reason. The browser journey drives it with the real worker. Re-check the whole journey at AG13 and AG20. |
| AGF45 | AG11 | P3 | The descriptor gained `gaps` and `eligibility`. Snapshots pinned before AG11 under `data/audit-gui/` do not load (no compatibility code, by the plan's rule). | Delete `data/audit-gui/` after upgrading: it is derivative, and the next pin rebuilds it. Said in the done note; nothing is released yet. |
| AGF46 | AG11 | P3 | AG10's filter-bar Vitest submitted the input, not its form: jsdom threw an unhandled `FormData` error in every run (all tests still passed, Vitest reported 1 error). | Fixed: the test submits the form. Found during AG11. |
| AGF47 | AG11 | P3 | Integrity & Coverage's coverage query changed key when the URL gained its generation; the page unmounted for a moment and lost the job it was following (a flaky test showed it). | The query keeps the same snapshot's previous answer while the next loads (never another snapshot's). `useJob` no longer asks for a job before there is one. |
| AGF48 | AG12 | P3 | `UNKNOWN_ENUM` is raised only while pm-audit-replay narrates a line, never stored in its index, so the Explorer could not see it. The lexicon also reports a value of any field it does not gloss as unknown. | Records carry `flags` built at build time (`rows.flags`). `UNKNOWN_TOPIC` comes from the replay's finding; `UNKNOWN_ENUM` comes from the narration's own lexicon check, applied only to fields the lexicon glosses. Episodes carry their records' flags. A test injects both. |
| AGF49 | AG12 | P3 | Design §9.3: "recorded links only hides heuristics". The base world has no HEURISTIC link, but 30 CERTAIN ones, which the replay infers (same order id); no record states them. | "Recorded links only" follows `RECORDED` links alone, hiding every inferred confidence. Inferred links are labelled with their confidence and drawn in italics, not bold. |
| AGF50 | AG12 | P3 | The Pivot needs a population every cell can drill into. | Admitted orders: order episodes with a lifeline. That includes MM01's quote legs (every one has an order episode, 46 of 46) and excludes orders that never reached the book; it is stated in `measure.population`. The design's time-bucket dimension is not in the stub registry: AG14. |
| AGF51 | AG12 | P3 | No command line selects what `/episodes`, `/episodes/{id}`, `/graph` and `/analyze` return: `pm-audit-replay episodes` and `story` select by other rules. | `cli` is null with `cli_reason`. `/analyze`'s `reproduce.api` is the POST with its body. |
| AGF52 | AG12 | P3 | Design §9.3's drawer has Story, Causality, Market context, Checks and Raw evidence. Its actions (Follow counterparty, Show cause, Pin to basket, Copy as API/CLI, Export selection) are not in AG12. | The Explorer drawer has all five tabs; Story only for the six entity kinds the stories route tells. Market's order drawer gains Causality; its canvas is its market context. The actions: basket AG13, Copy as API/CLI AGF39, export AG23. |
| AGF53 | AG12 | P3 | The unfiltered episode list is mostly `orphan` episodes (168 of 252 in the base world: book observations and other records the replay ties to no entity). | Listed as the replay states them, never hidden; `kind:` narrows. Revisit a default at AG25 with a real session. |
| AGF54 | AG13 | P3 | Design §9.6 asks the card for each code's claim, what it does not establish and its counter-explanations. Nothing in the replay states them; its anomaly comments are prose. | `audit/service/claims.py`: one card per code (all 50 replay codes and `SIM_FORENSICS`), worded from the replay's definitions, with lane defaults for the limits and counters a code does not sharpen. A test fails when a code has a lane but no card. The snapshot's own gaps are added to a consistency card at read time. |
| AGF55 | AG13 | P2 | A deep link opened in a fresh session was lost: the login always went to `/overview`, dropping the linked path, filter, cursor, drawer, snapshot and basket. | Fixed: the shell sends the requested location to the login, which returns there after the key. The browser journey opens a link with a full load, logs in and gets the same card, snapshot and basket. |
| AGF56 | AG13 | P3 | Design §9.6 point 3 asks for ordered before/during/after events with a pinned chart and the counterparties. | The card lists the episode's own records in order, with the finding's line marked, and links to Explorer and to Market at ±5 s. A pinned chart and counterparties belong with AG18's Analyse tabs. |
| AGF57 | AG13 | P3 | Design §9.1 pins any order, trade, episode, finding, gateway, interval or chart selection. | AG13 pins orders (Market), episodes (Explorer; trades are episodes), findings (the card) and gaps (Integrity). Gateway, interval and chart-selection pins come with AG18; compare mode with AG18; export with AG23. |
| AGF58 | AG13 | P3 | A finding has no id: it is a place in the snapshot's ordered findings, stable only within a generation. | Rows carry `pos`, and a card link names its generation (`/findings/{pos}?generation=`). A link to a removed generation answers `GENERATION_EXPIRED`, never another finding. |
| AGF59 | AG13 | P3 | A deep link's cursor restores a Findings page (paged by `after` in the URL), but Explorer's list loads page after page. | An Explorer link restores its filter, window, tab and drawer, and the list starts from its first page. Revisit if long Explorer lists are shared. |
| AGF60 | AG14 | P3 | Design §8 calls the aggregates scope-qualified. AG14 materialises them once per generation, over the whole snapshot. | Snapshot scope only: the counts are built by `prepare` and read back, never recomputed per request. Window, gateway and run scopes come with AG18's scope chips, computed from the same rows. |
| AGF61 | AG14 | P3 | Design §3.2: a self-gateway trade is one venue execution with two sides. The base world has none: its SMP policy cancels the aggressor. | The rule is implemented: a trade counts once for each distinct gateway it names, and both sides are kept. No fixture proves it; a self-trade variant of the world would. |
| AGF62 | AG14 | P3 | Design §3.2 asks for a versioned amendment policy for the fill ratio, without fixing one. | `max_quantity@1`: an order's admitted shares are the largest quantity it carried, admitted or amended up. A reduction does not shrink them, and the final quantity is never used. Named in the metric's metadata; a new policy is a new version. |
| AGF63 | AG14 | P3 | Counting a command needs one definition of what a command is. | The re-run's own (the engine's command topics, less queries and heartbeats), made public as `rerun.command_topics`. The message-to-trade ratio counts the order-entry, amendment, cancel, OCO, combo and quote families of those. |
| AGF64 | AG14 | P3 | Design §8: symbol detail adds phase, flow, price and liquidity series, and the summary adds eligible insights. | Not in AG14: liquidity is AG15 (`/market/{symbol}/quality`), flows AG17, insights and the series AG18. `/participants/{gateway}` has the per-symbol breakdown now. |
| AGF65 | AG14 | P3 | Generations built before AG14 have no `aggregates.json`, and their lifelines no `quantity`. | Rebuild them (Integrity & Coverage: Rebuild, or `prepare` with `force`) or delete `data/audit-gui/`; there is no compatibility code (the plan's rule). A released upgrade changes the version, so Integrity marks them stale. |
| AGF66 | AG15 | P3 | Design §3.3: `mid(t-)` is the last eligible observation before the event in canonical order. A book recorded at the same receipt instant as a trade may be the engine's book after it. | `mid(t-)` is the last observation that began strictly before the trade on the receipt clock and was still valid at it. That is conservative: a same-instant book is never taken for the pre-trade one. The integration test recomputes every effective spread from the raw records under this rule. |
| AGF67 | AG15 | P3 | Halted time: the heatmap keeps the book observed while halted (it is evidence), but a halted book is not a continuous market. | Halted time is excluded from every quality measure and reported as `halt_ns`. A trade after the resume may still take `mid(t-)` from an observation that began during the halt and is still valid: the engine does not republish its book at a resume. |
| AGF68 | AG15 | P3 | Design §3.3 also proposes a signed markout (buyer/taker or maker perspective) and an auction-specific benchmark. | Not in AG15: the three §3.1 measures are. Auction prints are counted (`auction_prints`) and never benchmarked against the continuous market. Markouts and auction benchmarks wait for a use: AG18's Market Analyse tab. |
| AGF69 | AG15 | P3 | An average spread is not a whole number of ticks. | Ticks are given as the exact mean (float); money is that mean at the recorded scale, rounded at 6 tick decimals. Sums and per-trade values stay integers in ticks, because 2 * mid is bid + ask. |
| AGF70 | AG16 | P2 | Decision D5's default measures the simulator-to-engine clock offset from co-observed events. None exists: pm-market-sim publishes news and values on its own socket, which pm-audit does not record, and nothing in `market_sim_news.db` names an engine record. The test world's 250 ms offset is known to the fixture only. | The offset is reported `measured: false` (`NO_CO_OBSERVED_EVENTS`). No news event is given an engine-clock time, and every pre-publication analysis is disabled (`CLOCK_OFFSET_UNKNOWN`): scenario 12 taken to its limit. The rule for a measured offset (allowed inside the window, `CLOCK_OFFSET_EXCEEDS_WINDOW` outside) is in place and unit-tested. **Resolved in AG30 (AGF159):** pm-market-sim records co-observations, and the pin measures the offset. |
| AGF71 | AG16 | P3 | Decision D5: no gateway-to-ai_trader preset mapping is recorded by a simulation. | `kind=preset` answers `409 CAPABILITY_UNAVAILABLE` (`NO_PRESET_MAPPING`, a new reason); no label is ever guessed from a gateway's name. |
| AGF72 | AG16 | P3 | The simulator database is live (WAL, appended to). A file hash would vary with page layout, and a copy taken mid-write would be torn. | Pinned with SQLite's backup API from a read-only connection (the live file is never written); hashed over its rows (news and jumps, canonical JSON), so an unchanged history gives the same snapshot id. Reads go to the copy. |
| AGF73 | AG16 | P3 | The pin's simulator-clock extent went out as JSON integers, above JavaScript's exact range: the GUI's contract test rejected it. | Fixed before release: the pin's `first_ns`, `last_ns`, `offset_ns` and `uncertainty_ns` are decimal strings, as every `_ns` field (design §3.2). |
| AGF74 | AG17 | P3 | Scenario 14: a trade counts once, seller -> buyer, in `/flows`, the counterparty matrix and the flow ring. | `/flows` and `/frames` read the same executions: the market model's, once per trade identity within its run, each with its key and both gateways. The tests hold the flows to `EXECUTIONS` and the ring to the flows. The matrix (AG18) reads `/flows`, so it cannot differ. |
| AGF75 | AG17 | P3 | Design §8 pages `/frames` by `cursor` and buckets denser spans; bucketing alone keeps every response within the budget. | No cursor: over the budget the window is cut into equal buckets, one frame each, flagged `bucketed`. A player narrows the window to see single frames. The `anchor` parameter belongs to the replay-attached kinds (AG22). |
| AGF76 | AG17 | P3 | Design §9.11.2: a time-windowed Sankey animates a sliding window. | `sankey` frames carry the cumulative pair flows since the window start. A sliding window is the player's: the difference of two frames' totals, or a request per window. AG19 decides when it builds the player. |
| AGF77 | AG17 | P3 | `news_absorption` places news on the engine's timeline, which needs the clock offset AGF70 cannot measure. | The kind is listed and answers `409 CAPABILITY_UNAVAILABLE` (`CLOCK_OFFSET_UNKNOWN`, a new reason; `NOT_ATTACHED` without the database), never drawn on a guessed alignment. It follows AGF70. |
| AGF78 | AG18 | P3 | Design §9.2 asks for an activity/phase strip; no route served a time series of orders, trades, cancels and rejects. | New `GET /activity` (per bin: orders and quote legs admitted, executions, owner and system cancels at the order's end, refused entries; phases; gaps, and a symbol's halts), from the market model. The market model now records refused entries (an `order.ack` NEW not accepted, its symbol from the causing `order.new`), so market.db changed: rebuild prepared snapshots. |
| AGF79 | AG18 | P3 | Design §9.2 and §9.4 show simulator news markers (N) on the strip and the canvas. | Not drawn: news carries the simulator's clock and the offset is not measured (AGF70). `/activity` says why (`news.reason`: `CLOCK_OFFSET_UNKNOWN`, or `NOT_ATTACHED`) and the Overview prints it. Follows AGF70. |
| AGF80 | AG18 | P3 | Design §9.5's outcome funnel: submitted -> rejected / admitted -> ends. What counts as submitted? | `/participants` `outcomes`: the gateway's order entries the engine answered (`submitted` = `rejected` + `admitted`), quote legs apart. Each admitted order ends once; partially filled orders are counted within their end. `gateway.reject` refusals (never reaching the engine) and OCO or combo entries refused as a whole are not counted: the funnel is the engine's view. The command counts stay in `commands`. |
| AGF81 | AG18 | P3 | Design §9.5: link to clearing with gateway, symbol and date. The audit GUI has no setting for the clearing GUI's address. | The link goes to the same host at the clearing GUI's default port (8096): `/participants/{gateway}/trades?symbol=&from=&to=`, the dates being the snapshot's first and last days. The clearing GUI's trades view now takes `symbol`, `from` and `to` from its URL. A non-default `CLEARING_GUI_PORT` or a proxy in front breaks the link; and the clearing trade date is the venue's session day while the snapshot's days are its retained files' days: they agree for the shipped stack. |
| AGF82 | AG18 | P3 | Design §9.10: market quality as time-weighted spread and depth lines with excluded-time hatching. | The Quality tab shows `/market/{symbol}/quality`'s summaries (overall, per phase, per horizon, covered and excluded time) as tables; the route has no series yet. Lines need a binned quality series: open. |
| AGF83 | AG18 | P3 | Design §9.5 profile tabs list more than R1 reads: a rate/phase heatmap, order type/TIF, size and lifetime distributions and baseline changes (Activity), markouts and queue examples (Execution), and §9.10's small multiples in compare mode. | Not in AG18: no route serves per-gateway distributions or markouts. The tabs show what the aggregates hold, each with its definition and sample counts, and say what is missing. The flow ring and Sankey are AG19, queue examples AG21. |
| AGF84 | AG18 | P3 | Design §9.4.1 Participants tab: activity concentration, eligible liquidity dependence, top contributors by metric. | AG18 shows each gateway's bought and sold shares as maker, taker or in an auction and its share of the symbol's two sides (`/flows` `gateways`). Concentration and liquidity dependence need definitions first: open. |
| AGF85 | AG18 | P3 | Market Levels: per price level lifetimes and withdrawals. No route serves them. | Computed in the GUI from the window's lifelines (the canvas's own read, with its filter): orders per (side, price) of their book segments, time at the level, the end counted at the order's last level. Over the lifeline cap the server's per-level table already shows. Queue entry points need the queue re-run (AG21). |
| AGF86 | AG18 | P3 | Events & checks and a profile's Findings tab need findings by symbol and gateway; `/findings` could not filter by either. | The findings filter gained `symbol:` and `gateway:`, the episode's (a finding without one is in no symbol's scope). The CLI reproduction declines them with its reason, as for any clause `anomalies` cannot express. |
| AGF87 | AG18 | P3 | Bundle size: the main chunk was already over Vite's 500 kB warning (539 kB) and is now 592 kB (178 kB gzip). | ECharts stays in its own lazy chunk. Splitting the workspaces into route chunks would bring the shell under the warning: not done, not needed for the LAN deployment. Open. |
| AGF88 | AG19 | P3 | The ring draws pair flows as edges, but `flow_ring` frames carried only each gateway's net (AG17); over the budget the GUI could not rebuild the edges. | `flow_ring` frames now carry the cumulative `pairs` too (the Sankey's state), per trade and per bucket. The test holds the last frame to `/flows`, bucketed or not. |
| AGF89 | AG19 | P3 | Design §9.11.1 ties the player to Replay mode's cursor and offers "jump to next finding". | Replay mode is AG22. Until then the cursor is the URL's `frame`, shared by the player and its frame table. "Next trade" steps over freeze frames. "Next finding" needs findings placed on frames: AG22, with the cursor. |
| AGF90 | AG19 | P3 | "Keyboard-only users get the static view by default": a browser does not say who is a keyboard-only user. | Approximation: Tab pressed before any pointer, touch or mouse input in the session. Reduced motion (`prefers-reduced-motion`) is read from the browser, and also turns easing off in the animated view. The static view (final state and frame table) is one click away for everyone, and so is the animation. |
| AGF91 | AG19 | P3 | AGF76 left the Sankey's sliding window to the player. | The GUI takes the cumulative pairs at the cursor's state less those of the last state before its time minus the window (10 s, 1 min, 5 min or the whole window). With buckets, the window snaps to bucket ends. |
| AGF92 | AG19 | P3 | Player timing is not specified beyond "×N speed". | Each frame is held for the time to the next frame over the speed, clamped to between 60 ms and 1.5 s. A skipped idle span plays in 400 ms and a freeze frame is held for 800 ms. Easing lasts 150 ms and is off on freeze frames. |
| AGF93 | AG19 | P3 | Design §9.11.3 also places illustrations on evidence cards and in debrief clips. | Not in AG19: cards name their illustration with the R2 detectors, and clips are AG24. The news absorption panel shows only with simulator context, as unavailable while the clock offset is unmeasured (AGF70, AGF77). |
| AGF94 | AG20 | P3 | The re-run's final-book check (E4) reads the engine's `gtc_orders.json` beside the trail; a snapshot pinned only the audit files. | A snapshot now copies `gtc_orders.json` when it is pinned (`ENGINE_BOOK`), and its hash is part of the snapshot's identity. A re-run compares its final book with that copy, never with the live file. Snapshots pinned before AG20 have none: their re-run says the book was not compared, and why. |
| AGF95 | AG20 | P3 | A step's observers run before the re-run records that step's difference, so a queue reading taken at the diverging input would look valid. | The job subclasses `Rerun`: it numbers the inputs and records each break (E2 from the diverging input, for its symbols; E1, a hidden input, from the next input, for every symbol). Readings from the first break on the question's symbol are withheld, and so is the verdict. The command's symbols are conservative: the opening uncross is one command over AAA and BBB, so a difference there invalidates both. |
| AGF96 | AG20 | P3 | Design §11.2 scenario 9: a diverged or failed queue cannot leave a success-shaped pane. | In the API: a failed or unavailable job has no result (`409 JOB_NOT_SUCCEEDED`); a diverged one succeeds with `validity.state: invalidated`, `invalid_from`, the number `withheld`, the readings before it, and no verdict. The pane is AG21's, which must show the banner from `validity`. |
| AGF97 | AG20 | P3 | Design §9.4.2 asks for a queue explanation at the Replay cursor, interactively. | R1 answers whole-trail questions (one order, or one level, from the trail's start) as bounded result pages. Placing them at the cursor, and reverse seeking, belong to AG21. A queue order is named by its full id. The CLI's prefix match stays in the CLI. |
| AGF98 | AG20 | P3 | "Anonymised queue labels for extracts": extracts (exports) are AG23. | `options.anonymise` relabels the other gateways `gateway A`, `B`, ... (the queue module's own `Labels`), keeps the asked order's own gateway, and drops the others' order ids. AG23's extracts will use it. |
| AGF99 | AG20 | P3 | Isolation, design §7.3: no production socket or state path. | The re-run reads links to the snapshot's pinned files in the job's scratch. Its temporary state goes into the scratch too (`tempfile.tempdir` is patched for the run), and the engine's sockets and persistence files are the re-run's own sinks. Tests run it with a refusing `zmq.Context.socket`, a sentinel `DATA_DIR`, an empty working directory and a sentinel temp dir: all stay empty. It also runs in the real worker process, with `Rerun.run` poisoned in the API process. |
| AGF100 | AG21 | P3 | Book at cursor: no route served the recorded book at a time. | New `GET /market/{symbol}/book?at=`: the observation valid at `at` with its age, best price first, or `ended` with what ended it, or `none`; with the phase and masks. The market model does not keep why an observation ended, so it is inferred: a gap, then a phase change, then a run end begin at that instant; otherwise an uncross. In the world every uncross falls at a phase change. |
| AGF101 | AG21 | P3 | Reverse seek "uses cached checkpoints or replays from a valid point, with progress and cancel". | R1 keeps no interactive engine. The `rerun` and `queue` jobs replay from the trail's start, which is its one valid point, with the worker's progress and a Cancel. Their whole-trail results are in the URL (`rjob`, `qjob`), so any seek, backwards included, is a lookup into them. The recorded book is read per seek from the market model. Nothing undoes matching. |
| AGF102 | AG21 | P3 | Design §9.4.2's canonical event timeline. | The Records pane lists the symbol's records in the window (one page of 1,000, and it says so). Market-wide records without a symbol (`session.state`) are not listed; phase starts are a step unit instead. Seek by trade id or record key works within the window; by order id, anywhere in the snapshot (the window follows). |
| AGF103 | AG21 | P3 | Design §9.4.2 controls also list an interval loop, speed and bookmarks. | Not in AG21: Replay steps, it does not play. The address (cursor, mode, jobs) is the bookmark, and a deep link restores it. Play with speed is the illustration player's (AG19); Replay mode's illustrations (AG22) will share the cursor. |
| AGF104 | AG21 | P3 | The queue capability says `RERUN_UNAVAILABLE`, with the cause in its detail; the queue job's reason is the cause itself (`SEQUENCE_GAP`, AG20). | Both are true and name the same hole: the capability (AG11) says what is missing, a re-run, and the job says why. The Queue explanation pane shows the capability's reason and detail ("the engine-wide sequence jumps from 165 to 168 ..."). Unifying the two codes is open. |
| AGF105 | AG21 | P3 | Queue explanation for a price level. | The pane asks about the order under the cursor, or the one whose story is open. The API's level question (`symbol`, `price_ticks`, `side`) is not offered from the ladder yet: AG22's queue ladder will. |
| AGF106 | AG22 | P3 | Eight more frame kinds, each with its own state, did not fit `/frames`' flow fields. | A frame gains `state` (the kind's own, documented per kind), the response `context` (thresholds, policies, lanes, whether blocks are per order), `source` may be `reproduced`, and the event names grow. The GUI parses each kind's state where it draws it. Each window reads at most 50,000 records; past that the request is refused (narrow the window), never cut. |
| AGF107 | AG22 | P3 | Queue ladder: exact block order only from an eligible re-run. | A `queue` job naming only a `symbol` follows the whole book in the engine's priority order (one reading per change, at most 5,000, `target.cut` past that). `/frames?kind=queue_ladder&job=` draws its blocks (`reproduced`); readings past the first divergence are withheld, and the pane says the queue order is not determinable from there. Without the job, the recorded level bars are drawn, with `QUEUE_ORDER_NOT_DETERMINABLE` and the snapshot's reason. |
| AGF108 | AG22 | P3 | Layering: per-order blocks follow the queue-ladder rule; shown with the evidence card's counter-explanations. | Layering draws the recorded levels in grey and the followed gateway's live orders from its lifelines (recorded existence, not priority). Over the lifeline cap the frames say so. The counter-explanations (MM repricing, halt cancels) are the finding's evidence card's, not repeated in the illustration. |
| AGF109 | AG22 | P3 | Domino chain: recorded trigger links, heuristic links dashed; a causal-graph strip below. | The engine publishes `order.triggered` before the trade that fired it; a trigger naming its trade (`trigger_trade_id`) is `RECORDED` (solid), otherwise linked to the trade before it, `HEURISTIC` (dashed). The causal-graph strip is the Explorer's Causality tab; not drawn again. |
| AGF110 | AG22 | P3 | Corridor: the configured band around the reference price. | The breaker's reference moves with the trades and is recorded only in the engine's halt messages, so the corridor is drawn where the engine recorded it (at a halt) and the collar's static band from its configured reference. The levels and enforcement come from the run's recorded configuration. No reference is recomputed (that would be a second engine). In the world both are disabled, and the pane says so. |
| AGF111 | AG22 | P3 | Auction curves from recorded order commands or book observations during the call. | From the book observations of the call phases; curves from order commands are not built. Without a book during the call, only the recorded indicative price (and imbalance) is drawn, and the context says so. |
| AGF112 | AG22 | P3 | Swimlane lanes and clocks. | Lanes are inferred from the record: commands gateway → engine, book and trades engine → book, a record for another gateway engine → counterparty, drop copies engine → drop copy, the rest engine → gateway. Each record carries the recorder's receipt clock and the engine's `ts_ns` when it has one; a delta is only between two stamps of one clock. Gateways record no client clock, so none is shown. A finding anchored on the order is a `missing` frame. |
| AGF113 | AG22 | P3 | Placement (design §9.11.3). | In Market Replay (Illustrate, `ill`, on Replay's cursor) and in the Explorer drawer (Messages). Evidence cards name their illustration with the R2 detectors (AGF93); clips are AG24. |
| AGF114 | AG23 | P3 | D8: `pyarrow` for Parquet, optional. | `pyarrow` is an optional main dependency behind the `audit` extra (`[tool.poetry.extras]`, in the file's existing style); `poetry.lock` updated. `pandas` is a dev dependency, so the test reloads a Parquet export in pandas; pandas 3 itself requires `pyarrow`, so every dev environment has it, and the no-pyarrow path is tested by blocking the import. The shipped image installs `edumatcher` without the extra: Parquet is unavailable there (`PARQUET_UNAVAILABLE`), CSV is not. Whether the image should carry the extra is open. |
| AGF115 | AG23 | P3 | Design §9.8: a bundle reproduces its results from the pinned descriptor. | Each item file carries its content and `reproduce`: the API request that answers it again and the keys to compare. The test re-asks every item and compares. An order item is its records, as `/events?order_id=` lists them; an episode and a finding card are their routes' bodies; a gateway is `/participants/{gateway}`'s; a gap is its descriptor entry, with nothing to compare (the coverage route lists every gap). The bundle's descriptor is the snapshot's own pinned `descriptor.json`, host paths redacted. |
| AGF116 | AG23 | P3 | §8.1: redact credentials and sensitive configuration in exports. | Shared rules in `exports.py` (AG24 will reuse them): any field whose name is a credential (key, secret, password, token, authorization, credentials) becomes `[REDACTED]`; the recorded configuration text (`system.startup`'s `config`) becomes its SHA-256; the collection's host path becomes `<collection id>`. Each redaction is counted in `inventory.json`. The evidence itself is never changed. |
| AGF117 | AG23 | P3 | Snapshot expiry: "an expired snapshot gives an explicit unavailable result". | Snapshots do not expire yet (AGF32). An export names the generation its items were seen in; a generation no longer kept makes the job `unavailable` (`GENERATION_EXPIRED`), never an export of another one. A changed or missing retained file is `SOURCE_CHANGED` or `SOURCE_MISSING`. Exports themselves are kept under `data/audit-gui/exports/` with no expiry: open. |
| AGF118 | AG23 | P3 | Design §9.8 R1: list authorized exports and jobs. | Not in AG23: the basket rail follows the export it started; a list of exports belongs to the Investigations workspace. The archive downloads through `GET /exports/{job_id}` (ADMIN, the key in a header, never in the URL), the first binary route of the gateway. The OpenAPI test now allows a binary success with no JSON example. |
| AGF119 | AG23 | P3 | Test harness: a streamed response. | The gateway test harness answered a request's second `receive` with a disconnect, which a streamed `FileResponse` takes as the client leaving (an empty body). It now waits, as a client does; it also returns raw bytes on request (`raw=True`). |
| AGF120 | AG24 | P3 | Notable episodes "picked by documented rules (largest move, longest halt, deepest stop cascade)". | The rules, as the report states them: the largest relative price change between two consecutive executions of a symbol; the longest halt from its halt to its resumption; the most stops fired by one command's chain (one correlation id). Ties go to the first. Each links into Market Replay with 10 s either side. The rules live in `debrief.RULES`, and `notable.json` holds the results. |
| AGF121 | AG24 | P3 | Per-gateway page redaction (design §9.8, D4). | The page names its own gateway. Every other gateway is `Counterparty N`, numbered in sorted order, stable within the report, in the page and its clips alike. The page is built from aggregates, flows and trades only: no raw records, no iceberg reserve or refill. The test checks that no other gateway id appears anywhere in the archive. Per D4 the page is an instructor-reviewed extract: running it needs an ADMIN key. |
| AGF122 | AG24 | P3 | "Includes the simulator true value only when the instructor enables it for a finished session". | `true_value` is refused (`unavailable`) without simulator context (`NOT_ATTACHED`) or when the trail's last run did not end with its shutdown, an `EOD` book checkpoint after the last start (`SESSION_NOT_FINISHED`). The jumps are listed on the simulator's clock, never placed among the trades (AGF70). |
| AGF123 | AG24 | P3 | Clips: "WebM or an animated SVG frame strip". | A static SVG frame strip per notable episode (up to 8 sampled frames and each gap or halt as a hatched "no data" panel), with the snapshot id, the Recorded badge and "Teaching clip: not evidence". No script, no WebM: an animated SVG or a video can come later. Clips are made by the debrief job, not from the GUI's player. |
| AGF124 | AG24 | P3 | Saved views (design §9.1): starter views for the journeys of section 10. | Saved in browser storage (`audit-gui.views`), validated on read (an address in this application only; anything else is dropped). A view drops the snapshot and the basket from the address, so it opens in the pinned snapshot. The six starters open each journey's first workspace. Layout beyond the address (an open drawer, a scroll position) is not saved. |
| AGF125 | AG24 | P3 | The debrief archive. | Written like an export's (the same `Archive`, `inventory.json` and download route) and under the same redaction rules. The session report includes the simulator's news headlines on their own clock when context is attached. |
| AGF2 | AG0 | P3 | Section 3 lists the gap, recorder restart and second run as part of "the base audit world"; AG0 step 2 lists them as variants. | Implemented as opt-in variants: `build(tmp, gap=True, ...)`. The base world is one gap-free run, so its tables stay exact. |
| AGF126 | AG25 | P1 | Design §11.1: worker memory ≤ 4 GiB on the 10-million-event reference session. Preparation peaks at 105 GiB there (about 10.5 KiB per record; 15.4 GiB on a 1.56 M slice) and takes 64 minutes, over the worker's one-hour timeout. The build holds every canonical record (3.5 KB each), the reconstruction, the index, explorer and market writers at once. | Not fixed in AG25: it needs a streaming build (records spilled to the events database, then each writer reading it), a work package of its own; Johan to decide. Scope narrowed meanwhile, as section 5's AG25 step 1 allows: the operator guide's "Supported size" says about 380,000 records within 4 GiB (a class session, not an overnight simulation) and how to pin part of a day. The failure is visible and tested: a build over the real `RLIMIT_AS` ends `JOB_ERROR` with `MemoryError` (`test_a_build_over_the_memory_cap_fails_its_job_visibly`). Measurements: `EduMatcher-Audit-GUI-Benchmark.md`. |
| AGF127 | AG25 | P1 | Every `/events` request with a time clause (Replay's Records, the Explorer with `time>=`) echoed its parsed filter with the epoch-ns values as JSON numbers. The GUI's Zod `int` refuses an unsafe integer, so in a real browser Replay's records were always empty. The jsdom tests missed it: the contract example has no time clause. Found by the keyboard-only journey. | Fixed: `Filter.body()` gives a time clause's values as decimal strings (durations stay numbers, far below 2^53); `AuditFilterClause.values` describes it. Tests: `test_the_parsed_body_gives_times_as_strings`; `test_no_audit_response_carries_an_unsafe_integer` scans real responses of every audit read (with time filters and windows) for any integer past 2^53, and fails with this fix undone; the browser walk now reads Replay's records. |
| AGF128 | AG25 | P2 | The first read of a snapshot in each gateway process re-hashed every retained file (12–16 s on the 6.7 GB reference trail), holding the service lock, so every other audit read waited. | Fixed: the pin records each retained file's mtime from a `stat` taken before hashing; a read whose size and mtime still match trusts the pin's hash (a write during the pin leaves a later mtime and is hashed again). A file rewritten in place is still hashed and refused. Test: `test_a_file_unchanged_since_the_pin_is_not_hashed_again`. |
| AGF129 | AG25 | P2 | The Pivot's window (`POST /analyze` `from_ns`/`to_ns`, and each cell's `drill`) was a JSON integer, against the rule that every `*_ns` goes over JSON as a string; a JavaScript client rounds it to 256 ns. | Fixed: both are pattern-checked decimal strings, like every other audit `*_ns`; the REST chapter's table says so. Test: `test_a_pivot_window_given_as_decimal_strings_is_exact` (now also asserts the drill's strings and refuses a number). |
| AGF130 | AG25 | P2 | Accessibility (axe on every workspace): list items outside a list (the sidebar's group labels), drawers as `<aside role="dialog">`, empty table headers (Integrity's pin column, Replay's story column), heading levels skipped (Overview, Replay, a profile). | Fixed in the markup: the group label is a paragraph beside its list; the four drawers are `div role="dialog"`; the headers have screen-reader text; the sections have the missing `h2`. `test/a11y.test.tsx` runs axe on ten screens with their data; colour contrast is not measurable in jsdom (as in the clearing GUI). |
| AGF131 | AG25 | P2 | R1 checklist: every journey works with keyboard only. The browser journeys used scripted `.click()`, which proves nothing about the keyboard. | Added `test_the_r1_journeys_work_from_the_keyboard_alone`: real DevTools key events only (Tab, Enter, the arrows, `b`), through login, the picker, every workspace, the Analyse and profile tabs, Replay's transport and seek, a finding's card pinned with `b`, the Pivot and the debrief panel. It found AGF127. |
| AGF132 | AG25 | P3 | Design §8.1, §9.3 "Copy as API/CLI" (AGF39). | `components/shared/CopyAsApi.tsx` beside the filter on Findings, Market and the Explorer: the request as `curl` with the key as `$EDUMATCHER_API_KEY` (never the key), and the command line when the response's `reproduce.cli` has one; otherwise the button is disabled with `cli_reason` as its title. Test: `copyAsApi.test.tsx`. |
| AGF133 | AG25 | P3 | Design §9.9: help links to the Training Guide where a concept has a chapter. | Help topics carry "Further reading" (chapter title and source path, since the published site's chapter addresses are not fixed in this repository); a test checks each named file exists. |
| AGF134 | AG25 | P3 | Design §11.2 scenarios 7 and 13 had only incidental tests. | `tests/test_api_gateway_audit_scenarios.py`: 7, the behaviour lane is unavailable with its reason on the summary, the lanes and a lane request, and no debrief says "suspicious"; 13, no scenario label exists (R1) and every frame kind is recorded or reproduced, never illustrative, nor any export. |
| AGF135 | AG25 | P3 | Design §8's route table (a proposal) lacked `/activity`, `/market/{symbol}/book` and `/exports/{job_id}`, and did not say where R1 differs. | Rows added, and an "As built (R1)" paragraph pointing to the REST chapter and the OpenAPI as the released contract. |
| AGF136 | AG26 | P2 | Design §4.3 leaves open what a detector computes over. | Decided (recommended, confirm): a detector is a keyed, windowed measurement tested against the same key's baseline. It names its keys, measures each eligible window (value, observations, inputs, evidence) and tests the value; the framework makes the windows, excludes gaps, builds baselines, counts comparisons and groups. A detector that does not fit (a cycle search) would measure per window and use `min_baseline` 1 with its own test; revisit in AG28 if one does not fit. |
| AGF137 | AG26 | P2 | Profiles: where they live (D3 says only "explicit"). | Decided (recommended, confirm): inline in the `scan` job's `options.profile` (`id`, `version`, per-detector parameters), validated against the registry at submission, with no defaults and no file on the gateway host (no new config key). Every parameter is in the result. A named, stored profile can come with AG32's threshold workbench. |
| AGF138 | AG26 | P2 | Baselines across sessions: what is "earlier". | `baselines.db` in the audit-GUI store, keyed by detector and profile (id and version) and the detector's key, so keys are never pooled. A window's baseline is its key's earlier windows in this scan plus other snapshots' windows ending before this session's first record. A later pin of the same session holds the same windows and would count them twice (found in review, tested). `require_earlier` refuses any later sample. Completed and insufficient scans record their measured windows; failed ones do not. |
| AGF139 | AG26 | P3 | Phase and order-type eligibility. | Declared in the spec and stated in every result. The framework does not enforce them: a detector applies them in its measurement (the phase is per symbol, the windows are not). AG28 to confirm with the first real detectors. |
| AGF140 | AG26 | P3 | Bounds on a scan's output. | At most 50,000 windows per detector (more is `unsupported`, `TOO_MANY_WINDOWS`, before anything is measured; found in review: a 1 ms window over a long trail) and 1,000 groups (`truncated`). |
| AGF141 | AG26 | P3 | The behavioural lane and "not in this release". | The registry ships empty, so `/findings` and `/summary` keep the lane unavailable (`NOT_IN_RELEASE`) and every profile is refused (`known: none in this release`). AG28 registers the first detectors; AG32 shows scan states (`scan.states`) in the lane. `threshold_sweep` is AG32's. |
| AGF142 | AG27 | P2 | D7 and design §4.4 say "test-only gateway programs (or ai_trader strategies)"; how a scenario session is produced was open. | Decided by Johan (2026-11-29): scripted in-process. Each scenario drives a fresh engine command by command through its own publisher stack and pm-audit's writer (`sim_scenarios/recorder.py`, the audit re-run's pattern), with no socket. Deterministic: a scenario and seed give the same session; an Audit GUI re-run of one agrees with it (checked on `stop_hunting`: `verdict: agree`, 663 commands). Live ALF bots are not built. |
| AGF143 | AG27 | P2 | The simulation marker the bots must check did not exist. | Decided by Johan: an engine config key, `simulation` (bool, default false). Parsed by the loader (`EngineConfig.simulation`), checked by the verifier (`S135`), known to pm-config-show, commented by config-gen, and mirrored in config-gui (a switch on the Sessions tab, written only when true). The engine behaves the same; the deployed config is in `system.startup`, so every trail records it. `pm-sim-scenarios` refuses any configuration without `simulation: true` (exit 2), before writing anything. |
| AGF144 | AG27 | P3 | Scope: all 17 design §4.2 patterns and the four look-alikes now, or only AG28's. | Decided by Johan: all 17 and the four look-alikes (MM repricing, halt cancels, news reaction, IOC sweep). |
| AGF145 | AG27 | P3 | A pattern must hold whatever the background book looks like. The first scripts aimed at fixed tick offsets and failed on 5 of 21 sessions at 10 minutes: adjacent levels, a single level to sweep, empty stop levels, and the ask side running dry. | The scripts read the live book (`levels`, `best`) and push toward an outcome (`Ctx.push`: level by level until the last trade has moved N ticks, with the market makers repricing when a side runs empty), with about twice the predicate's threshold as margin. Checked: all 21 scenarios at 10 minutes over four seeds (84 sessions) satisfy the tests' predicates. The reopening call's random end is seeded (`circuit_breaker_defaults.reopening.random_seed`) so the breaker scenario repeats. |
| AGF146 | AG27 | P3 | Labels "stored with the snapshots only". | `scenario_labels.json` beside the collection's `audit.log` (never in it), pinned into the snapshot (`SnapshotDescriptor.scenario`: name, label count, sha256; part of the snapshot's identity, so changed labels are another snapshot). The API does not show it yet: the "labelled scenario" chip and `/context?kind=scenario_label` are AG32's. |
| AGF147 | AG27 | P3 | The recorder duplicates about 150 lines of `tests/audit_gui_world.py` (clock, recorder, session). | Left as is: the world is test data that every Audit GUI WP relies on, and moving it onto the product recorder would change it under them. A later cleanup can make the world use `sim_scenarios.recorder`. |
| AGF148 | AG28 | P2 | AG26's window-by-window measurement splits an episode that crosses a window boundary, and a scenario actor with no earlier activity has no baseline (its quiet windows were "not measured"). | Detectors A find their episodes once over the whole scope (`tape.py` reads the scope's order, quote, fill and trade records once per scan) and give each to the window it starts in. A window's observations are the market's order entries (the symbol's, or the venue's for a gateway-wide key), so a gateway's quiet windows count as zeros in its baseline. `keys(ctx, params)`: the contract now passes the profile to the episode search. |
| AGF149 | AG28 | P2 | Design §4.3 asks for counter-explanations in every result and recurrence before escalation; AG26 had neither. | `Spec.inputs` (each candidate's evidence carries them) and `Spec.alternatives` (in the result as `counter_explanations`, followed by what the scope raises: recording gaps, halts). A fifth framework parameter, `escalate_after`: a key with that many groups in one scan has them escalated (`escalated` per group, a count per result). Test: `test_a_key_that_recurs_is_escalated`. |
| AGF150 | AG28 | P2 | A ring search that finds nothing left the detector without keys, so a clean session read `insufficient_data` rather than "no candidates". | Each symbol searched is a key of its own (`*\|SYMBOL`), which never qualifies but counts the comparisons, so a completed search with no ring is `completed` with `no_candidates`. |
| AGF151 | AG28 | P2 | Precision on the corpus is 1.00 for all five detectors, which says little about a real classroom. | Checked on the benchmark's 1.56-million-record real slice as well (96 AI traders, no manipulative preset): 14 groups in 9.5 hours, none escalated. The first SMP threshold (3 within 30 s) gave 80 groups and 4 escalations there (AI traders meet their own orders routinely), so the profile was tightened to 4 within 2 s; both runs and the sweep are in `EduMatcher-Audit-GUI-Detectors.md`. |
| AGF152 | AG28 | P3 | The corpus background made AI-trader-like noise cross its own orders, which looked like SMP clusters on the look-alikes. | `sim_scenarios.background`: a noise trader crosses the spread only when it rests nothing on the other side. Four AG27 scripts that this re-randomised were made to read the live book (stop hunting: a print at the bid so its stops rest below the last trade; pre-publication buys deep enough to fill; the IOC sweep takes two levels; the close-window call has resting asks above it). All 21 scenarios pass their predicates at 10 minutes over seeds 0-7 (168 sessions). |
| AGF153 | AG28 | P3 | The behaviour lane's unavailable detail said "needs the R2 detectors, not in this release". | Now "does not show scan results yet: run a `scan` job and read its result"; the lane itself is AG32's. The REST chapter and the `POST /jobs` description name the detectors and the example profile. |
| AGF154 | AG29 | P2 | "Use only recorded trigger/refill links and mark privileged inputs." A stop's trigger record exists only when a stop triggered, so requiring it would make every session without stops "unsupported". | `Spec.privileged` names the operator-only inputs (stop hunting: `triggered_stops`, `stop_owners`; iceberg pinging: `refills`); they must be declared inputs. `Detector.missing(ctx, absent)` lets a detector narrow the framework's missing-records list: stop hunting reports `order.triggered.` missing only when a stop order traded with no trigger record. Test: with the links stripped from the trail both detectors are `unsupported` (`MISSING_EVENTS`), nothing inferred. |
| AGF155 | AG29 | P2 | The call phases sit at the session's ends: the opening call has no earlier 30-second window for a baseline, and the closing call falls into the partial last window. | The call-phase detectors run with 5-second windows (the profile's `window_ns`). A window's observations are the venue's order entries for every detector (it was the symbol's in AG28), so a quiet symbol's window is still a measured zero. |
| AGF156 | AG29 | P2 | Calibration on the real slice: price run in ticks gave 240 groups (12 escalated), stop hunting at one stop 53, momentum ignition without a sweep size 17. | Price run in basis points, with at least two aggressive orders (one IOC's sweep is not flow: the `ioc_sweep` look-alike tripped it at seed 2) and 600 shares; momentum ignition 200 shares of sweep; stop hunting two stops and 200 shares. The real slice now gives 57 groups over all twelve detectors, none escalated; the sweeps are in `EduMatcher-Audit-GUI-Detectors.md`. The momentum scenario now sweeps at least 300 shares over two levels (an ignition moves size). |
| AGF157 | AG29 | P3 | Precision on the corpus below 1 for two detectors. | `price_run_reversal` 0.73 (3 groups in other patterns' sessions, where those scripts have S02 push the price) and `momentum_ignition` 0.80 (2 in stop hunting, the same shape with stops as the reaction). They are shape overlaps, not escalated; escalated precision is 1.00 for every detector. Recorded, not tuned away. |
| AGF158 | AG29 | P3 | `breaker_gaming` and `close_window` occur once per session, so with `escalate_after` 2 they never escalate within one scan. | As designed: recurrence across sessions is the baseline store's, and escalation per session would need `escalate_after` 1 in the profile. For AG32's workbench. |
| AGF159 | AG30 | P1 | AGF70: the simulator-to-engine clock offset was never measured, so pre-publication analysis (and news absorption) could never run. | Decided by Johan (2026-11-29): record co-observations. pm-market-sim stores its receipt time of every engine `session.state`, by message id, in `market_sim_news.db` (`engine_observations`, `observe_engine`; schema docs regenerated). The pin matches them to the trail's receipt of the same messages, and `measure_offset` takes the median difference, with half the spread plus 1 ms as the uncertainty. A database with no match (older, or another run's) stays unmeasured (`NO_CO_OBSERVED_EVENTS`). The scenario recorder writes the same rows on a simulator clock 250 ms ahead, and news is stamped on it; tests check that the pin measures it back. `news_absorption` now says `NOT_IN_RELEASE` when the offset is measured: its frames are still to be built (AGF77). |
| AGF160 | AG30 | P2 | First thresholds on the real slice: liquidity withdrawal 271 groups (6 escalated), concentration 764 (34), adverse selection 308 (130); lead/lag did not finish in 23 minutes. | The rules were sharpened, not only the numbers. Withdrawal counts only the side the stress hits. Concentration is a lift over the partner's own market share, against distinct partner orders, one key per pair. Adverse selection is the gateway's asymmetry over the whole scope, against the cohort, not one sweep's victims. Lead/lag reads only aggressive trades and tests at most `max_tested` triples, the rest counted as `untested`, with Bonferroni over those tested. Real slice now: 200 groups over seventeen detectors, 10 escalated, all adverse-selection outcomes; scan 245 s. The sweeps are in `EduMatcher-Audit-GUI-Detectors.md`. |
| AGF161 | AG30 | P2 | Adverse selection escalates 10 times on the real slice. | Not tuned away. They are the outcome the detector measures: AI traders picked off almost every time (one 18 of 18, median -84 bp). Design §4.2 says this is an outcome, not proof, and the counter-explanations lead with a stale quoting strategy. A reviewer should see them. |
| AGF162 | AG30 | P3 | `Detector.unsupported(ctx, params)`: a detector may refuse with its own reason (pre-publication: `CLOCK_OFFSET_UNKNOWN`, `CLOCK_OFFSET_EXCEEDS_WINDOW`, `NOT_ATTACHED`) before the records check. Index and corporate-action events from the trail count as events without a direction (one-sided either way); no trail seen so far records them. | As designed; the tape reads `index.corp_action`, `index.constituent_change` and `index.rebalance` (per symbol updated). |
| AGF163 | AG30 | P3 | Lead/lag's hits over the scope are one significance test; one episode for them all covered only the first labelled episode. | Significance is the triple's; its hits are reported in clusters (`span_ns`), so each is located where it happened and the triple escalates when they recur. |
| AGF164 | AG31 | P2 | "Dispositions" names no subject. A finding's position (`pos`) changes with the filter and page, and a behavioural candidate has no finding row. | To confirm. The subjects are findings and candidates. A finding's stable `ref` (new on every finding row and card) is `forensics:<check id>`, `replay:<code>:<file>:<line>`, or `replay:<code>:episode:<id>` without a source line, with `#n` for the second and later duplicates. A candidate is `<detector>:<group id>` from a succeeded `scan` of the snapshot. A disposition is per snapshot: the same finding in another snapshot is a separate subject. |
| AGF165 | AG31 | P2 | "Hold basket items" leaves removal open, and the plan says nothing is deleted. | To confirm. Removing a case item marks it (`removed_by`, `removed_at`), and it stays in the case. A superseded disposition is kept with `superseded_by`. Nothing in `review.db` is ever deleted. |
| AGF166 | AG31 | P2 | Only "non-ADMIN writes are refused". | To confirm. Reads are ADMIN-only too, as every audit route is: a case's notes and dispositions are as sensitive as the evidence. TRADER and MM keys get `ROLE_DENIED`, a read-only key `READ_ONLY`. |
| AGF167 | AG31 | P3 | What a closed case accepts. | To confirm. A closed case refuses new items, removals and notes (`409 CASE_CLOSED`) until `PATCH status: open`. Dispositions are the subject's, not the case's, so they still change. |
| AGF168 | AG31 | P3 | "Review-state store in the application DB": the GUI has no application DB of its own. | `review.db` beside the snapshots in the audit service's store (`data/audit-gui/`). It is the only file the review routes write. A test checks the audit files and read models are byte-for-byte unchanged. Every change and its `review_log` row are one `BEGIN IMMEDIATE` transaction. |
| AGF169 | AG31 | P3 | The basket names a finding by its position, a case by its stable reference. | "Add the basket" reads each finding's card for its `ref` before adding it. The basket itself is unchanged (its deep links still use positions). |
| AGF170 | AG32 | P2 | The behavioural lane had no read of its own: `/findings` refused `lane=behaviour` (`NOT_IN_RELEASE`), and a scan's result was reachable only by its job id. | To confirm. New `GET /behaviour` reads the latest `scan` job (any state) and the latest succeeded one's detectors, with each candidate's `ref` and disposition; `symbol` narrows it for Patterns and the ring. Candidates are a scan's, not replay findings, so `/findings?lane=behaviour` is now `400 VALIDATION` pointing at `/behaviour`. The lane count, the Overview tile and Integrity's behavioural strength come from the latest succeeded scan; without one the new reason `NO_SCAN` replaces `NOT_IN_RELEASE`. |
| AGF171 | AG32 | P2 | "A sweep creates new profile versions": there is no profile store to create them in. | To confirm. Each value is a derived version, `<version>+<parameter>=<value>`, and the sweep's result holds its full profile. **Scan with this version** runs the whole lane profile under that version (the other detectors unchanged), so a version is used by scanning it, and its result is a new scan. No file or table of profiles was added. The profile's `version` limit rose from 32 to 80 characters to hold derived versions. |
| AGF172 | AG32 | P2 | A sweep's measured windows would be another profile version's baseline rows, and writing them would change later scans. | The sweep writes nothing to the baseline store (`scan.run_detector(record=False)`), so a swept value's baseline is the session's own earlier windows only. A later scan of the version builds its own history. Test: the scan's result and the baseline store's row count are unchanged by a sweep. |
| AGF173 | AG32 | P3 | The flow ring needs a cycle's legs in order; the `circular_ring` key lists its members sorted. | Its components' inputs gain `path` (the gateways in cycle order, back to the first). This is an added output, not a rule change, so the detector stays version 1 (to confirm). The ring lights a cycle, dashed red, once the player's frame time reaches its last leg, and only from a `completed` result; the note under the ring says why nothing lights otherwise. |
| AGF174 | AG32 | P3 | The workbench needs other snapshots, and no route lists snapshots. | The reviewer types their ids (each shown in the top bar when pinned). The router checks each exists (`UNKNOWN_SNAPSHOT`) and refuses the job's own. A snapshot the worker cannot read (not prepared, files gone) is reported `unavailable` with its reason, and the others still run. |
| AGF175 | AG32 | P3 | A group can hold many components (every qualifying window). | The lane sends a group's first 20 (`components_total` says how many); `/results` has all. |
| AGF176 | AG32 | P3 | The evidence basket has no candidate kind, so a candidate cannot be pinned or added to a case from the GUI (the case API accepts `candidate`). | Left for AG33's review: a basket kind `candidate` would also need export support. **Resolved in AG33:** the basket has `candidate` (Pin to basket on its card). An evidence bundle holds it with the scan it came from, its rule, thresholds and counter-explanations, and states what it does not establish; Add the basket puts it in a case. |
| AGF177 | AG33 | P2 | Design §11.2 scenario 7: a scan in which no rule completed (all unsupported, say) counted 0 candidates in the lane and on the Overview, which reads as "nothing found". | The lane counts only completed rules' groups, and its new `detail` names the scan and how many rules completed. With none completed it is unavailable, `NO_COMPLETED_DETECTOR`, with no count; Integrity's behavioural strength says the same. The lane names the rules tested and those not, and each rule's scope and exclusions. Tests on both sides. |
| AGF178 | AG33 | P2 | "Performance of a full scan on the reference session": the 10.3 M reference snapshot was pinned in AG25 in a descriptor format that has since changed, and nothing migrates it. | Not measured. Scanning it needs it pinned and prepared again: 64 minutes and 105 GiB in AG25, more than this host had free, and the open AGF126. Measured on the 1.56 M slice instead: 266 s and 306 MiB (about 200 bytes per record). The benchmark tool gains `--scan`, `--scan-only` and `--snapshot`. Whether to prepare the reference trail again for the measurement is Johan's call. |
| AGF179 | AG33 | P2 | `GET /behaviour` was unbounded: a scan keeps up to 1,000 groups per detector, each with up to 20 components in the lane. | The lane lists a detector's first 200 candidates by time (`groups` counts all, and the GUI says how many are shown); `/results` has all. |
| AGF180 | AG33 | P3 | A threshold sweep held every snapshot's tape in memory at once, up to nine. | It now runs one snapshot at a time, every value over it. |
| AGF181 | AG33 | P3 | A case's change log never showed the dispositions of the findings and candidates it held: those log rows have no case id. | `review-log?case_id` also returns `disposition.set` rows of the case's items, in their snapshots, removed items included. |
| AGF182 | AG33 | P3 | Findings › Behaviour still showed the replay-findings filter bar and its total, whose number is not the lane's. | Hidden on the behavioural lane. |
| AGF183 | AG33 | P2 | Design §9.6 lists "open in Market (Replay)" among a card's actions; a candidate's card had none (journey 10.2 needs it). | **Open in Market Replay** plays the symbol from one detector window before the candidate to one after. |
| AGF184 | AG33 | P3 | Holistic review of AG26-AG32, the standing rules. | No topic literals (`test_msgen_literals`). Every SQLite connection in the review store, baselines and jobs is in `closing()`. `*_ns` as strings: the AG25 guard now covers `/behaviour` and the results of a real scan and sweep, and a one-off check of every detector's real output over one session of each of the 21 scenarios found no unsafe integer. Review writes and their log rows are one `BEGIN IMMEDIATE` transaction. |
| AGF185 | AG33 | P3 | Left open. The ring lights cycles from the lane's first 20 components of a group, so a group recurring more often lights only its first 20. A candidate's disposition names its group id, which a rescan with different thresholds may not reproduce, so the disposition stays with the old scan's candidate. | Recorded for 1.x. Neither loses evidence: `/results` has every component, and old dispositions stay in the history and the log. |
| AGF186 | AG33 | P3 | The benchmark tool pins under the collection id `bench`, so the AG30 slice, pinned under another id, became a new unprepared snapshot of the same files. | `--snapshot SID` times an existing snapshot; the two stray pins this made were removed. |

### 8.1 AG0 done note (2026-11-27)

- `tests/audit_gui_world.py`: `build(tmp_path, **variants)` records one
  trading day through a real in-process Engine, the real publisher stack
  (`CausalPublisher` over `SequencedPublisher`), pm-audit's `_meta_section`
  and `AuditFile`. Commands are generated message models with a root
  envelope, echoed and dispatched as `Engine.run` does, each followed by a
  real maintenance pass (book/depth/indicative observations). The engine and
  receipt clocks are pinned (receipt = engine + 1 ms; one second per
  command). Order ids are fixed (`order_id(name)`).
- Expectation tables (module constants, each number derived in a comment):
  17 executions (AAA 2 decimals, BBB 4 decimals), seller→buyer flows, owner
  cancels by gateway, system cancels by reason (`QUOTE_REPLACED` 6,
  `CIRCUIT_BREAKER_HALT` 1, `SELF_MATCH_PREVENTED` 1,
  `INSUFFICIENT_LIQUIDITY` 1), 3 DAY expiries at the close, 2 iceberg
  refills, MM01's quote after its replacement burst, and 35 named order
  lifecycles (`LIVES`). All matched the recorded session on the first run.
- The halt is an instructor halt (`risk.symbol_halt` from OPS01, a fifth,
  ADMIN gateway that never trades), not a price-triggered breaker: it is
  deterministic and cancels MM01's live quote leg with
  `CIRCUIT_BREAKER_HALT`.
- Variants: `gap` (the second burst cancel's command and effects removed;
  `World.gap_eseq`), `restart` (pm-audit restarts before the halt; nothing
  lost), `run_reset` (run 2 from the persisted book, counters from 1 again,
  TRADER02 reuses `layer_1`'s order id), `no_config` (engine started from
  YAML: `system.startup` carries no config), `zstd_archive` (day rolled and
  archived with a manifest entry), `torn_tail`, `sim_context`
  (`market_sim_news.db`: rumour→confirmed on AAA with a value jump,
  rumour→retracted on BBB; simulator clock +250 ms), `forensics_report`
  (written by pm-sim-forensics' own report writer with real check
  metadata; statuses PASS/FAIL/SKIPPED/ERROR are set by the fixture, not
  computed).
- `make_audit_app(world, audit_db=)`: the real app with ADMIN (OPS01),
  TRADER, MARKET_MAKER and read-only keys; roles come from a stub engine.
  AG1 adds the `audit_collections` wiring.
- `tests/test_audit_gui_world.py` (28 tests) checks the tables with a naive
  line reader, and that pm-audit-replay's own detectors report the planted
  `ESEQ_GAP` and `RECORDER_RESTART`. Building every variant but
  `zstd_archive` takes well under 3 s; nothing is written outside
  `tmp_path`; the module passes with `ResourceWarning` as an error.
- Facts later WPs need: `auction.indicative.*` carries `eq_price_ticks` and
  `eq_qty`; the base world's read-only tests share a module-scoped build. A
  shared session fixture is left until a second test module needs it.

### 8.2 AG1 done note (2026-11-27)

- D1 default used: a gateway with no `audit_collections` has one collection,
  `default`, the data directory. The derivative store is a parameter
  (`create_snapshot(collection, store)`); AG2 passes `data/audit-gui/`.
- Config key `api_gateways.<name>.audit_collections` (list of `{id, path}`;
  ids `[A-Za-z0-9_-]{1,32}`, unique, at least one entry when present) in the
  loader (`AuditCollection`), the verifier (`_API_INSTANCE_KEYS`, new
  `_API_COLLECTION_KEYS` with S121 for unknown entry keys), config-gen field
  comments (regenerated into config-gui), config-gui (types, zod, defaults,
  codec, an id/path table in the Gateways tab) and the configuration
  references (operator guide 005 and 050, reference manual 010 and 030).
- `audit/service/snapshot.py`: `create_snapshot` hashes every file
  (`audit_files`), copies the active file's complete lines into the store
  (a torn tail is reported as `torn_bytes` and left out), scans the pinned
  records once (`iter_entries`) and derives the id (`s-` + 20 hex) from
  collection id, root and every file's name, kind, cutoff and hash, so an
  unchanged trail gives the same snapshot. `open_snapshot(store, id)`
  rejects malformed ids before touching the filesystem; `entries()` reads
  the pinned copy plus the retained files, after checking each still has
  its pinned size and hash (`SOURCE_CHANGED` / `SOURCE_MISSING`), and names
  each record's source file relative to the collection.
- `audit/service/capabilities.py`: capabilities `stories`, `causality`,
  `prices`, `book`, `rerun`, `queue`, `sim_context`, `forensics`; the
  reason codes are documented in its module docstring. `sim_context` and
  `forensics` are `NOT_ATTACHED` until AG16 and AG4 attach their sources.
  Re-run eligibility in AG1 checks only the engine start and recorded
  config; gaps, restarts and initial book history are AG8/AG20.
- Not in AG1 (AG8): manifest verification, per-run extents and ordering
  mode, legacy/rotated/retired/missing-file states.

### 8.3 AG2 done note (2026-11-27)

- Routes under `/api/v1/audit`, all ADMIN (a role-matrix test covers every
  route for TRADER, MARKET_MAKER and read-only keys and fails when a route
  is added without it): `GET /collections`, `POST /snapshots` (R0: pins
  synchronously; body `{collection_id}` only, extra fields refused),
  `GET /snapshots/{id}`, `GET /events`, `GET /stories/{kind}/{id}`,
  `GET /findings`. No route accepts or returns a path.
- `audit/service/session.py`: `AuditService` (collections, the store
  `data/audit-gui/` = `AUDIT_GUI_DIR`, an LRU of one session) and
  `ReplaySession`: the snapshot's facts through `normalise` + `ordered`, and
  the replay's own reconstruction, detectors and episode index, built once
  into the snapshot's directory (`replay.db`). Stories are
  `reader.episodes_by_anchor` + `reader.walk` rendered by
  `render_json.objects`; findings are `render_json.anomalies`. No business
  rule is re-derived.
- `audit/service/findings.py`: every replay code mapped to the evidence,
  consistency or operations lane (window-edge codes keep their severity);
  a test fails when a code is added to `anomalies.py` without a lane. The
  behaviour lane reports `NOT_IN_RELEASE`, never empty.
- `/events`: canonical order, `key` (the replay's packed sort key), `run`,
  `eseq`, both clocks, `*_ns` payload fields as strings, prices with their
  `tick_decimals`, `source` file/line relative to the collection. Default
  page 100, max 1,000; cursors carry snapshot and filter and are refused
  for others.
- Errors (registry, OpenAPI, REST chapter): `UNKNOWN_COLLECTION`,
  `UNKNOWN_SNAPSHOT`, `UNKNOWN_ENTITY` (404), `AMBIGUOUS_RUN`,
  `CAPABILITY_UNAVAILABLE` (409, with `reason`), `AUDIT_SOURCE_UNAVAILABLE`
  (503, with `reason`). `make openapi` adds 18 schemas and changes none.
- The REST chapter has "Audit (ADMIN)" in its endpoint index and a section
  per route.
- Not in AG2: ambiguous id prefixes return 404 (the selection list is
  AG10); story depth is bounded (0-3) but the 200-node graph cap is AG12;
  no `reproduce` blocks yet (AG10).

### 8.4 AG3 done note (2026-11-27)

- D6 default used: the observation cadence is measured per snapshot
  (count, median, shortest and longest interval within one run) and
  reported; bins are coarsened to at least the median interval
  (`requested_bins` vs `bins`).
- `audit/service/market.py`: `MarketModel`, built once per session from its
  canonical facts (`ReplaySession.heatmap`/`lifelines`). Heatmap cells come
  from `book.<symbol>` only (AGF7); an observation ends at the next one, a
  phase change, an uncross of its symbol, a gap or its run's end. Cells
  are integer ticks (display text only with the recorded `tick_decimals`;
  none recorded is `409 NO_TICK_SCALE`, no observation
  `409 NO_BOOK_OBSERVATIONS`). Each cell is the level's
  quantity weighted by the time each observation covered in its bin. Masks:
  `gap` from the replay's own `ESEQ_GAP` (last record before to first
  after; no cells), `halt` from `circuit_breaker.halt` to `.resume` (the
  observed book keeps its cells). The phase band starts from the run's
  STARTUP checkpoint (AGF1); `phase: null` where nothing says. All times are
  on the receipt clock (AGF8).
- Lifelines: one per accepted `order.ack` (`request` NEW) or quote leg, per
  engine run; ends `filled`, `cancel.owner` (no `cancel_reason`, the
  replay's rule), `cancel.system` with the engine's reason (or an OCO
  sibling's `oco.cancelled`), `expired`, `open` (resting when its run's
  records end) or `censored` (the window ends first; `start_censored` for
  the other edge). Segments break on admission, fill, iceberg refill,
  amendment and stop trigger (`cause`); states `book`, `stop` (held at its
  stop price, not shown), `market`. Over `LIFELINE_SEGMENT_CAP` (5,000)
  segments the response is per (side, state, price) aggregates with
  `aggregated: true`.
- Routes `GET /market/{symbol}/heatmap` (`from`, `to`, `bins` 1-2000,
  default 300) and `GET /market/{symbol}/lifelines` (`from`, `to`,
  `gateway`); an unknown symbol is `404 UNKNOWN_ENTITY`, an empty window
  `400 VALIDATION` (`field: "to"`). `make openapi` adds 10 schemas and two
  paths and changes nothing else; the REST chapter has a section per route.
- World extended (AG0 tables): `amend_bid`, TRADER01's BBB bid amended in
  price then size and cancelled (`AMENDMENTS`; `OWNER_CANCELS` gains
  TRADER01: 1), so lifelines are tested on a recorded amendment.
- Measured (AGF10): base world, 387 records, model 0.05 s, queries about
  1 ms. Generated 1-million-record session: model 8.1 s, whole-session
  heatmap 1.6 s and lifelines 1.5 s, 60 s window lifelines 0.3 s. The
  heatmap finds its window by bisection and lifelines stop at the first
  order admitted after it.
- Not in AG3: trades, the flow strip and news/true-value bands (AG6, AG16).

### 8.5 AG4 done note (2026-11-27)

- `audit/service/forensics.py`: `attach` reads `forensics/findings.json`
  beside the collection (AGF12), copies it into the snapshot
  (`forensics.json`), hashes it (the hash is part of the snapshot id) and
  compares its audit `inputs` with the pinned files (name, bytes read,
  SHA-256; AGF11). Capability `forensics`: available for a matching report,
  else `NOT_ATTACHED`, `REPORT_UNREADABLE` or `DIFFERENT_INPUTS` (new reason
  codes). The descriptor's `forensics` block holds hash, size, tool
  version, trade cut, checks per status, inputs, `inputs_match` and
  `differing`; never the report's host path.
- `/findings`: a matching report's FAIL (`error`), ERROR (`warn`) and
  SKIPPED (`info`) checks are consistency-lane rows (`origin: forensics`,
  `code: SIM_FORENSICS`, `check` with id, oracle, title, status,
  violations, note, samples and `scope`: the stores it needs and the trade
  cut), read from the pinned copy and sorted after the replay's findings of
  the same severity. PASS and INFO are never findings; `forensics.statuses`
  counts every check. A report on other inputs is shown on the descriptor
  and not merged.
- Contract: `AuditFinding.episode`, `receipt_ts` and `source` became
  nullable and it gained `origin` and `check`; `AuditFindingPage` gained
  `forensics`; `AuditSnapshot` gained `forensics`; five schemas added. No
  client reads these routes yet (the GUI is AG5). REST chapter and the
  reference manual's `pm-sim-forensics` section updated.
- World: the `forensics_report` variant writes beside the data dir, where
  the tool's default puts it.
- Measured: negligible, as planned (one small JSON file; hashing the inputs
  in `pm-sim-forensics` is one read of the trail and stores per run).
- Not in AG4: the `forensics_import` job (AG9); a report that read a torn
  active file does not match its snapshot (the snapshot leaves the partial
  line out), which is `DIFFERENT_INPUTS`: run the tool on a stopped sim.

### 8.6 AG5 done note (2026-11-27)

- `web-apps/audit-gui` (`pm-audit-ui`), scaffolded from clearing-gui:
  `apps/web` (React, React Router, TanStack Query, Zustand, Zod, Tailwind),
  `apps/serve` (static server with the same-origin `/api` proxy),
  Dockerfile, compose, Makefile, `.env.example`, README. Ports 8097
  (served) and 8197 (Vite). Shipped everywhere a GUI ships
  (`tests/test_deployment_guis.py` requires it): the five compose files
  (source, released, simulation, GUIs-only), the docker Makefile's lists,
  URL lines and `dev` hints, `edumatcher.sh`'s container lists, URL line and
  firewall range (8090-8097), the GHCR workflow's two matrices,
  `mkghrelease.sh`, `mkbld.sh`'s version loop and `web-apps/Makefile`.
- Login probes `GET /api/v1/status` and keeps an ADMIN key only, in
  memory; TRADER, MARKET_MAKER and read-only keys are refused with a
  message saying why. Logout drops the key, the snapshot and the cache.
- Top bar: wordmark and About (the shared AboutButton), the collection
  picker (ids only; an unreadable collection is listed with its reason and
  cannot be chosen; choosing one is `POST /snapshots`), the "Historical
  snapshot" label (id, records to ...), Explain, font size, the gateway's
  state, log out.
- Shell: the seven workspaces in their design groups (Triage, Investigate,
  Trust, Conclude); the six not built say "Not in this release" with their
  question. The evidence banner sits above every workspace: receipt-clock
  extent, records, runs, recorder gaps (the replay's `ESEQ_GAP`; "at least"
  past one page; "no recorder gap" only for a measured zero), manifest
  (AGF13), forensics statuses, torn tail, unavailable capabilities with
  reasons. It cannot be folded while the manifest failed or an attached,
  matching forensics report has a FAIL or ERROR.
- Tests (Vitest, 53): login, shell, picker, banner, a contract test
  holding the four schemas the GUI reads to `spec/rest/openapi.json`, and
  the serve contract. Python: a manifest-state test (absent, verified,
  tampered).
- `make -C web-apps/audit-gui build test typecheck` green. The image built
  with podman serves the SPA (fallback for workspace paths) and proxies
  `/api/*` with the key to `API_PROXY_TARGET`, checked against a stub.
- Bundle: 433 kB JS (134 kB gzip), 14 kB CSS. No chart library yet; AG6
  loads ECharts on demand.
- Not in AG5: help drawer and help text, and the operator guide chapter
  (AG7, R0 acceptance); venue timezone and time controls (AG10).

### 8.7 AG6 done note (2026-11-27)

- Market workspace (`/market`): one symbol × time canvas drawn with
  ECharts (AGF15) from the AG3 read models. Three stacked grids share the
  receipt-clock time axis: the phase band; heatmap cells (bid and ask hues,
  opacity by displayed depth), hatched masks (gap, halt) with a tooltip
  naming the reason and what it means for the cells, lifelines (thickness
  by displayed quantity, dashed while a stop is held, the selected one
  thicker), end glyphs (● filled, × owner cancel, ⊗ system cancel,
  ◌ expired, ▸ still resting, … cut by the window), trades (▲ buyer- and
  ▼ seller-initiated, ◆ auction; never colour alone); the signed flow
  strip per heatmap bin.
- Table equivalents: a legend with every mark in words, the masks list,
  the cadence line, and the lifelines as a keyboard listbox (arrows,
  Home/End, Enter) with each end reason in text; aggregated lifelines show
  the per-level table and say to brush a shorter interval.
- The URL is the state: `symbol`, `from`/`to` (epoch ns), `order`/`run`/
  `tab`. A brush or a click pushes history, so Back/Forward restore the
  interval and the drawer. Interval changes are debounced (150 ms): one
  heatmap and one lifeline request per settled interval.
- Order drawer: Story (pm-audit-replay's narration, `run_id` from the
  lifeline), Checks (the episodes' findings, or "No finding on this
  order's episodes."), Raw evidence (the order's records with topic,
  payload and `file:line`).
- Backend: descriptor `symbols` (AGF16); the AG0 engine stub answers an
  ADMIN's roster request so `/status` serves the GUI login.
- Tests: Vitest 81 (option builder: cells, hatching and tooltips, glyphs,
  trade shapes, selection, the custom-series encodings; page: click opens
  story and raw lines, brush sets the URL with one request per read
  model, text equivalents, keyboard, Back/Forward, masks list, 409 reason,
  aggregation, symbol switch; contract test for all 8 routes read). The
  option builder's tests were written first but first run with the
  builder. Browser: `tests/test_audit_gui_e2e.py` (`-m e2e`) walks AU-0 on
  the world with a planted gap and a forensics report: masks with reasons,
  cadence, recorded end reasons, lifeline -> story -> raw lines, Back/
  Forward, SKIPPED/ERROR shown as such, same-origin only. Passed first run.
- Found in the browser, fixed and pinned by tests: ECharts reads a custom
  series' `data[1]` as y unless `encode` says otherwise (the flow strip's
  axis ran to 1.8e12); an item's `opacity: 0` also hid its label (the end
  glyphs); phase labels overlapped where a phase lasts seconds.
- Bundle: main 465 kB (145 kB gzip); ECharts one lazy chunk, 514 kB
  (173 kB gzip), loaded only by Market.
- Not in AG6: in-app help (AG7); Replay mode and illustrations (AG21/22);
  a chart-bucket drill to its events and the market-context drawer tab
  (AG12); news and true-value layers (AG16).

### 8.8 AG7 done note: R0 acceptance and holistic review (2026-11-27)

**AU-0 acceptance (design §11)**, on the recorded world with a planted gap
and a `pm-sim-forensics` report, in headless Chrome against the real
gateway (`tests/test_audit_gui_e2e.py`, `-m e2e`) and the API tests:

| Check | Evidence | Result |
|---|---|---|
| Heatmap columns match recorded observations | `test_heatmap_cells_are_the_recorded_displayed_depth` (both scales, cell by cell against the raw `book.*` lines); the browser draws the canvas with the cadence line | met |
| Gaps hatched | API: gap mask from the last record before to the first after, no cells; browser: "Records lost (gap)" with its reason in the masks list and hatched on the canvas | met |
| The halt hatched | API and browser: "Halt (ADMIN_SYMBOL)", the observed book kept | met |
| Each lifeline's start, end and end reason match the recorded lifecycle | `test_lifelines_match_each_orders_recorded_life` (all 36 named orders, from the raw lines); browser: owner cancel, expired, still resting and `SELF_MATCH_PREVENTED` read from the list | met |
| Clicking a lifeline opens the right story and raw lines | Browser: a real mouse click on the GTC bid's bar opens its drawer (AGF18); the list opens `layer_1`'s story and its raw `order.cancelled.TRADER02` with `audit.log:` lines | met |
| Forensics SKIPPED/ERROR never render as PASS | API: own states in the consistency lane; browser banner: "1 SKIPPED", "1 ERROR", and the banner cannot fold | met |

No P1 finding is open. The P2 findings of this review (AGF17-AGF19) are
fixed; AGF5 (first-read reconstruction in the API process) stays for AG9.

**Review** of AG0-AG6 against the design and the code: AGF17-AGF26. Five
came from driving the real canvas in Chrome (AGF18-AGF21 and the AG6
browser fixes): the jsdom tests stub ECharts, so the browser journey is
where the canvas's behaviour is tested. Checked and found right: the story
route's documented prefix rule (`reader.episodes_by_anchor` resolves an
unambiguous prefix, refuses an ambiguous one); the error envelopes and
reasons against the REST chapter; no route accepts or returns a path.

**Help**: a Help drawer (clearing-gui's) with Getting Started, Evidence
banner, Market canvas, Order drawer, and Clocks & units; the mark and mask
wording comes from the same constants the canvas uses, and a test holds
every glyph and mask in the help text. The help tests were run first with
the content in place.

**Docs**: operator guide chapter `090-audit-gui.md` (running, pinning, the
banner, the canvas and drawer, diagnosis, load, limits); the GUI lists in
17 pages (AGF24); design corrected where the code is right (the
observation validity rule with the uncross and the run end, halts keep
their cells, the two further end glyphs).

**Design updated**: §3.2, §9.4 (above). Still open for R1: AGF5, AGF25,
AGF26.

### 8.9 AG8 done note (2026-11-27)

- World variants (AG0 extended): `legacy` (every line without its
  `[seq= eseq= msg= ...]` section, as pm-audit wrote before envelopes),
  `rotated` (64 KiB parts: the day closes into `audit/audit-<day>.<n>.log`),
  `retired` (archived, then pm-audit's `apply_retention`: tombstone, archive
  gone), `missing` (archived, then the archive deleted by hand).
- Descriptor catalogue (`audit/service/snapshot.py`): each file's `day`;
  `days` (`retained`, `unmanifested`, `unsealed`, `retired`, `missing`, with
  files and `content_ok`); `manifest` with `chain_ok`, `content_ok`,
  `anchor` (null: no anchor configured), `checked_at` and each problem's
  `kind` (AGF27); `runs` with `run` (the replay's numbering, AGF28),
  extent, records, envelopes and `ordering` (`eseq`, `legacy`, `mixed`).
- Tests (`tests/test_audit_service_catalogue.py`, 15): each manifest state
  and the four distinct (scenario 5); a changed archive fails content, an
  edited entry the chain; retired and missing days; rotated parts unsealed
  and read whole and in order (the same records as the unrotated trail);
  a part changed after the snapshot is `SOURCE_CHANGED`; the torn tail;
  per-run extents equal to `/events`; legacy ordering and `NO_ENVELOPES`;
  a run reset never joins stories (scenario 4); reads never change a byte
  of the collection (archived and rotated). Five passed on first run: the
  behaviours (source mutation, torn tail, run separation, read-only reads)
  existed since AG1-AG2 and are now pinned per variant.
- API: `days`, the new `runs` and `manifest` fields; OpenAPI example and
  REST chapter; the GUI's schema follows (contract test).
- Measured: verifying the archived world's manifest takes 1 ms of a 6 ms
  pin (15 kB archive). Verification reads every archive (O(retained
  bytes)); AG9's `verify` job takes it out of the pin.
- Not in AG8: the Integrity & Coverage workspace that shows the catalogue
  (AG11); per-symbol/topic scope of a gap (AG11); external anchoring (no
  anchor source is configured, gate D1).

### 8.10 AG9 done note (2026-11-27)

- `audit/service/jobs.py`: the job store (`data/audit-gui/jobs.db`):
  states `queued/running/succeeded/failed/cancelled/unavailable`, stage,
  progress (`(done, total)` once the total is known, else None), heartbeat,
  reasons (`WORKER_LOST`, `TIMEOUT`, `CANCELLED`, `JOB_ERROR`, `DISK_LOW`,
  `NOT_ATTACHED`, source reasons); identical active requests share a job;
  stranded jobs are failed on the next job read.
- `audit/service/worker.py`: the worker process (`python -m
  edumatcher.audit.service.worker STORE`), started by the gateway on the
  first job and stopped with it (and exiting if its parent goes); one job
  at a time, a heartbeat every second, an hour per job, 4 GiB address
  space, 512 MiB free disk; scratch removed on every ending (and by the API
  for a lost job). Kinds `prepare` (build and publish the next generation;
  `force` rebuilds), `verify` (re-hash the pinned files, manifest and days
  now), `forensics_import` (AGF30).
- `audit/service/build.py` and `generations.py`: a generation holds
  `events.db` (canonical rows, zlib, with filter columns), `replay.db`,
  `market.db` (the market model, dumped by the worker, loaded per symbol by
  the API) and `meta.json`; built in scratch, renamed into place, then
  `CURRENT` replaced; the current and previous generations are kept.
- `audit/service/session.py`: `AuditService` reads only through a
  `GenerationView`; before the first generation every read is
  `409 NOT_PREPARED` with the job; cursors carry their generation, so a
  rebuild never moves a listing, and a removed one is
  `409 GENERATION_EXPIRED` (scenario 8). `POST /snapshots` queues
  `prepare`; the descriptor reports `generation` and `prepare`.
- Routes `POST /jobs` (202), `GET /jobs/{id}`, `POST /jobs/{id}/cancel`,
  `GET /results/{id}`; codes `NOT_PREPARED`, `GENERATION_EXPIRED`,
  `UNKNOWN_JOB`, `JOB_NOT_SUCCEEDED`; OpenAPI, REST chapter.
- GUI: the picker follows the `prepare` job (stage and progress, polled
  each second only while active), opens the snapshot when it succeeds, and
  offers Retry with the reason when it does not.
- Tests: the job store's 9 tests were written first; the worker and job API
  tests (19) after the code, as recorded evidence: each kind 202,
  de-duplication, 400 for unknown kinds and options, reads wait for
  `prepare`, rebuilds keep the previous generation, a cursor stays on its
  generation and an expired one says so (scenario 8), cancel and time-out
  publish nothing and leave no scratch, a failed rebuild keeps the last
  generation and a retry is clean (scenario 10), `DISK_LOW`, `verify`
  finds a changed part, `forensics_import`; with the real worker process:
  killing it fails the job `WORKER_LOST` and removes its scratch, and with
  the replay pipeline and market build poisoned in the API process every
  read still answers (the API never reconstructs). The browser journey
  runs against the real worker.
- Measured (base world with a run reset, 425 records): pin and queue
  13 ms, prepare 61 ms, job read and submit 0.5 ms (acknowledgement well
  under 1 s; heartbeat every second, a test sees a second beat within
  3 s). Generation 1.1 MB for a 216 kB trail (AGF32).
- Not in AG9: pinning as a job (AGF29), snapshot expiry (AGF32), per-job
  configuration of the limits (constants and worker flags for now).

### 8.11 AG10 done note (2026-11-28)

- `audit/service/filters.py`: the typed grammar.
  - Clauses are `field op value`: `:` is equals (prefix for `topic`), and
    `< <= > >=` compare.
  - After `:`, a comma list gives alternatives; a quoted value keeps spaces
    and commas; a field may appear twice only to bound a range.
  - Field types: id, prefix, enum (any case), ordered enum (`severity`),
    int, duration (unit required), time (ISO-8601, UTC without an offset,
    or epoch ns).
  - Bounds: 500 characters, 12 clauses, 20 values.
  - One registry per route: events, findings, lifelines. `/analyze` (AG12)
    will reuse it.
  - A parsed `Filter` is canonical: clauses sorted, values as read, one
    `text` and one `digest`.
  - Unknown fields and values raise `FilterError`, carrying the clause, the
    `term` it refers to and suggestions (difflib).
- Routes:
  - `q` on `/events`, `/findings` and `/market/{symbol}/lifelines`. The
    routes' own parameters are clauses of the same filter, so `?symbol=AAA`
    and `q=symbol:AAA` share cursors; naming one field in both is 400.
  - Every filtered list returns `filter` (the chips) and `total`. Events
    count exactly up to 10,000 and say `lower_bound` beyond; findings and
    lifelines are always exact.
  - `/events` filters compile to bound SQL only. New columns `ts` and
    `run`, and the `event_gateways` table (AGF33).
  - Lifelines are filtered on the order's own attributes (AGF38).
  - Stories: `AMBIGUOUS_ID` with matches (AGF34).
  - `audit/service/reproduce.py` builds the `reproduce` block on the five
    snapshot reads (AGF35-AGF37).
- GUI:
  - A filter bar on Market's lifelines, with `q` in the address bar.
  - The server's clauses appear as removable chips, with the match count.
  - A refused filter shows its reason, and each suggestion is a button that
    replaces the refused term. A refused filter is never retried.
  - Help: a Filters topic. A Python test holds its field and value list to
    the server's registry.
  - Schemas: `filter`, `total` and `reproduce`; lifelines lost `gateway`.
- Tests were written before the code:
  - grammar: 29;
  - routes: 26, including:
    - injection attempts in four fields (0 rows, table intact);
    - `%` and `_` as literal prefixes;
    - cursor stability and binding;
    - totals with a patched cap;
    - lifelines against `LIVES`, phase against the heatmap's spans;
    - prefix matches with a patched cap;
    - every route's `reproduce.api.url` re-issued gives the identical body;
    - the story and findings command lines run in a shell, yielding the
      same episodes and findings;
  - GUI: 3 Vitest tests;
  - the browser journey now refuses a misspelled field, takes the
    suggestion, and lists exactly TRADER02's three layering offers.
- Also fixed: the REST chapter's audit intro still said reconstruction runs
  in the gateway (stale since AG9).
- Not in AG10: Copy as API/CLI and filter bars elsewhere (AGF39), `as_of`
  and scope (AGF25), time controls and timezone (AGF26).

### 8.12 AG11 done note (2026-11-28)

- `audit/service/coverage.py`: a pin-time tally fed by the describing pass.
  - **Gap map:** each `eseq` break within a run (`gap` or `discontinuity`),
    with the records either side, `file:line`, and its scope and `affects`
    (AGF42).
  - **Re-run eligibility** by the re-run's own rules, in checking order:
    `sequenced`, `engine_start`, `run_config`, `whole_sequence`,
    `recorder_continuous`. Each is `met`, `missing` or `unknown`, with
    detail and where it first fails. `earliest_missing` is the first to fail
    in the trail. The queue needs the re-run.
  - The capabilities take their reasons from it (AGF40).
  - Records' files are relative names in the describing pass, so no host
    path reaches a gap.
- `GET /snapshots/{id}/coverage?generation=`: the four kinds of confidence
  as separate blocks, with no top-level verdict.
  - `integrity.state` is `failed`, `checked_unanchored`, `checked_anchored`
    or `absent`, never "verified". It includes the retained files now
    (AGF43) and the latest `verify` job's findings.
  - `coverage` holds the runs, the gap map, `torn_bytes`, and the replay's
    evidence codes with count and first occurrence, read from the index.
  - `links` holds `stated_links` per confidence and envelope coverage.
  - `behaviour` is `NOT_IN_RELEASE`.
  - Also `clocks`, `eligibility`, and `index`: what built the generation
    beside the gateway's version, rules and detection, `stale` with reason,
    and the latest `prepare`.
  - The generation is pinned by the parameter, and `reproduce` names it.
- The descriptor (`/snapshots/{id}`) gains `gaps` and `eligibility`.
  OpenAPI examples are taken from the `gap` world's real answer. REST
  chapter, operator guide, help topic.
- GUI: the Integrity & Coverage workspace.
  - Sections in this order: Integrity, Coverage, Link confidence,
    Behavioural strength, Clocks, Re-run and queue, Read model.
  - Verify now and Rebuild run the real jobs and follow them.
  - The page opens on the current generation and keeps it in the URL. A
    newer one is offered ("Show generation N") and never switched to.
  - Request re-run is disabled; its title names the earliest missing
    prerequisite.
- Tests were written before the code:
  - API: 26, including parity with the real re-run on eight variants; an
    unknown-scope gap made by deleting a once-only topic's message; a failed
    manifest and a changed part never "verified"; a pinned generation
    across a rebuild; stale by version.
  - GUI: 9 Vitest tests.
  - The browser journey adds the Integrity leg with the real worker
    (AGF44).
- After upgrading, delete `data/audit-gui/` (AGF45).
- Also fixed: AG10's form-submit test (AGF46), and the flicker that lost a
  followed job (AGF47).

### 8.13 AG12 done note (2026-11-28)

- Build: `explorer.db` holds one row per episode of the index, in opening
  order.
  - Each row has the replay's summary, its findings (count, worst, codes),
    its weakest link, its records' unknown flags, and for an order its
    lifeline's side, type, end, lifetime and phase at admission
    (`MarketModel.orders`).
  - `events.db` gains each record's sort key, so an episode's records can be
    found.
- `GET /episodes`: the episodes filter grammar, the window, censoring and
  `raw`.
  - The new `EPISODES` field set: kind, outcome, gateway, symbol, id, chain,
    code, severity, confidence, run, plus the order fields.
  - The filter compiles to bound SQL; ordered fields compare by rank.
  - `from`/`to` list the episodes overlapping the window, marking
    `start_censored` and `end_censored`; the outcome and findings stay the
    whole snapshot's (scenario 3).
  - `raw` is the `/events` scope: gateway, symbol, run and the window kept,
    the rest dropped.
  - `total` and cursors work as on the other lists.
- `GET /episodes/{id}`: the episode, its own findings with lanes, and its
  records in full with their roles.
- `GET /graph`: breadth first, depth 1 by default and at most 3, at most 200
  nodes.
  - Each link is marked `recorded`; each node has `level` and `more`, and
    the response has `omitted` and `truncated`.
  - `recorded_only` is the option of AGF49.
- `POST /analyze`: the metric registry (`audit/service/metrics.py`, stubs
  for AG14).
  - Measures: `orders`, `owner_cancel_rate`, `median_lifetime`.
  - Dimensions: gateway, symbol, phase, type, side, end, run.
  - Each cell has `drill.q`, the `/episodes` filter of its rows.
  - Measures and dimensions are validated in the route: `measure`,
    `dimensions`, `dimensions.N`. `q` may not name `kind` or a grouped
    field. Window nanoseconds are accepted as decimal strings.
- GUI Explorer workspace:
  - Tabs: Episodes, Raw, Pivot. The filter bar is shared with Market
    (generalised). Censoring markers and unknown badges on rows.
  - The Raw scope notes what was dropped. Pivot cells open their rows.
  - The episode drawer has Story, Causality (`CausalityPanel`), Market
    context, Checks and Raw evidence.
  - Market: Open in Explorer (symbol and interval), and a Causality tab in
    the order drawer.
  - A help topic and the operator guide section.
- Tests were written before the code:
  - API: 22, including:
    - the list equals the replay index's episodes and kinds;
    - grammar cases from `LIVES`;
    - scenario 3 on layer_1;
    - the Raw scope's events;
    - injected unknown topic and enum;
    - graph bounds, labels and the cap (patched);
    - owner-cancel rate by gateway × phase against the script's
      phases and `OWNER_CANCELS`;
    - every cell of three measures drills to its rows;
    - validation fields;
    - reproduce;
    - a window sent as strings.
  - GUI: 9 Vitest tests.
  - The browser journey adds scenario 3 (a window read from the gateway),
    a Pivot cell drilled to exactly its rows, and Causality.
- The contract test reads a route's POST when it has no GET (`/analyze`).

### 8.14 AG13 done note (2026-11-28)

- API:
  - `/findings` rows carry `pos`, their episode's `symbol` and `gateway`,
    and `recurrence`. The page carries `rules` (detection, index rules
    version, built-by version).
  - `GET /findings/{pos}?generation=` returns the finding and its evidence
    card: claim, not established, counter-explanations (gap-aware), rule
    and measurement (an imported check's record), the episode and the
    source lines.
  - The wording is in `audit/service/claims.py` (AGF54). REST chapter.
- GUI:
  - Findings workspace: lane tabs with counts, the behavioural lane as a
    "not available in this release" status, the findings filter bar, rows
    with scope and recurrence, the rules line, paging by cursor in the URL.
  - The evidence card drawer is addressed by `finding` and `generation`.
  - Evidence basket (`useBasketStore`): kept in browser storage, with a
    right rail and a top-bar toggle. Pin buttons in the card, the Explorer
    drawer, Market's order drawer and Integrity's gap rows; `b` pins what is
    open. Items from another snapshot are flagged.
  - Deep links (`lib/deeplink.ts`) carry snapshot and basket. They are
    applied and dropped from the address on arrival, and the login returns
    to the linked view (AGF55).
  - Help topic, operator guide section.
- Tests were written before the code:
  - API: 8, including every code has a card, window-edge counters, row
    positions and recurrence, card contents, the gap counter (and none
    without a gap), a forensics card, generation pinning.
  - GUI: 10 (findings 5, basket and deep links 5), including a fresh
    session restoring snapshot, scope, cursor, drawer and basket, and no
    key in the link.
  - The browser journey adds a consistency card naming the gap, a pin,
    and the deep link opened with a full load and a new login.

### 8.15 AG14 done note (2026-11-28)

- `audit/service/aggregates.py` writes `aggregates.json` once per
  generation, built by `prepare` from the canonical facts and the market
  model's lifelines:
  - executions once per (run, trade id), with duplicates reported;
  - per gateway: commands per family, executions (a self-trade once),
    admitted orders, quote legs, owner cancellations, system cancellations
    by reason, open orders, the lifetime median with n and censored, and
    per symbol the bought and sold shares and ticks, admitted shares under
    the policy, executed shares and orders;
  - per symbol: executions, volume, value in ticks, the price range,
    orders, legs, cancellations, gateways and the recorded scale.
- Lifelines gain `quantity` (the largest quantity carried); their
  attributes gain `reason`, `quantity`, `filled` and `quote`.
- `audit/service/metrics.py`: the versioned registry (`VERSION`, 12
  metrics with label, unit, definition, formula, denominator and policy),
  `money` (exact `Decimal` at the recorded scale) and the row builders.
  Ratios with a zero denominator are null with their numerator.
- Routes: `GET /summary`, `/participants`, `/participants/{gateway}` and
  `/symbols`, each with `metrics` and `metrics_version`. OpenAPI examples
  come from the base world (command keys via generated constants), and the
  REST chapter documents them.
- `rerun.command_topics` made public (AGF63).
- Tests were written before the code: 13, against the world's tables.
  - Scenario 1: execution counts, and each gateway's own side per symbol;
    a replayed trade record is counted once and reported as a duplicate.
  - Scenario 6: owner cancellations per gateway; system cancellations by
    reason equal `SYSTEM_CANCELS`; MM01's quote replacements and halt
    cancel apart; requests are not cancellations.
  - Ratios: the cancelled-order rate's cohort and censored count;
    message-to-trade null for OPS01 with numerator 0; the fill ratio counts
    amend_bid at 100, not 60.
  - Lifetimes are right-censored, and no quantity is summed across symbols.
  - Scenario 2: AAA at 2 and BBB at 4 decimals, exact money; with BBB's
    scale stripped, ticks are kept and money is null with `NO_TICK_SCALE`.
  - Every metric has its definition.
- No GUI in AG14: Overview and Participants (AG18) will read these routes.

### 8.16 AG15 done note (2026-11-28)

- `audit/service/quality.py`: the window is cut at every observation,
  gap, halt and phase boundary, and each piece is counted once as gap,
  halt, unobserved, other phase, one-sided or eligible.
  - The time-weighted quoted spread, depth within N ticks and two-sided
    presence are taken over eligible time, with a breakdown per phase.
  - Taker-side benchmarks against `mid(t-)` (AGF66): effective spread, and
    per horizon price impact and realized spread, each share- and
    trade-weighted. Auction prints are counted, not benchmarked; trades
    with no mid before or after, or not covered, are counted.
- The market model keeps each symbol's executions (once per trade id
  within its run) and gains `quality()`; `Observation` and `Span` are
  public names.
- `GET /market/{symbol}/quality`: window, enumerated horizons
  (100ms-60s), depth 1-20. Six quality metrics are in the registry.
  REST chapter; the OpenAPI example is from the gap world.
- Tests were written before the code: 9.
  - Unit: one long quote and nine short ones give 2.09 time-weighted, not
    the event mean 9.2; the partition adds up; effective, impact and
    realized follow the formulas; an uncovered horizon is excluded.
  - Gap world:
    - scenario 11: the excluded gap and halt durations equal the
      heatmap's masks, and eligible plus excluded is the window;
    - auction prints are counted and never benchmarked;
    - every effective spread is recomputed from the raw records;
    - horizons, depth, units and validation;
    - a narrower window.
- After upgrading, rebuild prepared snapshots: market.db gained a `trades`
  column (as AGF65).

### 8.17 AG16 done note (2026-11-28)

- `audit/service/simcontext.py` pins `market_sim_news.db` from beside the
  trail (AGF72) into `sim_context.db`, with its source, row hash, counts,
  simulator-clock extent, `evidence: false` and the clock offset (AGF70).
  The hash is part of the snapshot id, and the descriptor carries the pin.
  The `sim_context` capability is on when it is pinned.
- `market_sim.news_history.read_value_jumps`: a read-only helper beside
  `query_news`, which is reused for news (resolutions included), so no SQL
  is copied.
- `GET /context?kind=news|value|preset|scenario_label`: symbol and
  simulator-time filters and a pre-publication window (1s-60s); `preset`
  and `scenario_label` answer 409 with stable reasons. New reason
  `NO_PRESET_MAPPING`.
- The evidence banner says when simulator context is attached, that it is
  not evidence, and that its clock offset is not measured.
- REST chapter, operator guide; OpenAPI examples from the `sim_context`
  world.
- Tests were written before the code:
  - API: 10, including:
    - the pin and its provenance;
    - news on its own clock, stamped as the world wrote it, with
      resolutions;
    - pre-publication disabled at every window;
    - the measured-offset rule (unit);
    - value jumps;
    - filters;
    - the pinned copy read after the live one is emptied;
    - no database: 409 `NOT_ATTACHED`;
    - preset and scenario: 409;
    - a trader key refused.
  - GUI: 1 banner test (with and without context).

### 8.18 AG17 done note (2026-11-28)

- The market model's executions carry their canonical key and both
  gateways; it gains `symbol_trades`, `masks` (gaps and halts, clipped as
  the heatmap shows them), `symbol_names` and `scale`.
- `audit/service/flows.py`:
  - pairs (trades, volume, value, seller and buyer shares) per symbol;
  - non-empty buckets;
  - frames: trade frames in canonical order with `net` (`flow_ring`) or
    cumulative `pairs` (`sankey`), freeze frames for gaps and halts,
    skipped idle spans (over 5 s), and over the budget equal buckets
    flagged `bucketed` (AGF75).
- `GET /flows` (symbol optional, buckets 1s-1h, at most 2,000) and
  `GET /frames` (`flow_ring`, `sankey`, `news_absorption`, AGF77). Two
  flow metrics in the registry; REST chapter; OpenAPI examples from the gap
  world.
- Tests were written before the code: 12.
  - Flows equal `EXECUTIONS` per (seller, buyer, symbol), each trade once
    (scenario 14); shares of both sides; value at the scale; buckets add up
    to the window; validation.
  - Frames:
    - one per `/events` trade record, same keys and order;
    - the ring agrees with the flows on every pair, and its final net
      with the table;
    - the Sankey ends at the flows;
    - idle spans listed;
    - the gap world's gap freezes the playback at the heatmap's mask,
      with trades either side;
    - over a patched budget, bucketed with the same totals and net;
    - news absorption unavailable (`NOT_ATTACHED`, then
      `CLOCK_OFFSET_UNKNOWN`);
    - validation.
- After upgrading, rebuild prepared snapshots: market.db trades gained
  their key and gateways.

### 8.19 AG18 done note (2026-11-28)

- **Backend:**
  - `GET /activity` (AGF78), with refused entries recorded by the market
    model;
  - an `outcomes` funnel per gateway in `/participants` (AGF80), from the
    lifelines and the refused entries;
  - per-gateway maker, taker and auction roles in `/flows` (`gateways`);
  - `symbol:` and `gateway:` in the findings filter (AGF86);
  - three metric definitions (`activity`, `outcomes`, `roles`);
  - REST chapter sections and OpenAPI examples.
  - World variant `reject`: an order after the close, refused
    `MARKET_CLOSED`.
- **GUI:**
  - Overview: tiles with scope and counting basis; the strip, whose
    brush opens Market; Needs review; evidence limitations; symbol
    activity; What changed? unavailable.
  - Participants: a ranked list; a profile with six tabs (definitions and
    sample counts, the funnel, net traded in window, the pair table and
    directed matrix, VWAP and fill ratio); Pin; Open in clearing (AGF81).
  - Compare mode from two to four pinned gateways: coverage differences
    first, metrics side by side, funnels on one scale, inventory paths on
    shared axes.
  - Market's Analyse tabs: Quality, Participants, Levels, Patterns (R2)
    and Events & checks.
  - The clearing GUI's trades view reads `symbol`, `from` and `to` from
    its URL.
  - `EChart` takes optional click and brush handlers; ECharts registers
    bar, line, legend and mark-area parts.
- **Tests, written before the code:**
  - Python, 11: the strip's layers equal the world's tables (orders,
    executions, cancellations, refusals), with phases, the halt, the
    gap, news reasons and validation; the funnel equals `LIVES` per
    gateway with its partial fills, and the refused entry with its code;
    roles equal the `/events` aggressor sides; findings scoped by symbol
    and gateway.
  - Vitest, 21 new: Overview 6, Participants 9 (list, tabs, funnel,
    inventory, counterparties, clearing link, pin, compare twice), Market
    Analyse 6; one clearing GUI test. The browser journey adds the
    Overview's tiles and a real brush on the strip, journey 10.2 (Analyse
    Participants, Levels, Events & checks to the Explorer) and journey
    10.3 (the BBB matrix against `EXECUTIONS`, the inventory path's last
    net, the funnel, compare mode).
- **Found by the browser:** the strip's brush needs `toolbox: []` like the
  canvas's, and a chart below the fold must be scrolled into view before
  it can be dragged.
- After upgrading, rebuild prepared snapshots: market.db and
  aggregates.json changed.

### 8.20 AG19 done note (2026-11-28)

- **Backend:** `flow_ring` frames carry the cumulative pair flows as well
  as the net (AGF88). REST chapter and example updated.
- **`IllustrationPlayer`:**
  - controls: first, step back, play/pause, step forward, next trade and
    speed;
  - the cursor in the URL (`frame`), shared with the frame table;
  - the caption under the cursor and a running clock;
  - the "Recorded" source badge in both views;
  - the "×N speed, idle periods skipped (…)" label and the skipped spans;
  - freeze frames hold the last state under a hatched "no data" overlay,
    with no easing;
  - easing of at most 150 ms;
  - the static final state and the table by default for reduced motion
    and keyboard-only users (AGF90);
  - a bucketed notice;
  - the timing in AGF92.
- **Illustrations:**
  - the flow ring: ECharts `lines` edges with a particle effect for the
    trade under the cursor, gateways on a circle, net-in-window bars, no
    cycle highlighting;
  - the sliding-window Sankey (AGF91). Both are in Participants ›
    Counterparties (`illustration=`).
  - The news absorption panel in Market, with simulator context, says why
    it is unavailable.
  - ECharts registers `lines` and `sankey`.
- **Tests, written before the code:**
  - Python, 1: the ring's pairs equal `/flows`, bucketed or not.
  - Vitest, 11: the controls move the shared cursor; a gap freezes
    without easing; the compression label and spans; static by default
    for reduced motion and keyboard-only users; the source badge in both
    views; the bucketed notice; the sliding window; the ring's pair
    totals equal the matrix's, with no cycle series; the Sankey; news
    absorption unavailable.
  - The browser journey: the ring and the Sankey draw in real ECharts;
    the frame table has one row per BBB execution plus the world's gap;
    Play advances the cursor; no page error.
- The bundle grew: main chunk 607 kB, ECharts chunk 621 kB (AGF87).
- No stored format changed (frames are computed per request): prepared
  snapshots need no rebuild.

### 8.21 AG20 done note (2026-11-28)

- **Job kinds `rerun` and `queue`:**
  - `jobs.KINDS` has both. The worker runs them through the new module
    `audit/service/rerunjob.py`.
  - The private data directory links the pinned files, checked against
    their hashes, and the pinned engine book (AGF94). The re-run's
    temporary state stays in scratch (AGF99).
  - The re-run eligibility's earliest missing prerequisite makes the job
    `unavailable` with its reason. So does the re-run's own refusal, and
    an unknown order (`UNKNOWN_ENTITY`).
  - Progress is reported every 200 inputs, which also lets cancel and
    timeout stop the job.
- **Results:**
  - `rerun`: the verdict, E1, E2 and E4 counts and samples, commands, the
    first divergence, the symbols diverged at the end, the book check,
    the versions and the note.
  - `queue`: the target, the readings (position, of, shares ahead, the
    orders ahead in priority order, at a better price or not; or a
    level's orders), the verdict and `validity` (AGF95, AGF96).
  - `anonymise` relabels the other gateways (AGF98).
  - `OrderQueue` and `LevelQueue` expose read-only `place`, `ahead` and
    `orders` for these structured results.
- **API and docs:** `POST /jobs` validates the queue options (one order
  or one level; `UNKNOWN_ENTITY` for a level's unknown symbol). The
  `/results` docs and the REST chapter are updated.
- **GUI:**
  - Integrity's **Request re-run** runs the job when the snapshot is
    eligible, follows it, and shows the verdict, the first divergence, the
    book check and both versions.
  - The job and result schemas now include the new kinds, and
    `/results/{job_id}` is held to the contract.
- **Tests, written before the code:**
  - Python, 25:
    - an eligible world re-runs with no difference, every recorded
      command fed and the book compared;
    - an order's queue follows price-time priority (`open_sell_2` second
      of two, 60 shares ahead, behind `open_sell_1`);
    - a level lists its orders in priority order;
    - anonymised labels;
    - refusals: a gap, no configuration and a headless trail, for both
      kinds;
    - an unknown order;
    - a planted divergence on the stop cascade withholds `stop_bid`'s
      later readings and its verdict, while a BBB question stays exact
      (scenario 9);
    - isolation;
    - scratch removed on failure and on cancel;
    - validation.
  - Plus one real-worker test, and Vitest 3 (requested and agreeing, a
    divergence named, unavailable with its reason).
- **Upgrade:** snapshots pinned before AG20 lack the engine book.
  Re-pinning gives a new snapshot id, because the book is part of the
  identity.

### 8.22 AG21 done note (2026-11-28)

- **Backend:** `GET /market/{symbol}/book?at=` (AGF100) via
  `MarketModel.book_at`. REST chapter section, example, route lists.
- **GUI, Market's Analyse | Replay toggle (`mode=replay`):**
  - the cursor (`at`, `key`) drawn on the canvas, which a click moves;
  - the transport bar: step by event, trade, phase, episode or finding;
    the arrow keys; seek by order id, trade id, record key or time; a
    labelled idle skip;
  - the book at the cursor (ladder, age, ended-by, no implied queue);
  - the Records pane (cursor row, Enter moves it, Story);
  - the Recorded, Reproduced and Queue explanation tabs (`rmode`), each
    with a persistent label. Reproduced runs a `rerun` job (`rjob`) and
    shows its verdict, with a divergence as a banner placed against the
    cursor.
  - Queue explanation runs a `queue` job (`qjob`, `qorder`) for the order
    under the cursor and gives the reading at the cursor. Past the first
    divergence it shows a "not determinable" banner, no reading and no
    verdict; a failed job shows its reason; an ineligible snapshot shows
    "not determinable" with its reason.
  - Job progress and Cancel; reverse seeks read the cached result
    (AGF101).
  - ECharts registers the mark line.
- **Tests, written before the code:**
  - Python, 6: the observation and its age equal the last `book.AAA`
    record; no observation is carried past a phase change; a halt keeps
    the book; a gap ends it; none before the first; validation.
  - Vitest, 14: stepping by each unit; seek by order id with its story;
    seek by time and a refused seek; keyboard-only stepping and the
    Records pane; the idle skip; the book's age and source; an ended book
    without a stale ladder; the mode labels; a diverged re-run as a
    banner; the queue at the cursor and a reverse seek with no second job;
    not determinable past the divergence; a failed job; progress and
    cancel; an ineligible snapshot.
  - **Exit criterion, journey 10.1, in the browser:** a second, gap-free
    collection. The GTC bid is sought by id; its story, the book at the
    cursor and the queue explanation come from the real worker ("still
    resting at the end of the trail", the reading "in its level"). In the
    gapped collection the same question is not determinable, with the
    sequence jump named.

### 8.23 AG22 done note (2026-11-28)

- **Backend:**
  - `audit/service/illustrations.py`: eight frame builders over the
    recorded records, the market model's observations and lifelines, or
    a queue job's readings. A shared freeze merge, bucketing over the
    budget and numbering apply to all.
  - `/frames` gains `gateway`, `order` and `job`, a `state` per frame, a
    `context`, and `reproduced` (AGF106).
  - The `queue` job reads the whole book when given a `symbol` alone
    (AGF107).
  - The market model exposes `observations` and `phase_at`.
- **GUI:**
  - Replay's **Illustrate** layer (`ill`; `igw` for a gateway; `ljob`
    for the ladder's job) plays on Replay's own cursor, through the
    player's new controlled cursor.
  - One option builder per kind: ladder blocks or bars, layering,
    domino (dashed heuristic links), momentum, corridor, auction (curves
    or the indicative alone), SMP and swimlane.
  - Each states its source rule beside it.
  - The Explorer drawer gets a **Messages** tab for an order's swimlane.
  - ECharts gains no new parts (bars, lines, `lines` and mark lines
    were registered already).
- **Tests, written before the code:**
  - Python, 17 tests (26 cases):
    - a gap freezes each of the eight kinds;
    - ladder: recorded bars equal the `book.AAA` records; reproduced
      blocks follow priority (`open_sell_1` before `open_sell_2`); bars
      remain without a re-run;
    - layering holds TRADER02's three layers;
    - momentum follows the trades and their aggressors;
    - domino: links recorded and, without a trade id, heuristic;
    - corridor: thresholds equal the recorded configuration;
    - auction: indicatives and uncross equal their records, and the
      fallback holds;
    - SMP: the resting bid, the incoming sell and the policy;
    - swimlane: the order's records, single-clock deltas, a missing
      message;
    - validation, and over-cap refusal.
  - Vitest, 14: each kind's frame table and gap freeze; the ladder's two
    rules; dashed domino links; the auction fallback; the corridor's
    thresholds; the shared cursor; the swimlane in the drawer.
  - The browser journey draws all seven Replay illustrations and the
    swimlane in a real ECharts, with no page error.

### 8.24 AG23 done note (2026-11-28)

- **Backend:**
  - `audit/service/exports.py`:
    - the `bundle` format: the pinned descriptor, item files with their
      reproduce requests, a summary;
    - the `csv` and `parquet` tables: events, orders, trades and
      participants, with `descriptor.json` (columns, units, tick scales,
      metrics);
    - the shared redaction rules (AGF116);
    - formula-safe CSV cells;
    - `inventory.json` with hashes, redactions and truncations.
  - Each archive is published to `exports/<job>/export.zip` once
    complete.
  - Job kind `export`, with validated options: a format, items for a
    bundle, a scope for the tables, a generation. Without `pyarrow`,
    Parquet is `PARQUET_UNAVAILABLE`; an expired generation is
    `GENERATION_EXPIRED` (AGF117).
  - `GET /exports/{job_id}` downloads the archive (AGF118).
  - `GenerationView.market_model()`.
  - The `audit` extra with `pyarrow`, and `pandas` for dev (AGF114).
- **GUI:**
  - the basket rail's **Export** panel: Evidence bundle (this snapshot's
    items, the others counted), Tables (CSV), Notebook (Parquet);
  - the job followed, with its reason when unavailable, and the archive's
    hash, redactions and cuts shown;
  - **Download** via `apiDownload` (the key in a header).
- **Tests, written before the code:**
  - Python, 17:
    - each bundle item reproduces through its API;
    - an order item is its records;
    - the inventory verifies;
    - truncations are listed;
    - the Parquet export reloads in pandas with its documented columns,
      units and tick scale, ns as integers and ids as strings;
    - without `pyarrow` it is unavailable, CSV still works;
    - CSV formula escaping;
    - no admin key or host path in any archive, with the redactions
      listed;
    - the redaction rules;
    - a trader may not download;
    - an expired generation;
    - validation.
  - Vitest, 4: the bundle's items (other snapshots left out); the
    redactions, cuts and a header-only download; CSV; Parquet unavailable.
  - The browser journey exports the basket through the real worker and
    saves the archive, with no key in any URL.

### 8.25 AG24 done note (2026-11-28)

- **Backend:**
  - `audit/service/debrief.py`:
    - a document model rendered to Markdown and escaped HTML;
    - the notable-episode rules (AGF120);
    - the session report, and one gateway's page under aliases (AGF121);
    - the true value only for a finished session with context (AGF122);
    - SVG clips (AGF123);
    - `run_debrief`.
  - Job kind `debrief`, with strict options `gateway`, `true_value` and
    `clips`; `/exports/{job_id}` serves its archive. Export's `Archive`
    and `records` are public.
- **GUI:**
  - the Overview's **Debrief** panel: whole session or one gateway,
    clips, true value (only with simulator context), then the archive;
  - the shared `JobArchive` component, also under the basket's Export;
  - the top bar's **Views**: starter views and views saved in this
    browser, with save, open and delete.
- **Tests, written before the code:**
  - Python, 9:
    - the report's sections;
    - the notable episodes against the world's tables and records;
    - a gateway page with no other gateway id anywhere, stable aliases
      and no reserve data;
    - the page's figures;
    - the true value enabled, disabled and refused;
    - finished or not;
    - clips with the snapshot id and the badge;
    - an unknown gateway;
    - validation.
  - Vitest, 4: one gateway's page with clips, requested and downloaded;
    the true value disabled without context; saved views round-trip,
    starters, reopen and delete; untrusted stored views dropped.
  - **Journey 10.5 in the browser with the real worker:** the Overview's
    strip, a student's page with clips, its download, then compare mode.

### 8.26 AG25 done note: R1 hardening and holistic review (2026-11-28)

- **Benchmark** (`tools/audit_gui_bench.py`, results in
  `EduMatcher-Audit-GUI-Benchmark.md`): a 10.3-million-record overnight
  simulation trail (25 files, 6.7 GB, 300 symbols, 96 gateways) and a
  1.56 M slice. Every read meets ≤ 2 s cold and warm; job acknowledgement
  4 ms; a CSV export of the busiest symbol 18 s. Preparation does **not**
  meet ≤ 4 GiB: 105 GiB and 64 minutes (AGF126). The scope is narrowed in
  the operator guide ("Supported size", about 380,000 records); the
  streaming build that would meet the target is Johan's call. The first
  read after a gateway start no longer re-hashes the trail (AGF128).
- **Accessibility:** axe on ten screens with data (`a11y.test.tsx`), and
  four kinds of markup fixed (AGF130). A keyboard-only browser walk through
  the R1 journeys (AGF131) found a P1: Replay's records never loaded in a
  real browser (AGF127).
- **Holistic review of AG8–AG24:** the standing rules were checked
  mechanically. No topic literals in `src/` (`cancel.owner` is a lifeline
  end, not a topic). Every SQLite connection is in `closing()`, and the
  response caps of §11.1 are in place. `*_ns` as strings: two breaks were
  found and fixed (AGF127, AGF129), and a scan of real responses now guards
  the rule. The design's route table got its R1 rows and an "as built"
  paragraph (AGF135).
- **Docs:** README (workspaces, the gateway's needs, `pyarrow`, the tests and
  the benchmark), the operator chapter (Copy as API/CLI, supported size, the
  `MemoryError` row, a corrected "leaves out" list), the REST chapter (the
  Pivot window as strings) and in-app help's Further reading (AGF133).
  `make openapi` regenerated.
- **Copy as API/CLI** (AGF132) on Findings, Market and the Explorer.
- §11.2 scenarios 7 and 13 have their own tests (AGF134), and section 7
  lists a test for every scenario.
- Not measured: re-run throughput (the reference trail begins with the
  scheduler, `NO_ENGINE_START`); browser event-stepping p95 (no browser
  timing harness); colour contrast (jsdom does not paint).

### 8.27 AG26 done note (2026-11-29)

- `src/edumatcher/audit/service/detectors/`:
  - `contract.py`: `Spec` (id, version, rule, required records, phases,
    order types, formulas, parameters, baseline, clock `receipt`, gap
    policy `exclude_window`; refuses an empty rule, another clock, a
    duplicate parameter); the framework's four parameters (`window_ns`,
    `min_samples`, `min_baseline`, `group_gap_ns`); the six states;
    `Measurement`, `Baseline`, `Verdict`, `ScanContext` and the `Detector`
    base (`keys`, `measure`, `test`).
  - `profiles.py`: `load` checks a profile against the registry. Every
    parameter must be given, `*_ns` as decimal strings, counts as integers,
    ratios as numbers, within bounds; `ProfileError.field` names the part.
  - `baselines.py`: `BaselineStore` (`baselines.db`), `Ident`,
    `require_earlier`.
  - `grouping.py`: deterministic groups with their components.
  - `scan.py`: `run_scan` (windows, `gap`/`partial` exclusions, the
    unsupported checks, baselines, comparisons, groups, per-detector
    failure) and `states(job, ids)` for `not_run`/`running`.
  - `registry.py`: `REGISTRY`, empty in this release.
- Job kind `scan` (`jobs.SCAN`, the worker, `AuditJobKind`,
  `AuditScanProfile`, `options.profile` validated in the router;
  `symbol`/`from_ns`/`to_ns` scope it). Results through `/results/{id}`.
  REST chapter, design §8 and the OpenAPI updated; the GUI's job kind
  enum gains `scan`.
- Tests: `tests/test_audit_service_detectors.py` (24), with a trivial
  detector whose values come from a table, so every window, baseline,
  comparison and group is computed from the contract. It covers the
  declaration, all six states, "no candidates" only when completed,
  earlier-only baselines (this scan's, an earlier session's, never a later
  one's or an overlapping snapshot's), the windows a gap touches excluded
  and listed, a partial tail, a narrowed scope, deterministic grouping (a
  shuffled input and a repeated scan), the comparison count, profile
  validation, and the window bound.
- Decisions AGF136-AGF141 taken as recommended; confirm.

### 8.28 AG27 done note (2026-11-29)

- `src/edumatcher/sim_scenarios/` (D7), with the entry point `pm-sim-scenarios`
  (`list`, `record`, `corpus`) and a `pm-help` entry:
  - `recorder.py`: an in-process engine session (patched clock, no socket,
    persistence in the collection), command helpers, and book reads.
  - `config.py`: the scenario engine configuration. AAA, BBB (4 decimals)
    and CCC; MM01/MM02; six noise traders; actors S01-S03; OPS01. Breakers
    on, with a seeded reopening; collars off; `simulation: true`.
  - `background.py`: seeded market makers and noise traders.
  - `scenarios.py`: the 21 scripts and the session driver (opening call,
    continuous phase of `minutes` with the pattern twice unless it belongs
    to a call or takes a halt, closing call).
  - `labels.py` and `corpus.py`.
  - `marker.py`: `require_simulation`.
- The `simulation` engine config key (AGF143); the snapshot pins the labels
  (AGF146).
- Tests: `tests/test_sim_scenarios.py` (31). The guard, and the config key in
  the loader and the verifier. One test per scenario: its labelled episodes
  satisfy an independent predicate written from design §4.2's trigger
  ingredients, read from the recorded trail (and the simulator's news) only,
  and its trail's `system.startup` says `simulation: true`. Also: patterns
  recur; the background trades (every noise trader and a market maker);
  recordings repeat; labels are not in the audit files and are pinned; the
  corpus records and pins; `list`. config-gui: the codec keeps the marker
  and invents none.
- Size: a 10-minute session is about 17,500 records (11 MB) and records in
  1.5 s; the 2-minute test sessions take 4 s for all 21 in parallel.
- Every command goes through its generated builder (`make_order_new`, ...),
  so it is validated as a gateway's would be (`test_msgen_adoption` forbids
  raw `encode`). The CLI has `build_parser`; the bash/zsh completions are
  regenerated (`make completion`).

### 8.29 AG28 done note (2026-11-29)

- `audit/service/detectors/catalogue_a.py`: `layering`, `churn`,
  `paired_round_trips`, `circular_ring` (bounded depth-first cycle search,
  3 to `max_length` legs) and `self_trade_smp`, each with its rule, formulas,
  parameters, inputs and counter-explanations (design §4.2's caveats). They
  are registered in `registry.py`. `tape.py` is the scan's shared read of the
  scope.
- Framework (AG26): `Spec.inputs` and `Spec.alternatives`, `escalate_after`,
  `counter_explanations` and `escalated` in results, and `keys(ctx, params)`.
- `docs/examples/detector-profiles/classroom-r2.json`: the calibrated example
  profile (D3: passed explicitly, never a default).
- `tools/detector_eval.py`: precision and recall over the corpus (record,
  pin, prepare, scan, match groups to labels). Results:
  `docs-design/EduMatcher-Audit-GUI-Detectors.md`. 84 sessions: recall and
  precision 1.00 for every detector, and no false positive on look-alikes,
  other patterns' sessions or the background. The real slice: 14 groups, 0
  escalated.
- Tests: `tests/test_audit_detectors_a.py`. Each detector fires on its
  labelled scenario and not on the four look-alikes (the ring: nothing
  escalated). Its evidence has the declared inputs and the result the
  counter-explanations. The labelled ring is found and escalated, and an
  MM-dominated session escalates no ring. Comparisons are reported. AG26's
  tests follow the framework changes, plus the escalation test.

### 8.30 AG29 done note (2026-11-29)

- `audit/service/detectors/catalogue_b.py`: `price_run_reversal`,
  `momentum_ignition`, `stop_hunting` (the engine's `order.triggered`
  links), `iceberg_pinging` (the engine's `ICEBERG_REFILL` traces),
  `breaker_gaming` (breaker halts, not ADMIN ones, and the REOPEN uncross),
  `auction_steering` and `close_window` (the session's call phases and
  indicative prices). They are built on AG28's `EpisodeDetector`, now public
  with `span_runs` and `RATIO`.
- `tape.py` also reads triggers, refills, halts, indicative prices, uncrosses
  and session phases. `Spec.privileged` and `Detector.missing` are new.
- The profile `classroom-r2.json` gains the seven, calibrated on the corpus
  and the real slice (AGF156). `EduMatcher-Audit-GUI-Detectors.md` has both
  results for all twelve detectors.
- Tests: `tests/test_audit_detectors_b.py`. Each fires on its scenario, not on
  the four look-alikes; its evidence has the inputs and the counter-
  explanations; privileged inputs are marked and only recorded links used
  (stripped trail: unsupported); steering and close-window influence are
  told apart.
- Real slice scan: 191 s for 1.56 M records and twelve detectors; 57 groups,
  none escalated.

### 8.31 AG30 done note (2026-11-29)

- Clock offset (AGF159): `market_sim.news_history` gains `engine_observations`
  (`append_engine_observation`, `engine_observations`,
  `read_engine_observations`); `market_sim.main.observe_engine` records
  them. `audit.service.simcontext.measure_offset` and `observations`; the
  snapshot's single pass matches them by message id. The scenario recorder
  (`SIM_CLOCK_OFFSET_NS`) observes on the simulator clock and stamps news on
  it. Operator guide (Audit GUI, market model), REST chapter and the
  response model describe it.
- `audit/service/detectors/catalogue_c.py`: `liquidity_withdrawal`,
  `counterparty_concentration`, `adverse_selection`, `pre_publication` and
  `lead_lag` (with `binomial_tail`). They are registered, and the shared
  helpers of `catalogue_b` are now public. The tape reads index and
  corporate-action events; `Detector.unsupported` is new.
- Profile `classroom-r2.json` gains the five, calibrated on the corpus and
  the real slice (AGF160). The liquidity-withdrawal scenario withdraws 1,500
  shares and pushes 6 ticks.
- Tests: `tests/test_audit_clock_offset.py` covers observations, pm-market-sim
  recording them, a scenario's offset measured back, unmeasured without or
  with unmatched observations, the uncertainty, and news absorption's
  reason. `tests/test_audit_detectors_c.py`: as AG28/AG29, plus
  pre-publication on the engine's clock and unsupported without the offset,
  and lead/lag's Bonferroni guard and binomial tail.
- Corpus, 84 sessions: recall 1.00 for all seventeen detectors, escalated
  precision 1.00 wherever anything escalated. Real slice: 200 groups, 10
  escalated (AGF161).

### 8.32 AG31 done note (2026-11-29)

- `audit/service/review.py`: `ReviewStore` over `review.db` (dispositions,
  cases, case items, notes, review log). It supports set and supersede,
  history, current state, cases, soft item removal, notes and the log. Every
  change and its log row are written in one transaction. `UnknownCase`,
  `UnknownItem` and `CaseClosed` are its errors.
- `session.py`: `finding_ref` gives every finding row its stable `ref`
  (AGF164). `AuditService.review` and `subject_exists` (findings, or the
  candidates of a succeeded `scan`) are new; `JobStore.succeeded` is new.
- Ten ADMIN routes: `POST`/`GET /dispositions`, `POST`/`GET /cases`,
  `GET`/`PATCH /cases/{case_id}`, `POST /cases/{case_id}/items`,
  `DELETE /cases/{case_id}/items/{item_id}`, `POST /cases/{case_id}/notes`,
  `GET /review-log`. New codes `UNKNOWN_CASE`, `UNKNOWN_ITEM`, `CASE_CLOSED`.
  The response models, OpenAPI examples, spec, REST chapter (index, error
  table, a section per route) and design §8 rows are updated.
- GUI: `apiFetch` sends PATCH and DELETE. New Zod schemas and the finding's
  `ref`. The evidence card has a Review section (`DispositionPanel`: state in
  words, history, reason required). Investigations is built (cases, new case,
  items with dispositions, removed items struck through, snapshots, notes,
  change log, close and reopen). The basket has "Add the basket" to an open
  case. There is a help topic, and the "Not in this release" placeholder
  (`WorkspacePage.tsx`) is gone.
- Tests:
  - `tests/test_api_gateway_audit_review.py` (14): the lifecycle, the five
    states, a reason required, subjects must exist, a candidate, "explained"
    changes nothing, case items, snapshots and notes, soft removal, a closed
    case, the log, roles, and that only `review.db` changes.
  - The role matrix in `tests/test_api_gateway_audit.py` covers the ten
    routes.
  - GUI: `test/investigations.test.tsx` (4), the contract, a11y (the
    Investigations screen) and help.
  - The browser journey
    `test_a_review_case_holds_the_basket_and_logs_every_change` runs through
    the real gateway (POST, DELETE, PATCH).
- Operator guide (Audit GUI): a "Review state and Investigations" section;
  "What it leaves out" now lists only a list of exports in Investigations.
- To confirm: AGF164-AGF167.

### 8.33 AG32 done note (2026-11-29)

- Backend:
  - `detectors/scan.py`: `setup()` is shared with the sweep, and `_run` is now the public `run_detector`, with `record`.
  - `detectors/sweep.py`: `run_sweep`, `derived`, `covers`. `tools/detector_eval.py` now uses `covers`.
  - The new job kind `threshold_sweep` (`jobs`, worker, `POST /jobs` options `detector`, `parameter`, `values`, `snapshots`).
  - `AuditService.behaviour`, `behaviour_lane` and `_behaviour_strength`, with the new reason `NO_SCAN`; `require_behaviour_lane` is gone.
  - `GET /behaviour` (`AuditBehaviour*` models, example `AUDIT_BEHAVIOUR`).
  - `circular_ring` inputs gain `path`.
  - The REST chapter has the route, the sweep in `POST /jobs` and `/results`, and the lane and coverage changes.
- GUI:
  - `components/behaviour/`: `BehaviourLane` (scan state, profile and rule versions, the detectors table, a strength column that is never a severity, Run a scan) and `CandidateCard` (rule, does not establish, thresholds, baseline, measurements, counter-explanations, disposition).
  - `Workbench` (the sweep, its side-by-side table, Scan with this version), `PatternsTab` (rule-by-rule timeline), and the shared helpers in `profile.ts`.
  - The flow ring lights cycles only from a completed `circular_ring` result (`ringCycles`, `ringOption` `cycles`). Integrity's text and the help are updated.
- Tests:
  - `tests/test_audit_behaviour_lane.py` (16 tests): `NO_SCAN`; versions and strength; symbol filter; disposition; a running newer scan; the findings refusal; sweep validation; new versions; nothing rewritten; labelled hit/miss counts worked by hand; a version that scans; an unreadable snapshot.
  - The ring's `path` is checked on the corpus. The old lane assertions now expect `NO_SCAN`, and the role matrix covers `/behaviour`.
  - GUI: `test/behaviour.test.tsx` (8 tests), plus a11y screens for the candidate card and Patterns.
  - The browser journey `test_the_behaviour_lane_scans_and_sweeps_with_the_real_worker` runs a scan and a sweep end to end.
- Operator guide (Audit GUI): a "behavioural lane and threshold workbench" section, and the Patterns, flow ring and Integrity text.
- To confirm: AGF170, AGF171, AGF173.

### 8.34 AG33 done note: R2 hardening and holistic review (2026-11-29)

- **Precision/recall, published:** the new operator-guide chapter
  `095-behavioural-detectors.md` (in the nav after the Audit GUI). It covers
  every detector and each look-alike at `classroom-r2` 1, the real slice,
  scan time, and how to read the numbers.
  - `tools/detector_eval.py` gains `look_alikes`.
  - The release run gave 84 sessions with recall 1.00 for all seventeen
    detectors and escalated precision 1.00. The look-alikes raised no
    candidate.
  - Recorded in `EduMatcher-Audit-GUI-Detectors.md`.
- **Scenario 7** (AGF177): lane detail and `NO_COMPLETED_DETECTOR`, tested
  rules, per-rule scope and exclusions.
- **Journeys 10.2 and 10.3 with R2 steps**, in a real browser through the real gateway and worker, on two scenario sessions the e2e fixture now records:
  - 10.2: Patterns → candidate card → explained, halt-driven → Market Replay.
  - 10.3: counterparty matrix → the ring's cycle lit → pin the candidate → evidence bundle "circular_ring candidate … Not a finding of misconduct". The basket's candidate kind is AGF176, now resolved.
- **Scan performance** (AGF178): the slice measured at 266 s and 306 MiB. The reference trail was not measured (Johan's call); `audit_gui_bench.py --scan`.
- **Holistic review of AG26–AG32** (AGF179–AGF186): the lane cap, the sweep holding one tape, a case log holding its items' dispositions, the behavioural lane without the replay filter, Open in Market Replay. The standing rules were checked mechanically, and two small items are left open (AGF185).
- **Docs:** the README's R2 workspaces and the gateway's needs; the operator chapter (rule states, scope, pin, export, Replay); the REST chapter (lane detail and the new reason, the lane cap, a case's log); design §8 "As built (R2)"; the benchmark's scan section; the R2 release checklist ticked with its tests.
- **To confirm:** AGF178 (prepare the reference trail again to measure it?), and AGF181's choice to keep removed items' dispositions in a case's log.

## 9. Finding remediation work packages

This section turns section 8 into an ordered, area-specific remediation plan.
It is a new plan, not a claim that the work below has been performed. Estimates
are **ideal developer days**, including the WP's focused tests and directly
related documentation, but excluding machine queue time for a large benchmark.
They target about two days each and never exceed three. Large changes are
split into independently testable increments; the last increment, not a
partial refactor, closes the finding.

### 9.1 Scope, status and ordering

- **P1 and P2 are mandatory.** The mandatory gate is not met until all P1
  and P2 findings have a verified resolution, the proposed decisions marked
  "to confirm" have explicit maintainer confirmation, and the relevant
  packages below are done. The pre-existing AG25 and AG33 completion marks
  do not imply that gate is met.
- **P3 packages are optional after the mandatory gate**, but every remaining
  P3 item is explicitly scheduled or accounted for in §9.4. A P3 deferral
  must remain visible; it is not a completed fix.
- Work in the displayed order: finish the P1 packages before the P2 packages,
  then P3. Within a severity, the displayed order is the recommended
  priority. Dependencies are explicit; no P3 package is a prerequisite of a
  mandatory package.
- An AGF can occur in more than one WP when its work spans stages or areas.
  It is closed only when **all** listed packages for its remaining scope are
  done and their acceptance criteria met.
- Section 8 is a historical findings log, not a list of 186 unfixed bugs.
  Findings already fixed or resolved there are mapped in §9.4 to the
  original AG work and its evidence. Do not reopen them merely to fill the
  new status list. A documented, valid "unavailable" or conservative result
  is not automatically a bug; unfulfilled promised functionality and
  unconfirmed decisions are explicitly scheduled below.
- Before starting a package, check the current implementation and later
  section 8 notes: a subsequent WP may already have completed part of it.
  If all its acceptance criteria are independently evidenced, record the
  evidence and close it without duplicating work. If a decision remains
  unconfirmed, a test alone does not confirm it.
- Follow the **test-first delivery rule** above for every code change. Where
  a package is an assessment or a decision, record the evidence and decision;
  write a failing contract test first for any subsequent behaviour change.
  Update API schemas/docs and generated artifacts when applicable.
- If an estimate proves too small, split the unfinished scope into additional
  same-area packages, each at most 3 d, and update this table and §9.4.
  Do not lower a measured threshold or claim completion without evidence.

Legend: ☐ not started · ◐ in progress · ☑ done · ⚠ blocked. All new packages
start **☐**, including those requiring confirmation of an already implemented
choice.

### 9.2 Status list

#### P1 — mandatory; do first

| WP | Area and outcome | Findings | Depends on | Est. | Status |
|---|---|---|---|---:|:---:|
| AGR1 | Canonical record spool for preparation | AGF126 | — | 2 d | ☐ |
| AGR2 | Streaming replay reconstruction | AGF126 | AGR1 | 2.5 d | ☐ |
| AGR3 | Bounded market-model preparation | AGF126 | AGR1, AGR2 | 2.5 d | ☐ |
| AGR4 | Bounded Explorer and aggregate preparation | AGF126 | AGR1, AGR2, AGR3 | 2 d | ☐ |
| AGR5 | Safe streaming-build integration and recovery | AGF126 | AGR1–AGR4 | 2 d | ☐ |
| AGR6 | Reference prepare benchmark and supported scope | AGF126 | AGR5 | 2 d | ☐ |

#### P2 — mandatory; after P1

| WP | Area and outcome | Findings | Depends on | Est. | Status |
|---|---|---|---|---:|:---:|
| AGR7 | Asynchronous snapshot pinning contract and worker | AGF29 | AGR5 | 2.5 d | ☐ |
| AGR8 | Snapshot pinning client and performance validation | AGF29 | AGR7 | 2 d | ☐ |
| AGR9 | Full-reference behavioural scan benchmark | AGF178 | AGR6 | 2 d | ☐ |
| AGR10 | Confirm detector and profile contracts | AGF136, AGF137 | — | 1.5 d | ☐ |
| AGR11 | Confirm review subjects, retention and authorization | AGF164, AGF165, AGF166 | — | 2 d | ☐ |
| AGR12 | Confirm behavioural lane and sweep-version contracts | AGF170, AGF171 | AGR10 | 2 d | ☐ |

#### P3 — optional; after the mandatory gate

| WP | Area and outcome | Findings | Depends on | Est. | Status |
|---|---|---|---|---:|:---:|
| AGR13 | Scope metadata and aggregate scope | AGF25, AGF60 | — | 2 d | ☐ |
| AGR14 | Run selector, time controls and venue timezone | AGF26 | AGR13 | 2 d | ☐ |
| AGR15 | Snapshot and generation retention | AGF32, AGF117 | AGR8 | 2.5 d | ☐ |
| AGR16 | Export retention | AGF117 | AGR15 | 1.5 d | ☐ |
| AGR17 | Snapshot-specific CLI reproduction | AGF35, AGF37, AGF51 | — | 2.5 d | ☐ |
| AGR18 | Replay handling of mixed sequence records | AGF41 | — | 1.5 d | ☐ |
| AGR19 | Explorer default and shareable cursor | AGF53, AGF59 | — | 2 d | ☐ |
| AGR20 | Finding-card market context | AGF56 | — | 2 d | ☐ |
| AGR21 | Basket interval and chart selections | AGF57 | — | 2 d | ☐ |
| AGR22 | Self-trade aggregation fixture | AGF61 | — | 1 d | ☐ |
| AGR23 | Binned market-quality series | AGF82 | — | 2 d | ☐ |
| AGR24 | Markouts and auction benchmarks | AGF68, AGF83 | AGR23 | 2.5 d | ☐ |
| AGR25 | Participant activity distributions | AGF83 | — | 2 d | ☐ |
| AGR26 | Participant concentration and liquidity dependence | AGF84 | — | 2 d | ☐ |
| AGR27 | Recorded AI preset mapping | AGF71 | — | 2 d | ☐ |
| AGR28 | News absorption frames | AGF77 | — | 2 d | ☐ |
| AGR29 | News markers on market displays | AGF79 | AGR28 | 2 d | ☐ |
| AGR30 | Configurable clearing link | AGF81 | — | 1.5 d | ☐ |
| AGR31 | GUI workspace chunking | AGF87 | — | 1.5 d | ☐ |
| AGR32 | Replay playback, looping and next finding | AGF89, AGF103 | — | 2 d | ☐ |
| AGR33 | Replay records timeline | AGF102 | — | 2 d | ☐ |
| AGR34 | Queue reason and price-level entry point | AGF104, AGF105 | — | 2 d | ☐ |
| AGR35 | Command-derived auction curves | AGF111 | — | 2.5 d | ☐ |
| AGR36 | Parquet deployment policy | AGF114 | — | 1 d | ☐ |
| AGR37 | Authorized export and job inventory | AGF118 | — | 2 d | ☐ |
| AGR38 | Animated teaching clips | AGF123 | — | 2 d | ☐ |
| AGR39 | Saved-view layout restoration | AGF124 | — | 1.5 d | ☐ |
| AGR40 | Detector eligibility contract | AGF139 | — | 2 d | ☐ |
| AGR41 | Labelled-scenario context and chip | AGF146 | — | 1.5 d | ☐ |
| AGR42 | Scenario recorder fixture reuse | AGF147 | — | 2 d | ☐ |
| AGR43 | Closed cases and historical case logs | AGF167, AGF181 | AGR11 | 1.5 d | ☐ |
| AGR44 | Cycle overlay completeness | AGF173, AGF175, AGF185 | AGR12 | 2 d | ☐ |
| AGR45 | Candidate dispositions across rescans | AGF185 | AGR11, AGR12 | 2 d | ☐ |
| AGR46 | Sweep snapshot selection | AGF174 | — | 1.5 d | ☐ |
| AGR47 | Post-uncross book publication decision | AGF7 | — | 1.5 d | ☐ |
| AGR48 | Per-collection forensics report location | AGF12 | — | 1.5 d | ☐ |
| AGR49 | Pivot time-bucket dimension | AGF50 | — | 2 d | ☐ |
| AGR50 | Illustrations on evidence cards | AGF93 | AGR28 | 2 d | ☐ |

The sequence is a priority plan, not a promise that elapsed time equals the
sum of estimates. The initial estimates total **13 d for P1**, **12 d for
P2** (25 d mandatory), and **71 d for P3**: 96 d overall. These are planning
estimates, not guarantees, and exclude waiting for decisions or machines.
For AGR6 and AGR9, secure the reference trail, an eligible machine and
benchmark time in advance. If unavailable, mark the package and the mandatory
gate **blocked**; measurements of the smaller slice do not substitute for
the reference run.

### 9.3 Package contracts

Each package below names an observable exit condition. Existing tests may be
reused as regression guards; new tests must exercise the missing contract.

#### P1 — bounded preparation (AGF126)

- **AGR1 — Canonical spool.** Replace the all-records-in-memory handoff with
  a bounded, ordered on-disk stream in job scratch. Test identical canonical
  order, run boundaries, duplicate records, timestamps and gap evidence
  against the existing small-world output. Prove cancellation and I/O errors
  do not publish a generation. This is a prerequisite, not a claim that
  total worker memory is already bounded.
- **AGR2 — Replay reconstruction.** Consume the spool without retaining the
  entire input; spill/index reconstruction state where necessary. Test
  stories, findings, causation and run resets against independent fixture
  expectations. Preserve evidence and deterministic results; do not sample.
- **AGR3 — Market model.** Build book observations, trades, lifelines,
  masks and quality inputs from bounded streams/indexed state rather than a
  whole-session tape. Test interleaved symbols, gap/uncross boundaries and
  executions against the existing world; check memory on a scaled fixture.
- **AGR4 — Explorer and aggregates.** Make episode/graph and aggregate
  writers consume bounded intermediate stores. Test multi-run identities,
  duplicate trades, per-gateway sides and incomplete input against the
  existing externally observable results.
- **AGR5 — Integration/recovery.** Integrate the stages into `prepare` with
  bounded batches, disk/output quota checks and progress; atomically publish
  only a complete generation. Test cancellation, quota exhaustion, writer
  failure, retry and concurrent readers against the previous generation.
  Test a configured memory-limit failure is explicit, never a partial success.
- **AGR6 — Reference proof.** Run the documented ≥10-million-event
  reference benchmark, recording fixture distribution, host, peak worker RSS,
  duration, disk and read correctness. The worker must peak **at most
  4 GiB** and finish within the configured one-hour job timeout; do not
  merely raise the limit to conceal the existing failure. Check cold/warm
  read results and report preparation time separately. Update the operator
  supported-size statement only to the proven scope. If it fails, AGR6
  stays open and further bounded same-area WPs are required.

#### P2 — snapshot preparation, scan measurement and decisions

- **AGR7 — Async pinning.** Move expensive hashing, active-file cutoff/copy
  and archive verification out of the request thread into a worker job;
  define the request/job/result and snapshot identity contracts. Preserve
  fixed complete-line cutoffs and manifest semantics. Test mutation,
  concurrent pin, failure and cancellation; no partial snapshot is visible.
  Update the API contract/OpenAPI and error documentation.
- **AGR8 — Pinning UX and measurement.** Adapt the picker to track the pin
  job and only offer the snapshot after successful completion. Test visible
  progress, failure, retry and keyboard operation. On the reference trail,
  prove the acknowledgement is ≤1 s and progress/heartbeat refreshes within
  2 s as specified in design §11.1; record actual pin time separately.
  If hashing is already asynchronous, verify these contracts instead.
- **AGR9 — Scan benchmark.** Repin and prepare the reference trail using
  AGR6, then run all shipped detector/profile settings and publish scan
  elapsed time, peak worker memory, scope, exclusions and candidate counts.
  Verify no silent truncation or success-shaped unsupported result. Compare
  with the slice and any applicable design target; if a target is missed,
  split and implement further mandatory scan-performance WPs rather than
  treating the measurement alone as a fix.
- **AGR10 — Detector/profile decisions.** Obtain maintainer confirmation of
  keyed windows/baselines and inline explicit versioned profiles; record the
  decision, rationale and scope in the design. Verify cross-window episodes,
  quiet windows and reproducible profiles against the shipped detectors.
  If rejected, amend the contract with test-first same-area WPs, not a silent
  compatibility switch.
- **AGR11 — Review-state decisions.** Confirm subject identity, per-snapshot
  scope, soft removal/history and ADMIN-only reads/writes. Test stable
  references under filtering/pagination, removed-item audit history and the
  role matrix; obtain and record the maintainer's explicit decisions.
- **AGR12 — Lane/sweep decisions.** Confirm latest-succeeded-scan selection,
  `NO_SCAN`, separate `/behaviour`, and derived profile version identity.
  Test failed/running newer scans, multiple snapshots and version collisions;
  record the approved contract and its evidence.

#### P3 — coverage, analysis and usability

- **AGR13 — Scope metadata.** Expose `as_of`, effective and context scopes
  on the relevant response families and make aggregate scope truthful.
  Test window/run/gateway filters against independently counted records;
  if a metric cannot be scoped, label it unavailable rather than showing a
  whole-snapshot value as scoped.
- **AGR14 — Time and run controls.** Provide the run selector, time controls
  and venue timezone with clear UTC/venue conversion. Test multi-run,
  daylight-saving and deep-link restoration; never silently mix runs.
- **AGR15 — Snapshot retention.** Specify and implement explicit snapshot
  and generation expiry with safe handling of active jobs and linked
  evidence. Tests cover retained generations, expired IDs, concurrent reads
  and explicit unavailable results.
- **AGR16 — Export retention.** Add a bounded export lifecycle with
  authorized listing/removal and explicit expiry, without deleting evidence
  sources or active downloads. Test expired export, access roles and cleanup.
- **AGR17 — CLI reproduction.** Add pinned-snapshot input to the relevant
  audit CLI reads and advertise a CLI only when it selects exactly the
  response scope. Verify against pinned bytes after the live collection
  changes; unsupported route/filter combinations retain an explicit reason.
- **AGR18 — Mixed sequence replay.** Make replay refuse or explicitly
  account for unsequenced records in mixed trails, consistent with GUI
  eligibility. Test that a mixed trail never yields an incomplete successful
  re-run; retain an explicit legacy-trail refusal.
- **AGR19 — Explorer navigation.** Assess orphan-heavy real-session lists;
  provide a clearly labelled default and a way to include all records, plus
  a stable page cursor in shared links. Test a fresh login and a long list;
  no evidence is silently discarded.
- **AGR20 — Finding context.** Add ordered before/during/after events,
  counterparties and a pinned chart to evidence cards. Test missing/gapped
  context, scope and links without asserting causation from proximity.
- **AGR21 — Basket selections.** Pin gateway, interval and chart selection
  with snapshot, generation and scope; test persistence, deep links, compare
  and export of those exact selections.
- **AGR22 — Self-trade fixture.** Add an actual self-gateway execution and
  assert one venue execution but both gateway sides in aggregates and flows.
- **AGR23 — Quality series.** Provide bounded time-binned spread and depth
  series with coverage/excluded-time hatching. Test weighted values and bins
  intersecting gaps, halts and one-sided books.
- **AGR24 — Execution benchmarks.** Define and implement signed markouts
  and an explicitly auction-specific benchmark, then expose them on the
  execution/quality views. Test direction, horizons, unavailable marks and
  auction-versus-continuous separation. Do not label effective spread as a
  substitute for either measure.
- **AGR25 — Activity distributions.** Add scoped order type/TIF, size,
  lifetime/censoring and rate/phase distributions to participant profiles.
  Test denominators, missing inputs, small samples and comparator scopes.
- **AGR26 — Concentration and dependence.** Define eligible denominators,
  numerator and exclusions for contributor concentration and liquidity
  dependence before implementation. Test self-trades, zero denominators,
  auction activity and incomplete evidence; display definitions and counts.
- **AGR27 — Preset mapping.** Record and pin an explicit gateway-to-preset
  mapping in simulation provenance; show it only when recorded. Test
  changed mappings, absent mapping and snapshot identity; never infer a
  preset from a gateway name.
- **AGR28 — News absorption.** Build recorded news/trade frames using the
  measured clock offset and uncertainty. Test valid offset, absent context,
  excessive uncertainty and gaps; never invent alignment.
- **AGR29 — News markers.** Add news to Overview/Market only where the
  measured offset is valid, including uncertainty and inaccessible-source
  reasons. Test marker timing against a recorded co-observation fixture.
- **AGR30 — Clearing link.** Resolve the clearing GUI address from a
  deployment-aware setting and map the requested dates to the venue session
  day. Test non-default ports/proxies and timezone boundaries, with a clear
  unavailable state when no trustworthy target exists.
- **AGR31 — Route chunking.** Lazy-load workspace code while retaining the
  shared shell and ECharts separation. Record actual uncompressed/gzip
  chunk sizes and test navigation and loading failures; no claim that a
  particular bundle target is met without a build measurement.
- **AGR32 — Playback.** Add Replay play/pause, speed, interval loop and
  next-finding seek on the shared cursor. Test gap freezes, reduced motion,
  keyboard access and restoration of the bookmark/deep link.
- **AGR33 — Record timeline.** Include relevant market-wide records alongside
  symbol records in canonical order, with bounded pagination and explicit
  scope. Test multiple runs, seek, time boundaries and a >1,000-row window.
- **AGR34 — Queue UX.** Make capability and job reasons consistent without
  losing the underlying cause; offer the existing price-level question from
  the ladder. Test ineligible and divergent re-runs and never imply exact
  queue order from aggregate recorded levels.
- **AGR35 — Auction curves.** Build command-derived curves only when
  recorded input and initial book are sufficient; otherwise retain the
  recorded-book/indicative fallback and its provenance. Test gaps, cancels,
  amendments and an uncross against independently constructed books.
- **AGR36 — Parquet deployment.** Decide whether the shipped image includes
  the optional `audit` extra; record the trade-off and test both an installed
  Parquet export and the explicit `PARQUET_UNAVAILABLE` path.
- **AGR37 — Export inventory.** Provide an ADMIN-only Investigations list
  of authorized exports and jobs with status and download links. Test role
  denial, failed/expired jobs and absence of credentials in links.
- **AGR38 — Teaching clips.** Produce an accessible animated SVG frame strip
  (or a specifically chosen video format) from recorded frames, with a
  static/reduced-motion alternative and gap panels. Test redaction,
  provenance, snapshot identity and the “not evidence” label.
- **AGR39 — Saved view layout.** Persist supported drawer/layout and scroll
  state alongside the existing address-based view, scoped to the current
  snapshot. Test restore, malformed stored input and keyboard focus.
- **AGR40 — Detector eligibility.** Confirm and enforce, or explicitly
  validate per-detector enforcement of, phase and order-type eligibility.
  Test each affected detector's excluded inputs and exposed scope; do not
  conflate market-wide windows with symbol-specific phases.
- **AGR41 — Label context.** Expose pinned scenario labels and the labelled
  chip only when the corresponding label file is attached and verified.
  Test no labels, changed labels and explicit Recorded/Illustrative provenance.
- **AGR42 — Recorder reuse.** Remove the duplicated test-recorder logic by
  reusing or extracting the common recorder without changing the audit
  world's public fixtures. Compare every baseline-world expected record and
  replay verdict before and after.
- **AGR43 — Case closure/log decisions.** Confirm and document which
  operations closed cases permit and whether removed items' dispositions
  remain in the case log. Test close/reopen, later dispositions and history;
  preserve previously recorded audit rows.
- **AGR44 — Ring overlay.** Retrieve all relevant cycle components in
  bounded pages or another bounded representation and light each at its
  recorded last leg. Test >20 occurrences, caps, partial results and scan
  completion. Confirm whether the added `path` changes the detector's
  versioned output contract.
- **AGR45 — Rescan dispositions.** Define stable matching across scans and
  thresholds, including split/merged groups. Preserve each old scan's
  disposition and never automatically transfer a judgement to a different
  candidate without a documented, auditable reviewer action. Test threshold
  changes, ambiguous matches and historical case references.
- **AGR46 — Sweep snapshot selection.** Replace manual-only snapshot IDs
  with an authorized, bounded picker while retaining exact IDs in the job.
  Test unavailable/unprepared sources, duplicate selection and role checks.
- **AGR47 — Uncross publication.** Decide with the engine maintainer whether
  to publish a fresh post-uncross book; verify opening and reopening
  sequences and the audit heatmap. If not published, retain the explicit
  end-of-observation gap and document the limitation rather than fabricate
  book state.
- **AGR48 — Forensics location.** Give each collection an unambiguous
  configured report location/key and migrate or explicitly reject ambiguous
  neighbouring reports. Test two collections sharing a parent and
  `DIFFERENT_INPUTS` protection.
- **AGR49 — Pivot time dimension.** Verify whether AG14 actually delivered
  the promised time bucket; if not, add a bounded, scope-qualified dimension
  and exact drill-through. Test partial buckets, timezone and counts against
  admitted-order records.
- **AGR50 — Evidence-card illustration.** Provide the relevant illustration
  from an evidence card using the same snapshot, scope and cursor. Test
  provenance, unavailable source, gap handling and the static alternative.

### 9.4 Finding reconciliation

The following is a **coverage map**, not an assertion that historical
accepted limitations disappeared. “Historical” means the section 8 resolution
records a fix, test, conservative handling or deliberate accepted behaviour;
use its original AG WP and done note as the evidence. Where a prior row
promised later work but did not prove it, the remaining item is assigned to
AGR above instead. Section 8 retains the detailed reasoning and tests.

#### Pending or requiring confirmation

| Severity | Finding → remaining package(s) |
|---|---|
| P1 | AGF126 → AGR1–AGR6 |
| P2 | AGF29 → AGR7–AGR8; AGF178 → AGR9; AGF136, AGF137 → AGR10; AGF164–AGF166 → AGR11; AGF170, AGF171 → AGR12 |
| P3 | AGF25, AGF60 → AGR13; AGF26 → AGR14; AGF32 → AGR15; AGF117 → AGR15–AGR16; AGF35, AGF37, AGF51 → AGR17; AGF41 → AGR18; AGF53, AGF59 → AGR19; AGF56 → AGR20; AGF57 → AGR21; AGF61 → AGR22 |
| P3 | AGF82 → AGR23; AGF68 → AGR24; AGF83 → AGR24–AGR25; AGF84 → AGR26; AGF71 → AGR27; AGF77 → AGR28; AGF79 → AGR29; AGF81 → AGR30; AGF87 → AGR31; AGF89, AGF103 → AGR32; AGF102 → AGR33; AGF104, AGF105 → AGR34 |
| P3 | AGF111 → AGR35; AGF114 → AGR36; AGF118 → AGR37; AGF123 → AGR38; AGF124 → AGR39; AGF139 → AGR40; AGF146 → AGR41; AGF147 → AGR42; AGF167, AGF181 → AGR43; AGF173, AGF175 → AGR44; AGF185 → AGR44–AGR45; AGF174 → AGR46 |
| P3 | AGF7 → AGR47; AGF12 → AGR48; AGF50 → AGR49; AGF93 → AGR50 |

#### Historical findings already addressed or accepted in section 8

| Severity | Original WP → finding IDs |
|---|---|
| P1 | AG25 → AGF127; AG30 → AGF159 |
| P2 | AG2 → AGF5; AG4 → AGF11; AG7 → AGF17, AGF18, AGF19; AG10 → AGF33; AG11 → AGF40; AG13 → AGF55; AG16 → AGF70 |
| P2 | AG25 → AGF128, AGF129, AGF130, AGF131; AG26 → AGF138; AG27 → AGF142, AGF143; AG28 → AGF148, AGF149, AGF150, AGF151; AG29 → AGF154, AGF155, AGF156 |
| P2 | AG30 → AGF160, AGF161; AG32 → AGF172; AG33 → AGF177, AGF179, AGF183 |
| P3 | AG0 → AGF1, AGF2; AG1 → AGF3; AG2 → AGF4, AGF6; AG3 → AGF8, AGF9, AGF10; AG5 → AGF13, AGF14; AG6 → AGF15, AGF16 |
| P3 | AG7 → AGF20, AGF21, AGF22, AGF23, AGF24; AG8 → AGF27, AGF28; AG9 → AGF30, AGF31; AG10 → AGF34, AGF36, AGF38, AGF39 |
| P3 | AG11 → AGF42, AGF43, AGF44, AGF45, AGF46, AGF47; AG12 → AGF48, AGF49, AGF52; AG13 → AGF54, AGF58; AG14 → AGF62, AGF63, AGF64, AGF65 |
| P3 | AG15 → AGF66, AGF67, AGF69; AG16 → AGF72, AGF73; AG17 → AGF74, AGF75, AGF76; AG18 → AGF78, AGF80, AGF85, AGF86; AG19 → AGF88, AGF90, AGF91, AGF92 |
| P3 | AG20 → AGF94, AGF95, AGF96, AGF97, AGF98, AGF99; AG21 → AGF100, AGF101; AG22 → AGF106, AGF107, AGF108, AGF109, AGF110, AGF112, AGF113 |
| P3 | AG23 → AGF115, AGF116, AGF119; AG24 → AGF120, AGF121, AGF122, AGF125; AG25 → AGF132, AGF133, AGF134, AGF135; AG26 → AGF140, AGF141 |
| P3 | AG27 → AGF144, AGF145; AG28 → AGF152, AGF153; AG29 → AGF157, AGF158; AG30 → AGF162, AGF163; AG31 → AGF168, AGF169; AG32 → AGF176; AG33 → AGF180, AGF182, AGF184, AGF186 |

AGF70's offset-measurement gap is resolved by P1 AGF159; the separate
unbuilt illustration and marker work is tracked as P3 AGF77/AGF79.
AGF161's adverse-selection candidates were intentionally not tuned away:
their presence is a measured outcome, not proof of misconduct. AGF157's
overlapping detector shapes are documented, not a mandate to tune away true
overlap. AGF75's bounded-bucketing contract and AGF76's sliding-window
player were accepted as implemented; this plan does not fabricate a need
for an additional cursor merely because the original proposal suggested one.

Before declaring the mandatory gate complete, re-check §9.4 against the
then-current section 8 for added findings and re-run the relevant acceptance
tests. Record any newly discovered P1/P2 finding as mandatory work rather
than hiding it behind a completed package.
