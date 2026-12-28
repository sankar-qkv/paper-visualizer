from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select

from app import worker
from app.chunking import MAX_TOKENS, make_chunks
from app.models import Chunk, Document, Job
from app.pdf_text import ParseError, Passage, parse_pdf
from tests.test_pdf_text import make_paper
from tests.test_upload import DOCUMENTS, make_pdf, upload

SENTENCE = "This sentence is here to fill the page with words. "


def test_chunks_never_mix_sections_and_remember_their_pages():
    chunks = make_chunks(
        [
            Passage("1 Introduction", 1, "First."),
            Passage("1 Introduction", 2, "Second."),
            Passage("2 Method", 2, "Third."),
        ]
    )
    assert [(c.section, c.page_start, c.page_end, c.text) for c in chunks] == [
        ("1 Introduction", 1, 2, "First.\n\nSecond."),
        ("2 Method", 2, 2, "Third."),
    ]


def test_a_paragraph_cut_by_a_page_break_is_joined():
    chunks = make_chunks([Passage(None, 1, "The model learns"), Passage(None, 2, "from examples.")])
    assert [c.text for c in chunks] == ["The model learns from examples."]


@pytest.mark.parametrize(
    "text",
    [SENTENCE * 200, "word " * 3000, "x" * 9000, "0.5 " * 900, "\u6df1" * 900],
    ids=["sentences", "no stops", "no spaces", "numbers", "chinese"],
)
def test_long_text_is_split_without_losing_any(text):
    chunks = make_chunks([Passage(None, 1, text)])
    assert len(chunks) > 1
    assert max(c.token_count for c in chunks) <= MAX_TOKENS
    assert "".join("".join(c.text.split()) for c in chunks) == "".join(text.split())


def test_long_text_is_cut_between_sentences():
    assert all(c.text.endswith(".") for c in make_chunks([Passage(None, 1, SENTENCE * 200)]))


def test_characters_the_database_cannot_store_are_removed():
    assert make_chunks([Passage(None, 1, "a\x00b\ud800c")])[0].text == "abc"
    assert make_chunks([Passage(None, 1, "\x00")]) == []


def test_bold_table_cells_are_not_headings_in_a_numbered_paper():
    doc = make_paper(pages=1)
    page = doc.new_page(width=612, height=792)
    for y, text, font in [
        (100, "2 Method", "hebo"),
        (200, "3 Results", "hebo"),
        (300, "Our Model", "hebo"),
        (400, "Text after the table.", "helv"),
    ]:
        page.insert_text((72, y), text, fontsize=9 if text == "Our Model" else 11, fontname=font)
    paper = parse_pdf(doc.tobytes())
    assert [s.title for s in paper.sections] == ["Abstract", "1 Introduction", "2 Method", "3 Results"]
    assert paper.passages[-1].section == "3 Results"


@pytest.fixture
def paper(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    return asha, f"{DOCUMENTS}/{upload(client, asha, make_paper().tobytes()).json()['id']}"


def test_owner_sees_chunks_in_order(client, sign_in, paper):
    asha, url = paper
    found = client.get(f"{url}/chunks", headers=asha).json()
    assert [c["position"] for c in found["items"]] == list(range(found["total"]))
    assert {"Abstract", "1 Introduction", "2 Method"} <= {c["section"] for c in found["items"]}
    page = client.get(f"{url}/chunks?limit=1&offset=1", headers=asha).json()
    assert (page["items"], page["total"]) == (found["items"][1:2], found["total"])

    ravi, _ = sign_in("ravi@example.com")
    assert client.get(f"{url}/chunks", headers=ravi).status_code == 404
    assert client.post(f"{url}/process", headers=ravi).status_code == 404
    assert client.get(f"{url}/chunks").status_code == 401


def test_reading_again_replaces_the_chunks(client, paper, db):
    asha, url = paper
    before = client.get(f"{url}/chunks", headers=asha).json()
    assert client.post(f"{url}/process", headers=asha).status_code == 202
    after = client.get(f"{url}/chunks", headers=asha).json()
    assert [c["text"] for c in after["items"]] == [c["text"] for c in before["items"]]
    assert db.scalar(select(func.count()).select_from(Job)) == 1


def test_a_failed_paper_can_be_read_again(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    def broken(data):
        raise ParseError("No")

    with monkeypatch.context() as patch:
        patch.setattr(worker, "parse_pdf", broken)
        url = f"{DOCUMENTS}/{upload(client, asha, make_pdf()).json()['id']}"
        assert client.get(url, headers=asha).json()["status"] == "failed"
    client.post(f"{url}/process", headers=asha)
    reply = client.get(url, headers=asha).json()
    assert (reply["status"], reply["failure_reason"]) == ("ready", None)


def test_papers_from_before_background_work_can_be_read(client, paper, db):
    asha, url = paper
    db.execute(delete(Job))
    db.commit()
    assert client.post(f"{url}/process", headers=asha).status_code == 202
    assert client.get(url, headers=asha).json()["status"] == "ready"


def test_a_running_job_is_left_alone_unless_it_is_stuck(client, paper, db):
    asha, url = paper
    job = db.scalar(select(Job))
    job.status, job.started_at = "running", datetime.now(timezone.utc)
    db.commit()
    assert client.post(f"{url}/process", headers=asha).status_code == 409
    job.started_at -= timedelta(hours=1)
    db.commit()
    assert client.post(f"{url}/process", headers=asha).status_code == 202


def test_a_scan_without_text_fails_with_a_reason(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    url = f"{DOCUMENTS}/{upload(client, asha, make_pdf(text='')).json()['id']}"
    assert "scan" in client.get(url, headers=asha).json()["failure_reason"]


def test_deleting_a_paper_while_it_is_read_is_harmless(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    def delete_then_parse(data):
        db.execute(delete(Document))
        db.commit()
        return parse_pdf(data)

    with monkeypatch.context() as patch:
        patch.setattr(worker.parse_pdf_job, "delay", lambda job_id: None)
        upload(client, asha, make_pdf())
    monkeypatch.setattr(worker, "parse_pdf", delete_then_parse)
    worker.parse_pdf_job(str(db.scalar(select(Job.id))))
    assert db.scalar(select(func.count()).select_from(Chunk)) == 0
