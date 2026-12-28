import uuid

import httpx
import pytest
from qdrant_client.http.exceptions import ResponseHandlingException
from sqlalchemy import delete, select

from app import embeddings, vectors, worker
from app.config import settings
from app.models import Chunk, Job
from tests.test_pdf_text import make_paper
from tests.test_upload import DOCUMENTS, make_pdf, stored_files, upload


def add(client, headers, text):
    return f"{DOCUMENTS}/{upload(client, headers, make_pdf(text=text)).json()['id']}"


def ask(client, headers, url, question="purple elephants", **more):
    return client.post(f"{url}/search", json={"question": question, **more}, headers=headers)


def vector_ids(url):
    """The ids Qdrant holds for one document."""
    mine = vectors.models.Filter(must=[vectors._is("document_id", url.split("/")[-1])])
    points, _ = vectors.client.scroll(settings.qdrant_collection, scroll_filter=mine, limit=1000)
    return {str(point.id) for point in points}


@pytest.fixture
def qdrant_is_down(monkeypatch):
    def fail(*args, **kwargs):
        raise ResponseHandlingException(httpx.ConnectError("down"))

    with monkeypatch.context() as patch:
        patch.setattr(vectors.client, "collection_exists", fail)
        yield patch


def test_search_returns_the_closest_chunk_first(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    url = f"{DOCUMENTS}/{upload(client, asha, make_paper().tobytes()).json()['id']}"
    hits = ask(client, asha, url, "small things matter for large systems", limit=2).json()
    assert len(hits) == 2
    assert hits[0]["chunk"]["section"] == "Abstract"
    assert hits[0]["score"] > hits[1]["score"]


def test_search_stays_inside_one_paper_and_one_owner(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    ravi, _ = sign_in("ravi@example.com")
    first, second = add(client, asha, "Purple elephants."), add(client, asha, "Green tables.")
    add(client, ravi, "Purple elephants dance.")
    assert [hit["chunk"]["text"] for hit in ask(client, asha, first).json()] == ["Purple elephants."]
    assert [hit["chunk"]["text"] for hit in ask(client, asha, second).json()] == ["Green tables."]
    assert ask(client, ravi, first).status_code == 404
    assert client.post(f"{first}/search", json={"question": "purple"}).status_code == 401
    # Even if a route forgot its owner check, Qdrant would still return nothing.
    numbers = embeddings.embed_question("purple elephants")
    assert vectors.search(uuid.uuid4(), uuid.UUID(first.split("/")[-1]), numbers, 5) == []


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


def test_nothing_is_deleted_when_qdrant_is_down(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    url = add(client, asha, "Purple elephants.")
    files = stored_files()

    def fail(*args):
        raise vectors.VectorsUnavailable

    with monkeypatch.context() as patch:
        patch.setattr(vectors, "delete_vectors", fail)
        patch.setattr(vectors, "search", fail)
        assert client.delete(url, headers=asha).status_code == 503
        assert ask(client, asha, url).status_code == 503
    assert stored_files() == files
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
