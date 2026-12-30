import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    # Predictable names for keys and rules, so later migrations can refer to them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class CommonColumns:
    """Columns that every table has."""

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(CommonColumns, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan", passive_deletes=True
    )


class UserSession(CommonColumns, Base):
    """One sign-in. Deleting the row signs that device out."""

    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Paper(CommonColumns, Base):
    """A public arXiv paper. Never put details from a private upload here."""

    __tablename__ = "papers"

    arxiv_id: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list[str]] = mapped_column(ARRAY(Text))
    abstract: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(CommonColumns, Base):
    """A piece of background work. Stored in PostgreSQL, so a restart loses nothing."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status_valid"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    job_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    # Makes sure the same piece of work is never recorded twice.
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)
    error_category: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Counter(CommonColumns, Base):
    """How often something was done since started_at. See limits.py."""

    __tablename__ = "counters"

    name: Mapped[str] = mapped_column(String(100), unique=True)  # what is counted, and for whom
    count: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Leftover(CommonColumns, Base):
    """Something outside PostgreSQL that must still be deleted. See leftovers.py."""

    __tablename__ = "leftovers"
    __table_args__ = (CheckConstraint("kind IN ('file', 'vectors')", name="kind_valid"),)

    kind: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(Text)  # the key of a file, or the id of a document


class Chunk(CommonColumns, Base):
    """A small piece of one document. Its owner is the document's owner."""

    __tablename__ = "chunks"
    # Also the index used to read one document's chunks in order.
    __table_args__ = (UniqueConstraint("document_id", "position"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]  # 0, 1, 2... in reading order
    section: Mapped[str | None] = mapped_column(Text)
    page_start: Mapped[int]
    page_end: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int]


class Analysis(CommonColumns, Base):
    """What the Paper Analyst found in one document. The jobs table says how the work is going."""

    __tablename__ = "analyses"

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    result: Mapped[dict] = mapped_column(JSONB)


class Explanation(CommonColumns, Base):
    """A lesson about one concept of one document. Its job says how the writing is going."""

    __tablename__ = "explanations"
    __table_args__ = (UniqueConstraint("document_id", "concept_key"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    concept: Mapped[str] = mapped_column(Text)  # as the user wrote it
    concept_key: Mapped[str] = mapped_column(Text)  # simplified, to notice the same concept written differently
    result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    job: Mapped["Job"] = relationship()

    @property
    def status(self) -> str:
        return self.job.status

    @property
    def failure_reason(self) -> str | None:
        return self.job.error_message


class Video(CommonColumns, Base):
    """The animation of one lesson. Its job says how the work is going, and the file is in storage."""

    __tablename__ = "videos"

    explanation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("explanations.id", ondelete="CASCADE"), unique=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    # The code of an unfinished animation. Kept, so that trying again wastes no request to the LLM.
    draft: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    made_by: Mapped[str | None] = mapped_column(String(20))  # "template" or "ai"
    problems: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")

    job: Mapped["Job"] = relationship()

    @property
    def storage_key(self) -> str:
        return f"animations/{self.id}.mp4"

    @property
    def status(self) -> str:
        return self.job.status

    @property
    def failure_reason(self) -> str | None:
        return self.job.error_message


class Conversation(CommonColumns, Base):
    """One user's chat about one of their papers."""

    __tablename__ = "conversations"
    __table_args__ = (Index(None, "owner_id", "updated_at"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    title: Mapped[str | None] = mapped_column(Text)  # the first question; empty until it is asked


class Message(CommonColumns, Base):
    """One question or one answer."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        # Also the index used to read one chat in order.
        UniqueConstraint("conversation_id", "position"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    position: Mapped[int]  # 0, 1, 2... in the order of the chat
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    # Questions only: the full question we searched for, when it differs from what was typed.
    searched_for: Mapped[str | None] = mapped_column(Text)
    # Answers only. A copy, so an old answer stays right even if the paper is read again.
    citations: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    insufficient_evidence: Mapped[bool] = mapped_column(default=False, server_default="false")


class Document(CommonColumns, Base):
    """One user's private copy of a file."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('uploaded', 'processing', 'ready', 'failed')", name="status_valid"),
        Index(None, "owner_id", "created_at"),
        # One user cannot have the same file twice. Two users can.
        UniqueConstraint("owner_id", "file_hash"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    paper_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("papers.id", ondelete="SET NULL"))
    # Which arXiv version this file is. Empty for uploads.
    arxiv_version: Mapped[int | None]
    title: Mapped[str] = mapped_column(Text)
    file_hash: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(String(20), server_default="uploaded")
    page_count: Mapped[int | None]
    # A short, safe reason shown to the owner when status is "failed".
    failure_reason: Mapped[str | None] = mapped_column(Text)

    owner: Mapped["User"] = relationship(back_populates="documents")
    paper: Mapped["Paper | None"] = relationship()

    @property
    def authors(self) -> list[str]:
        """Known for arXiv papers. Empty for uploads until we read the PDF itself."""
        return self.paper.authors if self.paper else []
