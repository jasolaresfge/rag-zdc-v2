"""
Selección dinámica de chunks dentro del presupuesto de tokens.

- Dedupe por (file_name, page).
- Re-rank Maximal Marginal Relevance (MMR) sobre similitud léxica simple.
- Truncado por token budget aproximado (~4 chars/token).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class Chunk:
    text: str
    score: float
    metadata: dict[str, Any]


_TOKEN_RE = re.compile(r"[a-záéíóúñü0-9]+", re.IGNORECASE)


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text or "")}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _approx_tokens(text: str) -> int:
    # ~4 chars/token es una aproximación estándar para texto en español/inglés.
    return max(1, len(text or "") // 4)


class ContextEngine:
    def __init__(
        self,
        max_tokens: int = 8000,
        mmr_lambda: float = 0.7,
    ) -> None:
        self.max_tokens = max_tokens
        self.mmr_lambda = mmr_lambda

    def select(self, chunks: list[Chunk], query: str) -> list[Chunk]:
        if not chunks:
            return []

        # 1. Dedupe por (file_name, page) quedándonos con el de mayor score.
        deduped: dict[tuple[Any, Any], Chunk] = {}
        for c in chunks:
            key = (
                c.metadata.get("file_name") or c.metadata.get("document_name"),
                c.metadata.get("page"),
            )
            existing = deduped.get(key)
            if existing is None or c.score > existing.score:
                deduped[key] = c
        candidates = list(deduped.values())

        # 2. MMR re-rank.
        query_tokens = _tokens(query)
        ranked: list[Chunk] = []
        remaining = candidates[:]
        # Pre-tokenizar para no recomputar.
        cache: dict[int, set[str]] = {id(c): _tokens(c.text) for c in remaining}

        while remaining:
            best_idx = 0
            best_score = float("-inf")
            for i, c in enumerate(remaining):
                rel = c.score
                if query_tokens:
                    rel = 0.5 * c.score + 0.5 * _jaccard(query_tokens, cache[id(c)])
                if ranked:
                    div = max(_jaccard(cache[id(c)], cache[id(r)]) for r in ranked)
                else:
                    div = 0.0
                mmr = self.mmr_lambda * rel - (1 - self.mmr_lambda) * div
                if mmr > best_score:
                    best_score = mmr
                    best_idx = i
            ranked.append(remaining.pop(best_idx))

        # 3. Truncar por token budget.
        out: list[Chunk] = []
        used = 0
        for c in ranked:
            cost = _approx_tokens(c.text)
            if used + cost > self.max_tokens and out:
                break
            out.append(c)
            used += cost
        return out
