"""Port variables read by ``edumatcher.config`` (Config Loading review
2026-12, C6): a bad value names the variable instead of a bare ``int()``
traceback, and an out-of-range port is refused before ZeroMQ meets it."""

from __future__ import annotations

import pytest

from edumatcher.config import env_port


@pytest.mark.parametrize("value", ["5561x", "0", "65536", "-1", "", "55.5"])
def test_a_bad_port_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("EDUMATCHER_TEST_PORT", value)

    with pytest.raises(ValueError, match="EDUMATCHER_TEST_PORT") as exc:
        env_port("EDUMATCHER_TEST_PORT", 5561)

    assert repr(value) in str(exc.value)


def test_a_valid_port_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDUMATCHER_TEST_PORT", "65535")
    assert env_port("EDUMATCHER_TEST_PORT", 5561) == 65535


def test_an_unset_variable_gives_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDUMATCHER_TEST_PORT", raising=False)
    assert env_port("EDUMATCHER_TEST_PORT", 5561) == 5561
