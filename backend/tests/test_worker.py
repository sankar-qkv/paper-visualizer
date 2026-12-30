from botocore.exceptions import EndpointConnectionError
from sqlalchemy import select

from app import storage, worker
from app.models import Document, Job
from app.pdf_text import ParseError
from tests.test_upload import DOCUMENTS, make_pdf, upload


def the_job(db) -> Job:
    return db.scalar(select(Job))


def test_upload_is_parsed_in_the_background(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    document_id = upload(client, asha, make_pdf(width=111)).json()["id"]
    reply = client.get(f"{DOCUMENTS}/{document_id}", headers=asha).json()
    assert (reply["status"], reply["page_count"], reply["failure_reason"]) == ("ready", 1, None)
    job = the_job(db)
    assert (job.status, job.attempts, str(job.document_id)) == ("succeeded", 1, document_id)
    assert job.completed_at is not None and job.error_message is None


def test_the_same_file_twice_gives_one_job(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    pdf = make_pdf(width=222)
    upload(client, asha, pdf)
    assert upload(client, asha, pdf).status_code == 200
    assert len(db.scalars(select(Job)).all()) == 1


def test_a_broken_pdf_fails_once_with_a_reason(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    monkeypatch.setattr(worker, "parse_pdf", lambda data: (_ for _ in ()).throw(ParseError("No pages found")))
    document_id = upload(client, asha, make_pdf(width=333)).json()["id"]
    reply = client.get(f"{DOCUMENTS}/{document_id}", headers=asha).json()
    assert (reply["status"], reply["failure_reason"]) == ("failed", "No pages found")
    job = the_job(db)
    assert (job.status, job.error_category, job.attempts) == ("failed", "invalid_pdf", 1)


def test_unexpected_errors_are_recorded_safely(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    def bug(data):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(worker, "parse_pdf", bug)
    document_id = upload(client, asha, make_pdf(width=444)).json()["id"]
    reply = client.get(f"{DOCUMENTS}/{document_id}", headers=asha).json()
    assert reply["status"] == "failed"
    assert "secret" not in reply["failure_reason"]
    assert the_job(db).error_category == "internal"


def test_storage_problems_are_retried_then_given_up(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    def storage_down(key):
        raise EndpointConnectionError(endpoint_url="storage")

    monkeypatch.setattr(storage, "open_file", storage_down)
    document_id = upload(client, asha, make_pdf(width=555)).json()["id"]
    job = the_job(db)
    assert (job.status, job.error_category) == ("failed", "storage_unavailable")
    assert job.attempts == worker.MAX_RETRIES + 1
    assert client.get(f"{DOCUMENTS}/{document_id}", headers=asha).json()["status"] == "failed"



def test_redis_being_down_leaves_the_job_queued(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    def redis_down(*args, **kwargs):
        raise ConnectionError("no redis")

    monkeypatch.setattr(worker.parse_pdf_job, "delay", redis_down)
    reply = upload(client, asha, make_pdf(width=666))
    assert reply.status_code == 201
    job = the_job(db)
    assert (job.status, job.attempts) == ("queued", 0)
    document = db.get(Document, job.document_id)
    assert document.status == "uploaded"


def test_a_repeated_message_changes_nothing(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    upload(client, asha, make_pdf(width=777))
    job = the_job(db)
    worker.parse_pdf_job(str(job.id))
    db.expire_all()
    assert (the_job(db).status, the_job(db).attempts) == ("succeeded", 1)


def test_a_missing_job_is_ignored(client):
    import uuid

    worker.parse_pdf_job(str(uuid.uuid4()))
