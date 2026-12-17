# Scopes Orchestrator Workflows

Worker schema version: `3`

Manifest schema version: `2`; ordinary CLI schema version: `2`.

Compatibility policy: `v3-only`

This document gives Scopes-specific workflows for agents that drive the
vendor-neutral oscilloscope CLI and worker (Keysight and Tektronix profiles
alike; model-specific limits remain in the Supported Models guide). Shared lifecycle ordering is defined in
[Common Orchestrator Workflows](common-orchestrator-workflows.md). Shared event
envelope rules are defined in
[Common CLI JSON / JSONL Contract](common-cli-jsonl-contract.md). Worker
behavior is defined in [Scopes Worker Contract](scopes-worker-contract.md).

## Common v3 Compatibility

Scopes Worker uses Common schema 3 only. Send exact integer token
`schema_version: 3`; missing versions, old versions, `"3"`, `true`, `3.0`,
and `3e0` fail closed without fallback or version negotiation. Manifest
schema 2 declares `v3-only`, `[3]`, `multi_job`/`startup`,
`common.async_jobs` version 1, plus optional `common.streaming` version 1
with `deferred_start`. Ordinary Workers still adopt only Async Jobs. With
`worker --streaming --format jsonl`, the one-time
`measure-stream-start` command is a control, not a Job; its response `kind`
is `control` even when sent to a Worker without `--streaming`, which rejects
it with HTTP `400`. Existing
`stop-acquisition` and all inventory commands remain Async Jobs;
lifecycle `POST /stop` is separate. Ordinary CLI JSON, capabilities, and
domain artifacts retain their independent contracts.

## Native Background Measure Stream (opt-in)

Use `scopes-tool worker --simulate --model keysight-dsox4024a
--streaming --format jsonl --port 0` or the Live equivalent with the
operator-supplied `--live --resource <RESOURCE>`. The Stream source is not
enabled on ordinary Worker startup. Observe the ready event and `waiting`
status, run any required Scopes Setup Async Jobs to terminal completion, then
send exactly one `POST /command` with
`{"schema_version":3,"command":"measure-stream-start",
"arguments":{"measurements":[{"id":"ch1_frequency","channel":1,
"item":"frequency"},{"id":"ch2_vpp","channel":2,"item":"vpp"}],
"count":null,"interval_seconds":1.0}}`.
The command's HTTP 202 response is a control acceptance, not a sample or
active-source acknowledgement. Source `active` appears in a later JSONL
status before the first data event.

Each `sample` event represents one completed ordered multi-item Measure
cycle and contains source-local `index`, `elapsed_seconds` and
`values` with per-ID `value` (number/null), `valid`, `unit`,
`reason`. Finite Count counts entire cycles; omitted/null Count is native
unlimited. Invalid readings remain null rather than zero. The wait interval
is applied **after** cycle completion and does not guarantee a fixed sample
rate or simultaneous measurements. No Measure Log files are necessary;
the Orchestrator may independently control Capture/Dataset/CSV retention.

Setup jobs are allowed only **before** the source-start control is accepted,
and no ordinary job may be queued/running at acceptance. After acceptance
the source owns the instrument Session; competing command admission fails 409
and subsequent starts always fail 409, even after natural source end. To stop
a streaming source or release a naturally ended Worker, send existing
`POST /stop`. Ended precedes Summary and never permits further samples.
Use Tool-specific `stream_summary.completed_cycles`,
`expected_cycles`, `invalid_measurements`, `stop_reason` and
`data_integrity`, along with EOF, actual exit and cleanup evidence, to
assess completion. Do not infer the Worker has exited merely because the
source reached `ended`; do not treat `HTTP 202` as sample completion.
An interrupted finite stream is incomplete unless its original count was
actually reached. Background waveform capture and screenshots are not
supported by this feature.

## Periodic Capture Mapping

Periodic Capture is the product-facing workflow name. Both direct CLI and
Worker automation continue to use the machine-facing command `capture-batch`,
which delegates to the existing Core `CaptureBatchRequest` and
`run_capture_batch()` operation. There is no `periodic-capture` command or
alias.

Submit a Worker job with the schema 3 envelope:

```json
{
  "schema_version": 3,
  "command": "capture-batch",
  "arguments": {
    "channel": [1],
    "points": 1000,
    "format": "byte",
    "count": 10,
    "interval_seconds": 3,
    "output_dir": "/results/run-001/captures"
  }
}
```

The Worker never chooses a host destination. Orchestrators must send a
caller-owned `output_dir` for `capture-batch` and must not send `log_scpi`.

## Triggered Capture Series

Triggered Capture Series uses the machine-facing CLI and Worker command
`triggered-capture-series`, which delegates to Core
`TriggeredCaptureSeriesRequest` and `run_triggered_capture_series()`. It uses
the trigger configuration already present on the oscilloscope and does not
configure or force a trigger.

```json
{
  "schema_version": 3,
  "command": "triggered-capture-series",
  "arguments": {
    "channel": [1],
    "points": 1000,
    "format": "byte",
    "count": 10,
    "trigger_timeout_seconds": 5,
    "interval_seconds": 0,
    "output_dir": "/results/run-001/series"
  }
}
```

The Worker never chooses a host destination. Orchestrators must send a
caller-owned `output_dir` and must not send `log_scpi`. A cycle is committed only after waveform artifacts,
the post-capture system-error check, and the manifest update succeed.

## Measure Until Condition

Measure Until Condition uses the machine-facing CLI and Worker command
`measure-until`, which delegates to Core `MeasureUntilRequest` and
`run_measure_until()`. It observes one existing non-parameterized
single-channel measurement without controlling acquisition or trigger state.

```json
{
  "schema_version": 3,
  "command": "measure-until",
  "arguments": {
    "channel": 1,
    "item": "vpp",
    "operator": "gt",
    "threshold": 3.3,
    "timeout_seconds": 600,
    "interval_seconds": 1,
    "output_dir": "/results/run-001/measure-until"
  }
}
```

The Worker never chooses a host destination. Orchestrators must send a
caller-owned `output_dir` and must not send `log_scpi`. A matching committed sample succeeds with
`condition_met`; an unmet timeout fails with `condition_timeout`.

## Capture Until

Capture Until uses the machine-facing CLI and Worker command `capture-until`,
which delegates to Core `CaptureUntilRequest` and `run_capture_until()`.

```json
{
  "schema_version": 3,
  "command": "capture-until",
  "arguments": {
    "channel": [1, 2],
    "condition_channel": 1,
    "points": 1000,
    "format": "byte",
    "metric": "max",
    "operator": "gt",
    "threshold": 1.5,
    "count": 3,
    "timeout_seconds": 60,
    "interval_seconds": 0,
    "output_dir": "/results/run-001/capture-until"
  }
}
```

The condition channel must be one selected capture channel. `count` means
matching acquisitions and is limited to `1..255` by the product contract. A
match saves all selected channels from the exact capture that was analyzed.
One timeout covers the whole workflow and does not restart after a match.
Partial artifacts remain on timeout or cancellation. The Worker never chooses
the required output directory and rejects `log_scpi`.

## Capture Monitor

Capture Monitor uses the finite machine-facing CLI and Worker command
`capture-monitor`, which delegates to Core `CaptureMonitorRequest` and
`run_capture_monitor()`.

```json
{
  "schema_version": 3,
  "command": "capture-monitor",
  "arguments": {
    "channel": [1, 2],
    "points": 1000,
    "format": "byte",
    "count": 2000,
    "interval_seconds": 0,
    "retention_points": 250000,
    "save_results": true,
    "output_dir": "/results/run-001/capture-monitor"
  }
}
```

Retention defaults to `250000` points per channel and drops the oldest complete
capture on overflow. Overall metrics include all observed samples, while the
saved waveform contains only the final retained window. Repeated acquisitions
may have gaps and are not a continuous waveform. With `save_results: false`,
omit `output_dir` and expect no files. With saving enabled, cancellation after
at least one capture saves the stopped retained window while Worker state
remains `cancelled`; cancellation before the first capture creates no empty
waveform file. Final Common results remain compact and contain no waveform
sample arrays. The Worker rejects `log_scpi`.

## Worker Workflow

Scopes is a queued-job Worker with a startup-bound execution context. Live
startup `--model` maps to `expected_model_id`; simulate startup `--model` maps
to `planning_model_id`; detected live identity remains authoritative. Scopes
`/command` does not carry request-level `context`, because mode, model, and
resource are fixed at Worker startup. A top-level `context` field is not
allowed, and command arguments cannot override startup mode, model, or
resource.

Start a worker in simulator mode, requesting an available port with
`--port 0` so a stale or foreign process on a fixed port is never mistaken
for this Worker:

```text
scopes-tool worker --simulate --model keysight-dsox4024a --port 0 --format jsonl
```

For live mode, require an operator-selected resource:

```text
scopes-tool worker --live --resource USB0::...::INSTR --model keysight-dsox4024a --port 0 --format jsonl
```

Read the actual bound port from the `ready` event and use it in place of
`<PORT>` in the client examples below; verify the `run_id` matches the
`ready` event before sending commands or stop, so another process that later
takes the port is never stopped by mistake.

Wait for the Common control-plane readiness signal: read the worker stdout
JSONL `ready` event or poll `GET /status` until a valid Common Status has
`worker_state: "running"` and `fatal_error: null`. Validate schema, runtime
features, and control URLs; HTTP 200 alone does not establish readiness.
Bind the non-empty `run_id` to this Worker session and require later HTTP and
JSONL observations to agree. Managed local orchestrators apply the Common
loopback, same-origin, no-redirect and no-proxy connection rules before use;
independent CLI host options retain their existing behavior.
The Scopes CLI helper for polling is:

```text
scopes-tool wait-ready --port <PORT> --json
```

After readiness, submit Scopes domain work with the Common `/command` envelope
through `scopes-tool send-command`:

```text
scopes-tool send-command --port <PORT> --command identify --arguments-json "{}" --json
scopes-tool send-command --port <PORT> --command capture --arguments-json "{\"channel\":[1],\"points\":1000,\"csv\":\"C:/results/capture.csv\",\"meta\":\"C:/results/capture_meta.json\"}" --json
scopes-tool send-command --port <PORT> --command capture --arguments-json "{\"channel\":[1],\"points\":1000,\"csv\":\"C:/results/capture.csv\",\"meta\":\"C:/results/capture_meta.json\",\"wait_trigger\":true,\"trigger_timeout_ms\":5000,\"trigger_poll_interval_ms\":100}" --json
scopes-tool send-command --port <PORT> --command sample-rate --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command sample-rate --arguments-json "{\"query\":true,\"maximum\":true}" --json
scopes-tool send-command --port <PORT> --command acquisition-points --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command record-length --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command segmented-memory --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command force-trigger --arguments-json "{}" --json
scopes-tool send-command --port <PORT> --command dvm-enable --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command dvm-source --arguments-json "{\"channel\":1}" --json
scopes-tool send-command --port <PORT> --command dvm-mode --arguments-json "{\"mode\":\"dc-rms\"}" --json
scopes-tool send-command --port <PORT> --command dvm-auto-range --arguments-json "{\"enabled\":true}" --json
scopes-tool send-command --port <PORT> --command dvm-current --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command dvm-query --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command demo-query --arguments-json "{}" --json
scopes-tool send-command --port <PORT> --command demo-output --arguments-json "{\"enabled\":true}" --json
scopes-tool send-command --port <PORT> --command demo-function --arguments-json "{\"function\":\"runt\"}" --json
scopes-tool send-command --port <PORT> --command demo-phase --arguments-json "{\"degrees\":90}" --json
scopes-tool send-command --port <PORT> --command wgen-query --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command wgen-output --arguments-json "{\"enabled\":true}" --json
scopes-tool send-command --port <PORT> --command wgen-function --arguments-json "{\"function\":\"sine\"}" --json
scopes-tool send-command --port <PORT> --command wgen-frequency --arguments-json "{\"hz\":1000}" --json
scopes-tool send-command --port <PORT> --command wgen-voltage --arguments-json "{\"amplitude\":0.5}" --json
scopes-tool send-command --port <PORT> --command wgen-offset --arguments-json "{\"volts\":0}" --json
scopes-tool send-command --port <PORT> --command wgen-load --arguments-json "{\"load\":\"one-meg\"}" --json
scopes-tool send-command --port <PORT> --command search-state --arguments-json "{\"enabled\":true}" --json
scopes-tool send-command --port <PORT> --command search-mode --arguments-json "{\"mode\":\"edge\"}" --json
scopes-tool send-command --port <PORT> --command search-count --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-edge --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-edge --arguments-json "{\"source_channel\":1,\"level\":0.5,\"slope\":\"positive\"}" --json
scopes-tool send-command --port <PORT> --command trigger-sweep --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-sweep --arguments-json "{\"mode\":\"normal\"}" --json
scopes-tool send-command --port <PORT> --command trigger-noise-reject --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-noise-reject --arguments-json "{\"enabled\":false}" --json
scopes-tool send-command --port <PORT> --command trigger-hf-reject --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-hf-reject --arguments-json "{\"enabled\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-pulse-width --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-pulse-width --arguments-json "{\"channel\":1,\"polarity\":\"positive\",\"qualifier\":\"less_than\",\"time_seconds\":0.000001}" --json
scopes-tool send-command --port <PORT> --command trigger-runt --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-runt --arguments-json "{\"channel\":1,\"polarity\":\"either\",\"qualifier\":\"none\",\"low_level_volts\":-0.5,\"high_level_volts\":0.5}" --json
scopes-tool send-command --port <PORT> --command trigger-transition --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-transition --arguments-json "{\"channel\":1,\"slope\":\"positive\",\"qualifier\":\"greater_than\",\"time_seconds\":0.000005,\"low_level_volts\":-0.5,\"high_level_volts\":0.5}" --json
scopes-tool send-command --port <PORT> --command trigger-delay --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-delay --arguments-json "{\"arm_channel\":1,\"arm_slope\":\"positive\",\"trigger_channel\":2,\"trigger_slope\":\"negative\",\"time_seconds\":0.000001,\"count\":2}" --json
scopes-tool send-command --port <PORT> --command trigger-edge-burst --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-edge-burst --arguments-json "{\"source_channel\":1,\"slope\":\"positive\",\"count\":3,\"idle_time\":0.000001}" --json
scopes-tool send-command --port <PORT> --command trigger-tv --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-tv --arguments-json "{\"source_channel\":1,\"standard\":\"ntsc\",\"mode\":\"line-field1\",\"line\":20,\"polarity\":\"negative\"}" --json
scopes-tool send-command --port <PORT> --command trigger-pattern --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-pattern --arguments-json "{\"pattern\":\"XXX1\"}" --json
scopes-tool send-command --port <PORT> --command trigger-or --arguments-json "{\"query\":true}" --json
scopes-tool send-command --port <PORT> --command trigger-or --arguments-json "{\"pattern\":\"XXXR\"}" --json
scopes-tool send-command --port <PORT> --command channel-impedance --arguments-json "{\"channel\":1,\"impedance\":\"one-meg\"}" --json
scopes-tool send-command --port <PORT> --command channel-impedance --arguments-json "{\"channel\":1,\"impedance\":\"fifty\",\"allow_50_ohm\":true}" --json
scopes-tool send-command --port <PORT> --command channel-range --arguments-json "{\"channel\":1,\"volts_full_scale\":4}" --json
scopes-tool send-command --port <PORT> --command channel-vernier --arguments-json "{\"channel\":1,\"off\":true}" --json
```

The accepted response only means the Common envelope was accepted and the
Scopes job was enqueued. It is not command success, trigger success, or query
success. Poll status or consume the worker JSONL events:

```text
scopes-tool status --port <PORT> --json
```

Use the `job_finished` event's state, `ok`, `exit_code`, `result`, `files`,
and `error` for pass/fail decisions. `GET /status.last_job` exposes the same
in-memory terminal view for the most recent finished job. Require complete
identity, fixed completion `timestamp_utc`, state, `ok`, `result`, and Common
`error`; preserve partial results, files, and domain diagnostics. Later polls
must not replace the confirmed result. `last_job` is not history. A completed
job does not itself establish Worker shutdown or workflow completion.

For `capture` jobs with `wait_trigger`, use `result.trigger.outcome` and
`result.trigger.capture_allowed` to distinguish
natural trigger completion, forced trigger completion, timeout, and unknown
poll state. `timeout` and `unknown` outcomes do not produce capture artifacts.

Use cooperative cleanup:

```text
scopes-tool stop --port <PORT> --json
```

## Subprocess Example

This simulator example treats worker stdout events as the source of truth for
terminal outcomes. `GET /status.last_job` is the recovery and query path for the
latest terminal job. It does not rely on the subprocess return code alone.

```python
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time


events = queue.Queue()
event_backlog = []
ready = None
summary = None
workflow_error = None
stderr_lines = []
worker_errors = []
worker = subprocess.Popen(
    [
        sys.executable,
        "-m",
        "scopes_tool_cli.cli",
        "worker",
        "--simulate",
        "--model",
        "keysight-dsox4024a",
        "--port",
        "0",
        "--format",
        "jsonl",
    ],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)


def read_stdout():
    assert worker.stdout is not None
    for line in worker.stdout:
        event = json.loads(line)
        if event.get("event") == "error" and event.get("scope") == "worker":
            worker_errors.append(event)
        events.put(event)


def read_stderr():
    assert worker.stderr is not None
    for line in worker.stderr:
        stderr_lines.append(line.rstrip())


stdout_reader = threading.Thread(target=read_stdout, daemon=True)
stderr_reader = threading.Thread(target=read_stderr, daemon=True)
stdout_reader.start()
stderr_reader.start()


def wait_event(name, *, predicate=None, timeout=10):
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


try:
    ready = wait_event("ready")
    assert ready["event"] == "ready"
    assert ready["schema_version"] == 3
    assert ready["service"] == "scopes-tool"
    assert ready["run_id"]
    assert ready["features"] == {"common.async_jobs": {"contract_version": 1}}
    assert ready["host"] == "127.0.0.1"
    assert isinstance(ready["port"], int) and ready["port"] > 0
    port = str(ready["port"])
    assert ready["mode"] == "simulate"
    assert ready["model"] == "keysight-dsox4024a"
    assert ready["resource"] is None
    assert ready["command_url"].endswith("/command")
    assert ready["status_url"].endswith("/status")
    assert ready["stop_url"].endswith("/stop")
    assert "trigger_url" not in ready

    wait_ready = subprocess.run(
        [
            sys.executable,
            "-m",
            "scopes_tool_cli.cli",
            "wait-ready",
            "--port",
            port,
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    wait_payload = json.loads(wait_ready.stdout)
    assert wait_ready.returncode == 0
    assert wait_payload["run_id"] == ready["run_id"]
    assert wait_payload["service"] == "scopes-tool"
    assert wait_payload["mode"] == ready["mode"]
    assert wait_payload["model"] == ready["model"]
    assert wait_payload["resource"] == ready["resource"]
    assert wait_payload["urls"]["command_url"] == ready["command_url"]
    assert wait_payload["urls"]["status_url"] == ready["status_url"]
    assert wait_payload["urls"]["stop_url"] == ready["stop_url"]
    for name in ("command_url", "status_url", "stop_url"):
        assert wait_payload[name] == ready[name]
    assert wait_payload["worker_state"] == "running"
    assert wait_payload["fatal_error"] is None
    assert wait_payload["features"] == ready["features"]
    assert "trigger_url" not in wait_payload
    assert "trigger_url" not in wait_payload["urls"]

    client_job_id = "client-job-1"
    send = subprocess.run(
        [
            sys.executable,
            "-m",
            "scopes_tool_cli.cli",
            "send-command",
            "--port",
            port,
            "--command",
            "identify",
            "--arguments-json",
            "{}",
            "--job-id",
            client_job_id,
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    accepted = json.loads(send.stdout)
    assert send.returncode == 0
    assert accepted["status"] == "accepted"
    assert accepted["kind"] == "async_job"
    assert accepted["error"] is None
    assert accepted["command"] == "identify"
    assert accepted["job_id"] == client_job_id
    assert accepted["worker_job_id"]
    assert "artifact_path" not in accepted

    worker_job_id = accepted["worker_job_id"]

    started = wait_event(
        "job_started",
        predicate=lambda event: event.get("worker_job_id") == worker_job_id,
    )
    assert started["worker_job_id"] == worker_job_id
    assert started["job_id"] == client_job_id
    assert started["command"] == "identify"

    finished = wait_event(
        "job_finished",
        predicate=lambda event: event.get("worker_job_id") == worker_job_id,
    )
    assert finished["worker_job_id"] == worker_job_id
    assert finished["job_id"] == client_job_id
    assert finished["command"] == "identify"
    assert finished["state"] == "succeeded"
    assert finished["ok"] is True
    assert finished["exit_code"] == 0
except Exception as exc:
    workflow_error = exc
finally:
    # Stop only the Worker this process started: confirm the process now
    # answering on the port still reports the ready event's run_id.
    if ready is not None:
        status = subprocess.run(
            [
                sys.executable,
                "-m",
                "scopes_tool_cli.cli",
                "status",
                "--port",
                str(ready["port"]),
                "--json",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        try:
            status_payload = json.loads(status.stdout)
        except (ValueError, TypeError):
            status_payload = {}
        if status_payload.get("run_id") == ready["run_id"]:
            stop = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scopes_tool_cli.cli",
                    "stop",
                    "--port",
                    str(ready["port"]),
                    "--json",
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            if stop.stdout:
                json.loads(stop.stdout)
    if ready is not None:
        try:
            summary = wait_event(
                "summary",
                predicate=lambda event: event.get("run_id") == ready["run_id"],
                timeout=10,
            )
        except TimeoutError:
            pass
    try:
        worker.wait(timeout=10)
    except subprocess.TimeoutExpired:
        worker.terminate()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)

stdout_reader.join(timeout=5)
stderr_reader.join(timeout=5)

workflow_failed = (
    workflow_error is not None
    or ready is None
    or summary is None
    or summary.get("event") != "summary"
    or summary.get("run_id") != ready["run_id"]
    or summary.get("ok") is not True
    or summary.get("failed") != 0
    or summary.get("cancelled") != 0
    or summary.get("fatal_error") is not None
    or worker_errors
    or stdout_reader.is_alive()
    or stderr_reader.is_alive()
    or worker.returncode != 0
)
if workflow_failed:
    raise RuntimeError(
        "worker workflow failed: "
        f"error={workflow_error!r} "
        f"summary={summary} "
        f"worker.returncode={worker.returncode} "
        f"stderr_tail={stderr_lines[-20:]}"
    )
```

If a process is force-terminated, it may not emit the terminal `job_finished`
or final `summary` events. Treat missing terminal events or missing
summary as incomplete or failed.

## One-Shot JSON Helper

The CLI still supports single-response JSON for one-shot work:

```python
import json
import subprocess
import sys


def run_scope_json(args):
    proc = subprocess.run(
        [sys.executable, "-m", "scopes_tool_cli.cli", *args, "--json"],
        text=True,
        capture_output=True,
        check=False,
    )
    payload = json.loads(proc.stdout)
    if proc.returncode != 0 or not payload.get("ok", False):
        raise RuntimeError(
            f"scope command failed: rc={proc.returncode} payload={payload}"
        )
    return payload
```

If `--log-scpi` is used, parse stdout only. Stderr is diagnostic text.

## Simulator Workflow

Use simulator mode before any live workflow:

```python
from pathlib import Path

payload = run_scope_json([
    "capture",
    "--simulate",
    "--model", "keysight-dsox4024a",
    "--simulate-preset", "phase-shifted-pair",
    "--channel", "1",
    "--channel", "2",
    "--csv", ".tmp_tests/preset.csv",
])

for item in payload["files"]:
    assert Path(item["path"]).exists()
```

For finite workflow validation:

```python
payload = run_scope_json([
    "acquisition-check",
    "--simulate",
    "--model", "keysight-dsox4034a",
    "--output-dir", ".tmp_tests/acquisition_check",
])
assert payload["result"]["status"] == "completed"
```

## Live Capture Workflow

Live workflows must use an explicit operator-selected resource. For a one-shot
command, `--resource <RESOURCE>` selects and opts in to that single instrument.
Live worker startup
still requires `--live --resource <RESOURCE>`.

1. Optionally run `identify --resource <RESOURCE> --json`.
2. Optionally save setup with `setup-save --resource <RESOURCE> --slot N --json`.
3. Start a live worker with that same resource, or run a one-shot command with
   explicit output paths.
4. Require accepted worker jobs to emit a terminal `job_finished` event with
   `ok: true`, or require one-shot JSON `ok: true`.
5. Restore state explicitly when setup-changing commands were used.
6. Run `check-error --resource <RESOURCE> --json` when a final error
   queue check is required.

Do not scan or rotate resources during the live workflow. If discovery is
needed, run `list-resources` as a separate operator-approved step before
selecting the resource.

## Cleanup Rule

Prefer `scopes-tool stop` for worker cleanup. Stop accepts an empty body, `{}`,
or optional schema 3 and string reason, acknowledging with HTTP 202 and
`error: null`; clients also accept Common HTTP 200 acknowledgements. Repeated
stop does not repeat side effects, and because the first stop begins server
shutdown a repeated stop may receive no acknowledgement at all; that missing
acknowledgement is normal, not a cleanup failure. Acceptance does not establish job or cleanup completion.
Wait for summary, any later observable cleanup/error evidence, stdout EOF, and
actual process exit. Preserve known failure even after a successful summary
or exit 0. Keep confirmed job results separately. Natural completion requires
no extra stop or `stopping` event. Queued jobs become
`cancelled`; running jobs stop at cooperative checkpoints. If a blocking device
operation is still in progress, process termination may be required after the
operator-defined timeout.

Restore instrument state explicitly when setup-changing commands were used:
`setup-recall`, `acquisition-check --restore-type`, or the documented inverse
configuration command.
