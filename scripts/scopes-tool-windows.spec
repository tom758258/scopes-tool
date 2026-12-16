# -*- mode: python ; coding: utf-8 -*-

import argparse
from pathlib import Path

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import copy_metadata


parser = argparse.ArgumentParser()
parser.add_argument("--source-root")
args = parser.parse_args()

REPO_ROOT = (
    Path(args.source_root).resolve()
    if args.source_root
    else Path(SPECPATH).resolve().parent
)
SRC_ROOT = REPO_ROOT / "src"
SCOPES_ICON = REPO_ROOT / "desktop" / "assets" / "scopes-icon.ico"
METADATA = [
    *copy_metadata("scopes-tool", recursive=True),
    *copy_metadata("fastapi", recursive=True),
    *copy_metadata("uvicorn", recursive=True),
]
# PyVISA loads backend modules dynamically; no upstream hook collects @py.
BACKEND_IMPORTS = ["pyvisa_py"]
# Read Help/static assets from the selected source tree so formal acceptance
# packages the committed snapshot, not the installed working-tree package.
CLI_HELP = [(str(SRC_ROOT / "scopes_tool_cli" / "help"), "scopes_tool_cli/help")]
WEBUI_STATIC = [
    (str(SRC_ROOT / "scopes_tool_webui" / "static"), "scopes_tool_webui/static")
]

cli_analysis = Analysis(
    [str(SRC_ROOT / "scopes_tool_cli" / "cli.py")],
    pathex=[str(SRC_ROOT)],
    hiddenimports=BACKEND_IMPORTS,
    datas=[*METADATA, *CLI_HELP],
)
launcher_analysis = Analysis(
    [str(SRC_ROOT / "scopes_tool_webui" / "launcher.py")],
    pathex=[str(SRC_ROOT)],
    hiddenimports=BACKEND_IMPORTS,
    datas=[*METADATA, *WEBUI_STATIC, (str(SCOPES_ICON), "desktop/assets")],
)
host_analysis = Analysis(
    [str(SRC_ROOT / "scopes_tool_webui" / "_desktop_host.py")],
    pathex=[str(SRC_ROOT)],
    hiddenimports=BACKEND_IMPORTS,
    datas=[*METADATA, *WEBUI_STATIC],
)

cli_exe = EXE(
    PYZ(cli_analysis.pure),
    cli_analysis.scripts,
    exclude_binaries=True,
    name="scopes-tool",
    console=True,
    contents_directory="_internal",
    icon=str(SCOPES_ICON),
)
launcher_exe = EXE(
    PYZ(launcher_analysis.pure),
    launcher_analysis.scripts,
    exclude_binaries=True,
    name="scopes-tool-webui-launcher",
    console=False,
    contents_directory="_internal",
    icon=str(SCOPES_ICON),
)
host_exe = EXE(
    PYZ(host_analysis.pure),
    host_analysis.scripts,
    exclude_binaries=True,
    name="scopes-tool-webui-host",
    console=True,
    contents_directory="_internal",
)

COLLECT(
    cli_exe,
    launcher_exe,
    host_exe,
    cli_analysis.binaries,
    cli_analysis.datas,
    launcher_analysis.binaries,
    launcher_analysis.datas,
    host_analysis.binaries,
    host_analysis.datas,
    name="scopes-tool",
)
