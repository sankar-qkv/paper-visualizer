import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator

from app.pdf import clean_title


class LoginRequest(BaseModel):
    """What the client must send to sign in."""

    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class RegisterRequest(LoginRequest):
    """The same fields as signing in, but a new password must be long enough."""

    password: str = Field(min_length=12, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class AccountDelete(BaseModel):
    password: str = Field(max_length=128)


class TokenResponse(BaseModel):
    """The only time the real token is ever shown."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class UserResponse(BaseModel):
    """What we send back. The password and its hash are left out on purpose."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    created_at: datetime


class MeResponse(UserResponse):
    is_demo: bool  # may only look around
    can_make_videos: bool  # false online, where no Docker exists


class DocumentResponse(BaseModel):
    """What an owner sees. The file's location in storage stays private."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    paper_id: uuid.UUID | None
    arxiv_version: int | None
    title: str
    authors: list[str]
    status: str
    page_count: int | None
    failure_reason: str | None
    created_at: datetime


class DocumentUpdate(BaseModel):
    title: str = Field(max_length=300, examples=["Attention Is All You Need"])

    @field_validator("title")
    @classmethod
    def title_has_text(cls, value: str) -> str:
        value = clean_title(value)
        if not value:
            raise ValueError("The title cannot be empty")
        return value


class DocumentList(BaseModel):
    items: list[DocumentResponse]
    total: int


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    section: str | None
    page_start: int
    page_end: int
    text: str
    token_count: int


class ChunkList(BaseModel):
    items: list[ChunkResponse]
    total: int


class SearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500, examples=["How does attention work?"])
    limit: int = Field(default=5, ge=1, le=20)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500, examples=["Why do they divide by the square root of dk?"])


class Citation(BaseModel):
    number: int  # matches a mark such as [1] in the answer
    chunk_id: uuid.UUID
    section: str | None
    page_start: int
    page_end: int
    quote: str


class AnswerResponse(BaseModel):
    answer: str
    citations: list[Citation]
    insufficient_evidence: bool  # true when the paper does not seem to hold the answer


class Point(BaseModel):
    text: str
    citations: list[int]  # numbers in the analysis's list of citations


class Concept(BaseModel):
    name: str
    explanation: str
    citations: list[int]
    animation_idea: str | None  # the AI's own idea, not something the paper says. Empty if pictures would not help


class AnalysisResult(BaseModel):
    summary: list[Point]
    problem: list[Point]
    main_ideas: list[Point]
    method: list[Point]
    results: list[Point]
    limitations: list[Point]
    concepts: list[Concept]
    citations: list[Citation]


class AnalysisResponse(BaseModel):
    status: str  # not_started, queued, running, succeeded or failed
    failure_reason: str | None
    result: AnalysisResult | None
    analysed_at: datetime | None


# "paper": a quote was found in the paper. "background": the AI's general knowledge, not checked.
Source = Literal["paper", "background"]


class LessonPart(BaseModel):
    text: str
    source: Source
    citations: list[int]


class LessonStep(BaseModel):
    title: str
    parts: list[LessonPart]


class SymbolMeaning(BaseModel):
    symbol: str
    meaning: str


class Formula(BaseModel):
    latex: str
    meaning: str
    symbols: list[SymbolMeaning]
    source: Source  # always "background": written again by the AI, so compare it with the cited page
    citations: list[int]


class Question(BaseModel):
    question: str
    answer: str


class Lesson(BaseModel):
    idea: LessonPart
    know_first: list[LessonPart]
    steps: list[LessonStep]
    formulas: list[Formula]
    example: str | None  # background
    common_mistake: str | None  # background
    questions: list[Question]  # background
    citations: list[Citation]


class ExplanationCreate(BaseModel):
    concept: str = Field(min_length=2, max_length=100, examples=["Self-Attention"])


class ExplanationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    concept: str
    status: str  # queued, running, succeeded or failed
    failure_reason: str | None
    created_at: datetime


class ExplanationList(BaseModel):
    items: list[ExplanationSummary]
    total: int


class ExplanationResponse(ExplanationSummary):
    result: Lesson | None


class VideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    explanation_id: uuid.UUID
    status: str  # queued, running, succeeded or failed
    failure_reason: str | None
    made_by: str | None  # "template": one of our own animations, "ai": the LLM wrote the code
    problems: list[str]  # small problems that the check of the pictures found
    created_at: datetime

    @computed_field
    @property
    def warning(self) -> str | None:
        return "Made by AI, may contain mistakes." if self.made_by == "ai" else None


class ConversationCreate(BaseModel):
    document_id: uuid.UUID


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ConversationList(BaseModel):
    items: list[ConversationResponse]
    total: int


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    role: str
    content: str
    searched_for: str | None  # the full question used for the search, if it was rewritten
    citations: list[Citation]
    insufficient_evidence: bool
    created_at: datetime


class ConversationDetail(ConversationResponse):
    messages: list[MessageResponse]
    total_messages: int


class Exchange(BaseModel):
    question: MessageResponse
    answer: MessageResponse


class ArxivImportRequest(BaseModel):
    arxiv_id: str = Field(max_length=200, examples=["1706.03762"])


class PaperResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    published_at: datetime | None
