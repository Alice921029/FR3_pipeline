"""Run in the isolated TRELLIS Python, with locally verified mesh-only weights."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import types

from fr3.io import read_json, write_json, sha256, load_mesh


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    parser.add_argument("--settings", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    job, settings = read_json(args.job), read_json(args.settings)
    root, out = Path(settings["trellis_root"]), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    cache = root / "cache"
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TORCH_HOME=str(cache / "torch"),
                      HF_HUB_CACHE=str(cache / "huggingface"), XDG_CACHE_HOME=str(cache),
                      ATTN_BACKEND="xformers", SPARSE_ATTN_BACKEND="xformers", SPCONV_ALGO="native",
                      U2NET_HOME=str(cache / "rembg"), XFORMERS_FORCE_DISABLE_TRITON="1")
    sys.path.insert(0, str(root / "TRELLIS"))
    import numpy as np
    import torch
    import trimesh
    from PIL import Image
    from trellis import models
    from trellis.pipelines import TrellisImageTo3DPipeline, samplers
    from torchvision import transforms

    torch.set_num_threads(4)
    if not torch.cuda.is_available():
        raise RuntimeError("TRELLIS CUDA is unavailable")
    manifest = read_json(root / "trellis_weights.json")
    if manifest["revision"] != "25e0d31ffbebe4b5a97464dd851910efc3002d96":
        raise ValueError("Unexpected TRELLIS weights revision")
    snapshot = Path(manifest["snapshot"])
    for item in manifest["files"]:
        if sha256(snapshot / item["file"]) != item["sha256"]:
            raise ValueError("TRELLIS checkpoint hash mismatch: " + item["file"])
    config = read_json(snapshot / "pipeline.json")["args"]
    loaded = {}
    for name in ("sparse_structure_decoder", "sparse_structure_flow_model", "slat_decoder_mesh", "slat_flow_model"):
        print("Loading " + name, flush=True)
        loaded[name] = models.from_pretrained(str(snapshot / config["models"][name]))

    class LocalPipeline(TrellisImageTo3DPipeline):
        def _init_image_cond_model(self, name):
            if name != "dinov2_vitl14_reg":
                raise ValueError("Unsupported image encoder " + name)
            hub = cache / "torch/hub"
            encoder = torch.hub.load(str(hub / "facebookresearch_dinov2_main"), name, source="local", pretrained=False)
            weight = hub / "checkpoints/dinov2_vitl14_reg4_pretrain.pth"
            if sha256(weight) != "36e4deffbaef061a2576705b0c36f93621e2ae20bf6274694821b0b492551b51":
                raise ValueError("DINOv2 encoder checkpoint hash mismatch")
            encoder.load_state_dict(torch.load(weight, map_location="cpu", weights_only=True), strict=True)
            self.models["image_cond_model"] = encoder.eval()
            self.image_cond_model_transform = transforms.Compose([
                transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])])

    pipe = LocalPipeline(models=loaded,
                         sparse_structure_sampler=getattr(samplers, config["sparse_structure_sampler"]["name"])(**config["sparse_structure_sampler"]["args"]),
                         slat_sampler=getattr(samplers, config["slat_sampler"]["name"])(**config["slat_sampler"]["args"]),
                         slat_normalization=config["slat_normalization"], image_cond_model=config["image_cond_model"])
    pipe.sparse_structure_sampler_params = config["sparse_structure_sampler"]["params"]
    pipe.slat_sampler_params = config["slat_sampler"]["params"]
    pipe.cuda()
    original_decode = pipe.decode_slat

    def decode_with_offload(self, slat, formats):
        idle = [k for k in self.models if k != "slat_decoder_mesh"]
        for key in idle:
            self.models[key].cpu()
        torch.cuda.empty_cache()
        # This worker generates one mesh, then exits; idle weights need not return to GPU.
        return original_decode(slat, formats)

    pipe.decode_slat = types.MethodType(decode_with_offload, pipe)
    images, colors, inputs = [], [], []
    masks = job.get("reference_masks") or []
    for i, path in enumerate(job["reference_images"]):
        with Image.open(path) as image:
            image = image.copy()
        if masks:
            with Image.open(masks[i]) as mask:
                image = image.convert("RGBA")
                image.putalpha(mask.convert("L"))
        if image.mode != "RGBA" or image.getchannel("A").getextrema()[0] == 255:
            # RGB input is supported; first setup downloads the U2Net weights locally.
            import rembg
            weight = cache / "rembg/u2net.onnx"
            light_weight = cache / "rembg/u2netp.onnx"
            if not weight.is_file() and not light_weight.is_file():
                raise FileNotFoundError("RGB background removal cache missing. Run Setup_Pipeline for your OS or supply RGBA/reference_masks.")
            image = rembg.remove(image.convert("RGB"), session=rembg.new_session("u2net" if weight.is_file() else "u2netp", providers=["CPUExecutionProvider"]))
        rgba = np.asarray(image)
        foreground = rgba[:, :, 3] > 204
        if foreground.sum() < 64:
            raise ValueError("Reference image has insufficient foreground: " + path)
        colors.append(np.median(rgba[:, :, :3][foreground], axis=0))
        image.save(out / ("reference_%02d.png" % i))
        processed = pipe.preprocess_image(image)
        processed.save(out / ("model_input_%02d.png" % i))
        images.append(processed)
        inputs.append({"path": path, "sha256": sha256(path)})
    params = job.get("trellis", {})
    kwargs = dict(seed=int(params.get("seed", 42)), preprocess_image=False, formats=["mesh"],
                  sparse_structure_sampler_params={"steps": int(params.get("steps", 12)), "cfg_strength": 7.5},
                  slat_sampler_params={"steps": int(params.get("steps", 12)), "cfg_strength": 3.0})
    started = time.perf_counter()
    with torch.inference_mode():
        outputs = pipe.run(images[0], **kwargs) if len(images) == 1 else pipe.run_multi_image(images, mode="stochastic", **kwargs)
    raw = outputs["mesh"][0]
    mesh = trimesh.Trimesh(raw.vertices.detach().cpu().numpy(), raw.faces.detach().cpu().numpy(), process=False)
    for suffix in ("ply", "glb"):
        path = out / ("raw_mesh." + suffix)
        mesh.export(path)
        check = load_mesh(path)
        if len(check.faces) != len(mesh.faces) or not np.allclose(check.bounds, mesh.bounds, atol=1e-6):
            raise ValueError("Mesh roundtrip failed: " + suffix)
    write_json(out / "generation.json", {"completed": True, "inputs": inputs,
        "weights_revision": manifest["revision"], "mesh_sha256": sha256(out / "raw_mesh.ply"),
        "seconds": time.perf_counter() - started, "vertices": len(mesh.vertices), "faces": len(mesh.faces),
        "representative_rgb": (np.median(colors, axis=0) / 255).tolist(),
        "textured": False, "metric_scale": False, "native_up_axis": "Z",
        "depth_used_by_trellis": False, "camera_poses_used_by_trellis": False})


if __name__ == "__main__":
    main()
