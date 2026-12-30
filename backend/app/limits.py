"""How often something may be done. The counts are in PostgreSQL, so every program sees the same ones.

A count starts at the first use and is empty again when its time is over.
"""

import hashlib
import math
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import case, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Counter

DAY = timedelta(days=1)  # the longest time of any limit

# For one user, in one day.
DAILY = {"papers": 20, "questions": 100, "overviews": 20, "lessons": 20, "animations": 5}
if settings.online:
    DAILY = {"papers": 5, "questions": 30, "overviews": 5, "lessons": 5, "animations": 5}

# Online, for all people together in one day. The free plans have a limit for the whole app, and Vercel would
# stop it for a month: 15 papers a day need about 2.5 of our 4 hours of processor time.
EVERYBODY = {"papers": 15, "questions": 300, "overviews": 30, "lessons": 30}
DEMO_VISITS, DEMO_VISITS_TIME = 200, timedelta(hours=1)
DEMO_QUESTIONS = 100  # the demo is one account, shared by all its visitors

WRONG_PASSWORDS, WRONG_PASSWORDS_TIME = 10, timedelta(minutes=15)  # for one email
NEW_ACCOUNTS, NEW_ACCOUNTS_TIME = 20, timedelta(hours=1)  # for the whole app


def count_daily(db: Session, user_id: uuid.UUID, what: str, most: int | None = None) -> None:
    """Count one use, or refuse with 429. The caller commits, so a use that fails before that is not counted."""
    _count(db, _daily(user_id, what), most or DAILY[what], DAY, _daily_message(what, most))
    if settings.online and what in EVERYBODY:
        message = f"All visitors together have reached today's limit of {EVERYBODY[what]} {what}."
        _count(db, _everybody(what), EVERYBODY[what], DAY, message)


def check_daily(db: Session, user_id: uuid.UUID, what: str) -> None:
    """Refuse early, before slow work. This does not count: count_daily must still follow."""
    name = _daily(user_id, what)
    full = select(Counter.id).where(
        Counter.name == name, Counter.count >= DAILY[what], Counter.started_at > datetime.now(UTC) - DAY
    )
    if db.scalar(full):
        raise _refuse(db, name, DAY, _daily_message(what))


@contextmanager
def one_question(db: Session, user_id: uuid.UUID, most: int | None = None) -> Iterator[None]:
    """Counted before the LLM works, so many questions at once cannot slip through. No answer, no charge."""
    count_daily(db, user_id, "questions", most)
    db.commit()
    try:
        yield
    except Exception:
        db.rollback()
        names = [_daily(user_id, "questions"), _everybody("questions")]
        db.execute(update(Counter).where(Counter.name.in_(names), Counter.count > 0).values(count=Counter.count - 1))
        db.commit()
        raise


def count_sign_in(db: Session, email: str) -> None:
    """Every try counts as wrong until the password turns out to be right. See forget_sign_ins."""
    message = "Too many wrong passwords."
    _count(db, _sign_in(email), WRONG_PASSWORDS, WRONG_PASSWORDS_TIME, message)


def forget_sign_ins(db: Session, email: str) -> None:
    db.execute(delete(Counter).where(Counter.name == _sign_in(email)))


def forget_user(db: Session, user_id: uuid.UUID, email: str) -> None:
    names = [_sign_in(email), *(_daily(user_id, what) for what in DAILY)]
    db.execute(delete(Counter).where(Counter.name.in_(names)))


def count_new_account(db: Session) -> None:
    _count(db, "new_accounts", NEW_ACCOUNTS, NEW_ACCOUNTS_TIME, "Too many new accounts right now.")


def count_demo_visit(db: Session) -> None:
    _count(db, "demo_visits", DEMO_VISITS, DEMO_VISITS_TIME, "Too many people are looking at the demo right now.")


def remove_old_counts(db: Session) -> None:
    db.execute(delete(Counter).where(Counter.started_at < datetime.now(UTC) - DAY))
    db.commit()


def _daily(user_id: uuid.UUID, what: str) -> str:
    return f"{what}:{user_id}"


def _everybody(what: str) -> str:
    return f"{what}:everybody"


def _daily_message(what: str, most: int | None = None) -> str:
    return f"You have reached today's limit of {most or DAILY[what]} {what}."


def _sign_in(email: str) -> str:
    # Only a fingerprint: people also type emails that have no account here.
    return f"sign_in:{hashlib.sha256(email.encode()).hexdigest()}"


def _count(db: Session, name: str, limit: int, time: timedelta, message: str) -> None:
    now = datetime.now(UTC)
    over = Counter.started_at <= now - time
    # One single command, so two requests at the same moment cannot both get the last place.
    counted = db.scalar(
        insert(Counter)
        .values(name=name, count=1, started_at=now)
        .on_conflict_do_update(
            index_elements=[Counter.name],
            set_={
                "count": case((over, 1), else_=Counter.count + 1),
                "started_at": case((over, now), else_=Counter.started_at),
            },
            where=or_(over, Counter.count < limit),
        )
        .returning(Counter.count)
    )
    if counted is None:
        raise _refuse(db, name, time, message)


def _refuse(db: Session, name: str, time: timedelta, message: str) -> HTTPException:
    started_at = db.scalar(select(Counter.started_at).where(Counter.name == name)) or datetime.now(UTC)
    seconds = max(1, math.ceil((started_at + time - datetime.now(UTC)).total_seconds()))
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"{message} Try again in {_in_words(seconds)}",
        headers={"Retry-After": str(seconds)},
    )


def _in_words(seconds: int) -> str:
    minutes = math.ceil(seconds / 60)
    number, unit = (minutes, "minute") if minutes < 60 else (math.ceil(minutes / 60), "hour")
    return f"{number} {unit}{'' if number == 1 else 's'}"
