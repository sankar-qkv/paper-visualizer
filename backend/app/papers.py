import uuid
from tempfile import TemporaryFile
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import arxiv, limits
from app.auth import CurrentUser
from app.database import get_db
from app.documents import save_document
from app.models import Document, Paper
from app.schemas import ArxivImportRequest, DocumentResponse, PaperResponse

router = APIRouter(prefix="/api/v1/papers", tags=["papers"])


@router.post("/arxiv", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def import_from_arxiv(
    data: ArxivImportRequest, user: CurrentUser, db: Annotated[Session, Depends(get_db)], response: Response
):
    try:
        arxiv_id, version = arxiv.parse_arxiv_id(data.arxiv_id)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None

    owner_id = user.id
    if existing := find_in_library(db, owner_id, arxiv_id, version):
        response.status_code = status.HTTP_200_OK
        return existing
    limits.check_daily(db, owner_id, "papers")
    # Give the database connection back while we wait for arXiv.
    db.commit()

    with TemporaryFile() as file:
        try:
            details = arxiv.fetch_details(arxiv_id)
            version = version or details.latest_version
            if version > details.latest_version:
                raise arxiv.ArxivNotFound
            arxiv.download_pdf(details.arxiv_id, version, file)
        except arxiv.ArxivNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "arXiv has no PDF for this paper or version") from None
        except arxiv.ArxivUnavailable:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "arXiv is not available. Try again in a minute"
            ) from None

        document, created = save_document(
            db, owner_id, file, details.title, paper_id=save_paper(db, details), arxiv_version=version
        )
    if not created:
        response.status_code = status.HTTP_200_OK
    return document


@router.get("/{paper_id}", response_model=PaperResponse)
def read_paper(paper_id: uuid.UUID, user: CurrentUser, db: Annotated[Session, Depends(get_db)]):
    """Public arXiv details, so any signed-in user may read them."""
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Paper not found")
    return paper


def find_in_library(db: Session, owner_id: uuid.UUID, arxiv_id: str, version: int | None) -> Document | None:
    query = select(Document).join(Paper).where(Document.owner_id == owner_id, Paper.arxiv_id == arxiv_id)
    if version is not None:
        query = query.where(Document.arxiv_version == version)
    return db.scalar(query.order_by(Document.arxiv_version.desc()).limit(1))


def save_paper(db: Session, details: arxiv.ArxivPaper) -> uuid.UUID:
    """Add the paper, or refresh its details if someone imported it before."""
    values = {
        "title": details.title,
        "authors": details.authors,
        "abstract": details.abstract,
        "published_at": details.published_at,
    }
    paper_id = db.scalar(
        insert(Paper)
        .values(arxiv_id=details.arxiv_id, **values)
        .on_conflict_do_update(index_elements=[Paper.arxiv_id], set_=values)
        .returning(Paper.id)
    )
    db.commit()
    return paper_id
