# Reporting a Defect

!!! note "Learning objectives"
    After reading this page you will be able to:

    - Decide whether what you saw is a defect, and gather what a reader needs to
      reproduce it
    - Run `pm-sim-forensics` on a stopped simulation run, from a source
      checkout, an installed package or the simulation image
    - Read the forensics report and know which part of it to attach
    - Pull the log rows, health output and container log that support the
      report, without attaching credentials
    - File the report with `pm-submit-bug`, which collects the evidence and
      refuses a report that is missing any of it


## Summary

A defect report is useful when someone who was not there can see what
happened and check it against the code. That takes five things:

| | What | Where it comes from |
|---|---|---|
| 1 | **The version** and how the exchange was run | `pm-opctl-cli show`, the image tag, the run's settings |
| 2 | **What happened, and what you expected** | You, with the time in UTC |
| 3 | **How to make it happen again** | The steps, or "seen once in a simulation run" |
| 4 | **The forensics report**, for a simulation run | `pm-sim-forensics` on the stopped run |
| 5 | **The supporting logs** | `pm-log-cli`, `pm-opctl-cli health`, the container log |

Report it on GitHub, at <https://github.com/johan162/EduMatcher/issues>.
One defect per issue. `pm-submit-bug` builds the report from the run's
records and files it for you; see [Filing it with `pm-submit-bug`](#filing-it-with-pm-submit-bug).
The sections before it explain what goes into a report, for when you file
one by hand.


## Before you report

**Make sure it reproduces, or say that it does not.** Run the steps again on a
clean data directory if you can. A defect seen once in a seven-hour simulation
is still worth reporting, but say so; the reader then knows to look in the
records, not for a recipe.

**Check the version.** Run the latest release, or the head of `develop` if you
build from source, and look in `CHANGELOG.md` for a fix. The version is in
every forensics report and in `pm-opctl-cli show`.

**Rule out your own host.** A simulation shares its CPUs with everything else
on the machine. A test suite running beside it causes latency spikes and
dropped messages that look like defects in the exchange. Note what else was
running.

**A failing test is a report too.** If you can write a failing test, put it in
the issue: it is the shortest exact description there is. Rerun a test that
fails once before reporting it. A few tests depend on timing.


## What goes in the report

Use this as the issue body:

```markdown
## Version and setup
- EduMatcher: 0.90.0 (`pm-opctl-cli show`), image ghcr.io/johan162/edumatcher-ai-sim:0.90.0
- Run: container / local / source checkout; profile or compose file
- Simulation settings, if any: EDUMATCHER_SIM_TRADERS=300, EM_SPEED=24, EM_START=2026-12-07T08:55
- Configuration: the shipped example (name it) or your own (attach the YAML,
  credentials removed)
- Host: OS, CPUs, other load while it ran

## What happened
<what you saw, with the time in UTC, and the symbol, participant or order id>

## What I expected
<and why: the rule, document or earlier behaviour that says so>

## How to reproduce
1. ...

## Evidence
- forensics: report.md and findings.json (attached), checks that failed: ...
- log rows: (attached, or pasted below)
- pm-opctl-cli health at the time: ...
```

**Give times in UTC.** `log.db` records UTC (the `Z` in `2026-12-11T16:56:30.878Z`),
and the stores record nanoseconds since the epoch. A time in the session's own
timezone, or the simulated clock of an accelerated run, has to be converted
before anyone can find it. If you only have a simulated time, say so and give
the run's `EM_SPEED` and `EM_START`.

**Name what you looked at.** An order id, a trade id or a symbol lets the
reader go straight to the rows. The audit GUI and `pm-audit-cli` show an
order's full history.


## Running a forensics report

`pm-sim-forensics` reads a finished run's records and checks them against each
other: trades in `stats.db` against `clearing.db`, every order's lifecycle
against the audit trail, the order book against the matching rules, and a
fresh engine fed the audit's commands against the live one. Each check is
described in the reference manual's
[pm-sim-forensics](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-sim-forensics-simulation-run-checker)
section, and `pm-sim-forensics --list` prints them.

Run it for any defect seen during a simulation, even one that seems unrelated
to the records. A FAIL often points at the cause, and a clean report rules out
a large part of the system.

### Stop the run first

Forensics reads the databases directly, and a database that is still being
written can be caught mid-write. Stop the stack, and leave the data directory
as it is: do not restart the exchange on it before forensics has run, because
a restart appends to the same records.

```bash
./edumatcher.sh stop                 # installed simulation
cd deployment/docker && make down-sim   # from a source checkout
pm-opctl-cli stop                    # local processes
```

### Run it

Use the same version that produced the run. The report's header names both
the forensics version and the version that compiled the run, and a check is
written against its own version's behaviour.

**From a source checkout:**

```bash
make forensics DATA=~/.edumatcher-sim/data OUT=~/.edumatcher-sim/forensics SLOW=1
```

`make sim-forensics` does the same for the default simulation directories.

**From an installed package:**

```bash
pm-sim-forensics --data ~/.edumatcher-sim/data --out ~/.edumatcher-sim/forensics --slow
```

**From the simulation image.** Run the tool from the image the run used, on
the stopped data directory, with no network:

```bash
mkdir -p ~/.edumatcher-sim/forensics
docker run --rm --network=none --entrypoint pm-sim-forensics \
    -v ~/.edumatcher-sim/data:/data:z \
    -v ~/.edumatcher-sim/forensics:/out:Z \
    ghcr.io/johan162/edumatcher-ai-sim:0.90.0 \
    --data /data --out /out --slow --jobs 4
```

`podman run` takes the same arguments.

`--slow` adds the replay checks, which run the engine again several times; a
report for a defect should include them. They take time: on a seven-hour run
at `EM_SPEED=24` with 300 traders (1.3 million trades), the full report took
about 45 minutes with `--jobs 4`. `--jobs` sets how many checks run at once;
lower it if memory is short.

To rerun only the checks that matter while you investigate, name them:

```bash
pm-sim-forensics --data DIR --out /tmp/f --check B4 --check C12
```

### Read the result

The tool writes two files to `--out`:

| File | What it holds |
|---|---|
| `report.md` | The run's version, stores and session timezone, a table of every check, and a section for each check that did not pass, with sample rows |
| `findings.json` | The same as data: each check's status, violation count, note and samples, and `inputs`, the size and SHA-256 of every file the checks read |

Each check ends in one of five states:

| Status | Means | In the report |
|---|---|---|
| `PASS` | The records agree on this check | Nothing to say |
| `FAIL` | A rule was broken or two records disagree | The check, its count and its sample rows |
| `INFO` | A statistical check: a count to look at, not a verdict | Mention it if it bears on the defect |
| `SKIPPED` | Its data is absent, or it is slow and `--slow` was not given | Say whether `--slow` was used |
| `ERROR` | The check itself broke | Report this too: it is a defect in the tool |

The exit code is `0` when nothing failed, `1` when at least one check is
`FAIL` or `ERROR`, and `2` for a usage error. An exit of `1` is a result, not
a crash: the report is complete.

The `inputs` list lets anyone confirm that the report belongs to the data it
claims to. The audit GUI uses it to attach a report to a collection; see
[The Audit GUI](../../operator-gateways-and-recovery/part-2-observe-and-recover/090-audit-gui.md).

### What to attach

Attach `report.md` and `findings.json`, both. They are small, and they hold
no credentials. In the issue text, name the checks that failed and copy one or
two sample rows from each.


## Collecting the supporting logs

Collect these while the stack is still up, if you can, and the rest after it
has stopped.

**The process table and health, while it runs:**

```bash
pm-opctl-cli show > show.txt          # version, data directory, configuration paths
pm-opctl-cli list > processes.txt     # which processes run, restarts
pm-opctl-cli health > health.txt      # every process's own health check
```

On the container route, prefix each with `./edumatcher.sh shell`.

**The log rows around the time of the defect.** `pm-log-cli` reads
`log.db` directly, so it works on a stopped run too. Give it the database with
`--db`, and narrow the window to the minutes around the defect:

```bash
pm-log-cli --db ~/.edumatcher-sim/data/log.db query \
    --level WARNING,ERROR,CRITICAL \
    --since 2026-12-11T16:50 --until 2026-12-11T17:10 \
    --explain --reverse > log-window.txt

pm-log-cli --db ~/.edumatcher-sim/data/log.db diagnose > diagnose.txt
```

`--explain` adds the log ledger's explanation under each warning, and
`diagnose` adds a summary of repeated warnings and processes that went away
without saying so. Add `--process pm-engine` (or the process involved) to keep
the extract short, and `--format json` if the reader will want to process the
rows. See [The Log Server](../../operator-gateways-and-recovery/part-2-observe-and-recover/040-log-server.md)
for every option.

**The container log**, which records starts, restarts and anything a process
wrote before it reached the log server:

```bash
./edumatcher.sh logs edumatcher > container.log 2>&1   # or: docker logs edumatcher-sim
```

**Package them:**

```bash
tar czf defect-evidence.tar.gz report.md findings.json \
    show.txt processes.txt health.txt log-window.txt diagnose.txt container.log
```

GitHub takes attachments up to 25 MB. If the evidence is larger, cut the log
window down rather than leave it out.

### What not to attach

**The data directory.** It runs to gigabytes, and its `ref_data/` holds the
deployed configuration, including participant passwords and API keys. If a
maintainer asks for a store, send that one file, privately.

**Configuration with credentials in it.** Remove passwords, tokens and keys
from any YAML you attach. The structure of a configuration is what matters.


## Filing it with `pm-submit-bug`

<a id="pm-submit-bug-defect-report-to-github"></a>

`pm-submit-bug` does the collecting above for you and files the issue with
the GitHub CLI, `gh`. You write the description; it reads the rest from the
run's data directory:

- the version, OS and Python it runs on, and the version that compiled the
  run's configuration, from the audit trail;
- the WARNING and above rows of `log.db`, ten minutes either side of the time
  you give (`--window` changes that). When they do not all fit, the issue
  keeps the rows nearest that time;
- `pm-log-cli diagnose` over the whole log;
- for a simulation run, the forensics report: its facts, a count per status,
  and every check that did not pass, with sample rows;
- any text file you name with `--attach`, such as `health.txt`.

It refuses to file a report that a reader could not debug, and lists
everything that is missing at once. Every field is required, the time must be
explicit UTC and inside the log, and a simulation run needs a `--slow`
forensics report made on this very data. The tool checks that report's
`inputs` against the data directory, so a report from before the run went on,
or from another run, is refused too. Text that looks like a credential is
refused, and so is any file from `ref_data/`.

Install `gh` and log in once:

```bash
gh auth login
```

Then, with the run stopped and its forensics report written:

```bash
pm-sim-forensics --data ~/.edumatcher-sim/data --out ~/.edumatcher-sim/forensics --slow
pm-submit-bug --data ~/.edumatcher-sim/data \
    --title "Daily summary row wrong across midnight" \
    --happened @happened.md --expected @expected.md --steps @steps.md \
    --setup "container 0.90.0, s300-sim, 300 traders, EM_SPEED=24" \
    --at 2026-12-11T23:59:58Z --attach health.txt
```

`@FILE` reads a field from a file, which is easier for anything longer than a
line; `@@` starts a field with a literal `@`. Use `--seen-once` instead of `--steps` for a defect you could not make
happen again.

It writes everything to a new directory (`--out`, by default
`./edumatcher-defect-<UTC time>`). Before it files the issue it names the file
to read and lists each section with its size, then asks. The issue is public,
and log rows can name hosts, addresses and participants, so read it:

| File | What it is |
|---|---|
| `issue.md` | The issue body, exactly as filed |
| `log-window.txt`, `diagnose.txt` | The full log extract and diagnose report |
| `report.md`, `findings.json` | The forensics report, for a simulation run, without the data directory's path |
| your attachments | As given, colour codes removed |
| `<out>.tar.gz` | All of the above |

`gh` cannot attach files to an issue, so the body carries each piece of
evidence cut to fit GitHub's 65,536 characters, and the bundle keeps the full
files. Drag the `.tar.gz` into the issue if it is small enough, or keep it for
when a maintainer asks.

Run it with `--dry-run` first to read `issue.md` before anything is filed; it
needs no `gh`. `--repo` files the issue in another repository, a fork for
example. The reference manual's
[pm-submit-bug](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-submit-bug-defect-report-to-github)
section lists every refusal and exit code.


## Checklist

- Report on GitHub, one defect per issue, with the version, what happened,
  what you expected and how to reproduce it.
- Give times in UTC; name the order, trade or symbol.
- For a simulation run: stop it, run `pm-sim-forensics --slow` with the same
  version, and attach `report.md` and `findings.json`.
- Add the process table, health, a narrow `pm-log-cli` window, `diagnose` and
  the container log.
- Never attach the data directory or credentials.
- Or let `pm-submit-bug` do all of this: `--dry-run` first, then file it.
