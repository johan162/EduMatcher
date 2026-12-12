"""Everything an admin does to students (design §5.2, §5.3, §6.2, §9, §10.1).

Each function that changes data runs inside the caller's transaction and
writes its audit rows there, so a change and its record stand or fall
together. Functions that take several ids act on *students only*: an admin
account in the list is skipped, never changed, so a mistaken selection cannot
disable or delete an admin from this side.

Audit rows name people by id only (see ``audit``). A student is deleted for
good, with everything that refers to them, in one transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from miquiz import audit, claims, groups, sessions, settings, throttle
from miquiz.accounts import reset_password
from miquiz.csvio import MAX_NAME, ParsedCsv
from miquiz.db import Connection
from miquiz.paging import Page, paginate
from miquiz.passwords import hash_password, temporary_password
from miquiz.repo import users
from miquiz.repo.users import InvalidEmail, User, normalise_email


class StudentError(ValueError):
    """The change was refused; the message is shown to the admin."""


def _has_control_character(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _marks(ids: list[int]) -> str:
    return ",".join("?" for _ in ids)


def only_students(conn: Connection, ids: list[int]) -> list[int]:
    """The ids that belong to students, in the order given, without repeats."""
    unique = list(dict.fromkeys(ids))
    if not unique:
        return []
    found = {
        r[0]
        for r in conn.execute(
            f"SELECT id FROM user WHERE role = 'student' AND id IN ({_marks(unique)})",
            unique,
        )
    }
    return [i for i in unique if i in found]


# --- adding ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AddResult:
    user_id: int
    claim_code: str | None  # shown once; only its digest is stored


def _create_unclaimed(
    conn: Connection,
    secret: bytes,
    *,
    name: str,
    email: str,
    actor_id: int | None,
    now: datetime,
) -> tuple[int, str | None]:
    code = claims.new_code() if settings.get(conn, "require_claim_code") else None
    user_id = users.create(
        conn,
        email=email,
        name=name,
        role="student",
        status="unclaimed",
        password_hash=None,
        created_by=actor_id,
        now=now,
        claim_code_hash=None if code is None else claims.digest(secret, email, code),
    )
    return user_id, code


def add_student(
    conn: Connection,
    secret: bytes,
    *,
    name: str,
    email: str,
    group_ids: list[int],
    actor_id: int | None,
    now: datetime,
) -> AddResult:
    """Add one student. The account starts ``unclaimed``; the student sets a
    password by claiming it (design §5.2)."""
    clean_name = name.strip()
    if not clean_name:
        raise StudentError("The student needs a name.")
    if len(clean_name) > MAX_NAME:
        raise StudentError(f"The name is longer than {MAX_NAME} characters.")
    if _has_control_character(clean_name):
        raise StudentError("The name contains a control character.")
    if not email.strip():
        raise StudentError("The student needs an e-mail address.")
    try:
        address = normalise_email(email)
    except InvalidEmail:
        raise StudentError("That is not a valid e-mail address.") from None
    if users.get_by_email(conn, address) is not None:
        raise StudentError("A user with that e-mail address already exists.")
    wanted = list(dict.fromkeys(group_ids))
    for group_id in wanted:
        if groups.get(conn, group_id) is None:
            raise StudentError("One of the chosen groups does not exist.")
    user_id, code = _create_unclaimed(
        conn, secret, name=clean_name, email=address, actor_id=actor_id, now=now
    )
    for group_id in wanted:
        conn.execute(
            "INSERT INTO grp_member (grp_id, user_id) VALUES (?, ?)",
            (group_id, user_id),
        )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.create",
        target=f"user:{user_id}",
        detail={"role": "student", "source": "manual", "groups": wanted},
    )
    return AddResult(user_id=user_id, claim_code=code)


# --- the CSV import -------------------------------------------------------------------------------


@dataclass(frozen=True)
class PlanRow:
    line: int
    name: str
    email: str
    kind: Literal["new", "existing", "invalid"]
    reason: str | None
    groups: tuple[str, ...]
    adds: tuple[str, ...]  # for an existing student: groups they would join


@dataclass(frozen=True)
class ImportPlan:
    rows: list[PlanRow]
    new_groups: list[str]  # group names that do not exist yet, in file order

    def _count(self, kind: str) -> int:
        return sum(1 for r in self.rows if r.kind == kind)

    @property
    def new_count(self) -> int:
        return self._count("new")

    @property
    def existing_count(self) -> int:
        return self._count("existing")

    @property
    def invalid_count(self) -> int:
        return self._count("invalid")


def _group_ids_by_name(conn: Connection) -> dict[str, int]:
    return {
        r["name"].casefold(): r["id"] for r in conn.execute("SELECT id, name FROM grp")
    }


def plan_import(conn: Connection, parsed: ParsedCsv) -> ImportPlan:
    """Classify each row against the database without changing anything."""
    known_groups = _group_ids_by_name(conn)
    seen_new_groups: dict[str, str] = {}
    rows: list[PlanRow] = []
    for row in parsed.rows:
        if row.error is not None:
            rows.append(
                PlanRow(
                    row.line, row.name, row.email, "invalid", row.error, row.groups, ()
                )
            )
            continue
        existing = conn.execute(
            "SELECT id, role FROM user WHERE email = ?", (row.email,)
        ).fetchone()
        if existing is not None and existing["role"] == "admin":
            reason = "this e-mail belongs to an admin account"
            rows.append(
                PlanRow(
                    row.line, row.name, row.email, "invalid", reason, row.groups, ()
                )
            )
            continue
        for name in row.groups:
            if name.casefold() not in known_groups:
                seen_new_groups.setdefault(name.casefold(), name)
        if existing is None:
            rows.append(
                PlanRow(row.line, row.name, row.email, "new", None, row.groups, ())
            )
            continue
        member_of = {
            r[0].casefold()
            for r in conn.execute(
                "SELECT g.name FROM grp g JOIN grp_member m ON m.grp_id = g.id WHERE m.user_id = ?",
                (existing["id"],),
            )
        }
        adds = tuple(g for g in row.groups if g.casefold() not in member_of)
        rows.append(
            PlanRow(row.line, row.name, row.email, "existing", None, row.groups, adds)
        )
    return ImportPlan(rows=rows, new_groups=list(seen_new_groups.values()))


@dataclass(frozen=True)
class ClaimCodeItem:
    email: str
    name: str
    code: str


@dataclass(frozen=True)
class ImportResult:
    created: int
    existing: int
    invalid: int
    groups_created: list[str]
    memberships_added: int
    claim_codes: list[ClaimCodeItem]


def apply_import(
    conn: Connection,
    secret: bytes,
    parsed: ParsedCsv,
    *,
    actor_id: int | None,
    now: datetime,
) -> ImportResult:
    """Create the students and groups of a parsed file, all or nothing.

    The preview may be minutes old, so every row is classified again here,
    inside the write transaction: someone added since is "existing", not an
    error. The caller's transaction makes the whole import atomic.
    """
    known = _group_ids_by_name(conn)
    created = existing = invalid = memberships = 0
    groups_created: list[str] = []
    codes: list[ClaimCodeItem] = []

    def group_id(name: str) -> int:
        key = name.casefold()
        if key not in known:
            known[key] = groups.create(
                conn, name=name, description="", actor_id=actor_id, now=now
            )
            groups_created.append(name)
        return known[key]

    for row in parsed.rows:
        if row.error is not None:
            invalid += 1
            continue
        found = conn.execute(
            "SELECT id, role FROM user WHERE email = ?", (row.email,)
        ).fetchone()
        if found is not None and found["role"] == "admin":
            invalid += 1
            continue
        if found is None:
            user_id, code = _create_unclaimed(
                conn, secret, name=row.name, email=row.email, actor_id=actor_id, now=now
            )
            created += 1
            if code is not None:
                codes.append(ClaimCodeItem(row.email, row.name, code))
            audit.record(
                conn,
                at=now,
                actor_id=actor_id,
                action="user.create",
                target=f"user:{user_id}",
                detail={"role": "student", "source": "import"},
            )
        else:
            user_id = found["id"]
            existing += 1
        for name in row.groups:
            cur = conn.execute(
                "INSERT OR IGNORE INTO grp_member (grp_id, user_id) VALUES (?, ?)",
                (group_id(name), user_id),
            )
            memberships += cur.rowcount
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="student.import",
        target=None,
        detail={
            "created": created,
            "existing": existing,
            "invalid": invalid,
            "groups_created": len(groups_created),
            "memberships_added": memberships,
        },
    )
    return ImportResult(created, existing, invalid, groups_created, memberships, codes)


# --- listing ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Filters:
    q: str = ""
    status: str = ""
    group_id: int | None = None  # 0 means "in no group"


@dataclass(frozen=True)
class ListRow:
    id: int
    name: str
    email: str
    status: str
    groups: tuple[str, ...]
    attempts: int  # submitted, not void
    real_result: str | None  # see ``real_results``


# Sort keys are looked up here, never pasted into SQL from the request.
_SORTS = {
    "name": "fold(u.name)",
    "email": "u.email",
    "status": "CASE u.status WHEN 'active' THEN 0 WHEN 'pending' THEN 1"
    " WHEN 'unclaimed' THEN 2 ELSE 3 END",
    "created": "u.created_at",
}


SORT_KEYS = tuple(_SORTS)


def _where(filters: Filters) -> tuple[str, list[object]]:
    clauses = ["u.role = 'student'"]
    params: list[object] = []
    needle = filters.q.strip().casefold()
    if needle:
        clauses.append("(instr(fold(u.name), ?) > 0 OR instr(fold(u.email), ?) > 0)")
        params += [needle, needle]
    if filters.status:
        clauses.append("u.status = ?")
        params.append(filters.status)
    if filters.group_id is not None:
        if filters.group_id == 0:
            clauses.append(
                "NOT EXISTS (SELECT 1 FROM grp_member m WHERE m.user_id = u.id)"
            )
        else:
            clauses.append(
                "EXISTS (SELECT 1 FROM grp_member m WHERE m.user_id = u.id AND m.grp_id = ?)"
            )
            params.append(filters.group_id)
    return " WHERE " + " AND ".join(clauses), params


def matching_ids(conn: Connection, filters: Filters) -> list[int]:
    """Every student the filters match, for "select all N matching"."""
    where, params = _where(filters)
    return [
        r[0]
        for r in conn.execute(
            "SELECT u.id FROM user u" + where + " ORDER BY u.id", params
        )
    ]


def list_students(
    conn: Connection,
    filters: Filters,
    *,
    sort: str = "name",
    descending: bool = False,
    page: int = 1,
) -> tuple[list[ListRow], Page]:
    where, params = _where(filters)
    total = int(
        conn.execute("SELECT count(*) FROM user u" + where, params).fetchone()[0]
    )
    paging = paginate(total, page)
    key = _SORTS.get(sort, _SORTS["name"])
    direction = "DESC" if descending else "ASC"
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, u.status FROM user u"
        + where
        + f" ORDER BY {key} {direction}, fold(u.name), u.id LIMIT ? OFFSET ?",
        [*params, paging.limit, paging.offset],
    ).fetchall()
    ids = [r["id"] for r in rows]
    group_names = _groups_by_user(conn, ids)
    attempts = _attempt_counts(conn, ids)
    real = real_results(conn, ids)
    listing = [
        ListRow(
            id=r["id"],
            name=r["name"],
            email=r["email"],
            status=r["status"],
            groups=group_names.get(r["id"], ()),
            attempts=attempts.get(r["id"], 0),
            real_result=real[r["id"]].result if r["id"] in real else None,
        )
        for r in rows
    ]
    return listing, paging


def _groups_by_user(conn: Connection, ids: list[int]) -> dict[int, tuple[str, ...]]:
    if not ids:
        return {}
    out: dict[int, list[str]] = {}
    rows = conn.execute(
        "SELECT m.user_id, g.name FROM grp_member m JOIN grp g ON g.id = m.grp_id"
        f" WHERE m.user_id IN ({_marks(ids)}) ORDER BY fold(g.name)",
        ids,
    )
    for r in rows:
        out.setdefault(r[0], []).append(r[1])
    return {k: tuple(v) for k, v in out.items()}


def _attempt_counts(conn: Connection, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = conn.execute(
        "SELECT user_id, count(*) FROM attempt WHERE status = 'submitted'"
        f" AND user_id IN ({_marks(ids)}) GROUP BY user_id",
        ids,
    )
    return {r[0]: r[1] for r in rows}


@dataclass(frozen=True)
class RealResult:
    attempts: int  # submitted, non-void real attempts
    result: str | None  # "passed", "in progress", "failed", or None without any


def real_results(conn: Connection, ids: list[int]) -> dict[int, RealResult]:
    """A student's real result, the one rule of every page and export.

    A counted pass stands, whatever came after it (its certificate stays
    valid); otherwise an open real attempt is "in progress"; otherwise any
    submitted real attempt means "failed". Void attempts never count.
    Students without a counted real attempt are not in the result.
    """
    if not ids:
        return {}
    found: dict[int, list[tuple[str, int | None]]] = {}
    for r in conn.execute(
        "SELECT user_id, status, passed FROM attempt WHERE kind = 'real'"
        f" AND status <> 'void' AND user_id IN ({_marks(ids)})",
        ids,
    ):
        found.setdefault(r[0], []).append((r[1], r[2]))
    out: dict[int, RealResult] = {}
    for user_id, rows in found.items():
        submitted = [passed for status, passed in rows if status == "submitted"]
        if any(submitted):
            result = "passed"
        elif len(submitted) < len(rows):
            result = "in progress"
        else:
            result = "failed"
        out[user_id] = RealResult(len(submitted), result)
    return out


# --- status ----------------------------------------------------------------------------------------------


def _set_status(
    conn: Connection,
    ids: list[int],
    *,
    from_statuses: tuple[str, ...],
    action: str,
    actor_id: int | None,
    now: datetime,
    revoke: bool = False,
) -> int:
    changed = 0
    for user_id in only_students(conn, ids):
        row = conn.execute(
            "SELECT status, password_hash FROM user WHERE id = ?", (user_id,)
        ).fetchone()
        if row["status"] not in from_statuses:
            continue
        if (
            action == "user.enable"
        ):  # a disabled student who never claimed goes back to unclaimed
            new = "active" if row["password_hash"] else "unclaimed"
        elif action == "user.disable":
            new = "disabled"
        else:
            new = "active"
        conn.execute("UPDATE user SET status = ? WHERE id = ?", (new, user_id))
        if revoke:
            sessions.revoke_all(conn, user_id)
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action=action,
            target=f"user:{user_id}",
            detail={"from": row["status"], "to": new},
        )
        changed += 1
    return changed


def disable(
    conn: Connection, ids: list[int], *, actor_id: int | None, now: datetime
) -> int:
    """Disable students and end their sessions. An attempt in progress stays
    open and is graded at its deadline (design §5.3).

    A pending account is left alone: it is approved or rejected. Disabling it
    and enabling it again would otherwise make it active unapproved."""
    return _set_status(
        conn,
        ids,
        from_statuses=("active", "unclaimed"),
        action="user.disable",
        actor_id=actor_id,
        now=now,
        revoke=True,
    )


def enable(
    conn: Connection, ids: list[int], *, actor_id: int | None, now: datetime
) -> int:
    return _set_status(
        conn,
        ids,
        from_statuses=("disabled",),
        action="user.enable",
        actor_id=actor_id,
        now=now,
    )


def approve(
    conn: Connection, ids: list[int], *, actor_id: int | None, now: datetime
) -> int:
    return _set_status(
        conn,
        ids,
        from_statuses=("pending",),
        action="user.approve",
        actor_id=actor_id,
        now=now,
    )


# --- passwords and codes -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Issued:
    user_id: int
    email: str
    name: str
    password: str


def prepare_resets(conn: Connection, ids: list[int]) -> list[tuple[Issued, str]]:
    """Make temporary passwords and hash them, for students that can be reset.

    Hashing takes about 50 ms each, and the database write lock is held for
    the whole of a write transaction. Resetting 300 students in one
    transaction would block every other writer, autosaves of running exams
    included, for around 15 s. So call this *outside* a transaction (it only
    reads), then pass the result to ``apply_resets`` inside one.
    """
    prepared: list[tuple[Issued, str]] = []
    for user_id in only_students(conn, ids):
        row = conn.execute(
            "SELECT name, email, status FROM user WHERE id = ?", (user_id,)
        ).fetchone()
        if row["status"] == "pending":
            continue  # not approved yet: nothing to reset
        password = temporary_password()
        prepared.append(
            (
                Issued(user_id, row["email"], row["name"], password),
                hash_password(password),
            )
        )
    return prepared


def apply_resets(
    conn: Connection,
    prepared: list[tuple[Issued, str]],
    *,
    actor_id: int | None,
    now: datetime,
) -> list[Issued]:
    """Write prepared resets (inside the caller's transaction). A student that
    was deleted or approved-away in between is skipped."""
    done: list[Issued] = []
    for issued, hashed in prepared:
        row = conn.execute(
            "SELECT status FROM user WHERE id = ? AND role = 'student'",
            (issued.user_id,),
        ).fetchone()
        if row is None or row["status"] == "pending":
            continue
        reset_password(
            conn,
            issued.user_id,
            actor_id=actor_id,
            now=now,
            password=issued.password,
            password_hash=hashed,
        )
        done.append(issued)
    return done


def reset_passwords(
    conn: Connection, ids: list[int], *, actor_id: int | None, now: datetime
) -> list[Issued]:
    """Prepare and apply in one call. Fine for one student or a test; a bulk
    reset from a page uses ``prepare_resets`` first (see there)."""
    return apply_resets(conn, prepare_resets(conn, ids), actor_id=actor_id, now=now)


def regenerate_claim_code(
    conn: Connection,
    secret: bytes,
    user_id: int,
    *,
    actor_id: int | None,
    now: datetime,
) -> str:
    row = conn.execute(
        "SELECT email, status FROM user WHERE id = ? AND role = 'student'", (user_id,)
    ).fetchone()
    if row is None:
        raise StudentError("There is no such student.")
    if row["status"] != "unclaimed":
        raise StudentError("This student has already claimed their account.")
    code = claims.new_code()
    conn.execute(
        "UPDATE user SET claim_code_hash = ? WHERE id = ?",
        (claims.digest(secret, row["email"], code), user_id),
    )
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.claim_code",
        target=f"user:{user_id}",
        detail={"change": "regenerate"},
    )
    return code


def regenerate_claim_codes(
    conn: Connection,
    secret: bytes,
    ids: list[int],
    *,
    actor_id: int | None,
    now: datetime,
) -> list[ClaimCodeItem]:
    """New codes for the unclaimed students among ``ids``, in the order given;
    everyone else is skipped. For students imported while codes were off."""
    items: list[ClaimCodeItem] = []
    for user_id in only_students(conn, ids):
        row = conn.execute(
            "SELECT name, email, status FROM user WHERE id = ?", (user_id,)
        ).fetchone()
        if row["status"] != "unclaimed":
            continue
        code = regenerate_claim_code(conn, secret, user_id, actor_id=actor_id, now=now)
        items.append(ClaimCodeItem(row["email"], row["name"], code))
    return items


def clear_lockout(
    conn: Connection, user_id: int, *, actor_id: int | None, now: datetime
) -> None:
    row = conn.execute("SELECT email FROM user WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise StudentError("There is no such student.")
    throttle.clear_email(conn, row["email"])
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="user.clear_lockout",
        target=f"user:{user_id}",
        detail={},
    )


# --- detail -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GroupRef:
    id: int
    name: str


@dataclass(frozen=True)
class Detail:
    user: User
    groups: list[GroupRef]
    has_claim_code: bool
    recent_failures: int
    attempts: int


def get_detail(conn: Connection, user_id: int, now: datetime) -> Detail | None:
    user = users.get_by_id(conn, user_id)
    if user is None or user.role != "student":
        return None
    row = conn.execute(
        "SELECT claim_code_hash FROM user WHERE id = ?", (user_id,)
    ).fetchone()
    member_of = [
        GroupRef(r["id"], r["name"])
        for r in conn.execute(
            "SELECT g.id, g.name FROM grp g JOIN grp_member m ON m.grp_id = g.id"
            " WHERE m.user_id = ? ORDER BY fold(g.name)",
            (user_id,),
        )
    ]
    return Detail(
        user=user,
        groups=member_of,
        has_claim_code=row["claim_code_hash"] is not None,
        recent_failures=throttle.recent_failures(conn, user.email, now),
        attempts=_attempt_counts(conn, [user_id]).get(user_id, 0),
    )


# --- delete (GDPR) -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DeleteResult:
    deleted: int
    attempts: int
    skipped: int  # ids that were admins, and so were not touched


@dataclass(frozen=True)
class DeleteImpact:
    students: int
    attempts: int
    in_progress: int
    admins_skipped: int


def delete_impact(conn: Connection, ids: list[int]) -> DeleteImpact:
    """What a delete of these ids would remove, for the confirmation page."""
    unique = list(dict.fromkeys(ids))
    student_ids = only_students(conn, unique)
    admins = 0
    if unique:
        admins = int(
            conn.execute(
                f"SELECT count(*) FROM user WHERE role = 'admin' AND id IN ({_marks(unique)})",
                unique,
            ).fetchone()[0]
        )
    attempts = in_progress = 0
    if student_ids:
        row = conn.execute(
            "SELECT count(*), coalesce(sum(status = 'in_progress'), 0) FROM attempt"
            f" WHERE user_id IN ({_marks(student_ids)})",
            student_ids,
        ).fetchone()
        attempts, in_progress = int(row[0]), int(row[1])
    return DeleteImpact(len(student_ids), attempts, in_progress, admins)


def delete(
    conn: Connection,
    secret: bytes,
    ids: list[int],
    *,
    actor_id: int | None,
    now: datetime,
    bulk: bool = False,
    action: str = "user.delete",
) -> DeleteResult:
    """Delete students for good (GDPR), in the caller's single transaction.

    Removed: the account, sessions, memberships, the student's own
    assignments, grants and attempts with their items, and failed-login
    records. The audit log is then scrubbed of their e-mail and name, and one
    row per student records the deletion by a token, never the address. A
    bulk delete adds one summary row. Backups made earlier still hold the data;
    docs/operations.md says so.
    """
    unique = list(dict.fromkeys(ids))
    student_ids = only_students(conn, unique)
    skipped = len(unique) - len(student_ids) - _missing(conn, unique, student_ids)
    if not student_ids:
        return DeleteResult(0, 0, skipped)

    people: list[audit.Person] = []
    info: dict[int, tuple[str, int]] = {}
    for user_id in student_ids:
        row = conn.execute(
            "SELECT name, email, status FROM user WHERE id = ?", (user_id,)
        ).fetchone()
        n_attempts = conn.execute(
            "SELECT count(*) FROM attempt WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        people.append(audit.Person(email=row["email"], name=row["name"]))
        info[user_id] = (row["status"], int(n_attempts))

    marks = _marks(student_ids)
    # assignment.target_id has no foreign key (it is a user id or a group id), so
    # the student's own assignments are removed explicitly; the rest cascades.
    conn.execute(
        f"DELETE FROM assignment WHERE scope = 'student' AND target_id IN ({marks})",
        student_ids,
    )
    for person in people:
        throttle.clear_email(conn, person.email)
    conn.execute(f"DELETE FROM user WHERE id IN ({marks})", student_ids)
    audit.scrub(conn, people, secret)

    total_attempts = 0
    for user_id, person in zip(student_ids, people, strict=True):
        status, n_attempts = info[user_id]
        total_attempts += n_attempts
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action=action,
            target=f"user:{user_id}",
            detail={
                "status": status,
                "attempts": n_attempts,
                "person": audit.redaction_token(secret, person.email),
            },
        )
    if bulk:
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="bulk.delete",
            target=None,
            detail={
                "students": len(student_ids),
                "attempts": total_attempts,
                "skipped_admins": skipped,
            },
        )
    return DeleteResult(len(student_ids), total_attempts, skipped)


def _missing(conn: Connection, unique: list[int], student_ids: list[int]) -> int:
    """How many of ``unique`` are neither students nor any user at all."""
    others = [i for i in unique if i not in set(student_ids)]
    if not others:
        return 0
    present = int(
        conn.execute(
            f"SELECT count(*) FROM user WHERE id IN ({_marks(others)})", others
        ).fetchone()[0]
    )
    return len(others) - present


def reject(
    conn: Connection,
    secret: bytes,
    ids: list[int],
    *,
    actor_id: int | None,
    now: datetime,
) -> int:
    """Reject pending registrations: the accounts are deleted (they have no
    attempts), so the person can register again later (design §5.2). Other
    accounts in ``ids`` are left alone. Returns how many were rejected."""
    unique = only_students(conn, ids)
    pending = [
        i
        for i in unique
        if conn.execute("SELECT status FROM user WHERE id = ?", (i,)).fetchone()[0]
        == "pending"
    ]
    if not pending:
        return 0
    return delete(
        conn, secret, pending, actor_id=actor_id, now=now, action="user.reject"
    ).deleted
