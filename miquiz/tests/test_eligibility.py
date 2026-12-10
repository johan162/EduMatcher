"""Eligibility, one test per row of design §6.4, and the deadline (D29)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from miquiz.eligibility import (
    Account,
    Allowed,
    AttemptRecord,
    Block,
    Blocked,
    Grant,
    ProfileRef,
    Reason,
    Window,
    check,
    deadline,
)
from miquiz.profiles import Kind, Profile

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
ACTIVE = Account("active")

PRACTICE_ID = 1  # the prerequisite practice profile
OTHER_PRACTICE_ID = 2
REAL_ID = 10
OTHER_REAL_ID = 11


def hours(h: float) -> datetime:
    return NOW + timedelta(hours=h)


def practice_ref(pid: int = PRACTICE_ID, **kw: Any) -> ProfileRef:
    return ProfileRef(
        pid, Profile.model_validate({"name": "P", "kind": "practice", **kw})
    )


def real_ref(pid: int = REAL_ID, **kw: Any) -> ProfileRef:
    return ProfileRef(pid, Profile.model_validate({"name": "R", "kind": "real", **kw}))


_ids = iter(range(1000, 100000))


def attempt(
    kind: Kind,
    profile_id: int,
    status: str = "submitted",
    *,
    passed: bool | None = False,
    submitted: float = -48,
) -> AttemptRecord:
    return AttemptRecord(
        id=next(_ids),
        kind=kind,
        profile_id=profile_id,
        status=status,  # type: ignore[arg-type]
        started_at=hours(submitted - 1),
        submitted_at=None if status == "in_progress" else hours(submitted),
        passed=None if status == "in_progress" else passed,
    )


def run(
    kind: Kind,
    ref: ProfileRef | None,
    attempts: Sequence[AttemptRecord] = (),
    *,
    account: Account = ACTIVE,
    bank_satisfies: bool = True,
    grants: Sequence[Grant] = (),
    window: Window | None = None,
    now: datetime = NOW,
) -> Allowed | Blocked:
    return check(
        kind,
        now,
        account=account,
        profile=ref,
        bank_satisfies=bank_satisfies,
        attempts=attempts,
        grants=grants,
        window=window,
    )


def reasons(result: Allowed | Blocked) -> list[Reason]:
    return list(result.reasons) if isinstance(result, Blocked) else []


# --- row 1: account ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("account", "expected"),
    [
        (Account("active"), []),
        (Account("pending"), [Reason.ACCOUNT_INACTIVE]),
        (Account("disabled"), [Reason.ACCOUNT_INACTIVE]),
        (Account("unclaimed"), [Reason.ACCOUNT_INACTIVE]),
        (
            Account("active", must_change_password=True),
            [Reason.PASSWORD_CHANGE_PENDING],
        ),
        (
            Account("disabled", must_change_password=True),
            [Reason.ACCOUNT_INACTIVE, Reason.PASSWORD_CHANGE_PENDING],
        ),
    ],
)
@pytest.mark.parametrize("kind", ["practice", "real"])
def test_account_row(account: Account, expected: list[Reason], kind: Kind) -> None:
    ref = practice_ref() if kind == "practice" else real_ref()
    assert reasons(run(kind, ref, account=account)) == expected


# --- row 2: profile and bank ------------------------------------------------------------


@pytest.mark.parametrize("kind", ["practice", "real"])
def test_no_resolved_profile(kind: Kind) -> None:
    assert reasons(run(kind, None)) == [Reason.NO_PROFILE]


@pytest.mark.parametrize("kind", ["practice", "real"])
def test_bank_does_not_satisfy_the_profile(kind: Kind) -> None:
    ref = practice_ref() if kind == "practice" else real_ref()
    assert reasons(run(kind, ref, bank_satisfies=False)) == [Reason.BANK_UNSATISFIED]


def test_a_profile_of_the_wrong_kind_is_a_programming_error() -> None:
    with pytest.raises(ValueError):
        run("real", practice_ref())


# --- row 3: no open attempt of any kind (D28) --------------------------------------------

OPEN_CASES = [
    # asked, open attempt (kind, profile), flag
    ("practice", ("practice", PRACTICE_ID), False),
    ("practice", ("real", REAL_ID), False),
    ("real", ("real", REAL_ID), False),
    ("real", ("practice", PRACTICE_ID), True),
    ("real", ("practice", OTHER_PRACTICE_ID), True),
    ("real", ("real", OTHER_REAL_ID), False),
]


@pytest.mark.parametrize(("kind", "open_", "flag"), OPEN_CASES)
def test_open_attempt_row(kind: Kind, open_: tuple[Kind, int], flag: bool) -> None:
    # A retry is allowed, so an open real attempt on this profile is not also
    # the last one allowed (an open attempt counts as used).
    ref = practice_ref() if kind == "practice" else real_ref(max_retries=1)
    a = attempt(open_[0], open_[1], "in_progress")
    result = run(kind, ref, [a])
    assert isinstance(result, Blocked)
    assert result.blocks == (
        Block(Reason.OPEN_ATTEMPT, attempt_id=a.id, attempt_kind=open_[0]),
    )
    assert result.submit_practice_and_start is flag


def test_open_practice_flag_is_off_when_another_reason_also_blocks() -> None:
    a = attempt("practice", PRACTICE_ID, "in_progress")
    used = attempt("real", REAL_ID)
    result = run("real", real_ref(), [a, used])
    assert reasons(result) == [Reason.OPEN_ATTEMPT, Reason.LIMIT_REACHED]
    assert isinstance(result, Blocked) and not result.submit_practice_and_start


def test_an_open_attempt_counts_as_used() -> None:
    a = attempt("real", REAL_ID, "in_progress")
    assert reasons(run("real", real_ref(), [a])) == [
        Reason.OPEN_ATTEMPT,
        Reason.LIMIT_REACHED,
    ]


def test_open_practice_flag_is_off_for_a_practice_request() -> None:
    a = attempt("practice", OTHER_PRACTICE_ID, "in_progress")
    result = run("practice", practice_ref(), [a])
    assert isinstance(result, Blocked) and not result.submit_practice_and_start


# --- row 4: attempts used < limit + grants ------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "used", "extra", "blocked"),
    [
        (0, 50, 0, False),  # 0 = unlimited
        (3, 2, 0, False),
        (3, 3, 0, True),
        (3, 3, 1, False),
        (3, 4, 1, True),
    ],
)
def test_practice_limit(limit: int, used: int, extra: int, blocked: bool) -> None:
    attempts = [attempt("practice", PRACTICE_ID) for _ in range(used)]
    grants = [Grant(PRACTICE_ID, "practice", extra)] if extra else []
    result = run(
        "practice", practice_ref(practice_limit=limit), attempts, grants=grants
    )
    if blocked:
        assert isinstance(result, Blocked)
        assert result.blocks == (
            Block(Reason.LIMIT_REACHED, count=used, limit=limit + extra),
        )
    else:
        assert result == Allowed()


@pytest.mark.parametrize(
    ("retries", "used", "extra", "blocked"),
    [
        (0, 0, 0, False),
        (0, 1, 0, True),
        (2, 2, 0, False),
        (2, 3, 0, True),
        (0, 1, 2, False),
    ],
)
def test_real_limit(retries: int, used: int, extra: int, blocked: bool) -> None:
    attempts = [attempt("real", REAL_ID) for _ in range(used)]
    grants = [Grant(REAL_ID, "real", extra)] if extra else []
    result = run("real", real_ref(max_retries=retries), attempts, grants=grants)
    if blocked:
        assert isinstance(result, Blocked)
        assert result.blocks == (
            Block(Reason.LIMIT_REACHED, count=used, limit=1 + retries + extra),
        )
    else:
        assert result == Allowed()


def test_limit_counts_only_this_profile_and_kind_and_not_void() -> None:
    attempts = [
        attempt("real", REAL_ID, "void"),
        attempt("real", REAL_ID, "void"),
        attempt("real", OTHER_REAL_ID),
        attempt("practice", REAL_ID),  # a practice attempt with a clashing id
    ]
    assert run("real", real_ref(), attempts) == Allowed()


def test_grants_count_only_on_their_own_profile_and_kind() -> None:
    attempts = [attempt("real", REAL_ID)]
    grants = [
        Grant(OTHER_REAL_ID, "real", 5),
        Grant(REAL_ID, "practice", 5),
    ]
    assert reasons(run("real", real_ref(), attempts, grants=grants)) == [
        Reason.LIMIT_REACHED
    ]
    grants.append(Grant(REAL_ID, "real", 1))
    assert run("real", real_ref(), attempts, grants=grants) == Allowed()


def test_moving_to_another_real_profile_starts_afresh() -> None:
    old = [attempt("real", OTHER_REAL_ID, passed=True, submitted=-0.5)]
    ref = real_ref(cooldown_hours=24)
    assert run("real", ref, old) == Allowed()


# --- row 5: not passed already -------------------------------------------------------------


@pytest.mark.parametrize(
    ("lock", "status", "passed", "blocked"),
    [
        (True, "submitted", True, True),
        (True, "submitted", False, False),
        (True, "void", True, False),  # voiding a pass removes it
        (False, "submitted", True, False),
    ],
)
def test_lock_after_pass(lock: bool, status: str, passed: bool, blocked: bool) -> None:
    ref = real_ref(max_retries=3, lock_after_pass=lock)
    attempts = [attempt("real", REAL_ID, status, passed=passed)]
    expected = [Reason.ALREADY_PASSED] if blocked else []
    assert reasons(run("real", ref, attempts)) == expected


def test_a_pass_on_another_real_profile_does_not_lock() -> None:
    attempts = [attempt("real", OTHER_REAL_ID, passed=True)]
    assert run("real", real_ref(), attempts) == Allowed()


def test_practice_passes_never_lock_practice() -> None:
    attempts = [attempt("practice", PRACTICE_ID, passed=True)]
    assert run("practice", practice_ref(), attempts) == Allowed()


# --- row 6: cooldown ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cooldown", "submitted", "blocked"),
    [
        (24, -23, True),
        (24, -24, False),  # exactly elapsed
        (24, -25, False),
        (0.5, -0.25, True),
        (0, -0.01, False),
    ],
)
def test_cooldown(cooldown: float, submitted: float, blocked: bool) -> None:
    ref = real_ref(max_retries=1, cooldown_hours=cooldown)
    attempts = [attempt("real", REAL_ID, submitted=submitted)]
    result = run("real", ref, attempts)
    if blocked:
        assert isinstance(result, Blocked)
        assert result.blocks == (
            Block(Reason.COOLDOWN, until=hours(submitted + cooldown)),
        )
    else:
        assert result == Allowed()


def test_cooldown_runs_from_the_latest_non_void_submission() -> None:
    ref = real_ref(max_retries=5, cooldown_hours=24)
    attempts = [
        attempt("real", REAL_ID, submitted=-30),
        attempt("real", REAL_ID, submitted=-20),
        attempt("real", REAL_ID, "void", submitted=-1),
        attempt("real", OTHER_REAL_ID, submitted=-1),
        attempt("practice", PRACTICE_ID, submitted=-1),
    ]
    result = run("real", ref, attempts)
    assert isinstance(result, Blocked)
    assert result.blocks == (Block(Reason.COOLDOWN, until=hours(4)),)


# --- row 7: window ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        (None, []),
        (Window(), []),
        (Window(hours(-1), hours(1)), []),
        (Window(NOW, hours(1)), []),  # opens_at is inside
        (Window(hours(1), hours(2)), [Block(Reason.WINDOW_NOT_OPEN, until=hours(1))]),
        (Window(hours(-2), NOW), [Block(Reason.WINDOW_CLOSED)]),  # closes_at is outside
        (Window(None, hours(-1)), [Block(Reason.WINDOW_CLOSED)]),
        (Window(hours(3), None), [Block(Reason.WINDOW_NOT_OPEN, until=hours(3))]),
    ],
)
def test_window(window: Window | None, expected: list[Block]) -> None:
    result = run("real", real_ref(), window=window)
    if expected:
        assert isinstance(result, Blocked) and list(result.blocks) == expected
    else:
        assert result == Allowed()


def test_window_does_not_apply_to_practice() -> None:
    window = Window(hours(1), hours(2))
    assert run("practice", practice_ref(), window=window) == Allowed()


# --- row 8: practice minimum on the prerequisite profile (D23, D32) ----------------------


def gated(**kw: Any) -> ProfileRef:
    return real_ref(prerequisite_practice_profile_id=PRACTICE_ID, **kw)


@pytest.mark.parametrize(
    ("minimum", "done", "blocked"),
    [(2, 1, True), (2, 2, False), (1, 0, True), (0, 0, False)],
)
def test_practice_minimum(minimum: int, done: int, blocked: bool) -> None:
    attempts = [attempt("practice", PRACTICE_ID) for _ in range(done)]
    result = run("real", gated(min_practice_attempts=minimum), attempts)
    if blocked:
        assert isinstance(result, Blocked)
        assert result.blocks == (
            Block(Reason.PRACTICE_MINIMUM, count=done, limit=minimum),
        )
    else:
        assert result == Allowed()


def test_practice_minimum_counts_only_submitted_non_void_on_the_prerequisite() -> None:
    attempts = [
        attempt("practice", PRACTICE_ID, "void"),
        attempt("practice", OTHER_PRACTICE_ID),  # e.g. a new practice assignment
        attempt("real", PRACTICE_ID),  # a real attempt with a clashing id
    ]
    result = run("real", gated(min_practice_attempts=1), attempts)
    assert isinstance(result, Blocked)
    assert result.blocks == (Block(Reason.PRACTICE_MINIMUM, count=0, limit=1),)
    attempts.append(attempt("practice", PRACTICE_ID))
    assert run("real", gated(min_practice_attempts=1), attempts) == Allowed()


@pytest.mark.parametrize(
    ("attempts", "blocked"),
    [
        ([], True),
        ([("submitted", False)], True),
        ([("void", True)], True),
        ([("submitted", False), ("submitted", True)], False),
    ],
)
def test_practice_pass_required(
    attempts: list[tuple[str, bool]], blocked: bool
) -> None:
    records = [attempt("practice", PRACTICE_ID, s, passed=p) for s, p in attempts]
    result = run("real", gated(require_practice_pass=True), records)
    assert reasons(result) == ([Reason.PRACTICE_PASS_REQUIRED] if blocked else [])


def test_count_and_pass_both_reported() -> None:
    result = run("real", gated(min_practice_attempts=2, require_practice_pass=True))
    assert reasons(result) == [Reason.PRACTICE_MINIMUM, Reason.PRACTICE_PASS_REQUIRED]


def test_a_practice_pass_on_another_profile_does_not_count() -> None:
    records = [attempt("practice", OTHER_PRACTICE_ID, passed=True)]
    result = run("real", gated(require_practice_pass=True), records)
    assert reasons(result) == [Reason.PRACTICE_PASS_REQUIRED]


# --- every failing row, in table order ------------------------------------------------


def test_all_reasons_are_reported_in_table_order() -> None:
    ref = gated(cooldown_hours=24, min_practice_attempts=1, require_practice_pass=True)
    attempts = [
        attempt("real", REAL_ID, passed=True, submitted=-1),
        attempt("practice", OTHER_PRACTICE_ID, "in_progress"),
    ]
    result = run(
        "real",
        ref,
        attempts,
        account=Account("disabled", must_change_password=True),
        bank_satisfies=False,
        window=Window(hours(1), hours(2)),
    )
    assert reasons(result) == [
        Reason.ACCOUNT_INACTIVE,
        Reason.PASSWORD_CHANGE_PENDING,
        Reason.BANK_UNSATISFIED,
        Reason.OPEN_ATTEMPT,
        Reason.LIMIT_REACHED,
        Reason.ALREADY_PASSED,
        Reason.COOLDOWN,
        Reason.WINDOW_NOT_OPEN,
        Reason.PRACTICE_MINIMUM,
        Reason.PRACTICE_PASS_REQUIRED,
    ]
    assert isinstance(result, Blocked) and not result.submit_practice_and_start


def test_without_a_profile_only_the_profile_free_rows_are_checked() -> None:
    open_ = attempt("real", REAL_ID, "in_progress")
    result = run("real", None, [open_], window=Window(hours(1), None))
    assert reasons(result) == [Reason.NO_PROFILE, Reason.OPEN_ATTEMPT]


def test_block_remaining() -> None:
    assert Block(Reason.PRACTICE_MINIMUM, count=1, limit=3).remaining == 2
    assert Block(Reason.COOLDOWN).remaining is None


# --- deadline (D29) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "closes", "expected"),
    [
        (None, None, None),
        (45, None, hours(0.75)),
        (None, hours(2), hours(2)),
        (45, hours(2), hours(0.75)),
        (45, hours(23 / 60), hours(23 / 60)),  # the window closes first
    ],
)
def test_deadline(
    limit: int | None, closes: datetime | None, expected: datetime | None
) -> None:
    assert deadline(NOW, limit, closes) == expected
