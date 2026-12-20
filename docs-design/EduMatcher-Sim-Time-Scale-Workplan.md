# Sim time scale for circuit-breaker timers: workplan

Date: 2026-12-08

Status: WP-TS01 and WP-TS02 done 2026-12-09; WP-TS03 soak done 2026-12-09:
the breaker timers now run in sim time (§6). Two follow-ups: half the reopen
auctions no longer cross (the AI traders' cadence is still wall-clock), and
an A4 failure from pm-clearing's receipt-time phase stamps (X60, not caused
by the scale; fixed 2026-12-09, uncommitted, confirmed by the wp14 soak, §7).
WP-TS04 (the agents' halt cadence follows the scale) done 2026-12-09,
uncommitted, soak pending (§8). Q1–Q3 taken as recommended. Where the build differs from the
plan, see §5.

## 1. Problem

With `EM_SPEED=N` only pm-scheduler runs faster than the wall clock. It
moves the session phases N times faster; the engine's own timers do not
move. Every circuit-breaker timer is in wall-clock nanoseconds:

| Setting (`circuit_breaker_defaults`) | ai-sim value | At ×24, in sim time |
|---|---|---|
| `levels.L1.halt_duration_ns` | 180 s | 72 min |
| `levels.L2.halt_duration_ns` | 600 s | 4 h |
| `reopening.expansions[].min_duration_ns` | 120 s, 300 s | 48 min, 2 h |
| `reopening.random_end_max_ns` | 30 s | 12 min |
| `reference_window_ns` | 300 s | 2 h |

Seen on the wp12 soak (2026-12-08, 300 traders, ×24, seven sim days):

- 3,120 halts, about 1.5 per symbol per day; the median halt lasted 190 s
  of wall time, about 76 sim minutes.
- Up to 180 of 300 symbols were halted at once, and often 100 or more at
  the close.
- E6 left out 2,965 books, about 78 per restart, because the restart ended
  their halt (X57, by design). So E6 compares a quarter fewer books than it
  could.
- A two-hour reference window lets prices drift far from the reference,
  so it probably also makes breakers trip more often.

None of this is wrong behaviour of the engine. It is a simulation that does
not match the market it imitates: at ×1 the same settings give 3-minute
halts and a 5-minute window.

## 2. Design (recommended)

A `time_scale` setting in the engine configuration. The configuration
loader divides the four breaker durations above by it (integer division).
The deploy step writes it from `EM_SPEED`.

Why in the loader:

- **Replay and forensics need no changes.** The audit's `system.startup`
  records the configuration. E2–E7 re-runs (`fresh_engine`) and the
  breaker checks D11/D12 (`decode_artifact(run_config_text(...))`) load it
  through the same loader, so they get the same scaled values.
- **Not an include overlay.** `config_include._merge` refuses a key that
  is already defined, so an overlay cannot override
  `circuit_breaker_defaults`.
- **Not an environment variable read by the engine.** That would be an
  input the audit does not record, so a re-run would not reproduce it.

Rules:

- An integer, at least 1, default 1. Allowed only with `simulation: true`,
  so a production configuration cannot shorten its halts by mistake.
- It scales only the configured durations. Timestamps, `now_ns` and the
  persisted breaker window are unchanged.
- It applies to `circuit_breaker_defaults` and to each symbol's own
  `circuit_breaker`.

## 3. Work packages

### WP-TS01: `time_scale` in the engine configuration

- `config_loader`: read `time_scale`, check it (int ≥ 1, needs
  `simulation: true`), and divide `halt_duration_ns`, `min_duration_ns`,
  `random_end_max_ns` and `reference_window_ns` after defaults and
  per-symbol settings have merged. A `null` (rest-of-day) duration stays
  `null`.
- pm-cverifier: the same checks.
- Tests (written first): the scaled values for defaults and a per-symbol
  override; `null` kept; refused without `simulation: true`; refused for
  0, a negative number or a non-integer; `decode_artifact` of an artifact
  with `time_scale: 24` gives the scaled values; a forensics day (the
  `sim_forensics_world` fixture) with `time_scale` passes D11, D12 and E2.
- Docs: the Reference Manual's schema block, operator-setup "the
  configuration file", and the risk-controls chapter (one paragraph:
  durations are in scaled time when `time_scale` is set).

Done when the tests pass and the gate (black, flake8, mypy, pyright, full
pytest ≥ 85 %) is clean.

### WP-TS02: the deploy writes it from `EM_SPEED`

- `pm-config-deploy` / `pm-setup --config`: a `--time-scale N` option that
  writes `time_scale: N` into the compiled artifact.
- `deployment/docker/entrypoint.sh`: pass `EM_SPEED` (when it is not 1) to
  the deploy step. The config stamp includes the speed, so changing
  `EM_SPEED` redeploys and does not keep a stale scale.
- curl install (`compose.ai-sim.yaml`, `edumatcher.sh`): no change; it
  passes `EM_SPEED` to the same entrypoint.
- Tests: deploy with and without `--time-scale`; an entrypoint check that
  a different speed redeploys.
- Docs: the operator guide's accelerated-time section and the
  sim/Quick Start text on `EM_SPEED`.

### WP-TS03: verify on a soak

The same harness as wp12/wp13 (300 traders, ×24, seven hours, `--slow`),
on a quiet host. Measure against wp12:

| Measure | wp12 (unscaled) | Expected |
|---|---|---|
| halts per symbol-day | 1.5 | clearly fewer (narrower window) |
| median halt, wall | 190 s | 7.5 s + tail (≤ 1.25 s) |
| most symbols halted at once | 180 | under 20 |
| E6 books left out per restart (X57) | ~78 | under 5 |
| forensics | 52/53 (X59) | 53/53 |

Also check that reopen auctions still collect orders. A 7.5-second call
phase may be shorter than the AI traders' decision cadence; compare the
share of no-cross reopens with wp12 (see the sim REOPEN no-cross work,
WP-HP01–03). If too many come out no-cross, scale the sim agents' cadence
too (separate work), not the breaker.

## 4. Open questions

- **Q1.** Scale only the breaker timers? They are the engine's only
  wall-clock durations. The sim processes (ai-swarm cadence, market-sim
  news and value model) have their own timing and are out of scope here.
  Recommended: yes, breakers only.
- **Q2.** Integer division, or round to the nearest nanosecond? The
  difference is under 1 ns. Recommended: integer division.
- **Q3.** Should the operator dashboard and `pm-opctl-cli health` show the
  scale? Recommended: no for now; it is in `system.startup` and
  `pm-config-show`.

## 5. As built (2026-12-09)

- **WP-TS01.** `config_loader.engine_config_from_raw` reads `time_scale`
  (an int >= 1, not a bool; above 1 only with `simulation: true`), keeps it
  on `EngineConfig.time_scale` and divides each symbol's breaker durations
  after the merge (`_scale_circuit_breaker`, new objects: symbols share the
  default expansion ladder). A positive duration stays at least 1 ns; the
  random tail may reach 0. `load_engine_config(path, time_scale=)` replaces
  the file's value. pm-cverifier: new code `S136`. Because the compiled
  artifact holds the divided values, the engine, replay and forensics need
  no change: tested with a recorded halt day at ×24 (D12, E1, E2, E4 pass;
  the call lasts 25 s + a tail of at most 1.25 s).
- **WP-TS02.** `pm-config-deploy --time-scale N`, `pm-setup --time-scale N`
  (shared argparse type `config_coerce.time_scale_arg`). The entrypoint
  scales **only the bundled simulation** (`s300-sim*`): another example is
  not a simulation, and deploying it scaled would refuse and stop the
  container. A file of your own (`EM_CONFIG_FILE`) is not scaled either; it
  can set `time_scale` itself. The scale has its own stamp,
  `/data/.container-time-scale`, not a suffix on `.container-config`
  (`refuse_shrink` parses that one for the trader count). A changed scale
  redeploys with `--force`, which, like a changed example, replaces hand
  edits of the deployed YAML.
- **s300-sim is now `simulation: true`** (`mks300.sh` writes it; the
  regenerated `engine_base.yaml` differs from the checked-in one only in the
  header). It always was a simulation; without the marker it could not be
  scaled.
- **Not done (follow-up):** config-gui and pm-config-gen know nothing of
  `time_scale`, so pm-config-show lists it as an unrecognised key under
  `--all`; whether a config-gui round trip keeps it is not checked.

## 6. WP-TS03 result (2026-12-09)

Image `0.87.2-wpts` (develop bb0f46503, the sim-agent pacing fix, plus the
WP-TS01/02 tree), the wp13 harness: 300 AI traders, `EM_SPEED=24`, seven
hours (00:53–07:54), fresh data directory, quiet host, forensics `--slow`
until 08:40. The container logged "durations divided by 24". Data:
`wpts-runs/`. Both runs measured with the same script over the audit.

| Measure | wp13 (unscaled) | WP-TS03 (×24) | Expected |
|---|---:|---:|---|
| Halts (L1 / L2 / L3) | 3,168 (3,114 / 52 / 2) | 3,321 (3,224 / 95 / 2) | — |
| Halts per symbol-day | 1.51 | 1.58 | clearly fewer: **no** |
| Median halt, wall: L1 / L2 | 190.5 s / 601.4 s | **8.1 s / 25.9 s** | 7.5 s / 25 s + tail ≤ 1.25 s: yes |
| Longest L1 halt, wall | 350.7 s | 14.4 s | — |
| Most symbols halted at once | 179 | **31** | under 20: close |
| Halts ended by the closing backstop | 698 | 4 | — |
| E6 books left out per restart (X57) | 80 (3,041 / 38) | **6.4** (245 / 38) | under 5: close |
| Reopen auctions without a cross | 18 of 3,159 (0.6 %) | **1,742 of 3,321 (52 %)** | close to wp12: **no** |
| ALF `RATE_LIMITED` refusals | 513 | **0** | 0 (bb0f46503) |
| Cancels "forgotten" by an agent | 64 | **0** | 0 (bb0f46503) |
| Forensics FAIL / PASS (of 53) | 0 / 53 | 1 / 52 (A4, X60) | 53 / 53 |

The scaling works as designed: each L1 halt lasts 7.5 s plus the random
tail, L2 25 s, and an L3 (no halt duration) runs to the close. D11, D12,
E2 (no divergence), E6 and E7 pass on the scaled
data, as the WP-TS01 test predicted. Almost no halt now runs into the close
(4 instead of 698), and the concurrent maximum is down from 60 % of the
symbols to 10 %.

Two expectations were wrong:

- **Halts per symbol-day did not fall.** The window now spans 5 sim
  minutes instead of 2 sim hours, but the halt count is the same. So the
  halts come from fast moves (stop cascades, news jumps) that cross 4 % in
  seconds either way, not from slow drift against an old reference. Not a
  problem; the count is the sim's volatility, not the timer.
- **Half the reopen auctions do not cross.** The AI traders' decision
  cadence (`tempo.decisions_per_min`) is wall-clock, so a 7.5-second call
  collects about 1/24 of the orders the 180-second one did. Too few to meet
  on both sides, the call ends without a print and the symbol resumes
  continuous on its resting book. This is correct engine behaviour, but it
  loses most of the reopen-auction teaching value the WP-HP01–03 work
  restored. As §3 said: scale the agents' cadence in a call phase (or for a
  halted symbol give each agent a decision at the halt), separate sim
  work, not the breaker.

The A4 failure (3 UNP trades at day 2's open) is not caused by the scale:
pm-clearing stamped its `PHASE` rows with its own receipt time. Fixed as X60
(the engine's `ts_ns` in `session.state`); see the Sim Forensics workplan.

## 7. Confirmation soak wp14 (2026-12-09)

Image `0.88.0-wp14` (develop c0d406672 plus the X60 fix), the same harness:
300 AI traders, `EM_SPEED=24`, seven hours (09:38–16:38), fresh data
directory, quiet host, forensics `--slow` until 17:25. Data: `wp14-runs/`.

| Measure | WP-TS03 | wp14 |
|---|---:|---:|
| Halts (L1 / L2 / L3) | 3,321 (3,224 / 95 / 2) | 3,309 (3,204 / 101 / 4) |
| Halts per symbol-day | 1.58 | 1.58 |
| Median halt, wall: L1 / L2 | 8.1 s / 25.9 s | 8.2 s / 25.8 s |
| Longest L1 halt, wall | 14.4 s | 14.8 s |
| Most symbols halted at once | 31 | 33 |
| Halts ended by the closing backstop | 4 | 6 |
| Reopen auctions without a cross | 1,742 of 3,321 (52 %) | 1,739 of 3,309 (53 %) |
| A4 "stop-cascade prints after an uncross" | 3,340 | **102** |
| Forensics FAIL / PASS (of 53) | 1 / 52 (A4) | **0 / 53** |

X60 is confirmed. With the `PHASE` rows on the engine's clock, A4 passes and
its cascade allowance now covers only true cascades, 3 % of the earlier
count. So almost all of the 3,340 were trades in pm-clearing's receipt lag,
as the X60 entry suspected.

The scaled breaker reproduces: every halt figure is within run-to-run noise
of WP-TS03. Load is unchanged too: engine p99 handle time 2.1 ms, the same
per-thread CPU, and no engine-latency threshold this time (WP-TS03 had one
CRIT). The 300 `GATEWAY_SHUTDOWN` and 575 "session lost / cannot reach ALF"
warnings from pm-ai-swarm all fall within 150 ms at 16:38:18. That is the
stack stopping at the end of the run, not a fault. WP-TS03 logged only 38,
also at its stop; the difference is probably how the shutdown races
the log server.

Still open, as in §6: about half of the reopen auctions end without a cross
because the agents' cadence is in wall-clock time.


## 8. WP-TS04: the AI traders' halt cadence follows the scale (2026-12-09)

The follow-up from §6 and §7: about half of the reopening calls ended
without a cross because the agents decided at their wall-clock pace in a call
cut to 1/24.

- **Where the scale comes from.** `system.session_status` has a new required
  `time_scale` (spec `system.yaml`): the engine configuration's value, 1 when
  unscaled. pm-ai-swarm already asks for the status at start and at every
  resync (`MarketState.time_scale`). So the agents use exactly the scale the
  breaker timers were compiled with, with nothing extra to deploy. A
  configuration of your own with `time_scale` gets it too, and a non-whole
  `EM_SPEED`, which leaves the breakers unscaled, leaves the agents unscaled.
- **What scales.** Only decisions on a symbol in a circuit-breaker halt
  (`_in_halt_call`; an operator halt is not a call). A second Poisson clock
  in `Agent` runs while any symbol of the agent's universe is in a halt call.
  Its rate is the usual rate (with `rate_scale` and the intraday multiplier)
  × (`time_scale` − 1) × halted / universe size, and it decides only on the
  halted symbols. With the main clock's share on top, each halted symbol gets
  `time_scale` times its usual rate: per sim second, what it would get
  unscaled. The clock is redrawn whenever the number of halted symbols
  changes. At `time_scale` 1 it never draws, so unscaled runs are unchanged
  (the same random stream).
- **Not scaled:** continuous trading, the scheduled auctions and the swarm
  budget. Scaling everything by 24 would be 24 times the load, and the
  budget controller would steer it back down anyway.
- **Load.** On the §7 soak about 1.1 symbols were halted on average and 33
  at most. The extra rate is about 23 × 1.1 / 300 ≈ 8 % of the swarm's on
  average, and up to about 2.5 times the swarm's rate for the seconds of the
  worst cluster. The per-agent send bucket and the budget controller (which
  counts these actions too) bound it.
- **Tests:** `TestHaltClockScale` (agent: about 6 orders on a halted symbol
  in 60 s unscaled, about 144 at ×24; none for an operator halt; the clock
  stops at the resume), `test_the_status_carries_the_engine_time_scale`
  (market state), `test_the_session_status_reply_carries_the_time_scale`
  (engine).
- **REST:** `GET /api/v1/session` passes the status through, so it now
  returns `time_scale` too. The OpenAPI example has it, and
  `spec/rest/openapi.json` is regenerated (`make openapi`). clearing-gui's `SessionInfo` schema gained the
  field, because its contract test requires the exact field set.
- **Docs:** ai-traders "accelerated time" chapter; the message reference is
  generated.
- **To verify on the next soak:** reopening auctions without a cross, down
  from 53 % towards wp13's 0.6 %, and the engine's load during halt clusters.


## 9. Final soak wp15 (2026-12-10)

Image `0.88.0-wp15`, built from the clean release commit 5953cd94c (v0.88.0:
X60 and WP-TS04 committed), the wp14 harness: 300 AI traders, `EM_SPEED=24`,
seven hours (00:15–07:15, after midnight so no wall-clock date change),
fresh data directory, quiet host, forensics `--slow` until 08:01. Data:
`wp15-runs/`. Halt figures come from the same audit script as §7 (it
reproduces wp14 exactly). Reopen auctions without a cross are now counted
over `auction.result` with reason `REOPEN`.

| Measure | wp14 | wp15 (WP-TS04) |
|---|---:|---:|
| Halts (L1 / L2 / L3) | 3,309 (3,204 / 101 / 4) | 2,993 (2,926 / 66 / 1) |
| Median halt, wall: L1 / L2 | 8.2 s / 25.8 s | 8.1 s / 25.9 s |
| Longest L1 halt, wall | 14.8 s | 14.4 s |
| Most symbols halted at once | 33 | 26 |
| Reopen auctions without a cross | 1,736 of 3,303 (53 %) | **24 of 2,989 (0.8 %)** |
| Engine msgs in per s, p50 / p99 / max (1 min) | 141 / 1,770 / 2,077 | 121 / 1,584 / 1,808 |
| Engine thread CPU, mean / p99 (10 s) | 12.9 % / 77.2 % | 12.8 % / 77.2 % |
| Stats / audit feed lag max | 0.9 s / 2.5 s | 0.9 s / 1.8 s |
| Stats feed gaps, process restarts | 0, 0 | 0, 0 |
| Forensics FAIL / PASS (of 53) | 0 / 53 | **0 / 53** |

WP-TS04 is confirmed. Reopening calls cross again: 0.8 % without a print,
back to wp13's unscaled 0.6 %. The extra halt-call decisions do not show in
the load: engine input and thread CPU are the same as wp14 or lower. Halts
fell by 10 % and the largest cluster from 33 to 26. One plausible reading is
that reopens which print give the symbol a fresh price, so the next leg needs
a real move to trip again. A single run cannot show this.

One new monitor finding, not caused by TS04: `engine_handle_p99_us` went
CRIT twice (21.2 ms at 01:15:40Z, 26.6 ms at 04:15:42Z), each time about
16 s after a `PRE_OPEN` transition (300 book checkpoints plus about 2,700
re-entered orders, no halts) and cleared within a minute. WP-TS03 had the
same one-off spike (15.4 ms at a PRE_OPEN); wp14 had none. Engine GC time
stayed at most 3.9 %, as in wp14. It is intermittent and existed before
TS04. Worth a look outside this workplan.

End-of-run noise as in §7: 300 `GATEWAY_SHUTDOWN` and 51 "session lost"
warnings from pm-ai-swarm at the stop.
