import argparse
from contextlib import contextmanager
import io
import json
from pathlib import Path
import queue
from http.server import ThreadingHTTPServer
import subprocess
import sys
import textwrap
import threading
from urllib import error as urlerror
from urllib import request as urlrequest

import pytest

from scopes_tool_cli import cli, runtime as cli_runtime
from scopes_tool_cli import worker, worker_client
from scopes_tool_cli._worker_commands_trigger import (
    _normalize_trigger_holdoff_worker_arguments,
)
from scopes_tool_cli._worker_commands_workflows import (
    _normalize_segmented_capture_worker_arguments,
)
from scopes_tool_cli.worker_commands import DOMAIN_COMMANDS, arguments_to_argv
from scopes_tool_core.trigger_holdoff import trigger_holdoff_commands, trigger_holdoff_query
from scopes_tool_core.acquisition import (
    acquisition_points_query,
    record_length_query,
    sample_rate_maximum_query,
    sample_rate_query,
)
from scopes_tool_core.capabilities import (
    capabilities_for_model_id,
)
from scopes_tool_core.channel import (
    channel_impedance_command,
    channel_probe_skew_command,
    channel_range_command,
)
from scopes_tool_core.display import (
    display_clear_command,
    display_intensity_query,
    display_persistence_command,
    display_vectors_command,
)
from scopes_tool_core.errors import ParameterValidationError, OscilloscopeError
from scopes_tool_core.idn import parse_idn
from scopes_tool_core.trigger import (
    OPERATION_CONDITION_RUN_MASK,
    force_trigger_command,
    operation_condition_query,
    single_command,
)
from tests.cli._worker_test_support import make_worker_runtime


def _runtime(
    queue_max=32,
    model="keysight-dsox4024a",
):
    return make_worker_runtime(model=model, queue_max=queue_max)


def _live_runtime():
    return make_worker_runtime(mode="live", resource="USB0::FAKE::INSTR", queue_max=32)


def test_worker_maps_single_wait_arguments_to_domain_command():
    parsed = worker.parse_domain_command(
        "single-wait",
        {
            "trigger_timeout_ms": 2500,
            "trigger_poll_interval_ms": 50,
            "force_trigger_on_timeout": True,
        },
        _runtime(),
    )

    assert parsed.command == "single-wait"
    assert parsed.trigger_timeout_ms == 2500
    assert parsed.trigger_poll_interval_ms == 50
    assert parsed.force_trigger_on_timeout is True


@pytest.mark.parametrize(
    ("model", "command", "system_error", "include_status", "outcome"),
    (
        pytest.param(
            "keysight-dsox4024a",
            "single-wait",
            {"code": 0, "message": "No error", "raw": '+0,"No error"', "is_error": False},
            True,
            "natural",
            id="keysight-natural-no-instrument-error",
        ),
        pytest.param(
            "keysight-dsox4024a",
            "single-wait",
            {"code": 0, "message": "No error", "raw": '+0,"No error"', "is_error": False},
            True,
            "timeout",
            id="keysight-timeout-no-instrument-error",
        ),
        pytest.param(
            "keysight-dsox4024a",
            "single-wait",
            {
                "code": -222,
                "message": "Data out of range",
                "raw": '-222,"Data out of range"',
                "is_error": True,
            },
            True,
            "timeout",
            id="keysight-timeout-with-instrument-error",
        ),
        pytest.param(
            "tektronix-tbs2074",
            "single-wait",
            None,
            True,
            "timeout",
            id="tektronix-native-status-unchanged",
        ),
        pytest.param(
            "keysight-dsox4024a",
            "single-wait",
            None,
            False,
            "timeout",
            id="missing-cli-system-error-unchanged",
        ),
        pytest.param(
            "keysight-dsox4024a",
            "identify",
            {"code": 0, "message": "No error", "raw": '+0,"No error"', "is_error": False},
            True,
            None,
            id="other-command-unchanged",
        ),
    ),
)
def test_worker_single_wait_preserves_cli_system_error_in_terminal(
    monkeypatch, model, command, system_error, include_status, outcome
):
    runtime = _runtime(model=model)
    result = (
        {
            "operation": "single-wait",
            "outcome": outcome,
            "timed_out": outcome == "timeout",
        }
        if command == "single-wait"
        else {"idn": {"model_id": model}}
    )
    native_status = {"source": "tektronix-sesr", "is_error": False}
    if model.startswith("tektronix"):
        result["post_command_status"] = native_status
    exit_code = 1 if outcome == "timeout" else 0
    payload = {"ok": exit_code == 0, "result": result, "files": [], "error": None}
    if include_status:
        payload["system_error"] = system_error

    def fake_execute(_parsed, *, stop_requested=None):
        return payload, exit_code

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", fake_execute)
    _, terminal = _execute_worker_job(runtime, command, {})

    assert terminal["state"] == ("failed" if exit_code else "succeeded")
    assert terminal["ok"] is (exit_code == 0)
    assert terminal["exit_code"] == exit_code
    if command == "single-wait":
        assert terminal["result"]["outcome"] == outcome
        assert terminal["result"]["timed_out"] is (outcome == "timeout")
        if include_status:
            assert terminal["result"]["system_error"] == system_error
        else:
            assert "system_error" not in terminal["result"]
        if model.startswith("tektronix"):
            assert terminal["result"]["post_command_status"] == native_status
    else:
        assert terminal["result"] == {"idn": {"model_id": model}}
    assert runtime.status_payload()["last_job"]["result"] == terminal["result"]


@pytest.mark.parametrize(
    ("model", "valid", "system_error", "include_status"),
    (
        pytest.param(
            "keysight-dsox4024a", True,
            {"code": 0, "is_error": False}, True,
            id="keysight-valid",
        ),
        pytest.param(
            "keysight-dsox4024a", False,
            {"code": 0, "is_error": False}, True,
            id="keysight-invalid-sentinel-no-instrument-error",
        ),
        pytest.param(
            "keysight-dsox4024a", False,
            {"code": -222, "is_error": True}, True,
            id="keysight-invalid-with-instrument-error",
        ),
        pytest.param(
            "tektronix-tbs2074", False, None, True,
            id="tektronix-native-status",
        ),
        pytest.param(
            "keysight-dsox4024a", False, None, False,
            id="missing-cli-system-error",
        ),
    ),
)
def test_worker_measure_preserves_cli_system_error_in_terminal(
    monkeypatch, model, valid, system_error, include_status
):
    runtime = _runtime(model=model)
    result = {
        "item": "vpp", "channel": 1, "value": 1.2 if valid else None,
        "unit": "V", "valid": valid,
        "raw_value": "1.2" if valid else "9.9E+37",
        "reason": None if valid else "invalid measurement sentinel",
    }
    if model.startswith("tektronix"):
        result["post_command_status"] = {
            "source": "tektronix-sesr", "complete": True, "is_error": False,
        }
    exit_code = 0 if valid else 1
    payload = {"ok": valid, "result": result, "files": [], "error": None}
    if include_status:
        payload["system_error"] = system_error
    expected_result = {
        **result, **({"system_error": system_error} if include_status else {}),
    }

    def fake_execute(_parsed, *, stop_requested=None):
        return payload, exit_code

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", fake_execute)
    emitted = []
    runtime.emit = lambda event, **values: emitted.append(
        worker._event_payload(runtime, event, **values)
    )
    _, terminal = _execute_worker_job(runtime, "measure", {"channel": 1, "item": "vpp"})
    assert terminal["result"] == expected_result
    assert terminal["state"] == ("succeeded" if valid else "failed")
    assert terminal["ok"] is valid
    assert terminal["exit_code"] == exit_code
    assert (terminal["error"] is None) is valid
    finished = next(event for event in emitted if event["event"] == "job_finished")
    assert finished["result"] == runtime.status_payload()["last_job"]["result"] == expected_result
    assert finished["state"] == terminal["state"]
    assert finished["exit_code"] == exit_code

@pytest.mark.parametrize("model", ("keysight-dsox2004a", "keysight-dsox3024a"))
def test_worker_rejects_record_length_on_unsupported_series(model):
    with pytest.raises(ParameterValidationError, match="4000X"):
        worker.parse_domain_command(
            "record-length",
            {"query": True},
            _runtime(model=model),
        )


def test_live_worker_requires_explicit_resource():
    args = argparse.Namespace(
        simulate=False,
        host="127.0.0.1",
        port=0,
        model="keysight-dsox4024a",
        resource=None,
        queue_max=32,
        format="jsonl",
    )

    with pytest.raises(OscilloscopeError, match="worker --live requires --resource"):
        worker.run_worker(args)


def test_worker_startup_rejects_unregistered_canonical_model_id():
    args = argparse.Namespace(
        simulate=True,
        host="127.0.0.1",
        port=0,
        model="keysight-dsox4054a",
        resource=None,
        queue_max=32,
        format="jsonl",
    )

    with pytest.raises(OscilloscopeError, match="model ID"):
        worker.run_worker(args)


@contextmanager
def _worker_server(runtime):
    server = ThreadingHTTPServer(("127.0.0.1", 0), worker._make_handler(runtime))
    runtime.port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield runtime
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _post_command(runtime, body, *, raw=False, add_schema=True):
    if not raw and add_schema and isinstance(body, dict):
        body = {**body, "schema_version": worker.WORKER_SCHEMA_VERSION}
    data = body if raw else json.dumps(body).encode("utf-8")
    req = urlrequest.Request(
        f"http://127.0.0.1:{runtime.port}/command",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlrequest.urlopen(req, timeout=2) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urlerror.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _wait_event_from_queue(events, event_backlog, name, *, predicate=None, timeout=1):
    import time

    deadline = time.monotonic() + timeout
    while True:
        for index, event in enumerate(event_backlog):
            if event.get("event") != name:
                continue
            if predicate is not None and not predicate(event):
                continue
            return event_backlog.pop(index)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(name)

        try:
            event = events.get(timeout=min(0.2, remaining))
        except queue.Empty:
            continue

        if event.get("event") == name and (
            predicate is None or predicate(event)
        ):
            return event

        event_backlog.append(event)


def _run_fake_worker_lifecycle(script, *, ready_timeout=1):
    events = queue.Queue()
    event_backlog = []
    stderr_lines = []
    ready = None
    summary = None
    workflow_error = None
    proc = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    def read_stdout():
        assert proc.stdout is not None
        for line in proc.stdout:
            events.put(json.loads(line))

    def read_stderr():
        assert proc.stderr is not None
        for line in proc.stderr:
            stderr_lines.append(line.rstrip())

    stdout_thread = threading.Thread(target=read_stdout, daemon=True)
    stderr_thread = threading.Thread(target=read_stderr, daemon=True)
    stdout_thread.start()
    stderr_thread.start()

    try:
        ready = _wait_event_from_queue(events, event_backlog, "ready", timeout=ready_timeout)
        assert ready["event"] == "ready"
    except Exception as exc:
        workflow_error = exc
    finally:
        if ready is not None:
            try:
                summary = _wait_event_from_queue(
                    events,
                    event_backlog,
                    "summary",
                    timeout=1,
                )
            except TimeoutError:
                pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        stdout_thread.join(timeout=1)
        stderr_thread.join(timeout=1)

    workflow_failed = (
        workflow_error is not None
        or ready is None
        or summary is None
        or summary.get("event") != "summary"
        or summary.get("run_id") != ready["run_id"]
        or summary.get("ok") is not True
        or summary.get("failed") != 0
        or summary.get("cancelled") != 0
        or proc.returncode != 0
    )
    if workflow_failed:
        raise RuntimeError(
            "worker workflow failed: "
            f"error={workflow_error!r} "
            f"summary={summary} "
            f"worker.returncode={proc.returncode} "
            f"stderr_tail={stderr_lines[-20:]}"
        )
    return ready, summary, stderr_lines


def test_worker_request_rejects_unknown_top_level_field():
    with pytest.raises(OscilloscopeError, match="unknown request field"):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "identify",
                "arguments": {},
                "extra": True,
            }
        )


def test_worker_request_rejects_unknown_command():
    with pytest.raises(OscilloscopeError, match="unknown command"):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "list-resources",
                "arguments": {},
            }
        )


@pytest.mark.parametrize(
    "body",
    (
        {"command": "identify", "arguments": {}},
        {"schema_version": 1, "command": "identify", "arguments": {}},
        {"schema_version": 2, "command": "identify", "arguments": {}},
        {"schema_version": 3, "command": "identify", "job_id": None},
        *[f'{{"schema_version": {version}, "command": "identify"}}'.encode()
          for version in ('"3"', 'true', '3.0', '3e0')],
        {
            "schema_version": worker.WORKER_SCHEMA_VERSION,
            "command": "identify",
            "arguments": {},
            "context": {},
        },
    ),
)
def test_worker_http_rejects_non_v3_requests_before_side_effects(tmp_path, body, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime, body, add_schema=False, raw=isinstance(body, bytes)
        )

    assert status == 400
    assert payload["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert payload["status"] == "error"
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert runtime.queue.empty()
    assert not any(tmp_path.iterdir())


def test_worker_screenshot_accepts_canonical_hardcopy_arguments():
    parsed = worker.parse_domain_command(
        "screenshot",
        {
            "output": "screen.bmp",
            "format": "bmp8bit",
            "ink_saver": False,
            "palette": "grayscale",
            "layout": "landscape",
        },
        _runtime(),
    )

    assert parsed.format == "bmp8bit"
    assert parsed.ink_saver is False
    assert parsed.palette == "grayscale"
    assert parsed.layout == "landscape"


@pytest.mark.parametrize(
    "arguments",
    [
        {"format": 1},
        {"query_hardcopy": True, "output": "screen.png"},
    ],
)
def test_worker_screenshot_rejects_noncanonical_arguments_before_artifacts(
    tmp_path, arguments
):
    runtime = _runtime()

    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command("screenshot", arguments, runtime)

    assert not any(tmp_path.iterdir())


def test_worker_screenshot_query_has_no_artifact_path():
    parsed = worker.parse_domain_command(
        "screenshot",
        {"query_hardcopy": True},
        _runtime(),
    )

    assert parsed.query_hardcopy is True
    assert worker._planned_artifact_paths(parsed) == []


@pytest.mark.parametrize(
    "command",
    ("holdoff",),
)
def test_worker_request_rejects_trigger_holdoff_command_aliases(command):
    with pytest.raises(OscilloscopeError, match="unknown command"):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": command,
                "arguments": {},
            }
        )


def test_worker_request_rejects_non_object_arguments():
    with pytest.raises(OscilloscopeError, match="arguments"):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "identify",
                "arguments": [],
            }
        )


@pytest.mark.parametrize(
    "command,arguments",
    (
        ("sample-rate", {"query": True}),
        ("acquisition-points", {"query": True}),
        ("force-trigger", {}),
        ("channel-label", {"channel": 1, "text": "Input A"}),
        ("display-clear", {}),
        ("annotation", {"slot": 1, "query": True}),
        ("trigger-edge", {"query": True}),
    ),
)
def test_worker_request_accepts_trigger_and_acquisition_queries(command, arguments):
    assert worker.validate_command_request(
        {
            "schema_version": worker.WORKER_SCHEMA_VERSION,
            "command": command,
            "arguments": arguments,
            "job_id": "job-1",
        }
    ) == (command, arguments, "job-1")


def test_command_acceptance_returns_common_envelope_without_bookkeeping_files(tmp_path):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {"command": "identify", "arguments": {}, "job_id": "job-1"},
        )

    assert status == 202
    assert payload["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert payload["status"] == "accepted"
    assert payload["command"] == "identify"
    assert payload["job_id"] == "job-1"
    assert payload["worker_job_id"]
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


def test_worker_normal_terminal_completion_retains_only_latest_job(tmp_path):
    runtime = _runtime()
    worker_thread = threading.Thread(
        target=worker._job_loop, args=(runtime,), daemon=True
    )
    worker_thread.start()

    with _worker_server(runtime):
        _, first = _post_command(
            runtime, {"command": "identify", "arguments": {}, "job_id": "one"},
        )
        runtime.queue.join()
        _, second = _post_command(
            runtime, {"command": "identify", "arguments": {}, "job_id": "two"},
        )
        runtime.queue.join()
        with urlrequest.urlopen(
            f"http://127.0.0.1:{runtime.port}/status", timeout=2
        ) as response:
            status_payload = json.loads(response.read().decode("utf-8"))

    first_id = first["worker_job_id"]
    second_id = second["worker_job_id"]
    assert runtime.last_job_id == second_id
    assert second_id in runtime.jobs
    assert first_id not in runtime.jobs
    last_job = status_payload["last_job"]
    assert last_job["worker_job_id"] == second_id
    assert last_job["state"] == "succeeded"
    assert last_job["ok"] is True
    assert last_job["result"]["idn"]


def test_worker_stop_cancels_multiple_queued_jobs_safely(tmp_path):
    runtime = _runtime()
    emitted = []

    def record_emit(event, **values):
        emitted.append(worker._event_payload(runtime, event, **values))

    runtime.emit = record_emit
    jobs = []
    for name in ("queued-a", "queued-b"):
        job = worker.WorkerJob(
            command="identify",
            arguments={},
            job_id=name,
            worker_job_id=name,
            request_time="now",
        )
        runtime.jobs[name] = job
        jobs.append(job)

    try:
        with _worker_server(runtime):
            request = urlrequest.Request(
                f"http://127.0.0.1:{runtime.port}/stop",
                data=b"{}",
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urlrequest.urlopen(request, timeout=2) as response:
                assert response.status == 202
                payload = json.loads(response.read().decode("utf-8"))
    except RuntimeError as exc:
        if "dictionary changed size during iteration" not in str(exc):
            raise
        pytest.fail("/stop mutated runtime.jobs during iteration")

    assert [job for job in jobs if job.state == "cancelled"] == jobs
    assert payload["cancelled_jobs"] == ["queued-a", "queued-b"]
    assert runtime.cancelled == 2
    assert runtime.last_job_id == "queued-b"
    assert "queued-b" in runtime.jobs
    assert "queued-a" not in runtime.jobs
    finished_events = [event for event in emitted if event["event"] == "job_finished"]
    assert len(finished_events) == 2
    for job, event in zip(jobs, finished_events):
        assert event["worker_job_id"] == job.worker_job_id
        assert event["state"] == "cancelled"
        assert event["exit_code"] == 3
        assert event["error"]["details"]["domain_error"] == {
            "type": "cancelled", "message": "cancelled by stop"
        }


def test_command_acceptance_validates_sample_rate_maximum_before_enqueue(tmp_path):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "sample-rate",
                "arguments": {"query": True, "maximum": True},
                "job_id": "job-maximum",
            },
        )

    assert status == 202
    assert payload["status"] == "accepted"
    assert payload["command"] == "sample-rate"
    assert payload["job_id"] == "job-maximum"
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


def test_command_acceptance_rejects_sample_rate_maximum_without_query_before_artifact(tmp_path):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "sample-rate",
                "arguments": {"maximum": True},
                "job_id": "job-bad",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "sample-rate"
    assert payload["job_id"] == "job-bad"
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


def test_worker_accepts_capture_batch_with_caller_output_dir(tmp_path):
    runtime = _runtime()
    caller_output = tmp_path / "caller-output"
    arguments = {
        "channel": [1],
        "points": 1000,
        "format": "byte",
        "count": 3,
        "interval_seconds": 1,
        "output_dir": str(caller_output),
    }

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "capture-batch",
                "arguments": arguments,
                "job_id": "periodic-capture",
            },
        )

    assert status == 202
    assert payload["status"] == "accepted"
    job = runtime.jobs[payload["worker_job_id"]]
    parsed = worker.parse_domain_command(job.command, job.arguments, runtime)
    assert parsed.channel == [1]
    assert parsed.points == 1000
    assert parsed.waveform_format == "byte"
    assert parsed.count == 3
    assert parsed.interval_seconds == 1
    assert Path(parsed.output_dir) == caller_output
    assert parsed.log_scpi is False


@pytest.mark.parametrize(
    "arguments",
    (
        {"channel": [1], "count": 3, "log_scpi": True},
    ),
)
def test_worker_rejects_capture_batch_cli_only_arguments_before_artifact(
    tmp_path, arguments
):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "capture-batch",
                "arguments": arguments,
                "job_id": "invalid-periodic-capture",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "capture-batch"
    assert payload["job_id"] == "invalid-periodic-capture"
    assert payload["error"]["category"] == "validation"
    assert payload["error"]["code"] == "validation_error"
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


@pytest.mark.parametrize("command", ("acquisition-points", "record-length"))
def test_command_acceptance_validates_points_queries_before_enqueue(tmp_path, command):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": command,
                "arguments": {"query": True},
                "job_id": "job-query",
            },
        )

    assert status == 202
    assert payload["status"] == "accepted"
    assert payload["command"] == command
    assert payload["job_id"] == "job-query"
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


@pytest.mark.parametrize("command", ("acquisition-points", "record-length"))
def test_command_acceptance_rejects_points_queries_without_query_before_artifact(
    tmp_path, command
):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": command,
                "arguments": {},
                "job_id": "job-bad",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == command
    assert payload["job_id"] == "job-bad"
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


def test_command_acceptance_rejects_memory_depth_before_artifact(tmp_path):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "memory-depth",
                "arguments": {"query": True},
                "job_id": "job-removed",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "memory-depth"
    assert payload["job_id"] == "job-removed"
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


def test_worker_correlation_flows_through_events_and_memory(tmp_path):
    runtime = _runtime()
    client_job_id = "client-job-1"
    with _worker_server(runtime):
        status, accepted = _post_command(
            runtime,
            {"command": "identify", "arguments": {}, "job_id": client_job_id},
        )

    worker_job_id = accepted["worker_job_id"]
    assert status == 202
    assert accepted["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert accepted["status"] == "accepted"
    assert accepted["run_id"] == runtime.run_id
    assert accepted["kind"] == "async_job"
    assert accepted["error"] is None
    assert accepted["command"] == "identify"
    assert accepted["job_id"] == client_job_id
    assert "artifact_path" not in accepted
    assert worker_job_id
    assert worker_job_id != client_job_id
    assert runtime.run_id != worker_job_id

    job = runtime.jobs[worker_job_id]
    job.state = "succeeded"
    job.started_time = "started"
    job.finished_time = "finished"
    job.exit_code = 0
    job.result = {"ok": True, "result": {"idn": {}}, "files": []}
    started = worker._event_payload(
        runtime, "job_started", worker_job_id=worker_job_id, command="identify"
    )
    finished = worker._event_payload(
        runtime,
        "job_finished",
        **worker._terminal_job_view(job),
    )

    assert started["job_id"] == client_job_id
    assert started["worker_job_id"] == worker_job_id
    assert started["command"] == "identify"
    assert "artifact_path" not in started
    assert finished["job_id"] == client_job_id
    assert finished["worker_job_id"] == worker_job_id
    assert finished["command"] == "identify"
    assert finished["state"] == "succeeded"
    assert finished["ok"] is True
    assert finished["exit_code"] == 0
    assert finished["result"] == {"idn": {}}
    assert finished["files"] == []
    assert finished["error"] is None
    assert finished["run_id"] == runtime.run_id
    assert "artifact_path" not in finished


def test_worker_terminal_result_flows_to_job_finished_and_status_last_job(tmp_path):
    runtime = _runtime()
    emitted = []

    def record_emit(event, **values):
        emitted.append(worker._event_payload(runtime, event, **values))

    runtime.emit = record_emit
    client_job_id = "terminal-result"
    worker_thread = threading.Thread(
        target=worker._job_loop, args=(runtime,), daemon=True
    )
    worker_thread.start()

    with _worker_server(runtime):
        status, accepted = _post_command(
            runtime,
            {"command": "identify", "arguments": {}, "job_id": client_job_id},
        )
        assert status == 202
        runtime.queue.join()
        with urlrequest.urlopen(
            f"http://127.0.0.1:{runtime.port}/status", timeout=2
        ) as response:
            status_payload = json.loads(response.read().decode("utf-8"))

    finished = next(
        event
        for event in emitted
        if event["event"] == "job_finished"
        and event["worker_job_id"] == accepted["worker_job_id"]
    )

    assert finished["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert finished["command"] == "identify"
    assert finished["state"] == "succeeded"
    assert finished["ok"] is True
    assert finished["exit_code"] == 0
    assert isinstance(finished["result"], dict)
    assert finished["result"]["idn"]["model_id"] == runtime.model
    assert finished["result"]["capabilities"]
    assert finished["files"] == []
    assert finished["error"] is None
    assert "artifact_path" not in finished

    last_job = status_payload["last_job"]
    for field in (
        "worker_job_id",
        "job_id",
        "command",
        "state",
        "ok",
        "exit_code",
        "result",
        "files",
        "error",
    ):
        assert last_job[field] == finished[field]
    assert "artifact_path" not in last_job

    assert not any(tmp_path.iterdir())
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


def test_worker_failed_job_exposes_terminal_error_in_status_last_job(
    tmp_path, monkeypatch
):
    runtime = _runtime()

    def failing_execute(_parsed, *, stop_requested=None):
        del stop_requested
        raise OscilloscopeError("simulated instrument failure")

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", failing_execute)
    _, result = _execute_worker_job(runtime, "identify", {})

    assert result["state"] == "failed"
    assert result["ok"] is False
    assert result["exit_code"] == 3
    assert result["result"] is None
    assert result["files"] == []

    last_job = runtime.status_payload()["last_job"]
    assert last_job["state"] == "failed"
    assert last_job["ok"] is False
    assert last_job["exit_code"] == 3
    assert last_job["result"] is None
    assert last_job["files"] == []
    assert last_job["error"]["category"] == "execution"
    assert last_job["error"]["details"]["domain_error"] == {
        "type": "OscilloscopeError",
        "message": "simulated instrument failure",
    }


@pytest.mark.parametrize(
    ("model", "system_error", "post_status", "cli_error", "expected_parts"),
    (
        pytest.param(
            "keysight-dsox4024a",
            {"is_error": True, "code": -222, "message": "Data out of range"},
            None, None, ("-222", "Data out of range"),
            id="keysight-queue-error",
        ),
        pytest.param(
            "tektronix-tbs2074", None,
            {"raw": "32", "value": 32, "is_error": True},
            None, ("SESR 32", "error"),
            id="tektronix-sesr-error",
        ),
        pytest.param(
            "tektronix-tbs2074", None,
            {"source": "tektronix-sesr", "raw": "32", "value": 32, "complete": True,
             "events": [{"category": "error", "message": "Unknown command"}]},
            None, ("SESR 32", "Unknown command"),
            id="tektronix-native-event",
        ),
        pytest.param(
            "tektronix-tbs2074", None,
            {"source": "tektronix-sesr", "raw": "0", "value": 0, "complete": False,
             "is_error": True, "events": []},
            None, ("SESR 0", "incomplete"),
            id="tektronix-incomplete-status",
        ),
        pytest.param(
            "tektronix-tbs2074", None,
            {"source": "tektronix-sesr", "raw": "0", "value": 0,
             "complete": True, "is_error": True, "events": []},
            None, ("job failed",),
            id="tektronix-clean-sesr-does-not-imply-command-error",
        ),
        pytest.param(
            "keysight-dsox4024a", {"is_error": False, "code": 0}, None,
            None, ("job failed",),
            id="no-instrument-error-fallback",
        ),
        pytest.param(
            "keysight-dsox4024a",
            {"is_error": True, "code": -222, "message": "Data out of range"},
            None, {"type": "OscilloscopeError", "message": "specific CLI error"},
            ("specific CLI error",),
            id="existing-cli-error-keeps-priority",
        ),
    ),
)
def test_worker_failed_job_instrument_diagnostic_reaches_terminal_and_status(
    monkeypatch, model, system_error, post_status, cli_error, expected_parts
):
    runtime = _runtime(model=model)
    result = {"channel": 1, "operation": "set", "display": False}
    if post_status is not None:
        result["post_command_status"] = post_status
    payload = {"ok": False, "result": result, "files": [], "error": cli_error}
    if system_error is not None:
        payload["system_error"] = system_error

    def fake_execute(_parsed, *, stop_requested=None):
        return payload, 1

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", fake_execute)
    events = []
    runtime.emit = lambda event, **values: events.append(
        worker._event_payload(runtime, event, **values)
    )
    _, terminal = _execute_worker_job(
        runtime, "channel-display", {"channel": 1, "off": True}
    )

    assert terminal["state"] == "failed"
    assert terminal["ok"] is False
    assert terminal["exit_code"] == 1
    assert terminal["result"] == result
    assert terminal["error"]["category"] == "execution"
    assert terminal["error"]["code"] == "job_failed"
    message = terminal["error"]["message"]
    assert isinstance(message, str)
    assert all(fragment in message for fragment in expected_parts)
    if expected_parts == ("job failed",) or cli_error is not None:
        assert message == expected_parts[0]
    if cli_error is None:
        assert terminal["error"]["details"] == {}
    else:
        assert terminal["error"]["details"]["domain_error"] == cli_error
    finished = next(event for event in events if event["event"] == "job_finished")
    assert finished["error"] == runtime.status_payload()["last_job"]["error"] == terminal["error"]


@pytest.mark.parametrize(
    ("command", "arguments", "missing_key"),
    (
        ("screenshot", {"format": "png"}, "output"),
        ("capture-batch", {"channel": [1], "count": 1}, "output_dir"),
        ("capture", {"channel": [1], "csv": "out/capture.csv"}, "meta"),
        ("capture", {"channel": [1]}, "csv"),
    ),
)
def test_worker_rejects_missing_output_before_enqueue(
    tmp_path, command, arguments, missing_key
):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {"command": command, "arguments": arguments, "job_id": "missing-output"},
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == command
    assert payload["error"]["category"] == "validation"
    assert payload["error"]["code"] == "validation_error"
    assert f"requires argument {missing_key}" in payload["message"]
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert not any(tmp_path.iterdir())


def test_worker_executes_screenshot_with_caller_output(tmp_path):
    output_path = tmp_path / "caller" / "screen.png"
    job, result = _execute_worker_job(
        _runtime(), "screenshot", {"output": str(output_path)}
    )

    assert job.state == "succeeded"
    assert result["state"] == "succeeded"
    assert result["files"] == [{"kind": "png", "path": str(output_path)}]
    assert output_path.exists()
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


@pytest.mark.parametrize(
    ("body", "expected_command", "expected_job_id"),
    (
        (b"{", None, None),
        ([], None, None),
        ({"command": "identify", "arguments": {}, "extra": True}, "identify", None),
        ({"command": "list-resources", "arguments": {}, "job_id": "job-2"}, "list-resources", "job-2"),
        ({"command": "identify", "arguments": {}, "job_id": 7}, "identify", None),
    ),
)
def test_command_validation_errors_use_common_echo_rules(
    tmp_path, body, expected_command, expected_job_id
):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(runtime, body, raw=isinstance(body, bytes))

    assert status == 400
    assert payload["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert payload["status"] == "error"
    assert payload["command"] == expected_command
    assert payload["job_id"] == expected_job_id
    assert payload["error"]["category"] == "validation"
    assert payload["error"]["code"] == "validation_error"
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize(("stopping", "expected_status", "reason"), [
    (False, 429, "queue_full"), (True, 409, "worker_stopping"),
])
def test_queue_full_rejection_uses_rejected_reason(tmp_path, stopping, expected_status, reason):
    runtime = _runtime(queue_max=1)
    runtime.stopping = stopping
    runtime.queue.put_nowait(
        worker.WorkerJob(
            command="identify",
            arguments={},
            job_id=None,
            worker_job_id="queued",
            request_time="now",
        )
    )

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {"command": "identify", "arguments": {}, "job_id": "job-3"},
        )

    assert status == expected_status
    assert payload == {
        "schema_version": worker.WORKER_SCHEMA_VERSION,
        "run_id": runtime.run_id,
        "kind": "async_job",
        "worker_job_id": None,
        "error": {"category": "admission", "code": reason,
                  "message": reason, "details": {}},
        "status": "rejected",
        "command": "identify",
        "job_id": "job-3",
        "reason": reason,
    }


def test_worker_http_rejects_invalid_capture_wait_trigger_before_artifacts(tmp_path):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "capture",
                "arguments": {
                    "channel": [1],
                    "wait_trigger": True,
                    "csv": "out/capture.csv",
                    "meta": "out/capture_meta.json",
                },
                "job_id": "bad-wait",
            },
        )

    assert status == 400
    assert payload["command"] == "capture"
    assert "--trigger-timeout-ms is required" in payload["message"]
    assert not list(tmp_path.rglob("request.json"))


@pytest.mark.parametrize(
    "arguments",
    (
        {"segments": 2},
        {"channel": True, "segments": 2},
        {"channel": 1, "segments": 2.0},
        {"channel": 1, "segments": 1001},
        {"channel": 1, "segments": 2, "resource": "USB0::FAKE::INSTR"},
    ),
)
def test_worker_http_rejects_invalid_segmented_capture_before_artifacts(
    tmp_path, arguments
):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "segmented-capture",
                "arguments": arguments,
                "job_id": "bad-segmented-capture",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "segmented-capture"
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()
    assert not list(tmp_path.rglob("request.json"))


def test_worker_http_rejects_fifty_ohm_without_allow_before_artifacts(tmp_path):
    runtime = _runtime(model="keysight-dsox3024a")

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "channel-impedance",
                "arguments": {"channel": 1, "impedance": "fifty"},
                "job_id": "bad-impedance",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "channel-impedance"
    assert payload["job_id"] == "bad-impedance"
    assert "--allow-50-ohm" in payload["message"]
    assert runtime.jobs == {}
    assert not list(tmp_path.rglob("request.json"))


@pytest.mark.parametrize(
    ("command", "arguments", "model", "expected_message"),
    (
        (
            "annotation",
            {"query": True, "text": "bad"},
            "keysight-dsox4024a",
            "--query cannot be combined",
        ),
        (
            "annotation",
            {"text": "Note", "x": 10},
            "keysight-dsox3024a",
            "annotation x is supported only",
        ),
        (
            "annotation",
            {"text": "x" * 255},
            "keysight-dsox4024a",
            "annotation text must be at most 254 characters",
        ),
        (
            "channel-label",
            {"channel": 1, "text": "12345678901"},
            "keysight-dsox3024a",
            "channel label must be at most 10 characters",
        ),
    ),
)
def test_worker_http_rejects_invalid_label_and_annotation_before_artifacts(
    tmp_path, command, arguments, model, expected_message
):
    runtime = _runtime(model=model)

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {"command": command, "arguments": arguments, "job_id": "bad-label"},
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == command
    assert payload["job_id"] == "bad-label"
    assert expected_message in payload["message"]
    assert runtime.jobs == {}
    assert not list(tmp_path.rglob("request.json"))


def test_worker_http_rejects_invalid_display_common_before_artifacts(tmp_path):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "display-vectors",
                "arguments": {"on": False},
                "job_id": "bad-display",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "display-vectors"
    assert payload["job_id"] == "bad-display"
    assert "must be exactly true" in payload["message"]
    assert runtime.jobs == {}
    assert not list(tmp_path.rglob("request.json"))


def test_worker_parses_domain_arguments_without_opening_backend():
    parsed = worker.parse_domain_command(
        "channel-scale",
        {"channel": 1, "volts_per_division": 0.5},
        _runtime(),
    )

    assert parsed.command == "channel-scale"
    assert parsed.channel == 1
    assert parsed.scale_value == 0.5
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_segmented_capture_minimal_request_uses_cli_defaults(tmp_path):
    original = {"channel": 1, "segments": 2}
    normalized = _normalize_segmented_capture_worker_arguments(
        "segmented-capture", original, _runtime()
    )

    assert normalized == {
        "channel": 1,
        "segments": 2,
        "points": 1000,
        "format": "byte",
        "timeout_ms": 30000,
        "poll_interval_ms": 100,
        "output_dir": None,
    }
    assert original == {"channel": 1, "segments": 2}
    assert _normalize_segmented_capture_worker_arguments(
        "segmented-capture", normalized, _runtime()
    ) == normalized

    caller_output = tmp_path / "caller-output"
    parsed = worker.parse_domain_command(
        "segmented-capture",
        {**original, "output_dir": str(caller_output)},
        _runtime(),
    )
    assert parsed.channel == 1
    assert parsed.segments == 2
    assert parsed.points == 1000
    assert parsed.waveform_format == "byte"
    assert parsed.timeout_ms == 30000
    assert parsed.poll_interval_ms == 100


def test_worker_segmented_capture_full_request_maps_to_cli_namespace(tmp_path):
    caller_output = tmp_path / "caller-output"
    parsed = worker.parse_domain_command(
        "segmented-capture",
        {
            "channel": 1,
            "segments": 2,
            "points": 5000,
            "format": "word",
            "timeout_ms": 5000,
            "poll_interval_ms": 50,
            "output_dir": str(caller_output),
        },
        _runtime(),
    )

    assert parsed.channel == 1
    assert parsed.segments == 2
    assert parsed.points == 5000
    assert parsed.waveform_format == "word"
    assert parsed.timeout_ms == 5000
    assert parsed.poll_interval_ms == 50
    assert Path(parsed.output_dir) == caller_output


def test_worker_parses_sample_rate_query_without_opening_backend():
    parsed = worker.parse_domain_command(
        "sample-rate",
        {"query": True},
        _runtime(),
    )

    assert parsed.command == "sample-rate"
    assert parsed.sample_rate_query is True
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_parses_sample_rate_maximum_query_without_opening_backend():
    parsed = worker.parse_domain_command(
        "sample-rate",
        {"query": True, "maximum": True},
        _runtime(),
    )

    assert parsed.command == "sample-rate"
    assert parsed.sample_rate_query is True
    assert parsed.sample_rate_maximum is True
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_request_rejects_removed_memory_depth_command():
    with pytest.raises(OscilloscopeError, match="unknown command: memory-depth"):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "memory-depth",
                "arguments": {"query": True},
            }
        )


def test_worker_parses_acquisition_points_query_without_opening_backend():
    parsed = worker.parse_domain_command(
        "acquisition-points",
        {"query": True},
        _runtime(),
    )

    assert parsed.command == "acquisition-points"
    assert parsed.acquisition_points_query_flag is True
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_parses_record_length_query_without_opening_backend():
    parsed = worker.parse_domain_command(
        "record-length",
        {"query": True},
        _runtime(),
    )

    assert parsed.command == "record-length"
    assert parsed.record_length_query_flag is True
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_parses_force_trigger_without_opening_backend():
    parsed = worker.parse_domain_command(
        "force-trigger",
        {},
        _runtime(),
    )

    assert parsed.command == "force-trigger"
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_parses_fifty_ohm_with_allow_without_opening_backend():
    parsed = worker.parse_domain_command(
        "channel-impedance",
        {"channel": 1, "impedance": "fifty", "allow_50_ohm": True},
        _runtime(model="keysight-dsox3024a"),
    )

    assert parsed.command == "channel-impedance"
    assert parsed.channel == 1
    assert parsed.impedance_value == "fifty"
    assert parsed.allow_50_ohm is True
    assert parsed.simulate is True
    assert parsed.json_output is True


@pytest.mark.parametrize(
    ("command", "arguments", "model", "expected_scpi"),
    (
        (
            "channel-label",
            {"channel": 1, "text": "Input A"},
            "keysight-dsox4024a",
            [':CHANnel1:LABel "Input A"', ":SYSTem:ERRor?"],
        ),
        (
            "display-label",
            {"off": True},
            "keysight-dsox4024a",
            [":DISPlay:LABel OFF", ":SYSTem:ERRor?"],
        ),
        (
            "annotation",
            {"query": True},
            "keysight-dsox3024a",
            [
                ":DISPlay:ANNotation?",
                ":DISPlay:ANNotation:TEXT?",
                ":DISPlay:ANNotation:COLor?",
                ":DISPlay:ANNotation:BACKground?",
                ":SYSTem:ERRor?",
            ],
        ),
        (
            "channel-impedance",
            {"channel": 1, "impedance": "fifty", "allow_50_ohm": True},
            "keysight-dsox3024a",
            [channel_impedance_command(1, "fifty"), ":SYSTem:ERRor?"],
        ),
    ),
)
def test_worker_label_and_annotation_dry_run_plans_scpi_without_opening_backend(
    command, arguments, model, expected_scpi
):
    parsed = worker.parse_domain_command(command, arguments, _runtime(model=model))

    payload = cli._dry_run_payload(parsed)

    assert parsed.command == command
    assert parsed.simulate is True
    assert parsed.json_output is True
    assert payload["schema_version"] == cli.CLI_SCHEMA_VERSION
    assert "timestamp_utc" in payload
    assert payload["scpi"]["planned"] == expected_scpi


def test_worker_parses_capture_wait_trigger_without_opening_backend():
    parsed = worker.parse_domain_command(
        "capture",
        {
            "channel": [1],
            "wait_trigger": True,
            "trigger_timeout_ms": 5000,
            "trigger_poll_interval_ms": 100,
            "force_trigger_on_timeout": True,
            "csv": "out/capture.csv",
            "meta": "out/capture_meta.json",
        },
        _runtime(),
    )

    assert parsed.command == "capture"
    assert parsed.wait_trigger is True
    assert parsed.trigger_timeout_ms == 5000
    assert parsed.trigger_poll_interval_ms == 100
    assert parsed.force_trigger_on_timeout is True
    assert parsed.simulate is True
    assert parsed.json_output is True


def test_worker_parse_rejects_invalid_domain_arguments():
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command(
            "channel-scale",
            {"channel": 9, "volts_per_division": 0.5},
            _runtime(),
        )


@pytest.mark.parametrize("command", ("sample-rate", "acquisition-points", "record-length"))
def test_worker_parse_rejects_query_commands_without_query_flag(command):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command(command, {}, _runtime())


def test_worker_parse_rejects_sample_rate_maximum_without_query_flag():
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command("sample-rate", {"maximum": True}, _runtime())


@pytest.mark.parametrize(
    ("command", "arguments"),
    (
        ("display-clear", {"query": True}),
        ("display-persistence", {}),
        ("display-intensity", {"value": 101}),
        ("display-vectors", {"off": True}),
    ),
)
def test_worker_parse_rejects_invalid_display_common_arguments(command, arguments):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command(command, arguments, _runtime())


@pytest.mark.parametrize(
    ("command", "alias"),
    (
        ("channel-range", "volts"),
        ("channel-invert", "invert"),
    ),
)
def test_worker_parse_rejects_channel_advanced_aliases(command, alias):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command(
            command,
            {"channel": 1, alias: 4},
            _runtime(),
        )


@pytest.mark.parametrize(
    ("command", "arguments"),
    (
        ("channel-invert", {"channel": 1, "on": True, "off": True}),
        ("channel-vernier", {"channel": 1, "on": True, "query": True}),
    ),
)
def test_worker_parse_rejects_invalid_channel_boolean_mutual_exclusions(
    command, arguments
):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command(command, arguments, _runtime())


@pytest.mark.parametrize(
    ("arguments", "expected_argv"),
    (
        ({"query": True}, ["--query"]),
        ({"seconds": 1e-6}, ["--seconds", "1e-06"]),
    ),
)
def test_worker_parse_accepts_trigger_holdoff_arguments(arguments, expected_argv):
    parsed = worker.parse_domain_command("trigger-holdoff", arguments, _runtime())

    assert parsed.command == "trigger-holdoff"
    normalized = _normalize_trigger_holdoff_worker_arguments(
        "trigger-holdoff", arguments
    )
    assert arguments_to_argv(normalized) == expected_argv


@pytest.mark.parametrize(
    "arguments",
    (
        {},
        {"query": False},
        {"query": True, "seconds": 1e-6},
        {"holdoff": 1e-6},
        {"seconds": "1e-6"},
        {"seconds": 0},
    ),
)
def test_worker_parse_rejects_invalid_trigger_holdoff_arguments(arguments):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command("trigger-holdoff", arguments, _runtime())


@pytest.mark.parametrize(
    "body",
    (
        {"command": "trigger-holdoff", "arguments": {"holdoff": 1e-6}},
    ),
)
def test_worker_trigger_holdoff_rejects_before_enqueue_or_artifacts(tmp_path, body):
    runtime = _runtime()

    with _worker_server(runtime):
        status, payload = _post_command(runtime, body)

    assert status == 400
    assert payload["status"] == "error"
    assert payload["command"] == "trigger-holdoff"
    assert runtime.accepted == 0
    assert runtime.queue.empty()
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


@pytest.mark.parametrize(
    "arguments",
    (
        {"channel": [1], "wait_trigger": True},
        {"channel": [1], "force_trigger_on_timeout": True},
    ),
)
def test_worker_parse_rejects_invalid_capture_wait_trigger_arguments(arguments):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command("capture", arguments, _runtime())


def test_send_command_dry_run_does_not_contact_http(capsys):
    args = argparse.Namespace(
        command="send-command",
        host="127.0.0.1",
        port=9,
        worker_command="identify",
        arguments_json="{}",
        job_id="job-1",
        timeout_ms=1,
        format="json",
        client_json=True,
        dry_run=True,
    )

    assert worker.client_send_command(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "dry_run"
    assert payload["schema_version"] == 2
    assert payload["request_sent"] is False
    assert payload["client_command"] == "send-command"
    assert "timestamp_utc" in payload
    assert payload["command"] == "identify"
    assert payload["request"] == {
        "schema_version": worker.WORKER_SCHEMA_VERSION,
        "command": "identify",
        "arguments": {},
        "job_id": "job-1",
    }


@pytest.mark.parametrize("job_id", ["job-1", None])
def test_send_command_sends_v3_request(monkeypatch, capsys, job_id):
    args = argparse.Namespace(
        command="send-command",
        host="127.0.0.1",
        port=8765,
        worker_command="identify",
        arguments_json="{}",
        job_id=job_id,
        timeout_ms=1000,
        format="json",
        client_json=True,
        dry_run=False,
    )
    sent = {}

    def fake_http_request(_args, _path, *, method, body=None):
        sent.update(body or {})
        return {
            "schema_version": 3, "run_id": "run-1", "status": "accepted",
            "command": "identify", "job_id": job_id, "kind": "async_job",
            "worker_job_id": "worker-job-1", "error": None,
        }, 202

    monkeypatch.setattr(worker_client, "_http_request", fake_http_request)

    assert worker.client_send_command(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == 3
    assert payload["job_id"] == job_id
    assert sent["schema_version"] == worker.WORKER_SCHEMA_VERSION
    if job_id is None:
        assert "job_id" not in sent
    else:
        assert sent["job_id"] == job_id


@pytest.mark.parametrize(("endpoint", "http_status", "changes", "omitted", "exit_code"), [
    ("command", 202, {}, "run_id", 3),
    ("command", 202, {"run_id": ""}, None, 3),
    ("command", 202, {}, "worker_job_id", 3),
    ("command", 202, {"worker_job_id": None}, None, 3),
    ("command", 202, {"kind": "control"}, None, 3),
    ("command", 202, {"status": "error"}, None, 3),
    ("command", 202, {"error": "unexpected"}, None, 3),
    ("command", 202, {}, "error", 3),
    ("command", 202, {"command": "measure"}, None, 3),
    ("command", 202, {"job_id": "other-job"}, None, 3),
    ("command", 202, {}, "job_id", 3),
    ("command", 202, {"schema_version": 3.0}, None, 3),
    ("command", 200, {}, None, 3),
    ("stop", 200, {}, None, 0),
    ("stop", 202, {}, None, 0),
    ("stop", 202, {}, "run_id", 3),
    ("stop", 202, {}, "status", 3),
    ("stop", 202, {}, "error", 3),
    ("stop", 200, {"status": "error"}, None, 3),
    ("stop", 200, {"error": "unexpected"}, None, 3),
    ("stop", 202, {"schema_version": True}, None, 3),
    ("command", 400, {}, None, 2),
    ("command", 409, {}, None, 3),
    ("command", 429, {}, None, 3),
    ("command", 500, {}, None, 3),
])
def test_lifecycle_client_post_response_contract(
    monkeypatch, capsys, endpoint, http_status, changes, omitted, exit_code
):
    response = {"schema_version": 3, "run_id": "run-1", "status": "accepted", "error": None}
    if endpoint == "command":
        response.update(command="identify", job_id="job-1", kind="async_job",
                        worker_job_id="worker-job-1")
    if http_status >= 400:
        category, code = {
            400: ("validation", "validation_error"),
            409: ("admission", "worker_stopping"),
            429: ("admission", "queue_full"),
            500: ("worker", "command_failed"),
        }[http_status]
        response.update(status="rejected" if category == "admission" else "error",
                        worker_job_id=None,
                        error={"category": category, "code": code,
                               "message": "Request failed", "details": {}})
    response.update(changes)
    if omitted is not None:
        del response[omitted]
    requests = []

    def fake_urlopen(request, *, timeout):
        requests.append(request)
        stream = io.BytesIO(json.dumps(response).encode("utf-8"))
        if http_status >= 400:
            raise urlerror.HTTPError(request.full_url, http_status, "error", {}, stream)
        stream.status = http_status
        return stream

    monkeypatch.setattr(worker_client.urlrequest, "urlopen", fake_urlopen)
    argv = ["send-command" if endpoint == "command" else "stop", "--port", "8765", "--json"]
    if endpoint == "command":
        argv += ["--command", "identify", "--job-id", "job-1"]
    assert cli.main(argv) == exit_code
    payload = json.loads(capsys.readouterr().out)
    assert len(requests) == 1
    assert payload["method"] == "POST"
    assert payload["endpoint"] == f"/{endpoint}"
    assert payload["url"] == requests[0].full_url
    assert payload["timeout_ms"] > 0
    assert payload["elapsed_ms"] >= 0
    assert payload["request_sent"] is True
    assert payload["reachable"] is True
    assert payload["http_status"] == http_status
    if exit_code == 0 or http_status >= 400:
        assert payload["schema_version"] == 3
        for key, value in response.items():
            assert payload[key] == value
        assert payload["error_phase"] == (None if exit_code == 0 else "response")
    else:
        assert payload["schema_version"] == 2
        assert payload["ok"] is False
        assert payload["error"]["type"] == "OscilloscopeError"
        assert payload["error_phase"] == "response"


@pytest.mark.parametrize(
    "payload",
    (
        {},
        {"schema_version": 1},
        {"schema_version": "2"},
    ),
)
def test_lifecycle_client_response_validator_rejects_invalid_schema(payload):
    with pytest.raises(OscilloscopeError, match="invalid worker response"):
        worker_client._validate_client_response(payload)


def test_lifecycle_client_fails_closed_on_invalid_worker_response(
    monkeypatch, capsys
):
    args = argparse.Namespace(
        command="status",
        host="127.0.0.1",
        port=8765,
        timeout_ms=1000,
        format="json",
        client_json=True,
    )

    monkeypatch.setattr(
        worker_client,
        "_http_request",
        lambda *_args, **_kwargs: ({"schema_version": 1, "status": "ready"}, 200),
    )

    assert worker.client_get(args, "/status") == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == 2
    assert payload["status"] == "error"


def test_stop_is_lifecycle_command_and_stop_acquisition_is_domain(capsys):
    assert cli.main(["stop", "--port", "9", "--timeout-ms", "1", "--json"]) == 3
    assert cli.main(["stop-acquisition", "--simulate", "--json"]) == 0
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _post_command(runtime, {"command": "stop-acquisition"})
    assert status == 202
    assert payload["kind"] == "async_job"
    assert payload["worker_job_id"]


def test_lifecycle_fallback_error_uses_cli_schema(monkeypatch, capsys):
    def fail_dispatch(_args):
        raise OscilloscopeError("lifecycle dispatch failed")

    monkeypatch.setattr(worker, "dispatch_lifecycle_command", fail_dispatch)

    assert cli.main(["stop", "--port", "9", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)

    assert payload["schema_version"] == cli.CLI_SCHEMA_VERSION
    assert "timestamp_utc" in payload
    assert payload["ok"] is False
    assert payload["status"] == "error"
    assert payload["error"] == {
        "type": "OscilloscopeError",
        "message": "lifecycle dispatch failed",
    }


def test_direct_json_envelope_has_schema_and_timestamp(capsys):
    assert cli.main(["identify", "--simulate", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["schema_version"] == cli.CLI_SCHEMA_VERSION
    assert "timestamp_utc" in payload
    assert payload["ok"] is True


def test_worker_event_payloads_have_required_fields():
    runtime = _runtime()
    job = worker.WorkerJob(
        command="identify",
        arguments={},
        job_id="client-job",
        worker_job_id="worker-job",
        request_time="now",
    )
    runtime.jobs[job.worker_job_id] = job

    ready = worker._event_payload(runtime, "ready", trigger_url="forbidden")
    started = worker._event_payload(
        runtime, "job_started", worker_job_id=job.worker_job_id, command=job.command
    )
    finished = worker._event_payload(
        runtime,
        "job_finished",
        worker_job_id=job.worker_job_id,
        job_id=job.job_id,
        command=job.command,
        state="failed",
        ok=False,
        exit_code=3,
        result=None,
        files=[],
        error={"category": "execution", "code": "x", "message": "y", "details": {}},
    )
    status = worker._event_payload(runtime, "status")
    summary = worker._event_payload(runtime, "summary", ok=True, fatal_error=None, exit_code=0)

    for payload in (ready, status, started, finished, summary):
        assert payload["schema_version"] == worker.WORKER_SCHEMA_VERSION
        assert payload["run_id"] == runtime.run_id
        assert "timestamp_utc" in payload
    assert ready["event"] == "ready"
    assert ready["service"] == "scopes-tool"
    assert ready["host"] == "127.0.0.1"
    assert ready["port"] == 0
    assert ready["mode"] == "simulate"
    assert ready["model"] == "keysight-dsox4024a"
    assert ready["resource"] is None
    assert "trigger_url" not in ready
    assert started["job_id"] == "client-job"
    assert "artifact_path" not in started
    assert finished["state"] == "failed"
    assert finished["ok"] is False
    assert finished["result"] is None
    assert finished["files"] == []
    assert summary["accepted"] == 0
    assert status["worker_state"] == "running"
    assert status["fatal_error"] is None
    assert status["active_job"] is None
    assert status["last_job"] is None


def test_worker_event_payload_rejects_job_finished_without_result_and_files():
    runtime = _runtime()
    job = worker.WorkerJob(
        command="identify",
        arguments={},
        job_id="client-job",
        worker_job_id="worker-job",
        request_time="now",
    )
    runtime.jobs[job.worker_job_id] = job

    with pytest.raises(ValueError, match="require result and files"):
        worker._event_payload(
            runtime,
            "job_finished",
            worker_job_id=job.worker_job_id,
            job_id=job.job_id,
            command=job.command,
            state="succeeded",
            ok=True,
            exit_code=0,
            error=None,
        )


def _assert_status_payload_matches_ready(payload, ready):
    assert payload["service"] == "scopes-tool"
    assert payload["run_id"] == ready["run_id"]
    assert payload["mode"] == ready["mode"]
    assert payload["model"] == ready["model"]
    assert payload["resource"] == ready["resource"]
    assert payload["urls"]["command_url"] == ready["command_url"]
    assert payload["urls"]["status_url"] == ready["status_url"]
    assert payload["urls"]["stop_url"] == ready["stop_url"]
    for name in ("command_url", "status_url", "stop_url"):
        assert payload[name] == ready[name]
    assert payload["worker_state"] == "running"
    assert payload["fatal_error"] is None
    assert payload["features"] == ready["features"]
    assert "trigger_url" not in payload
    assert "trigger_url" not in payload["urls"]


def test_status_and_wait_ready_match_ready_session_and_status_urls(tmp_path, capsys):
    runtime = _runtime()
    with _worker_server(runtime):
        ready = worker._event_payload(
            runtime,
            "ready",
            status_url=f"{runtime.base_url()}/status",
            command_url=f"{runtime.base_url()}/command",
            stop_url=f"{runtime.base_url()}/stop",
            trigger_url="forbidden",
        )
        args = argparse.Namespace(
            command="wait-ready",
            host="127.0.0.1",
            port=runtime.port,
            timeout_ms=1000,
            format="json",
            client_json=True,
        )
        assert worker.client_wait_ready(args) == 0
        status_args = argparse.Namespace(
            command="status",
            host="127.0.0.1",
            port=runtime.port,
            timeout_ms=1000,
            format="json",
            client_json=True,
        )
        assert worker.client_get(status_args, "/status") == 0
        stop_args = argparse.Namespace(
            command="stop",
            host="127.0.0.1",
            port=runtime.port,
            timeout_ms=1000,
            format="json",
            client_json=True,
        )
        assert worker.client_post(stop_args, "/stop", {}) == 0

    output_lines = capsys.readouterr().out.strip().splitlines()
    wait_payload = json.loads(output_lines[0])
    status_payload = json.loads(output_lines[1])
    stop_payload = json.loads(output_lines[2])
    assert ready["event"] == "ready"
    assert ready["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert ready["service"] == "scopes-tool"
    assert ready["run_id"]
    assert ready["host"] == "127.0.0.1"
    assert ready["port"] == runtime.port
    assert ready["mode"] == "simulate"
    assert ready["model"] == "keysight-dsox4024a"
    assert ready["resource"] is None
    assert ready["command_url"].endswith("/command")
    assert ready["status_url"].endswith("/status")
    assert ready["stop_url"].endswith("/stop")
    assert "trigger_url" not in ready
    _assert_status_payload_matches_ready(wait_payload, ready)
    _assert_status_payload_matches_ready(status_payload, ready)
    assert stop_payload["schema_version"] == worker.WORKER_SCHEMA_VERSION
    assert stop_payload["status"] == "accepted"
    for payload, method, endpoint in (
        (wait_payload, "GET", "/status"),
        (status_payload, "GET", "/status"),
        (stop_payload, "POST", "/stop"),
    ):
        assert payload["method"] == method
        assert payload["endpoint"] == endpoint
        assert payload["request_sent"] is True
        assert payload["reachable"] is True
        assert payload["http_status"] in {200, 202}
        assert payload["timeout_ms"] == 1000
        assert payload["elapsed_ms"] >= 0


def test_worker_lifecycle_failure_before_ready_keeps_stderr_diagnostics():
    script = """
        import sys

        print("startup failed: missing dependency", file=sys.stderr, flush=True)
        raise SystemExit(7)
    """

    with pytest.raises(RuntimeError) as exc_info:
        _run_fake_worker_lifecycle(script, ready_timeout=0.2)

    message = str(exc_info.value)
    assert "UnboundLocalError" not in message
    assert "startup failed: missing dependency" in message
    assert "summary=None" in message
    assert "worker.returncode=7" in message


def test_worker_lifecycle_drains_stderr_without_mixing_stdout_jsonl():
    script = """
        import json
        import sys

        ready = {"event": "ready", "run_id": "run-1"}
        print(json.dumps(ready), flush=True)
        for index in range(2000):
            print(f"diagnostic-{index}", file=sys.stderr, flush=True)
        summary = {
            "event": "summary",
            "run_id": "run-1",
            "ok": False,
            "failed": 1,
            "cancelled": 0,
        }
        print(json.dumps(summary), flush=True)
    """

    with pytest.raises(RuntimeError) as exc_info:
        _run_fake_worker_lifecycle(script)

    message = str(exc_info.value)
    assert "diagnostic-1999" in message
    assert "diagnostic-0" not in message
    assert message.count("diagnostic-") <= 20
    assert "summary={'event': 'summary'" in message


@pytest.mark.parametrize(
    ("summary", "return_code", "should_pass", "match"),
    (
        ({"event": "summary", "run_id": "run-1", "ok": True, "failed": 0, "cancelled": 0}, 0, True, None),
        (None, 0, False, "summary=None"),
        ({"event": "summary", "run_id": "run-1", "ok": False, "failed": 0, "cancelled": 0}, 0, False, "'ok': False"),
        ({"event": "summary", "run_id": "other", "ok": True, "failed": 0, "cancelled": 0}, 0, False, "'run_id': 'other'"),
        ({"event": "summary", "run_id": "run-1", "ok": True, "failed": 0, "cancelled": 0}, 9, False, "worker.returncode=9"),
    ),
)
def test_worker_lifecycle_validates_final_summary(summary, return_code, should_pass, match):
    lines = [
        "import json",
        "import sys",
        'print(json.dumps({"event": "ready", "run_id": "run-1"}), flush=True)',
        'print("final diagnostic", file=sys.stderr, flush=True)',
    ]
    if summary is not None:
        lines.append(f"print(json.dumps({summary!r}), flush=True)")
    lines.append(f"raise SystemExit({return_code})")
    script = "\n".join(lines)

    if should_pass:
        ready, final_summary, stderr_lines = _run_fake_worker_lifecycle(script)
        assert ready["run_id"] == "run-1"
        assert final_summary == summary
        assert stderr_lines == ["final diagnostic"]
    else:
        with pytest.raises(RuntimeError, match=match) as exc_info:
            _run_fake_worker_lifecycle(script)
        assert "final diagnostic" in str(exc_info.value)


def test_event_backlog_preserves_non_target_events_and_predicate_selects_job():
    events = queue.Queue()
    event_backlog = []
    events.put({"event": "message", "text": "kept"})
    events.put({"event": "job_started", "worker_job_id": "other"})
    events.put({"event": "summary", "run_id": "run-1"})
    events.put({"event": "job_started", "worker_job_id": "target"})
    events.put({"event": "job_finished", "worker_job_id": "target"})

    started = _wait_event_from_queue(
        events,
        event_backlog,
        "job_started",
        predicate=lambda event: event.get("worker_job_id") == "target",
    )
    summary = _wait_event_from_queue(
        events,
        event_backlog,
        "summary",
        predicate=lambda event: event.get("run_id") == "run-1",
    )
    other_started = _wait_event_from_queue(
        events,
        event_backlog,
        "job_started",
        predicate=lambda event: event.get("worker_job_id") == "other",
    )
    message = _wait_event_from_queue(events, event_backlog, "message")

    assert started["worker_job_id"] == "target"
    assert summary["run_id"] == "run-1"
    assert other_started["worker_job_id"] == "other"
    assert message["text"] == "kept"


def test_worker_capture_uses_caller_supplied_paths(tmp_path):
    csv_path = tmp_path / "wave.csv"
    meta_path = tmp_path / "wave_meta.json"
    plot_path = tmp_path / "plot.png"
    parsed = worker.parse_domain_command(
        "capture",
        {
            "channel": [1],
            "points": 1000,
            "csv": str(csv_path),
            "meta": str(meta_path),
            "plot": str(plot_path),
        },
        _runtime(),
    )

    assert Path(parsed.csv_path) == csv_path
    assert Path(parsed.meta_path) == meta_path
    assert Path(parsed.plot_path) == plot_path


def test_worker_segmented_capture_allows_new_or_empty_output_dir(tmp_path):
    runtime = _runtime()
    missing_dir = tmp_path / "missing"
    parsed = worker.parse_domain_command(
        "segmented-capture",
        {"channel": 1, "segments": 2, "output_dir": str(missing_dir)},
        runtime,
    )

    assert Path(parsed.output_dir) == missing_dir
    worker._guard_no_overwrite(parsed)
    assert not missing_dir.exists()

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    parsed_empty = worker.parse_domain_command(
        "segmented-capture",
        {"channel": 1, "segments": 2, "output_dir": str(empty_dir)},
        runtime,
    )

    worker._guard_no_overwrite(parsed_empty)
    assert not any(empty_dir.iterdir())


@pytest.mark.parametrize(
    ("prepare_destination", "expected_error"),
    (
        (
            lambda d: (
                d.mkdir(),
                (d / "existing.txt").write_text("keep", encoding="utf-8"),
            ),
            "output directory must be empty",
        ),
        (
            lambda d: d.write_text("not a directory", encoding="utf-8"),
            "output directory path is not a directory",
        ),
    ),
)
def test_worker_rejects_invalid_segmented_capture_destinations_before_artifacts(
    tmp_path, prepare_destination, expected_error
):
    output_dir = tmp_path / "destination"
    prepare_destination(output_dir)
    job, result = _execute_worker_job(
        _runtime(),
        "segmented-capture",
        {"channel": 1, "segments": 2, "output_dir": str(output_dir)},
    )

    assert result["state"] == "failed"
    assert result["files"] == []
    assert expected_error in result["error"]["message"]
    if output_dir.is_dir():
        assert sorted(path.name for path in output_dir.iterdir()) == ["existing.txt"]
    else:
        assert output_dir.read_text(encoding="utf-8") == "not a directory"


def test_worker_no_overwrite_guard_rejects_existing_artifact(tmp_path):
    csv_path = tmp_path / "capture.csv"
    csv_path.write_text("existing", encoding="utf-8")
    parsed = worker.parse_domain_command(
        "capture",
        {"channel": [1], "csv": str(csv_path), "meta": str(tmp_path / "capture_meta.json")},
        _runtime(),
    )

    with pytest.raises(OscilloscopeError, match="already exists"):
        worker._guard_no_overwrite(parsed)


def test_stop_cancels_queued_job_without_bookkeeping_artifacts(tmp_path):
    runtime = _runtime()
    job = worker.WorkerJob(
        command="identify",
        arguments={},
        job_id="client-job",
        worker_job_id="queued",
        request_time="now",
    )
    runtime.jobs[job.worker_job_id] = job

    worker._finish_cancelled_job(runtime, job, started=False)

    assert job.state == "cancelled"
    assert job.exit_code == 3
    assert job.error == {"type": "cancelled", "message": "cancelled by stop"}
    assert runtime.cancelled == 1
    assert not any(tmp_path.iterdir())


def test_stop_cooperatively_cancels_running_capture_batch_before_next_capture(
    tmp_path,
):
    import time

    runtime = _runtime()
    output_dir = tmp_path / "caller-output"
    worker_thread = threading.Thread(
        target=worker._job_loop,
        args=(runtime,),
        daemon=True,
    )
    worker_thread.start()

    with _worker_server(runtime):
        status, accepted = _post_command(
            runtime,
            {
                "command": "capture-batch",
                "arguments": {
                    "channel": [1],
                    "count": 3,
                    "interval_seconds": 30,
                    "output_dir": str(output_dir),
                },
                "job_id": "cancel-running",
            },
        )
        assert status == 202
        first_capture = output_dir / "waveform_0001.csv"
        deadline = time.monotonic() + 2
        while not first_capture.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert first_capture.exists()

        request = urlrequest.Request(
            f"http://127.0.0.1:{runtime.port}/stop",
            data=b"{}",
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urlrequest.urlopen(request, timeout=2) as response:
            assert response.status == 202

        job = runtime.jobs[accepted["worker_job_id"]]
        deadline = time.monotonic() + 2
        while job.state == "running" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert job.state == "cancelled"

    result = worker._terminal_job_view(job)
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    assert result["state"] == "cancelled"
    assert result["exit_code"] == 3
    assert result["error"]["details"]["domain_error"]["type"] == "cancelled"
    assert result["result"]["status"] == "cancelled"
    assert result["result"]["error"] is None
    assert result["result"]["completed_count"] == 1
    assert manifest["status"] == "cancelled"
    assert not (output_dir / "waveform_0002.csv").exists()
    assert not list(tmp_path.rglob("result.json"))


@pytest.mark.parametrize(
    ("status", "payload_ok", "exit_code", "expected_state"),
    (
        ("completed", True, 0, "succeeded"),
        ("completed", False, 1, "succeeded"),
        ("instrument_error", False, 1, "failed"),
    ),
)
def test_worker_preserves_core_workflow_result_after_late_cancellation(
    tmp_path,
    monkeypatch,
    status,
    payload_ok,
    exit_code,
    expected_state,
):
    runtime = _runtime()
    output_dir = tmp_path / "caller-output"

    def fake_execute(_parsed, *, stop_requested=None):
        del stop_requested
        job = runtime.jobs[runtime.active_job_id]
        job.cancel_requested = True
        return (
            {
                "ok": payload_ok,
                "result": {"status": status},
                "files": [],
                "error": (
                    None
                    if payload_ok
                    else {"type": "OscilloscopeError", "message": "instrument error"}
                ),
            },
            exit_code,
        )

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", fake_execute)
    _, result = _execute_worker_job(
        runtime,
        "capture-batch",
        {"channel": [1], "count": 1, "output_dir": str(output_dir)},
    )

    assert result["state"] == expected_state
    assert result["ok"] is (expected_state == "succeeded")
    assert result["exit_code"] == exit_code
    assert result["result"]["status"] == status
    if status == "completed":
        assert result["error"] is None
        if not payload_ok:
            assert result["domain_error"] == {
                "type": "OscilloscopeError", "message": "instrument error"
            }
    else:
        assert result["error"]["details"]["domain_error"]["type"] == "OscilloscopeError"


def _execute_worker_job(runtime, command, arguments):
    job = worker.WorkerJob(
        command=command,
        arguments=arguments,
        job_id="client-job",
        worker_job_id=command.replace("-", "_"),
        request_time="requested",
        accepted_time="accepted",
    )
    runtime.jobs[job.worker_job_id] = job
    thread = threading.Thread(target=worker._job_loop, args=(runtime,), daemon=True)
    thread.start()
    runtime.queue.put(job)
    runtime.queue.join()
    return job, worker._terminal_job_view(job)


def test_worker_measure_results_preserves_statistics_items(tmp_path):
    job, result = _execute_worker_job(_runtime(), "measure-results", {})

    assert result["state"] == "succeeded"
    assert result["result"]["raw"]
    assert result["result"]["items"] == []
    assert result["result"]["statistics_items"]
    assert result["files"] == []
    assert job.result["scpi"]["sent"] == ["*IDN?", ":MEASure:RESults?"]
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))


def test_worker_executes_capture_wait_trigger_in_simulator(tmp_path):
    runtime = _runtime()
    csv_path = tmp_path / "capture.csv"
    meta_path = tmp_path / "capture_meta.json"

    job, result = _execute_worker_job(
        runtime,
        "capture",
        {
            "channel": [1],
            "wait_trigger": True,
            "trigger_timeout_ms": 1000,
            "trigger_poll_interval_ms": 1,
            "csv": str(csv_path),
            "meta": str(meta_path),
        },
    )

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["result"]["trigger"]["outcome"] == "natural"
    trigger_values = [
        int(value) for value in result["result"]["trigger"]["raw_values"]
    ]
    assert len(trigger_values) == 2
    assert trigger_values[0] & OPERATION_CONDITION_RUN_MASK
    assert not trigger_values[1] & OPERATION_CONDITION_RUN_MASK
    assert result["files"] == [
        {"kind": "csv", "path": str(csv_path)},
        {"kind": "metadata", "path": str(meta_path)},
    ]
    assert csv_path.exists()
    assert meta_path.exists()
    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))
    assert job.result["scpi"]["sent"][:5] == [
        "*IDN?",
        ":SYSTem:ERRor?",
        single_command(),
        operation_condition_query(),
        operation_condition_query(),
    ]


def test_worker_executes_segmented_capture_with_caller_output_dir(tmp_path):
    runtime = _runtime()
    output_dir = tmp_path / "caller-output"
    original_body = {
        "command": "segmented-capture",
        "arguments": {
            "channel": 1,
            "segments": 2,
            "poll_interval_ms": 1,
            "output_dir": str(output_dir),
        },
        "job_id": "segmented-job",
    }

    worker_thread = threading.Thread(
        target=worker._job_loop, args=(runtime,), daemon=True
    )
    worker_thread.start()
    with _worker_server(runtime):
        status, accepted = _post_command(runtime, original_body)
        assert status == 202
        runtime.queue.join()

    result = worker._terminal_job_view(runtime.jobs[accepted["worker_job_id"]])
    domain_dir = output_dir
    scpi_log = (domain_dir / "scpi.log").read_text(encoding="utf-8")

    assert not list(tmp_path.rglob("request.json"))
    assert not list(tmp_path.rglob("result.json"))
    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["result"]["operation"] == "segmented-capture"
    assert result["result"]["status"] == "completed"
    assert result["result"]["polling"]["command"] == ":OPERegister:CONDition?"
    assert "two consecutive" in result["result"]["polling"]["runtime_behavior"]
    assert (domain_dir / "manifest.json").exists()
    assert (domain_dir / "segment_0001.csv").exists()
    assert (domain_dir / "segment_0002.csv").exists()
    assert result["files"] == [
        {"kind": "manifest", "path": str(domain_dir / "manifest.json")},
        {"kind": "scpi_log", "path": str(domain_dir / "scpi.log")},
        {"kind": "csv", "path": str(domain_dir / "segment_0001.csv")},
        {"kind": "csv", "path": str(domain_dir / "segment_0002.csv")},
    ]
    assert scpi_log.count(":SINGle") == 1
    assert scpi_log.count(":WAVeform:SEGMented:COUNt?") == 1
    assert scpi_log.rindex(":OPERegister:CONDition?") < scpi_log.index(
        ":WAVeform:SEGMented:COUNt?"
    )
    assert ":WAVeform:SEGMented:ALL OFF" not in scpi_log


def test_worker_maps_segmented_capture_partial_result_and_existing_files(
    tmp_path, monkeypatch
):
    runtime = _runtime()
    output_dir = tmp_path / "partial"

    def fake_execute(parsed, *, stop_requested=None):
        del stop_requested
        csv_path = Path(parsed.output_dir) / "segment_0001.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text("time_s,ch1_v\n0,0\n", encoding="utf-8")
        return (
            {
                "ok": False,
                "result": {
                    "operation": "segmented-capture",
                    "status": "partial",
                },
                "files": [{"kind": "csv", "path": str(csv_path)}],
                "error": {"type": "OscilloscopeError", "message": "partial"},
            },
            1,
        )

    monkeypatch.setattr(worker.scope_cli, "_execute_json_command", fake_execute)
    _, result = _execute_worker_job(
        runtime,
        "segmented-capture",
        {"channel": 1, "segments": 2, "output_dir": str(output_dir)},
    )

    csv_path = output_dir / "segment_0001.csv"
    assert result["state"] == "failed"
    assert result["ok"] is False
    assert result["result"]["status"] == "partial"
    assert result["files"] == [{"kind": "csv", "path": str(csv_path)}]
    assert result["exit_code"] == 1
    assert csv_path.exists()


@pytest.mark.parametrize(
    ("command", "arguments", "scpi_command", "field", "expected_value"),
    (
        ("sample-rate", {"query": True}, sample_rate_query(), "sample_rate_hz", 5e9),
        (
            "sample-rate",
            {"query": True, "maximum": True},
            sample_rate_maximum_query(),
            "maximum_sample_rate_hz",
            5e9,
        ),
        (
            "acquisition-points",
            {"query": True},
            acquisition_points_query(),
            "acquisition_points",
            1000000,
        ),
        (
            "record-length",
            {"query": True},
            record_length_query(),
            "record_length_points",
            65536,
        ),
        ("force-trigger", {}, force_trigger_command(), "forced", True),
    ),
)
def test_worker_executes_trigger_and_acquisition_queries_in_simulator(
    tmp_path, command, arguments, scpi_command, field, expected_value
):
    runtime = _runtime()

    job, result = _execute_worker_job(runtime, command, arguments)

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["files"] == []
    assert result["result"]["scpi_command"] == scpi_command
    assert result["result"][field] == expected_value
    if arguments.get("maximum"):
        assert result["result"]["query_kind"] == "maximum"
    assert job.result["scpi"]["sent"] == ["*IDN?", scpi_command, ":SYSTem:ERRor?"]


def test_worker_tek_simulate_uses_core_dialect():
    runtime = _runtime(model="tektronix-tbs2074")
    job, result = _execute_worker_job(runtime, "run", {})
    assert result["state"] == "succeeded"
    assert job.result["backend"] == "Tektronix simulator"
    assert job.result["result"]["commands"] == ["ACQuire:STOPAfter RUNSTop", "ACQuire:STATE ON"]
    assert job.result["result"]["command"] == "ACQuire:STATE ON"
    assert job.result["scpi"]["sent"] == [
        "ACQuire:STOPAfter RUNSTop", "ACQuire:STATE ON", "*ESR?",
    ]


@pytest.mark.parametrize(
    ("arguments", "expected_sent", "expected_result"),
    (
        (
            {"query": True},
            ["*IDN?", trigger_holdoff_query(), ":SYSTem:ERRor?"],
            {"operation": "query", "command": trigger_holdoff_query(), "seconds": 100e-9},
        ),
        (
            {"seconds": 1e-6},
            ["*IDN?", *trigger_holdoff_commands(1e-6), ":SYSTem:ERRor?"],
            {
                "operation": "set",
                "command": trigger_holdoff_commands(1e-6)[-1],
                "commands": trigger_holdoff_commands(1e-6),
                "seconds": 1e-6,
            },
        ),
    ),
)
def test_worker_executes_trigger_holdoff_in_simulator(
    tmp_path, arguments, expected_sent, expected_result
):
    runtime = _runtime()

    job, result = _execute_worker_job(runtime, "trigger-holdoff", arguments)

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["files"] == []
    for key, value in expected_result.items():
        assert result["result"][key] == value
    assert job.result["scpi"]["sent"] == expected_sent


@pytest.mark.parametrize(
    ("command", "arguments", "scpi_command", "expected_fields"),
    (
        (
            "display-clear",
            {},
            display_clear_command(),
            {"operation": "display-clear", "command": display_clear_command()},
        ),
        (
            "display-persistence",
            {"seconds": 0.5},
            display_persistence_command(0.5),
            {"operation": "display-persistence", "mode": None, "seconds": 0.5},
        ),
        (
            "display-intensity",
            {"query": True},
            display_intensity_query(),
            {"operation": "display-intensity", "value": 50},
        ),
        (
            "display-vectors",
            {"on": True},
            display_vectors_command(True),
            {"operation": "display-vectors", "value": True},
        ),
    ),
)
def test_worker_executes_display_common_in_simulator(
    tmp_path, command, arguments, scpi_command, expected_fields
):
    runtime = _runtime()

    job, result = _execute_worker_job(runtime, command, arguments)

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["files"] == []
    assert result["result"]["command"] == scpi_command
    for key, value in expected_fields.items():
        assert result["result"][key] == value
    assert job.result["scpi"]["sent"] == ["*IDN?", scpi_command, ":SYSTem:ERRor?"]


@pytest.mark.parametrize(
    ("command", "arguments", "scpi_command", "field", "expected_value"),
    (
        (
            "channel-impedance",
            {"channel": 1, "impedance": "one-meg"},
            channel_impedance_command(1, "one_meg"),
            "impedance",
            "one_meg",
        ),
        (
            "channel-range",
            {"channel": 1, "volts_full_scale": 4},
            channel_range_command(1, 4),
            "range_volts",
            4.0,
        ),
        (
            "channel-probe-skew",
            {"channel": 1, "seconds": 1e-9},
            channel_probe_skew_command(1, 1e-9),
            "probe_skew_seconds",
            1e-9,
        ),
    ),
)
def test_worker_executes_channel_advanced_settings_in_simulator(
    tmp_path, command, arguments, scpi_command, field, expected_value
):
    runtime = _runtime()

    job, result = _execute_worker_job(runtime, command, arguments)

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["files"] == []
    assert result["result"]["operation"] == "set"
    assert result["result"]["command"] == scpi_command
    assert result["result"][field] == expected_value
    assert job.result["scpi"]["sent"] == ["*IDN?", scpi_command, ":SYSTem:ERRor?"]


def test_worker_2000x_rejects_fifty_ohm_with_allow_before_impedance_scpi(tmp_path):
    runtime = _runtime(model="keysight-dsox2004a")

    job, result = _execute_worker_job(
        runtime,
        "channel-impedance",
        {"channel": 1, "impedance": "fifty", "allow_50_ohm": True},
    )

    assert result["state"] == "failed"
    assert result["ok"] is False
    assert result["exit_code"] == 3
    assert (
        "DSO-X 2000X only supports one-meg input impedance"
        in result["error"]["message"]
    )
    assert job.result is None


def test_worker_executes_annotation_set_in_simulator(tmp_path):
    runtime = _runtime()

    job, result = _execute_worker_job(
        runtime,
        "annotation",
        {
            "slot": 2,
            "on": True,
            "text": "Run note",
            "color": "white",
            "background": "opaque",
            "x": 10,
            "y": 20,
        },
    )

    assert result["state"] == "succeeded"
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert result["files"] == []
    assert result["result"]["operation"] == "set"
    expected_commands = [
        ':DISPlay:ANNotation2:TEXT "Run note"',
        ":DISPlay:ANNotation2:COLor WHITE",
        ":DISPlay:ANNotation2:BACKground OPAQ",
        ":DISPlay:ANNotation2:X1Position 10",
        ":DISPlay:ANNotation2:Y1Position 20",
        ":DISPlay:ANNotation2 ON",
    ]
    assert result["result"]["commands"] == expected_commands
    assert result["result"]["slot"] == 2
    assert result["result"]["enabled"] is True
    assert result["result"]["text"] == "Run note"
    assert result["result"]["clear"] is False
    assert result["result"]["color"] == "WHITE"
    assert result["result"]["background"] == "OPAQ"
    assert result["result"]["x"] == 10
    assert result["result"]["y"] == 20
    sent_commands = job.result["scpi"]["sent"]
    assert sent_commands[0] == "*IDN?"
    assert sent_commands[1:-1] == expected_commands
    assert sent_commands[-1] == ":SYSTem:ERRor?"

    off_runtime = _runtime()
    off_job, off_result = _execute_worker_job(
        off_runtime,
        "annotation",
        {"slot": 2, "off": True, "clear": True, "x": 10, "y": 20},
    )
    expected_off_commands = [
        ':DISPlay:ANNotation2:TEXT ""',
        ":DISPlay:ANNotation2:X1Position 10",
        ":DISPlay:ANNotation2:Y1Position 20",
        ":DISPlay:ANNotation2 OFF",
    ]

    assert off_result["state"] == "succeeded"
    assert off_result["result"]["commands"] == expected_off_commands
    off_sent_commands = off_job.result["scpi"]["sent"]
    assert off_sent_commands[0] == "*IDN?"
    assert off_sent_commands[1:-1] == expected_off_commands
    assert off_sent_commands[-1] == ":SYSTem:ERRor?"


class _FakeBackend:
    backend = "fake VISA"

    def __init__(self, idn: str):
        self.idn = idn
        self.history = []
        self.timeout = None
        self.closed = False

    def query(self, command: str) -> str:
        self.history.append(command)
        if command == "*IDN?":
            return self.idn
        return "+0,\"No error\""

    def write(self, command: str) -> None:
        self.history.append(command)

    def set_timeout(self, timeout_ms: int | None) -> None:
        self.timeout = timeout_ms

    def close(self) -> None:
        self.closed = True


class _FakeScope:
    def __init__(self, idn: str):
        self.backend = _FakeBackend(idn)
        self.scpi = self.backend
        self.capabilities = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def close(self):
        self.backend.close()

    def query_idn(self):
        idn = parse_idn(self.backend.query("*IDN?"))
        self.capabilities = capabilities_for_model_id(idn.model_id)
        return idn


@pytest.mark.parametrize("visa_library", [None, "@py"])
@pytest.mark.parametrize("command, arguments", [
    ("run", {}),
    ("serial-trigger-uart-set", {"bus": 1, "type": "rx-start"}),
])
def test_live_worker_identity_mismatch_fails_before_domain_scpi(
    monkeypatch, visa_library, command, arguments,
):
    fake_scope = _FakeScope("KEYSIGHT,DSOX3024A,MY0000,1.0")
    monkeypatch.setattr(cli_runtime.Oscilloscope, "open", lambda *args, **kwargs: fake_scope)
    runtime = _live_runtime()
    runtime.resource = "TCPIP0::scope.invalid::INSTR"
    runtime.visa_library = visa_library
    parsed = worker.parse_domain_command(command, arguments, runtime)

    payload, exit_code = cli._execute_json_command(parsed)

    assert exit_code == 3
    assert payload["schema_version"] == cli.CLI_SCHEMA_VERSION
    assert "timestamp_utc" in payload
    assert payload["ok"] is False
    assert payload["error"]["type"] == "identity_mismatch"
    assert payload["error"]["expected_model"] == "keysight-dsox4024a"
    assert payload["error"]["actual_idn"] == "KEYSIGHT,DSOX3024A,MY0000,1.0"
    assert fake_scope.backend.history == ["*IDN?"]
    assert fake_scope.backend.timeout == cli_runtime.WORKER_IDN_TIMEOUT_MS
    assert fake_scope.backend.closed is True


@pytest.mark.parametrize(
    "raw_idn",
    [
        "UNKNOWN,DSOX4024A,MY0000,1.0",
        "KEYSIGHT,DSOX4054A,MY0000,1.0",
    ],
)
def test_live_worker_unknown_identity_fails_before_domain_scpi(
    monkeypatch,
    raw_idn,
):
    fake_scope = _FakeScope(raw_idn)
    monkeypatch.setattr(
        cli_runtime.Oscilloscope,
        "open",
        lambda *args, **kwargs: fake_scope,
    )
    parsed = worker.parse_domain_command(
        "capture",
        {"channel": [1], "csv": "out/capture.csv", "meta": "out/capture_meta.json"},
        _live_runtime(),
    )

    payload, exit_code = cli._execute_json_command(parsed)

    assert exit_code == 1
    assert payload["ok"] is False
    assert fake_scope.backend.history == ["*IDN?"]


def test_worker_triggered_measure_loop_is_allowlisted_and_uses_caller_output_dir(
    tmp_path,
):
    runtime = _runtime()
    caller_output = tmp_path / "caller-output"
    arguments = {
        "channel": [1, 2],
        "items": "vpp,frequency",
        "pair": ["1:2"],
        "pair_items": "phase",
        "count": 2,
        "trigger_timeout_seconds": 1,
        "interval_seconds": 0,
        "output_dir": str(caller_output),
    }

    assert "triggered-measure-loop" in DOMAIN_COMMANDS
    parsed = worker.parse_domain_command("triggered-measure-loop", arguments, runtime)

    assert Path(parsed.output_dir) == caller_output
    assert parsed.count == 2
    assert parsed.trigger_timeout_seconds == 1


def test_worker_triggered_capture_series_is_strict_and_uses_caller_output_dir(
    tmp_path,
):
    runtime = _runtime()
    caller_output = tmp_path / "caller-output"
    arguments = {
        "channel": [1, 2],
        "points": 1000,
        "format": "byte",
        "count": 2,
        "trigger_timeout_seconds": 1,
        "interval_seconds": 0,
        "output_dir": str(caller_output),
    }

    assert "triggered-capture-series" in DOMAIN_COMMANDS
    command, normalized, job_id = worker.validate_command_request(
        {
            "schema_version": worker.WORKER_SCHEMA_VERSION,
            "command": "triggered-capture-series",
            "arguments": arguments,
        }
    )
    assert command == "triggered-capture-series"
    assert normalized == arguments
    assert job_id is None
    parsed = worker.parse_domain_command(command, normalized, runtime)

    assert parsed.channel == [1, 2]
    assert parsed.points == 1000
    assert parsed.waveform_format == "byte"
    assert parsed.count == 2
    assert parsed.trigger_timeout_seconds == 1
    assert parsed.interval_seconds == 0
    assert Path(parsed.output_dir) == caller_output
    assert parsed.log_scpi is False


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"count": 1, "trigger_timeout_seconds": 1}, "requires argument channel"),
        ({"channel": [1], "count": True, "trigger_timeout_seconds": 1}, "count must be an integer"),
        ({"channel": 1, "count": 1, "trigger_timeout_seconds": 1}, "non-empty array"),
        ({"channel": [1], "count": 1, "trigger_timeout_seconds": 0}, "must be greater than zero"),
        ({"channel": [1], "count": 1, "trigger_timeout_seconds": 1, "unknown": True}, "unknown argument"),
    ],
)
def test_worker_triggered_capture_series_rejects_invalid_arguments(arguments, message):
    with pytest.raises(OscilloscopeError, match=message):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "triggered-capture-series",
                "arguments": arguments,
            }
        )


@pytest.mark.parametrize(
    "arguments",
    [
        {
            "channel": [1],
            "count": 1,
            "trigger_timeout_seconds": 1,
            "log_scpi": True,
        },
    ],
)
def test_worker_triggered_capture_series_rejects_cli_paths_before_artifacts(
    monkeypatch, tmp_path, arguments
):
    runtime = _runtime()
    monkeypatch.setattr(
        cli_runtime.Oscilloscope,
        "open",
        staticmethod(
            lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("opened"))
        ),
    )

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "triggered-capture-series",
                "arguments": arguments,
                "job_id": "invalid-triggered-capture",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["error"]["category"] == "validation"
    assert payload["error"]["code"] == "validation_error"
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


def test_worker_triggered_capture_series_uses_core_terminal_status_mapping():
    payload = {"result": {"status": "instrument_error"}}

    assert (
        worker._core_workflow_result_status("triggered-capture-series", payload)
        == "instrument_error"
    )


def test_worker_measure_until_is_strict_and_uses_caller_output_dir(tmp_path):
    runtime = _runtime()
    caller_output = tmp_path / "caller-output"
    arguments = {
        "channel": 1,
        "item": "vpp",
        "operator": "gt",
        "threshold": 3.3,
        "timeout_seconds": 600,
        "interval_seconds": 1,
        "output_dir": str(caller_output),
    }

    assert "measure-until" in DOMAIN_COMMANDS
    command, normalized, job_id = worker.validate_command_request(
        {
            "schema_version": worker.WORKER_SCHEMA_VERSION,
            "command": "measure-until",
            "arguments": arguments,
        }
    )
    assert command == "measure-until"
    assert normalized == arguments
    assert job_id is None

    parsed = worker.parse_domain_command(command, normalized, runtime)

    assert parsed.channel == 1
    assert parsed.item == "vpp"
    assert parsed.operator == "gt"
    assert parsed.threshold == 3.3
    assert parsed.timeout_seconds == 600
    assert parsed.interval_seconds == 1
    assert Path(parsed.output_dir) == caller_output
    assert parsed.log_scpi is False


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"item": "vpp", "operator": "gt", "threshold": 1, "timeout_seconds": 1}, "requires argument channel"),
        ({"channel": 1, "item": "vpp", "operator": "eq", "threshold": 1, "timeout_seconds": 1}, "operator must be exactly"),
        ({"channel": 1, "item": "vpp", "operator": "gt", "threshold": True, "timeout_seconds": 1}, "threshold must be a finite number"),
        ({"channel": 1, "item": "vpp", "operator": "gt", "threshold": 1, "timeout_seconds": 0}, "timeout_seconds must be greater than zero"),
        ({"channel": 1, "item": "vpp", "operator": "gt", "threshold": 1, "timeout_seconds": 1, "unknown": True}, "unknown argument"),
    ],
)
def test_worker_measure_until_rejects_invalid_arguments(arguments, message):
    with pytest.raises(OscilloscopeError, match=message):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "measure-until",
                "arguments": arguments,
            }
        )


@pytest.mark.parametrize(
    "extra_arguments",
    [
        {"log_scpi": True},
        {"item": "phase"},
        {"item": "y_at_x"},
        {"channel": 5},
    ],
)
def test_worker_measure_until_rejects_invalid_public_contract_before_artifacts(
    monkeypatch, tmp_path, extra_arguments
):
    runtime = _runtime()
    monkeypatch.setattr(
        cli_runtime.Oscilloscope,
        "open",
        staticmethod(
            lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("opened"))
        ),
    )
    arguments = {
        "channel": 1,
        "item": "vpp",
        "operator": "gt",
        "threshold": 3.3,
        "timeout_seconds": 10,
        **extra_arguments,
    }

    with _worker_server(runtime):
        status, payload = _post_command(
            runtime,
            {
                "command": "measure-until",
                "arguments": arguments,
                "job_id": "invalid-measure-until",
            },
        )

    assert status == 400
    assert payload["status"] == "error"
    assert payload["error"]["category"] == "validation"
    assert payload["error"]["code"] == "validation_error"
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert not (tmp_path / runtime.run_id).exists()


def test_worker_executes_measure_until_with_owned_artifacts(tmp_path):
    output_dir = tmp_path / "caller-output"
    job, result = _execute_worker_job(
        _runtime(),
        "measure-until",
        {
            "channel": 1,
            "item": "vpp",
            "operator": "gt",
            "threshold": 0,
            "timeout_seconds": 1,
            "interval_seconds": 0,
            "output_dir": str(output_dir),
        },
    )

    assert job.state == "succeeded"
    assert result["state"] == "succeeded"
    assert result["result"]["status"] == "completed"
    assert result["result"]["termination_reason"] == "condition_met"
    assert (output_dir / "measurements.csv").exists()
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "scpi.log").exists()


def test_worker_measure_until_no_save_does_not_require_output_dir(tmp_path):
    job, result = _execute_worker_job(
        _runtime(),
        "measure-until",
        {
            "channel": 1,
            "item": "vpp",
            "operator": "gt",
            "threshold": 0,
            "timeout_seconds": 1,
            "interval_seconds": 0,
            "save_results": False,
        },
    )

    assert job.state == "succeeded"
    assert result["files"] == []
    assert result["result"]["last_measurement"]["index"] == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "command, arguments",
    [
        ("measure-log", {"count": 1, "save_results": False}),
        (
            "measure-until",
            {
                "channel": 1,
                "item": "vpp",
                "operator": "gt",
                "threshold": 0,
                "timeout_seconds": 1,
                "save_results": False,
            },
        ),
        (
            "triggered-measure-loop",
            {
                "count": 1,
                "trigger_timeout_seconds": 1,
                "save_results": False,
            },
        ),
    ],
)
def test_worker_optional_persistence_wiring_uses_shared_no_save_flag(
    command, arguments
):
    parsed = worker.parse_domain_command(command, arguments, _runtime())

    assert parsed.no_save is True
    assert parsed.output_dir is None


@pytest.mark.parametrize(
    "status, expected",
    [
        ("completed", "completed"),
        ("cancelled", "cancelled"),
        ("error", "error"),
        ("instrument_error", "instrument_error"),
    ],
)
def test_worker_measure_until_uses_core_terminal_status_mapping(status, expected):
    payload = {"result": {"status": status}}

    assert worker._core_workflow_result_status("measure-until", payload) == expected
    assert worker._core_workflow_result_status("segmented-capture", payload) == expected


@pytest.mark.parametrize("status", ["partial", "failed"])
def test_worker_segmented_capture_maps_failure_terminal_status(status):
    payload = {"result": {"status": status}}

    assert worker._core_workflow_result_status("segmented-capture", payload) == status


@pytest.mark.parametrize(
    "arguments, message",
        [
            ({"count": True, "trigger_timeout_seconds": 1}, "count must be an integer"),
            ({"count": 1, "trigger_timeout_seconds": "1"}, "must be a finite number"),
            ({"count": 1, "trigger_timeout_seconds": 1, "channel": 1}, "non-empty array"),
            ({"count": 1, "trigger_timeout_seconds": 1, "pair": [1]}, "array of strings"),
            ({"count": 1, "trigger_timeout_seconds": 1, "interval_seconds": -1}, "must be non-negative"),
        ],
)
def test_worker_triggered_measure_loop_rejects_invalid_arguments(arguments, message):
    with pytest.raises(OscilloscopeError, match=message):
        worker.validate_command_request(
            {
                "schema_version": worker.WORKER_SCHEMA_VERSION,
                "command": "triggered-measure-loop",
                "arguments": arguments,
            }
        )


def test_worker_executes_triggered_measure_loop_with_domain_artifacts(tmp_path):
    output_dir = tmp_path / "caller-output"
    job, result = _execute_worker_job(
        _runtime(),
        "triggered-measure-loop",
        {
            "channel": [1],
            "items": "vpp",
            "count": 2,
            "trigger_timeout_seconds": 1,
            "interval_seconds": 0,
            "output_dir": str(output_dir),
        },
    )

    assert job.state == "succeeded"
    assert result["state"] == "succeeded"
    assert result["result"]["status"] == "completed"
    assert result["result"]["completed_count"] == 2
    assert (output_dir / "measurements.csv").exists()
    assert (output_dir / "manifest.json").exists()
    assert (output_dir / "scpi.log").exists()


def test_stop_cooperatively_cancels_running_triggered_measure_loop(tmp_path):
    import time

    runtime = _runtime()
    output_dir = tmp_path / "caller-output"
    worker_thread = threading.Thread(target=worker._job_loop, args=(runtime,), daemon=True)
    worker_thread.start()
    job = None

    with _worker_server(runtime):
        try:
            status, accepted = _post_command(
                runtime,
                {
                    "command": "triggered-measure-loop",
                    "arguments": {
                        "channel": [1],
                        "items": "vpp",
                        "count": 3,
                        "trigger_timeout_seconds": 1,
                        "interval_seconds": 30,
                        "output_dir": str(output_dir),
                    },
                    "job_id": "cancel-triggered-loop",
                },
            )
            assert status == 202
            job = runtime.jobs[accepted["worker_job_id"]]
            manifest_path = output_dir / "manifest.json"
            deadline = time.monotonic() + 2
            completed_count = None
            last_observation = "manifest was not created"
            while time.monotonic() < deadline:
                if manifest_path.exists():
                    try:
                        manifest = json.loads(
                            manifest_path.read_text(encoding="utf-8")
                        )
                    except json.JSONDecodeError as exc:
                        last_observation = f"transient JSON decode error: {exc}"
                    else:
                        assert isinstance(manifest, dict), (
                            "manifest must contain a JSON object"
                        )
                        assert "completed_count" in manifest, (
                            "manifest must contain completed_count"
                        )
                        observed_count = manifest["completed_count"]
                        assert (
                            isinstance(observed_count, int)
                            and not isinstance(observed_count, bool)
                        ), "manifest completed_count must be an integer"
                        assert observed_count in (0, 1), (
                            "manifest completed_count must be 0 or 1 before stop"
                        )
                        completed_count = observed_count
                        last_observation = f"completed_count={observed_count}"
                        if completed_count == 1:
                            break
                time.sleep(0.01)
            assert completed_count == 1, (
                "manifest did not reach completed_count=1 before deadline; "
                f"last observation: {last_observation}"
            )

            request = urlrequest.Request(
                f"http://127.0.0.1:{runtime.port}/stop",
                data=b"{}",
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urlrequest.urlopen(request, timeout=2) as response:
                assert response.status == 202

            deadline = time.monotonic() + 2
            while job.state == "running" and time.monotonic() < deadline:
                time.sleep(0.01)
            assert job.state == "cancelled"
        finally:
            runtime.stopping = True
            if job is not None and job.state in {"queued", "running"}:
                job.cancel_requested = True
                deadline = time.monotonic() + 2
                while (
                    job.state in {"queued", "running"}
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.01)
                assert job.state not in {"queued", "running"}, (
                    "worker job did not finish after cleanup cancellation"
                )

    result = worker._terminal_job_view(job)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert result["state"] == "cancelled"
    assert result["exit_code"] == 3
    assert result["result"]["status"] == "cancelled"
    assert result["result"]["completed_count"] == 1
    assert manifest["status"] == "cancelled"
    assert not list(tmp_path.rglob("result.json"))


def test_worker_tek_periodic_install_uses_core_capability():
    runtime = _runtime(model="tektronix-tbs2074")
    job, result = _execute_worker_job(runtime, "measure-install", {"source_channel": 1, "item": "vpp"})
    assert result["state"] == "succeeded"
    assert "MEASUrement:MEAS1:TYPe PK2Pk" in job.result["scpi"]["sent"]
    job, result = _execute_worker_job(runtime, "measure-results", {})
    assert result["state"] == "failed"
    assert "unsupported" in result["error"]["message"]
    assert job.result is None


@pytest.mark.parametrize("item, reference", [("vpp", None), ("phase", 2), ("delay", 2)])
def test_worker_measure_uses_canonical_channel(item, reference):
    arguments = {"item": item, "channel": 1}
    if reference is not None:
        arguments["reference_channel"] = reference
    parsed = worker.parse_domain_command("measure", arguments, _runtime())
    assert parsed.channel == 1
    assert parsed.reference_channel == reference
    assert not hasattr(parsed, "source_channel")


@pytest.mark.parametrize("arguments", [
    {"item": "vpp", "source_channel": 1},
    {"item": "freq", "channel": 1},
])
def test_worker_measure_rejects_old_inputs(arguments):
    with pytest.raises(OscilloscopeError):
        worker.parse_domain_command("measure", arguments, _runtime())


def test_worker_cursor_remains_a_formal_command():
    parsed = worker.parse_domain_command("cursor", {"source_channel": 1, "x1": 0.0}, _runtime())
    assert parsed.command == "cursor"
    assert parsed.source_channel == 1
    assert parsed.x1 == 0.0


def test_simulation_worker_retains_settings_with_independent_sessions(monkeypatch):
    sessions = []
    make_backend = cli_runtime._make_simulator_backend

    def tracked_backend(args, resource):
        backend = make_backend(args, resource)
        sessions.append(backend)
        return backend

    monkeypatch.setattr(cli_runtime, "_make_simulator_backend", tracked_backend)
    runtime = _runtime()
    for command, arguments in (
        ("acquisition", {"type": "average", "count": 16}),
        ("channel-invert", {"channel": 1, "on": True}),
        ("channel-units", {"channel": 1, "units": "amp"}),
        ("identify", {}),
    ):
        _, result = _execute_worker_job(runtime, command, arguments)
        assert result["state"] == "succeeded", result
    _, acquisition = _execute_worker_job(runtime, "acquisition", {"query": True})
    _, invert = _execute_worker_job(runtime, "channel-invert", {"channel": 1, "query": True})
    _, units = _execute_worker_job(runtime, "channel-units", {"channel": 1, "query": True})
    assert acquisition["result"]["type"] == "average"
    assert acquisition["result"]["count"] == 16
    assert invert["result"]["invert"] is True
    assert units["result"]["units"] == "amp"
    assert len(sessions) == 7
    assert len({id(session) for session in sessions}) == 7
    assert all(session.closed for session in sessions)
    assert runtime.simulator_state.physical_model_id == runtime.model


@contextmanager
def _simulation_worker_process(command=None, visa_library=None):
    import os
    import time
    command = command or [sys.executable, "-m", "scopes_tool_cli"]
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    backend_args = [] if visa_library is None else ["--visa-library", visa_library]
    process = subprocess.Popen(command + ["worker", *backend_args, "--simulate", "--port", "0", "--format", "jsonl"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    events = queue.Queue()
    records = []

    def read_events():
        for line in process.stdout:
            event = json.loads(line)
            records.append(event)
            events.put(event)

    reader = threading.Thread(target=read_events, daemon=True)
    reader.start()
    ready = None
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            event = events.get(timeout=20)
            if event.get("event") == "ready":
                ready = event
                break
        assert ready is not None
        assert ready["schema_version"] == 3
        assert ready["features"] == {"common.async_jobs": {"contract_version": 1}}
        yield ready, records
    finally:
        try:
            if ready is not None and process.poll() is None:
                request = urlrequest.Request(ready["stop_url"], data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json"})
                with urlrequest.urlopen(request, timeout=5) as response:
                    assert response.status == 202
                    acknowledgement = json.load(response)
                    assert acknowledgement["schema_version"] == 3
                    assert acknowledgement["run_id"] == ready["run_id"]
                    assert acknowledgement["error"] is None
                process.wait(timeout=15)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            reader.join(timeout=5)
            stderr = process.stderr.read()
            process.stdout.close()
            process.stderr.close()
        assert process.returncode == 0, stderr
        assert not reader.is_alive(), "stdout EOF was not observed"
        assert all(record["schema_version"] == 3 for record in records)
        assert all(record["run_id"] == ready["run_id"] for record in records)
        assert records[-1]["event"] == "summary"
        assert records[-1]["ok"] is True
        assert records[-1]["fatal_error"] is None
        assert records[-1]["exit_code"] == 0


def _submit_simulation_job(ready, command, arguments, job_id):
    import time
    request = urlrequest.Request(ready["command_url"], method="POST",
        data=json.dumps({"schema_version": 3, "command": command,
                         "arguments": arguments, "job_id": job_id}).encode(),
        headers={"Content-Type": "application/json"})
    with urlrequest.urlopen(request, timeout=5) as response:
        assert response.status == 202
        accepted = json.load(response)
    assert accepted["job_id"] == job_id
    assert accepted["schema_version"] == 3
    assert accepted["run_id"] == ready["run_id"]
    assert accepted["kind"] == "async_job"
    assert accepted["error"] is None
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with urlrequest.urlopen(ready["status_url"], timeout=5) as response:
            status = json.load(response)
        job = status.get("last_job")
        if job and job["worker_job_id"] == accepted["worker_job_id"]:
            assert job["job_id"] == job_id
            assert job["state"] == "succeeded", job
            assert job["ok"] is True
            return job
        time.sleep(0.01)
    raise AssertionError(f"job did not complete: {accepted}")


def test_worker_without_stderr_acknowledges_job_and_stop():
    script = "import sys; sys.stderr = None; from scopes_tool_cli.cli import main; sys.exit(main())"
    with _simulation_worker_process([sys.executable, "-c", script]) as (ready, records):
        job = _submit_simulation_job(ready, "identify", {}, "no-stderr")

    finished = [event for event in records if event["event"] == "job_finished"]
    assert [event["worker_job_id"] for event in finished] == [job["worker_job_id"]]
    assert finished[0]["state"] == "succeeded"
    assert records[-1]["accepted"] == 1


def _assert_simulation_defaults(ready):
    acquisition = _submit_simulation_job(ready, "acquisition", {"query": True}, "default-acquisition")
    invert = _submit_simulation_job(ready, "channel-invert", {"channel": 1, "query": True}, "default-invert")
    units = _submit_simulation_job(ready, "channel-units", {"channel": 1, "query": True}, "default-units")
    assert acquisition["result"]["type"] == "normal"
    assert acquisition["result"]["count"] == 8
    assert invert["result"]["invert"] is False
    assert units["result"]["units"] == "volt"


@pytest.mark.parametrize("visa_library", [None, "@py"])
def test_real_simulation_worker_retains_settings_isolates_and_restarts(visa_library):
    with _simulation_worker_process(visa_library=visa_library) as (first, records):
        assert "visa_library" not in first
        for index, (command, arguments) in enumerate((
            ("acquisition", {"type": "average", "count": 16}),
            ("channel-invert", {"channel": 1, "on": True}),
            ("channel-units", {"channel": 1, "units": "amp"}),
            ("identify", {}),
        )):
            _submit_simulation_job(first, command, arguments, f"set-{index}")
        with _simulation_worker_process() as (second, _):
            assert second["run_id"] != first["run_id"]
            _assert_simulation_defaults(second)
        acquisition = _submit_simulation_job(first, "acquisition", {"query": True}, "query-acquisition")
        invert = _submit_simulation_job(first, "channel-invert", {"channel": 1, "query": True}, "query-invert")
        units = _submit_simulation_job(first, "channel-units", {"channel": 1, "query": True}, "query-units")
        assert acquisition["result"]["type"] == "average"
        assert acquisition["result"]["count"] == 16
        assert invert["result"]["invert"] is True
        assert units["result"]["units"] == "amp"
    finished = [record for record in records if record["event"] == "job_finished"]
    assert len(finished) == 7
    assert all(record["state"] == "succeeded" for record in finished)
    assert len({record["worker_job_id"] for record in finished}) == 7
    assert all(record["error"] is None and record["timestamp_utc"] for record in finished)
    with _simulation_worker_process() as (restarted, _):
        assert restarted["run_id"] != first["run_id"]
        _assert_simulation_defaults(restarted)


@pytest.mark.parametrize("failure", ["export", "restore", "export-model", "restore-model"])
def test_simulation_worker_state_errors_fail_job_and_close_session(monkeypatch, failure):
    from dataclasses import replace
    from scopes_tool_core.simulator_backend import SimulatorBackend

    runtime = _runtime()
    _execute_worker_job(runtime, "acquisition", {"type": "average", "count": 16})
    retained = runtime.simulator_state
    if failure == "restore-model":
        runtime.simulator_state = replace(retained, physical_model_id="keysight-dsox2004a")
        retained = runtime.simulator_state
    with monkeypatch.context() as patch:
        if failure in {"export", "restore"}:
            def fail_state(*args):
                raise OscilloscopeError(f"simulator state {failure} failed")
            patch.setattr(SimulatorBackend, f"{failure}_instrument_state", fail_state)
        elif failure == "export-model":
            patch.setattr(SimulatorBackend, "export_instrument_state",
                          lambda self: replace(retained, physical_model_id="keysight-dsox2004a"))
        job, result = _execute_worker_job(runtime, "acquisition", {"query": True})
    assert result["state"] == "failed"
    assert result["ok"] is False
    assert result["error"]["message"]
    if failure.endswith("model"):
        assert "model" in result["error"]["message"]
    else:
        assert failure in result["error"]["message"]
    assert cli_runtime._LAST_BACKEND.closed
    assert runtime.simulator_state is retained
    assert job.exit_code != 0


@pytest.mark.parametrize("terminal_state", ["failed", "cancelled"])
def test_simulation_worker_unsuccessful_jobs_do_not_replace_state(monkeypatch, terminal_state):
    runtime = _runtime()
    _execute_worker_job(runtime, "acquisition", {"type": "average", "count": 16})
    retained = runtime.simulator_state
    dispatch = cli._dispatch_command

    def unsuccessful_dispatch(args, *, stop_requested=None):
        code = dispatch(args, stop_requested=stop_requested)
        assert code == 0
        if terminal_state == "cancelled":
            runtime.jobs[runtime.active_job_id].cancel_requested = True
            return code
        return 1

    with monkeypatch.context() as patch:
        patch.setattr(cli, "_dispatch_command", unsuccessful_dispatch)
        _, result = _execute_worker_job(runtime, "acquisition", {"type": "normal"})
    assert result["state"] == terminal_state
    assert runtime.simulator_state is retained
    _, result = _execute_worker_job(runtime, "acquisition", {"query": True})
    assert result["state"] == "succeeded"
    assert result["result"]["type"] == "average"
    assert result["result"]["count"] == 16


def test_standalone_cli_simulation_uses_defaults_after_worker_job(capsys):
    _execute_worker_job(_runtime(), "acquisition", {"type": "average", "count": 16})
    capsys.readouterr()
    assert cli.main(["acquisition", "--simulate", "--query", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["type"] == "normal"
    assert result["count"] == 8


def test_live_worker_does_not_pass_simulator_state(monkeypatch):
    runtime = _live_runtime()

    def execute(parsed, *, stop_requested=None):
        assert not hasattr(parsed, "_simulator_state")
        assert not hasattr(parsed, "_simulator_state_reporter")
        return {"ok": True, "result": {}, "files": [], "error": None}, 0

    monkeypatch.setattr(cli, "_execute_json_command", execute)
    _, result = _execute_worker_job(runtime, "identify", {})
    assert result["state"] == "succeeded"
    assert runtime.simulator_state is None


def test_simulation_worker_runtimes_in_same_process_do_not_share_state():
    first = _runtime()
    second = _runtime()
    _execute_worker_job(first, "acquisition", {"type": "average", "count": 16})
    _, result = _execute_worker_job(second, "acquisition", {"query": True})
    assert result["result"]["type"] == "normal"
    assert result["result"]["count"] == 8
    _execute_worker_job(second, "acquisition", {"type": "peak"})
    _, result = _execute_worker_job(first, "acquisition", {"query": True})
    assert result["result"]["type"] == "average"
    assert result["result"]["count"] == 16


@pytest.mark.parametrize(
    "field",
    ("support_policy_mode", "validation_allow_pending_live_support",
     "validation-allow-pending-live-support"),
)
def test_worker_cannot_request_contributor_backend_validation(field):
    with pytest.raises(OscilloscopeError, match="not available to Worker"):
        worker.parse_domain_command(
            "run",
            {field: True if field != "support_policy_mode" else "validation"},
            _live_runtime(),
        )


def _request_worker(runtime, path, data=None):
    request = urlrequest.Request(
        f"{runtime.base_url()}{path}", data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlrequest.urlopen(request, timeout=2) as response:
            return response.status, json.load(response)
    except urlerror.HTTPError as exc:
        return exc.code, json.load(exc)


def test_worker_v3_handler_failures_are_common_errors(monkeypatch):
    runtime = _runtime()
    with _worker_server(runtime):
        with monkeypatch.context() as patch:
            def fail_status():
                raise RuntimeError("status unavailable")
            patch.setattr(runtime, "status_payload", fail_status)
            status, payload = _request_worker(runtime, "/status")
        assert status == 500
        assert payload["error"]["code"] == "status_failed"
        assert "worker_state" not in payload
        with monkeypatch.context() as patch:
            def fail_parse(*args):
                raise RuntimeError("command handler unavailable")
            patch.setattr(worker, "parse_domain_command", fail_parse)
            status, payload = _post_command(runtime, {"command": "identify"})
        assert status == 500
        assert payload["error"]["code"] == "command_failed"
        assert payload["kind"] == "async_job"
        assert payload["worker_job_id"] is None
    assert payload["run_id"] == runtime.run_id
    assert payload["error"]["category"] == "worker"
    assert isinstance(payload["error"]["details"], dict)
    assert runtime.accepted == 0
    assert runtime.queue.empty()


@pytest.mark.parametrize("state", ["succeeded", "failed", "cancelled"])
def test_worker_v3_terminal_snapshot_survives_artifact_removal(tmp_path, monkeypatch, capsys, state):
    runtime = _runtime()
    events = []
    runtime.emit = lambda event, **values: events.append({"event": event, **values})
    artifact = tmp_path / "partial.csv"
    artifact.write_text("value\n1\n", encoding="utf-8")
    domain_error = {"type": "ReadFailure", "message": "partial read", "code": 42}
    started = threading.Event()
    release = threading.Event()

    def execute(parsed, *, stop_requested=None):
        started.set()
        assert release.wait(timeout=5)
        if state == "cancelled":
            runtime.jobs[runtime.active_job_id].cancel_requested = True
        return {"ok": state == "succeeded", "result": {"count": 1},
                "files": [{"kind": "csv", "path": str(artifact)}],
                "error": None if state == "succeeded" else domain_error}, (
                    0 if state == "succeeded" else 3
                )

    monkeypatch.setattr(cli, "_execute_json_command", execute)
    threading.Thread(target=worker._job_loop, args=(runtime,), daemon=True).start()
    with _worker_server(runtime):
        _, accepted = _post_command(runtime, {"command": "identify", "job_id": "snapshot"})
        assert started.wait(timeout=2)
        args = argparse.Namespace(command="status", host=runtime.host, port=runtime.port,
                                  timeout_ms=1000, client_json=True)
        try:
            assert worker.client_get(args, "/status") == 0
            active = json.loads(capsys.readouterr().out)["active_job"]
            assert active["worker_job_id"] == accepted["worker_job_id"]
            assert active["state"] == "running"
            assert active["timestamp_utc"]
        finally:
            release.set()
        runtime.queue.join()
        _, first = _request_worker(runtime, "/status")
        assert worker.client_get(args, "/status") == 0
        forwarded = json.loads(capsys.readouterr().out)
        assert forwarded["schema_version"] == 3
        assert forwarded["last_job"] == first["last_job"]
        artifact.unlink()
        # Polling must use memory only, including when files no longer exist.
        with monkeypatch.context() as patch:
            patch.setattr(Path, "exists", lambda *_: pytest.fail("status touched filesystem"))
            _, second = _request_worker(runtime, "/status")
        assert first["last_job"] == second["last_job"]
    terminals = [event for event in events if event["event"] == "job_finished"]
    assert len(terminals) == 1
    terminal = terminals[0]
    for key, value in first["last_job"].items():
        assert terminal[key] == value
    assert terminal["worker_job_id"] == accepted["worker_job_id"]
    assert terminal["timestamp_utc"]
    assert terminal["state"] == state
    assert terminal["ok"] is (state == "succeeded")
    assert terminal["result"] == {"count": 1}
    assert terminal["files"] == [{"kind": "csv", "path": str(artifact)}]
    if state == "succeeded":
        assert terminal["error"] is None
    else:
        assert terminal["error"]["category"] == "execution"
        # Cancel diagnostics and the original read error both remain accessible.
        if state == "failed":
            assert terminal["error"]["details"]["domain_error"] == domain_error
        else:
            assert terminal["error"]["details"]["domain_error"] == domain_error
            assert terminal["error"]["details"]["cancellation_error"]["type"] == "cancelled"


@pytest.mark.parametrize("body", [b"{", b"[]", b'{"extra":1}', b'{"reason":null}',
                                   b'{"schema_version":2}', b'{"schema_version":"3"}',
                                   b'{"schema_version":true}', b'{"schema_version":3.0}',
                                   b'{"schema_version":3e0}'])
def test_worker_v3_invalid_stop_does_not_stop_worker(body):
    runtime = _runtime()
    with _worker_server(runtime):
        status, payload = _request_worker(runtime, "/stop", body)
        assert status == 400
        assert payload["schema_version"] == 3
        assert payload["run_id"] == runtime.run_id
        assert payload["error"]["category"] == "validation"
        assert runtime.stopping is False
        assert _request_worker(runtime, "/status")[0] == 200


def test_worker_v3_stop_accepts_legal_bodies_without_duplicate_effects(monkeypatch):
    runtime = _runtime()
    with _worker_server(runtime):
        # Keep HTTP available only in this test to observe repeated requests.
        original_shutdown = ThreadingHTTPServer.shutdown
        shutdowns = []
        with monkeypatch.context() as patch:
            patch.setattr(ThreadingHTTPServer, "shutdown", lambda server: shutdowns.append(server))
            for body in (b"", b"{}", b'{"reason":"operator"}',
                         b'{"schema_version":3,"reason":"again"}'):
                status, payload = _request_worker(runtime, "/stop", body)
                assert status == 202
                assert payload["schema_version"] == 3
                assert payload["run_id"] == runtime.run_id
                assert payload["status"] == "accepted"
                assert payload["error"] is None
                assert payload["cancelled_jobs"] == []
        assert ThreadingHTTPServer.shutdown is original_shutdown
        assert len(shutdowns) == 1


@pytest.mark.parametrize("change", [
    {"worker_state": "starting"}, {"worker_state": "stopping"},
    {"worker_state": "running", "fatal_error": {
        "category": "worker", "code": "broken", "message": "broken", "details": {}}},
    {"features": {}}, {"features": {"common.async_jobs": {"contract_version": True}}},
    {"status_url": "http://127.0.0.1:1/status"}, {"run_id": ""},
    {"active_job": {}}, {"last_job": {"state": "succeeded"}},
])
def test_wait_ready_requires_valid_running_status(monkeypatch, capsys, change):
    runtime = _runtime()
    runtime.port = 8765
    response = runtime.status_payload() | change
    monkeypatch.setattr(worker_client, "_http_request", lambda *a, **kw: (response, 200))
    args = argparse.Namespace(command="wait-ready", host="127.0.0.1", port=8765,
                              timeout_ms=1, client_json=True)
    assert worker.client_wait_ready(args) == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload.get("ok") is not True


@pytest.mark.parametrize(("scenario", "exit_code"), [
    ("natural", 0), ("usage", 2), ("startup", 3), ("serve", 3),
    ("interrupt", 130), ("cleanup", 3), ("cleanup_after_summary", 3),
])
def test_worker_v3_subprocess_exit_and_summary_evidence(scenario, exit_code):
    import os
    script = textwrap.dedent('''
        from scopes_tool_cli import cli, worker
        import sys
        scenario = sys.argv[1]
        class Server:
            server_port = 8765
            def __init__(self, *args):
                if scenario == "startup":
                    raise OSError("bind failed")
            def serve_forever(self):
                if scenario in {"interrupt", "cleanup_after_summary"}:
                    raise KeyboardInterrupt()
                if scenario == "serve":
                    raise RuntimeError("serve failed")
            def server_close(self):
                if scenario in {"cleanup", "cleanup_after_summary"}:
                    raise OSError("close failed after summary")
        worker.ThreadingHTTPServer = Server
        arguments = ["worker", "--simulate"]
        if scenario == "usage":
            arguments += ["--model", "unknown"]
        sys.exit(cli.main(arguments))
    ''')
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    process = subprocess.run([sys.executable, "-c", script, scenario], env=env,
                             capture_output=True, text=True, timeout=10)
    assert process.returncode == exit_code, process.stderr
    records = [json.loads(line) for line in process.stdout.splitlines()]
    if scenario == "usage":
        assert records == []
        return
    assert all(record["schema_version"] == 3 for record in records)
    assert len({record["run_id"] for record in records}) == 1
    summaries = [record for record in records if record["event"] == "summary"]
    assert len(summaries) == 1
    summary = summaries[0]
    assert summary["ok"] is (scenario == "natural")
    assert summary["exit_code"] == (130 if scenario == "cleanup_after_summary" else exit_code)
    if scenario == "natural":
        assert summary["fatal_error"] is None
        assert not any(record["event"] == "stopping" for record in records)
    else:
        assert summary["fatal_error"]["category"] == "worker"
    if scenario == "cleanup_after_summary":
        assert records[-1]["event"] == "error"
        assert records[-1]["fatal"] is True
        assert records[-1]["error"]["code"] == "cleanup_failed"


def test_wait_ready_rejects_identity_change_between_polls(monkeypatch, capsys):
    runtime = _runtime()
    runtime.port = 8765
    observations = iter([
        runtime.status_payload() | {"worker_state": "starting"},
        runtime.status_payload() | {"run_id": "different-worker"},
    ])
    monkeypatch.setattr(worker_client, "_http_request", lambda *a, **kw: (next(observations), 200))
    monkeypatch.setattr(worker_client.time, "sleep", lambda _: None)
    args = argparse.Namespace(command="wait-ready", host=runtime.host, port=runtime.port,
                              timeout_ms=1000, client_json=True)
    assert worker.client_wait_ready(args) == 3
    payload = json.loads(capsys.readouterr().out)
    assert "run_id changed" in payload["error"]["message"]


@pytest.mark.parametrize("visa_library", [None, "@py"])
@pytest.mark.parametrize("command, arguments", [
    ("run", {}),
    ("serial-trigger-uart-set", {"bus": 1, "type": "rx-start"}),
])
@pytest.mark.parametrize("mode", ["live", "simulate"])
def test_worker_backend_selection_execution(monkeypatch, visa_library, command, arguments, mode):
    from scopes_tool_core.simulator_backend import SimulatorBackend

    backend = SimulatorBackend()
    opened = []

    def open_scope(resource, *, visa_library):
        opened.append((resource, visa_library))
        return cli_runtime.Oscilloscope(backend)

    monkeypatch.setattr(cli_runtime.Oscilloscope, "open", open_scope)
    runtime = _live_runtime()
    runtime.resource = "TCPIP0::scope.invalid::INSTR"
    runtime.mode = mode
    runtime.visa_library = visa_library
    parsed = worker.parse_domain_command(command, arguments, runtime)
    payload, exit_code = cli._execute_json_command(parsed)

    assert exit_code == 0
    assert payload["ok"] is True
    assert opened == ([(runtime.resource, visa_library)] if mode == "live" else [])
    assert any(item.startswith(":") for item in payload["scpi"]["sent"])
    if mode == "live":
        assert payload["scpi"]["sent"][0] == "*IDN?"
        assert backend.closed


@pytest.mark.parametrize("field, value", [
    ("visa_library", "system_visa"), ("visa-library", "system_visa"),
    ("visa_lib", "system_visa"), ("visa-library=@py", "system_visa"),
    ("model", "keysight-dsox4024a"), ("resource", "USB0::FAKE::INSTR"),
    ("simulate", True), ("live", True), ("dry_run", True),
    ("mode", False), ("mode", None), ("mode", []), ("mode=live", False),
])
@pytest.mark.parametrize("command, arguments", [
    ("run", {}),
    ("serial-trigger-uart-set", {"bus": 1, "type": "rx-start"}),
])
def test_worker_http_rejects_startup_override_before_enqueue(monkeypatch, field, value, command, arguments):
    monkeypatch.setattr(cli_runtime.Oscilloscope, "open",
                        lambda *a, **kw: pytest.fail("unexpected instrument open"))
    runtime = _live_runtime()
    runtime.visa_library = "@py"
    body = json.dumps({
        "schema_version": 3, "command": command,
        "arguments": {**arguments, field: value},
    }).encode()
    request = (b"POST /command HTTP/1.0\r\nContent-Type: application/json\r\n"
               + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    response = io.BytesIO()

    class Connection:
        def makefile(self, *args, **kwargs):
            return io.BytesIO(request)

        def sendall(self, data):
            response.write(data)

    worker._make_handler(runtime)(Connection(), ("127.0.0.1", 0), None)
    headers, data = response.getvalue().split(b"\r\n\r\n", 1)
    assert headers.splitlines()[0].split()[1] == b"400"
    payload = json.loads(data)
    assert payload["error"]["category"] == "validation"
    assert payload["worker_job_id"] is None
    assert runtime.accepted == 0
    assert runtime.jobs == {}
    assert runtime.queue.empty()


@pytest.mark.parametrize("resource, model, opens", [
    ("USB0::FAKE::INSTR", "keysight-dsox4024a", False),
    ("TCPIP0::scope.invalid::INSTR", "keysight-dsox3024a", True),
])
def test_worker_py_backend_preserves_product_policy(monkeypatch, resource, model, opens):
    from scopes_tool_core.simulator_backend import SimulatorBackend

    backend = SimulatorBackend(physical_model_id=model)
    opened = []

    def open_scope(*args, **kwargs):
        opened.append(args)
        return cli_runtime.Oscilloscope(backend)

    monkeypatch.setattr(cli_runtime.Oscilloscope, "open", open_scope)
    runtime = make_worker_runtime(mode="live", resource=resource, model=model)
    runtime.visa_library = "@py"
    parsed = worker.parse_domain_command("run", {}, runtime)
    payload, exit_code = cli._execute_json_command(parsed)

    assert exit_code != 0
    assert payload["ok"] is False
    assert bool(opened) is opens
    assert backend.history == (["*IDN?"] if opens else [])


@pytest.mark.parametrize("visa_library", [None, "@py"])
@pytest.mark.parametrize("mode", ["simulate", "live"])
def test_worker_startup_backend_option(monkeypatch, capsys, visa_library, mode):
    from types import SimpleNamespace
    from scopes_tool_cli.parser import _build_parser

    argv = ["worker", f"--{mode}"]
    if mode == "live":
        argv += ["--resource", "TCPIP0::scope.invalid::INSTR"]
    if visa_library is not None:
        argv += ["--visa-library", visa_library]
    args = _build_parser().parse_args(argv)
    runtimes = []
    monkeypatch.setattr(worker, "_make_handler", lambda runtime: runtimes.append(runtime))
    monkeypatch.setattr(worker, "_job_loop", lambda runtime: None)
    server = SimpleNamespace(server_port=8765, serve_forever=lambda: None, server_close=lambda: None)
    monkeypatch.setattr(worker, "ThreadingHTTPServer", lambda *a, **kw: server)
    monkeypatch.setattr(cli_runtime.Oscilloscope, "open",
                        lambda *a, **kw: pytest.fail("startup must not open instrument"))

    assert worker.run_worker(args) == 0
    runtime = runtimes[0]
    assert runtime.visa_library == visa_library
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [item["event"] for item in events] == ["ready", "summary"]
    status = runtime.status_payload()
    for payload in (events[0], status):
        assert payload["schema_version"] == 3
        assert payload["features"] == {"common.async_jobs": {"contract_version": 1}}
        assert payload["run_id"] == runtime.run_id
        assert "visa_library" not in payload
        assert "backend" not in payload
