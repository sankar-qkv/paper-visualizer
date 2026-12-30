"""Routes for lessons about one concept. The worker writes them; see teacher.py for what it asks."""

import re
import uuid
from typing import Annotated

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app import storage
from app.auth import CurrentUser
from app.database import get_db
from app.documents import OwnedDocument, storage_unavailable
from app.jobs import on_its_way, reset
from app.models import Document, Explanation, Job, Video
from app.schemas import ExplanationCreate, ExplanationList, ExplanationResponse
from app.worker import queue_explanation

router = APIRouter(prefix="/api/v1", tags=["explanations"])

Database = Annotated[Session, Depends(get_db)]


def concept_key(concept: str) -> str:
    """ "Self-Attention" and "self attention" are the same concept."""
    return " ".join(re.findall(r"\w+", concept.casefold()))


def get_owned_explanation(explanation_id: uuid.UUID, user: CurrentUser, db: Database) -> Explanation:
    explanation = db.scalar(
        select(Explanation)
        .join(Document, Document.id == Explanation.document_id)
        .where(Explanation.id == explanation_id, Document.owner_id == user.id)
        .options(joinedload(Explanation.job))
    )
    if explanation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Explanation not found")
    return explanation


OwnedExplanation = Annotated[Explanation, Depends(get_owned_explanation)]


@router.post(
    "/documents/{document_id}/explanations", response_model=ExplanationResponse, status_code=status.HTTP_202_ACCEPTED
)
def start_explanation(document: OwnedDocument, data: ExplanationCreate, db: Database, response: Response):
    """Explain a concept. If this paper already has that lesson, it is returned and nothing new is written."""
    key = concept_key(data.concept)
    if not key:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The concept needs at least one word")
    # Lock the document, so two clicks at once are handled one after the other.
    document = db.get(Document, document.id, with_for_update=True, populate_existing=True)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if document.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "This paper is not ready to explain yet")

    explanation = db.scalar(
        select(Explanation).where(Explanation.document_id == document.id, Explanation.concept_key == key)
    )
    if explanation is None:
        new_id = uuid.uuid4()
        job = Job(
            owner_id=document.owner_id,
            document_id=document.id,
            job_type="explain_concept",
            idempotency_key=f"explain_concept:{new_id}",
        )
        explanation = Explanation(
            id=new_id, document_id=document.id, concept=data.concept.strip(), concept_key=key, job=job
        )
        db.add(explanation)
    elif explanation.status == "succeeded" or on_its_way(explanation.job):
        response.status_code = status.HTTP_200_OK
        return explanation
    reset(explanation.job)
    db.flush()
    # Prepared before the job is sent, because the paper could be deleted right after.
    job_id, reply = explanation.job_id, ExplanationResponse.model_validate(explanation)
    db.commit()
    queue_explanation(job_id)
    return reply


@router.get("/documents/{document_id}/explanations", response_model=ExplanationList)
def list_explanations(
    document: OwnedDocument,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    mine = Explanation.document_id == document.id
    newest = select(Explanation).where(mine).order_by(Explanation.created_at.desc(), Explanation.id)
    return {
        "items": db.scalars(newest.options(joinedload(Explanation.job)).limit(limit).offset(offset)).all(),
        "total": db.scalar(select(func.count()).select_from(Explanation).where(mine)),
    }


@router.get("/explanations/{explanation_id}", response_model=ExplanationResponse)
def read_explanation(explanation: OwnedExplanation):
    return explanation


@router.delete("/explanations/{explanation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_explanation(explanation: OwnedExplanation, db: Database):
    """Delete a lesson, for example to have it written again."""
    explanation_id = explanation.id
    # The worker locks the document before saving, so taking the same lock first avoids a clash.
    db.get(Document, explanation.document_id, with_for_update=True)
    if job := db.get(Job, explanation.job_id, populate_existing=True):
        video = db.scalar(select(Video).where(Video.explanation_id == explanation_id))
        db.delete(job)  # the database deletes the lesson with it
        if video:
            key = video.storage_key
            db.delete(db.get(Job, video.job_id))
            db.flush()
            try:
                storage.delete_file(key)
            except (BotoCoreError, ClientError):
                db.rollback()
                raise storage_unavailable("delete") from None
    db.commit()
