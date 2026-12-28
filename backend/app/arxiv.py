"""Everything that talks to arXiv. Only arXiv's own address is ever contacted."""

import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO

import httpx
from defusedxml import ElementTree

from app.pdf import MAX_PDF_BYTES

SECONDS_BETWEEN_REQUESTS = 3  # arXiv asks automated tools to go no faster than this.
MAX_DOWNLOAD_SECONDS = 60

# New ids look like 1706.03762 and old ones like math/0309136. Both may end in a version, such as v7.
ARXIV_ID = re.compile(r"(?P<id>[0-9]{4}\.[0-9]{4,5}|[a-z-]+(?:\.[A-Z]{2})?/[0-9]{7})(?:v(?P<version>[1-9][0-9]{0,2}))?")
ARXIV_PREFIX = re.compile(r"(?:arxiv:|(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html)/)", re.I)
ATOM = "{http://www.w3.org/2005/Atom}"

client = httpx.Client(base_url="https://export.arxiv.org", timeout=15, follow_redirects=False)
_turn = threading.Lock()
_last_request = 0.0


class ArxivNotFound(Exception):
    """arXiv has no such paper, version or PDF."""


class ArxivUnavailable(Exception):
    """arXiv is down, slow, busy or sent something we cannot use."""


@dataclass
class ArxivPaper:
    arxiv_id: str
    latest_version: int
    title: str
    authors: list[str]
    abstract: str
    published_at: datetime


def parse_arxiv_id(text: str) -> tuple[str, int | None]:
    """Turn an id or arXiv link into (id, version). Anything else raises ValueError."""
    text = ARXIV_PREFIX.sub("", text.strip(), count=1)
    text = re.split(r"[?#]", text)[0].removesuffix("/").removesuffix(".pdf")
    match = ARXIV_ID.fullmatch(text)
    if match is None:
        raise ValueError("Enter an arXiv ID such as 1706.03762, or a link to a paper on arxiv.org")
    return match["id"], int(match["version"]) if match["version"] else None


def _wait_for_turn() -> None:
    """Send one request at a time, spaced out, however many users are importing."""
    global _last_request
    if not _turn.acquire(timeout=20):
        raise ArxivUnavailable
    try:
        time.sleep(max(0.0, _last_request + SECONDS_BETWEEN_REQUESTS - time.monotonic()))
        _last_request = time.monotonic()
    finally:
        _turn.release()


def fetch_details(arxiv_id: str) -> ArxivPaper:
    """Get the public details of a paper's latest version."""
    _wait_for_turn()
    try:
        reply = client.get("/api/query", params={"id_list": arxiv_id}).raise_for_status()
        entry = ElementTree.fromstring(reply.content).find(f"{ATOM}entry")
        if entry is None:
            raise ArxivNotFound
        # arXiv's own spelling of the id, for example http://arxiv.org/abs/1706.03762v7
        base_id, version = parse_arxiv_id(entry.findtext(f"{ATOM}id"))
        return ArxivPaper(
            arxiv_id=base_id,
            latest_version=version or 1,
            title=_tidy(entry.findtext(f"{ATOM}title")),
            authors=[_tidy(name.text) for name in entry.iterfind(f"{ATOM}author/{ATOM}name")],
            abstract=_tidy(entry.findtext(f"{ATOM}summary")),
            published_at=datetime.fromisoformat(entry.findtext(f"{ATOM}published")),
        )
    except (httpx.HTTPError, ElementTree.ParseError, ValueError, TypeError, AttributeError) as error:
        raise ArxivUnavailable from error


def download_pdf(arxiv_id: str, version: int, file: BinaryIO) -> None:
    """Copy the PDF into file, stopping if it is too large or too slow."""
    _wait_for_turn()
    deadline = time.monotonic() + MAX_DOWNLOAD_SECONDS
    size = 0
    try:
        with client.stream("GET", f"/pdf/{arxiv_id}v{version}") as reply:
            if reply.status_code == 404:
                raise ArxivNotFound
            if reply.status_code != 200:
                raise ArxivUnavailable
            for part in reply.iter_bytes():
                size += len(part)
                if size > MAX_PDF_BYTES or time.monotonic() > deadline:
                    raise ArxivUnavailable
                file.write(part)
    except httpx.HTTPError as error:
        raise ArxivUnavailable from error


def _tidy(text: str) -> str:
    """arXiv wraps long text over several lines. Put it back on one."""
    return " ".join(text.split())
