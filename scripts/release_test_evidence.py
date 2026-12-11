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


def github_evidence(repo, commit, get):
    """Only main push Tests runs cover the exact checkout in every required job."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    response = get(f"{base}/workflows/tests.yml/runs?{query}")
    runs = response["workflow_runs"]
    if response["total_count"] != len(runs):
        return None
    matching = [r for r in runs if r["head_sha"] == commit and r["event"] == "push"
                and r["head_branch"] == "main" and r["path"] == ".github/workflows/tests.yml"
                and r["repository"]["full_name"] == repo
                and r["head_repository"]["full_name"] == repo]
    if not matching:
        return None
    run = max(matching, key=lambda r: (r["run_number"], r["run_attempt"]))
    if run["status"] != "completed":
        return None
    if run["conclusion"] not in ("success", "skipped", "neutral", "cancelled"):
        raise RuntimeError(f"Tests CI run {run['id']} concluded {run['conclusion']}")
    if run["conclusion"] in ("skipped", "neutral"):
        return None
    response = get(f"{base}/runs/{run['id']}/jobs?filter=latest&per_page=100")
    jobs = response["jobs"]
    # Check known failures before deciding that evidence is incomplete or cancelled.
    for job in jobs:
        if job["head_sha"] == commit and job["status"] == "completed" and (
            job["conclusion"] not in ("success", "skipped", "neutral", "cancelled")
        ):
            raise RuntimeError(f"Tests CI job {job['name']} concluded {job['conclusion']}")
    if run["conclusion"] == "cancelled" or response["total_count"] != len(jobs):
        return None
    by_name = {j["name"]: j for j in jobs}
    if len(by_name) != len(jobs) or not (REQUIRED_JOBS | CONDITIONAL_JOBS) <= by_name.keys():
        return None
    for name, job in by_name.items():
        if job["status"] != "completed" or job["head_sha"] != commit:
            return None
        allowed = ("success", "skipped") if name in CONDITIONAL_JOBS else ("success",)
        if job["conclusion"] not in allowed:
            return None
    # The existing Windows validation gate checks selected versus skipped vendor jobs.
    return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                    run_id=run["id"], run_attempt=run["run_attempt"])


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


def run_local_tests(run_dir):
    python = sys.executable
    commands = [
        [python, "-m", "pytest", "-q", "-rs", "-m", "not hardware",
         "--basetemp", str(run_dir / "pytest")],
        ["node", "--test", "tests/webui/desktop-main.test.cjs"],
        [python, "-m", "ruff", "check", "src", "tests"],
        [python, "scripts/check_text_hygiene.py"],
        ["git", "show", "--format=", "--check", "--first-parent", "-m", "HEAD"],
    ]
    for path in checked_output("git", "ls-files", "src/scopes_tool_webui/static/*.js").splitlines():
        commands.append(["node", "--check", path])
    if len(commands) == 5:
        raise RuntimeError("No tracked WebUI JavaScript files found")
    for command in commands:
        print("Running: " + subprocess.list2cmdline(command), file=sys.stderr, flush=True)
        subprocess.run(command, check=True, stdout=sys.stderr)
        print("PASS: " + subprocess.list2cmdline(command), file=sys.stderr, flush=True)


def local_evidence(commit, mode, run_dir):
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
    run_local_tests(run_dir)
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
        clean_source(args.commit)
        result = cloud_evidence(args.commit, token) if args.mode == "Auto" else None
        if result is None:
            if args.mode == "Auto" and os.environ.get("GITHUB_ACTIONS") == "true":
                print("No eligible Tests CI evidence; checking local evidence.", file=sys.stderr)
            result = local_evidence(args.commit, args.mode, run_dir)
        clean_source(args.commit)
        print(json.dumps(result, ensure_ascii=True))
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        print(f"Release tests failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
