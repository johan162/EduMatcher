# Reporting a Defect

!!! note "Learning objectives"
    After reading this page you will be able to:

    - Decide whether what you saw is a defect, and gather what a reader needs to
      reproduce it
    - Run `pm-sim-forensics` on a stopped simulation run, from a source
      checkout, an installed package or the simulation image
    - Read the forensics report and know which part of it to attach
    - Capture live health and container logs before stopping the run, and
      review all evidence before sharing it
    - Use `pm-submit-bug` for the stored logs and forensics report, and know
      which live evidence you must capture separately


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

Report one defect per issue on GitHub, at
<https://github.com/johan162/EduMatcher/issues>. Capture live evidence before
stopping the exchange, then preserve the run and collect its stored records.
`pm-submit-bug` can assemble the log and forensics evidence for you; see
[Filing it with `pm-submit-bug`](#filing-it-with-pm-submit-bug). For a crash
that left no readable log, or evidence that cannot safely be made public, use
the manual or private-reporting guidance below instead.


## Before you report

**Make sure it reproduces, or say that it does not.** If you try again, use a
separate clean data directory. Preserve the original run unchanged: a restart
or a reproduction attempt on its directory can alter the evidence. A defect
seen once in a seven-hour simulation is still worth reporting, but say so; the
reader then knows to look in the records, not for a recipe.

**Check the version.** Look in `CHANGELOG.md` for a fix. Record the version
that ran when the defect occurred, not just the version used to investigate
it. For a container, record its image tag (and digest, if available); for a
source build, record the commit. The forensics report also records the version
that compiled the run's configuration.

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


## Collecting the supporting logs

Capture the live state first. Stopping a container stack removes its
containers, so afterward you may no longer be able to retrieve their logs.
Stopping the stack preserves the data directory unless you explicitly remove
it.

The usual data paths and stop commands are:

| How it was run | Data directory | How to stop it |
|---|---|---|
| Installed container simulation | `~/.edumatcher-sim/data` | Run `./edumatcher.sh stop` from the directory containing the launcher |
| Source checkout, default Docker simulation | `deployment/docker/data-sim` under the checkout | From the checkout root: `cd deployment/docker && make down-sim` |
| Local processes | The path printed by `pm-opctl-cli show` | `pm-opctl-cli stop` |

A custom installation or compose file may use another path. While the
processes are running, `pm-opctl-cli show` reports the configured data
directory. Use that path as `RUN_DATA` in the commands below.

**The process table and health, while the run is active:**

```bash
mkdir -p defect-evidence
pm-opctl-cli show > defect-evidence/show.txt
pm-opctl-cli list --no-restart > defect-evidence/processes.txt
pm-opctl-cli health > defect-evidence/health.txt
```

For a container, run each command inside the service container:

```bash
docker exec edumatcher-sim pm-opctl-cli show > defect-evidence/show.txt
docker exec edumatcher-sim pm-opctl-cli list --no-restart > defect-evidence/processes.txt
docker exec edumatcher-sim pm-opctl-cli health > defect-evidence/health.txt
```

Replace `docker` with `podman` when appropriate. For local processes, use the
commands directly as shown above.

**The container log**, while the container still exists:

```bash
docker logs edumatcher-sim > defect-evidence/container.log 2>&1
```

Replace `docker` with `podman` when appropriate. This takes a one-time
snapshot; `./edumatcher.sh logs` follows the live stream instead. Omit this
file for local processes, where there is no container log. If the container
has already been removed, say so rather than silently leaving out a log you
do not have.

Now stop the run using the matching command in the table. Preserve its data
directory unchanged: do not restart the exchange on it, reproduce the defect
there, or remove it before forensics has finished. If stopping fails, record
that and do not claim the data is a stable snapshot.

**The log rows around the time of the defect.** `pm-log-cli` reads `log.db`
directly, so it works on a stopped run too. Substitute your run's data path
for `RUN_DATA` and use the exact time in UTC:

```bash
RUN_DATA="$HOME/.edumatcher-sim/data"  # replace with the path for this run
mkdir -p defect-evidence
pm-log-cli --db "$RUN_DATA/log.db" query \
    --level WARNING,ERROR,CRITICAL \
    --since 2026-12-11T16:50:00Z --until 2026-12-11T17:10:00Z \
    --explain --reverse > defect-evidence/log-window.txt

pm-log-cli --db "$RUN_DATA/log.db" diagnose > defect-evidence/diagnose.txt
```

`--explain` adds the log ledger's explanation under each warning, and
`diagnose` summarizes repeated warnings and processes that went away without
saying so. The example uses newest-first order (`--reverse`); remove that
option for oldest-first. Add `--process pm-engine` (or the process involved)
to keep the extract short, and `--format json` if the reader will want to
process the rows. From a source checkout, use `poetry run pm-log-cli` if the
command is not on your `PATH`. See
[The Log Server](../../operator-gateways-and-recovery/part-2-observe-and-recover/040-log-server.md)
for every option.

After generating the forensics report below, package the evidence you have.
Include the report directory, but never the run's data directory.

### What not to attach

**The data directory.** It can run to gigabytes, and its `ref_data/` holds the
deployed configuration, including participant passwords and API keys. If a
maintainer asks for a store, do not post it in a public issue; arrange a
private transfer first.

**Configuration with credentials in it.** Remove passwords, tokens and keys
from any YAML you attach. The structure of a configuration is what matters.

**Unreviewed diagnostics.** A forensics report includes the local data path,
and its samples and logs can identify hosts, addresses, participants or
orders. The report files do not have the same redaction guarantee as the
`pm-submit-bug` bundle. Inspect every file, including the archive and
`issue.md`, before sharing it; keep the originals local. Redaction reduces
risk but is not a substitute for review.

Do not use the public issue form for a suspected security vulnerability or
evidence that cannot safely be disclosed. Report it privately instead, with
**Report a vulnerability** at <https://github.com/johan162/EduMatcher/security/advisories/new>
(the repository's `SECURITY.md` explains the process).


## Running a forensics report

`pm-sim-forensics` reads a finished run's records and checks them against each
other: trades in `stats.db` against `clearing.db`, every order's lifecycle
against the audit trail, the order book against the matching rules, and a
fresh engine fed the audit's commands against the live one. Each check is
described in the reference manual's
[pm-sim-forensics](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-sim-forensics-simulation-run-checker)
section, and `pm-sim-forensics --list` prints them.

Run it on a stopped simulation for any defect, even one that seems unrelated
to the records. A `FAIL` can point at the cause. A `PASS` means only that the
records satisfy that particular check; a clean-looking report does not rule
out the defect you observed.

The run must be stopped before forensics reads its databases, so it gets a
stable snapshot. Follow [Collecting the supporting logs](#collecting-the-supporting-logs)
first: capture live health and container logs, then stop the run and preserve
its data directory unchanged.

### Run it

Use the same build that produced the run where possible. Record the image tag
or source commit: the report header names the forensics version and the
version that compiled the run's configuration, but these do not prove that
the entire simulation used the same build. Set `RUN_DATA` to the stopped
run's actual data directory and `REPORT_DIR` to a new directory that does not
already exist:

```bash
RUN_DATA="$HOME/.edumatcher-sim/data"  # replace with the path for this run
REPORT_DIR="$PWD/defect-evidence/forensics"
```

**From a source checkout:**

```bash
make forensics DATA="$RUN_DATA" OUT="$REPORT_DIR" SLOW=1
```

`make sim-forensics` does the same for the default simulation directories.

**From an installed package:**

```bash
pm-sim-forensics --data "$RUN_DATA" --out "$REPORT_DIR" --slow
```

**From the simulation image.** Run the tool from the image the run used, on
the stopped data directory, with no network:

```bash
mkdir -p "$REPORT_DIR"
docker run --rm --network=none --entrypoint pm-sim-forensics \
    -v "$RUN_DATA:/data:ro,z" \
    -v "$REPORT_DIR:/out:Z" \
    ghcr.io/johan162/edumatcher-ai-sim:0.90.0 \
    --data /data --out /out --slow --jobs 4
```

`podman run` takes the same arguments.
Replace the example image tag with the exact image used for the run, if known.

`--slow` adds the replay checks, which run the engine again several times; a
report for a defect should include them. They take time: on a seven-hour run
at `EM_SPEED=24` with 300 traders (1.3 million trades), the full report took
about 45 minutes with `--jobs 4`. `--jobs` sets how many checks run at once;
lower it if memory is short.

To investigate selected checks, use a **different output directory** so you
keep the complete report for filing:

```bash
pm-sim-forensics --data "$RUN_DATA" --out /tmp/forensics-focused \
    --check B4 --check C12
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
| `PASS` | The records satisfy this check | Nothing to say for this check |
| `FAIL` | A rule was broken or two records disagree | The check, its count and its sample rows |
| `INFO` | A statistical check: a count to look at, not a verdict | Mention it if it bears on the defect |
| `SKIPPED` | Its data is absent, or it is slow and `--slow` was not given | Say whether `--slow` was used |
| `ERROR` | The check itself broke | Report this too: it is a defect in the tool |

Exit code `0` means no check returned `FAIL` or `ERROR`; it can still include
`INFO` or `SKIPPED` checks. Exit code `1` means at least one check is `FAIL`
or `ERROR`; the report is complete, not a crash. Exit code `2` indicates a
usage error.

The `inputs` list lets anyone confirm that the report belongs to the data it
claims to. The audit GUI uses it to attach a report to a collection; see
[The Audit GUI](../../operator-gateways-and-recovery/part-2-observe-and-recover/090-audit-gui.md).

### What to include

For a simulation defect, include both `report.md` and `findings.json`, and
name any failed, skipped or error checks. The report records the local data
path, and both files can contain diagnostic samples. Review and sanitize your
copies before sharing them; do not assume that raw forensics output is
credential-free.

To package the files collected above with the report, run this after
forensics has finished. Review the archive before sharing it:

```bash
tar czf defect-evidence.tar.gz defect-evidence/
```

GitHub permits attachments up to 25 MB for this archive type. If the evidence
is larger, narrow the log window rather than omitting relevant evidence.


## Filing it with `pm-submit-bug`

<a id="pm-submit-bug-defect-report-to-github"></a>

`pm-submit-bug` assembles stored evidence and can file the issue with the
GitHub CLI, `gh`. You write the description; it reads the rest from the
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

It does **not** capture `pm-opctl-cli show`, the process table, health, or
container logs; collect those as described above and pass any text files you
want included with `--attach`. `pm-submit-bug` runs on the machine where you
invoke it, so its environment details describe that machine, not necessarily
the machine or image that ran the simulation. Record the original image tag
or source commit in the setup description.

The tool checks required description fields, requires an explicit UTC time
inside a readable `log.db`, and for simulation runs requires a `--slow`
forensics report made on this same, unchanged data. It compares the report's
`inputs` with the data directory and refuses stale or mismatched reports.
Credential-looking text and attachments from `ref_data/` are rejected, but
these checks do not prove that the remaining evidence is safe to publish.
If there is no readable `log.db`, or the event time is outside its logged
range, the tool cannot file the report; use the manual template above and
include whatever evidence you can safely provide.

Install `gh` and log in once:

```bash
gh auth login
```

Then, with the run stopped and its forensics report written, run a dry-run
first. This example uses a new output directory; replace its paths and
setup details with those for your run:

```bash
pm-sim-forensics --data "$HOME/.edumatcher-sim/data" \
    --out "$HOME/.edumatcher-sim/forensics-defect-1" --slow
pm-submit-bug --data ~/.edumatcher-sim/data \
    --forensics "$HOME/.edumatcher-sim/forensics-defect-1" \
    --title "Daily summary row wrong across midnight" \
    --happened @happened.md --expected @expected.md --steps @steps.md \
    --setup "container 0.90.0, s300-sim, 300 traders, EM_SPEED=24" \
    --at 2026-12-11T23:59:58Z --attach defect-evidence/health.txt \
    --attach defect-evidence/show.txt --dry-run
```

After reviewing `issue.md` and the archive, run the command again without
`--dry-run` and with a **new `--out` directory** to file it; the dry-run
directory cannot be reused. `@FILE` reads a field from a file, which is easier
for anything longer than a line; `@@` starts a field with a literal `@`. Use
`--seen-once` instead of `--steps` for a defect you could not make happen
again.

It writes everything to a new directory (`--out`, by default
`./edumatcher-defect-<UTC time>`). Before it files the issue it names the file
to read and lists each section with its size, then asks. The issue is public,
and log rows can name hosts, addresses and participants, so read it:

| File | What it is |
|---|---|
| `issue.md` | The issue body, exactly as filed |
| `log-window.txt`, `diagnose.txt` | The full log extract and diagnose report |
| `report.md`, `findings.json` | The forensics report for a simulation run; the bundle replaces its data-directory path |
| your attachments | Text attachments with terminal colour codes removed |
| `<out>.tar.gz` | All of the above |

The issue body contains excerpts of each evidence section, cut to fit
GitHub's 65,536-character limit. The full files are in the local archive;
`pm-submit-bug` does not upload that archive. Review the public `issue.md`
and the complete archive before filing or attaching it. Drag the archive
into the issue if it is small enough, or keep it for when a maintainer asks.

`--dry-run` writes `issue.md` and the archive but does not need `gh` or file
anything. `--repo` files the issue in another repository, a fork for example.
Do not use the public issue workflow for suspected vulnerabilities or
evidence that cannot safely be disclosed; report those privately at
<https://github.com/johan162/EduMatcher/security/advisories/new>.
The reference manual's
[pm-submit-bug](../../reference-manual/part-1-command-line/010-processes-environment-and-ports.md#pm-submit-bug-defect-report-to-github)
section lists every refusal and exit code.


## Checklist

- Report on GitHub, one defect per issue, with the version, what happened,
  what you expected and how to reproduce it.
- Capture `show`, process list, health and container logs while the run is
  active; give times in UTC and name the relevant order, trade or symbol.
- Stop the run, preserve its data directory, and run `pm-sim-forensics
  --slow` against it. Include the report and stored log extracts.
- Review every file and archive before sharing; never attach the data
  directory, credentials or evidence that is unsafe to publish.
- Use `pm-submit-bug --dry-run` to prepare a report when its log requirements
  are met. Otherwise, file manually with the evidence you have.
