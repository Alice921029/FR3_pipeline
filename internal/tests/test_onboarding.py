from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from fr3.io import read_json, write_json
from fr3.jobs import discover_folder, make_job, camera_info, isolate_shared_reference
from fr3.report import write_report


class Onboarding(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.rgb = self.root / 'rgb.png'
        Image.fromarray(np.full((48, 64, 3), 90, dtype=np.uint8)).save(self.rgb)
        Image.fromarray(np.full((48, 64), 700, dtype=np.uint16)).save(self.root / 'depth.png')
        write_json(self.root / 'camera.json', camera_info(60,60,32,24,1,64,48))

    def tearDown(self):
        self.temp.cleanup()

    def test_folder_import_uses_scene_rgb_without_separate_reference(self):
        job = discover_folder(self.root)
        self.assertEqual(job['reference_images'], [str(self.rgb)])
        self.assertEqual(job['scale'], {'method':'depth_fit'})

    def test_import_resolves_query_subfolder_and_reference_pairing(self):
        query = self.root / 'query'
        query.mkdir()
        for name in ('rgb.png', 'depth.png', 'camera.json'):
            (self.root / name).rename(query / name)
        reference, masks = self.root / 'reference', self.root / 'reference_masks'
        reference.mkdir(); masks.mkdir()
        Image.new('RGB', (64,48)).save(reference/'01.png')
        Image.new('L', (64,48)).save(masks/'01.png')
        job = discover_folder(self.root)
        self.assertEqual(job['query']['rgb'], str(query/'rgb.png'))
        self.assertEqual(job['reference_masks'], [str(masks/'01.png')])
        Image.new('L',(64,48)).save(masks/'02.png')
        with self.assertRaisesRegex(ValueError,'數量'):
            discover_folder(self.root)

    def test_missing_input_has_actionable_error(self):
        (self.root / 'depth.png').unlink()
        with self.assertRaisesRegex(ValueError,'depth'):
            discover_folder(self.root)

    def test_depth_job_does_not_require_a_made_up_dimension(self):
        fields = dict(name='object',rgb=str(self.rgb),depth='depth.png',camera='camera.json',mask='',
                      existing_mesh='',method='depth_fit',size_mm='',axis='longest')
        job = make_job(fields, [], [], [1,1,20,20])
        self.assertEqual(job['scale'], {'method':'depth_fit'})
        self.assertEqual(job['reference_images'], [str(self.rgb)])
        fields['method'] = 'known_dimension'
        with self.assertRaisesRegex(ValueError,'實際量測'):
            make_job(fields, [], [], None)

    def test_camera_rejects_nonfinite_or_outside_principal_point(self):
        self.assertEqual(camera_info(60,60,32,24,1000,64,48)['depth_scale'],1000)
        for values in [(float('nan'),60,32,24,1), (60,60,80,24,1), (60,60,32,24,0)]:
            with self.assertRaises(ValueError):
                camera_info(*values,64,48)

    def test_shared_reference_uses_target_alpha_and_keeps_original(self):
        mask = self.root/'mask.png'
        alpha=np.zeros((48,64),dtype=np.uint8); alpha[10:35,12:45]=255
        Image.fromarray(alpha).save(mask)
        original = self.rgb.read_bytes()
        job={'reference_images':[str(self.rgb)], 'reference_masks':[]}
        records=isolate_shared_reference(job, self.rgb, mask, self.root)
        self.assertEqual(len(records),1)
        with Image.open(job['reference_images'][0]) as image:
            self.assertEqual(image.mode,'RGBA')
            np.testing.assert_array_equal(np.asarray(image)[:,:,3],alpha)
        self.assertEqual(original,self.rgb.read_bytes())

    def test_other_view_reference_is_not_masked_by_query_coordinates(self):
        other=self.root/'other.png'; Image.new('RGB',(64,48),'red').save(other)
        mask=self.root/'mask.png'; Image.new('L',(64,48),255).save(mask)
        job={'reference_images':[str(other)],'reference_masks':[]}
        self.assertEqual(isolate_shared_reference(job,self.rgb,mask,self.root),[])

    def test_failure_report_escapes_error_and_has_no_success_pose_preview(self):
        write_json(self.root/'run_status.json',{'completed':False,'current_stage':'scale','error':'<script>bad</script>'})
        write_report(self.root)
        html=(self.root/'report.html').read_text(encoding='utf-8')
        self.assertIn('流程未完成',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('<script>',html)
        self.assertNotIn('src="pose_overlay.png"',html)

    def test_bundled_example_is_portable_and_complete(self):
        folder=Path(__file__).resolve().parents[2]/'examples/mug'
        job=read_json(folder/'job.json')
        for value in job['reference_images']+[job['query'][key] for key in ('rgb','depth','camera')]:
            self.assertFalse(Path(value).is_absolute())
            self.assertTrue((folder/value).is_file())

    def test_user_launchers_point_to_existing_internal_scripts(self):
        import re
        root=Path(__file__).resolve().parents[2]
        for name in ('Run_Pipeline.cmd','Setup_Pipeline.cmd'):
            text=(root/name).read_text(encoding='utf-8')
            targets=re.findall(r'%~dp0([^"\r\n]+\.ps1)',text)
            self.assertEqual(len(targets),1,name)
            self.assertTrue((root/targets[0].replace('\\','/')).is_file(),name)
        self.assertTrue((root/'internal/run_pipeline.py').is_file())
        self.assertFalse((root/'run_pipeline.py').exists())
