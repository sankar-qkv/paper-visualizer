"""Background work. The API saves a job; a worker process does the slow part."""

import logging
import uuid
from datetime import datetime, timezone

from botocore.exceptions import BotoCoreError, ClientError
from celery import Celery, Task

from app import storage
from app.config import settings
from app.database import SessionLocal
from app.models import Document, Job
from app.pdf_text import ParseError, parse_pdf

logger = logging.getLogger(__name__)

MAX_RETRIES = 3  # only for storage problems that may pass; a broken PDF is never retried

celery_app = Celery("papermotion", broker=settings.redis_url)
celery_app.conf.update(
    task_default_queue="ingestion",
    task_acks_late=True,  # the message is removed only after the work finishes
    worker_prefetch_multiplier=1,  # one job at a time per worker, so one long job cannot block the rest
    task_time_limit=300,  # hard stop after 5 minutes
)


def queue_parse(job_id: uuid.UUID) -> None:
    """Send the message after the job is saved. If Redis is down, the job just stays queued."""
    try:
        parse_pdf_job.delay(str(job_id))
    except Exception:
        logger.exception("Could not send job %s to the queue. It stays queued.", job_id)


@celery_app.task(bind=True, name="parse_pdf", max_retries=MAX_RETRIES)
def parse_pdf_job(self: Task, job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status == "succeeded":
            return  # gone, or already done: a repeated message changes nothing
        document = db.get(Document, job.document_id)

        job.status = "running"
        job.attempts += 1
        job.started_at = _now()
        document.status = "processing"
        db.commit()

        try:
            data = _read_file(document.storage_key)
        except (BotoCoreError, ClientError) as error:
            if self.request.retries < MAX_RETRIES:
                job.status = "queued"
                document.status = "uploaded"
                db.commit()
                # Wait a little longer each time: 2, 4, then 8 seconds.
                raise self.retry(exc=error, countdown=2 ** (self.request.retries + 1)) from None
            _mark_failed(db, job, document, "storage_unavailable", "File storage is not available. Try again later.")
            return

        try:
            parsed = parse_pdf(data)
        except ParseError as error:
            _mark_failed(db, job, document, "invalid_pdf", str(error))
            return
        except Exception:
            logger.exception("Unexpected error while parsing document %s", document.id)
            _mark_failed(db, job, document, "internal", "Something went wrong while reading this PDF.")
            return

        document.status = "ready"
        document.page_count = parsed.page_count
        document.failure_reason = None
        job.status = "succeeded"
        job.error_category = None
        job.error_message = None
        job.completed_at = _now()
        db.commit()


def _read_file(key: str) -> bytes:
    body, _ = storage.open_pdf(key)
    with body:
        return body.read()


def _mark_failed(db, job: Job, document: Document, category: str, message: str) -> None:
    job.status = "failed"
    job.error_category = category
    job.error_message = message
    job.completed_at = _now()
    document.status = "failed"
    document.failure_reason = message
    db.commit()


def _now() -> datetime:
    return datetime.now(timezone.utc)
