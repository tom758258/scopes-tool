"""Check actual Windows onedir outputs without connecting to instruments."""

from __future__ import annotations

import argparse
import configparser
import email
from email.parser import BytesParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import queue
import threading
import time
import urllib.parse
import urllib.request
from contextlib import contextmanager

from release_artifacts import extract_windows_zip, release_names, verify_assets
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_EXECUTABLES = (
    "scopes-tool.exe",
    "scopes-tool-webui-launcher.exe",
    "scopes-tool-webui-host.exe",
)


def _require_file(root: Path, relative: str) -> None:
    path = root / relative
    if not path.is_file():
        raise AssertionError(f"Missing packaged file: {path}")


def _run(*command: str, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command, cwd=Path.cwd(), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90, check=False,
    )
    if result.returncode:
        raise AssertionError(
            f"Packaged command failed ({result.returncode}): {command!r}\n"
            f"stdout: {result.stdout[-2000:]}\nstderr: {result.stderr[-2000:]}"
        )
    return result.stdout


def _check_bundle_contents(directory: Path) -> None:
    if not directory.is_dir():
        raise AssertionError(f"Missing Windows onedir output: {directory}")
    for filename in (*BUNDLE_EXECUTABLES, "LICENSE", "THIRD_PARTY_NOTICES.txt",
                     "_internal/zeroconf-0.151.5.dist-info/licenses/COPYING"):
        _require_file(directory, filename)
    internal = directory / "_internal"
    if not internal.is_dir():
        raise AssertionError(f"Missing shared _internal: {internal}")
    if len([path for path in directory.rglob("_internal") if path.is_dir()]) != 1:
        raise AssertionError("Windows output must have exactly one shared _internal")
    if (directory / "resources" / "backend").exists():
        raise AssertionError("Unexpected duplicate Python backend")
    libraries = list(directory.rglob("python*.dll"))
    if not libraries or any(path.parent != internal for path in libraries):
        raise AssertionError("Python runtime libraries must exist only in the shared _internal")
    if any("portable" in path.name.lower() for path in directory.rglob("*.exe")):
        raise AssertionError("Unexpected portable executable")
    for filename in ("index.html", "styles.css", "app.js"):
        _require_file(directory, f"_internal/scopes_tool_webui/static/{filename}")
    for owner, guide in (("scopes_tool_cli/help", "cli"),
                         ("scopes_tool_webui/static/help", "webui")):
        for filename in (f"{guide}.html", f"{guide}.zh-TW.html", "supported-models.html",
                         "supported-models.zh-TW.html", "help.css"):
            relative = f"_internal/{owner}/{filename}"
            _require_file(directory, relative)
            if (directory / relative).read_bytes() != (ROOT / "src" / owner / filename).read_bytes():
                raise AssertionError(f"Packaged Help differs from runtime source: {relative}")
    if len(list(internal.glob("scopes_tool-*.dist-info/METADATA"))) != 1:
        raise AssertionError("Missing or duplicate scopes-tool distribution metadata")


def _smoke_cli(cli: str, help_root: Path, version: str) -> None:
    _run(cli, "--help")
    manifest = json.loads(_run(cli, "manifest", "--json"))
    protocol = manifest.get("worker_protocol", {})
    async_jobs = manifest.get("features", {}).get("common.async_jobs", {})
    if (manifest.get("tool_version") != version
            or type(manifest.get("schema_version")) is not int
            or manifest["schema_version"] != 2
            or protocol.get("schema_versions") != [3]
            or type(protocol["schema_versions"][0]) is not int
            or protocol.get("compatibility_policy") != "v3-only"
            or async_jobs.get("contract_version") != 1
            or type(async_jobs["contract_version"]) is not int):
        raise AssertionError("Packaged Manifest must match the release version and Common v3")
    # Echo the browser URI from a child process instead of opening a GUI.
    browser = f'"{Path(sys.executable).as_posix()}" -c "print(__import__(\'sys\').argv[1])" %s'
    browser_env = {**os.environ, "BROWSER": browser}
    for options, filename in (((), "cli.html"), (("--lang", "zh-TW"), "cli.zh-TW.html")):
        uri = _run(cli, "user-guide", *options, env=browser_env).strip()
        expected = (help_root / filename).as_uri()
        if uri != expected:
            raise AssertionError(f"Packaged User Guide URI differs: {uri!r} != {expected!r}")
    result = json.loads(_run(cli, "identify", "--simulate", "--json"))
    if result.get("ok") is not True:
        raise AssertionError(f"Packaged simulator identify did not succeed: {result!r}")


def _check_desktop(directory: Path) -> None:
    _check_bundle_contents(directory)
    _require_file(directory, "Scopes Tool.exe")
    _require_file(directory, "resources/app.asar")
    if {path.name for path in directory.glob("*.exe")} != {*BUNDLE_EXECUTABLES, "Scopes Tool.exe"}:
        raise AssertionError("Desktop root must contain exactly the four application executables")


def project(root=None):
    root = ROOT if root is None else root
    try:
        import tomllib
    except ImportError:  # Python 3.10 development environment (build depends on tomli).
        import tomli as tomllib
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def check_distribution_metadata(directory, version):
    # Only build/packaging needs packaging; Draft verification runs without it.
    from packaging.markers import Marker
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    metadata = project()
    extras = metadata.get("optional-dependencies", {})
    expected_requirements = {Requirement(raw) for raw in metadata.get("dependencies", [])}
    for extra, dependencies in extras.items():
        for raw in dependencies:
            requirement = Requirement(raw)
            marker = f'extra == "{canonicalize_name(extra)}"'
            if requirement.marker:
                marker = f"({requirement.marker}) and {marker}"
            requirement.marker = Marker(marker)
            expected_requirements.add(requirement)
    expected_extras = {canonicalize_name(extra) for extra in extras}
    _, wheel, sdist, _ = release_names(version)
    with zipfile.ZipFile(directory / wheel) as archive:
        prefix = f"scopes_tool-{version}.dist-info/"
        wheel_metadata = email.message_from_bytes(archive.read(prefix + "METADATA"))
        entry_points = configparser.ConfigParser(interpolation=None)
        entry_points.read_string(archive.read(prefix + "entry_points.txt").decode("utf-8"))
        _require(dict(entry_points["console_scripts"]) == metadata["scripts"],
                "Wheel entry points differ from project metadata")
        _require(all(any(name.startswith(package + "/") for name in archive.namelist())
                    for package in ("scopes_tool_core", "scopes_tool_cli", "scopes_tool_webui")),
                "Wheel is missing an import package")
    with tarfile.open(directory / sdist, "r:gz") as archive:
        root = f"scopes_tool-{version}"
        _require({name.split("/")[0] for name in archive.getnames()} == {root},
                 "Unexpected sdist root")
        member = archive.getmember(f"{root}/PKG-INFO")
        _require(member.isfile(), "Invalid sdist metadata member")
        with archive.extractfile(member) as stream:
            sdist_metadata = email.message_from_binary_file(stream)
    for info in (wheel_metadata, sdist_metadata):
        _require(info["Name"] == metadata["name"] and info["Version"] == version
                and info["Requires-Python"] == metadata["requires-python"],
                "Distribution metadata mismatch")
        _require({Requirement(raw) for raw in info.get_all("Requires-Dist", [])}
                == expected_requirements, "Distribution dependency metadata mismatch")
        _require({canonicalize_name(extra) for extra in info.get_all("Provides-Extra", [])}
                == expected_extras, "Distribution extra metadata mismatch")


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _check_release(directory: Path, version: str, extract_dir: Path) -> Path:
    verify_assets(directory, version)
    check_distribution_metadata(directory, version)
    extract_dir = extract_dir.resolve()
    extract_dir.relative_to((ROOT / ".tmp_tests").resolve())
    extract_dir.parent.mkdir(parents=True, exist_ok=True)
    target = extract_windows_zip(directory / release_names(version)[0], extract_dir, version)
    _check_desktop(target)
    metadata_path = next((target / "_internal").glob("scopes_tool-*.dist-info/METADATA"))
    metadata = BytesParser().parsebytes(metadata_path.read_bytes())
    if metadata["Name"] != "scopes-tool" or metadata["Version"] != version:
        raise AssertionError("Desktop distribution metadata does not match release version")
    return target


def _smoke_installed(python: Path, version: str) -> None:
    # Isolated imports must resolve inside the new environment, never src/.
    code = """
import importlib, importlib.metadata, json, pathlib, sys
assert importlib.metadata.version('scopes-tool') == sys.argv[1]
for name in ('scopes_tool_core', 'scopes_tool_cli', 'scopes_tool_webui'):
    pathlib.Path(importlib.import_module(name).__file__).resolve().relative_to(pathlib.Path(sys.prefix).resolve())
from importlib.resources import files
for package, relative, guide in (('scopes_tool_cli', 'help', 'cli'), ('scopes_tool_webui', 'static/help', 'webui')):
    root = files(package).joinpath(relative)
    for name in (guide + '.html', guide + '.zh-TW.html', 'supported-models.html', 'supported-models.zh-TW.html', 'help.css'):
        assert root.joinpath(name).is_file(), name
print(json.dumps(str(files('scopes_tool_cli').joinpath('help'))))
"""
    help_root = Path(json.loads(_run(str(python), "-I", "-c", code, version)))
    _smoke_cli(str(python.parent / "scopes-tool.exe"), help_root, version)
    _run(str(python.parent / "scopes-tool-webui.exe"), "--help")
    _require_file(python.parent, "scopes-tool-webui-launcher.exe")


@contextmanager
def process_events(args, work, label, env):
    events = queue.Queue()
    with (work / f"{label}.stderr.txt").open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(
            [str(arg) for arg in args], cwd=work, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            text=True, encoding="utf-8", errors="replace",
        )

        def reader():
            with (work / f"{label}.stdout.txt").open("w", encoding="utf-8") as log:
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    events.put(line)
            events.put(None)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()

        def event(name, timeout=30):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    line = events.get(timeout=max(0.01, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if line is None:
                    break
                payload = json.loads(line)
                if payload.get("event") == name:
                    return payload
                if payload.get("event") in {"error", "shutdown_incomplete"}:
                    raise RuntimeError(f"{label} reported an error")
            raise RuntimeError(f"{label} did not emit {name}")

        try:
            yield process, event
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            thread.join(timeout=5)
            process.stdin.close()
            process.stdout.close()


def local_url(url):
    parsed = urllib.parse.urlsplit(url)
    _require(parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
            and parsed.port and not parsed.username and not parsed.password,
            "Expected a loopback HTTP URL")
    return url


def request(url, payload=None, *, raw=False):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        local_url(url), data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    # No ambient HTTP proxy or redirects for local subprocess control.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=5) as response:
        data = response.read()
        return data if raw else json.loads(data)


RUNTIME_STEPS = ("cli", "worker", "host", "launcher")


def runtime_results():
    return [
        dict(name=name, result="NOT RUN", exit_code=None, duration_ms=0, error=None)
        for name in RUNTIME_STEPS
    ]


@contextmanager
def runtime_step(path, results, name):
    item = next(item for item in results if item["name"] == name)
    started = time.monotonic()
    try:
        yield
    except Exception:
        item.update(result="FAIL", exit_code=1, error="See local runtime logs.")
        raise
    else:
        item.update(result="PASS", exit_code=0)
    finally:
        item["duration_ms"] = round((time.monotonic() - started) * 1000)
        path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


def smoke_runtime(bundle: Path, work: Path, version: str) -> None:
    work.mkdir(parents=True, exist_ok=False)
    results_path = work / "results.json"
    results = runtime_results()
    results_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    cli = str(bundle / "scopes-tool.exe")
    output = work / "擷取 data"
    with runtime_step(results_path, results, "cli"):
        _smoke_cli(cli, bundle / "_internal/scopes_tool_cli/help", version)
        payload = json.loads(_run(cli, "acquisition-check", "--simulate", "--json",
                                  "--model", "keysight-dsox4024a", "--output-dir", str(output)))
        _require(payload.get("ok") is True and payload.get("mode") == "simulate"
                 and payload["result"]["status"] == "completed", "Packaged acquisition failed")
        report_path = Path(payload["result"]["report_path"])
        _require(report_path.is_file() and report_path.resolve().is_relative_to(output.resolve()),
                 "Missing packaged simulator report")
        _require(report_path.stat().st_size > 0, "Empty simulator output")
        moved = work / "released data"
        output.rename(moved)
        moved.rename(output)
    env = {**os.environ, "PYTHONUTF8": "1"}
    with runtime_step(results_path, results, "worker"):
        with process_events([cli, "worker", "--simulate", "--model", "keysight-dsox4024a",
                             "--host", "127.0.0.1", "--port", "0", "--format", "jsonl"],
                            work, "worker", env) as (process, event):
            ready = event("ready")
            run_id = ready["run_id"]
            _require(ready.get("schema_version") == 3 and run_id, "Worker ready contract")
            status = request(ready["status_url"])
            _require(status.get("run_id") == run_id and status.get("worker_state") == "running",
                     "Worker status correlation")
            accepted = request(ready["command_url"], {"schema_version": 3, "command": "identify",
                                                       "arguments": {}, "job_id": "release-smoke"})
            _require(accepted.get("status") == "accepted" and accepted.get("run_id") == run_id,
                     "Worker command was not accepted")
            finished = event("job_finished")
            _require(finished.get("run_id") == run_id and finished.get("ok") is True
                     and finished.get("worker_job_id") == accepted["worker_job_id"]
                     and finished.get("state") == "succeeded", "Worker job failed")
            stopped = request(ready["stop_url"], {"schema_version": 3})
            _require(stopped.get("status") == "accepted", "Worker stop failed")
            summary = event("summary")
            _require(summary.get("ok") is True and summary.get("run_id") == run_id
                     and process.wait(timeout=30) == 0, "Worker shutdown failed")
    with runtime_step(results_path, results, "host"):
        with process_events([bundle / "scopes-tool-webui-host.exe"], work, "host", env) as (process, event):
            url = local_url(event("ready")["url"]).rstrip("/")
            health = request(url + "/api/health")
            _require(health == {"status": "ok", "package": "scopes-tool-webui", "version": version},
                     "Desktop Host health mismatch")
            _require(bool(request(url + "/", raw=True)) and bool(request(url + "/static/app.js", raw=True)),
                     "Desktop Host static resources")
            _require(bool(request(url + "/api/commands")), "Desktop Host command catalog")
            process.stdin.write('{"command":"shutdown"}\n')
            process.stdin.flush()
            _require(process.wait(timeout=30) == 0, "Desktop Host shutdown failed")
    with runtime_step(results_path, results, "launcher"):
        # The Launcher is a GUI executable without a console or a self-test entry.
        # Its existing version option exits without opening the GUI.
        _run(str(bundle / "scopes-tool-webui-launcher.exe"), "--version")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mode", choices=("bundle", "desktop"))
    mode.add_argument("--release-dir", type=Path)
    mode.add_argument("--installed-python", type=Path)
    parser.add_argument("--expected-version")
    parser.add_argument("--extract-dir", type=Path)
    parser.add_argument("--layout-only", action="store_true")
    parser.add_argument("--full-runtime", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("real Windows packaging smoke requires Windows")

    if args.release_dir or args.installed_python:
        if not args.expected_version:
            parser.error("--expected-version is required for release and installed checks")
        if args.installed_python:
            _smoke_installed(args.installed_python.resolve(), args.expected_version)
        else:
            if not args.extract_dir:
                parser.error("--extract-dir under .tmp_tests is required for release checks")
            target = _check_release(args.release_dir, args.expected_version, args.extract_dir)
            if not args.layout_only:
                if args.full_runtime:
                    smoke_runtime(target, args.extract_dir.parent / "runtime", args.expected_version)
                else:
                    _smoke_cli(str(target / "scopes-tool.exe"), target / "_internal/scopes_tool_cli/help",
                               args.expected_version)
        print("Release packaging smoke passed (no hardware)")
        return 0

    bundle = ROOT / "dist" / "scopes-tool"
    target = bundle
    if args.mode == "desktop":
        target = ROOT / "dist" / "desktop" / "win-unpacked"
        _check_desktop(target)
    else:
        _check_bundle_contents(target)
    if not args.layout_only:
        version = re.search(r'^version = "([^"]+)"',
                            (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE)[1]
        _smoke_cli(str(target / "scopes-tool.exe"), target / "_internal/scopes_tool_cli/help", version)
    print(f"Windows {args.mode} packaging smoke passed (no hardware)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
