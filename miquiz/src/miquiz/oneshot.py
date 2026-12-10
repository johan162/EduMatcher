"""Downloads that can be taken once: temporary passwords and claim codes.

A bulk password reset produces a list that must be shown once and never
stored: it is held here, in memory, behind an unguessable token, for ten
minutes. Only the admin who made it can take it, and taking it removes it.
Nothing is written to disk, so a restart forgets it, which is the point.

This is safe because miquiz is a single process (design §3). The store is
small and bounded, and its lock guards the thread pool the routes run in.
"""

from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class OneShot:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class _Entry:
    owner_id: int
    item: OneShot
    created: datetime


class OneShotStore:
    def __init__(
        self, ttl: timedelta = timedelta(minutes=10), max_items: int = 20
    ) -> None:
        self._ttl = ttl
        self._max = max_items
        self._items: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def _drop_expired(self, now: datetime) -> None:
        for token in [t for t, e in self._items.items() if now - e.created > self._ttl]:
            del self._items[token]

    def put(
        self,
        owner_id: int,
        filename: str,
        content_type: str,
        data: bytes,
        now: datetime,
    ) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._drop_expired(now)
            while len(self._items) >= self._max:
                self._items.popitem(last=False)  # the oldest
            self._items[token] = _Entry(
                owner_id, OneShot(filename, content_type, data), now
            )
        return token

    def peek(self, token: str, owner_id: int, now: datetime) -> OneShot | None:
        """Look at an item without taking it (the page that offers the download)."""
        with self._lock:
            self._drop_expired(now)
            entry = self._items.get(token)
            return (
                entry.item if entry is not None and entry.owner_id == owner_id else None
            )

    def take(self, token: str, owner_id: int, now: datetime) -> OneShot | None:
        with self._lock:
            self._drop_expired(now)
            entry = self._items.get(token)
            if entry is None or entry.owner_id != owner_id:
                return None  # someone else's token is left alone
            del self._items[token]
            return entry.item
