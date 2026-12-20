"""Bank import: limits, schemas, cross-checks, versions and activation (design §4.1)."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from miquiz import audit
from miquiz import bank as bank_lib  # the conftest fixture is called ``bank``
from miquiz.bank import MAX_FILE_BYTES, BankRejected, Error, UnknownBankVersion
from miquiz.db import Connection, to_db_time
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_user

SCHEMAS = Path(__file__).resolve().parents[1] / "src" / "miquiz" / "schemas"
QUESTION_BANK = (
    Path(__file__).resolve().parents[2]
    / "docs-exchange-intro"
    / "knowledge-check"
    / "question-bank"
)
needs_question_bank = pytest.mark.skipif(
    not QUESTION_BANK.is_dir(), reason="outside the EduMatcher repository (D1)"
)

Doc = dict[str, Any]
Mutation = Callable[[Doc, Doc], None]


def dumps(doc: Doc) -> bytes:
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


def pair(bank_files: SyntheticBank) -> tuple[bytes, bytes]:
    return bank_files.questions_path.read_bytes(), bank_files.answers_path.read_bytes()


def mutated(bank_files: SyntheticBank, change: Mutation) -> tuple[bytes, bytes]:
    questions = copy.deepcopy(bank_files.questions)
    answers = copy.deepcopy(bank_files.answers)
    change(questions, answers)
    return dumps(questions), dumps(answers)


def rules(errors: list[Error]) -> set[str]:
    return {e.rule for e in errors}


def count(db: Connection, table: str) -> int:
    return int(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])


# --- the shipped schemas ------------------------------------------------------------


@needs_question_bank
@pytest.mark.parametrize("name", ["questions.schema.json", "answers.schema.json"])
def test_shipped_schemas_match_the_question_bank(name: str) -> None:
    assert (SCHEMAS / name).read_bytes() == (QUESTION_BANK / name).read_bytes()


@pytest.mark.parametrize("document", ["questions", "answers"])
def test_shipped_schemas_load_from_the_package(document: bank_lib.Document) -> None:
    schema = bank_lib.load_schema(document)
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    expected = "1.1" if document == "questions" else "1.0"
    assert schema["properties"]["schema_version"]["const"] == expected


def test_synthetic_bank_passes_both_schemas(bank: SyntheticBank) -> None:
    assert bank_lib.schema_errors("questions", bank.questions) == []
    assert bank_lib.schema_errors("answers", bank.answers) == []


@needs_question_bank
def test_real_questions_pass_the_shipped_schema() -> None:
    real = json.loads((QUESTION_BANK / "questions.json").read_text(encoding="utf-8"))
    assert bank_lib.schema_errors("questions", real) == []


def test_synthetic_pair_passes_full_validation(bank: SyntheticBank) -> None:
    assert bank_lib.validate(*pair(bank)) == []


# --- size, encoding and JSON ----------------------------------------------------------


def test_files_up_to_the_size_limit_are_accepted(bank: SyntheticBank) -> None:
    questions, answers = pair(bank)
    padded = questions + b" " * (MAX_FILE_BYTES - len(questions))  # still JSON
    assert len(padded) == MAX_FILE_BYTES
    assert bank_lib.validate(padded, answers) == []


def test_a_file_above_the_size_limit_is_rejected(bank: SyntheticBank) -> None:
    questions, answers = pair(bank)
    big = answers + b" " * (MAX_FILE_BYTES + 1 - len(answers))
    [error] = bank_lib.validate(questions, big)
    assert (error.rule, error.question_id) == ("size", None)
    assert "answers.json" in error.message and "5 MB" in error.message


def test_non_utf8_and_invalid_json_are_reported_for_both_files() -> None:
    errors = bank_lib.validate(b"\xff\xfe{}", b'{"answers": [')
    assert [(e.rule, e.question_id) for e in errors] == [
        ("encoding", None),
        ("json", None),
    ]
    assert "questions.json" in errors[0].message and "UTF-8" in errors[0].message
    assert "answers.json" in errors[1].message and "line 1" in errors[1].message


def test_one_broken_file_still_gets_the_other_schema_checked(
    bank: SyntheticBank,
) -> None:
    answers = copy.deepcopy(bank.answers)
    answers["schema_version"] = "2.0"
    errors = bank_lib.validate(b"not json", dumps(answers))
    assert [e.rule for e in errors] == ["json", "schema"]
    assert "answers.json" in errors[1].message


# --- schema errors --------------------------------------------------------------------


def test_schema_errors_name_the_file_path_and_question(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        q["questions"][3]["difficulty"] = "Tricky"
        a["answers"][5]["max_points"] = 9

    errors = bank_lib.validate(*mutated(bank, change))
    assert rules(errors) == {"schema"}
    by_file = {e.message.split(":")[0]: e for e in errors}
    q_error, a_error = by_file["questions.json"], by_file["answers.json"]
    assert q_error.question_id == bank.questions["questions"][3]["id"]
    assert "questions/3/difficulty" in q_error.message
    assert "'Tricky' is not one of" in q_error.message
    assert a_error.question_id == bank.answers["answers"][5]["question_id"]
    assert "answers/5/max_points" in a_error.message


def test_the_old_questions_schema_is_rejected(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        q["schema_version"] = "1.0"
        del q["conventions"]

    errors = bank_lib.validate(*mutated(bank, change))
    assert rules(errors) == {"schema"}
    assert all(e.question_id is None for e in errors)
    text = " ".join(e.message for e in errors)
    assert "'1.1' was expected" in text
    assert "'conventions' is a required property" in text


def test_schema_errors_skip_the_cross_checks(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        q["questions"].append(copy.deepcopy(q["questions"][0]))  # duplicate id
        q["questions"][1]["title"] = ""  # schema: minLength 1

    errors = bank_lib.validate(*mutated(bank, change))
    assert rules(errors) == {"schema"}


# --- cross-checks, one failing test per rule ------------------------------------------


def dup_question(q: Doc, a: Doc) -> None:
    q["questions"].append(copy.deepcopy(q["questions"][4]))


def drop_answer(q: Doc, a: Doc) -> None:
    del a["answers"][4]


def dup_answer(q: Doc, a: Doc) -> None:
    a["answers"].append(copy.deepcopy(a["answers"][4]))


def stray_answer(q: Doc, a: Doc) -> None:
    extra = copy.deepcopy(a["answers"][4])
    extra["question_id"] = "KC-99-99"
    for k, s in enumerate(extra["statements"], 1):
        s["statement_id"] = f"KC-99-99-{k}"
    a["answers"].append(extra)


def wrong_statement_id(q: Doc, a: Doc) -> None:
    a["answers"][4]["statements"][4]["statement_id"] = q["questions"][0]["statements"][
        4
    ]["id"]


def no_correct(q: Doc, a: Doc) -> None:
    for s in a["answers"][4]["statements"]:
        s["correct"] = False


def bad_max_points(q: Doc, a: Doc) -> None:
    answer = a["answers"][4]
    answer["max_points"] = 1 + answer["max_points"] % 5


def dup_area(q: Doc, a: Doc) -> None:
    q["areas"].append(copy.deepcopy(q["areas"][0]))


def unlisted_area(q: Doc, a: Doc) -> None:
    q["areas"] = [x for x in q["areas"] if x["id"] != q["questions"][4]["area"]]


def undefined_conventions(q: Doc, a: Doc) -> None:
    q["conventions"] = {}
    q["questions"][4]["conventions"] = "implied-spread"


def foreign_placeholder_in_note(q: Doc, a: Doc) -> None:
    other = q["questions"][0]["id"]
    a["answers"][4]["note"] = f"Compare {{{other}-2}} with the rest."


def unknown_placeholder_in_explanation(q: Doc, a: Doc) -> None:
    qid = q["questions"][4]["id"]
    a["answers"][4]["statements"][1]["explanation"] = f"See {{{qid}-7}}."


@pytest.mark.parametrize(
    ("change", "rule", "position"),
    [
        (dup_question, "duplicate-question", "q"),
        (drop_answer, "missing-answer", "q"),
        (dup_answer, "duplicate-answer", "q"),
        (stray_answer, "unknown-answer", None),
        (wrong_statement_id, "statement-ids", "q"),
        (no_correct, "no-correct-statement", "q"),
        (bad_max_points, "max-points", "q"),
        (dup_area, "duplicate-area", None),
        (unlisted_area, "unknown-area", "q"),
        (undefined_conventions, "undefined-conventions", "q"),
        (foreign_placeholder_in_note, "placeholder", "q"),
        (unknown_placeholder_in_explanation, "placeholder", "q"),
    ],
)
def test_each_cross_check_names_its_rule_and_question(
    bank: SyntheticBank, change: Mutation, rule: str, position: str | None
) -> None:
    errors = bank_lib.validate(*mutated(bank, change))
    matching = [e for e in errors if e.rule == rule]
    assert matching, errors
    expected_id = bank.questions["questions"][4]["id"] if position else None
    if change is stray_answer:
        expected_id = "KC-99-99"
    if change is dup_area:
        assert all(e.question_id is None for e in matching)
    else:
        assert expected_id in {e.question_id for e in matching}
    assert all(e.message for e in matching)


def test_no_correct_statement_is_not_also_a_max_points_error(
    bank: SyntheticBank,
) -> None:
    errors = bank_lib.validate(*mutated(bank, no_correct))
    assert rules(errors) == {"no-correct-statement"}


def test_all_cross_check_errors_are_collected(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        for mutation in (drop_answer, dup_area, undefined_conventions):
            mutation(q, a)

    errors = bank_lib.validate(*mutated(bank, change))
    assert rules(errors) == {
        "missing-answer",
        "duplicate-area",
        "undefined-conventions",
    }
    # The 15 implied-orders questions plus question 4, which now names a box.
    assert len([e for e in errors if e.rule == "undefined-conventions"]) == 16


def test_error_text_names_rule_and_question() -> None:
    assert str(Error("max-points", "KC-01-02", "is 3")) == "max-points [KC-01-02]: is 3"
    assert str(Error("size", None, "too big")) == "size: too big"


# --- identity, import, dedupe, activation ---------------------------------------------


def test_pair_sha256_hashes_the_two_file_hashes() -> None:
    q, a = b'{"q": 1}', b'{"a": 1}'
    expected = hashlib.sha256(
        hashlib.sha256(q).digest() + hashlib.sha256(a).digest()
    ).hexdigest()
    assert bank_lib.pair_sha256(q, a) == expected
    assert bank_lib.pair_sha256(a, q) != expected  # the order matters
    # Moving bytes between the files changes the identity, unlike a plain
    # hash of the concatenation.
    assert bank_lib.pair_sha256(b"ab", b"c") != bank_lib.pair_sha256(b"a", b"bc")


def audit_rows(db: Connection) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in db.execute(
            "SELECT at, actor_id, action, target, detail_json FROM audit ORDER BY id"
        )
    ]


def test_import_stores_the_texts_as_uploaded(
    db: Connection, bank: SyntheticBank
) -> None:
    questions, answers = pair(bank)
    questions = questions.replace(b"\n", b"\r\n")  # any byte-level detail is kept
    result = bank_lib.import_bank(
        db, questions, answers, now=FROZEN_AT, uploaded_by=None
    )
    assert result == bank_lib.ImportResult(
        version_id=result.version_id,
        created=True,
        activated=False,
        book_version="1.0.0",
        n_questions=60,
    )
    row = db.execute(
        "SELECT * FROM bank_version WHERE id = ?", (result.version_id,)
    ).fetchone()
    assert row["sha256"] == bank_lib.pair_sha256(questions, answers)
    assert row["questions_json"] == questions.decode("utf-8")
    assert row["answers_json"] == answers.decode("utf-8")
    assert (row["book_version"], row["n_questions"], row["active"]) == ("1.0.0", 60, 0)
    assert (row["uploaded_by"], row["uploaded_at"]) == (None, to_db_time(FROZEN_AT))
    assert bank_lib.active_version(db) is None


def test_import_writes_an_audit_row_without_answer_content(
    db: Connection, bank: SyntheticBank
) -> None:
    admin = make_user(db, "admin@example.org", role="admin")
    result = bank_lib.import_bank(db, *pair(bank), now=FROZEN_AT, uploaded_by=admin)
    sha = bank_lib.pair_sha256(*pair(bank))
    detail = json.dumps(
        {"book_version": "1.0.0", "n_questions": 60, "sha256": sha},
        sort_keys=True,
        separators=(",", ":"),
    )
    target = f"bank_version:{result.version_id}"
    assert audit_rows(db) == [
        (to_db_time(FROZEN_AT), admin, "bank.upload", target, detail)
    ]
    uploaded_by = db.execute("SELECT uploaded_by FROM bank_version").fetchone()[0]
    assert uploaded_by == admin


def test_reimporting_the_same_pair_creates_nothing(
    db: Connection, bank: SyntheticBank
) -> None:
    first = bank_lib.import_bank(db, *pair(bank), now=FROZEN_AT, uploaded_by=None)
    later = FROZEN_AT + timedelta(days=1)
    again = bank_lib.import_bank(db, *pair(bank), now=later, uploaded_by=None)
    assert (again.version_id, again.created, again.activated) == (
        first.version_id,
        False,
        False,
    )
    assert (again.book_version, again.n_questions) == ("1.0.0", 60)
    assert count(db, "bank_version") == 1
    assert len(audit_rows(db)) == 1


def test_import_and_activate(db: Connection, bank: SyntheticBank) -> None:
    result = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    )
    assert (result.created, result.activated) == (True, True)
    active = bank_lib.active_version(db)
    assert active is not None
    assert (active.id, active.book_version, active.n_questions) == (
        result.version_id,
        "1.0.0",
        60,
    )
    assert active.questions_json == bank.questions_path.read_text(encoding="utf-8")
    assert active.answers_json == bank.answers_path.read_text(encoding="utf-8")
    assert active.sha256 == bank_lib.pair_sha256(*pair(bank))
    assert (active.uploaded_by, active.uploaded_at) == (None, FROZEN_AT)
    assert [r[2] for r in audit_rows(db)] == ["bank.upload", "bank.activate"]


def second_pair(bank_files: SyntheticBank) -> tuple[bytes, bytes]:
    def change(q: Doc, a: Doc) -> None:
        q["book_version"] = "1.1.0"

    return mutated(bank_files, change)


def test_activation_is_exclusive(db: Connection, bank: SyntheticBank) -> None:
    first = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    )
    second = bank_lib.import_bank(
        db, *second_pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    )
    actives = [r[0] for r in db.execute("SELECT id FROM bank_version WHERE active")]
    assert actives == [second.version_id]
    assert bank_lib.activate(db, first.version_id, now=FROZEN_AT, actor_id=None)
    actives = [r[0] for r in db.execute("SELECT id FROM bank_version WHERE active")]
    assert actives == [first.version_id]
    active = bank_lib.active_version(db)
    assert active is not None and active.book_version == "1.0.0"


def test_reimport_with_activate_activates_the_existing_version(
    db: Connection, bank: SyntheticBank
) -> None:
    first = bank_lib.import_bank(db, *pair(bank), now=FROZEN_AT, uploaded_by=None)
    again = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    )
    assert (again.version_id, again.created, again.activated) == (
        first.version_id,
        False,
        True,
    )
    assert [r[2] for r in audit_rows(db)] == ["bank.upload", "bank.activate"]
    once_more = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    )
    assert (once_more.created, once_more.activated) == (False, False)
    assert len(audit_rows(db)) == 2


def test_activate_audits_the_change_and_ignores_a_no_op(
    db: Connection, bank: SyntheticBank
) -> None:
    admin = make_user(db, "admin@example.org", role="admin")
    version = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None
    ).version_id
    later = FROZEN_AT + timedelta(hours=1)
    assert bank_lib.activate(db, version, now=later, actor_id=admin) is True
    assert bank_lib.activate(db, version, now=later, actor_id=admin) is False
    [_, activation] = audit_rows(db)
    assert activation[:4] == (
        to_db_time(later),
        admin,
        "bank.activate",
        f"bank_version:{version}",
    )
    assert json.loads(activation[4]) == {
        "book_version": "1.0.0",
        "n_questions": 60,
        "sha256": bank_lib.pair_sha256(*pair(bank)),
    }


def test_activating_an_unknown_version_changes_nothing(
    db: Connection, bank: SyntheticBank
) -> None:
    version = bank_lib.import_bank(
        db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
    ).version_id
    with pytest.raises(UnknownBankVersion, match="no bank version 99"):
        bank_lib.activate(db, 99, now=FROZEN_AT, actor_id=None)
    active = bank_lib.active_version(db)
    assert active is not None and active.id == version
    assert len(audit_rows(db)) == 2


def test_a_rejected_bank_writes_nothing(db: Connection, bank: SyntheticBank) -> None:
    with pytest.raises(BankRejected) as exc:
        bank_lib.import_bank(
            db,
            *mutated(bank, drop_answer),
            now=FROZEN_AT,
            uploaded_by=None,
            activate=True,
        )
    assert rules(exc.value.errors) == {"missing-answer"}
    assert "1 problem" in str(exc.value)
    assert count(db, "bank_version") == count(db, "audit") == 0


def test_the_import_is_atomic(
    db: Connection, bank: SyntheticBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> int:
        raise RuntimeError("disk full")

    monkeypatch.setattr(audit, "record", fail)
    with pytest.raises(RuntimeError, match="disk full"):
        bank_lib.import_bank(db, *pair(bank), now=FROZEN_AT, uploaded_by=None)
    assert count(db, "bank_version") == count(db, "audit") == 0


def test_a_failed_activation_rolls_back_the_upload(
    db: Connection, bank: SyntheticBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_record = audit.record

    def fail_on_activate(conn: Connection, **kwargs: Any) -> int:
        if kwargs["action"] == "bank.activate":
            raise RuntimeError("boom")
        return real_record(conn, **kwargs)

    monkeypatch.setattr(audit, "record", fail_on_activate)
    with pytest.raises(RuntimeError, match="boom"):
        bank_lib.import_bank(
            db, *pair(bank), now=FROZEN_AT, uploaded_by=None, activate=True
        )
    assert count(db, "bank_version") == count(db, "audit") == 0


def test_answers_schema_errors_never_quote_the_answer_key(
    bank: SyntheticBank,
) -> None:
    secret = "SECRET explanation text"

    def change(q: Doc, a: Doc) -> None:
        statement = a["answers"][2]["statements"][0]
        statement["correct"] = secret  # wrong type: jsonschema quotes the value
        a["answers"][3]["statements"] = [statement] * 6  # too many: quotes the list
        a["answers"][4]["note"] = 7
        a["answers"][5]["max_points"] = 0
        a["answers"][6]["question_id"] = "nope"
        del a["answers"][7]["note"]

    errors = bank_lib.validate(*mutated(bank, change))
    text = "\n".join(str(e) for e in errors)
    assert secret not in text and "Why " not in text and "True" not in text
    assert 'answers/2/statements/0/correct: must be of type "boolean"' in text
    assert "answers/3/statements: must have at most 5 items" in text
    assert "answers/5/max_points: must be at least 1" in text
    assert "answers/6/question_id: must match" in text
    assert "'note' is a required property" in text


def test_nan_and_deep_nesting_are_not_json(bank: SyntheticBank) -> None:
    _, answers = pair(bank)
    [nan] = bank_lib.validate(b'{"x": NaN}', answers)
    assert (nan.rule, nan.message) == (
        "json",
        "questions.json is not valid JSON: NaN is not allowed in JSON",
    )
    deep = b"[" * 100_000 + b"]" * 100_000
    [error] = bank_lib.validate(deep, answers)
    assert error.rule == "json" and "nested too deeply" in error.message
    overflow = b"[" * 1_000_000 + b"]" * 1_000_000  # 2 MB: the parser gives up
    [error] = bank_lib.validate(overflow, answers)
    assert error.rule == "json" and "nested too deeply to parse" in error.message
    legal = b'{"a": ' * 31 + b"1" + b"}" * 31  # 31 levels: parsed, schema-checked
    assert {e.rule for e in bank_lib.validate(legal, answers)} == {"schema"}


def test_long_schema_messages_are_shortened(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        q["questions"][0]["title"] = ["x" * 5000]

    [error] = bank_lib.validate(*mutated(bank, change))
    assert error.rule == "schema" and len(error.message) < 400
    assert error.message.endswith("…")


def test_a_schema_error_in_a_question_without_an_id(bank: SyntheticBank) -> None:
    def change(q: Doc, a: Doc) -> None:
        del q["questions"][2]["id"]

    errors = bank_lib.validate(*mutated(bank, change))
    assert [(e.rule, e.question_id) for e in errors] == [("schema", None)]
    assert "questions/2: 'id' is a required property" in errors[0].message
