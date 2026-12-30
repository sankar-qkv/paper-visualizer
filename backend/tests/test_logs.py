import logging

import pytest

from app.logs import logger
from tests.conftest import PASSWORD
from tests.test_upload import DOCUMENTS, make_pdf, upload


@pytest.fixture
def lines(caplog, monkeypatch):
    monkeypatch.setattr(logger, "disabled", False)  # the migrations, which only tests run in here, switch it off
    logger.addHandler(caplog.handler)
    caplog.set_level(logging.INFO, logger="papermotion")
    yield lambda: [r.getMessage() for r in caplog.records if r.name == "papermotion"]
    logger.removeHandler(caplog.handler)


def test_requests_and_jobs_are_logged_without_private_things(client, sign_in, lines):
    asha, _ = sign_in("asha@example.com")
    reply = upload(client, asha, make_pdf(text="a secret discovery"), name="secret plan.pdf")
    paper = reply.json()["id"]
    client.post(f"{DOCUMENTS}/{paper}/ask", json={"question": "What is the secret?"}, headers=asha)
    client.get("/api/v1/secret-address")
    text = "\n".join(lines())
    assert f"request={reply.headers['X-Request-ID']} POST /api/v1/documents status=201 ms=" in text
    assert "type=parse_pdf status=succeeded attempt=1 seconds=" in text
    assert "POST /api/v1/documents/{document_id}/ask status=503" in text
    assert "GET unknown status=404" in text
    for private in ("secret", "asha", PASSWORD, asha["Authorization"].split()[1]):
        assert private not in text
