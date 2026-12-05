Version: 0.2.0

Date: 2026-12-02

Status: Implemented. The bundled simulation is capped at 300 traders as of
2026-12-05. The original design and soak results below retain the larger
sizes for historical context; the separate `s300-load` benchmark is unchanged.

# EduMatcher — configurable number of AI traders in the simulation

## 1. Goal

The `--sim` install starts 100 AI traders (`AI001`–`AI100`). Make that number
selectable in steps of 50, from 100 (the default) to 500:

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh \
  | bash -s -- --sim --num-traders300
```

Nine discrete flags, no free number: `--num-traders100`, `150`, … `500`. Each
step has its own, reviewed configuration, so every size is one we have
measured and can document.

Non-goals: any number that is not a multiple of 50; changing the symbol
universe (stays 300); changing the human participants, `OPS01`, `MON01`, `MM01`.

## 2. Findings that shape the design

What depends on the trader count, and what does not:

| Item | Depends on N? | Where |
|---|---|---|
| `participants:` — one entry per `AIxxx` | **yes** | `s300-sim-setup/engine_config.yaml` (100 of 113 entries) |
| Swarm: `agents.count`, `budget` | **yes** | `s300-sim-setup/swarm.yaml`; `emo/cli.py` ai-sim profile hard-codes the file |
| Everything else in the engine config (300 symbols, sessions, collars, circuit breakers, MM obligations, gateways, `EDU50`, API keys) | no | same file, ~5 700 lines |
| `market_sim.yaml`, `companies.db` | no | per symbol, not per trader |
| API gateway credentials | no | AI traders connect over ALF; none of `AIxxx` is in `api_gateways` |
| Ports, compose files, GUIs | no | |

Mechanisms that already exist and are reused:

- **Config `include:`** (`config_include.py`, `EduMatcher-Config-Include-Workplan.md`): a list of
  relative paths, one level deep, no `..`, no absolute paths; lists concatenate (main file first,
  then includes in order). `pm-config-deploy` copies the include tree beside the artifact.
- **`market_sim.yaml` beside the main file** is deployed with it (`config_deploy.deploy`).
- **Config stamp** (`entrypoint.sh`, `.container-config`): a changed `EM_CONFIG` redeploys with
  `pm-setup --config … --force`.
- **`pm-ai-swarm`**: explicit flag, then `--swarm` file, then default (`resolve_settings`).

Constraint that drives the layout: an include may not contain `..`, so a shared base file must sit
*above or beside* every main file that uses it. Nine separate example directories would each need
their own copy of the 5 700-line base — exactly what we want to avoid.

### Verified (prototype, 2026-12-02, thrown away)

The existing `s300-sim` `engine_config.yaml` was cut into a base file (everything except the 100
`AIxxx` entries) and ten 50-participant block files; thin main files only list includes.

- N=100: `compile_config(...).engine` and `.api_gateways` compare **equal** to the current
  single-file compile.
- N=150 → 163 participants, N=500 → 513 participants; compile time 1.9 s → 2.6 s.

So the include mechanism carries the whole idea; no loader change is needed.

A second check regenerated the example with `mks300.sh` and `ai_count=0`. Apart from the missing
AI participants, the output is identical to the committed file: API keys (including the read-only
`key-readonly-9vaho7` the compose files hard-code), seeded quotes, outstanding shares and `EDU50`.
The 100 `--participants` do not consume random draws that anything else depends on.

Also checked: every swarm agent opens its own ALF session; `alf_gateway.max_connections` defaults
to 1024 and the sim config does not lower it, so 510 sessions fit.

## 3. Design

### 3.1 Example layout — one directory, nine thin main files

```
docs/examples/ref_data/s300-sim-setup/
  engine_config.yaml          # N=100 (default):  include: base + AI001-050 + AI051-100
  engine_config-150.yaml      # include: base + blocks 1–3
  …
  engine_config-500.yaml      # include: base + blocks 1–10
  engine_base.yaml            # all generic settings; TRADER01-10, OPS01, MON01, MM01
  ai-traders/AI001-050.yaml   # `participants:` — 50 entries each, ten files
  …/AI451-500.yaml
  swarm.yaml                  # N=100 (unchanged name)
  swarm-150.yaml … swarm-500.yaml
  market_sim.yaml  companies.db  README.md  mkrefdata.sh   # shared, unchanged
```

- Blocks are cumulative: a bigger N only adds blocks, so `AI001`–`AI100` are byte-identical in
  every size. Nothing lists a participant twice and nothing is generated per size.
- `engine_base.yaml` keeps the 13 fixed participants; it contains no `AIxxx`. The main files contain
  only `include:`. (Alternative: also move the 13 into a `participants.yaml`; rejected — they are
  generic settings and `desk`/`monitor` gateway instances name them.)
- The default stays `engine_config.yaml`, so the example name `s300-sim`, `EM_CONFIG=s300-sim`, the
  Dockerfile, tools and tests are unchanged for N=100.
- Wheel/sdist already ship `docs/examples/**/*.yaml`; subdirectories are covered.

### 3.2 Example names and resolution

`s300-sim` (= 100) plus `s300-sim-150` … `s300-sim-500`. `examples._STANDALONE_EXAMPLES` maps
name → folder and always appends `engine_config.yaml`; change it to map name → main-file path
(`s300-sim-300` → `s300-sim-setup/engine_config-300.yaml`). `pm-config-deploy --example`,
`pm-setup --config` and `pm-config-show --example` pick the names up through `resolve_example`.
`pm-config-deploy` installs the main file as `engine_config.yaml` whatever its source name
(`_install_source`), so the deployed layout is identical for every N.

### 3.3 Swarm file per size

Nine files, because the request is one reviewed config per size. `swarm-N.yaml` differs from
`swarm.yaml` only in `agents.count`, `budget` and the header comment. `composition` and
`symbols.per_agent: 30` stay, so a symbol is traded by about N/10 agents.

**Budget (decision D1, decided: sub-linear, capped).** `budget = min(round(1.56 × N), 400)`
orders/s: 156, 234, 312, 390, 400, 400, 400, 400, 400 for N = 100…500. Up to 250 traders each agent
behaves as today; beyond that the extra traders share a fixed total, so per-agent activity falls
(N=500: 0.8 orders/s each) and agents per symbol still grow (N/10). This bounds disk growth: at 100
traders the sim writes about 1.2 GB/hour of audit and ~1.2 GB/trading day of stats events
(`emo/cli.py` ai-sim comments); at the 400 cap expect ≈×2.6, not ×5. WP-5 measured one-minute
order peaks above 400/s at every tested size, so the cap remains configured but is not a validated
peak limit. Retention settings in `_AI_SIM_COMMANDS` (audit 7 days, stats 7/2 days) remain
unchanged; the soak did not exercise retention expiry.

### 3.4 Selecting the size at runtime

```
install.sh --sim --num-traders300
   └─ .env                EM_NUM_TRADERS=300
      └─ compose          environment: EDUMATCHER_SIM_TRADERS: ${EM_NUM_TRADERS:-100}
         │                (curl + docker compose.ai-sim.yaml)
         ├─ entrypoint.sh  CONFIG=s300-sim-300  (only when EM_CONFIG=s300-sim and EM_CONFIG_FILE empty)
         └─ emo ai-sim profile  pm-ai-swarm --swarm …/swarm-300.yaml
```

- The variable is set in the compose `environment:`, **not exported by `entrypoint.sh`**. A
  variable the entrypoint exports reaches only the processes it starts; `./edumatcher.sh shell`
  and every other `docker exec` see only the compose environment. A `pm-opctl-cli start ai-sim`
  typed in the shell would otherwise start 100 agents against a 300-trader config.
- `entrypoint.sh` maps N≠100 to `CONFIG=s300-sim-N`; the existing stamp logic redeploys when N
  changes. A value outside {100,150,…,500} stops the container with a message naming the valid set.
- `entrypoint.sh` builds `companies.db` only when `CONFIG = "s300-sim"`. That test becomes a
  `s300-sim*` match (`case`), or `s300-sim-N` starts without company profiles.
- The ai-sim profile builds its swarm path at load time from `EDUMATCHER_SIM_TRADERS` (default 100),
  validated against the same set. **Decision D2, decided: env var.** Alternatives: (a) `pm-config-deploy` copies a
  sibling `swarm.yaml` next to the artifact like `market_sim.yaml`, and the profile reads the
  deployed copy — self-consistent with the deployed config, but needs a rule for `swarm-N.yaml`
  naming and a loader change; (b) one `swarm.yaml` plus `--count`/`--budget` flags computed in the
  profile — no new files, but the per-size budget lives in code, not in a reviewable file.
  Chosen: the env var (smallest change); (a) remains a possible follow-up.
- Hand use without a container: `pm-config-deploy --example s300-sim-300` then
  `EDUMATCHER_SIM_TRADERS=300 pm-opctl-cli start ai-sim`. If the two disagree the swarm starts the
  wrong number of agents (too many: logons rejected for unregistered ids; too few: idle ids).
- An `emo-config.yaml` written by `pm-opctl-cli init` freezes the profiles, including the swarm
  path, so the env var is then ignored. The container never runs `init`, but a user may.
- **Startup check, in `pm-ai-swarm`.** The profile is only a command list and cannot check
  anything. At startup `pm-ai-swarm` reads the deployed artifact's participants and refuses to
  run (exit non-zero, naming both counts) unless every agent id it is about to start is a
  registered participant, and logs (INFO) the registered `AI*` ids it will not start. This
  one check covers the container, hand use, the restart-dead loop and a frozen `emo-config.yaml`.

### 3.5 Installer and control script

`install.sh`:

- accept `--num-traders100|150|…|500` as nine literal cases (glued form, as requested), setting
  `NUM_TRADERS`; any other `--num-traders…` is `Unknown option` with the valid list;
- `--num-traders…` without `--sim` → `die` (same rule as `--speed`/`--start`);
- with `--config FILE` (own config) → `die` (the count belongs to the bundled example);
- `set_env EM_NUM_TRADERS "$NUM_TRADERS"`; usage text, header comment and the "after install"
  message state the count.
- Re-running the installer with a different flag changes `.env`; the stamp redeploys on `restart`.

`edumatcher.sh`: add `./edumatcher.sh traders <N>` (validates, `set_env EM_NUM_TRADERS`, "apply
with restart"), modelled on `speed`. Not strictly required by the request, but without it a change
means re-running the installer. **Decision D3, decided: include it**, ~15 lines.
`status`/`urls` output prints the configured count. Own-config guidance (`config <file>`) is
unchanged.

`.env.sim.example`: document `EM_NUM_TRADERS=100` and the valid values.

### 3.6 Changing N on an existing install

`pm-setup --force` redeploys the config but the data directory keeps clearing/EOD/stats history.
Growing N is safe (new ids simply appear). Shrinking N would leave history for `AIxxx` that are no
longer registered. **Decision D4, decided: block it unless the data is wiped.** `entrypoint.sh`
already records the deployed example name in `.container-config`; when the new `s300-sim-N` has a
smaller N than the stamp, it refuses to start (container exits non-zero) with a message naming both
sizes and the fix, `./edumatcher.sh uninstall --data` and then install again. `./edumatcher.sh
traders N` performs the same check up front so the user sees it before `restart`. It can, because
`./data` is bind-mounted and the stamp is readable from the host. Growing, and an unchanged N,
are not blocked.

Known limits:

- Running an own config (`EM_CONFIG_FILE`) deletes the stamp. Switching back later to a smaller
  `s300-sim-N` is then not detected. Accepted.
- Changing N redeploys the bundled example. Symbols added with `pm-new-symbol` disappear from the
  configuration while their history stays. This is already the case when switching examples; the
  docs (WP-6) say so next to the shrink rule.

## 4. Generation (`mks300.sh`)

`mks300.sh` already generates the sim config from one `pm-config-gen` call. Extend the
`s300-sim-setup` branch:

1. Run `pm-config-gen` with `ai_count=0` and `--output engine_base.yaml`. It keeps the header
   comment, the field documentation and the seed.
2. Three places in the script name `engine_config.yaml` and must move to `engine_base.yaml`,
   because the main file becomes a bare include list with no header:
   - seed reuse, which parses the header comment;
   - the `OPS01`→`MON01` key copy (the Python post-process);
   - the final `Generated …` message.
3. The AI loop uses `seq 1 "$ai_count"`. On macOS, `seq 1 0` prints `1 0`, which with `ai_count=0`
   generates `AI001` and `AI000` (seen in the check of §2). Replace it with
   `for ((n = 1; n <= ai_count; n++))`; `s300-load` keeps its 500.
4. Emit `ai-traders/AInnn-mmm.yaml` blocks from a loop (entry format identical to config-gen's:
   `id`, `role: TRADER`, `disconnect_behaviour: CANCEL_ALL`, `description: AI trader n`; the
   `participant_defaults` supply `smp_action`).
5. Emit nine `engine_config[-N].yaml` mains and nine `swarm[-N].yaml` from templates in the script
   (budget = `min(round(1.56 × N), 400)`, composition copied from `swarm.yaml`).

Removing the 100 `--participants` from the call does not change API keys, seeded quotes, shares
or the index (verified, §2). WP-1's golden test keeps it that way: the regenerated N=100 must
compile equal to the config committed today, **including the `key-readonly-9vaho7` key that the
compose files hard-code**.

The script needs bash 4.3 or later (`mapfile`, `${shares[-1]}`); the macOS default bash 3.2
stops at `mapfile`. That is pre-existing and not fixed here, but WP-1's byte-for-byte check must
run under a bash 4.3+ (Linux, CI, or Homebrew bash). The script should fail early with a clear
message on an older bash.

`docs/examples/ref_data/Makefile` treats `s300-sim-setup/engine_config.yaml` as the target of
`mkrefdata.sh`; the extra outputs are not tracked, so a changed `mkrefdata.sh` regenerates them
only because `engine_config.yaml` is also rewritten. Keep `engine_config.yaml` as the one target
and note that in the Makefile comment; no extra rules.

## 5. Work packages (test-first)

### Status

Legend: ☐ not started · ◐ in progress · ☑ done (awaiting/after commit)

| # | WP | Content | Depends on | Status | Done on |
|---|----|---------|------------|--------|---------|
| 1 | WP-1 | Split config into base + AI blocks + ten mains; golden equivalence tests; `mks300.sh` generation | — | ☑ | 2026-11-19 |
| 2 | WP-2 | Example names (`s300-sim-N`), `swarm-N.yaml`, resolution tests | WP-1 | ☑ | 2026-12-02 |
| 3 | WP-3 | Runtime selection: `entrypoint.sh` (size mapping, `companies.db` match, shrink refusal), ai-sim profile env var, `pm-ai-swarm` startup check | WP-2 | ☑ | 2026-12-02 |
| 4 | WP-4 | `install.sh --num-tradersN`, `edumatcher.sh traders`, compose files, `.env.sim.example` | WP-3 | ☑ | 2026-12-02 |
| 5 | WP-5 | Measurement soak at N = 100, 300, 500; evaluate the 400 orders/s cap and retention | WP-3 | ☑ | 2026-12-03 |
| 6 | WP-6 | Docs, READMEs, changelog | WP-4, WP-5 | ◐ | |

### Details

- **WP-1 — split and golden equivalence.** Generate `engine_base.yaml`, blocks, ten mains.
  Tests (`tests/test_config_deploy.py`): for each N in 100…500 the compiled config has N `AI`
  participants `AI001…AIN`, the 13 fixed ones, identical `api_gateways`; N=100 compiles equal to
  the pre-split golden (committed fixture of the old compile digest, or compare against
  `git show HEAD:` content in a one-off check, then drop the fixture). Include tree installs by
  `pm-config-deploy` and `staleness` sees an edited block. `mks300.sh` changes of §4 (outputs to
  `engine_base.yaml`, C-style AI loop, early bash-version check).
  → verify: `pm-cverifier` clean for all nine; `make configs` under bash 4.3+ reproduces the files
  byte-for-byte twice; `s300-load` regenerates unchanged.
- **WP-2 — example names and swarm files.** `examples.py` mapping, `swarm-N.yaml`, tests: every
  `s300-sim-N` resolves; each swarm `count` equals the AI count of its engine config; budget
  matches the table; unknown size lists the valid names.
  → verify: `test_examples`/`test_config_deploy` green, `pm-config-deploy --example s300-sim-500`.
- **WP-3 — runtime selection.**
  - `entrypoint.sh`: N → `s300-sim-N` mapping and validation, `companies.db` built for `s300-sim*`,
    shrink refusal of §3.6 (stamp parse, N comparison).
  - `emo` ai-sim profile reads `EDUMATCHER_SIM_TRADERS` (env from compose, §3.4).
  - `pm-ai-swarm` startup check of §3.4 against the deployed artifact.
  - Tests: `tests/test_emo_cli.py` (path per env value, bad value rejected, default unchanged);
    `pm-ai-swarm` refuses unregistered ids and warns on unused `AI*` ids (multi-actor: artifact
    with 150, swarm with 100 and with 300); shell logic with a table-driven dry run of the
    entrypoint function (100→300 redeploys, 300→100 refused, `s300-sim-300` builds
    `companies.db`).
- **WP-4 — installer, control script, compose.** `install.sh`, `edumatcher.sh` (`traders`),
  both `compose.ai-sim.yaml` (`deployment/curl`, `deployment/docker`), `.env.sim.example`.
  → verify: `shellcheck`; run `install.sh --sim --num-traders300 --no-start` with `INSTALL_DIR` in
  a temp dir and inspect `.env`; negative cases (`--num-traders125`, without `--sim`, with
  `--config`); in a running container, `./edumatcher.sh shell` → `printenv
  EDUMATCHER_SIM_TRADERS` shows the configured N; `./edumatcher.sh traders 100` after 300 is
  refused.
- **WP-5 — measurement (gates the docs' limits).** Container run for N = 100, 300, 500 at
  `EM_SPEED=24` for one simulated week: orders/s delivered vs budget, engine CPU, RSS, rejected
  logons, `pm-forensics` result, disk growth per trading day. Result goes in the setup README table
  and decides whether D1's 400 orders/s cap and the retention settings stand.

  **Pilot sample (2026-12-02; preliminary, not a WP-5 pass).** The container image build timed
  out fetching Python from Docker Hub, so these short samples ran directly from the checkout with
  isolated Poetry data directories, not in the container. `EM_SPEED=24`,
  `EDUMATCHER_SCHEDULER_START=2026-12-07T08:55`; N=100 ran for about 5 minutes, N=300 and N=500
  for about 2 minutes each. All profile processes passed health checks, the swarm reported the
  requested number of agents, and gateway authentication failures were zero.

  | N | Budget / opening target¹ | Approx. AI actions/s² | Summed process CPU avg / peak | Summed process RSS avg / peak³ | Data after sample | Forensics FAIL / skipped | Audit missing messages | Stats feed gaps |
  |---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | 100 | 156 / 326 | 269 | 128% / 374% | 1.61 / 1.94 GB | 471 MB | 11 / 7 | 540 | 0 |
  | 300 | 400 / 836 | 842 | 250% / 590% | 2.10 / 4.28 GB | 336 MB | 24 / 7 | 82,407 | 48,778 |
  | 500 | 400 / 836 | 802 | 242% / 590% | 2.04 / 4.11 GB | 322 MB | 25 / 7 | 84,215 | 40,298 |

  ¹ Opening target applies the swarm's 2.09× opening multiplier. ² Approximate engine
  `orders_in + cancels_in + amends_in` deltas for AI participants over these short samples; the
  minute-bucketed counters and compound actions make this indicative only. ³ Sum of per-process
  RSS samples; this can count shared pages more than once. Runs were on the local host, not under
  the container's resource limits.

  **Full container soaks (2026-12-02/03; WP-5 measurement complete).** Each size ran for seven
  wall-clock hours in the 0.86.2 image at `EM_SPEED=24`. Rates are AI-only sums of
  `engine.orders_in` (order-only) or `orders_in + cancels_in + amends_in` (actions), averaged over
  non-zero one-minute buckets; peaks are the largest one-minute bucket. CPU and RSS are summed
  across profile processes. Disk values are decimal GB.

  | N | Budget / opening target (orders/s) | Orders/s avg / peak | Actions/s avg / peak¹ | CPU % avg / peak | RSS GiB avg / peak² | Data GB peak / final |
  |---:|---:|---:|---:|---:|---:|---:|
  | 100 | 156 / 326 | 111.78 / 482.23 | 164.11 / 662.25 | 91.77 / 331.3 | 2.31 / 2.76 | 7.85 / 3.78 |
  | 300 | 400 / 836 | 307.21 / 1,093.12 | 435.23 / 1,454.93 | 150.83 / 412.4 | 4.21 / 4.95 | 17.87 / 17.87 |
  | 500 | 400 / 836 | 323.94 / 1,771.18 | 457.47 / 2,359.52 | 164.61 / 453.7 | 4.38 / 5.05 | 18.66 / 18.66 |

  Approximate peak data-directory growth normalized over the seven simulated trading days was
  1.09 GB/day at N=100, 2.55 GB/day at N=300, and 2.66 GB/day at N=500. This uses the first
  periodic size sample as the baseline and the larger of the periodic high-water mark or post-stop
  size; N=100 includes its midnight archive and is not a linear growth or retention estimate.

  | N | Rejected logons | Forensics FAIL / skipped³ | A5 missing audit messages | Stats trade-ID gaps (missing) | Stats publisher-sequence gaps (missing) |
  |---:|---:|---:|---:|---:|---:|
  | 100 | 0 | 4 / 3 | 0 | 0 | 0 |
  | 300 | 0 | 21 / 3 | 0 | 90,235 | 521,744 |
  | 500 | 0 | 25 / 6 | 106 | 158,126 | 909,140 |

  ¹ Combined order/cancel/amend actions are not order throughput and are not compared to the
  orders/s budget. ² Summed per-process RSS can count shared pages more than once. ³ The default
  non-slow forensics run skips E5-E7; at N=500, incomplete audit data also caused E1, E2 and E4
  to be skipped. Stats publisher-sequence and trade-ID gaps are separate counters and can overlap.

  **Outcome (2026-12-03).** The seven-hour container measurements and forensic checks are complete,
  but they do not pass capacity, integrity or retention sign-off. Average order-only rates were
  below each configured budget, but every run exceeded the 400 orders/s cap in a one-minute
  bucket; all also exceeded their opening target. N=300 and N=500 had substantial stats feed gaps
  and forensic failures; N=500 additionally had 106 missing audit messages. N=100 had no stats
  feed or audit-sequence gaps, but four forensic checks still failed.

  Keep D1's configured budget formula for now, but do not describe 400 orders/s as a validated
  peak limit or promise capacity/integrity at any of these sizes. The seven simulated trading
  days elapsed in about seven wall-clock hours; audit and trade timestamps do not accelerate with
  `EM_SPEED`, so seven-day retention expiry was not exercised. N=100 crossed local midnight and
  compressed 5.8 GB of audit parts to 438.8 MB; N=300 and N=500 did not cross midnight. This
  demonstrates archive compression, not the configured retention period.

  **Buffer-change rerun (2026-12-03/04).** Repeated all three seven-hour container soaks at
  `EM_SPEED=24`, using a 0.86.2 image built from commit `f7cb8e606` with the publisher's
  20,000-message minimum send high-water mark; audit's receive high-water mark was 200,000.
  The swarms reported 100, 300 and 500 agents on 1, 3 and 5 workers respectively, and all
  profile health checks passed at the end of each run.

  | N | Orders/s avg / peak | Actions/s avg / peak | Container CPU % avg / peak¹ | Container RSS GiB avg / peak¹ | Engine CPU % avg / peak² | Engine RSS MiB avg / peak² | Data GB peak / final |
  |---:|---:|---:|---:|---:|---:|---:|---:|
  | 100 | 116.62 / 431.12 | 171.59 / 586.33 | 121.96 / 364.2 | 2.31 / 2.79 | 11.03 / 105.4 | 103.83 / 112.66 | 7.80 / 3.55 |
  | 300 | 305.49 / 1,484.62 | 432.67 / 1,991.97 | 190.73 / 518.2 | 4.21 / 4.99 | 21.60 / 149.8 | 187.51 / 223.45 | 18.13 / 18.11 |
  | 500 | 343.90 / 1,554.20 | 485.46 / 2,031.18 | 201.85 / 520.3 | 4.59 / 5.26 | 24.18 / 152.7 | 207.44 / 248.75 | 18.61 / 18.59 |

  Rates use the same non-zero AI-labelled one-minute buckets as the initial full soaks.
  ¹ Sampled once a minute from all container processes, including startup and the sampling
  process. CPU is the sum of `ps` lifetime CPU percentages, not instantaneous utilization;
  RSS can count shared pages more than once. ² Monitor `proc.cpu_pct` and `proc.rss_bytes`
  for the engine: average of one-minute averages and maximum individual sample. Peak data growth,
  relative to the initially empty directory, was approximately 1.11, 2.59 and 2.66 GB per
  simulated day at N=100, 300 and 500 respectively. These are footprint high-water marks,
  not retention estimates.

  | N | Rejected logons | Forensics FAIL / skipped³ | A5 missing audit messages | Stats trade-ID gaps (missing) | Stats publisher-sequence gaps (missing) |
  |---:|---:|---:|---:|---:|---:|
  | 100 | 0 | 5 / 3 | 0 | 0 | 0 |
  | 300 | 0 | 20 / 3 | 0 | 81,617 | 482,529 |
  | 500 | 0 | 20 / 3 | 0 | 144,317 | 828,159 |

  ³ The rerun used the image's 0.86.2 `pm-sim-forensics`; the initial reports identified
  their tool as 0.86.1, so failure counts are not a controlled comparison. The skipped checks
  were the optional slow checks E5–E7. N=100 failed A4, D6, D9, D11 and G3; N=300 and N=500
  each failed A1, A2, B1, B2, B7, C1–C7, C12, D1, D2, D6, D9, D11, D12 and G3.
  Stats publisher-sequence and trade-ID gaps can overlap.

  A5 found no audit gaps in any rerun, including N=500 where the initial run missed 106
  messages. This is encouraging for the larger buffer but one rerun cannot guarantee loss-free
  delivery. The 300- and 500-trader stats gaps and forensic failures remain substantial;
  every size again exceeded 400 orders/s in a one-minute bucket. Capacity and integrity
  remain unvalidated, and the budget and retention decisions above are unchanged. The
  accelerated clock still does not exercise wall-clock retention expiry. The 100-trader
  rerun crossed midnight and archived approximately 6.21 GB of audit parts into 459 MB;
  the other two runs did not cross midnight.

  **Stats-ingest fix and 300-trader soak (2026-12-05).** The stats loss was traced to
  per-message SQLite commits on a multi-GB `stats.db` and fixed: group commit, pragmas,
  stats `RCVHWM` 300 000, and feed-lag gauges
  ([findings §6](EduMatcher-WP5-Soak-Findings-and-Actions.md#6-outcome-stats-ingest-fix-and-300-trader-soak-2026-12-05)).
  A repeat seven-hour N=300 soak had no stats feed gaps, no dropped records and no missed
  audit messages, and A1, A2, B1, B2, B7 and C1–C5 passed. The remaining forensic failures
  are the engine/forensic-model items of the findings document. The engine main thread
  (90% of a core) and the stats receive thread (96%) are near single-core saturation at each
  opening. **300 is the supported maximum; 500 is not supported.**
- **WP-6 — docs and changelog.** `s300-sim-setup/README.md`; `docs/books/operator-setup`
  (installation ch. 010, example configs ch. 040, AI swarm ch. 030, running the exchange ch. 010);
  `ai-traders` book wording "100 AI traders"; participant-guide ch. on AI traders; reference
  manual env table (`EM_NUM_TRADERS`, `EDUMATCHER_SIM_TRADERS`); `deployment/curl/README.md`;
  `docs/examples/ref_data/README.md`; web site install snippet; `CHANGELOG.md`.

  **Documentation pass (2026-12-02).** Updated these guides, references, READMEs and the
  v0.87.0 changelog draft to describe the supported sizes and controls. They distinguish
  configurable counts from validated capacity. WP-6 remains in progress; the full-run WP-5
  measurements and their capacity/retention caveats are now recorded above and in the setup README.

Order: WP-1 → WP-2 → WP-3 → WP-4; WP-5 after WP-3 (can run beside WP-4); WP-6 last.

## 6. Risks and open points

1. **Capacity beyond 300 is unvalidated for the sim profile.** `s300-load` proves the engine and
   swarm at 500 agents / 1 000 orders/s *without* collars, circuit breakers and enforced MM
   obligations; the sim runs with all three. After the stats-ingest fix one N=300 soak was
   loss-free (2026-12-05). At 500, the engine's single main thread saturates at the open and
   the stats backlog is modelled at 140–200k messages; do not promise more than 300 until
   follow-up work establishes capacity and integrity.
2. **Disk.** Linear in orders; see §3.3. The host needs tens of GB for a multi-week 500-trader run.
   The installer should print a one-line warning for N ≥ 300.
3. **Older releases.** `--num-tradersN` only works with images from a release that ships the
   env handling. The installer checks the Compose file at the selected release tag for support
   before changing the install, even when `REPO_REF` overrides the support files it downloads.
4. **Config includes and `edumatcher.sh config <file>`.** Fixed after the WP-1–WP-4 review:
   the split made the documented "copy the deployed config" recipe fail, because `config` copied
   only the main file and `market_sim.yaml`. `config` now also copies the files the `include:`
   list names (relative, no `..`), and the recipe copies the whole `ref_data` directory. An own
   configuration always runs the default 100-trader swarm: `config` resets `EM_NUM_TRADERS` and
   the entrypoint forces `EDUMATCHER_SIM_TRADERS=100` when `EM_CONFIG_FILE` is set. `install.sh`
   applies the same shrink check as `edumatcher.sh traders`, so a reinstall cannot leave the
   container restarting on a refused shrink.
5. **Docs that cite the 100 traders or `engine_config.yaml` line content** (the examples book,
   screenshots, `pm-config-show` excerpts) must be re-checked: the default main file is now thin.
6. **Swarm/engine mismatch** (§3.4), including a frozen `emo-config.yaml` — covered by the
   `pm-ai-swarm` startup check (WP-3). Hardened after the WP-1–WP-4 review: the entrypoint
   exports the count of the example it deployed (so `EM_CONFIG=s300-sim-N` also gets swarm-N);
   `pm-opctl-cli start` records the count for later `list`/`stop` without the env, and `init`
   writes the matching swarm path; the unused-id message is INFO with neutral wording, because
   partial swarms (the `ai-swarm` profile on `s300-load`, split swarms) are legitimate.
   `<data>/.container-sim-traders` keeps the largest count the data has run; the entrypoint,
   `edumatcher.sh traders` and `install.sh` refuse to shrink below it even after a detour
   through an own configuration removed `.container-config`.
7. **Seed in the README.** `s300-sim-setup/README.md` says the file was generated with
   `--seed 300100`; the committed header records `--seed 844021561`. Correct the README in WP-6.

## 7. Decisions (taken 2026-12-02)

| # | Question | Decision |
|---|---|---|
| D1 | Budget per size | sub-linear: `min(round(1.56 × N), 400)` orders/s; 400 remains configured but was exceeded by measured one-minute peaks, so it is not a validated peak limit (WP-5) |
| D2 | How the swarm file is chosen | env var `EDUMATCHER_SIM_TRADERS`, set in the compose environment, read by the ai-sim profile |
| D3 | `./edumatcher.sh traders N` | include |
| D4 | Shrinking N on an existing install | blocked unless the data is wiped |
| D5 | Fixed participants | in `engine_base.yaml` |
