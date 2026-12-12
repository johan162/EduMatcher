"""Self-registration and claiming an imported account (design §5.2, D6, D7,
D30).

Two ways in, both from the public */register* page:

- **Register** (only while *Self-registration* is on): a new student enters
  a name, e-mail and password, and a group's registration code while codes
  are required. The e-mail domain must be on the allow-list if there is one,
  and the account is ``pending`` while approval is required.
- **Claim**: a student an admin added or imported (``unclaimed``) sets a
  password, proving who they are with the claim code the teacher handed out
  while *Require claim code* is on. The admin created the account, so the
  allow-list and approval do not apply. A claim needs no registration code:
  the claim code is the stronger proof and is per student.

What the person typed wrong in the form itself (a missing name, a weak or
mistyped password) is reported precisely: that reveals nothing. Everything
that depends on the database or the switches is reported with one generic
message (``Refused``), so neither form can be used to learn which e-mails
have accounts or which codes exist. Failed claims count as failed sign-ins
for the login throttle (§5.4), and so does a wrong registration code, under
``REGISTER_KEY`` for the client's address; the routes check the throttle
first.

Password hashing (about 50 ms) runs before the write transaction, so the
database is never locked while it runs.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime

from miquiz import audit, claims, settings, throttle
from miquiz.csvio import MAX_NAME
from miquiz.db import Connection, transaction
from miquiz.passwords import PasswordPolicyError, check_policy, hash_password
from miquiz.repo import users
from miquiz.repo.users import InvalidEmail, normalise_email

log = logging.getLogger("miquiz")

# The throttle key wrong registration codes are recorded under. It is no
# e-mail address, so it never matches an account; the failures count only
# towards the per-address rule of ``throttle.assess``.
REGISTER_KEY = "register:"

REGISTER_REFUSED = (
    "The account could not be created. Check your e-mail address and the "
    "registration code, then try again. If it keeps failing, ask your teacher."
)
CLAIM_REFUSED = (
    "The account could not be set up. Check the e-mail address your teacher "
    "used and the claim code, then try again. If it keeps failing, ask your teacher."
)
_DOMAIN = re.compile(
    r"^(\*\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$"
)


class FormProblem(ValueError):
    """Something wrong with what was typed; the message says what."""


class Refused(ValueError):
    """Refused for a reason the page must not reveal; the message is generic."""


@dataclass(frozen=True)
class Registered:
    user_id: int
    status: str  # "active", or "pending" while approval is required


# --- the domain allow-list -------------------------------------------------------------------


def parse_allow_list(text: str) -> list[str]:
    """Entries from a textarea: one per line or comma-separated, lower-cased,
    blanks and repeats dropped. Raises ValueError naming a bad entry."""
    entries: list[str] = []
    for raw in re.split(r"[\s,]+", text):
        entry = raw.strip().lower()
        if not entry:
            continue
        if not _DOMAIN.match(entry):
            raise ValueError(
                f"{raw.strip()!r} is not a domain; write school.se or *.school.se"
            )
        if entry not in entries:
            entries.append(entry)
    return entries


def domain_allowed(email: str, entries: list[str]) -> bool:
    """Does the e-mail's domain match an entry? ``school.se`` matches exactly;
    ``*.school.se`` matches any subdomain, not the bare domain. An empty list
    allows everything."""
    if not entries:
        return True
    domain = email.rsplit("@", 1)[-1].lower()
    for entry in entries:
        if entry.startswith("*."):
            if domain.endswith(entry[1:]):
                return True
        elif domain == entry:
            return True
    return False


# --- shared checks ---------------------------------------------------------------------------


def _check_password(password: str, repeat: str, email: str) -> None:
    if password != repeat:
        raise FormProblem("The two passwords do not match.")
    try:
        check_policy(password, email)
    except PasswordPolicyError as exc:
        raise FormProblem(str(exc)) from None


def _address(email: str) -> str:
    try:
        return normalise_email(email)
    except InvalidEmail:
        raise FormProblem("That is not a valid e-mail address.") from None


# --- register --------------------------------------------------------------------------------


def _clean_name(name: str) -> str:
    clean = name.strip()
    if not clean:
        raise FormProblem("Enter your name.")
    if len(clean) > MAX_NAME:
        raise FormProblem(f"The name is longer than {MAX_NAME} characters.")
    if any(ord(c) < 32 or ord(c) == 127 for c in clean):
        raise FormProblem("The name contains a control character.")
    return clean


class _WrongCode(Refused):
    """A needed registration code was missing or wrong."""


def _group_for(conn: Connection, code: str) -> int | None:
    """The group to join; raises _WrongCode when a needed code is missing or wrong."""
    if settings.get(conn, "require_reg_code"):
        clean = code.strip()
        row = (
            conn.execute("SELECT id FROM grp WHERE reg_code = ?", (clean,)).fetchone()
            if clean
            else None
        )
        if row is None:
            raise _WrongCode(REGISTER_REFUSED)
        return int(row[0])
    default = settings.get(conn, "default_group_id")
    if default is None:
        return None
    row = conn.execute("SELECT id FROM grp WHERE id = ?", (default,)).fetchone()
    return None if row is None else int(row[0])


def register(
    conn: Connection,
    *,
    name: str,
    email: str,
    password: str,
    repeat: str,
    code: str,
    ip: str,
    now: datetime,
) -> Registered:
    """Create a self-registered student, in its own transaction.

    Raises ``FormProblem`` for a mistake in the form (or registration being
    switched off, which is no secret) and ``Refused`` for a wrong code, a
    domain off the allow-list or an e-mail that already has an account. An
    existing account is never changed. A wrong or missing code is recorded
    as a failed sign-in of ``ip`` (``REGISTER_KEY``), so guessing codes is
    slowed down by the throttle and leaves a trace.
    """
    if not settings.get(conn, "registration_enabled"):
        raise FormProblem("Self-registration is switched off. Ask your teacher.")
    clean_name = _clean_name(name)
    address = _address(email)
    _check_password(password, repeat, address)
    try:
        group_id = _group_for(conn, code)
    except _WrongCode:
        with transaction(conn):
            throttle.record_failure(conn, REGISTER_KEY, ip, now)
        log.warning("registration with a wrong code from %s", ip)
        raise
    if not domain_allowed(address, list(settings.get(conn, "email_allow_list"))):
        raise Refused(REGISTER_REFUSED)
    status = "pending" if settings.get(conn, "require_approval") else "active"
    hashed = hash_password(password)
    with transaction(conn):
        if users.get_by_email(conn, address) is not None:
            raise Refused(REGISTER_REFUSED)
        user_id = users.create(
            conn,
            email=address,
            name=clean_name,
            role="student",
            status=status,
            password_hash=hashed,
            created_by=None,
            now=now,
        )
        if group_id is not None:
            conn.execute(
                "INSERT INTO grp_member (grp_id, user_id) VALUES (?, ?)",
                (group_id, user_id),
            )
        audit.record(
            conn,
            at=now,
            actor_id=user_id,
            action="user.register",
            target=f"user:{user_id}",
            detail={"status": status, "group": group_id},
        )
    return Registered(user_id, status)


# --- claim -------------------------------------------------------------------------------------


def _claimable(
    conn: Connection, secret: bytes, address: str, code: str
) -> users.User | None:
    user = users.get_by_email(conn, address)
    if user is None or user.role != "student" or user.status != "unclaimed":
        return None
    if settings.get(conn, "require_claim_code"):
        row = conn.execute(
            "SELECT claim_code_hash FROM user WHERE id = ?", (user.id,)
        ).fetchone()
        if not claims.verify(secret, address, code, row[0]):
            return None
    return user


def claim(
    conn: Connection,
    secret: bytes,
    *,
    email: str,
    code: str,
    password: str,
    repeat: str,
    ip: str,
    now: datetime,
) -> int:
    """Give an unclaimed student their password; returns the user id.

    The password is checked first, so a typo costs no throttle strike. Every
    other failure records a failed sign-in for (e-mail, ip) and raises
    ``Refused`` with the one generic message.
    """
    address = email.strip().lower()
    _check_password(password, repeat, address)
    user = _claimable(conn, secret, address, code)
    if user is None:
        with transaction(conn):
            throttle.record_failure(conn, address, ip, now)
        raise Refused(CLAIM_REFUSED)
    hashed = hash_password(password)
    with transaction(conn):
        # Claimed meanwhile in another tab, or disabled: the state is re-read
        # under the write lock.
        if _claimable(conn, secret, address, code) is None:
            raise Refused(CLAIM_REFUSED)
        users.set_password(conn, user.id, hashed, must_change=False)
        throttle.clear_pair(conn, address, ip)
        audit.record(
            conn,
            at=now,
            actor_id=user.id,
            action="user.claim",
            target=f"user:{user.id}",
            detail={},
        )
    return user.id
