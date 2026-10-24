param([switch]$Check, [string]$Config)
$ErrorActionPreference = 'Stop'
$taskSettingsPath = Join-Path $PSScriptRoot 'settings.local.json'
if (-not (Test-Path -LiteralPath $taskSettingsPath)) {
    $taskBootstrap = Join-Path $env:USERPROFILE 'anaconda3\python.exe'
    if (-not (Test-Path -LiteralPath $taskBootstrap)) { throw 'Create settings.local.json from settings.example.json first. See README.md.' }
    & $taskBootstrap (Join-Path $PSScriptRoot 'scripts\configure_local.py')
    if ($LASTEXITCODE -ne 0) { throw 'Local configuration failed. See README.md.' }
}
$taskSettings = Get-Content -LiteralPath $taskSettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskPython = $taskSettings.sam6d_python
if (-not [System.IO.Path]::IsPathRooted($taskPython)) { $taskPython = Join-Path $PSScriptRoot $taskPython }
if ($Config) {
    $taskArgs = @((Join-Path $PSScriptRoot 'run_pipeline.py'), '--config', $Config, '--settings', $taskSettingsPath)
    if ($Check) { $taskArgs += '--check' }
    & $taskPython @taskArgs
} else {
    & $taskPython (Join-Path $PSScriptRoot 'app.py')
}
if ($LASTEXITCODE -ne 0) { throw "FR3_pipeline failed ($LASTEXITCODE)." }
