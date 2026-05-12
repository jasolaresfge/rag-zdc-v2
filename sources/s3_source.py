"""
Origen S3.

list_files():
  1. Ejecuta S3_BUCKET_QUERY contra SQL Server → [(bucket, prefix), ...]
  2. boto3.list_objects_v2 paginado sobre cada (bucket, prefix).
read_file():
  Descarga el objeto vía boto3.get_object.
"""
from __future__ import annotations

import logging
from typing import Iterator

from .base_source import BaseSource, SourceFile

logger = logging.getLogger(__name__)


class S3Source(BaseSource):
    def __init__(
        self,
        sql_client,
        bucket_query: str,
        boto_client,
        allowed_extensions: tuple[str, ...],
    ) -> None:
        self.sql_client = sql_client
        self.bucket_query = bucket_query
        self.s3 = boto_client
        self.allowed_extensions = tuple(e.lower() for e in allowed_extensions)

    def list_files(self) -> Iterator[SourceFile]:
        if self.s3 is None:
            logger.warning("S3 client no configurado; omitiendo origen S3")
            return
        try:
            buckets = self.sql_client.query(self.bucket_query)
        except Exception as exc:  # noqa: BLE001
            logger.error("S3_BUCKET_QUERY falló: %s", exc)
            return

        paginator = self.s3.get_paginator("list_objects_v2")
        for row in buckets:
            bucket = row.get("bucket")
            prefix = row.get("prefix") or ""
            if not bucket:
                continue
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for obj in page.get("Contents", []):
                    key = obj["Key"]
                    if key.endswith("/"):
                        continue
                    if not key.lower().endswith(self.allowed_extensions):
                        continue
                    yield SourceFile(
                        identifier=f"s3://{bucket}/{key}",
                        file_name=key.rsplit("/", 1)[-1],
                        storage_origin="s3",
                        modified_at=obj["LastModified"].isoformat(),
                        size_bytes=int(obj.get("Size", 0)),
                        bucket=bucket,
                        prefix=prefix,
                    )

    def read_file(self, file: SourceFile) -> bytes:
        if self.s3 is None or not file.bucket:
            raise RuntimeError(f"S3 no configurado o file.bucket vacío: {file.identifier}")
        key = file.identifier.removeprefix(f"s3://{file.bucket}/")
        resp = self.s3.get_object(Bucket=file.bucket, Key=key)
        return resp["Body"].read()
