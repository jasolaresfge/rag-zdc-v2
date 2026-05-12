"""
Chunker. Estrategia diferenciada por tipo:
  - text/* documentos (PDF/DOCX): chunking por carácter con overlap, partiendo
    por límites de párrafo cuando es posible. Una sección genera 1+ chunks.
  - tabular (Excel/CSV): un chunk por hoja salvo que exceda 2× CHUNK_SIZE.
  - imágenes: el OCR completo cabe en un chunk en la mayoría de los casos.

Cada chunk preserva metadata (page, section, sheet) del LoadedSection origen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .loaders.base_loader import LoadedSection


@dataclass
class Chunk:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class Chunker:
    def __init__(self, size: int = 1000, overlap: int = 200) -> None:
        if overlap >= size:
            raise ValueError("overlap debe ser menor que size")
        self.size = size
        self.overlap = overlap

    def chunk(self, sections: list[LoadedSection], mime_type: str) -> list[Chunk]:
        chunks: list[Chunk] = []
        is_tabular = mime_type in {
            "text/csv",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.ms-excel",
        }
        for section in sections:
            base_meta = {
                "page": section.page,
                "section_title": section.section_title,
                "sheet": section.sheet,
                **section.metadata,
            }
            if is_tabular and len(section.text) <= self.size * 2:
                # Mantener la tabla completa como un solo chunk si cabe.
                chunks.append(Chunk(text=section.text, metadata=base_meta))
                continue
            for piece in self._split_text(section.text):
                chunks.append(Chunk(text=piece, metadata=base_meta))
        return chunks

    def _split_text(self, text: str) -> list[str]:
        text = text.strip()
        if not text:
            return []
        if len(text) <= self.size:
            return [text]

        out: list[str] = []
        start = 0
        n = len(text)
        while start < n:
            end = min(start + self.size, n)
            # Empuja el corte al siguiente límite "natural" si es razonable.
            if end < n:
                hint = text.rfind("\n\n", start, end)
                if hint == -1 or hint - start < self.size // 2:
                    hint = text.rfind(". ", start, end)
                if hint != -1 and hint - start >= self.size // 2:
                    end = hint + 1
            out.append(text[start:end].strip())
            if end >= n:
                break
            start = max(end - self.overlap, start + 1)
        return [c for c in out if c]
