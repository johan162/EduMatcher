"""Password hashing, policy and temporary passwords (design §5.1, §5.3).

Hashes are ``scrypt$n$r$p$salt$hash`` with standard base64 salt and hash.
The parameters live in each hash, so they can be raised later without
breaking old hashes: ``verify_password`` always uses the stored ones.
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import hmac
import secrets

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
DKLEN = 64
SALT_BYTES = 16
# n = 2**15 with r = 8 already needs 32 MiB, OpenSSL's default limit, so the
# limit is passed explicitly; 64 MiB leaves room for one future step up.
MAXMEM = 64 * 1024 * 1024

MIN_LENGTH = 10
MAX_LENGTH = 128
# No 0/O, 1/l/I: temporary passwords are read off a screen or a printout.
_TEMP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
TEMP_LENGTH = 12


class PasswordPolicyError(ValueError):
    """The password breaks the policy; the message is shown to the user."""


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=MAXMEM
    )


def _format(n: int, r: int, p: int, salt: bytes, digest: bytes) -> str:
    b64 = base64.b64encode
    return f"scrypt${n}${r}${p}${b64(salt).decode()}${b64(digest).decode()}"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, DKLEN)
    return _format(SCRYPT_N, SCRYPT_R, SCRYPT_P, salt, digest)


@functools.cache
def _dummy_hash(n: int, r: int, p: int) -> str:
    salt = b"\0" * SALT_BYTES
    return _format(n, r, p, salt, _scrypt("not a real password", salt, n, r, p, DKLEN))


def dummy_hash() -> str:
    """A valid hash no password matches, at the current cost (built once)."""
    return _dummy_hash(SCRYPT_N, SCRYPT_R, SCRYPT_P)


def _parse(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        digest = base64.b64decode(parts[5], validate=True)
    except ValueError, binascii.Error:
        return None
    if n < 2 or n & (n - 1) or r < 1 or p < 1 or not salt or not digest:
        return None
    return n, r, p, salt, digest


def verify_password(password: str, stored: str | None) -> bool:
    """True if ``password`` matches ``stored``.

    A missing or malformed hash (an unknown e-mail, an unclaimed account)
    still costs one scrypt against a dummy hash, so the response time does
    not tell whether the account exists.
    """
    parsed = _parse(stored) if stored else None
    if parsed is None:
        n, r, p, salt, digest = _parse(dummy_hash()) or (0, 0, 0, b"", b"")
        _scrypt(password, salt, n, r, p, len(digest))
        return False
    n, r, p, salt, digest = parsed
    try:
        candidate = _scrypt(password, salt, n, r, p, len(digest))
    except ValueError:  # parameters beyond MAXMEM: treat as a bad hash
        return False
    return hmac.compare_digest(candidate, digest)


def check_policy(password: str, email: str) -> None:
    """Raise ``PasswordPolicyError`` unless the password may be used."""
    if len(password) < MIN_LENGTH:
        raise PasswordPolicyError(
            f"The password must be at least {MIN_LENGTH} characters."
        )
    if len(password) > MAX_LENGTH:
        raise PasswordPolicyError(
            f"The password must be at most {MAX_LENGTH} characters."
        )
    if password.strip().casefold() == email.strip().casefold():
        raise PasswordPolicyError("The password must not be your e-mail address.")


def temporary_password() -> str:
    return "".join(secrets.choice(_TEMP_ALPHABET) for _ in range(TEMP_LENGTH))
