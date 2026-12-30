import uuid

import httpx
import pytest
from qdrant_client.http.exceptions import ResponseHandlingException
from sqlalchemy import delete, select

from app import embeddings, search, vectors, vectors_qdrant, worker
from app.config import settings
from app.models import Chunk, Job
from tests.test_pdf_text import make_paper
from tests.test_upload import DOCUMENTS, make_pdf, upload


def add(client, headers, text):
    return f"{DOCUMENTS}/{upload(client, headers, make_pdf(text=text)).json()['id']}"


def ask(client, headers, url, question="purple elephants", **more):
    return client.post(f"{url}/search", json={"question": question, **more}, headers=headers)


def vector_ids(url):
    """The ids Qdrant holds for one document."""
    mine = vectors_qdrant.models.Filter(must=[vectors_qdrant._is("document_id", url.split("/")[-1])])
    points, _ = vectors_qdrant.client.scroll(settings.qdrant_collection, scroll_filter=mine, limit=1000)
    return {str(point.id) for point in points}


@pytest.fixture
def qdrant_is_down(monkeypatch):
    def fail(*args, **kwargs):
        raise ResponseHandlingException(httpx.ConnectError("down"))

    with monkeypatch.context() as patch:
        patch.setattr(vectors_qdrant.client, "collection_exists", fail)
        yield patch


def test_search_returns_the_closest_chunk_first(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    url = f"{DOCUMENTS}/{upload(client, asha, make_paper().tobytes()).json()['id']}"
    hits = ask(client, asha, url, "small things matter for large systems", limit=2).json()
    assert len(hits) == 2
    assert hits[0]["section"] == "Abstract"


def test_search_stays_inside_one_paper_and_one_owner(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    ravi, _ = sign_in("ravi@example.com")
    first, second = add(client, asha, "Purple elephants."), add(client, asha, "Green tables.")
    add(client, ravi, "Purple elephants dance.")
    assert [hit["text"] for hit in ask(client, asha, first).json()] == ["Purple elephants."]
    assert [hit["text"] for hit in ask(client, asha, second).json()] == ["Green tables."]
    assert ask(client, ravi, first).status_code == 404
    assert client.post(f"{first}/search", json={"question": "purple"}).status_code == 401
    # Even if a route forgot its owner check, Qdrant would still return nothing.
    numbers = embeddings.embed_question("purple elephants")
    assert vectors.search(uuid.uuid4(), uuid.UUID(first.split("/")[-1]), numbers, 5) == []


def test_word_search_stays_inside_one_paper_and_one_owner(client, sign_in, db):
    asha, asha_id = sign_in("asha@example.com")
    ravi, ravi_id = sign_in("ravi@example.com")
    first = uuid.UUID(add(client, asha, "Purple elephants.").split("/")[-1])
    add(client, asha, "Purple tables.")
    add(client, ravi, "Purple elephants dance.")
    found = search.search_words(db, uuid.UUID(asha_id), first, "purple", 20)
    assert [db.get(Chunk, id_).document_id for id_ in found] == [first]
    assert search.search_words(db, uuid.UUID(ravi_id), first, "purple", 20) == []


def test_an_exact_word_is_found_when_search_by_meaning_misses_it(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    url = add(client, asha, "BLEU on WMT 2014, dropout 0.9")
    monkeypatch.setattr(vectors, "search", lambda *args: [])
    for question in ("what is the bleu score?", "why 0.9?", "WMT-2014 & (results) | !"):
        assert len(ask(client, asha, url, question).json()) == 1, question
    # Nothing useful to look for, and symbols that mean something to PostgreSQL: no match, and no error.
    for question in ("what is the", "???", "' & | ! :* \\"):
        assert ask(client, asha, url, question).json() == [], question


def test_a_chunk_in_both_lists_beats_a_chunk_that_is_first_in_one():
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert search.combine([[a, b], [c, b]])[0] == b
    assert search.combine([[a], []]) == [a]


def test_reading_again_and_deleting_leave_no_old_vectors(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    url = f"{DOCUMENTS}/{upload(client, asha, make_paper().tobytes()).json()['id']}"
    chunks = {c["id"] for c in client.get(f"{url}/chunks", headers=asha).json()["items"]}
    assert len(chunks) > 1
    assert vector_ids(url) == chunks

    make_chunks = worker.make_chunks
    monkeypatch.setattr(worker, "make_chunks", lambda passages: make_chunks(passages)[:1])
    client.post(f"{url}/process", headers=asha)
    assert len(vector_ids(url)) == 1

    assert client.delete(url, headers=asha).status_code == 204
    assert vector_ids(url) == set()


def test_when_qdrant_stays_down_the_paper_fails_and_can_be_read_later(client, sign_in, db, qdrant_is_down):
    asha, _ = sign_in("asha@example.com")
    url = add(client, asha, "Purple elephants.")
    reply = client.get(url, headers=asha).json()
    assert (reply["status"], reply["failure_reason"]) == ("failed", "Search is not available. Try again later.")
    assert db.scalar(select(Job)).attempts == worker.MAX_RETRIES + 1
    assert db.scalar(select(Chunk)) is None  # nothing half-saved
    qdrant_is_down.undo()
    client.post(f"{url}/process", headers=asha)
    assert len(ask(client, asha, url).json()) == 1


def test_searching_while_qdrant_is_down_is_explained(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    url = add(client, asha, "Purple elephants.")

    def fail(*args):
        raise vectors.VectorsUnavailable

    with monkeypatch.context() as patch:
        patch.setattr(vectors, "search", fail)
        assert ask(client, asha, url).status_code == 503
    assert len(ask(client, asha, url).json()) == 1


def test_a_paper_that_is_not_ready_cannot_be_searched(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    monkeypatch.setattr(worker.parse_pdf_job, "delay", lambda job_id: None)
    assert ask(client, asha, add(client, asha, "Purple elephants.")).status_code == 409


def test_a_vector_without_its_chunk_is_ignored(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    url = add(client, asha, "Purple elephants.")
    db.execute(delete(Chunk))
    db.commit()
    assert ask(client, asha, url).json() == []
