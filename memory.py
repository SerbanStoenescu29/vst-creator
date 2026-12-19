"""Preferences the assistant stores for each user, kept in PostgreSQL.

The assistant saves a preference when the user states one for future plugins (see the "remember" field in
main.py's prompt). Every query filters by user id, so one user never sees or changes another user's preferences.
"""

import logging
import re

from auth import _connect

log = logging.getLogger("vst")

MAX_ITEMS = 50  # per user
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9 _-]{1,39}$")
MAX_VALUE = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_preferences (
    id         BIGSERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pref_key   TEXT NOT NULL,
    pref_value TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, pref_key)
);
"""


class PreferenceError(Exception):
    """A preference that cannot be stored (shown to the user)."""


def init_schema() -> None:
    with _connect() as conn:
        conn.execute(SCHEMA)


def _clean(key: str, value: str) -> tuple[str, str]:
    key = " ".join(str(key or "").lower().split())
    value = " ".join(str(value or "").split())
    if not KEY_RE.match(key):
        raise PreferenceError("A preference name must be 2-40 letters, digits, spaces, '-' or '_'.")
    if not value or len(value) > MAX_VALUE:
        raise PreferenceError(f"A preference value must be 1-{MAX_VALUE} characters.")
    return key, value


def _item(row) -> dict:
    return {"id": row[0], "key": row[1], "value": row[2], "updated_at": row[3].isoformat()}


def list_prefs(user_id: int) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, pref_key, pref_value, updated_at FROM user_preferences WHERE user_id = %s ORDER BY pref_key",
            (user_id,),
        ).fetchall()
    return [_item(r) for r in rows]


def save(user_id: int, key: str, value: str) -> dict:
    """Store or update a preference (the same name replaces the old value)."""
    key, value = _clean(key, value)
    with _connect() as conn:
        count = conn.execute("SELECT count(*) FROM user_preferences WHERE user_id = %s", (user_id,)).fetchone()[0]
        exists = conn.execute(
            "SELECT 1 FROM user_preferences WHERE user_id = %s AND pref_key = %s", (user_id, key)
        ).fetchone()
        if count >= MAX_ITEMS and not exists:
            raise PreferenceError(f"There is a limit of {MAX_ITEMS} preferences. Delete one first.")
        row = conn.execute(
            "INSERT INTO user_preferences (user_id, pref_key, pref_value) VALUES (%s, %s, %s) "
            "ON CONFLICT (user_id, pref_key) DO UPDATE SET pref_value = EXCLUDED.pref_value, updated_at = now() "
            "RETURNING id, pref_key, pref_value, updated_at",
            (user_id, key, value),
        ).fetchone()
    return _item(row)


def update(user_id: int, pref_id: int, value: str) -> dict | None:
    value = " ".join(str(value or "").split())
    if not value or len(value) > MAX_VALUE:
        raise PreferenceError(f"A preference value must be 1-{MAX_VALUE} characters.")
    with _connect() as conn:
        row = conn.execute(
            "UPDATE user_preferences SET pref_value = %s, updated_at = now() WHERE id = %s AND user_id = %s "
            "RETURNING id, pref_key, pref_value, updated_at",
            (value, pref_id, user_id),
        ).fetchone()
    return _item(row) if row else None


def delete(user_id: int, pref_id: int) -> bool:
    with _connect() as conn:
        return conn.execute(
            "DELETE FROM user_preferences WHERE id = %s AND user_id = %s", (pref_id, user_id)
        ).rowcount > 0


def clear(user_id: int) -> int:
    with _connect() as conn:
        return conn.execute("DELETE FROM user_preferences WHERE user_id = %s", (user_id,)).rowcount
