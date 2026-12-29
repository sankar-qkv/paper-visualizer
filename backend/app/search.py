"""Finds the best chunks for a question: by meaning, by words, combined, then reranked."""

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import embeddings, reranker, vectors
from app.models import Chunk, Document
from app.schemas import ChunkResponse, SearchHit

CANDIDATES = 20  # how many each search finds, and how many the reranker reads
RRF_K = 60  # the usual value. It stops first place in one list from beating everything else.
WORD = re.compile(r"\d+(?:\.\d+)+|\w+")  # keeps "0.9" whole


def search_paper(db: Session, owner_id: uuid.UUID, document_id: uuid.UUID, question: str, limit: int) -> list[SearchHit]:
    db.commit()  # hold no database connection while the models work
    by_meaning = [id_ for id_, _ in vectors.search(owner_id, document_id, embeddings.embed_question(question), CANDIDATES)]
    by_words = search_words(db, owner_id, document_id, question, CANDIDATES)
    best = combine([by_meaning, by_words])[:CANDIDATES]

    # PostgreSQL decides what exists. A leftover vector without a chunk is ignored.
    rows = db.scalars(select(Chunk).where(Chunk.id.in_(best), Chunk.document_id == document_id))
    found = {row.id: ChunkResponse.model_validate(row) for row in rows}
    chunks = [found[id_] for id_ in best if id_ in found]
    db.commit()
    return rerank(question, chunks)[:limit]


def search_words(db: Session, owner_id: uuid.UUID, document_id: uuid.UUID, question: str, limit: int) -> list[uuid.UUID]:
    """Chunks that share words with the question, best first."""
    # "|" means "or": one shared word is enough. PostgreSQL drops words like "the" and treats "layers" as "layer".
    wanted = func.to_tsquery("english", " | ".join(WORD.findall(question)))
    words = func.to_tsvector("english", func.coalesce(Chunk.section, "") + " " + Chunk.text)
    return list(
        db.scalars(
            select(Chunk.id)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.id == document_id, Document.owner_id == owner_id, words.bool_op("@@")(wanted))
            .order_by(func.ts_rank(words, wanted).desc(), Chunk.position)
            .limit(limit)
        )
    )


def combine(rankings: Sequence[Sequence[uuid.UUID]]) -> list[uuid.UUID]:
    """Reciprocal Rank Fusion (RRF). Uses positions, because the two kinds of score cannot be compared."""
    points: dict[uuid.UUID, float] = {}
    for ranking in rankings:
        for position, id_ in enumerate(ranking, start=1):
            points[id_] = points.get(id_, 0) + 1 / (RRF_K + position)
    return sorted(points, key=points.get, reverse=True)


def rerank(question: str, chunks: list[ChunkResponse]) -> list[SearchHit]:
    """Put the chunks in their final order. Without the reranker, keep the order they came in."""
    if not chunks:
        return []
    try:
        scores = reranker.score(question, [f"{chunk.section or ''}\n{chunk.text}".strip() for chunk in chunks])
    except reranker.RerankerUnavailable:
        return [SearchHit(score=None, chunk=chunk) for chunk in chunks]
    hits = [SearchHit(score=score, chunk=chunk) for score, chunk in zip(scores, chunks, strict=True)]
    return sorted(hits, key=lambda hit: hit.score, reverse=True)
