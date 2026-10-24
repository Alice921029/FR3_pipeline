param([switch]$Check, [string]$Config, [switch]$Configure)
$ErrorActionPreference = 'Stop'
$taskInternalRoot = Split-Path -Parent $PSScriptRoot
$taskProjectRoot = Split-Path -Parent $taskInternalRoot
$taskSettingsPath = Join-Path $taskProjectRoot 'settings.local.json'
. (Join-Path $PSScriptRoot 'windows_common.ps1')
$taskProblems = @('Settings not configured')
if (Test-Path -LiteralPath $taskSettingsPath) {
    try {
        $taskExisting = Get-Content -LiteralPath $taskSettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $taskProblems = @(Get-Fr3SettingsErrors $taskExisting $taskProjectRoot)
    } catch { $taskProblems = @($_.Exception.Message) }
}
if ($Configure -or $taskProblems.Count) {
    if ($Config) { throw "Environment is not configured. Open Run_Pipeline.cmd first. $($taskProblems -join '; ')" }
    & (Join-Path $PSScriptRoot 'Configure.ps1') -SettingsPath $taskSettingsPath
    if ($LASTEXITCODE -eq 2) { return }
    if (-not (Test-Path -LiteralPath $taskSettingsPath)) { throw 'Setup was not completed. Open Run_Pipeline.cmd to try again.' }
}
$taskSettings = Get-Content -LiteralPath $taskSettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskPython = $taskSettings.sam6d_python
if (-not [System.IO.Path]::IsPathRooted($taskPython)) { $taskPython = Join-Path $taskProjectRoot $taskPython }
if ($Config) {
    $taskArgs = @((Join-Path $taskInternalRoot 'run_pipeline.py'), '--config', $Config, '--settings', $taskSettingsPath)
    if ($Check) { $taskArgs += '--check' }
    & $taskPython @taskArgs
} else {
    & $taskPython (Join-Path $taskInternalRoot 'app.py')
}
if ($LASTEXITCODE -ne 0) { throw "FR3_pipeline failed ($LASTEXITCODE)." }
