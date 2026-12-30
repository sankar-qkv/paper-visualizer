"""The separate program that reads PDFs: nothing a PDF does may stop the worker."""

import subprocess
import sys
import time
import zlib

import pytest

from app import pdf_reader, worker
from app.pdf_reader import read_pdf
from app.pdf_text import ParseError, parse_pdf
from tests.test_pdf_text import make_paper
from tests.test_upload import DOCUMENTS, make_pdf, upload


def make_bomb(lines=300_000):
    """About 15 KB, but its only page unpacks to very many lines of text."""
    text = b"BT /F1 9 Tf 1 0 0 1 50 700 Tm " + b"(aaaaaaaa) Tj 0 -1 Td " * lines + b"ET"
    content = zlib.compress(text, 9)
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d/Filter/FlateDecode>>stream\n" % len(content) + content + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    data, places = b"%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj" % number + item + b"endobj\n"
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    start = len(data)
    return data + b"xref\n0 6\n0000000000 65535 f \n" + table + (
        b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
    )


def test_the_separate_program_reads_the_same_text():
    data = make_paper().tobytes()
    here, there = parse_pdf(data), read_pdf(data)
    assert there.passages == here.passages and there.passages
    assert there.page_count == here.page_count


def test_problems_and_warnings_come_back_clearly():
    with pytest.raises(ParseError, match="damaged"):
        read_pdf(b"%PDF-1.7 broken")
    data = make_paper().tobytes()
    without_index = data[: data.rindex(b"startxref")]  # the library repairs this, and complains about it
    assert read_pdf(without_index).passages == parse_pdf(data).passages


def test_a_harmful_pdf_is_stopped_and_the_next_paper_is_read(client, sign_in, monkeypatch):
    asha, _ = sign_in("asha@example.com")
    monkeypatch.setattr(worker, "read_pdf", read_pdf)
    monkeypatch.setattr(pdf_reader, "TIME_LIMIT", 6)
    started = time.monotonic()
    bad = upload(client, asha, make_bomb()).json()["id"]
    assert time.monotonic() - started < 20
    reply = client.get(f"{DOCUMENTS}/{bad}", headers=asha).json()
    assert (reply["status"], reply["failure_reason"]) == ("failed", pdf_reader.TOO_HARD)
    good = upload(client, asha, make_pdf()).json()["id"]
    assert client.get(f"{DOCUMENTS}/{good}", headers=asha).json()["status"] == "ready"


def test_the_program_cannot_take_more_memory_than_allowed():
    code = """from app.pdf_reader import _limit_memory
_limit_memory(300 * 1024 * 1024)
bytearray(100 * 1024 * 1024); print("small is fine")
try: bytearray(500 * 1024 * 1024)
except MemoryError: print("large is refused")"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=pdf_reader.Path(__file__).parents[1])
    assert done.stdout.splitlines() == ["small is fine", "large is refused"]


def test_the_program_does_not_get_our_passwords(monkeypatch):
    monkeypatch.setenv("S3_SECRET_KEY", "secret")
    seen = {}

    def run(*_, env, **__):
        seen.update(env)
        return subprocess.CompletedProcess([], 0, stdout=b'{"page_count": 1, "passages": []}', stderr=b"")

    monkeypatch.setattr(pdf_reader.subprocess, "run", run)
    read_pdf(b"")
    assert "PATH" in {name.upper() for name in seen} and "S3_SECRET_KEY" not in seen


def test_too_much_text_is_refused(monkeypatch):
    monkeypatch.setattr(pdf_reader, "MAX_LETTERS", 10)
    monkeypatch.setattr(pdf_reader, "_limit_memory", lambda most: None)  # not for the test program itself
    done = subprocess.run(
        [sys.executable, "-c", "from app import pdf_reader; pdf_reader.MAX_LETTERS = 10; pdf_reader.main()"],
        input=make_paper().tobytes(), capture_output=True, cwd=pdf_reader.Path(__file__).parents[1],
    )  # fmt: skip
    assert b"too much text" in done.stdout
