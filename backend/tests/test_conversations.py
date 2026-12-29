import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from sqlalchemy import func, select

from app.models import Conversation, Message
from tests.test_answers import QUOTE, gemini, part
from tests.test_pdf_text import make_paper
from tests.test_upload import DOCUMENTS, upload

CHATS = "/api/v1/conversations"
FULL = "Why do small things matter for large systems?"


def sent(request):
    """The data we gave Gemini in one request."""
    return json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])


def reply(data):
    content = {"parts": [{"text": json.dumps(data)}]}
    return httpx.Response(200, json={"candidates": [{"content": content, "finishReason": "STOP"}]})


def rewrite_or_answer(request):
    if "chat" in sent(request):
        return reply({"question": FULL})
    return gemini(part("They do matter.", (1, QUOTE)))


@pytest.fixture
def smart_gemini(fake_gemini):
    """Rewrites every follow-up to FULL, and answers every question with a real quote."""
    fake_gemini.reply = rewrite_or_answer
    return fake_gemini


def new_paper(client, headers):
    return upload(client, headers, make_paper().tobytes()).json()["id"]


def new_chat(client, headers, document_id):
    response = client.post(CHATS, json={"document_id": document_id}, headers=headers)
    assert response.status_code == 201
    return f"{CHATS}/{response.json()['id']}"


def say(client, headers, chat, question="do small things matter?"):
    return client.post(f"{chat}/messages", json={"question": question}, headers=headers)


@pytest.fixture
def chat(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    paper = new_paper(client, asha)
    return asha, paper, new_chat(client, asha, paper)


def test_a_follow_up_is_searched_as_a_full_question(client, chat, smart_gemini):
    asha, _, url = chat
    first = say(client, asha, url)
    assert first.status_code == 201
    assert first.json()["question"]["searched_for"] is None
    assert len(smart_gemini.requests) == 1  # nothing to rewrite yet

    second = say(client, asha, url, "why is that?").json()
    assert (second["question"]["content"], second["question"]["searched_for"]) == ("why is that?", FULL)
    rewrite, answer = map(sent, smart_gemini.requests[1:])
    assert [message["text"] for message in rewrite["chat"]] == ["do small things matter?", "They do matter. [1]"]
    # The answer is written from the paper only. The chat is not in the request.
    assert answer.keys() == {"passages", "question"}
    assert answer["question"] == FULL

    saved = client.get(url, headers=asha).json()
    assert [(m["position"], m["role"]) for m in saved["messages"]] == [
        (0, "user"), (1, "assistant"), (2, "user"), (3, "assistant")
    ]
    assert saved["title"] == "do small things matter?"
    [citation] = saved["messages"][3]["citations"]
    assert (citation["quote"], citation["page_start"]) == (QUOTE, 1)


def test_only_the_last_messages_are_sent(client, chat, smart_gemini):
    asha, _, url = chat
    for number in range(5):
        say(client, asha, url, f"question {number}")
    chats = [sent(request)["chat"] for request in smart_gemini.requests if "chat" in sent(request)]
    assert [m["text"] for m in chats[-1] if m["role"] == "user"] == ["question 1", "question 2", "question 3"]


def test_nobody_can_use_someone_elses_chat_or_paper(client, sign_in, chat, smart_gemini):
    asha, paper, url = chat
    ravi, _ = sign_in("ravi@example.com")
    say(client, asha, url)
    calls = len(smart_gemini.requests)
    assert client.get(url, headers=ravi).status_code == 404
    assert client.delete(url, headers=ravi).status_code == 404
    assert say(client, ravi, url).status_code == 404
    assert client.post(CHATS, json={"document_id": paper}, headers=ravi).status_code == 404
    assert client.get(CHATS, headers=ravi).json() == {"items": [], "total": 0}
    assert client.get(CHATS, params={"document_id": paper}, headers=ravi).json()["total"] == 0
    for response in (client.get(url), client.get(CHATS), client.delete(url), say(client, {}, url)):
        assert response.status_code == 401
    assert len(smart_gemini.requests) == calls
    assert client.get(url, headers=asha).json()["total_messages"] == 2


def test_when_gemini_fails_nothing_is_saved(client, chat, fake_gemini):
    asha, _, url = chat
    fake_gemini.reply = httpx.Response(503)
    assert say(client, asha, url).status_code == 503
    fake_gemini.reply = gemini(part("They do matter.", (1, QUOTE)))
    say(client, asha, url)
    # This reply is no good as a rewritten question, so the follow-up fails.
    assert say(client, asha, url, "why?").status_code == 503
    body = client.get(url, headers=asha).json()
    assert [m["content"] for m in body["messages"]] == ["do small things matter?", "They do matter. [1]"]


def test_questions_sent_at_once_stay_in_pairs(client, chat, smart_gemini):
    asha, _, url = chat
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda n: say(client, asha, url, f"question {n}"), range(4)))
    assert [r.status_code for r in replies] == [201] * 4
    messages = client.get(url, headers=asha).json()["messages"]
    assert [m["position"] for m in messages] == list(range(8))
    assert [m["role"] for m in messages] == ["user", "assistant"] * 4


def test_the_chat_used_last_comes_first(client, chat, smart_gemini):
    asha, paper, older = chat
    newer = new_chat(client, asha, paper)
    say(client, asha, older)
    ids = [item["id"] for item in client.get(CHATS, params={"document_id": paper}, headers=asha).json()["items"]]
    assert ids == [older.split("/")[-1], newer.split("/")[-1]]


def test_deleting_a_chat_or_its_paper_deletes_the_messages(client, chat, smart_gemini, db):
    asha, paper, url = chat
    other = new_chat(client, asha, paper)
    say(client, asha, url)
    say(client, asha, other)
    assert client.delete(url, headers=asha).status_code == 204
    assert client.get(url, headers=asha).status_code == 404
    assert db.scalar(select(func.count()).select_from(Message)) == 2
    db.commit()
    assert client.delete(f"{DOCUMENTS}/{paper}", headers=asha).status_code == 204
    assert db.scalar(select(func.count()).select_from(Message)) == 0
    assert db.scalar(select(func.count()).select_from(Conversation)) == 0


def test_a_chat_deleted_while_answering_is_not_brought_back(client, chat, smart_gemini, db):
    asha, _, url = chat

    def delete_then_answer(request):
        assert client.delete(url, headers=asha).status_code == 204
        return rewrite_or_answer(request)

    smart_gemini.reply = delete_then_answer
    assert say(client, asha, url).status_code == 404
    assert db.scalar(select(func.count()).select_from(Message)) == 0
