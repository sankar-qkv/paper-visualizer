"""How fast is the app when several people use it at the same moment?   python -m evals.load [people] [workers]

Starts the real API and real workers. A stand-in plays Gemini and always needs the same time, so only our own
part is measured. Every person adds one paper, waits until it is read, and then asks questions about it.
"""

import json
import os
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

from evals.questions import ANSWERED
from evals.services import PASSWORD, empty_papermotion, paper_files

PAPER = "1706.03762"
QUESTIONS = 5  # for each person
GEMINI_SECONDS = 1.5
LOGS = Path(__file__).parent / "results"


class Gemini(BaseHTTPRequestHandler):
    """Always answers with the first words of the first passage, which our app accepts as a real quote."""

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        data = json.loads(request["contents"][0]["parts"][0]["text"])
        quote = " ".join(data["passages"][0]["text"].split("\n", 1)[1].split()[:10])
        text = json.dumps({"parts": [{"text": "An answer.", "citations": [{"passage": 1, "quote": quote}]}]})
        time.sleep(GEMINI_SECONDS)
        reply = json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *_):
        pass


def main() -> None:
    people, workers = (int(value) for value in (*sys.argv[1:], *("10", "1")[len(sys.argv) - 1 :]))
    pdf, programs = paper_files()[PAPER], []
    LOGS.mkdir(exist_ok=True)
    with empty_papermotion():
        gemini = ThreadingHTTPServer(("127.0.0.1", 0), Gemini)
        threading.Thread(target=gemini.serve_forever, daemon=True).start()
        os.environ.update(GEMINI_URL=f"http://127.0.0.1:{gemini.server_port}", GEMINI_API_KEY="stand-in")
        port = _free_port()
        try:
            programs.append(_run("api", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log"))
            for n in range(workers):
                worker = ("celery", "-A", "app.worker", "worker", "--pool=solo", "-Q", "ingestion", "-n", f"load{n}@%h")
                programs.append(_run(f"worker{n}", *worker))
            api = f"http://127.0.0.1:{port}/api/v1"
            _wait_for(lambda: httpx.get(f"http://127.0.0.1:{port}/ready", timeout=10).status_code == 200)
            # One paper and one question before the clock starts, so loading the models is not measured.
            use(api, pdf, "first", {}, threading.Barrier(1), 1)
            times: dict[str, list[float]] = {}
            start = threading.Barrier(people, timeout=600)  # never wait forever for someone who failed
            began = time.perf_counter()
            with ThreadPoolExecutor(people) as crowd:
                list(crowd.map(lambda n: use(api, pdf, f"person{n}", times, start, QUESTIONS), range(people)))
            report(people, workers, times, time.perf_counter() - began)
        finally:
            for program in programs:
                _stop(program)


def use(api: str, pdf: bytes, name: str, times: dict, start: threading.Barrier, questions: int) -> None:
    client = httpx.Client(base_url=api, timeout=120)

    def timed(what: str, *request, **data) -> dict:
        began = time.perf_counter()
        reply = client.request(*request, **data)
        times.setdefault(what if reply.is_success else f"{what}: error {reply.status_code}", []).append(
            time.perf_counter() - began
        )
        return reply.json() if reply.is_success else {}

    details = {"email": f"{name}@example.com", "password": PASSWORD}
    client.post("/auth/register", json=details)
    client.headers["Authorization"] = f"Bearer {client.post('/auth/login', json=details).json()['access_token']}"
    start.wait()
    began = time.perf_counter()
    paper = timed("add a paper", "POST", "/documents", files={"file": ("paper.pdf", pdf)})["id"]
    while timed("open the list", "GET", "/documents")["items"][0]["status"] in ("uploaded", "processing"):
        time.sleep(0.5)
    times.setdefault("paper is ready", []).append(time.perf_counter() - began)
    start.wait()  # all start asking together, so that the reading does not slow down the answers
    chat = timed("start a chat", "POST", "/conversations", json={"document_id": paper})["id"]
    for question, _, _ in ANSWERED[PAPER][:questions]:
        # Without a chat, so that each question is one request to Gemini.
        timed("ask a question", "POST", f"/documents/{paper}/ask", json={"question": question})
        timed("open the chat", "GET", f"/conversations/{chat}")


def report(people: int, workers: int, times: dict[str, list[float]], total: float) -> None:
    print(f"\n{people} people at the same moment, {workers} worker(s), Gemini always {GEMINI_SECONDS} s\n")
    print("| What | how often | normal (p50) | slow (p95) | slowest |\n|---|---|---|---|---|")
    for what, values in sorted(times.items()):
        p95 = statistics.quantiles(values, n=20, method="inclusive")[18] if len(values) > 1 else values[0]
        print(f"| {what} | {len(values)} | {statistics.median(values):.2f} s | {p95:.2f} s | {max(values):.2f} s |")
    ready = times["paper is ready"]
    print(f"\nPapers in one hour: {len(ready) / max(ready) * 3600:.0f}. The whole test took {total:.0f} s.")


def _run(name: str, *module: str) -> subprocess.Popen:
    log = (LOGS / f"load-{name}.log").open("w")
    return subprocess.Popen([sys.executable, "-m", *module], stdout=log, stderr=subprocess.STDOUT)


def _stop(program: subprocess.Popen) -> None:
    if sys.platform == "win32":  # Python in a venv is two programs, so stop both
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
    else:
        program.kill()


def _free_port() -> int:
    import socket

    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


def _wait_for(is_ready) -> None:
    end = time.monotonic() + 60
    while time.monotonic() < end:
        try:
            if is_ready():
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("The API did not start")


if __name__ == "__main__":
    main()
