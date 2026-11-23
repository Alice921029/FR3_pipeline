import numpy as np
from PIL import Image

from .io import read_json, write_json, sha256


def validate_templates(folder, bounds, verify_hashes):
    metadata = read_json(folder / "render_info.json")
    if not metadata.get("complete") or len(metadata["poses_opencv"]) != 42:
        raise ValueError("Incomplete render metadata")
    # The renderer measures the bounds of the mesh it imported; a different frame (e.g. a Y-up conversion
    # of the textured OBJ) would make the XYZ maps disagree with cad/model_mm.ply.
    if not np.allclose(metadata["bounds_mm"], bounds, atol=0.05):
        raise ValueError("Rendered mesh bounds %s differ from the CAD bounds %s" % (metadata["bounds_mm"], np.asarray(bounds).tolist()))
    old = read_json(folder / "template_manifest.json") if verify_hashes else {}
    hashes, errors = {}, []
    K = np.asarray(metadata["K"])
    scale = metadata["render_scale"]
    for i in range(42):
        for prefix, mode in (("rgb", "RGB"), ("mask", "L")):
            path = folder / ("%s_%d.png" % (prefix, i))
            if not verify_hashes:
                with Image.open(path) as image:
                    converted = image.convert(mode)
                converted.save(path)
            elif sha256(path) != old["files"][path.name]:
                raise ValueError("Cached template hash mismatch")
            hashes[path.name] = sha256(path)
        mask = np.asarray(Image.open(folder / ("mask_%d.png" % i))) == 255
        path = folder / ("xyz_%d.npy" % i)
        if verify_hashes and sha256(path) != old["files"][path.name]:
            raise ValueError("Cached XYZ hash mismatch")
        hashes[path.name] = sha256(path)
        xyz = np.load(path, allow_pickle=False)
        if xyz.shape != (*mask.shape, 3) or mask.sum() < 64 or not np.isfinite(xyz).all():
            raise ValueError("Invalid template array")
        if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
            raise ValueError("Template is clipped")
        points = xyz[mask][::20]
        if (points < bounds[0] - 0.05).any() or (points > bounds[1] + 0.05).any():
            raise ValueError("XYZ and CAD bounds disagree")
        pose = np.asarray(metadata["poses_opencv"][i])
        camera = (points * scale - pose[:3, 3]) @ pose[:3, :3]
        projected = camera @ K.T
        uv = projected[:, :2] / projected[:, 2:]
        y, x = np.nonzero(mask)
        error = np.linalg.norm(uv - np.column_stack([x, y])[::20], axis=1)
        errors.append(float(np.percentile(error, 99)))
    if max(errors) > 1.5:
        raise ValueError("Template XYZ reprojection failed: %.3f px" % max(errors))
    if not verify_hashes:
        write_json(folder / "template_manifest.json", {"complete": True, "count": 42, "files": hashes,
            "max_p99_reprojection_px": max(errors), "xyz_units": "mm"})
