"""Safety contracts for automatic target/scale selection; no GPU import needed."""
import tempfile
import sys
import subprocess
from pathlib import Path
from unittest.mock import patch
import unittest
import numpy as np
from PIL import Image
from fr3.auto_scale import fit_automatic
from fr3.io import read_json, write_json
from run_pipeline import resolve_config


class AutomaticSelection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for i in range(2):
            mask = np.zeros((80,100), dtype=np.uint8)
            mask[10:60, (5 if i == 0 else 55):(40 if i == 0 else 90)] = 255
            Image.fromarray(mask).save(self.root/('candidate_%d.png' % i))
        write_json(self.root/'candidates.json', {'candidates':[
            {'mask':'candidate_0.png', 'match_score':0.8}, {'mask':'candidate_1.png', 'match_score':0.79}]})
        self.depth, self.K = np.ones((80,100))*700, np.eye(3)

    def tearDown(self):
        self.temp.cleanup()

    def run_selection(self):
        return fit_automatic(None, self.depth, self.K, self.root, {})

    def test_highest_appearance_match_cannot_bypass_failed_depth_check(self):
        with patch('fr3.auto_scale.fit_depth', side_effect=[(10, {'accepted':False}), (12, {'accepted':True})]):
            factor, report, mask = self.run_selection()
        self.assertEqual(factor,12)
        self.assertEqual(mask.name,'candidate_1.png')
        self.assertEqual(report['target_selection'],'automatic')
        self.assertFalse(read_json(self.root/'selection.json')['manual_input_used'])

    def test_all_failed_candidates_never_produce_a_scale(self):
        with patch('fr3.auto_scale.fit_depth', return_value=(10, {'accepted':False})):
            with self.assertRaisesRegex(ValueError,'rejected all candidates'):
                self.run_selection()
        self.assertFalse((self.root/'selection.json').exists())
        self.assertEqual(read_json(self.root/'scale_candidates.json')['accepted_count'],0)

    def test_distinct_similar_matches_are_rejected_as_ambiguous(self):
        with patch('fr3.auto_scale.fit_depth', return_value=(10, {'accepted':True})):
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                self.run_selection()
        self.assertFalse((self.root/'selection.json').exists())

    def test_fitter_error_does_not_drop_other_candidates(self):
        with patch('fr3.auto_scale.fit_depth', side_effect=[ValueError('no depth'), (12, {'accepted':True})]):
            self.assertEqual(self.run_selection()[0],12)
        self.assertIn('no depth',read_json(self.root/'scale_candidates.json')['attempts'][0]['error'])

    def test_overlapping_runner_up_cannot_hide_a_distinct_ambiguous_object(self):
        # The second proposal covers the same object; the third covers another.
        (self.root/'candidate_2.png').write_bytes((self.root/'candidate_1.png').read_bytes())
        manifest = read_json(self.root/'candidates.json')
        manifest['candidates'][1] = {'mask':'candidate_0.png', 'match_score':0.795}
        manifest['candidates'].append({'mask':'candidate_2.png', 'match_score':0.79})
        write_json(self.root/'candidates.json', manifest)
        with patch('fr3.auto_scale.fit_depth', return_value=(10, {'accepted':True})):
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                self.run_selection()
        self.assertFalse((self.root/'selection.json').exists())


class AutomaticInputs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        code = self.root/'SAM-6D'
        for relative in ('Instance_Segmentation_Model/run_inference_custom.py',
            'Pose_Estimation_Model/run_inference_custom.py',
            'Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy',
            'Instance_Segmentation_Model/checkpoints/segment-anything/sam_vit_h_4b8939.pth',
            'Instance_Segmentation_Model/checkpoints/dinov2/dinov2_vitl14_pretrain.pth',
            'Pose_Estimation_Model/checkpoints/sam-6d-pem-base.pth',
            'Pose_Estimation_Model/checkpoints/mae_pretrain_vit_base.pth'):
            path = code/relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.root/'trellis_weights.json').write_text('{}')
        Image.new('RGB',(100,80)).save(self.root/'scene.png')
        Image.new('RGB',(90,90)).save(self.root/'target.png')
        Image.fromarray(np.full((80,100),700,dtype=np.uint16)).save(self.root/'depth.png')
        write_json(self.root/'camera.json',{'cam_K':[90,0,50,0,90,40,0,0,1], 'depth_scale':1})
        self.job = {'name':'auto_test','reference_images':['target.png'],
                    'query':{'rgb':'scene.png','depth':'depth.png','camera':'camera.json'}, 'trellis':{'steps':12}}
        write_json(self.root/'settings.local.json',dict(sam6d_python=sys.executable, sam6d_root=str(code),
            trellis_python=sys.executable,trellis_root=str(self.root),blender=sys.executable))

    def tearDown(self):
        self.temp.cleanup()

    def resolve(self):
        write_json(self.root/'job.json',self.job)
        return resolve_config(self.root/'job.json',self.root/'settings.local.json')[0]

    def test_unprompted_inputs_enable_automatic_selection(self):
        job = self.resolve()
        self.assertEqual(job['target_selection']['mode'],'automatic')
        self.assertEqual(job['scale'],{'method':'depth_fit'})
        self.assertIsNone(job['query']['mask'])
        self.assertIsNone(job['query']['target_box'])

    def test_automatic_mode_does_not_read_external_scene_masks_or_boxes(self):
        self.job['target_selection']={'mode':'automatic'}
        self.job['query'].update(mask='must_not_be_read.png',target_box=[-999,-999,10000,10000])
        job=self.resolve()
        self.assertIsNone(job['query']['mask'])
        self.assertIsNone(job['query']['target_box'])

    def test_separate_target_photo_is_required(self):
        self.job['reference_images']=[]
        with self.assertRaisesRegex(ValueError,'target-object modeling RGB'):
            self.resolve()

    def test_explicit_manual_mode_still_requires_target_for_depth_fit(self):
        self.job['target_selection']={'mode':'manual'}
        with self.assertRaisesRegex(ValueError,'requires query.mask or query.target_box'):
            self.resolve()

    def test_folder_entry_uses_explicit_reference_and_ignores_stale_scene_mask(self):
        (self.root/'rgb.png').write_bytes((self.root/'scene.png').read_bytes())
        (self.root/'mask.png').write_text('stale mask must not be read')
        entry = Path(__file__).resolve().parents[1]/'linux/job.py'
        result = subprocess.run([sys.executable, str(entry), '--input-dir', str(self.root),
            '--reference', str(self.root/'target.png'), '--settings', str(self.root/'settings.local.json'),
            '--check'], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('INPUT CHECK PASSED', result.stdout)


if __name__ == '__main__':
    unittest.main()
