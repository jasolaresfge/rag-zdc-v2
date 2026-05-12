"""Interfaz abstracta de loader (Open/Closed + Liskov)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class LoadedSection:
    """Una unidad de contenido pre-chunking."""
    text: str
    page: int | None = None
    section_title: str | None = None
    sheet: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LoadedDocument:
    file_path: str
    file_name: str
    mime_type: str
    sections: list[LoadedSection]
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseLoader(ABC):
    """Cada implementación procesa UN solo formato (SRP)."""

    #: extensiones (en minúscula, con punto) que este loader maneja
    extensions: tuple[str, ...] = ()

    @abstractmethod
    def load(self, file_path: str, raw_bytes: bytes) -> LoadedDocument:
        """Devuelve el documento normalizado a `LoadedDocument`."""

    def supports(self, file_path: str) -> bool:
        return file_path.lower().endswith(self.extensions)
