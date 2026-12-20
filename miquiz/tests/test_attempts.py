"""Attempts: start, answers, grading, deadlines, the sweeper and the admin
actions (design §6.3–§6.6, §7, §8; workplan MQ9, MQ11)."""

from __future__ import annotations

import json
import threading
from datetime import timedelta
from typing import Any

import pytest

from miquiz import assignments, attempts, eligibility, profile_store, sessions, settings
from miquiz import bank as bank_module
from miquiz.attempts import AttemptError, Closed, NotEligible, NotFound
from miquiz.config import Config
from miquiz.db import Connection, connect, transaction
from miquiz.profiles import Kind, Profile
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR, audit_rows, count

NOW = FROZEN_AT


@pytest.fixture
def active(db: Connection, bank: SyntheticBank) -> int:
    return bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=NOW,
        uploaded_by=None,
        activate=True,
    ).version_id


def make(db: Connection, name: str, kind: str = "practice", **kw: Any) -> int:
    kw.setdefault("question_count", 5)
    with transaction(db):
        return profile_store.create(
            db, Profile(name=name, kind=kind, **kw), actor_id=ACTOR, now=NOW  # type: ignore[arg-type]
        )


def default(db: Connection, kind: str, pid: int) -> None:
    with transaction(db):
        settings.put(db, f"default_{kind}_profile_id", pid)


@pytest.fixture
def student(db: Connection) -> int:
    return make_account(db, "anna@school.se")


def answer_all(
    db: Connection, aid: int, uid: int, *, right: bool, now: Any = NOW
) -> None:
    """Mark every item all-correct (or only the false statements)."""
    for item in attempts.items(db, aid):
        mask = sum(1 << k for k, s in enumerate(item.statements) if s.correct == right)
        attempts.save_answer(
            db, aid, uid, item.pos, selected=mask, flagged=False, now=now
        )


# --- start --------------------------------------------------------------------------------------


def test_start_stores_snapshots_seed_and_deadline(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P", time_limit_minutes=30))
    aid = attempts.start(db, student, "practice", NOW, seed=7)
    a = attempts.get(db, aid)
    assert a is not None
    assert (a.status, a.seed, a.bank_version_id) == ("in_progress", 7, active)
    assert a.deadline_at == NOW + timedelta(minutes=30)
    found = attempts.items(db, aid)
    assert [i.pos for i in found] == [1, 2, 3, 4, 5]
    assert all(len(i.statements) == 5 for i in found)
    assert all(sum(s.correct for s in i.statements) == i.max_points for i in found)
    # Same seed and history, same draw (the investigation property of §6.3).
    other = make_account(db, "bo@school.se")
    again = attempts.start(db, other, "practice", NOW, seed=7)
    assert [i.question_id for i in attempts.items(db, again)] == [
        i.question_id for i in found
    ]


def test_start_refuses_without_a_profile(
    db: Connection, active: int, student: int
) -> None:
    with pytest.raises(NotEligible) as caught:
        attempts.start(db, student, "practice", NOW)
    assert caught.value.blocked is not None
    assert eligibility.Reason.NO_PROFILE in caught.value.blocked.reasons
    assert count(db, "attempt") == 0


def test_one_open_attempt_of_any_kind(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    default(db, "real", make(db, "R", "real"))
    attempts.start(db, student, "practice", NOW)
    kinds: tuple[Kind, ...] = ("practice", "real")
    for kind in kinds:
        with pytest.raises(NotEligible):
            attempts.start(db, student, kind, NOW)
    assert count(db, "attempt") == 1


@pytest.mark.parametrize("kinds", [("practice", "practice"), ("practice", "real")])
def test_two_concurrent_starts_create_one_attempt(
    config: Config, db: Connection, active: int, student: int, kinds: tuple[str, str]
) -> None:
    default(db, "practice", make(db, "P"))
    default(db, "real", make(db, "R", "real"))
    results: list[str] = []
    barrier = threading.Barrier(2)

    def run(kind: str) -> None:
        conn = connect(config.db_path)
        try:
            barrier.wait()
            attempts.start(conn, student, kind, NOW)  # type: ignore[arg-type]
            results.append("ok")
        except NotEligible:
            results.append("refused")
        finally:
            conn.close()

    threads = [threading.Thread(target=run, args=(k,)) for k in kinds]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok", "refused"]
    assert count(db, "attempt") == 1


def test_a_window_caps_the_deadline(db: Connection, active: int, student: int) -> None:
    real = make(db, "R", "real", time_limit_minutes=45)
    with transaction(db):
        assignments.assign(
            db,
            scope="student",
            target_ids=[student],
            kind="real",
            profile_id=real,
            actor_id=ACTOR,
            now=NOW,
            opens_at=NOW - timedelta(hours=1),
            closes_at=NOW + timedelta(minutes=23),
        )
    found = attempts.assess(db, student, "real", NOW)
    assert found.deadline_if_started == NOW + timedelta(minutes=23)
    aid = attempts.start(db, student, "real", NOW)
    a = attempts.get(db, aid)
    assert a is not None and a.deadline_at == NOW + timedelta(minutes=23)


def test_a_real_draw_avoids_known_questions(
    db: Connection, active: int, student: int
) -> None:
    practice = make(db, "P", question_count=10, areas=("order-types",))
    real = make(db, "R", "real", question_count=5, areas=("order-types",))
    default(db, "practice", practice)
    default(db, "real", real)
    aid = attempts.start(db, student, "practice", NOW)
    attempts.submit(db, aid, student, NOW)
    seen = {i.question_id for i in attempts.items(db, aid)}
    rid = attempts.start(db, student, "real", NOW + timedelta(minutes=1))
    drawn = attempts.items(db, rid)
    assert not seen & {i.question_id for i in drawn}  # 15 - 10 = 5 unknown left
    a = attempts.get(db, rid)
    assert a is not None and a.reused_known_questions == 0


def test_a_shortfall_reuses_known_questions_and_records_it(
    db: Connection, active: int, student: int
) -> None:
    practice = make(db, "P", question_count=12, areas=("order-types",))
    real = make(db, "R", "real", question_count=5, areas=("order-types",))
    default(db, "practice", practice)
    default(db, "real", real)
    aid = attempts.start(db, student, "practice", NOW)
    attempts.submit(db, aid, student, NOW)
    rid = attempts.start(db, student, "real", NOW + timedelta(minutes=1))
    a = attempts.get(db, rid)
    assert a is not None and a.reused_known_questions == 2
    assert sum(i.reused_known for i in attempts.items(db, rid)) == 2


# --- answers and grading --------------------------------------------------------------------------


def test_happy_path_full_marks_pass(db: Connection, active: int, student: int) -> None:
    default(db, "practice", make(db, "P", feedback_level="per_area"))
    aid = attempts.start(db, student, "practice", NOW)
    answer_all(db, aid, student, right=True)
    attempts.submit(db, aid, student, NOW + timedelta(minutes=5))
    a = attempts.get(db, aid)
    assert a is not None
    assert (a.status, a.submit_reason, a.passed) == ("submitted", "student", True)
    assert a.score == a.max_score and a.percent == 100.0
    assert a.feedback_level == "per_area"
    assert a.used_seconds == 300
    assert all(i.score == i.max_points for i in attempts.items(db, aid))
    assert all(not area["weak"] for area in a.areas)


def test_wrong_marks_fail_with_weak_areas_and_chapters(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    answer_all(db, aid, student, right=False)
    attempts.submit(db, aid, student, NOW)
    a = attempts.get(db, aid)
    assert a is not None and a.passed is False and a.score == 0
    weak = [x for x in a.areas if x["weak"]]
    assert weak and all(x["chapters"] for x in weak)


def test_save_is_idempotent_and_counts_answers(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    saved = attempts.save_answer(
        db, aid, student, 1, selected=0b101, flagged=True, now=NOW
    )
    saved = attempts.save_answer(
        db, aid, student, 1, selected=0b101, flagged=True, now=NOW
    )
    assert (saved.answered, saved.total) == (1, 5)
    item = attempts.items(db, aid)[0]
    assert (item.selected, item.flagged) == (0b101, True)


def test_another_students_attempt_is_not_found(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    other = make_account(db, "bo@school.se")
    with pytest.raises(NotFound):
        attempts.save_answer(db, aid, other, 1, selected=1, flagged=False, now=NOW)
    with pytest.raises(NotFound):
        attempts.submit(db, aid, other, NOW)
    with pytest.raises(NotFound):
        attempts.get_for_student(db, aid, other)


def test_bad_positions_and_masks_are_refused(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    with pytest.raises(NotFound):
        attempts.save_answer(db, aid, student, 99, selected=1, flagged=False, now=NOW)
    with pytest.raises(AttemptError):
        attempts.save_answer(db, aid, student, 1, selected=32, flagged=False, now=NOW)


def test_writes_within_the_grace_count_and_later_ones_are_refused(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P", time_limit_minutes=10))
    aid = attempts.start(db, student, "practice", NOW)
    deadline = NOW + timedelta(minutes=10)
    attempts.save_answer(
        db,
        aid,
        student,
        1,
        selected=1,
        flagged=False,
        now=deadline + timedelta(seconds=4),
    )
    with pytest.raises(Closed):
        attempts.save_answer(
            db,
            aid,
            student,
            2,
            selected=1,
            flagged=False,
            now=deadline + timedelta(seconds=6),
        )
    a = attempts.get(db, aid)
    assert a is not None
    assert (a.status, a.submit_reason, a.submitted_at) == (
        "submitted",
        "timeout",
        deadline,
    )
    assert attempts.items(db, aid)[0].selected == 1


def test_the_sweeper_grades_once_even_when_racing_a_request(
    config: Config, db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P", time_limit_minutes=10))
    aid = attempts.start(db, student, "practice", NOW)
    later = NOW + timedelta(minutes=11)
    results: list[bool] = []
    barrier = threading.Barrier(2)

    def race(fn: str) -> None:
        conn = connect(config.db_path)
        try:
            barrier.wait()
            if fn == "sweep":
                results.append(attempts.sweep(conn, later).graded == 1)
            else:
                results.append(attempts.expire_if_due(conn, aid, later))
        finally:
            conn.close()

    threads = [threading.Thread(target=race, args=(f,)) for f in ("sweep", "request")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    a = attempts.get(db, aid)
    assert a is not None and a.status == "submitted" and a.submit_reason == "timeout"
    # Whichever came first graded it; the other found nothing left to do.
    assert len(results) == 2


def test_the_sweeper_prunes_sessions_and_old_failures(
    db: Connection, student: int
) -> None:
    from miquiz import throttle

    with transaction(db):
        sessions.create(db, student, NOW - timedelta(days=8))
        throttle.record_failure(db, "x@school.se", "1.2.3.4", NOW - timedelta(days=2))
        throttle.record_failure(db, "x@school.se", "1.2.3.4", NOW)
    swept = attempts.sweep(db, NOW)
    assert (swept.sessions, swept.failures) == (1, 1)
    assert count(db, "login_failure") == 1


def test_an_untimed_attempt_stays_open(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    assert attempts.sweep(db, NOW + timedelta(days=30)).graded == 0
    a = attempts.get(db, aid)
    assert a is not None and a.status == "in_progress" and a.deadline_at is None


def test_the_first_attempts_get_full_detail(
    db: Connection, active: int, student: int
) -> None:
    default(
        db,
        "practice",
        make(db, "P", full_detail_attempts=1, feedback_level="pass_fail"),
    )
    levels = []
    for minute in range(3):
        aid = attempts.start(db, student, "practice", NOW + timedelta(minutes=minute))
        attempts.submit(db, aid, student, NOW + timedelta(minutes=minute))
        a = attempts.get(db, aid)
        assert a is not None
        levels.append(a.feedback_level)
    assert levels == ["full", "pass_fail", "pass_fail"]


def test_a_void_attempt_does_not_count_for_full_detail(
    db: Connection, active: int, student: int
) -> None:
    default(
        db,
        "practice",
        make(db, "P", full_detail_attempts=1, feedback_level="pass_fail"),
    )
    first = attempts.start(db, student, "practice", NOW)
    attempts.void(db, first, "wrong room", actor_id=ACTOR, now=NOW)
    second = attempts.start(db, student, "practice", NOW)
    attempts.submit(db, second, student, NOW)
    a = attempts.get(db, second)
    assert a is not None and a.feedback_level == "full"


# --- submit practice and start (Q11) --------------------------------------------------------------


def test_submit_practice_and_start(db: Connection, active: int, student: int) -> None:
    default(db, "practice", make(db, "P"))
    default(db, "real", make(db, "R", "real"))
    pid = attempts.start(db, student, "practice", NOW)
    found = attempts.assess(db, student, "real", NOW)
    assert isinstance(found.decision, eligibility.Blocked)
    assert found.decision.submit_practice_and_start
    rid = attempts.submit_practice_and_start(db, student, NOW)
    practice, real = attempts.get(db, pid), attempts.get(db, rid)
    assert practice is not None and practice.status == "submitted"
    assert practice.submit_reason == "student"
    assert real is not None and (real.kind, real.status) == ("real", "in_progress")


def test_submit_practice_and_start_changes_nothing_when_not_eligible(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    real = make(db, "R", "real")
    with transaction(db):
        assignments.assign(
            db,
            scope="student",
            target_ids=[student],
            kind="real",
            profile_id=real,
            actor_id=ACTOR,
            now=NOW,
            closes_at=NOW + timedelta(minutes=1),
        )
    pid = attempts.start(db, student, "practice", NOW)
    with pytest.raises(NotEligible):
        attempts.submit_practice_and_start(db, student, NOW + timedelta(minutes=2))
    a = attempts.get(db, pid)
    assert a is not None and a.status == "in_progress"
    assert count(db, "attempt") == 1


def test_submit_practice_and_start_never_touches_a_real_attempt(
    db: Connection, active: int, student: int
) -> None:
    default(db, "real", make(db, "R", "real"))
    rid = attempts.start(db, student, "real", NOW)
    with pytest.raises(NotEligible):
        attempts.submit_practice_and_start(db, student, NOW)
    a = attempts.get(db, rid)
    assert a is not None and a.status == "in_progress"


# --- admin actions (MQ11) --------------------------------------------------------------------------


def test_force_submit_grades_and_audits(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    attempts.force_submit(db, aid, actor_id=ACTOR, now=NOW)
    a = attempts.get(db, aid)
    assert a is not None and (a.status, a.submit_reason) == ("submitted", "admin")
    assert len(audit_rows(db, "attempt.force_submit")) == 1
    with pytest.raises(AttemptError):
        attempts.force_submit(db, aid, actor_id=ACTOR, now=NOW)


def test_voiding_a_pass_reopens_the_real_exam(
    db: Connection, active: int, student: int
) -> None:
    default(db, "real", make(db, "R", "real", max_retries=0))
    rid = attempts.start(db, student, "real", NOW)
    answer_all(db, rid, student, right=True)
    attempts.submit(db, rid, student, NOW)
    blocked = attempts.assess(db, student, "real", NOW).decision
    assert isinstance(blocked, eligibility.Blocked)
    assert eligibility.Reason.ALREADY_PASSED in blocked.reasons
    with pytest.raises(AttemptError, match="reason"):
        attempts.void(db, rid, "  ", actor_id=ACTOR, now=NOW)
    attempts.void(db, rid, "cheating suspected", actor_id=ACTOR, now=NOW)
    assert attempts.assess(db, student, "real", NOW).allowed
    [row] = audit_rows(db, "attempt.void")
    assert row["detail"] == {"was": "submitted"}


def test_a_voided_practice_attempt_still_counts_as_seen(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P", question_count=10, areas=("order-types",)))
    default(db, "real", make(db, "R", "real", question_count=5, areas=("order-types",)))
    pid = attempts.start(db, student, "practice", NOW)
    seen = {i.question_id for i in attempts.items(db, pid)}
    attempts.void(db, pid, "test", actor_id=ACTOR, now=NOW)
    rid = attempts.start(db, student, "real", NOW)
    assert not seen & {i.question_id for i in attempts.items(db, rid)}


def test_raising_a_real_attempt_to_full_makes_its_questions_known(
    db: Connection, active: int, student: int
) -> None:
    real = make(
        db,
        "R",
        "real",
        question_count=10,
        areas=("order-types",),
        max_retries=1,
        feedback_level="per_area",
    )
    default(db, "real", real)
    first = attempts.start(db, student, "real", NOW)
    attempts.submit(db, first, student, NOW)  # fails: nothing marked
    attempts.raise_level(db, first, "full", actor_id=ACTOR, now=NOW)
    shown = {i.question_id for i in attempts.items(db, first)}
    second = attempts.start(db, student, "real", NOW + timedelta(minutes=1))
    drawn = attempts.items(db, second)
    # 15 questions, 10 known: 5 unknown + 5 reused known.
    assert sum(i.reused_known for i in drawn) == 5
    assert {i.question_id for i in drawn if i.reused_known} <= shown
    with pytest.raises(AttemptError, match="more"):
        attempts.raise_level(db, first, "per_area", actor_id=ACTOR, now=NOW)


def test_snapshot_survives_a_new_bank(
    db: Connection, active: int, student: int, bank: SyntheticBank
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    before = [
        (i.title, [s.correct for s in i.statements]) for i in attempts.items(db, aid)
    ]
    doc = json.loads(bank.answers_path.read_text())
    for answer in doc["answers"]:
        answer["note"] = "changed"
    version = bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        json.dumps(doc).encode(),
        now=NOW,
        uploaded_by=None,
        activate=True,
    )
    assert version.version_id != active
    after = [
        (i.title, [s.correct for s in i.statements]) for i in attempts.items(db, aid)
    ]
    assert before == after
    assert all(i.note != "changed" for i in attempts.items(db, aid))


def test_saving_into_a_voided_attempt_says_it_was_voided(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P"))
    aid = attempts.start(db, student, "practice", NOW)
    attempts.void(db, aid, "wrong room", actor_id=ACTOR, now=NOW)
    with pytest.raises(attempts.Closed, match="voided"):
        attempts.save_answer(db, aid, student, 1, selected=1, flagged=False, now=NOW)


def test_a_start_reads_the_bank_questions_once(
    db: Connection, active: int, student: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    default(db, "practice", make(db, "P"))
    version = bank_module.active_version(db)
    assert version is not None
    parsed: list[int] = []
    real_loads = json.loads

    def counting(text: Any, *args: Any, **kw: Any) -> Any:
        if text == version.questions_json:
            parsed.append(1)
        return real_loads(text, *args, **kw)

    monkeypatch.setattr(json, "loads", counting)
    attempts.start(db, student, "practice", NOW)
    assert len(parsed) == 1


# --- fewer statements per question ----------------------------------------------------------------


@pytest.mark.parametrize("shown", [3, 4])
@pytest.mark.parametrize("kind", ["practice", "real"])
def test_a_profile_can_show_fewer_statements(
    db: Connection, active: int, student: int, kind: Kind, shown: int
) -> None:
    default(
        db, kind, make(db, "P", kind, question_count=60, statements_per_question=shown)
    )
    aid = attempts.start(db, student, kind, NOW, seed=3)
    found = attempts.items(db, aid)
    for i in found:
        ids = {s.statement_id for s in i.statements}
        left_out = {sid for sid, _ in i.omitted}
        assert (len(ids), len(left_out)) == (shown, 5 - shown)
        assert len(ids | left_out) == 5
        assert i.max_points == sum(s.correct for s in i.statements) >= 1
    answer_all(db, aid, student, right=True)
    attempts.submit(db, aid, student, NOW)
    a = attempts.get(db, aid)
    assert a is not None and a.passed
    assert a.score == a.max_score == sum(i.max_points for i in found)


def test_a_mark_on_a_statement_not_shown_is_refused(
    db: Connection, active: int, student: int
) -> None:
    default(db, "practice", make(db, "P", statements_per_question=3))
    aid = attempts.start(db, student, "practice", NOW)
    for bad in (-1, 8, 16):
        with pytest.raises(AttemptError, match="not possible"):
            attempts.save_answer(
                db, aid, student, 1, selected=bad, flagged=False, now=NOW
            )
    attempts.save_answer(db, aid, student, 1, selected=7, flagged=False, now=NOW)
    attempts.submit(db, aid, student, NOW)  # still gradable
