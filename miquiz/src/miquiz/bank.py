"""Question-bank import: validation, versions and activation (design §4.1).

An upload is the pair ``questions.json`` + ``answers.json``. ``validate``
checks it in three stages, and each stage runs only on what passed the one
before, so one root cause does not bury the report in follow-on errors:

1. per file: the 5 MB limit, UTF-8, JSON;
2. per file: its JSON Schema (Draft 2020-12, shipped in ``schemas/``);
3. across both files, once both match their schemas: the cross-checks of
   design §4.1 step 2, one rule name each.

Every stage collects all of its errors instead of stopping at the first, so
an admin can fix a bank in one round. Messages about ``answers.json`` never
quote its content: that is the confidential answer key, and the messages
reach the terminal and the web page.

A version is identified by ``pair_sha256``. Importing a pair that is already
stored changes nothing; importing and activating happen in one transaction,
together with their audit rows.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from importlib.resources import files
from typing import Any, Literal, cast

import jsonschema

from miquiz import audit
from miquiz.db import Connection, from_db_time, to_db_time, transaction

MAX_FILE_BYTES = 5 * 1024 * 1024
_MAX_MESSAGE = 300  # schema messages quote the value; keep a long text short
# A bank file nests about 6 levels deep. The json module parses far deeper
# input, but jsonschema recurses over it and overflows the stack.
MAX_DEPTH = 32

Document = Literal["questions", "answers"]

# The renderer replaces these with letters (render.py); anything shaped like a
# statement id counts, so a typo such as {KC-01-06-7} is caught here.
PLACEHOLDER = re.compile(r"\{([A-Z]{2}(?:-\d+)+)\}")


@dataclass(frozen=True)
class Error:
    """One problem with an upload: which rule, which question (if any), why."""

    rule: str
    question_id: str | None
    message: str

    def __str__(self) -> str:
        where = f" [{self.question_id}]" if self.question_id else ""
        return f"{self.rule}{where}: {self.message}"


class BankRejected(Exception):
    """The upload failed validation; ``errors`` lists every problem found."""

    def __init__(self, errors: list[Error]) -> None:
        super().__init__(f"{len(errors)} problem(s) in the question bank")
        self.errors = errors


class UnknownBankVersion(LookupError):
    """No bank version has the given id."""


class BankInUse(Exception):
    """The version cannot be deleted; the message says why."""


@dataclass(frozen=True)
class ImportResult:
    version_id: int
    created: bool  # False: the identical pair was already stored
    activated: bool  # True only if this call made the version active
    book_version: str
    n_questions: int


@dataclass(frozen=True)
class BankVersion:
    """A stored version; the texts are exactly the uploaded files."""

    id: int
    sha256: str
    book_version: str
    n_questions: int
    questions_json: str
    answers_json: str
    uploaded_by: int | None
    uploaded_at: datetime


# --- schemas ----------------------------------------------------------------------


def load_schema(document: Document) -> dict[str, Any]:
    """The JSON Schema for one of the two files, from the package data."""
    resource = files("miquiz").joinpath("schemas", f"{document}.schema.json")
    return cast(dict[str, Any], json.loads(resource.read_text(encoding="utf-8")))


@cache
def _validator(document: Document) -> Any:
    return jsonschema.Draft202012Validator(load_schema(document))


def _question_id_at(document: Document, doc: object, path: list[object]) -> str | None:
    """The question an error path points into, if it points into one."""
    key, id_field = (
        ("questions", "id") if document == "questions" else ("answers", "question_id")
    )
    if len(path) < 2 or path[0] != key or not isinstance(path[1], int):
        return None
    try:
        value = cast(Any, doc)[key][path[1]][id_field]
    except KeyError, IndexError, TypeError:
        return None
    return value if isinstance(value, str) else None


def _answers_message(error: Any) -> str:
    """Describe a schema error in answers.json without quoting the file.

    jsonschema's own messages start with the offending value, which in this
    file can be an explanation or the correct flags. Only the schema side
    (the expected type, bounds, names) is quoted here.
    """
    validator, expected = str(error.validator), error.validator_value
    if validator in {"required", "additionalProperties", "const"}:
        return str(error.message)  # these quote property names or the schema
    phrases = {
        "type": f"must be of type {json.dumps(expected)}",
        "enum": f"must be one of {json.dumps(expected)}",
        "pattern": f"must match {expected}",
        "minimum": f"must be at least {expected}",
        "maximum": f"must be at most {expected}",
        "minItems": f"must have at least {expected} items",
        "maxItems": f"must have at most {expected} items",
        "minLength": f"must be at least {expected} characters long",
    }
    return phrases.get(validator, f"does not satisfy the schema rule {validator!r}")


def schema_errors(document: Document, doc: object) -> list[Error]:
    """Every JSON Schema error of one parsed file, as ``schema`` errors."""
    errors: list[Error] = []
    for error in _validator(document).iter_errors(doc):
        path = list(error.absolute_path)
        where = "/".join(str(p) for p in path)
        if document == "answers":
            text = _answers_message(error)
        else:
            text = str(error.message)
            if len(text) > _MAX_MESSAGE:
                text = text[: _MAX_MESSAGE - 1] + "…"
        prefix = f"{document}.json: {where}: " if where else f"{document}.json: "
        errors.append(
            Error("schema", _question_id_at(document, doc, path), prefix + text)
        )
    return errors


# --- validation -------------------------------------------------------------------


def _depth(doc: object) -> int:
    """Nesting depth of a parsed document, without recursion."""
    deepest, stack = 0, [(doc, 1)]
    while stack:
        node, level = stack.pop()
        children: list[object]
        if isinstance(node, dict):
            children = list(cast(dict[str, object], node).values())
        elif isinstance(node, list):
            children = cast(list[object], node)
        else:
            continue
        deepest = max(deepest, level)
        if deepest > MAX_DEPTH:
            break
        stack += [(child, level + 1) for child in children]
    return deepest


def _reject_constant(name: str) -> object:
    raise ValueError(f"{name} is not allowed in JSON")


def _parse(document: Document, data: bytes) -> tuple[object, list[Error]]:
    name = f"{document}.json"
    if len(data) > MAX_FILE_BYTES:
        limit = MAX_FILE_BYTES // (1024 * 1024)
        return None, [
            Error("size", None, f"{name} is larger than the {limit} MB limit")
        ]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        message = f"{name} is not UTF-8 text (invalid byte at offset {exc.start})"
        return None, [Error("encoding", None, message)]
    try:
        doc = json.loads(text, parse_constant=_reject_constant)
        if _depth(doc) <= MAX_DEPTH:
            return doc, []
        message = f"{name} is nested too deeply (more than {MAX_DEPTH} levels)"
    except json.JSONDecodeError as exc:
        where = f"line {exc.lineno}, column {exc.colno}"
        message = f"{name} is not valid JSON: {exc.msg} ({where})"
    except ValueError as exc:  # NaN, Infinity
        message = f"{name} is not valid JSON: {exc}"
    except RecursionError:
        message = f"{name} is nested too deeply to parse"
    return None, [Error("json", None, message)]


def _cross_check(questions_doc: Any, answers_doc: Any) -> list[Error]:
    """The rules a schema cannot express (design §4.1 step 2)."""
    errors: list[Error] = []

    area_ids: set[str] = set()
    for area in questions_doc["areas"]:
        if area["id"] in area_ids:
            errors.append(
                Error("duplicate-area", None, f"area {area['id']!r} is listed twice")
            )
        area_ids.add(area["id"])

    conventions = questions_doc["conventions"]
    questions: dict[str, Any] = {}
    for question in questions_doc["questions"]:
        qid = question["id"]
        if qid in questions:
            errors.append(
                Error("duplicate-question", qid, "the question id is used twice")
            )
            continue
        questions[qid] = question
        if question["area"] not in area_ids:
            errors.append(
                Error(
                    "unknown-area",
                    qid,
                    f"area {question['area']!r} is not listed in areas",
                )
            )
        box = question["conventions"]
        if box is not None and box not in conventions:
            errors.append(
                Error(
                    "undefined-conventions",
                    qid,
                    f"conventions {box!r} has no text in the conventions map",
                )
            )

    answers: dict[str, Any] = {}
    for answer in answers_doc["answers"]:
        qid = answer["question_id"]
        if qid in answers:
            errors.append(
                Error("duplicate-answer", qid, "answers.json has two answers for it")
            )
            continue
        answers[qid] = answer
        if qid not in questions:
            errors.append(
                Error(
                    "unknown-answer",
                    qid,
                    "answers.json answers a question that "
                    "questions.json does not have",
                )
            )

    for qid, question in questions.items():
        answer = answers.get(qid)
        if answer is None:
            errors.append(Error("missing-answer", qid, "answers.json has no answer"))
            continue
        ids = [s["id"] for s in question["statements"]]
        answered = [s["statement_id"] for s in answer["statements"]]
        if len(set(ids)) != len(ids) or sorted(ids) != sorted(answered):
            errors.append(
                Error(
                    "statement-ids",
                    qid,
                    f"statement ids do not match one to one: questions.json has "
                    f"{', '.join(ids)}; answers.json has {', '.join(answered)}",
                )
            )
        n_correct = sum(1 for s in answer["statements"] if s["correct"])
        if n_correct == 0:
            errors.append(
                Error("no-correct-statement", qid, "no statement is marked correct")
            )
        elif answer["max_points"] != n_correct:
            errors.append(
                Error(
                    "max-points",
                    qid,
                    "max_points must equal the number of correct statements",
                )
            )
        texts = [("note", answer["note"])] + [
            (f"explanation of {s['statement_id']}", s["explanation"])
            for s in answer["statements"]
        ]
        for where, text in texts:
            for ref in PLACEHOLDER.findall(text or ""):
                if ref not in ids:
                    errors.append(
                        Error(
                            "placeholder",
                            qid,
                            f"{{{ref}}} in the {where} is not a statement of "
                            "this question",
                        )
                    )
    return errors


def _check(questions: bytes, answers: bytes) -> tuple[list[Error], tuple[Any, Any]]:
    errors: list[Error] = []
    docs: list[object] = []
    schema_ok = True
    for document, data in (("questions", questions), ("answers", answers)):
        document = cast(Document, document)
        doc, parse_errors = _parse(document, data)
        errors += parse_errors
        if parse_errors:
            schema_ok = False
        else:
            found = schema_errors(document, doc)
            errors += found
            schema_ok = schema_ok and not found
        docs.append(doc)
    if schema_ok:
        errors += _cross_check(docs[0], docs[1])
    return errors, (docs[0], docs[1])


def validate(questions: bytes, answers: bytes) -> list[Error]:
    """Every problem with an upload, in the order of the three stages; [] if none."""
    return _check(questions, answers)[0]


# --- versions ---------------------------------------------------------------------


def pair_sha256(questions: bytes, answers: bytes) -> str:
    """The identity of a pair: a hash of the two file hashes, in order.

    Hashing the hashes, not the concatenation, keeps the file boundary: moving
    bytes from the end of one file to the start of the other is a new pair.
    """
    inner = hashlib.sha256(questions).digest() + hashlib.sha256(answers).digest()
    return hashlib.sha256(inner).hexdigest()


def _target(version_id: int) -> str:
    return f"bank_version:{version_id}"


def _activate_in(
    conn: Connection, version_id: int, *, now: datetime, actor_id: int | None
) -> bool:
    """Make ``version_id`` the only active version; caller holds the transaction."""
    row = conn.execute(
        "SELECT active, sha256, book_version, n_questions FROM bank_version"
        " WHERE id = ?",
        (version_id,),
    ).fetchone()
    if row is None:
        raise UnknownBankVersion(f"no bank version {version_id}")
    if row["active"]:
        return False
    # Clear first: the one_active_bank index is checked per statement.
    conn.execute("UPDATE bank_version SET active = 0 WHERE active = 1")
    conn.execute("UPDATE bank_version SET active = 1 WHERE id = ?", (version_id,))
    audit.record(
        conn,
        at=now,
        actor_id=actor_id,
        action="bank.activate",
        target=_target(version_id),
        detail={
            "sha256": row["sha256"],
            "book_version": row["book_version"],
            "n_questions": row["n_questions"],
        },
    )
    return True


def import_bank(
    conn: Connection,
    questions: bytes,
    answers: bytes,
    *,
    now: datetime,
    uploaded_by: int | None,
    activate: bool = False,
) -> ImportResult:
    """Validate and store a pair, and optionally activate it, in one transaction.

    Raises ``BankRejected`` (nothing written) if validation fails. An identical
    pair already stored is reused: nothing is written unless ``activate`` asks
    for a version that is not active yet. ``uploaded_by`` is None for the CLI.
    """
    errors, (questions_doc, _) = _check(questions, answers)
    if errors:
        raise BankRejected(errors)
    sha = pair_sha256(questions, answers)
    with transaction(conn):
        row = conn.execute(
            "SELECT id, book_version, n_questions FROM bank_version WHERE sha256 = ?",
            (sha,),
        ).fetchone()
        if row is not None:
            version_id, created = int(row["id"]), False
            book_version, n_questions = str(row["book_version"]), int(
                row["n_questions"]
            )
        else:
            book_version = str(questions_doc["book_version"])
            n_questions = len(questions_doc["questions"])
            cur = conn.execute(
                "INSERT INTO bank_version (sha256, book_version, questions_json,"
                " answers_json, n_questions, active, uploaded_by, uploaded_at)"
                " VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    sha,
                    book_version,
                    questions.decode("utf-8"),
                    answers.decode("utf-8"),
                    n_questions,
                    uploaded_by,
                    to_db_time(now),
                ),
            )
            assert cur.lastrowid is not None
            version_id, created = cur.lastrowid, True
            audit.record(
                conn,
                at=now,
                actor_id=uploaded_by,
                action="bank.upload",
                target=_target(version_id),
                detail={
                    "sha256": sha,
                    "book_version": book_version,
                    "n_questions": n_questions,
                },
            )
        activated = activate and _activate_in(
            conn, version_id, now=now, actor_id=uploaded_by
        )
    return ImportResult(
        version_id=version_id,
        created=created,
        activated=activated,
        book_version=book_version,
        n_questions=n_questions,
    )


def activate(
    conn: Connection, version_id: int, *, now: datetime, actor_id: int | None
) -> bool:
    """Make a stored version the only active one; False if it already was.

    New attempts draw from the active version (design §4.1 step 5). Raises
    ``UnknownBankVersion`` for an id that does not exist.
    """
    with transaction(conn):
        return _activate_in(conn, version_id, now=now, actor_id=actor_id)


def _count_attempts(conn: Connection, version_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM attempt WHERE bank_version_id = ?", (version_id,)
    ).fetchone()
    return int(row[0])


def why_kept(*, active: bool, attempts: int) -> str | None:
    """Why a version cannot be deleted, or None if it can.

    Every attempt counts, whatever its status: a voided or unfinished exam
    still says which questions the student was given.
    """
    if active:
        return "It is the active version. Activate another version first."
    if attempts:
        exams = "1 exam was" if attempts == 1 else f"{attempts} exams were"
        return f"{exams} drawn from it, so students' results depend on it."
    return None


def delete(
    conn: Connection, version_id: int, *, now: datetime, actor_id: int | None
) -> None:
    """Delete a stored version that is not active and that no exam has used.

    The check and the delete are one transaction, so an exam cannot start in
    between. Raises ``UnknownBankVersion`` or ``BankInUse``, changing nothing.
    """
    with transaction(conn):
        row = conn.execute(
            "SELECT active, sha256, book_version, n_questions FROM bank_version"
            " WHERE id = ?",
            (version_id,),
        ).fetchone()
        if row is None:
            raise UnknownBankVersion(f"no bank version {version_id}")
        reason = why_kept(
            active=bool(row["active"]), attempts=_count_attempts(conn, version_id)
        )
        if reason is not None:
            raise BankInUse(reason)
        conn.execute("DELETE FROM bank_version WHERE id = ?", (version_id,))
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="bank.delete",
            target=_target(version_id),
            detail={
                "sha256": row["sha256"],
                "book_version": row["book_version"],
                "n_questions": row["n_questions"],
            },
        )


def active_version(conn: Connection) -> BankVersion | None:
    """The version new attempts draw from, or None before the first activation."""
    row = conn.execute(
        "SELECT id, sha256, book_version, n_questions, questions_json, answers_json,"
        " uploaded_by, uploaded_at FROM bank_version WHERE active = 1"
    ).fetchone()
    if row is None:
        return None
    return BankVersion(
        id=row["id"],
        sha256=row["sha256"],
        book_version=row["book_version"],
        n_questions=row["n_questions"],
        questions_json=row["questions_json"],
        answers_json=row["answers_json"],
        uploaded_by=row["uploaded_by"],
        uploaded_at=from_db_time(row["uploaded_at"]),
    )


@dataclass(frozen=True)
class VersionRow:
    """One stored version for the *Question bank* page."""

    id: int
    sha256: str
    book_version: str
    n_questions: int
    active: bool
    uploaded_by: str | None  # the admin's name; None for the CLI or a deleted admin
    uploaded_at: datetime
    attempts: int  # exams drawn from it, of any status

    @property
    def deletable(self) -> bool:
        return why_kept(active=self.active, attempts=self.attempts) is None


def list_versions(conn: Connection) -> list[VersionRow]:
    """Every stored version, newest first."""
    rows = conn.execute(
        "SELECT b.id, b.sha256, b.book_version, b.n_questions, b.active,"
        " u.name AS uploader, b.uploaded_at,"
        " (SELECT COUNT(*) FROM attempt a WHERE a.bank_version_id = b.id) AS attempts"
        " FROM bank_version b"
        " LEFT JOIN user u ON u.id = b.uploaded_by ORDER BY b.id DESC"
    )
    return [
        VersionRow(
            r["id"],
            r["sha256"],
            r["book_version"],
            r["n_questions"],
            bool(r["active"]),
            r["uploader"],
            from_db_time(r["uploaded_at"]),
            int(r["attempts"]),
        )
        for r in rows
    ]


def get_version(conn: Connection, version_id: int) -> BankVersion | None:
    row = conn.execute(
        "SELECT id, sha256, book_version, n_questions, questions_json, answers_json,"
        " uploaded_by, uploaded_at FROM bank_version WHERE id = ?",
        (version_id,),
    ).fetchone()
    if row is None:
        return None
    return BankVersion(
        id=row["id"],
        sha256=row["sha256"],
        book_version=row["book_version"],
        n_questions=row["n_questions"],
        questions_json=row["questions_json"],
        answers_json=row["answers_json"],
        uploaded_by=row["uploaded_by"],
        uploaded_at=from_db_time(row["uploaded_at"]),
    )
