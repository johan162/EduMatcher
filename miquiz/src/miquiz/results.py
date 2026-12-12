"""What a student sees after an exam (design §8; workplan MQ10).

- Chapter labels come from the ``book_refs`` paths (Q5): the part number
  from the directory prefix, the chapter number from the file prefix and
  the rest of the slug as words. A link is built from the *Book link
  template* setting when it is set.
- The comparison with others (§8.1, Q7) is computed when the page is shown,
  over the latest submitted, non-void attempt of every *other* student on
  the same profile and kind, and only when there are at least
  ``MIN_COHORT`` of them. It is never shown at ``pass_fail``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from string import Formatter
from urllib.parse import urlsplit

from miquiz import settings
from miquiz.attempts import Attempt
from miquiz.db import Connection
from miquiz.grading import display_percent

MIN_COHORT = 5
PLACEHOLDERS = frozenset({"anchor", "path", "dir", "stem", "html"})
MAX_TEMPLATE = 500
COMPARISONS = ("none", "group_average", "percentile")
_PREFIX = re.compile(r"^(\d+)-(.*)$")
_POSSESSIVE = re.compile(r"-s(?=-|$)")
# Chapters whose file name is shorter than their title, so that the heading's
# id cannot be worked out from it. If a title changes in the book, *Check link*
# on the settings page reports the chapter; correct it here.
_ANCHORS = {
    "02-orders-and-matching/15-indexes.md": "indexes-the-markets-single-number",
    "02-orders-and-matching/16-benchmark-integrity.md": (
        "benchmark-integrity-libor-the-fx-fix-and-the-anatomy-of-a-riggable-number"
    ),
    "03-risk-and-compliance/00-part.md": "part-iii-risk-compliance-and-post-trade",
    "04-technology-and-infrastructure/09-fixed-income.md": (
        "fixed-income-market-structure-where-the-order-book-model-breaks-down"
    ),
}


# --- chapters -----------------------------------------------------------------------------------


def chapter_label(ref: str) -> str:
    """``01-foundation/01-before-the-exchange.md`` → ``Part 1 · Ch. 01: Before
    the exchange``. A path that does not follow the pattern is shown as is."""
    parts = ref.strip("/").split("/")
    if len(parts) != 2 or not parts[1].endswith(".md"):
        return ref
    part, chapter = _PREFIX.match(parts[0]), _PREFIX.match(parts[1][: -len(".md")])
    if part is None or chapter is None:
        return ref
    words = chapter[2].replace("-", " ").strip()
    title = words[:1].upper() + words[1:]
    return f"Part {int(part[1])} · Ch. {chapter[1]}: {title}"


def validate_link_template(template: str) -> str:
    """The template as stored, or ValueError saying what is wrong."""
    text = template.strip()
    if not text:
        return ""
    if len(text) > MAX_TEMPLATE:
        raise ValueError(f"the book link is longer than {MAX_TEMPLATE} characters")
    if urlsplit(text).scheme not in ("http", "https") or "://" not in text:
        raise ValueError("the book link must start with http:// or https://")
    try:
        names = {name for _, name, _, _ in Formatter().parse(text) if name is not None}
    except ValueError:
        raise ValueError("the book link has an unmatched { or }") from None
    unknown = sorted(names - PLACEHOLDERS)
    if unknown:
        raise ValueError(
            "the book link may only use {anchor}, {path}, {dir}, {stem} "
            "and {html}, not " + ", ".join("{" + n + "}" for n in unknown)
        )
    return text


def _anchor(stem: str) -> str:
    """The id of the chapter's heading where the book is one web page.

    MkDocs makes it from the title, and the file name is the same title with
    a number in front: ``04-the-participants`` → ``the-participants``. An
    apostrophe is a dash in the file name but nothing in the id, so
    ``the-exchange-s-memory`` is ``the-exchanges-memory``.
    """
    match = _PREFIX.match(stem)
    return _POSSESSIVE.sub("s", match[2] if match else stem)


def link_values(ref: str) -> dict[str, str]:
    """What each placeholder of the template stands for, for one chapter."""
    path = ref.strip("/")
    directory, _, name = path.rpartition("/")
    stem = name[: -len(".md")] if name.endswith(".md") else name
    return {
        "anchor": _ANCHORS.get(path) or _anchor(stem),
        "path": path,
        "dir": directory,
        "stem": stem,
        "html": f"{directory}/{stem}.html" if directory else f"{stem}.html",
    }


def chapter_link(ref: str, template: str) -> str | None:
    """The URL for ``ref`` from the template, or None without a template."""
    if not template:
        return None
    try:
        return template.format(**link_values(ref))
    except KeyError, IndexError, ValueError:
        return None  # a template saved before validation existed


@dataclass(frozen=True)
class Chapter:
    label: str
    href: str | None


def chapters(refs: list[str], template: str) -> list[Chapter]:
    return [Chapter(chapter_label(r), chapter_link(r, template)) for r in refs]


# --- comparison -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Comparison:
    """``kind`` is the setting; ``text`` is None while the cohort is too small."""

    kind: str
    text: str | None


def _cohort(conn: Connection, attempt: Attempt) -> list[float]:
    """Each other student's latest submitted, non-void percent on this
    profile and kind."""
    rows = conn.execute(
        "SELECT a.score, a.max_score FROM attempt a"
        " WHERE a.profile_id = ? AND a.kind = ? AND a.user_id <> ?"
        " AND a.status = 'submitted' AND a.max_score > 0"
        " AND a.id = (SELECT b.id FROM attempt b WHERE b.user_id = a.user_id"
        "   AND b.profile_id = a.profile_id AND b.kind = a.kind"
        "   AND b.status = 'submitted'"
        "   ORDER BY b.submitted_at DESC, b.id DESC LIMIT 1)",
        (attempt.profile_id, attempt.kind, attempt.user_id),
    )
    return [100 * r[0] / r[1] for r in rows]


def comparison(conn: Connection, attempt: Attempt) -> Comparison | None:
    """What the result page says about others, or None for nothing at all."""
    kind = str(settings.get(conn, "comparison"))
    if (
        kind not in ("group_average", "percentile")
        or attempt.status != "submitted"
        or attempt.feedback_level == "pass_fail"
        or attempt.score is None
        or not attempt.max_score
    ):
        return None
    cohort = _cohort(conn, attempt)
    if len(cohort) < MIN_COHORT:
        return Comparison(kind, None)
    if kind == "group_average":
        mean_tenths = int(sum(cohort) * 10 // len(cohort))
        return Comparison(
            kind, f"Average of the others: {mean_tenths // 10}.{mean_tenths % 10} %"
        )
    mine = 100 * attempt.score / attempt.max_score
    below = sum(1 for p in cohort if p < mine)
    share = 100 * below // len(cohort)
    return Comparison(kind, f"You scored better than {share} % of the others")


def percent_text(attempt: Attempt) -> str:
    """The attempt's percent as shown everywhere (rounded down, §7)."""
    if attempt.score is None or not attempt.max_score:
        return "–"
    return display_percent(attempt.score, attempt.max_score)


def display_percent_or_dash(score: int, max_score: int) -> str:
    """``display_percent`` for a stored area row; a dash for one that makes no
    sense (no points possible), never an error on a result page."""
    if max_score <= 0 or not 0 <= score <= max_score:
        return "–"
    return display_percent(score, max_score)
