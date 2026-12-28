"""Cut a parsed paper into small pieces that can be searched and cited."""

import math
import re
from dataclasses import dataclass

from app.pdf_text import Passage

# The embedding model reads at most 512 tokens and ignores the rest, so stay safely below that.
MAX_TOKENS = 380
WORD_OR_SYMBOL = re.compile(r"\w+|[^\w\s]")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"“])")


@dataclass
class ChunkText:
    section: str | None
    page_start: int
    page_end: int
    text: str
    token_count: int


def estimate_tokens(text: str) -> int:
    """AI models count tokens, not words. A short word or a symbol is about one."""
    total = 0
    for piece in WORD_OR_SYMBOL.findall(text):
        # Models split "3x3" or "2017" almost letter by letter, and Chinese one character at a time.
        simple_word = piece.isascii() and not any(c.isdigit() for c in piece)
        total += math.ceil(len(piece) / 6) if simple_word else len(piece)
    return total


def make_chunks(passages: list[Passage]) -> list[ChunkText]:
    """Join neighbouring paragraphs up to the limit, but never across two sections."""
    chunks: list[ChunkText] = []
    for passage in passages:
        for piece in _split(_clean(passage.text)):
            last = chunks[-1] if chunks else None
            if last and last.section == passage.section:
                joined = last.text + _gap(last.text, piece) + piece
                if estimate_tokens(joined) <= MAX_TOKENS:
                    last.text, last.page_end = joined, passage.page
                    last.token_count = estimate_tokens(joined)
                    continue
            chunks.append(ChunkText(passage.section, passage.page, passage.page, piece, estimate_tokens(piece)))
    return chunks


def _clean(text: str) -> str:
    # PostgreSQL cannot store the zero character or half of a character pair. Broken fonts produce both.
    return re.sub(r"[\x00\ud800-\udfff]", "", text).strip()


def _gap(before: str, after: str) -> str:
    """A paragraph cut by a column or page break goes on with a space, not a new paragraph."""
    return " " if after[:1].islower() and before[-1:] not in ".!?:" else "\n\n"


def _split(text: str) -> list[str]:
    """Split a long paragraph between sentences. Only a sentence over the limit is cut between words."""
    if not text:
        return []
    if estimate_tokens(text) <= MAX_TOKENS:
        return [text]
    pieces: list[str] = []
    for sentence in SENTENCE_END.split(text):
        for part in _cut(sentence):
            if pieces and estimate_tokens(f"{pieces[-1]} {part}") <= MAX_TOKENS:
                pieces[-1] += f" {part}"
            else:
                pieces.append(part)
    return pieces


def _cut(sentence: str) -> list[str]:
    if estimate_tokens(sentence) <= MAX_TOKENS:
        return [sentence]
    parts: list[str] = []
    size = MAX_TOKENS
    for word in sentence.split():
        for start in range(0, len(word), MAX_TOKENS):  # one huge "word" is cut too
            bit = word[start : start + MAX_TOKENS]
            cost = estimate_tokens(bit)
            if size + cost > MAX_TOKENS:
                parts.append(bit)
                size = cost
            else:
                parts[-1] += f" {bit}"
                size += cost
    return parts
