
import json
import math
import sqlite3
import hashlib
from datetime import datetime
from pathlib import Path

from fastembed import TextEmbedding

# =========================================================
# CONFIGURATION
# =========================================================

DB_PATH = Path(__file__).parent / "ani_documents.db"

MODEL_NAME = "BAAI/bge-small-en-v1.5"

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150

_embedding_model = None

# =========================================================
# EMBEDDING MODEL
# =========================================================

def get_embedding_model():
    global _embedding_model

    if _embedding_model is None:
        _embedding_model = TextEmbedding(
            model_name=MODEL_NAME
        )

    return _embedding_model

def generate_embedding(text):
    model = get_embedding_model()

    embedding = next(
        model.embed([text])
    )

    return embedding.tolist()

# =========================================================
# DATABASE
# =========================================================

def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection

def init_document_db():
    with get_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                file_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                chunk_count INTEGER NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                page_number INTEGER,
                content TEXT NOT NULL,
                embedding TEXT NOT NULL,
                FOREIGN KEY(document_id)
                    REFERENCES documents(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_document_chunks
            ON document_chunks(document_id)
        """)

# =========================================================
# TEXT CHUNKING
# =========================================================

def split_text(text, chunk_size=CHUNK_SIZE,
               overlap=CHUNK_OVERLAP):

    words = text.split()

    if not words:
        return []

    chunks = []
    start = 0

    while start < len(words):
        end = min(start + chunk_size, len(words))

        chunk = " ".join(words[start:end])

        if chunk.strip():
            chunks.append(chunk)

        if end >= len(words):
            break

        start = end - overlap

    return chunks

def prepare_chunks(pages):
    """
    pages format:
    [
        {"page": 1, "text": "..."},
        {"page": 2, "text": "..."}
    ]

    For TXT and DOCX, page can be None.
    """

    prepared = []

    for page_data in pages:

        text = page_data.get("text", "")
        page_number = page_data.get("page")

        for chunk in split_text(text):

            prepared.append({
                "text": chunk,
                "page": page_number,
            })

    return prepared

# =========================================================
# DOCUMENT STORAGE
# =========================================================

def add_document(filename, pages):

    if not filename or not pages:
        raise ValueError("Document name or content is missing.")

    chunks = prepare_chunks(pages)

    if not chunks:
        raise ValueError("No readable text found in document.")

    combined_text = "\n".join(
        item["text"] for item in chunks
    )

    file_hash = hashlib.sha256(
        combined_text.encode("utf-8")
    ).hexdigest()

    with get_connection() as connection:

        existing = connection.execute(
            "SELECT id FROM documents WHERE file_hash = ?",
            (file_hash,),
        ).fetchone()

        if existing:
            return {
                "status": "duplicate",
                "document_id": existing["id"],
                "chunks": 0,
            }

    model = get_embedding_model()

    vectors = list(
        model.embed([
            item["text"] for item in chunks
        ])
    )

    with get_connection() as connection:

        cursor = connection.execute(
            """
            INSERT INTO documents
            (filename, file_hash, created_at, chunk_count)
            VALUES (?, ?, ?, ?)
            """,
            (
                filename,
                file_hash,
                datetime.now().astimezone().isoformat(),
                len(chunks),
            ),
        )

        document_id = cursor.lastrowid

        for index, (chunk, vector) in enumerate(
            zip(chunks, vectors),
            start=1,
        ):

            connection.execute(
                """
                INSERT INTO document_chunks
                (
                    document_id,
                    chunk_index,
                    page_number,
                    content,
                    embedding
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    index,
                    chunk["page"],
                    chunk["text"],
                    json.dumps(vector.tolist()),
                ),
            )

    return {
        "status": "success",
        "document_id": document_id,
        "chunks": len(chunks),
    }

# =========================================================
# SEMANTIC SEARCH
# =========================================================

def cosine_similarity(vector_a, vector_b):

    dot_product = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    norm_a = math.sqrt(
        sum(a * a for a in vector_a)
    )

    norm_b = math.sqrt(
        sum(b * b for b in vector_b)
    )

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)

def search_documents(query, limit=5):

    if not query or not query.strip():
        return []

    query_vector = generate_embedding(query)

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                document_chunks.id,
                document_chunks.chunk_index,
                document_chunks.page_number,
                document_chunks.content,
                document_chunks.embedding,
                documents.filename
            FROM document_chunks
            JOIN documents
                ON documents.id = document_chunks.document_id
            """
        ).fetchall()

    results = []

    for row in rows:

        stored_vector = json.loads(row["embedding"])

        score = cosine_similarity(
            query_vector,
            stored_vector,
        )

        results.append({
            "filename": row["filename"],
            "chunk_index": row["chunk_index"],
            "page": row["page_number"],
            "content": row["content"],
            "score": score,
        })

    results.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    return results[:limit]

# =========================================================
# DOCUMENT MANAGEMENT
# =========================================================

def list_documents():

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT
                id,
                filename,
                created_at,
                chunk_count
            FROM documents
            ORDER BY id DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]

def delete_document(document_id):

    with get_connection() as connection:

        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        cursor = connection.execute(
            "DELETE FROM documents WHERE id = ?",
            (document_id,),
        )

        return cursor.rowcount > 0

def clear_documents():

    with get_connection() as connection:

        connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        connection.execute(
            "DELETE FROM document_chunks"
        )

        connection.execute(
            "DELETE FROM documents"
        )

# =========================================================
# INITIALIZE
# =========================================================

init_document_db()