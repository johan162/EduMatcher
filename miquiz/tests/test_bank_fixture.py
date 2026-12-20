"""The synthetic bank covers what later rules need and matches its generator.

Schema validity is tested in MQ2, once the schemas ship with the package.
"""

from __future__ import annotations

import re
from collections import Counter

from tests.conftest import SyntheticBank
from tests.fixtures.bank import make_bank

QUESTION_ID = re.compile(r"^(KC|QZ)-\d{2}-\d{2}$")
PLACEHOLDER = re.compile(r"\{([^}]+)\}")


def test_committed_files_match_the_generator(bank: SyntheticBank) -> None:
    questions_doc, answers_doc = make_bank.build()
    hint = "run: poetry run python tests/fixtures/bank/make_bank.py"
    assert bank.questions_path.read_text(encoding="utf-8") == make_bank.dumps(
        questions_doc
    ), hint
    assert bank.answers_path.read_text(encoding="utf-8") == make_bank.dumps(
        answers_doc
    ), hint


def test_shape_and_versions(bank: SyntheticBank) -> None:
    q, a = bank.questions, bank.answers
    assert q["schema_version"] == "1.1"
    assert a["schema_version"] == "1.0"
    assert len(q["areas"]) == 4
    assert len(q["questions"]) == 60
    ids = [x["id"] for x in q["questions"]]
    assert len(set(ids)) == 60
    assert all(QUESTION_ID.match(i) for i in ids)
    area_ids = {x["id"] for x in q["areas"]}
    assert {x["area"] for x in q["questions"]} == area_ids


def test_every_area_mixes_difficulty_numerical_and_source(
    bank: SyntheticBank,
) -> None:
    for area in bank.questions["areas"]:
        qs = [x for x in bank.questions["questions"] if x["area"] == area["id"]]
        assert len(qs) == 15
        assert {x["difficulty"] for x in qs} == {"Easy", "Medium", "Hard"}
        assert {x["numerical"] for x in qs} == {True, False}
        assert {x["source"] for x in qs} == {"quiz", "knowledge_check"}


def test_conventions_are_used_and_defined(bank: SyntheticBank) -> None:
    used = {x["conventions"] for x in bank.questions["questions"]} - {None}
    assert used == {"implied-spread"}
    assert set(bank.questions["conventions"]) == used


def test_statements_follow_the_id_scheme(bank: SyntheticBank) -> None:
    for x in bank.questions["questions"]:
        assert [s["id"] for s in x["statements"]] == [
            f"{x['id']}-{k}" for k in range(1, 6)
        ]


def test_rendering_edge_cases_are_present(bank: SyntheticBank) -> None:
    scenarios = [x["scenario"] or "" for x in bank.questions["questions"]]
    assert any("| Side | Price |" in s for s in scenarios)  # a Markdown table
    texts = [s["text"] for x in bank.questions["questions"] for s in x["statements"]]
    assert any("`" in t and "*" in t for t in texts)  # inline Markdown


def test_answers_match_questions(bank: SyntheticBank) -> None:
    answers = {x["question_id"]: x for x in bank.answers["answers"]}
    questions = bank.questions["questions"]
    assert list(answers) == [x["id"] for x in questions]
    for x in questions:
        answer = answers[x["id"]]
        assert [s["statement_id"] for s in answer["statements"]] == [
            s["id"] for s in x["statements"]
        ]
        n_correct = sum(s["correct"] for s in answer["statements"])
        assert answer["max_points"] == n_correct >= 1
    counts = Counter(x["max_points"] for x in answers.values())
    assert set(counts) == {1, 2, 3, 4, 5}


def test_notes_use_placeholders_for_their_own_statements(bank: SyntheticBank) -> None:
    notes = [x for x in bank.answers["answers"] if x["note"]]
    assert notes
    for answer in notes:
        refs = PLACEHOLDER.findall(answer["note"])
        assert refs
        assert all(r.startswith(answer["question_id"] + "-") for r in refs)
