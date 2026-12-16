"""Formal Scopes release acceptance and same-run artifact handoff.

Acceptance always runs the complete no-hardware test suite once on a clean
committed HEAD, builds once from a snapshot of that commit, and records the
SHA-256 of the four original artifacts.  It never reuses an earlier test
result and never contacts GitHub; only the artifacts verified by the same
passed run may be staged or handed to an optional Draft Release.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import uuid

from desktop_bundle_smoke import smoke_cli, smoke_desktop_bundle, smoke_launcher
from release_artifacts import (
    extract_windows_zip,
    linked,
    release_names,
    verify_assets,
)
from release_builders import (
    ROOT,
    TMP,
    CommandError,
    Runner,
    build_release,
    check_distribution_metadata,
    clean_head,
    git,
    npm_command,
    output_path,
    powershell,
    require,
    require_project_python,
    snapshot_head,
    version_of,
    windows,
)


STEPS = (
    "git-source",
    "required-tools",
    "versions",
    "tests",
    "build-release",
    "release-layout",
    "wheel-install",
    "sdist-install",
    "packaged-smoke",
    "preflight",
    "source-unchanged",
)
FULL_TEST_COMMAND = (
    "-E",
    "-s",
    "-m",
    "pytest",
    "tests",
    "-q",
    "-rs",
    "-m",
    "not hardware",
    "-p",
    "no:cacheprovider",
)

TEST_CHECKS = (
    "pytest",
    "desktop-node",
    "ruff",
    "text-hygiene",
    "whitespace",
    "webui-js-syntax",
)

INSTALL_CHECK = """
import importlib, importlib.metadata, json, pathlib, sys
assert importlib.metadata.version('scopes-tool') == sys.argv[1]
for name in ('scopes_tool_core', 'scopes_tool_cli', 'scopes_tool_webui'):
    pathlib.Path(importlib.import_module(name).__file__).resolve().relative_to(
        pathlib.Path(sys.prefix).resolve()
    )
from importlib.resources import files
for package, relative, guide in (
    ('scopes_tool_cli', 'help', 'cli'),
    ('scopes_tool_webui', 'static/help', 'webui'),
):
    root = files(package).joinpath(relative)
    for name in (
        guide + '.html', guide + '.zh-TW.html', 'supported-models.html',
        'supported-models.zh-TW.html', 'help.css',
    ):
        assert root.joinpath(name).is_file(), name
entry_points = {
    entry.name: entry.value
    for entry in importlib.metadata.entry_points(group='console_scripts')
    if entry.name.startswith('scopes-tool')
}
assert entry_points == {
    'scopes-tool': 'scopes_tool_cli.cli:main',
    'scopes-tool-webui': 'scopes_tool_webui.server:main',
    'scopes-tool-webui-launcher': 'scopes_tool_webui.launcher:main',
}, entry_points
print(json.dumps(str(files('scopes_tool_cli').joinpath('help'))))
"""


def safe_test_summary(name, output):
    """Keep only known test statistics and explicitly safe skip reasons."""
    if name == "pytest":
        counts = r"\d+ (?:passed|failed|skipped|deselected|errors?|warnings?|xfailed|xpassed)"
        pattern = rf"({counts}(?:, {counts})*)(?: in [0-9.]+s(?: \([0-9:]+\))?)?"
        summary = []
        for line in reversed(output.splitlines()):
            match = re.fullmatch(pattern, line.strip("= "))
            if match:
                summary.append(match[1])
                break
        for reason in (
            "Windows PowerShell required",
            "requires Windows PowerShell",
            "requires PowerShell",
            "symlink creation is not available",
            "Windows only",
        ):
            if any(
                line.startswith("SKIPPED ") and line.endswith(": " + reason)
                for line in output.splitlines()
            ):
                summary.append("SKIPPED: " + reason)
        return summary
    if name == "desktop-node":
        return [
            line
            for line in output.splitlines()
            if re.fullmatch(r"# (?:tests|pass|fail|skipped|cancelled|todo) \d+", line)
        ]
    return []


def whitespace_command():
    """First-parent whitespace check; a shallow boundary is not a root commit."""
    import subprocess

    from release_builders import clean_env

    headers = subprocess.check_output(
        ["git", "-C", str(ROOT), "cat-file", "-p", "HEAD"], env=clean_env()
    ).split(b"\n\n", 1)[0]
    parents = [
        line[7:].decode("ascii")
        for line in headers.splitlines()
        if line.startswith(b"parent ")
    ]
    if not parents:
        return ("git", "-C", ROOT, "diff-tree", "--root", "--check", "-r", "HEAD")
    try:
        parent = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^"],
            env=clean_env(), encoding="utf-8",
        ).strip()
    except Exception as exc:
        raise RuntimeError(
            "Release acceptance requires the first parent of HEAD; "
            "use a checkout containing that commit (no automatic fetch)."
        ) from exc
    require(parent == parents[0], "Cannot establish the first-parent whitespace check")
    return ("git", "-C", ROOT, "diff", "--check", parent, "HEAD")


def _write_json(path: Path, value) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _summary_lines(report, *, shareable=False):
    test_result = report.get("test_result") or {}
    lines = [
        "# Scopes Tool Release Acceptance",
        "",
        f"Result: {'PASS' if report['ok'] else 'FAIL'}",
        f"Source commit: {report.get('source_commit')}",
        f"Version: {report.get('project_version')}",
        "Hardware touched: false",
        f"Tests: {test_result.get('status', 'NOT RUN')}",
        "",
        "| Step | Result | Exit code | Duration ms | Failure |",
        "| --- | --- | --- | --- | --- |",
    ]
    for step in report["steps"]:
        error = step.get("error")
        if shareable and step["result"] == "FAIL":
            error = "See test diagnostics or local report."
        lines.append(
            f"| {step['name']} | {step['result']} | {step['exit_code']} | "
            f"{step['duration_ms']} | {error} |"
        )
    checks = test_result.get("checks") or []
    if checks:
        lines.extend(["", "## Test checks", ""])
        for check in checks:
            lines.append(f"- {check['name']}: {check['result']}")
            lines.extend(f"  - {item}" for item in check.get("summary", []))
    hashes = report.get("artifact_hashes") or {}
    if hashes:
        lines.extend(["", "## Artifact SHA-256", ""])
        lines.extend(f"- {name}: {hashes[name]}" for name in sorted(hashes))
    return lines


def _shareable_report(report):
    """Project the report through a field whitelist; never copy raw details."""
    safe = {}
    for key in (
        "schema_version",
        "kind",
        "ok",
        "acceptance_mode",
        "source_commit",
        "project_version",
        "hardware_touched",
        "duration_ms",
    ):
        safe[key] = report.get(key)
    if not isinstance(safe["source_commit"], str) or not re.fullmatch(
        r"[0-9a-f]{40,64}", safe["source_commit"]
    ):
        safe["source_commit"] = None
    if not isinstance(safe["project_version"], str) or not re.fullmatch(
        r"\d+(?:\.\d+){1,3}(?:[A-Za-z0-9.+-]*)", safe["project_version"]
    ):
        safe["project_version"] = None
    safe["redaction_applied"] = True
    test_result = report.get("test_result") or {}
    safe["test_result"] = {
        "status": test_result.get("status", "NOT RUN"),
        "checks": [
            {
                "name": check.get("name"),
                "result": check.get("result"),
                "exit_code": check.get("exit_code"),
                "summary": list(check.get("summary", [])),
            }
            for check in test_result.get("checks", [])
        ],
    }
    hashes = report.get("artifact_hashes")
    safe["artifact_hashes"] = dict(hashes) if isinstance(hashes, dict) else None
    safe["steps"] = [
        {
            "name": step["name"],
            "result": step["result"],
            "exit_code": step["exit_code"],
            "duration_ms": step["duration_ms"],
            "error": (
                "See test diagnostics or local report."
                if step["result"] == "FAIL"
                else None
            ),
        }
        for step in report["steps"]
    ]
    safe["commands"] = [
        {
            "name": command["name"],
            "exit_code": command["exit_code"],
            "duration_ms": command["duration_ms"],
            "success": command["success"],
        }
        for command in report["commands"]
    ]
    return safe


def acceptance(output_root=".tmp_tests/release_acceptance", *, _test_hooks=None):
    """Run formal acceptance once and return the run directory.

    ``_test_hooks`` is an internal seam for mocked contract tests; the public
    PowerShell entry point never sets it.
    """
    hooks = _test_hooks or {}
    output = output_path(output_root, TMP, label="OutputRoot")
    output.mkdir(parents=True, exist_ok=True)
    run_dir = output / f"run-{uuid.uuid4().hex}"
    run_dir.mkdir(parents=False)
    invoke = hooks.get("runner") or Runner(run_dir)
    steps = [
        {"name": name, "result": "NOT RUN", "exit_code": None,
         "duration_ms": 0, "error": None}
        for name in STEPS
    ]
    report = {
        "schema_version": 1,
        "kind": "scopes-tool-release-acceptance",
        "ok": False,
        "acceptance_mode": "committed-clean-head",
        "source_commit": None,
        "project_version": None,
        "hardware_touched": False,
        "test_result": {"status": "NOT RUN", "checks": []},
        "artifact_hashes": None,
        "duration_ms": 0,
        "steps": steps,
        "commands": invoke.commands,
    }
    started = time.monotonic()
    state = {"version": None, "directory": None, "requirements": None}

    def step(name, operation):
        item = next(item for item in steps if item["name"] == name)
        step_started = time.monotonic()
        print(f"[start] {name}", flush=True)
        try:
            result = operation()
        except Exception as exc:
            item["result"] = "FAIL"
            item["exit_code"] = exc.exit_code if isinstance(exc, CommandError) else 1
            item["error"] = str(exc)
            raise
        else:
            item["result"] = "PASS"
            item["exit_code"] = 0
            return result
        finally:
            item["duration_ms"] = round((time.monotonic() - step_started) * 1000)
            print(f"[{item['result']}] {name} duration={item['duration_ms']}ms", flush=True)

    def git_source():
        report["source_commit"] = hooks.get("clean_head", clean_head)()

    def required_tools():
        if not hooks.get("skip_windows_check"):
            windows()
            require_project_python()
        require(
            sys.version_info >= (3, 10) and not sys.flags.optimize,
            "Release acceptance requires Python 3.10+ with optimization disabled",
        )
        if not hooks.get("skip_windows_check"):
            for tool in ("git", "uv", "node", "powershell.exe", "pwsh"):
                require(shutil.which(tool), f"Required tool not found: {tool}")
            require(shutil.which("npm.cmd" if os.name == "nt" else "npm"),
                    "Required tool not found: npm")
        probe = (
            "import platform, struct, sys\n"
            "import build, PyInstaller, tkinter\n"
            "assert sys.platform == 'win32' and "
            "platform.machine().lower() in ('amd64', 'x86_64') and "
            "struct.calcsize('P') == 8\n"
            "root = tkinter.Tk(); root.withdraw(); root.update(); root.destroy()\n"
            "print(sys.version)\n"
        )
        if hooks.get("skip_windows_check"):
            probe = "import build, tkinter; print('fixture tools')"
        invoke("python-tools", sys.executable, "-I", "-c", probe)
        invoke("git-version", "git", "--version")
        invoke(
            "pyinstaller-version",
            sys.executable, "-m", "PyInstaller", "--version",
        )
        invoke(
            "node-version",
            "node",
            "-e",
            "const [a,b]=process.versions.node.split('.').map(Number); "
            "if(a<22||(a===22&&b<12))process.exit(1); console.log(process.version)",
        )
        invoke("npm-version", *(("npm", "--version") if hooks.get("skip_windows_check") else npm_command("--version")))
        invoke("uv-version", "uv", "--version")
        invoke("powershell-version", "powershell.exe", "-NoProfile", "-Command",
               "$PSVersionTable.PSVersion.ToString()")
        invoke("pwsh-version", "pwsh", "-NoProfile", "-Command",
               "$PSVersionTable.PSVersion.ToString()")
        invoke("lock-check", "uv", "lock", "--check")
        try:
            invoke(
                "uv-environment-check",
                "uv", "sync", "--check", "--locked", "--all-extras",
                "--python", sys.executable,
            )
        except CommandError:
            print(
                "Synchronize the project environment: "
                "uv sync --all-extras --locked --link-mode=copy",
                file=sys.stderr,
            )
            raise

    def versions():
        state["version"] = version_of()
        report["project_version"] = state["version"]

    def tests():
        version = state["version"]
        require(version, "Version was not established")
        commands = [
            (
                "pytest",
                (
                    sys.executable,
                    *FULL_TEST_COMMAND,
                    "--basetemp",
                    run_dir / "pytest-no-hardware",
                ),
            ),
            (
                "desktop-node",
                ("node", "--test", "--test-reporter=tap",
                 "tests/webui/desktop-main.test.cjs"),
            ),
            ("ruff", (sys.executable, "-m", "ruff", "check", "src", "tests")),
            ("text-hygiene", (sys.executable, "scripts/check_text_hygiene.py")),
            ("whitespace", whitespace_command()),
        ]
        js_files = git("ls-files", "src/scopes_tool_webui/static/*.js").splitlines()
        require(js_files, "No tracked WebUI JavaScript files found")
        commands.extend(
            ("webui-js-syntax", ("node", "--check", path)) for path in js_files
        )
        checks = [
            {"name": name, "result": "NOT RUN", "exit_code": None, "summary": []}
            for name, _ in commands
        ]
        report["test_result"] = {"status": "FAIL", "checks": checks}
        for (name, command), check in zip(commands, checks, strict=True):
            check["result"] = "FAIL"
            try:
                output = invoke(name, *command, timeout=None)
            except CommandError as exc:
                check["exit_code"] = exc.exit_code
                log = run_dir / f"{name}.stdout.txt"
                if log.is_file():
                    check["summary"] = safe_test_summary(
                        name, log.read_text(encoding="utf-8", errors="replace")
                    )
                raise
            check["exit_code"] = 0
            check["summary"] = safe_test_summary(name, output)
            check["result"] = "PASS"
        require(
            hooks.get("clean_head", clean_head)() == report["source_commit"],
            "Source changed during acceptance tests",
        )
        report["test_result"]["status"] = "PASS"

    def build():
        source = snapshot_head(
            run_dir / "source", report["source_commit"], invoke
        )
        require(
            version_of(source) == state["version"],
            "Source snapshot version differs from the accepted version",
        )
        builder = hooks.get("build_release", build_release)
        state["directory"] = builder(
            run_dir / "release",
            source,
            invoke=invoke,
            require_windows=not hooks.get("skip_windows_check"),
        )
        require(
            Path(state["directory"]) == run_dir / "release" / state["version"],
            "Release builder returned an unexpected directory",
        )

    def layout():
        directory = Path(state["directory"])
        version = state["version"]
        hashes = verify_assets(directory, version)
        report["artifact_hashes"] = hashes
        check_distribution_metadata(directory, version, run_dir / "source")
        state["extracted"] = extract_windows_zip(
            directory / release_names(version)[0], run_dir / "windows", version
        )
        requirements = run_dir / "requirements.txt"
        invoke(
            "export-locked-runtime",
            "uv", "export", "--locked", "--extra", "webui", "--no-dev",
            "--no-emit-project", "--format", "requirements-txt",
            "--output-file", requirements,
        )
        state["requirements"] = requirements

    def installed(kind):
        version = state["version"]
        artifact = Path(state["directory"]) / release_names(version)[
            1 if kind == "wheel" else 2
        ]
        venv = run_dir / f"{kind}-venv"
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        invoke(f"{kind}-venv", sys.executable, "-m", "venv", venv)
        invoke(
            f"{kind}-locked-dependencies",
            "uv", "pip", "sync", "--require-hashes", "--python", python,
            "--link-mode", "copy", state["requirements"],
            cwd=run_dir,
        )
        invoke(
            f"{kind}-install",
            "uv", "pip", "install", "--no-deps", "--python", python,
            "--link-mode", "copy", artifact,
            cwd=run_dir,
        )
        output = invoke(
            f"{kind}-imports", python, "-I", "-c", INSTALL_CHECK, version, cwd=run_dir
        )
        help_root = Path(json.loads(output.strip().splitlines()[-1]))
        scripts = python.parent
        suffix = ".exe" if os.name == "nt" else ""
        for entry in ("scopes-tool", "scopes-tool-webui", "scopes-tool-webui-launcher"):
            require((scripts / f"{entry}{suffix}").is_file(),
                    f"Missing installed entry point: {entry}")
        if hooks.get("skip_packaged_smoke"):
            print(f"[skipped by test hook] {kind} installed smoke", flush=True)
            return
        smoke_cli(
            scripts / f"scopes-tool{suffix}", help_root, version, invoke,
            name_prefix=kind,
        )
        invoke(f"{kind}-webui-help", scripts / f"scopes-tool-webui{suffix}",
               "--help", timeout=90, cwd=run_dir)
        smoke_launcher(scripts / f"scopes-tool-webui-launcher{suffix}", version, invoke, name_prefix=kind)

    def packaged_smoke():
        if hooks.get("skip_packaged_smoke"):
            print("[skipped by test hook] packaged smoke", flush=True)
            return
        smoke_desktop_bundle(
            state["extracted"], state["version"], invoke, extended=True
        )

    def preflight():
        invoke(
            "preflight",
            *powershell(
                "preflight-cli.ps1",
                "-Target", "all",
                "-Python", ROOT / ".venv/Scripts/python.exe",
                "-OutputRoot", run_dir / "preflight",
            ),
        )

    def unchanged():
        require(
            hooks.get("clean_head", clean_head)() == report["source_commit"],
            "HEAD or source worktree changed during acceptance.",
        )
        verify_assets(
            Path(state["directory"]),
            state["version"],
            accepted_hashes=report["artifact_hashes"],
        )

    # Isolate caches and temporary files inside this run; inherited test
    # selection settings are removed by Runner's clean environment.
    saved = {
        name: os.environ.get(name)
        for name in ("UV_CACHE_DIR", "TEMP", "TMP")
    }
    os.environ["UV_CACHE_DIR"] = str(run_dir / "uv-cache")
    os.environ["TEMP"] = os.environ["TMP"] = str(run_dir / "temp")
    (run_dir / "temp").mkdir()
    invoke.env = Runner().env if hasattr(invoke, "env") else getattr(invoke, "env", {})
    try:
        step("git-source", git_source)
        step("required-tools", required_tools)
        step("versions", versions)
        step("tests", tests)
        step("build-release", build)
        step("release-layout", layout)
        step("wheel-install", lambda: installed("wheel"))
        step("sdist-install", lambda: installed("sdist"))
        step("packaged-smoke", packaged_smoke)
        step("preflight", preflight)
        step("source-unchanged", unchanged)
        report["ok"] = True
    except Exception as exc:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(
                "Warning: Release acceptance failed; see the shareable report "
                "and test diagnostics.",
                file=sys.stderr,
            )
        else:
            print(f"Warning: {exc}", file=sys.stderr)
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        report["duration_ms"] = round((time.monotonic() - started) * 1000)
        _write_json(run_dir / "report.json", report)
        (run_dir / "summary.md").write_text(
            "\n".join(_summary_lines(report)) + "\n", encoding="utf-8"
        )
        shareable = run_dir / "shareable"
        shareable.mkdir(exist_ok=True)
        safe = _shareable_report(report)
        _write_json(shareable / "report.json", safe)
        (shareable / "summary.md").write_text(
            "\n".join(_summary_lines(safe, shareable=True)) + "\n", encoding="utf-8"
        )
        test_lines = [f"Tests: {safe['test_result']['status']}"]
        for check in safe["test_result"]["checks"]:
            test_lines.append(f"{check['name']}: {check['result']}")
            test_lines.extend(check["summary"])
        (shareable / "test-summary.txt").write_text(
            "\n".join(test_lines) + "\n", encoding="utf-8"
        )
        print(f"Acceptance report: {run_dir / 'report.json'}")
    require(report["ok"], "Release acceptance failed")
    return run_dir


def _valid_duration(value):
    return type(value) is int and value >= 0


def validate_report(report, version, commit):
    """Validate a full or shareable report for one version and commit."""
    require(isinstance(report, dict), "Acceptance report must be an object")
    private_keys = {
        "schema_version", "kind", "ok", "acceptance_mode", "source_commit",
        "project_version", "hardware_touched", "test_result",
        "artifact_hashes", "duration_ms", "steps", "commands",
    }
    require(
        set(report) in (private_keys, private_keys | {"redaction_applied"}),
        "Acceptance report fields are incomplete or unexpected",
    )
    if "redaction_applied" in report:
        require(
            report["redaction_applied"] is True,
            "Shareable acceptance report must record redaction",
        )
    require(
        _valid_duration(report.get("duration_ms")),
        "Acceptance report duration is invalid",
    )
    expected = {
        "schema_version": 1,
        "kind": "scopes-tool-release-acceptance",
        "ok": True,
        "acceptance_mode": "committed-clean-head",
        "source_commit": commit,
        "project_version": version,
        "hardware_touched": False,
    }
    for key, value in expected.items():
        actual = report.get(key)
        require(
            type(actual) is type(value) and actual == value,
            "Acceptance report does not pass for this version and commit",
        )
    test_result = report.get("test_result")
    require(
        isinstance(test_result, dict)
        and set(test_result) == {"status", "checks"}
        and test_result.get("status") == "PASS",
        "Acceptance report does not record a passing full test run",
    )
    checks = test_result.get("checks")
    require(isinstance(checks, list), "Acceptance test checks are incomplete")
    check_names = [
        check.get("name") if isinstance(check, dict) else None
        for check in checks
    ]
    require(
        check_names[: len(TEST_CHECKS) - 1] == list(TEST_CHECKS[:-1])
        and len(check_names) >= len(TEST_CHECKS)
        and all(name == TEST_CHECKS[-1] for name in check_names[len(TEST_CHECKS) - 1 :])
        and all(
            set(check) == {"name", "result", "exit_code", "summary"}
            and check["result"] == "PASS"
            and type(check["exit_code"]) is int
            and check["exit_code"] == 0
            and isinstance(check["summary"], list)
            and all(isinstance(line, str) for line in check["summary"])
            for check in checks
        ),
        "Acceptance test checks are incomplete",
    )
    commands = report.get("commands")
    require(
        isinstance(commands, list) and commands,
        "Acceptance report commands are incomplete",
    )
    for command in commands:
        require(
            isinstance(command, dict)
            and isinstance(command.get("name"), str)
            and command.get("success") is True
            and type(command.get("exit_code")) is int
            and command["exit_code"] == 0
            and _valid_duration(command.get("duration_ms")),
            "Acceptance report commands are incomplete",
        )
    command_names = [command["name"] for command in commands]
    for name in TEST_CHECKS[:-1]:
        require(
            command_names.count(name) == 1,
            "Acceptance report commands are incomplete",
        )
    require(
        command_names.count(TEST_CHECKS[-1])
        == check_names.count(TEST_CHECKS[-1]),
        "Acceptance report commands are incomplete",
    )
    pytest_commands = [
        command for command in commands if command["name"] == "pytest"
    ]
    if "arguments" in pytest_commands[0]:
        # Private report: prove the recorded run is the fixed full command,
        # not a subset. The shareable report omits arguments by design and
        # is bound by the checks/commands names above plus artifact hashes.
        arguments = pytest_commands[0]["arguments"]
        require(
            isinstance(arguments, list)
            and len(arguments) == len(FULL_TEST_COMMAND) + 2
            and tuple(arguments[: len(FULL_TEST_COMMAND)]) == FULL_TEST_COMMAND
            and arguments[-2] == "--basetemp"
            and isinstance(arguments[-1], str)
            and arguments[-1].replace("\\", "/").endswith(
                "/pytest-no-hardware"
            ),
            "Acceptance report does not record the fixed full test command",
        )
    steps = report.get("steps")
    require(
        isinstance(steps, list)
        and [
            (item.get("name"), item.get("result"), item.get("exit_code"))
            if isinstance(item, dict)
            else None
            for item in steps
        ]
        == [(name, "PASS", 0) for name in STEPS]
        and all(
            set(item) == {"name", "result", "exit_code", "duration_ms", "error"}
            and type(item["exit_code"]) is int
            and _valid_duration(item["duration_ms"])
            and item["error"] is None
            for item in steps
        ),
        "Acceptance steps are incomplete",
    )
    hashes = report.get("artifact_hashes")
    require(
        isinstance(hashes, dict)
        and set(hashes) == set(release_names(version))
        and all(
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
            for value in hashes.values()
        ),
        "Missing accepted artifact hashes",
    )
    return hashes


def verify_accepted(directory, report_path, version, commit):
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    hashes = validate_report(report, version, commit)
    return verify_assets(Path(directory), version, accepted_hashes=hashes)


def stage(output_root, destination, version, commit):
    """Copy only the original artifacts of the single passed acceptance run."""
    root = output_path(output_root, TMP, label="Acceptance output")
    reports = sorted(root.glob("run-*/report.json"))
    require(len(reports) == 1, "Expected exactly one acceptance run")
    report_path = output_path(reports[0], TMP, label="Acceptance report")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    hashes = validate_report(report, version, commit)
    require(git("rev-parse", "HEAD") == commit, "Checkout commit mismatch")
    source = output_path(
        report_path.parent / "release" / version, TMP, label="Accepted release"
    )
    require(
        source == report_path.parent / "release" / version,
        "Wrong accepted release directory",
    )
    verify_assets(source, version, accepted_hashes=hashes)
    destination = output_path(destination, TMP, label="Staging destination")
    require(
        not destination.exists() and not linked(destination),
        f"Staging destination is not fresh: {destination}",
    )
    temporary = destination.with_name(
        f".{destination.name}.staging-{uuid.uuid4().hex}"
    )
    temporary = output_path(temporary, TMP, label="Staging destination")
    try:
        temporary.mkdir(parents=False, exist_ok=False)
        for name in release_names(version):
            shutil.copy2(source / name, temporary / name)
        verify_assets(temporary, version, accepted_hashes=hashes)
        temporary.rename(destination)
    except BaseException:
        if temporary.is_dir() and not linked(temporary):
            shutil.rmtree(temporary, ignore_errors=True)
        raise
    return destination
