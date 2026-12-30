"""What people see when a service is off, and that everything recovers."""

import pytest
from botocore.exceptions import EndpointConnectionError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import ready, storage, vectors, vectors_qdrant, worker
from app.database import get_db
from app.leftovers import clean_up
from app.main import app
from app.models import Chunk, Job, Leftover
from tests.test_upload import DOCUMENTS, make_pdf, stored_files, upload


def database_off(*_):
    raise OperationalError("secret query", {}, Exception("secret address"))


def storage_off(*_):
    raise EndpointConnectionError(endpoint_url="storage")


def search_off(*_):
    raise vectors.VectorsUnavailable


def left(db):
    db.expire_all()
    return sorted(db.scalars(select(Leftover.kind)))


def vectors_of(document_id):
    mine = vectors_qdrant.models.Filter(must=[vectors_qdrant._is("document_id", document_id)])
    return vectors_qdrant.client.count(vectors_qdrant.settings.qdrant_collection, count_filter=mine).count


def test_a_paper_is_deleted_at_once_and_its_files_later(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    before = stored_files()
    document_id = upload(client, asha, make_pdf()).json()["id"]
    kept_id = upload(client, asha, make_pdf(width=99)).json()["id"]
    url = f"{DOCUMENTS}/{document_id}"
    with monkeypatch.context() as off:
        off.setattr(storage, "delete_file", storage_off)
        off.setattr(vectors, "delete_vectors", search_off)
        assert client.delete(url, headers=asha).status_code == 204
        assert client.get(url, headers=asha).status_code == 404
        assert left(db) == ["file", "vectors"]
    # One service is back, the other is not.
    with monkeypatch.context() as off:
        off.setattr(storage, "delete_file", storage_off)
        clean_up()
        assert left(db) == ["file"]
    clean_up()
    assert left(db) == []
    assert (vectors_of(document_id), vectors_of(kept_id)) == (0, 1)
    assert len(stored_files() - before) == 1  # the paper that was not deleted
    assert client.get(f"{DOCUMENTS}/{kept_id}/file", headers=asha).status_code == 200


def test_a_missing_database_is_explained_without_details(client):
    app.dependency_overrides[get_db] = lambda: database_off()
    try:
        reply = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "correct horse battery"})
    finally:
        app.dependency_overrides.clear()
    assert reply.status_code == 503
    assert "database is not available" in reply.json()["detail"] and "secret" not in reply.text


def test_a_job_survives_a_short_loss_of_the_database(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    real, tries = worker.vectors.replace_vectors, []

    def off_once(*args):
        tries.append(1)
        return database_off() if len(tries) == 1 else real(*args)

    monkeypatch.setattr(worker.vectors, "replace_vectors", off_once)
    document_id = upload(client, asha, make_pdf()).json()["id"]
    assert client.get(f"{DOCUMENTS}/{document_id}", headers=asha).json()["status"] == "ready"
    assert db.scalar(select(Job.attempts)) == 2
    assert len(db.scalars(select(Chunk)).all()) == 1


@pytest.mark.parametrize("name", [None, *ready.CHECKS])
def test_ready_names_the_service_that_is_off(client, monkeypatch, name):
    def works():
        pass

    def broken():
        raise ConnectionError("secret address")

    monkeypatch.setattr(ready, "CHECKS", {one: broken if one == name else works for one in ready.CHECKS})
    reply = client.get("/ready")
    assert reply.status_code == (503 if name else 200)
    assert [one for one, state in reply.json()["services"].items() if state == "off"] == ([name] if name else [])
    assert "secret" not in reply.text
