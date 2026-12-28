import pymupdf
import pytest

from app import pdf_text
from app.pdf_text import ParseError, parse_pdf

ABSTRACT = "We study small things and find that they matter for large systems."
LEFT = "LEFT-COLUMN " + "alpha beta gamma delta epsilon zeta eta theta " * 10
RIGHT = "RIGHT-COLUMN " + "one two three four five six seven eight " * 10


def make_paper(pages=2, columns=2):
    """A made-up paper with a running header, page numbers, a title and sections."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 30), "Under review at a conference", fontsize=8)
        page.insert_text((300, 760), str(number), fontsize=8)
        if number == 1:
            page.insert_text((72, 90), "A Study of Little Things", fontsize=18, fontname="hebo")
            page.insert_text((72, 115), "Asha Example, Ravi Example", fontsize=9)
            page.insert_text((72, 150), "Abstract", fontsize=11, fontname="hebo")
            # Author names in a middle column, read right after the heading.
            page.insert_text((300, 150), "Ravi Example, ravi@example.com", fontsize=9)
            page.insert_text((72, 735), "Equal contribution.", fontsize=6)
            page.insert_textbox(pymupdf.Rect(72, 158, 540, 250), ABSTRACT, fontsize=9)
        heading = "1 Introduction" if number == 1 else "2 Method"
        page.insert_text((72, 275), heading, fontsize=11, fontname="hebo")
        if columns == 2:
            page.insert_textbox(pymupdf.Rect(72, 285, 296, 720), LEFT, fontsize=9)
            page.insert_textbox(pymupdf.Rect(316, 285, 540, 720), RIGHT, fontsize=9)
        else:
            page.insert_textbox(pymupdf.Rect(72, 285, 540, 720), LEFT + RIGHT, fontsize=9)
    return doc


def test_title_abstract_sections_and_pages_are_found():
    paper = parse_pdf(make_paper().tobytes())
    assert paper.page_count == 2
    assert paper.title == "A Study of Little Things"
    assert paper.abstract == ABSTRACT
    assert [(s.title, s.page) for s in paper.sections] == [
        ("Abstract", 1),
        ("1 Introduction", 1),
        ("2 Method", 2),
    ]
    assert paper.warnings == []


def test_two_columns_are_read_left_then_right():
    paper = parse_pdf(make_paper().tobytes())
    page_one = [b.text for b in paper.blocks if b.page == 1]
    left = [i for i, text in enumerate(page_one) if "LEFT-COLUMN" in text]
    right = [i for i, text in enumerate(page_one) if "RIGHT-COLUMN" in text]
    assert left and right and max(left) < min(right)
    assert not any("LEFT-COLUMN" in t and "RIGHT-COLUMN" in t for t in page_one)


def test_running_headers_and_page_numbers_are_removed():
    paper = parse_pdf(make_paper().tobytes())
    texts = [b.text for b in paper.blocks]
    assert not any("Under review" in t for t in texts)
    assert not any(t.strip().isdigit() for t in texts)


def test_single_column_paper_gives_the_same_structure():
    paper = parse_pdf(make_paper(columns=1).tobytes())
    assert [s.title for s in paper.sections] == ["Abstract", "1 Introduction", "2 Method"]
    assert paper.title == "A Study of Little Things"


def test_missing_parts_are_reported_not_invented():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "just a few words of text", fontsize=10)
    paper = parse_pdf(doc.tobytes())
    assert paper.abstract is None and paper.sections == []
    assert "No abstract found" in paper.warnings and "No sections found" in paper.warnings


def test_damaged_file_is_refused():
    with pytest.raises(ParseError):
        parse_pdf(b"%PDF-1.7 broken")


def test_password_protected_file_is_refused():
    data = make_paper().tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    with pytest.raises(ParseError, match="password"):
        parse_pdf(data)


def test_too_many_pages_is_refused(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_PAGES", 1)
    with pytest.raises(ParseError, match="more than 1 pages"):
        parse_pdf(make_paper(pages=2).tobytes())
