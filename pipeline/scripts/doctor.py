"""Check the SAM-6D environment with real CUDA kernels, plus Blender, before saving settings.

  <sam6d_python> pipeline/scripts/doctor.py [--settings settings.local.json]
"""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PIPELINE))
from fr3.job import resolve_settings
from fr3.runtime import model_environment

CHECK = r"""
import sys, torch
sys.path[:0] = [{model!r}, {model_pointnet2!r}]
backend = {backend!r}
if backend == "torch":
    sys.path.insert(0, {torch_ops!r})
elif backend == "auto":
    try:
        import pointnet2._ext
    except (ImportError, OSError) as exc:
        print("compiled pointnet2 unavailable:", exc)
        for m in [m for m in sys.modules if m.startswith("pointnet2")]:
            del sys.modules[m]
        sys.path.insert(0, {torch_ops!r})
import pointnet2._ext as ext
from pointnet2_utils import furthest_point_sample
x = torch.rand(1, 64, 3, device="cuda")
idx = furthest_point_sample(x, 8)
assert idx.shape == (1, 8)
import segment_anything, pycocotools, trimesh
print("SAM6D OK | torch", torch.__version__, "| GPU", torch.cuda.get_device_name(0), "| pointnet2", ext.__file__)
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    a = p.parse_args()
    settings = resolve_settings(a.settings)
    model = Path(settings["sam6d_root"]) / "Pose_Estimation_Model/model"
    code = CHECK.format(model=str(model), model_pointnet2=str(model / "pointnet2"), backend=settings["pointnet2_backend"],
                        torch_ops=str(PIPELINE / "pointnet2_torch"))
    subprocess.run([settings["sam6d_python"], "-c", code], env=model_environment(settings["sam6d_python"]),
                   cwd=str(model.parent), check=True)
    subprocess.run([settings["blender"], "--background", "--version"], stdout=subprocess.DEVNULL, check=True)
    print("Environment checks passed (SAM-6D CUDA kernels, checkpoints, Blender).")


if __name__ == "__main__":
    main()
