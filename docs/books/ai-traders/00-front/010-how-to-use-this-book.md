# How to Use This Book

This book is about an exchange that trades on its own. By default, a hundred AI traders,
a market maker and a hidden model of what every share is really worth keep
300 order books busy all day, every trading day, for as long as you leave it
running. You watch it, teach with it, trade against it, and change how it
behaves.

| | |
|---|---|
| **Who it is for** | Instructors who want a live market for a class; students who want a market to trade in; anyone curious how prices form |
| **What you need** | A Linux or macOS computer (on Windows, WSL 2) with Podman or Docker for the container route, or Python 3.14 and `pipx` for the hand-built route; a terminal and a browser; at least two CPU cores, about 4 GB of free memory and 80 GB of free disk for a week of the default 100 traders (40 GB for a first day) (see [Ten-Minute Start](../part-1-start-here/020-ten-minute-start.md#before-you-start)) |
| **What you do not need** | Any finance background, any Python, programming experience or a copy of the source code |
| **Time** | Ten minutes to a running market (Part I); an afternoon to understand and tune it (Part II) |

## What you will be able to do

After this book you can:

1. start a complete simulated exchange — 300 shares, 100 AI traders, a
   market maker, news — with one command, and leave it running for weeks;
2. explain how a price on the exchange can be *wrong*, what the true value
   behind it is, and how trading discovers it;
3. read the news and rumours the market model publishes, and publish your
   own to move the market in front of a class;
4. change how the traders behave — calmer, wilder, faster to react, more
   or less informed — and know which setting does what;
5. run the calendar faster than real time, so a month of trading passes in
   a day;
6. watch all of it with the browser applications and the command-line tools.

## How the book is organized

| Part | Chapters | What you get |
|---|---|---|
| **I. Start here** | A Market That Runs Itself; Ten-Minute Start | What the simulation is, and a running one |
| **II. How it works** | The True Value; News and Rumours; How the AI Traders Decide; Tuning the Traders | The model behind the prices, the traders, and every setting that changes them |
| **III. Run it** | The Simulation Container; Accelerated Time; A Complete Set-up by Hand; AI Traders; Running the AI-Trader Swarm; The Market Model | The two ways to run it all, then the reference for each part |
| **IV. Watch and teach** | Watching the Market; AI Traders & News; Running It for Weeks; Troubleshooting and FAQ | What to look at, classroom exercises, and keeping it healthy |
| **Appendices** | Simulation Glossary | The words this book uses |

Part I is enough to get a market running. Part II is the heart of the book:
read it before you change anything. Part III starts with the two chapters
you will use with the container (the container itself and the accelerated
clock), then the set-up by hand; the rest of it is reference, to dip into
when you need a flag or a file. Part IV is for the days and weeks after.

!!! note "Chapters shared with other books"
    Five chapters of this book also appear in the book they were written for:
    *AI Traders* and *How the AI Traders Decide* in the Participant Guide,
    *Running the AI-Trader Swarm* and *The Market Model* in the Operator's
    Guide, and *AI Traders & News* in the Training Guide. They are the same
    text, kept in one place. Their links point into those books, and their
    examples use the smaller `s150-*` examples, started by hand. What they
    explain holds for the `s300-sim` set-up this book runs; their commands do
    not all fit the container. In the container, skip the steps that deploy
    an example (the container has deployed `s300-sim`, and the AI traders need
    it), and remove the market maker as
    [Tuning the Traders](../part-2-how-it-works/060-tuning-the-traders.md#the-market-maker)
    shows rather than with Ctrl+C: the container would restart it. Scenario
    files are in the image under
    `/opt/edumatcher/.venv/lib/python3.14/site-packages/docs/examples/news/`.

## The set-up this book runs

Everything here uses one bundled example, `s300-sim`, and one process
profile, `ai-sim`:

| | |
|---|---|
| **Symbols** | 300 shares in 11 industry sectors |
| **AI traders** | `AI001`–`AI100`, thirteen kinds (presets), each trading 30 symbols |
| **Market maker** | `MM01`, a bot quoting every symbol, nudged toward the true values |
| **People** | `TRADER01`–`TRADER10` (desks for students), `OPS01` (the instructor) |
| **Market model** | A hidden true value per share, with random news and rumours |
| **Hours** | 09:00–16:05, Monday to Friday, on the Swedish calendar and clock |

The container image `edumatcher-ai-sim` is exactly this default set-up, ready
to run. Its AI-trader count can be selected as 100 (the default), 150, 200,
250 or 300; more traders need more CPU, memory and disk, and full-week
capacity at the larger sizes has not been validated yet. See
[The Simulation Container](../part-3-run-it/110-the-simulation-container.md).

## Conventions

- A bare command in a `bash` block is typed in a normal terminal. The
  simulation is installed in `~/.edumatcher-sim` (`~` is your home
  directory), and every `./edumatcher.sh` command is run from there: `cd
  ~/.edumatcher-sim` first.
- The `pm-*` commands live *inside* the simulation container. Run one with
  `./edumatcher.sh shell <command>`, for example
  `./edumatcher.sh shell pm-market-sim --status --id OPS01`, or open a shell
  there with `./edumatcher.sh shell` and type the commands as shown. On the
  hand-built route ([A Complete Set-up by Hand](../part-3-run-it/100-a-complete-setup-by-hand.md))
  type them in any terminal instead. (`docker exec edumatcher-sim <command>`,
  or `podman exec`, does the same as `./edumatcher.sh shell <command>`.)
- The data directory is `~/.edumatcher-sim/data` on your computer and `/data`
  inside the container: the same files. From a clone of the repository,
  started with `make up-sim`, it is `deployment/docker/data-sim`.
- `[OPS01|ADMIN]>` is the prompt of the operator console (`pm-admin`);
  `[TRADER01]>` the prompt of a trader console (`pm-alf-console`).
- Output shown in a plain block is what you should see. Prices, times and
  counts will differ on your machine: the market is random, and so is the
  moment you look at it.
- Every number this book quotes about the simulation — how far prices stray,
  how much disk a day takes, how much CPU it needs — was measured on the
  set-up it describes. Where a number depends on your machine, the book
  says on what it was measured.
- `!!! tip`, `!!! note` and `!!! warning` boxes hold advice you can skip on a
  first reading; **Checkpoint** paragraphs tell you how to know a step worked.

## Where this book sits

This is one of twelve EduMatcher books. If the exchange itself is new to you,
read the [Quick Start Guide](../../quick-start/00-front/010-how-to-use-this-book.md)
first. It takes an hour, and every chapter here will be easier; its chapter
[A Market That Trades Itself](../../quick-start/part-2-next-steps/015-a-market-that-trades-itself.md)
is a gentle first look at this simulation. If markets are new to you,
[How an Exchange Works](../../../how-exchange-works.md) explains order books,
auctions and market makers from scratch.

## Where to get help

- [Troubleshooting and FAQ](../part-4-watch-and-teach/160-troubleshooting-and-faq.md)
  at the end of this book, and the
  [Simulation Glossary](../90-backmatter/010-simulation-glossary.md).
- The Quick Start's [When Something Does Not Work](../../quick-start/90-backmatter/020-when-something-does-not-work.md)
  for problems with the exchange underneath.
- The whole library online, with search: <https://johan162.github.io/EduMatcher/>.
- Bugs, wrong documentation and questions go to GitHub issues,
  <https://github.com/johan162/EduMatcher/issues>; the Quick Start's
  [Reporting a problem](../../quick-start/90-backmatter/020-when-something-does-not-work.md#reporting-a-problem)
  says what to include, and [Reporting a Defect](../../architecture-and-development/part-4-developing/060-reporting-a-defect.md)
  how to collect the evidence of a simulation run.
