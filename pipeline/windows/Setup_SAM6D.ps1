# Build the isolated SAM-6D Python environment (Python 3.9, torch 2.0 + CUDA 11.8),
# fetch the fixed SAM-6D source with this project's patches, build pointnet2 and download checkpoints.
param(
    [string]$Environment = "$env:USERPROFILE\anaconda3\envs\sam6d",
    [string]$SamRepository = "$PSScriptRoot\..\..\third_party\SAM-6D",
    [string]$CudaToolkit,
    [string]$CudaArchitectures,
    [string]$CondaExe
)
$ErrorActionPreference = 'Stop'
$taskPipelineRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'windows_common.ps1')
$taskConda = Find-Fr3Conda $CondaExe
if (-not $taskConda) { throw 'Conda not found. Install Miniconda/Anaconda or provide -CondaExe.' }
if (-not (Get-Command cl.exe -ErrorAction SilentlyContinue)) { Enter-Fr3Compiler }
$taskPython = Join-Path $Environment 'python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    & $taskConda create --prefix $Environment --override-channels -c conda-forge python=3.9.23 pip -y
    if ($LASTEXITCODE -ne 0) { throw 'SAM-6D environment creation failed.' }
}
if (-not $CudaToolkit) { $CudaToolkit = $Environment }
if (-not (Test-Path -LiteralPath (Join-Path $CudaToolkit 'bin\nvcc.exe'))) {
    if ($CudaToolkit -ne $Environment) { throw 'Selected CUDA toolkit does not contain bin/nvcc.exe.' }
    & $taskConda install --prefix $Environment --override-channels -c nvidia/label/cuda-11.8.0 cuda-nvcc=11.8 cuda-cudart-dev=11.8 cuda-cccl=11.8 -y
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the isolated CUDA 11.8 compiler packages.' }
}
function Invoke-SamPython {
    & $taskPython @args
    if ($LASTEXITCODE -ne 0) { throw "SAM-6D setup failed ($LASTEXITCODE)." }
}
if (-not (Test-Path -LiteralPath $SamRepository)) {
    Invoke-SamPython (Join-Path $taskPipelineRoot 'scripts\fetch_sam6d.py') --destination $SamRepository
} else {
    Invoke-SamPython (Join-Path $taskPipelineRoot 'scripts\fetch_sam6d.py') --patch-existing $SamRepository
}
Invoke-SamPython -m pip install torch==2.0.0 torchvision==0.15.1 xformers==0.0.18 --index-url https://download.pytorch.org/whl/cu118
Invoke-SamPython -m pip install -r (Join-Path $taskPipelineRoot 'environment\sam6d-requirements.txt')
if (-not $CudaArchitectures) {
    $CudaArchitectures = (& $taskPython -c "import torch; print('.'.join(map(str, torch.cuda.get_device_capability())))" | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0 -or $CudaArchitectures -notmatch '^\d+\.\d+$') { throw 'Could not detect GPU compute capability.' }
}
$env:CUDA_HOME = $CudaToolkit
$env:PATH = (Join-Path $CudaToolkit 'bin') + ';' + $env:PATH
$env:TORCH_CUDA_ARCH_LIST = $CudaArchitectures
Push-Location (Join-Path $SamRepository 'SAM-6D\Pose_Estimation_Model\model\pointnet2')
try {
    & $taskPython -m pip install . --no-build-isolation
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'pointnet2 CUDA build failed. PEM falls back to pipeline\pointnet2_torch (pointnet2_backend = auto).'
    }
} finally { Pop-Location }
Invoke-SamPython (Join-Path $taskPipelineRoot 'scripts\fetch_sam6d_weights.py') --root (Join-Path $SamRepository 'SAM-6D')
Write-Output 'SAM-6D environment ready.'
