"""SQLite persistence layer (WAL mode) for Brands, Sessions, Messages, and Email Versions."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from app.schemas.design_system import DesignSystem, LearnedPreference
from app.schemas.email_document import ChatMessage, EmailDocument, SessionSummary, TurnTrace


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS brands (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    website_url TEXT NOT NULL,
                    design_system_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    brand_id TEXT NOT NULL REFERENCES brands(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    latest_interaction_id TEXT,
                    current_version INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    version INTEGER NOT NULL,
                    document_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, version)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    email_version INTEGER,
                    trace_json TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Brands / Design Systems ---

    def save_brand(self, ds: DesignSystem) -> DesignSystem:
        now = utc_now()
        ds.updated_at = now
        if not ds.created_at:
            ds.created_at = now
        payload = ds.model_dump_json()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO brands (id, name, website_url, design_system_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    website_url = excluded.website_url,
                    design_system_json = excluded.design_system_json,
                    updated_at = excluded.updated_at
                """,
                (ds.brand_id, ds.brand_name, ds.website_url, payload, ds.created_at, now),
            )
        return ds

    def get_brand(self, brand_id: str) -> Optional[DesignSystem]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT design_system_json FROM brands WHERE id = ?", (brand_id,)
            ).fetchone()
        if not row:
            return None
        return DesignSystem.model_validate_json(row["design_system_json"])

    def list_brands(self) -> list[DesignSystem]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT design_system_json FROM brands ORDER BY updated_at DESC"
            ).fetchall()
        return [DesignSystem.model_validate_json(r["design_system_json"]) for r in rows]

    def delete_brand(self, brand_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM brands WHERE id = ?", (brand_id,))
        return cur.rowcount > 0

    def add_learned_preference(
        self, brand_id: str, pref: LearnedPreference
    ) -> Optional[DesignSystem]:
        ds = self.get_brand(brand_id)
        if not ds:
            return None
        # Deduplicate semantically identical strings
        normalized = pref.rule.strip().lower()
        if any(p.rule.strip().lower() == normalized for p in ds.learned_preferences):
            return ds
        ds.learned_preferences.append(pref)
        return self.save_brand(ds)

    def remove_learned_preference(
        self, brand_id: str, pref_id: str
    ) -> Optional[DesignSystem]:
        ds = self.get_brand(brand_id)
        if not ds:
            return None
        ds.learned_preferences = [
            p for p in ds.learned_preferences if p.pref_id != pref_id
        ]
        return self.save_brand(ds)

    # --- Sessions ---

    def create_session(self, brand_id: str, title: str = "New Email Campaign") -> SessionSummary:
        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        now = utc_now()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, brand_id, title, latest_interaction_id, current_version, created_at, updated_at)
                VALUES (?, ?, ?, NULL, 0, ?, ?)
                """,
                (session_id, brand_id, title, now, now),
            )
        return SessionSummary(
            session_id=session_id,
            brand_id=brand_id,
            title=title,
            current_version=0,
            created_at=now,
            updated_at=now,
        )

    def get_session(self, session_id: str) -> Optional[SessionSummary]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, brand_id, title, current_version, created_at, updated_at FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        return SessionSummary(
            session_id=row["id"],
            brand_id=row["brand_id"],
            title=row["title"],
            current_version=row["current_version"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_sessions_for_brand(self, brand_id: str) -> list[SessionSummary]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, brand_id, title, current_version, created_at, updated_at
                FROM sessions WHERE brand_id = ? ORDER BY updated_at DESC
                """,
                (brand_id,),
            ).fetchall()
        return [
            SessionSummary(
                session_id=r["id"],
                brand_id=r["brand_id"],
                title=r["title"],
                current_version=r["current_version"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def update_session_meta(
        self,
        session_id: str,
        *,
        title: Optional[str] = None,
        current_version: Optional[int] = None,
        latest_interaction_id: Optional[str] = None,
    ) -> None:
        fields = ["updated_at = ?"]
        values: list[object] = [utc_now()]
        if title is not None:
            fields.append("title = ?")
            values.append(title)
        if current_version is not None:
            fields.append("current_version = ?")
            values.append(current_version)
        if latest_interaction_id is not None:
            fields.append("latest_interaction_id = ?")
            values.append(latest_interaction_id)
        values.append(session_id)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?", tuple(values)
            )

    # --- Email Versions ---

    def save_email_version(self, session_id: str, doc: EmailDocument) -> EmailDocument:
        now = utc_now()
        doc.updated_at = now
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO email_versions (session_id, version, document_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id, version) DO UPDATE SET
                    document_json = excluded.document_json,
                    created_at = excluded.created_at
                """,
                (session_id, doc.version, doc.model_dump_json(), now),
            )
            conn.execute(
                "UPDATE sessions SET current_version = ?, updated_at = ? WHERE id = ?",
                (doc.version, now, session_id),
            )
        return doc

    def get_email_version(
        self, session_id: str, version: Optional[int] = None
    ) -> Optional[EmailDocument]:
        with self._conn() as conn:
            if version is None:
                row = conn.execute(
                    """
                    SELECT document_json FROM email_versions
                    WHERE session_id = ? ORDER BY version DESC LIMIT 1
                    """,
                    (session_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT document_json FROM email_versions
                    WHERE session_id = ? AND version = ?
                    """,
                    (session_id, version),
                ).fetchone()
        if not row:
            return None
        return EmailDocument.model_validate_json(row["document_json"])

    def list_email_versions(self, session_id: str) -> list[int]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT version FROM email_versions WHERE session_id = ? ORDER BY version ASC",
                (session_id,),
            ).fetchall()
        return [int(r["version"]) for r in rows]

    # --- Chat Messages ---

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        email_version: Optional[int] = None,
        trace: Optional[TurnTrace] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            id=f"msg_{uuid.uuid4().hex[:12]}",
            session_id=session_id,
            role=role,  # type: ignore[arg-type]
            content=content,
            email_version=email_version,
            trace=trace,
            created_at=utc_now(),
        )
        trace_json = msg.trace.model_dump_json() if msg.trace else None
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO messages (id, session_id, role, content, email_version, trace_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg.id,
                    msg.session_id,
                    msg.role,
                    msg.content,
                    msg.email_version,
                    trace_json,
                    msg.created_at,
                ),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (msg.created_at, session_id),
            )
        return msg

    def list_messages(self, session_id: str) -> list[ChatMessage]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, email_version, trace_json, created_at
                FROM messages WHERE session_id = ? ORDER BY created_at ASC, rowid ASC
                """,
                (session_id,),
            ).fetchall()
        out: list[ChatMessage] = []
        for r in rows:
            trace = (
                TurnTrace.model_validate(json.loads(r["trace_json"]))
                if r["trace_json"]
                else None
            )
            out.append(
                ChatMessage(
                    id=r["id"],
                    session_id=r["session_id"],
                    role=r["role"],
                    content=r["content"],
                    email_version=r["email_version"],
                    trace=trace,
                    created_at=r["created_at"],
                )
            )
        return out
