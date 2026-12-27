import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.database import get_db
from app.models import Document
from app.schemas import DocumentList, DocumentResponse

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
