"""Local WebUI job runtime and event notifications."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import threading
import time
from typing import Any, Mapping
import uuid

from scopes_tool_core.simulator_backend import SimulatorInstrumentState

from .command_catalog import PC_OUTPUT_COMMAND_IDS
from .command_execution import ScopeSessionCloseError, execute_command


JOB_STATUSES = frozenset({"queued", "running", "completed", "failed", "cancelled"})
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})
# Bound replay for unacknowledged terminal windows and reconnecting clients.
_MONITOR_RECOVERY_SECONDS = 15.0

_RESULT_PROGRESS_COMMANDS = frozenset(
    {
        "sequence",
        "measure-log",
        "measure-until",
        "triggered-measure-loop",
        "capture-batch",
        "capture-until",
        "triggered-capture-series",
    }
)


def _segmented_capture_terminal_status(execution: Mapping[str, Any]) -> str | None:
    result = execution.get("result")
    if not isinstance(result, Mapping):
        return None
    status = result.get("status")
    if status == "completed":
        return "completed"
    if status == "cancelled":
        return "cancelled"
    if status in {"partial", "failed"}:
        return "failed"
    return None


class JobManagerShuttingDown(RuntimeError):
    """Raised when a job is submitted after shutdown has started."""


@dataclass
class Job:
    job_id: str
    command: str
    mode: str
    resource: str | None
    model_id: str | None
    pc_output_dir: str
    parameters: dict[str, Any]
    pc_output_root: Path
    visa_library: str | None = None
    status: str = "queued"
    created_at: str = field(default_factory=lambda: _timestamp())
    started_at: str | None = None
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    artifact_paths: dict[str, Path] = field(default_factory=dict, repr=False)
    cancel_requested: bool = field(default=False, repr=False)
    cleanup_failed: bool = field(default=False, repr=False)
    monitor_updates: list[dict[str, Any]] = field(default_factory=list, repr=False)
    monitor_update_sequence: int = field(default=0, repr=False)
    monitor_release_pending: bool = field(default=False, repr=False)
    monitor_superseded: bool = field(default=False, repr=False)
    monitor_recovery_until: float = field(default=0.0, repr=False)
    monitor_recovery_timer: threading.Timer | None = field(default=None, repr=False)
    monitor_summary: dict[str, Any] | None = field(default=None, repr=False)
    progress: dict[str, Any] | None = field(default=None, repr=False)
    future: Future[Any] | None = field(default=None, repr=False)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    listeners: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = field(
        default_factory=set, repr=False
    )

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Event]:
        listener = (asyncio.get_running_loop(), asyncio.Event())
        with self.lock:
            self.listeners.add(listener)
        try:
            yield listener[1]
        finally:
            with self.lock:
                self.listeners.discard(listener)
                if not self.listeners:
                    if self.monitor_release_pending:
                        self.release_monitor_updates()
                    else:
                        # EOF or disconnect is not a browser acknowledgment.
                        self._reserve_monitor_recovery()
                        self.reclaim_superseded_monitor()

    def reserve_monitor_recovery(self) -> None:
        """Extend the existing replay window for a recovering client."""
        with self.lock:
            self._reserve_monitor_recovery()
            self.reclaim_superseded_monitor()

    def _reserve_monitor_recovery(self) -> None:
        """Set a recovery deadline under the job lock, without starting I/O."""
        if self.command != "capture-monitor" or self.monitor_release_pending:
            return
        if self.status in TERMINAL_STATUSES and not self.monitor_updates:
            return
        self.monitor_recovery_until = time.monotonic() + _MONITOR_RECOVERY_SECONDS

    def retain_monitor_terminal(self) -> None:
        """Give even a late first subscription a bounded terminal replay window."""
        self._reserve_monitor_recovery()
        self.reclaim_superseded_monitor()

    def _expire_monitor_recovery(self) -> None:
        with self.lock:
            self.monitor_recovery_timer = None
            self.reclaim_superseded_monitor()

    def reclaim_superseded_monitor(self) -> None:
        """Release an abandoned terminal window under the job lock."""
        if (
            not self.monitor_superseded
            or self.status not in TERMINAL_STATUSES
            or self.listeners
            or not self.monitor_updates
        ):
            return
        remaining = self.monitor_recovery_until - time.monotonic()
        if remaining <= 0:
            self.release_monitor_updates()
        elif self.monitor_recovery_timer is None:
            # Completion can occur on a worker thread. A daemon timer keeps
            # expiry independent of the request/event loop and server shutdown.
            timer = threading.Timer(remaining, self._expire_monitor_recovery)
            timer.daemon = True
            self.monitor_recovery_timer = timer
            timer.start()

    def release_monitor_updates(self) -> None:
        """Release terminal updates under the job lock after active streams finish."""
        self.monitor_recovery_until = 0.0
        if self.monitor_recovery_timer is not None:
            self.monitor_recovery_timer.cancel()
            self.monitor_recovery_timer = None
        if self.listeners and self.monitor_updates:
            self.monitor_release_pending = True
        else:
            self.monitor_updates.clear()
            self.monitor_release_pending = False

    def notify_update(self) -> None:
        """Wake observers under the job lock without waiting for browser I/O."""
        for loop, event in self.listeners:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                # A closing event loop must not fail instrument execution.
                pass

    def to_payload(
        self, *, after_sequence: int = 0, release_monitor: bool = True
    ) -> dict[str, Any]:
        with self.lock:
            artifacts = [dict(item) for item in self.artifacts]
            for artifact in artifacts:
                artifact["url"] = f"/api/jobs/{self.job_id}/artifacts/{artifact['name']}"
            payload = {
                "job_id": self.job_id,
                "command": self.command,
                "mode": self.mode,
                "resource": self.resource,
                "model_id": self.model_id,
                "pc_output_dir": self.pc_output_dir,
                "parameters": dict(self.parameters),
                "status": self.status,
                "created_at": self.created_at,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "result": self.result,
                "error": self.error,
                "artifacts": artifacts,
            }
            if self.progress is not None:
                payload["progress"] = dict(self.progress)
            if self.command == "capture-monitor":
                # Preserve consuming GET semantics while streams retain the same window.
                retained = (
                    [] if release_monitor and self.monitor_release_pending else self.monitor_updates
                )
                first_sequence = (
                    retained[0]["sequence"]
                    if retained
                    else self.monitor_update_sequence + 1
                )
                # An expired replay window is also a reset for a stale SSE cursor.
                reset = (bool(retained) or not release_monitor) and after_sequence < first_sequence - 1
                updates = (
                    list(retained)
                    if reset
                    else [
                        item
                        for item in retained
                        if item["sequence"] > after_sequence
                    ]
                )
                payload["monitor_runtime"] = {
                    "sequence": self.monitor_update_sequence,
                    "reset": reset,
                    "updates": updates,
                    "summary": dict(self.monitor_summary or {}),
                }
                if release_monitor and self.status in TERMINAL_STATUSES:
                    self.release_monitor_updates()
            return payload


class JobManager:
    """Own WebUI jobs and serialize live or stateful simulated instruments."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._hardware_lock = threading.Lock()
        self._simulator_states: dict[str, SimulatorInstrumentState] = {}
        self._simulator_locks: dict[str, threading.Lock] = {}
        self._pc_output_lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=4,
            thread_name_prefix="scopes-tool-webui-job",
        )
        self._shutdown_started = False
        self._executor_shutdown = False
        self._shutdown_job_ids: set[str] = set()

    def submit(self, request: Mapping[str, Any]) -> Job:
        with self._lock:
            if self._shutdown_started or self._executor_shutdown:
                raise JobManagerShuttingDown(
                    "WebUI job manager is shutting down; new jobs are not accepted."
                )
            if request["command"] == "capture-monitor":
                # Older monitors may still be queued or running. Reclaim their
                # windows when they finish, without discarding active SSE delivery.
                for previous in self._jobs.values():
                    if previous.command != "capture-monitor":
                        continue
                    with previous.lock:
                        previous.monitor_superseded = True
                        previous.reclaim_superseded_monitor()
            job_id = uuid.uuid4().hex
            output_root = Path(request.get("pc_output_dir", "data")).resolve()
            job = Job(
                job_id=job_id,
                command=request["command"],
                mode=request["mode"],
                resource=request.get("resource"),
                visa_library=request.get("visa_library"),
                model_id=request["model_id"],
                pc_output_dir=request.get("pc_output_dir", "data"),
                parameters=dict(request["parameters"]),
                pc_output_root=output_root,
            )
            self._jobs[job.job_id] = job
            job.future = self._executor.submit(self._run, job.job_id)
        return job

    async def shutdown(self, timeout_s: float = 10.0) -> None:
        """Stop admission and wait for owned jobs without interrupting I/O."""
        if timeout_s < 0:
            raise ValueError("shutdown timeout must not be negative")

        with self._lock:
            if self._executor_shutdown:
                return
            self._shutdown_started = True
            self._shutdown_job_ids.update(
                job_id
                for job_id, job in self._jobs.items()
                if job.status not in TERMINAL_STATUSES
            )
            target_job_ids = set(self._shutdown_job_ids)

        for job_id in target_job_ids:
            self.cancel(job_id)

        deadline = time.monotonic() + timeout_s
        while True:
            with self._lock:
                pending_job_ids = set()
                cleanup_failures = set()
                for job_id in target_job_ids:
                    job = self._jobs.get(job_id)
                    if job is None:
                        continue
                    with job.lock:
                        if job.status not in TERMINAL_STATUSES:
                            pending_job_ids.add(job_id)
                        if job.cleanup_failed:
                            cleanup_failures.add(job_id)

            if cleanup_failures:
                failed = ", ".join(sorted(cleanup_failures))
                raise RuntimeError(f"WebUI job cleanup failed during shutdown: {failed}")
            if not pending_job_ids:
                self._executor.shutdown(wait=True)
                with self._lock:
                    self._executor_shutdown = True
                return
            if time.monotonic() >= deadline:
                details = ", ".join(sorted(pending_job_ids))
                raise TimeoutError(f"WebUI job shutdown timed out (pending jobs: {details})")
            await asyncio.sleep(min(0.01, max(0.0, deadline - time.monotonic())))

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> tuple[str, str, bool] | None:
        job = self.get(job_id)
        if job is None:
            return None
        with job.lock:
            if job.status == "queued":
                job.cancel_requested = True
                if job.future is not None:
                    job.future.cancel()
                job.status = "cancelled"
                job.finished_at = _timestamp()
                job.notify_update()
                return "cancelled", "Queued job cancelled.", True
            if job.status == "running":
                job.cancel_requested = True
                return "running", "Cancellation requested; waiting for cleanup.", True
            return job.status, f"Job is already {job.status}.", False

    def _run(self, job_id: str) -> None:
        job = self.get(job_id)
        if job is None:
            return
        with job.lock:
            if job.status != "queued":
                return
            job.status = "running"
            job.started_at = _timestamp()
            job.notify_update()

        try:
            output_lock = (
                self._pc_output_lock
                if job.mode != "dry-run" and job.command in PC_OUTPUT_COMMAND_IDS
                else _NullLock()
            )
            session_lock = (
                self._hardware_lock
                if job.mode == "live" and job.command != "list-resources"
                else self._simulator_lock_for(job.model_id)
                if job.mode == "simulate" and job.model_id is not None
                else _NullLock()
            )
            with output_lock:
                with session_lock:
                    with job.lock:
                        if job.cancel_requested:
                            job.status = "cancelled"
                            job.finished_at = _timestamp()
                            job.notify_update()
                            return
                    simulator_state = (
                        self._simulator_state_for(job.model_id)
                        if job.mode == "simulate" and job.model_id is not None
                        else None
                    )
                    simulator_state_reporter = (
                        (lambda state: self._store_simulator_state(job.model_id, state))
                        if job.mode == "simulate" and job.model_id is not None
                        else None
                    )
                    execution = execute_command(
                        job.command,
                        mode=job.mode,
                        resource=job.resource,
                        visa_library=job.visa_library,
                        model_id=job.model_id,
                        parameters=job.parameters,
                        artifact_dir=job.pc_output_root,
                        stop_requested=lambda: job.cancel_requested,
                        sample_reporter=(
                            (lambda update: self._append_monitor_update(job, update))
                            if job.command == "capture-monitor"
                            else None
                        ),
                        progress_reporter=(
                            (lambda progress: self._set_progress(job, progress))
                            if job.command in _RESULT_PROGRESS_COMMANDS
                            else None
                        ),
                        simulator_state=simulator_state,
                        simulator_state_reporter=simulator_state_reporter,
                    )
                artifacts = self._register_artifacts(job, execution.get("artifacts", []))
            exit_code = execution.get("exit_code", 1)
            public_execution = dict(execution)
            public_execution["artifacts"] = [
                {
                    "kind": item.get("kind", "file"),
                    "name": Path(item["path"]).name,
                }
                for item in execution.get("artifacts", [])
                if isinstance(item, Mapping) and isinstance(item.get("path"), str)
            ]
            with job.lock:
                job.result = public_execution
                job.artifacts = artifacts
                segmented_status = (
                    _segmented_capture_terminal_status(execution)
                    if job.command == "segmented-capture"
                    else None
                )
                if segmented_status is not None:
                    # The Core workflow owns finite-work termination precedence.
                    # A stop requested after completion must not replace a
                    # completed result, and a completed error result must not be
                    # hidden by a late WebUI cancellation flag.
                    job.status = segmented_status
                elif job.cancel_requested:
                    job.status = "cancelled"
                else:
                    job.status = "completed" if exit_code == 0 else "failed"
                if exit_code != 0 and job.status == "failed":
                    job.error = "Core command returned a non-zero exit code."
                job.finished_at = _timestamp()
                job.retain_monitor_terminal()
                job.notify_update()
        except Exception as exc:
            with job.lock:
                job.status = "failed"
                job.error = f"{type(exc).__name__}: {exc}"
                job.cleanup_failed = isinstance(exc, ScopeSessionCloseError)
                job.finished_at = _timestamp()
                job.retain_monitor_terminal()
                job.notify_update()

    def _simulator_lock_for(self, model_id: str) -> threading.Lock:
        with self._lock:
            return self._simulator_locks.setdefault(model_id, threading.Lock())

    def _simulator_state_for(self, model_id: str) -> SimulatorInstrumentState | None:
        with self._lock:
            return self._simulator_states.get(model_id)

    def _store_simulator_state(
        self, model_id: str, state: SimulatorInstrumentState
    ) -> None:
        if state.physical_model_id != model_id:
            raise RuntimeError(
                "Simulator state model does not match the WebUI planning model: "
                f"{state.physical_model_id!r} != {model_id!r}."
            )
        with self._lock:
            self._simulator_states[model_id] = state

    def _register_artifacts(
        self,
        job: Job,
        artifacts: Any,
    ) -> list[dict[str, Any]]:
        if not isinstance(artifacts, list):
            return []
        registered: list[dict[str, Any]] = []
        registered_paths: dict[str, Path] = {}
        root = job.pc_output_root
        for item in artifacts:
            if not isinstance(item, Mapping):
                continue
            raw_path = item.get("path")
            if not isinstance(raw_path, str):
                continue
            path = Path(raw_path).resolve()
            try:
                path.relative_to(root)
            except ValueError:
                continue
            if not path.is_file():
                continue
            name = path.name
            if name in registered_paths:
                suffix = 2
                while True:
                    candidate = f"{path.stem}-{suffix}{path.suffix}"
                    if candidate not in registered_paths:
                        name = candidate
                        break
                    suffix += 1
            registered.append(
                {
                    "name": name,
                    "kind": item.get("kind", "file"),
                    "size": path.stat().st_size,
                }
            )
            registered_paths[name] = path
        with job.lock:
            job.artifact_paths = registered_paths
        return registered

    def _append_monitor_update(
        self,
        job: Job,
        update: Mapping[str, object],
    ) -> None:
        with job.lock:
            job.monitor_update_sequence += 1
            record = {"sequence": job.monitor_update_sequence, **dict(update)}
            job.monitor_updates.append(record)
            dropped = update.get("dropped_capture_count", 0)
            if isinstance(dropped, int) and dropped > 0:
                del job.monitor_updates[: min(dropped, len(job.monitor_updates))]
            job.monitor_summary = {
                key: value
                for key, value in update.items()
                if key not in {"time_s", "channels"}
            }
            job.notify_update()

    def _set_progress(self, job: Job, progress: Any) -> None:
        with job.lock:
            total_count = getattr(progress, "total_count")
            job.progress = {
                "completed_count": int(getattr(progress, "completed_count")),
                "total_count": None if total_count is None else int(total_count),
                "elapsed_seconds": float(getattr(progress, "elapsed_seconds")),
            }
            job.notify_update()

    def artifact_path(self, job_id: str, name: str) -> tuple[Job, Path] | None:
        job = self.get(job_id)
        if job is None:
            return None
        with job.lock:
            registered_path = job.artifact_paths.get(name)
        if registered_path is None:
            return None
        path = registered_path.resolve()
        try:
            path.relative_to(job.pc_output_root)
        except ValueError:
            return None
        if not path.is_file():
            return None
        return job, path


class _NullLock:
    def __enter__(self) -> "_NullLock":
        return self

    def __exit__(self, *_args: Any) -> None:
        return None


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


job_manager = JobManager()
