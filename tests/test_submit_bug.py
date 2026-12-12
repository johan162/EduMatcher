"""pm-submit-bug: builds a defect report and refuses an incomplete one.

The tool must never reach ``gh issue create`` while anything a reader needs
is missing: the description, an explicit UTC time the log covers, and for a
simulation run a ``--slow`` forensics report about this very data.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest

from edumatcher.log_srv.schema import open_db
from edumatcher.submit_bug import cli, evidence

AT = "2026-12-11T16:58:00Z"


def _log_db(data: Path, rows: list[tuple[str, str, str, str]]) -> None:
    """rows: (client_ts, level, process, message)."""
    conn = open_db(data / "log.db")
    try:
        conn.executemany(
            "INSERT INTO log_events (client_ts, server_ts, process, pid, host, "
            "session, level, logger, message) VALUES (?, ?, ?, 1, 'h', 's', ?, 'l', ?)",
            [(ts, ts, proc, level, msg) for ts, level, proc, msg in rows],
        )
        conn.commit()
    finally:
        conn.close()


_ROWS = [
    ("2026-12-11T16:00:00.000Z", "INFO", "pm-engine", "started"),
    ("2026-12-11T16:56:30.878Z", "WARNING", "pm-engine", "Slow dispatch: 15.9 ms"),
    ("2026-12-11T16:59:13.989Z", "ERROR", "pm-stats", "write failed"),
    ("2026-12-11T17:30:00.000Z", "WARNING", "pm-engine", "outside the window"),
    ("2026-12-11T18:00:00.000Z", "INFO", "pm-engine", "stopped"),
]


def _inputs(data: Path) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for name in ("audit.log", "stats.db"):
        blob = (data / name).read_bytes()
        out.append(
            {
                "name": name,
                "kind": "audit" if name == "audit.log" else "store",
                "size": len(blob),
                "sha256": hashlib.sha256(blob).hexdigest(),
            }
        )
    return out


def _forensics(
    data: Path, checks: list[dict[str, Any]] | None = None, **override: Any
) -> Path:
    out = data.parent / "forensics"
    out.mkdir(exist_ok=True)
    (out / "report.md").write_text(
        "# Simulation forensics report\n\n"
        f"- Data dir: `{data}`\n"
        "- pm-sim-forensics: 0.90.0; the run was compiled by 0.90.0\n"
        "- Stores: stats\n\nIntro.\n\n- **replay**: an oracle, not a fact\n",
        encoding="utf-8",
    )
    findings = {
        "data_dir": str(data),
        "tool_version": "0.90.0",
        "cut_trade_id": "000001-000000010",
        "inputs": _inputs(data),
        "checks": (
            checks
            if checks is not None
            else [
                {"id": "A1", "title": "Same trade ids", "status": "PASS", "violations": 0, "note": "", "samples": []},  # fmt: skip
                {"id": "B4", "title": "Daily summary", "status": "FAIL", "violations": 2, "note": "2 rows differ", "samples": [{"gw": "AI042", "symbol": "AAPL"}]},  # fmt: skip
                {"id": "E5", "title": "Replay", "status": "PASS", "violations": 0, "note": "", "samples": []},  # fmt: skip
            ]
        ),
    }
    findings.update(override)
    (out / "findings.json").write_text(json.dumps(findings), encoding="utf-8")
    return out


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    """A data dir that is not a simulation run."""
    data = tmp_path / "data"
    data.mkdir()
    _log_db(data, _ROWS)
    return data


@pytest.fixture
def sim(plain: Path) -> Path:
    """A simulation run's data dir with a matching --slow forensics report."""
    (plain / "market_sim_state.json").write_text("{}", encoding="utf-8")
    (plain / "audit.log").write_text("line\n", encoding="utf-8")
    (plain / "stats.db").write_bytes(b"stats")
    _forensics(plain)
    return plain


class FakeGh:
    def __init__(self, *, authed: bool = True, url: str = "https://github.com/o/r/issues/7") -> None:  # fmt: skip
        self.authed = authed
        self.url = url
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if args[:2] == ["auth", "status"]:
            return subprocess.CompletedProcess(args, 0 if self.authed else 1, "", "")
        return subprocess.CompletedProcess(args, 0, self.url + "\n", "")

    @property
    def created(self) -> bool:
        return any(c[:2] == ["issue", "create"] for c in self.calls)


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    fake = FakeGh()
    monkeypatch.setattr(cli, "_gh", fake)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh")
    return fake


def _argv(data: Path, out: Path, *extra: str, **fields: str) -> list[str]:
    values = {
        "title": "B4 daily summary wrong across midnight",
        "happened": "The daily row for AI042 AAPL shows -345.",
        "expected": "-358, the position at the last trade of the day.",
        "steps": "1. Run the sim across midnight.",
        "setup": "container, s300-sim, EM_SPEED=24",
        "at": AT,
    }
    values.update(fields)
    argv = ["--data", str(data), "--out", str(out)]
    for key, value in values.items():
        if value:
            argv += [f"--{key}", value]
    return argv + list(extra)


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


def test_every_missing_field_is_named_at_once(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _argv(plain, tmp_path / "out", title="", happened="", expected="  ", steps="", setup="")  # fmt: skip
    assert cli.main(argv + ["--yes"]) == 2
    err = capsys.readouterr().err
    for name in ("--title", "--happened", "--expected", "--steps", "--setup"):
        assert name in err
    assert not gh.created
    assert not (tmp_path / "out").exists()


def test_seen_once_stands_in_for_the_steps(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    argv = _argv(plain, tmp_path / "out", "--seen-once", "--dry-run", steps="")
    assert cli.main(argv) == 0
    body = (tmp_path / "out" / "issue.md").read_text(encoding="utf-8")
    assert "Seen once; not reproduced." in body


@pytest.mark.parametrize(
    "at", ["2026-12-11T16:58:00", "2026-12-11T17:58:00+01:00", "yesterday"]
)
def test_a_time_that_is_not_explicit_utc_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str], at: str  # fmt: skip
) -> None:
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", at=at)) == 2
    assert "--at" in capsys.readouterr().err


def test_a_time_the_log_does_not_cover_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _argv(plain, tmp_path / "out", "--dry-run", at="2026-12-12T09:00:00Z")
    assert cli.main(argv) == 2
    err = capsys.readouterr().err
    assert "2026-12-11T16:00:00.000Z" in err and "2026-12-11T18:00:00.000Z" in err


def test_a_data_dir_without_a_log_is_refused(
    tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    assert cli.main(_argv(data, tmp_path / "out", "--dry-run")) == 2
    assert "log.db" in capsys.readouterr().err


def test_a_simulation_without_forensics_is_refused_with_the_command(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("report.md", "findings.json"):
        (sim.parent / "forensics" / name).unlink()
    assert cli.main(_argv(sim, tmp_path / "out", "--yes")) == 2
    err = capsys.readouterr().err
    assert f"pm-sim-forensics --data {sim} --out {sim.parent / 'forensics'} --slow" in err  # fmt: skip
    assert not gh.created


def test_a_report_about_other_data_is_refused(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (sim / "stats.db").write_bytes(b"stats, then more trades")
    assert cli.main(_argv(sim, tmp_path / "out", "--dry-run")) == 2
    err = capsys.readouterr().err
    assert "stats.db" in err and "another run" in err


def test_an_audit_file_the_report_never_read_is_refused(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (sim / "audit").mkdir()
    (sim / "audit" / "audit-2026-12-12.log.zst").write_bytes(b"later")
    assert cli.main(_argv(sim, tmp_path / "out", "--dry-run")) == 2
    assert "audit/audit-2026-12-12.log.zst" in capsys.readouterr().err


def test_a_report_made_without_slow_is_refused(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    _forensics(
        sim,
        [
            {"id": "A1", "title": "t", "status": "PASS", "violations": 0, "note": "", "samples": []},  # fmt: skip
            {"id": "E5", "title": "t", "status": "SKIPPED", "violations": 0, "note": "slow: run with --slow, or name it with --check", "samples": []},  # fmt: skip
        ],
    )
    assert cli.main(_argv(sim, tmp_path / "out", "--dry-run")) == 2
    assert "--slow" in capsys.readouterr().err


def test_an_explicit_forensics_dir_is_used(
    sim: Path, tmp_path: Path, gh: FakeGh
) -> None:
    moved = tmp_path / "elsewhere"
    (sim.parent / "forensics").rename(moved)
    argv = _argv(sim, tmp_path / "out", "--dry-run", "--forensics", str(moved))
    assert cli.main(argv) == 0


@pytest.mark.parametrize(
    "line",
    ["password: hunter22", "api_key = 'abcd1234'", "secret=s3cr3tvalue", "TOKEN: abcdef"],  # fmt: skip
)
def test_an_attachment_with_a_credential_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str], line: str  # fmt: skip
) -> None:
    extra = tmp_path / "health.txt"
    extra.write_text(f"ok\n{line}\n", encoding="utf-8")
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", "--attach", str(extra))) == 2  # fmt: skip
    assert "health.txt:2" in capsys.readouterr().err


def test_a_credential_in_the_description_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _argv(plain, tmp_path / "out", "--dry-run", happened="Login with password: hunter22 fails")  # fmt: skip
    assert cli.main(argv) == 2
    assert "--happened" in capsys.readouterr().err


def test_an_attachment_from_the_deployed_configuration_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (plain / "ref_data").mkdir()
    conf = plain / "ref_data" / "engine_config.yaml"
    conf.write_text("symbols: []\n", encoding="utf-8")
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", "--attach", str(conf))) == 2  # fmt: skip
    assert "ref_data" in capsys.readouterr().err


def test_a_missing_attachment_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _argv(plain, tmp_path / "out", "--dry-run", "--attach", str(tmp_path / "nope.txt"))  # fmt: skip
    assert cli.main(argv) == 2
    assert "nope.txt" in capsys.readouterr().err


def test_an_existing_out_dir_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "out").mkdir()
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run")) == 2
    assert "--out" in capsys.readouterr().err


def test_without_gh_it_refuses_to_submit(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert cli.main(_argv(plain, tmp_path / "out", "--yes")) == 2
    assert "gh" in capsys.readouterr().err
    assert gh.calls == []


def test_an_unauthenticated_gh_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    gh.authed = False
    assert cli.main(_argv(plain, tmp_path / "out", "--yes")) == 2
    assert "gh auth login" in capsys.readouterr().err
    assert [c[:2] for c in gh.calls] == [["auth", "status"]]


def test_no_terminal_and_no_yes_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.main(_argv(plain, tmp_path / "out")) == 2
    assert "--yes" in capsys.readouterr().err
    assert not gh.created


def test_a_no_at_the_prompt_submits_nothing(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert cli.main(_argv(plain, tmp_path / "out")) == 1
    assert not gh.created
    assert (tmp_path / "out" / "issue.md").exists()  # the bundle is kept


# ---------------------------------------------------------------------------
# What it builds and submits
# ---------------------------------------------------------------------------


def test_a_dry_run_builds_the_body_and_bundle_and_calls_no_gh(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(sim, out, "--dry-run")) == 0
    assert gh.calls == []
    body = (out / "issue.md").read_text(encoding="utf-8")
    for heading in (
        "## Version and setup",
        "## What happened",
        "## What I expected",
        "## How to reproduce",
        "## Forensics",
        "## Log, WARNING and above",
        "## Evidence bundle",
    ):
        assert heading in body
    assert "2026-12-11T16:58:00Z" in body
    assert "container, s300-sim, EM_SPEED=24" in body
    # forensics: the failing check with its sample, not the passing ones
    assert "B4" in body and "FAIL" in body and "AI042" in body
    assert "| A1 |" not in body
    assert "the run was compiled by 0.90.0" in body
    assert body.count("000001-000000010") <= 1
    assert "Data dir" not in body  # a local path
    assert "an oracle, not a fact" not in body  # only the header facts
    # log window: +-10 min, WARNING and above
    assert "Slow dispatch: 15.9 ms" in body and "write failed" in body
    assert "outside the window" not in body and "started" not in body
    assert str(tmp_path) not in body
    names = {p.name for p in out.iterdir()}
    assert {"issue.md", "report.md", "findings.json", "log-window.txt", "diagnose.txt"} <= names  # fmt: skip
    bundle = next(out.glob("*.tar.gz"))
    with tarfile.open(bundle) as tar:
        assert {"report.md", "findings.json", "log-window.txt"} <= {
            Path(n).name for n in tar.getnames()
        }
    assert str(out / "issue.md") in capsys.readouterr().out


def test_a_plain_run_needs_no_forensics(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "Not a simulation run" in body
    assert not (out / "findings.json").exists()


def test_the_window_option_widens_the_log_extract(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run", "--window", "40")) == 0
    assert "outside the window" in (out / "issue.md").read_text(encoding="utf-8")


def test_text_can_come_from_a_file(plain: Path, tmp_path: Path, gh: FakeGh) -> None:
    steps = tmp_path / "steps.md"
    steps.write_text("1. one\n2. two\n", encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run", steps=f"@{steps}")) == 0
    assert "1. one\n2. two" in (out / "issue.md").read_text(encoding="utf-8")


def test_an_attachment_goes_in_the_body_and_the_bundle(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    extra = tmp_path / "health.txt"
    extra.write_text(
        "\x1b[32m✅\x1b[0m pm-engine OK\npm-stats DEGRADED\n\n", encoding="utf-8"
    )
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run", "--attach", str(extra))) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "## Attached: health.txt" in body and "pm-stats DEGRADED\n```" in body
    assert "✅ pm-engine OK" in body and "\x1b" not in body
    assert (out / "health.txt").exists()


def test_a_huge_log_window_is_cut_to_fit_an_issue(tmp_path: Path, gh: FakeGh) -> None:
    data = tmp_path / "data"
    data.mkdir()
    rows = [("2026-12-11T16:00:00.000Z", "INFO", "pm-engine", "start")]
    rows += [
        (f"2026-12-11T16:58:{i // 100:02d}.{i % 100:03d}Z", "WARNING", "pm-engine", "x" * 200)  # fmt: skip
        for i in range(3000)
    ]
    rows += [("2026-12-11T18:00:00.000Z", "INFO", "pm-engine", "stop")]
    _log_db(data, rows)
    out = tmp_path / "out"
    assert cli.main(_argv(data, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert len(body) <= evidence.ISSUE_BODY_LIMIT
    assert "later lines in the bundle" in body  # centred on --at, 16:58:00
    full = (out / "log-window.txt").read_text(encoding="utf-8")
    assert full.count("x" * 200) == 3000


def test_a_description_too_long_for_an_issue_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _argv(plain, tmp_path / "out", "--dry-run", happened="y" * 70_000)
    assert cli.main(argv) == 2
    assert "65536" in capsys.readouterr().err.replace(",", "")


def test_it_submits_with_gh_and_prints_the_issue(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(sim, out, "--yes")) == 0
    create = [c for c in gh.calls if c[:2] == ["issue", "create"]]
    assert create == [
        [
            "issue",
            "create",
            "--repo",
            "johan162/EduMatcher",
            "--title",
            "B4 daily summary wrong across midnight",
            "--body-file",
            str(out / "issue.md"),
        ]
    ]
    assert "https://github.com/o/r/issues/7" in capsys.readouterr().out


def test_another_repo_can_be_named(plain: Path, tmp_path: Path, gh: FakeGh) -> None:
    assert cli.main(_argv(plain, tmp_path / "out", "--yes", "--repo", "me/fork")) == 0
    assert any(c[:4] == ["issue", "create", "--repo", "me/fork"] for c in gh.calls)


def test_a_failing_gh_exits_one_and_keeps_the_bundle(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip

    def failing(args: list[str]) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["auth", "status"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 1, "", "HTTP 404: Not Found")

    monkeypatch.setattr(cli, "_gh", failing)
    assert cli.main(_argv(plain, tmp_path / "out", "--yes")) == 1
    assert "HTTP 404" in capsys.readouterr().err
    assert (tmp_path / "out" / "issue.md").exists()


def test_the_pm_help_entry_matches_the_parser() -> None:
    from edumatcher.pm_help.registry import get_command

    info = get_command("pm-submit-bug")
    assert info is not None
    documented = {f for o in info.options for f in o.flags.replace(",", " ").split() if f.startswith("-")}  # fmt: skip
    parsed = {
        s for a in cli.build_parser()._actions for s in a.option_strings  # noqa: SLF001
    } - {"-h", "--help"}
    assert documented == parsed


# ---------------------------------------------------------------------------
# Review fixes (holistic review 2026-12-12)
# ---------------------------------------------------------------------------


def _busy_log(data: Path, n: int = 3000) -> None:
    """n WARNING rows across 16:48-17:08, THE MOMENT at --at (16:58:00)."""
    rows = [("2026-12-11T16:00:00.000Z", "INFO", "pm-engine", "start")]
    for i in range(n):
        second = i * 1200 // n  # 0..1199 s after 16:48:00
        ts = f"2026-12-11T{16 + (48 * 60 + second) // 3600:02d}:{(48 * 60 + second) // 60 % 60:02d}:{second % 60:02d}.{i % 1000:03d}Z"  # fmt: skip
        rows.append((ts, "WARNING", "pm-engine", f"busy {i:05d} " + "x" * 150))
    rows.append(("2026-12-11T16:58:00.000Z", "ERROR", "pm-engine", "THE MOMENT"))
    rows.append(("2026-12-11T18:00:00.000Z", "INFO", "pm-engine", "stop"))
    _log_db(data, sorted(rows))


def test_the_body_shows_the_log_around_the_moment_not_its_start(
    tmp_path: Path, gh: FakeGh
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    _busy_log(data)
    out = tmp_path / "out"
    assert cli.main(_argv(data, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "THE MOMENT" in body
    assert "busy 00000" not in body  # 16:48, ten minutes before
    assert "busy 02999" not in body  # 17:08, ten minutes after
    assert "earlier lines in the bundle" in body
    assert "later lines in the bundle" in body
    # chronological, the moment among its neighbours
    lines = [ln for ln in body.splitlines() if ln.startswith("2026-12-11T")]
    assert lines == sorted(lines)


def test_the_bundle_keeps_the_rows_nearest_the_moment_when_capped(
    tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evidence, "LOG_WINDOW_ROWS", 100)
    data = tmp_path / "data"
    data.mkdir()
    _busy_log(data)
    out = tmp_path / "out"
    assert cli.main(_argv(data, out, "--dry-run")) == 0
    full = (out / "log-window.txt").read_text(encoding="utf-8").splitlines()
    assert len(full) == 100
    assert any("THE MOMENT" in ln for ln in full)
    assert full == sorted(full)
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "(100 of 3001 rows)" in body


@pytest.mark.parametrize(
    "line",
    ['{"password": "hunter22"}', "{'api_key': 'abcd1234'}", '"Token" : "abcdef12"'],
)
def test_a_json_style_credential_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str], line: str  # fmt: skip
) -> None:
    extra = tmp_path / "payload.json"
    extra.write_text(line + "\n", encoding="utf-8")
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", "--attach", str(extra))) == 2  # fmt: skip
    assert "payload.json:1" in capsys.readouterr().err


def test_a_json_style_credential_in_the_log_is_redacted(
    tmp_path: Path, gh: FakeGh
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    _log_db(data, _ROWS + [("2026-12-11T16:57:00.000Z", "WARNING", "pm-api-gwy", 'login {"password": "hunter22"}')])  # fmt: skip
    out = tmp_path / "out"
    assert cli.main(_argv(data, out, "--dry-run")) == 0
    for name in ("issue.md", "log-window.txt"):
        text = (out / name).read_text(encoding="utf-8")
        assert "hunter22" not in text
        assert '"password": "<redacted>"' in text


def test_a_log_of_another_schema_is_refused_not_a_crash(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = open_db(plain / "log.db")
    conn.execute("UPDATE schema_version SET version = 999 WHERE id = 1")
    conn.commit()
    conn.close()
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run")) == 2
    err = capsys.readouterr().err
    assert "log.db" in err and "cannot be read" in err


def test_an_unreadable_store_is_refused_not_a_crash(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    (sim / "stats.db").chmod(0)
    try:
        assert cli.main(_argv(sim, tmp_path / "out", "--dry-run")) == 2
    finally:
        (sim / "stats.db").chmod(0o644)
    assert "stats.db" in capsys.readouterr().err


@pytest.mark.parametrize(
    "name", ["issue.md", "report.md", "findings.json", "log-window.txt", "diagnose.txt", "out.tar.gz"]  # fmt: skip
)
def test_an_attachment_named_like_a_generated_file_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str], name: str  # fmt: skip
) -> None:
    (tmp_path / "mine").mkdir()
    extra = tmp_path / "mine" / name
    extra.write_text("mine\n", encoding="utf-8")
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", "--attach", str(extra))) == 2  # fmt: skip
    assert f"{name} is a name the report uses" in capsys.readouterr().err


def test_a_fence_in_the_evidence_cannot_end_its_block(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    extra = tmp_path / "notes.md"
    extra.write_text("before\n```\n@someone look\n```\nafter\n", encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run", "--attach", str(extra))) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    section = body.split("## Attached: notes.md\n\n", 1)[1]
    assert section.startswith("````text\nbefore\n```\n@someone look\n```\nafter\n````")


def test_forensics_samples_are_fenced_safely(
    sim: Path, tmp_path: Path, gh: FakeGh
) -> None:
    _forensics(
        sim,
        [{"id": "B4", "title": "t", "status": "FAIL", "violations": 1, "note": "n", "samples": [{"msg": "a ``` b"}]}],  # fmt: skip
    )
    out = tmp_path / "out"
    assert cli.main(_argv(sim, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert '````json\n{"msg": "a ``` b"}\n````' in body


def test_the_body_names_the_version_the_run_was_compiled_by(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    (plain / "audit.log").write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(
        evidence,
        "run_config_text",
        lambda files: json.dumps({"meta": {"compiler_version": "0.89.0"}}),
    )
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "- The run: compiled by EduMatcher 0.89.0" in body


def test_without_an_audit_trail_the_run_version_is_unknown(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run")) == 0
    body = (out / "issue.md").read_text(encoding="utf-8")
    assert "- The run: compiled by an unknown version (no audit trail" in body


def test_the_bundle_copies_of_the_forensics_report_carry_no_local_path(
    sim: Path, tmp_path: Path, gh: FakeGh
) -> None:
    _forensics(
        sim,
        [{"id": "B4", "title": "t", "status": "FAIL", "violations": 1, "note": "n", "samples": [{"cfg": '"password": "hunter22"'}]}],  # fmt: skip
    )
    out = tmp_path / "out"
    assert cli.main(_argv(sim, out, "--dry-run")) == 0
    for name in ("report.md", "findings.json"):
        text = (out / name).read_text(encoding="utf-8")
        assert str(sim) not in text, name
        assert "hunter22" not in text, name
    findings = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert findings["inputs"]  # still there: the Audit GUI matches on them


def test_the_prompt_says_the_issue_is_public_and_where_to_read_it(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out)) == 0
    printed = capsys.readouterr().out
    assert "public" in printed and str(out / "issue.md") in printed
    assert "Log, WARNING and above" in printed  # the section sizes


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt])
def test_eof_or_ctrl_c_at_the_prompt_is_a_no(
    plain: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    error: type[BaseException],
) -> None:  # fmt: skip

    def interrupted(prompt: str) -> str:
        raise error

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", interrupted)
    assert cli.main(_argv(plain, tmp_path / "out")) == 1
    assert not gh.created


def test_a_binary_attachment_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    extra = tmp_path / "stats.db"
    extra.write_bytes(b"SQLite format 3\x00\x01\x02")
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", "--attach", str(extra))) == 2  # fmt: skip
    assert "stats.db is not a text file" in capsys.readouterr().err


def test_gh_auth_is_checked_for_github_com_only(
    plain: Path, tmp_path: Path, gh: FakeGh
) -> None:
    assert cli.main(_argv(plain, tmp_path / "out", "--yes")) == 0
    assert ["auth", "status", "--hostname", "github.com"] in gh.calls


def test_a_title_too_long_for_github_is_refused(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(_argv(plain, tmp_path / "out", "--dry-run", title="t" * 257)) == 2
    assert "256" in capsys.readouterr().err


def test_a_relative_data_dir_finds_the_forensics_beside_it(
    sim: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(sim)
    assert cli.main(_argv(Path("."), tmp_path / "out", "--dry-run")) == 0


def test_a_double_at_is_a_literal_at(plain: Path, tmp_path: Path, gh: FakeGh) -> None:
    out = tmp_path / "out"
    assert cli.main(_argv(plain, out, "--dry-run", happened="@@AI042 got no fill")) == 0  # fmt: skip
    assert "\n@AI042 got no fill" in (out / "issue.md").read_text(encoding="utf-8")


def test_the_run_kind_is_capitalised_alike(sim: Path, tmp_path: Path, gh: FakeGh) -> None:  # fmt: skip
    out = tmp_path / "out"
    assert cli.main(_argv(sim, out, "--dry-run")) == 0
    assert "- Run: A simulation run" in (out / "issue.md").read_text(encoding="utf-8")


def test_inputs_are_not_hashed_while_other_problems_stand(
    sim: Path, tmp_path: Path, gh: FakeGh, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    hashed: list[Path] = []
    real = evidence._same_file

    def spy(path: Path, item: dict[str, Any]) -> bool:
        hashed.append(path)
        return real(path, item)

    monkeypatch.setattr(evidence, "_same_file", spy)
    assert cli.main(_argv(sim, tmp_path / "out", "--dry-run", title="")) == 2
    assert hashed == []
    assert "not checked against the data until the other problems are fixed" in capsys.readouterr().err  # fmt: skip


def test_a_cut_inside_a_fence_closes_it() -> None:
    text = "intro\n````json\n" + "\n".join(f'{{"n": {i}}}' for i in range(200)) + "\n````\nend"  # fmt: skip
    kept = evidence.cut(text, 400).splitlines()
    assert kept[-2] == "````" and kept[-1].startswith("… (")
    assert len("\n".join(kept)) <= 400


def test_the_cut_around_a_line_keeps_its_neighbours() -> None:
    text = "\n".join(f"line {i:03d}" for i in range(100))
    kept = evidence.cut(text, 300, center=50)
    assert "line 050" in kept and "line 049" in kept
    assert kept.startswith("… (") and kept.endswith("later lines in the bundle)")


def test_an_unreadable_attachment_is_refused_not_a_crash(
    plain: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    extra = tmp_path / "health.txt"
    extra.write_text("ok\n", encoding="utf-8")
    extra.chmod(0)
    try:
        argv = _argv(plain, tmp_path / "out", "--dry-run", "--attach", str(extra))
        assert cli.main(argv) == 2
    finally:
        extra.chmod(0o644)
    assert "cannot read" in capsys.readouterr().err


def test_an_unreadable_forensics_report_is_refused_not_a_crash(
    sim: Path, tmp_path: Path, gh: FakeGh, capsys: pytest.CaptureFixture[str]
) -> None:
    findings = sim.parent / "forensics" / "findings.json"
    findings.chmod(0)
    try:
        assert cli.main(_argv(sim, tmp_path / "out", "--dry-run")) == 2
    finally:
        findings.chmod(0o644)
    assert "findings.json" in capsys.readouterr().err


def test_room_small_sections_leave_goes_to_the_large_ones() -> None:
    sections = [
        evidence.Section("small", "a\nb"),
        evidence.Section("log", "\n".join("x" * 100 for _ in range(2000))),
        evidence.Section("tiny", "c"),
    ]
    body = evidence.fit("## fixed", sections, "## tail")
    assert evidence.ISSUE_BODY_LIMIT - 4_000 < len(body) <= evidence.ISSUE_BODY_LIMIT
    assert "a\nb" in body and "\nc\n" in body
