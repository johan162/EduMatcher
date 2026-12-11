"""Flash messages: one short notice shown on the page after a redirect.

An admin action ends in a redirect (post/redirect/get), so its result, "3
students added", has to survive one request. It travels in a cookie signed
with an HMAC of ``secret.key``, so the browser cannot make the page say
something else, and it is only trusted for five minutes. Message text is
plain text: the template escapes it, and nothing here is ever markup.

The cookie is deleted by the page that shows it, so a message is seen once.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta

COOKIE = "miquiz_flash"
KINDS = ("info", "ok", "warn", "bad")
MAX_TEXT = 300
MAX_MESSAGES = 3
MAX_AGE = timedelta(minutes=5)
# Browsers drop cookies over 4096 bytes; stay clear of that.
_MAX_COOKIE = 3800
_CONTEXT = b"miquiz-flash-v1|"  # keeps this MAC apart from other uses of the key


@dataclass(frozen=True)
class Message:
    kind: str  # "info", "ok", "warn" or "bad"
    text: str


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(secret: bytes, payload: bytes) -> str:
    return _b64(hmac.new(secret, _CONTEXT + payload, hashlib.sha256).digest())


def _clean(kind: object, text: object) -> Message | None:
    if not isinstance(text, str) or not text:
        return None
    return Message(kind if kind in KINDS else "info", text[:MAX_TEXT])


def sign(secret: bytes, messages: list[Message], now: datetime) -> str:
    """The cookie value for ``messages`` (the first few, each cut to size)."""
    kept = [m for m in (_clean(m.kind, m.text) for m in messages) if m][:MAX_MESSAGES]
    while True:
        body = json.dumps(
            {"t": int(now.timestamp()), "m": [[m.kind, m.text] for m in kept]},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        cookie = f"{_b64(body)}.{_mac(secret, body)}"
        if len(cookie) <= _MAX_COOKIE or len(kept) <= 1:
            return cookie
        kept.pop()  # long text in many languages: keep the earlier messages


def read(secret: bytes, cookie: str, now: datetime) -> list[Message]:
    """The messages in ``cookie``, or [] if it is forged, damaged or too old."""
    try:
        body_text, mac = cookie.rsplit(".", 1)
        body = _unb64(body_text)
        if not body or not hmac.compare_digest(_mac(secret, body), mac):
            return []
        data = json.loads(body.decode("utf-8"))
        age = now.timestamp() - float(data["t"])
        if age > MAX_AGE.total_seconds() or age < -60:
            return []
        found = [_clean(item[0], item[1]) for item in data["m"]]
    except ValueError, TypeError, KeyError, IndexError, binascii.Error:
        return []
    return [m for m in found if m][:MAX_MESSAGES]
