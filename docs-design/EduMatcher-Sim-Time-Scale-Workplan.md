# Sim time scale for circuit-breaker timers: workplan

Date: 2026-12-08

Status: WP-TS01 and WP-TS02 done 2026-12-09 (uncommitted); WP-TS03 soak
running. Q1–Q3 taken as recommended. Where the build differs from the plan,
see §5.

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
