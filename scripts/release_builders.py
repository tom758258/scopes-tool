"""Shared Python builders for the Scopes Windows bundle, Desktop and release.

The four PowerShell entry points are thin wrappers around ``release_tool.py``;
the build logic itself lives here so ordinary builds, formal release
acceptance and GitHub Actions share exactly one implementation.  Builders call
third-party tools (PyInstaller, npm/Electron Builder and ``python -m build``)
directly and never chain through the other PowerShell builders.
"""

from __future__ import annotations

import configparser
import email
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import zipfile

from release_artifacts import (
    HELP_FILES,
    create_windows_zip,
    linked,
    release_names,
    validate_bundle_directory,
    validate_desktop_directory,
    write_checksums,
)


ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp_tests"
LICENSE_NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.txt")
# The bundled zeroconf license notice was reviewed for this exact version.
REVIEWED_ZEROCONF_VERSION = "0.151.5"


class CommandError(RuntimeError):
    """A build/validation command failed; carries its exit code."""

    def __init__(self, name, exit_code):
        super().__init__(f"{name} failed (exit {exit_code})")
        self.exit_code = exit_code if isinstance(exit_code, int) and exit_code else 1


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _absolute(path) -> Path:
    return Path(os.path.abspath(path))


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def relative(path) -> str:
    return _absolute(path).relative_to(_absolute(ROOT)).as_posix()


def _require_unlinked_components(path: Path, stop: Path) -> None:
    """Reject ``path`` if it or an ancestor down to ``stop`` is a link.

    Checking only the final component is not enough: when an ancestor such
    as ``dist`` is a symlink/junction to outside the repository, the lexical
    path still looks owned while deletion or writes would land in the linked
    target.  Validate every component before touching anything.
    """
    for component in (path, *path.parents):
        require(not linked(component), f"Linked output paths are not allowed: {component}")
        if component == stop:
            break


def output_path(value, base=None, *, allow_base=False, label="Output") -> Path:
    """Resolve ``value`` under ``base`` (default: repository), rejecting links."""
    base = _absolute(ROOT if base is None else base)
    value = Path(value)
    path = _absolute(value if value.is_absolute() else ROOT / value)
    require(
        _is_relative_to(path, base) and (allow_base or path != base),
        f"{label} must stay under {base}: {path}"
        if base != _absolute(TMP)
        else f"{label} must stay under the repository .tmp_tests directory: {path}",
    )
    _require_unlinked_components(path, _absolute(ROOT))
    resolved = path.resolve()
    require(
        _is_relative_to(resolved, base.resolve())
        and _is_relative_to(resolved, _absolute(ROOT).resolve()),
        f"{label} must stay under {base}: {path}",
    )
    return path


def _require_unlinked_under(path, root, label="build output") -> Path:
    path = _absolute(path)
    root = _absolute(root)
    require(
        _is_relative_to(path, root) and path != root,
        f"{label} must stay under its source root: {path}",
    )
    for component in (path, *path.parents):
        if component == root:
            break
        require(not linked(component), f"Refusing to use linked {label}: {component}")
    require(
        _is_relative_to(path.resolve(), root.resolve()),
        f"Refusing to use {label} outside its source root: {path}",
    )
    return path


def clean_env(extra=None) -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("PYTEST_"):
            env.pop(key, None)
    for key in (
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONOPTIMIZE",
        "VIRTUAL_ENV",
        "UV_INTERNAL__PYTHONHOME",
        "UV_PROJECT_ENVIRONMENT",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "NODE_OPTIONS",
    ):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONUTF8="1")
    if extra:
        env.update(extra)
    return env


class Runner:
    """Run a command, optionally recording it for the acceptance report."""

    def __init__(self, logs=None):
        self.logs = Path(logs) if logs is not None else None
        self.commands: list[dict] = []
        self.env = clean_env()

    def _record(self, name, argv, code, started, success, stdout_path, stderr_path):
        def display(arg):
            path = Path(arg)
            if path.is_absolute():
                return relative(path) if _is_relative_to(_absolute(path), _absolute(ROOT)) else path.name
            return arg

        self.commands.append(
            {
                "name": name,
                "command": Path(argv[0]).name,
                "arguments": [display(arg) for arg in argv[1:]],
                "exit_code": code,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "success": success,
                "stdout": relative(stdout_path) if stdout_path else None,
                "stderr": relative(stderr_path) if stderr_path else None,
            }
        )

    def record(self, name, argv, exit_code, duration_ms, success=True):
        """Record an in-process lifecycle smoke as one report command."""
        started = time.monotonic() - duration_ms / 1000
        self._record(
            name, [str(arg) for arg in argv], exit_code, started, success, None, None
        )

    def __call__(self, name, *args, cwd=ROOT, timeout=None, env=None):
        argv = [str(arg) for arg in args]
        started = time.monotonic()
        print(f"[start] {name}", flush=True)
        result = None
        timed_out = False
        stdout = stderr = ""
        try:
            result = subprocess.run(
                argv,
                cwd=cwd,
                env=self.env if env is None else clean_env(env),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            stdout, stderr = result.stdout, result.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = (exc.stdout or b"").decode("utf-8", errors="replace") \
                if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = (exc.stderr or b"").decode("utf-8", errors="replace") \
                if isinstance(exc.stderr, bytes) else (exc.stderr or "")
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
            self._record(name, argv, code, started, success, out_path, err_path)
        if not success:
            raise CommandError(name, code)
        print(f"[passed] {name}", flush=True)
        return stdout


def git(*args) -> str:
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], env=clean_env(), encoding="utf-8"
    ).strip()


def clean_head() -> str:
    require(
        not git("status", "--porcelain", "--untracked-files=all"),
        "Release acceptance requires a clean committed HEAD.",
    )
    flags = git("ls-files", "-v").splitlines()
    require(
        not any(line[:1] == "S" or line[:1].islower() for line in flags),
        "Hidden tracked-file changes are not allowed",
    )
    head = git("rev-parse", "HEAD")
    require(
        len(head) in (40, 64) and all(c in "0123456789abcdef" for c in head),
        "Cannot establish the committed HEAD",
    )
    return head


def project(root=None) -> dict:
    root = ROOT if root is None else Path(root)
    try:
        import tomllib
    except ImportError:  # Python 3.10; the build extra provides tomli.
        import tomli as tomllib

    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def version_of(root=None, *, desktop=True) -> str:
    root = ROOT if root is None else Path(root)
    metadata = project(root)
    version = metadata["version"]
    release_names(version)
    require(metadata["name"] == "scopes-tool", "Unexpected distribution name")
    if desktop:
        package = json.loads((root / "desktop/package.json").read_text(encoding="utf-8"))
        lock = json.loads((root / "desktop/package-lock.json").read_text(encoding="utf-8"))
        require(
            package.get("version") == version,
            f"Desktop version must match project version {version}.",
        )
        require(
            lock.get("version") == version
            and lock.get("packages", {}).get("", {}).get("version") == version,
            "Python, Desktop package and package-lock versions must match.",
        )
    return version


def windows() -> None:
    require(
        sys.platform == "win32"
        and struct.calcsize("P") == 8
        and platform.machine().lower() in {"amd64", "x86_64"},
        "Windows x64 build environment required",
    )


def require_project_python() -> None:
    require(
        Path(sys.prefix).resolve() == (ROOT / ".venv").resolve(),
        "Run release tooling with the project .venv Python "
        "(uv sync --all-extras --locked --link-mode=copy)",
    )


def npm_command(*args) -> tuple:
    """Return an argv that runs npm without a shell.

    On Windows ``npm`` is a ``.cmd`` shim, which CreateProcess cannot launch
    directly, so run the bundled npm CLI with Node instead when available.
    """
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    require(npm, "npm executable not found")
    if os.name == "nt" and Path(npm).suffix.lower() in {".cmd", ".bat"}:
        cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        node = shutil.which("node")
        if node and cli.is_file():
            return (node, cli, *args)
        return (os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", npm, *args)
    return (npm, *args)


def powershell(script, *args) -> tuple:
    return (
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        ROOT / "scripts" / script,
        *args,
    )


def _check_metadata(info, metadata, version) -> None:
    require(
        info["Name"] == metadata["name"] and info["Version"] == version,
        "Distribution metadata does not match scopes-tool and release version",
    )


def check_distribution_metadata(directory, version, source_root=None) -> None:
    """Verify wheel/sdist metadata, entry points, packages and bundled Help."""
    directory = Path(directory)
    source = ROOT if source_root is None else Path(source_root)
    metadata = project(source)
    _, wheel, sdist, _ = release_names(version)
    help_paths = {
        *(f"scopes_tool_cli/help/{name}" for name in HELP_FILES["cli"]),
        *(f"scopes_tool_webui/static/help/{name}" for name in HELP_FILES["webui"]),
        "scopes_tool_webui/static/index.html",
    }
    with zipfile.ZipFile(directory / wheel) as archive:
        names = archive.namelist()
        prefix = f"scopes_tool-{version}.dist-info/"
        require(
            [name for name in names if name.endswith(".dist-info/METADATA")]
            == [prefix + "METADATA"],
            "Unexpected wheel metadata layout",
        )
        _check_metadata(
            email.message_from_bytes(archive.read(prefix + "METADATA")),
            metadata,
            version,
        )
        entry_points = configparser.ConfigParser(interpolation=None)
        entry_points.read_string(archive.read(prefix + "entry_points.txt").decode("utf-8"))
        require(
            dict(entry_points["console_scripts"]) == metadata["scripts"],
            "Wheel entry points differ from project metadata",
        )
        require(
            all(
                any(name.startswith(package + "/") for name in names)
                for package in ("scopes_tool_core", "scopes_tool_cli", "scopes_tool_webui")
            ),
            "Wheel is missing an import package",
        )
        require(help_paths <= set(names), "Wheel is missing bundled Help or WebUI assets")
    with tarfile.open(directory / sdist, "r:gz") as archive:
        names = archive.getnames()
        root = f"scopes_tool-{version}"
        require(
            {name.split("/")[0] for name in names} == {root},
            "Unexpected sdist root",
        )
        member = archive.getmember(f"{root}/PKG-INFO")
        require(member.isfile(), "Invalid sdist metadata member")
        with archive.extractfile(member) as stream:
            _check_metadata(email.message_from_binary_file(stream), metadata, version)
        require(
            {f"{root}/src/{path}" for path in help_paths} <= set(names),
            "sdist is missing bundled Help or WebUI assets",
        )


def snapshot_head(destination, commit, invoke) -> Path:
    """Extract the committed HEAD tree into a fresh source snapshot."""
    destination = output_path(destination, TMP, label="Source snapshot")
    require(not destination.exists(), "Source snapshot destination must be fresh")
    archive = destination.with_suffix(".tar")
    require(not archive.exists(), "Source snapshot archive must be fresh")
    invoke("source-snapshot", "git", "-C", ROOT, "archive", "--format=tar",
           f"--output={archive}", commit)
    destination.mkdir(parents=False)
    try:
        with tarfile.open(archive, "r:") as tar:
            for member in tar.getmembers():
                parts = Path(member.name).parts
                require(
                    parts
                    and not Path(member.name).is_absolute()
                    and ".." not in parts
                    and (member.isdir() or member.isfile()),
                    f"Unsafe committed source member: {member.name}",
                )
                target = destination.joinpath(*parts)
                require(
                    _is_relative_to(_absolute(target), _absolute(destination)),
                    f"Unsafe committed source member: {member.name}",
                )
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(member) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output)
    finally:
        archive.unlink(missing_ok=True)
    return destination


def _source_root(source_root) -> Path:
    if source_root is None or str(source_root).strip() == "":
        return ROOT
    source = output_path(source_root, allow_base=True, label="SourceRoot")
    require(source.is_dir(), f"SourceRoot directory not found: {source}")
    return source


def _remove_owned(path, source) -> None:
    """Remove a builder-owned output without following links.

    Every ancestor and every existing child is checked before anything is
    deleted, so a linked ancestor or child cannot redirect the cleanup into
    data outside the owned output.
    """
    path = _require_unlinked_under(path, source)
    if not path.exists():
        return
    if path.is_dir():
        for child in path.rglob("*"):
            require(not linked(child), f"Refusing to delete linked build output: {child}")
        shutil.rmtree(path)
    else:
        path.unlink()


def build_bundle(source_root=None, *, invoke=None, require_windows=True) -> Path:
    """Build the shared PyInstaller onedir bundle (CLI, Launcher, Host)."""
    source = _source_root(source_root)
    version_of(source)
    spec = source / "scripts" / "scopes-tool-windows.spec"
    require(spec.is_file(), f"PyInstaller spec not found: {spec}")
    for notice in LICENSE_NOTICES:
        require((source / notice).is_file(), f"Required license notice not found: {source / notice}")
    dist = source / "dist"
    bundle = dist / "scopes-tool"
    work = source / "build" / "pyinstaller-windows"
    # PyInstaller --noconfirm/--clean replaces its output/work directories;
    # validate linked ancestors and children before it can delete anything.
    for owned in (bundle, work):
        _require_unlinked_under(owned, source)
        if owned.is_dir():
            for child in owned.rglob("*"):
                require(not linked(child), f"Refusing to use linked build output: {child}")
    if require_windows:
        windows()
        require(
            struct.calcsize("P") == 8,
            "Windows onedir build requires Windows x64 Python.",
        )
    require_project_python()
    invoke = invoke or Runner()
    invoke("pyinstaller-version", sys.executable, "-m", "PyInstaller", "--version")
    invoke(
        "tkinter-check",
        sys.executable,
        "-c",
        "import tkinter as tk; root = tk.Tk(); root.withdraw(); "
        "root.update(); root.destroy()",
    )
    from importlib.metadata import version as installed_version

    zeroconf_version = installed_version("zeroconf")
    require(
        zeroconf_version == REVIEWED_ZEROCONF_VERSION,
        f"Installed zeroconf version '{zeroconf_version}' does not match "
        f"THIRD_PARTY_NOTICES.txt ({REVIEWED_ZEROCONF_VERSION}).",
    )
    # Do not put source/src on PYTHONPATH: building the distributions first
    # leaves src/*.egg-info there, and copy_metadata in the spec would then
    # prefer that egg-info (PKG-INFO only, no METADATA) over the installed
    # dist-info. The spec pathex already points at src for imports.
    invoke(
        "build_windows_bundle",
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        dist,
        "--workpath",
        work,
        spec,
        "--",
        "--source-root",
        source,
    )
    require(bundle.is_dir(), f"Windows bundle directory not found: {bundle}")
    copying = (
        bundle
        / "_internal"
        / f"zeroconf-{REVIEWED_ZEROCONF_VERSION}.dist-info"
        / "licenses"
        / "COPYING"
    )
    require(copying.is_file(), f"Required bundled zeroconf LGPL license not found: {copying}")
    zeroconf_dirs = list((bundle / "_internal").glob("zeroconf-*.dist-info"))
    require(
        [path.name for path in zeroconf_dirs]
        == [f"zeroconf-{REVIEWED_ZEROCONF_VERSION}.dist-info"],
        "Bundled zeroconf version does not match THIRD_PARTY_NOTICES.txt",
    )
    for notice in LICENSE_NOTICES:
        target = bundle / notice
        require(not linked(target), f"Linked build output: {target}")
        shutil.copy2(source / notice, target)
        require(target.is_file(), f"License notice was not copied into the Windows bundle: {target}")
    try:
        validate_bundle_directory(bundle, version_of(source))
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    print(f"Windows onedir bundle: {bundle}")
    return bundle


def _validate_desktop_against_source(directory: Path, source: Path) -> None:
    try:
        validate_desktop_directory(directory, version_of(source))
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    internal = directory / "_internal"
    for asset in sorted((source / "src/scopes_tool_webui/static").iterdir()):
        if asset.is_file():
            require(
                (internal / "scopes_tool_webui/static" / asset.name).is_file(),
                f"Missing WebUI static asset: {asset.name}",
            )
    for owner, guide in (
        ("scopes_tool_cli/help", "cli"),
        ("scopes_tool_webui/static/help", "webui"),
    ):
        for name in HELP_FILES[guide]:
            packaged = internal / owner / name
            require(
                packaged.read_bytes() == (source / "src" / owner / name).read_bytes(),
                f"Packaged Help differs from runtime source: {owner}/{name}",
            )


def build_desktop(
    source_root=None,
    *,
    invoke=None,
    require_windows=True,
    bundle_builder=None,
) -> Path:
    """Build the shared bundle plus the Electron Desktop directory."""
    source = _source_root(source_root)
    version_of(source)
    desktop_root = source / "desktop"
    desktop_dist = source / "dist" / "desktop"
    shared_bundle = source / "dist" / "scopes-tool"
    desktop_directory = desktop_dist / "win-unpacked"
    # Validate every path that will be deleted, built into or used as a
    # working directory before removing anything.
    for owned in (
        desktop_dist,
        shared_bundle,
        desktop_root,
        desktop_root / "node_modules",
        source / "build",
    ):
        _require_unlinked_under(owned, source)
    if require_windows:
        windows()
    require_project_python()
    invoke = invoke or Runner()
    if bundle_builder is None:
        build_bundle(source, invoke=invoke, require_windows=require_windows)
    else:
        bundle_builder(source, invoke=invoke)
    _remove_owned(desktop_dist, source)
    invoke("npm_ci", *npm_command("ci"), cwd=desktop_root)
    invoke("npm_check", *npm_command("run", "check"), cwd=desktop_root)
    invoke("npm_dist_win", *npm_command("run", "dist:win"), cwd=desktop_root)
    require(
        desktop_directory.is_dir(),
        f"Electron directory build did not produce: {desktop_directory}",
    )
    require(shared_bundle.is_dir(), f"Shared Windows bundle not found: {shared_bundle}")
    _require_unlinked_under(desktop_directory, source)
    _require_unlinked_under(shared_bundle, source)
    for entry in sorted(shared_bundle.iterdir()):
        require(not linked(entry), f"Linked build output: {entry}")
        target = desktop_directory / entry.name
        require(not linked(target), f"Linked build output: {target}")
        if target.is_dir():
            for child in target.rglob("*"):
                require(not linked(child), f"Linked build output: {child}")
        if entry.is_dir():
            for child in entry.rglob("*"):
                require(not linked(child), f"Linked build output: {child}")
            shutil.copytree(entry, target, dirs_exist_ok=True)
        else:
            shutil.copy2(entry, target)
    _validate_desktop_against_source(desktop_directory, source)
    print(f"Desktop directory validated: {desktop_directory}")
    return desktop_directory


def _release_root(value) -> Path:
    root = output_path(value, allow_base=True, label="ReleaseRoot")
    require(root != _absolute(ROOT), f"ReleaseRoot cannot be the repository root: {root}")
    first = root.relative_to(_absolute(ROOT)).parts[0].casefold()
    require(
        first not in {".git", ".venv"},
        f"ReleaseRoot cannot be inside {first}: {root}",
    )
    return root


def build_release(
    release_root="release",
    source_root=None,
    *,
    invoke=None,
    require_windows=True,
    desktop_builder=None,
) -> Path:
    """Build wheel, sdist, Windows ZIP and checksums once from one source tree.

    An existing version directory is never overwritten or deleted; the caller
    must choose a fresh ReleaseRoot before rebuilding the same version.
    """
    source = _source_root(source_root)
    version = version_of(source)
    root = _release_root(release_root)
    destination = root / version
    _require_unlinked_components(destination, _absolute(ROOT))
    require(
        not destination.exists() and not linked(destination),
        f"Release directory already exists; choose a fresh ReleaseRoot: {destination}",
    )
    if require_windows:
        windows()
    require_project_python()
    invoke = invoke or Runner()
    destination.mkdir(parents=True, exist_ok=False)
    invoke(
        "build_distributions",
        sys.executable,
        "-m",
        "build",
        source,
        "--outdir",
        destination,
    )
    if desktop_builder is None:
        desktop_directory = build_desktop(
            source, invoke=invoke, require_windows=require_windows
        )
    else:
        desktop_directory = desktop_builder(source, invoke=invoke)
    invoke(
        "desktop_layout",
        sys.executable,
        ROOT / "scripts" / "ci_packaging_smoke.py",
        "--mode",
        "desktop",
        "--layout-only",
        "--source-root",
        source,
    )
    create_windows_zip(
        desktop_directory,
        destination / release_names(version)[0],
        version,
    )
    check_distribution_metadata(destination, version, source)
    write_checksums(destination, version)
    print(f"Release artifacts: {destination}")
    return destination
