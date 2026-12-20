"""Phase 6.1e: ``system`` part one — fifteen topics, five maps, one collision.

What this file pins, in order of how much it cost to learn:

* **The class-name collision.** ``types: SessionSchedule`` beside a
  ``session_schedule`` message emitted ``class SessionSchedule`` twice into one
  module, and the second silently shadowed the first. ``lint``, ``pm-msgen
  check`` and black all passed on that spec. The loader rejects it now; the
  guard itself is tested in ``test_msgen_nested.py``, and what is pinned *here*
  is the property it protects — no generated module defines a class twice.
* **The five map conversions**, each judged separately (design section 28.2).
* **One spelling of tick scale.** ``tick_decimals``, the integer the engine
  holds, rather than ``tick_size`` — which two consumers reconstructed with
  ``round(-log10(x))`` and a third read under a name no producer sent.
* **The inbound clamps.** Five wire reads that fed spec-bounded reply fields
  ahead of the reply: section 22.3's silent non-answer, five times.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from edumatcher.models import message as M
from edumatcher.models.generated import system as G
from edumatcher.models.generated._runtime import MessageValidationError

REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATED = REPO_ROOT / "src" / "edumatcher" / "models" / "generated"


def _payload(frames: list[bytes]) -> dict[str, Any]:
    from edumatcher.models.message import decode

    _topic, payload = decode(frames)
    return dict(payload)


def _reference(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "gateway_id": "GW1",
        "symbols": [{"symbol": "AAPL", "tick_decimals": 2}],
        "risk": {"default_level": "L1", "levels": [{"name": "L1"}]},
        "indexes": [],
        "schedule": {"sessions_enabled": True, "country": "SE", "schedule": None},
        "config_version": "abc123",
    }
    base.update(over)
    return base


class TestNoGeneratedModuleDefinesAClassTwice:
    """The defect that motivated the loader guard, pinned as a property.

    The guard in ``spec.py`` fails the *spec*; this fails the *output*, which
    is what a future emitter change could break without touching the loader.
    Asserting it over every module rather than over ``system`` alone is the
    point: a scan that only looks where the bug already was is a scan that
    finds it once.
    """

    def test_every_generated_module_has_unique_class_names(self) -> None:
        checked = 0
        for path in sorted(GENERATED.glob("*.py")):
            if path.name.startswith("_"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
            assert len(names) == len(set(names)), f"{path.name} defines a class twice"
            checked += 1
        # Section 23.1: a scan that matched nothing passes for the wrong reason.
        assert checked >= 14, f"expected every family module, scanned {checked}"


class TestSymbolsIsOneCollection:
    """`symbol_meta` was the same instruments written a second time."""

    def test_each_entry_carries_its_own_symbol(self) -> None:
        payload = _payload(
            M.make_symbols_msg(
                "GW1",
                [
                    {"symbol": "AAPL", "tick_decimals": 2, "mm_min_qty": 100},
                    {"symbol": "MSFT", "tick_decimals": 4},
                ],
            )
        )
        assert payload == {
            "symbols": [
                {"symbol": "AAPL", "tick_decimals": 2, "mm_min_qty": 100},
                {"symbol": "MSFT", "tick_decimals": 4},
            ]
        }

    def test_symbol_meta_is_gone(self) -> None:
        payload = _payload(
            M.make_symbols_msg("GW1", [{"symbol": "AAPL", "tick_decimals": 2}])
        )
        assert "symbol_meta" not in payload

    def test_the_optional_market_maker_fields_omit_rather_than_null(self) -> None:
        """Regime 3: "no obligation configured" is not "obligation disabled"."""
        entry = _payload(
            M.make_symbols_msg("GW1", [{"symbol": "AAPL", "tick_decimals": 2}])
        )["symbols"][0]
        assert entry == {"symbol": "AAPL", "tick_decimals": 2}


class TestTickScaleHasOneSpelling:
    def test_symbols_carries_the_exponent_not_the_size(self) -> None:
        entry = _payload(
            M.make_symbols_msg("GW1", [{"symbol": "AAPL", "tick_decimals": 2}])
        )["symbols"][0]
        assert entry["tick_decimals"] == 2
        assert "tick_size" not in entry

    def test_reference_agrees_with_symbols(self) -> None:
        """Two messages, one name for the same number.

        They disagreed before: `system.symbols` said `tick_size`, `book` and
        `system.eod` said `tick_decimals`, and `reference.symbols` said
        `tick_size` again.
        """
        entry = _payload(M.make_reference_msg(**_reference()))["symbols"][0]
        assert entry["tick_decimals"] == 2
        assert "tick_size" not in entry


class TestTheReferenceBundleHasOneShape:
    def test_an_unconfigured_engine_still_answers_completely(self) -> None:
        """It used to reply `{"config_version": None}` and nothing else.

        Every slicing endpoint compensated with `.get(key, {})`, so the second
        shape was invisible until one of them stopped doing it.
        """
        payload = _payload(
            M.make_reference_msg(
                "GW1",
                symbols=[],
                risk={"default_level": None, "levels": []},
                indexes=[],
                schedule={
                    "sessions_enabled": False,
                    "country": None,
                    "schedule": None,
                },
                config_version=None,
            )
        )
        assert payload == {
            "symbols": [],
            "risk": {"levels": []},
            "indexes": [],
            "schedule": {"sessions_enabled": False, "schedule": None},
            "config_version": None,
        }

    def test_config_version_is_present_even_when_null(self) -> None:
        """Regime 2, not 3: every consumer compares it, so it must be there."""
        payload = _payload(M.make_reference_msg(**_reference(config_version=None)))
        assert "config_version" in payload
        assert payload["config_version"] is None

    def test_a_rest_of_day_breaker_level_is_carried_with_a_null_halt_duration(
        self,
    ) -> None:
        """A level with no halt duration halts for the rest of the day.

        The field was required, so the engine raised on building the bundle for
        any config with such a level, no reference reply was ever sent, and the
        gateways' login (bootstrap) timed out as "engine did not answer".
        """
        levels = [
            {"name": "L1", "price_shift_pct": 5.0, "halt_duration_ns": 300},
            {"name": "L3", "price_shift_pct": 20.0, "halt_duration_ns": None},
        ]
        symbol = {
            "symbol": "AAPL",
            "tick_decimals": 2,
            "circuit_breaker": {"reference_window_ns": 1, "levels": levels},
        }
        payload = _payload(M.make_reference_msg(**_reference(symbols=[symbol])))
        sent = payload["symbols"][0]["circuit_breaker"]["levels"]
        assert [lvl["halt_duration_ns"] for lvl in sent] == [300, None]

    def test_symbols_is_a_list_of_records_not_a_map(self) -> None:
        payload = _payload(M.make_reference_msg(**_reference()))
        assert isinstance(payload["symbols"], list)

    def test_risk_levels_is_a_list_of_records_not_a_map(self) -> None:
        payload = _payload(M.make_reference_msg(**_reference()))
        assert payload["risk"]["levels"] == [{"name": "L1"}]

    def test_a_level_without_collar_omits_it_rather_than_sending_an_empty_box(
        self,
    ) -> None:
        payload = _payload(M.make_reference_msg(**_reference()))
        assert "collar" not in payload["risk"]["levels"][0]


class TestTheScheduleRecordIsDeclaredOnce:
    """`session_schedule.schedule` and `reference.schedule` are one shape.

    Which is why the two topics could not be split across 6.1e and 6.1f:
    describing the record in one phase and re-describing it in the next is the
    drift section 1 exists to stop.
    """

    MON = {
        "pre_open": "08:00",
        "opening_auction_start": "09:00",
        "continuous_start": "09:05",
        "closing_auction_start": "17:20",
        "closing_auction_end": "17:30",
    }
    WEEK = {
        "mon": MON,
        "tue": MON,
        "wed": MON,
        "thu": MON,
        "fri": MON,
        "sat": None,
        "sun": None,
        "holidays": None,
        "today": MON,
        "today_is_holiday": False,
        "upcoming_holidays": [{"date": "2026-12-25", "name": "Juldagen"}],
    }

    def test_both_messages_carry_the_same_record(self) -> None:
        standalone = _payload(M.make_session_schedule_msg("GW1", True, self.WEEK))
        bundled = _payload(
            M.make_reference_msg(
                **_reference(
                    schedule={
                        "sessions_enabled": True,
                        "country": "SE",
                        "schedule": self.WEEK,
                    }
                )
            )
        )
        assert standalone["schedule"] == bundled["schedule"]["schedule"]

    def test_no_schedule_is_null_rather_than_an_empty_object(self) -> None:
        """One spelling of the absence. `schedule or {}` was the other."""
        payload = _payload(M.make_session_schedule_msg("GW1", False, None))
        assert payload == {"sessions_enabled": False, "schedule": None}


class TestTheTopicParameterProjection:
    """Section 26.4, verified per message rather than assumed.

    ``include: all`` means "every field except the topic parameters". Two of
    these five repeat the id in the body and three do not, and `pm-msgen check`
    passes either way — which is exactly how 6.1c nearly shipped five messages
    with `symbol` missing.
    """

    @pytest.mark.parametrize(
        "frames",
        [
            M.make_gateway_auth_msg("GW1", True),
            M.make_gateway_bye_msg("GW1", "done"),
        ],
    )
    def test_the_two_that_repeat_the_id_keep_it(self, frames: list[bytes]) -> None:
        assert _payload(frames)["gateway_id"] == "GW1"

    @pytest.mark.parametrize(
        "frames",
        [
            M.make_symbols_msg("GW1", []),
            M.make_session_status_msg(
                "GW1", "CONTINUOUS", "2024-01-09T06:00:00.000Z", True
            ),
            M.make_session_schedule_msg("GW1", False, None),
            M.make_reference_reload_ack_msg("GW1", "c1", True, config_version="v"),
        ],
    )
    def test_the_rest_drop_it(self, frames: list[bytes]) -> None:
        assert "gateway_id" not in _payload(frames)


class TestTheReloadAckVerdict:
    def test_acceptance_carries_the_version_and_no_reason(self) -> None:
        payload = _payload(
            M.make_reference_reload_ack_msg("GW1", "c1", True, config_version="v9")
        )
        assert payload == {"command_id": "c1", "accepted": True, "config_version": "v9"}

    def test_rejection_carries_the_reason_and_no_version(self) -> None:
        payload = _payload(
            M.make_reference_reload_ack_msg("GW1", "c1", False, reason="no config")
        )
        assert payload == {
            "command_id": "c1",
            "accepted": False,
            "reason": "no config",
        }


class TestEodTrimsTheSnapshotAndSaysSo:
    def test_a_full_snapshot_is_trimmed_to_the_five_declared_keys(self) -> None:
        """`SystemEodPayload.from_dict` did this without writing it down."""
        payload = _payload(
            M.make_eod_msg(
                [
                    {
                        "symbol": "AAPL",
                        "tick_decimals": 2,
                        "bids": [{"price": 149.0, "qty": 10, "count": 1}],
                        "asks": [{"price": 151.0, "qty": 10, "count": 1}],
                        "last_price": 150.0,
                        "last_qty": 5,
                        "last_buy_price": 149.5,
                        "recent_trades": [{"id": "T1"}],
                    }
                ]
            )
        )
        book = payload["books"][0]
        assert set(book) == {"symbol", "tick_decimals", "bids", "asks", "last_price"}

    def test_an_instrument_that_never_traded_omits_last_price(self) -> None:
        payload = _payload(
            M.make_eod_msg(
                [{"symbol": "AAPL", "tick_decimals": 2, "bids": [], "asks": []}]
            )
        )
        assert "last_price" not in payload["books"][0]


class TestTheAuditBounds:
    """Section 22.3's silent non-answer, checked by probe rather than reasoning.

    Every one of these validates *before* the reply leaves, so an unbounded
    value would raise inside the builder and the caller would wait for a
    timeout with no answer at all.
    """

    def test_an_over_long_gateway_id_raises_rather_than_shipping(self) -> None:
        with pytest.raises(MessageValidationError):
            M.make_symbols_msg("G" * 33, [])

    def test_an_over_long_command_id_raises(self) -> None:
        with pytest.raises(MessageValidationError):
            M.make_reference_reload_msg("GW1", "c" * 65)

    def test_a_level_name_is_bounded_through_two_levels_of_nesting(self) -> None:
        """The ladder `circuit_breaker.halt.level` quotes onward, bounded at 32.

        6.1c bounded the event; this bounds the configuration it comes from,
        which is where a deployment can introduce a long one.
        """
        with pytest.raises(MessageValidationError):
            M.make_reference_msg(
                **_reference(
                    symbols=[
                        {
                            "symbol": "AAPL",
                            "tick_decimals": 2,
                            "circuit_breaker": {
                                "reference_window_ns": 1,
                                "levels": [
                                    {
                                        "name": "X" * 33,
                                        "price_shift_pct": 1.0,
                                        "halt_duration_ns": 1,
                                    }
                                ],
                            },
                        }
                    ]
                )
            )


class TestTheGeneratedRecordsReplaceTheHandWrittenOnes:
    """`feed_schema`'s three ``system`` dataclasses are gone, not duplicated."""

    def test_feed_schema_no_longer_declares_them(self) -> None:
        from edumatcher.models import feed_schema

        for gone in ("SystemEodPayload", "GatewayAuthPayload", "GatewayByePayload"):
            assert not hasattr(feed_schema, gone)

    def test_the_generated_records_round_trip_what_they_replaced(self) -> None:
        auth = G.GatewayAuth.from_dict(_payload(M.make_gateway_auth_msg("GW1", True)))
        assert (auth.gateway_id, auth.accepted, auth.reason) == ("GW1", True, "")
        bye = G.GatewayBye.from_dict(_payload(M.make_gateway_bye_msg("GW1", "done")))
        assert (bye.gateway_id, bye.reason) == ("GW1", "done")


# ---------------------------------------------------------------------------
# Phase 6.1f — the seven live-state pairs
# ---------------------------------------------------------------------------


class TestTheLastTwoMapsAreLists:
    """`risk_state.symbols` and `volume.symbols`, section 19.2's shape."""

    def test_risk_state_entries_carry_their_own_symbol(self) -> None:
        payload = _payload(
            M.make_risk_state_msg(
                "GW1", [{"symbol": "AAPL", "collar_reference_price": 10.0}]
            )
        )
        assert payload == {
            "symbols": [{"symbol": "AAPL", "collar_reference_price": 10.0}]
        }

    def test_volume_entries_carry_their_own_symbol(self) -> None:
        payload = _payload(
            M.make_volume_msg(
                "GW1",
                [{"symbol": "AAPL", "qty": 10, "value": 1.5, "trades": 2}],
                10,
                1.5,
                2,
            )
        )
        assert payload["symbols"] == [
            {"symbol": "AAPL", "qty": 10, "value": 1.5, "trades": 2}
        ]

    def test_volume_carries_totals_that_are_not_a_sum_of_the_rows(self) -> None:
        """They are the engine's own counters. Design section 29.3.

        A book removed mid-session still counts toward the totals and no longer
        has a row, so a caller adding up `symbols` would disagree with the
        engine. That is why the redundancy stays.
        """
        payload = _payload(M.make_volume_msg("GW1", [], 500, 1000.0, 7))
        assert payload["symbols"] == []
        assert (payload["total_qty"], payload["total_trades"]) == (500, 7)


class TestTheCorridorIsFlatOnBothWires:
    """One helper had been producing two shapes. Design section 29.2."""

    def test_risk_state_does_not_nest_the_corridor(self) -> None:
        cb = _payload(
            M.make_risk_state_msg(
                "GW1",
                [
                    {
                        "symbol": "AAPL",
                        "circuit_breaker": {
                            "halted": True,
                            "corridor_low": 8.0,
                            "corridor_high": 12.0,
                            "corridor_expansion": 2,
                        },
                    }
                ],
            )
        )["symbols"][0]["circuit_breaker"]
        assert "corridor" not in cb
        assert (cb["corridor_low"], cb["corridor_high"]) == (8.0, 12.0)

    def test_corridor_expansion_is_distinct_from_expansion_index(self) -> None:
        """Two integers that share a guard and not a meaning.

        `expansion_index` is always a real number; `corridor_expansion` is null
        exactly when the corridor is.
        """
        cb = _payload(
            M.make_risk_state_msg(
                "GW1",
                [
                    {
                        "symbol": "AAPL",
                        "circuit_breaker": {
                            "halted": False,
                            "expansion_index": 3,
                            "corridor_low": None,
                            "corridor_high": None,
                            "corridor_expansion": None,
                        },
                    }
                ],
            )
        )["symbols"][0]["circuit_breaker"]
        assert cb["expansion_index"] == 3
        assert cb["corridor_expansion"] is None


class TestQuoteLegsAlwaysCarriesBothHalves:
    """Chosen against regime 4's instinct. Design section 29.5.

    `alf_gwy` reads through `.get("legs", [])` and would not notice either way,
    but `GET /quotes/legs` returns this payload verbatim and a REST client
    should not have to guess whether a key exists.
    """

    def test_an_active_reply_still_carries_an_empty_recent(self) -> None:
        payload = _payload(
            M.make_quote_legs_msg("GW1", [], show_requested="ACTIVE", complete=True)
        )
        assert payload["legs"] == []
        assert payload["recent"] == []

    def test_show_is_an_enum_so_a_typo_cannot_answer_quietly(self) -> None:
        """The handler treats anything unrecognised as ACTIVE."""
        with pytest.raises(MessageValidationError):
            M.make_quote_legs_request_msg("GW1", show="ACTIVEE")


class TestTheFourFieldsNamedSymbols:
    """Four messages, one field name, four unrelated record types.

    Section 29.4. Pinned because the danger is a find-and-replace, and a test
    that names all four is the cheapest way to make one fail loudly.
    """

    def test_each_carries_a_different_record(self) -> None:
        assert G.Symbols.__annotations__["symbols"] == "list[SymbolInfo]"
        assert G.Reference.__annotations__["symbols"] == "list[ReferenceSymbol]"
        assert G.RiskState.__annotations__["symbols"] == "list[SymbolRiskState]"
        assert G.Volume.__annotations__["symbols"] == "list[SymbolVolume]"


class TestTheFamilyIsComplete:
    def test_all_thirty_seven_topics_are_declared(self) -> None:
        """29 -> 31 -> 32: startup_recovery and diagnostic (see
        ../docs/books/operator-gateways-and-recovery/part-2-observe-and-recover/020-audit-trail.md) — the GTC-restore summary and the
        absorbed-internal-failure marker, both broadcasts with no request
        just like eod. AR-0.5 then added recovery_item, one broadcast per
        restored/failed GTC order alongside the startup_recovery summary. 32 -> 33:
        gateway_heartbeat, the one-way liveness beat that frees an ID whose
        process died without a gateway_disconnect. 33 -> 34: startup, the
        first message of every engine start, which makes an audit trail
        self-describing (sim forensics S21). 34 -> 35: book_checkpoint, a
        symbol's whole book for a replay to start from (S25). 35 -> 36:
        gateway_reject, a refusal made at a gateway (audit A3). 36 -> 37:
        quote_seed_skipped, a seed the engine did not inject."""
        topics = {getattr(G, n) for n in dir(G) if n.startswith("TOPIC_")}
        assert len(topics) == 37, sorted(topics)


class TestQuoteLegSnapshotPrice:
    """`QuoteLegSnapshot` gained a price so a RECENT quote leg can report the
    same number its ACTIVE row did.

    `QuoteLeg` (the live half) has always had one; the snapshot did not, which
    left `pm-alf-gwy` with nothing to put on `RECENT_BID_LEG`/`RECENT_ASK_LEG`
    and every ALF client unable to show a leg's price at all.
    """

    def test_price_is_optional_and_last(self) -> None:
        """Last and defaulted: every existing construction site passes the
        other five by keyword and omits this one."""
        leg = G.QuoteLegSnapshot(
            order_id="B1", qty=100, remaining=0, filled=100, status="FILLED"
        )
        assert leg.price is None

    def test_an_absent_price_is_omitted_from_the_payload_not_sent_as_null(
        self,
    ) -> None:
        """`omit_when_none`, so a consumer distinguishes "no price recorded"
        from a price that happens to be zero."""
        leg = G.QuoteLegSnapshot(
            order_id="B1", qty=100, remaining=0, filled=100, status="FILLED"
        )
        assert "price" not in leg.to_dict()

    def test_a_present_price_survives_a_round_trip(self) -> None:
        leg = G.QuoteLegSnapshot(
            order_id="B1",
            qty=100,
            remaining=0,
            filled=100,
            status="FILLED",
            price=150.25,
        )
        assert leg.to_dict()["price"] == 150.25
        assert G.QuoteLegSnapshot.from_dict(leg.to_dict()) == leg

    def test_it_matches_the_live_half_it_mirrors(self) -> None:
        """Both halves declare the same type under the same name. A snapshot
        carrying ticks where `QuoteLeg` carries display money would read as a
        plausible number, so the pairing is pinned rather than assumed.
        """
        assert (
            G.QuoteLegSnapshot.__annotations__["price"]
            == G.QuoteLeg.__annotations__["price"]
        )


def test_every_message_with_a_tick_price_declares_its_scale() -> None:
    """The replay refuses to guess a tick price's scale, so a message that
    carries `*_ticks` without `tick_decimals` makes every audit of it a warning
    (order.ack, order.amended, order.triggered, engine.trace, risk.band,
    auction.* and system.book_checkpoint did, until audit A9)."""
    from pathlib import Path

    from edumatcher.msgen.spec import load_all

    _registry, families = load_all(Path(__file__).resolve().parents[1] / "spec")
    missing = [
        f"{family.family}.{message.name}"
        for family in families
        for message in family.messages
        if any(getattr(f, "unit", None) == "ticks" for f in message.fields)
        and "tick_decimals" not in {f.name for f in message.fields}
    ]
    assert missing == []
