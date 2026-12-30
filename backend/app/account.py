"""What people can do with their own account: change the password, sign out everywhere, and delete it."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import limits
from app.auth import CurrentUser, get_token
from app.database import get_db
from app.leftovers import clean_up
from app.models import Document, Explanation, Leftover, User, UserSession, Video
from app.schemas import AccountDelete, PasswordChange
from app.security import hash_password, hash_token, verify_password

router = APIRouter(prefix="/api/v1/account", tags=["account"])

Database = Annotated[Session, Depends(get_db)]


def check_password(db: Session, user: User, password: str) -> None:
    """Being signed in is not enough here: it could be someone else at an open laptop."""
    # The same count as signing in, so this page cannot be used to guess the password either.
    limits.count_sign_in(db, user.email)
    db.commit()
    if not verify_password(password, user.password_hash):
        # Not 401, because the person is still signed in.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The password is not right")
    limits.forget_sign_ins(db, user.email)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChange, user: CurrentUser, token: Annotated[str, Depends(get_token)], db: Database):
    """Change the password and sign out all other devices. This one stays signed in."""
    check_password(db, user, data.current_password)
    user.password_hash = hash_password(data.new_password)
    others = UserSession.user_id == user.id, UserSession.token_hash != hash_token(token)
    db.execute(delete(UserSession).where(*others))
    db.commit()


@router.post("/sign-out-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_everywhere(user: CurrentUser, db: Database):
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()


# POST, not DELETE, because the password must be sent along.
@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(data: AccountDelete, user: CurrentUser, db: Database, after: BackgroundTasks):
    """Delete the account and everything in it. This cannot be undone."""
    check_password(db, user, data.password)
    user_id, email = user.id, user.email
    # First the papers, then the user: every other place locks in this order too, so nobody waits in a circle.
    # A worker that is saving something finishes first. After that, nothing new can be added to this account.
    mine = Document.owner_id == user_id
    db.execute(select(Document.id).where(mine).order_by(Document.id).with_for_update())
    db.execute(select(User.id).where(User.id == user_id).with_for_update())

    documents = db.execute(select(Document.id, Document.storage_key).where(mine)).all()
    videos = [video.storage_key for video in db.scalars(select(Video).join(Explanation).join(Document).where(mine))]
    db.add_all(Leftover(kind="file", target=key) for key in (*(d.storage_key for d in documents), *videos))
    db.add_all(Leftover(kind="vectors", target=str(d.id)) for d in documents)
    limits.forget_user(db, user_id, email)
    db.flush()
    db.execute(delete(User).where(User.id == user_id))  # the database deletes all that belongs to it
    db.commit()
    after.add_task(clean_up)
