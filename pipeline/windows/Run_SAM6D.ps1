# Windows launcher: read settings.local.json, then run the pipeline with the SAM-6D Python.
#   Run_SAM6D.cmd <job.json> [--check]              one job
#   Run_SAM6D.cmd --samples [--check] [--only mug]  every samples/*/job.json, compared with ground truth
#   Run_SAM6D.cmd --doctor                          environment check
$ErrorActionPreference = 'Stop'
$taskPipelineRoot = Split-Path -Parent $PSScriptRoot
$taskProjectRoot = Split-Path -Parent $taskPipelineRoot
$taskSettingsPath = Join-Path $taskProjectRoot 'settings.local.json'
. (Join-Path $PSScriptRoot 'windows_common.ps1')
$taskArgs = @($args)
if ($taskArgs.Count -eq 0) {
    Write-Output 'Usage: Run_SAM6D.cmd <job.json> [--check]  |  --samples [--check] [--only mug,banana]  |  --doctor'
    Write-Output 'Example: Run_SAM6D.cmd samples\mug\job.json'
    exit 0
}
if (-not (Test-Path -LiteralPath $taskSettingsPath)) {
    throw 'settings.local.json not found. Run Setup_SAM6D.cmd, or copy pipeline\config\settings.example.json to settings.local.json and edit the paths.'
}
$taskSettings = Get-Content -LiteralPath $taskSettingsPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskProblems = @(Get-Fr3SettingsErrors $taskSettings $taskProjectRoot)
if ($taskProblems.Count) { throw ('settings.local.json: ' + ($taskProblems -join '; ')) }
$taskPython = $taskSettings.sam6d_python
if (-not [IO.Path]::IsPathRooted($taskPython)) { $taskPython = Join-Path $taskProjectRoot $taskPython }
$taskRest = @()
if ($taskArgs.Count -gt 1) { $taskRest = $taskArgs[1..($taskArgs.Count - 1)] }
if ($taskArgs[0] -eq '--doctor') {
    & $taskPython (Join-Path $taskPipelineRoot 'scripts\doctor.py') --settings $taskSettingsPath
} elseif ($taskArgs[0] -eq '--samples') {
    & $taskPython (Join-Path $taskPipelineRoot 'run_samples.py') --settings $taskSettingsPath @taskRest
} else {
    & $taskPython (Join-Path $taskPipelineRoot 'run_sam6d.py') --job $taskArgs[0] --settings $taskSettingsPath @taskRest
}
if ($LASTEXITCODE -ne 0) { throw "SAM-6D pipeline failed ($LASTEXITCODE)." }
