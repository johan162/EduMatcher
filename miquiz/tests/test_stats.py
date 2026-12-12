"""Statistics on hand-computed data (design §10.2, §10.3; workplan MQ12)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from miquiz import attempts, charts, profile_store, settings, stats
from miquiz import bank as bank_module
from miquiz.db import Connection, transaction
from miquiz.profiles import Profile
from miquiz.stats import AttemptRecord, ItemRecord
from tests.conftest import FROZEN_AT, SyntheticBank
from tests.factories import make_account
from tests.people_helpers import ACTOR, add_member, make_group

NOW = FROZEN_AT


def item(
    qid: str,
    raw: int,
    max_points: int = 2,
    selected: int = 0,
    correct: tuple[bool, ...] = (True, True, False, False, False),
) -> ItemRecord:
    return ItemRecord(
        question_id=qid,
        title=qid,
        area="a",
        area_name="Area A",
        max_points=max_points,
        raw=raw,
        selected=selected,
        statement_ids=tuple(f"{qid}-{k}" for k in range(5)),
        statement_texts=tuple(f"s{k}" for k in range(5)),
        correct=correct,
    )


def record(
    aid: int,
    user: int,
    items: list[ItemRecord],
    *,
    passed: bool,
    minutes: int = 10,
    areas: Any = (),
) -> AttemptRecord:
    score = max(0, sum(i.raw for i in items))
    return AttemptRecord(
        id=aid,
        user_id=user,
        kind="real",
        profile_id=1,
        bank_version_id=1,
        score=score,
        max_score=sum(i.max_points for i in items),
        passed=passed,
        started_at=NOW,
        submitted_at=NOW + timedelta(minutes=minutes),
        areas=tuple(areas),
        items=tuple(items),
    )


def test_summary_and_histogram() -> None:
    records = [
        record(1, 1, [item("q1", 2), item("q2", 2)], passed=True, minutes=10),  # 100 %
        record(2, 2, [item("q1", 1), item("q2", 0)], passed=False, minutes=20),  # 25 %
        record(3, 2, [item("q1", 2), item("q2", 0)], passed=False, minutes=30),  # 50 %
    ]
    s = stats.summary(records)
    assert (s.attempts, s.students) == (3, 2)
    assert s.pass_rate == pytest.approx(1 / 3)
    assert s.mean_percent == pytest.approx(175 / 3)
    assert s.median_percent == 50
    assert s.mean_seconds == 1200
    counts = stats.histogram(records)
    assert len(counts) == 20 and sum(counts) == 3
    assert counts[19] == 1 and counts[5] == 1 and counts[10] == 1


def test_an_empty_selection_has_no_figures() -> None:
    s = stats.summary([])
    assert s == stats.Summary(0, 0, None, None, None, None)
    assert stats.histogram([]) == [0] * 20
    assert stats.item_analysis([]) == []


def test_per_area_means_and_weak_share() -> None:
    areas1 = [{"area": "x", "name": "X", "earned": 3, "max": 4, "weak": False}]
    areas2 = [{"area": "x", "name": "X", "earned": 1, "max": 4, "weak": True}]
    rows = stats.per_area(
        [
            record(1, 1, [item("q", 1)], passed=True, areas=areas1),
            record(2, 2, [item("q", 1)], passed=False, areas=areas2),
        ]
    )
    assert rows == [stats.AreaStat("x", "X", 2, 50.0, 0.5)]


def test_facility_and_statement_marking() -> None:
    rs = [
        record(1, 1, [item("q", 2, selected=0b00011)], passed=True),
        record(2, 2, [item("q", -1, selected=0b00101)], passed=False),
    ]
    [q] = stats.item_analysis(rs)
    assert q.n == 2
    assert q.facility == pytest.approx(0.5)  # (1 + 0) / 2, negative raw floored
    rates = {s.statement_id: s.mark_rate for s in q.statements}
    assert rates == {"q-0": 1.0, "q-1": 0.5, "q-2": 0.5, "q-3": 0.0, "q-4": 0.0}
    assert q.discrimination is None  # too few attempts


def _cohort(order: str) -> list[AttemptRecord]:
    """Six attempts whose rest-score rises; the item follows it or opposes it."""
    out: list[AttemptRecord] = []
    for k in range(6):
        good = k >= 3
        target = 2 if (good if order == "perfect" else not good) else 0
        out.append(
            record(
                k + 1,
                k + 1,
                [
                    item("target", target),
                    item("rest", k % 3 + (3 if good else 0), max_points=5),
                ],
                passed=good,
            )
        )
    return out


def test_discrimination_of_a_perfect_and_an_inverse_item() -> None:
    perfect = {q.question_id: q for q in stats.item_analysis(_cohort("perfect"))}[
        "target"
    ]
    inverse = {q.question_id: q for q in stats.item_analysis(_cohort("inverse"))}[
        "target"
    ]
    assert perfect.discrimination is not None and perfect.discrimination > 0.8
    assert inverse.discrimination is not None and inverse.discrimination < -0.8
    assert "negative discrimination" in inverse.flags
    assert "negative discrimination" not in perfect.flags


def test_pearson_edge_cases() -> None:
    assert stats.pearson([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
    assert stats.pearson([1, 1, 1], [1, 2, 3]) is None
    assert stats.pearson([1], [1]) is None
    assert stats.pearson([1, 2], [1]) is None


def test_floor_tenth_never_rounds_up() -> None:
    assert stats.floor_tenth(69.95) == "69.9"
    assert stats.floor_tenth(70.0) == "70.0"
    assert stats.floor_tenth(100 * 142 / 203) == "69.9"


# --- on the database: filters, void, progress ----------------------------------------------------


@pytest.fixture
def active(db: Connection, bank: SyntheticBank) -> int:
    return bank_module.import_bank(
        db,
        bank.questions_path.read_bytes(),
        bank.answers_path.read_bytes(),
        now=NOW,
        uploaded_by=None,
        activate=True,
    ).version_id


def make(db: Connection, kind: str, **kw: Any) -> int:
    kw.setdefault("question_count", 4)
    with transaction(db):
        pid = profile_store.create(db, Profile(name=kind, kind=kind, **kw), actor_id=ACTOR, now=NOW)  # type: ignore[arg-type]
        settings.put(db, f"default_{kind}_profile_id", pid)
    return pid


def sit(db: Connection, uid: int, kind: str, *, right: bool, at: Any = NOW) -> int:
    aid = attempts.start(db, uid, kind, at)  # type: ignore[arg-type]
    for it in attempts.items(db, aid):
        mask = sum(1 << k for k, s in enumerate(it.statements) if s.correct == right)
        attempts.save_answer(db, aid, uid, it.pos, selected=mask, flagged=False, now=at)
    attempts.submit(db, aid, uid, at)
    return aid


def test_load_filters_by_kind_group_date_and_drops_void(
    db: Connection, active: int
) -> None:
    make(db, "practice")
    make(db, "real", max_retries=5, lock_after_pass=False)
    a, b = make_account(db, "a@school.se"), make_account(db, "b@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, a)
    sit(db, a, "practice", right=True)
    sit(db, a, "real", right=True)
    later = sit(db, b, "real", right=False, at=NOW + timedelta(days=3))
    voided = sit(db, b, "real", right=True, at=NOW + timedelta(days=3))
    attempts.void(db, voided, "x", actor_id=ACTOR, now=NOW)
    assert {r.id for r in stats.load(db, stats.Filters())} == {2, later}
    assert len(stats.load(db, stats.Filters(kind="both"))) == 3
    assert len(stats.load(db, stats.Filters(kind="practice"))) == 1
    assert [r.user_id for r in stats.load(db, stats.Filters(group_id=gid))] == [a]
    assert [
        r.id for r in stats.load(db, stats.Filters(since=NOW + timedelta(days=1)))
    ] == [later]
    assert [
        r.id for r in stats.load(db, stats.Filters(before=NOW + timedelta(days=1)))
    ] == [2]
    every = stats.load(db, stats.Filters(kind="both"))
    assert all(len(r.items) == 4 for r in every)
    assert stats.item_analysis(every)


def test_group_progress(db: Connection, active: int) -> None:
    make(db, "practice")
    make(db, "real")
    a, b = make_account(db, "a@school.se"), make_account(db, "b@school.se")
    gid = make_group(db, "3A")
    add_member(db, gid, a)
    add_member(db, gid, b)
    sit(db, a, "practice", right=False)
    sit(db, a, "practice", right=True)
    sit(db, a, "real", right=True)
    attempts.start(db, b, "real", NOW)
    rows = {r.name: r for r in stats.group_progress(db, gid)}
    assert (
        rows["A"].practice_count,
        rows["A"].best_practice,
        rows["A"].real_result,
    ) == (2, 100.0, "passed")
    assert (
        rows["B"].practice_count,
        rows["B"].best_practice,
        rows["B"].real_result,
    ) == (0, None, "in progress")


# --- charts ------------------------------------------------------------------------------------------


def test_charts_are_svg_with_classes_and_escaped_labels() -> None:
    svg = str(charts.histogram([0, 2, 1], pass_percent=70, title="<b>x</b>"))
    assert svg.startswith("<svg") and "chart-bar" in svg and "chart-pass" in svg
    assert "style=" not in svg and "&lt;b&gt;" in svg
    bars = str(charts.bars([("<script>", 50.0)], marker=70, title="t"))
    assert "<script>" not in bars and "&lt;script&gt;" in bars
    assert str(charts.histogram([], pass_percent=None, title="t")) == ""


def test_bar_labels_round_down_like_every_other_percent() -> None:
    bars = str(charts.bars([("A", 69.96)], marker=70, title="t"))
    assert "69.9 %" in bars and "70 %" not in bars
