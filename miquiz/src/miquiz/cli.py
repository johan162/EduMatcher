"""Console scripts: ``miquiz-srv`` (the server) and ``miquiz-admin``.

Exit codes: 0 success, 1 refused (startup check, init on an existing
database, a failed backup, a rejected bank import), 2 usage or configuration
error.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import uvicorn

from miquiz import __version__, accounts
from miquiz.app import create_app
from miquiz.bank import MAX_FILE_BYTES, BankRejected, import_bank
from miquiz.clock import system_clock
from miquiz.config import Config, ConfigError, load_config, resolve_data_dir
from miquiz.datadir import (
    DataDirError,
    StartupError,
    backup,
    check_startup,
    init_data_dir,
    init_if_missing,
)
from miquiz.db import connect, transaction
from miquiz.repo import users


def _error(prog: str, message: object) -> None:
    print(f"{prog}: error: {message}", file=sys.stderr)


# --- miquiz-srv -------------------------------------------------------------------


def _srv_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="miquiz-srv",
        description=(
            "Run the Market Infrastructure Quiz server. Each option overrides "
            "the matching MIQUIZ_* environment variable and miquiz.toml."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "--data-dir", help="data directory (default: $MIQUIZ_DATA_DIR or ./miquiz-data)"
    )
    parser.add_argument("--bind", help="address to listen on (default 0.0.0.0)")
    parser.add_argument("--port", type=int, help="port to listen on (default 8700)")
    parser.add_argument(
        "--cookie-secure",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="mark cookies Secure; set this behind an HTTPS proxy",
    )
    parser.add_argument(
        "--forwarded-allow-ips",
        help="proxy addresses whose X-Forwarded-* headers are trusted",
    )
    parser.add_argument(
        "--init-if-missing",
        action="store_true",
        help="initialise the data directory first if it has no miquiz.db "
        "(the container's first start)",
    )
    return parser


def srv_main(argv: Sequence[str] | None = None) -> int:
    args = _srv_parser().parse_args(argv)
    try:
        config = load_config(
            data_dir=args.data_dir,
            bind=args.bind,
            port=args.port,
            cookie_secure=args.cookie_secure,
            forwarded_allow_ips=args.forwarded_allow_ips,
        )
    except ConfigError as exc:
        _error("miquiz-srv", exc)
        return 2
    try:
        if args.init_if_missing and init_if_missing(config, system_clock()):
            print(f"miquiz-srv: initialised {config.data_dir}", file=sys.stderr)
        check_startup(config)
    except StartupError as exc:
        _error("miquiz-srv", exc)
        return 1
    uvicorn.run(
        create_app(config),
        host=config.bind,
        port=config.port,
        workers=1,  # one process: the sweeper must never run twice (design §3)
        proxy_headers=True,
        forwarded_allow_ips=config.forwarded_allow_ips,
        server_header=False,
    )
    return 0


# --- miquiz-admin -----------------------------------------------------------------


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _admin_config(args: argparse.Namespace) -> Config:
    return Config(data_dir=resolve_data_dir(args.data_dir, os.environ))


def _cmd_init(args: argparse.Namespace) -> int:
    report = init_data_dir(_admin_config(args), system_clock())
    for path in report.created:
        print(f"created  {path}")
    for path in report.kept:
        print(f"kept     {path}")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    report = backup(_admin_config(args), system_clock(), out=args.out, keep=args.keep)
    print(f"backup   {report.path}")
    for path in report.pruned:
        print(f"removed  {path}")
    return 0


def _read_upload(path: Path) -> bytes:
    """Read at most one byte past the limit, so validation reports a big file
    without the whole of it ever being read into memory."""
    with path.open("rb") as handle:
        return handle.read(MAX_FILE_BYTES + 1)


def _cmd_import_bank(args: argparse.Namespace) -> int:
    config = _admin_config(args)
    try:
        check_startup(config)
    except StartupError as exc:
        _error("miquiz-admin", exc)
        return 1
    questions, answers = _read_upload(args.questions), _read_upload(args.answers)
    conn = connect(config.db_path)
    try:
        result = import_bank(
            conn,
            questions,
            answers,
            now=system_clock(),
            uploaded_by=None,
            activate=args.activate,
        )
    except BankRejected as exc:
        for error in exc.errors:
            _error("miquiz-admin", error)
        return 1
    finally:
        conn.close()
    version = f"bank version {result.version_id}"
    if result.created:
        book = f"book {result.book_version}, {result.n_questions} questions"
        print(f"imported  {version} ({book})")
    else:
        print(f"present   {version} (already imported)")
    if result.activated:
        print(f"activated {version}")
    elif args.activate:
        print(f"active    {version} (already active)")
    return 0


class _Refused(Exception):
    """A command refused its input; the message is printed as the error."""


def _read_password(args: argparse.Namespace) -> str:
    """One line from stdin with --password-stdin, else two prompts without echo.

    There is deliberately no option that takes the password itself: it would
    end up in the shell history and in the process list.
    """
    if args.password_stdin:
        return sys.stdin.readline().removesuffix("\n").removesuffix("\r")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        raise _Refused("the passwords do not match")
    return first


def _started(args: argparse.Namespace) -> Config:
    config = _admin_config(args)
    try:
        check_startup(config)
    except StartupError as exc:
        raise _Refused(exc) from exc
    return config


def _cmd_create_admin(args: argparse.Namespace) -> int:
    config = _started(args)
    password = _read_password(args)
    conn = connect(config.db_path)
    try:
        with transaction(conn):
            user_id = accounts.create_admin(
                conn,
                email=args.email,
                name=args.name,
                password=password,
                actor_id=None,
                now=system_clock(),
            )
            email = users.get_by_id(conn, user_id)
    except ValueError as exc:  # bad e-mail, password policy, duplicate
        raise _Refused(exc) from exc
    finally:
        conn.close()
    assert email is not None
    print(f"created admin {email.email}")
    return 0


def _cmd_reset_password(args: argparse.Namespace) -> int:
    config = _started(args)
    password = _read_password(args)
    conn = connect(config.db_path)
    try:
        user = users.get_by_email(conn, args.email)
        if user is None:
            raise _Refused(f"no user with e-mail {args.email.strip()}")
        with transaction(conn):
            accounts.reset_password(
                conn, user.id, actor_id=None, now=system_clock(), password=password
            )
    except ValueError as exc:  # password policy
        raise _Refused(exc) from exc
    finally:
        conn.close()
    print(f"password reset for {user.email}; it must be changed at the next sign-in")
    return 0


def _admin_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="miquiz-admin",
        description="Administer a Market Infrastructure Quiz data directory.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--data-dir", help="data directory (default: $MIQUIZ_DATA_DIR or ./miquiz-data)"
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p_init = sub.add_parser(
        "init",
        parents=[common],
        help="create the data directory layout and an empty database",
        description=(
            "Create miquiz.db, secret.key, a commented miquiz.toml, backups/ and "
            "imports/. Never overwrites a database; keeps an existing secret.key "
            "and miquiz.toml."
        ),
    )
    p_init.set_defaults(handler=_cmd_init)

    p_backup = sub.add_parser(
        "backup",
        parents=[common],
        help="back up the database, secret.key and miquiz.toml (safe while running)",
        description=(
            "Write a backup directory with a consistent copy of miquiz.db (SQLite "
            "online backup, integrity-checked), secret.key and miquiz.toml."
        ),
    )
    p_backup.add_argument(
        "out",
        nargs="?",
        type=Path,
        help="backup directory to create (default: backups/miquiz-<UTC timestamp>)",
    )
    p_backup.add_argument(
        "--keep",
        type=_positive_int,
        metavar="N",
        help="afterwards, keep only the newest N timestamped backups in backups/",
    )
    p_backup.set_defaults(handler=_cmd_backup)

    p_import = sub.add_parser(
        "import-bank",
        parents=[common],
        help="validate and store a question bank (questions.json + answers.json)",
        description=(
            "Validate both files (size, schemas, cross-checks) and store them as a "
            "new bank version. An identical pair already stored is reported and "
            "not stored again. Nothing is written if any check fails."
        ),
    )
    p_import.add_argument("questions", type=Path, help="questions.json")
    p_import.add_argument("answers", type=Path, help="answers.json (decrypted)")
    p_import.add_argument(
        "--activate",
        action="store_true",
        help="make this version the one new attempts draw from",
    )
    p_import.set_defaults(handler=_cmd_import_bank)

    stdin_help = "read the password as one line from standard input (for scripts)"
    p_create = sub.add_parser(
        "create-admin",
        parents=[common],
        help="create an admin account (prompts for the password)",
        description="Create an active admin account. The first admin is made this way.",
    )
    p_create.add_argument("--email", required=True, help="the admin's e-mail (login)")
    p_create.add_argument("--name", required=True, help="the admin's display name")
    p_create.add_argument("--password-stdin", action="store_true", help=stdin_help)
    p_create.set_defaults(handler=_cmd_create_admin)

    p_reset = sub.add_parser(
        "reset-password",
        parents=[common],
        help="set a new password that must be changed at the next sign-in",
        description=(
            "Last-resort password reset for any account. Ends all of the account's "
            "sessions and clears its login lockouts."
        ),
    )
    p_reset.add_argument("email", help="e-mail of the account")
    p_reset.add_argument("--password-stdin", action="store_true", help=stdin_help)
    p_reset.set_defaults(handler=_cmd_reset_password)
    return parser


def admin_main(argv: Sequence[str] | None = None) -> int:
    parser = _admin_parser()
    args = parser.parse_args(argv)
    handler: Callable[[argparse.Namespace], int] | None = getattr(args, "handler", None)
    if handler is None:
        parser.print_usage(sys.stderr)
        _error("miquiz-admin", "no command given")
        return 2
    try:
        return handler(args)
    except _Refused as exc:
        _error("miquiz-admin", exc)
        return 1
    except DataDirError as exc:
        _error("miquiz-admin", exc)
        return 1
    except OSError as exc:  # permission denied, disk full, ...
        where = f"{exc.filename}: " if exc.filename else ""
        _error("miquiz-admin", f"{where}{exc.strerror or exc}")
        return 1
    except sqlite3.Error as exc:
        _error("miquiz-admin", f"database error: {exc}")
        return 1
