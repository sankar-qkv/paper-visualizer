import logging
import uuid
from typing import Annotated

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.auth import CurrentUser
from app.database import get_db
from app.models import Document
from app.pdf import InvalidPdf, check_pdf, clean_title, hash_file
from app.schemas import DocumentList, DocumentResponse

logger = logging.getLogger(__name__)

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


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile,
    user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    response: Response,
    title: Annotated[str | None, Form(max_length=300)] = None,
):
    try:
        check_pdf(file.file)
    except InvalidPdf as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None

    file_hash = hash_file(file.file)
    same_file = select(Document).where(Document.owner_id == user.id, Document.file_hash == file_hash)
    if existing := db.scalar(same_file):
        response.status_code = status.HTTP_200_OK
        return existing

    document = Document(
        owner_id=user.id,
        title=clean_title(title) or clean_title(file.filename, is_filename=True) or "Untitled",
        file_hash=file_hash,
        storage_key=f"documents/{uuid.uuid4()}.pdf",
    )
    key = document.storage_key
    # The file goes first. A document must never point to a file that is not there.
    try:
        storage.save_pdf(key, file.file)
    except (BotoCoreError, ClientError):
        logger.exception("Could not save a file to storage")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "File storage is not available") from None

    db.add(document)
    try:
        db.commit()
    except Exception as error:
        db.rollback()
        remove_unused_file(key)
        # The same file may have been uploaded twice at the same moment.
        if isinstance(error, IntegrityError) and (existing := db.scalar(same_file)):
            response.status_code = status.HTTP_200_OK
            return existing
        raise
    return document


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
        .order_by(Document.created_at.desc(), Document.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return {"items": items, "total": total}


@router.get("/{document_id}", response_model=DocumentResponse)
def read_document(document: OwnedDocument):
    return document
