"""CAD preparation: unit conversion, centering, and texture detection/export for the template renderer."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image
import trimesh

from fr3.cad import find_texture, prepare_cad, texture_status
from fr3.io import load_mesh

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def textured_box(offset=(30.0, -20.0, 5.0)):
    """A 12 x 8 x 5 box (any unit) away from the origin, with per-vertex UVs and a 16 x 16 gradient texture."""
    box = trimesh.creation.box((12.0, 8.0, 5.0))
    box.vertices += offset
    uv = (box.vertices[:, :2] - box.vertices[:, :2].min(0)) / np.ptp(box.vertices[:, :2], axis=0)
    pixels = np.zeros((16, 16, 3), dtype=np.uint8)
    pixels[..., 0] = np.arange(16)[None, :] * 16
    pixels[..., 1] = np.arange(16)[:, None] * 16
    pixels[..., 2] = 200
    return box, uv, Image.fromarray(pixels)


def write_obj(folder, mesh, uv, image, kd="1 1 1"):
    image.save(folder / "tex.png")
    (folder / "box.mtl").write_text("newmtl m\nKd %s\nmap_Kd tex.png\n" % kd, encoding="utf-8")
    lines = ["mtllib box.mtl\n"] + ["v %.6f %.6f %.6f\n" % tuple(p) for p in mesh.vertices]
    lines += ["vt %.6f %.6f\n" % tuple(t) for t in uv] + ["usemtl m\n"]
    lines += ["f %d/%d %d/%d %d/%d\n" % (a, a, b, b, c, c) for a, b, c in mesh.faces + 1]
    (folder / "box.obj").write_text("".join(lines), encoding="utf-8")
    return folder / "box.obj"


class Cad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_textured_obj_is_converted_centered_and_keeps_its_texture(self):
        box, uv, image = textured_box()
        path = write_obj(self.root, box, uv, image)
        mesh, info = prepare_cad(path, "cm", "auto", self.root / "out")
        self.assertTrue(info["texture_used"])
        self.assertEqual(info["texture_size"], [16, 16])
        np.testing.assert_allclose(info["cad_center_offset_mm"], [300.0, -200.0, 50.0], atol=1e-6)
        np.testing.assert_allclose(mesh.extents, [120.0, 80.0, 50.0], atol=1e-6)
        ply = load_mesh(self.root / "out/model_mm.ply")
        obj = load_mesh(self.root / "out/model_textured.obj")
        # Both files the renderer and SAM-6D read must describe the same centered millimeter frame.
        np.testing.assert_allclose(ply.bounds, [[-60, -40, -25], [60, 40, 25]], atol=1e-5)
        np.testing.assert_allclose(obj.bounds, ply.bounds, atol=1e-5)
        out_uv, out_image, _ = find_texture(obj)
        self.assertIsNotNone(out_uv)
        np.testing.assert_array_equal(np.asarray(out_image), np.asarray(image))
        self.assertEqual(set(info["textured_files"]), {"model_textured.obj", "model_textured.mtl", "model_texture.png"})

    def test_material_color_factor_multiplies_the_texture(self):
        box, uv, image = textured_box()
        _, out_image, _ = find_texture(load_mesh(write_obj(self.root, box, uv, image, kd="0.5 0.5 0.5")))
        np.testing.assert_allclose(np.asarray(out_image, dtype=float), np.asarray(image, dtype=float) * 0.5, atol=1.5)

    def test_textured_glb_is_detected(self):
        box, uv, image = textured_box()
        box.visual = trimesh.visual.TextureVisuals(uv=uv, image=image)
        box.export(self.root / "box.glb")
        _, info = prepare_cad(self.root / "box.glb", "mm", "auto", self.root / "out")
        self.assertTrue(info["texture_used"])
        np.testing.assert_allclose(load_mesh(self.root / "out/model_textured.obj").bounds,
                                   load_mesh(self.root / "out/model_mm.ply").bounds, atol=1e-5)

    def test_texture_modes(self):
        box, uv, image = textured_box()
        textured = load_mesh(write_obj(self.root, box, uv, image))
        plain = trimesh.creation.box((12.0, 8.0, 5.0))
        self.assertEqual(texture_status(textured, "auto"), (True, None))
        self.assertFalse(texture_status(textured, "off")[0])
        used, reason = texture_status(plain, "auto")
        self.assertFalse(used)
        self.assertTrue(reason)
        with self.assertRaisesRegex(ValueError, "cad.texture = on"):
            texture_status(plain, "on")
        with self.assertRaisesRegex(ValueError, "auto, on, off"):
            texture_status(plain, "yes")

    def test_missing_texture_image_falls_back_in_auto_mode(self):
        box, uv, image = textured_box()
        path = write_obj(self.root, box, uv, image)
        (self.root / "tex.png").unlink()
        _, info = prepare_cad(path, "mm", "auto", self.root / "out")
        self.assertFalse(info["texture_used"])
        self.assertFalse((self.root / "out/model_textured.obj").exists())

    def test_every_sample_cad_has_a_texture(self):
        for cad in sorted(SAMPLES.glob("*/cad/object_cad_mm.obj")):
            with self.subTest(sample=cad.parents[1].name):
                mesh = load_mesh(cad)
                uv, image, reason = find_texture(mesh)
                self.assertIsNotNone(uv, reason)
                self.assertLessEqual(max(image.size), 1024)
                np.testing.assert_allclose(mesh.bounds.mean(0), 0, atol=1e-3)
        self.assertEqual(len(list(SAMPLES.glob("*/cad/object_cad_mm.obj"))), 8)


if __name__ == "__main__":
    unittest.main()
