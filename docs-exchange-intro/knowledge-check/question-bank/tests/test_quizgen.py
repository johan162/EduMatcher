"""Tests for quizgen.py: selection filters, rendering, key correctness and the CLI."""

from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path
from typing import Any

import pytest

BANK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BANK_DIR))

import quizgen  # noqa: E402

AREAS = [
    {"id": "order-types", "name": "Order Types & Time in Force"},
    {"id": "implied-orders", "name": "Implied Orders"},
]
# The text that quizgen.CONVENTIONS held before it moved into the bank
# (schema 1.1); the golden files prove the move changed no output.
CONVENTIONS = {
    "implied-spread": (
        "- Spread price S = Near month − Far month (for example S = January − February).\n"
        "- Buying one spread = buying one lot of the near month and selling one lot "
        "of the far month.\n"
        "- Prices are in US dollars per barrel with a $0.01 tick unless a question "
        "states otherwise. One lot = 1,000 barrels.\n"
        "- Unless stated otherwise, the engine is first-generation: an implied quote "
        "is built from exactly two real orders.\n"
    ),
}


def make_question(
    qid: str, *, area: str, difficulty: str, numerical: bool, source: str
) -> dict[str, Any]:
    return {
        "id": qid,
        "source": source,
        "source_file": "x.md",
        "variant": 1,
        "number": int(qid[-2:]),
        "title": f"Title {qid}",
        "scenario": "Scenario: a test setup." if numerical else None,
        "area": area,
        "tags": [],
        "difficulty": difficulty,
        "numerical": numerical,
        "conventions": "implied-spread" if area == "implied-orders" else None,
        # A chapter that exists: quizgen refuses a bank whose refs resolve to nothing.
        "book_refs": ["01-foundation/04-the-participants.md"],
        "statements": [
            {"id": f"{qid}-{i}", "text": f"Statement {qid}-{i}"} for i in range(1, 6)
        ],
    }


def make_answer(qid: str, correct: set[int]) -> dict[str, Any]:
    return {
        "question_id": qid,
        "statements": [
            {
                "statement_id": f"{qid}-{i}",
                "correct": i in correct,
                "explanation": f"Why {qid}-{i}" if i == 1 else None,
            }
            for i in range(1, 6)
        ],
        "note": f"{{{qid}-2}} is the second statement.",
        "max_points": len(correct),
    }


@pytest.fixture
def bank_files(tmp_path: Path) -> tuple[Path, Path]:
    questions, answers = [], []
    combos = [
        ("order-types", "Easy", False, "quiz"),
        ("order-types", "Medium", True, "knowledge_check"),
        ("implied-orders", "Hard", True, "knowledge_check"),
        ("implied-orders", "Medium", False, "quiz"),
    ]
    for n in range(1, 21):
        area, difficulty, numerical, source = combos[n % 4]
        prefix = "QZ" if source == "quiz" else "KC"
        qid = f"{prefix}-01-{n:02d}"
        questions.append(
            make_question(
                qid,
                area=area,
                difficulty=difficulty,
                numerical=numerical,
                source=source,
            )
        )
        answers.append(make_answer(qid, {1, 3} if n % 2 else {2, 4, 5}))
    qpath, apath = tmp_path / "questions.json", tmp_path / "answers.json"
    qpath.write_text(
        json.dumps(
            {
                "schema_version": "1.1",
                "book_version": "1.0.0",
                "conventions": CONVENTIONS,
                "areas": AREAS,
                "questions": questions,
            }
        )
    )
    apath.write_text(json.dumps({"schema_version": "1.0", "answers": answers}))
    return qpath, apath


def select(bank: quizgen.Bank, **kw: Any) -> list[quizgen.Question]:
    args: dict[str, Any] = {
        "count": 5,
        "difficulties": quizgen.DIFFICULTIES,
        "numerical": "include",
        "sources": quizgen.SOURCES["both"],
        "areas": None,
        "rng": random.Random(1),
    }
    args.update(kw)
    return quizgen.select_questions(bank, **args)


def test_filters_are_respected(bank_files: tuple[Path, Path]) -> None:
    bank = quizgen.load_bank(bank_files[0])
    assert all(q["difficulty"] == "Hard" for q in select(bank, difficulties=("Hard",)))
    assert all(q["numerical"] for q in select(bank, numerical="only"))
    assert not any(q["numerical"] for q in select(bank, numerical="exclude"))
    assert all(q["source"] == "quiz" for q in select(bank, sources=("quiz",)))
    picked = select(bank, areas=("implied-orders",))
    assert {q["area"] for q in picked} == {"implied-orders"}


def test_not_enough_questions_raises(bank_files: tuple[Path, Path]) -> None:
    bank = quizgen.load_bank(bank_files[0])
    with pytest.raises(ValueError, match="not enough questions: 5 match"):
        select(bank, count=6, difficulties=("Hard",))


def test_selection_is_in_area_order_and_seeded(bank_files: tuple[Path, Path]) -> None:
    bank = quizgen.load_bank(bank_files[0])
    first = select(bank, count=10, rng=random.Random(7))
    again = select(bank, count=10, rng=random.Random(7))
    assert [q["id"] for q in first] == [q["id"] for q in again]
    order = [q["area"] for q in first]
    assert order == sorted(order, key=["order-types", "implied-orders"].index)


def test_key_letters_follow_shuffled_statements(bank_files: tuple[Path, Path]) -> None:
    bank = quizgen.load_bank(bank_files[0])
    answers = quizgen.load_answers(bank_files[1])
    items = quizgen.build_items(select(bank, count=10), answers, random.Random(3))
    for item in items:
        shown = [item.question["statements"][k]["id"] for k in item.order]
        truth = {s["statement_id"]: s["correct"] for s in item.answer["statements"]}
        expected = [quizgen.LETTERS[i] for i, sid in enumerate(shown) if truth[sid]]
        assert item.correct_letters() == expected


def test_rendered_quiz_and_key(bank_files: tuple[Path, Path]) -> None:
    bank = quizgen.load_bank(bank_files[0])
    answers = quizgen.load_answers(bank_files[1])
    items = quizgen.build_items(select(bank, count=8), answers, random.Random(3))
    quiz = quizgen.render_quiz(items, bank, "Test quiz")
    key = quizgen.render_key(items, bank, "Test quiz", "--seed 1")

    assert len(re.findall(r"(?m)^### \d+\. ", quiz)) == 8
    assert len(re.findall(r"(?m)^- \[ \] [A-E]\. ", quiz)) == 40
    assert "- There are 8 questions." in quiz
    assert ("## Conventions" in quiz) == any(i.question["conventions"] for i in items)
    assert "— true" not in quiz and "Why " not in quiz  # no answers leak into the quiz

    max_points = sum(i.answer["max_points"] for i in items)
    threshold = (70 * max_points + 99) // 100  # integer ceiling (design §7)
    assert f"**MAX: {max_points}p, PASS: {threshold}p**" in key
    assert "70% of the maximum rounded up to the nearest integer." in quiz
    for n, item in enumerate(items, 1):
        assert (
            f"| {n} | {', '.join(item.correct_letters())} | {item.question['id']} |"
            in key
        )
    assert "{" not in key.split("## Explanations")[1]  # every placeholder resolved
    letter = items[0].letter_of(f"{items[0].question['id']}-2")
    assert f"**Note:** {letter} is the second statement." in key


def test_cli_writes_quiz_and_key(bank_files: tuple[Path, Path], tmp_path: Path) -> None:
    out = tmp_path / "exam.md"
    argv = ["--count", "6", "--seed", "5", "--output", str(out)]
    argv += ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    assert quizgen.main(argv) == 0
    key = (tmp_path / "exam-answer-key.md").read_text()
    assert "--seed 5" in key
    first = out.read_text()
    assert quizgen.main(argv) == 0
    assert out.read_text() == first  # same seed, same quiz


def test_cli_rejects_bad_input(bank_files: tuple[Path, Path], tmp_path: Path) -> None:
    files = ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    out = ["--output", str(tmp_path / "q.md")]
    assert quizgen.main(["--difficulty", "Tricky", *files, *out]) == 2
    assert quizgen.main(["--area", "nowhere", *files, *out]) == 2
    assert quizgen.main(["--count", "99", *files, *out]) == 1
    missing = [
        "--questions",
        str(bank_files[0]),
        "--answers",
        str(tmp_path / "none.json"),
    ]
    assert quizgen.main([*missing, *out]) == 2


@pytest.mark.skipif(
    not (BANK_DIR / "answers.json").exists(), reason="answers.json is encrypted"
)
def test_real_bank_is_consistent() -> None:
    bank = quizgen.load_bank(BANK_DIR / "questions.json")
    answers = quizgen.load_answers(BANK_DIR / "answers.json")
    ids = [q["id"] for q in bank.questions]
    assert len(ids) == len(set(ids)) == len(answers)
    area_ids = {a["id"] for a in bank.areas}
    for q in bank.questions:
        a = answers[q["id"]]
        assert q["area"] in area_ids
        assert q["conventions"] is None or q["conventions"] in bank.conventions
        assert [s["id"] for s in q["statements"]] == [
            s["statement_id"] for s in a["statements"]
        ]
        assert a["max_points"] == sum(s["correct"] for s in a["statements"]) >= 1
        for ref in re.findall(r"\{([^}]+)\}", a["note"] or ""):
            assert ref.startswith(q["id"] + "-")


def test_cli_exclusions(bank_files: tuple[Path, Path], tmp_path: Path) -> None:
    files = ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    out = tmp_path / "q.md"
    key = tmp_path / "q-answer-key.md"
    base = ["--count", "5", "--seed", "2", "--output", str(out), *files]

    assert quizgen.main([*base, "--exclude-area", "implied-orders"]) == 0
    assert "Implied Orders" not in key.read_text()
    assert "--area order-types" in key.read_text()

    assert quizgen.main([*base, "--exclude-difficulty", "Hard,Easy"]) == 0
    assert "| Hard |" not in key.read_text() and "| Easy |" not in key.read_text()

    assert quizgen.main([*base, "--numerical", "exclude"]) == 0
    assert "*Scenario:" not in out.read_text()  # only numerical fixtures have one

    everything = "order-types,implied-orders"
    assert quizgen.main([*base, "--exclude-area", everything]) == 2
    assert quizgen.main([*base, "--exclude-area", "nowhere"]) == 2


GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
UPDATE_GOLDEN = "QUIZGEN_UPDATE_GOLDEN"


def test_output_matches_golden_files(
    bank_files: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fixed seed renders byte-identical quiz and key files.

    The golden files guard refactorings of quizgen (for example moving the
    conventions text into the bank). To record them again on purpose, run
    with QUIZGEN_UPDATE_GOLDEN=1 and review the diff.
    """
    out = tmp_path / "golden.md"
    argv = ["--count", "8", "--seed", "11", "--output", str(out), "--title", "Golden"]
    argv += ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    assert quizgen.main(argv) == 0
    quiz = out.read_text(encoding="utf-8")
    key = (tmp_path / "golden-answer-key.md").read_text(encoding="utf-8")
    assert "## Conventions" in quiz  # at least one implied-orders question
    assert "| Implied Orders |" in key and "| Order Types & Time in Force |" in key
    # Paths must not leak into the output, or the golden files would vary.
    assert str(tmp_path) not in quiz + key

    expected = {"quiz.md": quiz, "quiz-answer-key.md": key}
    if os.environ.get(UPDATE_GOLDEN):
        GOLDEN_DIR.mkdir(exist_ok=True)
        for name, text in expected.items():
            (GOLDEN_DIR / name).write_text(text, encoding="utf-8")
    for name, text in expected.items():
        golden = (GOLDEN_DIR / name).read_text(encoding="utf-8")
        assert text == golden, f"{name} differs; see {UPDATE_GOLDEN} in this test"


def test_conventions_come_from_the_bank(bank_files: tuple[Path, Path]) -> None:
    assert not hasattr(quizgen, "CONVENTIONS")  # moved into questions.json
    bank = quizgen.load_bank(bank_files[0])
    assert bank.conventions == CONVENTIONS
    answers = quizgen.load_answers(bank_files[1])
    implied = [q for q in bank.questions if q["conventions"]]
    items = quizgen.build_items(implied[:1], answers, random.Random(1))
    quiz = quizgen.render_quiz(items, bank, "T")
    assert CONVENTIONS["implied-spread"] in quiz


def rewrite_questions(path: Path, change: Any) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_cli_rejects_an_undefined_convention(
    bank_files: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def drop(doc: dict[str, Any]) -> None:
        doc["conventions"] = {}

    rewrite_questions(bank_files[0], drop)
    out = tmp_path / "q.md"
    argv = ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    assert quizgen.main([*argv, "--output", str(out)]) == 2
    err = capsys.readouterr().err
    assert "error: question KC-01-02 uses conventions 'implied-spread'" in err
    assert "not defined" in err
    assert not out.exists()


def test_cli_rejects_a_book_ref_that_resolves_to_nothing(
    bank_files: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """WP-REL07: a renamed or removed chapter must not leave a question
    pointing students at a page that does not exist."""

    def dangle(doc: dict[str, Any]) -> None:
        doc["questions"][1]["book_refs"] = [
            "02-orders-and-matching/99-no-such-chapter.md"
        ]

    rewrite_questions(bank_files[0], dangle)
    out = tmp_path / "q.md"
    argv = ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    assert quizgen.main([*argv, "--output", str(out)]) == 2
    err = capsys.readouterr().err
    assert "KC-01-02" in err and "02-orders-and-matching/99-no-such-chapter.md" in err
    assert not out.exists()


def test_dangling_refs_names_each_question_and_ref(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "one.md").write_text("# One\n")
    q = make_question(
        "KC-01-01",
        area="order-types",
        difficulty="Easy",
        numerical=False,
        source="knowledge_check",
    )
    q["book_refs"] = ["a/one.md", "a/two.md"]
    bank = quizgen.Bank(areas=AREAS, questions=[q], conventions=CONVENTIONS)
    assert bank.dangling_refs(tmp_path) == [
        "question KC-01-01 refers to a/two.md, which is not a chapter of the book "
        f"({tmp_path})"
    ]


def test_cli_rejects_a_bank_without_a_conventions_map(
    bank_files: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def old_schema(doc: dict[str, Any]) -> None:
        doc["schema_version"] = "1.0"
        del doc["conventions"]

    rewrite_questions(bank_files[0], old_schema)
    argv = ["--questions", str(bank_files[0]), "--answers", str(bank_files[1])]
    assert quizgen.main([*argv, "--output", str(tmp_path / "q.md")]) == 2
    assert "no conventions map" in capsys.readouterr().err


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((BANK_DIR / name).read_text(encoding="utf-8"))


def schema_errors(schema: dict[str, Any], doc: Any) -> list[str]:
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(schema)
    return [e.message for e in validator.iter_errors(doc)]


def test_schema_versions() -> None:
    questions = load_schema("questions.schema.json")
    assert questions["properties"]["schema_version"] == {
        "description": "Version of this schema the file conforms to.",
        "const": "1.1",
    }
    assert "conventions" in questions["required"]
    answers = load_schema("answers.schema.json")
    assert answers["properties"]["schema_version"]["const"] == "1.0"


def test_fixture_and_real_bank_match_the_questions_schema(
    bank_files: tuple[Path, Path],
) -> None:
    schema = load_schema("questions.schema.json")
    fixture = json.loads(bank_files[0].read_text(encoding="utf-8"))
    assert schema_errors(schema, fixture) == []
    real = json.loads((BANK_DIR / "questions.json").read_text(encoding="utf-8"))
    assert schema_errors(schema, real) == []
    used = {q["conventions"] for q in real["questions"]} - {None}
    assert used <= set(real["conventions"])


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (lambda d: d.pop("conventions"), "'conventions' is a required property"),
        (lambda d: d["conventions"].update({"other": "x"}), "'other' is not one of"),
        (
            lambda d: d["conventions"].update({"implied-spread": ""}),
            "should be non-empty",
        ),
        (lambda d: d["conventions"].update({"implied-spread": 1}), "is not of type"),
        (lambda d: d.update({"schema_version": "1.0"}), "'1.1' was expected"),
    ],
)
def test_questions_schema_rejects_bad_conventions(
    bank_files: tuple[Path, Path], change: Any, fragment: str
) -> None:
    doc = json.loads(bank_files[0].read_text(encoding="utf-8"))
    change(doc)
    errors = schema_errors(load_schema("questions.schema.json"), doc)
    assert any(fragment in e for e in errors), errors


def test_extract_writes_schema_1_1_with_the_conventions_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import extract_from_markdown as extract

    real = json.loads((BANK_DIR / "questions.json").read_text(encoding="utf-8"))
    assert extract.QUESTIONS_SCHEMA_VERSION == "1.1"
    assert extract.CONVENTIONS == real["conventions"]
    # merge_existing reads the bank next to the script; point it at a copy
    # without bank-native questions, so it needs no answers.json.
    edited = {"implied-spread": "Edited in the bank.\n"}
    (tmp_path / "questions.json").write_text(
        json.dumps({"conventions": edited, "questions": []}), encoding="utf-8"
    )
    monkeypatch.setattr(extract, "HERE", tmp_path)
    qdoc: dict[str, Any] = {
        "schema_version": "1.1",
        "book_version": "1.0.0",
        "conventions": dict(extract.CONVENTIONS),
        "areas": [],
        "questions": [],
    }
    extract.merge_existing(qdoc, {"answers": []})
    # The existing bank's text wins, as for book_refs: the bank is the source.
    assert qdoc["conventions"] == edited
    assert list(qdoc)[:3] == ["schema_version", "book_version", "conventions"]


@pytest.mark.parametrize(
    ("max_points", "threshold"), [(90, 63), (43, 31), (10, 7), (18, 13), (1, 1)]
)
def test_pass_threshold_rounds_up_without_floats(
    max_points: int, threshold: int
) -> None:
    # 90 * 0.7 is 62.99999999999999 in floating point: int() gave 62.
    assert quizgen.PASS_PERCENT == 70
    assert not hasattr(quizgen, "PASS_FRACTION")
    assert quizgen.pass_threshold(max_points) == threshold
