"""Every sample must be a valid job, and its stored reference result must match its ground truth."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from fr3.evaluation import pose_error
from fr3.io import write_json
from fr3.job import resolve_job, resolve_settings

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Samples(unittest.TestCase):
    def test_samples_exist(self):
        self.assertGreaterEqual(len(list(SAMPLES.glob("*/job.json"))), 8)

    def test_every_sample_job_is_valid(self):
        for job in sorted(SAMPLES.glob("*/job.json")):
            with self.subTest(sample=job.parent.name):
                resolved = resolve_job(job)
                self.assertEqual(resolved["cad"]["units"], "mm")
                self.assertEqual(resolved["cad"]["texture"], "auto")
                self.assertIsNone(resolved["target"]["mask"])

    def test_reference_results_match_ground_truth(self):
        for job in sorted(SAMPLES.glob("*/job.json")):
            folder = job.parent
            with self.subTest(sample=folder.name):
                truth = read(folder / "evaluation/ground_truth.json")
                pose = read(folder / "reference_result/pose.json")
                result = pose_error(pose["T_camera_object_m"], truth["T_camera_cad_m"], truth["symmetry"])
                stored = read(folder / "reference_result/evaluation.json")
                self.assertAlmostEqual(result["t_err_mm"], stored["t_err_mm"], places=2)
                self.assertLess(result["t_err_mm"], 5.0)
                T = np.asarray(truth["T_camera_cad_m"])
                np.testing.assert_allclose(T[:3, :3].T @ T[:3, :3], np.eye(3), atol=1e-6)


class JobValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.job = read(SAMPLES / "mug/job.json")
        for section in ("cad",):
            self.job[section]["path"] = str(SAMPLES / "mug" / self.job[section]["path"])
        for key in ("rgb", "depth", "camera"):
            self.job["scene"][key] = str(SAMPLES / "mug" / self.job["scene"][key])

    def tearDown(self):
        self.tmp.cleanup()

    def check(self):
        write_json(self.root / "job.json", self.job)
        return resolve_job(self.root / "job.json")

    def test_wrong_cad_units_are_rejected_by_size(self):
        self.job["cad"]["units"] = "m"       # a 128 mm mug read as metres would be 128 m
        with self.assertRaisesRegex(ValueError, "cad.units"):
            self.check()

    def test_box_must_lie_inside_image(self):
        self.job["target"]["box"] = [10, 10, 5000, 50]
        with self.assertRaisesRegex(ValueError, "target.box"):
            self.check()
        self.job["target"]["box"] = [100, 100, 300, 300]
        self.assertEqual(self.check()["target"]["box"], [100, 100, 300, 300])

    def test_settings_defaults(self):
        write_json(self.root / "settings.local.json", {"sam6d_python": "py", "sam6d_root": "sam", "blender": "b"})
        settings = resolve_settings(self.root / "settings.local.json", require_files=False)
        self.assertEqual(settings["pem_batch_size"], 2)
        self.assertEqual(settings["pointnet2_backend"], "auto")


if __name__ == "__main__":
    unittest.main()
