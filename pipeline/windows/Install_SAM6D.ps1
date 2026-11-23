# One-step Windows setup: prerequisites -> SAM-6D environment -> Blender 3.3.1 -> GPU check -> settings.local.json
param(
    [string]$RuntimeRoot = "$env:LOCALAPPDATA\SAM6D_pipeline\runtime",
    [string]$CondaExe,
    [string]$SettingsPath = "$PSScriptRoot\..\..\settings.local.json",
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$taskPipelineRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'windows_common.ps1')
$RuntimeRoot = [IO.Path]::GetFullPath($RuntimeRoot)
$taskConda = Find-Fr3Conda $CondaExe
$taskPrerequisites = [ordered]@{
    conda = [bool]$taskConda
    git = [bool](Get-Command git.exe -ErrorAction SilentlyContinue)
    nvidia_driver = [bool](Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)
    msvc_14_38 = [bool](Find-Fr3VisualStudio)
}
$taskSettings = Get-Fr3DefaultSettings $RuntimeRoot
if ($CheckOnly) {
    [ordered]@{ prerequisites = $taskPrerequisites; settings = $taskSettings; install_started = $false } | ConvertTo-Json -Depth 5
    exit 0
}
foreach ($taskKey in $taskPrerequisites.Keys) {
    if (-not $taskPrerequisites[$taskKey]) { throw "Missing prerequisite: $taskKey. See README.md (Windows setup)." }
}
New-Item -ItemType Directory -Path $RuntimeRoot -Force | Out-Null
Write-Output 'STEP 1/3: SAM-6D environment, patches, pointnet2 and checkpoints'
& (Join-Path $PSScriptRoot 'Setup_SAM6D.ps1') -Environment (Join-Path $RuntimeRoot 'sam6d-env') -SamRepository (Join-Path $RuntimeRoot 'SAM-6D') -CondaExe $taskConda
Write-Output 'STEP 2/3: Blender 3.3.1 (template rendering)'
if (-not (Test-Path -LiteralPath $taskSettings.blender)) {
    $taskArchive = Join-Path $RuntimeRoot 'blender-3.3.1-windows-x64.zip'
    $taskExpected = '9d88224e3be283730af0f4388573eb3019bb0aa40c0b77a8350019fb34afe9d8'
    if (-not (Test-Path -LiteralPath $taskArchive) -or (Get-FileHash -LiteralPath $taskArchive -Algorithm SHA256).Hash.ToLower() -ne $taskExpected) {
        Invoke-WebRequest -Uri 'https://download.blender.org/release/Blender3.3/blender-3.3.1-windows-x64.zip' -OutFile "$taskArchive.part" -UseBasicParsing
        if ((Get-FileHash -LiteralPath "$taskArchive.part" -Algorithm SHA256).Hash.ToLower() -ne $taskExpected) { throw 'Blender archive SHA256 mismatch.' }
        Move-Item -LiteralPath "$taskArchive.part" -Destination $taskArchive -Force
    }
    Expand-Archive -LiteralPath $taskArchive -DestinationPath $RuntimeRoot -Force
}
Write-Output 'STEP 3/3: GPU kernel check, then save settings.local.json'
$taskCandidate = Join-Path $RuntimeRoot 'settings.candidate.local.json'
Save-Fr3Settings $taskSettings $taskCandidate
& $taskSettings.sam6d_python (Join-Path $taskPipelineRoot 'scripts\doctor.py') --settings $taskCandidate
if ($LASTEXITCODE -ne 0) { throw 'GPU environment checks failed. Existing settings.local.json was not replaced.' }
Save-Fr3Settings $taskSettings $SettingsPath
Write-Output 'INSTALL COMPLETE. Try: Run_SAM6D.cmd samples\mug\job.json'
