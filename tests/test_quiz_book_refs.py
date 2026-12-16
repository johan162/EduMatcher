"""The self-study question bank's chapter references resolve (v1.0 release
plan WP-REL07).

miquiz turns every question's ``book_refs`` into a "re-read this chapter"
link, and quizgen refuses a bank whose refs point at nothing. This test is
in the main suite so that renaming or removing a chapter of
``docs-exchange-intro/src`` fails here, not first in front of a student:
the question bank's own tests run only when the bank changes.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
BANK_DIR = REPO / "docs-exchange-intro" / "knowledge-check" / "question-bank"


def _quizgen() -> Any:
    """quizgen.py is a stand-alone script beside the bank, not a package."""
    spec = importlib.util.spec_from_file_location("quizgen", BANK_DIR / "quizgen.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses look the module up in sys.modules while it executes.
    sys.modules.setdefault("quizgen", module)
    spec.loader.exec_module(module)
    return module


def test_every_book_ref_is_a_chapter_of_the_book() -> None:
    quizgen = _quizgen()
    bank = quizgen.load_bank(BANK_DIR / "questions.json")
    assert bank.dangling_refs(quizgen.BOOK_ROOT) == []
    assert sum(len(q["book_refs"]) for q in bank.questions) > 0
