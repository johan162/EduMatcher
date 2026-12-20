"""The data directory: init, startup checks and backup (design §12.1, §12.3).

Layout, all relative to the data directory::

    miquiz.toml   server config (written commented-out by init)
    miquiz.db     SQLite database, mode 0600
    secret.key    32 random bytes for sessions and certificate HMACs, mode 0600
    backups/      default target of ``miquiz-admin backup``, mode 0700
    imports/      drop folder for CLI bank imports, mode 0700
"""

from __future__ import annotations

import contextlib
import os
import re
import secrets
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from miquiz.config import Config
from miquiz.db import (
    MIN_SQLITE,
    DatabaseCopyError,
    SchemaError,
    check_schema,
    connect,
    copy_database,
    create_schema,
)

SECRET_KEY_BYTES = 32
FILE_MODE = 0o600
DIR_MODE = 0o700
BACKUP_NAME = re.compile(r"^miquiz-\d{8}T\d{6}Z$")
_OWNERSHIP_HINT = (
    "for a container bind mount, see 'Ownership of the data directory' in "
    "miquiz/docs/install.md"
)

DEFAULT_TOML = """\
# miquiz server configuration. Every setting is optional; the values shown
# are the defaults. MIQUIZ_* environment variables and miquiz-srv flags
# override this file (flag > environment > this file > default).
#
# Settings that admins change in the web UI live in the database instead.

# Address and port to listen on (MIQUIZ_BIND, MIQUIZ_PORT).
# bind = "0.0.0.0"
# port = 8700

# Mark cookies Secure. Set to true when an HTTPS reverse proxy is in front
# (MIQUIZ_COOKIE_SECURE).
# cookie_secure = false

# Proxy addresses whose X-Forwarded-* headers are trusted, comma-separated
# (MIQUIZ_FORWARDED_ALLOW_IPS).
# forwarded_allow_ips = "127.0.0.1"
"""


class DataDirError(Exception):
    """init or backup refused; the message says why and what to do."""


class StartupError(Exception):
    """The server must not start; the message says why and what to do."""


@dataclass(frozen=True)
class InitReport:
    created: tuple[Path, ...]
    kept: tuple[Path, ...]


@dataclass(frozen=True)
class BackupReport:
    path: Path
    pruned: tuple[Path, ...]


def _require_sqlite() -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE:
        need = ".".join(map(str, MIN_SQLITE))
        raise DataDirError(f"SQLite {sqlite3.sqlite_version} is too old; need {need}+")


def _new_file(path: Path, data: bytes) -> None:
    """Create ``path`` with mode 0600; never overwrite or follow a symlink."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, FILE_MODE)
    try:
        os.fchmod(fd, FILE_MODE)  # the umask may have removed nothing we need
        os.write(fd, data)
    finally:
        os.close(fd)


def _new_dir(path: Path) -> None:
    path.mkdir(mode=DIR_MODE)
    path.chmod(DIR_MODE)


def _remove_db_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        with contextlib.suppress(FileNotFoundError):
            db_path.with_name(db_path.name + suffix).unlink()


# --- init -------------------------------------------------------------------------


def init_data_dir(config: Config, now: datetime) -> InitReport:
    """Create the data-directory layout and an empty database.

    Refuses if a database already exists. Keeps an existing ``secret.key``
    and ``miquiz.toml``, and creates only what is missing.
    """
    _require_sqlite()
    directory = config.data_dir
    if directory.exists() and not directory.is_dir():
        raise DataDirError(f"{directory} is not a directory")
    if config.db_path.exists() or config.db_path.is_symlink():
        raise DataDirError(
            f"{config.db_path} already exists; init never overwrites a database "
            "(move it away first to start over)"
        )

    created: list[Path] = []
    kept: list[Path] = []
    if not directory.exists():
        directory.mkdir(parents=True, mode=DIR_MODE)
        directory.chmod(DIR_MODE)
        created.append(directory)

    if config.secret_key_path.exists():
        kept.append(config.secret_key_path)
    else:
        _new_file(config.secret_key_path, secrets.token_bytes(SECRET_KEY_BYTES))
        created.append(config.secret_key_path)
    if config.toml_path.exists():
        kept.append(config.toml_path)
    else:
        _new_file(config.toml_path, DEFAULT_TOML.encode("utf-8"))
        created.append(config.toml_path)

    for path in (config.backups_dir, config.imports_dir):
        if path.exists():
            kept.append(path)
        else:
            _new_dir(path)
            created.append(path)

    _new_file(config.db_path, b"")
    try:
        conn = connect(config.db_path)
        try:
            create_schema(conn, now)
        finally:
            conn.close()
    except BaseException:
        _remove_db_files(config.db_path)
        raise
    created.append(config.db_path)
    return InitReport(created=tuple(created), kept=tuple(kept))


# --- startup checks ---------------------------------------------------------------


def _uid_gid() -> tuple[int, int]:
    return os.getuid(), os.getgid()


def _check_writable(directory: Path) -> None:
    # Random name: a probe left by a crashed process must not look like EEXIST.
    probe = directory / f".miquiz-write-probe-{secrets.token_hex(8)}"
    try:
        _new_file(probe, b"probe")
    except OSError as exc:
        uid, gid = _uid_gid()
        raise StartupError(
            f"data directory {directory} is not writable by UID {uid} (GID {gid}): "
            f"{exc.strerror}. Give that user write access, e.g. "
            f"`chown -R {uid}:{gid} {directory}`; {_OWNERSHIP_HINT}"
        ) from exc
    probe.unlink()


def check_startup(config: Config) -> None:
    """Raise ``StartupError`` with one clear message if the server must not start."""
    directory = config.data_dir
    init_hint = f"initialise it with: miquiz-admin init --data-dir {directory}"
    if not directory.exists():
        raise StartupError(f"data directory {directory} does not exist; {init_hint}")
    if not directory.is_dir():
        raise StartupError(f"data directory {directory} is not a directory")
    _check_writable(directory)

    db_path = config.db_path
    if not db_path.exists():
        raise StartupError(f"no database at {db_path}; {init_hint}")
    if not os.access(db_path, os.R_OK | os.W_OK):
        uid, _ = _uid_gid()
        raise StartupError(f"{db_path} is not writable by UID {uid}; {_OWNERSHIP_HINT}")

    secret = config.secret_key_path
    try:
        size = len(secret.read_bytes())
    except FileNotFoundError:
        raise StartupError(
            f"{secret} is missing; restore it from a backup, or run "
            f"miquiz-admin init --data-dir {directory} on a new data directory"
        ) from None
    except OSError as exc:
        raise StartupError(f"cannot read {secret}: {exc.strerror}") from exc
    if size != SECRET_KEY_BYTES:
        raise StartupError(
            f"{secret} must hold {SECRET_KEY_BYTES} bytes, not {size}; "
            "restore it from a backup"
        )

    try:
        conn = connect(db_path)
        try:
            check_schema(conn)
        finally:
            conn.close()
    except SchemaError as exc:
        raise StartupError(f"{db_path}: {exc}") from exc
    except sqlite3.DatabaseError as exc:
        raise StartupError(f"{db_path} cannot be opened as a database: {exc}") from exc


# --- backup -----------------------------------------------------------------------


def backup(
    config: Config, now: datetime, *, out: Path | None = None, keep: int | None = None
) -> BackupReport:
    """Write a consistent backup directory: miquiz.db, secret.key, miquiz.toml.

    ``out`` defaults to ``backups/miquiz-<UTC timestamp>``. ``keep`` prunes
    the timestamped backups in ``backups/`` to the newest *keep*, whatever
    ``out`` is; other entries there are never touched.
    """
    if keep is not None and keep < 1:
        raise DataDirError("--keep must be at least 1")
    if not config.db_path.exists():
        raise DataDirError(f"no database at {config.db_path}; nothing to back up")
    if not config.secret_key_path.exists():
        raise DataDirError(
            f"{config.secret_key_path} is missing; a backup without it cannot "
            "verify certificates, so none was made"
        )

    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = (
        out.absolute() if out is not None else config.backups_dir / f"miquiz-{stamp}"
    )
    if target.exists():
        raise DataDirError(f"{target} already exists")
    if out is None and not config.backups_dir.exists():
        _new_dir(config.backups_dir)
    _new_dir(target)
    try:
        _new_file(target / "miquiz.db", b"")
        copy_database(config.db_path, target / "miquiz.db")
        _new_file(target / "secret.key", config.secret_key_path.read_bytes())
        if config.toml_path.exists():
            _new_file(target / "miquiz.toml", config.toml_path.read_bytes())
    except DatabaseCopyError as exc:
        shutil.rmtree(target)
        raise DataDirError(f"backup removed: {exc}") from exc
    except BaseException:
        shutil.rmtree(target)
        raise

    pruned: tuple[Path, ...] = ()
    if keep is not None and config.backups_dir.is_dir():
        found = sorted(
            (
                p
                for p in config.backups_dir.iterdir()
                if p.is_dir() and BACKUP_NAME.match(p.name)
            ),
            key=lambda p: p.name,
            reverse=True,
        )
        pruned = tuple(found[keep:])
        for path in pruned:
            shutil.rmtree(path)
    return BackupReport(path=target, pruned=pruned)


def read_secret(config: Config) -> bytes:
    """The key for signed cookies and claim codes. ``check_startup`` has already
    made sure it exists and is the right length."""
    return config.secret_key_path.read_bytes()


def init_if_missing(config: Config, now: datetime) -> InitReport | None:
    """``miquiz-srv --init-if-missing``: initialise on the first start only.

    The trigger is a missing ``miquiz.db``, not an empty directory, because a
    fresh host directory often holds ``.DS_Store`` or ``lost+found``. Returns
    None when the database already exists, and refuses (``StartupError``)
    when ``secret.key`` exists without a database: that looks like a lost or
    half-restored installation, and quietly starting empty would hide it.
    """
    if config.db_path.exists():
        return None
    directory = config.data_dir
    if directory.is_dir():
        _check_writable(directory)
    if config.secret_key_path.exists():
        raise StartupError(
            f"{directory} has a secret.key but no miquiz.db; restore miquiz.db from "
            "a backup (miquiz/docs/operations.md, Restore), or move secret.key away "
            "to start afresh"
        )
    try:
        return init_data_dir(config, now)
    except DataDirError as exc:
        raise StartupError(str(exc)) from exc
    except PermissionError as exc:
        uid, gid = _uid_gid()
        raise StartupError(
            f"cannot create {directory} as UID {uid} (GID {gid}): {exc.strerror}; "
            f"{_OWNERSHIP_HINT}"
        ) from exc
