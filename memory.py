
import sqlite3
import uuid
from datetime import datetime

DB_NAME = "chatbot_memory.db"


def get_connection():
    return sqlite3.connect(DB_NAME)


def init_db():
    """Create and migrate the conversation database."""

    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                conversation_id TEXT
            )
        """)

        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(messages)"
            ).fetchall()
        }

        # Migrate the existing single-chat database.
        if "conversation_id" not in columns:
            connection.execute(
                "ALTER TABLE messages ADD COLUMN conversation_id TEXT"
            )

        old_messages = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id IS NULL"
        ).fetchone()[0]

        if old_messages:
            legacy_id = str(uuid.uuid4())
            now = datetime.now().astimezone().isoformat()

            connection.execute("""
                INSERT INTO conversations
                (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
            """, (legacy_id, "Previous Conversation", now, now))

            connection.execute("""
                UPDATE messages
                SET conversation_id = ?
                WHERE conversation_id IS NULL
            """, (legacy_id,))

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, id)
        """)


def create_conversation(title="New Chat"):
    """Create a new independent conversation."""

    conversation_id = str(uuid.uuid4())
    now = datetime.now().astimezone().isoformat()

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO conversations
            (id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
        """, (conversation_id, title, now, now))

    return conversation_id


def list_conversations():
    """Return conversations, newest first."""

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT id, title, created_at, updated_at
            FROM conversations
            ORDER BY updated_at DESC
        """).fetchall()

    return [
        {
            "id": row[0],
            "title": row[1],
            "created_at": row[2],
            "updated_at": row[3]
        }
        for row in rows
    ]


def save_message(role, content, conversation_id):
    """Save a message in its conversation."""

    now = datetime.now().astimezone().isoformat()

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO messages
            (role, content, created_at, conversation_id)
            VALUES (?, ?, ?, ?)
        """, (role, content, now, conversation_id))

        if role == "user":
            conversation = connection.execute(
                "SELECT title FROM conversations WHERE id = ?",
                (conversation_id,)
            ).fetchone()

            if conversation and conversation[0] == "New Chat":
                title = content[:40]
                connection.execute("""
                    UPDATE conversations
                    SET title = ?, updated_at = ?
                    WHERE id = ?
                """, (title, now, conversation_id))
            else:
                connection.execute("""
                    UPDATE conversations
                    SET updated_at = ?
                    WHERE id = ?
                """, (now, conversation_id))
        else:
            connection.execute("""
                UPDATE conversations
                SET updated_at = ?
                WHERE id = ?
            """, (now, conversation_id))


def load_messages(conversation_id):
    """Load messages from one conversation."""

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT role, content
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id
        """, (conversation_id,)).fetchall()

    return [
        {"role": role, "content": content}
        for role, content in rows
    ]


def clear_conversation(conversation_id):
    """Delete messages from one conversation."""

    with get_connection() as connection:
        connection.execute(
            "DELETE FROM messages WHERE conversation_id = ?",
            (conversation_id,)
        )


def delete_all_history():
    """Delete all conversations and their messages."""

    with get_connection() as connection:
        connection.execute("DELETE FROM messages")
        connection.execute("DELETE FROM conversations")
