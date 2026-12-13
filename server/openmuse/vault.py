"""Local vault for secure-form values (Fernet, key file 0600)."""
from __future__ import annotations

import os
import stat
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from openmuse.state import app_state

KEY_PATH = Path.home() / ".orca" / "vault.key"


def _fernet() -> Fernet:
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not KEY_PATH.exists():
        KEY_PATH.write_bytes(Fernet.generate_key())
        os.chmod(KEY_PATH, stat.S_IRUSR | stat.S_IWUSR)
    return Fernet(KEY_PATH.read_bytes().strip())


def _ensure(db) -> None:
    db._db.execute(
        "CREATE TABLE IF NOT EXISTS vault_entries ("
        "user_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL, "
        "updated_at REAL NOT NULL, PRIMARY KEY (user_id, field))"
    )


def load(user_id: int) -> dict[str, str]:
    db = app_state().db
    _ensure(db)
    cipher = _fernet()
    rows = db._all("SELECT field, value FROM vault_entries WHERE user_id=?", user_id)
    out: dict[str, str] = {}
    for row in rows:
        try:
            out[row["field"]] = cipher.decrypt(row["value"].encode()).decode()
        except (InvalidToken, UnicodeDecodeError):
            continue
    return out


def save(user_id: int, values: dict[str, str]) -> None:
    if not values:
        return
    db = app_state().db
    _ensure(db)
    cipher = _fernet()
    now = time.time()
    for field, value in values.items():
        text = str(value or "").strip()
        if not text:
            continue
        token = cipher.encrypt(text.encode()).decode()
        db._run(
            "INSERT INTO vault_entries(user_id, field, value, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(user_id, field) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            user_id, field, token, now,
        )
