"""Authentication and user management schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterClientRequest(BaseModel):
    """Self-registration schema restricted to the client role."""

    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    employee_code: str | None = Field(default=None, max_length=64)
    department: str | None = Field(default=None, max_length=120)


class AdminCreateUserRequest(BaseModel):
    """Admin-only user creation supporting client, worker, or admin accounts."""

    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Literal["client", "worker", "admin"]
    employee_code: str | None = Field(default=None, max_length=64)
    department: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    """Credentials payload for JWT login."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Public user representation returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: EmailStr
    role: str
    employee_code: str | None = None
    department: str | None = None
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT login/registration response with active user metadata."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserStatusUpdateRequest(BaseModel):
    """Admin toggle for activating or deactivating user accounts."""

    is_active: bool
    reason: str = Field(min_length=3, max_length=500)
