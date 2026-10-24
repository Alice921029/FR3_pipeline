$ErrorActionPreference = 'Stop'
$taskInternalRoot = Split-Path -Parent $PSScriptRoot
$taskRoot = Split-Path -Parent $taskInternalRoot
. (Join-Path $taskInternalRoot 'windows\windows_common.ps1')
$taskTemp = Join-Path ([IO.Path]::GetTempPath()) ('fr3-startup-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $taskTemp | Out-Null
$taskSettings = Get-Fr3DefaultSettings $taskTemp
foreach ($taskFile in @($taskSettings.sam6d_python, $taskSettings.trellis_python, $taskSettings.blender, (Join-Path $taskSettings.sam6d_root 'Instance_Segmentation_Model\run_inference_custom.py'), (Join-Path $taskSettings.trellis_root 'trellis_weights.json'))) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $taskFile) -Force | Out-Null
    [IO.File]::WriteAllText($taskFile, '')
}
if (@(Get-Fr3SettingsErrors $taskSettings $taskRoot).Count) { throw 'Valid installation paths were rejected.' }
$taskSettingsPath = Join-Path $taskTemp 'settings.local.json'
Save-Fr3Settings $taskSettings $taskSettingsPath
$taskOriginalHash = (Get-FileHash -LiteralPath $taskSettingsPath).Hash
$taskPlanPath = Join-Path $taskTemp 'uncreated-runtime'
$taskPlan = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $taskInternalRoot 'windows\Install_Pipeline.ps1') -RuntimeRoot $taskPlanPath -SettingsPath $taskSettingsPath -CheckOnly
if ($LASTEXITCODE -ne 0) { throw 'Install dry run failed.' }
$taskPlanObject = $taskPlan | ConvertFrom-Json
if ($taskPlanObject.install_started -or (Test-Path -LiteralPath $taskPlanPath)) { throw 'Dry run modified the runtime.' }
$taskUi = & powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File (Join-Path $taskInternalRoot 'windows\Configure.ps1') -SelfTest -SettingsPath $taskSettingsPath
if ($LASTEXITCODE -ne 0 -or ($taskUi | ConvertFrom-Json).fields -ne 5) { throw 'Setup UI construction failed.' }
if ((Get-FileHash -LiteralPath $taskSettingsPath).Hash -ne $taskOriginalHash) { throw 'Setup self-test overwrote settings.' }
$taskSettings.blender = Join-Path $taskTemp 'missing-blender.exe'
if (@(Get-Fr3SettingsErrors $taskSettings $taskRoot).Count -ne 1) { throw 'Missing executable was not detected.' }
Write-Output 'Windows onboarding checks passed: path validation, install dry run, setup UI and settings preservation.'
