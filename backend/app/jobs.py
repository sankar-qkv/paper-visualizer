"""What the routes share when they start background work."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from app.models import Job

# Longer than all the retries together. After this, a job was probably lost and may be started again.
LOST_AFTER = timedelta(minutes=15)


def on_its_way(job: Job, lost_after: timedelta = LOST_AFTER) -> bool:
    return job.status in ("queued", "running") and job.updated_at > datetime.now(timezone.utc) - lost_after


def reset(job: Job) -> None:
    """Make a job ready to run from the start."""
    job.status, job.attempts = "queued", 0
    job.error_category = job.error_message = job.completed_at = None
    job.updated_at = func.now()
