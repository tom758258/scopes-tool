"""Check actual Windows onedir outputs without connecting to instruments."""

from __future__ import annotations

import argparse
from email.parser import BytesParser
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

from desktop_bundle_smoke import smoke_cli, smoke_host, smoke_launcher, smoke_worker
from release_artifacts import (
    BUNDLE_EXECUTABLES,
    HELP_FILES,
    extract_windows_zip,
    validate_desktop_directory,
    verify_assets,
)
from release_builders import Runner, version_of


ROOT = Path(__file__).resolve().parents[1]


def _require_file(root: Path, relative: str) -> None:
    path = root / relative
    if not path.is_file():
        raise AssertionError(f"Missing packaged file: {path}")


def _run(*command: str, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90, check=False,
    )
    if result.returncode:
        raise AssertionError(
            f"Packaged command failed ({result.returncode}): {command!r}\n"
            f"stdout: {result.stdout[-2000:]}\nstderr: {result.stderr[-2000:]}"
        )
    return result.stdout


class _Invoke:
    """Adapt the shared smoke functions to this script's command runner."""

    def __call__(self, name, *args, timeout=None, env=None, cwd=None):
        merged = {**os.environ, **env} if env is not None else None
        return _run(*[str(arg) for arg in args], env=merged)


def _check_help(directory: Path, source_root: Path) -> None:
    for owner, guide in (("scopes_tool_cli/help", "cli"),
                         ("scopes_tool_webui/static/help", "webui")):
        for filename in HELP_FILES[guide]:
            relative = f"_internal/{owner}/{filename}"
            _require_file(directory, relative)
            if (directory / relative).read_bytes() != (
                source_root / "src" / owner / filename
            ).read_bytes():
                raise AssertionError(
                    f"Packaged Help differs from runtime source: {relative}"
                )


def _check_packaged_metadata(directory: Path, version: str) -> None:
    metadata_paths = list(
        (directory / "_internal").glob("scopes_tool-*.dist-info/METADATA")
    )
    if len(metadata_paths) != 1:
        raise AssertionError(
            "Missing or duplicate scopes-tool distribution metadata"
        )
    metadata = BytesParser().parsebytes(metadata_paths[0].read_bytes())
    if metadata["Name"] != "scopes-tool" or metadata["Version"] != version:
        raise AssertionError(
            "Packaged distribution metadata does not match release version"
        )


def _check_bundle_contents(directory: Path, source_root: Path = ROOT) -> None:
    if not directory.is_dir():
        raise AssertionError(f"Missing Windows onedir output: {directory}")
    for filename in BUNDLE_EXECUTABLES:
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
        raise AssertionError(
            "Python runtime libraries must exist only in the shared _internal"
        )
    if any("portable" in path.name.lower() for path in directory.rglob("*.exe")):
        raise AssertionError("Unexpected portable executable")
    _require_file(directory, "_internal/scopes_tool_webui/static/index.html")
    _check_help(directory, source_root)
    _check_packaged_metadata(directory, version_of(source_root))


def _smoke_cli(cli: str, help_root: Path, version: str) -> None:
    try:
        smoke_cli(cli, help_root, version, _Invoke())
    except RuntimeError as exc:
        raise AssertionError(str(exc)) from exc


def _check_desktop(directory: Path, source_root: Path = ROOT) -> None:
    validate_desktop_directory(directory)
    _check_help(directory, source_root)
    _check_packaged_metadata(directory, version_of(source_root))


def _check_distributions(directory: Path, version: str) -> None:
    def check_metadata(data: bytes) -> None:
        metadata = BytesParser().parsebytes(data)
        if metadata["Name"] != "scopes-tool" or metadata["Version"] != version:
            raise AssertionError(
                "Distribution metadata does not match scopes-tool and release version"
            )

    with zipfile.ZipFile(directory / f"scopes_tool-{version}-py3-none-any.whl") as wheel:
        metadata = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
        if metadata != [f"scopes_tool-{version}.dist-info/METADATA"]:
            raise AssertionError("Unexpected wheel metadata layout")
        check_metadata(wheel.read(metadata[0]))
    with tarfile.open(directory / f"scopes_tool-{version}.tar.gz") as sdist:
        root = f"scopes_tool-{version}"
        if {name.split("/")[0] for name in sdist.getnames()} != {root}:
            raise AssertionError("Unexpected sdist root")
        package_info = sdist.extractfile(f"{root}/PKG-INFO")
        if package_info is None:
            raise AssertionError("Missing sdist metadata")
        check_metadata(package_info.read())


def _check_release(
    directory: Path,
    version: str,
    extract_dir: Path,
    source_root: Path = ROOT,
) -> Path:
    try:
        verify_assets(directory, version)
    except ValueError as exc:
        raise AssertionError(str(exc)) from exc
    _check_distributions(directory, version)
    extract_dir = extract_dir.resolve()
    extract_dir.relative_to((ROOT / ".tmp_tests").resolve())
    try:
        target = extract_windows_zip(
            directory / f"scopes-tool-{version}-windows-x64.zip",
            extract_dir,
            version,
        )
    except ValueError as exc:
        raise AssertionError(str(exc)) from exc
    _check_help(target, source_root)
    _check_packaged_metadata(target, version)
    return target


def _smoke_installed(python: Path, version: str) -> None:
    # Isolated imports must resolve inside the new environment, never src/.
    from release_acceptance import INSTALL_CHECK

    help_root = Path(json.loads(_run(str(python), "-I", "-c", INSTALL_CHECK, version)))
    _smoke_cli(str(python.parent / "scopes-tool.exe"), help_root, version)
    _run(str(python.parent / "scopes-tool-webui.exe"), "--help")
    smoke_launcher(python.parent / "scopes-tool-webui-launcher.exe", version, _Invoke())


def _extended(target: Path, version: str) -> None:
    invoke = Runner()
    smoke_launcher(target / "scopes-tool-webui-launcher.exe", version, invoke)
    smoke_worker(target / "scopes-tool.exe", invoke)
    smoke_host(target / "scopes-tool-webui-host.exe", invoke)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mode", choices=("bundle", "desktop"))
    mode.add_argument("--release-dir", type=Path)
    mode.add_argument("--installed-python", type=Path)
    parser.add_argument("--expected-version")
    parser.add_argument("--extract-dir", type=Path)
    parser.add_argument("--layout-only", action="store_true")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--source-root", type=Path, default=ROOT)
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    if sys.platform != "win32" and not args.layout_only:
        parser.error("real Windows packaging smoke requires Windows")

    if args.release_dir or args.installed_python:
        if not args.expected_version:
            parser.error("--expected-version is required for release and installed checks")
        if args.installed_python:
            _smoke_installed(args.installed_python.resolve(), args.expected_version)
        else:
            if not args.extract_dir:
                parser.error("--extract-dir under .tmp_tests is required for release checks")
            target = _check_release(
                args.release_dir, args.expected_version, args.extract_dir, source_root
            )
            if not args.layout_only:
                _smoke_cli(
                    str(target / "scopes-tool.exe"),
                    target / "_internal/scopes_tool_cli/help",
                    args.expected_version,
                )
                if args.extended:
                    _extended(target, args.expected_version)
        print("Release packaging smoke passed (no hardware)")
        return 0

    target = source_root / "dist" / "scopes-tool"
    if args.mode == "desktop":
        target = source_root / "dist" / "desktop" / "win-unpacked"
        _check_desktop(target, source_root)
    else:
        _check_bundle_contents(target, source_root)
    if not args.layout_only:
        version = version_of(source_root)
        _smoke_cli(
            str(target / "scopes-tool.exe"),
            target / "_internal/scopes_tool_cli/help",
            version,
        )
        if args.extended:
            _extended(target, version)
    print(f"Windows {args.mode} packaging smoke passed (no hardware)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
