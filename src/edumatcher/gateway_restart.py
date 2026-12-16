"""Whether the sessions a gateway closed at an engine restart came back.

At an engine restart pm-alf-gwy and pm-balf-gwy close every session so its
client logs on again, and say how many they closed. Nothing said when they
were back: wp20's 3-minute lock-out (X69) and wp21's one-second return were
both pieced together from pm-clearing's connect lines (WP-MN18). A
:class:`RestartReturn` keeps the closed IDs, logs one INFO line when the
last has logged on again, and one WARNING naming those still missing after
:data:`RETURN_WARN_SEC`.

Single-threaded: each gateway calls it from its own loop.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

log = logging.getLogger(__name__)

#: How long after the restart a session still missing is worth a warning.
RETURN_WARN_SEC = 30.0
#: IDs named in the warning; the rest are counted.
_NAMED = 10


class RestartReturn:
    def __init__(self, label: str) -> None:
        self._label = label
        self._missing: set[str] = set()
        self._total = 0
        self._since = 0.0
        self._warned = False

    def closed(self, gateway_ids: Iterable[str], now: float) -> None:
        """The engine restarted and these sessions were closed. A restart
        while still waiting starts over: the sessions not back by then were
        not open, so this restart did not close them."""
        self._missing = {g for g in gateway_ids if g}
        self._total = len(self._missing)
        self._since = now
        self._warned = False

    def logged_on(self, gateway_id: str, now: float) -> None:
        if gateway_id not in self._missing:
            return
        self._missing.discard(gateway_id)
        if not self._missing:
            log.info(
                "%s: all %d session(s) closed at the engine restart are back in %.1f s",
                self._label,
                self._total,
                now - self._since,
            )

    def check(self, now: float) -> None:
        """Warn once when sessions are still missing after RETURN_WARN_SEC."""
        if self._warned or not self._missing or now - self._since < RETURN_WARN_SEC:
            return
        self._warned = True
        names = sorted(self._missing)
        more = len(names) - _NAMED
        log.warning(
            "%s: %d of %d session(s) closed at the engine restart are not back "
            "after %.0f s: %s",
            self._label,
            len(names),
            self._total,
            now - self._since,
            ", ".join(names[:_NAMED]) + (f" and {more} more" if more > 0 else ""),
        )
