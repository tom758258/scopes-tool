"""No-hardware smoke checks for packaged Scopes executables.

Basic checks cover the packaged CLI, Manifest/Common v3, bilingual Help and
simulator identify.  Formal release acceptance additionally executes the
Launcher, a simulated Worker lifecycle and the Desktop Host loopback
lifecycle.  Nothing here opens a real instrument resource.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from release_artifacts import validate_desktop_directory
from release_builders import Runner, require


def _default_invoke():
    return Runner()


def smoke_cli(cli, help_root, version, invoke=None, *, name_prefix="packaged"):
    """Run packaged CLI help, Manifest, bilingual Help and SIM identify."""
    invoke = invoke or _default_invoke()
    cli = str(cli)
    help_root = Path(help_root).resolve()
    invoke(f"{name_prefix}_cli_help", cli, "--help", timeout=90)
    manifest = json.loads(invoke(f"{name_prefix}_manifest", cli, "manifest", "--json", timeout=90))
    protocol = manifest.get("worker_protocol", {}) if isinstance(manifest, dict) else {}
    async_jobs = (
        manifest.get("features", {}).get("common.async_jobs", {})
        if isinstance(manifest, dict)
        else {}
    )
    require(
        isinstance(manifest, dict)
        and manifest.get("tool_version") == version
        and type(manifest.get("schema_version")) is int
        and manifest["schema_version"] == 2
        and protocol.get("schema_versions") == [3]
        and type(protocol["schema_versions"][0]) is int
        and protocol.get("compatibility_policy") == "v3-only"
        and async_jobs.get("contract_version") == 1
        and type(async_jobs["contract_version"]) is int,
        "Packaged Manifest must match the release version and Common v3",
    )
    # Echo the browser URI from a child process instead of opening a GUI.
    browser = (
        f'"{Path(sys.executable).as_posix()}" '
        "-c \"print(__import__('sys').argv[1])\" %s"
    )
    for options, filename, label in (
        ((), "cli.html", "en"),
        (("--lang", "zh-TW"), "cli.zh-TW.html", "zh_tw"),
    ):
        uri = invoke(
            f"{name_prefix}_user_guide_{label}",
            cli,
            "user-guide",
            *options,
            timeout=90,
            env={"BROWSER": browser},
        ).strip()
        require(
            uri == (help_root / filename).as_uri(),
            f"Packaged User Guide URI differs: {uri!r}",
        )
    result = json.loads(
        invoke(f"{name_prefix}_sim_identify", cli, "identify", "--simulate", "--json", timeout=90)
    )
    require(
        isinstance(result, dict) and result.get("ok") is True,
        f"Packaged simulator identify did not succeed: {result!r}",
    )


def smoke_launcher(launcher, version, invoke=None, *, name_prefix="packaged"):
    """Execute the packaged Launcher without opening its GUI."""
    invoke = invoke or _default_invoke()
    output = invoke(f"{name_prefix}_launcher_version", str(launcher), "--version", timeout=90)
    require(
        output.strip() == f"scopes-tool-webui-launcher {version}",
        f"Packaged Launcher version differs: {output.strip()!r}",
    )
    help_text = invoke(f"{name_prefix}_launcher_help", str(launcher), "--help", timeout=90)
    require("Launcher" in help_text, "Packaged Launcher help is missing")


def _loopback_url(url, label):
    parsed = urlparse(url)
    require(
        parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"},
        f"{label} must use a loopback URL",
    )
    return parsed


def _read_lines(stream, lines: queue.Queue) -> None:
    try:
        for line in stream:
            lines.put(line)
    except (OSError, ValueError):
        pass
    finally:
        lines.put(None)


def _next_json(lines: queue.Queue, timeout: float, label: str):
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        require(remaining > 0, f"{label} timed out")
        try:
            line = lines.get(timeout=remaining)
        except queue.Empty:
            raise RuntimeError(f"{label} timed out") from None
        require(line is not None, f"{label} ended before the expected event")
        if line.strip():
            return json.loads(line)


def _request_json(url, *, payload=None, timeout=5):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=data,
        method="GET" if payload is None else "POST",
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=timeout) as response:
        return response.status, json.load(response)


def smoke_worker(cli, invoke=None, *, timeout=30):
    """Run one simulated Worker: ready, identify job, stop and summary."""
    started = time.monotonic()
    argv = [str(cli), "worker", "--simulate", "--port", "0", "--format", "jsonl"]
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("PYTEST_") or key in {"SCOPES_TOOL_RESOURCE"}:
            env.pop(key, None)
    env["PYTHONNOUSERSITE"] = "1"
    process = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    lines: queue.Queue = queue.Queue()
    reader = threading.Thread(
        target=_read_lines, args=(process.stdout, lines), daemon=True
    )
    reader.start()
    records = []
    ready = None
    try:
        deadline = time.monotonic() + timeout
        while ready is None:
            event = _next_json(lines, max(0.1, deadline - time.monotonic()), "Worker ready")
            records.append(event)
            if event.get("event") == "ready":
                ready = event
        require(
            ready.get("schema_version") == 3
            and type(ready.get("schema_version")) is int
            and ready.get("features") == {"common.async_jobs": {"contract_version": 1}}
            and isinstance(ready.get("run_id"), str)
            and ready["run_id"],
            "Simulated Worker ready event does not match Common v3",
        )
        for key in ("command_url", "status_url", "stop_url"):
            _loopback_url(ready[key], f"Worker {key}")
        status, accepted = _request_json(
            ready["command_url"],
            payload={
                "schema_version": 3,
                "command": "identify",
                "arguments": {},
                "job_id": "release-acceptance-identify",
            },
        )
        require(
            status == 202
            and accepted.get("schema_version") == 3
            and accepted.get("run_id") == ready["run_id"]
            and accepted.get("job_id") == "release-acceptance-identify"
            and accepted.get("error") is None,
            "Simulated Worker did not accept the identify job",
        )
        deadline = time.monotonic() + 15
        while True:
            _, worker_status = _request_json(ready["status_url"])
            job = worker_status.get("last_job") or {}
            if job.get("worker_job_id") == accepted.get("worker_job_id"):
                require(
                    job.get("state") == "succeeded" and job.get("ok") is True,
                    f"Simulated Worker identify job did not succeed: {job!r}",
                )
                break
            require(time.monotonic() < deadline, "Simulated Worker job timed out")
            time.sleep(0.05)
        status, acknowledgement = _request_json(ready["stop_url"], payload={})
        require(
            status == 202
            and acknowledgement.get("schema_version") == 3
            and acknowledgement.get("run_id") == ready["run_id"]
            and acknowledgement.get("error") is None,
            "Simulated Worker stop was not acknowledged",
        )
        process.wait(timeout=15)
        while True:
            line = lines.get(timeout=5)
            if line is None:
                break
            if line.strip():
                records.append(json.loads(line))
        require(process.returncode == 0, "Simulated Worker did not exit cleanly")
        require(
            records
            and records[-1].get("event") == "summary"
            and records[-1].get("ok") is True
            and records[-1].get("fatal_error") is None
            and records[-1].get("exit_code") == 0
            and all(record.get("schema_version") == 3 for record in records)
            and all(record.get("run_id") == ready["run_id"] for record in records),
            "Simulated Worker summary does not match Common v3",
        )
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        stderr = process.stderr.read() if process.stderr else ""
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()
        if invoke is not None and hasattr(invoke, "record"):
            invoke.record(
                "packaged_worker_simulate",
                argv,
                process.returncode,
                round((time.monotonic() - started) * 1000),
                success=process.returncode == 0,
            )
        if process.returncode not in (0, None) and stderr:
            print(stderr[-2000:], file=sys.stderr)
    print("[passed] packaged_worker_simulate", flush=True)


def smoke_host(host, invoke=None, *, timeout=20):
    """Run the Desktop Host: ready, loopback health and stdin shutdown."""
    started = time.monotonic()
    argv = [str(host)]
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("PYTEST_") or key in {"SCOPES_TOOL_RESOURCE"}:
            env.pop(key, None)
    env["PYTHONNOUSERSITE"] = "1"
    process = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    lines: queue.Queue = queue.Queue()
    reader = threading.Thread(
        target=_read_lines, args=(process.stdout, lines), daemon=True
    )
    reader.start()
    try:
        ready = _next_json(lines, timeout, "Desktop Host ready")
        require(
            ready.get("event") == "ready" and isinstance(ready.get("url"), str),
            f"Desktop Host did not report ready: {ready!r}",
        )
        _loopback_url(ready["url"], "Desktop Host URL")
        try:
            status, health = _request_json(ready["url"].rstrip("/") + "/api/health")
        except (OSError, URLError, ValueError) as exc:
            raise RuntimeError(f"Desktop Host health check failed: {exc}") from exc
        require(
            status == 200
            and health.get("status") == "ok"
            and health.get("package") == "scopes-tool-webui",
            f"Desktop Host health response differs: {health!r}",
        )
        process.stdin.write(json.dumps({"command": "shutdown"}) + "\n")
        process.stdin.flush()
        process.wait(timeout=timeout)
        require(process.returncode == 0, "Desktop Host did not shut down cleanly")
        while True:
            line = lines.get(timeout=5)
            if line is None:
                break
            if line.strip():
                event = json.loads(line)
                require(
                    event.get("event") != "shutdown_incomplete",
                    "Desktop Host reported incomplete shutdown",
                )
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        stderr = process.stderr.read() if process.stderr else ""
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass
        if invoke is not None and hasattr(invoke, "record"):
            invoke.record(
                "packaged_desktop_host",
                argv,
                process.returncode,
                round((time.monotonic() - started) * 1000),
                success=process.returncode == 0,
            )
        if process.returncode not in (0, None) and stderr:
            print(stderr[-2000:], file=sys.stderr)
    print("[passed] packaged_desktop_host", flush=True)


def smoke_desktop_bundle(directory, version, invoke=None, *, extended=False):
    """Validate layout and run packaged smoke checks for one Desktop tree."""
    directory = Path(directory)
    validate_desktop_directory(directory, version)
    invoke = invoke or _default_invoke()
    smoke_cli(
        directory / "scopes-tool.exe",
        directory / "_internal/scopes_tool_cli/help",
        version,
        invoke,
    )
    if extended:
        smoke_launcher(directory / "scopes-tool-webui-launcher.exe", version, invoke)
        smoke_worker(directory / "scopes-tool.exe", invoke)
        smoke_host(directory / "scopes-tool-webui-host.exe", invoke)
