"""
Cliente SQL Server con pool de conexiones (pyodbc).

Pool simple basado en `queue.Queue`: el primer uso crea N conexiones; cada
operación toma una, la usa, y la devuelve. Si la conexión está rota, se
reemplaza al devolverla.
"""
from __future__ import annotations

import logging
import queue
import threading
from contextlib import contextmanager
from typing import Any, Iterator, Optional

import pyodbc

logger = logging.getLogger(__name__)


class SqlClient:
    def __init__(
        self,
        connection_string: str,
        pool_size: int = 5,
        pool_timeout: int = 30,
        pool_recycle: int = 1800,  # reservado para futuras políticas de recycle
    ) -> None:
        self.connection_string = connection_string
        self.pool_size = pool_size
        self.pool_timeout = pool_timeout
        self.pool_recycle = pool_recycle
        self._pool: queue.Queue[pyodbc.Connection] = queue.Queue(maxsize=pool_size)
        self._init_lock = threading.Lock()
        self._initialized = False

    # ---------- pool ----------

    def _open_connection(self) -> pyodbc.Connection:
        return pyodbc.connect(self.connection_string, autocommit=False)

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            for _ in range(self.pool_size):
                self._pool.put(self._open_connection())
            self._initialized = True
            logger.info("SQL pool initialized (size=%d)", self.pool_size)

    @contextmanager
    def _connection(self) -> Iterator[pyodbc.Connection]:
        self._ensure_initialized()
        conn = self._pool.get(timeout=self.pool_timeout)
        broken = False
        try:
            yield conn
        except pyodbc.Error:
            broken = True
            try:
                conn.rollback()
            except pyodbc.Error:
                pass
            raise
        except Exception:
            try:
                conn.rollback()
            except pyodbc.Error:
                pass
            raise
        finally:
            if broken:
                try:
                    conn.close()
                except pyodbc.Error:
                    pass
                self._pool.put(self._open_connection())
            else:
                self._pool.put(conn)

    # ---------- operations ----------

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            if cursor.description is None:
                return []
            cols = [c[0] for c in cursor.description]
            rows = cursor.fetchall()
            return [dict(zip(cols, row)) for row in rows]

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            count = cursor.rowcount
            conn.commit()
            return count

    def healthcheck(self) -> bool:
        try:
            rows = self.query("SELECT 1 AS ok")
            return bool(rows) and rows[0].get("ok") == 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("SQL healthcheck failed: %s", exc)
            return False

    def close(self) -> None:
        """Cierra todas las conexiones del pool."""
        if not self._initialized:
            return
        with self._init_lock:
            while not self._pool.empty():
                conn: Optional[pyodbc.Connection] = None
                try:
                    conn = self._pool.get_nowait()
                except queue.Empty:
                    break
                try:
                    if conn is not None:
                        conn.close()
                except pyodbc.Error:
                    pass
            self._initialized = False
