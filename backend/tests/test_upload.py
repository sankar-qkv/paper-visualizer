from io import BytesIO

import pymupdf
import pytest
from botocore.exceptions import EndpointConnectionError
from pypdf import PdfWriter
from sqlalchemy import func, select

from app import main, storage
from app.config import settings
from app.models import Document

DOCUMENTS = "/api/v1/documents"


def make_pdf(width=200, pages=1, password=None, text="Some readable text."):
    with pymupdf.open() as pdf:
        for _ in range(pages):
            pdf.new_page(width=width, height=200).insert_text((10, 50), text)
        lock = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password} if password else {}
        # no_new_id: the same input always gives exactly the same file.
        return pdf.tobytes(no_new_id=True, **lock)


def empty_pdf():
    """A valid PDF with no pages. PyMuPDF refuses to write one, so pypdf does it."""
    buffer = BytesIO()
    PdfWriter().write(buffer)
    return buffer.getvalue()


def upload(client, headers, content, name="attention.pdf", **form):
    return client.post(DOCUMENTS, headers=headers, files={"file": (name, content)}, data=form)


def stored_files():
    listing = storage.s3.list_objects_v2(Bucket=settings.s3_bucket)
    return {item["Key"] for item in listing.get("Contents", [])}


def test_upload_saves_the_file_and_its_details(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    pdf = make_pdf()
    reply = upload(client, asha, pdf)
    assert reply.status_code == 201
    assert reply.json()["title"] == "attention"
    # Tests run the background job straight away, so the file is already parsed here.
    assert reply.json()["status"] == "ready"
    key = db.scalar(select(Document.storage_key))
    assert storage.s3.get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read() == pdf
    assert client.get(DOCUMENTS, headers=asha).json()["total"] == 1


def test_chosen_title_is_used_and_cleaned(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    reply = upload(client, asha, make_pdf(), title="  My\x00 favourite \n paper ")
    assert reply.json()["title"] == "My favourite paper"


@pytest.mark.parametrize(
    "content, message",
    [
        (b"just some text", "not a PDF"),
        (b"", "not a PDF"),
        (b"%PDF-1.7 but nothing else", "damaged"),
        (empty_pdf(), "no pages"),
        (make_pdf(password="secret"), "password"),
    ],
    ids=["text", "empty", "damaged", "no pages", "locked"],
)
def test_bad_files_are_refused_and_not_stored(client, sign_in, content, message):
    asha, _ = sign_in("asha@example.com")
    before = stored_files()
    reply = upload(client, asha, content)
    assert reply.status_code == 422
    assert message in reply.json()["detail"]
    assert stored_files() == before


def test_too_large_file_is_refused(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 500)
    assert upload(client, asha, make_pdf()).status_code == 413


def test_same_file_twice_gives_the_same_document(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    pdf = make_pdf()
    first = upload(client, asha, pdf)
    before = stored_files()
    second = upload(client, asha, pdf, name="copy.pdf")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json()
    assert stored_files() == before


def test_two_users_can_upload_the_same_file_privately(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    ravi, _ = sign_in("ravi@example.com")
    pdf = make_pdf()
    hers, his = upload(client, asha, pdf), upload(client, ravi, pdf)
    assert (hers.status_code, his.status_code) == (201, 201)
    assert client.get(f"{DOCUMENTS}/{hers.json()['id']}", headers=ravi).status_code == 404


def test_upload_needs_sign_in(client):
    assert upload(client, {}, make_pdf()).status_code == 401


def test_storage_failure_saves_no_document(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    def fail(*args):
        raise EndpointConnectionError(endpoint_url="storage")

    monkeypatch.setattr(storage, "save_pdf", fail)
    assert upload(client, asha, make_pdf()).status_code == 503
    assert db.scalar(select(func.count()).select_from(Document)) == 0
