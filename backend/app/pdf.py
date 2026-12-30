import hashlib
from pathlib import PurePath
from typing import BinaryIO

from pypdf import PdfReader

from app.config import settings

# Online there is only 1 GB for all papers. Uploads must be even smaller there: Vercel refuses more than 4.5 MB.
MAX_PDF_BYTES = (20 if settings.online else 50) * 1024 * 1024


class InvalidPdf(Exception):
    """The message is safe to show to the user."""


def check_pdf(file: BinaryIO) -> None:
    """Make sure the file really is a PDF we can open. Its name proves nothing."""
    file.seek(0)
    if b"%PDF-" not in file.read(1024):
        raise InvalidPdf("This file is not a PDF")
    file.seek(0)
    try:
        reader = PdfReader(file)
        locked = reader.is_encrypted and not reader.decrypt("")
        page_count = 0 if locked else len(reader.pages)
    except Exception:  # A damaged PDF can fail in many different ways.
        raise InvalidPdf("This PDF is damaged and cannot be opened") from None
    if locked:
        raise InvalidPdf("This PDF needs a password")
    if page_count == 0:
        raise InvalidPdf("This PDF has no pages")


def hash_file(file: BinaryIO) -> str:
    """Fingerprint the contents. The same file always gives the same result."""
    file.seek(0)
    return hashlib.file_digest(file, "sha256").hexdigest()


def clean_title(text: str | None, is_filename: bool = False) -> str:
    """Remove hidden characters and extra spaces. A file name also loses its ending."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text or "").split())
    return (PurePath(text).stem if is_filename else text)[:300]
