from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app import analyses, jobs, llm, worker
from app.models import Analysis, Chunk, Document, Job
from tests.test_answers import QUOTE, part
from tests.test_conversations import new_paper, reply, sent
from tests.test_upload import DOCUMENTS

ABSTRACT = 2  # passage 1 is the title and authors
LISTS = ("summary", "problem", "main_ideas", "method", "results", "limitations")


def concept(name, *citations, idea="A dot grows."):
    return {**part("", *citations), "name": name, "explanation": f"About {name}.", "animation_idea": idea}


def analysis(**lists):
    return reply({**{name: [] for name in LISTS}, "concepts": [], **lists})


GOOD = {
    "summary": [part("Small things matter [3].", (ABSTRACT, QUOTE))],
    "concepts": [concept("Scale", (ABSTRACT, QUOTE)), concept("Words", (ABSTRACT, QUOTE), idea=" ")],
}


@pytest.fixture
def paper(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    return asha, f"{DOCUMENTS}/{new_paper(client, asha)}/analysis"


@pytest.fixture
def waiting(monkeypatch):
    """The worker is busy: jobs are queued but not done."""
    queued = []
    monkeypatch.setattr(worker.analyze_paper_job, "delay", queued.append)
    return queued


def test_the_whole_paper_is_read_and_the_result_is_saved(client, paper, fake_gemini, db):
    asha, url = paper
    assert client.get(url, headers=asha).json()["status"] == "not_started"
    assert fake_gemini.requests == []  # adding a paper never sends it to Google by itself

    fake_gemini.reply = analysis(**GOOD)
    assert client.post(url, headers=asha).status_code == 202
    [request] = fake_gemini.requests
    texts = [passage["text"] for passage in sent(request)["passages"]]
    chunks = db.scalars(select(Chunk).order_by(Chunk.position)).all()
    assert len(texts) == len(chunks) > 1
    assert all(chunk.text in text for chunk, text in zip(chunks, texts))

    body = client.get(url, headers=asha).json()
    assert body["status"] == "succeeded"
    result = body["result"]
    assert result["summary"] == [{"text": "Small things matter.", "citations": [1]}]
    assert [(c["name"], c["animation_idea"]) for c in result["concepts"]] == [("Scale", "A dot grows."), ("Words", None)]
    [citation] = result["citations"]
    assert (citation["quote"], citation["section"], citation["page_start"]) == (QUOTE, "Abstract", 1)
    assert len(fake_gemini.requests) == 1  # reading it again asks nobody


def test_points_and_concepts_without_a_real_quote_are_removed(client, paper, fake_gemini):
    asha, url = paper
    fake = "large systems are always better"
    fake_gemini.reply = analysis(
        summary=[*GOOD["summary"], part("Invented.", (1, fake)), part("No quote.")],
        results=[part("It is 99% better.", (99, QUOTE))],
        concepts=[concept("Invented", (1, fake)), concept("Real", (ABSTRACT, QUOTE))],
    )
    client.post(url, headers=asha)
    result = client.get(url, headers=asha).json()["result"]
    assert [point["text"] for point in result["summary"]] == ["Small things matter."]
    assert result["results"] == []
    assert [c["name"] for c in result["concepts"]] == ["Real"]


def test_nobody_can_see_or_start_someone_elses_analysis(client, sign_in, paper, fake_gemini):
    asha, url = paper
    ravi, _ = sign_in("ravi@example.com")
    for method in (client.get, client.post):
        assert method(url, headers=ravi).status_code == 404
        assert method(url).status_code == 401
    assert fake_gemini.requests == []


def test_asking_twice_runs_it_once_but_a_lost_job_can_be_restarted(client, paper, waiting, db):
    asha, url = paper
    assert client.post(url, headers=asha).json()["status"] == "queued"
    assert client.post(url, headers=asha).json()["status"] == "queued"
    assert len(waiting) == 1
    long_ago = func.now() - jobs.LOST_AFTER - timedelta(minutes=1)
    db.execute(update(Job).where(Job.job_type == "analyze_paper").values(updated_at=long_ago))
    db.commit()
    client.post(url, headers=asha)
    assert len(waiting) == 2
    assert db.scalar(select(func.count()).select_from(Job).where(Job.job_type == "analyze_paper")) == 1


@pytest.mark.parametrize(
    ("answer", "attempts"),
    [
        (httpx.Response(429), worker.MAX_RETRIES + 1),  # may pass
        (analysis(summary=[part("Invented.", (1, "large systems are always better"))]), worker.MAX_RETRIES + 1),
        (httpx.Response(400), 1),  # a wrong key stays wrong
    ],
)
def test_a_failure_is_explained_and_the_last_good_result_stays(client, paper, fake_gemini, db, answer, attempts):
    asha, url = paper
    fake_gemini.reply = analysis(**GOOD)
    client.post(url, headers=asha)
    fake_gemini.reply = answer
    client.post(url, headers=asha)
    body = client.get(url, headers=asha).json()
    assert body["status"] == "failed"
    assert "ry again" in body["failure_reason"]
    assert body["result"]["summary"][0]["text"] == "Small things matter."
    assert db.scalar(select(Job.attempts).where(Job.job_type == "analyze_paper")) == attempts
    assert db.scalar(select(Document.status)) == "ready"  # the paper can still be searched
    fake_gemini.reply = analysis(**GOOD)
    client.post(url, headers=asha)
    assert client.get(url, headers=asha).json()["status"] == "succeeded"


def test_deleting_a_paper_deletes_its_analysis_even_while_it_runs(client, paper, fake_gemini, db):
    asha, url = paper
    document = url.removesuffix("/analysis")

    def delete_then_answer(request):
        assert client.delete(document, headers=asha).status_code == 204
        return analysis(**GOOD)

    fake_gemini.reply = analysis(**GOOD)
    client.post(url, headers=asha)
    assert db.scalar(select(func.count()).select_from(Analysis)) == 1
    db.commit()
    fake_gemini.reply = delete_then_answer
    client.post(url, headers=asha)
    assert client.get(url, headers=asha).status_code == 404
    assert db.scalar(select(func.count()).select_from(Analysis)) == 0
    assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_a_paper_that_is_too_long_or_not_ready_is_refused(client, paper, waiting, monkeypatch, db):
    asha, url = paper
    monkeypatch.setattr(analyses, "MAX_TOKENS", 10)
    assert client.post(url, headers=asha).status_code == 422
    db.execute(update(Document).values(status="processing"))
    db.commit()
    assert client.post(url, headers=asha).status_code == 409
    assert waiting == []


def test_the_form_we_send_matches_the_one_we_read():
    from app.analyst import FORM, DraftAnalysis

    assert set(FORM["properties"]) == set(DraftAnalysis.model_fields)
    assert set(llm.FORM["properties"]) == set(llm.Draft.model_fields)
