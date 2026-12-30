"""Does the waiting jobs without a worker. Only used online, where no program runs all the time.

After a change, our website calls this address and keeps the connection open while the work is done. Vercel calls
it once a day too, for anything that was left over. PostgreSQL knows what is waiting, so nothing gets lost.
"""

import logging
import secrets
import time
import uuid
from collections.abc import Callable
from typing import Annotated

from celery import Task
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app import worker
from app.auth import bearer, find_user, unauthorized
from app.config import settings
from app.database import SessionLocal, get_db
from app.jobs import GONE_AFTER, lock_document
from app.leftovers import clean_up
from app.limits import remove_old_counts
from app.models import Job

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/work", tags=["work"], include_in_schema=False)

# No animations: they need Docker, which does not exist online. app.demo makes them on the owner's PC.
TASKS: dict[str, Task] = {
    "parse_pdf": worker.parse_pdf_job,
    "analyze_paper": worker.analyze_paper_job,
    "explain_concept": worker.explain_concept_job,
}
START_UNTIL = 150  # seconds. Vercel stops us after 300, so nothing new begins after half of it.
FIRST_WAIT = 20  # seconds before the second try, then 40, then 80


def may_work(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Vercel's daily call has the secret. Our website sends the token of the person who changed something."""
    if credentials is None:
        raise unauthorized("Not signed in")
    secret = settings.cron_secret.get_secret_value() if settings.cron_secret else ""
    if not (secret and secrets.compare_digest(credentials.credentials.encode(), secret.encode())):
        find_user(credentials.credentials, db)
    db.commit()  # hold no database connection while the work is done


# GET for Vercel's daily call, POST for our website.
@router.api_route("", methods=["GET", "POST"], dependencies=[Depends(may_work)])
def work():
    if not settings.online:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    done = do_waiting_jobs(TASKS)
    clean_up()
    with SessionLocal() as db:
        remove_old_counts(db)
    return {"done": done}


def do_waiting_jobs(tasks: dict[str, Task], start_until: float = START_UNTIL, sleep: Callable = time.sleep) -> int:
    """One job after the other, the oldest first. A job that must wait for its next try is waited for."""
    begin, done = time.monotonic(), 0
    while (left := start_until - (time.monotonic() - begin)) > 0:
        with SessionLocal() as db:
            found = _next_job(db, tasks)
        if found is None or found[1] > left:
            break
        job_id, wait = found
        if wait > 0:
            sleep(wait)
            continue  # look again, because somebody else may have done it
        if _give_up(job_id):
            continue
        _run(tasks, job_id)
        done += 1
    return done


def _next_job(db: Session, tasks: dict[str, Task]) -> tuple[uuid.UUID, float] | None:
    """The job that can start first, and in how many seconds."""
    now = func.clock_timestamp()
    pause = case((Job.attempts == 0, 0), else_=FIRST_WAIT * func.power(2, Job.attempts - 1))
    queued = Job.status == "queued"
    lost = and_(Job.status == "running", Job.updated_at < now - GONE_AFTER)
    wait = case((queued, pause - func.extract("epoch", now - Job.updated_at)), else_=0)
    row = db.execute(
        select(Job.id, func.greatest(wait, 0).label("wait"))
        .where(Job.job_type.in_(tasks), or_(queued, lost))
        .order_by("wait", Job.created_at)
        .limit(1)
    ).one_or_none()
    return (row.id, float(row.wait)) if row else None


def _give_up(job_id: uuid.UUID) -> bool:
    """A job that was started often enough and still never ended would come back forever."""
    with SessionLocal() as db:
        document = lock_document(db, job_id)
        job = db.get(Job, job_id, populate_existing=True) if document else None
        if job is None or job.status not in ("queued", "running") or job.attempts <= worker.MAX_RETRIES:
            return False
        logger.error("Job %s was started %s times and never ended", job_id, job.attempts)
        job.status, job.completed_at, job.error_category = "failed", func.now(), "worker_stopped"
        job.error_message = "This took too long, again and again. You may try again later."
        if job.job_type == "parse_pdf":
            document.status, document.failure_reason = "failed", job.error_message
        db.commit()
        return True


def _run(tasks: dict[str, Task], job_id: uuid.UUID) -> None:
    """Run the same function that a worker runs, right here."""
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        task, tries = tasks[job.job_type], job.attempts
    task.push_request(retries=tries, called_directly=True)
    try:
        task.run(str(job_id))
    except Exception as error:
        # It wants to be tried again, and has already written that down. We come back to it after its pause.
        logger.warning("Job %s waits for another try: %s", job_id, type(error).__name__)
    finally:
        task.pop_request()
