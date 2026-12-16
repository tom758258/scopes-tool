"""Release builders, acceptance, layout and handoff contracts; no hardware."""

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import uuid
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_packaging_smoke as smoke  # noqa: E402
import release_acceptance as acceptance  # noqa: E402
import release_artifacts as artifacts  # noqa: E402
import release_builders as builders  # noqa: E402


WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell required")
COMMIT = "a" * 40


def test_application_and_lockfile_versions_agree():
    version = re.search(r'^version = "([^"]+)"',
                        (ROOT / "pyproject.toml").read_text(), re.MULTILINE)[1]
    core = (ROOT / "src/scopes_tool_core/__init__.py").read_text(encoding="utf-8")
    assert re.search(r'^__version__ = "([^"]+)"', core, re.MULTILINE)[1] == version
    assert builders.version_of() == version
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

    monkeypatch.setattr(smoke, "_run", run)
    if fault:
        with pytest.raises(AssertionError, match="Packaged Manifest"):
            smoke._smoke_cli("packaged/scopes-tool.exe", tmp_path, "1.0.0")
    else:
        smoke._smoke_cli("packaged/scopes-tool.exe", tmp_path, "1.0.0")
        assert commands[-1][1:] == ("identify", "--simulate", "--json")
    assert ("packaged/scopes-tool.exe", "manifest", "--json") in commands


def _bundle(directory, version="0.1.0"):
    for name in (
        *artifacts.BUNDLE_EXECUTABLES, "Scopes Tool.exe", "resources/app.asar",
        "LICENSE", "THIRD_PARTY_NOTICES.txt",
        "_internal/python312.dll",
        "_internal/scopes_tool_webui/static/index.html",
        "_internal/scopes_tool_webui/static/styles.css",
        "_internal/zeroconf-0.151.5.dist-info/licenses/COPYING",
    ):
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    for distribution in artifacts.METADATA_DISTRIBUTIONS:
        name = version if distribution == "scopes_tool" else "1.0"
        path = directory / f"_internal/{distribution}-{name}.dist-info/METADATA"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"Metadata-Version: 2.1\nName: {'scopes-tool' if distribution == 'scopes_tool' else distribution}\nVersion: {name}\n",
            encoding="utf-8",
        )
    for asset in (ROOT / "src/scopes_tool_webui/static").iterdir():
        if asset.is_file():
            target = directory / "_internal/scopes_tool_webui/static" / asset.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(asset, target)
    for owner in ("scopes_tool_cli/help", "scopes_tool_webui/static/help"):
        for source in (ROOT / "src" / owner).iterdir():
            if source.is_file():
                target = directory / "_internal" / owner / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    return directory


def _distributions(directory, version="0.1.0"):
    metadata = (
        f"Metadata-Version: 2.1\nName: scopes-tool\nVersion: {version}\n"
    ).encode()
    entry_points = (
        "[console_scripts]\n"
        "scopes-tool = scopes_tool_cli.cli:main\n"
        "scopes-tool-webui = scopes_tool_webui.server:main\n"
        "scopes-tool-webui-launcher = scopes_tool_webui.launcher:main\n"
    )
    help_paths = [
        *(f"scopes_tool_cli/help/{name}" for name in artifacts.HELP_FILES["cli"]),
        *(f"scopes_tool_webui/static/help/{name}"
          for name in artifacts.HELP_FILES["webui"]),
        "scopes_tool_webui/static/index.html",
    ]
    with zipfile.ZipFile(directory / f"scopes_tool-{version}-py3-none-any.whl", "w") as wheel:
        wheel.writestr(f"scopes_tool-{version}.dist-info/METADATA", metadata)
        wheel.writestr(f"scopes_tool-{version}.dist-info/entry_points.txt", entry_points)
        for package in ("scopes_tool_core", "scopes_tool_cli", "scopes_tool_webui"):
            wheel.writestr(f"{package}/__init__.py", "")
        for path in help_paths:
            wheel.writestr(path, "fixture")
    with tarfile.open(directory / f"scopes_tool-{version}.tar.gz", "w:gz") as sdist:
        for name, data in [
            (f"scopes_tool-{version}/PKG-INFO", metadata),
            *[(f"scopes_tool-{version}/src/{path}", b"fixture") for path in help_paths],
        ]:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            sdist.addfile(member, io.BytesIO(data))


def _release(tmp_path, version="0.1.0", *, extra_internal=False):
    directory = tmp_path / "release"
    directory.mkdir()
    _distributions(directory, version)
    bundle = _bundle(tmp_path / f"scopes-tool-{version}", version)
    if extra_internal:
        (bundle / "resources/backend/_internal").mkdir(parents=True)
    artifacts.create_windows_zip(
        bundle, directory / f"scopes-tool-{version}-windows-x64.zip", version
    ) if not extra_internal else None
    if extra_internal:
        with zipfile.ZipFile(
            directory / f"scopes-tool-{version}-windows-x64.zip", "w"
        ) as archive:
            for path in bundle.rglob("*"):
                archive.write(path, path.relative_to(tmp_path))
    artifacts.write_checksums(directory, version)
    return directory


def test_release_layout_checks_distributions_and_unified_desktop(tmp_path):
    directory = _release(tmp_path)
    extracted = smoke._check_release(
        directory, "0.1.0", tmp_path / "nested/extracted"
    )
    assert extracted.name == "scopes-tool-0.1.0"
    assert len(list(extracted.rglob("_internal"))) == 1
    hashes = artifacts.verify_assets(directory, "0.1.0")
    assert set(hashes) == set(artifacts.release_names("0.1.0"))


@pytest.mark.parametrize("fault, message", [
    ("checksum", "SHA-256 mismatch"), ("duplicate-checksum", "duplicate checksum"),
    ("extra-file", "exactly ZIP"), ("duplicate-backend", "one shared _internal"),
    ("zip-root", "single versioned"), ("zip-traversal", "single versioned"),
    ("version", "Distribution metadata"), ("extra-exe", "exactly the four"),
    ("checksums-tampered", "SHA-256 mismatch"),
])
def test_release_layout_rejects_invalid_artifacts(tmp_path, fault, message):
    directory = _release(tmp_path, extra_internal=fault == "duplicate-backend")
    if fault == "checksum":
        with (directory / "scopes_tool-0.1.0.tar.gz").open("ab") as stream:
            stream.write(b"corrupt")
    elif fault == "duplicate-checksum":
        checksums = directory / "checksums.txt"
        checksums.write_text(checksums.read_text() * 2, encoding="utf-8")
    elif fault == "checksums-tampered":
        checksums = directory / "checksums.txt"
        checksums.write_text(
            re.sub(r"^[0-9a-f]{64}", "0" * 64, checksums.read_text(), count=1),
            encoding="utf-8",
        )
    elif fault == "extra-file":
        (directory / "extra.exe").write_bytes(b"fixture")
    elif fault in ("zip-root", "zip-traversal", "extra-exe"):
        member = {
            "zip-root": "other/file",
            "zip-traversal": "scopes-tool-0.1.0/../escape",
            "extra-exe": "scopes-tool-0.1.0/extra.exe",
        }[fault]
        with zipfile.ZipFile(directory / "scopes-tool-0.1.0-windows-x64.zip", "a") as archive:
            archive.writestr(member, b"x")
        (directory / "checksums.txt").unlink()
        artifacts.write_checksums(directory, "0.1.0")
    elif fault == "version":
        with zipfile.ZipFile(directory / "scopes_tool-0.1.0-py3-none-any.whl", "w") as wheel:
            wheel.writestr(
                "scopes_tool-0.1.0.dist-info/METADATA",
                "Name: scopes-tool\nVersion: 9.9.9\n",
            )
        (directory / "checksums.txt").unlink()
        artifacts.write_checksums(directory, "0.1.0")
    with pytest.raises(AssertionError, match=message):
        smoke._check_release(directory, "0.1.0", tmp_path / "extracted")


def _source_fixture(tmp_path, version="0.1.0"):
    source = tmp_path / "source"
    (source / "desktop").mkdir(parents=True)
    (source / "scripts").mkdir()
    (source / "pyproject.toml").write_text(
        '[project]\nname = "scopes-tool"\nversion = "%s"\n\n'
        '[project.scripts]\nscopes-tool = "scopes_tool_cli.cli:main"\n'
        'scopes-tool-webui = "scopes_tool_webui.server:main"\n'
        'scopes-tool-webui-launcher = "scopes_tool_webui.launcher:main"\n' % version,
        encoding="utf-8",
    )
    (source / "desktop/package.json").write_text(
        json.dumps({"version": version}), encoding="utf-8"
    )
    (source / "desktop/package-lock.json").write_text(
        json.dumps({"version": version, "packages": {"": {"version": version}}}),
        encoding="utf-8",
    )
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):
        (source / name).write_text("fixture\n", encoding="utf-8")
    (source / "scripts/scopes-tool-windows.spec").write_text("# fixture\n")
    shutil.copytree(
        ROOT / "src/scopes_tool_cli/help", source / "src/scopes_tool_cli/help"
    )
    shutil.copytree(
        ROOT / "src/scopes_tool_webui/static",
        source / "src/scopes_tool_webui/static",
    )
    return source


def test_bundle_builder_copies_notices_and_requires_bundled_license(tmp_path, monkeypatch):
    source = _source_fixture(tmp_path)
    monkeypatch.setattr(builders, "require_project_python", lambda: None)
    commands = []

    def invoke(name, *args, **kwargs):
        commands.append((name, args, kwargs))
        if name == "build_windows_bundle":
            bundle = _bundle(source / "dist/scopes-tool", "0.1.0")
            (bundle / "Scopes Tool.exe").unlink()
            shutil.rmtree(bundle / "resources")
            (bundle / "LICENSE").unlink()
            (bundle / "THIRD_PARTY_NOTICES.txt").unlink()
        return ""

    bundle = builders.build_bundle(source, invoke=invoke, require_windows=False)
    assert (bundle / "LICENSE").read_text() == "fixture\n"
    assert (bundle / "THIRD_PARTY_NOTICES.txt").is_file()
    pyinstaller, pyinstaller_kwargs = next(
        (args, kwargs) for name, args, kwargs in commands
        if name == "build_windows_bundle"
    )
    assert "--source-root" in pyinstaller and str(source) in map(str, pyinstaller)
    # src on PYTHONPATH would let a leftover src/*.egg-info shadow the
    # installed dist-info for copy_metadata; the spec pathex covers imports.
    assert "PYTHONPATH" not in pyinstaller_kwargs.get("env", {})

    shutil.rmtree(source / "dist")
    def invoke_without_license(name, *args, **kwargs):
        if name == "build_windows_bundle":
            (source / "dist/scopes-tool").mkdir(parents=True)
        return ""

    with pytest.raises(RuntimeError, match="zeroconf LGPL"):
        builders.build_bundle(
            source, invoke=invoke_without_license, require_windows=False
        )


def test_desktop_builder_orders_npm_and_shares_bundle(tmp_path, monkeypatch):
    source = _source_fixture(tmp_path)
    monkeypatch.setattr(builders, "require_project_python", lambda: None)
    commands = []

    def bundle_builder(source_root, invoke=None):
        return _bundle(source_root / "dist/scopes-tool")

    def invoke(name, *args, **kwargs):
        commands.append(name)
        if name == "npm_dist_win":
            directory = source / "dist/desktop/win-unpacked"
            (directory / "resources").mkdir(parents=True)
            (directory / "Scopes Tool.exe").write_bytes(b"fixture")
            (directory / "resources/app.asar").write_bytes(b"fixture")
        return ""

    directory = builders.build_desktop(
        source, invoke=invoke, require_windows=False, bundle_builder=bundle_builder
    )
    assert commands == ["npm_ci", "npm_check", "npm_dist_win"]
    assert (directory / "_internal/python312.dll").is_file()
    assert (directory / "LICENSE").is_file()


def _symlink(target, link):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is not available")


def test_owned_cleanup_rejects_linked_ancestor_and_child(tmp_path):
    outside = tmp_path / "outside"
    (outside / "desktop").mkdir(parents=True)
    sentinel = outside / "desktop/keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    source = tmp_path / "source"
    source.mkdir()
    _symlink(outside, source / "dist")
    with pytest.raises(RuntimeError, match="linked"):
        builders._remove_owned(source / "dist/desktop", source)
    assert sentinel.read_text() == "preserve"

    owned = tmp_path / "owned"
    owned.mkdir()
    _symlink(outside, owned / "child")
    with pytest.raises(RuntimeError, match="linked"):
        builders._remove_owned(owned, tmp_path)
    assert sentinel.read_text() == "preserve"
    assert owned.is_dir()


def test_desktop_builder_rejects_linked_dist_before_building(tmp_path, monkeypatch):
    source = _source_fixture(tmp_path)
    outside = tmp_path / "outside"
    (outside / "desktop").mkdir(parents=True)
    sentinel = outside / "desktop/keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    _symlink(outside, source / "dist")
    monkeypatch.setattr(builders, "require_project_python", lambda: None)
    called = []
    with pytest.raises(RuntimeError, match="linked"):
        builders.build_desktop(
            source,
            invoke=lambda *args, **kwargs: "",
            require_windows=False,
            bundle_builder=lambda *args, **kwargs: called.append(True),
        )
    assert not called
    assert sentinel.read_text() == "preserve"


def test_desktop_builder_rejects_linked_node_modules_and_copy_target(
    tmp_path, monkeypatch
):
    source = _source_fixture(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    _symlink(outside, source / "desktop/node_modules")
    monkeypatch.setattr(builders, "require_project_python", lambda: None)
    called = []
    with pytest.raises(RuntimeError, match="(?i)linked"):
        builders.build_desktop(
            source,
            invoke=lambda *args, **kwargs: "",
            require_windows=False,
            bundle_builder=lambda *args, **kwargs: called.append(True),
        )
    assert not called
    assert sentinel.read_text() == "preserve"

    (source / "desktop/node_modules").unlink()

    def bundle_builder(source_root, invoke=None):
        return _bundle(source_root / "dist/scopes-tool")

    def invoke(name, *args, **kwargs):
        if name == "npm_dist_win":
            directory = source / "dist/desktop/win-unpacked"
            (directory / "resources").mkdir(parents=True)
            (directory / "Scopes Tool.exe").write_bytes(b"fixture")
            (directory / "resources/app.asar").write_bytes(b"fixture")
            (directory / "_internal").mkdir()
            _symlink(outside, directory / "_internal/scopes_tool_cli")
        return ""

    with pytest.raises(RuntimeError, match="(?i)linked"):
        builders.build_desktop(
            source,
            invoke=invoke,
            require_windows=False,
            bundle_builder=bundle_builder,
        )
    assert sentinel.read_text() == "preserve"
    assert not (outside / "help").exists()


def test_release_builder_builds_once_and_refuses_overwrite(tmp_path, monkeypatch):
    source = _source_fixture(tmp_path)
    monkeypatch.setattr(builders, "require_project_python", lambda: None)
    release_root = ROOT / ".tmp_tests" / f"release-builder-{uuid.uuid4().hex}"
    commands = []

    def invoke(name, *args, **kwargs):
        commands.append(name)
        if name == "build_distributions":
            _distributions(Path(args[args.index("--outdir") + 1]))
        return ""

    def desktop_builder(source_root, invoke=None):
        return _bundle(source_root / "dist/desktop/win-unpacked")

    try:
        directory = builders.build_release(
            release_root,
            source,
            invoke=invoke,
            require_windows=False,
            desktop_builder=desktop_builder,
        )
        assert commands == ["build_distributions", "desktop_layout"]
        assert {path.name for path in directory.iterdir()} == set(
            artifacts.release_names("0.1.0")
        )
        original = {path.name: path.read_bytes() for path in directory.iterdir()}
        with pytest.raises(RuntimeError, match="already exists"):
            builders.build_release(
                release_root,
                source,
                invoke=invoke,
                require_windows=False,
                desktop_builder=desktop_builder,
            )
        assert original == {path.name: path.read_bytes() for path in directory.iterdir()}
    finally:
        shutil.rmtree(release_root, ignore_errors=True)


class _FakeRunner:
    def __init__(self, fault=None):
        self.fault = fault
        self.commands = []
        self.env = {}
        self.names = []

    def __call__(self, name, *args, **kwargs):
        self.names.append(name)
        self.commands.append({
            "name": name,
            "command": Path(str(args[0])).name if args else name,
            "arguments": ["C:/Users/Private Name/secret.txt", "fixture-secret"],
            "exit_code": 7 if name == self.fault else 0,
            "duration_ms": 1,
            "success": name != self.fault,
            "stdout": f"{name}.stdout.txt",
            "stderr": f"{name}.stderr.txt",
        })
        if name == self.fault:
            raise builders.CommandError(name, 7)
        if name == "pytest":
            return "10 passed, 1 skipped in 1.0s\nSKIPPED [1] x: Windows PowerShell required\n"
        if name == "desktop-node":
            return "# tests 3\n# pass 3\n# fail 0\n"
        if name.endswith("-venv"):
            venv = Path(args[-1])
            for scripts in (venv / "Scripts", venv / "bin"):
                scripts.mkdir(parents=True, exist_ok=True)
                for entry in ("scopes-tool", "scopes-tool-webui",
                              "scopes-tool-webui-launcher"):
                    (scripts / entry).write_bytes(b"fixture")
                    (scripts / f"{entry}.exe").write_bytes(b"fixture")
        if name.endswith("-imports"):
            return json.dumps(str(ROOT / "src/scopes_tool_cli/help"))
        return ""


def _acceptance_fixture(monkeypatch, fault=None):
    runner = _FakeRunner(fault if fault in {"lock-check", "pytest", "preflight"} else None)
    heads = iter([COMMIT, COMMIT, "b" * 40 if fault == "head" else COMMIT])

    def clean_head():
        if fault == "dirty":
            raise RuntimeError("Release acceptance requires a clean committed HEAD.")
        return next(heads)

    def snapshot(destination, commit, invoke):
        destination.mkdir(parents=True)
        (destination / "pyproject.toml").write_text(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8"), encoding="utf-8"
        )
        (destination / "desktop").mkdir()
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(ROOT / "desktop" / name, destination / "desktop" / name)
        return destination

    def builder(release_root, source, invoke=None, require_windows=True):
        if fault == "build":
            raise builders.CommandError("build", 7)
        directory = Path(release_root) / "1.0.0"
        directory.mkdir(parents=True)
        _distributions(directory, "1.0.0")
        bundle = _bundle(Path(release_root).parent / "fixture-bundle", "1.0.0")
        artifacts.create_windows_zip(
            bundle, directory / artifacts.release_names("1.0.0")[0], "1.0.0"
        )
        artifacts.write_checksums(directory, "1.0.0")
        if fault == "layout":
            checksums = directory / "checksums.txt"
            checksums.write_text(
                re.sub(r"^[0-9a-f]{64}", "0" * 64, checksums.read_text(), count=1),
                encoding="utf-8",
            )
        return directory

    monkeypatch.setattr(acceptance, "snapshot_head", snapshot)
    # The fixture must not depend on the checkout containing HEAD's first
    # parent (daily CI uses a shallow checkout); whitespace_command itself
    # is covered by test_whitespace_command_requires_first_parent.
    monkeypatch.setattr(
        acceptance, "whitespace_command",
        lambda: ("git", "-C", ROOT, "diff", "--check", COMMIT + "^", COMMIT),
    )
    if fault == "version":
        monkeypatch.setattr(
            acceptance, "version_of",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("Desktop version must match project version 1.0.0.")
            ),
        )
    output = ROOT / ".tmp_tests" / f"acceptance-{uuid.uuid4().hex}"
    hooks = {
        "runner": runner,
        "clean_head": clean_head,
        "build_release": builder,
        "skip_windows_check": True,
        "skip_packaged_smoke": True,
    }
    return output, runner, hooks


@pytest.mark.parametrize("fault", [
    None, "dirty", "lock-check", "version", "pytest", "build", "layout",
    "preflight", "head",
])
def test_acceptance_records_gates_failures_and_unexecuted_steps(monkeypatch, fault):
    output, runner, hooks = _acceptance_fixture(monkeypatch, fault)
    try:
        if fault is None:
            run_dir = acceptance.acceptance(output, _test_hooks=hooks)
        else:
            with pytest.raises(RuntimeError, match="Release acceptance failed"):
                acceptance.acceptance(output, _test_hooks=hooks)
            run_dir = next(output.glob("run-*"))
        report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
        shareable = json.loads(
            (run_dir / "shareable/report.json").read_text(encoding="utf-8")
        )
        assert report["hardware_touched"] is False
        assert "test_mode" not in report and "test_evidence" not in report
        for sensitive in ("fixture-secret", "Private Name", "secret.txt"):
            assert sensitive not in json.dumps(shareable)
            assert sensitive not in (run_dir / "shareable/summary.md").read_text()
            assert sensitive not in (run_dir / "shareable/test-summary.txt").read_text()
        if fault is None:
            assert report["ok"] is True
            assert [step["name"] for step in report["steps"]] == list(acceptance.STEPS)
            assert [step["result"] for step in report["steps"]] == ["PASS"] * 11
            assert report["test_result"]["status"] == "PASS"
            assert report["test_result"]["checks"][0]["summary"] == [
                "10 passed, 1 skipped", "SKIPPED: Windows PowerShell required",
            ]
            assert set(report["artifact_hashes"]) == set(artifacts.release_names("1.0.0"))
            assert runner.names.index("pytest") < runner.names.index("export-locked-runtime")
            assert acceptance.validate_report(shareable, "1.0.0", COMMIT)
        else:
            failed = [step for step in report["steps"] if step["result"] == "FAIL"]
            assert len(failed) == 1
            expected = {
                "dirty": "git-source", "lock-check": "required-tools",
                "version": "versions", "pytest": "tests", "build": "build-release",
                "layout": "release-layout", "preflight": "preflight",
                "head": "source-unchanged",
            }[fault]
            assert failed[0]["name"] == expected
            if fault != "head":
                assert any(step["result"] == "NOT RUN" for step in report["steps"])
            if fault == "pytest":
                assert report["test_result"]["status"] == "FAIL"
                assert report["test_result"]["checks"][1]["result"] == "NOT RUN"
    finally:
        shutil.rmtree(output, ignore_errors=True)


def _valid_report(directory, version="1.0.0", commit=COMMIT):
    checks = [
        {"name": name, "result": "PASS", "exit_code": 0, "summary": []}
        for name in acceptance.TEST_CHECKS
    ]
    commands = [
        {
            "name": name,
            "command": "python.exe",
            "arguments": (
                [*acceptance.FULL_TEST_COMMAND, "--basetemp",
                 ".tmp_tests/release_acceptance/run-fixture/pytest-no-hardware"]
                if name == "pytest" else []
            ),
            "exit_code": 0,
            "duration_ms": 1,
            "success": True,
            "stdout": f"{name}.stdout.txt",
            "stderr": f"{name}.stderr.txt",
        }
        for name in acceptance.TEST_CHECKS
    ]
    return {
        "schema_version": 1,
        "kind": "scopes-tool-release-acceptance",
        "ok": True,
        "acceptance_mode": "committed-clean-head",
        "source_commit": commit,
        "project_version": version,
        "hardware_touched": False,
        "test_result": {"status": "PASS", "checks": checks},
        "artifact_hashes": artifacts.verify_assets(directory, version),
        "duration_ms": 1,
        "steps": [
            {"name": name, "result": "PASS", "exit_code": 0,
             "duration_ms": 1, "error": None}
            for name in acceptance.STEPS
        ],
        "commands": commands,
    }


@pytest.mark.parametrize("fault", [
    None, "wrong-commit", "wrong-version", "missing", "hash", "checksums",
    "failed-report", "multiple-runs", "test-failed", "step-bool",
])
def test_stage_and_draft_verification_reject_mismatched_assets(tmp_path, monkeypatch, fault):
    output = ROOT / ".tmp_tests" / f"stage-{uuid.uuid4().hex}"
    destination = ROOT / ".tmp_tests" / f"stage-destination-{uuid.uuid4().hex}"
    try:
        run = output / "run-current"
        directory = run / "release/1.0.0"
        directory.mkdir(parents=True)
        _distributions(directory, "1.0.0")
        bundle = _bundle(tmp_path / "bundle", "1.0.0")
        artifacts.create_windows_zip(
            bundle, directory / artifacts.release_names("1.0.0")[0], "1.0.0"
        )
        artifacts.write_checksums(directory, "1.0.0")
        report = _valid_report(directory)
        if fault == "failed-report":
            report["ok"] = False
        elif fault == "test-failed":
            report["test_result"]["status"] = "FAIL"
        elif fault == "step-bool":
            report["steps"][0]["exit_code"] = False
        (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
        if fault == "multiple-runs":
            (output / "run-old").mkdir()
            (output / "run-old/report.json").write_text(json.dumps(report))
        elif fault == "missing":
            (directory / artifacts.release_names("1.0.0")[0]).unlink()
        elif fault == "hash":
            with (directory / artifacts.release_names("1.0.0")[1]).open("ab") as stream:
                stream.write(b"replacement")
        elif fault == "checksums":
            checksums = directory / "checksums.txt"
            checksums.write_text(
                re.sub(r"^[0-9a-f]{64}", "0" * 64, checksums.read_text(), count=1),
                encoding="utf-8",
            )
        monkeypatch.setattr(acceptance, "git", lambda *args: COMMIT)
        commit = "b" * 40 if fault == "wrong-commit" else COMMIT
        version = "9.9.9" if fault == "wrong-version" else "1.0.0"
        if fault is None:
            staged = acceptance.stage(output, destination, version, commit)
            assert {path.name for path in staged.iterdir()} == set(
                artifacts.release_names(version)
            )
            downloaded = tmp_path / "downloaded"
            shutil.copytree(staged, downloaded)
            shareable = tmp_path / "shareable-report.json"
            shareable.write_text(json.dumps(report), encoding="utf-8")
            assert acceptance.verify_accepted(downloaded, shareable, version, commit)
            with (downloaded / artifacts.release_names(version)[2]).open("ab") as stream:
                stream.write(b"tampered")
            with pytest.raises(ValueError, match="SHA-256|differ"):
                acceptance.verify_accepted(downloaded, shareable, version, commit)
        else:
            with pytest.raises((RuntimeError, ValueError)):
                acceptance.stage(output, destination, version, commit)
            assert not destination.exists()
    finally:
        shutil.rmtree(output, ignore_errors=True)
        shutil.rmtree(destination, ignore_errors=True)


def test_safe_test_summary_keeps_only_statistics_and_safe_skip_reasons():
    output = (
        "FAILED tests/x.py::test_y - C:/Users/Private Name/secret.txt\n"
        "SKIPPED [2] tests/x.py: Windows PowerShell required\n"
        "SKIPPED [130] tests/x.py: requires Windows PowerShell\n"
        "SKIPPED [16] tests/x.py: requires PowerShell\n"
        "SKIPPED [1] tests/y.py: private reason\n"
        "3 passed, 1 failed, 3 skipped in 1.0s\n"
    )
    assert acceptance.safe_test_summary("pytest", output) == [
        "3 passed, 1 failed, 3 skipped",
        "SKIPPED: Windows PowerShell required",
        "SKIPPED: requires Windows PowerShell",
        "SKIPPED: requires PowerShell",
    ]


def _git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )


@pytest.mark.parametrize("depth", [0, 1, 2])
def test_whitespace_command_requires_first_parent(tmp_path, monkeypatch, depth):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    (repo / "file.txt").write_text("one\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-qm", "one")
    monkeypatch.setattr(acceptance, "ROOT", repo)
    if depth == 0:
        command = acceptance.whitespace_command()
        assert "diff-tree" in command
        return
    (repo / "file.txt").write_text("two\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "two")
    clone = tmp_path / "clone"
    subprocess.run(
        ["git", "clone", "-q", f"--depth={depth}", repo.as_uri(), str(clone)],
        check=True, capture_output=True, text=True,
    )
    monkeypatch.setattr(acceptance, "ROOT", clone)
    if depth == 1:
        with pytest.raises(RuntimeError, match="first parent"):
            acceptance.whitespace_command()
    else:
        assert acceptance.whitespace_command()[-2:] == (
            subprocess.check_output(
                ["git", "-C", str(clone), "rev-parse", "HEAD^"], text=True
            ).strip(),
            "HEAD",
        )


def _run_script(repo, name, *arguments, env=None):
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() != "PSMODULEPATH"}
    environment.update(env or {})
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(repo / "scripts" / name), *map(str, arguments)],
        cwd=repo, env=environment, capture_output=True, text=True, timeout=60,
    )


def _repository(tmp_path):
    repo = tmp_path / "repository with spaces"
    (repo / "scripts").mkdir(parents=True)
    (repo / "desktop").mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "scopes-tool"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (repo / "desktop/package.json").write_text('{"version":"0.1.0"}')
    (repo / "desktop/package-lock.json").write_text(
        '{"version":"0.1.0","packages":{"":{"version":"0.1.0"}}}'
    )
    for name in (
        "build_windows_bundle.ps1", "build_desktop.ps1", "build_release.ps1",
        "release-acceptance.ps1", "release_tool.py", "release_builders.py",
        "release_artifacts.py", "release_acceptance.py", "desktop_bundle_smoke.py",
        "ci_packaging_smoke.py",
    ):
        shutil.copyfile(ROOT / "scripts" / name, repo / "scripts" / name)
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(repo / ".venv")],
        check=True, capture_output=True, text=True,
    )
    return repo


@WINDOWS
@pytest.mark.parametrize("script,arguments,expected", [
    ("build_windows_bundle.ps1", (), ["bundle"]),
    ("build_desktop.ps1", (), ["desktop"]),
    ("build_release.ps1", ("-ReleaseRoot", "release root"),
     ["release", "--release-root", "release root"]),
    ("release-acceptance.ps1", ("-OutputRoot", ".tmp_tests/output root"),
     ["acceptance", "--output-root", ".tmp_tests/output root"]),
])
@pytest.mark.parametrize("exit_code", [0, 7])
def test_powershell_entries_forward_arguments_and_exit_code(
    tmp_path, script, arguments, expected, exit_code
):
    repo = _repository(tmp_path)
    (repo / "scripts/release_tool.py").write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "Path('calls.json').write_text(json.dumps(sys.argv[1:]))\n"
        "print('fixture stdout')\n"
        "print('fixture stderr', file=sys.stderr)\n"
        "raise SystemExit(int(os.environ['FIXTURE_EXIT']))\n",
        encoding="utf-8",
    )
    result = _run_script(repo, script, *arguments, env={"FIXTURE_EXIT": str(exit_code)})
    assert result.returncode == exit_code, result.stdout + result.stderr
    assert json.loads((repo / "calls.json").read_text()) == expected
    assert "fixture stdout" in result.stdout
    assert "fixture stderr" in result.stderr


@WINDOWS
@pytest.mark.parametrize("script", [
    "build_windows_bundle.ps1", "build_desktop.ps1", "build_release.ps1",
    "release-acceptance.ps1",
])
def test_powershell_entries_reject_unknown_parameters(tmp_path, script):
    repo = _repository(tmp_path)
    (repo / "scripts/release_tool.py").write_text(
        "from pathlib import Path\nPath('calls.json').write_text('called')\n",
        encoding="utf-8",
    )
    result = _run_script(repo, script, "-UnknownParameter", "x")
    assert result.returncode != 0, result.stdout + result.stderr
    assert not (repo / "calls.json").exists()


def test_desktop_check_rejects_wrong_packaged_metadata_version(tmp_path):
    source = _source_fixture(tmp_path)
    directory = _bundle(tmp_path / "desktop", version="9.9.9")
    with pytest.raises(AssertionError, match="metadata does not match"):
        smoke._check_desktop(directory, source)


@WINDOWS
def test_acceptance_entry_rejects_removed_test_mode_and_missing_venv(tmp_path):
    repo = _repository(tmp_path)
    result = _run_script(repo, "release-acceptance.ps1", "-TestMode", "Auto")
    assert result.returncode != 0
    assert not (repo / ".tmp_tests").exists()
    shutil.rmtree(repo / ".venv")
    result = _run_script(repo, "build_release.ps1")
    assert result.returncode != 0
    assert "Project Python executable not found" in result.stderr


@WINDOWS
def test_acceptance_rejects_output_escape_before_creating_directory(tmp_path):
    repo = _repository(tmp_path)
    outside = tmp_path / "outside"
    result = _run_script(repo, "release-acceptance.ps1", "-OutputRoot", outside)
    assert result.returncode != 0
    assert not outside.exists()
    assert "must stay under" in result.stderr


def _repository_snapshot(repo):
    # The entry points run python -E, so PYTHONDONTWRITEBYTECODE cannot
    # stop imports from leaving __pycache__ in the fixture repository;
    # exclude it. Hash contents so a mismatch does not dump raw bytes.
    return {
        path.relative_to(repo): (
            hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file() else None
        )
        for path in repo.rglob("*")
        if ".venv" not in path.parts and "__pycache__" not in path.parts
    }


@WINDOWS
@pytest.mark.parametrize("fault", [
    "version", "outside", ".", ".git", ".GIT/unused/../releases", ".venv",
    ".VeNv/releases",
])
def test_release_build_rejects_unsafe_inputs_before_building(tmp_path, fault):
    repo = _repository(tmp_path)
    if fault == "version":
        (repo / "desktop/package.json").write_text('{"version":"9.9.9"}')
    (repo / ".git").mkdir()
    (repo / ".git/keep.txt").write_bytes(b"preserve git data")
    (repo / ".venv/keep.txt").write_bytes(b"preserve environment data")
    original = _repository_snapshot(repo)
    if fault == "version":
        result = _run_script(repo, "build_release.ps1")
        assert "must match" in result.stderr
    elif fault == "outside":
        result = _run_script(repo, "build_release.ps1", "-ReleaseRoot", tmp_path / "outside")
        assert "must stay under" in result.stderr
        assert not (tmp_path / "outside").exists()
    else:
        result = _run_script(repo, "build_release.ps1", "-ReleaseRoot", fault)
        assert "ReleaseRoot cannot be" in result.stderr
    assert result.returncode != 0
    assert original == _repository_snapshot(repo)
    assert not (repo / "release").exists()
    assert not (repo / "dist").exists()


@pytest.mark.parametrize("fault", [
    "extra-root-file", "extra-root-exe", "missing-exe", "missing-license",
    "missing-metadata", "wrong-metadata-version", "extra-zeroconf",
])
def test_bundle_layout_rejects_incomplete_or_extra_members(tmp_path, fault):
    bundle = _bundle(tmp_path / "bundle", "0.1.0")
    (bundle / "Scopes Tool.exe").unlink()
    shutil.rmtree(bundle / "resources")
    if fault == "extra-root-file":
        (bundle / "evil.txt").write_bytes(b"x")
    elif fault == "extra-root-exe":
        (bundle / "evil.exe").write_bytes(b"x")
    elif fault == "missing-exe":
        (bundle / artifacts.BUNDLE_EXECUTABLES[0]).unlink()
    elif fault == "missing-license":
        (bundle / "LICENSE").unlink()
    elif fault == "missing-metadata":
        shutil.rmtree(bundle / "_internal/scopes_tool-0.1.0.dist-info")
    elif fault == "wrong-metadata-version":
        metadata = bundle / "_internal/scopes_tool-0.1.0.dist-info/METADATA"
        metadata.write_text(
            metadata.read_text().replace("Version: 0.1.0", "Version: 9.9.9")
        )
    elif fault == "extra-zeroconf":
        copying = bundle / "_internal/zeroconf-0.1.dist-info/licenses/COPYING"
        copying.parent.mkdir(parents=True)
        copying.write_bytes(b"x")
    with pytest.raises(ValueError):
        artifacts.validate_bundle_directory(bundle, "0.1.0")
    with pytest.raises(AssertionError):
        smoke._check_bundle_contents(bundle, ROOT)


def test_desktop_layout_allows_electron_root_files_but_not_extra_exe(tmp_path):
    bundle = _bundle(tmp_path / "desktop", "0.1.0")
    # Electron win-unpacked carries its own root files; Meters rigor does
    # not require an exact Desktop root member list.
    for name in ("icudtl.dat", "resources.pak", "locales/en-US.pak"):
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    artifacts.validate_desktop_directory(bundle, "0.1.0")
    (bundle / "evil.exe").write_bytes(b"x")
    with pytest.raises(ValueError, match="exactly the four"):
        artifacts.validate_desktop_directory(bundle, "0.1.0")


@pytest.mark.parametrize("fault", [
    "checks-truncated", "checks-extra", "check-name-int", "commands-missing",
    "commands-empty", "pytest-subset", "command-failed", "duration-negative",
    "redaction-false", "extra-field",
])
def test_validate_report_rejects_tampered_checks_and_commands(tmp_path, fault):
    directory = _release(tmp_path)
    report = _valid_report(directory, "0.1.0")
    if fault == "checks-truncated":
        report["test_result"]["checks"] = report["test_result"]["checks"][:1]
    elif fault == "checks-extra":
        report["test_result"]["checks"].append(
            {"name": "fake", "result": "PASS", "exit_code": 0, "summary": []}
        )
    elif fault == "check-name-int":
        report["test_result"]["checks"][0]["name"] = 1
    elif fault == "commands-missing":
        del report["commands"]
    elif fault == "commands-empty":
        report["commands"] = []
    elif fault == "pytest-subset":
        report["commands"][0]["arguments"] = ["-m", "pytest", "tests/test_one.py"]
    elif fault == "command-failed":
        report["commands"][0]["success"] = False
    elif fault == "duration-negative":
        report["duration_ms"] = -1
    elif fault == "redaction-false":
        report["redaction_applied"] = False
    elif fault == "extra-field":
        report["unexpected"] = True
    with pytest.raises(RuntimeError):
        acceptance.validate_report(report, "0.1.0", COMMIT)


def test_stage_copy_failure_leaves_no_destination_and_can_retry(
    tmp_path, monkeypatch
):
    output = ROOT / ".tmp_tests" / f"stage-atomic-{uuid.uuid4().hex}"
    destination = ROOT / ".tmp_tests" / f"stage-atomic-dest-{uuid.uuid4().hex}"
    try:
        run = output / "run-current"
        directory = run / "release/1.0.0"
        directory.mkdir(parents=True)
        _distributions(directory, "1.0.0")
        bundle = _bundle(tmp_path / "bundle", "1.0.0")
        artifacts.create_windows_zip(
            bundle, directory / artifacts.release_names("1.0.0")[0], "1.0.0"
        )
        artifacts.write_checksums(directory, "1.0.0")
        (run / "report.json").write_text(
            json.dumps(_valid_report(directory)), encoding="utf-8"
        )
        monkeypatch.setattr(acceptance, "git", lambda *args: COMMIT)
        real_copy2 = shutil.copy2
        calls = {"count": 0}

        def failing_copy2(source, target):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("fixture copy failure")
            return real_copy2(source, target)

        monkeypatch.setattr(acceptance.shutil, "copy2", failing_copy2)
        with pytest.raises(OSError, match="fixture copy failure"):
            acceptance.stage(output, destination, "1.0.0", COMMIT)
        assert not destination.exists()
        assert not list(destination.parent.glob(f".{destination.name}.staging-*"))
        monkeypatch.setattr(acceptance.shutil, "copy2", real_copy2)
        staged = acceptance.stage(output, destination, "1.0.0", COMMIT)
        assert {path.name for path in staged.iterdir()} == set(
            artifacts.release_names("1.0.0")
        )
    finally:
        shutil.rmtree(output, ignore_errors=True)
        shutil.rmtree(destination, ignore_errors=True)
