# Audit GUI (`pm-audit-ui`)

!!! note "Learning objectives"
    After reading this page you will understand:

    - What the Audit GUI is for, and how it reaches the audit trail
    - What must be configured and running, and how to start it
    - How a snapshot pins the evidence, and what the evidence banner says
    - How to read the Market canvas and the order drawer
    - How to diagnose an error it shows, what load it puts on the gateway,
      and what this release leaves out


## Overview

The **Audit GUI** (`pm-audit-ui`, `web-apps/audit-gui/`, port **8097**) is
a read-only browser client for reviewing what the exchange recorded: the
retained audit trail that `pm-audit` writes (`audit.log` and its archived
days), reconstructed with `pm-audit-replay`'s own rules. Only an **ADMIN**
key may use it; trading, market-maker and read-only keys are refused at the
login.

The browser talks to one service only: `pm-api-gwy`, through its
`/api/v1/audit` routes (and `/api/v1/status` for the login). The gateway
reads the trail itself, read-only, from the directories its configuration
names; the browser never sees a path. Nothing in the application can trade,
change the exchange or edit the evidence.

This release has the evidence banner, the **Findings**, **Market**,
**Explorer** and **Integrity & Coverage** workspaces and the **evidence
basket** (design `docs-design/EduMatcher-Audit-GUI.md`). Participants and
Investigations are listed and say "Not in this release".


## What must be running

| Needs | Why |
|---|---|
| `pm-api-gwy` (the `desk` instance in the shipped stack) | It serves `/api/v1/audit` and reads the trail |
| `pm-engine` | It confirms each key and its role at the login |
| An ADMIN gateway key (`OPS01` in the bundled configurations) | Every audit route is ADMIN-only |
| `audit_collections` in the gateway's `api_gateways` block | Which trails may be read, each by an id. Omitted: one collection, `default`, the data directory (`audit.log` there and its `audit/` parts and archives) |

The gateway keeps its derivative files (pinned copies, the replay index of
each snapshot) under `data/audit-gui/`. They can be deleted at any time;
they are rebuilt on the next read. See [API Gateway](../part-5-gateways/050-api-gateway.md)
for `audit_collections` and the routes.

`pm-audit` need not be stopped: a snapshot copies the active file's complete
lines when it is pinned, so records written afterwards never change what it
shows.


## Starting it

**With the stack.** The source-built and released compose stacks run it
beside the other GUIs (`edumatcher-audit-gui`, published on `AUDIT_GUI_PORT`,
default 8097), proxying to the `desk` gateway. `./edumatcher.sh urls` and
`make up-all` list it.

**On its own, in a container.**

```bash
cd web-apps/audit-gui
API_PROXY_TARGET=http://host.containers.internal:8080 make up   # Podman
make up                                                          # Docker Desktop
```

**Without a container.**

```bash
cd web-apps/audit-gui
make install && make build
API_PROXY_TARGET=http://localhost:8080 make serve    # production build on :8097
make dev                                             # Vite on :8197, /api → localhost:8080
```

| Variable | Default | Meaning |
|---|---|---|
| `API_PROXY_TARGET` | unset (compose: `http://host.docker.internal:8080`) | Where `/api/*` goes. Unset: `/api/*` answers 503 with an explanation |
| `HOST` / `PORT` | `0.0.0.0` / `8097` | The static server's listener |
| `STATIC_DIR` | `apps/web/dist` | The built application |
| `AUDIT_GUI_PORT` | `8097` | Host port the container is published on |


## Pinning a snapshot

Log in with the ADMIN key, then choose an **evidence collection** in the top
bar. The gateway pins it as a **snapshot**: every audit file's size and
SHA-256, the active file's complete lines, the engine runs and what the
evidence can support. Every view reads that snapshot, so pages, stories and
charts never drift onto records written later, and the top bar labels the
view **Historical snapshot** with its id, how far its records reach, and
when it was pinned. Choosing the same unchanged collection again gives the
same snapshot.

A snapshot also pins three optional sources:

- the evidence **manifest** (`audit/manifest.jsonl`), checked as
  `pm-audit-cli verify` checks it;
- a **`pm-sim-forensics` report** in `forensics/` beside the collection
  directory (the tool's default `--out` for the installed data directory;
  for another collection, pass `--out <collection>/../forensics`). Its
  `findings.json` lists the audit files it read, and the report is used only
  if they are exactly the snapshot's;
- the simulator's history, `market_sim_news.db` beside the trail (news events
  and true-value jumps), as **context, not evidence**: copied and hashed with
  the snapshot, on the simulator's own clock. Its offset to the engine's
  clock is not measured (no record is seen by both), so nothing that needs
  the two clocks aligned is computed; the banner says when it is attached.

Pinning also queues the snapshot's **prepare** job. The gateway's audit
worker, a separate process it starts on the first job, reconstructs the
session (`pm-audit-replay`'s pipeline and episode index, and the market
model) and publishes the result as the snapshot's first *generation*; the
top bar shows "Preparing snapshot" with the stage and progress until then,
and opens the snapshot when it is done. A class session takes well under a
second; a very large trail takes minutes (about 6,400 records a second),
and none of it runs in the gateway's request handling. Pinning itself is
still synchronous: it hashes every file, about 90,000 records a second.

The worker runs one job at a time, with one hour, 4 GiB of memory and
512 MiB of free disk per job. A job that fails, times out or is cancelled
publishes nothing, and the last generation stays in use. If the worker
process dies, its job is marked failed (`WORKER_LOST`) and the worker is
started again; choose **Retry** in the top bar to queue the job again.
The worker stops with the gateway.


## The evidence banner

Above every workspace. Read it before anything else.

| Line | Meaning |
|---|---|
| Extent | First and last record on the receipt clock (UTC), records, engine runs |
| Gaps | Recorder gaps: the replay's `ESEQ_GAP` findings, records the engine published that `pm-audit` never received. "no recorder gap" is a measured zero |
| Manifest | **checked, unanchored**: the hash chain and every archive match, but no copy of the head hash is kept off this host, so a rewritten chain would not show. **failed**: each problem by day. **no manifest**: no day has been archived yet |
| Forensics | The report's checks per status. SKIPPED (its data was absent) and ERROR (the check broke) are never a pass |
| Active file | A partial last line of `audit.log` left out of the snapshot |
| Not available | Each analysis the evidence cannot support, with its reason code |

The banner can be folded to one line, except while a check has failed (a
failed manifest, or a FAIL or ERROR in a matching forensics report).


## The Market canvas

Open **Market** and choose a symbol. The canvas shows one symbol on one time
axis (receipt clock):

- **Depth heatmap**: the displayed quantity per price level from the recorded
  `book.<symbol>` observations only, bids blue, asks amber. An observation
  is valid until the next one, a phase change, an uncross, lost records or
  the engine stopping; nothing is interpolated. The cadence line says how
  often books were recorded; bins are never finer than its median.
- **Masks**, hatched: a **gap** (records lost: no cells) and a **halt** (the
  book observed while halted is kept). The list under the chart names each,
  with its reason.
- **Order lifelines**: each order or quote leg as a bar at its price from
  admission to its end, thicker for more displayed quantity, dashed while a
  stop is held. The end glyph says how it ended: ● filled, × owner cancel,
  ⊗ system cancel, ◌ expired, ▸ still resting, … cut by the window.
- **Trades**: ▲ buyer-initiated, ▼ seller-initiated, ◆ auction prints; and
  the **flow strip** of signed aggressive volume underneath.

Drag across the chart to zoom to an interval; **Whole session** undoes it.
Click a lifeline, or select it in the list under the chart (arrow keys,
Enter), to open the **order drawer**:

- **Story**: `pm-audit-replay`'s narration of the order, fact by fact, with
  the confidence of each link;
- **Checks**: the replay's findings on the order's episodes;
- **Raw evidence**: every record naming the order, with its payload and
  `file:line`.

The **filter bar** above the lifelines narrows them to the orders that pass
a typed filter, e.g. `gateway:TRADER01 end:cancel.owner lifetime<500ms
phase:continuous`. The gateway parses it and shows what it understood as
chips; a field or value it does not know is refused with what you may have
meant. A filter tests each order as it really was (how it ended, how long it
lived, the phase it was admitted in), whatever the zoom cuts. Help → Filters
lists the fields; the REST chapter has the whole grammar.

The symbol, the interval, the filter and the open drawer are in the address
bar: Back and Forward step through them, and a copied link reopens the same
view of the same snapshot. The **Help** button explains every mark.

Every read of a snapshot also returns a `reproduce` block: the API request
that returns the same answer, and for a story or a list of findings the
`pm-audit-replay` command line that selects the same thing. The command reads
the collection through `$AUDIT_COLLECTION`; set it to the collection's
directory from `audit_collections` first.


## Findings and the evidence basket

**Findings** lists the replay's findings and any imported
`pm-sim-forensics` checks in four lanes (evidence, consistency, operations;
the behavioural lane is "not available in this release", never empty), with
their symbol, gateway, time, how often the code recurs and the source line,
a page at a time. A finding opens its **evidence card**: the claim, what it
does not establish, the counter-explanations to rule out first (on a
snapshot with sequence gaps, a consistency finding names them), the rule and
what it measured, the episode's records with the finding's line marked, and
the raw sources with the episode's weakest link.

**Pin to basket** (or `b`) on a card, an episode, an order or a gap row keeps
it in the **evidence basket** (top bar, *Basket*), with its snapshot and
read-model generation; an item from another snapshot is flagged. The basket
is kept in the browser. Its **deep link** carries the view (filter, page,
open card or drawer), the snapshot and the basket, never the key: opened in
another session it asks for the key, then restores them. A link is a
bookmark: it does not keep evidence that has since been removed.


## Explorer

The replay's **episodes** (an order's life, a trade, a quote, a phase, a
gateway's session, orphan records) in opening order, each with its
narration, outcome and findings, filtered with the episodes grammar
(`kind:order gateway:TRADER02 end:cancel.owner phase:continuous`). **Open in
Explorer** on Market carries the symbol and the brushed interval: the
episodes overlapping it are listed, and one the window cuts is marked
"began before the window" or "continues after the window" with its recorded
outcome, never as a violation.

- **Raw** lists the records with the same scope (gateway, symbol, run, the
  window) and names the clauses raw records do not have.
- **Pivot** computes a measure (owner-cancel rate, orders, median lifetime)
  by up to two dimensions (gateway, symbol, phase at admission, type, side,
  end, run) over admitted orders; every cell opens its rows.
- The drawer has Story, **Causality** (the episodes within 1-3 links, at
  most 200; recorded links distinct from inferred ones, and "Recorded links
  only"), Market context, Checks and the episode's raw records. Something the
  replay could not name (`UNKNOWN_TOPIC`, `UNKNOWN_ENUM`) is highlighted.


## Integrity & Coverage

What can be trusted in a snapshot, as four kinds of confidence, each in its
own section and never one badge:

- **Integrity**: the manifest's hash chain, each archive against its entry,
  whether the head is anchored (it never is yet: "Checked, unanchored"), the
  retained files now, and the latest verify. **Failed** when any of them
  failed. **Verify now** re-hashes every pinned file in the worker.
- **Coverage**: extent, engine runs, the **gap map** (each break of the
  engine-wide sequence, the topics it lost when every lost message is
  accounted for, or *unknown*, and what it affects), a torn tail, and the
  replay's evidence findings per code (zero is a measured zero).
- **Link confidence**: links per confidence, as the replay states them.
- **Behavioural strength**: R2's, not in this release.

Below them: clock warnings, **re-run and queue eligibility** (each
prerequisite of `pm-audit-replay rerun` with the earliest missing one;
requesting a re-run is not in this release, run `pm-audit-replay rerun` on
the collection), and the **read model** the view reads (its generation, what
built it, whether it is stale; **Rebuild** publishes a new one). The view
keeps its generation in the address bar: a rebuild is offered, never
switched to.

A retained file changed or removed after the pin makes every other view
answer `AUDIT_SOURCE_UNAVAILABLE`; this one still opens and says which file.


## Diagnosing what it shows

| It says | Meaning | What to do |
|---|---|---|
| "This is a TRADER key…" / "read-only key" at the login | Only ADMIN keys may read audit evidence | Log in with an ADMIN gateway's key |
| A collection listed as unavailable (`SOURCE_MISSING`) | Its directory does not exist on the gateway's host | Fix `audit_collections` or mount the directory |
| `AUDIT_SOURCE_UNAVAILABLE (SOURCE_CHANGED)` | A retained file changed after the snapshot was pinned | Pin the collection again; find out why an archived file changed |
| `CAPABILITY_UNAVAILABLE (NO_BOOK_OBSERVATIONS)` on the canvas | No `book.<symbol>` record was retained | The lifelines and the drawer still work |
| Forensics `DIFFERENT_INPUTS` | The report beside the collection read other audit files | Re-run `pm-sim-forensics` on the stopped run |
| Re-run "not eligible", earliest missing `whole_sequence` | The engine-wide sequence jumps: records were lost (the gap map shows where) | A re-run cannot reproduce the engine; read the stories with the gap in mind |
| Re-run "not eligible", earliest missing `recorder_continuous` | pm-audit restarted while the engine published, and something was lost | As above |
| Read model "Stale" | The generation was built by another version, rules or detection | **Rebuild** |
| "Preparing snapshot" for a long time | The worker is reconstructing a large session; the stage and count say how far | Wait |
| "Preparing the snapshot failed: `WORKER_LOST`" | The worker process ended mid-job (killed, out of memory) | **Retry**; check the gateway's host for memory |
| "Preparing the snapshot failed: `TIMEOUT`" / unavailable: `DISK_LOW` | The job ran over an hour, or the store has under 512 MiB free | Free space under `data/audit-gui/`; Retry |


## Load on the exchange

None on the engine beyond the login check: the gateway reads files. The
reconstruction runs in the worker process (one CPU core while a job runs);
the gateway itself only hashes files when pinning and reads the prepared
generation, so a read takes milliseconds for a class session. A generation
takes about five times the size of the trail on disk (most of it the replay
index); the current and the previous generation of a snapshot are kept
under `data/audit-gui/`. The browser loads its chart library only when
Market opens.


## What it leaves out

Not yet: the Participants and Investigations workspaces; compare mode,
exports and Copy as API/CLI;
requesting a re-run or a queue from the GUI;
replay mode and the teaching animations; the venue's timezone (times are
UTC); a run selector (the canvas shows every run of the snapshot, and each
lifeline names its run); expiry of old snapshots in `data/audit-gui/`;
exports.
There is no trading, no control and no editing, by design.
