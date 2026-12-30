"""Chats about one paper. Earlier messages help to understand a question; they are never used as evidence."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import limits, llm
from app.auth import CurrentUser
from app.database import get_db
from app.documents import answer_from_paper, get_owned_document
from app.models import Conversation, Message
from app.schemas import (
    AskRequest,
    ConversationCreate,
    ConversationDetail,
    ConversationList,
    ConversationResponse,
    Exchange,
    MessageResponse,
)

HISTORY = 6  # how many earlier messages help to understand a follow-up
TITLE_LENGTH = 80

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])

Database = Annotated[Session, Depends(get_db)]


def not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")


def get_owned_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: Database) -> Conversation:
    """Find a chat only if it belongs to the person asking."""
    mine = select(Conversation).where(Conversation.id == conversation_id, Conversation.owner_id == user.id)
    conversation = db.scalar(mine)
    if conversation is None:
        raise not_found()
    return conversation


OwnedConversation = Annotated[Conversation, Depends(get_owned_conversation)]


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def start_conversation(data: ConversationCreate, user: CurrentUser, db: Database):
    document = get_owned_document(data.document_id, user, db)
    conversation = Conversation(owner_id=user.id, document_id=document.id)
    db.add(conversation)
    db.commit()
    return conversation


@router.get("", response_model=ConversationList)
def list_conversations(
    user: CurrentUser,
    db: Database,
    document_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """My chats, the most recently used first. Can be limited to one paper."""
    mine = [Conversation.owner_id == user.id]
    if document_id:
        mine.append(Conversation.document_id == document_id)
    newest = select(Conversation).where(*mine).order_by(Conversation.updated_at.desc(), Conversation.id)
    return {
        "items": db.scalars(newest.limit(limit).offset(offset)).all(),
        "total": db.scalar(select(func.count()).select_from(Conversation).where(*mine)),
    }


@router.get("/{conversation_id}", response_model=ConversationDetail)
def read_conversation(
    conversation: OwnedConversation,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    here = Message.conversation_id == conversation.id
    messages = db.scalars(select(Message).where(here).order_by(Message.position).limit(limit).offset(offset))
    return ConversationDetail(
        **ConversationResponse.model_validate(conversation).model_dump(),
        messages=[MessageResponse.model_validate(message) for message in messages],
        total_messages=db.scalar(select(func.count()).select_from(Message).where(here)),
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation: OwnedConversation, db: Database):
    db.delete(conversation)  # the database deletes its messages too
    db.commit()


@router.post("/{conversation_id}/messages", response_model=Exchange, status_code=status.HTTP_201_CREATED)
def ask_in_conversation(conversation: OwnedConversation, data: AskRequest, user: CurrentUser, db: Database):
    """Ask a question. It may refer to earlier ones, such as "why is that?"."""
    conversation_id, document_id = conversation.id, conversation.document_id
    if get_owned_document(document_id, user, db).status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "This paper is not ready to search yet")
    latest = select(Message).where(Message.conversation_id == conversation_id).order_by(Message.position.desc())
    history = [{"role": m.role, "text": m.content} for m in reversed(db.scalars(latest.limit(HISTORY)).all())]

    try:
        # This also commits, so no database connection is held while the LLM works.
        with limits.one_question(db, user.id):
            # The first question has nothing to refer to, so it is searched for as it is.
            full_question = llm.rewrite_question(data.question, history) if history else data.question
            # Read again, because the paper may have been deleted in the meantime.
            document = get_owned_document(document_id, user, db)
            answer = answer_from_paper(db, document, full_question)
    except llm.LlmUnavailable as error:
        # Nothing was saved, so the chat never holds a question without its answer.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from None

    # Lock the chat, so two questions sent at once are saved one pair after the other.
    chat = db.get(Conversation, conversation_id, with_for_update=True, populate_existing=True)
    if chat is None:
        raise not_found()  # deleted while we were answering
    last = db.scalar(select(func.max(Message.position)).where(Message.conversation_id == conversation_id))
    position = 0 if last is None else last + 1
    asked = Message(
        conversation_id=conversation_id,
        position=position,
        role="user",
        content=data.question,
        searched_for=full_question if full_question != data.question else None,
    )
    answered = Message(
        conversation_id=conversation_id,
        position=position + 1,
        role="assistant",
        content=answer.answer,
        citations=[citation.model_dump(mode="json") for citation in answer.citations],
        insufficient_evidence=answer.insufficient_evidence,
    )
    db.add_all([asked, answered])
    chat.title = chat.title or data.question[:TITLE_LENGTH]
    chat.updated_at = func.now()
    db.commit()
    return {"question": asked, "answer": answered}
