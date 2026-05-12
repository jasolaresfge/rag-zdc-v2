"""Origen filesystem: directorios Linux configurables (LOCAL_DIRECTORIES)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .base_source import BaseSource, SourceFile

logger = logging.getLogger(__name__)


class FilesystemSource(BaseSource):
    def __init__(self, directories: list[str], allowed_extensions: tuple[str, ...]) -> None:
        self.directories = directories
        self.allowed_extensions = tuple(e.lower() for e in allowed_extensions)

    def list_files(self) -> Iterator[SourceFile]:
        if not self.directories:
            logger.warning(
                "FilesystemSource sin directorios configurados (LOCAL_DIRECTORIES vacío)"
            )
            return
        for d in self.directories:
            root = Path(d).expanduser()
            if not root.exists():
                logger.warning("Directorio configurado no existe: %s", d)
                continue
            scanned = 0
            matched = 0
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                scanned += 1
                if not path.name.lower().endswith(self.allowed_extensions):
                    continue
                matched += 1
                stat = path.stat()
                yield SourceFile(
                    identifier=str(path.resolve()),
                    file_name=path.name,
                    storage_origin="filesystem",
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                    size_bytes=stat.st_size,
                )
            logger.info(
                "Scanned %s — %d files total, %d matched supported extensions %s",
                root, scanned, matched, self.allowed_extensions,
            )

    def read_file(self, file: SourceFile) -> bytes:
        with open(file.identifier, "rb") as f:
            return f.read()
