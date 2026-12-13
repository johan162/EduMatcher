"""Statistics and item analysis (design §10.2; workplan MQ12).

``load`` reads the submitted, non-void attempts that match the filters,
with their items, into plain records; every other function is a pure
calculation over those records, so the figures are tested by hand. The
numbers are small (a school's students, §10.2), so everything is computed in
Python after one simple query per table.

Definitions:

- an item's *score fraction* is ``max(0, raw) / max_points``, the
  per-question floor of the area figures (§7), so a question's figures do
  not depend on the profile's floor mode;
- *facility* is the mean score fraction;
- *discrimination* is the Pearson (point-biserial when the item is all or
  nothing) correlation between the score fraction and the attempt's percent
  *without that item*, so an item does not correlate with itself;
- a statement's *marking rate* is the share of the attempts that showed
  it in which it was marked.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from statistics import mean, median

from miquiz.db import Connection, from_db_time, to_db_time
from miquiz.students import real_results

BINS = 20  # 5 % each (§10.2)
LOW_FACILITY = 0.3
MIN_FOR_DISCRIMINATION = 5


@dataclass(frozen=True)
class Filters:
    profile_id: int | None = None
    kind: str = "real"  # "real", "practice" or "both"
    group_id: int | None = None
    since: datetime | None = None
    before: datetime | None = None


@dataclass(frozen=True)
class ItemRecord:
    question_id: str
    title: str
    area: str
    area_name: str
    max_points: int
    raw: int
    selected: int
    statement_ids: tuple[str, ...]  # displayed order
    statement_texts: tuple[str, ...]
    correct: tuple[bool, ...]

    @property
    def fraction(self) -> float:
        return max(0, self.raw) / self.max_points


@dataclass(frozen=True)
class AttemptRecord:
    id: int
    user_id: int
    kind: str
    profile_id: int
    bank_version_id: int
    score: int
    max_score: int
    passed: bool
    started_at: datetime
    submitted_at: datetime
    areas: tuple[dict[str, object], ...]
    items: tuple[ItemRecord, ...]

    @property
    def percent(self) -> float:
        return 100 * self.score / self.max_score if self.max_score else 0.0

    @property
    def used_seconds(self) -> float:
        return max(0.0, (self.submitted_at - self.started_at).total_seconds())


def load(conn: Connection, f: Filters) -> list[AttemptRecord]:
    """Submitted, non-void attempts matching ``f`` (void never counts, §6.6)."""
    clauses = ["a.status = 'submitted'", "a.max_score > 0"]
    params: list[object] = []
    if f.kind in ("real", "practice"):
        clauses.append("a.kind = ?")
        params.append(f.kind)
    if f.profile_id is not None:
        clauses.append("a.profile_id = ?")
        params.append(f.profile_id)
    if f.group_id is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM grp_member m WHERE m.user_id = a.user_id AND m.grp_id = ?)"
        )
        params.append(f.group_id)
    if f.since is not None:
        clauses.append("a.submitted_at >= ?")
        params.append(to_db_time(f.since))
    if f.before is not None:
        clauses.append("a.submitted_at < ?")
        params.append(to_db_time(f.before))
    rows = conn.execute(
        "SELECT a.* FROM attempt a WHERE " + " AND ".join(clauses) + " ORDER BY a.id",
        params,
    ).fetchall()
    found: list[AttemptRecord] = []
    for r in rows:
        items: list[ItemRecord] = []
        for it in conn.execute(
            "SELECT * FROM attempt_item WHERE attempt_id = ? ORDER BY pos", (r["id"],)
        ):
            try:
                snap = json.loads(it["snapshot_json"])
                statements = snap["statements"]
                items.append(
                    ItemRecord(
                        question_id=it["question_id"],
                        title=str(snap.get("title", it["question_id"])),
                        area=str(snap["area"]),
                        area_name=str(snap.get("area_name") or snap["area"]),
                        max_points=int(it["max_points"]),
                        raw=int(it["raw"] or 0),
                        selected=int(it["selected"]),
                        statement_ids=tuple(str(s["id"]) for s in statements),
                        statement_texts=tuple(str(s["text"]) for s in statements),
                        correct=tuple(bool(s["correct"]) for s in statements),
                    )
                )
            except KeyError, TypeError, ValueError:
                continue  # a damaged snapshot is left out, never a 500
        try:
            areas = tuple(json.loads(r["area_json"] or "[]"))
        except ValueError:
            areas = ()
        found.append(
            AttemptRecord(
                id=r["id"],
                user_id=r["user_id"],
                kind=r["kind"],
                profile_id=r["profile_id"],
                bank_version_id=r["bank_version_id"],
                score=int(r["score"] or 0),
                max_score=int(r["max_score"]),
                passed=bool(r["passed"]),
                started_at=from_db_time(r["started_at"]),
                submitted_at=from_db_time(r["submitted_at"]),
                areas=areas,
                items=tuple(items),
            )
        )
    return found


# --- summary -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Summary:
    attempts: int
    students: int
    pass_rate: float | None  # 0..1
    mean_percent: float | None
    median_percent: float | None
    mean_seconds: float | None


def summary(records: Sequence[AttemptRecord]) -> Summary:
    if not records:
        return Summary(0, 0, None, None, None, None)
    percents = [r.percent for r in records]
    return Summary(
        attempts=len(records),
        students=len({r.user_id for r in records}),
        pass_rate=sum(r.passed for r in records) / len(records),
        mean_percent=mean(percents),
        median_percent=median(percents),
        mean_seconds=mean(r.used_seconds for r in records),
    )


def histogram(records: Iterable[AttemptRecord], bins: int = BINS) -> list[int]:
    """Counts of percents in ``bins`` equal bins; 100 % goes in the last."""
    counts = [0] * bins
    for r in records:
        index = min(bins - 1, max(0, int(r.percent * bins // 100)))
        counts[index] += 1
    return counts


# --- per area ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AreaStat:
    area: str
    name: str
    attempts: int
    mean_percent: float
    weak_share: float  # 0..1


def as_int(value: object) -> int:
    """An int from stored JSON; anything else counts as 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def per_area(records: Iterable[AttemptRecord]) -> list[AreaStat]:
    """Mean area percent and the share of attempts weak in it, in first-seen
    (book) order."""
    seen: dict[str, list[tuple[float, bool]]] = {}
    names: dict[str, str] = {}
    for r in records:
        for a in r.areas:
            area = str(a.get("area"))
            maximum = as_int(a.get("max"))
            if maximum <= 0:
                continue
            earned = as_int(a.get("earned"))
            seen.setdefault(area, []).append(
                (100 * earned / maximum, bool(a.get("weak")))
            )
            names[area] = str(a.get("name") or area)
    return [
        AreaStat(
            area,
            names[area],
            len(values),
            mean(v for v, _ in values),
            sum(w for _, w in values) / len(values),
        )
        for area, values in seen.items()
    ]


# --- item analysis ---------------------------------------------------------------------------------


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """The correlation of two equally long series; None when undefined
    (fewer than two points, or no spread in either)."""
    n = len(xs)
    if n != len(ys) or n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


@dataclass(frozen=True)
class StatementStat:
    statement_id: str
    text: str
    correct: bool
    mark_rate: float  # 0..1, of the attempts that showed it

    @property
    def number(self) -> int:
        """Its number in the bank, 1 to 5: the last part of the id."""
        return int(self.statement_id.rpartition("-")[2])


@dataclass(frozen=True)
class ItemStat:
    question_id: str
    title: str
    area_name: str
    n: int
    facility: float
    discrimination: float | None
    statements: tuple[StatementStat, ...]
    versions: tuple[int, ...]

    @property
    def flags(self) -> tuple[str, ...]:
        out: list[str] = []
        if self.facility < LOW_FACILITY:
            out.append("low facility")
        if self.discrimination is not None and self.discrimination < 0:
            out.append("negative discrimination")
        return tuple(out)


def _rest_percent(r: AttemptRecord, leave_out: ItemRecord) -> float | None:
    earned = possible = 0
    for item in r.items:
        if item is leave_out:
            continue
        earned += max(0, item.raw)
        possible += item.max_points
    return 100 * earned / possible if possible else None


def item_analysis(records: Iterable[AttemptRecord]) -> list[ItemStat]:
    """One row per question id, in order of first appearance."""
    by_question: dict[str, list[tuple[AttemptRecord, ItemRecord]]] = defaultdict(list)
    for r in records:
        for item in r.items:
            by_question[item.question_id].append((r, item))
    stats: list[ItemStat] = []
    for qid, pairs in by_question.items():
        fractions = [item.fraction for _, item in pairs]
        xs: list[float] = []
        ys: list[float] = []
        for r, item in pairs:
            rest = _rest_percent(r, item)
            if rest is not None:
                xs.append(item.fraction)
                ys.append(rest)
        discrimination = pearson(xs, ys) if len(xs) >= MIN_FOR_DISCRIMINATION else None
        marks: dict[str, list[bool]] = defaultdict(list)
        texts: dict[str, tuple[str, bool]] = {}
        for _, item in pairs:
            for k, sid in enumerate(item.statement_ids):
                marks[sid].append(bool(item.selected >> k & 1))
                texts[sid] = (item.statement_texts[k], item.correct[k])
        last = pairs[-1][1]
        stats.append(
            ItemStat(
                question_id=qid,
                title=last.title,
                area_name=last.area_name,
                n=len(pairs),
                facility=mean(fractions),
                discrimination=discrimination,
                statements=tuple(
                    StatementStat(sid, texts[sid][0], texts[sid][1], sum(m) / len(m))
                    for sid, m in sorted(marks.items())
                ),
                versions=tuple(sorted({r.bank_version_id for r, _ in pairs})),
            )
        )
    return stats


# --- group progress ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProgressRow:
    user_id: int
    name: str
    practice_count: int
    best_practice: float | None
    real_count: int
    real_result: str  # "passed", "failed", "in progress" or "–"


def group_progress(conn: Connection, group_id: int) -> list[ProgressRow]:
    """Students of a group × (practice count, best practice %, real attempts,
    real result); void attempts never count (§10.2). Real attempts and the
    result follow ``students.real_results``, like every other page."""
    rows: list[ProgressRow] = []
    members = conn.execute(
        "SELECT u.id, u.name FROM grp_member m JOIN user u ON u.id = m.user_id"
        " WHERE m.grp_id = ? AND u.role = 'student' ORDER BY fold(u.name), u.id",
        (group_id,),
    ).fetchall()
    real = real_results(conn, [m["id"] for m in members])
    for m in members:
        practice = conn.execute(
            "SELECT score, max_score FROM attempt WHERE user_id = ?"
            " AND kind = 'practice' AND status = 'submitted'",
            (m["id"],),
        ).fetchall()
        best = max(
            (100 * a["score"] / a["max_score"] for a in practice if a["max_score"]),
            default=None,
        )
        mine = real.get(m["id"])
        rows.append(
            ProgressRow(
                m["id"],
                m["name"],
                len(practice),
                best,
                mine.attempts if mine else 0,
                (mine.result if mine else None) or "–",
            )
        )
    return rows


def floor_tenth(value: float) -> str:
    """A percent shown rounded down to one decimal (§7)."""
    tenths = math.floor(value * 10 + 1e-9)
    return f"{tenths // 10}.{tenths % 10}"
