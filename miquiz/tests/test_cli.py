"""Console scripts: miquiz-srv hands the resolved config to uvicorn."""

from __future__ import annotations

import json
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from packaging.version import Version
from fastapi import FastAPI

from miquiz import __version__
from miquiz.bank import MAX_FILE_BYTES
from miquiz.cli import admin_main, srv_main
from miquiz.config import Config
from miquiz.db import connect
from tests.conftest import SyntheticBank


class FakeRun:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def __call__(self, app: Any, **kwargs: Any) -> None:
        self.calls.append((app, kwargs))


@pytest.fixture
def fake_run(monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    fake = FakeRun()
    monkeypatch.setattr(uvicorn, "run", fake)
    return fake


def test_srv_runs_uvicorn_with_the_resolved_config(
    config: Config, fake_run: FakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = config.data_dir
    (data_dir / "miquiz.toml").write_text('bind = "127.0.0.1"\n', encoding="utf-8")
    monkeypatch.setenv("MIQUIZ_PORT", "9100")
    monkeypatch.setenv("MIQUIZ_FORWARDED_ALLOW_IPS", "10.0.0.9")

    assert srv_main(["--data-dir", str(data_dir)]) == 0

    [(app, kwargs)] = fake_run.calls
    assert isinstance(app, FastAPI)
    assert app.state.config.data_dir == data_dir
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 9100
    assert kwargs["workers"] == 1  # single process (design §3)
    assert kwargs["proxy_headers"] is True
    assert kwargs["forwarded_allow_ips"] == "10.0.0.9"
    assert kwargs["server_header"] is False


def test_srv_cli_flags_beat_the_environment(
    config: Config, fake_run: FakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = config.data_dir
    monkeypatch.setenv("MIQUIZ_PORT", "9100")
    monkeypatch.setenv("MIQUIZ_COOKIE_SECURE", "false")
    argv = ["--data-dir", str(data_dir), "--bind", "10.1.1.1", "--port", "9200"]
    assert srv_main([*argv, "--cookie-secure", "--forwarded-allow-ips", "*"]) == 0
    [(app, kwargs)] = fake_run.calls
    assert (kwargs["host"], kwargs["port"]) == ("10.1.1.1", 9200)
    assert app.state.config.cookie_secure is True
    assert kwargs["forwarded_allow_ips"] == "*"


def test_srv_data_dir_from_env(
    config: Config, fake_run: FakeRun, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIQUIZ_DATA_DIR", str(config.data_dir))
    assert srv_main([]) == 0
    [(app, _)] = fake_run.calls
    assert app.state.config.data_dir == config.data_dir


def test_srv_refuses_an_uninitialised_data_dir(
    data_dir: Path, fake_run: FakeRun, capsys: pytest.CaptureFixture[str]
) -> None:
    assert srv_main(["--data-dir", str(data_dir)]) == 1
    assert fake_run.calls == []
    err = capsys.readouterr().err
    assert err.startswith("miquiz-srv: error: no database")
    assert "miquiz-admin init" in err


def test_srv_reports_config_errors(
    data_dir: Path,
    fake_run: FakeRun,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MIQUIZ_PORT", "not-a-port")
    assert srv_main(["--data-dir", str(data_dir)]) == 2
    assert fake_run.calls == []
    err = capsys.readouterr().err
    assert err.startswith("miquiz-srv: error:")
    assert "MIQUIZ_PORT" in err


def test_admin_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        admin_main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"miquiz-admin {__version__}"


def test_admin_without_a_command_shows_usage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert admin_main([]) == 2
    assert "usage: miquiz-admin" in capsys.readouterr().err


def test_admin_init_reports_what_it_created(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(["init", "--data-dir", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert f"created  {data_dir / 'miquiz.db'}" in out
    assert f"created  {data_dir / 'secret.key'}" in out
    assert (data_dir / "miquiz.db").exists()


def test_admin_init_twice_refuses(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(["init", "--data-dir", str(data_dir)]) == 0
    capsys.readouterr()
    assert admin_main(["init", "--data-dir", str(data_dir)]) == 1
    assert capsys.readouterr().err.startswith("miquiz-admin: error:")


def test_admin_init_uses_the_env_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "from-env"
    monkeypatch.setenv("MIQUIZ_DATA_DIR", str(target))
    assert admin_main(["init"]) == 0
    assert (target / "miquiz.db").exists()


def test_admin_backup_default_location(
    config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(["backup", "--data-dir", str(config.data_dir)]) == 0
    [made] = list(config.backups_dir.iterdir())
    assert capsys.readouterr().out.strip() == f"backup   {made}"
    assert (made / "secret.key").exists()


def test_admin_backup_to_out_with_keep_prunes_backups_dir(
    config: Config, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    oldest = config.backups_dir / "miquiz-20200101T000000Z"
    newer = config.backups_dir / "miquiz-20210101T000000Z"
    oldest.mkdir()
    newer.mkdir()
    out = tmp_path / "manual"
    argv = ["backup", str(out), "--keep", "1", "--data-dir", str(config.data_dir)]
    assert admin_main(argv) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [f"backup   {out}", f"removed  {oldest}"]
    assert (out / "miquiz.db").exists()
    assert newer.exists() and not oldest.exists()


def test_admin_backup_errors_exit_1(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(["backup", "--data-dir", str(data_dir)]) == 1
    assert "no database" in capsys.readouterr().err


def test_version_is_the_package_version() -> None:
    # As versions, not strings: the metadata holds the normalised form
    # (pyproject "0.1.0-rc1" is installed as "0.1.0rc1").
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    assert Version(__version__) == Version(declared["version"])


def test_admin_init_again_after_removing_the_db_keeps_the_rest(
    config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    config.db_path.unlink()
    assert admin_main(["init", "--data-dir", str(config.data_dir)]) == 0
    out = capsys.readouterr().out
    assert f"kept     {config.secret_key_path}" in out
    assert f"kept     {config.backups_dir}" in out
    assert f"created  {config.db_path}" in out


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_admin_reports_os_errors_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    try:
        code = admin_main(["init", "--data-dir", str(locked / "data")])
    finally:
        locked.chmod(0o700)
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("miquiz-admin: error:")
    assert "Permission denied" in err
    assert "Traceback" not in err


def test_admin_backup_of_a_damaged_database_reports_it(
    config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    config.db_path.write_bytes(b"not a database" * 100)
    assert admin_main(["backup", "--data-dir", str(config.data_dir)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("miquiz-admin: error: database error:")
    assert list(config.backups_dir.iterdir()) == []


# --- import-bank (MQ2) ------------------------------------------------------------


def _bank_rows(config: Config) -> list[tuple[int, int]]:
    conn = connect(config.db_path)
    try:
        return [
            (int(r[0]), int(r[1]))
            for r in conn.execute("SELECT id, active FROM bank_version ORDER BY id")
        ]
    finally:
        conn.close()


def _import_argv(config: Config, bank: SyntheticBank, *extra: str) -> list[str]:
    files = [str(bank.questions_path), str(bank.answers_path)]
    return ["import-bank", *files, "--data-dir", str(config.data_dir), *extra]


def test_admin_import_bank_then_again(
    config: Config, bank: SyntheticBank, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(_import_argv(config, bank)) == 0
    assert capsys.readouterr().out.splitlines() == [
        "imported  bank version 1 (book 1.0.0, 60 questions)"
    ]
    assert _bank_rows(config) == [(1, 0)]

    assert admin_main(_import_argv(config, bank)) == 0
    assert capsys.readouterr().out.splitlines() == [
        "present   bank version 1 (already imported)"
    ]
    assert _bank_rows(config) == [(1, 0)]


def test_admin_import_bank_with_activate(
    config: Config, bank: SyntheticBank, capsys: pytest.CaptureFixture[str]
) -> None:
    assert admin_main(_import_argv(config, bank, "--activate")) == 0
    assert capsys.readouterr().out.splitlines() == [
        "imported  bank version 1 (book 1.0.0, 60 questions)",
        "activated bank version 1",
    ]
    assert _bank_rows(config) == [(1, 1)]

    assert admin_main(_import_argv(config, bank, "--activate")) == 0
    assert capsys.readouterr().out.splitlines() == [
        "present   bank version 1 (already imported)",
        "active    bank version 1 (already active)",
    ]


def test_admin_import_bank_reports_every_problem_and_writes_nothing(
    config: Config,
    bank: SyntheticBank,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    questions = json.loads(bank.questions_path.read_text(encoding="utf-8"))
    questions["conventions"] = {}
    broken = tmp_path / "questions.json"
    broken.write_text(json.dumps(questions), encoding="utf-8")
    argv = ["import-bank", str(broken), str(bank.answers_path)]
    argv += ["--activate", "--data-dir", str(config.data_dir)]

    assert admin_main(argv) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    lines = captured.err.splitlines()
    implied = [q["id"] for q in questions["questions"] if q["conventions"]]
    assert len(lines) == len(implied) == 15
    assert lines[0].startswith(
        f"miquiz-admin: error: undefined-conventions [{implied[0]}]: "
    )
    assert _bank_rows(config) == []


def test_admin_import_bank_file_level_errors_have_no_question_id(
    config: Config,
    bank: SyntheticBank,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    huge = tmp_path / "answers.json"
    huge.write_bytes(b" " * (MAX_FILE_BYTES + 10))
    argv = ["import-bank", str(bank.questions_path), str(huge)]
    assert admin_main([*argv, "--data-dir", str(config.data_dir)]) == 1
    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith("miquiz-admin: error: size: answers.json is larger than")


def test_admin_import_bank_missing_file(
    config: Config,
    bank: SyntheticBank,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "nope.json"
    argv = ["import-bank", str(missing), str(bank.answers_path)]
    assert admin_main([*argv, "--data-dir", str(config.data_dir)]) == 1
    err = capsys.readouterr().err
    assert err.startswith(f"miquiz-admin: error: {missing}: No such file")
    assert "Traceback" not in err
    assert _bank_rows(config) == []


def test_admin_import_bank_needs_an_initialised_data_dir(
    data_dir: Path, bank: SyntheticBank, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["import-bank", str(bank.questions_path), str(bank.answers_path)]
    assert admin_main([*argv, "--data-dir", str(data_dir)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("miquiz-admin: error: no database")
    assert "miquiz-admin init" in err
    assert not (data_dir / "miquiz.db").exists()


# --- create-admin and reset-password ----------------------------------------------


def admin_row(config: Config, email: str) -> Any:
    from miquiz.db import connect

    conn = connect(config.db_path)
    try:
        return conn.execute(
            "SELECT id, role, status, password_hash, must_change_password"
            " FROM user WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def run_admin(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, stdin: str | None = None
) -> int:
    import io

    if stdin is not None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    return admin_main(argv)


def test_create_admin_with_password_stdin(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from miquiz.passwords import verify_password

    argv = [
        "create-admin",
        "--email",
        "T@School.se",
        "--name",
        "Teacher",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(argv, monkeypatch, stdin="a long admin password\n") == 0
    row = admin_row(config, "t@school.se")
    assert (row["role"], row["status"], row["must_change_password"]) == (
        "admin",
        "active",
        0,
    )
    assert verify_password("a long admin password", row["password_hash"])
    assert "created admin t@school.se" in capsys.readouterr().out


def test_create_admin_prompts_twice_without_echo(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    import getpass

    answers = iter(["a long admin password", "a long admin password"])
    prompts: list[str] = []

    def fake_getpass(prompt: str = "") -> str:
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr(getpass, "getpass", fake_getpass)
    argv = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "Teacher",
        "--data-dir",
        str(config.data_dir),
    ]
    assert admin_main(argv) == 0
    assert len(prompts) == 2
    assert admin_row(config, "t@school.se") is not None


def test_create_admin_mismatch_policy_and_duplicates(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import getpass

    base = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "Teacher",
        "--data-dir",
        str(config.data_dir),
    ]
    answers = iter(["a long admin password", "another long password"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
    assert admin_main(base) == 1
    assert "do not match" in capsys.readouterr().err

    assert run_admin([*base, "--password-stdin"], monkeypatch, stdin="short\n") == 1
    assert "at least 10" in capsys.readouterr().err
    assert admin_row(config, "t@school.se") is None

    assert (
        run_admin(
            [*base, "--password-stdin"], monkeypatch, stdin="a long admin password\n"
        )
        == 0
    )
    assert (
        run_admin(
            [*base, "--password-stdin"], monkeypatch, stdin="a long admin password\n"
        )
        == 1
    )
    assert "already exists" in capsys.readouterr().err


def test_create_admin_rejects_a_bad_email(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [
        "create-admin",
        "--email",
        "not-an-email",
        "--name",
        "T",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(argv, monkeypatch, stdin="a long admin password\n") == 1
    assert "e-mail" in capsys.readouterr().err


def test_there_is_no_password_argument(config: Config) -> None:
    argv = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "T",
        "--password",
        "a long admin password",
        "--data-dir",
        str(config.data_dir),
    ]
    with pytest.raises(SystemExit) as exc:
        admin_main(argv)
    assert exc.value.code == 2
    with pytest.raises(SystemExit):
        admin_main(["reset-password", "t@school.se", "--password", "x" * 12])


def test_create_admin_needs_an_initialised_data_dir(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "T",
        "--password-stdin",
        "--data-dir",
        str(data_dir),
    ]
    assert run_admin(argv, monkeypatch, stdin="a long admin password\n") == 1
    assert "no database" in capsys.readouterr().err


def test_reset_password_sets_a_new_one_and_forces_a_change(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from miquiz.passwords import verify_password

    create = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "T",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(create, monkeypatch, stdin="a long admin password\n") == 0
    reset = [
        "reset-password",
        "T@school.se",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(reset, monkeypatch, stdin="the replacement pw\n") == 0
    row = admin_row(config, "t@school.se")
    assert verify_password("the replacement pw", row["password_hash"])
    assert row["must_change_password"] == 1
    assert "password reset for t@school.se" in capsys.readouterr().out


def test_reset_password_unknown_email(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    reset = [
        "reset-password",
        "nobody@school.se",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(reset, monkeypatch, stdin="the replacement pw\n") == 1
    assert "no user" in capsys.readouterr().err


def test_reset_password_policy_failure(
    config: Config, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create = [
        "create-admin",
        "--email",
        "t@school.se",
        "--name",
        "T",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(create, monkeypatch, stdin="a long admin password\n") == 0
    reset = [
        "reset-password",
        "t@school.se",
        "--password-stdin",
        "--data-dir",
        str(config.data_dir),
    ]
    assert run_admin(reset, monkeypatch, stdin="short\n") == 1
    assert "at least 10" in capsys.readouterr().err


def test_admin_backup_keep_must_be_positive(
    config: Config, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        admin_main(["backup", "--keep", "0", "--data-dir", str(config.data_dir)])
    assert exc.value.code == 2
    assert "--keep" in capsys.readouterr().err
    assert not config.backups_dir.exists() or not any(config.backups_dir.iterdir())
