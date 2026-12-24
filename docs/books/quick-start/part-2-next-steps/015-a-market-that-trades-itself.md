# A Market That Trades Itself

!!! note "Learning objectives"
    After this chapter you will be able to:

    - install and start the AI market simulation next to (not at the same
      time as) the exchange you have used so far
    - tell the two installations apart, and switch between them
    - watch a trading day now, on an accelerated clock
    - trade against the AI traders, and see why a market order is risky in
      a thin book
    - see the hidden *true value* that drives the simulated prices

**Time:** about 30 minutes, plus a few minutes of downloading. **You need:**
the container route from [Install and Start](../part-1-see-it-run/020-install-and-start.md)
(Podman or Docker), and [Run a Trading Session](010-run-a-trading-session.md)
behind you, because the simulation keeps a real trading day with auctions.

## The exchange and the simulation

Everything so far ran a *quiet* exchange: nothing traded unless you traded.
That is the best way to see each rule at work, but it does not feel like a
market. The **simulation** is the same exchange with a crowd added:

| | **Exchange** (`~/.edumatcher`) | **Simulation** (`~/.edumatcher-sim`) |
|---|---|---|
| Installed with | `install.sh` | `install.sh --sim` |
| Symbols | your choice of configuration (3, 10, 30, …) | 300 fictitious companies in different industries (`s300-sim`) |
| Who trades | you, your classmates and, if you like, one market-maker bot | you, plus 100 AI traders (up to 300), a market maker and a news feed |
| Trading hours | always open on the `-basic` configurations | 09:00–16:05 Stockholm time on weekdays, or an accelerated clock |
| Best for | learning one rule at a time | watching price discovery, news and liquidity; trading in a busy market |

Underneath, the simulation adds three programs to the process table:
`pm-market-sim` keeps a hidden **true value** for every company and moves it
with simulated news and rumours, `pm-ai-swarm` runs the AI traders, who each
form their own (imperfect) view of that value and trade on it, and
`pm-mm-bot` quotes as a market maker.

!!! warning "Only one at a time"
    Both installations use the same ports (8080–8097 and 5560–5600), so only
    one can run. Stop the exchange before you start the simulation, and the
    other way round. Your data in each one's `data` folder is kept.

## Step 1: Stop the exchange and install the simulation

If your home directory is on btrfs (the default on Fedora and openSUSE), run
`mkdir -p ~/.edumatcher-sim/data && chattr +C ~/.edumatcher-sim/data` first:
the simulation writes its databases all day, and on btrfs's copy-on-write
they slow down as they grow (see [The filesystem under the data
directory](../../operator-setup/part-1-install-and-deploy/010-installation.md#the-filesystem-under-the-data-directory)).

```bash
cd ~/.edumatcher
./edumatcher.sh stop
curl -fsSL https://raw.githubusercontent.com/johan162/EduMatcher/main/deployment/curl/install.sh | bash -s -- --sim
cd ~/.edumatcher-sim
```

The installer pulls the simulation image (and the browser applications, if
they are not on your computer yet) and starts everything. It ends by
printing the addresses and the first API keys:

```text
The first five API keys and the Admin key are:

====================================================
| Participant | Role         | API key             |
|-------------|--------------|---------------------|
| TRADER01    | student desk | key-trader01-rwlr0v |
| TRADER02    | student desk | key-trader02-uzytnc |
...
| OPS01       | (ADMIN)      | key-ops01-3e34rs    |
====================================================
```

Unlike the exchange's generated keys, these are fixed and published in the
documentation, which is fine on your own computer (the ports listen on
`localhost` only). There are ten student desks, `TRADER01` to `TRADER10`.

**Checkpoint.** `./edumatcher.sh status` lists every process as `running`.
The last three rows are the simulation:

```text
✅ mm-bot              68    00:00     51.2  running         no healthcheck or tcp check configured
✅ market-sim          70    00:00     50.5  running         no healthcheck or tcp check configured
✅ ai-swarm            72    00:00     51.5  running         no healthcheck or tcp check configured
```

The same `./edumatcher.sh` commands work here (`status`, `urls`, `shell`,
`logs`, `stop`, `start`), always on the installation whose folder you are in.
There is no Configuration GUI in the simulation; the other browser
applications are on their usual addresses.

## Step 2: Is the market open?

The simulation keeps real trading hours. Outside them everything runs, but
nothing trades. Ask the simulation itself, as the operator `OPS01`:

```bash
./edumatcher.sh shell pm-market-sim --status --id OPS01
```

```text
pm-market-sim: PAUSED seq=0 symbols=300 open_rumours=0
no values while the exchange is not trading continuously
```

`PAUSED` means the market is closed. To see a trading day **now**, whatever
the time, run the simulation's calendar ten times faster, starting two
minutes before a Monday open:

```bash
./edumatcher.sh speed 10 2026-11-02T08:58
./edumatcher.sh restart
```

The pre-open starts within seconds, the opening auction about two and a half
minutes later, continuous trading half a minute after that, and the whole day
takes about 42 minutes. Wait three or four minutes and ask again:

```text
pm-market-sim: RUNNING seq=47 symbols=300 open_rumours=0
symbol        value        mid  mid/value
CMI          119.40     123.44     +3.38%
AEP          272.61     265.31     -2.68%
INTU          78.70      76.75     -2.47%
```

`value` is the hidden true value, `mid` is the middle of the best bid and
ask in the order book, and the last column is how far the market's price is
from the truth. Students cannot see `value`; making money means estimating
it better than the crowd. Your symbols and numbers will differ.

`./edumatcher.sh speed 1` and a restart return to real trading hours.

## Step 3: Watch it

Open <http://localhost:8090> (TapeDeck) and <http://localhost:8094> (Order
Book Viewer) during trading. Prices tick, trades print on the tape and news
items appear. In the Order Book Viewer the book of a busy symbol changes
every second or two. The Operator Dashboard at <http://localhost:8095> shows
how busy the exchange is and whether every process is healthy.

## Step 4: Trade in it

Open a shell and a trader console, exactly as before:

```bash
./edumatcher.sh shell pm-alf-console --id TRADER01
```

First, the lesson every new trader learns once. Send a market order for a
few shares of a symbol:

```text
[TRADER01]> NEW|SYM=AAPL|SIDE=BUY|TYPE=MARKET|QTY=10
[07:10:31.374] ACK       0991f42bb4ee9339ff2c73788b8431c0  order accepted
[07:10:31.375] FILL      0991f42bb4ee9339ff2c73788b8431c0  qty=7 @80.77  remaining=3  [PARTIAL]
[07:10:31.377] CANCELLED 0991f42bb4ee9339ff2c73788b8431c0 reason=INSUFFICIENT_LIQUIDITY
```

What you see depends on the book at that moment. Here only 7 shares were
offered, so 7 traded and the rest of the market order was cancelled: a market
order never rests. In a thin book it can also trade at a much worse price than
you expected. That is why most traders use **limit orders**: look at the book
first, in the Order Book Viewer or with `pm-viewer --symbol AAPL` in a second
shell, then send a limit order at a price you choose and let it rest. `POS`
shows your position and P&L, as in [Your First Trade](../part-1-see-it-run/030-your-first-trade.md).

You can also log in to the Trading GUI at <http://localhost:8093> with
`TRADER01`'s key, after you have left the console (`EXIT`): one ID can be
connected only once at a time.

Every symbol has a made-up company behind it, with a sector, a history and
financial figures. The Trading GUI's Company tab shows it, and so does
`./edumatcher.sh shell pm-compdb-cli show AAPL`. The container builds this
company database at its first start. With a `pipx` installation, `pm-setup`
builds it (see
[A Complete Set-up by Hand](../../ai-traders/part-3-run-it/100-a-complete-setup-by-hand.md)).

## Step 5: Stop it, and go back to the exchange

```bash
cd ~/.edumatcher-sim
./edumatcher.sh stop
cd ~/.edumatcher
./edumatcher.sh start
```

Both installations keep their data. To remove the simulation completely:
`./edumatcher.sh uninstall --data` in `~/.edumatcher-sim`, then delete the
folder.

!!! tip "Leaving it running"
    The simulation is built to run for days or weeks, trading every weekday
    on real hours: start it on a spare computer and it is a market your class
    can visit at any time. It needs about 4 GB of memory, and the data grows by
    about 35 GB a trading day before older records are deleted, so keep
    80 GB free. The book below explains how.

## Where to read more

| If you want to… | Read |
|---|---|
| Understand the true value, the news and the traders | [AI Traders and Market Simulation](../../ai-traders/00-front/010-how-to-use-this-book.md), starting with [The True Value](../../ai-traders/part-2-how-it-works/030-the-true-value.md) |
| Change the number of AI traders, the speed or the start time | [The Simulation Container](../../ai-traders/part-3-run-it/110-the-simulation-container.md) and [Accelerated Time](../../ai-traders/part-3-run-it/120-accelerated-time.md) |
| Run the simulation with `pipx` instead of containers | [A Complete Set-up by Hand](../../ai-traders/part-3-run-it/100-a-complete-setup-by-hand.md) |
| Fix a simulation that does not trade | [Troubleshooting and FAQ](../../ai-traders/part-4-watch-and-teach/160-troubleshooting-and-faq.md) |
