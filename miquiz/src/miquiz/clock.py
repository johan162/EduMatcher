"""The time source.

Every rule that depends on time (deadlines, cooldowns, windows, session
expiry) asks the app's clock rather than calling ``datetime.now``, so tests
can freeze and advance time instead of sleeping (design §14).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

Clock = Callable[[], datetime]
"""Returns the current time as an aware UTC datetime."""


def system_clock() -> datetime:
    return datetime.now(UTC)
