"""Turn a PDF into text in reading order, with page numbers and sections.

This is a heuristic reader. It works well on typical papers. When it cannot find
something, such as the abstract, it says so in `warnings` instead of guessing."""

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import fitz

MAX_PAGES = 500
ONE_COLUMN_SHARE = 0.52  # a block no wider than this share of the page sits in one column
MIN_COLUMN_BLOCKS = 3  # fewer than this on each side and the page is treated as one column
KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "related work", "preliminaries", "method", "methods",
    "methodology", "approach", "model", "experiments", "experimental setup", "results", "evaluation",
    "discussion", "limitations", "conclusion", "conclusions", "acknowledgements", "acknowledgments",
    "references", "bibliography", "appendix",
}
NUMBERED = re.compile(r"^(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+")
PAGE_NUMBER = re.compile(r"^(?:page\s+)?[0-9ivxlc]{1,6}(?:\s+of\s+\d+)?$", re.IGNORECASE)


class ParseError(Exception):
    """The message is safe to show to the user."""


@dataclass
class Line:
    text: str
    size: float
    bold: bool


@dataclass
class Block:
    page: int
    lines: list[Line]

    @property
    def text(self) -> str:
        """The block's text. A word split by a line break is joined again."""
        text = ""
        for line in self.lines:
            if text.endswith("-") and line.text[:1].islower():
                text = text[:-1] + line.text
            else:
                text = f"{text} {line.text}" if text else line.text
        return text


@dataclass
class Section:
    title: str
    page: int


@dataclass
class ParsedPaper:
    page_count: int
    title: str | None
    abstract: str | None
    sections: list[Section]
    blocks: list[Block]  # in reading order
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Raw:
    box: tuple[float, float, float, float]
    block: Block
    band: str  # "top", "bottom" or "body"


def parse_pdf(data: bytes) -> ParsedPaper:
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except (RuntimeError, ValueError) as error:
        raise ParseError("This PDF is damaged and cannot be read") from error
    with document:
        if document.needs_pass:
            raise ParseError("This PDF needs a password")
        if document.page_count == 0:
            raise ParseError("This PDF has no pages")
        if document.page_count > MAX_PAGES:
            raise ParseError(f"This PDF has more than {MAX_PAGES} pages")
        try:
            pages = [_read_page(page) for page in document]
        except (RuntimeError, ValueError) as error:
            raise ParseError("This PDF is damaged and cannot be read") from error
    return _assemble(pages)


def _read_page(page: fitz.Page) -> tuple[float, list[_Raw]]:
    width, height = page.rect.width, page.rect.height
    raws = []
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:  # 0 is text; pictures are skipped
            continue
        lines = []
        for line in block["lines"]:
            if line["dir"] != (1.0, 0.0):  # sideways text, such as the arXiv stamp
                continue
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = _join_spans(spans)
            lines.append(
                Line(
                    text=text,
                    size=round(max(s["size"] for s in spans), 1),
                    bold=all(_is_bold(s) for s in spans),
                )
            )
        if not lines:
            continue
        x0, y0, x1, y1 = block["bbox"]
        band = "top" if y1 < 0.08 * height else "bottom" if y0 > 0.92 * height else "body"
        raws.append(_Raw(box=(x0, y0, x1, y1), block=Block(page=page.number + 1, lines=lines), band=band))
    return width, raws


def _join_spans(spans: list[dict]) -> str:
    """Join the pieces of a line. Put a space between pieces only where there is a real gap,
    so "Attention" split into two pieces stays one word."""
    text, previous = "", None
    for span in spans:
        if previous is not None and not text.endswith(" ") and not span["text"].startswith(" "):
            gap = span["bbox"][0] - previous["bbox"][2]
            if gap > 0.15 * span["size"]:
                text += " "
        text += span["text"]
        previous = span
    return " ".join(text.split())


def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & 16) or "bold" in span["font"].lower()


def _key(text: str) -> str:
    """Compare text ignoring case and digits, so "Page 3" and "Page 4" match."""
    return re.sub(r"\d", "#", text.lower())


def _is_furniture(raw: _Raw, seen_on: Counter, repeats: int) -> bool:
    """Headers, footers and page numbers repeat in the same place on most pages."""
    if raw.band == "body":
        return False
    return bool(PAGE_NUMBER.match(raw.block.text)) or seen_on[_key(raw.block.text)] >= repeats


def _reading_order(raws: list[_Raw], width: float) -> list[_Raw]:
    def narrow(raw: _Raw) -> bool:
        return (raw.box[2] - raw.box[0]) <= ONE_COLUMN_SHARE * width

    mid = width / 2
    left = [r for r in raws if narrow(r) and r.box[0] < mid]
    right = [r for r in raws if narrow(r) and r.box[0] >= mid]
    top_down = sorted(raws, key=lambda r: (r.box[1], r.box[0]))
    if len(left) < MIN_COLUMN_BLOCKS or len(right) < MIN_COLUMN_BLOCKS:
        return top_down

    ordered: list[_Raw] = []
    run: list[_Raw] = []
    for raw in top_down:
        if narrow(raw):
            run.append(raw)
        else:  # a full-width block ends the columns above it
            ordered += _columns(run, mid)
            run = []
            ordered.append(raw)
    return ordered + _columns(run, mid)


def _columns(run: list[_Raw], mid: float) -> list[_Raw]:
    """Read the left column top to bottom, then the right column."""
    left = sorted((r for r in run if r.box[0] < mid), key=lambda r: r.box[1])
    right = sorted((r for r in run if r.box[0] >= mid), key=lambda r: r.box[1])
    return left + right


def _body_size(blocks: list[Block]) -> float:
    """The most common text size, weighted by how many characters use it."""
    weight: Counter = Counter()
    for block in blocks:
        for line in block.lines:
            weight[line.size] += len(line.text)
    return weight.most_common(1)[0][0] if weight else 0.0


def _is_heading(line: Line, body: float) -> bool:
    text = line.text
    if len(text) > 90 or text.endswith((".", ",", ";", ":")) or not any(c.isalpha() for c in text):
        return False
    words = len(text.split())
    bare = NUMBERED.sub("", text).strip().lower()
    if NUMBERED.match(text) and words <= 10 and (line.bold or line.size > body):
        return True
    return bare in KNOWN_HEADINGS or (line.bold and words <= 10)


def _title_lines(page_one: list[Line], body: float) -> list[Line]:
    """The title is the biggest text on the first page."""
    big = [line for line in page_one if line.size >= body + 2]
    if not big:
        return []
    top = max(line.size for line in big)
    return [line for line in big if line.size == top]


def _assemble(pages: list[tuple[float, list[_Raw]]]) -> ParsedPaper:
    count = len(pages)
    seen_on: Counter = Counter()
    for _, raws in pages:
        seen_on.update({_key(r.block.text) for r in raws if r.band != "body"})
    repeats = max(2, math.ceil(count / 2))

    blocks: list[Block] = []
    for width, raws in pages:
        kept = [r for r in raws if not _is_furniture(r, seen_on, repeats)]
        blocks += [r.block for r in _reading_order(kept, width)]

    body = _body_size(blocks)
    title_lines = _title_lines([line for b in blocks if b.page == 1 for line in b.lines], body)
    sections: list[Section] = []
    abstract_parts: list[str] = []
    in_abstract = False
    for block in blocks:
        for line in block.lines:
            if any(line is t for t in title_lines):
                continue
            if _is_heading(line, body):
                sections.append(Section(title=line.text, page=block.page))
                in_abstract = line.text.lower() == "abstract"
        # Author names can sit in a column right after the Abstract heading.
        # Only real paragraphs count: long enough, and no email address.
        # Footnotes are smaller than the body text, so they are left out too.
        is_body_text = block.lines[0].size >= body - 0.5
        if in_abstract and is_body_text and len(block.text.split()) >= 8 and "@" not in block.text:
            abstract_parts.append(block.text)

    title = " ".join(line.text for line in title_lines) or None
    abstract = " ".join(abstract_parts) or None
    warnings = []
    if title is None:
        warnings.append("No title found")
    if abstract is None:
        warnings.append("No abstract found")
    if not sections:
        warnings.append("No sections found")
    return ParsedPaper(
        page_count=count, title=title, abstract=abstract, sections=sections, blocks=blocks, warnings=warnings
    )
