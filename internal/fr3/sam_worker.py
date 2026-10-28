"""Execute upstream SAM-6D in its own environment; bounded PEM candidate batches."""
import argparse
import importlib
import os
from pathlib import Path
import runpy
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--code", type=Path, required=True)
    parser.add_argument("--mode", choices=["segment", "pose", "mask", "locate", "reference"], required=True)
    parser.add_argument("--batch-size", type=int, default=2)
    args, remaining = parser.parse_known_args()
    folder = args.code / ("Instance_Segmentation_Model" if args.mode in ("segment", "mask", "locate", "reference") else "Pose_Estimation_Model")
    os.chdir(folder)
    sys.path.insert(0, str(folder))
    if args.mode == 'reference':
        from fr3.auto_target import isolate_reference
        isolate_reference(remaining, folder/'checkpoints/segment-anything/sam_vit_h_4b8939.pth')
        return
    if args.mode == 'locate':
        from fr3.auto_target import locate
        locate(remaining)
        return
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
        import torch
        import numpy as np
        np.random.seed(42)
        for sub in ("provider", "utils", "model", "model/pointnet2"):
            sys.path.insert(0, str(folder / sub))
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
