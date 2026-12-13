"""``miquiz-srv --init-if-missing`` and the WAL checkpoint at shutdown (§12.1, §12.3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from miquiz.app import create_app
from miquiz.cli import srv_main
from miquiz.config import Config
from miquiz.datadir import StartupError, init_if_missing
from miquiz.db import connect, transaction
from tests.conftest import FROZEN_AT
from tests.people_helpers import wal_is_empty

needs_non_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores permissions"
)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_run(app: object, **kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    return calls


def snapshot(directory: Path) -> dict[str, tuple[int, bytes]]:
    """Every file's time and content, without SQLite's -shm: that is scratch
    memory, rewritten by just opening the database, and Apple's SQLite keeps
    it after the last connection closes."""
    return {
        p.name: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else b"")
        for p in sorted(directory.iterdir())
        if not p.name.endswith("-shm")
    }


# --- datadir.init_if_missing ----------------------------------------------------------


def test_empty_directory_is_initialised(data_dir: Path) -> None:
    report = init_if_missing(Config(data_dir=data_dir), FROZEN_AT)
    assert report is not None
    assert (data_dir / "miquiz.db").exists() and (data_dir / "secret.key").exists()


def test_directory_with_unrelated_files_is_initialised(data_dir: Path) -> None:
    (data_dir / ".DS_Store").write_bytes(b"\0")
    (data_dir / "lost+found").mkdir()
    assert init_if_missing(Config(data_dir=data_dir), FROZEN_AT) is not None
    assert (data_dir / "miquiz.db").exists()


def test_missing_directory_is_created(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "new")
    assert init_if_missing(config, FROZEN_AT) is not None
    assert config.db_path.exists()


def test_initialised_directory_is_left_untouched(config: Config) -> None:
    before = snapshot(config.data_dir)
    assert init_if_missing(config, FROZEN_AT) is None
    assert snapshot(config.data_dir) == before


def test_a_secret_without_a_database_is_refused(config: Config) -> None:
    # Looks like an installation whose database went missing (a botched
    # restore): starting empty would hide that, so refuse instead.
    config.db_path.unlink()
    with pytest.raises(StartupError, match="secret.key but no miquiz.db"):
        init_if_missing(config, FROZEN_AT)
    assert not config.db_path.exists()


@needs_non_root
def test_unwritable_directory_gets_the_uid_message(data_dir: Path) -> None:
    data_dir.chmod(0o500)
    try:
        with pytest.raises(StartupError, match=f"not writable by UID {os.getuid()}"):
            init_if_missing(Config(data_dir=data_dir), FROZEN_AT)
    finally:
        data_dir.chmod(0o700)
    assert list(data_dir.iterdir()) == []


# --- through miquiz-srv -----------------------------------------------------------------


def test_srv_init_if_missing_initialises_then_serves(
    data_dir: Path, runs: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert srv_main(["--data-dir", str(data_dir), "--init-if-missing"]) == 0
    assert len(runs) == 1
    assert (data_dir / "miquiz.db").exists()
    assert f"initialised {data_dir}" in capsys.readouterr().err


def test_srv_init_if_missing_on_an_initialised_dir_just_serves(
    config: Config, runs: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(config.data_dir)
    assert srv_main(["--data-dir", str(config.data_dir), "--init-if-missing"]) == 0
    assert len(runs) == 1
    assert snapshot(config.data_dir) == before
    assert "initialised" not in capsys.readouterr().err


def test_srv_without_the_flag_does_not_initialise(
    data_dir: Path, runs: list[dict[str, Any]]
) -> None:
    assert srv_main(["--data-dir", str(data_dir)]) == 1
    assert runs == [] and list(data_dir.iterdir()) == []


@needs_non_root
def test_srv_on_a_read_only_dir_refuses_with_the_uid(
    data_dir: Path, runs: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir.chmod(0o500)
    try:
        code = srv_main(["--data-dir", str(data_dir), "--init-if-missing"])
    finally:
        data_dir.chmod(0o700)
    assert code == 1 and runs == []
    err = capsys.readouterr().err
    assert err.startswith("miquiz-srv: error:")
    assert f"UID {os.getuid()}" in err and "docs/install.md" in err


def test_srv_refuses_a_secret_without_a_database(
    config: Config, runs: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    config.db_path.unlink()
    assert srv_main(["--data-dir", str(config.data_dir), "--init-if-missing"]) == 1
    err = capsys.readouterr().err
    assert "restore miquiz.db from a backup" in err and "docs/operations.md" in err


# --- WAL checkpoint at shutdown -----------------------------------------------------------


def test_shutdown_checkpoints_the_wal(config: Config) -> None:
    app = create_app(config)
    keeper = connect(config.db_path)  # like a request still finishing
    try:
        with transaction(keeper):
            keeper.execute("INSERT INTO setting (key, value) VALUES ('k', '1')")
        wal = config.data_dir / "miquiz.db-wal"
        assert wal.exists() and wal.stat().st_size > 0
        with TestClient(app):
            pass  # startup and shutdown run the lifespan
        assert wal.stat().st_size == 0  # TRUNCATE checkpoint: all in miquiz.db
    finally:
        keeper.close()
    assert wal_is_empty(config.db_path)


def test_shutdown_tolerates_a_missing_database(data_dir: Path) -> None:
    with TestClient(create_app(Config(data_dir=data_dir))):
        pass


def test_a_failed_checkpoint_does_not_crash_the_shutdown(
    config: Config, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from miquiz import app as app_module

    def broken(cfg: Config) -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(app_module, "checkpoint_wal", broken)
    with TestClient(create_app(config)):
        pass
    assert "WAL checkpoint at shutdown failed" in caplog.text


def test_init_failure_becomes_a_startup_error(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from miquiz import datadir
    from miquiz.datadir import DataDirError

    def refuse(cfg: Config, now: object) -> None:
        raise DataDirError("SQLite 3.31 is too old")

    monkeypatch.setattr(datadir, "init_data_dir", refuse)
    with pytest.raises(StartupError, match="too old"):
        init_if_missing(Config(data_dir=data_dir), FROZEN_AT)


@needs_non_root
def test_uncreatable_data_dir_names_the_uid(tmp_path: Path) -> None:
    parent = tmp_path / "locked"
    parent.mkdir(mode=0o500)
    try:
        with pytest.raises(
            StartupError, match=f"cannot create .* as UID {os.getuid()}"
        ):
            init_if_missing(Config(data_dir=parent / "data"), FROZEN_AT)
    finally:
        parent.chmod(0o700)
