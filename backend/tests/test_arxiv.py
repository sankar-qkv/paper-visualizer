import httpx
import pytest
from sqlalchemy import func, select

from app import arxiv
from app.models import Paper
from tests.test_upload import make_pdf, upload

IMPORT = "/api/v1/papers/arxiv"
PDF = make_pdf(width=321)
ENTRY = """<entry>
  <id>http://arxiv.org/abs/1706.03762v7</id>
  <published>2017-06-12T17:57:34Z</published>
  <title>Attention Is
    All You Need</title>
  <summary>  An abstract.  </summary>
  <author><name>Ashish Vaswani</name></author>
  <author><name>Noam Shazeer</name></author>
</entry>"""


class FakeArxiv:
    """Stands in for arXiv, so tests are fast and never use the internet."""

    def __init__(self):
        self.entry, self.pdf, self.status, self.requests = ENTRY, PDF, 200, []

    def __call__(self, request):
        self.requests.append(request.url.path)
        if request.url.path == "/api/query":
            return httpx.Response(200, text=f'<feed xmlns="http://www.w3.org/2005/Atom">{self.entry}</feed>')
        return httpx.Response(self.status, content=self.pdf)


@pytest.fixture
def fake_arxiv(monkeypatch):
    fake = FakeArxiv()
    transport = httpx.MockTransport(fake)
    monkeypatch.setattr(arxiv, "client", httpx.Client(base_url="https://export.arxiv.org", transport=transport))
    monkeypatch.setattr(arxiv, "SECONDS_BETWEEN_REQUESTS", 0)
    return fake


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1706.03762", ("1706.03762", None)),
        (" arXiv:1706.03762v5 ", ("1706.03762", 5)),
        ("https://arxiv.org/abs/1706.03762", ("1706.03762", None)),
        ("http://www.arxiv.org/pdf/1706.03762v7.pdf?x=1#page=2", ("1706.03762", 7)),
        ("math/0309136", ("math/0309136", None)),
        ("https://arxiv.org/abs/math.GT/0309136v1", ("math.GT/0309136", 1)),
    ],
)
def test_ids_and_links_are_understood(text, expected):
    assert arxiv.parse_arxiv_id(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "1706.03762v0",
        "http://localhost:5433/",
        "http://169.254.169.254/abs/1706.03762",
        "https://arxiv.org.evil.com/abs/1706.03762",
        "https://evil.com/?u=arxiv.org/abs/1706.03762",
        "1706.03762/../../secret",
        "1706.03762&id_list=1",
    ],
)
def test_anything_else_is_refused_without_contacting_arxiv(client, sign_in, fake_arxiv, text):
    asha, _ = sign_in("asha@example.com")
    assert client.post(IMPORT, json={"arxiv_id": text}, headers=asha).status_code == 422
    assert fake_arxiv.requests == []


def test_import_saves_public_details_and_a_private_document(client, sign_in, fake_arxiv):
    asha, _ = sign_in("asha@example.com")
    ravi, _ = sign_in("ravi@example.com")
    reply = client.post(IMPORT, json={"arxiv_id": "1706.03762"}, headers=asha)
    assert reply.status_code == 201
    document = reply.json()
    assert (document["title"], document["arxiv_version"]) == ("Attention Is All You Need", 7)
    assert client.get(f"/api/v1/documents/{document['id']}", headers=ravi).status_code == 404
    paper = client.get(f"/api/v1/papers/{document['paper_id']}", headers=ravi).json()
    assert paper["authors"] == ["Ashish Vaswani", "Noam Shazeer"]
    assert paper["abstract"] == "An abstract."


def test_importing_again_does_not_ask_arxiv_again(client, sign_in, fake_arxiv):
    asha, _ = sign_in("asha@example.com")
    first = client.post(IMPORT, json={"arxiv_id": "1706.03762"}, headers=asha)
    fake_arxiv.requests.clear()
    second = client.post(IMPORT, json={"arxiv_id": "arxiv.org/abs/1706.03762v7"}, headers=asha)
    assert (second.status_code, second.json()) == (200, first.json())
    assert fake_arxiv.requests == []


def test_two_users_share_the_paper_but_not_the_document(client, sign_in, fake_arxiv, db):
    replies = [
        client.post(IMPORT, json={"arxiv_id": "1706.03762"}, headers=sign_in(email)[0]).json()
        for email in ("asha@example.com", "ravi@example.com")
    ]
    assert replies[0]["paper_id"] == replies[1]["paper_id"]
    assert replies[0]["id"] != replies[1]["id"]
    assert db.scalar(select(func.count()).select_from(Paper)) == 1


def test_importing_a_paper_already_uploaded_by_hand_links_it(client, sign_in, fake_arxiv):
    asha, _ = sign_in("asha@example.com")
    uploaded = upload(client, asha, PDF).json()
    imported = client.post(IMPORT, json={"arxiv_id": "1706.03762"}, headers=asha)
    assert imported.status_code == 200
    assert imported.json()["id"] == uploaded["id"]
    assert imported.json()["paper_id"] is not None


@pytest.mark.parametrize(
    "changes, arxiv_id, status",
    [
        ({"entry": ""}, "1706.99999", 404),
        ({}, "1706.03762v8", 404),
        ({"status": 404}, "1706.03762", 404),
        ({"status": 500}, "1706.03762", 503),
        ({"status": 302}, "1706.03762", 503),
        ({"entry": "<entry>broken"}, "1706.03762", 503),
        ({"pdf": b"<html>busy</html>"}, "1706.03762", 422),
    ],
    ids=["no paper", "no version", "no pdf", "error", "redirect", "bad reply", "not a pdf"],
)
def test_problems_at_arxiv_give_clear_errors(client, sign_in, fake_arxiv, changes, arxiv_id, status):
    asha, _ = sign_in("asha@example.com")
    for name, value in changes.items():
        setattr(fake_arxiv, name, value)
    assert client.post(IMPORT, json={"arxiv_id": arxiv_id}, headers=asha).status_code == status
    assert client.get("/api/v1/documents", headers=asha).json()["total"] == 0


def test_import_stops_when_the_file_is_too_large(client, sign_in, fake_arxiv, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    monkeypatch.setattr(arxiv, "MAX_PDF_BYTES", 100)
    assert client.post(IMPORT, json={"arxiv_id": "1706.03762"}, headers=asha).status_code == 503


def test_import_needs_sign_in(client, fake_arxiv):
    assert client.post(IMPORT, json={"arxiv_id": "1706.03762"}).status_code == 401
    assert fake_arxiv.requests == []
