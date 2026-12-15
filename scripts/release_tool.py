"""Build, accept and transfer Scopes release artifacts without hardware."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from ci_packaging_smoke import (
    RUNTIME_STEPS, _check_desktop, check_distribution_metadata, project, runtime_results,
)
from release_artifacts import (
    create_windows_zip, linked, release_names,
    verify_assets, write_checksums,
)
from release_test_evidence import valid_evidence

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp_tests"
STEPS = ("git-source", "required-tools", "versions", "tests", "build-release",
         "release-layout", "wheel-install", "sdist-install", "preflight",
         "source-unchanged")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def relative(path):
    return path.relative_to(ROOT).as_posix()


def output_path(value, base=None, *, allow_base=False):
    base = ROOT if base is None else base
    path = Path(os.path.abspath(ROOT / value))
    base = Path(os.path.abspath(base))
    require(path.is_relative_to(base) and (allow_base or path != base),
            "Only paths under .tmp_tests are allowed for release output"
            if base == TMP else "Output must stay within its permitted root")
    require(path != ROOT and not any(path.is_relative_to(ROOT / name)
                                     for name in (".git", ".venv")),
            "Output cannot be the repository root or inside .git or .venv")
    for parent in (path, *path.parents):
        require(not linked(parent), "Linked output paths are not allowed")
        if parent == ROOT:
            break
    resolved = path.resolve()
    require(resolved.is_relative_to(base.resolve()) and resolved.is_relative_to(ROOT.resolve()),
            "Output path escapes root")
    return path


def clean_env():
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_INTERNAL__PYTHONHOME",
                "UV_PROJECT_ENVIRONMENT", "SCOPES_RELEASE_CI_TOKEN", "GH_TOKEN",
                "GITHUB_TOKEN", "PYTEST_ADDOPTS", "PYTEST_PLUGINS",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "NODE_OPTIONS", "UV_CACHE_DIR",
                "TEMP", "TMP"):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONUTF8="1")
    return env


class Runner:
    def __init__(self, logs=None):
        self.logs = logs
        self.commands = []
        self.env = clean_env()

    def __call__(self, name, *args, cwd=ROOT, timeout=1800):
        argv = [str(arg) for arg in args]
        started = time.monotonic()
        print(f"[start] {name}", flush=True)
        result = None
        timed_out = False
        stdout = stderr = ""
        try:
            result = subprocess.run(
                argv, cwd=cwd, env=self.env, capture_output=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )
            stdout, stderr = result.stdout, result.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = (exc.stdout or b"").decode("utf-8", errors="replace")
            stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
        finally:
            code = result.returncode if result is not None else None
            success = code == 0 and not timed_out
            out_path = err_path = None
            if self.logs is not None:
                out_path = self.logs / f"{name}.stdout.txt"
                err_path = self.logs / f"{name}.stderr.txt"
                out_path.write_text(stdout, encoding="utf-8")
                err_path.write_text(stderr, encoding="utf-8")
            else:
                if stdout:
                    print(stdout, end="")
                if stderr:
                    print(stderr, end="", file=sys.stderr)
            # Public evidence carries relative log references, not local argv
            # or environment values. Detailed output stays in the run directory.
            self.commands.append({
                "name": name, "command": Path(argv[0]).name,
                "arguments": argv[1:],
                "exit_code": code, "duration_ms": round((time.monotonic() - started) * 1000),
                "stdout": relative(out_path) if out_path else None,
                "stderr": relative(err_path) if err_path else None,
                "stdout_text": None, "stderr_text": None, "success": success,
                "timed_out": timed_out, "error": None if success else "Command failed",
            })
        require(success, f"{name} failed (exit {code})")
        print(f"[passed] {name}", flush=True)
        return stdout


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], env=clean_env(), encoding="utf-8"
    ).strip()


def clean_head():
    require(not git("status", "--porcelain", "--untracked-files=all"),
            "Git working tree must be clean for release acceptance")
    flags = git("ls-files", "-v").splitlines()
    require(not any(line[:1] == "S" or line[:1].islower() for line in flags),
            "Hidden tracked-file changes are not allowed")
    return git("rev-parse", "HEAD")


def version_of(root=None, requested=None, *, desktop=True):
    root = ROOT if root is None else root
    metadata = project(root)
    version = metadata["version"]
    release_names(version)
    require(metadata["name"] == "scopes-tool", "Unexpected distribution name")
    require(not requested or requested == version,
            f"Release {requested} does not match package version {version}")
    if desktop:
        package = json.loads((root / "desktop/package.json").read_text(encoding="utf-8"))
        lock = json.loads((root / "desktop/package-lock.json").read_text(encoding="utf-8"))
        require(package["version"] == lock["version"] == lock["packages"][""]["version"]
                == version, "Python / Electron / lock version mismatch")
    return version


def windows():
    require(os.name == "nt" and struct.calcsize("P") == 8
            and platform.machine().lower() in {"amd64", "x86_64"},
            "Windows x64 build environment required")


def powershell(script, *args):
    return ("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", ROOT / "scripts" / script, *args)


def snapshot(destination):
    names = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z"], env=clean_env()
    ).decode("utf-8").split("\0")
    for name in filter(None, names):
        source = ROOT / name
        require(source.resolve().is_relative_to(ROOT) and not linked(source),
                "Unsafe tracked source path")
        require(source.is_file(), "Tracked source file is missing")
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def build(release_root, version=None, invoke=None):
    windows()
    invoke = invoke or Runner()
    version = version_of(requested=version)
    root = output_path(release_root, allow_base=True)
    root.mkdir(parents=True, exist_ok=True)
    destination = output_path(root / version)
    destination.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(prefix=f".build-{version}-", dir=root) as temp:
        source = Path(temp) / "source"
        source.mkdir()
        snapshot(source)
        version_of(source, version)
        invoke("build_distributions", sys.executable, "-m", "build", source,
               "--outdir", destination)
        invoke("build_desktop", *powershell("build_desktop.ps1", "-SourceRoot", source))
        _check_desktop(source / "dist/desktop/win-unpacked")
        create_windows_zip(source / "dist/desktop/win-unpacked",
                           destination / release_names(version)[0], version)
        check_distribution_metadata(destination, version)
        write_checksums(destination, version)
    print(f"release artifacts: {destination}")
    return destination


def installed_smoke(artifact, work, version, requirements, invoke):
    work.mkdir()
    venv = work / "venv"
    invoke(f"{work.name}_venv", sys.executable, "-m", "venv", venv, cwd=work)
    python = venv / "Scripts/python.exe"
    invoke(f"{work.name}_locked_dependencies", "uv", "pip", "sync", "--require-hashes",
           "--python", python, "--link-mode", "copy", requirements, cwd=work)
    invoke(f"{work.name}_install", "uv", "pip", "install", "--no-deps",
           "--python", python, "--link-mode", "copy", artifact, cwd=work)
    invoke(f"{work.name}_smoke", sys.executable, ROOT / "scripts/ci_packaging_smoke.py",
           "--installed-python", python, "--expected-version", version, cwd=work)


def read_attempt(work):
    try:
        value = json.loads((work / "test-attempt.json").read_text(encoding="utf-8"))
        if (value["source"] in ("local", "github", "unknown")
                and value["status"] in ("passed", "failed")
                and value["failure_kind"] in (None, "ci_failure", "test_failure", "environment_failure")
                and type(value["fallback"]) is bool):
            return {key: value[key] for key in ("source", "status", "failure_kind", "fallback")}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return dict(source="unknown", status="failed", failure_kind="helper_failure", fallback=False)


def summarize(report):
    lines = ["# Scopes Tool Release Acceptance", "",
             f"Result: {'PASS' if report['ok'] else 'FAIL'}",
             f"Source commit: {report['source_commit']}", f"Version: {report['project_version']}",
             "Hardware touched: false", f"Test mode: {report['test_mode']}",
             f"Test evidence: {(report['test_evidence'] or {}).get('source', 'unavailable')}",
             f"Test attempt: {report['test_attempt']}", "",
             "| Step | Result | Exit code | Duration ms | Failure |",
             "| --- | --- | --- | --- | --- |"]
    lines.extend(f"| {s['name']} | {s['result']} | {s['exit_code']} | {s['duration_ms']} | {s['error']} |"
                 for s in report["steps"])
    lines.extend(["", "## Packaged runtime smoke", "",
                  "| Check | Result | Exit code | Duration ms | Failure |",
                  "| --- | --- | --- | --- | --- |"])
    lines.extend(f"| {s['name']} | {s['result']} | {s['exit_code']} | {s['duration_ms']} | {s['error']} |"
                 for s in report["runtime_steps"])
    lines.extend(["", "## Accepted artifact SHA-256"])
    lines.extend(f"- {name}: {digest}" for name, digest in (report["artifact_hashes"] or {}).items())
    return "\n".join(lines) + "\n"


def write_report(work, report):
    def write(directory, value):
        (directory / "report.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        (directory / "summary.md").write_text(summarize(value), encoding="utf-8")

    write(work, report)
    shareable = work / "shareable"
    shareable.mkdir()
    write(shareable, shareable_report(report))


def shareable_report(report):
    # Keep the existing allowlisted shareable projection. No raw logs, argv,
    # arbitrary error text, local environment or absolute paths are uploaded.
    safe = {key: report[key] for key in (
        "schema_version", "kind", "ok", "acceptance_mode", "source_commit",
        "final_source_commit", "project_version", "hardware_touched", "test_mode",
        "test_attempt", "duration_ms", "artifact_hashes",
    )}
    safe["redaction_applied"] = True
    for key in ("source_commit", "final_source_commit"):
        if not isinstance(safe[key], str) or len(safe[key]) not in (40, 64) or any(ch not in "0123456789abcdef" for ch in safe[key]):
            safe[key] = None
    safe["test_evidence"] = None
    if report["test_evidence"] is not None:
        safe["test_evidence"] = {key: report["test_evidence"][key] for key in (
            "source", "profile", "status", "commit_sha", "hardware_touched", "reused",
            "repository", "run_id", "run_attempt", "job_id", "environment_digest",
        ) if key in report["test_evidence"]}
    for field in ("steps", "runtime_steps"):
        safe[field] = [
            dict(name=item["name"], result=item["result"], exit_code=item["exit_code"],
                 duration_ms=item["duration_ms"],
                 error="See local report." if item["result"] == "FAIL" else None)
            for item in report[field]
        ]
    safe["commands"] = [{key: item[key] for key in ("name", "exit_code", "duration_ms", "success")}
                        for item in report["commands"]]
    return safe


def acceptance(output_root, mode):
    root = output_path(output_root, TMP, allow_base=True)
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    invoke = Runner(work)
    started = time.monotonic()
    report = {
        "schema_version": 1, "kind": "scopes-tool-release-acceptance",
        "ok": False, "acceptance_mode": "committed-clean-head",
        "source_commit": None, "final_source_commit": None, "project_version": None,
        "hardware_touched": False, "test_mode": mode, "test_evidence": None, "test_attempt": None,
        "duration_ms": 0, "artifact_hashes": None, "commands": invoke.commands,
        "runtime_steps": runtime_results(),
        "steps": [{"name": name, "result": "NOT RUN", "exit_code": None,
                   "duration_ms": 0, "error": None} for name in STEPS],
    }
    actions = os.environ.get("GITHUB_ACTIONS") == "true"
    invoke.env["UV_CACHE_DIR"] = str(work / "uv-cache")
    (work / "temp").mkdir()
    invoke.env["TEMP"] = invoke.env["TMP"] = str(work / "temp")

    def step(name, operation):
        item = next(s for s in report["steps"] if s["name"] == name)
        start = time.monotonic()
        first_command = len(invoke.commands)
        print(f"[start] {name}", flush=True)
        try:
            result = operation()
        except Exception as exc:
            code = invoke.commands[-1]["exit_code"] if len(invoke.commands) > first_command else None
            item.update(result="FAIL", exit_code=code or 1, error=str(exc))
            raise
        else:
            item.update(result="PASS", exit_code=0)
            return result
        finally:
            item["duration_ms"] = round((time.monotonic() - start) * 1000)
            print(f"[{item['result']}] {name}", flush=True)

    def tools():
        windows()
        require(Path(sys.prefix).resolve() == (ROOT / ".venv").resolve(),
                "Run release acceptance with the project .venv Python")
        require(not sys.flags.optimize, "Python optimization must be disabled")
        for name, argv in (
            ("git-version", ("git", "--version")),
            ("uv-version", ("uv", "--version")),
            ("node-version", ("node", "-e", "const [a,b]=process.versions.node.split('.').map(Number); if(a<22||(a===22&&b<12))process.exit(1); console.log(process.version)")),
            ("npm-version", ("cmd.exe", "/d", "/c", "npm.cmd", "--version")),
            ("python-tools", (sys.executable, "-I", "-c",
                              "import build, PyInstaller, tkinter; root=tkinter.Tk(); root.withdraw(); root.update(); root.destroy()")),
            ("powershell-version", ("pwsh", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()")),
        ):
            invoke(name, *argv)
        try:
            invoke("uv-environment-check", "uv", "sync", "--check", "--locked",
                   "--all-extras", "--python", sys.executable)
        except RuntimeError:
            print("Synchronize the project environment: uv sync --all-extras --locked --link-mode=copy",
                  file=sys.stderr)
            raise

    def tests():
        if actions and mode == "Auto" and os.environ.get("SCOPES_RELEASE_CI_TOKEN"):
            invoke.env["SCOPES_RELEASE_CI_TOKEN"] = os.environ["SCOPES_RELEASE_CI_TOKEN"]
        try:
            raw = invoke("test-evidence", sys.executable, ROOT / "scripts/release_test_evidence.py",
                         "--commit", report["source_commit"], "--mode", mode, "--run-dir", work)
            value = json.loads(raw)
            require(valid_evidence(value, report["source_commit"], mode,
                                   repository=os.environ.get("GITHUB_REPOSITORY"), actions=actions),
                    "Invalid release test evidence")
            report["test_evidence"] = value
        finally:
            invoke.env.pop("SCOPES_RELEASE_CI_TOKEN", None)
            attempt = report["test_attempt"] = read_attempt(work)
            candidate = report["test_evidence"]
            diagnostics = work / "test-evidence.shareable.txt"
            invalid = candidate is not None and (
                attempt["status"] != "passed" or attempt["failure_kind"] is not None
                or attempt["source"] != candidate["source"]
                or attempt["fallback"] != (actions and mode == "Auto"
                                            and attempt["source"] == "local")
                or not diagnostics.is_file()
            )
            if invalid:
                report["test_evidence"] = None
            if report["test_evidence"] is None and attempt["status"] == "passed":
                attempt.update(status="failed", failure_kind="invalid_evidence")
            if not diagnostics.is_file():
                diagnostics.write_text("Test diagnostics unavailable.\n", encoding="utf-8")
            with diagnostics.open("a", encoding="utf-8") as stream:
                stream.write(f"\nAcceptance tests: {attempt['status']}; source={attempt['source']}; "
                             f"fallback={attempt['fallback']}; failure={attempt['failure_kind']}\n")
                if report["test_evidence"] is not None:
                    stream.write(f"Evidence reused: {candidate['reused']}\n")
            require(not invalid, "Missing or inconsistent test attempt")

    def layout():
        report["artifact_hashes"] = verify_assets(directory, version)
        try:
            invoke("release-smoke", sys.executable, ROOT / "scripts/ci_packaging_smoke.py",
                   "--release-dir", directory, "--expected-version", version,
                   "--extract-dir", work / "Windows 封裝測試", "--full-runtime", cwd=work)
        finally:
            # Retain completed subchecks even when the child exits nonzero.
            try:
                results = json.loads((work / "runtime/results.json").read_text(encoding="utf-8"))
                if valid_steps(results, RUNTIME_STEPS):
                    report["runtime_steps"] = results
            except (OSError, ValueError, TypeError):
                pass
        require(passed_steps(report["runtime_steps"], RUNTIME_STEPS),
                "Missing or incomplete packaged runtime results")
        invoke("export-locked-runtime", "uv", "export", "--locked", "--extra", "all",
               "--no-dev", "--no-emit-project", "--format", "requirements-txt",
               "--output-file", work / "requirements.txt")

    def unchanged():
        report["final_source_commit"] = clean_head()
        require(report["final_source_commit"] == report["source_commit"], "Git HEAD changed")
        verify_assets(directory, version, accepted_hashes=report["artifact_hashes"])

    try:
        report["source_commit"] = step("git-source", clean_head)
        step("required-tools", tools)
        version = report["project_version"] = step("versions", version_of)
        step("tests", tests)
        directory = step("build-release", lambda: build(work / "release", version, invoke))
        step("release-layout", layout)
        for label, name in zip(("wheel", "sdist"), release_names(version)[1:3]):
            step(f"{label}-install", lambda: installed_smoke(
                directory / name, work / label, version, work / "requirements.txt", invoke))
        step("preflight", lambda: invoke("preflight", *powershell(
            "preflight-cli.ps1", "-Target", "all", "-Python", sys.executable,
            "-OutputRoot", work / "preflight")))
        step("source-unchanged", unchanged)
        report["ok"] = True
    except Exception as exc:
        if not actions:
            print(str(exc), file=sys.stderr)
        else:
            print("Release acceptance failed; see shareable report.", file=sys.stderr)
    finally:
        report["duration_ms"] = round((time.monotonic() - started) * 1000)
        write_report(work, report)
    print(f"Acceptance report: {relative(work / 'report.json')}")
    require(report["ok"], "Release acceptance failed")


def nonnegative_integer(value):
    return type(value) is int and value >= 0


def valid_steps(items, names):
    if not isinstance(items, list) or len(items) != len(names):
        return False
    for item, name in zip(items, names, strict=True):
        if (not isinstance(item, dict) or item.get("name") != name
                or not nonnegative_integer(item.get("duration_ms"))
                or not {"result", "exit_code", "error"} <= item.keys()):
            return False
        result, code, error = item["result"], item["exit_code"], item["error"]
        if result == "PASS":
            if type(code) is not int or code != 0 or error is not None:
                return False
        elif result == "FAIL":
            if type(code) is not int or code == 0 or not isinstance(error, str) or not error:
                return False
        elif result == "NOT RUN":
            if code is not None or error is not None or item["duration_ms"] != 0:
                return False
        else:
            return False
    return True


def passed_steps(items, names):
    return valid_steps(items, names) and all(item["result"] == "PASS" for item in items)


def validate_report(report, version, commit, mode, *, actions=False, repository=None):
    require(type(report.get("schema_version")) is int and report["schema_version"] == 1
            and report.get("ok") is True and report.get("hardware_touched") is False
            and all(report.get(key) == value for key, value in {
                "kind": "scopes-tool-release-acceptance", "acceptance_mode": "committed-clean-head",
                "source_commit": commit, "final_source_commit": commit,
                "project_version": version, "test_mode": mode,
            }.items()), "Acceptance report does not match this release")
    require(passed_steps(report.get("steps"), STEPS), "All acceptance steps must pass")
    require(passed_steps(report.get("runtime_steps"), RUNTIME_STEPS),
            "All packaged runtime checks must pass")
    commands = report.get("commands")
    require(nonnegative_integer(report.get("duration_ms"))
            and isinstance(commands, list) and bool(commands)
            and all(isinstance(item, dict) and isinstance(item.get("name"), str)
                    and bool(item["name"]) and item.get("success") is True
                    and type(item.get("exit_code")) is int and item["exit_code"] == 0
                    and nonnegative_integer(item.get("duration_ms")) for item in commands),
            "Missing or invalid acceptance diagnostics")
    evidence = report["test_evidence"]
    require(valid_evidence(evidence, commit, mode, repository=repository, actions=actions),
            "Invalid release test evidence")
    attempt = report["test_attempt"]
    require(attempt["status"] == "passed" and attempt["source"] == evidence["source"]
            and attempt["failure_kind"] is None and type(attempt["fallback"]) is bool
            and attempt["fallback"] == (actions and mode == "Auto" and evidence["source"] == "local"),
            "Invalid test attempt")
    hashes = report["artifact_hashes"]
    require(isinstance(hashes, dict) and set(hashes) == set(release_names(version))
            and all(isinstance(digest, str) and len(digest) == 64
                    and all(ch in "0123456789abcdef" for ch in digest)
                    for digest in hashes.values()),
            "Missing original artifact hashes")
    return hashes


def verify_accepted(directory, report_path, version, commit, mode):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    hashes = validate_report(report, version, commit, mode,
                             actions=os.environ.get("GITHUB_ACTIONS") == "true",
                             repository=os.environ.get("GITHUB_REPOSITORY"))
    return verify_assets(directory, version, accepted_hashes=hashes)


def stage(output_root, destination, version, commit, mode):
    root = output_path(output_root, TMP, allow_base=True)
    reports = list(root.glob("run-*/report.json"))
    require(len(reports) == 1, "Expected exactly one acceptance report")
    report_path = output_path(reports[0], TMP)
    require(git("rev-parse", "HEAD") == commit, "Checkout commit mismatch")
    source = output_path(report_path.parent / "release" / version, TMP)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    shared_path = output_path(report_path.parent / "shareable/report.json", TMP)
    shared = json.loads(shared_path.read_text(encoding="utf-8"))
    context = dict(actions=os.environ.get("GITHUB_ACTIONS") == "true",
                   repository=os.environ.get("GITHUB_REPOSITORY"))
    hashes = validate_report(report, version, commit, mode, **context)
    require(shared == shareable_report(report), "Shareable report differs from original acceptance report")
    validate_report(shared, version, commit, mode, **context)
    verify_assets(source, version, accepted_hashes=hashes)
    destination = output_path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    for name in release_names(version):
        shutil.copy2(source / name, destination / name)
    verify_assets(destination, version, accepted_hashes=hashes)


def stage_build(mode, destination, version):
    destination = output_path(destination)
    if mode == "release":
        source = output_path(ROOT / "release" / version)
        hashes = verify_assets(source, version)
        destination.mkdir(parents=True, exist_ok=False)
        for name in release_names(version):
            shutil.copy2(source / name, destination / name)
        verify_assets(destination, version, accepted_hashes=hashes)
    else:
        source = output_path(ROOT / ("dist/scopes-tool" if mode == "bundle" else "dist/desktop/win-unpacked"))
        require(source.is_dir(), "Missing Windows build output")

        def entries(directory):
            for path in sorted(directory.iterdir()):
                require(not linked(path) and path.resolve().is_relative_to(source.resolve()),
                        "Linked Windows build output is not allowed")
                require(path.is_dir() or path.is_file(), "Unexpected Windows build output")
                yield path
                if path.is_dir():
                    yield from entries(path)

        paths = list(entries(source))
        require(any(path.is_file() for path in paths), "Empty Windows build output")
        destination.mkdir(parents=True, exist_ok=False)
        with zipfile.ZipFile(destination / f"scopes-tool-{mode}-windows-x64.zip", "x",
                             compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(source, "scopes-tool")
            for path in paths:
                archive.write(path, f"scopes-tool/{path.relative_to(source).as_posix()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("build")
    p.add_argument("--release-root", type=Path, default=Path("release"))
    p = commands.add_parser("acceptance")
    p.add_argument("--output-root", type=Path, default=Path(".tmp_tests/release_acceptance"))
    p.add_argument("--test-mode", choices=("Auto", "Full"), default="Auto")
    p = commands.add_parser("stage")
    p.add_argument("--output-root", type=Path, required=True)
    p.add_argument("--destination", type=Path, required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--test-mode", choices=("Auto", "Full"), required=True)
    p = commands.add_parser("stage-build")
    p.add_argument("--mode", choices=("bundle", "desktop", "release"), required=True)
    p.add_argument("--destination", type=Path, required=True)
    p.add_argument("--version", required=True)
    p = commands.add_parser("verify-assets")
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--report", type=Path)
    p.add_argument("--commit")
    p.add_argument("--test-mode", choices=("Auto", "Full"))
    args = parser.parse_args()
    if args.command == "build":
        build(args.release_root)
    elif args.command == "acceptance":
        acceptance(args.output_root, args.test_mode)
    elif args.command == "stage":
        stage(args.output_root, args.destination, args.version, args.commit, args.test_mode)
    elif args.command == "stage-build":
        stage_build(args.mode, args.destination, args.version)
    elif args.report:
        require(args.commit and args.test_mode, "A report requires an expected commit and test mode")
        verify_accepted(args.directory, args.report, args.version, args.commit, args.test_mode)
    else:
        require(not args.commit and not args.test_mode, "A commit or test mode requires a report")
        verify_assets(args.directory, args.version)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Release tooling failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
