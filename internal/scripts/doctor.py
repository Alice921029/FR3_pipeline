"""Check the two installed model environments with real CUDA kernels, separately."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(INTERNAL))
from fr3.runtime import model_environment


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    a = p.parse_args()
    settings = json.loads(a.settings.read_text(encoding="utf-8-sig"))
    def path(key):
        value = Path(settings[key])
        return str(value if value.is_absolute() else a.settings.resolve().parent / value)
    model_path = Path(path("sam6d_root")) / "Pose_Estimation_Model/model"
    sam = "import torch; import sys; sys.path[:0]=[%r,%r]; from pointnet2 import pointnet2_utils as p; x=torch.rand(1,32,3,device='cuda'); print('SAM6D', torch.__version__,torch.cuda.get_device_name(0),p.furthest_point_sample(x,8).shape)" % (str(model_path), str(model_path / 'pointnet2'))
    subprocess.run([path("sam6d_python"), "-c", sam], env=model_environment(path("sam6d_python")), check=True)
    root = Path(path("trellis_root"))
    env = model_environment(path("trellis_python"))
    env.update(ATTN_BACKEND='xformers', SPARSE_ATTN_BACKEND='xformers', SPCONV_ALGO='native', PYTHONPATH=str(root / 'TRELLIS'))
    trellis = "import torch,xformers.ops; import spconv.pytorch as sp; from trellis import models; d=models.SLatMeshDecoder; q=torch.randn(1,8,2,64,device='cuda',dtype=torch.float16); assert torch.isfinite(xformers.ops.memory_efficient_attention(q,q,q)).all(); coords=torch.tensor([[0,1,1,1],[0,1,1,2],[0,1,2,1]],device='cuda',dtype=torch.int32); x=sp.SparseConvTensor(torch.randn(3,4,device='cuda'),coords,[4,4,4],1); y=sp.SubMConv3d(4,4,3,padding=1).cuda()(x); assert torch.isfinite(y.features).all(); print('TRELLIS',torch.__version__,torch.cuda.get_device_name(0),'kernels OK')"
    subprocess.run([path("trellis_python"), "-c", trellis], env=env, check=True)
    subprocess.run([path("blender"), "--background", "--version"], stdout=subprocess.DEVNULL, check=True)
    print("Environment CUDA kernel checks passed. Use the platform launcher with its input-check option for a specific job.")


if __name__ == "__main__":
    main()
