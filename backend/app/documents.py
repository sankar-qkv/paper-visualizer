import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated, BinaryIO
from urllib.parse import quote

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app import embeddings, storage, vectors
from app.answers import answer_question
from app.auth import CurrentUser
from app.database import get_db
from app.llm import LlmUnavailable
from app.models import Chunk, Document, Explanation, Job, Video
from app.pdf import InvalidPdf, check_pdf, clean_title, hash_file
from app.schemas import (
    AnswerResponse,
    AskRequest,
    ChunkList,
    DocumentList,
    DocumentResponse,
    DocumentUpdate,
    SearchHit,
    SearchRequest,
)
from app.search import search_paper
from app.worker import queue_parse

logger = logging.getLogger(__name__)

# A job running for longer than this was probably cut off, so its owner may start it again.
STUCK_AFTER = timedelta(minutes=10)
# How many chunks the LLM reads for one answer.
ANSWER_CHUNKS = 8

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def get_owned_document(
    document_id: uuid.UUID, user: CurrentUser, db: Annotated[Session, Depends(get_db)]
) -> Document:
    """Find a document only if it belongs to the person asking."""
    document = db.scalar(select(Document).where(Document.id == document_id, Document.owner_id == user.id))
    if document is None:
        # The same reply for "does not exist" and "not yours", so neither can be told apart.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return document


OwnedDocument = Annotated[Document, Depends(get_owned_document)]


def search_unavailable() -> HTTPException:
    logger.exception("Search is not available")
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Search is not available. Try again in a minute")


def storage_unavailable(action: str) -> HTTPException:
    logger.exception("Storage failed to %s a file", action)
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "File storage is not available")


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    response: Response,
    title: Annotated[str | None, Form(max_length=300)] = None,
):
    title = clean_title(title) or clean_title(file.filename, is_filename=True) or "Untitled"
    document, created = save_document(db, user.id, file.file, title)
    if not created:
        response.status_code = status.HTTP_200_OK
    return document


def save_document(
    db: Session,
    owner_id: uuid.UUID,
    file: BinaryIO,
    title: str,
    paper_id: uuid.UUID | None = None,
    arxiv_version: int | None = None,
) -> tuple[Document, bool]:
    """Check and store a PDF, for uploads and arXiv imports. Returns (document, whether it is new)."""
    try:
        check_pdf(file)
    except InvalidPdf as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None

    file_hash = hash_file(file)
    same_file = select(Document).where(Document.owner_id == owner_id, Document.file_hash == file_hash)

    def reuse(existing: Document) -> tuple[Document, bool]:
        # They may have uploaded this PDF by hand before importing it from arXiv.
        if paper_id and existing.paper_id is None:
            existing.paper_id, existing.arxiv_version = paper_id, arxiv_version
            db.commit()
        return existing, False

    if existing := db.scalar(same_file):
        return reuse(existing)

    # The file goes first. A document must never point to a file that is not there.
    key = f"documents/{uuid.uuid4()}.pdf"
    try:
        storage.save_pdf(key, file)
    except (BotoCoreError, ClientError):
        raise storage_unavailable("save") from None

    document = Document(
        owner_id=owner_id,
        paper_id=paper_id,
        arxiv_version=arxiv_version,
        title=title[:300],
        file_hash=file_hash,
        storage_key=key,
    )
    db.add(document)
    try:
        db.flush()  # gives the document its id, which the job needs
        job = Job(
            owner_id=owner_id,
            document_id=document.id,
            job_type="parse_pdf",
            idempotency_key=parse_key(document.id),
        )
        db.add(job)
        db.commit()
    except Exception as error:
        db.rollback()
        remove_unused_file(key)
        # The same file may have been saved twice at the same moment.
        if isinstance(error, IntegrityError) and (existing := db.scalar(same_file)):
            return reuse(existing)
        raise
    queue_parse(job.id)  # only after the commit, so the worker can always find the job
    return document, True


def parse_key(document_id: uuid.UUID) -> str:
    """One document has one reading job, however many times it is asked for."""
    return f"parse_pdf:{document_id}"


def remove_unused_file(key: str) -> None:
    try:
        storage.delete_file(key)
    except (BotoCoreError, ClientError):
        logger.exception("Could not remove unused file %s", key)


@router.get("", response_model=DocumentList)
def list_documents(
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    mine = Document.owner_id == user.id
    total = db.scalar(select(func.count()).select_from(Document).where(mine))
    items = db.scalars(
        select(Document)
        .where(mine)
        # Get the authors in the same query, not with one more query per document.
        .options(joinedload(Document.paper))
        .order_by(Document.created_at.desc(), Document.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return {"items": items, "total": total}


@router.get("/{document_id}", response_model=DocumentResponse)
def read_document(document: OwnedDocument):
    return document


@router.get("/{document_id}/file", response_class=StreamingResponse)
def read_file(document: OwnedDocument, db: Annotated[Session, Depends(get_db)]):
    key, file_name = document.storage_key, f"{document.title}.pdf"
    # Give the database connection back, because a slow download can take minutes.
    db.commit()
    return send_file(key, file_name, "application/pdf")


# One piece, such as "bytes=0-99", "bytes=100-" or "bytes=-100" (the last 100). Anything else gets the whole file.
ONE_PART = re.compile(r"bytes=(\d+-\d*|-\d+)")


def send_file(key: str, file_name: str, media_type: str, part: str | None = None) -> StreamingResponse:
    """Send a file, or only the part of it that the browser asked for."""
    place = None
    try:
        if part and ONE_PART.fullmatch(part):
            body, size, place = storage.open_part(key, part)
        else:
            body, size = storage.open_file(key)
    except (BotoCoreError, ClientError) as error:
        if isinstance(error, ClientError) and error.response["Error"]["Code"] == "InvalidRange":
            raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "The file has no such part") from None
        raise storage_unavailable("open") from None

    def parts():
        with body:
            yield from body.iter_chunks(64 * 1024)

    headers = {
        "Content-Length": str(size),
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(file_name, safe='')}",
        # Browsers must treat it as this type and keep no shared copies.
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if place:
        headers["Content-Range"] = place
    code = status.HTTP_206_PARTIAL_CONTENT if place else status.HTTP_200_OK
    return StreamingResponse(parts(), code, media_type=media_type, headers=headers)


@router.patch("/{document_id}", response_model=DocumentResponse)
def rename_document(document: OwnedDocument, data: DocumentUpdate, db: Annotated[Session, Depends(get_db)]):
    document.title = data.title
    db.commit()
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document: OwnedDocument, db: Annotated[Session, Depends(get_db)]):
    document_id = document.id
    # The worker locks the document before it saves a video, so after this no new video can appear.
    document = db.get(Document, document_id, with_for_update=True, populate_existing=True)
    if document is None:
        return
    of_this_paper = select(Video).join(Explanation).where(Explanation.document_id == document_id)
    videos = [video.storage_key for video in db.scalars(of_this_paper)]
    key = document.storage_key
    # Prepare the row's removal, remove the vectors and the file, then make it final.
    # If something fails, the document is still there and the owner can try again.
    db.delete(document)
    db.flush()
    try:
        # Vectors first: they can be made again from the file, but the file cannot be made again.
        vectors.delete_vectors(document_id)
    except vectors.VectorsUnavailable:
        db.rollback()
        raise search_unavailable() from None
    try:
        for file in (*videos, key):  # the PDF last, because the others can be made again
            storage.delete_file(file)
    except (BotoCoreError, ClientError):
        db.rollback()
        raise storage_unavailable("delete") from None
    db.commit()


@router.get("/{document_id}/chunks", response_model=ChunkList)
def list_chunks(
    document: OwnedDocument,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """The pieces this paper was cut into, in reading order."""
    mine = Chunk.document_id == document.id
    items = db.scalars(select(Chunk).where(mine).order_by(Chunk.position).limit(limit).offset(offset)).all()
    return {"items": items, "total": db.scalar(select(func.count()).select_from(Chunk).where(mine))}


@router.post("/{document_id}/process", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
def process_document(document: OwnedDocument, db: Annotated[Session, Depends(get_db)]):
    """Read the paper again, for example after a failure or when its message was lost."""
    # Lock the document, so two clicks at once are handled one after the other.
    document = db.get(Document, document.id, with_for_update=True, populate_existing=True)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")

    key = parse_key(document.id)
    job = db.scalar(select(Job).where(Job.idempotency_key == key))
    if job is None:  # added before background work existed
        job = Job(owner_id=document.owner_id, document_id=document.id, job_type="parse_pdf", idempotency_key=key)
        db.add(job)
    elif job.status == "running" and job.started_at > datetime.now(timezone.utc) - STUCK_AFTER:
        raise HTTPException(status.HTTP_409_CONFLICT, "This paper is being read right now")

    job.status, job.attempts = "queued", 0
    job.error_category = job.error_message = job.completed_at = None
    document.status, document.failure_reason = "uploaded", None
    db.commit()
    queue_parse(job.id)
    return document


def find_chunks(db: Session, document: Document, question: str, limit: int) -> list[SearchHit]:
    if document.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "This paper is not ready to search yet")
    try:
        return search_paper(db, document.owner_id, document.id, question, limit)
    except (embeddings.EmbeddingUnavailable, vectors.VectorsUnavailable):
        raise search_unavailable() from None


def answer_from_paper(db: Session, document: Document, question: str) -> AnswerResponse:
    """Holds no database connection while the LLM writes."""
    hits = find_chunks(db, document, question, ANSWER_CHUNKS)
    return answer_question(question, [hit.chunk for hit in hits])


# POST, not GET, so that private questions do not end up in web addresses and logs.
@router.post("/{document_id}/search", response_model=list[SearchHit])
def search_document(document: OwnedDocument, data: SearchRequest, db: Annotated[Session, Depends(get_db)]):
    """Find the parts of this paper that best match the question, by meaning and by words."""
    return find_chunks(db, document, data.question, data.limit)


@router.post("/{document_id}/ask", response_model=AnswerResponse)
def ask_document(document: OwnedDocument, data: AskRequest, db: Annotated[Session, Depends(get_db)]):
    """Answer a question from this paper, with citations that were checked against its text."""
    try:
        return answer_from_paper(db, document, data.question)
    except LlmUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None
