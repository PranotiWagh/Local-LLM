"""SQLite persistence helpers for users, sessions, conversations, and messages."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional


DATABASE_PATH = Path(__file__).resolve().parent.parent / "chatbot.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_database() -> None:
    with _connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def create_user(
    full_name: str, username: str, password_hash: str, salt: str
) -> int:
    with _connection() as connection:
        cursor = connection.execute(
            """INSERT INTO users (full_name, username, password_hash, salt, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (full_name, username, password_hash, salt, _utc_now()),
        )
        return int(cursor.lastrowid)


def get_user_by_username(username: str) -> Optional[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            "SELECT id, full_name, username, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def create_session(token: str, user_id: int, expires_at: str) -> None:
    with _connection() as connection:
        connection.execute(
            """INSERT INTO sessions (token, user_id, expires_at, created_at)
               VALUES (?, ?, ?, ?)""",
            (token, user_id, expires_at, _utc_now()),
        )


def get_session_user(token: str) -> Optional[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            """SELECT users.id, users.full_name, users.username
               FROM sessions JOIN users ON users.id = sessions.user_id
               WHERE sessions.token = ? AND sessions.expires_at > ?""",
            (token, _utc_now()),
        ).fetchone()


def delete_session(token: str) -> None:
    with _connection() as connection:
        connection.execute("DELETE FROM sessions WHERE token = ?", (token,))


def create_conversation(user_id: int, title: str, model: str) -> int:
    now = _utc_now()
    with _connection() as connection:
        cursor = connection.execute(
            """INSERT INTO conversations (user_id, title, model, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, title, model, now, now),
        )
        return int(cursor.lastrowid)


def list_conversations(user_id: int) -> list[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            """SELECT id, title, model, created_at, updated_at
               FROM conversations WHERE user_id = ?
               ORDER BY updated_at DESC, id DESC""",
            (user_id,),
        ).fetchall()


def get_conversation(conversation_id: int, user_id: int) -> Optional[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            """SELECT id, user_id, title, model, created_at, updated_at
               FROM conversations WHERE id = ? AND user_id = ?""",
            (conversation_id, user_id),
        ).fetchone()


def add_message(conversation_id: int, role: str, content: str) -> int:
    now = _utc_now()
    with _connection() as connection:
        cursor = connection.execute(
            """INSERT INTO messages (conversation_id, role, content, created_at)
               VALUES (?, ?, ?, ?)""",
            (conversation_id, role, content, now),
        )
        connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
        return int(cursor.lastrowid)


def list_messages(conversation_id: int) -> list[sqlite3.Row]:
    with _connection() as connection:
        return connection.execute(
            """SELECT id, role, content, created_at FROM messages
               WHERE conversation_id = ? ORDER BY id""",
            (conversation_id,),
        ).fetchall()


def delete_conversation(conversation_id: int, user_id: int) -> bool:
    with _connection() as connection:
        cursor = connection.execute(
            "DELETE FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        )
        return cursor.rowcount > 0


initialize_database()
