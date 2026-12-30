"""Says whether the services that we need really work."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import redis
from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.storage import s3

LONGEST = 3  # seconds to wait for all answers

router = APIRouter()
pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ready")


def database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def storage() -> None:
    s3.head_bucket(Bucket=settings.s3_bucket)


def queue() -> None:
    with redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2) as connection:
        connection.ping()


def search() -> None:
    httpx.get(f"{settings.qdrant_url}/readyz", timeout=2).raise_for_status()


CHECKS = {"database": database, "storage": storage}
if not settings.online:
    CHECKS |= {"queue": queue, "search": search}


@router.get("/ready")
def ready(response: Response):
    """/health only says that this program runs. This also asks the services, all at the same time."""
    answers = {name: pool.submit(check) for name, check in CHECKS.items()}
    services = {}
    for name, answer in answers.items():
        try:
            answer.result(timeout=LONGEST)
            services[name] = "ok"
        except Exception:  # the reason could show addresses, so it is not sent
            services[name] = "off"
    if "off" in services.values():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not ready", "services": services}
    return {"status": "ready", "services": services}
