# Ten-Minute Start

!!! note "Learning objectives"
    After this chapter you will have:

    - A simulated exchange running, with its AI traders, market maker and news
    - The seven browser applications open on it
    - Checked that it is healthy, and know how to stop and restart it
    - An idea of which files it keeps, and where

## Before you start

| You need | Why |
|---|---|
| Linux or macOS; on Windows, WSL 2 and its Linux terminal | The installer and `edumatcher.sh` are bash scripts |
| Podman (with `podman compose` or `podman-compose`) or Docker (with `docker compose`; Docker Desktop on macOS and Windows) | Everything runs in containers |
| At least 2 CPU cores and about 4 GB of free memory | With the default 100 AI traders the exchange container used about 2.3 GB of memory (2.8 GB at peak) and one to two cores while the market was open; 300 traders need about 5 GB and four cores or more |
| About 3 GB of disk for the images, and free space for the data: about 40 GB for the first trading day, 80 GB for a week | See [Running It for Weeks](../part-4-watch-and-teach/150-running-it-for-weeks.md#what-grows) |
| An internet connection for the first download | The images come from GitHub's container registry |

Check what you have with `podman --version` or `docker compose version`.

!!! warning "One EduMatcher at a time"
    The simulation uses the same ports as the plain exchange of the Quick
    Start (`~/.edumatcher`). If that one is running, stop it first:
    `cd ~/.edumatcher && ./edumatcher.sh stop`.

There are two ways to run the simulation. The **container** is the one this
chapter uses: one command, the browser applications included.
The **hand-built** way runs the same processes straight on your machine with
`pipx`; it is in [A Complete Set-up by Hand](../part-3-run-it/100-a-complete-setup-by-hand.md).

## Install and start it

One command downloads the installer, which fetches the compose file and the
control script, pulls eight images (the simulation and seven browser
applications) and starts everything:

```bash
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash -s -- --sim
cd ~/.edumatcher-sim
```

Everything lands in `~/.edumatcher-sim` — a compose file, a `.env`, the
control script `edumatcher.sh`, and `./data` where the exchange writes. There
is nothing installed anywhere else; delete the directory and it is gone.

The first start takes a few minutes, most of it downloading. The installer
ends by listing the eight containers, the browser addresses and the first
API keys:

```text
edumatcher-sim
edumatcher-sim-terminal-gui
edumatcher-sim-book-gui
edumatcher-sim-log-gui
edumatcher-sim-dash-gui
edumatcher-sim-trader-gui
edumatcher-sim-clearing-gui
edumatcher-sim-audit-gui

Configured simulation: 100 AI traders
Open:
  TapeDeck (market display)  http://localhost:8090
  Log Operator Console       http://localhost:8091
  Trading GUI                http://localhost:8093
  Order Book Viewer          http://localhost:8094
  Operator Dashboard         http://localhost:8095
  Clearing GUI               http://localhost:8096
  Audit GUI (ADMIN)          http://localhost:8097
  REST API docs              http://localhost:8080/docs
...
```

The exchange deploys its configuration and starts its processes; give it
half a minute.

To install more AI traders than the default hundred, add an option:
`bash -s -- --sim --num-traders300` (100, 150, 200, 250 or 300). After
installation, `./edumatcher.sh traders 300` and a restart change it.

!!! tip "Podman, or a different directory"
    The installer uses Podman when it is installed and Docker otherwise.
    `--dir PATH` puts the install somewhere else, `--version X.Y.Z` pins a
    release, `--no-start` downloads everything, images included, but stops short of
    starting it (`./edumatcher.sh start` then needs no network).

!!! note "From a clone of the repository"
    `deployment/docker/compose.ai-sim.yaml` is the same stack built from
    source: `make up-sim` starts it, `make down-sim` stops it.

**Checkpoint.** Ask the exchange for its process table:

```bash
./edumatcher.sh status
```

Every row should say `running` (a gateway may say `not responding` for the
first few seconds while it binds its port). The last three rows are the
simulation: `mm-bot`, `market-sim` and `ai-swarm`.

!!! note "Is the market open?"
    The simulation keeps real trading hours: 09:00–16:05 Stockholm time,
    Monday to Friday, closed on Swedish public holidays. Outside those hours
    everything runs but nothing trades; the books show the last day's
    closing state. To see trading right now, whatever the time, use
    [See a trading day now](#see-a-trading-day-now).

## Open the browser applications

| Application | Address | Shows |
|---|---|---|
| **terminal-gui** | <http://localhost:8090> | A market-data terminal: watchlists, quotes, charts, the news |
| **book-gui** | <http://localhost:8094> | One symbol's order book, level by level, live |
| **log-gui** | <http://localhost:8091> | The log of every process, searchable |
| **trader-gui** | <http://localhost:8093> | A trading screen — log in as a student desk |
| **dash-gui** | <http://localhost:8095> | The exchange's health: every process, trading activity, participants and events |
| **clearing-gui** | <http://localhost:8096> | Positions, P&L, trades and EOD settlement per participant — log in with a desk's key (read-only) |
| **audit-gui** | <http://localhost:8097> | Review the recorded session: evidence banner, depth heatmap, order lifelines and each order's story — ADMIN key (`OPS01`) only, read-only |

The trader-gui asks for an API key. The simulation's desks and their keys:

| Participant | Role | API key |
|---|---|---|
| `TRADER01` | student desk | `key-trader01-rwlr0v` |
| `TRADER02` | student desk | `key-trader02-uzytnc` |
| `TRADER03` | student desk | `key-trader03-rwqo7n` |
| `TRADER04` | student desk | `key-trader04-3etdg0` |
| `TRADER05` | student desk | `key-trader05-k0c8fm` |
| `TRADER06` | student desk | `key-trader06-xcv14m` |
| `TRADER07` | student desk | `key-trader07-8b5rdy` |
| `TRADER08` | student desk | `key-trader08-8ndd87` |
| `TRADER09` | student desk | `key-trader09-b3bj7h` |
| `TRADER10` | student desk | `key-trader10-m1men1` |
| `OPS01` | instructor (ADMIN) | `key-ops01-3e34rs` |

The instructor's screens also show a second ADMIN participant, `MON01`. It is
not a person: the admin monitor feed has an API gateway of its own (port
8082), which accepts the `OPS01` key and connects to the exchange as `MON01`,
because the exchange refuses one participant connected twice
([Three API gateways](../part-3-run-it/110-the-simulation-container.md#three-api-gateways)
explains why).

!!! warning "These keys are public"
    They are in the bundled example and in this book. The compose file
    publishes the exchange on `127.0.0.1` only, so nobody else can reach it.
    Before you open it to a network, read
    [The Simulation Container](../part-3-run-it/110-the-simulation-container.md#opening-it-to-a-classroom).

**Checkpoint.** During trading hours, terminal-gui's watchlist ticks and
book-gui's book for `AAPL` changes every second or two.

## Look at the hidden value

The true values are secret from students, but not from the instructor. In
the container, as `OPS01`:

```bash
./edumatcher.sh shell pm-market-sim --status --id OPS01
```

During trading this lists the symbols whose price is furthest from their
true value:

```text
pm-market-sim: RUNNING seq=1843 symbols=300 open_rumours=1
symbol        value        mid  mid/value
DXCM          84.12      85.31     +1.41%
...
```

Outside trading hours it says `PAUSED` and shows no values. The gap column
is the whole point of the simulation; [The True Value](../part-2-how-it-works/030-the-true-value.md)
explains it.

`./edumatcher.sh shell` with no command puts you in the container with every
`pm-*` tool on the PATH.

## See a trading day now

To watch a day without waiting for 09:00, run the simulation with an
accelerated clock that starts just before the open:

```bash
./edumatcher.sh speed 10 2026-11-02T08:58
./edumatcher.sh restart
```

`2026-11-02` is a Monday morning; speed `10` runs the calendar ten times
faster than the clock on the wall. The pre-open starts within seconds, the
opening auction two and a half minutes later, continuous trading half a
minute after that, and the whole trading day takes about 42 minutes.
[Accelerated Time](../part-3-run-it/120-accelerated-time.md) explains what
changes and what does not.

To go back to real hours:

```bash
./edumatcher.sh speed 1
./edumatcher.sh restart
```

## Stop it, start it again

```bash
./edumatcher.sh stop     # stop and remove the containers
./edumatcher.sh start    # start again where it left off
```

Everything the exchange has recorded — trades, statistics, logs, the model's
values, the traders' daily results — is in `~/.edumatcher-sim/data` and
survives `stop`. With Docker the containers start again on their own after a
reboot (`restart: unless-stopped`); Podman does not start containers at boot
by default, so if `./edumatcher.sh status` shows nothing after a reboot, run
`./edumatcher.sh start`. To start from scratch, stop it and delete `./data`.

## What is in the folder

| In `~/.edumatcher-sim` | What it is |
|---|---|
| `edumatcher.sh` | The control script: `start`, `stop`, `restart`, `status`, `shell`, `logs`, `urls`, `speed`, `traders`, `config`, `update`, `uninstall` |
| `.env` | The settings: release (`EM_VERSION`), trader count (`EM_NUM_TRADERS`), accelerated clock (`EM_SPEED`, `EM_START`), ports. Each has a comment; changes apply at the next `restart`. `.env.sim.example` is the installer's original |
| `compose.ai-sim.yaml` | The container definitions |
| `config/` | Empty until you run a configuration of your own ([The Simulation Container](../part-3-run-it/110-the-simulation-container.md#your-own-configuration)) |
| `data/` | Everything the exchange records, `/data` inside the container |

The files in `data/` you will meet first:

| In `data/` | What it is |
|---|---|
| `ref_data/` | The deployed configuration: `engine_config.yaml` (with `engine_base.yaml` and `ai-traders/`), `market_sim.yaml` |
| `market_sim_state.json`, `market_sim_news.db` | The market model's current true values, and every headline it has published |
| `ai_swarm/` | The AI traders' daily results, one file per day |
| `settlement/`, `backup/` | Each day's statements and leaderboard, and the nightly backups |
| `stats.db`, `clearing.db`, `log.db`, `audit.log` | Trades and daily statistics, positions, the processes' logs, the audit trail |
| `companies.db` | The fictitious company profiles behind the 300 symbols |

[A Complete Set-up by Hand](../part-3-run-it/100-a-complete-setup-by-hand.md#where-everything-is)
lists every file, and [Running It for Weeks](../part-4-watch-and-teach/150-running-it-for-weeks.md#what-grows)
how big they get.

## What you have now

A market that will keep trading every weekday for as long as the machine is
on. The rest of the book explains what you are looking at and how to change
it. If you only read one more chapter, read
[The True Value](../part-2-how-it-works/030-the-true-value.md).

## If something does not work

| You see | Do |
|---|---|
| `pull access denied` or `manifest unknown` | The image for that version is not published yet: pin one that is with `--version <version>`, or build it — [The Simulation Container](../part-3-run-it/110-the-simulation-container.md#building-the-image-yourself) |
| `port is already allocated`, or `start` refuses because another install's container exists | Another EduMatcher stack (or anything else) holds 5560–5600, 8080–8082 or 8090–8097. Stop it first (`./edumatcher.sh stop` in its folder); only one stack can run at a time |
| The process table shows `dead` | Wait a minute: the container restarts dead processes once a minute. If it stays dead, see [Troubleshooting](../part-4-watch-and-teach/160-troubleshooting-and-faq.md) |
| No trading during the day | The trading hours are Stockholm's, whatever your own clock says, and Swedish holidays are closed. `./edumatcher.sh shell date` shows the time in Stockholm; or use [See a trading day now](#see-a-trading-day-now) |
