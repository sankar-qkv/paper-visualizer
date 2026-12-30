"""The app as it runs online: no workers, no Redis, no Qdrant, and a demo.

It needs a PostgreSQL with pgvector, so it runs only with ONLINE=true. tests/run_online.py prepares all of that.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text, update

from app import demo, limits, vectors, worker
from app.config import settings
from app.database import engine
from app.models import Counter, Document, Job, Leftover, User, Video
from app.work import TASKS, do_waiting_jobs
from tests.conftest import PASSWORD
from tests.test_conversations import new_paper, reply
from tests.test_explanations import lesson
from tests.test_upload import DOCUMENTS, make_pdf, upload
from tests.test_videos import studio  # noqa: F401

pytestmark = pytest.mark.skipif(not settings.online, reason="run tests/run_online.py")

WORK = "/api/v1/work"
DEMO = "demo@example.com"


def ready_paper(client, headers):
    paper = new_paper(client, headers)
    do_waiting_jobs(TASKS)
    return paper


@pytest.fixture
def asha(client, sign_in):
    return sign_in("asha@example.com")[0]


def test_nothing_happens_until_the_work_address_is_called(client, asha):
    url = f"{DOCUMENTS}/{upload(client, asha, make_pdf(text='Purple elephants dance.')).json()['id']}"
    assert client.get(url, headers=asha).json()["status"] == "uploaded"
    assert client.post(WORK, headers=asha).json() == {"done": 1}
    assert client.get(url, headers=asha).json()["status"] == "ready"
    found = client.post(f"{url}/search", json={"question": "purple elephants"}, headers=asha).json()
    assert "Purple elephants" in found[0]["text"]
    assert client.post(WORK, headers=asha).json() == {"done": 0}


def test_only_known_people_and_vercel_may_start_the_work(client, monkeypatch):
    assert client.get(WORK).status_code == 401
    wrong = {"Authorization": "Bearer "}
    assert client.get(WORK, headers=wrong).status_code == 401  # no secret is set, and an empty one is no key
    monkeypatch.setattr(settings, "cron_secret", SecretStr("daily"))
    assert client.get(WORK, headers={"Authorization": "Bearer other"}).status_code == 401
    assert client.get(WORK, headers={"Authorization": "Bearer daily"}).status_code == 200


def test_a_busy_gemini_is_tried_again_after_a_pause(client, asha, fake_gemini, db):
    paper = ready_paper(client, asha)
    answers = [httpx.Response(503), httpx.Response(503), lesson()]
    fake_gemini.reply = lambda request: answers.pop(0) if len(answers) > 1 else answers[0]
    client.post(f"{DOCUMENTS}/{paper}/explanations", json={"concept": "small things matter"}, headers=asha)

    pauses = []

    def sleep(seconds):
        pauses.append(round(seconds))
        db.execute(update(Job).values(updated_at=Job.updated_at - timedelta(seconds=seconds)))
        db.commit()

    do_waiting_jobs(TASKS, sleep=sleep)
    job = db.scalar(select(Job).where(Job.job_type == "explain_concept"))
    assert job.status == "succeeded" and job.attempts >= 2
    assert pauses[0] == 20


def test_a_job_that_was_cut_off_is_done_again_but_not_forever(client, asha, db):
    document_id = upload(client, asha, make_pdf(width=300)).json()["id"]
    long_ago = datetime.now(UTC) - timedelta(minutes=5)

    def cut_off(attempts):
        db.execute(update(Job).values(status="running", attempts=attempts, updated_at=long_ago))
        db.commit()

    cut_off(1)
    assert client.post(WORK, headers=asha).json() == {"done": 1}
    cut_off(worker.MAX_RETRIES + 1)
    assert client.post(WORK, headers=asha).json() == {"done": 0}
    document = db.get(Document, uuid.UUID(document_id), populate_existing=True)
    assert document.status == "failed" and "too long" in document.failure_reason


def test_vectors_stay_with_their_owner_and_paper():
    owner, paper, ids = uuid.uuid4(), uuid.uuid4(), [uuid.uuid4() for _ in range(3)]
    one, two = [1.0] + [0.0] * 383, [0.0, 1.0] + [0.0] * 382
    vectors.replace_vectors(owner, paper, ids, [one, two, two])
    best = vectors.search(owner, paper, one, 2)
    assert best[0] == (ids[0], pytest.approx(1)) and len(best) == 2
    assert vectors.search(uuid.uuid4(), paper, one, 5) == [] == vectors.search(owner, uuid.uuid4(), one, 5)
    vectors.replace_vectors(owner, paper, ids[:1], [two])  # read again, and shorter
    assert vectors.search(owner, paper, two, 5) == [(ids[0], pytest.approx(1))]
    vectors.delete_vectors(paper)
    assert vectors.search(owner, paper, two, 5) == []


def test_deleting_a_paper_leaves_nothing(client, asha, db):
    paper = ready_paper(client, asha)
    with engine.connect() as connection:
        count = text("SELECT count(*) FROM chunk_vectors WHERE document_id = :id")
        assert connection.scalar(count, {"id": paper}) > 0
        client.delete(f"{DOCUMENTS}/{paper}", headers=asha)
        assert connection.scalar(count, {"id": paper}) == 0
    assert db.scalars(select(Leftover)).all() == []


def test_the_tables_show_nothing_to_supabases_own_address(client, asha):
    """Supabase lets everybody read as a role like this one. Without our lock it would see all emails."""
    with engine.begin() as connection:
        connection.execute(text("DROP ROLE IF EXISTS visitor"))
        connection.execute(text("CREATE ROLE visitor"))
        connection.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO visitor"))
        tables = connection.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).all()
        assert connection.scalar(text("SELECT count(*) FROM users")) == 1
        connection.execute(text("SET LOCAL ROLE visitor"))
        assert len(tables) > 12
        for table in tables:
            assert connection.scalar(text(f'SELECT count(*) FROM "{table}"')) == 0, table
        connection.execute(text("RESET ROLE"))
        connection.execute(text("DROP OWNED BY visitor"))
        connection.execute(text("DROP ROLE visitor"))


def test_all_people_together_have_a_limit(client, sign_in, monkeypatch, db):
    monkeypatch.setitem(limits.EVERYBODY, "papers", 1)
    assert upload(client, sign_in("asha@example.com")[0], make_pdf(width=301)).status_code == 201
    refused = upload(client, sign_in("ben@example.com")[0], make_pdf(width=302))
    assert refused.status_code == 429 and "All visitors together" in refused.json()["detail"]


def test_new_videos_are_refused_and_the_addresses_are_hidden(client, asha):
    paper = new_paper(client, asha)
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404
    assert client.get("/ready").json() == {"status": "ready", "services": {"database": "ok", "storage": "ok"}}
    me = client.get("/api/v1/auth/me", headers=asha).json()
    assert (me["is_demo"], me["can_make_videos"]) == (False, False)
    made = client.post(f"/api/v1/explanations/{paper}/animation", headers=asha)
    assert made.status_code == 403


@pytest.fixture
def visitor(client, db, monkeypatch):
    """Somebody who pressed "Try the demo". It has one paper, which its owner prepared."""
    monkeypatch.setattr(settings, "demo_email", DEMO)
    user = demo.demo_user(db)
    token = client.post("/api/v1/auth/demo").json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user


def test_there_is_no_demo_unless_the_owner_made_one(client, monkeypatch):
    assert client.post("/api/v1/auth/demo").status_code == 404
    monkeypatch.setattr(settings, "demo_email", DEMO)
    assert client.post("/api/v1/auth/demo").status_code == 404


def test_the_demo_can_change_nothing(client, visitor, monkeypatch):
    headers, _ = visitor
    assert client.get("/api/v1/auth/me", headers=headers).json()["is_demo"] is True
    # Every address of the app, also those that are added later.
    checked = 0
    for path, methods in client.app.openapi()["paths"].items():
        for method in methods:
            if method == "get" or path.startswith("/api/v1/auth") or path.endswith(("/ask", "/search")):
                continue
            url = re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
            assert client.request(method.upper(), url, headers=headers).status_code == 403, (method, path)
            checked += 1
    assert checked >= 12


def test_the_demo_can_ask_without_saving(client, visitor, db, monkeypatch, fake_gemini):
    headers, user = visitor
    monkeypatch.setattr(settings, "demo_email", None)  # its owner may add a paper
    paper = ready_paper(client, headers)
    monkeypatch.setattr(settings, "demo_email", DEMO)
    fake_gemini.reply = reply({"parts": [], "insufficient_evidence": True})
    monkeypatch.setitem(limits.DAILY, "questions", 1)
    monkeypatch.setattr(limits, "DEMO_QUESTIONS", 2)
    ask = lambda: client.post(f"{DOCUMENTS}/{paper}/ask", json={"question": "What is it?"}, headers=headers).status_code  # noqa: E731
    assert [ask(), ask(), ask()] == [200, 200, 429]
    assert db.scalar(select(Counter.count).where(Counter.name == "questions:everybody")) == 2


def test_the_owner_fills_the_demo(client, db, monkeypatch, studio):  # noqa: F811
    monkeypatch.setattr(settings, "demo_email", DEMO)

    def fake_import(data, user, db, response):
        monkeypatch.setattr(settings, "demo_email", None)
        token = client.post("/api/v1/auth/login", json={"email": DEMO, "password": PASSWORD}).json()
        document = new_paper(client, {"Authorization": f"Bearer {token['access_token']}"})
        monkeypatch.setattr(settings, "demo_email", DEMO)
        return db.get(Document, uuid.UUID(document))

    client.post("/api/v1/auth/register", json={"email": DEMO, "password": PASSWORD})
    monkeypatch.setattr(demo, "import_from_arxiv", fake_import)
    monkeypatch.setattr(worker, "analyse", lambda chunks: worker.AnalysisResult.model_construct(
        summary=[], problem=[], main_ideas=[], method=[], results=[], limitations=[], concepts=[], citations=[]))
    assert demo.fill("2401.01234", ["small things matter"]) == []
    video = db.scalar(select(Video))
    assert video.status == "succeeded"
    assert db.scalar(select(User.email)) == DEMO
