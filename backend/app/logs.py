"""One short line for each request and each job: what it was, how it ended and how long it took.

Never put questions, paper text, titles, emails or tokens in these lines.
"""

import logging
import time
import uuid

from fastapi import Request, Response

from app.models import Job

logger = logging.getLogger("papermotion")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False  # otherwise the worker would write every line twice


async def log_request(request: Request, call_next) -> Response:
    request_id, started, status = uuid.uuid4().hex[:8], time.perf_counter(), 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id  # somebody with a problem can tell us this number
        return response
    finally:
        # The pattern, such as /documents/{document_id}, so the lines of one address can be counted together.
        # An unknown address is not repeated: a visitor can write anything there.
        route = request.scope.get("route")
        path = getattr(route, "path_format", None) or "unknown"
        milliseconds = round((time.perf_counter() - started) * 1000)
        logger.info("request=%s %s %s status=%s ms=%s", request_id, request.method, path, status, milliseconds)


def log_job(job: Job, seconds: float) -> None:
    """seconds: since the worker took the job. "queued" means that it will be tried again."""
    logger.info(
        "job=%s type=%s status=%s attempt=%s seconds=%.1f error=%s",
        job.id, job.job_type, job.status, job.attempts, seconds, job.error_category or "-",
    )  # fmt: skip
