"""Shared test setup. Tests use their own database and bucket, never the real ones."""

import re
import zlib
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, make_url, text

from app.config import settings

real_url = make_url(settings.database_url)
test_url = real_url.set(database=f"{real_url.database}_test")
# This must happen before app.database is imported, because it connects using this address.
settings.database_url = test_url.render_as_string(hide_password=False)
settings.s3_bucket = f"{settings.s3_bucket}-test"
settings.qdrant_collection = f"{settings.qdrant_collection}-test"

from app import embeddings, llm, vectors_qdrant, worker  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.online import close_tables  # noqa: E402
from app.pdf_text import parse_pdf  # noqa: E402
from app.storage import s3  # noqa: E402
from app.vectors_postgres import make_table  # noqa: E402
from app.worker import celery_app  # noqa: E402

# Tests run background jobs right away, in the same process, so no Redis is needed.
celery_app.conf.task_always_eager = True

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """Make a fresh, empty test database once per run, using our real migrations."""
    admin = create_engine(real_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    admin.dispose()
    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
    if settings.online:
        make_table()
        close_tables()
    yield
    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def test_bucket():
    """Make sure the test bucket exists and holds no files from the last run."""
    if settings.s3_bucket not in [bucket["Name"] for bucket in s3.list_buckets()["Buckets"]]:
        s3.create_bucket(Bucket=settings.s3_bucket)
    for item in s3.list_objects_v2(Bucket=settings.s3_bucket).get("Contents", []):
        s3.delete_object(Bucket=settings.s3_bucket, Key=item["Key"])


@pytest.fixture(scope="session", autouse=True)
def test_collection():
    """Start with no vectors from the last run."""
    if not settings.online:
        vectors_qdrant.client.delete_collection(settings.qdrant_collection)


@pytest.fixture(autouse=True)
def fake_model(monkeypatch):
    """Count words, not meaning. Fast, needs no download, and texts sharing words are still close."""

    def embed(texts):
        result = []
        for text in texts:
            numbers = [0.001] * embeddings.SIZE
            for word in re.findall(r"[a-z]+", text.lower()):
                numbers[zlib.crc32(word.encode()) % embeddings.SIZE] += 1
            result.append(numbers)
        return result

    monkeypatch.setattr(embeddings, "embed_passages", embed)


@pytest.fixture(autouse=True)
def quick_reader(monkeypatch):
    """Read PDFs right here. Starting the separate program each time is slow; test_pdf_reader.py tests that one."""
    monkeypatch.setattr(worker, "read_pdf", parse_pdf)


@pytest.fixture(autouse=True)
def fake_gemini(monkeypatch):
    """Tests never reach Google. A test sets .reply (a response, or a function that makes one), and .requests holds what was sent."""

    class Fake:
        def __init__(self):
            self.reply, self.requests = httpx.Response(500), []

        def handle(self, request):
            self.requests.append(request)
            return self.reply(request) if callable(self.reply) else self.reply

    fake = Fake()
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    monkeypatch.setattr(llm, "client", httpx.Client(transport=httpx.MockTransport(fake.handle)))
    monkeypatch.setattr(llm, "RETRY_AFTER", 0)
    return fake


@pytest.fixture(autouse=True)
def empty_tables():
    """Start every test with no data."""
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, papers, leftovers, counters CASCADE"))


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sign_in(client):
    """Create an account, sign in, and return the headers and the user's id."""

    def _sign_in(email):
        details = {"email": email, "password": PASSWORD}
        user = client.post("/api/v1/auth/register", json=details).json()
        token = client.post("/api/v1/auth/login", json=details).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}, user["id"]

    return _sign_in
