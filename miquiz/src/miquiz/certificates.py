"""Certificate ids (design §10.4; workplan MQ13).

A certificate is printed for a passed, non-void real attempt. Its id is the
attempt id and the first 10 base32 characters of an HMAC-SHA256 over that
id, keyed with ``secret.key``: ``42-K7Q2M4ZP9A``. An admin can check a
printed id; nobody can make a valid id without the key, and an id stays
valid exactly as long as ``secret.key`` does (which is why backups hold it).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from io import BytesIO

import qrcode
from qrcode.image.svg import SvgPathImage

from miquiz.attempts import Attempt

_CONTEXT = b"miquiz-certificate-v1|"
CODE_LENGTH = 10
_ID = re.compile(r"^(\d{1,18})-([A-Z2-7]{10})$")


def _code(secret: bytes, attempt_id: int) -> str:
    digest = hmac.new(secret, _CONTEXT + str(attempt_id).encode(), hashlib.sha256)
    return base64.b32encode(digest.digest()).decode()[:CODE_LENGTH]


def certificate_id(secret: bytes, attempt_id: int) -> str:
    return f"{attempt_id}-{_code(secret, attempt_id)}"


def verify(secret: bytes, text: str) -> int | None:
    """The attempt id of a genuine certificate id, else None. Case and
    spaces are forgiven, as when an id is typed from paper."""
    clean = re.sub(r"\s+", "", text).upper()
    found = _ID.match(clean)
    if found is None:
        return None
    attempt_id = int(found[1])
    if not hmac.compare_digest(_code(secret, attempt_id), found[2]):
        return None
    return attempt_id


def issuable(attempt: Attempt) -> bool:
    """Only a passed, submitted (so not void) real attempt has a certificate."""
    return (
        attempt.kind == "real"
        and attempt.status == "submitted"
        and bool(attempt.passed)
    )


def qr_data_uri(certificate_id: str) -> str:
    """A compact inline SVG QR image encoding the exact printed certificate id."""
    output = BytesIO()
    image = qrcode.make(certificate_id, image_factory=SvgPathImage)
    image.save(output)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
