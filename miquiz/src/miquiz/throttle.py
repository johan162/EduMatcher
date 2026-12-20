"""Login throttling (design §5.4).

Failures are counted in a sliding 15-minute window, three ways:

- per (e-mail, client IP): from 5 failures a delay of 1 s per failure over
  4, up to 5 s; from 10 the pair is blocked until the window has fewer
  than 10 again;
- per e-mail across all IPs: from 20 failures a delay, never a block;
- per IP across all e-mails: from 50 failures a delay, never a block.

Only the pair can block, so a student cannot lock a classmate out from
their own computer, and a class behind one address (a proxy, rootless
Podman) is slowed but never shut out. Unknown e-mails count like known
ones, so the throttle reveals nothing about which accounts exist.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import NamedTuple

from miquiz.db import Connection, from_db_time, to_db_time

WINDOW = timedelta(minutes=15)
PAIR_DELAY_FROM = 5
PAIR_BLOCK_AT = 10
MAX_DELAY = 5.0
EMAIL_DELAY_FROM = 20
EMAIL_DELAY = 3.0
IP_DELAY_FROM = 50
IP_DELAY = 2.0


class Decision(NamedTuple):
    delay: float  # seconds to wait before checking the password
    blocked_until: datetime | None  # refuse without checking until then


def _key(email: str) -> str:
    return email.strip().lower()


def record_failure(conn: Connection, email: str, ip: str, now: datetime) -> None:
    conn.execute(
        "INSERT INTO login_failure (email, ip, at) VALUES (?, ?, ?)",
        (_key(email), ip, to_db_time(now)),
    )


def assess(conn: Connection, email: str, ip: str, now: datetime) -> Decision:
    since = to_db_time(now - WINDOW)
    key = _key(email)
    pair = [
        from_db_time(r[0])
        for r in conn.execute(
            "SELECT at FROM login_failure WHERE email = ? AND ip = ? AND at > ?"
            " ORDER BY at DESC",
            (key, ip, since),
        )
    ]
    if len(pair) >= PAIR_BLOCK_AT:
        # Blocked until the oldest of the last PAIR_BLOCK_AT failures leaves.
        return Decision(0.0, pair[PAIR_BLOCK_AT - 1] + WINDOW)
    by_email = conn.execute(
        "SELECT count(*) FROM login_failure WHERE email = ? AND at > ?", (key, since)
    ).fetchone()[0]
    by_ip = conn.execute(
        "SELECT count(*) FROM login_failure WHERE ip = ? AND at > ?", (ip, since)
    ).fetchone()[0]
    delay = 0.0
    if len(pair) >= PAIR_DELAY_FROM:
        delay = min(MAX_DELAY, float(len(pair) - PAIR_DELAY_FROM + 1))
    if by_email >= EMAIL_DELAY_FROM:
        delay = max(delay, EMAIL_DELAY)
    if by_ip >= IP_DELAY_FROM:
        delay = max(delay, IP_DELAY)
    return Decision(delay, None)


def recent_failures(conn: Connection, email: str, now: datetime) -> int:
    """Failed sign-ins for an account in the window, from anywhere (admin view)."""
    row = conn.execute(
        "SELECT count(*) FROM login_failure WHERE email = ? AND at > ?",
        (_key(email), to_db_time(now - WINDOW)),
    ).fetchone()
    return int(row[0])


def clear_pair(conn: Connection, email: str, ip: str) -> None:
    """After a successful login: that computer starts afresh for that account."""
    conn.execute(
        "DELETE FROM login_failure WHERE email = ? AND ip = ?", (_key(email), ip)
    )


def clear_email(conn: Connection, email: str) -> None:
    """Lift every lockout of an account (admin action, password reset)."""
    conn.execute("DELETE FROM login_failure WHERE email = ?", (_key(email),))
