param(
    [string]$Environment = "$env:USERPROFILE\anaconda3\envs\sam6d",
    [string]$SamRepository = "$PSScriptRoot\third_party\SAM-6D",
    [string]$CudaToolkit = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v11.8',
    [string]$CudaArchitectures = '8.9'
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command cl.exe -ErrorAction SilentlyContinue)) { throw 'Run this script in an x64 Visual Studio Developer PowerShell (MSVC 14.38 tested). See docs/SETUP.md.' }
if (-not (Test-Path -LiteralPath (Join-Path $CudaToolkit 'bin\nvcc.exe'))) { throw 'CUDA Toolkit 11.8 is required to build PointNet2.' }
$taskPython = Join-Path $Environment 'python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    $taskConda = Join-Path $env:USERPROFILE 'anaconda3\Scripts\conda.exe'
    & $taskConda create --prefix $Environment --override-channels -c conda-forge python=3.9.23 pip -y
    if ($LASTEXITCODE -ne 0) { throw 'SAM-6D environment creation failed.' }
}
function Invoke-SamPython {
    & $taskPython @args
    if ($LASTEXITCODE -ne 0) { throw "SAM-6D setup failed ($LASTEXITCODE)." }
}
if (-not (Test-Path -LiteralPath $SamRepository)) {
    Invoke-SamPython (Join-Path $PSScriptRoot 'scripts\fetch_sam6d.py') --destination $SamRepository
}
Invoke-SamPython -m pip install torch==2.0.0 torchvision==0.15.1 xformers==0.0.18 --index-url https://download.pytorch.org/whl/cu118
Invoke-SamPython -m pip install -r (Join-Path $PSScriptRoot 'environment\sam6d-windows.txt')
$env:CUDA_HOME = $CudaToolkit
$env:TORCH_CUDA_ARCH_LIST = $CudaArchitectures
Push-Location (Join-Path $SamRepository 'SAM-6D\Pose_Estimation_Model\model\pointnet2')
try { Invoke-SamPython -m pip install . --no-build-isolation } finally { Pop-Location }
Invoke-SamPython (Join-Path $PSScriptRoot 'scripts\fetch_sam6d_weights.py') --root (Join-Path $SamRepository 'SAM-6D')
Write-Output 'SAM-6D setup finished. Configure settings.local.json including a Blender 3.3.1 executable; run scripts/doctor.py.'
