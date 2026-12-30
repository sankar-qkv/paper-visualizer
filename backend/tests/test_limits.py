"""Limits: how often someone may try a password, and how much one person may use in a day."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app import limits
from app.models import Counter, Document, Job
from tests.conftest import PASSWORD
from tests.test_upload import DOCUMENTS, make_pdf, stored_files, upload

LOGIN = "/api/v1/auth/login"


def login(client, email="asha@example.com", password="wrong password"):
    return client.post(LOGIN, json={"email": email, "password": password})


def time_passes(db, time):
    db.execute(update(Counter).values(started_at=Counter.started_at - time))
    db.commit()


def used(db, user_id, what):
    db.expire_all()
    return db.scalar(select(Counter.count).where(Counter.name == f"{what}:{user_id}")) or 0


def test_guessing_a_password_is_stopped(client, sign_in, db):
    sign_in("asha@example.com")
    sign_in("ben@example.com")
    for email in ("asha@example.com", "nobody@example.com"):  # the same for both, so it says nothing about accounts
        assert [login(client, email).status_code for _ in range(11)] == [401] * 10 + [429]
    # Now even the right password must wait. Otherwise guessing would simply go on.
    refused = login(client, password=PASSWORD)
    assert refused.status_code == 429 and "Try again in 15 minutes" in refused.json()["detail"]
    assert 0 < int(refused.headers["Retry-After"]) <= 900
    assert login(client, "ben@example.com", PASSWORD).status_code == 200
    time_passes(db, timedelta(minutes=15))
    assert login(client, password=PASSWORD).status_code == 200


def test_the_right_password_starts_the_count_again(client, sign_in):
    sign_in("asha@example.com")
    for _ in range(2):
        assert {login(client).status_code for _ in range(9)} == {401}
        assert login(client, password=PASSWORD).status_code == 200


def test_guesses_at_the_same_moment_are_all_counted(client, sign_in):
    sign_in("asha@example.com")
    with ThreadPoolExecutor(8) as together:
        codes = list(together.map(lambda _: login(client).status_code, range(30)))
    assert (codes.count(401), codes.count(429)) == (10, 20)


def test_new_accounts_are_limited(client, db, monkeypatch):
    monkeypatch.setattr(limits, "NEW_ACCOUNTS", 2)

    def register(name):
        data = {"email": f"{name}@example.com", "password": PASSWORD}
        return client.post("/api/v1/auth/register", json=data).status_code

    assert [register(n) for n in ("a", "a", "b", "c")] == [201, 409, 201, 429]  # a refused email does not count
    time_passes(db, timedelta(hours=1))
    assert register("c") == 201


def test_papers_per_day(client, sign_in, db, monkeypatch):
    monkeypatch.setitem(limits.DAILY, "papers", 2)
    asha, asha_id = sign_in("asha@example.com")
    ben, _ = sign_in("ben@example.com")
    first = make_pdf(width=101)
    paper = upload(client, asha, first).json()["id"]
    assert upload(client, asha, first).status_code == 200  # the same file again is no new work
    assert upload(client, asha, make_pdf(width=102)).status_code == 201
    files = stored_files()
    refused = upload(client, asha, make_pdf(width=103))
    assert refused.status_code == 429
    assert refused.json()["detail"] == "You have reached today's limit of 2 papers. Try again in 24 hours"
    assert stored_files() == files
    # The other ways to make the same work are closed too.
    assert client.post(f"{DOCUMENTS}/{paper}/process", headers=asha).status_code == 429
    assert client.post("/api/v1/papers/arxiv", json={"arxiv_id": "1706.03762"}, headers=asha).status_code == 429
    assert client.delete(f"{DOCUMENTS}/{paper}", headers=asha).status_code == 204  # deleting gives nothing back
    assert upload(client, asha, make_pdf(width=103)).status_code == 429
    assert upload(client, ben, first).status_code == 201
    time_passes(db, timedelta(days=1))
    assert upload(client, asha, make_pdf(width=103)).status_code == 201


def test_uploads_at_the_same_moment_cannot_pass_the_limit(client, sign_in, db, monkeypatch):
    monkeypatch.setitem(limits.DAILY, "papers", 3)
    asha, _ = sign_in("asha@example.com")
    before = stored_files()
    with ThreadPoolExecutor(6) as together:
        codes = list(together.map(lambda n: upload(client, asha, make_pdf(width=200 + n)).status_code, range(10)))
    assert (codes.count(201), codes.count(429)) == (3, 7)
    assert db.scalar(select(func.count()).select_from(Document)) == 3
    assert len(stored_files() - before) == 3  # refused files do not stay behind


@pytest.mark.parametrize("way", ["ask", "chat"])
def test_questions_per_day(client, sign_in, db, fake_gemini, monkeypatch, way):
    monkeypatch.setitem(limits.DAILY, "questions", 1)
    asha, asha_id = sign_in("asha@example.com")
    paper = upload(client, asha, make_pdf()).json()["id"]
    chat = client.post("/api/v1/conversations", json={"document_id": paper}, headers=asha).json()["id"]
    url = f"{DOCUMENTS}/{paper}/ask" if way == "ask" else f"/api/v1/conversations/{chat}/messages"

    def ask():
        return client.post(url, json={"question": "What is this about?"}, headers=asha).status_code

    # No answer, no charge.
    assert ask() == 503 and used(db, asha_id, "questions") == 0
    text = '{"sentences": [], "insufficient_evidence": true, "answer": "No", "citations": [], "parts": []}'
    fake_gemini.reply = httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]})
    assert ask() in (200, 201) and used(db, asha_id, "questions") == 1
    sent = len(fake_gemini.requests)
    assert ask() == 429 and len(fake_gemini.requests) == sent


def test_overviews_lessons_and_animations_per_day(client, sign_in, db, monkeypatch):
    for what in ("overviews", "lessons", "animations"):
        monkeypatch.setitem(limits.DAILY, what, 1)
    asha, asha_id = sign_in("asha@example.com")
    one, two = (upload(client, asha, make_pdf(width=w)).json()["id"] for w in (301, 302))

    def start(path, **data):
        return client.post(path, headers=asha, json=data or None).status_code

    assert [start(f"{DOCUMENTS}/{paper}/analysis") for paper in (one, two)] == [202, 429]
    assert [start(f"{DOCUMENTS}/{one}/explanations", concept=name) for name in ("softmax", "attention")] == [202, 429]
    assert db.scalar(select(func.count()).select_from(Job).where(Job.job_type != "parse_pdf")) == 2
    assert used(db, asha_id, "animations") == 0


def test_old_counts_are_removed(client, sign_in, db):
    login(client, "nobody@example.com")
    limits.remove_old_counts(db)
    assert db.scalar(select(func.count()).select_from(Counter)) == 1
    time_passes(db, timedelta(days=1, minutes=1))
    limits.remove_old_counts(db)
    assert db.scalar(select(func.count()).select_from(Counter)) == 0
