"""Background work. The API saves a job; a worker process does the slow part."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from celery import Celery, Task
from celery.signals import worker_ready
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import caretaker, embeddings, llm, storage, vectors
from app.analyst import analyse
from app.animator import AnimationFailed, Made, Progress, make_animation
from app.chunking import ChunkText, make_chunks
from app.config import settings
from app.database import SessionLocal
from app.jobs import Claim, claim_job, lock_claimed, signs_of_life
from app.logs import log_job
from app.models import Analysis, Chunk, Document, Explanation, Job, Video
from app.pdf_reader import read_pdf
from app.pdf_text import ParseError
from app.render import RenderUnavailable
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
    OperationalError: ("database_unavailable", "The database was not available. Try again later."),
}

celery_app = Celery("papermotion", broker=settings.redis_url)
celery_app.conf.update(
    task_default_queue="ingestion",
    # Animations take minutes, so they wait in their own queue, for their own worker. Papers never wait for them.
    task_routes={"make_animation": {"queue": "rendering"}},
    task_acks_late=True,  # the message is removed only after the work finishes
    # If Redis is off, a person should not wait for it. The caretaker sends the message later.
    task_publish_retry=False,
    broker_transport_options={"socket_connect_timeout": 2},
    worker_prefetch_multiplier=1,  # one job at a time per worker, so one long job cannot block the rest
    task_time_limit=300,  # hard stop after 5 minutes. Not with --pool=solo, which we need on Windows.
)


@worker_ready.connect
def start_caretaker(**_) -> None:
    caretaker.start(celery_app)


def queue_parse(job_id: uuid.UUID) -> None:
    _queue(parse_pdf_job, job_id)


def queue_analysis(job_id: uuid.UUID) -> None:
    _queue(analyze_paper_job, job_id)


def queue_explanation(job_id: uuid.UUID) -> None:
    _queue(explain_concept_job, job_id)


def queue_animation(job_id: uuid.UUID) -> None:
    _queue(make_animation_job, job_id)


def _queue(task: Task, job_id: uuid.UUID) -> None:
    """Send the message after the job is saved. If Redis is down, the caretaker sends it later."""
    if settings.online:
        return  # no queue there. Our website calls app.work right after this.
    try:
        task.delay(str(job_id))
    except Exception:
        logger.exception("Could not send job %s to the queue. It stays queued.", job_id)


@celery_app.task(bind=True, name="parse_pdf", max_retries=MAX_RETRIES)
def parse_pdf_job(self: Task, job_id: str) -> None:
    with SessionLocal() as db:
        if (claimed := claim_job(db, job_id)) is None:
            return
        claim, _, document = claimed
        key = document.storage_key
        document.status = "processing"
        db.commit()

        try:
            # The slow part. No database connection is held here.
            with signs_of_life(claim, _longest(self)):
                parsed = read_pdf(_read_file(key))
                chunks = make_chunks(parsed.passages)
                if not chunks:
                    raise ParseError("This PDF has no readable text. It may be a scan")
                # The section title is part of the meaning, so it is included.
                texts = [f"{chunk.section or ''}\n{chunk.text}".strip() for chunk in chunks]
                numbers = embeddings.embed_passages(texts)
            _save(db, claim, chunks, numbers, parsed.page_count)
        except tuple(TEMPORARY) as error:
            db.rollback()
            if self.request.retries < MAX_RETRIES:
                _finish(db, claim, "queued", "uploaded")
                # Wait a little longer each time: 2, 4, then 8 seconds.
                raise self.retry(exc=error, countdown=2 ** (self.request.retries + 1)) from None
            _finish(db, claim, "failed", "failed", _reason(error))
        except ParseError as error:
            _finish(db, claim, "failed", "failed", ("invalid_pdf", str(error)))
        except Exception:
            logger.exception("Unexpected error in job %s", job_id)
            db.rollback()
            _finish(db, claim, "failed", "failed", ("internal", "Something went wrong while reading this PDF."))


@celery_app.task(bind=True, name="analyze_paper", max_retries=MAX_RETRIES)
def analyze_paper_job(self: Task, job_id: str) -> None:
    def work(db: Session, document: Document, claim: Claim) -> AnalysisResult:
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

    def work(db: Session, document: Document, claim: Claim) -> Lesson:
        concept = db.scalar(this_one).concept
        return explain(concept, search_paper(db, document.owner_id, document.id, concept, LESSON_CHUNKS))

    def save(db: Session, job: Job, result: Lesson) -> None:
        db.scalar(this_one).result = result.model_dump(mode="json")

    _run_llm_job(self, job_id, work, save)


# One animation can take much longer than other jobs: up to 3 versions, each written, drawn and checked.
@celery_app.task(bind=True, name="make_animation", max_retries=MAX_RETRIES, time_limit=3000)
def make_animation_job(self: Task, job_id: str) -> None:
    this_one = select(Video).where(Video.job_id == uuid.UUID(job_id)).execution_options(populate_existing=True)

    def work(db: Session, document: Document, claim: Claim) -> Made:
        video = db.scalar(this_one)
        explanation = db.get(Explanation, video.explanation_id)
        concept, lesson = explanation.concept, Lesson.model_validate(explanation.result)
        progress = Progress.model_validate(video.draft or {})
        db.commit()  # no database connection is held during the slow work

        def remember(progress: Progress) -> None:
            if lock_claimed(db, claim) is None:
                raise NotOurs
            db.scalar(this_one).draft = progress.model_dump()
            db.commit()

        return make_animation(concept, lesson, progress, remember)

    def save(db: Session, job: Job, made: Made) -> None:
        video = db.scalar(this_one)
        # The document is locked here. If the lesson was deleted, we never get this far, so no file is left behind.
        storage.save_video(video.storage_key, made.video)
        video.made_by, video.problems, video.draft = made.made_by, made.problems, None

    _run_llm_job(self, job_id, work, save)


class NotOurs(Exception):
    """The owner deleted it, or another worker has it by now. So stop."""


def _run_llm_job(
    task: Task,
    job_id: str,
    work: Callable[[Session, Document, Claim], Any],
    save: Callable[[Session, Job, Any], None],
) -> None:
    """Do the slow work, then save it. The document itself stays "ready", whatever happens here."""
    with SessionLocal() as db:
        if (claimed := claim_job(db, job_id)) is None:
            return
        claim, _, document = claimed
        db.commit()

        try:
            with signs_of_life(claim, _longest(task)):
                result = work(db, document, claim)
            _finish_llm_job(db, claim, "succeeded", save=lambda job: save(db, job, result))
        except NotOurs:
            db.rollback()
        except AnimationFailed as error:
            _finish_llm_job(db, claim, "failed", ("animation_failed", str(error)))
        except RenderUnavailable as error:
            _finish_llm_job(db, claim, "failed", ("render_unavailable", str(error)))
        except (llm.LlmUnavailable, *TEMPORARY) as error:
            db.rollback()
            from_llm = isinstance(error, llm.LlmUnavailable)
            if (not from_llm or error.temporary) and task.request.retries < MAX_RETRIES:
                _finish_llm_job(db, claim, "queued")
                # The free limit is counted per minute, so wait longer than for our own services: 20, 40, 80 seconds.
                raise task.retry(exc=error, countdown=20 * 2**task.request.retries) from None
            reason = ("llm_unavailable", str(error)) if from_llm else _reason(error)
            _finish_llm_job(db, claim, "failed", reason)
        except Exception:
            logger.exception("Unexpected error in job %s", job_id)
            db.rollback()
            _finish_llm_job(db, claim, "failed", ("internal", "Something went wrong. Try again later."))


def _reason(error: Exception) -> tuple[str, str]:
    return next(reason for kind, reason in TEMPORARY.items() if isinstance(error, kind))


def _longest(task: Task) -> int:
    """How many seconds this kind of job may take."""
    return task.time_limit or celery_app.conf.task_time_limit


def _finish_llm_job(
    db: Session,
    claim: Claim,
    status: str,
    error: tuple[str, str] | None = None,
    save: Callable[[Job], None] | None = None,
) -> None:
    if (locked := lock_claimed(db, claim)) is None:
        db.rollback()
        return
    job = locked[0]
    if save:
        save(job)
    _set_status(job, status, error)
    db.commit()


def _set_status(job: Job, status: str, error: tuple[str, str] | None) -> None:
    job.status = status
    if status != "queued":  # the caretaker still needs what it wrote there
        job.error_category, job.error_message = error or (None, None)
        job.completed_at = _now()
    log_job(job, (_now() - job.started_at).total_seconds())


def _save(db: Session, claim: Claim, chunks: list[ChunkText], numbers: list[list[float]], page_count: int) -> None:
    """Replace the old chunks. If Qdrant fails, PostgreSQL is not changed either."""
    if (locked := lock_claimed(db, claim)) is None:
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
    _finish(db, claim, "succeeded", "ready")


def _finish(
    db: Session, claim: Claim, job_status: str, document_status: str, error: tuple[str, str] | None = None
) -> None:
    """Record how it went and commit."""
    db.flush()
    if (locked := lock_claimed(db, claim)) is None:
        return
    job, document = locked
    _set_status(job, job_status, error)
    document.status, document.failure_reason = document_status, job.error_message
    db.commit()


def _read_file(key: str) -> bytes:
    body, _ = storage.open_file(key)
    with body:
        return body.read()


def _now() -> datetime:
    return datetime.now(timezone.utc)
