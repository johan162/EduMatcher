# When Something Does Not Work

Try these in roughly this order. Most first-day problems are one of the
first three.

## Quick checks

| Question | Containers | Python package |
|---|---|---|
| Is everything running? | `./edumatcher.sh status` | `pm-opctl-cli list` |
| What did the exchange say when it started? | `./edumatcher.sh logs` | the log files under `<data directory>/emo/` (the directory itself is in `pm-opctl-cli show`) |
| Which configuration is actually deployed? | `./edumatcher.sh shell pm-config-show` | `pm-config-show` |
| What is each process doing? | Log Operator Console at <http://localhost:8091> | `pm-log-cli tail` |
| Am I looking at the exchange I think I am? | `./edumatcher.sh mounts` | `pm-setup --show` |
| Which ports are published? | `./edumatcher.sh urls` | — |

## Common first-day problems

**The installer or `./edumatcher.sh start` fails, or a container is missing.**
Run `./edumatcher.sh status` to see which container is down and
`./edumatcher.sh logs` (press `Ctrl-C` to stop watching) for the reason.
The usual causes are:

- *Neither Podman nor Docker is installed*, or Docker has no Compose support.
  Check with `podman --version` or `docker compose version`. On macOS the
  Docker Desktop application, or `podman machine start`, must be running.
- *The images could not be downloaded.* Check your internet connection and
  run `./edumatcher.sh pull`, then `./edumatcher.sh start` again.
- *Permission denied on the Docker socket* (Linux). Your user must be allowed
  to use Docker (see Docker's "post-installation steps for Linux"), or use
  Podman, which needs no special rights.
- *A port is already in use.* The exchange publishes 8080, 8081, 8090–8097
  and the gateway ports 5560, 5565, 5570, 5580, 5590 and 5600 on your
  computer. Stop whatever else uses them, or change a browser
  application's port in `.env` (for example `TERMINAL_GUI_PORT=8190`) and run
  `./edumatcher.sh restart`; `./edumatcher.sh urls` prints the addresses in
  use. Another running EduMatcher installation counts too (see *Two
  installations at once* below).

**A browser page does not open, or stays empty.** Open the address on the
same computer that runs the exchange: it listens on `localhost` only. If the
page opens but shows a disconnected banner, check `./edumatcher.sh status`.
An empty page can also be correct: see *When a display looks empty* in
[The Browser Applications](../part-1-see-it-run/040-the-browser-applications.md).

**The Trading GUI does not accept my API key.** Each configuration has its
own keys, so after you switch configuration the old ones stop working. Look
them up again with `./edumatcher.sh shell pm-config-show -a`. Paste the whole
key, with no spaces, and use the key of the participant you mean.

**The console says *Gateway already connected*.** A participant ID can be
connected once at a time. Another console, or a Trading GUI login, is using
it. Close that one, or use another participant such as `TRADER02`. A
console logs out when you type `EXIT`, close its window or kill it; only one
that crashed keeps the ID, and the message then says within how many seconds
(at most 15) the engine frees it.

**My orders disappeared.** When a trader disconnects (typing `EXIT`, or
closing the console window) the exchange cancels that trader's resting orders
in the bundled configurations. Orders with `TIF=GTC` are cancelled too; they
only survive a stop and start of the *exchange*, not a trader leaving.

**I want to start over.** Reset the saved state and keep the configuration:
stop the processes, clear them, restart.

```bash
./edumatcher.sh shell pm-opctl-cli stop
./edumatcher.sh shell pm-opctl-cli clear --state --yes
./edumatcher.sh restart
```

On the Python route use `pm-opctl-cli stop`, `pm-opctl-cli clear --state
--yes` and `pm-opctl-cli start`. `clear --all` also removes logs and audit
files.

**My order does not trade.** Nobody is waiting on the other side at a price
that crosses yours. That is the market working correctly. Look at the book
(`pm-viewer --symbol AAPL`, `BOOK|SYM=AAPL` in `pm-admin`, or the Order Book
Viewer) to see the best bid and ask.

**My order traded immediately, before the other trader did anything.** The
book already had liquidity: a market maker's seeded quote, or the
market-maker bot of the container's `mm-demo` profile, or orders saved from
an earlier run (the engine restores the same day's resting orders at start,
even after you switch configuration). Use an `-nomm` configuration and the
`default` profile, as in
[Your First Trade](../part-1-see-it-run/030-your-first-trade.md), to start
from an empty book.

**Every order is rejected with *Market is closed*.** The configuration has a
timetable and the exchange is outside trading hours, or was left in `CLOSED`.
Move it on by hand from `pm-admin` (`SESSION|STATE=PRE_OPEN`, then
`SESSION|STATE=CONTINUOUS`), as in
[Run a Trading Session](../part-2-next-steps/010-run-a-trading-session.md),
or use a `-basic` configuration, which has no timetable.

**The console will not connect, or says the participant is unknown.**
Participant IDs are case-sensitive and must exist in the deployed
configuration; `pm-config-show` lists them. On the container route, run the
console inside the exchange (`./edumatcher.sh shell`), not on your own
machine.

**`pm-*: command not found`.** On the container route the commands only exist
inside the exchange: open `./edumatcher.sh shell` first. On the Python route,
check that `pipx` put its directory on your `PATH` (`pipx ensurepath`).

**A recorder's numbers are missing trades.** `pm-stats`, `pm-clearing` and
`pm-audit` only record what happens while they are running. Start them before
the engine, which `pm-opctl-cli` and the container do for you.

**I changed the configuration but nothing changed.** A configuration must be
deployed and the processes restarted. On the container route,
`./edumatcher.sh config …` only takes effect after `./edumatcher.sh restart`.

**Two installations at once.** The exchange (`~/.edumatcher`), the
simulation (`~/.edumatcher-sim`) and a stack built from the source checkout
use the same ports, so only one can run. Stop one (`./edumatcher.sh stop` in
its folder) before you start another; `./edumatcher.sh mounts` shows which
one owns the ports.

**The simulation does not trade.** It keeps real trading hours, 09:00–16:05
Stockholm time on weekdays; outside them `pm-market-sim --status --id OPS01`
says `PAUSED`. Run it on an accelerated clock, as in
[A Market That Trades Itself](../part-2-next-steps/015-a-market-that-trades-itself.md#step-2-is-the-market-open).

## Still stuck?

The [FAQ](010-faq.md) answers the next layer of questions, and the Operator's
Guide has a full troubleshooting section in
[Running the Exchange](../../operator-setup/part-3-run/010-running-the-exchange.md).
The simulation has its own
[Troubleshooting and FAQ](../../ai-traders/part-4-watch-and-teach/160-troubleshooting-and-faq.md).

## Reporting a problem

If something in this guide does not work as written, or the exchange does
something you think is wrong, please report it. Problems, wrong documentation
and questions all go to the project's GitHub issues:
<https://github.com/johan162/EduMatcher/issues> (you need a free GitHub
account). Search the open issues first; someone may have reported it already.

**Note:** There is no explicit or implicit guarantee that your bug-report (even when/if confirmed) will be fixed immediately or in any particular way. This is a free hobby project and is maintained and developed solely by a single person. This is a complex system and any fix may require careful investigation and testing not to have unintended consequences. Please be patient and provide as much detail as possible to help diagnose the issue. Read "Reporting a Defect" section in the developers guide for information and what details to include, such as logs and audit trails.

A report that someone else can act on has six parts:

1. **The version and how you run it.** The first line of `pm-help` gives the
   version (`pm-help (EduMatcher) v0.92.0`); add the route (containers,
   simulation or `pipx`), your operating system, and the configuration
   (`./edumatcher.sh shell pm-config-show` shows it).
2. **What you did** — the exact commands, copied from your terminal, or the
   chapter and step of this guide.
3. **What happened** — the output or error message, copied as text, not a
   photo of the screen. Give the time, in UTC if you can.
4. **What you expected**, and why: for example, "the Quick Start, Step 6,
   shows a FILL line here".
5. **Whether it happens again** when you repeat it.
6. **The supporting logs** — any relevant log files, container logs, or output from `pm-opctl-cli health`. Use `pm-submit-bug` to collect them if possible.

The start-up output is often useful: `./edumatcher.sh logs` on the container
route, or the files in `emo/` in the data directory on the `pipx` route.

!!! warning "Do not post your keys or your data directory"
    Issues are public. Leave out API keys, passwords and the contents of
    `ref_data/`, and never attach the whole data directory.

For a problem in the simulation, or anything that needs logs and evidence,
the command `pm-submit-bug` builds a complete report from the data directory
and files it for you with the GitHub command-line tool `gh`. The
Architecture and Developer Guide chapter
[Reporting a Defect](../../architecture-and-development/part-4-developing/060-reporting-a-defect.md)
explains it and lists what to collect while the exchange is still running.
Report a suspected security problem privately, not as a public issue: use
**Report a vulnerability** at <https://github.com/johan162/EduMatcher/security/advisories/new>. The repository's `SECURITY.md` says
what counts and what to include.
