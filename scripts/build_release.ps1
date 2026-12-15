param([string]$ReleaseRoot = "release")

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python executable not found: $Python"
}
& $Python -E -s (Join-Path $PSScriptRoot "release_tool.py") build --release-root $ReleaseRoot
exit $LASTEXITCODE
