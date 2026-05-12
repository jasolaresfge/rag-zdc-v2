"""Autenticación por API key vía header `x-api-key`."""
from __future__ import annotations

from secrets import compare_digest

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from config import settings

_api_key_header = APIKeyHeader(name="x-api-key", auto_error=False)


def require_api_key(provided: str | None = Security(_api_key_header)) -> None:
    if not provided or not compare_digest(provided, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )
