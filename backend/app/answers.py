"""Answers a question from the best chunks, and keeps only what the paper really says."""

import re
import unicodedata
from collections.abc import Sequence

from app import llm
from app.schemas import AnswerResponse, ChunkResponse, Citation

NOT_FOUND = "This paper does not seem to answer that question."
MIN_QUOTE = 10  # characters. A quote such as "the" is in every paper and proves nothing.
SAME = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "−": "-", "\u00ad": None})
NUMBER_MARK = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")


def answer_question(question: str, chunks: Sequence[ChunkResponse]) -> AnswerResponse:
    if not chunks:
        return _not_found()
    passages = [f"{chunk.section or ''}\n{chunk.text}".strip() for chunk in chunks]
    return check(llm.write_draft(question, passages), chunks)


def check(draft: llm.Draft, chunks: Sequence[ChunkResponse]) -> AnswerResponse:
    """Drop every citation that is not real, and every part of the answer left without one."""
    texts: list[str] = []
    citations: list[Citation] = []
    for part in draft.parts:
        numbers = []
        for claimed in part.citations:
            if not 1 <= claimed.passage <= len(chunks):
                continue
            chunk = chunks[claimed.passage - 1]
            quote = find_quote(claimed.quote, chunk.text)
            if quote is None:
                continue
            known = next((c.number for c in citations if (c.chunk_id, c.quote) == (chunk.id, quote)), None)
            if known is None:
                known = len(citations) + 1
                citations.append(
                    # Section and pages come from our database, never from the model.
                    Citation(
                        number=known,
                        chunk_id=chunk.id,
                        section=chunk.section,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        quote=quote,
                    )
                )
            if known not in numbers:
                numbers.append(known)
        # Our own [1] marks are added below, so any the model wrote would be confusing.
        text = NUMBER_MARK.sub("", part.text).strip()
        if numbers and text:
            texts.append(f"{text} " + "".join(f"[{number}]" for number in numbers))
    if not texts:
        return _not_found()
    return AnswerResponse(answer=" ".join(texts), citations=citations, insufficient_evidence=False)


def find_quote(quote: str, text: str) -> str | None:
    """Return the quote as the paper has it, or None if it is not there.

    Spaces, line breaks, capitals and the style of quotation marks may differ. Words and numbers may not.
    """
    wanted, _ = _simplify(quote.strip(" \n\t\"'“”‘’."))
    simple, places = _simplify(text)
    start = simple.find(wanted)
    if len(wanted) < MIN_QUOTE or start == -1:
        return None
    return text[places[start] : places[start + len(wanted) - 1] + 1]


def _simplify(text: str) -> tuple[str, list[int]]:
    """The text without spaces or capitals, and where each remaining character came from."""
    letters, places = [], []
    for place, character in enumerate(text):
        for letter in unicodedata.normalize("NFKC", character.translate(SAME)).casefold():
            if not letter.isspace():
                letters.append(letter)
                places.append(place)
    return "".join(letters), places


def _not_found() -> AnswerResponse:
    return AnswerResponse(answer=NOT_FOUND, citations=[], insufficient_evidence=True)
