"""How a job is claimed, kept alive and started again. The caretaker uses this to find lost jobs."""

import logging
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Document, Job

logger = logging.getLogger(__name__)

UNFINISHED = ("queued", "running")
SIGN_EVERY = 30  # seconds between two signs of life
GONE_AFTER = timedelta(minutes=2)  # no sign for this long: the worker was stopped, or the message was lost


@dataclass(frozen=True)
class Claim:
    """Proof that this worker has the job. Every claim has another time, so an old claim is easy to notice."""

    job_id: uuid.UUID
    started_at: datetime


def claim_job(db: Session, job_id: str) -> tuple[Claim, Job, Document] | None:
    """Take a job, so that no other worker does it too. None means: leave it alone."""
    document = lock_document(db, uuid.UUID(job_id))
    if document is None:
        return None  # deleted
    job = db.get(Job, uuid.UUID(job_id), populate_existing=True)
    # Always the clock of the database. The clocks of two computers are never exactly the same.
    now = db.scalar(select(func.clock_timestamp()))
    is_free = job.status == "queued" or (job.status == "running" and job.updated_at < now - GONE_AFTER)
    if not is_free:
        return None  # done, or another worker has it: a repeated message changes nothing
    job.status, job.started_at, job.updated_at = "running", now, now
    job.attempts += 1
    return Claim(job.id, now), job, document


def lock_claimed(db: Session, claim: Claim) -> tuple[Job, Document] | None:
    """Lock the job to change it. None if it was deleted, or if another worker has it by now."""
    document = lock_document(db, claim.job_id)
    if document is None:
        return None
    job = db.get(Job, claim.job_id, populate_existing=True)
    return (job, document) if job.status in UNFINISHED and job.started_at == claim.started_at else None


def lock_document(db: Session, job_id: uuid.UUID) -> Document | None:
    """Everybody locks the document before changing its job, so nobody waits for each other forever."""
    return db.scalar(
        select(Document)
        .join(Job, Job.document_id == Document.id)
        .where(Job.id == job_id)
        .with_for_update(of=Document)
        .execution_options(populate_existing=True)
    )


@contextmanager
def signs_of_life(claim: Claim, longest: float) -> Iterator[None]:
    """While the slow work runs, tell the database every 30 seconds that this worker is still here.

    After the longest allowed time it stops, because then the work is probably stuck.
    Do not change the job inside: this waits for its own thread at the end.
    """
    finished = threading.Event()
    end = time.monotonic() + longest

    def give_signs() -> None:
        while not finished.wait(SIGN_EVERY) and time.monotonic() < end:
            try:
                give_sign(claim)
            except SQLAlchemyError:
                logger.warning("Job %s could not give a sign of life", claim.job_id)

    thread = threading.Thread(target=give_signs, daemon=True)
    thread.start()
    try:
        yield
    finally:
        finished.set()
        thread.join()


def give_sign(claim: Claim) -> None:
    with SessionLocal() as db:
        # "running" again if the caretaker gave the job up too early, for example after this computer slept.
        db.execute(
            update(Job)
            .where(Job.id == claim.job_id, Job.started_at == claim.started_at, Job.status.in_(UNFINISHED))
            .values(status="running", updated_at=func.clock_timestamp())
        )
        db.commit()


def on_its_way(job: Job) -> bool:
    """If it gets lost, the caretaker sends it again. So nobody has to start it a second time."""
    return job.status in UNFINISHED


def reset(job: Job) -> None:
    """Make a job ready to run from the start."""
    job.status, job.attempts = "queued", 0
    job.error_category = job.error_message = job.completed_at = None
    job.updated_at = func.now()
