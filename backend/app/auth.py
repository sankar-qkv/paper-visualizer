from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import limits
from app.database import get_db
from app.models import User, UserSession
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.security import hash_password, hash_token, new_token, verify_password

SESSION_LIFETIME = timedelta(days=7)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


def unauthorized(message: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, message, headers={"WWW-Authenticate": "Bearer"})


def get_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    """Read the token from the "Authorization: Bearer <token>" header."""
    if credentials is None:
        raise unauthorized("Not signed in")
    return credentials.credentials


def get_current_user(
    token: Annotated[str, Depends(get_token)], db: Annotated[Session, Depends(get_db)]
) -> User:
    """Find who is asking. Every private route depends on this."""
    user = db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == hash_token(token), UserSession.expires_at > datetime.now(UTC))
    )
    if user is None:
        raise unauthorized("Invalid or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser):
    return user


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, db: Annotated[Session, Depends(get_db)]):
    user = User(email=data.email, password_hash=hash_password(data.password))
    limits.count_new_account(db)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # The database refused the row because this email is already in use.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This email is already registered") from None
    return user


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    # Saved before the password is checked, so many tries at the same moment are all counted.
    limits.count_sign_in(db, data.email)
    db.commit()
    user = db.scalar(select(User).where(User.email == data.email))
    if not verify_password(data.password, user.password_hash if user else None):
        raise unauthorized("Incorrect email or password")

    limits.forget_sign_ins(db, data.email)
    now = datetime.now(UTC)
    token = new_token()
    expires_at = now + SESSION_LIFETIME
    # Tidy up this user's old sessions, then save the new one.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    db.add(UserSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires_at))
    db.commit()
    return TokenResponse(access_token=token, expires_at=expires_at)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(token: Annotated[str, Depends(get_token)], db: Annotated[Session, Depends(get_db)]):
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    db.commit()
