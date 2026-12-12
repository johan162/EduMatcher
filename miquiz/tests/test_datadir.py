"""Data directory lifecycle: init, startup checks, backup, restore (§12.1, §12.3)."""

from __future__ import annotations

import os
import shutil
import sqlite3
import stat
from datetime import timedelta
from pathlib import Path

import pytest

from miquiz import datadir
from miquiz.config import Config, load_config
from miquiz.datadir import (
    SECRET_KEY_BYTES,
    DataDirError,
    StartupError,
    backup,
    check_startup,
    init_data_dir,
)
from miquiz.db import DatabaseCopyError, connect, transaction
from tests.conftest import FROZEN_AT
from tests.people_helpers import wal_is_empty

needs_non_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root ignores file permissions",
)


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def put_setting(config: Config, key: str, value: str) -> None:
    conn = connect(config.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)",
                (key, value),
            )
    finally:
        conn.close()


def get_setting(db_path: Path, key: str) -> str | None:
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row[0])
    finally:
        conn.close()


# --- init ----------------------------------------------------------------------


def test_init_creates_the_layout_with_safe_modes(data_dir: Path) -> None:
    config = Config(data_dir=data_dir)
    report = init_data_dir(config, FROZEN_AT)

    assert set(report.created) == {
        config.db_path,
        config.secret_key_path,
        config.toml_path,
        config.backups_dir,
        config.imports_dir,
    }
    assert report.kept == ()
    assert mode(config.db_path) == 0o600
    assert mode(config.secret_key_path) == 0o600
    assert mode(config.toml_path) == 0o600
    assert mode(config.backups_dir) == 0o700
    assert mode(config.imports_dir) == 0o700
    assert len(config.secret_key_path.read_bytes()) == SECRET_KEY_BYTES
    # The WAL is checkpointed when init closes the database.
    assert wal_is_empty(config.db_path)


def test_init_creates_a_missing_data_dir(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "new" / "data")
    report = init_data_dir(config, FROZEN_AT)
    assert config.data_dir in report.created
    assert mode(config.data_dir) == 0o700
    check_startup(config)


def test_init_with_restrictive_umask_still_sets_modes(data_dir: Path) -> None:
    old = os.umask(0o077)
    try:
        init_data_dir(Config(data_dir=data_dir), FROZEN_AT)
    finally:
        os.umask(old)
    assert mode(data_dir / "miquiz.db") == 0o600


def test_default_toml_loads_as_the_defaults(data_dir: Path) -> None:
    init_data_dir(Config(data_dir=data_dir), FROZEN_AT)
    assert load_config(data_dir=str(data_dir), env={}) == Config(data_dir=data_dir)
    text = (data_dir / "miquiz.toml").read_text(encoding="utf-8")
    for key in ("bind", "port", "cookie_secure", "forwarded_allow_ips"):
        assert f"# {key} = " in text


def test_init_refuses_an_existing_database(config: Config) -> None:
    put_setting(config, "marker", "1")
    before = config.secret_key_path.read_bytes()
    with pytest.raises(DataDirError, match="already exists"):
        init_data_dir(config, FROZEN_AT)
    assert get_setting(config.db_path, "marker") == "1"
    assert config.secret_key_path.read_bytes() == before


def test_init_keeps_existing_secret_and_toml(data_dir: Path) -> None:
    config = Config(data_dir=data_dir)
    secret = os.urandom(SECRET_KEY_BYTES)
    config.secret_key_path.write_bytes(secret)
    config.toml_path.write_text("port = 9000\n", encoding="utf-8")
    (data_dir / ".DS_Store").write_bytes(b"x")  # unrelated files do not matter

    report = init_data_dir(config, FROZEN_AT)

    assert set(report.kept) == {config.secret_key_path, config.toml_path}
    assert config.secret_key_path.read_bytes() == secret
    assert config.toml_path.read_text(encoding="utf-8") == "port = 9000\n"
    assert config.db_path.exists()


def test_init_refuses_a_data_dir_that_is_a_file(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_text("x")
    with pytest.raises(DataDirError, match="not a directory"):
        init_data_dir(Config(data_dir=path), FROZEN_AT)


def test_failed_schema_creation_leaves_no_database(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(datadir, "create_schema", broken)
    config = Config(data_dir=data_dir)
    with pytest.raises(sqlite3.OperationalError):
        init_data_dir(config, FROZEN_AT)
    assert not config.db_path.exists()
    assert not (data_dir / "miquiz.db-wal").exists()


# --- startup checks ------------------------------------------------------------


def test_startup_accepts_an_initialised_dir_and_leaves_no_probe(
    config: Config,
) -> None:
    before = set(config.data_dir.iterdir())
    check_startup(config)
    assert set(config.data_dir.iterdir()) == before


def test_startup_refuses_a_missing_data_dir(tmp_path: Path) -> None:
    with pytest.raises(StartupError, match="does not exist.*miquiz-admin init"):
        check_startup(Config(data_dir=tmp_path / "nope"))


def test_startup_refuses_a_file_as_data_dir(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_text("x")
    with pytest.raises(StartupError, match="not a directory"):
        check_startup(Config(data_dir=path))


@needs_non_root
def test_startup_refuses_an_unwritable_dir_and_names_the_uid(config: Config) -> None:
    config.data_dir.chmod(0o500)
    try:
        with pytest.raises(StartupError) as exc:
            check_startup(config)
    finally:
        config.data_dir.chmod(0o700)
    message = str(exc.value)
    assert "not writable" in message
    assert f"UID {os.getuid()}" in message
    assert "docs/install.md" in message


@needs_non_root
def test_startup_refuses_a_read_only_database(config: Config) -> None:
    config.db_path.chmod(0o400)
    try:
        with pytest.raises(StartupError, match="miquiz.db.*not writable"):
            check_startup(config)
    finally:
        config.db_path.chmod(0o600)


def test_startup_refuses_an_uninitialised_dir(data_dir: Path) -> None:
    config = Config(data_dir=data_dir)
    with pytest.raises(StartupError, match="no database.*miquiz-admin init"):
        check_startup(config)


def test_startup_refuses_a_missing_secret(config: Config) -> None:
    config.secret_key_path.unlink()
    with pytest.raises(StartupError, match="secret.key"):
        check_startup(config)


def test_startup_refuses_a_truncated_secret(config: Config) -> None:
    config.secret_key_path.write_bytes(b"short")
    with pytest.raises(StartupError, match="secret.key.*32 bytes"):
        check_startup(config)


def test_startup_refuses_another_schema_version(config: Config) -> None:
    conn = connect(config.db_path)
    try:
        with transaction(conn):
            conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
    finally:
        conn.close()
    with pytest.raises(StartupError, match="schema version 2"):
        check_startup(config)


def test_startup_refuses_a_file_that_is_not_a_database(config: Config) -> None:
    config.db_path.write_bytes(b"this is not sqlite" * 100)
    with pytest.raises(StartupError, match="miquiz.db"):
        check_startup(config)


# --- backup --------------------------------------------------------------------


def test_backup_writes_a_timestamped_dir_with_db_secret_and_toml(
    config: Config,
) -> None:
    put_setting(config, "marker", "1")
    report = backup(config, FROZEN_AT)

    assert report.path == config.backups_dir / "miquiz-20261210T090000Z"
    assert report.pruned == ()
    assert mode(report.path) == 0o700
    assert sorted(p.name for p in report.path.iterdir()) == [
        "miquiz.db",
        "miquiz.toml",
        "secret.key",
    ]
    for name in ("miquiz.db", "miquiz.toml", "secret.key"):
        assert mode(report.path / name) == 0o600, name
    assert (report.path / "secret.key").read_bytes() == (
        config.secret_key_path.read_bytes()
    )
    assert get_setting(report.path / "miquiz.db", "marker") == "1"


def test_backup_is_a_single_self_contained_file(config: Config) -> None:
    report = backup(config, FROZEN_AT)
    plain = sqlite3.connect(report.path / "miquiz.db")
    try:
        assert plain.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert plain.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        plain.close()
    assert not (report.path / "miquiz.db-wal").exists()


def test_backup_while_a_writer_is_open(config: Config) -> None:
    put_setting(config, "committed", "1")
    writer = connect(config.db_path)
    try:
        with transaction(writer):
            writer.execute("INSERT INTO setting (key, value) VALUES ('open', '1')")
            report = backup(config, FROZEN_AT)
    finally:
        writer.close()
    assert get_setting(report.path / "miquiz.db", "committed") == "1"
    assert get_setting(report.path / "miquiz.db", "open") is None
    assert get_setting(config.db_path, "open") == "1"


def test_backup_to_an_explicit_directory(config: Config, tmp_path: Path) -> None:
    out = tmp_path / "elsewhere"
    report = backup(config, FROZEN_AT, out=out)
    assert report.path == out
    assert (out / "miquiz.db").exists()


def test_backup_refuses_an_existing_target(config: Config) -> None:
    backup(config, FROZEN_AT)
    with pytest.raises(DataDirError, match="already exists"):
        backup(config, FROZEN_AT)


def test_backup_without_toml_still_works(config: Config) -> None:
    config.toml_path.unlink()
    report = backup(config, FROZEN_AT)
    assert not (report.path / "miquiz.toml").exists()


def test_backup_refuses_without_database_or_secret(
    data_dir: Path, config: Config
) -> None:
    config.secret_key_path.unlink()
    with pytest.raises(DataDirError, match="secret.key"):
        backup(config, FROZEN_AT)
    with pytest.raises(DataDirError, match="no database"):
        backup(Config(data_dir=data_dir.parent / "empty"), FROZEN_AT)


def test_failed_integrity_check_removes_the_backup(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    def corrupt(src: Path, dst: Path) -> None:
        dst.write_bytes(b"x")
        raise DatabaseCopyError("integrity check failed: page 3")

    monkeypatch.setattr(datadir, "copy_database", corrupt)
    with pytest.raises(DataDirError, match="integrity check failed"):
        backup(config, FROZEN_AT)
    assert list(config.backups_dir.iterdir()) == []


def test_keep_prunes_the_oldest_backups_only(config: Config) -> None:
    for minutes in range(4):
        backup(config, FROZEN_AT + timedelta(minutes=minutes))
    (config.backups_dir / "my-notes").mkdir()  # not a backup: never touched

    report = backup(config, FROZEN_AT + timedelta(minutes=10), keep=2)

    names = sorted(p.name for p in config.backups_dir.iterdir())
    assert names == ["miquiz-20261210T090300Z", "miquiz-20261210T091000Z", "my-notes"]
    assert sorted(p.name for p in report.pruned) == [
        "miquiz-20261210T090000Z",
        "miquiz-20261210T090100Z",
        "miquiz-20261210T090200Z",
    ]


def test_keep_must_be_positive(config: Config) -> None:
    with pytest.raises(DataDirError, match="at least 1"):
        backup(config, FROZEN_AT, keep=0)
    assert not config.backups_dir.joinpath("miquiz-20261210T090000Z").exists()


# --- restore (design §12.3) ------------------------------------------------------


def test_restore_procedure_yields_the_backed_up_state(config: Config) -> None:
    put_setting(config, "state", "before-backup")
    report = backup(config, FROZEN_AT)
    put_setting(config, "state", "after-backup")
    config.secret_key_path.write_bytes(os.urandom(SECRET_KEY_BYTES))

    # 1. Stop the server: no connection stays open (the tests hold none).
    # 2. Move the current database files aside, -wal and -shm included.
    aside = config.data_dir / "aside"
    aside.mkdir()
    for suffix in ("", "-wal", "-shm"):
        path = config.data_dir / f"miquiz.db{suffix}"
        if path.exists():
            path.rename(aside / path.name)
    # 3. Copy miquiz.db and secret.key from the backup.
    shutil.copy2(report.path / "miquiz.db", config.db_path)
    shutil.copy2(report.path / "secret.key", config.secret_key_path)
    # 4. Start again.
    check_startup(config)

    assert get_setting(config.db_path, "state") == "before-backup"
    assert (
        config.secret_key_path.read_bytes() == (report.path / "secret.key").read_bytes()
    )
    conn = connect(config.db_path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()


def test_init_refuses_an_old_sqlite(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 31, 1))
    with pytest.raises(DataDirError, match="too old"):
        init_data_dir(Config(data_dir=data_dir), FROZEN_AT)
    assert list(data_dir.iterdir()) == []


@needs_non_root
def test_startup_refuses_an_unreadable_secret(config: Config) -> None:
    config.secret_key_path.chmod(0o000)
    try:
        with pytest.raises(StartupError, match="cannot read .*secret.key"):
            check_startup(config)
    finally:
        config.secret_key_path.chmod(0o600)


def test_backup_recreates_a_missing_backups_dir(config: Config) -> None:
    config.backups_dir.rmdir()
    report = backup(config, FROZEN_AT)
    assert report.path.parent == config.backups_dir
    assert mode(config.backups_dir) == 0o700


def test_any_backup_failure_removes_the_partial_backup(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full_disk(src: Path, dst: Path) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(datadir, "copy_database", full_disk)
    with pytest.raises(OSError, match="No space"):
        backup(config, FROZEN_AT)
    assert list(config.backups_dir.iterdir()) == []
