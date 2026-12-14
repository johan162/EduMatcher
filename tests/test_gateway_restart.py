"""WP-MN18: a gateway says when the sessions it closed at an engine restart
are back, or which are still missing after 30 s.

wp20's 3-minute lock-out (X69) and wp21's one-second return both had to be
pieced together from pm-clearing's connect lines.
"""

from __future__ import annotations

import logging

import pytest

from edumatcher.gateway_restart import RETURN_WARN_SEC, RestartReturn

LOGGER = "edumatcher.gateway_restart"


def _lines(caplog: pytest.LogCaptureFixture) -> list[tuple[int, str]]:
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]


def test_every_session_back_logs_once_with_the_time(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watch = RestartReturn("ALF")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        watch.closed(["AI001", "AI002"], now=100.0)
        watch.logged_on("AI001", now=100.4)
        watch.logged_on("NEW01", now=100.5)  # not closed at the restart
        watch.logged_on("AI002", now=101.25)
        watch.logged_on("AI001", now=102.0)  # again later: nothing more
    assert _lines(caplog) == [
        (
            logging.INFO,
            "ALF: all 2 session(s) closed at the engine restart are back in 1.2 s",
        )
    ]


def test_a_session_still_missing_after_30_s_is_named_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watch = RestartReturn("BALF")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        watch.closed(["GW01", "GW02", "GW03"], now=0.0)
        watch.logged_on("GW02", now=1.0)
        watch.check(now=RETURN_WARN_SEC - 0.1)
        watch.check(now=RETURN_WARN_SEC)
        watch.check(now=RETURN_WARN_SEC + 5)
        watch.logged_on("GW01", now=40.0)
        watch.logged_on("GW03", now=45.0)
    assert _lines(caplog) == [
        (
            logging.WARNING,
            "BALF: 2 of 3 session(s) closed at the engine restart are not back "
            "after 30 s: GW01, GW03",
        ),
        (
            logging.INFO,
            "BALF: all 3 session(s) closed at the engine restart are back in 45.0 s",
        ),
    ]


def test_more_than_ten_missing_are_cut_short(caplog: pytest.LogCaptureFixture) -> None:
    watch = RestartReturn("ALF")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        watch.closed([f"AI{i:03d}" for i in range(1, 13)], now=0.0)
        watch.check(now=RETURN_WARN_SEC)
    ((level, text),) = _lines(caplog)
    assert level == logging.WARNING
    assert text.endswith("AI001, AI002, AI003, AI004, AI005, AI006, AI007, AI008, AI009, AI010 and 2 more")  # fmt: skip


def test_a_restart_that_closed_nothing_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watch = RestartReturn("ALF")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        watch.closed([], now=0.0)
        watch.check(now=RETURN_WARN_SEC + 1)
        watch.logged_on("AI001", now=2.0)
    assert _lines(caplog) == []
