"""
Extracción y enriquecimiento de metadatos.

Campos canónicos por chunk (compat con referencia ColiVara):
  - FileId           : UUID estable del archivo
  - NombreArchivo    : nombre original
  - file_path        : ruta absoluta o key S3
  - storage_origin   : "filesystem" | "s3"
  - bucket / prefix  : si storage_origin == "s3"
  - mime_type
  - md5              : para detección de cambios
  - page / sheet / section_title
  - modified_at      : ISO 8601
  - CompanyOwners    : "1,2,5" CSV — control de permisos (compat)
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

# Namespace estable para derivar file_id por (storage_origin, identifier).
_FILE_ID_NAMESPACE = uuid.UUID("a8b4f2cc-8b14-4dcf-9c50-3f8c6e8e1d2a")


def md5_of(raw: bytes) -> str:
    return hashlib.md5(raw).hexdigest()


def derive_file_id(storage_origin: str, identifier: str) -> str:
    """UUID5 estable: el mismo path/key siempre produce el mismo file_id."""
    return str(uuid.uuid5(_FILE_ID_NAMESPACE, f"{storage_origin}::{identifier}"))


_MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}


def guess_mime(file_path: str) -> str:
    lower = file_path.lower()
    for ext, mime in _MIME_BY_EXT.items():
        if lower.endswith(ext):
            return mime
    return "application/octet-stream"


@dataclass
class FileMetadata:
    file_id: str
    file_name: str
    file_path: str
    storage_origin: str
    mime_type: str
    md5: str
    modified_at: str
    bucket: str | None = None
    prefix: str | None = None
    company_owners: str | None = None
