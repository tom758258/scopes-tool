"""Require current no-hardware test evidence before formal release packaging."""

import argparse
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


LOCAL_PROFILE = "windows-no-hardware-v1"
CI_PROFILE = "github-tests-v1"
REQUIRED_JOBS = {
    "Code quality & WebUI", "Detect Windows validation and packaging changes",
    "Windows validation scripts Python 3.13",
    *(f"Linux Python {v}" for v in ("3.10", "3.11", "3.12", "3.13")),
    *(f"Windows Python {v}" for v in ("3.10", "3.12", "3.13")),
}
CONDITIONAL_JOBS = {
    "Windows real packaging smoke",
    *(f"Windows validation {group} Python 3.13"
      for group in ("shared", "keysight", "tektronix")),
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
    """Only main push Tests runs cover the exact checkout in every required job."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    failure_conclusions = ("failure", "timed_out", "action_required", "startup_failure", "stale")

    # A rerun may start between the run and jobs requests. Retry the pair once,
    # never wait for CI or reuse results attributed to a different attempt.
    minimum_run = (0, 0)
    for _ in range(2):
        response = get(f"{base}/workflows/tests.yml/runs?{query}")
        runs = response["workflow_runs"]
        if not isinstance(runs, list):
            return None
        matching = [r for r in runs if isinstance(r, dict) and r.get("head_sha") == commit
                    and r.get("event") == "push" and r.get("head_branch") == "main"
                    and r.get("path") == ".github/workflows/tests.yml"
                    and isinstance(r.get("repository"), dict)
                    and r["repository"].get("full_name") == repo
                    and isinstance(r.get("head_repository"), dict)
                    and r["head_repository"].get("full_name") == repo]
        if not matching:
            return None
        run = max(matching, key=lambda r: (
            r["run_number"] if positive_integer(r.get("run_number")) else 0,
            r["run_attempt"] if positive_integer(r.get("run_attempt")) else 0,
        ))
        run_id = run.get("id")
        attempt = run.get("run_attempt")
        conclusion = run.get("conclusion")
        if run.get("status") == "completed" and conclusion in failure_conclusions:
            raise CiFailure(f"Tests CI run {run_id} concluded {conclusion}", run_id)
        if not positive_integer(run_id):
            return None
        jobs_response = get(f"{base}/runs/{run_id}/jobs?filter=latest&per_page=100")
        jobs = jobs_response["jobs"]
        if not isinstance(jobs, list):
            return None
        # Missing fields in one record must not hide a known failure in another.
        # A job with unknown SHA is not evidence about this commit.
        for job in jobs:
            if (isinstance(job, dict) and job.get("head_sha") == commit
                    and (not positive_integer(job.get("run_id")) or job["run_id"] == run_id)
                    and job.get("status") == "completed"
                    and job.get("conclusion") in failure_conclusions):
                raise CiFailure(f"Tests CI job {job.get('name', 'unknown')} "
                                f"concluded {job['conclusion']}", run_id, job.get("name"))
        if (not positive_integer(attempt) or not positive_integer(run.get("run_number"))
                or response.get("total_count") != len(runs)
                or any(not positive_integer(r.get("run_number"))
                       or not positive_integer(r.get("run_attempt")) for r in matching)):
            return None
        if (run["run_number"], attempt) < minimum_run:
            return None
        newest_job_attempt = max(
            (j["run_attempt"] for j in jobs
             if isinstance(j, dict) and j.get("head_sha") == commit
             and j.get("run_id") == run_id and positive_integer(j.get("run_attempt"))),
            default=attempt,
        )
        if newest_job_attempt > attempt:
            minimum_run = (run["run_number"], newest_job_attempt)
            continue
        if (run.get("status") != "completed" or conclusion != "success"
                or jobs_response.get("total_count") != len(jobs)):
            return None
        by_name = {}
        for job in jobs:
            if (not isinstance(job, dict) or not isinstance(job.get("name"), str)
                    or job["name"] in by_name or job.get("head_sha") != commit
                    or not positive_integer(job.get("run_id")) or job["run_id"] != run_id
                    or not positive_integer(job.get("run_attempt")) or job["run_attempt"] > attempt
                    or job.get("status") != "completed"):
                return None
            name = job["name"]
            allowed = ("success", "skipped") if name in CONDITIONAL_JOBS else ("success",)
            if job.get("conclusion") not in allowed:
                return None
            by_name[name] = job
        if (not (REQUIRED_JOBS | CONDITIONAL_JOBS) <= by_name.keys()
                or not any(j["run_attempt"] == attempt for j in jobs)):
            return None
        # Partial reruns can retain earlier successful jobs; the current attempt
        # must be represented, and the existing Windows validation gate must pass.
        return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                        run_id=run_id, run_attempt=attempt)
    return None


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
        "python": sys.version, "executable": sys.executable, "platform": platform.platform(),
        "packages": sorted([d.metadata["Name"].lower(), d.version]
                           for d in importlib.metadata.distributions()),
    }
    ps_version = ("-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()")
    for field, tool, args in (
        ("node", "node", ("--version",)),
        ("powershell", "pwsh", ps_version),
        ("windows_powershell", "powershell.exe", ps_version),
    ):
        path = shutil.which(tool)
        if not path:
            raise RuntimeError(f"Local release tests require {tool}")
        result[field + "_path"] = str(Path(path).resolve())
        result[field] = checked_output(result[field + "_path"], *args)
    return result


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
    if cache.is_symlink():
        raise RuntimeError("Test evidence cache must not be a symbolic link")
    if mode == "Full":
        cache.unlink(missing_ok=True)
    fingerprint = environment()
    expected = evidence(commit, "local", LOCAL_PROFILE, environment=fingerprint)
    if mode == "Auto":
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if json.dumps(cached, sort_keys=True) == json.dumps(expected, sort_keys=True):
                return dict(expected, reused=True)
        except (OSError, ValueError):
            pass
    # A failed forced rerun must not leave an older PASS available for reuse.
    cache.unlink(missing_ok=True)
    run_local_tests(run_dir, attempt)
    clean_source(commit)
    if environment() != fingerprint:
        raise RuntimeError("Test environment changed during validation")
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
        if args.mode == "Auto":
            attempt.update(source="github", failure_kind="ci_failure")
            result = cloud_evidence(args.commit, token)
        if result is None:
            fallback = args.mode == "Auto" and os.environ.get("GITHUB_ACTIONS") == "true"
            attempt.update(source="local", failure_kind="environment_failure", fallback=fallback)
            if fallback:
                print("No eligible Tests CI evidence; checking local evidence.", file=sys.stderr)
            result = local_evidence(args.commit, args.mode, run_dir, attempt)
        attempt["failure_kind"] = "environment_failure"
        clean_source(args.commit)
        attempt.update(status="passed", failure_kind=None)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        if isinstance(error, CiFailure):
            if type(error.run_id) is int and error.run_id > 0:
                attempt["run_id"] = error.run_id
            if isinstance(error.job, str) and error.job in REQUIRED_JOBS | CONDITIONAL_JOBS:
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
