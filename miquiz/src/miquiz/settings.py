"""Admin-editable settings stored in the ``setting`` table (design §11).

Values are JSON. A key is known only if it has a default here; the
*Admin → Settings* page edits them (``routes/admin_settings.py``) and checks
each value before ``save`` stores it.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from miquiz import audit
from miquiz.db import Connection

DEFAULTS: dict[str, Any] = {
    "session_idle_hours": 12,
    "session_max_days": 7,
    # Where the admin pages show times and read dates (design §11); UTC until
    # an admin saves the settings page (the dashboard asks for it).
    "time_zone": "UTC",
    # The group self-registered students join without a code (MQ7); a group
    # that is named here cannot be deleted.
    "default_group_id": None,
    # Imported and added students need a claim code to set their password (D30).
    "require_claim_code": True,
    # Delimiter of the CSV files miquiz writes (design §10.4, §11).
    "csv_delimiter": ",",
    # Self-registration (design §5.2, D7): off by default; when on, a group's
    # registration code is needed unless that switch is off too.
    "registration_enabled": False,
    "require_reg_code": True,
    # Domains a self-registered e-mail must belong to: "school.se" or
    # "*.school.se"; empty allows every domain.
    "email_allow_list": [],
    "require_approval": False,
    # Shown on reports and certificates (MQ13).
    "institution_name": "",
    # Name written in script beneath the certificate signature line (MQ13).
    "certificate_signer_name": "",
    "certificate_frame_style": "old_fashioned",
    # Markdown shown on the register and claim forms and at /privacy (D34).
    "privacy_notice": "",
    # Profiles for students with no assignment (§6.2); None = "no exam".
    "default_practice_profile_id": None,
    "default_real_profile_id": None,
    # Chapter links on result pages (§8, Q5): "" = plain labels; otherwise an
    # http(s) URL with the placeholders of results.link_values. The published
    # book is one web page, so {anchor} picks the chapter's heading on it.
    "book_link_template": (
        "https://johan162.github.io/market-sim/docs/how-exchange-works/#{anchor}"
    ),
    # What a result page says about others (§8.1): none, group_average or
    # percentile.
    "comparison": "none",
    # How Dashboard and Statistics draw their big numbers: standard or nixie.
    "figure_style": "standard",
}


def is_set(conn: Connection, key: str) -> bool:
    """True if an admin has saved ``key`` (as opposed to it being the default)."""
    if key not in DEFAULTS:
        raise KeyError(key)
    return (
        conn.execute("SELECT 1 FROM setting WHERE key = ?", (key,)).fetchone()
        is not None
    )


def get(conn: Connection, key: str) -> Any:
    """The stored value for ``key``, or its default. Unknown keys are an error."""
    if key not in DEFAULTS:
        raise KeyError(key)
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return DEFAULTS[key] if row is None else json.loads(row[0])


def put(conn: Connection, key: str, value: Any) -> None:
    """Store one value (inside the caller's transaction), without an audit row."""
    if key not in DEFAULTS:
        raise KeyError(key)
    conn.execute(
        "INSERT INTO setting (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def save(
    conn: Connection, values: dict[str, Any], *, actor_id: int | None, now: datetime
) -> list[str]:
    """Store every value of a settings form, in the caller's transaction.

    Every key is written, changed or not, so that saving the form counts as
    choosing (the time-zone alert goes away even if UTC was right). One audit
    row names the keys whose value changed, never the values: a privacy notice
    can be long, and the log should not grow a copy of it on every save.
    Returns the changed keys in the order given.
    """
    unknown = [k for k in values if k not in DEFAULTS]
    if unknown:
        raise KeyError(", ".join(unknown))
    changed = [k for k, v in values.items() if get(conn, k) != v]
    for key, value in values.items():
        put(conn, key, value)
    if changed:
        audit.record(
            conn,
            at=now,
            actor_id=actor_id,
            action="settings.update",
            target=None,
            detail={"changed": changed},
        )
    return changed
