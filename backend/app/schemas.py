import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    """What the client must send to sign in."""

    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class RegisterRequest(LoginRequest):
    """The same fields as signing in, but a new password must be long enough."""

    password: str = Field(min_length=12, max_length=128)


class TokenResponse(BaseModel):
    """The only time the real token is ever shown."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class UserResponse(BaseModel):
    """What we send back. The password and its hash are left out on purpose."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    created_at: datetime
