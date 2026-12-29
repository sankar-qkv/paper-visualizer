"""Background work. The API saves a job; a worker process does the slow part."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone

from botocore.exceptions import BotoCoreError, ClientError
from celery import Celery, Task
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import embeddings, llm, storage, vectors
from app.analyst import analyse
from app.chunking import ChunkText, make_chunks
from app.config import settings
from app.database import SessionLocal
from app.models import Analysis, Chunk, Document, Explanation, Job
from app.pdf_text import ParseError, parse_pdf
from app.schemas import AnalysisResult, ChunkResponse, Lesson
from app.search import search_paper
from app.teacher import explain

logger = logging.getLogger(__name__)

LESSON_CHUNKS = 10  # how many chunks the LLM reads to explain one concept
MAX_RETRIES = 3  # only for problems that may pass; a broken PDF is never retried

# Services that may be down for a moment, and what the owner is told if they stay down.
TEMPORARY = {
    BotoCoreError: ("storage_unavailable", "File storage is not available. Try again later."),
    ClientError: ("storage_unavailable", "File storage is not available. Try again later."),
    embeddings.EmbeddingUnavailable: ("search_unavailable", "Search is not available. Try again later."),
    vectors.VectorsUnavailable: ("search_unavailable", "Search is not available. Try again later."),
}

celery_app = Celery("papermotion", broker=settings.redis_url)
celery_app.conf.update(
    task_default_queue="ingestion",
    task_acks_late=True,  # the message is removed only after the work finishes
    worker_prefetch_multiplier=1,  # one job at a time per worker, so one long job cannot block the rest
    task_time_limit=300,  # hard stop after 5 minutes
)


def queue_parse(job_id: uuid.UUID) -> None:
    _queue(parse_pdf_job, job_id)


def queue_analysis(job_id: uuid.UUID) -> None:
    _queue(analyze_paper_job, job_id)


def queue_explanation(job_id: uuid.UUID) -> None:
    _queue(explain_concept_job, job_id)


def _queue(task: Task, job_id: uuid.UUID) -> None:
    """Send the message after the job is saved. If Redis is down, the job just stays queued."""
    try:
        task.delay(str(job_id))
    except Exception:
        logger.exception("Could not send job %s to the queue. It stays queued.", job_id)


@celery_app.task(bind=True, name="parse_pdf", max_retries=MAX_RETRIES)
def parse_pdf_job(self: Task, job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status == "succeeded":
            return  # gone, or already done: a repeated message changes nothing
        document = db.get(Document, job.document_id)
        key = document.storage_key

        job.status = "running"
        job.attempts += 1
        job.started_at = _now()
        document.status = "processing"
        db.commit()

        try:
            # The slow part. No database connection is held here.
            parsed = parse_pdf(_read_file(key))
            chunks = make_chunks(parsed.passages)
            if not chunks:
                raise ParseError("This PDF has no readable text. It may be a scan")
            # The section title is part of the meaning, so it is included.
            numbers = embeddings.embed_passages([f"{chunk.section or ''}\n{chunk.text}".strip() for chunk in chunks])
            _save(db, job_id, chunks, numbers, parsed.page_count)
        except tuple(TEMPORARY) as error:
            db.rollback()
            if self.request.retries < MAX_RETRIES:
                _finish(db, job_id, "queued", "uploaded")
                # Wait a little longer each time: 2, 4, then 8 seconds.
                raise self.retry(exc=error, countdown=2 ** (self.request.retries + 1)) from None
            reason = next(reason for kind, reason in TEMPORARY.items() if isinstance(error, kind))
            _finish(db, job_id, "failed", "failed", reason)
        except ParseError as error:
            _finish(db, job_id, "failed", "failed", ("invalid_pdf", str(error)))
        except Exception:
            logger.exception("Unexpected error in job %s", job_id)
            db.rollback()
            _finish(db, job_id, "failed", "failed", ("internal", "Something went wrong while reading this PDF."))


@celery_app.task(bind=True, name="analyze_paper", max_retries=MAX_RETRIES)
def analyze_paper_job(self: Task, job_id: str) -> None:
    def work(db: Session, document: Document) -> AnalysisResult:
        rows = db.scalars(select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.position))
        chunks = [ChunkResponse.model_validate(row) for row in rows]
        db.commit()  # no database connection is held while the LLM reads the paper
        return analyse(chunks)

    def save(db: Session, job: Job, result: AnalysisResult) -> None:
        analysis = db.scalar(select(Analysis).where(Analysis.document_id == job.document_id))
        if analysis is None:
            analysis = Analysis(document_id=job.document_id)
            db.add(analysis)
        analysis.result = result.model_dump(mode="json")
        analysis.updated_at = _now()

    _run_llm_job(self, job_id, work, save)


@celery_app.task(bind=True, name="explain_concept", max_retries=MAX_RETRIES)
def explain_concept_job(self: Task, job_id: str) -> None:
    this_one = select(Explanation).where(Explanation.job_id == uuid.UUID(job_id))

    def work(db: Session, document: Document) -> Lesson:
        concept = db.scalar(this_one).concept
        hits = search_paper(db, document.owner_id, document.id, concept, LESSON_CHUNKS)
        return explain(concept, [hit.chunk for hit in hits])

    def save(db: Session, job: Job, result: Lesson) -> None:
        db.scalar(this_one).result = result.model_dump(mode="json")

    _run_llm_job(self, job_id, work, save)


def _run_llm_job(
    task: Task,
    job_id: str,
    work: Callable[[Session, Document], BaseModel],
    save: Callable[[Session, Job, BaseModel], None],
) -> None:
    """Do the slow work, then save it. The document itself stays "ready", whatever happens here."""
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None or job.status == "succeeded":
            return  # gone, or already done: a repeated message changes nothing
        document = db.get(Document, job.document_id)
        job.status = "running"
        job.attempts += 1
        job.started_at = _now()
        db.commit()

        try:
            result = work(db, document)
            _finish_llm_job(db, job_id, "succeeded", save=lambda job: save(db, job, result))
        except (llm.LlmUnavailable, embeddings.EmbeddingUnavailable, vectors.VectorsUnavailable) as error:
            db.rollback()
            from_llm = isinstance(error, llm.LlmUnavailable)
            if (not from_llm or error.temporary) and task.request.retries < MAX_RETRIES:
                _finish_llm_job(db, job_id, "queued")
                # The free limit is counted per minute, so wait longer than for our own services: 20, 40, 80 seconds.
                raise task.retry(exc=error, countdown=20 * 2**task.request.retries) from None
            reason = ("llm_unavailable", str(error)) if from_llm else TEMPORARY[type(error)]
            _finish_llm_job(db, job_id, "failed", reason)
        except Exception:
            logger.exception("Unexpected error in job %s", job_id)
            db.rollback()
            _finish_llm_job(db, job_id, "failed", ("internal", "Something went wrong. Try again later."))


def _finish_llm_job(
    db: Session,
    job_id: str,
    status: str,
    error: tuple[str, str] | None = None,
    save: Callable[[Job], None] | None = None,
) -> None:
    if (locked := _lock(db, job_id)) is None:
        db.rollback()
        return
    job = locked[0]
    if save:
        save(job)
    job.status = status
    job.error_category, job.error_message = error or (None, None)
    job.completed_at = None if status == "queued" else _now()
    db.commit()


def _lock(db: Session, job_id: str) -> tuple[Job, Document] | None:
    """Lock the document, so two workers with the same job save one after the other."""
    document = db.scalar(
        select(Document)
        .join(Job, Job.document_id == Document.id)
        .where(Job.id == uuid.UUID(job_id))
        .with_for_update(of=Document)
        .execution_options(populate_existing=True)
    )
    if document is None:
        return None  # the owner deleted it while we were working
    job = db.get(Job, uuid.UUID(job_id), populate_existing=True)
    return None if job.status == "succeeded" else (job, document)


def _save(db: Session, job_id: str, chunks: list[ChunkText], numbers: list[list[float]], page_count: int) -> None:
    """Replace the old chunks. If Qdrant fails, PostgreSQL is not changed either."""
    if (locked := _lock(db, job_id)) is None:
        return
    document = locked[1]
    # Position 5 of a document always gets the same id, so saving twice cannot make duplicates.
    ids = [uuid.uuid5(document.id, str(position)) for position in range(len(chunks))]
    db.execute(delete(Chunk).where(Chunk.document_id == document.id))
    db.add_all(
        Chunk(id=id_, document_id=document.id, position=position, **asdict(chunk))
        for position, (id_, chunk) in enumerate(zip(ids, chunks, strict=True))
    )
    db.flush()
    vectors.replace_vectors(document.owner_id, document.id, ids, numbers)
    document.page_count = page_count
    _finish(db, job_id, "succeeded", "ready")


def _finish(
    db: Session, job_id: str, job_status: str, document_status: str, error: tuple[str, str] | None = None
) -> None:
    """Record how it went and commit."""
    db.flush()
    if (locked := _lock(db, job_id)) is None:
        return
    job, document = locked
    job.status, document.status = job_status, document_status
    job.error_category, job.error_message = error or (None, None)
    document.failure_reason = job.error_message
    job.completed_at = None if job_status == "queued" else _now()
    db.commit()


def _read_file(key: str) -> bytes:
    body, _ = storage.open_pdf(key)
    with body:
        return body.read()


def _now() -> datetime:
    return datetime.now(timezone.utc)
