"""Run upstream SAM-6D inside its own Python environment.

Modes
  mask     SAM ViT-H + a box prompt -> one target mask (optional target restriction)
  segment  SAM-6D Instance Segmentation Model (ISM): CAD templates + scene RGB-D -> detection_ism.json
  pose     SAM-6D Pose Estimation Model (PEM): ISM detections -> detection_pem.json (R, t in mm, score)

PEM candidates are evaluated in bounded batches (--batch-size) to limit GPU memory.
--pointnet2 chooses PEM's pointnet2 ops: compiled (built CUDA extension), torch (pure PyTorch
re-implementation in pipeline/pointnet2_torch) or auto (compiled when it imports, else torch).
"""
import argparse
import importlib
import os
from pathlib import Path
import runpy
import sys

PIPELINE = Path(__file__).resolve().parents[1]


def select_pointnet2(choice):
    """Put the pure-PyTorch pointnet2 package first on sys.path when requested or when the build cannot load."""
    torch_ops = PIPELINE / "pointnet2_torch"
    if choice == "compiled":
        return "compiled"
    if choice == "auto":
        import torch  # noqa: F401  the compiled extension links against torch's DLLs/shared libraries
        try:
            importlib.import_module("pointnet2._ext")
            return "compiled"
        except (ImportError, OSError) as exc:  # e.g. Windows application control blocks the unsigned .pyd
            print("pointnet2 compiled extension unavailable (%s); using pure-PyTorch ops" % exc, flush=True)
            for name in [m for m in sys.modules if m == "pointnet2" or m.startswith("pointnet2.")]:
                del sys.modules[name]
    sys.path.insert(0, str(torch_ops))
    return "torch"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code", type=Path, required=True, help="SAM-6D folder containing Instance_Segmentation_Model")
    parser.add_argument("--mode", choices=["segment", "pose", "mask"], required=True)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--pointnet2", choices=["auto", "compiled", "torch"], default="auto")
    args, remaining = parser.parse_known_args()
    folder = args.code / ("Pose_Estimation_Model" if args.mode == "pose" else "Instance_Segmentation_Model")
    os.chdir(folder)
    sys.path.insert(0, str(folder))
    # Fixed seeds and no cuDNN autotuning in every mode, so the same RGB-D gives the same mask / pose.
    # (PEM's run_inference_custom.py also seeds random/torch with cfg.rd_seed.)
    import random
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")   # deterministic cuBLAS (must be set before CUDA starts)
    import numpy as np
    import torch
    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    # ISM / PEM sample CAD points with mesh.sample(); trimesh 4 then uses default_rng(None) (fresh entropy,
    # np.random.seed does not reach it), so the same RGB-D gave a different pose each run. Default the seed to 0.
    import trimesh
    _sample_surface = trimesh.sample.sample_surface

    def _seeded_sample_surface(mesh, count, face_weight=None, sample_color=False, seed=None):
        return _sample_surface(mesh, count, face_weight=face_weight, sample_color=sample_color,
                               seed=0 if seed is None else seed)

    trimesh.sample.sample_surface = _seeded_sample_surface
    if args.mode == "mask":
        from PIL import Image
        import numpy as np
        import torch
        from segment_anything import sam_model_registry, SamPredictor
        p = argparse.ArgumentParser()
        p.add_argument("--rgb", required=True)
        p.add_argument("--output", required=True)
        p.add_argument("--box", nargs=4, type=float, required=True)
        a = p.parse_args(remaining)
        image = np.asarray(Image.open(a.rgb).convert("RGB"))
        checkpoint = folder / "checkpoints/segment-anything/sam_vit_h_4b8939.pth"
        model = sam_model_registry["vit_h"](checkpoint=str(checkpoint)).cuda().eval()
        predictor = SamPredictor(model)
        predictor.set_image(image)
        with torch.inference_mode():
            masks, scores, _ = predictor.predict(box=np.array(a.box), multimask_output=False)
        if masks[0].sum() < 64:
            raise ValueError("SAM returned an empty target mask; adjust target box")
        Image.fromarray(masks[0].astype(np.uint8) * 255).save(a.output)
        return
    if args.mode == "pose":
        backend = select_pointnet2(args.pointnet2)
        print("pointnet2 backend: " + backend, flush=True)
        for sub in ("provider", "utils", "model", "model/pointnet2"):
            sys.path.insert(1 if backend == "torch" else 0, str(folder / sub))
        module = importlib.import_module("pose_estimation_model")
        original = module.Net.forward

        def batched(self, inputs):
            count = inputs["pts"].shape[0]
            combined = {}
            for start in range(0, count, args.batch_size):
                stop = min(start + args.batch_size, count)
                chunk = {k: v[start:stop] if torch.is_tensor(v) and v.ndim and v.shape[0] == count else v for k, v in inputs.items()}
                result = original(self, chunk)
                for key in ("pred_R", "pred_t", "pred_pose_score", "score"):
                    if key in result:
                        combined.setdefault(key, []).append(result[key].detach().cpu())
                print("PEM candidates %s/%s" % (stop, count), flush=True)
                del result, chunk
                torch.cuda.empty_cache()
            return {k: torch.cat(v) for k, v in combined.items()}

        module.Net.forward = batched
    sys.argv = [str(folder / "run_inference_custom.py")] + remaining
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    main()
