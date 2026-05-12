"""
Excel/CSV loader. Cada hoja → una sección; la tabla se serializa a markdown
para que el embedding capture la estructura.
"""
from __future__ import annotations

import io
import logging

import pandas as pd

from .base_loader import BaseLoader, LoadedDocument, LoadedSection

logger = logging.getLogger(__name__)


class ExcelLoader(BaseLoader):
    extensions = (".xlsx", ".xls", ".csv")

    def load(self, file_path: str, raw_bytes: bytes) -> LoadedDocument:
        lower = file_path.lower()
        if lower.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw_bytes))
            sections = [
                LoadedSection(
                    text=_df_to_markdown(df),
                    sheet="(csv)",
                    metadata={"rows": len(df), "cols": len(df.columns)},
                )
            ]
            mime = "text/csv"
        else:
            engine = "openpyxl" if lower.endswith(".xlsx") else "xlrd"
            book = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None, engine=engine)
            sections = []
            for sheet_name, df in book.items():
                if df.empty:
                    continue
                sections.append(
                    LoadedSection(
                        text=_df_to_markdown(df),
                        sheet=sheet_name,
                        metadata={"rows": len(df), "cols": len(df.columns)},
                    )
                )
            mime = (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                if lower.endswith(".xlsx")
                else "application/vnd.ms-excel"
            )

        return LoadedDocument(
            file_path=file_path,
            file_name=file_path.rsplit("/", 1)[-1],
            mime_type=mime,
            sections=sections,
        )


def _df_to_markdown(df: pd.DataFrame, max_rows: int = 500) -> str:
    if len(df) > max_rows:
        df = df.head(max_rows)
    try:
        return df.to_markdown(index=False)
    except Exception:  # noqa: BLE001 — to_markdown requiere `tabulate`; fallback a CSV
        return df.to_csv(index=False)
