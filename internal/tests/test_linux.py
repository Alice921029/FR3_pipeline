"""Linux bootstrap/CLI contracts. These tests never run or simulate model inference."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from fr3.runtime import model_environment
from linux.entry import checked_settings
from linux.install import extract_blender, preflight

ROOT = Path(__file__).resolve().parents[2]


class SettingsSafety(unittest.TestCase):
    def test_failed_gpu_check_keeps_existing_settings_and_removes_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            target = folder / 'settings.local.json'
            target.write_text('{"original": true}')
            config = dict.fromkeys(('sam6d_python','trellis_python','blender'), sys.executable)
            config.update(sam6d_root=str(folder), trellis_root=str(folder))
            with patch('linux.entry.subprocess.run', side_effect=[None, subprocess.CalledProcessError(1, 'doctor')]):
                with self.assertRaises(subprocess.CalledProcessError):
                    checked_settings(config, target)
            self.assertEqual(target.read_text(), '{"original": true}')
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ['settings.local.json'])


@unittest.skipUnless(sys.platform == 'linux', 'Linux shell and dynamic-library behavior')
class LinuxContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fr3 test ')
        self.folder = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def settings(self):
        code, trellis = self.folder / 'SAM-6D', self.folder / 'trellis'
        for relative in (
            'Instance_Segmentation_Model/run_inference_custom.py', 'Pose_Estimation_Model/run_inference_custom.py',
            'Instance_Segmentation_Model/utils/poses/predefined_poses/cam_poses_level0.npy',
            'Instance_Segmentation_Model/checkpoints/segment-anything/sam_vit_h_4b8939.pth',
            'Instance_Segmentation_Model/checkpoints/dinov2/dinov2_vitl14_pretrain.pth',
            'Pose_Estimation_Model/checkpoints/sam-6d-pem-base.pth', 'Pose_Estimation_Model/checkpoints/mae_pretrain_vit_base.pth'):
            p = code / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()  # File presence only; no inference is requested in these tests.
        trellis.mkdir()
        (trellis / 'trellis_weights.json').write_text('{}')
        settings = dict(sam6d_python=sys.executable, sam6d_root=str(code), trellis_python=sys.executable,
                        trellis_root=str(trellis), blender=sys.executable, pem_batch_size=2)
        path = self.folder / 'settings.local.json'
        path.write_text(json.dumps(settings))
        return path

    def run_cli(self, *args):
        return subprocess.run(['bash', str(ROOT / 'Run_Pipeline.sh'), *map(str, args)], cwd=self.folder,
                              text=True, capture_output=True, env={**os.environ, 'DISPLAY':'', 'WAYLAND_DISPLAY':''})

    def test_real_cli_input_check_resolves_example_relative_paths(self):
        result = self.run_cli('--settings', self.settings(), '--config', ROOT / 'examples/mug/job.json', '--check')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('INPUT CHECK PASSED', result.stdout)

    def test_folder_cli_needs_no_edited_json(self):
        result = self.run_cli('--settings', self.settings(), '--input-dir', ROOT / 'examples/mug',
                              '--box', 208, 130, 436, 346, '--check')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('INPUT CHECK PASSED', result.stdout)

    def test_folder_check_failure_reaches_shell(self):
        result = self.run_cli('--settings', self.settings(), '--input-dir', ROOT / 'examples/mug', '--size-mm', -1, '--check')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('must be finite and positive', result.stderr)

    def test_headless_launch_explains_cli(self):
        result = self.run_cli('--settings', self.settings())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No desktop display', result.stderr)

    def test_shell_entry_handles_spaces_preserves_arguments_and_exit_status(self):
        root = self.folder / 'project with spaces'
        root.mkdir()
        binary = self.folder / 'bin'
        binary.mkdir()
        spy = binary / 'python3'
        spy.write_text('#!/usr/bin/env bash\nprintf "%s\\0" "$@" > "$FR3_TEST_ARGS"\nexit 7\n')
        spy.chmod(0o755)
        record = self.folder / 'args'
        for name, mode in (('Run_Pipeline.sh','run'), ('Setup_Pipeline.sh','setup')):
            shutil.copy2(ROOT / name, root / name)
            result = subprocess.run(['bash', str(root / name), '--settings', 'path with spaces.json'],
                env={**os.environ, 'PATH':str(binary)+os.pathsep+os.environ['PATH'], 'FR3_TEST_ARGS':str(record)})
            self.assertEqual(result.returncode, 7)
            self.assertEqual(record.read_bytes().decode().split('\0')[:-1],
                             [str(root / 'internal/linux/entry.py'), mode, '--settings', 'path with spaces.json'])

    def test_model_environment_does_not_load_other_conda_libraries(self):
        base = dict(PATH='/other/bin:/usr/bin', CONDA_PREFIX='/other', PYTHONHOME='/other',
                    LD_LIBRARY_PATH='/other/lib:/usr/local/nvidia/lib', CUDA_HOME='/other')
        result = model_environment('/models/trellis/env/bin/python', base)
        self.assertTrue(result['PATH'].startswith('/models/trellis/env/bin:'))
        self.assertNotIn('/other/lib', result['LD_LIBRARY_PATH'])
        self.assertIn('/usr/local/nvidia/lib', result['LD_LIBRARY_PATH'])
        self.assertNotIn('PYTHONHOME', result)
        self.assertNotIn('CUDA_HOME', result)
        self.assertEqual(base['CUDA_HOME'], '/other')

    def test_preflight_is_read_only_and_rejects_old_driver(self):
        runtime = self.folder / 'uncreated'
        usage = shutil.disk_usage(self.folder)._replace(free=40*1024**3)
        with patch('linux.install.shutil.which', return_value='/usr/bin/tool'), \
             patch('linux.install.ctypes.util.find_library', return_value='lib.so'), \
             patch('linux.install.subprocess.check_output', return_value='550.54.14\n'), \
             patch('linux.install.shutil.disk_usage', return_value=usage):
            self.assertEqual(preflight('/conda', runtime), '/usr/bin/tool')
            self.assertFalse(runtime.exists())
            with patch('linux.install.subprocess.check_output', return_value='535.104.05\n'):
                with self.assertRaisesRegex(ValueError, '550.54.14'):
                    preflight('/conda', runtime)
        self.assertFalse(runtime.exists())

    def test_blender_archive_rejects_path_and_link_escape(self):
        for name, link in (('../escape', None), ('safe/link', '../../escape')):
            archive = self.folder / 'bad.tar.xz'
            with tarfile.open(archive, 'w:xz') as stream:
                item = tarfile.TarInfo(name)
                if link:
                    item.type = tarfile.SYMTYPE
                    item.linkname = link
                stream.addfile(item)
            with self.assertRaisesRegex(ValueError, 'outside'):
                extract_blender(archive, self.folder / 'runtime')


if __name__ == '__main__':
    unittest.main()
