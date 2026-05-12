"""POST /ingest — dispara indexación (full o incremental)."""
from __future__ import annotations

import threading  # [FIX-INGEST]
import uuid  # [FIX-INGEST]
from dataclasses import asdict, dataclass, field  # [FIX-INGEST]
from datetime import datetime, timezone  # [FIX-INGEST]
from typing import Literal, Optional  # [FIX-INGEST]

from fastapi import APIRouter, Depends, HTTPException, Query  # [FIX-INGEST]

from api.dependencies import get_orchestrator
from api.schemas import IngestRequest, IngestResponse
from api.security import require_api_key
from ingestion.orchestrator import IngestionOrchestrator

router = APIRouter(dependencies=[Depends(require_api_key)])


# [FIX-INGEST] Registro en memoria de jobs. stdlib only (sin Redis/Celery).
@dataclass
class _JobState:
    job_id: str
    status: Literal["running", "done", "error"] = "running"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: Optional[str] = None
    stats: Optional[dict] = None
    error: Optional[str] = None


_JOBS: dict[str, _JobState] = {}  # [FIX-INGEST]
_JOBS_LOCK = threading.Lock()  # [FIX-INGEST]
_MAX_JOBS_RETAINED = 50  # [FIX-INGEST] cap simple para no crecer sin límite


def _run_job(  # [FIX-INGEST]
    job_id: str,
    orchestrator: IngestionOrchestrator,
    source: str,
    directory: Optional[str],
    incremental: bool,
) -> None:
    try:
        stats = orchestrator.run(source=source, directory=directory, incremental=incremental)
        with _JOBS_LOCK:
            st = _JOBS[job_id]
            st.status = "done"
            st.stats = stats.__dict__
            st.finished_at = datetime.now(timezone.utc).isoformat()
    except Exception as exc:  # noqa: BLE001
        with _JOBS_LOCK:
            st = _JOBS[job_id]
            st.status = "error"
            st.error = f"{type(exc).__name__}: {exc}"
            st.finished_at = datetime.now(timezone.utc).isoformat()


def _gc_jobs() -> None:  # [FIX-INGEST]
    with _JOBS_LOCK:
        if len(_JOBS) <= _MAX_JOBS_RETAINED:
            return
        finished = [j for j in _JOBS.values() if j.status != "running"]
        finished.sort(key=lambda j: j.finished_at or "")
        for j in finished[: len(_JOBS) - _MAX_JOBS_RETAINED]:
            _JOBS.pop(j.job_id, None)


@router.post("/ingest")
async def ingest(
    payload: IngestRequest,
    orchestrator: IngestionOrchestrator = Depends(get_orchestrator),
    wait: bool = Query(False, description="Si true, ejecuta síncrono (legacy)."),  # [FIX-INGEST]
):
    # [FIX-INGEST] Modo legacy: comportamiento original con pocos archivos.
    if wait:
        try:
            stats = orchestrator.run(
                source=payload.source,
                directory=payload.directory,
                incremental=payload.incremental,
            )
        except NotImplementedError:
            raise HTTPException(501, "Orchestrator no implementado todavía (esqueleto)")
        return IngestResponse(**stats.__dict__)

    # [FIX-INGEST] Modo background: respuesta inmediata + procesamiento en hilo
    # detachado. Evita bloqueo del event loop y kill por timeout de Gunicorn.
    job_id = uuid.uuid4().hex
    with _JOBS_LOCK:
        _JOBS[job_id] = _JobState(job_id=job_id)
    _gc_jobs()

    thread = threading.Thread(
        target=_run_job,
        args=(job_id, orchestrator, payload.source, payload.directory, payload.incremental),
        name=f"ingest-{job_id[:8]}",
        daemon=True,
    )
    thread.start()

    return {"job_id": job_id, "status": "running", "poll": f"/ingest/status/{job_id}"}


@router.get("/ingest/status/{job_id}")  # [FIX-INGEST]
async def ingest_status(job_id: str):
    with _JOBS_LOCK:
        st = _JOBS.get(job_id)
    if st is None:
        raise HTTPException(404, "job_id desconocido (puede haber expirado)")
    return asdict(st)
