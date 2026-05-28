"""Auth request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserBrief"


class CreatePATRequest(BaseModel):
    name: str = Field(default="default", max_length=128)
    expires_days: int | None = None


class PATResponse(BaseModel):
    id: uuid.UUID
    name: str
    token: str  # Only shown once at creation
    token_type: str = "pat"
    created_at: datetime


class UserBrief(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    avatar_url: str

    model_config = {"from_attributes": True}


LoginResponse.model_rebuild()
