"""Release layout, evidence and orchestration contracts; no builds or hardware."""

import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
with pytest.MonkeyPatch.context() as mp:
    mp.syspath_prepend(str(ROOT / "scripts"))
    import ci_packaging_smoke as smoke
    import release_artifacts as assets
    import release_tool as release

SMOKE = vars(smoke)
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell required")


def test_application_and_lockfile_versions_agree():
    version = re.search(r'^version = "([^"]+)"',
                        (ROOT / "pyproject.toml").read_text(), re.MULTILINE)[1]
    core = (ROOT / "src/scopes_tool_core/__init__.py").read_text(encoding="utf-8")
    assert re.search(r'^__version__ = "([^"]+)"', core, re.MULTILINE)[1] == version
    assert json.loads((ROOT / "desktop/package.json").read_text())["version"] == version
    lock = json.loads((ROOT / "desktop/package-lock.json").read_text())
    assert lock["version"] == lock["packages"][""]["version"] == version
    uv_lock = (ROOT / "uv.lock").read_text()
    assert re.search(r'name = "scopes-tool"\nversion = "([^"]+)"', uv_lock)[1] == version


@pytest.mark.parametrize("fault", [
    None, "version", "manifest-schema", "manifest-schema-float", "worker-schema",
    "worker-schema-float", "policy", "feature-missing", "feature-version", "feature-bool",
])
def test_packaged_cli_smoke_checks_common_v3_manifest(monkeypatch, tmp_path, fault):
    manifest = {
        "tool_version": "1.0.0", "schema_version": 2,
        "worker_protocol": {"schema_versions": [3], "compatibility_policy": "v3-only"},
        "features": {"common.async_jobs": {"contract_version": 1}},
    }
    if fault == "version":
        manifest["tool_version"] = "0.1.0"
    elif fault in ("manifest-schema", "manifest-schema-float"):
        manifest["schema_version"] = 3 if fault == "manifest-schema" else 2.0
    elif fault in ("worker-schema", "worker-schema-float"):
        manifest["worker_protocol"]["schema_versions"] = [2 if fault == "worker-schema" else 3.0]
    elif fault == "policy":
        manifest["worker_protocol"]["compatibility_policy"] = "v2-only"
    elif fault == "feature-missing":
        manifest["features"] = {}
    elif fault in ("feature-version", "feature-bool"):
        manifest["features"]["common.async_jobs"]["contract_version"] = (
            2 if fault == "feature-version" else True
        )
    commands = []

    def run(*command, env=None):
        commands.append(command)
        assert command[0] == "packaged/scopes-tool.exe"
        if command[1:] == ("manifest", "--json"):
            return json.dumps(manifest)
        if command[1] == "user-guide":
            filename = "cli.zh-TW.html" if "zh-TW" in command else "cli.html"
            return (tmp_path / filename).as_uri()
        return '{"ok": true}'

    smoke = SMOKE["_smoke_cli"]
    monkeypatch.setitem(smoke.__globals__, "_run", run)
    if fault:
        with pytest.raises(AssertionError, match="Packaged Manifest"):
            smoke("packaged/scopes-tool.exe", tmp_path, "1.0.0")
    else:
        smoke("packaged/scopes-tool.exe", tmp_path, "1.0.0")
        assert commands[-1][1:] == ("identify", "--simulate", "--json")
    assert ("packaged/scopes-tool.exe", "manifest", "--json") in commands


VERSION = "0.1.0"
COMMIT = "a" * 40
META = (
    'Metadata-Version: 2.4\nName: scopes-tool\nVersion: 0.1.0\n'
    'Requires-Python: >=3.10\nRequires-Dist: pyvisa>=1.14\n'
    'Provides-Extra: all\nRequires-Dist: fastapi>=0.100; extra == "all"\n'
)


@pytest.fixture
def repo(monkeypatch, tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".tmp_tests").mkdir()
    monkeypatch.setattr(release, "ROOT", root)
    monkeypatch.setattr(release, "TMP", root / ".tmp_tests")
    monkeypatch.setattr(smoke, "ROOT", root)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "scopes-tool"\nversion = "0.1.0"\n'
        'requires-python = ">=3.10"\ndependencies = ["pyvisa>=1.14"]\n'
        '[project.optional-dependencies]\nall = ["fastapi>=0.100"]\n'
        '[project.scripts]\nscopes-tool = "scopes_tool_cli.cli:main"\n',
        encoding="utf-8",
    )
    (root / "desktop").mkdir()
    (root / "desktop/package.json").write_text(json.dumps({"version": VERSION}))
    (root / "desktop/package-lock.json").write_text(
        json.dumps({"version": VERSION, "packages": {"": {"version": VERSION}}})
    )
    for owner in ("scopes_tool_cli/help", "scopes_tool_webui/static/help"):
        shutil.copytree(ROOT / "src" / owner, root / "src" / owner)
    return root


def _bundle(directory, repo):
    for name in (*SMOKE["BUNDLE_EXECUTABLES"], "Scopes Tool.exe", "resources/app.asar",
                 "_internal/python312.dll", "LICENSE", "THIRD_PARTY_NOTICES.txt",
                 "_internal/zeroconf-0.151.5.dist-info/licenses/COPYING",
                 "_internal/scopes_tool_webui/static/index.html",
                 "_internal/scopes_tool_webui/static/styles.css",
                 "_internal/scopes_tool_webui/static/app.js"):
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    metadata = directory / "_internal/scopes_tool-0.1.0.dist-info/METADATA"
    metadata.parent.mkdir()
    metadata.write_text(META, encoding="utf-8")
    for owner in ("scopes_tool_cli/help", "scopes_tool_webui/static/help"):
        shutil.copytree(repo / "src" / owner, directory / "_internal" / owner)


def _wheel(path, metadata=META):
    with zipfile.ZipFile(path, "w") as wheel:
        prefix = "scopes_tool-0.1.0.dist-info/"
        wheel.writestr(prefix + "METADATA", metadata)
        wheel.writestr(prefix + "entry_points.txt",
                       "[console_scripts]\nscopes-tool = scopes_tool_cli.cli:main\n")
        for package in ("scopes_tool_cli", "scopes_tool_core", "scopes_tool_webui"):
            wheel.writestr(package + "/__init__.py", "")


def _release(directory, repo):
    directory.mkdir(parents=True)
    zip_name, wheel, sdist, _ = assets.release_names(VERSION)
    _wheel(directory / wheel)
    with tarfile.open(directory / sdist, "w:gz") as archive:
        metadata = META.encode()
        member = tarfile.TarInfo("scopes_tool-0.1.0/PKG-INFO")
        member.size = len(metadata)
        archive.addfile(member, io.BytesIO(metadata))
    bundle = directory.parent / "desktop-fixture"
    _bundle(bundle, repo)
    assets.create_windows_zip(bundle, directory / zip_name, VERSION)
    return assets.write_checksums(directory, VERSION)


def _rehash(directory):
    (directory / "checksums.txt").unlink()
    return assets.write_checksums(directory, VERSION)


def test_release_layout_checks_distributions_and_unified_desktop(repo):
    directory = repo / "release"
    _release(directory, repo)
    extracted = smoke._check_release(directory, VERSION, repo / ".tmp_tests/extracted")
    assert extracted.name == "scopes-tool-0.1.0"
    assert len(list(extracted.rglob("_internal"))) == 1


@pytest.mark.parametrize("fault, message", [
    ("checksum", "SHA-256 mismatch"), ("duplicate-checksum", "duplicate"),
    ("extra-file", "exactly"), ("zip-root", "versioned root"),
    ("zip-traversal", "Unsafe ZIP"), ("zip-case", "Duplicate ZIP"),
    ("duplicate-backend", "shared root _internal"), ("extra-exe", "four application"),
    ("version", "Distribution metadata"), ("dependency", "dependency metadata"),
    ("extra", "extra metadata"),
])
def test_release_layout_rejects_invalid_artifacts(repo, fault, message):
    directory = repo / "release"
    _release(directory, repo)
    zip_name, wheel, sdist, checksum = assets.release_names(VERSION)
    if fault == "checksum":
        with (directory / sdist).open("ab") as stream:
            stream.write(b"corrupt")
    elif fault == "duplicate-checksum":
        path = directory / checksum
        path.write_text(path.read_text() * 2)
    elif fault == "extra-file":
        (directory / "extra.exe").write_bytes(b"x")
    elif fault in ("version", "dependency", "extra"):
        metadata = {
            "version": META.replace("Version: 0.1.0", "Version: 9.9.9"),
            "dependency": META.replace("pyvisa>=1.14", "pyvisa>=1.15"),
            "extra": META.replace("Provides-Extra: all\n", ""),
        }[fault]
        _wheel(directory / wheel, metadata)
        _rehash(directory)
    else:
        member = {
            "zip-root": "other/file",
            "zip-traversal": "scopes-tool-0.1.0/../escape",
            "zip-case": "scopes-tool-0.1.0/SCOPES-TOOL.EXE",
            "duplicate-backend": "scopes-tool-0.1.0/resources/backend/_internal/x",
            "extra-exe": "scopes-tool-0.1.0/extra.exe",
        }[fault]
        with zipfile.ZipFile(directory / zip_name, "a") as archive:
            archive.writestr(member, b"x")
        _rehash(directory)
    with pytest.raises((AssertionError, ValueError), match=message):
        smoke._check_release(directory, VERSION, repo / ".tmp_tests/extracted")


def _evidence(mode="Auto"):
    return dict(commit_sha=COMMIT, source="local", profile="windows-no-hardware-v2",
                status="passed", hardware_touched=False, reused=False,
                environment_digest="b" * 64)


def _report(hashes, mode="Auto"):
    return dict(schema_version=1, kind="scopes-tool-release-acceptance",
                ok=True, acceptance_mode="committed-clean-head", source_commit=COMMIT,
                final_source_commit=COMMIT, project_version=VERSION, hardware_touched=False,
                test_mode=mode, test_evidence=_evidence(mode),
                test_attempt=dict(source="local", status="passed", failure_kind=None,
                                  fallback=False), artifact_hashes=hashes,
                steps=[dict(name=name, result="PASS", exit_code=0, duration_ms=1, error=None)
                       for name in release.STEPS],
                runtime_steps=[dict(name=name, result="PASS", exit_code=0, duration_ms=1, error=None)
                               for name in smoke.RUNTIME_STEPS],
                commands=[dict(name="test-evidence", exit_code=0, duration_ms=1, success=True)],
                duration_ms=10)


@pytest.mark.parametrize("fault", [
    "ok", "hardware", "commit", "version", "mode", "failed-step", "missing-step",
    "reordered", "bool-exit", "float-exit", "evidence-commit", "evidence-profile",
    "evidence-digest", "attempt-source", "attempt-fallback", "attempt-failed", "missing-hash",
    "missing-duration", "missing-commands", "missing-step-time", "missing-step-error",
    "runtime-not-run", "missing-runtime",
])
def test_report_gate_rejects_inconsistent_acceptance(fault):
    hashes = dict.fromkeys(assets.release_names(VERSION), "a" * 64)
    report = _report(hashes)
    if fault in ("ok", "hardware", "commit", "version", "mode"):
        key, value = {"ok": ("ok", "true"), "hardware": ("hardware_touched", "false"),
                      "commit": ("source_commit", "b" * 40), "version": ("project_version", "9"),
                      "mode": ("test_mode", "Full")}[fault]
        report[key] = value
    elif fault == "failed-step":
        report["steps"][1]["result"] = "FAIL"
    elif fault == "missing-step":
        report["steps"].pop()
    elif fault == "reordered":
        report["steps"].reverse()
    elif fault in ("bool-exit", "float-exit"):
        report["steps"][0]["exit_code"] = False if fault == "bool-exit" else 0.0
    elif fault.startswith("evidence-"):
        key = {"evidence-commit": "commit_sha", "evidence-profile": "profile",
               "evidence-digest": "environment_digest"}[fault]
        report["test_evidence"][key] = "invalid"
    elif fault.startswith("attempt-"):
        key, value = {"attempt-source": ("source", "github"),
                      "attempt-fallback": ("fallback", True),
                      "attempt-failed": ("status", "failed")}[fault]
        report["test_attempt"][key] = value
    elif fault == "missing-duration":
        report.pop("duration_ms")
    elif fault == "missing-commands":
        report.pop("commands")
    elif fault == "missing-step-time":
        report["steps"][0].pop("duration_ms")
    elif fault == "missing-step-error":
        report["steps"][0].pop("error")
    elif fault == "runtime-not-run":
        report["runtime_steps"][-1] = smoke.runtime_results()[-1]
    elif fault == "missing-runtime":
        report.pop("runtime_steps")
    else:
        hashes.pop("checksums.txt")
    with pytest.raises(RuntimeError):
        release.validate_report(report, VERSION, COMMIT, "Auto")


@pytest.mark.parametrize("mode", ["Auto", "Full"])
def test_stage_binds_original_report_and_all_four_files(repo, monkeypatch, mode):
    run = repo / ".tmp_tests/acceptance/run-1"
    directory = run / "release" / VERSION
    hashes = _release(directory, repo)
    report = _report(hashes, mode)
    release.write_report(run, report)
    monkeypatch.setattr(release, "git", lambda *_: COMMIT)
    staged = repo / ".tmp_tests/staged"
    release.stage(run.parent, staged, VERSION, COMMIT, mode)
    assert assets.verify_assets(staged, VERSION) == hashes
    with (staged / assets.release_names(VERSION)[2]).open("ab") as stream:
        stream.write(b"substitute")
    _rehash(staged)
    with pytest.raises(ValueError, match="differ from acceptance report"):
        release.verify_accepted(staged, run / "shareable/report.json", VERSION, COMMIT, mode)


def test_stage_rejects_different_valid_shareable_evidence(repo, monkeypatch):
    run = repo / ".tmp_tests/acceptance/run-1"
    hashes = _release(run / "release" / VERSION, repo)
    report = _report(hashes)
    report["test_attempt"]["fallback"] = True
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/scopes-tool")
    release.write_report(run, report)
    shared_path = run / "shareable/report.json"
    shared = json.loads(shared_path.read_text())
    shared["test_evidence"] = dict(commit_sha=COMMIT, source="github",
                                   profile="github-tests-v2", status="passed",
                                   hardware_touched=False, reused=True,
                                   repository="owner/scopes-tool", run_id=1, run_attempt=1, job_id=2)
    shared["test_attempt"].update(source="github", fallback=False)
    shared_path.write_text(json.dumps(shared))
    assert release.validate_report(shared, VERSION, COMMIT, "Auto",
                                   actions=True, repository="owner/scopes-tool") == hashes
    monkeypatch.setattr(release, "git", lambda *_: COMMIT)
    destination = repo / ".tmp_tests/staged"
    with pytest.raises(RuntimeError, match="Shareable report differs"):
        release.stage(run.parent, destination, VERSION, COMMIT, "Auto")
    assert not destination.exists()


def test_packaged_runtime_retains_cli_pass_when_worker_fails(repo, monkeypatch):
    bundle = repo / "bundle"
    work = repo / ".tmp_tests/runtime"
    monkeypatch.setattr(smoke, "_smoke_cli", lambda *_: None)

    def acquisition(*args):
        output = Path(args[args.index("--output-dir") + 1])
        output.mkdir()
        report = output / "report.json"
        report.write_text("{}")
        return json.dumps(dict(ok=True, mode="simulate",
                               result=dict(status="completed", report_path=str(report))))

    def worker_failure(*_):
        raise RuntimeError("worker failed")

    monkeypatch.setattr(smoke, "_run", acquisition)
    monkeypatch.setattr(smoke, "process_events", worker_failure)
    with pytest.raises(RuntimeError, match="worker failed"):
        smoke.smoke_runtime(bundle, work, VERSION)
    results = json.loads((work / "results.json").read_text())
    assert [item["result"] for item in results] == ["PASS", "FAIL", "NOT RUN", "NOT RUN"]
    assert release.valid_steps(results, smoke.RUNTIME_STEPS)


@pytest.mark.parametrize("fault", ["", "git-source", "required-tools", "tests", "build-release",
                                  "release-layout", "runtime-failure", "missing-runtime-results",
                                  "wheel-install", "sdist-install", "preflight", "source-unchanged"])
def test_acceptance_records_gates_and_preserves_shareable_privacy(repo, monkeypatch, fault):
    monkeypatch.setattr(release, "windows", lambda: None)
    monkeypatch.setattr(sys, "prefix", str(repo / ".venv"))
    head_calls = []

    def clean_head():
        head_calls.append(True)
        if fault == "git-source" or (fault == "source-unchanged" and len(head_calls) > 1):
            raise RuntimeError("private fixture path")
        return COMMIT

    class Runner:
        def __init__(self, work):
            self.work = work
            self.commands = []
            self.env = {}

        def __call__(self, name, *args, **kwargs):
            step = {"git-version": "required-tools", "test-evidence": "tests",
                    "release-smoke": "release-layout", "wheel_venv": "wheel-install",
                    "sdist_venv": "sdist-install", "preflight": "preflight"}.get(name)
            failed = bool(fault and (fault == step
                          or (fault == "runtime-failure" and name == "release-smoke")))
            if (name == "release-smoke" and fault != "missing-runtime-results"
                    and (not failed or fault == "runtime-failure")):
                results = _report({})["runtime_steps"]
                if failed:
                    results[1].update(result="FAIL", exit_code=1, error="private fixture path")
                    results[2:] = smoke.runtime_results()[2:]
                (self.work / "runtime").mkdir()
                (self.work / "runtime/results.json").write_text(json.dumps(results))
            self.commands.append(dict(name=name, exit_code=1 if failed else 0,
                                      success=not failed, duration_ms=1,
                                      arguments=["private fixture path"]))
            if failed:
                raise RuntimeError("private fixture path")
            if name == "test-evidence":
                (self.work / "test-attempt.json").write_text(json.dumps(_report({})["test_attempt"]))
                (self.work / "test-evidence.shareable.txt").write_text("passed")
                return json.dumps(_evidence())
            return ""

    def build(root, version, invoke):
        if fault == "build-release":
            raise RuntimeError("private fixture path")
        directory = root / version
        _release(directory, repo)
        return directory

    monkeypatch.setattr(release, "clean_head", clean_head)
    monkeypatch.setattr(release, "Runner", Runner)
    monkeypatch.setattr(release, "build", build)
    output = repo / ".tmp_tests/acceptance"
    if fault:
        with pytest.raises(RuntimeError, match="acceptance failed"):
            release.acceptance(output, "Auto")
    else:
        release.acceptance(output, "Auto")
    run, = output.iterdir()
    report = json.loads((run / "report.json").read_text())
    safe = (run / "shareable/report.json").read_text()
    assert "private fixture path" not in safe
    assert report["ok"] is (not fault)
    expected = ["PASS"] * len(release.STEPS)
    if fault:
        failed_step = "release-layout" if fault in ("runtime-failure", "missing-runtime-results") else fault
        index = release.STEPS.index(failed_step)
        expected[index:] = ["FAIL"] + ["NOT RUN"] * (len(expected) - index - 1)
    assert [step["result"] for step in report["steps"]] == expected
    if fault == "runtime-failure":
        assert [item["result"] for item in report["runtime_steps"]] == [
            "PASS", "FAIL", "NOT RUN", "NOT RUN"
        ]
        shared = json.loads(safe)
        assert shared["runtime_steps"][0]["result"] == "PASS"
        assert shared["runtime_steps"][1]["error"] == "See local report."
    elif fault == "missing-runtime-results":
        assert report["runtime_steps"] == smoke.runtime_results()
    elif not fault:
        assert release.validate_report(report, VERSION, COMMIT, "Auto") == report["artifact_hashes"]


@pytest.mark.parametrize("release_root", ["release", ".tmp_tests/releases", ".github/releases",
                                          "artifacts/releases"])
def test_release_build_preserves_existing_version(repo, monkeypatch, release_root):
    fixture = repo / ".tmp_tests/fixture"
    _release(fixture, repo)
    monkeypatch.setattr(release, "windows", lambda: None)

    def snapshot(destination):
        shutil.copy2(repo / "pyproject.toml", destination)
        shutil.copytree(repo / "desktop", destination / "desktop")

    monkeypatch.setattr(release, "snapshot", snapshot)
    calls = []

    def invoke(name, *args):
        calls.append(name)
        if name == "build_distributions":
            destination = Path(args[-1])
            for filename in assets.release_names(VERSION)[1:3]:
                shutil.copy2(fixture / filename, destination)
        elif name == "build_desktop":
            _bundle(Path(args[-1]) / "dist/desktop/win-unpacked", repo)

    directory = release.build(Path(release_root), invoke=invoke)
    original = assets.verify_assets(directory, VERSION)
    assert directory == repo / release_root / VERSION
    assert calls == ["build_distributions", "build_desktop"]
    with pytest.raises(FileExistsError):
        release.build(Path(release_root), invoke=invoke)
    assert calls == ["build_distributions", "build_desktop"]
    assert assets.verify_assets(directory, VERSION) == original


@pytest.mark.parametrize("fault", ["version", "../outside", ".", ".git/output", ".venv/output",
                                  ".GIT/unused/../releases", ".VeNv/releases"])
def test_release_build_rejects_unsafe_inputs_before_building(repo, monkeypatch, fault):
    if fault in (".GIT/unused/../releases", ".VeNv/releases") and sys.platform != "win32":
        pytest.skip("Case-insensitive Windows path check")
    monkeypatch.setattr(release, "windows", lambda: None)
    if fault == "version":
        (repo / "desktop/package.json").write_text('{"version":"9.9.9"}')

    def unexpected(*_):
        pytest.fail("Invalid release input reached a builder")

    with pytest.raises(RuntimeError):
        release.build(Path("release" if fault == "version" else fault), invoke=unexpected)
    assert not (repo / "release").exists()
    assert not (repo / "dist").exists()


@pytest.mark.parametrize("mode, source_path", [
    ("bundle", "dist/scopes-tool"), ("desktop", "dist/desktop/win-unpacked"),
])
def test_ordinary_stage_rejects_links_and_keeps_zip_root(repo, mode, source_path):
    source = repo / source_path
    source.mkdir(parents=True)
    (source / "test.exe").write_bytes(b"fixture")
    destination = repo / ".tmp_tests/staged"
    release.stage_build(mode, destination, VERSION)
    with zipfile.ZipFile(destination / f"scopes-tool-{mode}-windows-x64.zip") as archive:
        assert archive.read("scopes-tool/test.exe") == b"fixture"
    outside = repo / "outside.txt"
    outside.write_text("outside fixture")
    try:
        (source / "link.txt").symlink_to(outside)
    except OSError:
        pytest.skip("Creating symbolic links requires permission")
    rejected = repo / ".tmp_tests/rejected"
    with pytest.raises(RuntimeError, match="Linked Windows build output"):
        release.stage_build(mode, rejected, VERSION)
    assert not rejected.exists()


@WINDOWS
@pytest.mark.parametrize("script, args, expected", [
    ("release-acceptance.ps1", ["-TestMode", "Full"], ["acceptance", "--test-mode", "Full"]),
    ("build_release.ps1", ["-ReleaseRoot", "custom"], ["build", "--release-root", "custom"]),
])
def test_powershell_entrypoints_preserve_arguments_and_exit_code(repo, script, args, expected):
    scripts = repo / "scripts"
    scripts.mkdir()
    shutil.copyfile(ROOT / "scripts" / script, scripts / script)
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(repo / ".venv")],
                   check=True, timeout=60)
    (scripts / "release_tool.py").write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\nsys.exit(7)\n"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(scripts / script), *args], cwd=repo, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 7, result.stdout + result.stderr
    actual = json.loads(result.stdout)
    assert actual[0] == expected[0]
    assert actual[actual.index(expected[1]) + 1] == expected[2]
