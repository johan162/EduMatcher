#!/usr/bin/env python3
"""Generate the synthetic question bank used by the miquiz tests.

The bank is fake on purpose: tests must not depend on the real, confidential
answer key (design §14). It has 60 questions over 4 areas, 15 per area, and
covers every combination the selection and grading rules care about:

- every area has all three difficulties, numerical and non-numerical
  questions, and both sources (``quiz`` and ``knowledge_check``);
- the implied-orders questions use the ``implied-spread`` conventions box;
- the number of correct statements runs through 1..5;
- some answers have a note with ``{statement_id}`` placeholders;
- one scenario holds a Markdown table, and some texts use inline Markdown.

The output is deterministic. Run this script to rewrite ``questions.json`` and
``answers.json`` next to it; a test fails when the committed files differ from
what ``build()`` returns.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
QUESTIONS_SCHEMA_VERSION = "1.1"
ANSWERS_SCHEMA_VERSION = "1.0"
BOOK_VERSION = "1.0.0"
PER_AREA = 15
DIFFICULTIES = ("Easy", "Medium", "Hard")

# (area id, display name, book_refs to cycle through). The list order is the
# book order that selection sorts by.
AREAS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "order-types",
        "Order Types & Time in Force",
        (
            "02-orders-and-matching/02-order-types-the-vocabulary-of-intent.md",
            "02-orders-and-matching/03-time-in-force-how-long-should-the-order-live.md",
        ),
    ),
    (
        "book-matching",
        "Order Book & Matching",
        (
            "02-orders-and-matching/04-the-order-book-the-exchange-s-memory.md",
            "02-orders-and-matching/05-price-time-priority-the-fairness-rule.md",
        ),
    ),
    (
        "implied-orders",
        "Implied Orders",
        (
            "02-orders-and-matching/13-implied-orders-and-synthetic-liquidity.md",
            "02-orders-and-matching/14-multi-layer-implied-orders-and-the-combinatorial-wall.md",
        ),
    ),
    (
        "clearing-settlement",
        "Clearing, Settlement & Options",
        (
            "03-risk-and-compliance/05-clearing-and-settlement-when-the-trade-becomes-real.md",
        ),
    ),
)

CONVENTIONS = {
    "implied-spread": (
        "- Synthetic convention: spread price S = Near leg − Far leg.\n"
        "- Buying one spread = buying the near leg and selling the far leg.\n"
    ),
}

TABLE_SCENARIO = (
    "Scenario: the book holds these resting orders.\n"
    "\n"
    "| Side | Price | Quantity |\n"
    "|---|---|---|\n"
    "| Bid | 100.00 | 5 |\n"
    "| Ask | 100.02 | 3 |\n"
)


def _question(area_index: int, i: int) -> dict[str, Any]:
    area, name, refs = AREAS[area_index]
    source = "quiz" if i % 3 == 0 else "knowledge_check"
    qid = f"{'QZ' if source == 'quiz' else 'KC'}-{area_index + 1:02d}-{i + 1:02d}"
    numerical = i % 4 == 1
    scenario: str | None = None
    if area == "book-matching" and i == 1:
        scenario = TABLE_SCENARIO
    elif numerical:
        scenario = f"Scenario: a worked example for {qid} with a price of 100.00."
    statements = [
        {"id": f"{qid}-{k}", "text": f"Statement {k} of {qid}"} for k in range(1, 6)
    ]
    if i == 2:
        statements[0]["text"] = f"An `IOC` order is *not* kept in the book ({qid})"
    return {
        "id": qid,
        "source": source,
        "source_file": None if source == "quiz" else f"synthetic/{area}.md",
        "variant": area_index + 1,
        "number": i + 1,
        "title": f"{name}: question {i + 1}",
        "scenario": scenario,
        "area": area,
        "tags": ["case-study"] if i == 7 else [],
        "difficulty": DIFFICULTIES[(i + area_index) % 3],
        "numerical": numerical,
        "conventions": "implied-spread" if area == "implied-orders" else None,
        "book_refs": [refs[i % len(refs)]],
        "statements": statements,
    }


def _answer(question: dict[str, Any], n: int) -> dict[str, Any]:
    qid = question["id"]
    n_correct = 1 + n % 5
    correct = {(n + j) % 5 + 1 for j in range(n_correct)}
    statements = []
    for k in range(1, 6):
        ok = k in correct
        statements.append(
            {
                "statement_id": f"{qid}-{k}",
                "correct": ok,
                "explanation": (
                    f"Why {qid}-{k} is {'true' if ok else 'false'}." if k % 2 else None
                ),
            }
        )
    return {
        "question_id": qid,
        "statements": statements,
        "note": f"Compare {{{qid}-2}} with {{{qid}-4}}." if n % 6 == 0 else None,
        "max_points": n_correct,
    }


def build() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the (questions, answers) documents."""
    questions = [_question(a, i) for a in range(len(AREAS)) for i in range(PER_AREA)]
    answers = [_answer(q, n) for n, q in enumerate(questions)]
    questions_doc = {
        "schema_version": QUESTIONS_SCHEMA_VERSION,
        "book_version": BOOK_VERSION,
        "conventions": CONVENTIONS,
        "areas": [{"id": a, "name": name} for a, name, _ in AREAS],
        "questions": questions,
    }
    answers_doc = {"schema_version": ANSWERS_SCHEMA_VERSION, "answers": answers}
    return questions_doc, answers_doc


def dumps(doc: dict[str, Any]) -> str:
    """Serialise a document exactly as the committed files are written."""
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    questions_doc, answers_doc = build()
    for name, doc in (("questions.json", questions_doc), ("answers.json", answers_doc)):
        (HERE / name).write_text(dumps(doc), encoding="utf-8")
    print(f"wrote {HERE / 'questions.json'} and {HERE / 'answers.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
