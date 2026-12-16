"""Release artifact layout and hash checks shared by Scopes release tooling."""

from __future__ import annotations

import email
import hashlib
import ntpath
import re
import shutil
import stat
import zipfile
from pathlib import Path, PureWindowsPath


BUNDLE_EXECUTABLES = (
    "scopes-tool.exe",
    "scopes-tool-webui-launcher.exe",
    "scopes-tool-webui-host.exe",
)
DESKTOP_EXECUTABLES = (*BUNDLE_EXECUTABLES, "Scopes Tool.exe")
HELP_FILES = {
    "cli": ("cli.html", "cli.zh-TW.html", "supported-models.html",
            "supported-models.zh-TW.html", "help.css"),
    "webui": ("webui.html", "webui.zh-TW.html", "supported-models.html",
              "supported-models.zh-TW.html", "help.css"),
}
REQUIRED_BUNDLE_FILES = {
    *BUNDLE_EXECUTABLES,
    "LICENSE",
    "THIRD_PARTY_NOTICES.txt",
    "_internal/scopes_tool_webui/static/index.html",
    "_internal/scopes_tool_webui/static/styles.css",
    *{
        f"_internal/scopes_tool_cli/help/{name}" for name in HELP_FILES["cli"]
    },
    *{
        f"_internal/scopes_tool_webui/static/help/{name}"
        for name in HELP_FILES["webui"]
    },
}
REQUIRED_DESKTOP_FILES = {
    *REQUIRED_BUNDLE_FILES,
    "Scopes Tool.exe",
    "resources/app.asar",
}
FORBIDDEN_DESKTOP_FILES = {
    "_internal/scopes_tool_cli/help/webui.html",
    "_internal/scopes_tool_cli/help/webui.zh-TW.html",
    "_internal/scopes_tool_webui/static/help/cli.html",
    "_internal/scopes_tool_webui/static/help/cli.zh-TW.html",
}
METADATA_DISTRIBUTIONS = (
    "scopes_tool", "pyvisa", "fastapi", "uvicorn", "starlette", "pydantic",
    "anyio",
)


def release_names(version: str) -> tuple[str, str, str, str]:
    if not re.fullmatch(r"[0-9][A-Za-z0-9.!+_-]*", version):
        raise ValueError("Invalid release version")
    return (
        f"scopes-tool-{version}-windows-x64.zip",
        f"scopes_tool-{version}-py3-none-any.whl",
        f"scopes_tool-{version}.tar.gz",
        "checksums.txt",
    )


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return _hash(stream)


def _hash(stream) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    # Windows junctions are reparse points; Python exposes their tag via lstat.
    return (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_reparse_tag", 0)
        == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)
    )


def _exact_files(directory: Path, names: tuple[str, ...]) -> None:
    if linked(directory) or not directory.is_dir():
        raise ValueError("Release must contain exactly ZIP, wheel, sdist, and checksums.txt")
    entries = list(directory.iterdir())
    if {entry.name for entry in entries} != set(names) or any(
        linked(entry) or not entry.is_file() or not entry.stat().st_size
        for entry in entries
    ):
        raise ValueError("Release must contain exactly ZIP, wheel, sdist, and checksums.txt")


def write_checksums(directory: Path, version: str) -> dict[str, str]:
    names = release_names(version)
    _exact_files(directory, names[:-1])
    hashes = {name: sha256_file(directory / name) for name in names[:-1]}
    with (directory / names[-1]).open("x", encoding="utf-8", newline="\n") as stream:
        stream.writelines(f"{hashes[name]}  {name}\n" for name in sorted(hashes))
    return verify_assets(directory, version)


def verify_assets(
    directory: Path,
    version: str,
    *,
    accepted_hashes: dict[str, str] | None = None,
) -> dict[str, str]:
    names = release_names(version)
    _exact_files(directory, names)
    entries: dict[str, str] = {}
    for line in (directory / names[-1]).read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})  (.+)", line)
        if not match or match[2] not in names[:-1] or match[2] in entries:
            raise ValueError("Malformed or duplicate checksum entry")
        entries[match[2]] = match[1].lower()
    if set(entries) != set(names[:-1]):
        raise ValueError("Checksum entries must cover exactly the three distributables")
    actual = {name: sha256_file(directory / name) for name in names}
    if entries != {name: actual[name] for name in names[:-1]}:
        raise ValueError("SHA-256 mismatch in release artifacts")
    if accepted_hashes is not None and actual != accepted_hashes:
        raise ValueError("Release files differ from the acceptance report hashes")
    return actual


def _reserved_windows_name(part: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def _member_parts(name: str) -> tuple[str, ...]:
    parts = tuple(name.removesuffix("/").split("/"))
    for part in parts:
        if (
            not part
            or part in {".", ".."}
            or part[-1] in ". "
            or re.search(r'[<>:\"\\|?*\x00-\x1f]', part)
            or _reserved_windows_name(part)
        ):
            raise ValueError(f"Windows ZIP must contain a single versioned application root: {name!r}")
    return parts


def _validate_layout(files, dirs, *, desktop, version, metadata):
    required = REQUIRED_DESKTOP_FILES if desktop else REQUIRED_BUNDLE_FILES
    missing = sorted(required - files.keys())
    if missing:
        raise ValueError(f"Missing packaged file: {missing[0]}")
    if FORBIDDEN_DESKTOP_FILES & files.keys():
        raise ValueError("CLI and WebUI Help must stay in their own directories")
    if desktop:
        # Meters rigor: the Electron win-unpacked root also carries
        # Electron's own files (locales, .pak, icudtl.dat, ...), so only
        # the application executables are exact at the root.
        root_executables = {
            name for name in files
            if "/" not in name and name.casefold().endswith(".exe")
        }
        if root_executables != set(DESKTOP_EXECUTABLES):
            raise ValueError(
                "Desktop root must contain exactly the four application executables"
            )
        if "resources" not in dirs:
            raise ValueError("Desktop output is missing resources")
    else:
        root_files = {name for name in files if "/" not in name}
        if root_files != {
            *BUNDLE_EXECUTABLES, "LICENSE", "THIRD_PARTY_NOTICES.txt",
        }:
            raise ValueError(
                "Windows bundle root must contain exactly the application "
                "executables and license notices"
            )
        root_dirs = {name for name in dirs if "/" not in name}
        if root_dirs != {"_internal"}:
            raise ValueError("Windows bundle root contains an unexpected directory")
    internal_dirs = {
        name for name in dirs if name.split("/")[-1].casefold() == "_internal"
    }
    if internal_dirs != {"_internal"}:
        raise ValueError("Windows output must have exactly one shared _internal")
    for name in files.keys() | dirs:
        folded = name.casefold()
        if folded == "resources/backend" or folded.startswith("resources/backend/"):
            raise ValueError("Unexpected duplicate Python backend")
        if "portable" in Path(name).name.casefold() and folded.endswith(".exe"):
            raise ValueError("Unexpected portable executable")
        if name.startswith(("scopes_tool_cli/help/", "scopes_tool_webui/static/help/")):
            raise ValueError("Duplicate Help outside _internal")
    python_libraries = [
        name for name in files
        if re.fullmatch(r"python[^/]*\.dll", Path(name).name.casefold())
    ]
    if not python_libraries or any(
        Path(name).parent.as_posix() != "_internal" for name in python_libraries
    ):
        raise ValueError("Python runtime libraries must exist only in the shared _internal")
    copying = [
        name for name in files
        if re.fullmatch(
            r"_internal/zeroconf-[^/]+\.dist-info/licenses/COPYING", name
        )
    ]
    if len(copying) != 1:
        raise ValueError("Required bundled zeroconf LGPL license not found")
    for distribution in METADATA_DISTRIBUTIONS:
        found = [
            name for name in files
            if re.fullmatch(
                rf"_internal/{re.escape(distribution)}-[^/]+\.dist-info/METADATA", name
            )
        ]
        if len(found) != 1:
            raise ValueError(f"Missing or duplicate package metadata: {distribution}")
    info = email.message_from_bytes(metadata)
    if info["Name"] != "scopes-tool" or info["Version"] != version:
        raise ValueError(
            "Packaged distribution metadata does not match release version"
        )


def _tree_manifest(root: Path, version: str, *, desktop=True):
    if linked(root) or not root.is_dir():
        raise ValueError(f"Missing Windows onedir output: {root}")
    files: dict[str, str] = {}
    dirs: set[str] = set()
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        _member_parts(name)
        if linked(path):
            raise ValueError(f"Linked build output: {name}")
        if path.is_dir():
            dirs.add(name)
        elif path.is_file():
            files[name] = sha256_file(path)
        else:
            raise ValueError(f"Unexpected build output: {name}")
    metadata_paths = list(
        (root / "_internal").glob("scopes_tool-*.dist-info/METADATA")
    )
    _validate_layout(
        files,
        dirs,
        desktop=desktop,
        version=version,
        metadata=metadata_paths[0].read_bytes() if len(metadata_paths) == 1 else b"",
    )
    return files, dirs


def validate_bundle_directory(directory: Path, version: str) -> None:
    _tree_manifest(Path(directory), version, desktop=False)


def validate_desktop_directory(directory: Path, version: str) -> None:
    _tree_manifest(Path(directory), version)


def _zip_manifest(archive: zipfile.ZipFile, version: str):
    root = f"scopes-tool-{version}"
    files: dict[str, str] = {}
    dirs: set[str] = set()
    index: dict[str, tuple[str, bool]] = {}
    members = []
    metadata = b""
    for member in archive.infolist():
        parts = _member_parts(member.orig_filename)
        if parts[0] != root:
            raise ValueError("Windows ZIP must contain a single versioned application root")
        mode = stat.S_IFMT(member.external_attr >> 16)
        directory = member.is_dir()
        if mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG):
            raise ValueError("Windows ZIP cannot contain symbolic links or special files")
        if len(parts) == 1 and not directory:
            raise ValueError("Windows ZIP must contain a single versioned application root")
        for count in range(1, len(parts) + 1):
            name = "/".join(parts[:count])
            is_dir = count < len(parts) or directory
            value = (name, is_dir)
            if index.setdefault(name.casefold(), value) != value:
                raise ValueError("Duplicate or conflicting Windows ZIP member")
            if is_dir and count > 1:
                dirs.add("/".join(parts[1:count]))
        if not directory:
            with archive.open(member) as stream:
                data = stream.read()
            files["/".join(parts[1:])] = hashlib.sha256(data).hexdigest()
            if re.fullmatch(
                r"_internal/scopes_tool-[^/]+\.dist-info/METADATA",
                "/".join(parts[1:]),
            ):
                metadata = data
        members.append((member, parts))
    _validate_layout(
        files, dirs, desktop=True, version=version, metadata=metadata
    )
    return files, dirs, members


def create_windows_zip(source: Path, destination: Path, version: str) -> None:
    release_names(version)
    source = Path(source)
    expected = _tree_manifest(source, version)
    root = f"scopes-tool-{version}"
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(source, root)
        for path in sorted(source.rglob("*")):
            archive.write(path, f"{root}/{path.relative_to(source).as_posix()}")
    with zipfile.ZipFile(destination) as archive:
        files, dirs, _ = _zip_manifest(archive, version)
    if (files, dirs) != expected:
        raise ValueError("ZIP differs from the built Desktop directory")


def extract_windows_zip(path: Path, destination: Path, version: str) -> Path:
    release_names(version)
    destination = Path(destination)
    with zipfile.ZipFile(path) as archive:
        files, dirs, members = _zip_manifest(archive, version)
        destination.mkdir(parents=True, exist_ok=False)
        for member, parts in members:
            target = destination.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
    root = destination / f"scopes-tool-{version}"
    if _tree_manifest(root, version) != (files, dirs):
        raise ValueError("Extracted files differ from ZIP contents")
    return root
