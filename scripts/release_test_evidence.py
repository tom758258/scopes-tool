"""Require current no-hardware test evidence before formal release packaging."""

import argparse
import hashlib
from http.client import HTTPException
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


LOCAL_PROFILE = "windows-no-hardware-v2"
CI_PROFILE = "github-tests-v2"
FULL_JOB = "Release Acceptance validation"
FULL_STEP = "Full release test evidence"
ROOT = Path(__file__).resolve().parents[1]
FAILURES = {"failure", "timed_out", "action_required", "startup_failure", "stale"}
SAFE_JOB_NAMES = {
    FULL_JOB, "Code quality & WebUI", "Detect Windows validation and packaging changes",
    "Windows validation scripts Python 3.13", "Windows real packaging smoke",
    *(f"Linux Python {v}" for v in ("3.10", "3.11", "3.12", "3.13")),
    *(f"Windows Python {v}" for v in ("3.10", "3.12", "3.13")),
    *(f"Windows validation {group} Python 3.13" for group in ("shared", "keysight", "tektronix")),
}

def evidence(commit, source, profile, **details):
    return dict(commit_sha=commit, source=source, profile=profile, status="passed",
                hardware_touched=False, **details)


class CiFailure(RuntimeError):
    def __init__(self, message, run_id, job=None):
        super().__init__(message)
        self.run_id = run_id
        self.job = job


def positive_integer(value):
    return type(value) is int and value > 0


def github_evidence(repo, commit, get):
    """Only complete exact-commit main-push Tests evidence can be reused."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    response = get(f"{base}/workflows/tests.yml/runs?{query}")
    runs = response["workflow_runs"]
    if not isinstance(runs, list):
        return None
    matching = [
        r for r in runs if isinstance(r, dict) and r.get("head_sha") == commit
        and r.get("event") == "push" and r.get("head_branch") == "main"
        and r.get("path") == ".github/workflows/tests.yml"
        and isinstance(r.get("repository"), dict) and r["repository"].get("full_name") == repo
        and isinstance(r.get("head_repository"), dict) and r["head_repository"].get("full_name") == repo
    ]
    complete = response.get("total_count") == len(runs) and all(
        positive_integer(r.get("run_number")) and positive_integer(r.get("run_attempt"))
        and positive_integer(r.get("id")) for r in matching
    )
    for run in matching:
        if (not positive_integer(run.get("run_number"))
                and run.get("status") == "completed" and run.get("conclusion") in FAILURES):
            raise CiFailure("Tests CI run failed", run.get("id"))
    matching.sort(key=lambda r: (
        r["run_number"] if positive_integer(r.get("run_number")) else 0,
        r["run_attempt"] if positive_integer(r.get("run_attempt")) else 0,
    ), reverse=True)
    # A later incomplete/cancelled run must never mask an observed failure.
    for run in matching:
        run_id, attempt = run.get("id"), run.get("run_attempt")
        if run.get("status") == "completed" and run.get("conclusion") in FAILURES:
            raise CiFailure("Tests CI run failed", run_id)
        if not positive_integer(run_id) or not positive_integer(attempt):
            continue
        try:
            payload = get(f"{base}/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")
            jobs = payload["jobs"]
            if not isinstance(jobs, list):
                continue
            for job in jobs:
                if (isinstance(job, dict) and job.get("head_sha") == commit
                        and job.get("run_id") in (None, run_id)
                        and job.get("status") == "completed"
                        and job.get("conclusion") in FAILURES):
                    raise CiFailure("Tests CI job failed", run_id, job.get("name"))
            if (not complete or payload.get("total_count") != len(jobs)
                    or run.get("status") != "completed" or run.get("conclusion") != "success"):
                continue
            if any(not isinstance(j, dict) or j.get("head_sha") != commit
                   or j.get("run_id") != run_id or j.get("run_attempt") != attempt
                   or j.get("status") != "completed"
                   or j.get("conclusion") not in ("success", "skipped") for j in jobs):
                continue
            full = [j for j in jobs if j.get("name") == FULL_JOB]
            if len(full) != 1:
                continue
            job = full[0]
            steps = [step for step in job.get("steps", []) if step.get("name") == FULL_STEP]
            if (job.get("conclusion") == "success" and positive_integer(job.get("id"))
                    and len(steps) == 1 and steps[0].get("status") == "completed"
                    and steps[0].get("conclusion") == "success"):
                return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                                run_id=run_id, run_attempt=attempt, job_id=job["id"])
        except (OSError, URLError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
            # Continue to older runs so an already recorded failure cannot be hidden.
            continue
    return None


def valid_evidence(value, commit, mode, *, repository=None, actions=False):
    if not isinstance(value, dict) or mode not in ("Auto", "Full"):
        return False
    if (value.get("commit_sha") != commit or value.get("status") != "passed"
            or value.get("hardware_touched") is not False or type(value.get("reused")) is not bool):
        return False
    if value.get("source") == "github":
        return (actions and mode == "Auto" and value["reused"]
                and value.get("profile") == CI_PROFILE and bool(repository)
                and value.get("repository") == repository
                and all(positive_integer(value.get(key))
                        for key in ("run_id", "run_attempt", "job_id")))
    return (value.get("source") == "local" and value.get("profile") == LOCAL_PROFILE
            and isinstance(value.get("environment_digest"), str)
            and re.fullmatch(r"[0-9a-f]{64}", value["environment_digest"]) is not None
            and (not value["reused"] or (mode == "Auto" and not actions)))


def cloud_evidence(commit, token):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if (os.environ.get("GITHUB_ACTIONS") != "true" or not token
            or os.environ.get("GITHUB_SHA") != commit
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, flags=re.ASCII)):
        return None

    def get(path):
        request = Request("https://api.github.com" + path, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "scopes-tool-acceptance",
        })
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    try:
        return github_evidence(repo, commit, get)
    except (OSError, URLError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        print("Tests CI evidence unavailable; running local tests.", file=sys.stderr)
        return None


def checked_output(*args):
    return subprocess.check_output(args, text=True).strip()


def clean_source(commit):
    if (checked_output("git", "rev-parse", "HEAD") != commit
            or checked_output("git", "status", "--porcelain", "--untracked-files=all")):
        raise RuntimeError("Test evidence requires the same clean committed HEAD")


def environment():
    if sys.flags.optimize or os.environ.get("PYTHONOPTIMIZE") not in (None, "", "0"):
        raise RuntimeError("Local release tests require Python optimization to be disabled")
    result = {
        "lock": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "python": sys.version, "executable": sys.executable, "platform": platform.platform(),
        "packages": sorted([d.metadata["Name"].lower(), d.version]
                           for d in importlib.metadata.distributions()),
    }
    ps_version = ("-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()")
    for field, tool, args in (
        ("node", "node", ("--version",)),
        ("npm", "npm.cmd" if os.name == "nt" else "npm", ("--version",)),
        ("powershell", "pwsh", ps_version),
        ("windows_powershell", "powershell.exe", ps_version),
    ):
        path = shutil.which(tool)
        if not path:
            raise RuntimeError(f"Local release tests require {tool}")
        result[field + "_path"] = str(Path(path).resolve())
        result[field] = checked_output(result[field + "_path"], *args)
    return result


def environment_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def whitespace_command():
    # A shallow boundary is not a root commit. Inspect the actual commit headers,
    # not rev-list, which hides parents at a shallow boundary.
    headers = subprocess.check_output(["git", "cat-file", "-p", "HEAD"]).split(b"\n\n", 1)[0]
    parents = [line[7:].decode("ascii") for line in headers.splitlines()
               if line.startswith(b"parent ")]
    if not parents:
        return ["git", "diff-tree", "--root", "--check", "-r", "HEAD"]
    try:
        parent = checked_output("git", "rev-parse", "--verify", "HEAD^")
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            "Local release tests require the first parent of HEAD; "
            "use a checkout containing that commit (no automatic fetch)."
        ) from error
    if parent != parents[0]:
        raise RuntimeError("Cannot establish the first-parent whitespace check")
    return ["git", "diff", "--check", parent, "HEAD"]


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
        for reason in ("Windows PowerShell required", "Windows only"):
            if any(line.startswith("SKIPPED ") and line.endswith(": " + reason)
                   for line in output.splitlines()):
                summary.append("SKIPPED: " + reason)
        return summary
    if name == "desktop-node":
        return [line for line in output.splitlines()
                if re.fullmatch(r"# (?:tests|pass|fail|skipped|cancelled|todo) \d+", line)]
    return []


def run_local_tests(run_dir, attempt=None):
    attempt = {} if attempt is None else attempt
    python = sys.executable
    commands = [
        ("pytest", [python, "-m", "pytest", "-q", "-rs", "-m", "not hardware",
                    "--color=no", "--basetemp", str(run_dir / "pytest")]),
        ("desktop-node", ["node", "--test", "--test-reporter=tap",
                          "tests/webui/desktop-main.test.cjs"]),
        ("ruff", [python, "-m", "ruff", "check", "src", "tests"]),
        ("text-hygiene", [python, "scripts/check_text_hygiene.py"]),
        ("whitespace", whitespace_command()),
    ]
    for path in checked_output("git", "ls-files", "src/scopes_tool_webui/static/*.js").splitlines():
        commands.append(("webui-js-syntax", ["node", "--check", path]))
    if len(commands) == 5:
        raise RuntimeError("No tracked WebUI JavaScript files found")
    checks = [{"name": name, "result": "NOT RUN"} for name, _ in commands]
    attempt["checks"] = checks
    attempt["failure_kind"] = "test_failure"
    for (name, command), check in zip(commands, checks, strict=True):
        check["result"] = "FAIL"
        print("Running: " + subprocess.list2cmdline(command), file=sys.stderr, flush=True)
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", check=False)
        print(result.stdout, file=sys.stderr, end="", flush=True)
        check["exit_code"] = result.returncode
        check["summary"] = safe_test_summary(name, result.stdout)
        result.check_returncode()
        check["result"] = "PASS"
        print("PASS: " + subprocess.list2cmdline(command), file=sys.stderr, flush=True)
    attempt["failure_kind"] = "environment_failure"


def write_test_attempt(run_dir, attempt):
    (run_dir / "test-attempt.json").write_text(
        json.dumps(attempt, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    # No raw logs, command arguments, paths, exception text, or arbitrary API
    # strings are copied into the shareable diagnostics.
    lines = [f"Test source: {attempt['source']}", f"Result: {attempt['status']}",
             f"Fallback: {attempt['fallback']}", f"Failure: {attempt['failure_kind']}"]
    if "run_id" in attempt:
        lines.append(f"CI run: {attempt['run_id']}")
    if "job" in attempt:
        lines.append(f"CI job: {attempt['job']}")
    for check in attempt.get("checks", []):
        lines.append(f"{check['name']}: {check['result']}")
        lines.extend(check.get("summary", []))
    (run_dir / "test-evidence.shareable.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def local_evidence(commit, mode, run_dir, attempt=None):
    clean_source(commit)
    cache = run_dir.parent / "test-evidence.json"
    actions = os.environ.get("GITHUB_ACTIONS") == "true"
    if cache.is_symlink() or (cache.exists() and getattr(cache.lstat(), "st_reparse_tag", 0) == 0xA0000003):
        raise RuntimeError("Test evidence cache must not be a symbolic link")
    if not actions and mode == "Full":
        cache.unlink(missing_ok=True)
    fingerprint = environment()
    expected = evidence(commit, "local", LOCAL_PROFILE,
                        environment_digest=environment_digest(fingerprint))
    if not actions and mode == "Auto":
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if json.dumps(cached, sort_keys=True) == json.dumps(expected, sort_keys=True):
                return dict(expected, reused=True)
        except (OSError, ValueError):
            pass
    # A failed forced rerun must not leave an older PASS available for reuse.
    if not actions:
        cache.unlink(missing_ok=True)
    run_local_tests(run_dir, attempt)
    clean_source(commit)
    if environment() != fingerprint:
        raise RuntimeError("Test environment changed during validation")
    if actions:
        return dict(expected, reused=False)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(expected, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    try:
        temporary.replace(cache)
    finally:
        temporary.unlink(missing_ok=True)
    return dict(expected, reused=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--mode", choices=("Auto", "Full"), required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.pop("SCOPES_RELEASE_CI_TOKEN", "")
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        os.environ.pop(key, None)
    # Do not allow inherited runner options to narrow or override the local test suite.
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "NODE_OPTIONS"):
        os.environ.pop(name, None)
    try:
        root = (Path.cwd() / ".tmp_tests").resolve()
        run_dir = args.run_dir.resolve()
        if run_dir == root or not run_dir.is_relative_to(root) or not run_dir.is_dir():
            raise RuntimeError("Test run directory must exist under .tmp_tests")
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Release tests failed: {error}", file=sys.stderr)
        return 1
    attempt = dict(source="unknown", status="failed", failure_kind="environment_failure",
                   fallback=False, checks=[])
    try:
        clean_source(args.commit)
        result = None
        if args.mode == "Auto" and os.environ.get("GITHUB_ACTIONS") == "true":
            attempt.update(source="github", failure_kind="ci_failure")
            result = cloud_evidence(args.commit, token)
        if result is None:
            fallback = args.mode == "Auto" and os.environ.get("GITHUB_ACTIONS") == "true"
            attempt.update(source="local", failure_kind="environment_failure", fallback=fallback)
            if fallback:
                print("No eligible Tests CI evidence; running full local tests.", file=sys.stderr)
            result = local_evidence(args.commit, args.mode, run_dir, attempt)
        attempt["failure_kind"] = "environment_failure"
        clean_source(args.commit)
        attempt.update(status="passed", failure_kind=None)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        if isinstance(error, CiFailure):
            if type(error.run_id) is int and error.run_id > 0:
                attempt["run_id"] = error.run_id
            if isinstance(error.job, str) and error.job in SAFE_JOB_NAMES:
                attempt["job"] = error.job
        print(f"Release tests failed: {error}", file=sys.stderr)
    try:
        write_test_attempt(run_dir, attempt)
    except OSError as error:
        print(f"Could not write test diagnostics: {error}", file=sys.stderr)
        return 1
    if attempt["status"] != "passed":
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
