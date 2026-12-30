"""Stores and searches embeddings. In Docker they are in Qdrant, online in PostgreSQL. Both offer the same three functions."""

from app.config import settings
from app.vectors_error import VectorsUnavailable

if settings.online:
    from app.vectors_postgres import delete_vectors, replace_vectors, search
else:
    from app.vectors_qdrant import delete_vectors, replace_vectors, search

__all__ = ["VectorsUnavailable", "delete_vectors", "replace_vectors", "search"]
