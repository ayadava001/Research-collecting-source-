"""SQLite persistence and strict lead state transitions."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


VALID_STATUSES = {"new", "draft_ready", "approved", "sent", "rejected"}
LEAD_COLUMNS = {
    "source",
    "source_url",
    "title",
    "description",
    "url",
    "company",
    "email",
    "tags",
    "raw",
    "status",
    "draft_subject",
    "draft_body",
    "sample",
    "terms",
    "last_error",
    "gmail_message_id",
}


class StoreError(RuntimeError):
    """Raised for invalid storage operations."""


class StateError(StoreError):
    """Raised when a lead cannot make the requested state transition."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_lead_id(source: str, source_url: str, title: str) -> str:
    value = "\x1f".join((source.strip().lower(), source_url.strip(), title.strip().lower()))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def _json_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    company TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    raw TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'new',
                    draft_subject TEXT NOT NULL DEFAULT '',
                    draft_body TEXT NOT NULL DEFAULT '',
                    sample TEXT NOT NULL DEFAULT '',
                    terms TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    approved_at TEXT,
                    sent_at TEXT,
                    gmail_message_id TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lead_id TEXT,
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def get_lead(self, lead_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return self._row_dict(row)

    def require_lead(self, lead_id: str) -> dict[str, Any]:
        lead = self.get_lead(lead_id)
        if lead is None:
            raise StoreError(f"Lead {lead_id!r} was not found")
        return lead

    def list_leads(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self._connect() as connection:
            if status is None:
                rows = connection.execute(
                    "SELECT * FROM leads ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                if status not in VALID_STATUSES:
                    raise StoreError(f"Unknown lead status: {status}")
                rows = connection.execute(
                    "SELECT * FROM leads WHERE status = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def upsert_lead(self, lead: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Insert a new lead; repeated scans never reset its approval state."""

        lead_id = lead.get("id") or make_lead_id(
            str(lead.get("source", "")),
            str(lead.get("source_url", "")),
            str(lead.get("title", "")),
        )
        now = utc_now()
        values = {
            "id": lead_id,
            "source": str(lead.get("source", "unknown")),
            "source_url": str(lead.get("source_url", "")),
            "title": str(lead.get("title", "Untitled")),
            "description": str(lead.get("description", "")),
            "url": str(lead.get("url", "")),
            "company": str(lead.get("company", "")),
            "email": str(lead.get("email", "")),
            "tags": _json_text(lead.get("tags", [])),
            "raw": _json_text(lead.get("raw", {})),
            "created_at": now,
            "updated_at": now,
        }
        with self._write_lock, self._connect() as connection:
            existing = connection.execute(
                "SELECT * FROM leads WHERE id = ?", (lead_id,)
            ).fetchone()
            if existing is not None:
                # Fill in an email only when a later source explicitly supplies one.
                if (
                    not existing["email"]
                    and values["email"]
                    and existing["status"] not in {"approved", "sent"}
                ):
                    connection.execute(
                        "UPDATE leads SET email = ?, updated_at = ? WHERE id = ?",
                        (values["email"], now, lead_id),
                    )
                return self._row_dict(
                    connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
                ), False
            connection.execute(
                """
                INSERT INTO leads (
                    id, source, source_url, title, description, url, company, email,
                    tags, raw, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                """,
                (
                    values["id"],
                    values["source"],
                    values["source_url"],
                    values["title"],
                    values["description"],
                    values["url"],
                    values["company"],
                    values["email"],
                    values["tags"],
                    values["raw"],
                    values["created_at"],
                    values["updated_at"],
                ),
            )
            connection.execute(
                "INSERT INTO events (lead_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, "discovered", values["source_url"], now),
            )
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return self._row_dict(row), True

    def update_lead(self, lead_id: str, **fields: Any) -> dict[str, Any]:
        unknown = set(fields) - LEAD_COLUMNS
        if unknown:
            raise StoreError(f"Cannot update fields: {', '.join(sorted(unknown))}")
        if "status" in fields and fields["status"] not in VALID_STATUSES:
            raise StoreError(f"Invalid lead status: {fields['status']}")
        if not fields:
            return self.require_lead(lead_id)
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = [_json_text(value) if key in {"tags", "raw", "terms"} else value for key, value in fields.items()]
        with self._write_lock, self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE leads SET {assignments}, updated_at = ? WHERE id = ?",  # noqa: S608 - keys are allow-listed
                (*values, utc_now(), lead_id),
            )
            if cursor.rowcount == 0:
                raise StoreError(f"Lead {lead_id!r} was not found")
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row)

    def approve(self, lead_id: str) -> dict[str, Any]:
        lead = self.require_lead(lead_id)
        if not lead["draft_subject"].strip() or not lead["draft_body"].strip():
            raise StateError("Prepare and review a draft before approving it")
        if lead["status"] == "sent":
            raise StateError("A sent lead cannot be approved again")
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "UPDATE leads SET status = 'approved', approved_at = ?, last_error = '', updated_at = ? WHERE id = ?",
                (utc_now(), utc_now(), lead_id),
            )
            connection.execute(
                "INSERT INTO events (lead_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, "approved", "Owner approved the draft", utc_now()),
            )
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row)

    def reject(self, lead_id: str) -> dict[str, Any]:
        lead = self.require_lead(lead_id)
        if lead["status"] == "sent":
            raise StateError("A sent lead cannot be rejected or have its history changed")
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "UPDATE leads SET status = 'rejected', updated_at = ? WHERE id = ?",
                (utc_now(), lead_id),
            )
            connection.execute(
                "INSERT INTO events (lead_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, "rejected", "Owner rejected the lead", utc_now()),
            )
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row)

    def mark_sent(self, lead_id: str, gmail_message_id: str) -> dict[str, Any]:
        lead = self.require_lead(lead_id)
        if lead["status"] != "approved":
            raise StateError("Email can only be sent after the owner approves the draft")
        if not lead["email"].strip():
            raise StateError("The lead has no explicit email address")
        now = utc_now()
        with self._write_lock, self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE leads
                SET status = 'sent', sent_at = ?, gmail_message_id = ?, last_error = '', updated_at = ?
                WHERE id = ? AND status = 'approved'
                """,
                (now, gmail_message_id, now, lead_id),
            )
            if cursor.rowcount != 1:
                raise StateError("Lead approval changed before the send could be recorded")
            connection.execute(
                "INSERT INTO events (lead_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, "sent", gmail_message_id, now),
            )
            row = connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row)

    def set_setting(self, key: str, value: Any) -> None:
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else default

    def record_event(self, lead_id: str | None, action: str, detail: str = "") -> None:
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO events (lead_id, action, detail, created_at) VALUES (?, ?, ?, ?)",
                (lead_id, action, detail, utc_now()),
            )

    def counts(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute("SELECT status, COUNT(*) AS count FROM leads GROUP BY status").fetchall()
        return {row["status"]: int(row["count"]) for row in rows}

    def recent_events(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (max(1, min(limit, 100)),)
            ).fetchall()
        return [dict(row) for row in rows]
