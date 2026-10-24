function Find-Fr3Conda([string]$Preferred) {
    $taskCandidates = @($Preferred, $env:CONDA_EXE)
    foreach ($taskBase in @($env:USERPROFILE, $env:LOCALAPPDATA, $env:ProgramData)) {
        foreach ($taskName in @('anaconda3', 'miniconda3', 'miniforge3')) {
            if ($taskBase) { $taskCandidates += Join-Path $taskBase "$taskName\Scripts\conda.exe" }
        }
    }
    $taskCommand = Get-Command conda.exe -ErrorAction SilentlyContinue
    if ($taskCommand) { $taskCandidates += $taskCommand.Source }
    foreach ($taskCandidate in $taskCandidates) {
        if ($taskCandidate -and (Test-Path -LiteralPath $taskCandidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $taskCandidate).Path
        }
    }
    return $null
}

function Find-Fr3VisualStudio {
    $taskVswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $taskVswhere)) { return $null }
    $taskInstallations = & $taskVswhere -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    foreach ($taskInstallation in $taskInstallations) {
        $taskTools = Join-Path $taskInstallation 'VC\Tools\MSVC'
        if (Get-ChildItem -LiteralPath $taskTools -Directory -Filter '14.38*' -ErrorAction SilentlyContinue) {
            return $taskInstallation
        }
    }
    return $null
}

function Enter-Fr3Compiler {
    $taskInstallation = Find-Fr3VisualStudio
    if (-not $taskInstallation) { throw 'Install Visual Studio Build Tools 2022 with MSVC v143 14.38 and a Windows SDK. See docs/SETUP.md.' }
    Import-Module (Join-Path $taskInstallation 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll')
    Enter-VsDevShell -VsInstallPath $taskInstallation -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64 -vcvars_ver=14.38' | Out-Null
    if (-not (Get-Command cl.exe -ErrorAction SilentlyContinue)) { throw 'Could not initialize the x64 C++ compiler.' }
}

function Get-Fr3DefaultSettings([string]$RuntimeRoot) {
    return [ordered]@{
        sam6d_python = Join-Path $RuntimeRoot 'sam6d-env\python.exe'
        sam6d_root = Join-Path $RuntimeRoot 'SAM-6D\SAM-6D'
        trellis_python = Join-Path $RuntimeRoot 'trellis\env\python.exe'
        trellis_root = Join-Path $RuntimeRoot 'trellis'
        blender = Join-Path $RuntimeRoot 'blender-3.3.1-windows-x64\blender.exe'
        pem_batch_size = 2
    }
}

function Get-Fr3SettingsErrors($Settings, [string]$Base) {
    $taskErrors = @()
    $taskRequired = [ordered]@{
        sam6d_python = ''
        sam6d_root = 'Instance_Segmentation_Model\run_inference_custom.py'
        trellis_python = ''
        trellis_root = 'trellis_weights.json'
        blender = ''
    }
    foreach ($taskKey in $taskRequired.Keys) {
        $taskValue = $Settings.$taskKey
        if (-not $taskValue) { $taskErrors += "Missing setting: $taskKey"; continue }
        if (-not [IO.Path]::IsPathRooted($taskValue)) { $taskValue = Join-Path $Base $taskValue }
        $taskRelative = $taskRequired[$taskKey]
        $taskTarget = if ($taskRelative) { Join-Path $taskValue $taskRelative } else { $taskValue }
        if (-not (Test-Path -LiteralPath $taskTarget -PathType Leaf)) { $taskErrors += "Not found ($taskKey): $taskTarget" }
    }
    return $taskErrors
}

function Save-Fr3Settings($Settings, [string]$Path) {
    $taskParent = Split-Path -Parent $Path
    if ($taskParent) { New-Item -ItemType Directory -Path $taskParent -Force | Out-Null }
    $taskTemporary = "$Path.tmp"
    [IO.File]::WriteAllText($taskTemporary, ($Settings | ConvertTo-Json) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    Move-Item -LiteralPath $taskTemporary -Destination $Path -Force
}
