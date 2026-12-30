"""Embeddings in PostgreSQL, with the add-on pgvector. Used online, where there is no Qdrant.

They have their own table and their own connection, like a separate service. A paper has at most a few hundred
pieces, so comparing the question with each of them is fast and exact.
"""

import uuid
from collections.abc import Sequence
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.embeddings import SIZE
from app.vectors_error import VectorsUnavailable

SETUP = (
    "CREATE SCHEMA IF NOT EXISTS extensions",  # where Supabase keeps its add-ons
    "CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions",
    f"""CREATE TABLE IF NOT EXISTS chunk_vectors (
        id uuid PRIMARY KEY,
        owner_id uuid NOT NULL,
        document_id uuid NOT NULL,
        numbers extensions.vector({SIZE}) NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS ix_chunk_vectors_document_id ON chunk_vectors (document_id)",
)
SAVE = text(
    "INSERT INTO chunk_vectors (id, owner_id, document_id, numbers)"
    " VALUES (:id, :owner_id, :document_id, CAST(:numbers AS extensions.vector))"
    " ON CONFLICT (id) DO UPDATE SET numbers = EXCLUDED.numbers"
)
DELETE = text("DELETE FROM chunk_vectors WHERE document_id = :document_id")
DELETE_OLD = text("DELETE FROM chunk_vectors WHERE document_id = :document_id AND id <> ALL(:ids)")
# <=> measures how different two directions are: 0 is the same. So 1 minus that is the similarity.
SEARCH = text(
    "SELECT id, 1 - (numbers OPERATOR(extensions.<=>) CAST(:question AS extensions.vector)) AS similarity"
    " FROM chunk_vectors WHERE owner_id = :owner_id AND document_id = :document_id"
    " ORDER BY similarity DESC, id LIMIT :limit"
)


@contextmanager
def _connection():
    try:
        with engine.begin() as connection:
            yield connection
    except SQLAlchemyError as error:
        raise VectorsUnavailable from error


def make_table() -> None:
    """Done once, by app.online."""
    with engine.begin() as connection:
        for command in SETUP:
            connection.execute(text(command))


def replace_vectors(
    owner_id: uuid.UUID, document_id: uuid.UUID, ids: Sequence[uuid.UUID], vectors: Sequence[list[float]]
) -> None:
    """Save a document's vectors and remove any left from an earlier reading."""
    rows = [
        {"id": id_, "owner_id": owner_id, "document_id": document_id, "numbers": str(vector)}
        for id_, vector in zip(ids, vectors, strict=True)
    ]
    with _connection() as connection:
        connection.execute(SAVE, rows)
        connection.execute(DELETE_OLD, {"document_id": document_id, "ids": list(ids)})


def delete_vectors(document_id: uuid.UUID) -> None:
    with _connection() as connection:
        connection.execute(DELETE, {"document_id": document_id})


def search(
    owner_id: uuid.UUID, document_id: uuid.UUID, vector: list[float], limit: int
) -> list[tuple[uuid.UUID, float]]:
    """Return (chunk id, similarity) for the closest chunks, best first."""
    wanted = {"owner_id": owner_id, "document_id": document_id, "question": str(vector), "limit": limit}
    with _connection() as connection:
        return [(row.id, row.similarity) for row in connection.execute(SEARCH, wanted)]
