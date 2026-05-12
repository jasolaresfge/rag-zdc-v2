"""
Memoria de sesión y contexto conversacional.

Backend in-memory thread-safe. Suficiente para una sola instancia; en
producción sustituir por Redis/SQL implementando la misma interfaz.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Turn:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class Session:
    session_id: str
    turns: list[Turn] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class MemoryStore:
    """Backend in-memory; thread-safe vía lock global."""

    def __init__(self, max_turns_per_session: int = 20) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self._max_turns = max_turns_per_session

    def get(self, session_id: str) -> Session:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                sess = Session(session_id=session_id)
                self._sessions[session_id] = sess
            # devolvemos copia superficial para no exponer la lista interna
            return Session(
                session_id=sess.session_id,
                turns=list(sess.turns),
                metadata=dict(sess.metadata),
            )

    def append(self, session_id: str, turn: Turn) -> None:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                sess = Session(session_id=session_id)
                self._sessions[session_id] = sess
            sess.turns.append(turn)
            if len(sess.turns) > self._max_turns:
                sess.turns = sess.turns[-self._max_turns :]
