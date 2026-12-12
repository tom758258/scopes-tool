param(
    [string]$OutputRoot = ".tmp_tests\release_acceptance",
    [ValidateSet("Auto", "Full")][string]$TestMode = "Auto"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$TestMode = if ($TestMode -ieq 'Full') { 'Full' } else { 'Auto' }

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
. (Join-Path $PSScriptRoot "_validation_helpers.ps1")

$outputFull = Get-FullPath -Path $OutputRoot -BaseRoot $RepoRoot
Assert-PathUnderRoot -RootPath (Join-Path $RepoRoot ".tmp_tests") -Path $outputFull `
    -Message "OutputRoot must stay under the repository .tmp_tests directory: {0}"
$ancestor = $outputFull
while ($ancestor) {
    if (Test-Path -LiteralPath $ancestor) {
        if ((Get-Item -LiteralPath $ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Acceptance output cannot traverse links: $ancestor"
        }
    }
    $ancestor = Split-Path -Parent $ancestor
}
$runDir = Join-Path $outputFull ("run-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $runDir -Force | Out-Null
$steps = @(
    "git-source", "required-tools", "versions", "tests", "build-release", "release-layout",
    "wheel-install", "sdist-install", "preflight", "source-unchanged"
) | ForEach-Object {
    [pscustomobject]@{ name = $_; result = "NOT RUN"; exit_code = $null; duration_ms = 0; error = $null }
}
$commands = New-Object System.Collections.Generic.List[object]
$sourceCommit = $null
$Version = $null
$testEvidence = $null
$testAttempt = $null
$ok = $false
$started = Get-Date
$environmentNames = @("PYTHONPATH", "PYTHONHOME", "PYTHONNOUSERSITE", "VIRTUAL_ENV",
    "UV_INTERNAL__PYTHONHOME", "UV_PROJECT_ENVIRONMENT", "UV_CACHE_DIR", "TEMP", "TMP")
$savedEnvironment = @{}
foreach ($name in $environmentNames) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Invoke-ReleaseCommand {
    param([string]$Name, [string]$FilePath, [string[]]$Arguments, [string]$WorkingDirectory = $RepoRoot)
    $result = [pscustomobject](Invoke-CapturedCommand -Name $Name -FilePath $FilePath -Arguments $Arguments `
        -WorkingDirectory $WorkingDirectory -StdOutPath (Join-Path $runDir "$Name.stdout.txt") `
        -StdErrPath (Join-Path $runDir "$Name.stderr.txt"))
    $commands.Add($result)
    $script:stepExitCode = $result.exit_code
    if (-not $result.success) { throw "$Name failed with exit code $($result.exit_code); see captured output." }
    return $result.stdout_text
}

function Invoke-AcceptanceStep {
    param([string]$Name, [scriptblock]$Action)
    $step = $steps | Where-Object { $_.name -eq $Name }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $script:stepExitCode = $null
    Write-Host "[start] $Name"
    try {
        & $Action
        $step.result = "PASS"
        $step.exit_code = 0
    } catch {
        $step.result = "FAIL"
        $step.exit_code = if ($script:stepExitCode) { $script:stepExitCode } else { 1 }
        $step.error = $_.Exception.Message
        throw
    } finally {
        $timer.Stop()
        $step.duration_ms = $timer.ElapsedMilliseconds
        Write-Host "[$($step.result)] $Name duration=$($step.duration_ms)ms"
    }
}

try {
    Invoke-AcceptanceStep "git-source" {
        $script:sourceCommit = (Invoke-ReleaseCommand "git-head" "git" @("-C", $RepoRoot, "rev-parse", "HEAD")).Trim()
        $status = Invoke-ReleaseCommand "git-clean" "git" @("-C", $RepoRoot, "status", "--porcelain", "--untracked-files=all")
        if (-not $sourceCommit -or -not [string]::IsNullOrWhiteSpace($status)) {
            throw "Release acceptance requires a clean committed HEAD."
        }
    }
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
    $env:PYTHONNOUSERSITE = "1"
    $env:UV_CACHE_DIR = Join-Path $runDir "uv-cache"
    $env:TEMP = Join-Path $runDir "temp"
    $env:TMP = $env:TEMP
    New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null

    Invoke-AcceptanceStep "required-tools" {
        foreach ($tool in @("git", "uv", "node", "npm.cmd", "powershell.exe")) {
            $null = Get-Command $tool -CommandType Application -ErrorAction Stop
        }
        $probe = @'
import platform, struct, sys
import build, PyInstaller, tkinter
assert sys.platform == 'win32' and platform.machine().lower() in ('amd64', 'x86_64') and struct.calcsize('P') == 8
assert sys.version_info >= (3, 10)
root = tkinter.Tk(); root.withdraw(); root.update(); root.destroy()
print(sys.version)
'@
        $null = Invoke-ReleaseCommand "python-tools" $Python @("-I", "-c", $probe)
        $null = Invoke-ReleaseCommand "node-version" "node" @("-e", "const [a,b]=process.versions.node.split('.').map(Number); if(a<22||(a===22&&b<12))process.exit(1); console.log(process.version)")
        $null = Invoke-ReleaseCommand "npm-version" "cmd.exe" @("/d", "/c", "npm.cmd", "--version")
        $null = Invoke-ReleaseCommand "uv-version" "uv" @("--version")
        $null = Invoke-ReleaseCommand "lock-check" "uv" @("lock", "--check")
    }
    Invoke-AcceptanceStep "versions" {
        $script:Version = Get-PackageVersion -ProjectRoot $RepoRoot
        $desktopPackage = Get-Content -LiteralPath (Join-Path $RepoRoot "desktop\package.json") -Raw | ConvertFrom-Json
        if ([string]::IsNullOrWhiteSpace($Version) -or $desktopPackage.version -cne $Version) {
            throw "Python and Electron versions must match."
        }
    }
    Invoke-AcceptanceStep "tests" {
        $script:testAttempt = [ordered]@{
            source = 'unknown'; status = 'failed'; failure_kind = 'helper_failure'; fallback = $false
        }
        try {
            $evidenceJson = Invoke-ReleaseCommand "test-evidence" $Python @(
                (Join-Path $PSScriptRoot "release_test_evidence.py"), "--commit", $sourceCommit,
                "--mode", $TestMode, "--run-dir", $runDir)
            $candidate = $evidenceJson | ConvertFrom-Json -ErrorAction Stop
            if ($candidate -isnot [pscustomobject] -or
                $candidate.commit_sha -isnot [string] -or $candidate.commit_sha -cne $sourceCommit -or
                $candidate.status -isnot [string] -or $candidate.status -cne "passed" -or
                $candidate.source -isnot [string] -or $candidate.profile -isnot [string] -or
                $candidate.hardware_touched -isnot [bool] -or $candidate.hardware_touched -ne $false -or
                $candidate.reused -isnot [bool] -or
                -not (($candidate.source -ceq "local" -and $candidate.profile -ceq "windows-no-hardware-v1") -or
                    ($candidate.source -ceq "github" -and $candidate.profile -ceq "github-tests-v1"))) {
                throw "Test evidence does not match this clean, no-hardware release."
            }
            if ($candidate.source -ceq 'local') {
                $testEnvironment = $candidate.environment
                if ($testEnvironment -isnot [pscustomobject]) { throw 'Missing local test environment.' }
                foreach ($field in @('python', 'executable', 'platform', 'node', 'node_path',
                    'powershell', 'powershell_path', 'windows_powershell', 'windows_powershell_path')) {
                    if ($testEnvironment.$field -isnot [string] -or [string]::IsNullOrWhiteSpace($testEnvironment.$field)) {
                        throw 'Incomplete local test environment.'
                    }
                }
                if ($testEnvironment.packages -isnot [array] -or $testEnvironment.packages.Count -eq 0) {
                    throw 'Missing local test packages.'
                }
                foreach ($package in $testEnvironment.packages) {
                    if ($package -isnot [array] -or $package.Count -ne 2 -or
                        $package[0] -isnot [string] -or [string]::IsNullOrWhiteSpace($package[0]) -or
                        $package[1] -isnot [string] -or [string]::IsNullOrWhiteSpace($package[1])) {
                        throw 'Invalid local test package.'
                    }
                }
            } else {
                if ($candidate.repository -isnot [string] -or [string]::IsNullOrWhiteSpace($candidate.repository) -or
                    $candidate.repository -cne $env:GITHUB_REPOSITORY -or -not $candidate.reused -or
                    ($candidate.run_id -isnot [int] -and $candidate.run_id -isnot [long]) -or $candidate.run_id -le 0 -or
                    ($candidate.run_attempt -isnot [int] -and $candidate.run_attempt -isnot [long]) -or $candidate.run_attempt -le 0) {
                    throw 'Invalid GitHub test evidence provenance.'
                }
            }
            if ($TestMode -ceq 'Full' -and ($candidate.source -cne 'local' -or $candidate.reused)) {
                throw 'Full mode requires fresh local test evidence.'
            }
            $script:testEvidence = $candidate
        } finally {
            Remove-Item Env:SCOPES_RELEASE_CI_TOKEN -ErrorAction SilentlyContinue
            # The helper emits a structured attempt even on failure. Do not
            # copy arbitrary subprocess stderr into an uploaded artifact.
            $attemptPath = Join-Path $runDir "test-attempt.json"
            $attemptRead = $false
            if (Test-Path -LiteralPath $attemptPath -PathType Leaf) {
                try {
                    $attempt = Get-Content -LiteralPath $attemptPath -Raw -Encoding UTF8 | ConvertFrom-Json
                    if ($attempt -is [pscustomobject] -and
                        $attempt.source -is [string] -and $attempt.source -cin @('local', 'github', 'unknown') -and
                        $attempt.status -is [string] -and $attempt.status -cin @('passed', 'failed') -and
                        $attempt.fallback -is [bool] -and
                        (($attempt.status -ceq 'passed' -and $null -eq $attempt.failure_kind) -or
                         ($attempt.status -ceq 'failed' -and $attempt.failure_kind -is [string] -and
                          $attempt.failure_kind -cin @('ci_failure', 'test_failure', 'environment_failure')))) {
                        $script:testAttempt = [ordered]@{
                            source = $attempt.source; status = $attempt.status
                            failure_kind = $attempt.failure_kind; fallback = $attempt.fallback
                        }
                        $attemptRead = $true
                    }
                } catch { }
            }
            $safePath = Join-Path $runDir "test-evidence.shareable.txt"
            $invalidAttempt = $null -ne $testEvidence -and (
                -not (Test-Path -LiteralPath $safePath -PathType Leaf) -or
                $testAttempt.status -cne 'passed' -or $testAttempt.source -cne $testEvidence.source -or
                ($testAttempt.fallback -and ($testAttempt.source -ceq 'github' -or $TestMode -ceq 'Full')))
            if ($invalidAttempt) { $script:testEvidence = $null }
            if ($null -eq $testEvidence -and $testAttempt.status -ceq 'passed') {
                $testAttempt.status = 'failed'
                $testAttempt.failure_kind = 'invalid_evidence'
            }
            if (-not $attemptRead -or -not (Test-Path -LiteralPath $safePath -PathType Leaf)) {
                Write-Utf8NoBomText -LiteralPath $safePath -Text "Test diagnostics unavailable.`n"
            }
            $safeText = Get-Content -LiteralPath $safePath -Raw -Encoding UTF8
            $safeText += "`nAcceptance tests: $($testAttempt.status); source=$($testAttempt.source); " +
                "fallback=$($testAttempt.fallback); failure=$($testAttempt.failure_kind)`n"
            if ($null -ne $testEvidence) { $safeText += "Evidence reused: $($testEvidence.reused)`n" }
            Write-Utf8NoBomText -LiteralPath $safePath -Text $safeText
            if ($invalidAttempt) { throw 'Missing or inconsistent test attempt.' }
        }
    }
    $releaseRoot = Join-Path $runDir "release"
    $versionDir = Join-Path $releaseRoot $Version
    $smoke = Join-Path $PSScriptRoot "ci_packaging_smoke.py"
    Invoke-AcceptanceStep "build-release" {
        $null = Invoke-ReleaseCommand "build" "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", (Join-Path $PSScriptRoot "build_release.ps1"), "-ReleaseRoot", $releaseRoot)
    }
    Invoke-AcceptanceStep "release-layout" {
        $null = Invoke-ReleaseCommand "release-smoke" $Python @($smoke, "--release-dir", $versionDir,
            "--expected-version", $Version, "--extract-dir", (Join-Path $runDir "windows"))
    }
    foreach ($kind in @("wheel", "sdist")) {
        Invoke-AcceptanceStep "$kind-install" {
            $venv = Join-Path $runDir "$kind-venv"
            $venvPython = Join-Path $venv "Scripts\python.exe"
            $artifact = if ($kind -eq "wheel") { "scopes_tool-$Version-py3-none-any.whl" } else { "scopes_tool-$Version.tar.gz" }
            $null = Invoke-ReleaseCommand "$kind-venv" $Python @("-m", "venv", $venv)
            $null = Invoke-ReleaseCommand "$kind-install" "uv" @("pip", "install", "--python", $venvPython,
                "--link-mode", "copy", ((Join-Path $versionDir $artifact) + "[webui]")) $runDir
            $null = Invoke-ReleaseCommand "$kind-smoke" $Python @($smoke, "--installed-python", $venvPython,
                "--expected-version", $Version) $runDir
        }
    }
    Invoke-AcceptanceStep "preflight" {
        $null = Invoke-ReleaseCommand "preflight" "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", (Join-Path $PSScriptRoot "preflight-cli.ps1"), "-Target", "all", "-Python", $Python,
            "-OutputRoot", (Join-Path $runDir "preflight"))
    }
    Invoke-AcceptanceStep "source-unchanged" {
        $head = (Invoke-ReleaseCommand "final-head" "git" @("-C", $RepoRoot, "rev-parse", "HEAD")).Trim()
        $status = Invoke-ReleaseCommand "final-clean" "git" @("-C", $RepoRoot, "status", "--porcelain", "--untracked-files=all")
        if ($head -cne $sourceCommit -or -not [string]::IsNullOrWhiteSpace($status)) {
            throw "HEAD or source worktree changed during acceptance."
        }
    }
    $ok = $true
} catch {
    if ($env:GITHUB_ACTIONS -ceq 'true') {
        Write-Warning 'Release acceptance failed; see the shareable report and test diagnostics.'
    } else {
        Write-Warning $_.Exception.Message
    }
} finally {
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], "Process")
    }
    $commandRecords = @($commands.ToArray() | Select-Object name, command, arguments, exit_code, duration_ms, success, stdout, stderr)
    $report = [ordered]@{
        schema_version = 1
        kind = "scopes-tool-release-acceptance"
        ok = $ok
        acceptance_mode = "committed-clean-head"
        source_commit = $sourceCommit
        project_version = $Version
        hardware_touched = $false
        test_mode = $TestMode
        test_evidence = $testEvidence
        test_attempt = $testAttempt
        duration_ms = [math]::Round(((Get-Date) - $started).TotalMilliseconds)
        steps = @($steps)
        commands = $commandRecords
    }
    Write-JsonReport -LiteralPath (Join-Path $runDir "report.json") -Report $report
    $summary = @("# Scopes Tool Release Acceptance", "", "Result: $(if ($ok) { 'PASS' } else { 'FAIL' })",
        "Source commit: $sourceCommit", "Version: $Version", "Hardware touched: false",
        "Test evidence: $(if ($null -ne $testEvidence) { $testEvidence.source } else { 'unavailable' })",
        "Test attempt: $(if ($null -ne $testAttempt) { "$($testAttempt.source) / $($testAttempt.status) / $($testAttempt.failure_kind)" } else { 'NOT RUN' })", "",
        "| Step | Result | Exit code | Duration ms | Failure |", "| --- | --- | --- | --- | --- |")
    foreach ($step in $steps) {
        $summary += "| $($step.name) | $($step.result) | $($step.exit_code) | $($step.duration_ms) | $($step.error) |"
    }
    Write-Utf8NoBomLines -LiteralPath (Join-Path $runDir "summary.md") -Lines $summary

    # Upload a projection of known report fields, never raw paths, environment
    # strings, command arguments or arbitrary error text. Keep full local files.
    $shareable = Join-Path $runDir "shareable"
    New-Item -ItemType Directory -Path $shareable -Force | Out-Null
    $safeReport = [ordered]@{}
    foreach ($key in @('schema_version', 'kind', 'ok', 'acceptance_mode', 'source_commit',
        'project_version', 'hardware_touched', 'test_mode', 'test_attempt', 'duration_ms')) {
        $safeReport[$key] = $report[$key]
    }
    if ($sourceCommit -notmatch '^[0-9a-f]{40,64}$') { $safeReport['source_commit'] = $null }
    if ($Version -notmatch '^\d+(?:\.\d+){1,3}(?:[A-Za-z0-9.+-]*)$') { $safeReport['project_version'] = $null }
    $safeReport['redaction_applied'] = $true
    $safeReport['test_evidence'] = $null
    if ($null -ne $testEvidence) {
        $safeEvidence = [ordered]@{
            source = $testEvidence.source; profile = $testEvidence.profile; status = $testEvidence.status
            commit_sha = $safeReport.source_commit; hardware_touched = $false; reused = $testEvidence.reused
        }
        if ($testEvidence.source -ceq 'github') {
            $safeEvidence['repository'] = $testEvidence.repository
            $safeEvidence['run_id'] = $testEvidence.run_id
            $safeEvidence['run_attempt'] = $testEvidence.run_attempt
        } else {
            $safeEvidence['environment_recorded'] = $true
            $safeEvidence['package_count'] = $testEvidence.environment.packages.Count
        }
        $safeReport['test_evidence'] = $safeEvidence
    }
    $safeReport['steps'] = @($steps | ForEach-Object {
        [ordered]@{ name = $_.name; result = $_.result; exit_code = $_.exit_code
            duration_ms = $_.duration_ms; error = $(if ($_.result -ceq 'FAIL') { 'See test diagnostics or local report.' } else { $null }) }
    })
    $safeReport['commands'] = @($commandRecords | ForEach-Object {
        [ordered]@{ name = $_.name; exit_code = $_.exit_code; duration_ms = $_.duration_ms; success = $_.success }
    })
    Write-JsonReport -LiteralPath (Join-Path $shareable "report.json") -Report $safeReport
    $safeSummary = @("# Scopes Tool Release Acceptance", "", "Result: $(if ($ok) { 'PASS' } else { 'FAIL' })",
        "Source commit: $($safeReport.source_commit)", "Version: $($safeReport.project_version)", "Hardware touched: false",
        "Test attempt: $(if ($null -ne $testAttempt) { "$($testAttempt.source) / $($testAttempt.status) / $($testAttempt.failure_kind)" } else { 'NOT RUN' })", "",
        "| Step | Result | Exit code | Duration ms | Failure |", "| --- | --- | --- | --- | --- |")
    foreach ($step in $safeReport.steps) {
        $safeSummary += "| $($step.name) | $($step.result) | $($step.exit_code) | $($step.duration_ms) | $($step.error) |"
    }
    Write-Utf8NoBomLines -LiteralPath (Join-Path $shareable "summary.md") -Lines $safeSummary
    Write-Host "Acceptance report: $(Join-Path $runDir 'report.json')"
}
if (-not $ok) { exit 1 }
