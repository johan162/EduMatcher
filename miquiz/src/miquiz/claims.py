"""Claim codes: proof that the person claiming an imported account was handed
the code by the teacher (design §5.2, D30).

A code is 8 characters from an alphabet without look-alikes (no 0/O, 1/I),
about 40 bits. That is enough against online guessing, which the login
throttle limits, but too little to store as a plain hash: someone holding a
copy of the database could try every code offline. So the stored value is an
HMAC keyed with ``secret.key``, which is not in the database, and it also
covers the e-mail, so a code is only good for the account it was made for.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LENGTH = 8
_CONTEXT = b"miquiz-claim-v1|"


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def _normalise(code: str) -> str:
    """Forgive how people type a code: case, spaces and dashes do not matter."""
    return "".join(ch for ch in code.upper() if ch not in " -\t\r\n")


def digest(secret: bytes, email: str, code: str) -> str:
    message = (
        _CONTEXT + email.strip().casefold().encode() + b"|" + _normalise(code).encode()
    )
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def verify(secret: bytes, email: str, code: str, stored: str | None) -> bool:
    if stored is None or not _normalise(code):
        return False
    return hmac.compare_digest(digest(secret, email, code), stored)
