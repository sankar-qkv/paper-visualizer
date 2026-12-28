import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Document

DOCUMENTS = "/api/v1/documents"


@pytest.fixture
def add_document(db):
    """Save a document directly, because uploading is not built yet."""

    def _add_document(owner_id, title="My paper", age_in_days=0):
        document = Document(
            owner_id=uuid.UUID(owner_id),
            title=title,
            file_hash=uuid.uuid4().hex * 2,
            storage_key=str(uuid.uuid4()),
            created_at=datetime.now(UTC) - timedelta(days=age_in_days),
        )
        db.add(document)
        db.commit()
        return str(document.id)

    return _add_document


def test_owner_can_open_their_document(client, sign_in, add_document):
    asha, asha_id = sign_in("asha@example.com")
    reply = client.get(f"{DOCUMENTS}/{add_document(asha_id)}", headers=asha)
    assert reply.status_code == 200
    assert reply.json()["title"] == "My paper"
    assert "storage_key" not in reply.json()


def test_other_users_document_looks_like_it_does_not_exist(client, sign_in, add_document):
    _, asha_id = sign_in("asha@example.com")
    ravi, _ = sign_in("ravi@example.com")
    not_mine = client.get(f"{DOCUMENTS}/{add_document(asha_id)}", headers=ravi)
    missing = client.get(f"{DOCUMENTS}/{uuid.uuid4()}", headers=ravi)
    assert not_mine.status_code == missing.status_code == 404
    assert not_mine.json() == missing.json()


def test_list_shows_only_my_documents(client, sign_in, add_document):
    asha, asha_id = sign_in("asha@example.com")
    ravi, ravi_id = sign_in("ravi@example.com")
    add_document(asha_id, "Asha's paper")
    add_document(ravi_id, "Ravi's paper")
    reply = client.get(DOCUMENTS, headers=ravi).json()
    assert [item["title"] for item in reply["items"]] == ["Ravi's paper"]
    assert reply["total"] == 1


def test_list_is_newest_first_and_comes_in_pages(client, sign_in, add_document):
    asha, asha_id = sign_in("asha@example.com")
    for age in (2, 0, 1):
        add_document(asha_id, f"{age} days old", age)
    first = client.get(DOCUMENTS, params={"limit": 2}, headers=asha).json()
    second = client.get(DOCUMENTS, params={"limit": 2, "offset": 2}, headers=asha).json()
    assert [item["title"] for item in first["items"]] == ["0 days old", "1 days old"]
    assert [item["title"] for item in second["items"]] == ["2 days old"]
    assert first["total"] == 3


@pytest.mark.parametrize("path", [DOCUMENTS, f"{DOCUMENTS}/{uuid.uuid4()}"])
def test_signed_out_visitors_are_refused(client, path):
    assert client.get(path).status_code == 401
