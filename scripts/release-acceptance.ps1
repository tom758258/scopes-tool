param(
    [string]$OutputRoot = ".tmp_tests\release_acceptance",
    [ValidateSet("Auto", "Full")][string]$TestMode = "Auto"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project Python executable not found: $Python"
}
$TestMode = if ($TestMode -ieq "Full") { "Full" } else { "Auto" }
& $Python -E -s (Join-Path $PSScriptRoot "release_tool.py") acceptance --output-root $OutputRoot --test-mode $TestMode
exit $LASTEXITCODE
