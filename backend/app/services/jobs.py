"""Cola local de jobs persistentes en SQLite con un worker secuencial en hilo daemon."""

from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.db import connection, ensure_db, utc_now_iso

logger = logging.getLogger("etp.jobs")

MAX_JOBS_KEEP = 200
JOB_RETENTION_DAYS = 7
MAX_POLL_COUNTERS = 500

ProgressCallback = Callable[[dict[str, Any]], None]
JobHandler = Callable[[dict[str, Any], ProgressCallback, threading.Event], dict[str, Any]]


class JobCancelled(Exception):
    """El job fue cancelado por el usuario."""


class JobError(Exception):
    """Error controlado de un job: código API estable y mensaje para el usuario."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_handlers: dict[str, JobHandler] = {}
_handlers_lock = threading.Lock()
_queue: queue.Queue[tuple[str, str]] = queue.Queue()
_worker_lock = threading.Lock()
_worker_started = False
_cancel_events: dict[str, threading.Event] = {}
_state_lock = threading.Lock()
_poll_counts: dict[str, int] = {}

MODE_BY_KIND = {"local_loops": "loops"}


def register_handler(kind: str, handler: JobHandler) -> None:
    """Registra el manejador de un tipo de job local."""
    with _handlers_lock:
        _handlers[kind] = handler


def _get_handler(kind: str) -> JobHandler | None:
    with _handlers_lock:
        return _handlers.get(kind)


def _ensure_worker() -> None:
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        thread = threading.Thread(target=_worker_loop, name="etp-jobs", daemon=True)
        thread.start()
        _worker_started = True


def _update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = utc_now_iso()
    assignments = ", ".join(f"{column} = ?" for column in fields)
    with connection() as conn, conn:
        conn.execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            [*fields.values(), job_id],
        )


def cleanup_jobs() -> int:
    """Conserva como máximo los últimos 200 jobs y elimina terminados con más de 7 días."""
    ensure_db()
    cutoff = (datetime.now(UTC) - timedelta(days=JOB_RETENTION_DAYS)).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")
    with connection() as conn, conn:
        cursor = conn.execute(
            "DELETE FROM jobs WHERE status IN ('done','error','cancelled') AND ("
            " created_at < ? OR id NOT IN ("
            "  SELECT id FROM jobs ORDER BY created_at DESC, id DESC LIMIT ?))",
            (cutoff, MAX_JOBS_KEEP),
        )
        return int(cursor.rowcount or 0)


def recover_interrupted_jobs() -> int:
    """Marca como error los jobs que quedaron pendientes o en ejecución tras un reinicio."""
    ensure_db()
    now = utc_now_iso()
    error = json.dumps(
        {
            "code": "INTERRUPTED",
            "message": "Job interrumpido por reinicio del backend; vuelve a lanzarlo.",
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    with connection() as conn, conn:
        cursor = conn.execute(
            "UPDATE jobs SET status = 'error', error = ?, finished_at = ?, updated_at = ?"
            " WHERE status IN ('queued','running')",
            (error, now, now),
        )
    cleanup_jobs()
    return int(cursor.rowcount or 0)


def submit_job(
    kind: str,
    params: dict[str, Any],
    *,
    handler: JobHandler | None = None,
) -> str:
    """Crea un job persistente 'queued' y lo encola para el worker secuencial."""
    if handler is not None:
        register_handler(kind, handler)
    ensure_db()
    job_id = uuid.uuid4().hex
    now = utc_now_iso()
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO jobs(id, kind, status, params_json, progress_json, created_at,"
            " updated_at) VALUES (?, ?, 'queued', ?, ?, ?, ?)",
            (
                job_id,
                kind,
                json.dumps(params, ensure_ascii=False, separators=(",", ":")),
                json.dumps({"stage": "queued"}, separators=(",", ":")),
                now,
                now,
            ),
        )
    with _state_lock:
        _cancel_events[job_id] = threading.Event()
    _ensure_worker()
    _queue.put((job_id, kind))
    return job_id


def _worker_loop() -> None:
    while True:
        job_id, kind = _queue.get()
        try:
            _process_job(job_id, kind)
        except Exception:
            logger.exception("Fallo no controlado procesando job %s", job_id)
        finally:
            _queue.task_done()


def _process_job(job_id: str, kind: str) -> None:
    ensure_db()
    with _state_lock:
        cancel_event = _cancel_events.get(job_id) or threading.Event()
    with connection() as conn:
        row = conn.execute(
            "SELECT status, params_json FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if row is None or row["status"] != "queued" or cancel_event.is_set():
        _finalize_cancelled(job_id)
        _cleanup_state(job_id)
        return

    with connection() as conn, conn:
        cursor = conn.execute(
            "UPDATE jobs SET status = 'running', updated_at = ?, progress_json = ?"
            " WHERE id = ? AND status = 'queued'",
            (
                utc_now_iso(),
                json.dumps({"stage": "starting"}, separators=(",", ":")),
                job_id,
            ),
        )
    if cursor.rowcount == 0:
        _finalize_cancelled(job_id)
        _cleanup_state(job_id)
        return

    try:
        params = json.loads(row["params_json"]) if row["params_json"] else {}
    except ValueError:
        params = {}
    handler = _get_handler(kind)
    if handler is None:
        _update_job(
            job_id,
            status="error",
            error=json.dumps(
                {"code": "INVALID_REQUEST", "message": "Tipo de job desconocido"},
                separators=(",", ":"),
            ),
            finished_at=utc_now_iso(),
        )
        _cleanup_state(job_id)
        return

    progress_state: dict[str, Any] = {"stage": "starting"}

    def progress(update: dict[str, Any]) -> None:
        progress_state.update(update)
        try:
            with connection() as conn, conn:
                conn.execute(
                    "UPDATE jobs SET progress_json = ?, updated_at = ?"
                    " WHERE id = ? AND status = 'running'",
                    (
                        json.dumps(progress_state, ensure_ascii=False, separators=(",", ":")),
                        utc_now_iso(),
                        job_id,
                    ),
                )
        except Exception:
            logger.warning("No se pudo guardar el progreso del job %s", job_id)

    try:
        result = handler(params, progress, cancel_event)
        if cancel_event.is_set():
            raise JobCancelled()
        progress_state["stage"] = "completed"
        _update_job(
            job_id,
            status="done",
            result_json=json.dumps(result, ensure_ascii=False, separators=(",", ":")),
            progress_json=json.dumps(progress_state, ensure_ascii=False, separators=(",", ":")),
            error=None,
            finished_at=utc_now_iso(),
        )
    except JobCancelled:
        _finalize_cancelled(job_id)
    except JobError as exc:
        logger.info("Job %s terminó con error controlado: %s", job_id, exc.message)
        progress_state["stage"] = "error"
        _update_job(
            job_id,
            status="error",
            error=json.dumps(
                {"code": exc.code, "message": exc.message},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            progress_json=json.dumps(progress_state, ensure_ascii=False, separators=(",", ":")),
            finished_at=utc_now_iso(),
        )
    except Exception:
        logger.exception("Job %s falló de forma inesperada", job_id)
        progress_state["stage"] = "error"
        _update_job(
            job_id,
            status="error",
            error=json.dumps(
                {"code": "INTERNAL_ERROR", "message": "Error interno durante el job"},
                separators=(",", ":"),
            ),
            progress_json=json.dumps(progress_state, ensure_ascii=False, separators=(",", ":")),
            finished_at=utc_now_iso(),
        )
    finally:
        _cleanup_state(job_id)
        try:
            cleanup_jobs()
        except Exception:
            logger.warning("No se pudo limpiar jobs antiguos")


def _finalize_cancelled(job_id: str) -> None:
    now = utc_now_iso()
    with connection() as conn, conn:
        conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = COALESCE(finished_at, ?),"
            " updated_at = ? WHERE id = ? AND status IN ('queued','running','cancelled')",
            (now, now, job_id),
        )


def _cleanup_state(job_id: str) -> None:
    with _state_lock:
        _cancel_events.pop(job_id, None)


def _parse_json(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


def _next_poll_count(job_id: str) -> int:
    with _state_lock:
        if len(_poll_counts) > MAX_POLL_COUNTERS:
            _poll_counts.clear()
        count = _poll_counts.get(job_id, 0) + 1
        _poll_counts[job_id] = count
        return count


def get_job(job_id: str) -> dict[str, Any] | None:
    """Devuelve el job con request, effective, progreso y resultado/error."""
    ensure_db()
    with connection() as conn:
        row = conn.execute(
            "SELECT id, kind, status, params_json, result_json, error, progress_json,"
            " created_at, updated_at, finished_at FROM jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    params = _parse_json(row["params_json"])
    if not isinstance(params, dict):
        params = {}
    progress = _parse_json(row["progress_json"])
    if not isinstance(progress, dict):
        progress = {}
    progress["poll_count"] = _next_poll_count(job_id)
    result = _parse_json(row["result_json"])
    error = _parse_json(row["error"])
    if row["error"] and not isinstance(error, dict):
        error = {"code": "INTERNAL_ERROR", "message": str(row["error"])}
    return {
        "job_id": row["id"],
        "status": row["status"],
        "mode": MODE_BY_KIND.get(row["kind"], row["kind"]),
        "progress": progress,
        "request": params.get("request"),
        "effective": params.get("effective"),
        "result": result if row["status"] == "done" else None,
        "error": error if row["status"] == "error" else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "finished_at": row["finished_at"],
    }


def cancel_job(job_id: str) -> dict[str, Any] | None:
    """Cancela un job pendiente/en ejecución (cooperativo). Devuelve el job actualizado."""
    ensure_db()
    with _state_lock:
        cancel_event = _cancel_events.get(job_id)
    if cancel_event is not None:
        cancel_event.set()
    now = utc_now_iso()
    with connection() as conn, conn:
        cursor = conn.execute(
            "UPDATE jobs SET status = 'cancelled', finished_at = ?, updated_at = ?"
            " WHERE id = ? AND status IN ('queued','running')",
            (now, now, job_id),
        )
    if cursor.rowcount == 0:
        with connection() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        raise ValueError(f"El job ya terminó (estado: {row['status']})")
    return get_job(job_id)
