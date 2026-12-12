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
    jobs = [dict(name=name, status="completed", head_sha=COMMIT,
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
    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", calls.append)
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

    def fail(_):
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
    monkeypatch.setitem(LOCAL.__globals__, "run_local_tests", calls.append)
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

    def run(_):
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
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: commands.append(command))
    run(tmp_path)
    assert commands[0][1:7] == ["-m", "pytest", "-q", "-rs", "-m", "not hardware"]
    assert any(c[:2] == ["node", "--test"] for c in commands)
    assert any(c[:2] == ["node", "--check"] for c in commands)
    assert any(c[1:4] == ["-m", "ruff", "check"] for c in commands)
    assert any("scripts/check_text_hygiene.py" in c for c in commands)
    assert any("--check" in c and c[0] == "git" for c in commands)


@pytest.mark.parametrize("mode, remote", [
    ("Auto", True), ("Auto", False), ("Full", True), ("Auto", "failed"),
])
def test_main_chooses_evidence_source(monkeypatch, tmp_path, capsys, mode, remote):
    main = HELPER["main"]
    run_dir = tmp_path / ".tmp_tests/run-1"
    run_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["release_test_evidence.py", "--commit", COMMIT,
                                    "--mode", mode, "--run-dir", str(run_dir)])
    monkeypatch.setenv("SCOPES_RELEASE_CI_TOKEN", "fixture-token")
    calls = []
    monkeypatch.setitem(main.__globals__, "clean_source", lambda commit: None)

    def cloud(commit, token):
        calls.append("cloud")
        assert token == "fixture-token"
        if remote == "failed":
            raise RuntimeError("explicit CI failure")
        return {"source": "github"} if remote else None

    def local(commit, requested_mode, directory):
        calls.append("local")
        assert requested_mode == mode and directory == run_dir.resolve()
        assert "SCOPES_RELEASE_CI_TOKEN" not in os.environ
        return {"source": "local"}

    monkeypatch.setitem(main.__globals__, "cloud_evidence", cloud)
    monkeypatch.setitem(main.__globals__, "local_evidence", local)
    if remote == "failed":
        assert main() != 0 and calls == ["cloud"]
        captured = capsys.readouterr()
        assert not captured.out and "explicit CI failure" in captured.err
        return
    assert main() == 0
    assert calls == (["local"] if mode == "Full" else ["cloud"] if remote else ["cloud", "local"])
    assert json.loads(capsys.readouterr().out)["source"] == ("github" if calls[-1] == "cloud" else "local")
