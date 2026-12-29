"""Checks that a quote given by the LLM is really in the paper."""

import unicodedata
from collections.abc import Sequence

from app.llm import DraftCitation
from app.schemas import ChunkResponse, Citation

MIN_QUOTE = 10  # characters. A quote such as "the" is in every paper and proves nothing.
SAME = str.maketrans(
    {"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "−": "-", "\u00ad": None}
)


class CheckedCitations:
    """Collects the citations that are real, numbered from 1."""

    def __init__(self, chunks: Sequence[ChunkResponse]):
        self.chunks = chunks
        self.items: list[Citation] = []

    def add(self, claimed: Sequence[DraftCitation]) -> list[int]:
        """Return the numbers of the real ones. An empty list means nothing supports the claim."""
        numbers: list[int] = []
        for citation in claimed:
            if not 1 <= citation.passage <= len(self.chunks):
                continue
            chunk = self.chunks[citation.passage - 1]
            quote = find_quote(citation.quote, chunk.text)
            if quote is None:
                continue
            number = self._number(chunk, quote)
            if number not in numbers:
                numbers.append(number)
        return numbers

    def _number(self, chunk: ChunkResponse, quote: str) -> int:
        for known in self.items:
            if (known.chunk_id, known.quote) == (chunk.id, quote):
                return known.number
        self.items.append(
            # Section and pages come from our database, never from the model.
            Citation(
                number=len(self.items) + 1,
                chunk_id=chunk.id,
                section=chunk.section,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                quote=quote,
            )
        )
        return len(self.items)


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
