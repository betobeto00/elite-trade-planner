"""Endpoints públicos de configuración de sesión y usuario autenticado."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.auth import require_user, supabase_public_config
from app.config import cloud_mode

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/auth/config")
def get_auth_config() -> dict[str, Any]:
    return supabase_public_config()


@router.get("/me")
def get_me(user: Annotated[dict[str, Any] | None, Depends(require_user)]) -> dict[str, Any]:
    if not cloud_mode():
        return {"mode": "local", "user": None}
    return {
        "mode": "cloud",
        "user": {
            "id": user["id"] if user else None,
            "email": user.get("email") if user else None,
        },
    }
