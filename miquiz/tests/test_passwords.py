"""Password hashing and policy (design §5.1, §5.3)."""

from __future__ import annotations

import base64
import hashlib

import pytest

from miquiz import passwords
from miquiz.passwords import (
    PasswordPolicyError,
    check_policy,
    hash_password,
    temporary_password,
    verify_password,
)


@pytest.mark.real_scrypt
def test_hash_uses_the_pinned_parameters() -> None:
    stored = hash_password("a long enough password")
    scheme, n, r, p, salt, digest = stored.split("$")
    assert (scheme, n, r, p) == ("scrypt", str(2**14), "8", "1")
    assert len(base64.b64decode(salt)) == 16
    assert len(base64.b64decode(digest)) == 64
    expected = hashlib.scrypt(
        b"a long enough password",
        salt=base64.b64decode(salt),
        n=2**14,
        r=8,
        p=1,
        dklen=64,
        maxmem=64 * 1024 * 1024,
    )
    assert base64.b64decode(digest) == expected


@pytest.mark.real_scrypt
def test_pinned_parameters_fit_the_explicit_maxmem() -> None:
    assert passwords.SCRYPT_N == 2**14
    assert passwords.MAXMEM == 64 * 1024 * 1024
    assert verify_password(
        "a long enough password", hash_password("a long enough password")
    )


def test_verify_accepts_the_right_password_only() -> None:
    stored = hash_password("correct horse battery")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterz", stored)
    assert not verify_password("", stored)


def test_salts_differ() -> None:
    assert hash_password("same password!") != hash_password("same password!")


def test_verify_reads_parameters_from_the_hash() -> None:
    # A hash made with other parameters (e.g. before a cost increase) verifies.
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(b"older password", salt=salt, n=2**5, r=4, p=2, dklen=32)
    stored = "$".join(
        [
            "scrypt",
            "32",
            "4",
            "2",
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )
    assert verify_password("older password", stored)
    assert not verify_password("other password", stored)


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "",
        "scrypt$test",
        "bcrypt$1$2$3$4$5",
        "scrypt$x$8$1$AAAA$AAAA",
        "scrypt$16$8$1$!!$!!",
    ],
)
def test_verify_rejects_missing_or_malformed_hashes(stored: str | None) -> None:
    assert verify_password("anything at all", stored) is False


def test_verify_without_a_hash_still_does_the_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Unknown e-mail: one scrypt against a dummy hash, so timing reveals nothing.
    passwords.dummy_hash()  # built once and cached; not part of the count
    calls: list[int] = []
    real = hashlib.scrypt

    def counting(*args: object, **kwargs: object) -> bytes:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(hashlib, "scrypt", counting)
    assert verify_password("anything at all", None) is False
    assert calls == [1]


@pytest.mark.parametrize(
    ("password", "match"),
    [
        ("short", "at least 10"),
        ("x" * 129, "at most 128"),
        ("anna@school.se", "e-mail"),
        ("ANNA@SCHOOL.SE", "e-mail"),
    ],
)
def test_policy_rejects(password: str, match: str) -> None:
    with pytest.raises(PasswordPolicyError, match=match):
        check_policy(password, "anna@school.se")


@pytest.mark.parametrize("password", ["x" * 10, "x" * 128, "no rules at all here"])
def test_policy_accepts(password: str) -> None:
    check_policy(password, "anna@school.se")


def test_temporary_passwords_are_12_unambiguous_characters() -> None:
    seen = {temporary_password() for _ in range(200)}
    assert len(seen) == 200
    for pw in seen:
        assert len(pw) == 12
        assert not set(pw) & set("0O1lI")
        assert pw.isalnum()


@pytest.mark.parametrize(
    "params", [("3", "8", "1"), ("16", "0", "1"), ("16", "8", "0")]
)
def test_verify_rejects_impossible_parameters(params: tuple[str, str, str]) -> None:
    salt = base64.b64encode(b"s" * 16).decode()
    digest = base64.b64encode(b"d" * 64).decode()
    assert not verify_password(
        "anything at all", "$".join(["scrypt", *params, salt, digest])
    )


def test_verify_rejects_parameters_beyond_the_memory_limit() -> None:
    salt = base64.b64encode(b"s" * 16).decode()
    digest = base64.b64encode(b"d" * 64).decode()
    huge = f"scrypt${2**20}$16$1${salt}${digest}"  # needs 2 GiB
    assert verify_password("anything at all", huge) is False
