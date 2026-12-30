"""Starts an empty PaperMotion for measuring: its own database, storage, Redis and Qdrant, removed afterwards.

Use it before anything from "app" is imported, because the app reads its settings once. Your real papers are never used.
"""

import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

PREFIX = "papermotion-eval-"
# Outside the project, like the AI models. The papers are downloaded once, from arXiv.
PAPERS_FOLDER = Path.home() / ".cache" / "papermotion-evals"
VERSIONS = {"1706.03762": 7, "1512.03385": 1, "1602.03837": 1}
PASSWORD = "correct horse battery"


@contextmanager
def empty_papermotion() -> Iterator[None]:
    _remove()
    password = secrets.token_hex(12)
    try:
        database = _start(
            "db", 5432, "postgres:18", f"POSTGRES_PASSWORD={password}", "POSTGRES_USER=eval", "POSTGRES_DB=eval"
        )
        redis = _start("redis", 6379, "redis:8")
        qdrant = _start("qdrant", 6333, "qdrant/qdrant:v1.21.0", "QDRANT__TELEMETRY_DISABLED=true")
        keys = ("AWS_ACCESS_KEY_ID=eval", f"AWS_SECRET_ACCESS_KEY={password}", "S3_BUCKET=eval")
        mini = ("mini", "-dir=/data", "-webdav=false", "-admin.ui=false")
        storage = _start("storage", 8333, "chrislusf/seaweedfs:4.59", *keys, command=mini)
        os.environ.update(
            DATABASE_URL=f"postgresql+psycopg://eval:{password}@127.0.0.1:{database}/eval",
            REDIS_URL=f"redis://127.0.0.1:{redis}/0",
            QDRANT_URL=f"http://127.0.0.1:{qdrant}",
            S3_ENDPOINT_URL=f"http://127.0.0.1:{storage}",
            S3_ACCESS_KEY="eval",
            S3_SECRET_KEY=password,
            S3_BUCKET="eval",
        )
        _wait(lambda: _docker("exec", f"{PREFIX}db", "pg_isready", "-U", "eval", "-h", "127.0.0.1", check=False))
        _wait(lambda: httpx.get(f"http://127.0.0.1:{storage}/healthz").status_code == 200)

        from alembic import command
        from alembic.config import Config

        command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
        yield
    finally:
        _remove()


def paper_files() -> dict[str, bytes]:
    from app import arxiv

    PAPERS_FOLDER.mkdir(parents=True, exist_ok=True)
    files = {}
    for id_, version in VERSIONS.items():
        path = PAPERS_FOLDER / f"{id_}v{version}.pdf"
        if not path.exists():
            print(f"Downloading {id_} from arXiv")
            part = path.with_suffix(".part")
            with part.open("wb") as file:
                arxiv.download_pdf(id_, version, file)
            part.replace(path)
        files[id_] = path.read_bytes()
    return files


def add_papers() -> tuple[str, dict[str, str]]:
    """Read the papers the same way as the app does. Returns the user's id, and the document id of each paper."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.worker import celery_app

    celery_app.conf.task_always_eager = True  # do the work right here, without a worker
    client, documents = TestClient(app), {}
    details = {"email": "eval@example.com", "password": PASSWORD}
    user = client.post("/api/v1/auth/register", json=details).json()["id"]
    headers = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json=details).json()['access_token']}"}
    for id_, data in paper_files().items():
        document = client.post("/api/v1/documents", headers=headers, files={"file": (f"{id_}.pdf", data)}).json()["id"]
        state = client.get(f"/api/v1/documents/{document}", headers=headers).json()
        assert state["status"] == "ready", state
        documents[id_] = document
    return user, documents


def _start(name: str, port: int, image: str, *variables: str, command: tuple[str, ...] = ()) -> int:
    values = [part for variable in variables for part in ("-e", variable)]
    _docker("run", "-d", "--rm", "--name", PREFIX + name, "-p", f"127.0.0.1::{port}", *values, image, *command)
    return int(_docker("port", PREFIX + name, str(port)).split(":")[-1])


def _docker(*arguments: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *arguments], capture_output=True, text=True)
    if check and done.returncode:
        raise SystemExit(f"docker {arguments[0]} did not work: {done.stderr}")
    return done.stdout.strip() if done.returncode == 0 else ""


def _remove() -> None:
    if names := _docker("ps", "-aq", "--filter", f"name=^{PREFIX}").split():
        _docker("rm", "-f", "-v", *names)


def _wait(is_ready, seconds: int = 60) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if is_ready():
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("A service did not start")
