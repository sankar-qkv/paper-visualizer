"""Jobs that lose their worker or their message are sent again, and are still done only once."""

import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from botocore.exceptions import EndpointConnectionError
from sqlalchemy import func, select, update

from app import caretaker, jobs, storage, worker
from app.jobs import GONE_AFTER
from app.models import Chunk, Document, Job
from tests.test_upload import DOCUMENTS, make_pdf, upload


@pytest.fixture
def job(client, sign_in, db, monkeypatch):
    """One paper that is waiting to be read. Its message was never delivered."""
    monkeypatch.setattr(worker.parse_pdf_job, "delay", lambda job_id: None)
    asha, _ = sign_in("asha@example.com")
    upload(client, asha, make_pdf())
    return db.scalar(select(Job))


@pytest.fixture
def queue(monkeypatch):
    """Redis, without Redis: what was sent, and how many messages are in line."""
    queue = SimpleNamespace(sent=[], waiting=0, conf=worker.celery_app.conf)
    queue.send_task = lambda name, args: queue.sent.append((name, *args))
    monkeypatch.setattr(caretaker, "messages_waiting", lambda app: {"ingestion": queue.waiting, "rendering": 0})
    return queue


def silent(db, job, status="running"):
    """No sign of life for a while."""
    long_ago = func.now() - GONE_AFTER - timedelta(seconds=5)
    db.execute(update(Job).where(Job.id == job.id).values(status=status, updated_at=long_ago))
    db.commit()


def state(db):
    db.expire_all()
    return db.scalar(select(Job.status)), db.scalar(select(Document.status))


def test_a_job_whose_worker_stopped_is_done_by_the_next_one(db, job, queue):
    silent(db, job)
    caretaker.check(queue)
    assert queue.sent == [("parse_pdf", str(job.id))]
    assert state(db) == ("queued", "uploaded")
    worker.parse_pdf_job(str(job.id))
    assert state(db) == ("succeeded", "ready")
    assert db.scalar(select(Job.error_category)) is None


def test_a_lost_message_is_sent_again_but_only_once(db, job, queue):
    silent(db, job, "queued")
    caretaker.check(queue)
    caretaker.check(queue)
    assert len(queue.sent) == 1


def test_working_and_waiting_jobs_are_left_alone(db, job, queue):
    caretaker.check(queue)  # queued a moment ago
    assert jobs.claim_job(db, str(job.id))
    db.commit()
    caretaker.check(queue)  # running, with a fresh sign of life
    silent(db, job, "queued")
    queue.waiting = 4
    caretaker.check(queue)  # in line behind other jobs
    assert queue.sent == []


def test_a_job_is_not_forgotten_while_redis_is_down(db, job, queue, monkeypatch):
    silent(db, job)
    with monkeypatch.context() as down:
        down.setattr(queue, "send_task", lambda name, args: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            caretaker.check(queue)
    assert state(db)[0] == "running"
    caretaker.check(queue)
    assert len(queue.sent) == 1


def test_a_job_that_always_stops_its_worker_is_given_up(client, sign_in, db, job, queue, monkeypatch):
    silent(db, job)
    caretaker.check(queue)
    # A service that is busy in between is not a stop, and does not reset the count.
    with monkeypatch.context() as down:
        down.setattr(storage, "open_file", lambda key: (_ for _ in ()).throw(EndpointConnectionError(endpoint_url="x")))
        down.setattr(worker, "MAX_RETRIES", 1)
        down.setattr(worker.parse_pdf_job, "retry", lambda **_: RuntimeError("later"))
        with pytest.raises(RuntimeError):
            worker.parse_pdf_job(str(job.id))
    for _ in range(2):
        silent(db, job)
        caretaker.check(queue)
    assert state(db) == ("failed", "failed")
    assert len(queue.sent) == 2
    assert "stopped 3 times" in db.scalar(select(Document.failure_reason))


def test_two_messages_do_not_start_two_workers(db, job, monkeypatch):
    read = []
    real = worker.read_pdf

    def parse(data):
        read.append(1)
        if len(read) == 1:
            worker.parse_pdf_job(str(job.id))  # the same message arrives while we are working
        return real(data)

    monkeypatch.setattr(worker, "read_pdf", parse)
    worker.parse_pdf_job(str(job.id))
    assert (len(read), state(db)) == (1, ("succeeded", "ready"))


def test_a_worker_that_lost_its_job_changes_nothing(db, job, monkeypatch):
    real = worker.read_pdf

    def slept(data):
        silent(db, job)
        assert jobs.claim_job(db, str(job.id))  # another worker has it now
        db.commit()
        return real(data)

    monkeypatch.setattr(worker, "read_pdf", slept)
    worker.parse_pdf_job(str(job.id))
    assert state(db) == ("running", "processing")
    assert db.scalar(select(func.count()).select_from(Chunk)) == 0


def test_work_that_only_seemed_lost_still_counts(db, job, queue, monkeypatch):
    real = worker.read_pdf

    def slept(data):
        silent(db, job)
        caretaker.check(queue)  # sends it again, but nobody has claimed it yet
        return real(data)

    monkeypatch.setattr(worker, "read_pdf", slept)
    worker.parse_pdf_job(str(job.id))
    assert (len(queue.sent), state(db)) == (1, ("succeeded", "ready"))
    worker.parse_pdf_job(str(job.id))  # the message that was sent again
    assert db.scalar(select(Job.attempts)) == 1


def test_a_worker_gives_signs_of_life_until_its_time_is_up(db, job, monkeypatch):
    monkeypatch.setattr(jobs, "SIGN_EVERY", 0.05)

    def signs(longest):
        claim, *_ = jobs.claim_job(db, str(job.id))
        db.commit()
        with jobs.signs_of_life(claim, longest):
            silent_since = func.now() - timedelta(hours=1)
            db.execute(update(Job).values(updated_at=silent_since))
            db.commit()
            time.sleep(0.5)
        db.expire_all()
        age = db.scalar(select(func.clock_timestamp() - Job.updated_at))
        db.execute(update(Job).values(status="queued"))
        db.commit()
        return age < timedelta(minutes=1)

    assert signs(longest=60)
    assert not signs(longest=0)  # stuck for too long
