"""Routes for the analysis of a paper. The worker does the work; see analyst.py for what it asks."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analyst import MAX_TOKENS
from app.database import get_db
from app.documents import OwnedDocument
from app.models import Analysis, Chunk, Document, Job
from app.schemas import AnalysisResponse
from app.worker import queue_analysis

# Longer than all the retries together. After this, the job was probably lost and may be started again.
LOST_AFTER = timedelta(minutes=15)

router = APIRouter(prefix="/api/v1/documents", tags=["analysis"])

Database = Annotated[Session, Depends(get_db)]


def show(db: Session, document: Document) -> AnalysisResponse:
    job = db.scalar(select(Job).where(Job.idempotency_key == analysis_key(document)))
    analysis = db.scalar(select(Analysis).where(Analysis.document_id == document.id))
    return AnalysisResponse(
        status=job.status if job else "not_started",
        failure_reason=job.error_message if job else None,
        # While a new analysis runs, or if it fails, the last good one is still shown.
        result=analysis.result if analysis else None,
        analysed_at=analysis.updated_at if analysis else None,
    )


def analysis_key(document: Document) -> str:
    """One document has one analysis job, however many times it is asked for."""
    return f"analyze_paper:{document.id}"


@router.get("/{document_id}/analysis", response_model=AnalysisResponse)
def read_analysis(document: OwnedDocument, db: Database):
    return show(db, document)


@router.post("/{document_id}/analysis", response_model=AnalysisResponse, status_code=status.HTTP_202_ACCEPTED)
def start_analysis(document: OwnedDocument, db: Database):
    """Start it, or do it again. It never starts by itself, because it sends the whole paper to the LLM."""
    # Lock the document, so two clicks at once are handled one after the other.
    document = db.get(Document, document.id, with_for_update=True, populate_existing=True)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if document.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "This paper is not ready to analyse yet")
    if db.scalar(select(func.sum(Chunk.token_count)).where(Chunk.document_id == document.id)) > MAX_TOKENS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This paper is too long to analyse")

    key = analysis_key(document)
    job = db.scalar(select(Job).where(Job.idempotency_key == key))
    if job is None:
        job = Job(owner_id=document.owner_id, document_id=document.id, job_type="analyze_paper", idempotency_key=key)
        db.add(job)
    elif job.status in ("queued", "running") and job.updated_at > datetime.now(timezone.utc) - LOST_AFTER:
        return show(db, document)  # already on its way

    job.status, job.attempts = "queued", 0
    job.error_category = job.error_message = job.completed_at = None
    job.updated_at = func.now()
    db.flush()
    # Prepared before the job is sent, because the paper could be deleted right after.
    job_id, reply = job.id, show(db, document)
    db.commit()
    queue_analysis(job_id)
    return reply
