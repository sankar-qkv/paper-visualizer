"""How often does the search find the right place?   python -m evals.search

Runs only on this computer and costs nothing. It compares the parts of our search one by one.
"""

import re
import statistics
import time
import uuid

from evals.questions import ANSWERED
from evals.services import add_papers, empty_papermotion

READ_BY_LLM = 8  # the same as ANSWER_CHUNKS in documents.py


def main() -> None:
    with empty_papermotion():
        measure(*add_papers())


def measure(user: str, documents: dict[str, str]) -> None:
    from sqlalchemy import select

    from app import embeddings, vectors
    from app.database import SessionLocal
    from app.models import Chunk
    from app.search import CANDIDATES, search_paper, search_words

    owner = uuid.UUID(user)
    with SessionLocal() as db:

        def by_meaning(document, question):
            return [id_ for id_, _ in vectors.search(owner, document, embeddings.embed_question(question), CANDIDATES)]

        def by_words(document, question):
            return search_words(db, owner, document, question, CANDIDATES)

        def both(document, question):
            return [chunk.id for chunk in search_paper(db, owner, document, question, CANDIDATES)]

        ways = {"meaning": by_meaning, "words": by_words, "both": both}
        both(uuid.UUID(next(iter(documents.values()))), "warm up")  # loading the model is not measured
        places, times, missed = {way: [] for way in ways}, {way: [] for way in ways}, []
        for way, search in ways.items():
            for paper, questions in ANSWERED.items():
                document = uuid.UUID(documents[paper])
                chunks = {c.id: tidy(c.text) for c in db.scalars(select(Chunk).where(Chunk.document_id == document))}
                for question, words, _ in questions:
                    right = {id_ for id_, text in chunks.items() if tidy(words) in text}
                    assert right, f"These words are not in {paper}: {words}"
                    started = time.perf_counter()
                    found = search(document, question)
                    times[way].append((time.perf_counter() - started) * 1000)
                    place = next((n for n, id_ in enumerate(found, start=1) if id_ in right), None)
                    places[way].append(place)
                    if search is both and (place is None or place > READ_BY_LLM):
                        missed.append(f"{paper}: {question} (place {place})")

    print(f"\n{len(places['both'])} questions about {len(documents)} papers. The right place was found:\n")
    tops = (1, 3, READ_BY_LLM, CANDIDATES)
    print(f"| Search | {' | '.join(f'in the first {n}' for n in tops)} | MRR | normal time |")
    print("|---|---|---|---|---|---|---|")
    for way, found in places.items():
        share = [f"{sum(p is not None and p <= n for p in found)} of {len(found)}" for n in tops]
        mrr = statistics.mean(1 / p if p else 0 for p in found)
        print(f"| {way} | {' | '.join(share)} | {mrr:.2f} | {statistics.median(times[way]):.0f} ms |")
    print("\nNot in what the LLM reads:", *missed or ["nothing"], sep="\n- ")


def tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


if __name__ == "__main__":
    main()
