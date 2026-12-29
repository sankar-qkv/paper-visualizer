from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app import jobs, llm, teacher, vectors, worker
from app.models import Document, Explanation, Job
from tests.test_answers import QUOTE, part
from tests.test_conversations import new_paper, reply, sent
from tests.test_upload import DOCUMENTS

FAKE = "large systems are always better"
CONCEPT = "small things matter"  # the best chunk for this is the abstract, so it is passage 1


def lesson(**changes):
    draft = {
        "in_paper": True,
        "idea": part("Small things add up [4].", (1, QUOTE)),
        "know_first": [part("A system is many parts working together.")],
        "steps": [
            {
                "title": "Look closely",
                "parts": [part("The paper says so.", (1, QUOTE)), part("Like bricks in a house.")],
            },
            {"title": "Invented", "parts": [part("The paper proves it.", (1, FAKE), (99, QUOTE))]},
            {"title": "Empty", "parts": []},
        ],
        "formulas": [
            {"latex": "$a+b$", "meaning": "A sum.", "symbols": [{"symbol": "a", "meaning": "one"}],
             "citations": part("", (1, QUOTE))["citations"]}
        ],
        "example": "1 + 1 = 2",
        "common_mistake": "Ignoring them.",
        "questions": [{"question": "Why?", "answer": "They add up."}],
    }
    return reply({**draft, **changes})


@pytest.fixture
def paper(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    return asha, f"{DOCUMENTS}/{new_paper(client, asha)}/explanations"


@pytest.fixture
def waiting(monkeypatch):
    """The worker is busy: jobs are queued but not done."""
    queued = []
    monkeypatch.setattr(worker.explain_concept_job, "delay", queued.append)
    return queued


def explain(client, headers, url, concept=CONCEPT):
    return client.post(url, json={"concept": concept}, headers=headers)


def read(client, headers, response):
    return client.get(f"/api/v1/explanations/{response.json()['id']}", headers=headers)


def test_only_a_real_quote_makes_a_part_come_from_the_paper(client, paper, fake_gemini):
    asha, url = paper
    fake_gemini.reply = lesson()
    started = explain(client, asha, url)
    assert (started.status_code, started.json()["status"]) == (202, "queued")
    assert sent(fake_gemini.requests[0])["concept"] == CONCEPT

    body = read(client, asha, started).json()
    assert body["status"] == "succeeded"
    result = body["result"]
    assert result["idea"] == {"text": "Small things add up.", "source": "paper", "citations": [1]}
    assert result["know_first"][0]["source"] == "background"
    labels = [(step["title"], [p["source"] for p in step["parts"]]) for step in result["steps"]]
    assert labels == [("Look closely", ["paper", "background"]), ("Invented", ["background"])]
    [formula] = result["formulas"]
    assert (formula["latex"], formula["source"], formula["citations"]) == ("a+b", "background", [1])
    [citation] = result["citations"]
    assert (citation["quote"], citation["section"], citation["page_start"]) == (QUOTE, "Abstract", 1)


def test_the_same_concept_is_written_once(client, paper, fake_gemini):
    asha, url = paper
    fake_gemini.reply = lesson()
    first = explain(client, asha, url, "Small-Things")
    again = explain(client, asha, url, "  small things ")
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["result"] is not None
    assert len(fake_gemini.requests) == 1
    # After deleting it, a new one is written.
    assert client.delete(f"/api/v1/explanations/{first.json()['id']}", headers=asha).status_code == 204
    assert explain(client, asha, url, "small things").status_code == 202
    assert len(fake_gemini.requests) == 2
    listed = client.get(url, headers=asha).json()
    assert (listed["total"], listed["items"][0]["concept"]) == (1, "small things")


def test_two_clicks_run_it_once_but_a_lost_job_can_be_restarted(client, paper, waiting, db):
    asha, url = paper
    explain(client, asha, url)
    assert explain(client, asha, url).json()["status"] == "queued"
    assert len(waiting) == 1
    long_ago = func.now() - jobs.LOST_AFTER - timedelta(minutes=1)
    db.execute(update(Job).where(Job.job_type == "explain_concept").values(updated_at=long_ago))
    db.commit()
    assert explain(client, asha, url).status_code == 202
    assert len(waiting) == 2


def test_nobody_can_use_someone_elses_lessons(client, sign_in, paper, fake_gemini):
    asha, url = paper
    ravi, _ = sign_in("ravi@example.com")
    fake_gemini.reply = lesson()
    one = f"/api/v1/explanations/{explain(client, asha, url).json()['id']}"
    for headers, code in ((ravi, 404), ({}, 401)):
        assert explain(client, headers, url).status_code == code
        assert client.get(url, headers=headers).status_code == code
        assert client.get(one, headers=headers).status_code == code
        assert client.delete(one, headers=headers).status_code == code
    assert len(fake_gemini.requests) == 1
    assert client.get(one, headers=asha).status_code == 200


@pytest.mark.parametrize(
    ("answer", "attempts", "reason"),
    [
        (lesson(in_paper=False, steps=[]), 1, teacher.NOT_IN_PAPER),
        (lesson(steps=[{"title": "x", "parts": [part("From memory.", (1, FAKE))]}]), 4, "No usable explanation"),
        (httpx.Response(429), 4, "free limit"),
        (httpx.Response(400), 1, "not available"),
    ],
)
def test_a_failure_is_explained_and_can_be_tried_again(client, paper, fake_gemini, db, answer, attempts, reason):
    asha, url = paper
    fake_gemini.reply = answer
    started = explain(client, asha, url)
    body = read(client, asha, started).json()
    assert (body["status"], body["result"]) == ("failed", None)
    assert reason in body["failure_reason"]
    assert db.scalar(select(Job.attempts).where(Job.job_type == "explain_concept")) == attempts
    fake_gemini.reply = lesson()
    explain(client, asha, url)
    assert read(client, asha, started).json()["status"] == "succeeded"


def test_when_search_is_down_it_is_retried_and_explained(client, paper, fake_gemini, monkeypatch):
    asha, url = paper

    def fail(*args):
        raise vectors.VectorsUnavailable

    monkeypatch.setattr(vectors, "search", fail)
    body = read(client, asha, explain(client, asha, url)).json()
    assert (body["status"], body["failure_reason"]) == ("failed", "Search is not available. Try again later.")
    assert fake_gemini.requests == []


@pytest.mark.parametrize("what", ["paper", "lesson"])
def test_deleting_while_it_is_written_leaves_nothing(client, paper, fake_gemini, db, what):
    asha, url = paper

    def delete_then_answer(request):
        lesson_id = db.scalar(select(Explanation.id))
        db.commit()
        address = url.removesuffix("/explanations") if what == "paper" else f"/api/v1/explanations/{lesson_id}"
        assert client.delete(address, headers=asha).status_code == 204
        return lesson()

    fake_gemini.reply = delete_then_answer
    assert explain(client, asha, url).status_code == 202
    assert db.scalar(select(func.count()).select_from(Explanation)) == 0
    assert db.scalar(select(func.count()).select_from(Job).where(Job.job_type == "explain_concept")) == 0


def test_a_concept_without_words_or_a_paper_that_is_not_ready_is_refused(client, paper, waiting, db):
    asha, url = paper
    assert explain(client, asha, url, "?!").status_code == 422
    db.execute(update(Document).values(status="processing"))
    db.commit()
    assert explain(client, asha, url).status_code == 409
    assert waiting == []


def test_the_form_we_send_matches_the_one_we_read():
    assert set(teacher.FORM["properties"]) == set(teacher.DraftLesson.model_fields)
    assert set(teacher.PART["properties"]) == set(llm.DraftPart.model_fields)
