# Troubleshooting and FAQ

The commands below are run from `~/.edumatcher-sim`. Where a row says
`./edumatcher.sh shell …`, the command runs inside the container; on the
hand-built route type it without that prefix.

## When something does not work

| You see | Likely cause | Do |
|---|---|---|
| `pull access denied` / `manifest unknown` on `up` | The release you asked for (`EM_VERSION`, or `latest`) has no `edumatcher-ai-sim` image | Pin a release that has one, or [build it yourself](../part-3-run-it/110-the-simulation-container.md#building-the-image-yourself) |
| `port is already allocated`, or `start` refuses because another install's container exists | Another EduMatcher stack, or another program, holds 5560–5600, 8080–8082 or 8090–8097 | Stop the other stack (`./edumatcher.sh stop` in its folder, e.g. `~/.edumatcher`; from a checkout, `make down-all`); only one can run |
| Nothing trades | The market is closed: weekend, a Swedish holiday, or outside 09:00–16:05 Stockholm time | `./edumatcher.sh shell date` shows the time in Stockholm; `./edumatcher.sh shell pm-market-sim --status --id OPS01` says `PAUSED` while closed; for trading now, [accelerated time](../part-3-run-it/120-accelerated-time.md) |
| The market closed in the middle of the day and stays closed | The engine restarted (it starts `CLOSED`). The scheduler normally reopens it within seconds; without an `engine restarted` line in its log it missed the engine's start, and it catches up at the next scheduled phase | To catch up now: `./edumatcher.sh shell pkill -f pm-scheduler`; the container restarts it within a minute and it catches up to the current phase |
| Trading starts at the wrong hour | The trading hours follow the configuration's `locale.session_timezone` (`Europe/Stockholm`), not your computer's clock or `TZ` | Expected outside Sweden; set `session_timezone` in [your own configuration](../part-3-run-it/110-the-simulation-container.md#your-own-configuration) to trade in your own hours |
| `mm-bot` is `dead` right after a start | It started before the engine was ready and gave up | Nothing: the container restarts it within a minute |
| `mm-bot` restarted several times in a row after it died | The engine still holds the dead bot's session and refuses a second one for `MM01` | Nothing: the engine drops that session after three missed heartbeats, about three minutes, and the next restart logs on |
| A process keeps coming back as `dead` | It fails at start | Its console output: `tail -50 "data/emo/<name>.log"` (the process name as `status` shows it); and the Log Operator Console |
| `ai-swarm` dead, `ai-swarm.log` says a participant is missing | The deployed configuration does not register `AI001`–`AI100` (you deployed another one) | Deploy `s300-sim` or a configuration with those participants |
| `market-sim` dead, log says `no …/market_sim.yaml` | The deployed configuration came without a market model | Put a `market_sim.yaml` next to your `engine_config.yaml` and deploy again |
| Value and news traders send nothing | `pm-market-sim` is not running | `pm-opctl-cli list`; see the row above |
| Unknown profile `ai-sim` | `emo-config.yaml` in the data directory was written by an older release and replaces the built-in profiles | Delete `data/emo-config.yaml` (or add an `ai-sim` profile to it) and restart |
| `./edumatcher.sh traders N` changed nothing: still 100 traders trade | `data/emo-config.yaml` (from `pm-opctl-cli init`) names the swarm file of the old count | Delete `emo-config.yaml`, or edit its `--swarm` path ([Your own traders](../part-3-run-it/110-the-simulation-container.md#your-own-traders-or-process-flags)) |
| Swarm logs `cancel … never answered` (or `cancel of OCO … sending it again`) steadily, `actions/s` far below budget | The machine is overloaded: the exchange cannot keep up | Lower `budget` ([Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md#the-swarm)) or the trader count; check `docker stats` or `podman stats` |
| Swarm warns at start that participants `do not cancel all their orders on disconnect` | Your own configuration registers AI participants without `disconnect_behaviour: CANCEL_ALL`; orders left after a lost session would stay live without the trader knowing | Give them `CANCEL_ALL` and deploy again |
| The GUIs show no history, Order Book Viewer empty | The read-only API key does not match the deployed configuration | With your own configuration, set `PM_READONLY_API_KEY` to its read-only key (`pm-config-show -a`) |
| `data` keeps growing | Expected: most records are kept 7 days and the log 30 days, so it grows quickly for the first week, slowly until day 30, then levels off; it also grows during each day and shrinks at midnight, when the audit trail is compressed | [Running It for Weeks](150-running-it-for-weeks.md#what-grows) |
| After a restart the accelerated calendar went back in time | `EM_START` applies at every start | Remove `EM_START` after the first start ([Accelerated Time](../part-3-run-it/120-accelerated-time.md#traps)) |
| Prices drift far from the values | The market maker is not anchored, or there are too few value traders per symbol | `--anchor-sim`, the composition, `per_agent` ([Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md)) |

## FAQ

### First steps

**Do I need to know how markets work?** It helps. If an order book, a bid
and an ask are new to you, read [How an Exchange Works](../../../how-exchange-works.md)
and the Quick Start's [Your First Trade](../../quick-start/part-1-see-it-run/030-your-first-trade.md)
first: an hour on a quiet exchange makes this busy one much easier to read.

**Is it real money? Are these real companies?** No and no. The symbols
borrow familiar tickers, but the companies behind them are made up
(`./edumatcher.sh shell pm-compdb-cli show AAPL`), nothing connects to a
real market, and the money is a scoreboard.

**Which install should I use, the Quick Start's exchange or this one?** Both,
for different things. `~/.edumatcher` is a quiet exchange where only your
orders move prices, for learning one rule at a time; `~/.edumatcher-sim` is
this busy market. They are separate folders with separate data, and only
one can run at a time.

**Why do I see nothing happening?** Most likely the market is closed: it
keeps Stockholm trading hours on weekdays. See *Nothing trades* above, or
run the [accelerated clock](../part-3-run-it/120-accelerated-time.md).

**How do I log in as a student?** Open the Trading GUI at
<http://localhost:8093> and paste a desk key, `TRADER01` to `TRADER10`
([Ten-Minute Start](../part-1-start-here/020-ten-minute-start.md#open-the-browser-applications)
lists them). Or open a trader console: `./edumatcher.sh shell pm-alf-console
--id TRADER01`. One participant can be connected only once at a time.

**How do I stop it so it does not use my computer?** `./edumatcher.sh stop`.
Nothing runs afterwards; the data stays, and `./edumatcher.sh start` carries
on from there.

**How do I remove it completely?** `./edumatcher.sh uninstall --data`, then
delete `~/.edumatcher-sim`. The downloaded images stay until
`podman image prune -a` (or `docker image prune -a`).

**How do I report a problem?** On GitHub, at
<https://github.com/johan162/EduMatcher/issues>. Say which release
(`./edumatcher.sh shell pm-help | head -1`), how many traders and at what
speed, what you did and what you saw, with the time. The Quick Start's
[Reporting a problem](../../quick-start/90-backmatter/020-when-something-does-not-work.md#reporting-a-problem)
has the checklist, and [Reporting a Defect](../../architecture-and-development/part-4-developing/060-reporting-a-defect.md)
explains `pm-sim-forensics` and `pm-submit-bug` for evidence from a
simulation run.

### About the simulation

**Can students see the true values?** No. The values travel on the market
model's own sockets, bound inside the container, and the API serves them to
ADMIN keys only. Headlines are public; their impact on the values is not.

**Can students lose money to the bots?** Yes — that is the point. The AI
traders are participants like the students, and the informed ones trade on
better information. The P&L is play money.

**Can I trade against the AI traders with my own program?** Yes. Connect as
one of `TRADER01`–`TRADER10` through the API (port 8080) or the order
gateway (5565), exactly as on any EduMatcher exchange; the Protocols and
Clients book describes both.

**Do the AI traders learn?** No. Each follows its preset's fixed rules with
its own random choices. What changes from day to day is the market — the
values, the news, the other traders — not the rules.

**Is a run repeatable?** The model is seeded (`seed` in `market_sim.yaml`)
and so are the traders (`seed` in `swarm.yaml`), but the order in which
messages from a hundred traders reach the engine depends on timing, so two
runs diverge within seconds. The *statistics* of a run — how far prices
stray, how much each kind of trader makes — are repeatable; the exact
prices are not.

**How do I start over?** `./edumatcher.sh stop`, delete `data`,
`./edumatcher.sh start`.

**How do I give the market a fresh set of values without losing the
history?** Stop the stack, delete `data/market_sim_state.json`, start
it: the model starts again from the engine's previous closes.

**Why is there no trading at 09:00 on a Monday in January?** Swedish public
holidays — Epiphany, 6 January, for one — are closed days on the
`s300-sim` calendar. Use your own configuration's `locale.country` and `holidays`
settings to change the calendar.

**Can I run it in the cloud?** Yes; any machine with Docker or Podman, two
cores and 4 GB of memory will do for 100 traders. Mind the [classroom security notes](../part-3-run-it/110-the-simulation-container.md#opening-it-to-a-classroom)
before you publish the ports.

**Can I run two simulations side by side?** Not with the bundled compose
file: both would want the same ports. Copy it, change every host port and
the project and container names, and use a different data directory.
