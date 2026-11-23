"""CAD preparation: units -> mm, origin at the bounding-box center, optional image texture for the templates.

SAM-6D (PEM) only uses geometry, so `model_mm.ply` is always plain geometry. When the CAD carries an image
texture (OBJ + MTL + image, GLB/GLTF, or a PLY with UVs), the same centered mesh is also written as
`model_textured.obj` + `.mtl` + `model_texture.png`, and the Blender renderer uses it for the template RGB.
"""
from pathlib import Path

import numpy as np

from .io import load_mesh, sha256

CAD_UNITS_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0}
TEXTURE_MODES = ("auto", "on", "off")


def find_texture(mesh):
    """Return (uv, RGB PIL image, None) for a usable image texture, else (None, None, reason)."""
    visual = mesh.visual
    if getattr(visual, "kind", None) != "texture":
        if getattr(visual, "kind", None) == "vertex":
            return None, None, "CAD 只有頂點色，沒有貼圖圖檔（不支援頂點色）"
        return None, None, "CAD 沒有貼圖"
    uv = getattr(visual, "uv", None)
    if uv is None or len(uv) != len(mesh.vertices) or not np.isfinite(uv).all():
        return None, None, "CAD 沒有有效的 UV 座標"
    material = visual.material
    image = getattr(material, "image", None)
    factor = getattr(material, "diffuse", None)
    if image is None:
        image = getattr(material, "baseColorTexture", None)
        factor = getattr(material, "baseColorFactor", None)
    if image is None:
        return None, None, "CAD 有 UV，但找不到貼圖圖檔（請確認 MTL 的 map_Kd 路徑）"
    from PIL import Image
    image = image.convert("RGB")
    if factor is not None:
        # OBJ Kd / glTF baseColorFactor multiply the texture.
        scale = np.asarray(factor, dtype=float)[:3] / 255.0
        if not np.allclose(scale, 1.0, atol=1 / 255):
            pixels = np.asarray(image, dtype=float) * scale
            image = Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8))
    if min(image.size) < 2:
        return None, None, "CAD 的貼圖圖檔是空的"
    return np.asarray(uv, dtype=float), image, None


def texture_status(mesh, mode):
    """Validate cad.texture against the mesh; return (use_texture, reason_if_not_used)."""
    if mode not in TEXTURE_MODES:
        raise ValueError("cad.texture must be one of auto, on, off")
    if mode == "off":
        return False, "job 設定 cad.texture = off"
    uv, _, reason = find_texture(mesh)
    if uv is None and mode == "on":
        raise ValueError("cad.texture = on, but the CAD has no usable image texture: " + reason)
    return uv is not None, reason


def write_textured_obj(folder, vertices, faces, uv, image):
    folder = Path(folder)
    image.save(folder / "model_texture.png")
    (folder / "model_textured.mtl").write_text(
        "newmtl cad_texture\nKa 0 0 0\nKd 1 1 1\nKs 0 0 0\nillum 1\nmap_Kd model_texture.png\n", encoding="utf-8")
    lines = ["mtllib model_textured.mtl\no cad\n"]
    lines += ["v %.6f %.6f %.6f\n" % tuple(p) for p in vertices]
    lines += ["vt %.8f %.8f\n" % tuple(t) for t in uv]
    lines.append("usemtl cad_texture\ns off\n")
    lines += ["f %d/%d %d/%d %d/%d\n" % (a, a, b, b, c, c) for a, b, c in np.asarray(faces) + 1]
    (folder / "model_textured.obj").write_text("".join(lines), encoding="utf-8")


def prepare_cad(path, units, texture_mode, folder):
    """Write folder/model_mm.ply (and the textured OBJ when used); return (centered mesh, model_info)."""
    import trimesh
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    mesh = load_mesh(path)
    use_texture, reason = texture_status(mesh, texture_mode)
    mesh.apply_scale(CAD_UNITS_TO_MM[units])
    center = mesh.bounds.mean(0)
    mesh.vertices -= center
    geometry = trimesh.Trimesh(mesh.vertices, mesh.faces, process=False)
    geometry.export(folder / "model_mm.ply")
    info = {"sha256": sha256(folder / "model_mm.ply"), "units": "mm", "extents_mm": geometry.extents.tolist(),
            "cad_center_offset_mm": center.tolist(), "input_units": units, "texture_mode": texture_mode,
            "texture_used": use_texture}
    if use_texture:
        uv, image, _ = find_texture(mesh)
        write_textured_obj(folder, geometry.vertices, geometry.faces, uv, image)
        info.update(texture_size=list(image.size), textured_files={
            name: sha256(folder / name) for name in ("model_textured.obj", "model_textured.mtl", "model_texture.png")})
    else:
        info["texture_not_used_reason"] = reason
    return geometry, info
