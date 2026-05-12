"""GET /health — estado de las dependencias externas (con timeouts cortos)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from fastapi import APIRouter

from api.dependencies import (
    get_colivara_client,
    get_s3_client,
    get_sql_client,
    get_vector_store,
)
from api.schemas import HealthCheck, HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter()

_CHECK_TIMEOUT_SECONDS = 3.0


async def _run(check_fn) -> bool:
    """Ejecuta un check síncrono en threadpool con timeout."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(check_fn),
            timeout=_CHECK_TIMEOUT_SECONDS,
        )
    except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
        logger.warning("healthcheck failed/timed out: %s", exc)
        return False


def _check_colivara(client: Optional[Any]) -> bool:
    if client is None:
        return False
    # colivara-py expone list_collections / list_documents según versión.
    for method in ("list_collections", "health_check"):
        fn = getattr(client, method, None)
        if callable(fn):
            try:
                fn()
                return True
            except Exception:  # noqa: BLE001
                return False
    return False


def _check_s3(client: Optional[Any]) -> bool:
    if client is None:
        return False
    try:
        client.list_buckets()
        return True
    except Exception:  # noqa: BLE001
        return False


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    sql = get_sql_client()
    vstore = get_vector_store()
    colivara = get_colivara_client()
    s3 = get_s3_client()

    sql_ok, vector_ok, colivara_ok, s3_ok = await asyncio.gather(
        _run(sql.healthcheck),
        _run(vstore.healthcheck),
        _run(lambda: _check_colivara(colivara)),
        _run(lambda: _check_s3(s3)),
    )

    checks = HealthCheck(
        sql_server=sql_ok,
        vector_store=vector_ok,
        colivara=colivara_ok,
        s3=s3_ok,
    )
    values = list(checks.model_dump().values())
    if all(values):
        status = "ok"
    elif any(values):
        status = "degraded"
    else:
        status = "down"
    return HealthResponse(status=status, checks=checks)
