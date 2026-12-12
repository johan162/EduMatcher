"""Command line: ``pm-submit-bug``.

Builds a defect report from the reporter's description and the run's own
records, writes it with every piece of evidence to a local directory and a
``.tar.gz``, and files it as a GitHub issue with ``gh issue create``.

It refuses, naming everything that is missing at once, unless the report has
what a reader needs to debug it: a title, what happened, what was expected,
how to reproduce it (or ``--seen-once``), how the exchange was run, and an
explicit UTC time that ``log.db`` covers. A simulation run also needs a
``pm-sim-forensics --slow`` report made on that very data. Text that looks
like a credential is refused in what the reporter writes or attaches, and
redacted from the records.

``gh`` cannot attach files to an issue, so the body carries a summary of each
piece of evidence, cut to fit GitHub's limit, and the full files stay in the
local bundle for the reporter to add or send on request.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from edumatcher.cli_pipe import pipe_safe
from edumatcher.cli_version import add_version_argument, package_version
from edumatcher.config import DATA_DIR
from edumatcher.log_cli import queries
from edumatcher.log_srv.schema import LogDbSchemaError
from edumatcher.submit_bug import evidence
from edumatcher.submit_bug.evidence import Forensics, Section

DEFAULT_REPO = "johan162/EduMatcher"
_TEXT_FIELDS = ("title", "happened", "expected", "steps", "setup")
#: Files the report writes to --out; an attachment may not take their names.
_GENERATED = ("issue.md", "report.md", "findings.json", "log-window.txt", "diagnose.txt")  # fmt: skip


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pm-submit-bug",
        description=(
            "Build a defect report with its logs and forensics, and file it as "
            "a GitHub issue with gh. Refuses an incomplete report. TEXT may be "
            "@FILE to read it from a file; start it with @@ for a literal @."
        ),
    )
    add_version_argument(parser, "pm-submit-bug")
    what = parser.add_argument_group("the report (all required)")
    what.add_argument("--title", metavar="TEXT", help="One line: what is wrong")
    what.add_argument("--happened", metavar="TEXT", help="What happened")
    what.add_argument("--expected", metavar="TEXT", help="What you expected, and why")
    what.add_argument("--steps", metavar="TEXT", help="How to reproduce it")
    what.add_argument(
        "--seen-once",
        action="store_true",
        help="Not reproduced: seen once (instead of --steps)",
    )
    what.add_argument(
        "--setup",
        metavar="TEXT",
        help="How the exchange was run: container or local, configuration, "
        "simulation settings",
    )
    what.add_argument(
        "--at",
        metavar="UTC_TIME",
        help="When it happened, ISO with Z, e.g. 2026-12-11T16:58:00Z",
    )
    ev = parser.add_argument_group("evidence")
    ev.add_argument(
        "--data",
        type=Path,
        default=DATA_DIR,
        help="The run's data directory (default: the data dir of this install)",
    )
    ev.add_argument(
        "--forensics",
        type=Path,
        metavar="DIR",
        help="pm-sim-forensics' --out for this run "
        "(default: forensics/ beside the data dir)",
    )
    ev.add_argument(
        "--window",
        type=int,
        default=10,
        metavar="MIN",
        help="Log rows this many minutes either side of --at (default: 10)",
    )
    ev.add_argument(
        "--attach",
        action="append",
        type=Path,
        default=[],
        metavar="FILE",
        help="Another text file, e.g. pm-opctl-cli health output (repeatable)",
    )
    sub = parser.add_argument_group("submitting")
    sub.add_argument(
        "--out",
        type=Path,
        help="Directory for the report and bundle; must not exist "
        "(default: ./edumatcher-defect-<UTC time>)",
    )
    sub.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        metavar="OWNER/NAME",
        help=f"GitHub repository (default: {DEFAULT_REPO})",
    )
    sub.add_argument(
        "--dry-run",
        action="store_true",
        help="Build the report and bundle, submit nothing",
    )
    sub.add_argument(
        "-y", "--yes", action="store_true", help="Submit without asking first"
    )
    return parser


def _gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def _text(name: str, raw: str | None) -> tuple[str, str | None]:
    """The field's text (read from FILE for ``@FILE``, a literal ``@`` for
    ``@@``), or a problem."""
    if raw is not None and raw.startswith("@@"):
        raw = raw[1:]
    elif raw is not None and raw.startswith("@"):
        try:
            raw = Path(raw[1:]).expanduser().read_text(encoding="utf-8")
        except OSError as exc:
            return "", f"--{name}: cannot read {raw[1:]}: {exc.strerror}"
    return (raw or "").strip(), None


def _in_container() -> bool:
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


@pipe_safe
def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    problems: list[str] = []
    data: Path = args.data.expanduser().resolve()
    forensics_dir: Path = (args.forensics or data.parent / "forensics").expanduser()
    now = datetime.now(timezone.utc)
    out: Path = (
        args.out or Path(f"edumatcher-defect-{now:%Y%m%dT%H%M%SZ}")
    ).expanduser()

    # The description.
    texts: dict[str, str] = {}
    for name in _TEXT_FIELDS:
        texts[name], problem = _text(name, getattr(args, name))
        if problem:
            problems.append(problem)
        elif not texts[name] and not (name == "steps" and args.seen_once):
            hint = " (or --seen-once)" if name == "steps" else ""
            problems.append(f"--{name}{hint} is required")
        for n in evidence.secret_lines(texts[name]):
            problems.append(f"--{name}: line {n} looks like a credential; remove it")
    if "\n" in texts["title"]:
        problems.append("--title must be one line")
    if len(texts["title"]) > evidence.TITLE_LIMIT:
        problems.append(
            f"--title is {len(texts['title'])} characters; GitHub takes "
            f"{evidence.TITLE_LIMIT}"
        )

    # The time, and the log that covers it.
    at: datetime | None = None
    if not args.at:
        problems.append("--at is required: when it happened, in UTC (…Z)")
    else:
        try:
            at = evidence.parse_utc(args.at)
        except ValueError as exc:
            problems.append(f"--at: {exc}")
    if args.window <= 0:
        problems.append("--window must be at least 1 minute")
    log_db = data / "log.db"
    readable = False
    coverage: tuple[str, str] | None = None
    if not log_db.is_file():
        problems.append(f"--data: no log.db in {data}; is it the run's data directory?")
    else:
        try:
            with contextlib.closing(queries.open_readonly(log_db)) as conn:
                coverage = evidence.log_coverage(conn)
            readable = True
        except (LogDbSchemaError, sqlite3.Error, OSError) as exc:
            problems.append(f"--data: {log_db} cannot be read: {exc}")
        if not readable:
            pass  # said above
        elif coverage is None:
            problems.append(f"--data: {log_db} holds no log rows")
        elif at is not None and not (coverage[0] <= evidence.log_ts(at) <= coverage[1]):
            problems.append(
                f"--at: {args.at} is outside the log, which runs from "
                f"{coverage[0]} to {coverage[1]}"
            )

    # Attachments.
    attached: list[tuple[str, str]] = []
    ref_data = (data / "ref_data").resolve()
    bundle = out / f"{out.name}.tar.gz"
    for path in args.attach:
        path = path.expanduser()
        if not path.is_file():
            problems.append(f"--attach: no such file {path}")
            continue
        if path.name in (*_GENERATED, bundle.name):
            problems.append(
                f"--attach: {path.name} is a name the report uses; rename it"
            )
            continue
        if path.resolve().is_relative_to(ref_data):
            problems.append(
                f"--attach: {path} is in the deployed configuration (ref_data), "
                "which holds credentials; describe the setting instead"
            )
            continue
        try:
            raw = path.read_bytes()
        except OSError as exc:
            problems.append(f"--attach: cannot read {path}: {exc.strerror}")
            continue
        if b"\0" in raw:
            problems.append(f"--attach: {path.name} is not a text file")
            continue
        text = evidence.plain_text(raw.decode("utf-8", errors="replace"))
        problems += [
            f"--attach: {path.name}:{n} looks like a credential; remove it"
            for n in evidence.secret_lines(text)
        ]
        if any(name == path.name for name, _ in attached):
            problems.append(f"--attach: two files named {path.name}")
        attached.append((path.name, text))

    if out.exists():
        problems.append(f"--out: {out} exists; name a new directory")

    # GitHub.
    if not args.dry_run:
        if shutil.which("gh") is None:
            problems.append("gh, the GitHub CLI, is not installed (or use --dry-run)")
        elif _gh(["auth", "status", "--hostname", "github.com"]).returncode != 0:
            problems.append(
                "gh is not logged in: run `gh auth login` (or use --dry-run)"
            )
        if not args.yes and not sys.stdin.isatty():
            problems.append("no terminal to confirm on: pass --yes to submit")

    # Forensics, for a simulation run: last, as its inputs are checked only
    # once everything else is right (hashing them takes a minute).
    simulation = data.is_dir() and evidence.is_simulation(data)
    forensics: Forensics | None = None
    if simulation:
        if not problems:
            print("checking the forensics report against the data ...", file=sys.stderr)  # fmt: skip
        forensics, found = evidence.load_forensics(
            data, forensics_dir, verify=not problems
        )
        problems += found

    if problems or not readable or at is None:
        _refuse(problems)
        return 2
    with contextlib.closing(queries.open_readonly(log_db)) as conn:
        since = at - timedelta(minutes=args.window)
        until = at + timedelta(minutes=args.window)
        window = evidence.log_window(conn, at, since, until)
        findings = evidence.diagnose(conn)

    # Build the body.
    log_text = evidence.redact(evidence.format_rows(window.rows))
    diagnose_text = evidence.redact(evidence.format_findings(findings))
    rows = len(window.rows)
    counted = (
        f"{rows} rows" if rows == window.total else f"{rows} of {window.total} rows"
    )

    fixed = _fixed_sections(texts, args.seen_once, at, simulation, data)
    sections: list[Section] = []
    if forensics is not None:
        sections.append(Section("Forensics", evidence.redact(evidence.forensics_section(forensics)), fenced=False))  # fmt: skip
    sections.append(
        Section(
            f"Log, WARNING and above, {evidence.log_ts(since)} to "
            f"{evidence.log_ts(until)} ({counted})",
            log_text,
            center=window.center,
        )
    )
    sections.append(Section("pm-log-cli diagnose", diagnose_text))
    sections += [Section(f"Attached: {name}", text) for name, text in attached]
    files = ["issue.md", "log-window.txt", "diagnose.txt"]
    files += ["report.md", "findings.json"] if forensics else []
    files += [name for name, _ in attached]
    tail = (
        "## Evidence bundle\n\n"
        f"The full files are in `{bundle.name}` ({', '.join(files)}), "
        "made by pm-submit-bug; available on request."
    )
    if len(fixed) + len(tail) > evidence.ISSUE_BODY_LIMIT - 4_000:
        _refuse(
            [
                f"the description is too long for an issue (GitHub takes "
                f"{evidence.ISSUE_BODY_LIMIT:,} characters): shorten it, or put "
                "the detail in a file and --attach it"
            ]
        )
        return 2
    body = evidence.fit(fixed, sections, tail)

    # Write the report and the bundle.
    out.mkdir(parents=True)
    (out / "issue.md").write_text(body, encoding="utf-8")
    (out / "log-window.txt").write_text(log_text + "\n", encoding="utf-8")
    (out / "diagnose.txt").write_text(diagnose_text + "\n", encoding="utf-8")
    if forensics is not None:
        (out / "report.md").write_text(evidence.bundle_report_md(forensics), encoding="utf-8")  # fmt: skip
        (out / "findings.json").write_text(evidence.bundle_findings_json(forensics), encoding="utf-8")  # fmt: skip
    for name, text in attached:
        (out / name).write_text(text, encoding="utf-8")
    with tarfile.open(bundle, "w:gz") as tar:
        for name in files:
            tar.add(out / name, arcname=f"{out.name}/{name}")
    print(f"report: {out / 'issue.md'} ({len(body):,} characters)")
    print(f"bundle: {bundle}")

    if args.dry_run:
        print("dry run: nothing submitted")
        return 0
    if not args.yes:
        _show_what_goes_public(body, out / "issue.md", args.repo)
        try:
            answer = input(f"Submit '{texts['title']}' to {args.repo}? [y/N] ")
        except EOFError, KeyboardInterrupt:
            print()
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print("not submitted; the report and bundle are kept")
            return 1
    done = _gh(
        [
            "issue",
            "create",
            "--repo",
            args.repo,
            "--title",
            texts["title"],
            "--body-file",
            str(out / "issue.md"),
        ]
    )
    if done.returncode != 0:
        print(f"pm-submit-bug: gh issue create failed: {done.stderr.strip()}", file=sys.stderr)  # fmt: skip
        print(f"the report is kept in {out}", file=sys.stderr)
        return 1
    print(f"issue: {done.stdout.strip()}")
    print(f"add the bundle to it if a maintainer asks: {bundle}")
    return 0


def _show_what_goes_public(body: str, issue: Path, repo: str) -> None:
    print(
        f"\nThis files a public issue in {repo}. Read {issue} first: the log "
        "rows can name hosts, addresses and participants.\nIt holds:"
    )
    for section in body.split("\n## ")[1:]:
        heading = section.split("\n", 1)[0]
        print(f"  {heading}: {len(section):,} characters")


def _fixed_sections(
    texts: dict[str, str], seen_once: bool, at: datetime, simulation: bool, data: Path
) -> str:
    container = ", inside a container" if _in_container() else ""
    version, why = evidence.run_version(data)
    run_version = f"EduMatcher {version}" if version else f"an unknown version ({why})"
    run = (
        "A simulation run (forensics below)"
        if simulation
        else "Not a simulation run (no forensics)"
    )
    steps = texts["steps"] or "Seen once; not reproduced."
    if texts["steps"] and seen_once:
        steps += "\n\nSeen once; not reproduced."
    return "\n\n".join(
        [
            "## Version and setup",
            f"- EduMatcher: {package_version()} (pm-submit-bug)\n"
            f"- The run: compiled by {run_version}\n"
            f"- Host: {platform.system()} {platform.release()}, Python "
            f"{platform.python_version()}, {os.cpu_count()} CPUs{container}\n"
            f"- How it was run: {texts['setup']}\n"
            f"- Run: {run}",
            "## What happened",
            f"At **{at:%Y-%m-%dT%H:%M:%SZ}** (UTC).\n\n{texts['happened']}",
            "## What I expected",
            texts["expected"],
            "## How to reproduce",
            steps,
        ]
    )


def _refuse(problems: list[str]) -> None:
    print("pm-submit-bug: not submitted; the report is incomplete:", file=sys.stderr)
    for p in problems:
        print(f"  - {p}", file=sys.stderr)
