"""
Tool: consultas a SQL Server (metadatos, rutas S3, permisos).

Las queries son enumeradas y parametrizadas — el LLM nunca ejecuta SQL libre.
"""
from __future__ import annotations

import logging
from typing import Any

from storage.sql_client import SqlClient

logger = logging.getLogger(__name__)


class SqlSearchTool:
    name = "sql_search"
    description = (
        "Consulta metadatos estructurados: directorios, propietarios, fechas, "
        "rutas S3 activas. NO usar para contenido de documentos."
    )

    QUERY_KINDS = {
        "active_s3_buckets": "SELECT bucket, prefix FROM zdc_s3_sources WHERE active = 1",
    }

    def __init__(self, sql_client: SqlClient) -> None:
        self.sql_client = sql_client

    def __call__(self, query_kind: str, **params: Any) -> list[dict[str, Any]]:
        if query_kind not in self.QUERY_KINDS:
            raise ValueError(f"query_kind desconocido: {query_kind}")
        sql = self.QUERY_KINDS[query_kind]
        return self.sql_client.query(sql)
