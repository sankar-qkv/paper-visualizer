"""Stores and searches embeddings in Qdrant. It holds only numbers and ids; the text stays in PostgreSQL."""

import uuid
from collections.abc import Sequence
from contextlib import contextmanager

import httpx
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ApiException

from app.config import settings
from app.embeddings import SIZE

client = QdrantClient(url=settings.qdrant_url, timeout=30, check_compatibility=False)


class VectorsUnavailable(Exception):
    """Qdrant is down or refused the request."""


@contextmanager
def _clear_errors():
    try:
        yield
    except (ApiException, httpx.HTTPError) as error:
        raise VectorsUnavailable from error


def replace_vectors(
    owner_id: uuid.UUID, document_id: uuid.UUID, ids: Sequence[uuid.UUID], vectors: Sequence[list[float]]
) -> None:
    """Save a document's vectors and remove any left from an earlier reading."""
    # Stored with every vector, so a search can be limited to one owner and one paper.
    payload = {"owner_id": str(owner_id), "document_id": str(document_id)}
    points = [
        models.PointStruct(id=str(id_), vector=vector, payload=payload)
        for id_, vector in zip(ids, vectors, strict=True)
    ]
    with _clear_errors():
        _make_collection()
        client.upload_points(settings.qdrant_collection, points, batch_size=128, wait=True)
        old = models.Filter(
            must=[_is("document_id", document_id)],
            must_not=[models.HasIdCondition(has_id=[str(id_) for id_ in ids])],
        )
        client.delete(settings.qdrant_collection, models.FilterSelector(filter=old), wait=True)


def delete_vectors(document_id: uuid.UUID) -> None:
    with _clear_errors():
        _make_collection()
        mine = models.Filter(must=[_is("document_id", document_id)])
        client.delete(settings.qdrant_collection, models.FilterSelector(filter=mine), wait=True)


def search(
    owner_id: uuid.UUID, document_id: uuid.UUID, vector: list[float], limit: int
) -> list[tuple[uuid.UUID, float]]:
    """Return (chunk id, similarity) for the closest chunks, best first."""
    with _clear_errors():
        _make_collection()
        found = client.query_points(
            settings.qdrant_collection,
            query=vector,
            query_filter=models.Filter(must=[_is("owner_id", owner_id), _is("document_id", document_id)]),
            limit=limit,
            with_payload=False,
        )
    return [(uuid.UUID(str(point.id)), point.score) for point in found.points]


def _is(field: str, value: uuid.UUID) -> models.FieldCondition:
    return models.FieldCondition(key=field, match=models.MatchValue(value=str(value)))


def _make_collection() -> None:
    """Create the collection the first time. Repeating any of these steps is harmless."""
    name = settings.qdrant_collection
    if client.collection_exists(name):
        return
    try:
        client.create_collection(
            name, vectors_config=models.VectorParams(size=SIZE, distance=models.Distance.COSINE)
        )
    except ApiException:
        # The server and the worker may both create it at the same moment.
        if not client.collection_exists(name):
            raise
    for field in ("owner_id", "document_id"):
        client.create_payload_index(name, field, models.PayloadSchemaType.UUID, wait=True)
