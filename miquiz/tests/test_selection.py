"""Pool, satisfiability and the draw (design §6.3, D12, D33, Q4)."""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from miquiz.profiles import DIFFICULTIES, SOURCES, Profile
from miquiz.selection import (
    STATEMENTS_PER_QUESTION,
    BankView,
    Draw,
    Exposure,
    IssueCode,
    QuestionMeta,
    SeenAttempt,
    Unsatisfiable,
    build_history,
    check_satisfiable,
    draw,
    mix_quotas,
    new_seed,
    pool,
    shown_statements,
)
from tests.conftest import BANK_DIR

DOC: dict[str, Any] = json.loads((BANK_DIR / "questions.json").read_text("utf-8"))
BANK = BankView.from_document(DOC)
AREAS = BANK.area_order
T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def profile(kind: str = "practice", **kw: Any) -> Profile:
    return Profile.model_validate({"name": "P", "kind": kind, **kw})


def ids_in(area: str) -> list[str]:
    return [q.id for q in BANK.questions if q.area == area]


def run(p: Profile, history: dict[str, Exposure] | None = None, seed: int = 1) -> Draw:
    return draw(BANK, p, history or {}, random.Random(seed))


def by_id() -> dict[str, QuestionMeta]:
    return {q.id: q for q in BANK.questions}


def book_key(qid: str) -> tuple[int, str]:
    return (AREAS.index(by_id()[qid].area), qid)


AREA1 = AREAS[0]
AREA1_IDS = ids_in(AREA1)  # 15 questions
NARROW: dict[str, Any] = {"areas": [AREA1]}


# --- the bank view ----------------------------------------------------------------


def test_bank_view_keeps_book_order() -> None:
    assert AREAS == tuple(a["id"] for a in DOC["areas"])
    assert len(BANK.questions) == 60
    keys = [(AREAS.index(q.area), q.id) for q in BANK.questions]
    assert keys == sorted(keys)
    q = by_id()["KC-01-02"]
    assert (q.area, q.difficulty, q.numerical, q.source) == (
        "order-types",
        "Medium",
        True,
        "knowledge_check",
    )


def test_bank_view_sorts_questions_given_out_of_order() -> None:
    doc = {
        "areas": [{"id": "b"}, {"id": "a"}],
        "questions": [
            _q("Q3", "a"),
            _q("Q2", "b"),
            _q("Q1", "a"),
        ],
    }
    assert [q.id for q in BankView.from_document(doc).questions] == ["Q2", "Q1", "Q3"]


def _q(qid: str, area: str) -> dict[str, Any]:
    return {
        "id": qid,
        "area": area,
        "difficulty": "Easy",
        "numerical": False,
        "source": "quiz",
    }


@pytest.mark.parametrize(
    "doc",
    [
        {"areas": [{"id": "a"}], "questions": [_q("Q1", "zz")]},
        {"areas": [{"id": "a"}], "questions": [_q("Q1", "a"), _q("Q1", "a")]},
        {"areas": [{"id": "a"}, {"id": "a"}], "questions": []},
    ],
    ids=["unknown area", "duplicate question", "duplicate area"],
)
def test_bank_view_rejects_inconsistent_documents(doc: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        BankView.from_document(doc)


# --- pool ---------------------------------------------------------------------------

POOL_CASES: list[tuple[str, dict[str, Any], Callable[[QuestionMeta], bool]]] = [
    ("everything", {}, lambda q: True),
    ("areas", {"areas": [AREAS[1], AREAS[3]]}, lambda q: q.area in AREAS[1::2]),
    ("difficulties", {"difficulties": ["Hard"]}, lambda q: q.difficulty == "Hard"),
    ("numerical only", {"numerical": "only"}, lambda q: q.numerical),
    ("numerical exclude", {"numerical": "exclude"}, lambda q: not q.numerical),
    ("sources", {"sources": ["quiz"]}, lambda q: q.source == "quiz"),
    (
        "combined",
        {"areas": [AREA1], "difficulties": ["Easy", "Hard"], "sources": ["quiz"]},
        lambda q: q.area == AREA1 and q.difficulty != "Medium" and q.source == "quiz",
    ),
]


@pytest.mark.parametrize(
    ("label", "kw", "keep"), POOL_CASES, ids=[c[0] for c in POOL_CASES]
)
def test_pool_filters(
    label: str, kw: dict[str, Any], keep: Callable[[QuestionMeta], bool]
) -> None:
    got = pool(BANK, profile(**kw))
    assert got == tuple(q for q in BANK.questions if keep(q))
    assert got  # every case matches something in the synthetic bank


# --- satisfiability -------------------------------------------------------------------


def test_check_counts_per_area_and_difficulty() -> None:
    check = check_satisfiable(BANK, profile(difficulties=["Easy"], question_count=5))
    assert check.ok
    assert check.total == 20
    assert list(check.per_area) == list(AREAS)
    assert sum(check.per_area.values()) == 20
    assert dict(check.per_difficulty) == {"Easy": 20, "Medium": 0, "Hard": 0}


CHECK_CASES: list[tuple[str, dict[str, Any], list[IssueCode], list[IssueCode]]] = [
    ("default", {}, [], []),
    ("exactly the pool", {"question_count": 60}, [], []),
    ("pool too small", {"question_count": 61}, [IssueCode.POOL_TOO_SMALL], []),
    (
        "area too small",
        {"per_area_counts": {AREA1: 16}},
        [IssueCode.AREA_TOO_SMALL],
        [],
    ),
    (
        "per-area count in a filtered area",
        {"per_area_counts": {AREA1: 6}, "difficulties": ["Easy"]},
        [IssueCode.AREA_TOO_SMALL],
        [],
    ),
    (
        "per-area unknown area",
        {"per_area_counts": {"nope": 1}},
        [IssueCode.UNKNOWN_AREA],
        [],
    ),
    (
        "areas filter with unknown area",
        {"areas": [AREA1, "nope"], "question_count": 5},
        [],
        [IssueCode.UNKNOWN_AREA],
    ),
    (
        "mix level short",
        {"question_count": 40, "difficulty_mix": {"Easy": 80, "Hard": 20}},
        [],
        [IssueCode.LEVEL_SHORT],
    ),
    (
        "mix level short and pool too small",
        {
            "difficulties": ["Easy", "Hard"],
            "question_count": 41,
            "difficulty_mix": {"Easy": 50, "Hard": 50},
        },
        [IssueCode.POOL_TOO_SMALL],
        [IssueCode.LEVEL_SHORT],  # Easy gets 21 of 41 (tie goes to Easy)
    ),
]


@pytest.mark.parametrize(
    ("label", "kw", "problems", "warnings"),
    CHECK_CASES,
    ids=[c[0] for c in CHECK_CASES],
)
def test_check_satisfiable(
    label: str, kw: dict[str, Any], problems: list[IssueCode], warnings: list[IssueCode]
) -> None:
    check = check_satisfiable(BANK, profile(**kw))
    assert [i.code for i in check.problems] == problems
    assert [i.code for i in check.warnings] == warnings
    assert check.ok == (not problems)
    for issue in (*check.problems, *check.warnings):
        assert issue.message  # readable for the editor


def test_issue_details() -> None:
    check = check_satisfiable(BANK, profile(per_area_counts={AREA1: 16}))
    (issue,) = check.problems
    assert (issue.subject, issue.needed, issue.available) == (AREA1, 16, 15)
    assert AREA1 in issue.message and "16" in issue.message


@pytest.mark.parametrize(
    ("count", "mix", "expected"),
    [
        (10, {"Easy": 50, "Hard": 50}, {"Easy": 5, "Hard": 5}),
        (7, {"Easy": 50, "Hard": 50}, {"Easy": 4, "Hard": 3}),  # tie: book order
        (
            10,
            {"Easy": 33, "Medium": 33, "Hard": 34},
            {"Easy": 3, "Medium": 3, "Hard": 4},
        ),
        (
            3,
            {"Easy": 33, "Medium": 33, "Hard": 34},
            {"Easy": 1, "Medium": 1, "Hard": 1},
        ),
        (
            20,
            {"Easy": 15, "Medium": 35, "Hard": 50},
            {"Easy": 3, "Medium": 7, "Hard": 10},
        ),
        (
            1,
            {"Easy": 10, "Medium": 45, "Hard": 45},
            {"Easy": 0, "Medium": 1, "Hard": 0},
        ),
        (5, {"Hard": 100}, {"Hard": 5}),
    ],
)
def test_mix_quotas_use_largest_remainders(
    count: int, mix: dict[str, int], expected: dict[str, int]
) -> None:
    got = mix_quotas(count, mix)  # type: ignore[arg-type]
    assert got == expected
    assert sum(got.values()) == count


# --- the draw: basics -----------------------------------------------------------------


def test_draw_returns_book_order_and_statement_permutations() -> None:
    d = run(profile(question_count=20), seed=5)
    assert len(d.items) == 20
    assert len(set(d.question_ids)) == 20
    assert list(d.question_ids) == sorted(d.question_ids, key=book_key)
    for item in d.items:
        assert sorted(item.statement_order) == list(range(STATEMENTS_PER_QUESTION))
    assert d.reused_known_questions == 0
    # the statements are really shuffled across the attempt
    assert len({i.statement_order for i in d.items}) > 1


def test_draw_is_deterministic_per_seed_and_varies_across_seeds() -> None:
    p = profile(question_count=10)
    assert run(p, seed=42) == run(p, seed=42)
    assert len({run(p, seed=s).question_ids for s in range(10)}) > 1


def test_draw_raises_when_the_profile_cannot_be_met() -> None:
    with pytest.raises(Unsatisfiable) as exc:
        run(profile(question_count=61))
    assert [i.code for i in exc.value.issues] == [IssueCode.POOL_TOO_SMALL]
    assert "61" in str(exc.value)


# --- the draw: real exclusions (D12, D33) ------------------------------------------------


def test_real_draw_excludes_practice_seen_questions() -> None:
    seen = {
        qid: Exposure(practice_count=1, practice_last=at(0)) for qid in AREA1_IDS[:10]
    }
    for seed in range(20):
        d = run(profile("real", question_count=5, **NARROW), seen, seed)
        assert set(d.question_ids) == set(AREA1_IDS[10:])
        assert d.reused_known_questions == 0


def test_real_draw_excludes_questions_whose_key_was_shown() -> None:
    seen = {
        qid: Exposure(real_key_count=1, real_key_last=at(0)) for qid in AREA1_IDS[:10]
    }
    d = run(profile("real", question_count=5, **NARROW), seen)
    assert set(d.question_ids) == set(AREA1_IDS[10:])


def test_real_draw_prefers_questions_not_seen_in_real_attempts() -> None:
    seen = {qid: Exposure(real_nokey_last=at(0)) for qid in AREA1_IDS[:10]}
    for seed in range(20):
        d = run(profile("real", question_count=5, **NARROW), seen, seed)
        assert set(d.question_ids) == set(AREA1_IDS[10:])
        assert d.reused_known_questions == 0


def test_real_draw_adds_back_the_least_recently_seen_without_key() -> None:
    # 10 seen in real exams without the key at hours 0..9; 5 never seen.
    seen = {
        qid: Exposure(real_nokey_last=at(h)) for h, qid in enumerate(AREA1_IDS[:10])
    }
    d = run(profile("real", question_count=8, **NARROW), seen)
    assert set(d.question_ids) == set(AREA1_IDS[10:]) | set(AREA1_IDS[:3])
    assert d.reused_known_questions == 0


@pytest.mark.parametrize(
    ("count", "reused"),
    [(11, []), (12, [1]), (13, [0, 1]), (14, [0, 1, 2]), (15, [0, 1, 2, 3])],
)
def test_real_shortfall_reuses_known_by_fewest_exposures_then_oldest(
    count: int, reused: list[int]
) -> None:
    known = {
        # one exposure each: the older one (1) goes first
        AREA1_IDS[0]: Exposure(practice_count=1, practice_last=at(5)),
        AREA1_IDS[1]: Exposure(real_key_count=1, real_key_last=at(1)),
        # practice and a full real attempt add up to two exposures, which
        # outweighs being the oldest
        AREA1_IDS[2]: Exposure(
            practice_count=1, practice_last=at(0), real_key_count=1, real_key_last=at(0)
        ),
        AREA1_IDS[3]: Exposure(practice_count=3, practice_last=at(0)),
    }
    # the other 11 were seen without the key, so they are not known
    others = {qid: Exposure(real_nokey_last=at(9)) for qid in AREA1_IDS[4:]}
    d = run(profile("real", question_count=count, **NARROW), {**known, **others})
    expected = {AREA1_IDS[i] for i in reused}
    assert set(d.question_ids) == set(AREA1_IDS[4:]) | expected
    assert d.reused_known_questions == len(reused)
    assert {i.question_id for i in d.items if i.reused_known} == expected


def test_real_shortfall_with_ties_is_broken_by_the_seed() -> None:
    known = {qid: Exposure(practice_count=1, practice_last=at(0)) for qid in AREA1_IDS}
    p = profile("real", question_count=3, **NARROW)
    draws = {run(p, known, seed).question_ids for seed in range(20)}
    assert len(draws) > 1
    for seed in range(5):
        assert run(p, known, seed).reused_known_questions == 3


def test_real_draw_keeps_known_out_when_other_areas_have_room() -> None:
    known = {
        q.id: Exposure(practice_count=1, practice_last=at(0)) for q in BANK.questions
    }
    fresh = AREA1_IDS[:2]
    for qid in fresh:
        del known[qid]
    d = run(profile("real", question_count=5), known)
    assert set(fresh) <= set(d.question_ids)
    assert d.reused_known_questions == 3


# --- the draw: practice -------------------------------------------------------------------


def test_practice_draw_prefers_questions_not_seen_in_practice() -> None:
    seen = {
        qid: Exposure(practice_count=1, practice_last=at(0)) for qid in AREA1_IDS[:10]
    }
    for seed in range(20):
        d = run(profile(question_count=5, **NARROW), seen, seed)
        assert set(d.question_ids) == set(AREA1_IDS[10:])


def test_practice_draw_never_removes_real_seen_questions() -> None:
    seen = {
        qid: Exposure(real_key_count=1, real_key_last=at(0), real_nokey_last=at(1))
        for qid in AREA1_IDS
    }
    d = run(profile(question_count=15, **NARROW), seen)
    assert set(d.question_ids) == set(AREA1_IDS)
    assert d.reused_known_questions == 0  # only real draws report reuse


def test_practice_refill_by_fewest_practice_exposures_then_oldest() -> None:
    seen = {
        qid: Exposure(practice_count=2, practice_last=at(h))
        for h, qid in enumerate(AREA1_IDS)
    }
    seen[AREA1_IDS[14]] = Exposure(practice_count=1, practice_last=at(99))
    d = run(profile(question_count=3, **NARROW), seen)
    assert set(d.question_ids) == {AREA1_IDS[14], AREA1_IDS[0], AREA1_IDS[1]}
    assert d.reused_known_questions == 0


# --- the draw: quotas ---------------------------------------------------------------------


def test_per_area_counts_are_met() -> None:
    counts = {AREAS[0]: 3, AREAS[2]: 5}
    d = run(profile(per_area_counts=counts))
    got = Counter(by_id()[q].area for q in d.question_ids)
    assert got == Counter(counts)


def test_per_area_shortfall_is_filled_inside_the_area() -> None:
    # area 1: everything known; area 2: everything fresh.
    known = {qid: Exposure(practice_count=1, practice_last=at(0)) for qid in AREA1_IDS}
    p = profile("real", per_area_counts={AREAS[0]: 2, AREAS[1]: 2})
    d = run(p, known)
    got = Counter(by_id()[q].area for q in d.question_ids)
    assert got == Counter({AREAS[0]: 2, AREAS[1]: 2})
    assert d.reused_known_questions == 2


def test_difficulty_mix_is_met() -> None:
    p = profile(
        question_count=10, difficulty_mix={"Easy": 30, "Medium": 30, "Hard": 40}
    )
    d = run(p)
    got = Counter(by_id()[q].difficulty for q in d.question_ids)
    assert got == Counter({"Easy": 3, "Medium": 3, "Hard": 4})


def test_short_mix_level_is_filled_from_other_allowed_levels() -> None:
    # 20 Hard questions in the bank; a 100 % Hard mix of 25 takes all of them
    # and fills 5 from the other allowed level.
    p = profile(
        question_count=25,
        difficulties=["Medium", "Hard"],
        difficulty_mix={"Hard": 100},
    )
    d = run(p)
    got = Counter(by_id()[q].difficulty for q in d.question_ids)
    assert got == Counter({"Hard": 20, "Medium": 5})


def test_mix_shortfall_of_unknown_questions_reuses_inside_the_level() -> None:
    hard = [q.id for q in BANK.questions if q.difficulty == "Hard"]
    known = {qid: Exposure(practice_count=1, practice_last=at(0)) for qid in hard}
    p = profile("real", question_count=10, difficulty_mix={"Easy": 50, "Hard": 50})
    d = run(p, known)
    got = Counter(by_id()[q].difficulty for q in d.question_ids)
    assert got == Counter({"Easy": 5, "Hard": 5})
    assert d.reused_known_questions == 5


# --- history ------------------------------------------------------------------------------


def test_build_history_applies_the_known_rule() -> None:
    attempts = [
        SeenAttempt("practice", "per_area", at(1), ("A", "B")),
        SeenAttempt("practice", None, at(3), ("A",)),  # e.g. a void attempt
        SeenAttempt("real", "full", at(2), ("B", "C")),
        SeenAttempt("real", "per_area", at(4), ("C", "D")),
        SeenAttempt("real", "pass_fail", at(0), ("D",)),
    ]
    h = build_history(attempts)
    assert h["A"] == Exposure(practice_count=2, practice_last=at(3))
    assert h["B"] == Exposure(
        practice_count=1, practice_last=at(1), real_key_count=1, real_key_last=at(2)
    )
    assert h["C"] == Exposure(
        real_key_count=1, real_key_last=at(2), real_nokey_last=at(4)
    )
    assert h["D"] == Exposure(real_nokey_last=at(4))
    assert [k for k in "ABCD" if h[k].known] == ["A", "B", "C"]
    assert h["B"].exposures == 2 and h["B"].last_exposure == at(2)
    assert h["D"].exposures == 0 and h["D"].last_exposure is None


@pytest.mark.parametrize(
    "kw",
    [
        {"practice_count": 1},
        {"practice_last": T0},
        {"real_key_count": 1},
        {"real_key_last": T0},
        {"practice_count": -1, "practice_last": T0},
    ],
)
def test_exposure_counts_and_times_go_together(kw: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        Exposure(**kw)


def test_new_seed_is_63_bits() -> None:
    seeds = [new_seed() for _ in range(200)]
    assert all(0 <= s < 2**63 for s in seeds)
    assert len(set(seeds)) == 200


# --- properties ---------------------------------------------------------------------------

QIDS = [q.id for q in BANK.questions]


@st.composite
def histories(draw_: st.DrawFn) -> dict[str, Exposure]:
    # Half the time every question has a history, so that shortfalls (most of
    # the pool known) are common rather than rare.
    if draw_(st.booleans()):
        chosen = QIDS
    else:
        chosen = draw_(st.lists(st.sampled_from(QIDS), unique=True, max_size=60))
    out: dict[str, Exposure] = {}
    for qid in chosen:
        pc = draw_(st.integers(0, 3))
        rk = draw_(st.integers(0, 2))
        nk = draw_(st.booleans())
        hours = st.integers(0, 5)
        out[qid] = Exposure(
            practice_count=pc,
            practice_last=at(draw_(hours)) if pc else None,
            real_key_count=rk,
            real_key_last=at(draw_(hours)) if rk else None,
            real_nokey_last=at(draw_(hours)) if nk else None,
        )
    return out


@st.composite
def profiles(draw_: st.DrawFn) -> Profile:
    kind = draw_(st.sampled_from(["practice", "real"]))
    areas = draw_(st.lists(st.sampled_from(AREAS), unique=True, max_size=4))
    difficulties = draw_(
        st.lists(st.sampled_from(DIFFICULTIES), unique=True, min_size=1)
    )
    sources = draw_(st.lists(st.sampled_from(SOURCES), unique=True, min_size=1))
    numerical = draw_(st.sampled_from(["include", "exclude", "only"]))
    mode = draw_(st.sampled_from(["uniform", "per_area", "mix"]))
    kw: dict[str, Any] = {
        "areas": areas,
        "difficulties": difficulties,
        "sources": sources,
        "numerical": numerical,
        "question_count": draw_(st.integers(1, 12)),
    }
    if mode == "per_area":
        keys = draw_(st.lists(st.sampled_from(areas or AREAS), unique=True, min_size=1))
        kw["per_area_counts"] = {a: draw_(st.integers(1, 3)) for a in keys}
    elif mode == "mix":
        levels = draw_(st.lists(st.sampled_from(difficulties), unique=True, min_size=1))
        cuts = sorted(
            draw_(
                st.lists(
                    st.integers(1, 99),
                    unique=True,
                    min_size=len(levels) - 1,
                    max_size=len(levels) - 1,
                )
            )
        )
        bounds = [0, *cuts, 100]
        kw["difficulty_mix"] = {
            level: bounds[i + 1] - bounds[i] for i, level in enumerate(levels)
        }
    return profile(kind, **kw)


def _matches(q: QuestionMeta, p: Profile) -> bool:
    return (
        (not p.areas or q.area in p.areas)
        and q.difficulty in p.difficulties
        and q.source in p.sources
        and (p.numerical == "include" or (p.numerical == "only") == q.numerical)
    )


def _exposure_key(e: Exposure) -> tuple[int, float]:
    last = e.last_exposure
    return (e.exposures, last.timestamp() if last else 0.0)


@settings(max_examples=300, deadline=None)
@given(p=profiles(), history=histories(), seed=st.integers(0, 2**63 - 1))
def test_draw_properties(p: Profile, history: dict[str, Exposure], seed: int) -> None:
    check = check_satisfiable(BANK, p)
    if not check.ok:
        with pytest.raises(Unsatisfiable):
            draw(BANK, p, history, random.Random(seed))
        return
    d = draw(BANK, p, history, random.Random(seed))
    meta = by_id()
    drawn = [meta[q] for q in d.question_ids]

    # size, no duplicates, book order, every filter respected
    assert len(drawn) == p.effective_count
    assert len(set(d.question_ids)) == len(drawn)
    assert list(d.question_ids) == sorted(d.question_ids, key=book_key)
    assert all(_matches(q, p) for q in drawn)
    # deterministic per seed and history
    assert draw(BANK, p, history, random.Random(seed)) == d

    # quotas
    if p.per_area_counts is not None:
        assert Counter(q.area for q in drawn) == Counter(p.per_area_counts)
    if p.difficulty_mix is not None:
        available = Counter(q.difficulty for q in pool(BANK, p))
        quotas = mix_quotas(p.effective_count, p.difficulty_mix)
        got = Counter(q.difficulty for q in drawn)
        for level, quota in quotas.items():
            assert got[level] >= min(quota, available[level])

    never = Exposure()
    reused = {i.question_id for i in d.items if i.reused_known}
    if p.kind == "practice":
        assert not reused
        return
    assert reused == {q for q in d.question_ids if history.get(q, never).known}
    if p.difficulty_mix is not None:
        return  # buckets overlap through the refill; covered by table tests
    # known questions only as a last resort, exactly the missing number,
    # least exposed first, inside each quota bucket
    buckets = (
        {a: [q for q in pool(BANK, p) if q.area == a] for a in p.per_area_counts}
        if p.per_area_counts is not None
        else {None: list(pool(BANK, p))}
    )
    for key, bucket in buckets.items():
        need = p.per_area_counts[key] if p.per_area_counts and key else len(drawn)
        fresh = [q for q in bucket if not history.get(q.id, never).known]
        used = [q for q in bucket if q.id in reused]
        assert len(used) == max(0, need - len(fresh))
        skipped = [
            q for q in bucket if history.get(q.id, never).known and q.id not in reused
        ]
        if used and skipped:
            worst_used = max(_exposure_key(history[q.id]) for q in used)
            best_skipped = min(_exposure_key(history[q.id]) for q in skipped)
            assert worst_used <= best_skipped


# --- fewer statements than the bank has -------------------------------------------------


def test_showing_every_statement_keeps_the_order_and_uses_no_randomness() -> None:
    rng = random.Random(1)
    before = rng.getstate()
    order = (3, 1, 4, 0, 2)
    assert shown_statements(order, [False] * 4 + [True], 5, rng) == order
    assert rng.getstate() == before


@pytest.mark.parametrize("count", [3, 4])
def test_shown_statements_always_have_a_true_one_at_any_letter(count: int) -> None:
    rng = random.Random(1)
    letters: Counter[int] = Counter()
    for _ in range(3000):
        order = list(range(5))
        rng.shuffle(order)
        shown = shown_statements(order, [False, False, True, False, False], count, rng)
        assert len(set(shown)) == count
        letters[shown.index(2)] += 1
    # The true statement is as likely at every letter: the reshuffle hints nothing.
    assert sorted(letters) == list(range(count))
    assert all(abs(n - 3000 / count) < 150 for n in letters.values())


def test_shown_statements_refuses_what_it_cannot_show() -> None:
    rng = random.Random(1)
    with pytest.raises(ValueError, match="true statement"):
        shown_statements(range(5), [False] * 5, 3, rng)
    with pytest.raises(ValueError, match="cannot show"):
        shown_statements(range(5), [True] * 5, 6, rng)
