from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import limits
from app.config import settings
from app.database import get_db
from app.models import User, UserSession
from app.schemas import LoginRequest, MeResponse, RegisterRequest, TokenResponse, UserResponse
from app.security import hash_password, hash_token, new_token, verify_password

SESSION_LIFETIME = timedelta(days=7)
DEMO_LIFETIME = timedelta(hours=6)
# What the demo may do besides reading. Neither of them saves anything.
DEMO_MAY = ("/ask", "/search")

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)


def unauthorized(message: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, message, headers={"WWW-Authenticate": "Bearer"})


def get_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    """Read the token from the "Authorization: Bearer <token>" header."""
    if credentials is None:
        raise unauthorized("Not signed in")
    return credentials.credentials


def find_user(token: str, db: Session) -> User:
    user = db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == hash_token(token), UserSession.expires_at > datetime.now(UTC))
    )
    if user is None:
        raise unauthorized("Invalid or expired token")
    return user


def is_demo(user: User) -> bool:
    return settings.demo_email is not None and user.email == settings.demo_email


def get_current_user(
    request: Request, token: Annotated[str, Depends(get_token)], db: Annotated[Session, Depends(get_db)]
) -> User:
    """Find who is asking. Every private route depends on this, so here the demo is kept from changing anything."""
    user = find_user(token, db)
    if is_demo(user) and request.method not in ("GET", "HEAD") and not request.url.path.endswith(DEMO_MAY):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The demo is only for looking around. Create a free account for this")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("/me", response_model=MeResponse)
def me(user: CurrentUser):
    known = UserResponse.model_validate(user).model_dump()
    return MeResponse(**known, is_demo=is_demo(user), can_make_videos=not settings.online)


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
    return start_session(db, user, SESSION_LIFETIME)


@router.post("/demo", response_model=TokenResponse)
def open_demo(db: Annotated[Session, Depends(get_db)]):
    """Look around without an account. Everybody shares one account that cannot change anything."""
    demo = select(User).where(User.email == settings.demo_email)
    if settings.demo_email is None or (user := db.scalar(demo)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There is no demo")
    limits.count_demo_visit(db)
    return start_session(db, user, DEMO_LIFETIME)


def start_session(db: Session, user: User, lifetime: timedelta) -> TokenResponse:
    now = datetime.now(UTC)
    token = new_token()
    expires_at = now + lifetime
    # Tidy up this user's old sessions, then save the new one.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    db.add(UserSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires_at))
    db.commit()
    return TokenResponse(access_token=token, expires_at=expires_at)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(token: Annotated[str, Depends(get_token)], db: Annotated[Session, Depends(get_db)]):
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    db.commit()
