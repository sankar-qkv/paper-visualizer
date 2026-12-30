import uuid

import pytest
from botocore.exceptions import EndpointConnectionError

from app import storage
from app.models import Document, Paper
from tests.test_upload import DOCUMENTS, make_pdf, stored_files, upload


@pytest.fixture
def paper(client, sign_in):
    """Asha's uploaded PDF: her headers, the document's address and its contents."""
    asha, _ = sign_in("asha@example.com")
    pdf = make_pdf(width=432)
    return asha, f"{DOCUMENTS}/{upload(client, asha, pdf).json()['id']}", pdf


def storage_is_down(*args):
    raise EndpointConnectionError(endpoint_url="storage")


def test_owner_can_open_the_real_file(client, paper):
    asha, url, pdf = paper
    client.patch(url, json={"title": 'Réseaux "profonds" 深度'}, headers=asha)
    reply = client.get(f"{url}/file", headers=asha)
    assert reply.status_code == 200
    assert reply.content == pdf
    assert reply.headers["content-type"] == "application/pdf"
    assert "%22profonds%22" in reply.headers["content-disposition"]


def test_rename(client, paper):
    asha, url, _ = paper
    assert client.patch(url, json={"title": "  Better   title "}, headers=asha).json()["title"] == "Better title"
    assert client.get(url, headers=asha).json()["title"] == "Better title"
    assert client.patch(url, json={"title": "   "}, headers=asha).status_code == 422


def test_delete_removes_the_document_and_its_file(client, paper):
    asha, url, pdf = paper
    before = stored_files()
    assert client.delete(url, headers=asha).status_code == 204
    assert client.get(url, headers=asha).status_code == 404
    assert client.delete(url, headers=asha).status_code == 404
    assert len(stored_files()) == len(before) - 1
    # The same file can be added again afterwards.
    assert upload(client, asha, pdf).status_code == 201


def test_other_users_cannot_open_rename_or_delete(client, sign_in, paper):
    asha, url, _ = paper
    ravi, _ = sign_in("ravi@example.com")
    assert client.get(f"{url}/file", headers=ravi).status_code == 404
    assert client.patch(url, json={"title": "Mine now"}, headers=ravi).status_code == 404
    assert client.delete(url, headers=ravi).status_code == 404
    assert client.get(url, headers=asha).json()["title"] == "attention"
    assert client.get(f"{url}/file", headers=asha).status_code == 200


def test_signed_out_visitors_cannot_open_rename_or_delete(client, paper):
    _, url, _ = paper
    assert client.get(f"{url}/file").status_code == 401
    assert client.patch(url, json={"title": "Mine now"}).status_code == 401
    assert client.delete(url).status_code == 401


def test_nothing_is_deleted_when_storage_is_down(client, paper, monkeypatch):
    asha, url, pdf = paper
    with monkeypatch.context() as broken:
        broken.setattr(storage, "delete_file", storage_is_down)
        broken.setattr(storage, "open_file", storage_is_down)
        assert client.delete(url, headers=asha).status_code == 503
        assert client.get(f"{url}/file", headers=asha).status_code == 503
    assert client.get(f"{url}/file", headers=asha).content == pdf


def test_list_shows_authors_of_arxiv_papers(client, sign_in, paper, db):
    asha, url, _ = paper
    public = Paper(arxiv_id="1706.03762", title="Attention", authors=["Ashish Vaswani"], abstract="")
    db.add(public)
    db.flush()
    db.get(Document, uuid.UUID(url.split("/")[-1])).paper_id = public.id
    db.commit()
    upload(client, asha, make_pdf(width=99))
    items = client.get(DOCUMENTS, headers=asha).json()["items"]
    assert [item["authors"] for item in items] == [[], ["Ashish Vaswani"]]
