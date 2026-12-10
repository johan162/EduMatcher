"""Admin-editable settings stored in the ``setting`` table (design §11).

Values are JSON. Only the settings that code reads so far are defined here;
the *Admin → Settings* page (MQ7) adds the rest and the editor.
"""

from __future__ import annotations

import json
from typing import Any

from miquiz.db import Connection

DEFAULTS: dict[str, Any] = {
    "session_idle_hours": 12,
    "session_max_days": 7,
    # Where the admin pages show times and read dates (design §11). The
    # settings page (MQ7) edits it; until then it is UTC.
    "time_zone": "UTC",
    # The group self-registered students join without a code (MQ7); a group
    # that is named here cannot be deleted.
    "default_group_id": None,
    # Imported and added students need a claim code to set their password (D30).
    "require_claim_code": True,
    # Delimiter of the CSV files miquiz writes (design §10.4, §11).
    "csv_delimiter": ",",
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
