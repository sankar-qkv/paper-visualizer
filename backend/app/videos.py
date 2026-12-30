"""Routes for the animation of one lesson. The worker makes it; see animator.py for how."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app import limits
from app.config import settings
from app.database import get_db
from app.documents import send_file
from app.explanations import OwnedExplanation
from app.jobs import on_its_way, reset
from app.models import Document, Explanation, Job, Video
from app.schemas import VideoResponse
from app.worker import queue_animation

router = APIRouter(prefix="/api/v1/explanations/{explanation_id}/animation", tags=["animations"])

Database = Annotated[Session, Depends(get_db)]


def get_owned_video(explanation: OwnedExplanation, db: Database) -> Video:
    video = db.scalar(
        select(Video).where(Video.explanation_id == explanation.id).options(joinedload(Video.job))
    )
    if video is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This lesson has no animation yet")
    return video


OwnedVideo = Annotated[Video, Depends(get_owned_video)]


def can_make_videos() -> None:
    if settings.online:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "New animations can only be made on the owner's computer")


@router.post(
    "", response_model=VideoResponse, status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(can_make_videos)]
)
def start_animation(explanation: OwnedExplanation, db: Database, response: Response):
    """Make the animation of a lesson, or try again if it failed. A lesson has one animation."""
    explanation_id = explanation.id
    # Lock the document, so two clicks at once are handled one after the other.
    document = db.get(Document, explanation.document_id, with_for_update=True)
    explanation = db.get(Explanation, explanation_id, populate_existing=True)
    if document is None or explanation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Explanation not found")
    if explanation.result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This lesson is not written yet")

    video = db.scalar(select(Video).where(Video.explanation_id == explanation_id))
    if video is None:
        job = Job(
            owner_id=document.owner_id,
            document_id=document.id,
            job_type="make_animation",
            idempotency_key=f"make_animation:{explanation_id}",
        )
        video = Video(explanation_id=explanation_id, job=job)
        db.add(video)
    elif video.status == "succeeded" or on_its_way(video.job):
        response.status_code = status.HTTP_200_OK
        return video
    elif video.job.error_category in ("animation_failed", "internal"):
        video.draft = None  # this code did not work out, so start with new code
    limits.count_daily(db, document.owner_id, "animations")
    reset(video.job)
    db.flush()
    # Prepared before the job is sent, because the lesson could be deleted right after.
    job_id, reply = video.job_id, VideoResponse.model_validate(video)
    db.commit()
    queue_animation(job_id)
    return reply


@router.get("", response_model=VideoResponse)
def read_animation(video: OwnedVideo):
    return video


@router.get("/video", response_class=StreamingResponse)
def read_video(
    video: OwnedVideo,
    explanation: OwnedExplanation,
    db: Database,
    part: Annotated[str | None, Header(alias="Range")] = None,
):
    """The video itself. Browsers ask for parts of it, so that people can jump to another place."""
    if video.status != "succeeded":
        raise HTTPException(status.HTTP_409_CONFLICT, "This animation is not ready")
    key, file_name = video.storage_key, f"{explanation.concept}.mp4"
    db.commit()  # give the database connection back, because a slow download can take minutes
    answer = send_file(key, file_name, "video/mp4", part)
    answer.headers["Accept-Ranges"] = "bytes"  # tells the browser that it may ask for parts
    return answer
