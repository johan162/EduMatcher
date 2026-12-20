"""Whether a student may start an attempt now (design §6.4), and its deadline.

``check`` is evaluated for the dashboard and again inside the *start*
transaction, so it must be cheap and pure: the caller loads the account, the
resolved profile, the student's attempts and grants, and the assignment
window, and passes them in with ``now``.

Counting scope (decided, Q14): attempts used, grants, "passed already" and
the cooldown are per (student, profile) and per kind. The practice minimum
counts attempts on the real profile's prerequisite practice profile (D32),
whatever the student's current practice assignment. Void attempts never
count. ``check`` reports every failing row, in the order of the §6.4 table,
so the dashboard can explain all of them at once.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal

from miquiz.profiles import Kind, Profile

AccountStatus = Literal["unclaimed", "pending", "active", "disabled"]
AttemptStatus = Literal["in_progress", "submitted", "void"]


@dataclass(frozen=True)
class Account:
    status: AccountStatus
    must_change_password: bool = False


@dataclass(frozen=True)
class AttemptRecord:
    """One of the student's attempts, any kind and profile. ``passed`` is
    None until the attempt is graded."""

    id: int
    kind: Kind
    profile_id: int
    status: AttemptStatus
    started_at: datetime
    submitted_at: datetime | None = None
    passed: bool | None = None


@dataclass(frozen=True)
class Grant:
    """Extra attempts for one student on one profile and kind (§9 ``grant_``)."""

    profile_id: int
    kind: Kind
    extra: int


@dataclass(frozen=True)
class Window:
    """The exam window of the assignment that resolved the profile. The window
    is open for ``opens_at <= now < closes_at``; a missing bound is open."""

    opens_at: datetime | None = None
    closes_at: datetime | None = None


@dataclass(frozen=True)
class ProfileRef:
    """A resolved profile with its database id (the model itself has none)."""

    id: int
    profile: Profile


class Reason(StrEnum):
    """Why a start is blocked, in the order of the §6.4 table."""

    ACCOUNT_INACTIVE = "account_inactive"
    PASSWORD_CHANGE_PENDING = "password_change_pending"
    NO_PROFILE = "no_profile"
    BANK_UNSATISFIED = "bank_unsatisfied"
    OPEN_ATTEMPT = "open_attempt"
    LIMIT_REACHED = "limit_reached"
    ALREADY_PASSED = "already_passed"
    COOLDOWN = "cooldown"
    WINDOW_NOT_OPEN = "window_not_open"
    WINDOW_CLOSED = "window_closed"
    PRACTICE_MINIMUM = "practice_minimum"
    PRACTICE_PASS_REQUIRED = "practice_pass_required"


@dataclass(frozen=True)
class Block:
    """One failing row, with the data the dashboard needs to explain it.

    - ``until``: when it lifts by itself (``COOLDOWN``, ``WINDOW_NOT_OPEN``).
    - ``count``/``limit``: "2 of 3 attempts used" (``LIMIT_REACHED``) and
      "1 of 2 practice exams done" (``PRACTICE_MINIMUM``).
    - ``attempt_id``/``attempt_kind``: the open attempt (``OPEN_ATTEMPT``).
    """

    reason: Reason
    until: datetime | None = None
    count: int | None = None
    limit: int | None = None
    attempt_id: int | None = None
    attempt_kind: Kind | None = None

    @property
    def remaining(self) -> int | None:
        """``limit − count`` where both are set ("1 more practice exam")."""
        if self.count is None or self.limit is None:
            return None
        return self.limit - self.count


@dataclass(frozen=True)
class Allowed:
    """The student may start an attempt of the asked kind now."""


@dataclass(frozen=True)
class Blocked:
    """Every failing row, in table order.

    ``submit_practice_and_start`` is true exactly when a real attempt was
    asked for and the only block is an open *practice* attempt, so the start
    page can offer *Submit practice and start the real exam* (§6.6, Q11).
    """

    blocks: tuple[Block, ...]
    submit_practice_and_start: bool = False

    @property
    def reasons(self) -> tuple[Reason, ...]:
        return tuple(b.reason for b in self.blocks)


def _counts(a: AttemptRecord, kind: Kind, profile_id: int) -> bool:
    return a.kind == kind and a.profile_id == profile_id and a.status != "void"


def check(
    kind: Kind,
    now: datetime,
    *,
    account: Account,
    profile: ProfileRef | None,
    bank_satisfies: bool,
    attempts: Iterable[AttemptRecord],
    grants: Iterable[Grant] = (),
    window: Window | None = None,
) -> Allowed | Blocked:
    """Evaluate every row of §6.4 for starting an attempt of ``kind``.

    ``profile`` is the resolved profile (None if nothing resolves) and
    ``bank_satisfies`` whether the active bank can draw it. ``attempts`` are
    all of the student's attempts, void ones included; ``grants`` all of the
    student's grants; ``window`` the resolving assignment's window (used for
    real exams only). Without a profile, only the account and open-attempt
    rows can be checked.
    """
    if profile is not None and profile.profile.kind != kind:
        raise ValueError(f"asked for {kind}, got a {profile.profile.kind} profile")
    history = tuple(attempts)
    blocks: list[Block] = []

    # Account active, password not pending a change.
    if account.status != "active":
        blocks.append(Block(Reason.ACCOUNT_INACTIVE))
    if account.must_change_password:
        blocks.append(Block(Reason.PASSWORD_CHANGE_PENDING))

    # A resolved profile that the active bank satisfies.
    if profile is None:
        blocks.append(Block(Reason.NO_PROFILE))
    elif not bank_satisfies:
        blocks.append(Block(Reason.BANK_UNSATISFIED))

    # No attempt of any kind in progress (D28).
    for a in sorted(history, key=lambda a: a.id):
        if a.status == "in_progress":
            blocks.append(
                Block(Reason.OPEN_ATTEMPT, attempt_id=a.id, attempt_kind=a.kind)
            )

    if profile is not None:
        blocks += _profile_rows(kind, now, profile, history, tuple(grants))
    if profile is not None and kind == "real" and window is not None:
        if window.opens_at is not None and now < window.opens_at:
            blocks.append(Block(Reason.WINDOW_NOT_OPEN, until=window.opens_at))
        elif window.closes_at is not None and now >= window.closes_at:
            blocks.append(Block(Reason.WINDOW_CLOSED))
    if profile is not None and kind == "real":
        blocks += _practice_minimum(profile.profile, history)

    if not blocks:
        return Allowed()
    only_open_practice = (
        kind == "real"
        and len(blocks) == 1
        and blocks[0].reason is Reason.OPEN_ATTEMPT
        and blocks[0].attempt_kind == "practice"
    )
    return Blocked(tuple(blocks), submit_practice_and_start=only_open_practice)


def _profile_rows(
    kind: Kind,
    now: datetime,
    ref: ProfileRef,
    attempts: tuple[AttemptRecord, ...],
    grants: tuple[Grant, ...],
) -> list[Block]:
    """Limit, passed already and cooldown: all per (student, profile, kind)."""
    p = ref.profile
    mine = [a for a in attempts if _counts(a, kind, ref.id)]
    extra = sum(g.extra for g in grants if g.kind == kind and g.profile_id == ref.id)
    blocks: list[Block] = []

    limit = (p.practice_limit if kind == "practice" else 1 + p.max_retries) or None
    if limit is not None:
        allowed = limit + extra
        if len(mine) >= allowed:
            blocks.append(Block(Reason.LIMIT_REACHED, count=len(mine), limit=allowed))
    if kind == "practice":
        return blocks

    if p.lock_after_pass and any(a.passed for a in mine if a.status == "submitted"):
        blocks.append(Block(Reason.ALREADY_PASSED))
    submitted = [a.submitted_at for a in mine if a.submitted_at is not None]
    if p.cooldown_hours > 0 and submitted:
        until = max(submitted) + timedelta(hours=p.cooldown_hours)
        if now < until:
            blocks.append(Block(Reason.COOLDOWN, until=until))
    return blocks


def _practice_minimum(p: Profile, attempts: tuple[AttemptRecord, ...]) -> list[Block]:
    """Submitted, non-void attempts on the prerequisite practice profile."""
    prerequisite = p.prerequisite_practice_profile_id
    if prerequisite is None:
        return []
    done = [
        a
        for a in attempts
        if _counts(a, "practice", prerequisite) and a.status == "submitted"
    ]
    blocks: list[Block] = []
    if len(done) < p.min_practice_attempts:
        blocks.append(
            Block(
                Reason.PRACTICE_MINIMUM, count=len(done), limit=p.min_practice_attempts
            )
        )
    if p.require_practice_pass and not any(a.passed for a in done):
        blocks.append(Block(Reason.PRACTICE_PASS_REQUIRED))
    return blocks


def deadline(
    started_at: datetime, time_limit_minutes: int | None, closes_at: datetime | None
) -> datetime | None:
    """``min(started_at + limit, closes_at)`` (D29); a missing limit or window
    drops out, and with neither the attempt has no deadline."""
    candidates: list[datetime] = []
    if time_limit_minutes is not None:
        candidates.append(started_at + timedelta(minutes=time_limit_minutes))
    if closes_at is not None:
        candidates.append(closes_at)
    return min(candidates) if candidates else None
