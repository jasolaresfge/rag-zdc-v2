"""Interfaz mínima de origen de datos (Interface Segregation)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterator


@dataclass
class SourceFile:
    """Identifica un archivo en su origen — sin cargarlo aún."""
    identifier: str           # path absoluto o key S3
    file_name: str
    storage_origin: str       # "filesystem" | "s3"
    modified_at: str          # ISO 8601
    size_bytes: int
    bucket: str | None = None
    prefix: str | None = None


class BaseSource(ABC):
    """Solo dos responsabilidades — listar y leer."""

    @abstractmethod
    def list_files(self) -> Iterator[SourceFile]:
        ...

    @abstractmethod
    def read_file(self, file: SourceFile) -> bytes:
        ...
