"""Simple auth routes for development."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Development credentials — any email/password works.
_DEV_TOKEN = "dev-token-12345"


@router.post("/login")
def login(body: dict) -> dict:
    """Accept any email/password and return a development token."""
    return {
        "access_token": _DEV_TOKEN,
        "token_type": "bearer",
    }


@router.get("/me")
def get_me() -> dict:
    return {
        "id": "dev-user",
        "email": "dev@example.com",
        "name": "Developer",
    }
