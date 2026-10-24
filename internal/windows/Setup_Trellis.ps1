param([string]$ModelRoot = "$env:USERPROFILE\Documents\TRELLIS_Windows", [string]$CondaExe)
$ErrorActionPreference = 'Stop'
$taskInternalRoot = Split-Path -Parent $PSScriptRoot
$taskProjectRoot = Split-Path -Parent $taskInternalRoot
. (Join-Path $PSScriptRoot 'windows_common.ps1')
$taskPython = Join-Path $ModelRoot 'env\python.exe'
$taskConda = Find-Fr3Conda $CondaExe
if (-not (Test-Path -LiteralPath $taskPython)) {
    if (-not $taskConda) { throw "Install Miniconda/Anaconda or provide -CondaExe." }
    & $taskConda create --prefix (Join-Path $ModelRoot 'env') --override-channels -c conda-forge python=3.10 pip -y
    if ($LASTEXITCODE -ne 0) { throw 'Could not create TRELLIS Python 3.10 environment.' }
}
function Invoke-ModelPython {
    & $taskPython @args
    if ($LASTEXITCODE -ne 0) { throw "TRELLIS setup failed ($LASTEXITCODE)." }
}
Invoke-ModelPython -m pip install torch==2.5.1 torchvision==0.20.1 xformers==0.0.28.post3 --index-url https://download.pytorch.org/whl/cu124
Invoke-ModelPython -m pip install -r (Join-Path $taskInternalRoot 'environment\trellis-windows.txt')
Invoke-ModelPython (Join-Path $taskInternalRoot 'scripts\native_source.py') --model-root $ModelRoot
Invoke-ModelPython (Join-Path $taskInternalRoot 'scripts\native_cache.py') --model-root $ModelRoot
$env:U2NET_HOME = Join-Path $ModelRoot 'cache\rembg'
Invoke-ModelPython -c "import rembg; rembg.new_session('u2netp',providers=['CPUExecutionProvider']); print('RGB background removal cache ready')"
Write-Output "TRELLIS is ready at $ModelRoot. Set trellis_root and trellis_python in settings.local.json; run internal/scripts/doctor.py."
