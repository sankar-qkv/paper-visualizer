"""Fills the demo with one paper: reads it, and makes its overview, its lessons and their videos.

The owner runs this on their own PC, which has Docker for the videos. The results go to the app online:

    $env:PAPERMOTION_ENV=".env.online"; ..\\venv\\Scripts\\python.exe -m app.demo 2401.01234 "first concept" "second concept"

Everybody can open the demo without an account. So only use papers whose license allows showing them, such as CC BY.
Safe to repeat: what is already there is not made again.
"""

import sys

from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analyses import show, start_analysis
from app.config import settings
from app.database import SessionLocal
from app.explanations import start_explanation
from app.models import Document, Explanation, User, Video
from app.papers import import_from_arxiv
from app.schemas import ArxivImportRequest, ExplanationCreate
from app.security import hash_password, new_token
from app.videos import start_animation
from app.work import TASKS, do_waiting_jobs
from app.worker import make_animation_job

EVERYTHING = {**TASKS, "make_animation": make_animation_job}
PATIENCE = 1800  # seconds for all waiting jobs


def demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == settings.demo_email))
    if user is None:
        # Nobody knows this password, so nobody can sign in with it.
        user = User(email=settings.demo_email, password_hash=hash_password(new_token()))
        db.add(user)
        db.commit()
    return user


def work_until_done() -> None:
    do_waiting_jobs(EVERYTHING, start_until=PATIENCE)


def fill(arxiv_id: str, concepts: list[str]) -> list[str]:
    """Returns what did not work."""
    problems = []
    with SessionLocal() as db:
        document_id = import_from_arxiv(ArxivImportRequest(arxiv_id=arxiv_id), demo_user(db), db, Response()).id
        work_until_done()
        document = db.get(Document, document_id, populate_existing=True)
        if document.status != "ready":
            return [f"The paper: {document.failure_reason}"]
        print(f"Read: {document.title}")

        if show(db, document).status != "succeeded":
            start_analysis(document, db)
            work_until_done()
            db.rollback()
        overview = show(db, document)
        if overview.status != "succeeded":
            problems.append(f"The overview: {overview.failure_reason}")

        for concept in concepts:
            lesson_id = start_explanation(document, ExplanationCreate(concept=concept), db, Response()).id
            work_until_done()
            db.rollback()
            lesson = db.get(Explanation, lesson_id, populate_existing=True)
            if lesson.status != "succeeded":
                problems.append(f"The lesson about {concept}: {lesson.failure_reason}")
                continue
            start_animation(lesson, db, Response())
            work_until_done()
            db.rollback()
            video = db.scalar(select(Video).where(Video.explanation_id == lesson_id).execution_options(populate_existing=True))
            db.refresh(video.job)
            print(f"{concept}: lesson ready, video {video.status}")
            if video.status != "succeeded":
                problems.append(f"The video about {concept}: {video.failure_reason}")
    return problems


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('Use: python -m app.demo ARXIV_NUMBER "concept" "another concept"')
    if not (settings.online and settings.demo_email):
        sys.exit("This is only for the app online. Set PAPERMOTION_ENV to .env.online, with ONLINE and DEMO_EMAIL in it.")
    try:
        problems = fill(sys.argv[1], sys.argv[2:])
    except HTTPException as error:
        sys.exit(error.detail)
    sys.exit("\n".join(["This did not work. You may run it again:", *problems]) if problems else 0)


if __name__ == "__main__":
    main()
