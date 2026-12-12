"""Release test evidence decisions with fake API and local commands; no hardware."""

from http.client import IncompleteRead
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
HELPER = runpy.run_path(str(ROOT / "scripts/release_test_evidence.py"))
CI = HELPER["github_evidence"]
LOCAL = HELPER["local_evidence"]
COMMIT = "a" * 40
REPO = "owner/scopes-tool"


def test_cloud_evidence_uses_exact_successful_push_and_required_jobs():
    run = dict(id=42, run_number=7, run_attempt=2, head_sha=COMMIT, event="push",
               head_branch="main", path=".github/workflows/tests.yml",
               repository={"full_name": REPO}, head_repository={"full_name": REPO},
               status="completed", conclusion="success")
    jobs = [dict(name=name, status="completed", head_sha=COMMIT, run_id=42, run_attempt=2,
                 conclusion="success" if name in HELPER["REQUIRED_JOBS"] else "skipped")
            for name in HELPER["REQUIRED_JOBS"] | HELPER["CONDITIONAL_JOBS"]]
    requests = []

    def get(path):
        requests.append(path)
        if "/workflows/" in path:
            return {"total_count": 1, "workflow_runs": [run]}
        return {"total_count": len(jobs), "jobs": jobs}

    result = CI(REPO, COMMIT, get)
    assert result["source"] == "github" and result["commit_sha"] == COMMIT
    assert result["run_id"] == 42 and result["run_attempt"] == 2
    assert f"head_sha={COMMIT}" in requests[0] and "event=push" in requests[0]
    assert "filter=latest" in requests[1]
    required = next(j for j in jobs if j["name"] in HELPER["REQUIRED_JOBS"])
    required["conclusion"] = "skipped"
    assert CI(REPO, COMMIT, get) is None
    required["conclusion"] = "failure"
    with pytest.raises(RuntimeError):
        CI(REPO, COMMIT, get)
    required["conclusion"] = "success"
    run["conclusion"] = "cancelled"
    assert CI(REPO, COMMIT, get) is None
    required["conclusion"] = "failure"
    other = next(j for j in jobs if j is not required)
    other["conclusion"] = "cancelled"
    jobs.remove(other)
    jobs.insert(0, other)
    with pytest.raises(RuntimeError):
        CI(REPO, COMMIT, get)
    run["conclusion"] = "success"
    with pytest.raises(RuntimeError):
        CI(REPO, COMMIT, get)
    required["conclusion"] = "success"
    assert CI(REPO, COMMIT, get) is None
    other["conclusion"] = "success"
    missing = jobs.pop()
    assert CI(REPO, COMMIT, get) is None
    run["conclusion"] = "failure"
    with pytest.raises(RuntimeError):
        CI(REPO, COMMIT, get)
    jobs.append(missing)
    run.update(status="in_progress", conclusion=None)
    other.update(status="in_progress", conclusion=None)
    required["conclusion"] = "failure"
    with pytest.raises(RuntimeError):
        CI(REPO, COMMIT, get)
    required["conclusion"] = "success"
    assert CI(REPO, COMMIT, get) is None
    other.update(status="completed", conclusion="success")
    assert CI(REPO, COMMIT, get) is None
    run["head_sha"] = "b" * 40
    assert CI(REPO, COMMIT, get) is None
    run["head_sha"] = COMMIT
    run["event"] = "pull_request"
    assert CI(REPO, COMMIT, get) is None


@pytest.mark.parametrize("case, expected", [
    ("missing-sha-first", "blocked"), ("missing-sha-last", "blocked"),
    ("malformed-first", "blocked"), ("missing-job-name", "blocked"),
    ("missing-run-id-failure", "blocked"), ("null-run-conclusion", "local"),
    ("missing-job-run-id-failure", "blocked"), ("null-job-run-id-failure", "blocked"),
    ("null-job-conclusion", "local"), ("unknown-job-conclusion", "local"),
    ("null-attempt", "local"), ("missing-attempt", "local"),
    ("zero-run-id", "local"), ("null-run-id", "local"), ("bool-run-id", "local"),
    ("missing-job-attempt", "local"), ("wrong-job-run", "local"),
    ("wrong-sha-failure", "local"), ("wrong-job-run-failure", "local"),
    ("rerun-stable", "github"), ("rerun-stale-refresh", "local"),
    ("rerun-pending", "local"), ("rerun-races-again", "local"),
    ("partial-rerun", "github"),
])
def test_auto_handles_incomplete_and_rerun_ci_evidence(monkeypatch, tmp_path, capsys,
                                                       case, expected):
    main = HELPER["main"]
    run = dict(id=42, run_number=7, run_attempt=2, head_sha=COMMIT, event="push",
               head_branch="main", path=".github/workflows/tests.yml",
               repository={"full_name": REPO}, head_repository={"full_name": REPO},
               status="completed", conclusion="success")
    jobs = [dict(name=name, status="completed", head_sha=COMMIT, run_id=42, run_attempt=2,
                 conclusion="success" if name in HELPER["REQUIRED_JOBS"] else "skipped")
            for name in sorted(HELPER["REQUIRED_JOBS"] | HELPER["CONDITIONAL_JOBS"])]
    required = next(j for j in jobs if j["name"] == "Code quality & WebUI")
    if case in ("missing-sha-first", "missing-sha-last", "malformed-first", "missing-job-name"):
        run.update(status="in_progress", conclusion=None)
        required["conclusion"] = "failure"
        if case == "missing-job-name":
            required.pop("name")
        elif case == "malformed-first":
            jobs.insert(0, None)
        else:
            jobs.insert(0 if case.endswith("first") else len(jobs),
                        {"status": "in_progress", "conclusion": None})
    elif case == "missing-run-id-failure":
        run["conclusion"] = "failure"
        run.pop("id")
    elif case in ("missing-job-run-id-failure", "null-job-run-id-failure"):
        required["conclusion"] = "failure"
        if case.startswith("missing"):
            required.pop("run_id")
        else:
            required["run_id"] = None
    elif case == "null-run-conclusion":
        run["conclusion"] = None
    elif case in ("null-job-conclusion", "unknown-job-conclusion"):
        required["conclusion"] = None if case.startswith("null") else "unknown"
    elif case == "null-attempt":
        run["run_attempt"] = None
    elif case == "missing-attempt":
        run.pop("run_attempt")
    elif case in ("zero-run-id", "null-run-id", "bool-run-id"):
        run["id"] = {"zero-run-id": 0, "null-run-id": None, "bool-run-id": True}[case]
    elif case == "missing-job-attempt":
        required.pop("run_attempt")
    elif case in ("wrong-job-run", "wrong-job-run-failure"):
        required["run_id"] = 99
        if case.endswith("failure"):
            required["conclusion"] = "failure"
    elif case == "wrong-sha-failure":
        required.update(head_sha="b" * 40, conclusion="failure")
    elif case.startswith("rerun-"):
        for job in jobs:
            job["run_attempt"] = 3
    elif case == "partial-rerun":
        required["run_attempt"] = 1

    requests = []
    calls = []

    def get(path):
        requests.append(path)
        if "/workflows/" in path:
            snapshot = dict(run)
            if len(requests) > 1 and case.startswith("rerun-"):
                snapshot["run_attempt"] = 3
                if case == "rerun-pending":
                    snapshot.update(status="in_progress", conclusion=None)
                elif case == "rerun-stale-refresh":
                    snapshot["run_attempt"] = 2
                    for job in jobs:
                        job["run_attempt"] = 2
                elif case == "rerun-races-again":
                    for job in jobs:
                        job["run_attempt"] = 4
            return {"total_count": 1, "workflow_runs": [snapshot]}
        assert "/runs/42/jobs?" in path
        return {"total_count": len(jobs), "jobs": jobs}

    def urlopen(request, **kwargs):
        return io.BytesIO(json.dumps(get(request.full_url)).encode("utf-8"))

    def local(commit, mode, directory, attempt):
        calls.append("local")
        return {"source": "local"}

    run_dir = tmp_path / ".tmp_tests/run-1"
    run_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["release_test_evidence.py", "--commit", COMMIT,
                                     "--mode", "Auto", "--run-dir", str(run_dir)])
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.setenv("SCOPES_RELEASE_CI_TOKEN", "fixture-token")
    monkeypatch.setitem(main.__globals__, "urlopen", urlopen)
    monkeypatch.setitem(main.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(main.__globals__, "local_evidence", local)
    assert main() == (1 if expected == "blocked" else 0)
    attempt = json.loads((run_dir / "test-attempt.json").read_text(encoding="utf-8"))
    captured = capsys.readouterr()
    if expected == "blocked":
        assert not captured.out and not calls
        assert attempt["source"] == "github" and attempt["failure_kind"] == "ci_failure"
        assert attempt["status"] == "failed"
    else:
        result = json.loads(captured.out)
        assert result["source"] == expected and attempt["status"] == "passed"
        assert calls == (["local"] if expected == "local" else [])
        if expected == "github":
            assert result["run_attempt"] == (3 if case == "rerun-stable" else 2)
    assert len(requests) <= 4
    if case.startswith("rerun-"):
        assert len(requests) == 4


def test_cloud_api_failure_or_local_environment_falls_back(monkeypatch):
    cloud = HELPER["cloud_evidence"]
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(args)
        raise OSError("unavailable")

    monkeypatch.setitem(cloud.__globals__, "urlopen", unavailable)
    assert cloud(COMMIT, "token") is None and not calls
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cloud(COMMIT, "token") is None and len(calls) == 1

    class Truncated(io.BytesIO):
        def read(self, *args):
            raise IncompleteRead(b"partial")

    for response in (Truncated(), io.BytesIO(b"invalid json")):
        monkeypatch.setitem(cloud.__globals__, "urlopen", lambda *a, **kw: response)
        assert cloud(COMMIT, "token") is None

    def failed_ci(*args):
        raise RuntimeError("explicit CI failure")

    monkeypatch.setitem(cloud.__globals__, "github_evidence", failed_ci)
    with pytest.raises(RuntimeError, match="explicit CI failure"):
        cloud(COMMIT, "token")


def test_local_evidence_reuse_invalidation_and_failure(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    cache = tmp_path / "test-evidence.json"
    calls = []
    env = {"python": "3.13", "packages": [["pytest", "8.0"]]}
    monkeypatch.setitem(LOCAL.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: env.copy())
    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", lambda path, _: calls.append(path))
    assert LOCAL(COMMIT, "Auto", run_dir)["reused"] is False
    assert LOCAL(COMMIT, "Auto", run_dir)["reused"] is True
    assert len(calls) == 1
    assert LOCAL(COMMIT, "Full", run_dir)["reused"] is False
    assert LOCAL("b" * 40, "Auto", run_dir)["reused"] is False
    env["packages"] = [["pytest", "9.0"]]
    assert LOCAL("b" * 40, "Auto", run_dir)["reused"] is False
    cache.write_text("invalid", encoding="utf-8")
    assert LOCAL("b" * 40, "Auto", run_dir)["reused"] is False
    invalid = json.loads(cache.read_text(encoding="utf-8"))
    invalid["hardware_touched"] = 0
    cache.write_text(json.dumps(invalid), encoding="utf-8")
    assert LOCAL("b" * 40, "Auto", run_dir)["reused"] is False
    assert len(calls) == 6

    def fail(*_):
        raise subprocess.CalledProcessError(1, "pytest")

    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", fail)
    with pytest.raises(subprocess.CalledProcessError):
        LOCAL("b" * 40, "Full", run_dir)
    assert not cache.exists()


def test_actual_environment_fingerprint_invalidates_cache(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    tools = {name: str(tmp_path / name) for name in ("node", "pwsh", "powershell.exe")}
    calls = []
    monkeypatch.delenv("PYTHONOPTIMIZE", raising=False)
    monkeypatch.setattr(HELPER["shutil"], "which", tools.get)
    monkeypatch.setitem(LOCAL.__globals__, "checked_output", lambda *args: "1.2.3")
    monkeypatch.setitem(LOCAL.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", lambda path, _: calls.append(path))
    assert LOCAL(COMMIT, "Auto", run_dir)["reused"] is False
    assert LOCAL(COMMIT, "Auto", run_dir)["reused"] is True
    for name in tools:
        tools[name] = str(tmp_path / "other" / name)
        assert LOCAL(COMMIT, "Auto", run_dir)["reused"] is False
    assert len(calls) == 4
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    with pytest.raises(RuntimeError, match="optimization"):
        LOCAL(COMMIT, "Full", run_dir)
    assert not (tmp_path / "test-evidence.json").exists()
    monkeypatch.delenv("PYTHONOPTIMIZE")
    result = subprocess.run(
        [sys.executable, "-O", "-c",
         "import runpy; runpy.run_path('scripts/release_test_evidence.py')['environment']()"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode != 0 and "optimization" in result.stderr


def test_changed_source_during_tests_cannot_create_evidence(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    clean = True

    def check(commit):
        if not clean:
            raise RuntimeError("dirty")

    def run(*_):
        nonlocal clean
        clean = False

    monkeypatch.setitem(LOCAL.__globals__, "clean_source", check)
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: {"python": "3.13"})
    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", run)
    with pytest.raises(RuntimeError, match="dirty"):
        LOCAL(COMMIT, "Auto", run_dir)
    assert not (tmp_path / "test-evidence.json").exists()


def test_local_profile_runs_no_hardware_tests_and_quality_checks(monkeypatch, tmp_path):
    run = HELPER["run_local_tests"]
    commands = []
    monkeypatch.setitem(run.__globals__, "checked_output", lambda *args: "src/app.js")
    monkeypatch.setitem(run.__globals__, "whitespace_command", lambda: ["git", "diff", "--check"])

    fail = False

    def execute(command, **kwargs):
        commands.append(command)
        output = (
            "C:\\Users\\Private Name\\secret.txt\n"
            "TEKTRONIX,FAKE,PRIVATE-SERIAL,0\n"
            "fixture-secret-token TCPIP0::private-fixture-host::INSTR\n"
            "SKIPPED [1] tests/example.py: Windows PowerShell required\n"
            "2 passed, 1 skipped in 0.01s\n"
        ) if command[1:3] == ["-m", "pytest"] else (
            "# tests 43\n# pass 43\n# fail 0\n# skipped 0\n"
            "C:\\Users\\Private Name\\secret.txt\n"
            if command[0] == "node" and "--test" in command else ""
        )
        if fail and command[1:3] == ["-m", "pytest"]:
            return subprocess.CompletedProcess(command, 1, stdout=output + "1 failed in 0.01s\n")
        return subprocess.CompletedProcess(command, 0, stdout=output)

    monkeypatch.setattr(subprocess, "run", execute)
    attempt = dict(source="local", status="passed", failure_kind=None, fallback=False)
    run(tmp_path, attempt)
    HELPER["write_test_attempt"](tmp_path, attempt)
    safe = (tmp_path / "test-evidence.shareable.txt").read_text(encoding="utf-8")
    assert "2 passed, 1 skipped" in safe and "SKIPPED: Windows PowerShell required" in safe
    assert all(value not in safe for value in (
        "Private Name", "secret.txt", "PRIVATE-SERIAL", "fixture-secret-token",
        "private-fixture-host",
    ))
    assert commands[0][1:7] == ["-m", "pytest", "-q", "-rs", "-m", "not hardware"]
    assert "--color=no" in commands[0]
    assert any(c[:3] == ["node", "--test", "--test-reporter=tap"] for c in commands)
    assert "# tests 43" in safe and "# pass 43" in safe and "# fail 0" in safe
    assert any(c[:2] == ["node", "--check"] for c in commands)
    assert any(c[1:4] == ["-m", "ruff", "check"] for c in commands)
    assert any("scripts/check_text_hygiene.py" in c for c in commands)
    assert any("--check" in c and c[0] == "git" for c in commands)
    assert all(check["result"] == "PASS" for check in attempt["checks"])
    assert "NOT RUN" not in safe
    fail = True
    commands.clear()
    attempt = dict(source="local", status="failed", failure_kind=None, fallback=False)
    with pytest.raises(subprocess.CalledProcessError):
        run(tmp_path, attempt)
    HELPER["write_test_attempt"](tmp_path, attempt)
    safe = (tmp_path / "test-evidence.shareable.txt").read_text(encoding="utf-8")
    assert "pytest: FAIL" in safe and "1 failed" in safe and len(commands) == 1
    assert attempt["failure_kind"] == "test_failure"
    report = json.loads((tmp_path / "test-attempt.json").read_text(encoding="utf-8"))
    for name in ("desktop-node", "ruff", "text-hygiene", "whitespace", "webui-js-syntax"):
        assert {"name": name, "result": "NOT RUN"} in report["checks"]
        assert f"{name}: NOT RUN" in safe
    assert all(value not in safe for value in (
        "Private Name", "secret.txt", "PRIVATE-SERIAL", "fixture-secret-token",
        "private-fixture-host",
    ))


def test_whitespace_check_uses_real_first_parent_without_fetch(monkeypatch, tmp_path):
    source = tmp_path / "source"
    source.mkdir()

    def git(*args, cwd=source):
        return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()

    git("init")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "Fixture")
    git("config", "commit.gpgsign", "false")
    (source / ".gitignore").write_text(".tmp_tests/\n", encoding="utf-8")
    js = source / "src/scopes_tool_webui/static/example.js"
    js.parent.mkdir(parents=True)
    js.write_text("// fixture\n", encoding="utf-8")
    (source / "root.txt").write_text("root\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "root")
    monkeypatch.chdir(source)
    subprocess.run(HELPER["whitespace_command"](), check=True)
    (source / "legacy.txt").write_text("legacy\n\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "legacy whitespace")
    (source / "change.txt").write_text("clean\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "clean change")
    subprocess.run(HELPER["whitespace_command"](), check=True)
    for depth in (1, 2):
        clone = tmp_path / f"depth-{depth}"
        git("clone", "--depth", str(depth), source.as_uri(), str(clone))
        monkeypatch.chdir(clone)
        if depth == 1:
            with pytest.raises(RuntimeError, match="first parent"):
                HELPER["whitespace_command"]()
        else:
            subprocess.run(HELPER["whitespace_command"](), check=True)
        # Exercise the actual Auto entry with real Git, mocking only API,
        # environment probes and expensive non-Git checks.
        run_dir = clone / ".tmp_tests/run-1"
        run_dir.mkdir(parents=True)
        main = HELPER["main"]
        commit = git("rev-parse", "HEAD", cwd=clone)
        original_run = subprocess.run
        commands = []

        def execute(command, *args, **kwargs):
            if command[0] == "git":
                return original_run(command, *args, **kwargs)
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, stdout="")

        with monkeypatch.context() as mp:
            mp.setattr(sys, "argv", ["release_test_evidence.py", "--commit", commit,
                                     "--mode", "Auto", "--run-dir", str(run_dir)])
            mp.setenv("GITHUB_ACTIONS", "true")
            mp.setitem(main.__globals__, "cloud_evidence", lambda *_: None)
            mp.setitem(main.__globals__, "environment", lambda: {"python": "fixture"})
            mp.setattr(subprocess, "run", execute)
            assert main() == (1 if depth == 1 else 0)
        attempt = json.loads((run_dir / "test-attempt.json").read_text(encoding="utf-8"))
        assert attempt["source"] == "local" and attempt["fallback"] is True
        assert attempt["status"] == ("failed" if depth == 1 else "passed")
        assert (run_dir.parent / "test-evidence.json").exists() == (depth == 2)
        assert bool(commands) == (depth == 2)
    monkeypatch.chdir(source)
    (source / "change.txt").write_text("bad \n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "bad whitespace")
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(HELPER["whitespace_command"](), check=True)


@pytest.mark.parametrize("mode, remote", [
    ("Auto", True), ("Auto", False), ("Full", True), ("Auto", "failed"),
    ("Auto", "local-failed"), ("Full", "local-failed"),
])
def test_main_chooses_evidence_source(monkeypatch, tmp_path, capsys, mode, remote):
    main = HELPER["main"]
    run_dir = tmp_path / ".tmp_tests/run-1"
    run_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["release_test_evidence.py", "--commit", COMMIT,
                                    "--mode", mode, "--run-dir", str(run_dir)])
    monkeypatch.setenv("SCOPES_RELEASE_CI_TOKEN", "fixture-token")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    calls = []
    monkeypatch.setitem(main.__globals__, "clean_source", lambda commit: None)

    def cloud(commit, token):
        calls.append("cloud")
        assert token == "fixture-token"
        if remote == "failed":
            raise HELPER["CiFailure"]("explicit CI failure", 42, "Linux Python 3.13")
        return {"source": "github"} if remote is True else None

    def local(commit, requested_mode, directory, attempt):
        calls.append("local")
        assert requested_mode == mode and directory == run_dir.resolve()
        assert "SCOPES_RELEASE_CI_TOKEN" not in os.environ
        if remote == "local-failed":
            attempt["failure_kind"] = "test_failure"
            raise subprocess.CalledProcessError(1, "pytest")
        return {"source": "local"}

    monkeypatch.setitem(main.__globals__, "cloud_evidence", cloud)
    monkeypatch.setitem(main.__globals__, "local_evidence", local)
    if remote == "failed":
        assert main() != 0 and calls == ["cloud"]
        captured = capsys.readouterr()
        assert not captured.out and "explicit CI failure" in captured.err
        attempt = json.loads((run_dir / "test-attempt.json").read_text(encoding="utf-8"))
        assert attempt["source"] == "github" and attempt["failure_kind"] == "ci_failure"
        assert attempt["status"] == "failed" and attempt["fallback"] is False
        safe = (run_dir / "test-evidence.shareable.txt").read_text(encoding="utf-8")
        assert "CI run: 42" in safe and "CI job: Linux Python 3.13" in safe
        return
    if remote == "local-failed":
        assert main() != 0 and calls[-1] == "local"
        assert not capsys.readouterr().out
        attempt = json.loads((run_dir / "test-attempt.json").read_text(encoding="utf-8"))
        assert attempt["source"] == "local" and attempt["failure_kind"] == "test_failure"
        assert attempt["status"] == "failed" and attempt["fallback"] == (mode == "Auto")
        return
    assert main() == 0
    assert calls == (["local"] if mode == "Full" else ["cloud"] if remote else ["cloud", "local"])
    source = "github" if calls[-1] == "cloud" else "local"
    assert json.loads(capsys.readouterr().out)["source"] == source
    attempt = json.loads((run_dir / "test-attempt.json").read_text(encoding="utf-8"))
    assert attempt["source"] == source and attempt["status"] == "passed"
    assert attempt["failure_kind"] is None
