"""The evidence a defect report carries, and the checks that refuse a report
missing any of it.

Every check returns problems as strings instead of raising, so the reporter
sees everything that is missing at once. Nothing here talks to GitHub.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from edumatcher.audit.rawlines import Unavailable, audit_files, run_config_text
from edumatcher.log_cli import queries
from edumatcher.log_cli.diagnose import Finding, run_diagnostics

#: GitHub refuses an issue body longer than this many characters.
ISSUE_BODY_LIMIT = 65_536
#: Kept free of evidence in the body, for the headings and bundle note.
_HEADROOM = 2_000
#: Rows of the log window kept in the bundle's log-window.txt.
LOG_WINDOW_ROWS = 20_000
#: Sample rows of each non-passing check shown in the body.
_SAMPLES_IN_BODY = 3

#: GitHub refuses an issue title longer than this many characters.
TITLE_LIMIT = 256
#: A key that names a credential, its separator -- plain (``key: v``), quoted
#: (``"key": "v"``) or quoted inside a JSON string (``\\"key\\": \\"v\\"``) --
#: and its value.
_SECRET = re.compile(
    r"(?i)\b(password|passwd|passphrase|secret|api[_-]?key|access[_-]?key|token)\b"
    r"(\\?[\"']?\s*[:=]\s*\\?[\"']?)[^\s\"'\\]{4,}"
)
#: A terminal colour or style code, as pm-opctl-cli health prints them.
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
#: A data dir holding either of these is a simulation run.
_SIM_MARKERS = ("market_sim_state.json", "ai_swarm")


def parse_utc(text: str) -> datetime:
    """An ISO time with an explicit UTC offset (``Z`` or ``+00:00``)."""
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"not an ISO time: {text!r}") from None
    if when.tzinfo is None:
        raise ValueError(f"{text!r} has no offset: add Z to say it is UTC")
    if when.utcoffset() != timedelta(0):
        raise ValueError(f"{text!r} is not UTC: convert it and add Z")
    return when.astimezone(timezone.utc)


def log_ts(when: datetime) -> str:
    """*when* the way log.db writes ``client_ts``."""
    return when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond // 1000:03d}Z"


def is_simulation(data_dir: Path) -> bool:
    return any((data_dir / name).exists() for name in _SIM_MARKERS)


def secret_lines(text: str) -> list[int]:
    """1-based numbers of the lines that look like they hold a credential."""
    return [i for i, line in enumerate(text.splitlines(), 1) if _SECRET.search(line)]


def plain_text(text: str) -> str:
    """*text* without terminal colour codes or trailing blank lines."""
    return _ANSI.sub("", text).rstrip()


def redact(text: str) -> str:
    """*text* with every credential-looking value replaced."""
    return _SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", text)


def run_version(data_dir: Path) -> tuple[str | None, str]:
    """The version that compiled the config the run's engine started on, as
    its audit trail records it; or None and why not."""
    files = audit_files(data_dir)
    if not files:
        return None, "no audit trail"
    try:
        meta = json.loads(run_config_text(files))["meta"]
        return str(meta["compiler_version"]), ""
    except Unavailable, OSError, ValueError, KeyError, TypeError:
        return None, "the audit trail does not record it"


def log_coverage(conn: sqlite3.Connection) -> tuple[str, str] | None:
    first, last = conn.execute(
        "SELECT MIN(client_ts), MAX(client_ts) FROM log_events"
    ).fetchone()
    return None if first is None else (str(first), str(last))


# ---------------------------------------------------------------------------
# Forensics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Forensics:
    report_md: Path
    findings_json: Path
    findings: dict[str, Any]


def forensics_command(data_dir: Path, out: Path) -> str:
    return f"pm-sim-forensics --data {data_dir} --out {out} --slow"


def load_forensics(
    data_dir: Path, out: Path, *, verify: bool = True
) -> tuple[Forensics | None, list[str]]:
    """The report in *out*, if it is a ``--slow`` report about *data_dir*.

    Checking its inputs hashes every store and audit file, a minute on a full
    day's run: with *verify* false that is left until other problems are
    fixed, and said so."""
    report_md, findings_json = out / "report.md", out / "findings.json"
    if not (report_md.is_file() and findings_json.is_file()):
        return None, [
            f"--forensics: no report.md and findings.json in {out}. This is a "
            "simulation run: stop it, then run "
            f"`{forensics_command(data_dir, out)}`"
        ]
    try:
        report_md.read_text(encoding="utf-8")  # read again for the body
        findings = json.loads(findings_json.read_text(encoding="utf-8"))
        inputs = {str(i["name"]): i for i in findings["inputs"]}
        checks = list(findings["checks"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, [f"--forensics: {findings_json} is not readable: {exc}"]

    problems: list[str] = []
    if not verify:
        problems.append(
            "--forensics: the report is not checked against the data until the "
            "other problems are fixed"
        )
    differing: list[str] = []
    for name, item in sorted(inputs.items()) if verify else ():
        try:
            if not _same_file(data_dir / name, item):
                differing.append(name)
        except OSError as exc:
            problems.append(f"--forensics: cannot read {name}: {exc.strerror}")
    unread = sorted(
        p.relative_to(data_dir).as_posix()
        for p in audit_files(data_dir)
        if p.relative_to(data_dir).as_posix() not in inputs
    )
    if verify and (differing or unread):
        problems.append(
            "--forensics: the report is about another run, or this one went on "
            f"after it was made (changed: {', '.join(differing) or 'none'}; "
            f"not read: {', '.join(unread) or 'none'}). Run "
            f"`{forensics_command(data_dir, out)}` again on the stopped run"
        )
    lazy = [
        str(c.get("id"))
        for c in checks
        if c.get("status") == "SKIPPED" and str(c.get("note", "")).startswith("slow:")
    ]
    if lazy:
        problems.append(
            f"--forensics: made without --slow ({', '.join(lazy)} skipped). Run "
            f"`{forensics_command(data_dir, out)}`"
        )
    return Forensics(report_md, findings_json, findings), problems


def _same_file(path: Path, item: dict[str, Any]) -> bool:
    if not path.is_file() or path.stat().st_size != item.get("size"):
        return False
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest() == item.get("sha256")


def forensics_section(f: Forensics) -> str:
    """The report's header facts, a count per status, and each check that
    did not pass (INFO is a statistic, not a verdict) with a few samples."""
    header: list[str] = []
    for line in f.report_md.read_text(encoding="utf-8").splitlines():
        if line.startswith("- "):
            header.append(line)
        elif header:
            break  # the facts are the first bullet list; the rest is the report
    header = [line for line in header if not line.startswith("- Data dir:")]
    checks: list[dict[str, Any]] = list(f.findings["checks"])
    counts: dict[str, int] = {}
    for c in checks:
        counts[str(c["status"])] = counts.get(str(c["status"]), 0) + 1
    lines = header + [
        "- Checks: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())),
        "",
    ]
    bad = [c for c in checks if c["status"] not in ("PASS", "INFO")]
    if not bad:
        return "\n".join(lines + ["Every check passed."])
    lines += ["| Check | Title | Status | Violations | Note |", "|---|---|---|---|---|"]
    for c in bad:
        note = str(c.get("note", "")).replace("\n", " ").replace("|", "\\|")[:200]
        lines.append(
            f"| {c['id']} | {c.get('title', '')} | {c['status']} "
            f"| {c.get('violations', 0)} | {note} |"
        )
    for c in bad:
        samples = list(c.get("samples") or [])
        if samples:
            shown = "\n".join(
                json.dumps(s, default=str)[:300] for s in samples[:_SAMPLES_IN_BODY]
            )
            lines += ["", f"{c['id']} samples ({len(samples)} in findings.json):", ""]
            lines.append(fenced(shown, "json"))
    return "\n".join(lines)


def bundle_report_md(f: Forensics) -> str:
    """report.md for the bundle: no local path, credentials redacted."""
    text = f.report_md.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.startswith("- Data dir:")]
    return redact("\n".join(lines)) + "\n"


def bundle_findings_json(f: Forensics) -> str:
    """findings.json for the bundle: no local path, credentials redacted. The
    inputs stay: the Audit GUI matches a report to its trail on them."""
    findings = dict(f.findings)
    findings["data_dir"] = "<data dir>"
    return redact(json.dumps(findings, indent=2, default=str)) + "\n"


# ---------------------------------------------------------------------------
# The log
# ---------------------------------------------------------------------------


_LEVELS = ["WARNING", "ERROR", "CRITICAL"]


@dataclass(frozen=True)
class LogWindow:
    #: The rows nearest *at*, at most LOG_WINDOW_ROWS, in time order.
    rows: list[dict[str, Any]]
    #: Rows in the whole window.
    total: int
    #: Index of the first row at or after *at*.
    center: int


def log_window(
    conn: sqlite3.Connection, at: datetime, since: datetime, until: datetime
) -> LogWindow:
    """The WARNING and above rows of [since, until] nearest *at*: as many
    before as after, the rest from whichever side has more."""
    limit = LOG_WINDOW_ROWS
    # newest *limit* up to at, then oldest *limit* from at (time order each)
    before = queries.query_events(
        conn, levels=_LEVELS, since=log_ts(since), until=log_ts(at), limit=limit
    )
    seen = {r["seq"] for r in before}
    after = [
        r
        for r in queries.query_events(
            conn,
            levels=_LEVELS,
            since=log_ts(at),
            until=log_ts(until),
            limit=limit,
            reverse=True,
        )
        if r["seq"] not in seen
    ]
    n_before = min(len(before), max(limit // 2, limit - len(after)))
    rows = before[len(before) - n_before :] + after[: limit - n_before]
    rows.sort(key=lambda r: (str(r["client_ts"]), int(r["seq"])))
    marks = ",".join("?" * len(_LEVELS))
    (total,) = conn.execute(
        f"SELECT COUNT(*) FROM log_events WHERE level IN ({marks}) "
        "AND client_ts >= ? AND client_ts <= ?",
        [*_LEVELS, log_ts(since), log_ts(until)],
    ).fetchone()
    center = sum(1 for r in rows if str(r["client_ts"]) < log_ts(at))
    return LogWindow(rows, int(total), center)


def format_rows(rows: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{r['client_ts']} {r['level']:<8} {r['process']}"
        f"{'/' + str(r['instance']) if r.get('instance') else ''} "
        f"{r['logger']}: {r['message']}"
        for r in rows
    )


def diagnose(conn: sqlite3.Connection) -> list[Finding]:
    return run_diagnostics(conn)


def format_findings(findings: list[Finding]) -> str:
    return "\n".join(
        f"[{f.severity.upper()}] {f.heuristic}: {f.message}" for f in findings
    )


# ---------------------------------------------------------------------------
# The body
# ---------------------------------------------------------------------------


def _fence_for(text: str) -> str:
    """A code fence longer than any backtick run in *text*, so nothing in it
    can end the block early."""
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def fenced(text: str, lang: str = "text") -> str:
    fence = _fence_for(text)
    return f"{fence}{lang}\n{text}\n{fence}"


def _close_fences(lines: list[str]) -> list[str]:
    """Close a fence that a cut left open, so the rest of the body is not
    swallowed by it."""
    open_fence = ""
    for line in lines:
        m = re.match(r"^(`{3,})", line)
        if m and not open_fence:
            open_fence = m.group(1)
        elif m and line.strip() == open_fence:
            open_fence = ""
    return lines + [open_fence] if open_fence else lines


def cut(text: str, budget: int, center: int | None = None) -> str:
    """*text* cut at line boundaries to at most *budget* characters, saying
    how much was left out. With *center*, the lines kept are those nearest
    that line index, as many before as after; else those from the top."""
    if len(text) <= budget:
        return text
    lines = text.splitlines()
    room = budget - 120  # for the notes on what was left out
    if center is None:
        hi, size = 0, 0
        while hi < len(lines) and size + len(lines[hi]) + 1 <= room:
            size += len(lines[hi]) + 1
            hi += 1
        kept = _close_fences(lines[:hi])
        return "\n".join(kept + [f"… ({len(lines) - hi} more lines in the bundle)"])
    lo = hi = max(0, min(center, len(lines)))
    size = 0
    grew = True
    while grew:
        grew = False
        if hi < len(lines) and size + len(lines[hi]) + 1 <= room:
            size += len(lines[hi]) + 1
            hi += 1
            grew = True
        if lo > 0 and size + len(lines[lo - 1]) + 1 <= room:
            lo -= 1
            size += len(lines[lo]) + 1
            grew = True
    kept = lines[lo:hi]
    if lo:
        kept.insert(0, f"… ({lo} earlier lines in the bundle)")
    if hi < len(lines):
        kept.append(f"… ({len(lines) - hi} later lines in the bundle)")
    return "\n".join(kept)


@dataclass(frozen=True)
class Section:
    heading: str
    text: str
    #: In a code fence (log rows, attachments) or Markdown as it is.
    fenced: bool = True
    #: Line to keep the cut centred on (see cut()).
    center: int | None = None
    lang: str = field(default="text")


def _render(sec: Section, budget: int) -> str:
    """*sec* with its heading, its text cut to fit *budget* characters."""
    budget -= len(sec.heading) + 20
    if not sec.fenced:
        return f"## {sec.heading}\n\n{cut(sec.text, budget, sec.center) or '(none)'}"
    # sized on the whole text: a cut of it has no longer backtick run
    fence = _fence_for(sec.text)
    budget -= 2 * len(fence) + len(sec.lang) + 2
    body = cut(sec.text, budget, sec.center) or "(none)"
    return f"## {sec.heading}\n\n{fence}{sec.lang}\n{body}\n{fence}"


def fit(fixed: str, sections: list[Section], tail: str) -> str:
    """The body: *fixed*, then each section, then *tail*. The room left is
    shared out evenly, and what a small section does not need goes to the
    larger ones."""
    room = ISSUE_BODY_LIMIT - _HEADROOM - len(fixed) - len(tail)
    budgets: dict[int, int] = {}
    pending = sorted(range(len(sections)), key=lambda i: len(sections[i].text))
    while pending:
        share = room // len(pending)
        i = pending.pop(0)
        # _render's overhead estimate exceeds the real one by 15 characters
        need = len(_render(sections[i], 10**9)) + 20
        budgets[i] = min(need, share)
        room -= budgets[i]
    parts = [fixed] + [_render(sec, budgets[i]) for i, sec in enumerate(sections)]
    return "\n\n".join(parts + [tail]) + "\n"
