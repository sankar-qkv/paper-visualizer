"""Finds jobs that got lost and sends them again, works off the delete list and removes old counts.

It runs inside every worker, once a minute.

A job gets lost when its worker is stopped in the middle, or when Redis was down or lost the message.
PostgreSQL always knows about the job, so nothing is really gone.
"""

import logging
import threading
import time
import uuid

from celery import Celery
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.jobs import GONE_AFTER, UNFINISHED
from app.leftovers import clean_up
from app.limits import remove_old_counts
from app.models import Document, Job

logger = logging.getLogger(__name__)

CHECK_EVERY = 60  # seconds
MAX_STOPS = 3  # a job that stops its worker this often is not sent again
STOPPED = "worker_stopped_"  # and then how often


def start(app: Celery) -> None:
    def watch() -> None:
        while True:
            # One after the other, so deleting files does not need Redis.
            for work in (clean_up, _forget_old_counts, lambda: check(app)):
                try:
                    work()
                except Exception as error:  # for example a service that is off. The next round tries again.
                    logger.warning("The caretaker could not do its work: %s", type(error).__name__)
            time.sleep(CHECK_EVERY)

    threading.Thread(target=watch, daemon=True, name="caretaker").start()


def _forget_old_counts() -> None:
    with SessionLocal() as db:
        remove_old_counts(db)


def check(app: Celery) -> None:
    # Asked first, so no database lock is held while Redis does not answer.
    waiting = messages_waiting(app)
    with SessionLocal() as db:
        lost = db.scalars(select(Job.id).where(*_no_sign_of_life())).all()
        db.commit()
        for job_id in lost:
            _take_care(db, app, job_id, waiting)


def messages_waiting(app: Celery) -> dict[str, int]:
    """How many messages every queue has."""
    names = {app.conf.task_default_queue, *(route["queue"] for route in app.conf.task_routes.values())}
    with app.connection_for_write() as connection:
        connection.ensure_connection(max_retries=1)
        with connection.channel() as channel:
            return {name: channel.queue_declare(queue=name).message_count for name in names}


def _no_sign_of_life():
    return Job.status.in_(UNFINISHED), Job.updated_at < func.clock_timestamp() - GONE_AFTER


def _take_care(db: Session, app: Celery, job_id: uuid.UUID, waiting: dict[str, int]) -> None:
    # skip_locked: if somebody is changing this job right now, it is not lost.
    row = db.execute(
        select(Job, Document)
        .join(Document, Job.document_id == Document.id)
        .where(Job.id == job_id, *_no_sign_of_life())
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        db.rollback()
        return
    job, document = row
    reads_paper = job.job_type == "parse_pdf"  # only this job decides if the paper is ready

    if job.status == "running":
        stops = _stops(job) + 1
        if stops >= MAX_STOPS:
            logger.error("Job %s stopped its worker %s times. It is not sent again.", job_id, stops)
            job.status, job.completed_at = "failed", func.now()
            job.error_category = "worker_stopped"
            job.error_message = f"The worker stopped {stops} times while doing this. You may try again."
            if reads_paper:
                document.status, document.failure_reason = "failed", job.error_message
            db.commit()
            return
        job.status, job.error_category = "queued", f"{STOPPED}{stops}"
        if reads_paper:
            document.status = "uploaded"
    elif waiting[_queue_of(app, job)] > 0:
        # Its message may simply be in line. Sending more would only make the line longer.
        db.rollback()
        return

    # If this fails, nothing is saved and the next round tries again.
    app.send_task(job.job_type, args=[str(job_id)])
    job.updated_at = func.clock_timestamp()
    db.commit()
    logger.warning("Job %s (%s) was lost and is sent again", job_id, job.job_type)


def _stops(job: Job) -> int:
    category = job.error_category or ""
    return int(category.removeprefix(STOPPED)) if category.startswith(STOPPED) else 0


def _queue_of(app: Celery, job: Job) -> str:
    return app.conf.task_routes.get(job.job_type, {}).get("queue", app.conf.task_default_queue)
