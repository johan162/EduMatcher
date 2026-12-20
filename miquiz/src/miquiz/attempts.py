"""Attempts: start, autosave, grading, the deadline, voiding (design §4.2,
§6.3–§6.6, §7, §8; workplan MQ9–MQ11).

Every state change runs in one ``BEGIN IMMEDIATE`` transaction that re-reads
the attempt first, so two requests (two tabs, the sweeper and a request)
can never act on the same attempt twice:

- ``start`` re-checks eligibility inside the transaction, draws the
  questions and stores the snapshots, the seed and the deadline. The
  ``one_open`` index is the last line of defence against a second open
  attempt.
- ``save_answer`` writes one item's whole selection (a bitmask, never a
  toggle), so a repeated or reordered request is harmless. Writes are
  accepted up to ``GRACE`` after the deadline while the attempt is open.
- ``submit`` grades from the snapshots only (D19) and fixes the feedback
  level (D14). An attempt past its deadline plus the grace is graded with
  reason ``timeout`` by whoever touches it first (``expire_if_due``) or by
  the sweeper (``sweep``).

Functions that a student's request reaches take the student's id and filter
by it, so an attempt id from another student is simply "not found".
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

from miquiz import assignments, audit, bank, eligibility, profile_store, selection
from miquiz.db import Connection, from_db_time, to_db_time, transaction
from miquiz.grading import GradeItem, grade
from miquiz.profiles import FeedbackLevel, Kind, Profile
from miquiz.repo import users

GRACE = timedelta(seconds=5)
LETTERS = "ABCDE"
LEVELS: tuple[FeedbackLevel, ...] = ("pass_fail", "per_area", "per_question", "full")
SESSION_FAILURES_KEPT = timedelta(days=1)


class AttemptError(ValueError):
    """The action was refused; the message is shown."""


class NotFound(AttemptError):
    """No such attempt (or not this student's)."""


class Closed(AttemptError):
    """The attempt is no longer open for answers."""


class NotEligible(AttemptError):
    """The student may not start; ``blocked`` says why."""

    def __init__(self, blocked: eligibility.Blocked | None) -> None:
        super().__init__("You cannot start this exam now.")
        self.blocked = blocked


# --- reading ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attempt:
    id: int
    user_id: int
    kind: Kind
    profile_id: int
    profile_name: str
    profile_json: str
    bank_version_id: int
    seed: int
    status: str
    started_at: datetime
    deadline_at: datetime | None
    submitted_at: datetime | None
    submit_reason: str | None
    score: int | None
    max_score: int | None
    percent: float | None
    passed: bool | None
    area_json: str | None
    feedback_level: FeedbackLevel | None
    reused_known_questions: int
    voided_by: int | None
    voided_at: datetime | None
    void_reason: str | None

    @property
    def profile(self) -> Profile:
        """The copy of the profile the attempt started with (§6.1)."""
        return Profile.model_validate_json(self.profile_json)

    @property
    def areas(self) -> list[dict[str, Any]]:
        """Per-area results stored at grading: area, name, earned, max, weak,
        chapters. Empty before grading."""
        if not self.area_json:
            return []
        loaded = json.loads(self.area_json)
        return cast(list[dict[str, Any]], loaded) if isinstance(loaded, list) else []

    def remaining_seconds(self, now: datetime) -> int | None:
        if self.deadline_at is None:
            return None
        return max(0, int((self.deadline_at - now).total_seconds()))

    def is_due(self, now: datetime) -> bool:
        """Open, with a deadline, and past it plus the grace."""
        return (
            self.status == "in_progress"
            and self.deadline_at is not None
            and now >= self.deadline_at + GRACE
        )

    @property
    def used_seconds(self) -> int | None:
        if self.submitted_at is None:
            return None
        return max(0, int((self.submitted_at - self.started_at).total_seconds()))


def _t(text: str | None) -> datetime | None:
    return None if text is None else from_db_time(text)


_ATTEMPT = (
    "SELECT a.*, p.name AS profile_name FROM attempt a"
    " JOIN profile p ON p.id = a.profile_id"
)


def _attempt(r: sqlite3.Row) -> Attempt:
    return Attempt(
        id=r["id"],
        user_id=r["user_id"],
        kind=r["kind"],
        profile_id=r["profile_id"],
        profile_name=r["profile_name"],
        profile_json=r["profile_json"],
        bank_version_id=r["bank_version_id"],
        seed=r["seed"],
        status=r["status"],
        started_at=from_db_time(r["started_at"]),
        deadline_at=_t(r["deadline_at"]),
        submitted_at=_t(r["submitted_at"]),
        submit_reason=r["submit_reason"],
        score=r["score"],
        max_score=r["max_score"],
        percent=r["percent"],
        passed=None if r["passed"] is None else bool(r["passed"]),
        area_json=r["area_json"],
        feedback_level=r["feedback_level"],
        reused_known_questions=r["reused_known_questions"],
        voided_by=r["voided_by"],
        voided_at=_t(r["voided_at"]),
        void_reason=r["void_reason"],
    )


def get(conn: Connection, attempt_id: int) -> Attempt | None:
    row = conn.execute(_ATTEMPT + " WHERE a.id = ?", (attempt_id,)).fetchone()
    return None if row is None else _attempt(row)


def get_for_student(conn: Connection, attempt_id: int, user_id: int) -> Attempt:
    """The attempt, only if it is this student's; NotFound otherwise."""
    row = conn.execute(
        _ATTEMPT + " WHERE a.id = ? AND a.user_id = ?", (attempt_id, user_id)
    ).fetchone()
    if row is None:
        raise NotFound("There is no such exam.")
    return _attempt(row)


def of_student(conn: Connection, user_id: int) -> list[Attempt]:
    """Every attempt of a student, newest first."""
    rows = conn.execute(
        _ATTEMPT + " WHERE a.user_id = ? ORDER BY a.started_at DESC, a.id DESC",
        (user_id,),
    )
    return [_attempt(r) for r in rows]


def open_attempt(conn: Connection, user_id: int) -> Attempt | None:
    row = conn.execute(
        _ATTEMPT + " WHERE a.user_id = ? AND a.status = 'in_progress'", (user_id,)
    ).fetchone()
    return None if row is None else _attempt(row)


@dataclass(frozen=True)
class Statement:
    letter: str
    statement_id: str
    text: str
    correct: bool
    explanation: str | None


@dataclass(frozen=True)
class Item:
    """One question of an attempt, from its snapshot (§4.2)."""

    pos: int
    question_id: str
    title: str
    scenario: str | None
    conventions: str | None
    area: str
    area_name: str
    difficulty: str
    source: str
    numerical: bool
    book_refs: tuple[str, ...]
    statements: tuple[Statement, ...]
    omitted: tuple[tuple[str, str], ...]  # (id, text) of those not shown
    note: str | None
    max_points: int
    selected: int
    flagged: bool
    raw: int | None
    score: int | None
    reused_known: bool

    @property
    def answered(self) -> bool:
        return self.selected != 0

    def marked(self, k: int) -> bool:
        return bool(self.selected >> k & 1)

    @property
    def letters(self) -> dict[str, str]:
        """Statement id → displayed letter, for notes and explanations."""
        return {s.statement_id: s.letter for s in self.statements}


def _item(r: sqlite3.Row) -> Item:
    snap = json.loads(r["snapshot_json"])
    statements = tuple(
        Statement(
            LETTERS[k],
            str(s["id"]),
            str(s["text"]),
            bool(s["correct"]),
            s.get("explanation"),
        )
        for k, s in enumerate(snap["statements"])
    )
    return Item(
        pos=r["pos"],
        question_id=r["question_id"],
        title=str(snap["title"]),
        scenario=snap.get("scenario"),
        conventions=snap.get("conventions"),
        area=str(snap["area"]),
        area_name=str(snap.get("area_name") or snap["area"]),
        difficulty=str(snap.get("difficulty", "")),
        source=str(snap.get("source", "")),
        numerical=bool(snap.get("numerical", False)),
        book_refs=tuple(snap.get("book_refs") or ()),
        statements=statements,
        omitted=tuple((str(s["id"]), str(s["text"])) for s in snap.get("omitted", ())),
        note=snap.get("note"),
        max_points=r["max_points"],
        selected=r["selected"],
        flagged=bool(r["flagged"]),
        raw=r["raw"],
        score=r["score"],
        reused_known=bool(r["reused_known"]),
    )


def items(conn: Connection, attempt_id: int) -> list[Item]:
    rows = conn.execute(
        "SELECT * FROM attempt_item WHERE attempt_id = ? ORDER BY pos", (attempt_id,)
    )
    return [_item(r) for r in rows]


# --- eligibility --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Assessment:
    """Everything the dashboard and the start need for one kind."""

    kind: Kind
    stored: profile_store.StoredProfile | None
    window: eligibility.Window | None
    decision: eligibility.Allowed | eligibility.Blocked
    attempts_used: int = 0
    attempts_allowed: int | None = None  # None = unlimited
    open_attempt: Attempt | None = None
    deadline_if_started: datetime | None = None
    progress: assignments.Progress | None = None

    @property
    def allowed(self) -> bool:
        return isinstance(self.decision, eligibility.Allowed)


def records(conn: Connection, user_id: int) -> list[eligibility.AttemptRecord]:
    return [
        eligibility.AttemptRecord(
            a.id, a.kind, a.profile_id, a.status, a.started_at, a.submitted_at, a.passed  # type: ignore[arg-type]
        )
        for a in of_student(conn, user_id)
    ]


def _bank_satisfies(
    conn: Connection, profile: Profile, view: selection.BankView | None
) -> bool:
    if view is None:
        view = profile_store.active_bank_view(conn)
    return view is not None and selection.check_satisfiable(view, profile).ok


def assess(
    conn: Connection,
    user_id: int,
    kind: Kind,
    now: datetime,
    *,
    view: selection.BankView | None = None,
) -> Assessment:
    """Evaluate §6.4 for this student and kind, with what the page shows.

    ``view`` is the active bank already parsed (a start has it); without it
    the active bank is read here.
    """
    user = users.get_by_id(conn, user_id)
    if user is None or user.role != "student":
        raise NotFound("There is no such student.")
    account = eligibility.Account(user.status, user.must_change_password)  # type: ignore[arg-type]
    resolution = assignments.resolve(conn, user_id, kind)
    stored = profile_store.get(conn, resolution.profile_id) if resolution else None
    if stored is not None and (stored.archived or stored.kind != kind):
        stored = None  # defensive: neither can be assigned, but never draw one
    window = None
    if kind == "real" and resolution is not None and resolution.assignment is not None:
        a = resolution.assignment
        if a.opens_at or a.closes_at:
            window = eligibility.Window(a.opens_at, a.closes_at)
    history = records(conn, user_id)
    ref = eligibility.ProfileRef(stored.id, stored.profile) if stored else None
    decision = eligibility.check(
        kind,
        now,
        account=account,
        profile=ref,
        bank_satisfies=stored is not None
        and _bank_satisfies(conn, stored.profile, view),
        attempts=history,
        grants=assignments.eligibility_grants(conn, user_id),
        window=window,
    )
    used = allowed = None
    progress = None
    deadline = None
    if stored is not None:
        p = stored.profile
        used = sum(
            1
            for r in history
            if r.kind == kind and r.profile_id == stored.id and r.status != "void"
        )
        limit = p.practice_limit if kind == "practice" else 1 + p.max_retries
        if limit:
            extra = sum(
                g.extra
                for g in assignments.eligibility_grants(conn, user_id)
                if g.kind == kind and g.profile_id == stored.id
            )
            allowed = limit + extra
        if kind == "real":
            progress = assignments.practice_progress(conn, user_id, p)
        deadline = eligibility.deadline(
            now, p.time_limit_minutes, window.closes_at if window else None
        )
    return Assessment(
        kind=kind,
        stored=stored,
        window=window,
        decision=decision,
        attempts_used=used or 0,
        attempts_allowed=allowed,
        open_attempt=open_attempt(conn, user_id),
        deadline_if_started=deadline,
        progress=progress,
    )


# --- start ----------------------------------------------------------------------------------------


def _history(conn: Connection, user_id: int) -> dict[str, selection.Exposure]:
    """Exposure per question over every attempt, void ones included (D33)."""
    seen: list[selection.SeenAttempt] = []
    for a in of_student(conn, user_id):
        qids = tuple(
            r[0]
            for r in conn.execute(
                "SELECT question_id FROM attempt_item WHERE attempt_id = ?", (a.id,)
            )
        )
        seen.append(selection.SeenAttempt(a.kind, a.feedback_level, a.started_at, qids))
    return selection.build_history(seen)


def _snapshot(
    q: Mapping[str, Any],
    a: Mapping[str, Any],
    order: Sequence[int],
    area_name: str,
    boxes: Mapping[str, str],
) -> dict[str, Any]:
    keyed = {s["statement_id"]: s for s in a["statements"]}
    statements = [q["statements"][k] for k in order]
    # A note or an explanation may name a statement that is not shown, so the
    # result page needs its text (never shown while the exam is open).
    omitted = [s for k, s in enumerate(q["statements"]) if k not in order]
    box = q.get("conventions")
    return {
        "question_id": q["id"],
        "title": q["title"],
        "scenario": q.get("scenario"),
        "conventions": boxes.get(box) if box else None,
        "area": q["area"],
        "area_name": area_name,
        "difficulty": q["difficulty"],
        "source": q["source"],
        "numerical": bool(q["numerical"]),
        "book_refs": list(q.get("book_refs") or []),
        "statements": [
            {
                "id": s["id"],
                "text": s["text"],
                "correct": bool(keyed[s["id"]]["correct"]),
                "explanation": keyed[s["id"]].get("explanation"),
            }
            for s in statements
        ],
        "omitted": [{"id": s["id"], "text": s["text"]} for s in omitted],
        "note": a.get("note"),
        "max_points": sum(bool(keyed[s["id"]]["correct"]) for s in statements),
    }


def _start_in(
    conn: Connection, user_id: int, kind: Kind, now: datetime, seed: int | None
) -> int:
    """Start an attempt inside the caller's transaction (eligibility re-checked).

    The bank is parsed once, here, and shared with the eligibility check:
    parsing is most of a start's time, and every autosave waits for it.
    """
    version = bank.active_version(conn)
    qdoc = json.loads(version.questions_json) if version else None
    view = selection.BankView.from_document(qdoc) if qdoc else None
    found = assess(conn, user_id, kind, now, view=view)
    if not found.allowed or found.stored is None:
        blocked = (
            found.decision if isinstance(found.decision, eligibility.Blocked) else None
        )
        raise NotEligible(blocked)
    if version is None or qdoc is None or view is None:  # pragma: no cover
        raise NotEligible(None)  # assess() already refused without a bank
    adoc = json.loads(version.answers_json)
    profile = found.stored.profile
    used_seed = selection.new_seed() if seed is None else seed
    rng = random.Random(used_seed)
    drawn = selection.draw(view, profile, _history(conn, user_id), rng)
    deadline = eligibility.deadline(
        now,
        profile.time_limit_minutes,
        found.window.closes_at if found.window else None,
    )
    cur = conn.execute(
        "INSERT INTO attempt (user_id, kind, profile_id, profile_json, bank_version_id,"
        " seed, status, started_at, deadline_at, reused_known_questions)"
        " VALUES (?, ?, ?, ?, ?, ?, 'in_progress', ?, ?, ?)",
        (
            user_id,
            kind,
            found.stored.id,
            profile.model_dump_json(),
            version.id,
            used_seed,
            to_db_time(now),
            None if deadline is None else to_db_time(deadline),
            drawn.reused_known_questions,
        ),
    )
    attempt_id = cur.lastrowid
    assert attempt_id is not None
    questions = {q["id"]: q for q in qdoc["questions"]}
    answers = {x["question_id"]: x for x in adoc["answers"]}
    names = {x["id"]: x["name"] for x in qdoc["areas"]}
    boxes = dict(qdoc.get("conventions") or {})
    for pos, drawn_item in enumerate(drawn.items, start=1):
        q = questions[drawn_item.question_id]
        answer = answers[q["id"]]
        keyed = {s["statement_id"]: bool(s["correct"]) for s in answer["statements"]}
        snap = _snapshot(
            q,
            answer,
            selection.shown_statements(
                drawn_item.statement_order,
                [keyed[s["id"]] for s in q["statements"]],
                profile.statements_per_question,
                rng,
            ),
            names.get(q["area"], q["area"]),
            boxes,
        )
        conn.execute(
            "INSERT INTO attempt_item (attempt_id, pos, question_id, snapshot_json,"
            " max_points, reused_known) VALUES (?, ?, ?, ?, ?, ?)",
            (
                attempt_id,
                pos,
                q["id"],
                json.dumps(snap, ensure_ascii=False),
                snap["max_points"],
                int(drawn_item.reused_known),
            ),
        )
    return attempt_id


def start(
    conn: Connection,
    user_id: int,
    kind: Kind,
    now: datetime,
    *,
    seed: int | None = None,
) -> int:
    """Start an attempt of ``kind``; raises NotEligible with the reasons."""
    try:
        with transaction(conn):
            return _start_in(conn, user_id, kind, now, seed)
    except sqlite3.IntegrityError:
        # Another request opened an attempt between our check and our insert;
        # cannot happen under BEGIN IMMEDIATE, but never show a 500 for it.
        raise NotEligible(None) from None


def submit_practice_and_start(
    conn: Connection, user_id: int, now: datetime, *, seed: int | None = None
) -> int:
    """Grade the open practice attempt and start the real exam, all or nothing
    (Q11, §6.6). If the real exam is not allowed once the practice attempt is
    out of the way, nothing changes and the practice attempt stays open."""
    with transaction(conn):
        current = open_attempt(conn, user_id)
        if current is None or current.kind != "practice":
            raise NotEligible(None)
        _grade_in(conn, current, now, "student")
        return _start_in(conn, user_id, "real", now, seed)


# --- answers ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Saved:
    remaining_seconds: int | None
    answered: int
    total: int


def save_answer(
    conn: Connection,
    attempt_id: int,
    user_id: int,
    pos: int,
    *,
    selected: int,
    flagged: bool,
    now: datetime,
) -> Saved:
    """Store one item's whole selection. Raises Closed when the attempt is
    not open, or past its deadline plus the grace (and then grades it)."""
    with transaction(conn):
        attempt = get_for_student(conn, attempt_id, user_id)
        if attempt.status == "void":
            raise Closed("Your teacher voided this exam; it takes no more answers.")
        if attempt.status != "in_progress":
            raise Closed("This exam is already submitted.")
        if attempt.is_due(now):
            _grade_in(conn, attempt, now, "timeout")
            graded = True
        else:
            graded = False
            row = conn.execute(
                "SELECT json_array_length(snapshot_json, '$.statements')"
                " FROM attempt_item WHERE attempt_id = ? AND pos = ?",
                (attempt_id, pos),
            ).fetchone()
            if row is None:
                raise NotFound("There is no such question in this exam.")
            # A mark on a statement that was not shown could never be graded.
            if not 0 <= selected < 1 << row[0]:
                raise AttemptError("That selection is not possible.")
            conn.execute(
                "UPDATE attempt_item SET selected = ?, flagged = ?"
                " WHERE attempt_id = ? AND pos = ?",
                (selected, int(flagged), attempt_id, pos),
            )
    if graded:
        raise Closed("The time is up; the exam was submitted.")
    counts = conn.execute(
        "SELECT count(*), coalesce(sum(selected <> 0), 0) FROM attempt_item"
        " WHERE attempt_id = ?",
        (attempt_id,),
    ).fetchone()
    return Saved(attempt.remaining_seconds(now), int(counts[1]), int(counts[0]))


# --- grading --------------------------------------------------------------------------------------


def _feedback_level(
    conn: Connection, attempt: Attempt, profile: Profile
) -> FeedbackLevel:
    """``full`` for the first N non-void attempts on this profile (D14)."""
    number = conn.execute(
        "SELECT count(*) FROM attempt WHERE user_id = ? AND profile_id = ? AND kind = ?"
        " AND status <> 'void' AND id <= ?",
        (attempt.user_id, attempt.profile_id, attempt.kind, attempt.id),
    ).fetchone()[0]
    if number <= profile.full_detail_attempts:
        return "full"
    return profile.feedback_level


def _grade_in(conn: Connection, attempt: Attempt, now: datetime, reason: str) -> None:
    """Grade an open attempt (caller's transaction, attempt re-read by caller)."""
    if attempt.status != "in_progress":
        return
    profile = attempt.profile
    found = items(conn, attempt.id)
    area_order = list(dict.fromkeys(i.area for i in found))
    result = grade(
        [
            GradeItem(
                i.question_id,
                i.area,
                i.max_points,
                tuple(s.correct for s in i.statements),
                i.selected,
                i.book_refs,
            )
            for i in found
        ],
        profile,
        area_order,
    )
    names = {i.area: i.area_name for i in found}
    chapters = {w.area: list(w.chapters) for w in result.weak_areas}
    areas = [
        {
            "area": a.area,
            "name": names.get(a.area, a.area),
            "earned": a.earned,
            "max": a.max_points,
            "weak": a.weak,
            "chapters": chapters.get(a.area, []),
        }
        for a in result.areas
    ]
    # A timeout is recorded at the deadline, not when it was noticed.
    at = attempt.deadline_at if reason == "timeout" and attempt.deadline_at else now
    for item, r in zip(found, result.items, strict=True):
        conn.execute(
            "UPDATE attempt_item SET raw = ?, score = ? WHERE attempt_id = ? AND pos = ?",
            (r.raw, r.points, attempt.id, item.pos),
        )
    conn.execute(
        "UPDATE attempt SET status = 'submitted', submitted_at = ?, submit_reason = ?,"
        " score = ?, max_score = ?, percent = ?, passed = ?, area_json = ?,"
        " feedback_level = ? WHERE id = ? AND status = 'in_progress'",
        (
            to_db_time(at),
            reason,
            result.score,
            result.max_score,
            result.percent,
            int(result.passed),
            json.dumps(areas, ensure_ascii=False),
            _feedback_level(conn, attempt, profile),
            attempt.id,
        ),
    )


def submit(conn: Connection, attempt_id: int, user_id: int, now: datetime) -> None:
    """The student's own submit; a second submit is harmless."""
    with transaction(conn):
        attempt = get_for_student(conn, attempt_id, user_id)
        if attempt.status == "in_progress":
            _grade_in(
                conn, attempt, now, "timeout" if attempt.is_due(now) else "student"
            )


def expire_if_due(conn: Connection, attempt_id: int, now: datetime) -> bool:
    """Grade the attempt with reason ``timeout`` if its time is up; True if
    it is (now) closed. Safe to race with the sweeper."""
    attempt = get(conn, attempt_id)
    if attempt is None or not attempt.is_due(now):
        return attempt is not None and attempt.status != "in_progress"
    with transaction(conn):
        fresh = get(conn, attempt_id)
        if fresh is not None and fresh.is_due(now):
            _grade_in(conn, fresh, now, "timeout")
    return True


@dataclass(frozen=True)
class Swept:
    graded: int
    sessions: int
    failures: int


def sweep(conn: Connection, now: datetime) -> Swept:
    """The background pass (§6.6): grade attempts past deadline + grace, drop
    expired sessions and login failures older than a day."""
    due = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM attempt WHERE status = 'in_progress'"
            " AND deadline_at IS NOT NULL AND deadline_at <= ?",
            (to_db_time(now - GRACE),),
        )
    ]
    graded = sum(1 for attempt_id in due if expire_if_due(conn, attempt_id, now))
    with transaction(conn):
        sessions = conn.execute(
            "DELETE FROM session WHERE expires_at <= ?", (to_db_time(now),)
        ).rowcount
        failures = conn.execute(
            "DELETE FROM login_failure WHERE at < ?",
            (to_db_time(now - SESSION_FAILURES_KEPT),),
        ).rowcount
    return Swept(graded, sessions, failures)


# --- admin actions ----------------------------------------------------------------------------------


def force_submit(
    conn: Connection, attempt_id: int, *, actor_id: int, now: datetime
) -> None:
    with transaction(conn):
        attempt = get(conn, attempt_id)
        if attempt is None:
            raise NotFound("There is no such attempt.")
        if attempt.status != "in_progress":
            raise AttemptError("Only an attempt in progress can be force-submitted.")
        _grade_in(conn, attempt, now, "admin")
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="attempt.force_submit",
            target=f"attempt:{attempt_id}",
            detail={},
        )


MAX_VOID_REASON = 500


def void(
    conn: Connection, attempt_id: int, reason: str, *, actor_id: int, now: datetime
) -> None:
    """Void an attempt: kept for the record, counted nowhere (§6.6)."""
    text = reason.strip()
    if not text:
        raise AttemptError("Give a reason for voiding the attempt.")
    if len(text) > MAX_VOID_REASON:
        raise AttemptError(f"The reason is longer than {MAX_VOID_REASON} characters.")
    with transaction(conn):
        attempt = get(conn, attempt_id)
        if attempt is None:
            raise NotFound("There is no such attempt.")
        if attempt.status == "void":
            raise AttemptError("The attempt is already void.")
        conn.execute(
            "UPDATE attempt SET status = 'void', voided_by = ?, voided_at = ?,"
            " void_reason = ? WHERE id = ?",
            (actor_id, to_db_time(now), text, attempt_id),
        )
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="attempt.void",
            target=f"attempt:{attempt_id}",
            detail={"was": attempt.status},
        )


def raise_level(
    conn: Connection,
    attempt_id: int,
    level: str,
    *,
    actor_id: int,
    now: datetime,
) -> None:
    """Show a submitted attempt at a more detailed level (§8). A real attempt
    raised to ``full`` makes its questions known for later real draws (D33)."""
    if level not in LEVELS:
        raise AttemptError("That is not a feedback level.")
    with transaction(conn):
        attempt = get(conn, attempt_id)
        if attempt is None:
            raise NotFound("There is no such attempt.")
        if attempt.status != "submitted" or attempt.feedback_level is None:
            raise AttemptError("Only a submitted attempt has a feedback level.")
        if LEVELS.index(level) <= LEVELS.index(attempt.feedback_level):
            raise AttemptError("The new level must show more than the current one.")
        conn.execute(
            "UPDATE attempt SET feedback_level = ? WHERE id = ?", (level, attempt_id)
        )
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="attempt.raise_level",
            target=f"attempt:{attempt_id}",
            detail={"from": attempt.feedback_level, "to": level},
        )


# --- the admin list (MQ11) ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Filters:
    q: str = ""
    group_id: int | None = None
    profile_id: int | None = None
    kind: str = ""
    status: str = ""
    since: datetime | None = None  # started at or after
    before: datetime | None = None  # started before


@dataclass(frozen=True)
class ListRow:
    attempt: Attempt
    student: str
    email: str


def _where(f: Filters) -> tuple[str, list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    needle = f.q.strip().casefold()
    if needle:
        clauses.append("(instr(fold(u.name), ?) > 0 OR instr(fold(u.email), ?) > 0)")
        params += [needle, needle]
    if f.group_id is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM grp_member m WHERE m.user_id = a.user_id AND m.grp_id = ?)"
        )
        params.append(f.group_id)
    if f.profile_id is not None:
        clauses.append("a.profile_id = ?")
        params.append(f.profile_id)
    if f.kind in ("practice", "real"):
        clauses.append("a.kind = ?")
        params.append(f.kind)
    if f.status in ("in_progress", "submitted", "void"):
        clauses.append("a.status = ?")
        params.append(f.status)
    if f.since is not None:
        clauses.append("a.started_at >= ?")
        params.append(to_db_time(f.since))
    if f.before is not None:
        clauses.append("a.started_at < ?")
        params.append(to_db_time(f.before))
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def search(
    conn: Connection, f: Filters, *, limit: int, offset: int
) -> tuple[int, list[ListRow]]:
    """Attempts matching the filters, newest first, with the total count."""
    where, params = _where(f)
    base = (
        " FROM attempt a JOIN profile p ON p.id = a.profile_id"
        " JOIN user u ON u.id = a.user_id" + where
    )
    total = int(conn.execute("SELECT count(*)" + base, params).fetchone()[0])
    rows = conn.execute(
        "SELECT a.*, p.name AS profile_name, u.name AS student, u.email AS email"
        + base
        + " ORDER BY a.started_at DESC, a.id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    return total, [ListRow(_attempt(r), r["student"], r["email"]) for r in rows]


def reused_recently(conn: Connection, now: datetime, days: int = 14) -> int:
    """Real attempts of the last ``days`` that reused known questions (Q4)."""
    row = conn.execute(
        "SELECT count(*) FROM attempt WHERE kind = 'real' AND status <> 'void'"
        " AND reused_known_questions > 0 AND started_at >= ?",
        (to_db_time(now - timedelta(days=days)),),
    ).fetchone()
    return int(row[0])


def long_open_untimed(conn: Connection, now: datetime, hours: int = 24) -> int:
    """Attempts with no deadline open for more than ``hours`` (§6.6)."""
    row = conn.execute(
        "SELECT count(*) FROM attempt WHERE status = 'in_progress'"
        " AND deadline_at IS NULL AND started_at < ?",
        (to_db_time(now - timedelta(hours=hours)),),
    ).fetchone()
    return int(row[0])
