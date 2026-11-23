"""CPU contract tests: input validation, RLE decoding, pose checks and output frames. No GPU or SAM-6D needed."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image
import trimesh

from fr3.io import load_query, load_mask, write_json
from fr3.results import decode_rle, pose_quality, summarize


def synthetic_box():
    """Analytic ray/slab RGB-D of an oblique 85 x 55 x 38 mm cuboid; returns (mesh_mm, depth, K, mask, R, t)."""
    from scipy.spatial.transform import Rotation
    h, w = 180, 220
    K = np.array([[230., 0, w / 2], [0, 230., h / 2], [0, 0, 1]])
    R = Rotation.from_euler("xyz", [22, 31, -12], degrees=True).as_matrix()
    t = np.array([4., -3., 380.])
    extents = np.array([1., 0.65, 0.45]) * 85.
    yy, xx = np.indices((h, w))
    rays = np.stack([(xx - K[0, 2]) / K[0, 0], (yy - K[1, 2]) / K[1, 1], np.ones((h, w))], axis=-1)
    origin = -t @ R
    directions = rays @ R
    t1 = (-extents / 2 - origin) / directions
    t2 = (extents / 2 - origin) / directions
    near = np.minimum(t1, t2).max(axis=-1)
    far = np.maximum(t1, t2).min(axis=-1)
    mask = (near > 0) & (far >= near)
    depth = np.where(mask, near * rays[..., 2], 0)
    return trimesh.creation.box(extents), depth, K, mask, R, t


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        Image.fromarray(np.zeros((48, 64, 3), dtype=np.uint8)).save(self.root / "rgb.png")
        Image.fromarray(np.full((48, 64), 750, dtype=np.uint16)).save(self.root / "depth.png")
        self.camera = {"cam_K": [60, 0, 32, 0, 60, 24, 0, 0, 1], "depth_scale": 1.}
        write_json(self.root / "camera.json", self.camera)
        self.query = {k: str(self.root / (k + ".png" if k != "camera" else "camera.json")) for k in ("rgb", "depth", "camera")}

    def tearDown(self):
        self.tmp.cleanup()

    def test_depth_units(self):
        self.assertEqual(load_query(self.query)[1][0, 0], 750)
        self.camera["depth_scale"] = 0.1
        write_json(self.root / "camera.json", self.camera)
        self.assertEqual(load_query(self.query)[1][0, 0], 75)

    def test_reject_8bit_preview(self):
        Image.fromarray(np.full((48, 64), 75, dtype=np.uint8)).save(self.root / "depth.png")
        with self.assertRaisesRegex(ValueError, "16-bit"):
            load_query(self.query)

    def test_reject_wrong_registration_shape(self):
        Image.fromarray(np.full((24, 32), 750, dtype=np.uint16)).save(self.root / "depth.png")
        with self.assertRaisesRegex(ValueError, "registered"):
            load_query(self.query)

    def test_reject_nonfinite_depth_and_invalid_camera(self):
        np.save(self.root / "bad.npy", np.full((48, 64), np.nan))
        self.query["depth"] = str(self.root / "bad.npy")
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            load_query(self.query)
        self.camera["cam_K"][0] = -1
        write_json(self.root / "camera.json", self.camera)
        with self.assertRaisesRegex(ValueError, "cam_K"):
            load_query(self.query)

    def test_mask_requires_isolated_target(self):
        Image.fromarray(np.ones((48, 64), dtype=np.uint8) * 255).save(self.root / "mask.png")
        with self.assertRaises(ValueError):
            load_mask(self.root / "mask.png", (48, 64))


class Results(unittest.TestCase):
    def test_decode_rle_preserves_column_major_pixel_locations(self):
        expected = np.array([[False, True, False], [False, True, True]])
        np.testing.assert_array_equal(decode_rle({"size": [2, 3], "counts": [2, 2, 1, 1]}), expected)
        with self.assertRaises(ValueError):
            decode_rle({"size": [2, 3], "counts": [7]})

    def test_pose_validation_accepts_true_pose_and_rejects_offset(self):
        mesh, depth, K, mask, R, t = synthetic_box()
        points, ids = trimesh.sample.sample_surface(mesh, 35000, seed=42)
        normals = np.asarray(mesh.face_normals)[ids]
        good = pose_quality({"R": R.tolist(), "t": t.tolist()}, mesh, points, normals, depth, K, mask)
        self.assertTrue(good["accepted"], good)
        bad = pose_quality({"R": R.tolist(), "t": [150, -60, 500]}, mesh, points, normals, depth, K, mask)
        self.assertFalse(bad["accepted"])

    def test_pose_json_reports_centered_and_original_cad_frames(self):
        mesh, depth, K, mask, R, t = synthetic_box()
        center = np.array([12., -7., 30.])  # the input CAD's bounding-box center in its own frame
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "query").mkdir()
            Image.fromarray(np.zeros(depth.shape + (3,), dtype=np.uint8)).save(out / "query/rgb.png")
            write_json(out / "sam6d_results/detection_pem.json", [{"R": R.tolist(), "t": t.tolist(), "score": 0.8}])
            summarize(out, K, mesh, depth, mask, cad_center_mm=center)
            pose = json.loads((out / "pose.json").read_text(encoding="utf-8"))
        p_cad = np.array([20., 5., 40.])                       # any point in the original CAD frame (mm)
        expected = R @ (p_cad - center) + t                    # through the centered model frame
        T = np.asarray(pose["T_camera_cad_m"])
        np.testing.assert_allclose(T[:3, :3] @ (p_cad / 1000) + T[:3, 3], expected / 1000, atol=1e-9)
        np.testing.assert_allclose(np.asarray(pose["T_camera_object_m"])[:3, 3], t / 1000)
        self.assertEqual(pose["cad_center_offset_mm"], center.tolist())


class Evaluation(unittest.TestCase):
    def test_symmetry_aware_rotation_error(self):
        from scipy.spatial.transform import Rotation
        from fr3.evaluation import pose_error
        truth = np.eye(4)
        flipped = np.eye(4)
        flipped[:3, :3] = Rotation.from_euler("y", 180, degrees=True).as_matrix()  # spin about the Y axis
        self.assertAlmostEqual(pose_error(flipped, truth, "none")["rot_err_deg"], 180, places=4)
        self.assertAlmostEqual(pose_error(flipped, truth, "cylinder_y")["rot_err_deg"], 0, places=4)
        quarter = np.eye(4)
        quarter[:3, :3] = Rotation.from_euler("z", 90, degrees=True).as_matrix()
        self.assertAlmostEqual(pose_error(quarter, truth, "cube")["rot_err_deg"], 0, places=4)
        self.assertIsNone(pose_error(quarter, truth, "sphere")["rot_err_deg"])


class PointNet2Torch(unittest.TestCase):
    def test_furthest_point_sampling_semantics(self):
        try:
            import torch
        except ImportError:
            self.skipTest("torch not installed")
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pointnet2_torch"))
        from pointnet2 import _ext
        xyz = torch.tensor([[[0., 0, 0], [1, 0, 0], [10, 0, 0], [5, 0, 0]]])
        self.assertEqual(_ext.furthest_point_sampling(xyz, 3).tolist(), [[0, 2, 3]])


if __name__ == "__main__":
    unittest.main()
