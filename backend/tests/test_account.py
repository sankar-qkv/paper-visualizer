"""The account page: the password protects it, and deleting an account leaves nothing behind."""

import threading

from sqlalchemy import func, select

from app import storage, vectors, worker
from app.leftovers import clean_up
from app.models import Base, Counter, Document, Job, Leftover, User
from app.pdf_text import parse_pdf
from tests.conftest import PASSWORD
from tests.test_auth import ME
from tests.test_explanations import explain, lesson
from tests.test_services_off import search_off, storage_off, vectors_of
from tests.test_upload import DOCUMENTS, make_pdf, stored_files, upload

ACCOUNT = "/api/v1/account"
NEW = "a completely new password"


def login(client, password=PASSWORD, email="asha@example.com"):
    reply = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {reply.json().get('access_token')}"}, reply.status_code


def change(client, headers, old=PASSWORD, new=NEW):
    data = {"current_password": old, "new_password": new}
    return client.post(f"{ACCOUNT}/password", json=data, headers=headers).status_code


def delete(client, headers, password=PASSWORD):
    return client.post(f"{ACCOUNT}/delete", json={"password": password}, headers=headers).status_code


def test_changing_the_password_signs_out_all_other_devices(client, sign_in):
    laptop, _ = sign_in("asha@example.com")
    phone, _ = login(client)
    ravi, _ = sign_in("ravi@example.com")
    assert change(client, laptop, old="not the password") == 403
    assert change(client, laptop, new="too short") == 422
    assert client.get(ME, headers=phone).status_code == 200  # nothing changed so far
    assert change(client, laptop) == 204
    assert [client.get(ME, headers=who).status_code for who in (laptop, phone, ravi)] == [200, 401, 200]
    assert (login(client)[1], login(client, NEW)[1]) == (401, 200)


def test_sign_out_everywhere(client, sign_in):
    laptop, _ = sign_in("asha@example.com")
    phone, _ = login(client)
    ravi, _ = sign_in("ravi@example.com")
    assert client.post(f"{ACCOUNT}/sign-out-everywhere", headers=laptop).status_code == 204
    assert [client.get(ME, headers=who).status_code for who in (laptop, phone, ravi)] == [401, 401, 200]


def test_the_account_page_cannot_be_used_to_guess_the_password(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    tries = [change(client, asha, old="wrong") for _ in range(5)] + [delete(client, asha, "wrong") for _ in range(5)]
    assert tries == [403] * 10
    assert (change(client, asha), delete(client, asha), login(client)[1]) == (429, 429, 429)
    assert client.get(ME, headers=asha).status_code == 200


def test_signed_out_visitors_can_do_nothing(client):
    paths = {"password": {"current_password": PASSWORD, "new_password": NEW}, "delete": {"password": PASSWORD}}
    paths["sign-out-everywhere"] = {}
    assert {client.post(f"{ACCOUNT}/{path}", json=data).status_code for path, data in paths.items()} == {401}


def fill(client, headers, fake_gemini, width):
    """An account with a paper, a chat and a lesson."""
    paper = upload(client, headers, make_pdf(width=width)).json()["id"]
    client.post("/api/v1/conversations", json={"document_id": paper}, headers=headers)
    fake_gemini.reply = lesson()
    explain(client, headers, f"{DOCUMENTS}/{paper}/explanations")
    return paper


def rows(db):
    db.expire_all()
    return {t.name: db.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables}


def test_deleting_an_account_leaves_nothing_behind(client, sign_in, db, fake_gemini, monkeypatch):
    files = stored_files()
    ravi, _ = sign_in("ravi@example.com")
    kept = fill(client, ravi, fake_gemini, 401)
    only_ravi, only_ravis_files = rows(db), stored_files()
    asha, _ = sign_in("asha@example.com")
    gone = fill(client, asha, fake_gemini, 402)
    assert rows(db)["explanations"] == 2 and len(stored_files() - only_ravis_files) == 1

    # Even while storage and search are off.
    with monkeypatch.context() as off:
        off.setattr(storage, "delete_file", storage_off)
        off.setattr(vectors, "delete_vectors", search_off)
        assert delete(client, asha) == 204
        assert client.get(ME, headers=asha).status_code == 401 and login(client)[1] == 401
        assert rows(db)["leftovers"] == 2
    clean_up()
    now = rows(db)
    now["counters"] -= 1  # the sign-in just above
    assert now == only_ravi
    assert stored_files() == only_ravis_files and len(only_ravis_files - files) == 1
    assert (vectors_of(gone), vectors_of(kept)) == (0, 1)
    assert client.get(f"{DOCUMENTS}/{kept}/file", headers=ravi).status_code == 200
    # The email is free again, and the new account is empty.
    again, _ = sign_in("asha@example.com")
    assert client.get(DOCUMENTS, headers=again).json()["total"] == 0


def test_deleting_while_a_paper_is_read(client, sign_in, db, monkeypatch):
    asha, _ = sign_in("asha@example.com")

    before = stored_files()
    with monkeypatch.context() as later:
        later.setattr(worker.parse_pdf_job, "delay", lambda job_id: None)
        paper = upload(client, asha, make_pdf(width=403)).json()["id"]
    job_id = str(db.scalar(select(Job.id)))
    db.rollback()

    def delete_meanwhile(data):
        assert delete(client, asha) == 204
        return parse_pdf(data)

    monkeypatch.setattr(worker, "read_pdf", delete_meanwhile)
    worker.parse_pdf_job(job_id)
    clean_up()
    assert db.scalar(select(func.count()).select_from(User)) == 0
    assert db.scalar(select(func.count()).select_from(Leftover)) == 0
    assert vectors_of(paper) == 0 and stored_files() == before


def test_deleting_while_a_worker_saves_waits_and_misses_nothing(client, sign_in, db, monkeypatch):
    """The worker has the paper locked and has just written vectors. The account must wait for it, not overtake it."""
    asha, _ = sign_in("asha@example.com")
    real, deleting, codes = vectors.replace_vectors, [], []

    def save(owner_id, document_id, ids, numbers):
        thread = threading.Thread(target=lambda: codes.append(delete(client, asha)))
        thread.start()
        deleting.append((thread, document_id))
        thread.join(1)
        assert thread.is_alive()
        real(owner_id, document_id, ids, numbers)

    monkeypatch.setattr(vectors, "replace_vectors", save)
    before = stored_files()
    upload(client, asha, make_pdf(width=404))
    thread, document_id = deleting[0]
    thread.join(20)
    clean_up()
    assert codes == [204]
    assert vectors_of(document_id) == 0 and stored_files() == before
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(Counter).where(Counter.name.not_in(["new_accounts"]))) == 0
