import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_path(value, base):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty file path")
    p = Path(value).expanduser()
    return (p if p.is_absolute() else Path(base) / p).resolve()


def positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(label + " must be finite and positive")
    return float(value)


def load_mask(path, shape):
    with Image.open(path) as image:
        if image.mode not in ("1", "L", "I", "I;16"):
            raise ValueError("Mask must be single-channel, foreground > 0: " + str(path))
        mask = np.asarray(image) > 0
    if mask.shape != tuple(shape) or mask.sum() < 64 or mask.all():
        raise ValueError("Mask must match the image and isolate a nonempty target")
    return mask


def load_query(query):
    with Image.open(query["rgb"]) as image:
        rgb = np.asarray(image.convert("RGB"))
    depth_path = Path(query["depth"])
    if depth_path.suffix.lower() == ".npy":
        depth = np.load(depth_path, allow_pickle=False)
    else:
        # Reject depth previews, RGB encodings and 8-bit PNGs.
        header = depth_path.read_bytes()[:29]
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[24:26] != bytes([16, 0]):
            raise ValueError("Depth must be a raw 16-bit grayscale PNG or a numeric .npy array")
        with Image.open(depth_path) as image:
            depth = np.asarray(image)
    if depth.shape != rgb.shape[:2]:
        raise ValueError("RGB and depth must be registered to the same pixels and have identical dimensions.\n"
            "RGB: %d x %d (%s)\nDepth shape: %s (%s)\n請匯入同一組場景的 RGB、原始 depth.png 與 camera.json；不要混用範例資料。" %
            (rgb.shape[1], rgb.shape[0], query['rgb'], depth.shape, depth_path))
    if depth.dtype.kind not in 'uif':
        raise ValueError('Depth must contain numeric values.')
    camera = read_json(query["camera"])
    K = np.asarray(camera.get("cam_K"), dtype=float).reshape(3, 3)
    if (not np.isfinite(K).all() or K[0, 0] <= 0 or K[1, 1] <= 0
            or not np.allclose(K[2], [0, 0, 1]) or abs(K[0, 1]) > 1e-8 or abs(K[1, 0]) > 1e-8
            or not 0 <= K[0, 2] < rgb.shape[1] or not 0 <= K[1, 2] < rgb.shape[0]):
        raise ValueError("Invalid pinhole cam_K; rectify image/depth and use corresponding intrinsics")
    if any(abs(float(v)) > 1e-10 for v in camera.get("distortion_coefficients", [])):
        raise ValueError("Rectify nonzero lens distortion before using SAM-6D")
    depth_mm = depth.astype(float) * positive(camera.get("depth_scale"), "depth_scale (mm per raw unit)")
    if not np.isfinite(depth_mm).all() or (depth_mm < 0).any() or np.count_nonzero(depth_mm) < 64:
        raise ValueError("Depth contains negative/nonfinite values or insufficient valid pixels; invalid depth must be 0")
    if np.max(depth_mm) > 65535 or np.count_nonzero(depth_mm >= 0.5) < 64:
        raise ValueError("Depth is outside the supported millimeter PNG range; check depth_scale units")
    return rgb, depth_mm, K


def backproject(depth_mm, K, mask):
    y, x = np.nonzero(mask & (depth_mm > 0))
    z = depth_mm[y, x]
    return np.column_stack(((x - K[0, 2]) * z / K[0, 0], (y - K[1, 2]) * z / K[1, 1], z))


def load_mesh(path):
    import trimesh
    mesh = trimesh.load(str(path), force="mesh", process=False)
    # Bounds in trimesh exclude unreferenced vertices, while Blender's PLY
    # importer includes them. Drop those vertices before centering/exporting so
    # both consumers receive exactly the same geometry and model frame.
    mesh.remove_unreferenced_vertices()
    if mesh.is_empty or not len(mesh.faces) or not np.isfinite(mesh.vertices).all() or np.max(mesh.extents) <= 0:
        raise ValueError("Mesh has no finite, nondegenerate triangle geometry")
    return mesh
