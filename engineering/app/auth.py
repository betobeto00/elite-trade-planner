"""Autenticación Supabase y token de sincronización para el modo nube."""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Header
from starlette.concurrency import run_in_threadpool

from app.config import cloud_mode, env_value
from app.db import reset_current_user, set_current_user
from app.errors import ApiError


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def supabase_public_config() -> dict[str, Any]:
    if not cloud_mode():
        return {"mode": "local"}
    return {
        "mode": "cloud",
        "supabase_url": env_value("SUPABASE_URL"),
        "supabase_anon_key": env_value("SUPABASE_ANON_KEY"),
    }


def verify_supabase_token(token: str) -> dict[str, Any]:
    base_url = env_value("SUPABASE_URL")
    anon_key = env_value("SUPABASE_ANON_KEY")
    if not base_url or not anon_key:
        raise ApiError(
            503,
            "AUTH_NOT_CONFIGURED",
            "La autenticación de Supabase no está configurada",
            {},
        )
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/auth/v1/user",
        headers={
            "apikey": anon_key,
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ApiError(401, "UNAUTHORIZED", "Sesión no válida o caducada", {}) from exc
        raise ApiError(502, "AUTH_UNAVAILABLE", "No se pudo validar la sesión", {}) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ApiError(503, "AUTH_UNAVAILABLE", "No se pudo validar la sesión", {}) from exc
    if not isinstance(payload, dict) or not payload.get("id"):
        raise ApiError(401, "UNAUTHORIZED", "Sesión no válida o caducada", {})
    return {"id": str(payload["id"]), "email": payload.get("email")}


async def require_user(
    authorization: Annotated[str | None, Header()] = None,
) -> AsyncIterator[dict[str, Any] | None]:
    """En local no exige sesión; en nube valida el JWT y fija el usuario de RLS."""
    if not cloud_mode():
        yield None
        return
    token = _bearer(authorization)
    if token is None:
        raise ApiError(401, "UNAUTHORIZED", "Falta la sesión de Supabase", {})
    user = await run_in_threadpool(verify_supabase_token, token)
    set_current_user(user["id"])
    try:
        yield user
    finally:
        reset_current_user()


def verify_sync_token(authorization: str | None) -> str:
    """Valida el bearer del agente local y devuelve el user_id configurado."""
    if not cloud_mode():
        raise ApiError(400, "LOCAL_ONLY", "La sincronización remota solo existe en modo nube", {})
    expected = env_value("SYNC_TOKEN")
    user_id = env_value("SYNC_USER_ID")
    if not expected or not user_id:
        raise ApiError(
            503,
            "SYNC_NOT_CONFIGURED",
            "El token o el usuario de sincronización no están configurados",
            {},
        )
    token = _bearer(authorization)
    if token is None or not secrets.compare_digest(token, expected):
        raise ApiError(401, "UNAUTHORIZED", "Token de sincronización no válido", {})
    return user_id
