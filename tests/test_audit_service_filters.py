"""The Audit GUI's typed filter grammar (workplan AG10, design §8.1)."""

from __future__ import annotations

import pytest

from edumatcher.audit.service import filters
from edumatcher.audit.service.filters import EVENTS, FINDINGS, LIFELINES, FilterError


def _chips(target: str, text: str) -> list[tuple[str, str, list[object]]]:
    return [
        (c.field, c.op, list(c.values)) for c in filters.parse(target, text).clauses
    ]


# --- What parses ------------------------------------------------------------


def test_the_designs_example_parses_to_typed_clauses() -> None:
    flt = filters.parse(
        LIFELINES, "gateway:GW3 end:cancel.owner lifetime<500ms phase:continuous"
    )
    assert [(c.field, c.op, c.values) for c in flt.clauses] == [
        ("end", ":", ("cancel.owner",)),
        ("gateway", ":", ("GW3",)),
        ("lifetime", "<", (500_000_000,)),
        ("phase", ":", ("CONTINUOUS",)),
    ]
    # The canonical text names every value as the server reads it.
    assert flt.text == "end:cancel.owner gateway:GW3 lifetime<500ms phase:CONTINUOUS"


def test_the_canonical_text_parses_back_to_itself_and_ignores_order() -> None:
    a = filters.parse(EVENTS, "symbol:AAA topic:order.  gateway:T1,T2")
    b = filters.parse(EVENTS, "gateway:T1,T2 topic:order. symbol:AAA")
    assert a.text == b.text and a.digest() == b.digest()
    assert filters.parse(EVENTS, a.text).text == a.text
    assert filters.parse(EVENTS, "").clauses == ()
    assert filters.parse(EVENTS, "   ").text == ""


def test_comma_lists_are_alternatives_and_quotes_keep_spaces_and_commas() -> None:
    assert _chips(EVENTS, "gateway:T1,T2") == [("gateway", ":", ["T1", "T2"])]
    assert _chips(EVENTS, 'symbol:"A B,C"') == [("symbol", ":", ["A B,C"])]


@pytest.mark.parametrize(
    ("text", "ns"),
    [
        ("lifetime<1500ns", 1500),
        ("lifetime<2us", 2000),
        ("lifetime<=1.5s", 1_500_000_000),
        ("lifetime>2m", 120_000_000_000),
        ("lifetime>=1h", 3_600_000_000_000),
    ],
)
def test_durations_take_a_unit(text: str, ns: int) -> None:
    assert filters.parse(LIFELINES, text).clauses[0].values == (ns,)


def test_times_are_iso_or_epoch_nanoseconds_on_the_receipt_clock() -> None:
    iso = filters.parse(EVENTS, "time>=2026-06-15T07:00:01.000000123Z").clauses[0]
    assert iso.values == (1_781_506_801_000_000_123,)
    assert filters.parse(EVENTS, "time>=1781506801000000123").clauses[0] == iso
    # No offset: UTC (pm-audit-cli's rule); an offset is honoured.
    assert filters.parse(EVENTS, "time<2026-06-15T09:00:00+02:00").clauses[
        0
    ].values == (1_781_506_800_000_000_000,)
    assert filters.parse(EVENTS, "time<2026-06-15T07:00:00").clauses[0].values == (
        1_781_506_800_000_000_000,
    )


def test_enums_are_case_insensitive_and_severity_is_ordered() -> None:
    assert _chips(FINDINGS, "lane:Evidence severity>=WARN") == [
        ("lane", ":", ["evidence"]),
        ("severity", ">=", ["warn"]),
    ]
    flt = filters.parse(FINDINGS, "severity>=warn")
    assert [s for s in ("info", "warn", "error") if flt.test({"severity": s})] == [
        "warn",
        "error",
    ]


# --- Testing rows -------------------------------------------------------------


def test_a_filter_tests_typed_attributes() -> None:
    flt = filters.parse(LIFELINES, "gateway:A,B lifetime<1s side:buy")
    assert flt.test({"gateway": "A", "lifetime": 10, "side": "BUY"})
    assert not flt.test({"gateway": "C", "lifetime": 10, "side": "BUY"})
    assert not flt.test({"gateway": "A", "lifetime": 2_000_000_000, "side": "BUY"})
    # Unknown (an order still resting has no lifetime) never matches.
    assert not flt.test({"gateway": "A", "lifetime": None, "side": "BUY"})
    assert filters.parse(EVENTS, "topic:order.").test({"topic": "order.new"})
    assert not filters.parse(EVENTS, "topic:order.").test({"topic": "trade.executed"})


# --- What does not ------------------------------------------------------------


def _error(target: str, text: str) -> FilterError:
    with pytest.raises(FilterError) as caught:
        filters.parse(target, text)
    return caught.value


def test_an_unknown_field_is_refused_with_suggestions() -> None:
    err = _error(LIFELINES, "gatway:GW3")
    assert err.clause == "gatway:GW3"
    assert (err.term, err.suggestions) == ("gatway", ["gateway"])
    # Nothing close: every field it could have meant.
    assert _error(EVENTS, "colour:red").suggestions == sorted(filters.fields(EVENTS))


def test_an_unknown_enum_value_is_refused_with_suggestions() -> None:
    err = _error(LIFELINES, "end:filled,filed")
    assert (err.term, err.suggestions) == ("filed", ["filled"])
    assert "end" in str(err)


@pytest.mark.parametrize(
    "text",
    [
        "gateway",  # no operator
        "gateway:",  # no value
        "gateway<GW3",  # an id is not ordered
        "lifetime<500",  # no unit
        "lifetime<500ly",
        "lifetime<1,2s",  # a list under an ordered operator
        "run:x",
        "time>yesterday",
        'symbol:"AAA',  # an unclosed quote
        "symbol:AAA symbol:BBB",  # the same field twice: use a list
        "Gateway:GW3",  # field names are lower case
    ],
)
def test_malformed_clauses_are_refused(text: str) -> None:
    target = LIFELINES if "lifetime" in text else EVENTS
    assert str(_error(target, text))


def test_a_filter_is_bounded() -> None:
    assert "characters" in str(_error(EVENTS, "symbol:" + "A" * 600))
    many = " ".join(f"run:{i}" for i in range(13))
    assert "clauses" in str(_error(EVENTS, many))
    wide = "gateway:" + ",".join(f"G{i}" for i in range(21))
    assert "values" in str(_error(EVENTS, wide))


def test_each_target_has_its_own_fields() -> None:
    assert "lifetime" in filters.fields(LIFELINES)
    assert _error(EVENTS, "lifetime<1s").suggestions  # not an events field
    assert set(filters.fields(FINDINGS)) == {
        "lane",
        "severity",
        "code",
        "origin",
        "kind",
        "symbol",
        "gateway",
    }


def test_route_parameters_join_the_same_filter() -> None:
    """A route's own parameters are clauses of one filter, so ``?symbol=AAA``
    and ``?q=symbol:AAA`` are the same filter (and the same cursor)."""
    a = filters.parse(EVENTS, "", extra=[("symbol", ":", "AAA")])
    b = filters.parse(EVENTS, "symbol:AAA")
    assert a == b
    with pytest.raises(FilterError):
        filters.parse(EVENTS, "symbol:BBB", extra=[("symbol", ":", "AAA")])


def test_every_field_is_documented() -> None:
    for target in (EVENTS, FINDINGS, LIFELINES):
        for field in filters.fields(target).values():
            assert field.help and field.kind in filters.KINDS


def test_the_in_app_help_lists_every_lifelines_field() -> None:
    """The Audit GUI's help names the fields its filter bar takes, as the
    server's registry spells them (the help is static: this keeps it so)."""
    from pathlib import Path

    help_ts = Path(__file__).parents[1] / "web-apps/audit-gui/apps/web/src/components/help/helpContent.ts"  # fmt: skip
    text = help_ts.read_text(encoding="utf-8")
    start = text.index('id: "filters"')
    topic = text[start : text.index("\n  },\n", start)]
    for name, field in filters.fields(LIFELINES).items():
        assert f"{name}:" in topic or f"{name}<" in topic, name
        for value in field.values:
            assert value.lower() in topic.lower(), (name, value)


def test_the_parsed_body_gives_times_as_strings() -> None:
    """Epoch nanoseconds exceed a JavaScript number: a time clause's values
    go over JSON as decimal strings (a browser refuses an unsafe integer);
    durations, far below 2**53, stay numbers."""
    events = filters.parse(EVENTS, "time>=1781506800001000000").body()
    assert events["clauses"][0]["values"] == ["1781506800001000000"]
    lifelines = filters.parse(LIFELINES, "lifetime<500ms").body()
    assert lifelines["clauses"][0]["values"] == [500_000_000]
