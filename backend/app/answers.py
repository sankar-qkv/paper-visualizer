"""Answers a question from the best chunks, and keeps only what the paper really says."""

import re
from collections.abc import Sequence

from app import llm
from app.citations import CheckedCitations
from app.schemas import AnswerResponse, ChunkResponse

NOT_FOUND = "This paper does not seem to answer that question."
NUMBER_MARK = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")


def answer_question(question: str, chunks: Sequence[ChunkResponse]) -> AnswerResponse:
    if not chunks:
        return _not_found()
    return check(llm.write_draft(question, as_passages(chunks)), chunks)


def as_passages(chunks: Sequence[ChunkResponse]) -> list[str]:
    return [f"{chunk.section or ''}\n{chunk.text}".strip() for chunk in chunks]


def check(draft: llm.Draft, chunks: Sequence[ChunkResponse]) -> AnswerResponse:
    """Drop every citation that is not real, and every part of the answer left without one."""
    citations = CheckedCitations(chunks)
    texts: list[str] = []
    for part in draft.parts:
        text = without_marks(part.text)
        if text and (numbers := citations.add(part.citations)):
            texts.append(f"{text} " + "".join(f"[{number}]" for number in numbers))
    if not texts:
        return _not_found()
    return AnswerResponse(answer=" ".join(texts), citations=citations.items, insufficient_evidence=False)


def without_marks(text: str) -> str:
    """We number citations ourselves, so a mark such as [1] written by the model would be confusing."""
    return NUMBER_MARK.sub("", text).strip()


def _not_found() -> AnswerResponse:
    return AnswerResponse(answer=NOT_FOUND, citations=[], insufficient_evidence=True)
