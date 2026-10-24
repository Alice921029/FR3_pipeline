param([string]$ModelRoot = "$env:USERPROFILE\Documents\TRELLIS_Windows")
$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $ModelRoot 'env\python.exe'
$taskConda = Join-Path $env:USERPROFILE 'anaconda3\Scripts\conda.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    if (-not (Test-Path -LiteralPath $taskConda)) { throw "Install Miniconda/Anaconda or create Python 3.10 at $taskPython first." }
    & $taskConda create --prefix (Join-Path $ModelRoot 'env') --override-channels -c conda-forge python=3.10 pip -y
    if ($LASTEXITCODE -ne 0) { throw 'Could not create TRELLIS Python 3.10 environment.' }
}
function Invoke-ModelPython {
    & $taskPython @args
    if ($LASTEXITCODE -ne 0) { throw "TRELLIS setup failed ($LASTEXITCODE)." }
}
Invoke-ModelPython -m pip install torch==2.5.1 torchvision==0.20.1 xformers==0.0.28.post3 --index-url https://download.pytorch.org/whl/cu124
Invoke-ModelPython -m pip install -r (Join-Path $PSScriptRoot 'environment\trellis-windows.txt')
Invoke-ModelPython (Join-Path $PSScriptRoot 'scripts\native_source.py') --model-root $ModelRoot
Invoke-ModelPython (Join-Path $PSScriptRoot 'scripts\native_cache.py') --model-root $ModelRoot
$env:U2NET_HOME = Join-Path $ModelRoot 'cache\rembg'
Invoke-ModelPython -c "import rembg; rembg.new_session('u2netp',providers=['CPUExecutionProvider']); print('RGB background removal cache ready')"
Write-Output "TRELLIS is ready at $ModelRoot. Set trellis_root and trellis_python in settings.local.json; run scripts/doctor.py."
