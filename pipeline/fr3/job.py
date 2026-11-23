"""Read and validate a job (CAD + scene RGB-D) and the machine's settings.local.json.

Both checks run on CPU without SAM-6D, so they are usable by `--check` and by the unit tests.
"""
from pathlib import Path
import re

import numpy as np

from .cad import CAD_UNITS_TO_MM, texture_status
from .io import read_json, file_path, load_query, load_mask, load_mesh

SAM6D_FILES = (
    "Instance_Segmentation_Model/run_inference_custom.py",
    "Pose_Estimation_Model/run_inference_custom.py",
    "Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy",
    "Instance_Segmentation_Model/checkpoints/segment-anything/sam_vit_h_4b8939.pth",
    "Instance_Segmentation_Model/checkpoints/dinov2/dinov2_vitl14_pretrain.pth",
    "Pose_Estimation_Model/checkpoints/sam-6d-pem-base.pth",
    "Pose_Estimation_Model/checkpoints/mae_pretrain_vit_base.pth",
)


def resolve_job(job_path):
    """Return the job with absolute paths after checking every input file and value."""
    job_path = Path(job_path).resolve()
    job = read_json(job_path)
    base = job_path.parent
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job.get("name", "")):
        raise ValueError("job.name must contain 1..80 letters, digits, _ or -")
    cad = job.get("cad") or {}
    cad["path"] = str(file_path(cad.get("path"), base))
    cad.setdefault("units", "mm")
    if cad["units"] not in CAD_UNITS_TO_MM:
        raise ValueError("cad.units must be one of mm, cm, m")
    cad.setdefault("texture", "auto")
    job["cad"] = cad
    mesh = load_mesh(cad["path"])
    texture_status(mesh, cad["texture"])
    extent_mm = float(np.max(mesh.extents)) * CAD_UNITS_TO_MM[cad["units"]]
    if not 5.0 <= extent_mm <= 2000.0:
        raise ValueError("CAD size %.1f mm is outside 5..2000 mm; check cad.units" % extent_mm)
    scene = job.get("scene") or {}
    for key in ("rgb", "depth", "camera"):
        scene[key] = str(file_path(scene.get(key), base))
    job["scene"] = scene
    rgb, _, _ = load_query(scene)
    target = job.get("target") or {}
    target.setdefault("mask", None)
    target.setdefault("box", None)
    if target["mask"] and target["box"]:
        raise ValueError("Give target.mask or target.box, not both")
    if target["mask"]:
        target["mask"] = str(file_path(target["mask"], base))
        load_mask(target["mask"], rgb.shape[:2])
    box = target["box"]
    if box is not None:
        if (len(box) != 4 or not np.isfinite(box).all()
                or not (0 <= box[0] < box[2] <= rgb.shape[1] and 0 <= box[1] < box[3] <= rgb.shape[0])):
            raise ValueError("target.box must be [x1,y1,x2,y2] in scene RGB pixel coordinates")
    job["target"] = target
    color = job.get("template_color_rgb")
    if color is not None and (len(color) != 3 or not np.isfinite(color).all() or any(x < 0 or x > 1 for x in color)):
        raise ValueError("template_color_rgb must contain three values in [0,1]")
    return job


def resolve_settings(settings_path, require_files=True):
    """Return settings with absolute paths; optionally require SAM-6D code, checkpoints and Blender to exist."""
    settings_path = Path(settings_path).resolve()
    if not settings_path.is_file():
        raise FileNotFoundError("Missing %s. Run Setup_SAM6D first, or copy pipeline/config/settings.example.json." % settings_path)
    settings = read_json(settings_path)
    for key in ("sam6d_python", "sam6d_root", "blender"):
        settings[key] = str(file_path(settings.get(key), settings_path.parent))
    batch = settings.get("pem_batch_size", 2)
    if isinstance(batch, bool) or not isinstance(batch, int) or not 1 <= batch <= 16:
        raise ValueError("pem_batch_size must be an integer 1..16")
    settings["pem_batch_size"] = batch
    settings.setdefault("pointnet2_backend", "auto")
    if settings["pointnet2_backend"] not in ("auto", "compiled", "torch"):
        raise ValueError("pointnet2_backend must be auto, compiled or torch")
    if require_files:
        for key in ("sam6d_python", "blender"):
            if not Path(settings[key]).is_file():
                raise FileNotFoundError("%s not found: %s" % (key, settings[key]))
        for rel in SAM6D_FILES:
            if not (Path(settings["sam6d_root"]) / rel).is_file():
                raise FileNotFoundError("SAM-6D file missing: " + str(Path(settings["sam6d_root"]) / rel))
    return settings
