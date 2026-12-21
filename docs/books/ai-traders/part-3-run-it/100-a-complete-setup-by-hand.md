# A Complete Set-up by Hand

!!! note "Learning objectives"
    After reading this chapter you will be able to:

    - Run the whole simulation straight on your machine, without containers
    - Name every process it runs and what each one is for
    - Find every file it reads and writes
    - Make your own variant of the simulation (other symbols, other traders,
      another market model) and run it

    **Prerequisites**: Python 3.14 and `pipx`
    ([Quick Start: Install and Start](../../quick-start/part-1-see-it-run/020-install-and-start.md)
    covers installing them).

The container in [Ten-Minute Start](../part-1-start-here/020-ten-minute-start.md)
is this chapter packaged. Doing it by hand takes a few more commands, but you
see every part, and you can change anything.

## Install and start

```bash
pipx install --python 3.14 --fetch-python missing edumatcher
export EDUMATCHER_DATA_DIR=~/edumatcher-sim     # where everything is kept
pm-setup --config s300-sim                      # deploy the example
pm-opctl-cli start ai-sim                       # start the 19 processes
```

The bundled configuration defaults to 100 AI traders. To run 300 by hand,
deploy the matching engine configuration and start the profile with the same
count:

```bash
pm-setup --config s300-sim-300
EDUMATCHER_SIM_TRADERS=300 pm-opctl-cli start ai-sim
```

Other supported counts are 100 (the default), 150, 200 and 250. The
deployed configuration and `EDUMATCHER_SIM_TRADERS` must match. `start`
records the count, so `pm-opctl-cli list` and `stop` find the same swarm in a
terminal without the variable; `pm-opctl-cli init` writes the swarm of the
count set when you run it. Full-week capacity and retention validation is
still in progress.

`pm-setup --config s300-sim` creates the data directory and deploys the
bundled `s300-sim` example into it: the engine configuration and the market
model's `market_sim.yaml`. It also builds `companies.db`, the made-up company
profiles behind the Trading GUI's Company tab, when the file is missing (it
does so for every configuration); a re-run never replaces it, so companies you add with `pm-compdb-cli` stay.
`pm-opctl-cli start ai-sim` starts the process
profile. Every `pm-*` command finds the data directory through
`EDUMATCHER_DATA_DIR`, so set it in every terminal you use (or in your shell
profile).

**Checkpoint.**

```bash
pm-opctl-cli list
```

prints one row per process; all should be `running` within half a minute.
If `mm-bot` shows `dead`, it started before the engine was ready: answer
`y` when `list` offers to restart it (the container does this by itself).

!!! note "Time zone"
    The trading hours are in the configuration's own time zone,
    `locale.session_timezone`, which is `Europe/Stockholm` in `s300-sim`,
    whatever your computer's clock is set to. In New York the market opens
    at 03:00 local time. To trade in your own hours, set
    `session_timezone` (and the holiday `country`) in your own copy of the
    configuration ([Your own variant](#your-own-variant)), or use the
    [accelerated clock](120-accelerated-time.md).

To stop everything:

```bash
pm-opctl-cli stop
```

!!! tip "Web applications for the hand-built simulation"
    The browser applications come as ready-built containers that you can
    run beside this simulation. Start the simulation with
    `EDUMATCHER_GATEWAY_BIND_HOST=0.0.0.0` exported (the dashboard needs it),
    then in a shell with `EDUMATCHER_DATA_DIR` set as above:

    ```bash
    curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh \
    | bash -s -- --guis
    ```

    See [Web applications with a pipx exchange](../../operator-setup/part-1-install-and-deploy/010-installation.md#web-applications-with-a-pipx-exchange).
    The trading and read-only keys are the ones in your `s300-sim`
    configuration. Do not run the container simulation at the same time:
    both use the same ports.

## Accelerated time by hand

The scheduler reads two environment variables (the container sets them from
`EM_SPEED` and `EM_START`):

```bash
EDUMATCHER_SCHEDULER_SPEED=24 EDUMATCHER_SCHEDULER_START=2026-11-02T08:55 \
    pm-opctl-cli start ai-sim
```

[Accelerated Time](120-accelerated-time.md) explains what this does.

## What runs

The `ai-sim` profile is the full exchange plus three simulation processes.
`pm-opctl-cli show` prints where the profiles are defined; this is what it
starts:

| Process | Command | Role |
|---|---|---|
| `log` | `pm-log-srv` | Collects every process's log into `log.db` (kept 30 days) |
| `audit` | `pm-audit --verbose --max-file-mb 256 --keep-days 7` | The audit trail of every message: `audit.log`, closed in 256 MB parts, each part compressed as it closes, each day joined into one archive at midnight and kept 7 days |
| `stats` | `pm-stats --verbose --keep-days 7 --keep-order-events-days 1 --human-gateways 'TRADER*' --keep-human-order-events-days 7` | Daily statistics (kept for good), every trade (kept 7 days) and every order event (kept 1 day; the students' 7) in `stats.db` |
| `clearing` | `pm-clearing --verbose --print-every 0 --retention-days 7` | Positions and settlement, `clearing.db`: a week of individual trades (pruned at every close), daily summaries for good; without a console P&L table (`--print-every 0` is the default; kept explicit here) |
| `engine` | `pm-engine` | Matching: the 300 order books |
| `scheduler` | `pm-scheduler --daily --verbose --on-close "pm-eod run --pending --backup-keep-days 2 --backup-skip stats.db"` | The trading calendar; after each close it runs [`pm-eod`](110-the-simulation-container.md#end-of-day), which settles the day and backs up `clearing.db` and `eod.db` |
| `market-data-gwy (md-gwy)` | `pm-md-gwy --verbose` | Market data for terminal-gui and other clients |
| `post-trade-gwy (ralf-gwy)` | `pm-ralf-gwy --verbose` | Post-trade feed |
| `drop-copy-gwy (dc-gwy)` | `pm-dc-gwy --verbose` | Drop copies |
| `api-desk-gwy (api-gwy)` | `pm-api-gwy --verbose --instance desk` | REST/WebSocket API for trading (port 8080) |
| `api-dashboards-gwy (api-gwy)` | `pm-api-gwy --verbose --instance dashboards` | Read-only API for the GUIs (port 8081) |
| `api-monitor-gwy (api-gwy)` | `pm-api-gwy --verbose --instance monitor` | Only the instructor's admin monitor feed (port 8082); see [Three API gateways](110-the-simulation-container.md#three-api-gateways) |
| `alf-gwy` | `pm-alf-gwy --verbose` | The order gateway the AI traders and trader consoles use |
| `balf-gwy` | `pm-balf-gwy --verbose` | The binary order gateway |
| `index-srv` | `pm-index --verbose` | Index calculation |
| `mm-bot` | `pm-mm-bot --gateway-id MM01 --all-symbols --strategy symmetric --gap 0.20 --qty 200 --reissue-delay-ms 5000 --drift-ticks 15 --anchor-sim 0.3` | The market maker, anchored to the true values |
| `market-sim` | `pm-market-sim --verbose` | The market model: true values and news |
| `ai-swarm` | `pm-ai-swarm --swarm <examples>/s300-sim-setup/swarm.yaml --verbose` | The hundred AI traders |

The engine runs without `--verbose` here: with it, it logs every order it
accepts, which on this market is tens of millions of log lines a month.

## Where everything is

Everything lives under `$EDUMATCHER_DATA_DIR` (`/data` in the container,
`~/.edumatcher-sim/data` on your computer):

| Path | What | Grows? |
|---|---|---|
| `ref_data/engine_config.yaml`, `engine_config.json` | The deployed configuration (source and compiled) | no |
| `ref_data/market_sim.yaml` | The deployed market model | no |
| `market_sim_state.json` | The model's current values, saved every 10 s | no |
| `market_sim_news.db` | Published news and rumour events queried by `pm-news past`, and the model's value jumps | grows with each event |
| `emo/` | `pm-opctl` PID files and each process's console output (`<name>.log`) | slowly |
| `log.db` | Every process's log | up to 30 days, then flat |
| `audit.log`, `audit/` | The audit trail: today in `audit.log` and 256 MB parts in `audit/`, compressed into one zstd archive per day at midnight | archives 7 days (`--keep-days 7`) |
| `stats.db` | Daily statistics; trades, order events, snapshots | rollups forever, trades and snapshots 7 days, order events 1 day |
| `clearing.db` | Clearing events and positions | trades 7 days, daily summaries and positions for good |
| `eod.db`, `settlement/<date>/` | Each trader's running balance; each day's statements, leaderboard and summary | a few hundred KB a day, never pruned |
| `backup/<date>/` | Compressed copies of `clearing.db` and `eod.db` | the last 2 days |
| `ai_swarm/<date>-<worker>.jsonl` | Each AI trader's results, one line per trader per day | about 50 KB a day |
| `companies.db` | The company profiles of the 300 symbols (`pm-compdb-cli`). `pm-setup` builds it when it is missing, in the container and by hand; see [pm-compdb-cli](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-compdb-cli-company-database-cli) | no |
| `indexes/` | The `EDU50` index's state and history | slowly |
| `emo-config.yaml` | Only after `pm-opctl-cli init`: your copy of the process profiles | no |
| `gtc_orders.json`, `gtc_combos.json` | Orders that survive the close | no |

[Running It for Weeks](../part-4-watch-and-teach/150-running-it-for-weeks.md)
has the measured sizes.

## Your own variant

The bundled example is read-only; make a copy and change that. Find it with
the Python of the environment `pipx` installed EduMatcher into:

```bash
EM_PY="$(pipx environment --value PIPX_LOCAL_VENVS)/edumatcher/bin/python"
"$EM_PY" -c "from edumatcher.config_deploy import examples_root; print(examples_root())"
```

and copy its `s300-sim-setup` directory:

```bash
cp -r "$("$EM_PY" -c 'from edumatcher.config_deploy import examples_root; print(examples_root())')/s300-sim-setup" ~/my-sim
```

| File | Change it to change | Deploy with |
|---|---|---|
| `engine_config.yaml` | Symbols, participants, the trading hours, the market maker's obligations | `pm-config-deploy ~/my-sim/engine_config.yaml` |
| `market_sim.yaml` | Volatility, correlation, jumps, news rates ([The True Value](../part-2-how-it-works/030-the-true-value.md), [News and Rumours](../part-2-how-it-works/040-news-and-rumours.md)) | the same command: it deploys the `market_sim.yaml` beside the engine configuration too |
| `swarm.yaml` | How many traders, which kinds, how busy ([Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md)) | point the profile at it (below) |

The profile is the one piece that is not a file yet. Write the built-in
profiles out, so you can edit them:

```bash
pm-opctl-cli init          # writes $EDUMATCHER_DATA_DIR/emo-config.yaml
```

In `emo-config.yaml`, find the `ai-sim` profile's `ai-swarm` entry and
change its `--swarm` path to `~/my-sim/swarm.yaml` (spelled out in full as `/home/you/my-sim/swarm.yaml`). From now on `pm-opctl-cli` uses that file's
profiles instead of the built-in ones; the market maker's flags, the
retention of `pm-stats` and everything else are yours to edit there too.

Then restart:

```bash
pm-opctl-cli stop
pm-opctl-cli start ai-sim
```

!!! tip "Change one thing at a time"
    Restart, watch a trading day, compare. [Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md)
    says what each setting is expected to do and how to see it.

## Running the pieces one at a time

To see how the parts fit, start the trading core yourself, each command in
its own terminal (with `EDUMATCHER_DATA_DIR` set):

```bash
pm-engine
pm-alf-gwy -v
pm-scheduler --daily -v
pm-market-sim -v
pm-mm-bot --gateway-id MM01 --all-symbols --strategy symmetric --gap 0.20 \
    --qty 200 --reissue-delay-ms 5000 --drift-ticks 15 --anchor-sim 0.3
pm-ai-swarm --swarm ~/my-sim/swarm.yaml -v
```

That is a trading market without statistics, clearing, audit or the GUIs'
APIs. Stop the swarm and the market keeps its quotes; stop the market maker
and watch the books thin out and the prices drift from the values; stop `pm-market-sim` and watch the value and
news traders fall silent.
