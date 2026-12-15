# Audit Replay (pm-audit-replay)

!!! note "Learning objectives"
    After reading this page you will understand:

    - Why a second tool reads the same audit trail `pm-audit-cli` already reads
    - The four-layer model — Event, Fact, Episode, Narrative — and what each adds
    - Why this is a tool for debugging **the exchange**, not for trading on it
    - Every subcommand and option, and which combinations are refused
    - The anomaly codes and what each one indicates
    - The five output formats and how to interpret text and NDJSON
    - A cookbook of investigations, from "what happened to this order" to
      "is this build's trail clean?"



## Background

The [audit trail](020-audit-trail.md) records every message the exchange published,
exactly as it was broadcast. That is the right thing to record and the wrong
thing to read.

A single limit order that partially fills produces an `order.new`, an
`order.ack`, an `order.fill` for each side, a `trade.executed`, a
`drop_copy.fill`, and a `book` snapshot — six to eight lines, interleaved with
everything else the exchange was doing in the same millisecond. Answering
*"why did this order not fill?"* from that file means reconstructing, by hand
and by eye, facts the log contains but does not state:

- Which `order.fill` belongs to which `trade.executed`
- Whether the ack really preceded the fill, or only appears to because of the
  order the recorder happened to write them in
- Whether `price_ticks: 7569` is 75.69 or 7.569 for this symbol
- Which of the six cancellations a kill switch produced were the ones it
  claimed

`pm-audit-cli` answers *"which lines match this filter?"*. `pm-audit-replay`
answers *"what happened, in order, and why?"* — it reconstructs the causal
structure the trail records and then narrates it in English.

Both read the same files, read-only, and neither needs the other. The
recorder does not have to be running.

!!! warning "This is a tool for debugging the exchange, not for trading on it"
    Every other chapter in this guide describes something a participant, an
    operator, or a student uses to run or observe a market. This one does not.
    `pm-audit-replay` exists to answer questions about **the exchange's own
    correctness** — did the matching engine publish what it should have, in
    the order it should have, with the quantities it should have.

    Its audience is whoever is changing the engine, the gateways, or the
    message specification, and its findings are stated in terms of internal
    invariants rather than in terms of anything a trader can act on. A trader
    who wants to know what happened to an order should use the
    [Trading GUI](../../participant-guide/part-6-front-ends/020-trading-platform-gui.md), the [drop copy](../../protocols-and-clients/part-3-session-behaviour/060-drop-copy.md) feed,
    or `pm-audit-cli`.



## How it works

### Four layers

Each layer adds exactly one thing, which is what keeps the narrator from
becoming a pile of per-topic special cases.

```mermaid
flowchart TB
    E["Event\naudit.log line, verbatim"]
    F["Fact\nunits, clocks and topic resolved"]
    EP["Episode\ncausally connected Facts\nwith one business meaning"]
    N["Narrative\nprose / NDJSON / JSON / Markdown"]
    E --> F --> EP --> N
```

| Layer | Adds | Example |
|---|---|---|
| **Event** | Nothing — the line as `pm-audit` wrote it | `[..] [order.fill.TRADER01] {...}` |
| **Fact** | Resolved units, clocks and wildcard topics. Removes ambiguity; adds no information | `price_ticks: 7569` → `75.69`, `order.fill.TRADER01` → kind `order.fill`, actor `TRADER01` |
| **Episode** | Grouping. One order, one trade, one quote, one command — with its outcome and its derived facts | "order `4f2c9a…`, PARTIAL, 150 of 200 filled, VWAP 74.80" |
| **Narrative** | Wording. A pure function of the episode graph | "TRADER01 submitted buy limit 200 AAPL @ 75.69" |

### Where the causality comes from

Every message the exchange publishes carries a **causal envelope**: a `msg_id`
(a ULID), the `causation_id` of the message that caused it, and a
`correlation_id` naming the whole chain. So in the common case the tool does
not infer causality — it *reads* it.

Where an envelope is absent (an archived log from before the envelope landed)
the resolver falls back through four tiers, and every link it produces carries
a confidence:

| Confidence | Meaning |
|---|---|
| `RECORDED` | The publisher stated it, via `causation_id` |
| `CERTAIN` | A structural identity in the payload, e.g. `trade_ids` naming the trade |
| `STRONG` | An unambiguous match on ids and time |
| `HEURISTIC` | A plausible match. Always hedged in the prose — never stated as fact |

`pm-audit-replay stats` reports the mix. On a log captured since the envelope
landed, `RECORDED` and `CERTAIN` should account for essentially all of it.

### Ordering

The trail is written in *receipt* order, which is not always *publication*
order. Replay uses the publisher's socket-wide `eseq` to recover publication
order: an engine can preserve an inbound gateway message's `msg_id`, so that
ULID's timestamp does not always say when the engine published it. `eseq`
increases across topics and resets when the engine publishes `system.startup`;
replay assigns a local `publisher_run` number at each such boundary and orders
by that run and `eseq`. This `publisher_run` is a replay ordering aid, **not**
the engine's payload `run_seq`.

For older records without `eseq`, replay falls back to the ULID timestamp,
then audit receipt time and read order. In logs mixing sequenced and
unsequenced records within one run, their relative order cannot be established
from the available metadata. The `receipt_ts` shown in output remains the
audit receipt timestamp; it is not replaced by `eseq`.

A **reorder window** bounds that sort so a log larger than memory can still be
read: `--reorder-window` defaults to 2000 facts or 5 seconds, whichever comes
first. A fact arriving after its window has closed is emitted where it landed
and tagged `LATE_ARRIVAL` rather than silently misplaced.

!!! tip "Why `eseq` is the ordering authority"
    The engine stamps `eseq` immediately before publishing each message on its
    socket. The `msg_id` may belong to a gateway and be preserved unchanged
    during republishing, so ordering by its timestamp can place the message
    before events the engine actually published first. `msg_id` remains the
    identity used for causality; `eseq` tells replay when the engine published
    the recorded message.

### The episode index

The reports — `stream`, `episodes`, `digest`, `anomalies` and `stats` —
reconstruct their window straight off the log and never build or read an
index. Only `story` needs random access to the trail: the SQLite index at
`data/audit_replay.db` materialises the episode model so that `story` can find
one order without re-reading the log. `index` builds it ahead of time.

| Property | Behaviour |
|---|---|
| Used by | `story` and `index` only |
| Built | When `story` or `index` finds it absent, or built under other reconstruction rules, another schema or other detection settings; and on `--rebuild` |
| Trail grown since | `story` answers from the index as it stands and says on stderr how far it reaches (`covered_to`) and that `--rebuild` includes the rest; `index` rebuilds. A trail that is not the one indexed — another `--date`, a day archived since — is rebuilt |
| Covers | The whole log, always — never the window of the query that built it |
| Incremental | **No.** A rebuild reads the whole trail — see AR-3.4 in the design |
| Size | About 2.8× the log (it keeps every payload, which is what makes it a complete substitute): 708 MB for one 256 MB simulation part |
| Build rate | About 6 000–7 000 lines/s: 54 s for one simulation part (375 000 lines) |
| Written | To a scratch file beside it, moved into place when complete: a reader sees the old index or the new one, and an interrupted build leaves the old one |
| Discarded | When its schema version is not current — no migration, by design |
| Refused | A `--db` that names a file which is not an episode index (another tool's database, a text file) is refused with exit 2 and left untouched |

!!! warning "A simulation day is large"
    A simulation day is about 27 million lines in seventy-odd 256 MB parts.
    Building its index takes over an hour and some 50 GB of disk, so build it
    once, with `index`, and let `story` read it as the day grows. The reports
    read only their window: a `--from`/`--to` or `--last` that covers an hour
    reads an hour. Closed parts that end before `--from` are not opened at all.

!!! tip "Why the index ignores the window"
    A cache may not depend on the question that populated it. Narrowing the
    build by `--from`/`--to` produced an index whose currency check — a
    source-file fingerprint — could not see the window it was built to, so a
    later, wider query was answered from a truncated model and said nothing
    about it. Putting the window into that check would be worse: `--last` is
    relative, so it moves, and almost every call would rebuild.

### Memory

`anomalies`, `digest --top N` and `stats` keep the findings, the N most
significant episodes or a set of counters, so their memory does not grow with
the window. `episodes`, and `digest` without `--top`, keep one row per episode
— its columns, findings and figures, never its facts. `stream` and `story`
narrate across episodes (a sentence names the counterparty's order) and hold
their whole window: about 6.5 KB a line, so 2.5 GB for one simulation part.
Narrow a `stream` to the minutes, symbols or gateways you need.



## Subcommands

| Subcommand | What it does | Needs the index |
|---|---|---|
| `stream` | Narrates a window chronologically. The default view | No |
| `story` | Narrates one entity and everything causally connected to it | **Yes** |
| `digest` | One paragraph per episode, most significant first | No |
| `episodes` | The index as a table, one row per episode | No |
| `anomalies` | Every finding, worst first, each with the `story` command to run next | No |
| `stats` | Link confidence, envelope coverage and anomaly counts over the window | No |
| `rerun` | Feeds the trail's commands to a fresh engine and compares what it publishes | No |
| `queue` | Follows one resting order, or one price level, through the queue (observes the re-run) | No |
| `index` | Builds or refreshes the episode index; `--stats` reports what it holds | — |

### `story` selectors

Exactly one is required.

| Selector | Follows |
|---|---|
| `--order ORDER_ID` | An order (an unambiguous prefix will do) |
| `--trade TRADE_ID` | A trade and both its legs |
| `--quote QUOTE_ID` | A quote and its derived leg orders |
| `--oco OCO_ID` | An OCO pair |
| `--combo COMBO_ID` | A combo and its legs |
| `--command COMMAND_ID` | A risk or admin command and its effects |
| `--client-tag TAG` | Whatever carries the client's own tag |
| `--chain ULID` | A whole causal chain — the complete descent, no `--depth` needed |
| `--msg ULID` | One message and what it caused |

`--depth N` (default 2) bounds link-following for every selector except
`--chain`. `--strict-causality` follows only `RECORDED` links, so the result
contains nothing the tool inferred.

### Per-subcommand options

| Subcommand | Option | Meaning |
|---|---|---|
| `index` | `--stats` | Report what the index holds once it is current |
| `digest` | `--top N` | Show only the N most significant episodes |
| `digest` | `--significance {anomalies,notional,qty,duration}` | What makes an episode significant (default: anomalies, then notional) |
| `episodes` | `--outcome OUTCOME` | Restrict to outcomes, e.g. `REJECTED` (repeatable) |
| `anomalies` | `--severity {error,warn,info}` | Report findings at this severity or worse (default: `info`) |



## Global options

Every option below is accepted by every subcommand, as are `-h`/`--help`.
`--version` is accepted by the top-level command.

### Source

| Option | Default | Meaning |
|---|---|---|
| `--log-file PATH` | `<DATA_DIR>/audit.log` | The trail to read: the live trail — every not-yet-archived day part, then this file. An archive or day part named here is read alone |
| `--db PATH` | `<DATA_DIR>/audit_replay.db` | The episode index `story` and `index` use. The reports never open it; they name it in the `story` commands they suggest |
| `--rebuild` | off | `story`, `index`: rebuild the index first. Refused by every other subcommand |

!!! warning "Day parts are part of the trail"
    `--log-file audit.log` reads the unarchived day parts in `audit/` beside
    it as well. That is right for a real trail and surprising for a scratch
    one: a previous run's parts left in the same directory are replayed
    alongside the current one. If two runs replay the same seeded dataset,
    every order appears twice and the tool correctly reports each as
    `ACK_DUPLICATE`.

### Window

| Option | Meaning |
|---|---|
| `--from ISO_TS` | Start of window (ISO-8601, or `YYYY-MM-DD`) |
| `--to ISO_TS` | End of window. A bare `YYYY-MM-DD` is the end of that day, as in `pm-audit-cli` |
| `--date YYYY-MM-DD` | Replay this trading day (session timezone) from its archive, or from its parts before it is archived. Not a time window: the day is its files |
| `--last DURATION` | Relative window: `15m`, `2h`, `1d` |

`--date` cannot be combined with `--from`/`--to`, with `--last`, or with an
archive given as `--log-file`; `--last` cannot be combined with `--from`/`--to`.
`--from`, `--to` and `--last` are UTC, which is what the trail records —
`--tz` changes what is displayed, never what is selected. Yesterday replays
from its archive with `--date`; today replays by default, across the midnight
close, with no event repeated or missing. The episode index follows the file
set, so `story` rebuilds it once a day has been archived.

The window narrows the **query**, never the index: an index always covers the
whole log, so the same one answers a wide question and a narrow one. Passing
`--from`, `--to` or `--last` to the `index` subcommand is refused rather than
ignored; `--date` is accepted, because a day is its files.

A report reads the lines of its window: an order submitted before `--from`
whose fill is inside it appears by its tail, with the fill, and an order whose
submission is inside the window but whose fill is after `--to` appears without
it. Widen the window when an episode looks cut.

### Filters

| Option | Meaning |
|---|---|
| `--symbol SYMBOL` | Restrict to one or more symbols (repeatable) |
| `--gateway GW_ID` | Restrict to one or more gateways (repeatable) |
| `--kind KIND` | Restrict to episode kinds (repeatable) |

Episode kinds are `order`, `trade`, `quote`, `oco`, `combo`, `command`,
`market_phase`, `session`, `gateway`, `index`, `recovery` and `orphan`.

Outcomes are `FILLED`, `PARTIAL`, `CANCELLED`, `REJECTED`, `EXPIRED`,
`ACCEPTED`, `DENIED`, `OPEN` and `UNKNOWN`.

### Output

| Option | Default | Meaning |
|---|---|---|
| `-q` | — | Detail level 0: episode outcomes only |
| `-v`, `-vv`, `-vvv` | level 1 | Raise the detail level |
| `--format {text,ndjson,json,markdown,csv}` | `text` | Output shape |
| `--show-source` | off | Append `audit.log:LINE` to every narrated line |
| `--show-units` | off | Append unit provenance to every price |
| `--explain` | off | Show link evidence and confidence inline |
| `--id-len N\|full` | `6` | Order-id abbreviation. Lengthened automatically if two ids would collide |
| `--actor-style {id,descriptive}` | `id` | `TRADER01`, or `TRADER01 (Nordic Equities desk)` |
| `--reorder-window SPEC` | `2000/5s` | Reorder buffer, as a fact count or a duration |
| `--tz TZ` | `UTC` | Render timestamps in this zone. An unknown zone is an argument error |
| `--no-color` | off | Never emit ANSI colour, even to a terminal |
| `--force-color` | off | Always emit it, even when stdout is not a terminal |

### Colour

Colour is on when stdout is a terminal and off otherwise, so a redirect or a
pipe gets plain text without anyone asking:

```bash
pm-audit-replay anomalies --severity warn            # coloured
pm-audit-replay anomalies --severity warn > run.txt  # plain, automatically
pm-audit-replay stream | wc -l                       # plain, automatically
```

Three ways to end up plain, and two of them need no flag:

| | |
|---|---|
| `--no-color` | The caller asked |
| `NO_COLOR` set in the environment | The convention the rest of the tree follows |
| stdout is not a terminal | A redirect, a pipe, a CI job, a captured test |

#### Paging

That last rule is a guess at what is on the other end of the pipe, and there
is one common case where it guesses wrong: a pager. `less` ends at a terminal
the tool cannot see, so the colour is switched off exactly when it would have
been most useful — a long `stream` is the output most worth paging.

`--force-color` overrides the guess. `less` needs `-R` to render the escapes
rather than print them:

```bash
pm-audit-replay stream -vv --force-color | less -R
pm-audit-replay anomalies --severity warn --force-color | less -R
```

Set `LESS=-R` in your shell profile and the `-R` becomes unnecessary.

`--force-color` beats `NO_COLOR` in the environment — a flag you typed is a
more specific instruction than a default you may not remember setting. It
cannot be combined with `--no-color`; asking for both is an argument error
rather than a silent winner.

What gets a hue is what a reader scans for, and nothing else — a report where
every column is coloured is one where no column stands out:

| Where | What |
|---|---|
| Every narrated line | The clock is dimmed: findable when scanned for, out of the way when not |
| `-v` and above | The annotation lines beneath a sentence are dimmed as a group — they are supporting evidence, and reading a page of them at full weight is what makes `-vvv` unreadable |
| `anomalies` | `ERROR` red, `WARN` yellow, `INFO` cyan; the code in bold; the `->` story suggestion dimmed |
| `episodes` | The outcome column — `REJECTED`/`DENIED` red, `CANCELLED`/`EXPIRED` yellow, `FILLED` green, `OPEN`/`UNKNOWN` dim |
| `digest` | The anchor in bold, the derived numbers dimmed, a finding line red or yellow by its worst severity |
| `stats` | Section headings in bold |

`ndjson`, `json`, `markdown` and `csv` are never coloured, whatever stdout is.
They are formats something else reads.

!!! tip "Colour is applied after the layout, never before"
    `episodes` pads each cell to a column width and paints afterwards. The
    other order pads to the wrong width, because an escape code is characters
    the terminal never shows — the table would look ragged by exactly the
    length of the codes.

### Detection

| Option | Default | Meaning |
|---|---|---|
| `--strict` | off | Also report findings that are expected at a window edge (`ARRIVAL_SEQ_GAP`) |
| `--clock-skew-warn SECONDS` | `0.1` | Engine/receipt clock difference worth reporting; a finite number ≥ 0 |

Detection settings are part of what makes an index stale: changing them
forces `story` to rebuild it, so a stored index can never disagree with the
flags that produced it.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Success, including a report with no findings |
| `1` | Nothing to narrate: the window holds no episode (`stats`: no fact), `story` finds nothing matching, or there is no audit log at the given path. `rerun`: a difference. `queue`: the order is not in the trail |
| `2` | Argument error: no subcommand, a format a subcommand cannot produce, a value out of range (`--top 0`, a negative `--clock-skew-warn`), `--rebuild` on a report, an option `rerun`/`queue` would ignore, an ambiguous `queue --order` prefix, or a `--db` that is not an episode index |
| `3` | `rerun` or `queue`: the trail cannot be re-run (see [Re-executing the trail](#re-executing-the-trail)) |



## What it can catch

Reconstruction gives consistency checks almost for free, and these are the
real prize: a bug that is hard to find in the raw log is usually a bug that
breaks one of these invariants.

Each finding names the episode it belongs to and prints the `story` command
that shows it, because the next thing anyone does with a finding is go and
look at it.

Three severities: **error** is a broken invariant, **warn** is something a
reader should look at, **info** is something expected at a window edge.

### Lifecycle

| Code | Severity | Condition |
|---|---|---|
| `ACK_MISSING` | warn | An `order.new` with no `order.ack` inside the window |
| `ACK_DUPLICATE` | error | One order accepted twice |
| `FILL_BEFORE_ACK` | warn | A fill whose canonical key precedes its ack — a genuine inversion, not a reorder artefact |
| `FILL_AFTER_TERMINAL` | error | A fill for an order the trail has already ended, within the reorder window of its end (see below) |
| `ILLEGAL_STATUS_TRANSITION` | error | A status change outside `NEW → PARTIAL → FILLED \| CANCELLED \| REJECTED \| EXPIRED`, within the reorder window of the order's end |
| `TERMINAL_MISSING` | info | An order still open when the window ends |
| `CANCEL_UNSOLICITED` | warn | `order.cancelled` with no recorded cause (`causation_id`), no request in its episode and no `cancel_reason`. An OCO's or a quote's legs cancelled by an `order.oco_cancel` or `quote.cancel` name that request as their cause |
| `CANCEL_UNMATCHED` | warn | `order.cancel` with nothing coming back. A cancel that lost the race to a fill, and its `ORDER_NOT_FOUND` refusal, join the order's episode and are not reported |
| `FILL_STATUS_DISAGREE` | error | An `order.fill` whose `status` and `remaining_qty` contradict each other — `FILLED` with quantity left, or `PARTIAL` with none |

### Quantity and price conservation

| Code | Severity | Condition |
|---|---|---|
| `QTY_MISMATCH` | error | `Σ fill_qty ≠ quantity − remaining_qty` — the tool's own tally against the engine's; a late fill counts only within the reorder window of the order's end |
| `REMAINING_NOT_MONOTONIC` | error | `remaining_qty` rose across fills of one order |
| `TRADE_LEG_MISSING` | error | A `trade.executed` with fewer than two `order.fill` legs naming it |
| `FILL_WITHOUT_TRADE` | error | An `order.fill` whose `trade_ids` name no `trade.executed` in the window |
| `LEG_QTY_DISAGREE` | error | The two legs of one trade report different `fill_qty` |
| `LEG_PRICE_DISAGREE` | error | The two legs report different `fill_price` |
| `PRINT_QTY_DISAGREE` | error | A non-coalesced leg whose `fill_qty` is not the trade's printed `quantity`. Two equally wrong legs agree with each other; neither can argue with the tape |
| `PRINT_PRICE_DISAGREE` | error | The same for `fill_price` against the trade's `price` |
| `TRADE_LEG_UNKNOWN` | error | A leg whose `order_id` is neither the trade's `buy_order_id` nor its `sell_order_id` |
| `LIQUIDITY_FLAG_DISAGREE` | error | A `liquidity_flag` that contradicts the trade's `aggressor_side`. A billing invariant — maker and taker fees invert on it |
| `DROP_COPY_DISAGREE` | error | A drop copy whose `fill_qty`, `fill_price` or `symbol` differs from the `order.fill` it copies |
| `DROP_COPY_MISSING` | warn | A trade that did not produce two drop copies, one per counterparty. Silent when the window holds no drop-copy feed at all |
| `PRICE_THROUGH_LIMIT` | error | A fill outside its order's limit — a buy above it or a sell below it |
| `PRICE_OUTSIDE_CORRIDOR` | warn | A print outside the circuit-breaker corridor in force for its symbol |

!!! note "How far after an order's end a late fill is seen"
    Once an order's episode has ended and the reorder window has passed it
    (2 000 facts or 5 seconds; at simulation rate 2 000 facts is about 0.2 s),
    the tool forgets the order, which is what keeps memory flat over a day. A
    fill or status change that arrives later is still narrated, in an episode
    of its own, but `FILL_AFTER_TERMINAL`, `ILLEGAL_STATUS_TRANSITION` and the
    late fill's share of `QTY_MISMATCH` are not reported for it. A late fill
    from an engine defect normally follows within milliseconds; to look further,
    widen the window with `--reorder-window 200000` (a fact count) or
    `--reorder-window 60s`.

!!! tip "Why both tallies are kept"
    `QTY_MISMATCH` compares what the fills add up to against what the engine
    said was left. Keeping both numbers is the point: it is what caught the
    engine publishing `fill_qty` as a running total rather than as the
    quantity matched in that event, which every consumer summing the field
    was over-counting.

### Ordering, clocks and the envelope

| Code | Severity | Condition |
|---|---|---|
| `SEQ_GAP` | error | A gap in a topic's dense per-topic `seq` — a **proof** that messages are missing from the trail |
| `ESEQ_GAP` | error | A gap in the engine publisher's socket-wide `eseq` — messages are missing across the stream, including a topic's last message |
| `ESEQ_DISCONTINUITY` | error | A repeated or decreasing `eseq` without a `system.startup` boundary |
| `TRADE_COUNTER_GAP` | error | A gap in the per-run trade counter. Redundant with `SEQ_GAP`, kept because it localises the loss to the trade stream |
| `MSG_ID_DUPLICATE` | error | Two messages with the same `msg_id`. Should be impossible; would mean a ULID generator shared unsafely across threads |
| `CHAIN_BROKEN` | error | An effect whose `correlation_id` differs from its cause's, which breaks `story --chain` |
| `CAUSE_NOT_FOUND` | warn | A `causation_id` naming a `msg_id` nowhere in the window. Usually the window starts too late |
| `CLOCK_SKEW` | warn | The engine's own clock and `pm-audit`'s receipt clock differ by more than `--clock-skew-warn` |
| `LATE_ARRIVAL` | info | A fact arrived after its reorder window had closed |
| `CLIENT_CLOCK_ABSURD` | info | An `order.new` client clock more than an hour from receipt. Harmless — priority is `arrival_seq` — but worth knowing |
| `DROP_COPY_SEQ_GAP` | error | A gap **or a repeat** in the drop-copy feed's own payload `seq`, tracked independently per gateway. Not covered by `SEQ_GAP`, which reads the audit metadata's per-topic sequence |
| `ARRIVAL_SEQ_REUSED` | error | A repeated or decreasing `arrival_seq` within one run: two orders claiming one queue position. Always reported, unlike the gap below |
| `ARRIVAL_SEQ_GAP` | info | A gap in `arrival_seq` within one run. Expected whenever the window omits another gateway's orders, so `--strict` only |
| `RUN_SEQ_CHANGE` | info | An engine restart observed mid-window. Not a fault, but nothing may be compared across it |
| `RECORDER_RESTART` | info | `pm-audit` was (re)started just before this line, so nothing was recorded while it was down. See [What can be lost](020-audit-trail.md#what-can-be-lost) |
| `ENVELOPE_MISSING` | info | An engine-published message with no envelope. Expected on archived lines; on a current log, a publisher is bypassing `CausalPublisher` |

### Command reconciliation

| Code | Severity | Condition |
|---|---|---|
| `EFFECT_COUNT_MISMATCH` | warn | An ack's list of affected entities disagrees with what was observed. The finding names which are missing |
| `COMMAND_UNACKED` | warn | A risk or admin command with no ack carrying its `command_id` |
| `ACK_WITHOUT_COMMAND` | warn | An ack whose `command_id` matches no request in the window: the window starts after the command, or its echo was lost |
| `RESUME_WITHOUT_HALT` | warn | A resume for a symbol with no halt on record |
| `HALT_UNRESUMED` | info | A halt with no resume by the time its episode retired |

### Coverage — the tool admitting what it does not know

| Code | Severity | Condition |
|---|---|---|
| `PARSE_FAILURE` | error | A line the audit format does not match, detected by the hole it leaves |
| `UNKNOWN_TOPIC` | warn | A topic with no entry in the generated registry: the message spec has grown and the tool has not |
| `TICK_SCALE_UNKNOWN` | warn | A tick-scaled price with no `tick_decimals` for its symbol anywhere in the window. The price is reported **in ticks and labelled as ticks** rather than guessed |
| `UNKNOWN_ENUM` | warn | An enum value with no lexicon entry. The value is printed verbatim in backticks rather than guessed at or dropped. It is a renderer annotation, not a finding in the `anomalies` report or an NDJSON `anomaly` object |
| `ORPHAN_EVENT` | info | A fact the resolver could not attach to anything |
| `CONFIG_NOT_RECORDED` | warn | A `system.startup` with no compiled config: the engine ran from a YAML file, so the trail does not hold the limits, collars and tick sizes it ran on. Deploy with `pm-config-deploy` for any run that must stand as evidence |

### What a clean run does not prove

The catalogue above is checked against every message the trail contains. Two
families of check are in it and cannot fire on a trail `pm-audit` recorded,
because the trail does not carry what they read:

| Check | Why it is dormant |
|---|---|
| `DROP_COPY_SEQ_GAP`, `DROP_COPY_DISAGREE`, `DROP_COPY_MISSING` | The drop-copy feed is published on its own socket (`DROP_COPY_PUB_ADDR`, default `:5557`); `pm-audit` subscribes only to the engine event socket (`ENGINE_PUB_ADDR`, default `:5556`). No drop copy reaches a trail recorded by `pm-audit`, so these checks cannot fire on that trail |
| `ARRIVAL_SEQ_REUSED`, `ARRIVAL_SEQ_GAP` | `order.new` is the command as the engine received it and `arrival_seq` is stamped when the book accepts the order, so the recorded field is `0` — "unassigned" — on every order |

Both are properties of what is recorded rather than of the checks. They fire
the moment a trail carries the fields, which is why they are implemented
rather than deferred.

!!! tip "A clean run is a claim, not a hope"
    `tools/verify_audit_trail.sh` records a full `verify_matching.sh` run with
    `pm-audit` and then runs `anomalies --severity warn` over the trail it
    left. Any finding at warn or above fails the script. It is the
    end-to-end check that the engine's published account of itself is
    internally consistent, and it is expected to come out green.

    A simulation trail is checked the same way, with two kinds of finding to
    expect rather than explain away: `CLOCK_SKEW` when the host is loaded and
    the engine's and the recorder's clocks drift apart by more than
    `--clock-skew-warn`, and findings at a window edge: `RESUME_WITHOUT_HALT`
    for a halt that began before `--from` (or in an earlier part read alone),
    and — the one at error — `TRADE_LEG_MISSING` with 0 legs for a trade at
    the very start of the window, because the engine publishes a match's
    fills just *before* its trade and they fell outside. On one 21-minute part of a simulation day
    (375 000 lines) those were the only findings at warn: 135 `CLOCK_SKEW`
    and 18 `RESUME_WITHOUT_HALT`.



## Examples

### What happened to this order?

```bash
pm-audit-replay story --order 4f2c9a
```

```text
09:31:02.120  TRADER01 submitted buy limit 200 AAPL @ 75.69 (good for the day) — order 4f2c9a…
09:31:02.121  Engine accepted 4f2c9a…
09:31:02.122  AAPL traded 150 @ 74.80 — TRADER01's buy 4f2c9a… took from TRADER02's sell 9ab1c4… (trade 000042…)
09:31:02.122  4f2c9a… took 150 @ 74.80 from TRADER02's sell 9ab1c4…
09:31:02.122  9ab1c4… was lifted for 150 @ 74.80 by TRADER01's buy 4f2c9a…
```

An unambiguous prefix is enough. Both sides of every trade are narrated, not
just the side that was asked about.

### …and show me the evidence

```bash
pm-audit-replay story --order 4f2c9a -v --explain
```

```text
09:31:02.120  TRADER01 submitted buy limit 200 AAPL @ 75.69 (good for the day) — order 4f2c9a… — a direct submission
              ⤷ the publisher recorded that nothing caused this
09:31:02.121  Engine accepted 4f2c9a…
              ⤷ caused 01M205PK330000000000000001 [recorded: causation_id]
09:31:02.122  AAPL traded 150 @ 74.80 — … — notional 11,220.00
              ⤷ caused 01M205PK330000000000000001 [recorded: causation_id]
              ⤷ matched with 01M205PK330000000000000001 [certain: buy_order_id]
```

Every link states its confidence and the evidence behind it. *"the publisher
recorded that nothing caused this"* is a declared origin — different from
*"no cause was found"*, and never rendered as one.

### What did the exchange do in the last fifteen minutes?

```bash
pm-audit-replay stream --last 15m
pm-audit-replay stream --last 15m -q          # outcomes only
pm-audit-replay stream --date 2026-09-08 --symbol AAPL --symbol MSFT
```

### Is anything wrong?

```bash
pm-audit-replay anomalies --severity warn
pm-audit-replay anomalies --severity error --date 2026-09-08
```

```text
WARN   09:44:10.019  EFFECT_COUNT_MISMATCH  command 8812
       risk.kill_switch_ack for command 8812 names 3 cancelled order(s); 1 were not observed: aaaa0001…
       -> pm-audit-replay story --command 8812 -v --explain

1 finding(s) (1 warn) across 7 episode(s).
```

The suggested command carries the `--log-file`, `--db` and `--date` the report
was run with, so pasting it reads the same trail: after
`pm-audit-replay --log-file /tmp/run/audit.log anomalies` the suggestion is
`pm-audit-replay --log-file /tmp/run/audit.log story --command 8812 -v --explain`.

### Did a kill switch do what it said?

```bash
pm-audit-replay story --command 8812 -v --explain
```

### Follow one whole causal chain

```bash
pm-audit-replay story --chain 01ARZ3NDEKTSV4RRFFQ69G5FAV
```

`--chain` is the complete descent and needs no `--depth` tuning. Every
message in the chain carries the same `correlation_id`, so this is one
indexed read rather than a graph walk.

### What is worth looking at first?

```bash
pm-audit-replay digest --top 20
pm-audit-replay digest --significance notional --top 10
```

### Every rejected order as a table

```bash
pm-audit-replay episodes --outcome REJECTED
pm-audit-replay episodes --outcome REJECTED --format csv > rejects.csv
```

### Is the trail itself trustworthy?

```bash
pm-audit-replay stats --date 2026-09-08
```

```text
Envelope coverage
  with envelope         10  100.0%  ########################
  declared origin        6
  orphan                 0

Link confidence
  RECORDED         4   57.1%  ##############..........
  CERTAIN          3   42.9%  ##########..............
  STRONG           0    0.0%  ........................
  HEURISTIC        0    0.0%  ........................
```

Low envelope coverage on a current log means a publisher is bypassing
`CausalPublisher`. A high `HEURISTIC` share means the narrative is more
inference than record, and should be read as such.

### Re-executing the trail

Everything above reads what the trail *says*. `rerun` checks it against the
engine:

```bash
pm-audit-replay --log-file data/audit.log rerun
```

The engine echoes every command it is asked to perform into the trail before it
acts, so the trail is the engine's complete input. `rerun` builds a fresh engine
from the configuration in `system.startup`, feeds it each command in order, and
compares what it publishes with what the live engine published for that
command. It also fires the engine's own timers where the trail names them: a
circuit breaker reopening, and a gateway disconnected for missed heartbeats.

```text
re-ran 8 commands (order.new 2, system.gateway_connect 3, ...)
hidden inputs: 0
outputs: 0 differing episodes; run made with 0.72.1, re-run with 0.72.1; ...
final book: 0 differences
```

| Line | Means |
|---|---|
| `hidden inputs` | State changes the live engine published with no command or named timer behind them. The trail does not hold what caused them, so the re-run cannot reproduce them |
| `outputs` | Commands after which the fresh engine published something different. A difference is non-determinism, a hidden input, or a change in the engine since the run, so re-run with the engine version the run used; the line names both versions |
| `final book` | The re-run's resting `GTC` and `DAY` orders (the ones the engine persists) against `gtc_orders.json` beside the trail. Compared only when the trail's last run ends with the engine's shutdown (its `SHUTDOWN` book checkpoints); while the engine runs, the file is a periodic checkpoint up to seconds older than the trail. Otherwise the line says why it was not checked |

`rerun` reads every file in the data directory, archived days included, from the
first line on. `--log-file` names the data directory's `audit.log`; an archive
or a day part is refused, and so is every option `rerun` would ignore (a
window, `--gateway`, `--kind`, `--symbol`, the detection options), with exit 2.
On a running exchange the last line may be half written: it is not read. A
line inside the trail whose sequence or payload does not parse ends the re-run
with exit 3, naming its time and topic. An engine restart in the trail is re-run as a restart: the fresh
engine persists its book as the live one did on its way down, and the next run's
engine starts from those files, on that run's own configuration and run
sequence. Each start's book is compared with the live engine's `STARTUP`
checkpoint, so a restart that came back with a different book (after `kill -9`
the engine restores its last periodic checkpoint, not the book it had) is
counted under `outputs`, and the note says how many restarts were re-run.

Exit `0` is clean, `1` a difference, `3` the trail cannot be re-run. That is
when:

- the first line is not an engine start, or that start restored orders from
  files the trail does not hold (retention removed the day it began empty);
- a run carries no config (the engine ran from a YAML file; see
  `CONFIG_NOT_RECORDED`);
- the trail provably misses engine output: the engine-wide sequence (`eseq`)
  jumps, or `pm-audit` restarted while the engine ran. A recorder restart
  directly before an engine's start loses nothing of the new run, even when
  the old engine never wrote `system.eod` (the stack was stopped while the
  exchange was closed), and neither does one after which `eseq` simply
  continues.

It reads the whole trail in one pass, so allow minutes for a full simulated day.

### Where was my order in the queue?

`story` shows an order's own events. `queue` shows its *level*: where it stood
among the orders at its price, what traded or was cancelled ahead of it, and
whether the market ever reached it. It observes the re-run, so the positions are
the engine's own, with its rules for time priority, iceberg slices and amends.

```bash
pm-audit-replay --log-file data/audit.log queue --order 2b153da6
pm-audit-replay --log-file data/audit.log queue --symbol AAPL --price 264.15
```

```text
order 2b153da6  BUY 50 AAPL @ 264.15  (TRADER01)
07:00:00.118  rested at 264.15: 4 of 4 in its level, 1,300 shares ahead (3 orders); ahead of it: MM01 1,000, TRADER02 100, TRADER02 200
07:00:09.402  TRADER02's order ahead (100 shares) was cancelled by its owner -> now 3 of 3 in its level, 1,200 shares ahead (2 orders)
07:00:31.870  1,150 shares traded ahead of it (MM01, TRADER02) (trade 000001-000000001, 000001-000000002) -> now 2 of 2 in its level, 50 shares ahead (1 order)
07:00:44.015  50 shares traded ahead of it (TRADER02) (trade 000001-000000003); filled 10 of 50 (trade 000001-000000004), 40 left -> now 1 of 1 in its level, 0 shares ahead (0 orders)
07:01:12.560  cancelled by its owner
verdict: cancelled by its owner with 40 of 50 shares unfilled; 4 trades at its price (1,210 shares) while it rested; at the last look 0 shares stood ahead of it
```

The order view ends in a **verdict**: filled in full, cancelled or expired with
quantity left (and how much stood ahead), never queued, or still resting at the
end of the trail. A stop waits outside the level until a trade fires it: the
timeline says when it was armed, which trade triggered it and what it became, and
then follows it into its level. One never triggered ends in "still armed" or
"never triggered" with its stop price. For a resting order the verdict also says whether the market
ever traded at its price; if not, it gives the best opposite price against the
order's limit, which is usually the whole answer to "why did it not fill". The
level view lists each change at one price (`--side` narrows it) with what the
level held after it.

Quantity *ahead* is what is displayed. An iceberg's reserve joins the back of
the level when its slice refills, so it stands ahead of nothing. The reserve is
shown only when the output is not anonymised.

`--anonymise` names every other gateway `gateway A`, `gateway B`, … in order of
first appearance (the inspected order's own gateway keeps its name) and leaves
iceberg reserve out, so the output can be quoted to a participant without
naming their counterparties.

Two warnings can appear in the timeline. One says the re-run and the live engine
differ on the symbol from that point, so the positions after it are the re-run's.
The other says the live engine's own `engine.trace` queued the order at a
different priority than the re-run did; a clean trail never shows either. Like
`rerun`, `queue` needs a trail it can re-run (see above), reads the whole
trail per query and refuses the options it would ignore (`--tz` among them:
its times are UTC). An `--order` prefix that two orders share is refused with
exit 2, naming them. Exit codes: `0` answered, `1` the order is not in the
trail, `2` bad arguments, `3` the trail cannot be re-run.

### Feed it to something else

```bash
pm-audit-replay stream --last 1h --format ndjson | jq -c 'select(.type=="beat")'
pm-audit-replay anomalies --severity error --format json > findings.json
pm-audit-replay story --order 4f2c9a --format markdown >> incident.md
```

### Read a one-off trail

```bash
pm-audit-replay --log-file /tmp/captured.log anomalies --severity warn
pm-audit-replay --log-file /tmp/captured.log --db /tmp/captured.db story --order 4f2c9a
```

The reports leave nothing behind. `story` builds an index at `--db`; give a
one-off trail its own, so the default index keeps describing the default
trail.



## Outputs

### Detail levels

Detail is one axis, and raising it only ever reveals — nothing shown at a
lower level disappears at a higher one.

| Level | Flag | Adds |
|---|---|---|
| 0 | `-q` | Episode outcomes only — one line per episode |
| 1 | *(default)* | Business lifecycle: submissions, acks, fills, trades, cancels, halts, session changes, commands |
| 2 | `-v` | Counterparty detail, derived facts (VWAP, price improvement, timings), rejection reasoning, link confidence |
| 3 | `-vv` | Market-data context (`book`, `depth`, `index.update`), drop copy, clock skew, `arrival_seq` |
| 4 | `-vvv` | Every unclassified event, and the raw payload beneath each narrated line |

Level 0 is a different shape rather than a quieter level 1:

```text
09:31:02.120  order 4f2c9a1e6d… is still working at the end of the window — 150 of 200 filled
09:31:02.122  trade 000042-000… — AAPL 150 @ 74.80
09:31:02.122  order 9ab1c47f2e… filled — 150 of 150 filled
```

### `--format text`

The default. One sentence per narrated fact, with any annotations the
switches added indented beneath it.

### `--format ndjson`

One JSON object per line — the reconstructed model, not the raw log. Four
object types:

| Type | One per | Carries |
|---|---|---|
| `episode` | narrated episode | kind, anchor, actor, symbol, correlation id, outcome, summary, derived facts |
| `beat` | narrated fact | the envelope, the `text` of the prose line, `source` file and line, the whole payload in `fields`, resolved display prices in `prices` |
| `link` | edge between two episodes | `from`, `to`, relation, confidence, evidence |
| `anomaly` | finding | code, severity, episode, detail, `source` |

One beat, pretty-printed (it is one line on the wire, and `fields` is shown
abridged):

```json
{
  "type": "beat",
  "episode": 4,
  "seq": 2,
  "sort_key": "000000000000\u001f0\u001f00000000000000000019\u001f2026-09-08T09:31:02.122000+00:00\u001f000000000006",
  "msg_id": "01M205PK3A0000000000000019",
  "causation_id": "01M205PK330000000000000001",
  "correlation_id": "01M205PK330000000000000001",
  "topic_seq": 1,
  "eseq": 19,
  "publisher_run": 0,
  "receipt_ts": "2026-09-08T09:31:02.122+00:00",
  "topic": "order.fill.TRADER01",
  "kind": "order.fill",
  "role": "progress",
  "late": false,
  "text": "4f2c9a1e6d… took 150 @ 74.80 from TRADER02's sell 9ab1c47f2e…",
  "source": {"file": "audit.log", "line": 7},
  "fields": {"order_id": "4f2c9a1e6d8b47c3a5f09e21b7d4c6a8", "fill_qty": 150,
             "fill_price": 74.8, "remaining_qty": 50, "liquidity_flag": "TAKER",
             "trade_ids": ["000042-000001873"]},
  "prices": {"fill_price": 74.8, "price": 75.69}
}
```

`fields` is the recorded payload **whole**, so a consumer needing something
the prose does not mention never has to go back to the log for it. `prices`
is what the unit resolution worked out, in display money, handed over rather
than left to be redone.

At detail levels 1–4, each narrated fact is represented by a `beat`, and its
`text` is the corresponding prose sentence. At level 0 (`-q`), output is
episode summaries instead: NDJSON emits `episode` objects and no beats.
Findings are separate `anomaly` objects, and link edges are separate `link`
objects. At levels 1–4, text and beat ordering agree, while episode
announcements and trailing links or anomalies are additional NDJSON records.

The `sort_key` is a packed internal ordering key, not a timestamp. Its fields
encode `publisher_run`, sequence mode (`0` for `eseq`, `1` for the legacy
fallback), sequence or fallback timestamp, `receipt_ts`, and stream ordinal.
Prefer the explicit `eseq`, `publisher_run`, and `receipt_ts` fields when
interpreting or displaying a beat.

Episodes are announced before their first beat, so the stream can be
processed without buffering. Links come last, deduplicated and sorted: an
edge is a fact about two episodes, not about the beat that happened to state
it.

### `--format json`

The same objects in one document, with a header — the window, the source
files, the rules version and per-type counts — for a consumer that prefers
one read to a stream.

### `--format markdown`

The prose under a heading per episode, for pasting into a bug report or an
incident write-up. Grouped rather than chronological, because a write-up is
read episode by episode.

### `--format csv`

`episodes` only, for export.

### Which formats each subcommand produces

| Subcommand | text | ndjson | json | markdown | csv |
|---|---|---|---|---|---|
| `stream` | ✅ | ✅ | ✅ | ✅ | — |
| `story` | ✅ | ✅ | ✅ | ✅ | — |
| `anomalies` | ✅ | ✅ | ✅ | — | — |
| `digest` | ✅ | — | — | — | — |
| `episodes` | ✅ | — | — | — | ✅ |
| `stats` | ✅ | — | — | — | — |

A combination outside that table is **refused** with exit 2 rather than
quietly ignored. A tool that accepts `--format json` and prints a table has
told the caller something untrue, and a script finds out only by failing to
parse it.



## Tips & tricks

!!! tip "Most misses are a window that starts too late"
    `no order matching '4f2c9a' in this window` almost always means the
    submission is behind `--from`, not that the order is absent. The tool
    says so and suggests widening the window. The same cause explains most
    `CAUSE_NOT_FOUND` findings: the effect is in the window and its cause is
    not.

**Start with `anomalies`, not with `stream`.** Every finding prints the
`story` command that shows it, so the fastest route from "something is wrong"
to the evidence is `anomalies --severity warn`, then paste the suggestion.

**`--show-source` turns prose back into lines.** Every narrated sentence gets
`audit.log:118423` appended, so anything the narrator says can be checked
against the bytes it came from. Pair it with `--id-len full` when you intend
to grep for the ids.

**`--explain` is how you tell reading from guessing.** It prints each link's
confidence and evidence. If a narrative surprises you, check whether the tool
recorded the link or inferred it before believing either.

**`--strict-causality` when you need certainty.** `story
--strict-causality` follows only `RECORDED` links, so the result contains
nothing the tool worked out for itself.

**`-vvv` is the round-trip check.** At level 4 nothing is withheld: every
event in the window is narrated. If you suspect the tool is hiding something,
that is the level that proves otherwise.

**Prices are never guessed.** A tick-scaled price whose `tick_decimals` the
window does not contain is printed *in ticks and labelled as ticks*, with a
`TICK_SCALE_UNKNOWN` finding — never silently rescaled. `--show-units` shows
where each scale came from.

**`--tz` is for reading, never for filtering.** `--from`/`--to`/`--last` are
UTC, because that is what the trail records. `--tz` moves only what is
*shown*, and only in the human-readable formats: `ndjson` and `json` keep the
recorded timestamps, because a display switch that moved them would make the
two formats disagree about when something happened.

!!! warning "Give a scratch trail its own directory"
    `--log-file` pulls in the day parts beside it, and the index lands next to the
    log by default. For a one-off capture, point `EDUMATCHER_DATA_DIR` at a
    scratch directory, or pass `--log-file` and `--db` explicitly, so the
    findings are about the run you meant.

**Page a long narrative with `--force-color | less -R`.** Piping switches
colour off, because a pipe is not a terminal — and a pager is the one pipe
that is. Without the `-R`, `less` prints the escape codes instead of acting
on them.

**An index is a cache, and is allowed to be deleted.** It is derived entirely
from the log. If anything looks stale, `--rebuild` or `rm` it; there is no
state in it that the trail does not have.

**`pm-help pm-audit-replay`** lists the command alongside every other
EduMatcher tool.



## See Also

**In this book:**

- [Audit Trail](020-audit-trail.md) — `pm-audit` and `pm-audit-cli`, the trail this tool reads
- [Persistence](010-persistence.md) — which files each process writes, and where

**Reference Manual:**

- [Processes — pm-audit](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-audit-event-logger) — where `pm-audit` sits among the runtime processes
- [Known Limitations & Bugs](../../reference-manual/90-backmatter/020-known-limitations.md) — what is known not to work yet

**Protocols and Clients:**

- [Message Reference](../../protocols-and-clients/part-5-message-reference/010-message-reference.md) — the wire contract every finding is stated against
