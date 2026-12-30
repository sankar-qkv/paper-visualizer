"""Reads a PDF in a separate small program with limits on time and memory.

A harmful PDF can be tiny and still keep the reader busy for hours. The worker cannot stop its own work
in the middle, but it can stop another program. That program also gets no passwords or keys.
"""

import json
import logging
import os
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from app.pdf_text import ParseError, Passage, parse_pdf

logger = logging.getLogger(__name__)

TIME_LIMIT = 120  # seconds
MEMORY_LIMIT = 1024 * 1024 * 1024
# A book of 500 pages has about 1.5 million. More would keep the worker busy for too long afterwards.
MAX_LETTERS = 2_000_000 if "VERCEL" not in os.environ else 400_000  # online, one job has only 5 minutes
TOO_HARD = "This PDF is too complicated to read"

# All that Python needs to start. Everything else, such as our passwords, stays here.
KEEP = {"PATH", "PYTHONPATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "LD_LIBRARY_PATH", "VERCEL"}


@dataclass
class ReadPaper:
    page_count: int
    passages: list[Passage]


def read_pdf(data: bytes) -> ReadPaper:
    try:
        done = subprocess.run(
            [sys.executable, "-m", "app.pdf_reader"],
            input=data,
            capture_output=True,
            timeout=TIME_LIMIT,
            cwd=Path(__file__).parents[1],
            env={name: value for name, value in os.environ.items() if name.upper() in KEEP}
            # On Vercel the packages are not where Python usually looks.
            | {"PYTHONPATH": os.pathsep.join(path for path in sys.path if path)},
        )
    except subprocess.TimeoutExpired:
        raise ParseError(TOO_HARD) from None
    if done.returncode == 1:  # an ordinary Python error, so a mistake in our code
        raise RuntimeError(f"The PDF reader failed: {done.stderr.decode(errors='replace')[-2000:]}")
    if done.returncode != 0:  # it crashed, for example because it had no memory left
        logger.warning("The PDF reader stopped with code %s", done.returncode)
        raise ParseError(TOO_HARD)
    # JSON can only hold plain data. A program that a harmful PDF took over could send nothing dangerous.
    answer = json.loads(done.stdout)
    if "problem" in answer:
        raise ParseError(answer["problem"])
    return ReadPaper(answer["page_count"], [Passage(**passage) for passage in answer["passages"]])


def main() -> None:
    """The small program: the PDF comes in, JSON goes out."""
    _limit_memory(MEMORY_LIMIT)
    # The PDF library may print warnings. Send those to the error channel, so that they cannot mix with the answer.
    answers = os.dup(1)
    os.dup2(2, 1)
    try:
        paper = parse_pdf(sys.stdin.buffer.read())
        if sum(len(passage.text) for passage in paper.passages) > MAX_LETTERS:
            raise ParseError("This PDF has too much text")
        answer = {"page_count": paper.page_count, "passages": [asdict(passage) for passage in paper.passages]}
        output = json.dumps(answer).encode()
    except ParseError as error:
        output = json.dumps({"problem": str(error)}).encode()
    except MemoryError:
        output = json.dumps({"problem": TOO_HARD}).encode()
    with open(answers, "wb") as channel:
        channel.write(output)


def _limit_memory(most: int) -> None:
    """Ask the operating system to give this program no more than this."""
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (most, most))
        return

    # Windows does this with a "job object": a box with rules, which this program steps into.
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("process_time", wintypes.LARGE_INTEGER),
            ("job_time", wintypes.LARGE_INTEGER),
            ("flags", wintypes.DWORD),
            ("min_working_set", ctypes.c_size_t),
            ("max_working_set", ctypes.c_size_t),
            ("active_processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io", ctypes.c_ulonglong * 6),
            ("process_memory", ctypes.c_size_t),
            ("job_memory", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t),
            ("peak_job_memory", ctypes.c_size_t),
        ]

    limit_process_memory, extended_information = 0x100, 9
    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    windows.CreateJobObjectW.restype = windows.GetCurrentProcess.restype = wintypes.HANDLE
    windows.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    windows.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

    box = windows.CreateJobObjectW(None, None)
    rules = Extended(process_memory=most)
    rules.basic.flags = limit_process_memory
    if not (
        box
        and windows.SetInformationJobObject(box, extended_information, ctypes.byref(rules), ctypes.sizeof(rules))
        and windows.AssignProcessToJobObject(box, windows.GetCurrentProcess())
    ):
        raise ctypes.WinError(ctypes.get_last_error())


if __name__ == "__main__":
    main()
